"""Check next_token against the Slop parser's scan_one progress contract."""

import argparse
from hashlib import sha256
import json
import re
import sys

import z3

from bootstrap.sources import BUILTINS, HOST_RECEIVERS, compiler_path, compiler_source
from lab import prove_scan as scan
from tools.focus import DEFAULT_COMPILER, ROOT, declarations, native


# Reviewed definitions from Bytes through equal, the unchecked read and the
# parser's C helpers. These digests force review on drift. They do not verify
# the C implementation.
HELPERS = "7f00725c970efecdfaf78d31e947001739d08efec3e48f2617c7082bc54700a0"
HOST_HELPERS = "7cc669b43665e023abb1745b35390f6d1f0306ac5376fc404515c2f8afc5247a"
PRIMITIVES = {"contains": ["Bytes", "u8"], "starts_with": ["Bytes", "usize", "Bytes"]}
PREDICATES = {"letter": ("c", "u8"), "digit": ("c", "u8"),
              "keyword": ("w", "Bytes"), "pair": ("a", "b", "u8")}
# Minimum remaining bytes for each routine, in callee-first order. A call may
# only reuse an established contract on the same src at i or a later offset.
MINIMUM = {"word": 1, "has_exponent": 1, "exponent": 1, "fraction": 1,
           "number": 1, "space": 1, "comment": 2, "quoted": 1,
           "invalid": 1, "symbol": 1, "scan": 1, "next_token": 0}


def check_runtime():
    runtime = (ROOT / "bootstrap/runtime.h").read_bytes().replace(b"\r\n", b"\n")
    helpers = (scan.reviewed_bytes(runtime, b"static inline size_t sl_widen(")
               + scan.reviewed_section(runtime, b"#ifdef SLOP_KEEP_CHECKS\n#define SL_AT_PROVEN(", b"#endif"))
    if sha256(helpers).hexdigest() != HELPERS:
        raise ValueError("review changed runtime helpers")
    host = (ROOT / "bootstrap/host.h").read_bytes().replace(b"\r\n", b"\n")
    # This helper is intentionally pinned to one complete line. Reject a
    # longer definition even if its first closing brace looks familiar.
    end = scan.reviewed_section(host, b"static inline size_t sl_token_end(", b"\n")[:-1]
    if end != b"static inline size_t sl_token_end(Token token) { return token.end; }":
        raise ValueError("review changed parser host helpers")
    bridge = (scan.reviewed_section(host, b"static inline Bytes sl_token_tag(")
              + end
              + scan.reviewed_section(host, b"static inline void sl_ensure("))
    if sha256(bridge).hexdigest() != HOST_HELPERS:
        raise ValueError("review changed parser host helpers")
    for name, args in PRIMITIVES.items():
        if BUILTINS.get(name) != (args, "Bool") or name not in HOST_RECEIVERS:
            raise ValueError(f"unexpected {name} signature")


def literal_size(text):
    # Native strings accept only \" \\ \n \r \t escapes. Decode those before
    # counting bytes, e.g. "\r\n" provides two bytes of lookahead, not four.
    if not re.fullmatch(r'"(?:[^"\\]|\\["\\nrt])*"', text):
        raise ValueError("unsupported tokenizer string literal")
    size = len(json.loads(text, strict=False).encode("utf-8"))
    if size >= 2 ** min(scan.WIDTHS):
        raise ValueError("string literal exceeds target width")
    return size


def check_predicate(node, params):
    """Only total, non-recursive predicates may have their truth value abstracted."""
    match node:
        case ("either" | "both", left, right):
            check_predicate(left, params)
            check_predicate(right, params)
        case ("call", "contains", ("string", str(text)), ("variable", name)) \
                if params[-1] == "u8" and name in params[:-1]:
            literal_size(text)
        case ("compare", ("variable", "w"), "==", ("string", str(text))) if params == ("w", "Bytes"):
            literal_size(text)
        case ("compare", ("variable", "a"), "==", ("variable", "b")) if params == ("a", "b", "u8"):
            pass
        case _:
            raise ValueError(f"unsupported tokenizer predicate {node!r}")


def check_scan_one(fn, record):
    """Tie the span obligations to the guard and value returned to the parser."""
    if record != ("record", "Lookahead", ("field_decl", "start", "usize"), ("field_decl", "kind", "Bytes"),
                  ("field_decl", "end", "usize"), ("field_decl", "newline", "Bool")):
        raise ValueError("review changed Lookahead layout")
    src, start, newline, token, tag, end = map(scan.var, ("src", "start", "newline", "token", "tag", "end"))
    length, eof = ("length", "src", "len"), ("string", '"Eof"')
    at_end = ("both", ("compare", end, "==", length), ("compare", tag, "==", eof))
    span = ("both", ("compare", start, "<", end), ("compare", end, "<=", length))
    advances = ("both", span, ("compare", tag, "!=", eof))
    params = ("params", ("values", "src", "Bytes"), ("values", "start", "usize"), ("values", "newline", "Bool"))
    body = ("block",
            ("bind", "token", ("call", "next_token", src, start)),
            ("bind", "tag", ("call", "token_tag", token)),
            ("bind", "end", ("call", "token_end", token)),
            ("branch", ("compare", start, "==", length),
             ("call", "ensure", at_end, ("string", '"missing EOF"')),
             ("call", "ensure", advances, ("string", '"invalid token span"'))),
            ("call", "Lookahead", start, tag, end, newline))
    if fn != ("function", "scan_one", params, "Lookahead", body):
        raise ValueError("review changed scan_one contract")


def checked_bodies(compiler, data):
    if not native(compiler, data, "--compiler"):
        raise ValueError("empty compiler output")
    program = [scan.tree(node, data) for node in declarations(compiler, data)]
    if not program or program[0][:2] != ("tags", "Token"):
        raise ValueError("missing Token declaration")
    kinds = set()
    for variant in program[0][2:]:
        match variant:
            case ("variant", str(kind), "usize") if kind not in kinds:
                kinds.add(kind)
            case _:
                raise ValueError("unsupported Token variant")
    if "Eof" not in kinds:
        raise ValueError("missing Eof variant")

    functions = {fn[1]: fn for fn in program if fn[0] == "function"}
    records = {r[1]: r for r in program if r[0] == "record"}
    if "CompilerState" not in records:
        raise ValueError("missing CompilerState declaration")
    check_scan_one(functions.get("scan_one"), records.get("Lookahead"))
    signatures = scan.prelude_signatures(functions)
    reserved = kinds | PREDICATES.keys() | MINIMUM.keys() | {"scan_one", "Lookahead"}
    if any(reserved.intersection(names.split(" ")) for _, _, _, names in signatures):
        raise ValueError("prelude shadows a tokenizer definition")
    for name, args in PRIMITIVES.items():
        scan.check_registration(signatures, name, "common", "Bool", "self " + ",".join(args))
    scan.check_registration(signatures, "token_tag", "host", "Bytes", "Token")
    scan.check_registration(signatures, "token_end", "host", "usize", "Token")
    scan.check_registration(signatures, "ensure", "host", "Unit", "Bool,Bytes")
    for name, params in PREDICATES.items():
        fn = functions.get(name)
        if not fn or len(fn) != 5 or fn[2:4] != (("params", ("values", *params)), "Bool"):
            raise ValueError(f"unsupported {name} signature")
        check_predicate(fn[4], params)
    bodies = {}
    for name in MINIMUM:
        params = ("params", ("values", "src", "Bytes"), ("values", "i", "usize"))
        if name == "scan":
            params += (("values", "c", "u8"),)
        fn = functions.get(name)
        result = "Bool" if name == "has_exponent" else "Token"
        if not fn or len(fn) != 5 or fn[2:4] != (params, result):
            raise ValueError(f"unsupported {name} signature")
        bodies[name] = fn[4]
    return kinds, bodies


class Progress(scan.Proof):
    """Prove safety for *all* outcomes of the byte and keyword tests."""

    def __init__(self, bits):
        super().__init__(bits)
        self.function = "next_token"

    def prove(self, name, path, goal):
        super().prove(f"{self.function} {name}", path, goal)

    def usize(self, node, path, env):
        match node:
            case ("variable", "i"):
                return self.start
            case ("variable", "j") if "j" in env:
                return env["j"]
            case ("length", "src", "len"):
                return self.length
            case ("number", _) | ("add" | "sub", _, _):
                return super().usize(node, path, env)
            case ("branch", test, yes, no):
                cond = self.boolean(test, path, env)
                return z3.If(cond, self.usize(yes, z3.And(path, cond), env),
                             self.usize(no, z3.And(path, z3.Not(cond)), env))
        raise ValueError(f"unsupported usize expression {node!r}")

    def byte(self, node, path, env):
        match node:
            case ("variable", "c") if self.function == "scan":
                return
            case ("index", "src", offset):
                pos = self.usize(offset, path, env)
                self.prove("src index in bounds", path, z3.And(0 <= pos, pos < self.length))
                return
            case ("number", _) if self.usize(node, path, env).as_long() <= 255:
                return
        raise ValueError(f"unsupported byte expression {node!r}")

    def precondition(self, name, offset, path, env):
        pos = self.usize(offset, path, env)
        # A token advancing beyond pos also advances beyond the original i.
        self.prove(f"{name} precondition", path,
                   z3.And(self.start <= pos, pos + MINIMUM[name] <= self.length))

    def boolean(self, node, path, env):
        match node:
            case ("variable", "bad" | "escape" as name) if name in env:
                return env[name]
            case ("compare", left, op, right) if op in scan.RELATIONS:
                if left[0] != "index" and right[0] != "index":
                    return super().boolean(node, path, env)
                self.byte(left, path, env)
                self.byte(right, path, env)
            case ("both" | "either", _, _) | ("negate", _) | ("yes" | "no",):
                return super().boolean(node, path, env)
            case ("call", "contains", ("string", str(text)), byte):
                literal_size(text)
                self.byte(byte, path, env)
            case ("call", "letter" | "digit", arg):
                self.byte(arg, path, env)
            case ("call", "has_exponent", ("variable", "src"), offset) if "has_exponent" in self.established:
                self.precondition("has_exponent", offset, path, env)
            case ("call", "pair", a, b):
                self.byte(a, path, env)
                self.byte(b, path, env)
            case ("call", "keyword", ("slice", "src", first, end)):
                lo, hi = self.usize(first, path, env), self.usize(end, path, env)
                self.prove("src slice in bounds", path, z3.And(0 <= lo, lo <= hi, hi <= self.length))
            case ("call", "starts_with", ("variable", "src"), offset, ("string", str(text))):
                pos = self.usize(offset, path, env)
                # Only the true implication is needed. This is a mathematical
                # bound, not a machine addition executed by starts_with.
                return z3.And(pos + literal_size(text) <= self.length, z3.FreshBool("prefix"))
            case _:
                raise ValueError(f"unsupported Bool expression {node!r}")
        return z3.FreshBool("predicate")

    def loop(self, block, path):
        match block:
            case ("block", ("mutable", "j", init), *flags, ("loop", guard, measure, *steps), result):
                pass
            case _:
                raise ValueError("unsupported tokenizer block")

        def invariant(j):
            return z3.And(self.start < j, j <= self.length)

        initial = self.usize(init, path, {})
        self.prove("initial invariant", path, invariant(initial))
        current = {"j": z3.Int("j")}
        if flags:
            match flags:
                case [("mutable", "bad", initial_bad)]:
                    self.boolean(initial_bad, path, {"j": initial})
                    # No assumption about how prior iterations set this flag.
                    current["bad"] = z3.FreshBool("bad")
                case _:
                    raise ValueError("unsupported tokenizer loop state")
        head = z3.And(path, invariant(current["j"]))
        test = self.boolean(guard, head, current)
        entered = z3.And(head, test)
        before = self.usize(measure, entered, current)
        updated = current.copy()
        match steps:
            case [("assign", "j", step)]:
                pass
            case [("bind", "escape", escape), ("assign", "bad", bad), ("assign", "j", step)] if flags:
                updated["escape"] = self.boolean(escape, entered, updated)
                updated["bad"] = self.boolean(bad, entered, updated)
            case _:
                raise ValueError("unsupported tokenizer loop steps")
        updated["j"] = self.usize(step, entered, updated)
        self.prove("inductive invariant", entered, invariant(updated["j"]))
        after = self.usize(measure, entered, updated)
        self.prove("measure decreases", entered, z3.And(0 <= after, after < before))
        self.result(result, z3.And(head, z3.Not(test)), current)

    def result(self, node, path, env):
        match node:
            case ("branch", test, yes, no):
                cond = self.boolean(test, path, env)
                self.result(yes, z3.And(path, cond), env)
                self.result(no, z3.And(path, z3.Not(cond)), env)
            case ("call", name, end) if name in self.kinds:
                pos = self.usize(end, path, env)
                goal = (z3.And(self.start == self.length, pos == self.length) if name == "Eof"
                        else z3.And(self.start < pos, pos <= self.length))
                self.prove(f"{name} span", path, goal)
            case ("call", name, ("variable", "src"), offset, *args) \
                    if name in self.established and name != "has_exponent":
                if name == "scan" and len(args) == 1:
                    self.byte(args[0], path, env)
                elif name == "scan" or args:
                    raise ValueError(f"unsupported {name} call")
                self.precondition(name, offset, path, env)
            case _:
                raise ValueError(f"unsupported token result {node!r}")

    def check(self, kinds, bodies):
        self.established = set()
        self.kinds = kinds
        for name, minimum in MINIMUM.items():
            self.function = name
            entry = z3.And(0 <= self.start, self.start + minimum <= self.length, self.fits(self.length))
            if not self.satisfiable(name, entry, self.length == self.maximum,
                                    self.start == self.maximum - minimum):
                raise ValueError(f"empty {name} boundary")
            body = bodies[name]
            if name == "has_exponent":
                # Prove the lookahead safe before abstracting its truth at calls.
                self.boolean(body, entry, {})
            elif body[0] == "block":
                self.loop(body, entry)
            else:
                self.result(body, entry, {})
            self.established.add(name)


def verify(data=None, compiler=DEFAULT_COMPILER):
    check_runtime()
    data = compiler_source().encode() if data is None else data
    compiler = compiler_path(compiler)
    binary = sha256(compiler.read_bytes()).hexdigest()
    kinds, bodies = checked_bodies(compiler, data)
    if sha256(compiler.read_bytes()).hexdigest() != binary:
        raise ValueError("compiler changed during check")
    checks = {}
    for bits in scan.WIDTHS:
        proof = Progress(bits)
        proof.check(kinds, bodies)
        checks[bits] = {"usize_max": proof.maximum, "goals": proof.goals}
    return {
        "proved": "next_token", "checks": checks,
        "compiler_source_sha256": sha256(data).hexdigest(), "slopc_sha256": binary,
        "runtime_helpers_sha256": HELPERS, "host_helpers_sha256": HOST_HELPERS,
        "solver": {"z3": z3.get_version_string(), "logic": scan.LOGIC, **scan.OPTIONS},
        "requires": "valid immutable Bytes, 0 <= i <= src.len <= usize.max",
        "invariant": "i < j <= src.len, with an arbitrary prior error flag in quoted",
        "ensures": "terminates safely with Eof(src.len) at i == src.len, otherwise non-Eof with i < end <= src.len",
        "assumes": ["native parser and type checker", "this translation and Z3",
                    "checked arithmetic, indexing, slicing and short-circuit evaluation",
                    "the prelude registers the declared helper signatures",
                    "token_tag and token_end expose the token's kind and end, and ensure rejects false",
                    "byte membership, byte equality and prefix tests are pure and total",
                    "starts_with succeeds only if the entire literal prefix fits"],
        "unproved": ["token classification or exact token boundaries", "callers and full lexing",
                     "generated C, runtime and the rest of the compiler"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler")
    args = parser.parse_args()
    try:
        print(json.dumps(verify(compiler=args.compiler), indent=2))
    except (ValueError, OSError, RecursionError, z3.Z3Exception) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
