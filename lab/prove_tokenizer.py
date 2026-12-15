"""Check next_token against the progress contract of bootstrap/input.h."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

import z3

from bootstrap.sources import BUILTINS, RECEIVERS, compiler_source
from lab import prove_scan as scan
from tools.focus import DEFAULT_COMPILER, ROOT, declarations, native


# Reviewed definitions from Bytes through equal, plus the caller's contract.
# These digests force review on drift. They do not verify the C implementation.
HELPERS = "cc80cbfeccf98fda2164bb8fe9e21db6efab0af44b26c9ba4607671940291e83"
SCAN_ONE = "894d290ccdbf9d1f98455867e502c36472f0e32f22e2a6dd69559f74fa7f7c94"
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
    helpers = runtime[runtime.index(b"typedef struct"):runtime.index(b"static inline size_t sl_widen")]
    if sha256(helpers).hexdigest() != HELPERS:
        raise ValueError("review changed runtime helpers")
    driver = (ROOT / "bootstrap/input.h").read_bytes().replace(b"\r\n", b"\n")
    if sha256(driver[driver.index(b"static Token scan_one"):]).hexdigest() != SCAN_ONE:
        raise ValueError("review changed scan_one contract")
    for name, args in PRIMITIVES.items():
        if BUILTINS.get(name) != (args, "Bool") or name not in RECEIVERS:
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
    common, extra = scan.prelude_signatures(functions.get("prelude"))
    reserved = kinds | PREDICATES.keys() | MINIMUM.keys()
    if any(reserved.intersection(names.split(" ")) for _, _, names in common + extra):
        raise ValueError("prelude shadows a tokenizer definition")
    for name, args in PRIMITIVES.items():
        sites = [(private, result, sig) for private, group in ((False, common), (True, extra))
                 for result, sig, names in group for n in names.split(" ") if n == name]
        if sites != [(False, "Bool", "self " + ",".join(args))]:
            raise ValueError(f"unexpected {name} declaration")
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
    compiler = Path(compiler).resolve()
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
        "runtime_helpers_sha256": HELPERS, "scan_one_sha256": SCAN_ONE,
        "solver": {"z3": z3.get_version_string(), "logic": scan.LOGIC, **scan.OPTIONS},
        "requires": "valid immutable Bytes, 0 <= i <= src.len <= usize.max",
        "invariant": "i < j <= src.len, with an arbitrary prior error flag in quoted",
        "ensures": "terminates safely with Eof(src.len) at i == src.len, otherwise non-Eof with i < end <= src.len",
        "assumes": ["native parser and type checker", "this translation and Z3",
                    "checked arithmetic, indexing, slicing and short-circuit evaluation",
                    "the prelude registers the declared helper signatures",
                    "byte membership, byte equality and prefix tests are pure and total",
                    "starts_with succeeds only if the entire literal prefix fits"],
        "unproved": ["token classification or exact token boundaries", "callers and full lexing",
                     "generated C, runtime and the rest of the compiler"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, default=DEFAULT_COMPILER)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(compiler=args.compiler), indent=2))
    except (ValueError, OSError, RecursionError, z3.Z3Exception) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
