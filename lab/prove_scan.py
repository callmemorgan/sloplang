"""Check the native compiler's end_of loop and the arithmetic at its two call sites."""

import operator
import sys
from collections import Counter
from hashlib import sha256

import z3

from bootstrap.sources import BUILTINS, HOST, HOST_RECEIVERS, compiler_path, compiler_source
from lab.proof_cli import run_compiler
from tools.focus import DEFAULT_COMPILER, ROOT, declarations, native

WIDTHS = (32, 64)
LOGIC = "QF_UFLIA"
OPTIONS = {"rlimit": 100_000, "random_seed": 0}
RELATIONS = {"<": operator.lt, "<=": operator.le, ">": operator.gt,
             ">=": operator.ge, "==": operator.eq, "!=": operator.ne}
# Reviewed runtime.h from the Bytes typedef through sl_contains, inclusive.
# Detect drift in the trusted definitions. This is not a proof of the C code.
# A checked WebAssembly module takes the other branch of slice. It changes only
# the address of an empty slice, and nothing reads a byte there.
HELPERS = "5e288f1707cf18452c145efa4e4b9a3b8139c5728e9211bf27712d6a9cfc236e"


def reviewed_section(source, first, last=b"\n}"):
    """Extract a unique C definition for a runtime drift check."""
    if source.count(first) != 1:
        raise ValueError(f"review missing or duplicate {first!r}")
    start = source.index(first)
    return source[start:source.index(last, start) + len(last)]


def reviewed_bytes(source, before=None):
    """Pin the specific Bytes declaration and any subsequent reviewed helpers."""
    declaration = b"typedef struct { const uint8_t *data; size_t len; } Bytes;"
    if source.count(declaration) != 1 or source.count(b"} Bytes;") != 1:
        raise ValueError("review missing or duplicate Bytes declaration")
    if before is None:
        return declaration
    if source.count(before) != 1:
        raise ValueError(f"review missing or duplicate {before!r}")
    start = source.index(declaration)
    block = source[start:source.index(before, start)]
    for line in block.splitlines():
        if line.startswith(b"static ") and b"(" in line:
            signature = line.split(b"(", 1)[0] + b"("
            if source.count(signature) != 1:
                raise ValueError(f"review duplicate {signature!r}")
    return block


def check_runtime():
    runtime = (ROOT / "bootstrap/runtime.h").read_bytes().replace(b"\r\n", b"\n")
    trusted = reviewed_bytes(runtime, b"static inline bool sl_starts_with(")
    if sha256(trusted).hexdigest() != HELPERS:
        raise ValueError("review changed runtime helpers")
    if BUILTINS.get("contains") != (["Bytes", "u8"], "Bool") or "contains" not in HOST_RECEIVERS:
        raise ValueError("unexpected contains signature")


def tree(node, data):
    """Keep tags and exact arities, using token spellings only at the leaves."""
    if not node.children and node.kind in ("NAME", "CMP", "NUMBER", "STRING"):
        return node.text(data)
    return (node.kind, *(tree(child, data) for child in node.children))


def call_counts(*trees):
    """How often each function is called anywhere in these trees."""
    found, waiting = Counter(), list(trees)
    while waiting:
        node = waiting.pop()
        if isinstance(node, tuple):
            if node[0] == "call":
                found[node[1]] += 1
            waiting.extend(node[1:])
    return found


def literal(arg):
    # All current prelude arguments are unescaped ASCII byte strings.
    match arg:
        case ("string", str(text)) if text.isascii() and "\\" not in text:
            return text[1:-1]
        case _:
            raise ValueError("expected literal arguments to provide")


def var(name):
    return ("variable", name)


def check_site(loop, seq, index, result, delimiter):
    """Tie the shared caller lemma to both guarded calls, measures and updates."""
    length, pos, one = ("length", seq, "len"), var(index), ("number", "1")
    scan = ("call", "end_of", var(seq), pos, ("string", delimiter))
    match loop:
        case ("loop", guard, measure, binding, *body, update):
            if (guard == ("compare", pos, "<", length)
                    and measure == ("sub", ("add", length, one), pos)
                    and binding == ("bind", result, scan)
                    and update == ("assign", index, ("add", var(result), one))):
                return body
    raise ValueError(f"unsupported provide loop for {seq}")


# The registered mask is a sum of disjoint bits. A repeated bit would
# silently carry into a different effect, including the native target flag.
SERVICE_BITS = {"pure": 0, "io": 1, "fs": 2, "alloc": 4, "args": 8, "clock": 16,
                "state": 32, "parallel": 64, "env": 128, "process": 256, "serial": 512}
NATIVE_BIT = 1024


def service_mask(expr, bindings):
    match expr:
        case ("variable", name) if name in bindings:
            return bindings[name]
        case ("add", left, right):
            a, b = service_mask(left, bindings), service_mask(right, bindings)
            if not (a & b):
                return a | b
    raise ValueError("unsupported or overlapping service mask")


def library_sites(functions):
    """Account for the bytes added to a private name before the provide loops."""
    receiver = ("exclusive", "self", "Compiler")
    params = ("params", receiver, ("values", "owner", "Bytes"), ("values", "mask", "usize"),
              ("values", "result", "args", "name", "Bytes"))
    if functions.get("library_key") != (
            "function", "library_key", ("params", ("values", "name", "Bytes")), "Bytes",
            ("call", "join_bytes", ("string", '"0N_"'), var("name"))):
        raise ValueError("unsupported private name construction")
    table = ("field", "self", "signatures")
    last = ("sub", ("project", table, "len"), ("number", "1"))
    if functions.get("library_native") != (
            "function", "library_native", params, "Unit",
            ("call", "library_service", var("owner"), ("add", var("mask"), ("number", str(NATIVE_BIT))),
             var("result"), var("args"), var("name"))):
        raise ValueError("unsupported private registration")
    if functions.get("library_service") != (
            "function", "library_service", params, "Unit",
            ("block", ("bind", "key", ("call", "library_key", var("name"))),
             ("call", "ensure", ("compare", ("call", "return_type", var("key")), "==", var("TUnknown")),
              ("string", '"duplicate private library operation"')),
             ("call", "service", var("mask"), var("result"), var("args"), var("key")),
             ("store", ("project", ("slot_index", table, last), "owner"), var("owner")))):
        raise ValueError("unsupported private registration")
    match functions.get("dispatch_request"):
        case ("function", "dispatch_request", _, "Unit",
              ("block", ("branch", ("both", ("negate", ("call", "compiler_mode")),
                                     ("negate", ("call", "core_mode"))),
                          ("block", ("call", "library_services"))), *_)):
            pass
        case _:
            raise ValueError("unsupported private registration guard")
    match functions.get("library_services"):
        case ("function", "library_services", ("params", ("exclusive", "self", "Compiler")), "Unit",
              ("block", *sites)):
            return sites
    raise ValueError("unsupported library_services")


def prelude_signatures(functions):
    """Keep core, public, private, Slop host and legacy registrations on their actual paths."""
    if functions.get("core_mode") != (
            "function", "core_mode", ("params", ("shared", "self", "Compiler")), "Bool",
            ("project", ("field", "self", "config"), "core")):
        raise ValueError("unsupported core mode guard")
    match functions.get("compile"):
        case ("function", "compile", ("params", ("exclusive", "self", "Compiler")), "Unit",
              ("block", ("branch", ("call", "core_mode"), ("call", "core_services"), ("call", "prelude")), *_)):
            pass
        case _:
            raise ValueError("unsupported prelude selection")
    match functions.get("core_services"):
        case ("function", "core_services", ("params", ("exclusive", "self", "Compiler")), "Unit",
              ("block", *core)):
            pass
        case _:
            raise ValueError("unsupported core_services")
    if functions.get("has_request") != (
            "function", "has_request", ("params", ("shared", "self", "Compiler")), "Bool",
            ("match", ("call", "function_id", ("string", '"run_request"')),
             ("arm", "Some", "id", ("yes",)), ("arm", "None", ("no",)))):
        raise ValueError("unsupported host request guard")
    match functions.get("prelude"):
        case ("function", "prelude", ("params", ("exclusive", "self", "Compiler")), "Unit",
              ("block", *common,
               ("branch", ("call", "compiler_mode"), ("block", *compiler)),
               ("branch", ("both", ("both", ("call", "compiler_mode"), ("call", "has_request")),
                           ("compare", ("call", "type_id", ("call", "TNamed", ("string", '"CompilerState"'))),
                            "!=", ("number", "0"))),
                ("call", "host_services"),
                ("branch", ("call", "compiler_mode"), ("block", *legacy))))):
            pass
        case _:
            raise ValueError("unsupported prelude")
    match functions.get("host_services"):
        case ("function", "host_services", ("params", ("exclusive", "self", "Compiler")), "Unit",
              ("block", *host)):
            pass
        case _:
            raise ValueError("unsupported host_services")
    # service forwards each literal unchanged to provide. native adds a
    # target flag to the mask and preserves the same three strings.
    params = ("params", ("exclusive", "self", "Compiler"), ("values", "mask", "usize"),
              ("values", "result", "args", "names", "Bytes"))
    strings = var("result"), var("args"), var("names")
    table = ("field", "self", "signatures")
    length = ("project", table, "len")
    slot = ("project", ("slot_index", table, var("i")), "mask")
    if functions.get("service") != (
            "function", "service", params, "Unit",
            ("block", ("bind", "first", length), ("call", "provide", *strings),
             ("range_loop", "i", var("first"), length, ("store", slot, var("mask"))))):
        raise ValueError("unsupported service registration")
    if functions.get("native") != (
            "function", "native", params, "Unit",
            ("call", "service", ("add", var("mask"), ("number", str(NATIVE_BIT))), *strings)):
        raise ValueError("unsupported native registration")
    signatures = []
    for scope, sites in (("core", core), ("common", common), ("compiler", compiler),
                         ("host", host), ("legacy", legacy),
                         ("library", library_sites(functions))):
        bindings = {}
        for site in sites:
            match site:
                case ("bind", name, ("number", value)) if (
                        scope in ("core", "common", "library") and name not in bindings
                        and name in SERVICE_BITS and int(value) == SERVICE_BITS[name]):
                    bindings[name] = SERVICE_BITS[name]
                    continue
                case ("bind", "shared", ("add", ("variable", "serial"), ("variable", "state")) as expr) if (
                        scope == "common" and "shared" not in bindings):
                    bindings["shared"] = service_mask(expr, bindings)
                    continue
                case ("bind", "command", expr) if scope == "library" and "command" not in bindings:
                    bindings["command"] = service_mask(expr, bindings)
                    continue
                case ("call", "library_native" | "library_service", owner, mask, result, params, name) if scope == "library":
                    service_mask(mask, bindings)
                    raw = literal(name)
                    if not raw.isidentifier() or not literal(owner).isidentifier():
                        raise ValueError("invalid private registration")
                    signatures.append((scope, literal(result), literal(params), "0N_" + raw))
                    continue
                case ("call", "provide", *args) if len(args) == 3 and scope != "library":
                    pass
                case ("call", "service" | "native", mask, *args) if len(args) == 3 and scope != "library":
                    service_mask(mask, bindings)
                case _:
                    raise ValueError("unsupported prelude registration")
            signatures.append((scope, *map(literal, args)))
    return signatures


def check_registration(signatures, name, scope, result, args):
    """A duplicate or shadow on another path also requires review."""
    sites = [(group, t, sig) for group, t, sig, names in signatures
             for n in names.split(" ") if n == name]
    if sites != [(scope, result, args)]:
        raise ValueError(f"unexpected {name} declaration")
    if scope == "host":
        types = args.removeprefix("self ")
        if (HOST.get(name) != (types.split(",") if types else [], result)
                or (name in HOST_RECEIVERS) != args.startswith("self ") or name in BUILTINS):
            raise ValueError(f"unexpected {name} signature")


def caller_lengths(program, functions):
    calls = call_counts(program)
    if calls["end_of"] != 2:
        raise ValueError("unexpected end_of callers")
    match functions.get("provide"):
        case ("function", "provide", ("params", ("exclusive", "self", "Compiler"),
                                     ("values", "result", "args", "names", "Bytes")),
              "Unit", ("block", method, ("mutable", "i", ("number", "0")), outer)):
            declare, local, inner = check_site(outer, "names", "i", "end", '" "')
            parameter, = check_site(inner, "args", "j", "next", '","')
            prefix = ("call", "starts_with", var("args"), ("number", "0"), ("string", '"self "'))
            offset = ("branch", var("method"), ("number", "5"), ("number", "0"))
            name = ("slice", "names", var("i"), var("end"))
            arg = ("slice", "args", var("j"), var("next"))
            if (method != ("bind", "method", prefix)
                    or declare != ("call", "declare", name, var("result"), var("method"))
                    or local != ("mutable", "j", offset)
                    or parameter != ("call", "parameter", arg)):
                raise ValueError("unsupported statements in provide")
        case _:
            raise ValueError("unsupported provide")

    signatures = prelude_signatures(functions)
    for name in ("core_services", "prelude", "host_services", "library_services"):
        if calls[name] != 1:
            raise ValueError(f"unexpected {name} callers")
    # Exclude the four forwarding calls checked in prelude_signatures.
    if len(signatures) != sum(calls[name] for name in (
            "provide", "service", "native", "library_native", "library_service")) - 4:
        raise ValueError("unexpected provide callers")
    helpers = [site for site in signatures if "contains" in site[3].split(" ")]
    if helpers != [("common", "Bool", "self Bytes,u8", "contains")]:
        raise ValueError("unexpected contains declaration")
    return [len(text) for _, _, args, names in signatures for text in (args, names)]


def checked_body(compiler, data):
    # --tree alone does no type checking. Require the same native compiler to
    # check the entire same byte string, including all other declarations.
    if not native(compiler, data, "--compiler"):
        raise ValueError("empty compiler output")
    program = ("start", *(tree(node, data) for node in declarations(compiler, data)))
    functions = {fn[1]: fn for fn in program[1:] if fn[0] == "function"}
    match functions.get("end_of"):
        case ("function", "end_of", ("params", ("values", "s", "Bytes"),
                                    ("values", "start", "usize"), ("values", "stop", "Bytes")),
              "usize", body):
            return body, caller_lengths(program, functions)
        case _:
            raise ValueError("missing or unsupported end_of signature")


class Proof:
    def __init__(self, bits):
        self.bits = bits
        self.maximum = 2**bits - 1
        self.solver = z3.SolverFor(LOGIC)
        self.solver.set(**OPTIONS)
        self.goals = []
        self.start, self.length, self.i, self.k = z3.Ints("start length i k")
        # One immutable input and stop set per invocation. Keep the predicate
        # arbitrary, including at positions well beyond any concrete test.
        self.hit = z3.Function("delimiter", z3.IntSort(), z3.BoolSort())

    def fits(self, n):
        return z3.And(0 <= n, n <= self.maximum)

    def satisfiable(self, name, *facts):
        status = self.solver.check(*facts)
        if status == z3.unknown:
            raise ValueError(f"{self.bits}-bit {name} unknown: {self.solver.reason_unknown()}")
        return status == z3.sat

    def prove(self, name, path, goal):
        if self.satisfiable(name, path, z3.Not(goal)):
            raise ValueError(f"{self.bits}-bit {name} counterexample: {self.solver.model()}")
        self.goals.append(name)

    def usize(self, node, path, i):
        match node:
            case ("variable", "start"):
                return self.start
            case ("variable", "i") if i is not None:
                return i
            case ("length", "s", "len"):
                return self.length
            case ("number", str(digits)) if digits.isascii() and digits.isdecimal():
                # An upgraded host compiler may accept a wider literal than
                # the target. Check before treating it as a mathematical integer.
                normal = digits.lstrip("0") or "0"
                bound = str(self.maximum)
                if (len(normal), normal) > (len(bound), bound):
                    raise ValueError(f"{self.bits}-bit usize literal out of range")
                return z3.IntVal(normal)
            case ("add" | "sub" as op, left, right):
                a, b = self.usize(left, path, i), self.usize(right, path, i)
                value = a + b if op == "add" else a - b
                self.prove(op + " fits usize", path, self.fits(value))
                return value
        raise ValueError(f"unsupported usize expression {node!r}")

    def boolean(self, node, path, i):
        match node:
            case ("both" | "either" as op, left, right):
                a = self.boolean(left, path, i)
                both = op == "both"
                b = self.boolean(right, z3.And(path, a if both else z3.Not(a)), i)
                return z3.And(a, b) if both else z3.Or(a, b)
            case ("negate", operand):
                return z3.Not(self.boolean(operand, path, i))
            case ("compare", left, op, right) if op in RELATIONS:
                return RELATIONS[op](self.usize(left, path, i), self.usize(right, path, i))
            case ("call", "contains", ("variable", "stop"), ("index", "s", offset)):
                pos = self.usize(offset, path, i)
                self.prove("s index in bounds", path, z3.And(0 <= pos, pos < self.length))
                return self.hit(pos)
            case ("yes" | "no" as value,):
                return z3.BoolVal(value == "yes")
        raise ValueError(f"unsupported Bool expression {node!r}")

    def scan(self, body):
        start, n, i, k = self.start, self.length, self.i, self.k
        entry = z3.And(0 <= start, start <= n, n <= self.maximum, self.fits(k))
        if not self.satisfiable("end_of entry", entry):
            raise ValueError("empty end_of domain")
        # k is arbitrary. The implication keeps the no-delimiter and empty
        # suffix cases in the domain of every safety and progress obligation.
        delimiter = z3.And(start <= k, k < n, self.hit(k))

        def invariant(pos):
            return z3.And(start <= pos, pos <= n, z3.Implies(delimiter, pos <= k))

        match body:
            case ("block", ("mutable", "i", init),
                  ("loop", test, measure, ("assign", "i", step)), result):
                self.prove("initial invariant", entry, invariant(self.usize(init, entry, None)))
                head = z3.And(entry, invariant(i))
                guard = self.boolean(test, head, i)
                entered = z3.And(head, guard)
                before = self.usize(measure, entered, i)
                updated = self.usize(step, entered, i)
                self.prove("inductive invariant", entered, invariant(updated))
                after = self.usize(measure, entered, updated)
                self.prove("measure decreases", entered, z3.And(0 <= after, after < before))
                exit_path = z3.And(head, z3.Not(guard))
                out = self.usize(result, exit_path, i)
            case ("block", *_):
                raise ValueError("unsupported end_of block")
            case _:
                # Also check a direct expression replacement, e.g. s.len.
                exit_path = entry
                out = self.usize(body, entry, None)
        self.prove("result in range", exit_path, z3.And(start <= out, out <= n))
        self.prove("delimiter or end", exit_path, z3.Or(out == n, self.hit(out)))
        self.prove("first delimiter", exit_path, z3.Implies(delimiter, out <= k))

    def caller(self, lengths):
        # Both call sites matched check_site. Their guards establish the
        # precondition, and the scan postcondition bounds the returned end.
        n, i, end = self.length, self.i, z3.Int("end")
        guard = z3.And(0 <= i, i < n, n < self.maximum)
        path = z3.And(guard, i <= end, end <= n)
        if not self.satisfiable("provide call", path):
            raise ValueError("empty provide domain")
        self.prove("provide call precondition", guard, z3.And(0 <= i, i <= n, self.fits(n)))
        before, after = n + 1 - i, n + 1 - (end + 1)
        self.prove("provide additions fit", path, z3.And(self.fits(n + 1), self.fits(end + 1)))
        self.prove("provide measures", path, z3.And(self.fits(before), self.fits(after), after < before))
        self.prove("prelude literal lengths", z3.BoolVal(True), z3.IntVal(max(lengths)) < self.maximum)
        # The last byte need not be a delimiter. In that case end can equal n.
        boundary = z3.And(n == self.maximum, i == n - 1, z3.Not(self.hit(i)), end == n)
        if not self.satisfiable("overflow boundary", boundary):
            raise ValueError("missing overflow witness")
        self.prove("overflow at maximum length", boundary,
                   z3.And(z3.Not(self.fits(n + 1)), z3.Not(self.fits(end + 1))))


def against(check, compiler, data):
    """Check the compiler source, or `data` instead, with a compiler that stays the same meanwhile."""
    data = compiler_source().encode() if data is None else data
    compiler = compiler_path(compiler)
    binary = sha256(compiler.read_bytes()).hexdigest()
    result = check(compiler, data)
    if sha256(compiler.read_bytes()).hexdigest() != binary:
        raise ValueError("compiler changed during check")
    return data, binary, result


def verify(data=None, compiler=DEFAULT_COMPILER):
    check_runtime()
    data, binary, (body, lengths) = against(checked_body, compiler, data)
    checks = {}
    for bits in WIDTHS:
        proof = Proof(bits)
        proof.scan(body)
        proof.caller(lengths)
        checks[bits] = {"usize_max": proof.maximum, "provide_max_length": proof.maximum - 1,
                        "goals": proof.goals}
    return {
        "proved": "end_of", "checks": checks, "longest_provide_input": max(lengths),
        "compiler_source_sha256": sha256(data).hexdigest(), "slopc_sha256": binary,
        "runtime_helpers_sha256": HELPERS,
        "solver": {"z3": z3.get_version_string(), "logic": LOGIC, **OPTIONS},
        "requires": "start <= s.len, valid immutable Bytes",
        "invariant": "start <= i <= s.len and i <= every delimiter position in [start, s.len)",
        "ensures": "index of first byte in stop at or after start, or s.len if absent",
        "assumes": ["native parser and type checker", "this translation and Z3",
                    "checked usize arithmetic and short-circuit logic",
                    "contains(stop,s[i]) is pure, total for valid reads and tests byte membership"],
        "unproved": ["C generation and runtime", "provide beyond the two loop arithmetic checks",
                     "the rest of the compiler"],
    }


def main():
    return run_compiler(verify, __doc__, errors=(RecursionError,),
                        compiler_help="native slopc executable (default: build/slopc)")


if __name__ == "__main__":
    sys.exit(main())
