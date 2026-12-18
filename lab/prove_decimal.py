"""Check fits and decimal in the native compiler's own source."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

import z3

from bootstrap.sources import BUILTINS, HOST, HOST_RECEIVERS, compiler_source
from lab import prove_scan as scan
from tools.focus import DEFAULT_COMPILER, ROOT, declarations, native


# Reviewed definitions of Bytes, checked arithmetic, indexing and slicing,
# followed by a separate digest for the output buffer. These detect drift only.
HELPERS = "aaa473aedc2710bec9c37816737e69100633c3b53b6d893d8b9e2840398336f6"
BUFFER = "1aa1e753dde9ff2de45cd0fb1081b4def4e0974e18ee01f69d9c8cd9ed5b1fe3"


def check_runtime():
    runtime = (ROOT / "bootstrap/runtime.h").read_bytes().replace(b"\r\n", b"\n")
    helpers = runtime[runtime.index(b"typedef struct"):runtime.index(b"static inline bool sl_contains")]
    if sha256(helpers).hexdigest() != HELPERS:
        raise ValueError("review changed runtime helpers")
    collections = (ROOT / "bootstrap/collections.h").read_bytes().replace(b"\r\n", b"\n")
    writer = (scan.reviewed_section(collections, b"typedef struct SlBuffer", b"} *Buffer;")
              + scan.reviewed_section(collections, b"static void *slop_grow_array(")
              + scan.reviewed_section(collections, b"static inline void sl_buf_append("))
    if sha256(writer).hexdigest() != BUFFER:
        raise ValueError("review changed buffer helpers")
    if BUILTINS.get("buf_append") != (["Buffer", "Bytes"], "Unit") or "buf_append" in HOST_RECEIVERS:
        raise ValueError("unexpected buf_append signature")
    if "write" in BUILTINS or "write" in HOST or "write" in HOST_RECEIVERS:
        raise ValueError("unexpected write primitive")


def checked_bodies(compiler, data):
    # --tree alone does not type check the input. Run both modes on the same
    # bytes and keep exact child counts and leaf spellings for the translation.
    if not native(compiler, data, "--compiler"):
        raise ValueError("empty compiler output")
    functions, state = {}, ()
    for node in declarations(compiler, data):
        if node.kind == "function":
            name = node.children[0].text(data)
            if name in ("fits", "decimal", "write", "compile", "core_mode", "core_services",
                        "prelude", "has_request", "host_services", "service", "native",
                        "library_native", "library_key", "library_services", "dispatch_request"):
                functions[name] = scan.tree(node, data)
        elif node.kind == "record" and node.children[0].text(data) == "CompilerState":
            state = scan.tree(node, data)
    match functions.get("fits"):
        case ("function", "fits", ("params", ("values", "digits", "bound", "Bytes")), "Bool", fits):
            pass
        case _:
            raise ValueError("missing or unsupported fits signature")
    match functions.get("decimal"):
        case ("function", "decimal", ("params", ("exclusive", "self", "Compiler"),
                                     ("values", "s", "Bytes")), "Unit", decimal):
            pass
        case _:
            raise ValueError("missing or unsupported decimal signature")
    # Only the legacy compiler registers write. The live host must call this
    # Slop definition, with the actual output field and unmodified text.
    if ("field_decl", "output", "Buffer") not in state:
        raise ValueError("missing CompilerState output buffer")
    if functions.get("write") != (
            "function", "write", ("params", ("exclusive", "self", "Compiler"), ("values", "text", "Bytes")),
            "Unit", ("call", "buf_append", ("field", "self", "output"), scan.var("text"))):
        raise ValueError("unsupported write definition")
    signatures = scan.prelude_signatures(functions)
    scan.check_registration(signatures, "write", "legacy", "Unit", "self mut Compiler,Bytes")
    scan.check_registration(signatures, "buf_append", "common", "Unit", "Buffer,Bytes")
    return {"fits": fits, "decimal": decimal}


class Proof(scan.Proof):
    """Use the scan checker's solver, checked arithmetic and short-circuit rules."""

    def __init__(self, bits, function):
        super().__init__(bits)
        self.function = self.phase = function
        self.source = "digits" if function == "fits" else "s"
        self.lengths = {self.source: self.length}
        if function == "fits":
            self.lengths["bound"] = z3.Int("bound_length")
        self.bytes = {name: z3.Function(name, z3.IntSort(), z3.IntSort()) for name in self.lengths}

    def digit(self, name, pos):
        # Extend each immutable input to a total function. Projecting arbitrary
        # integers onto ASCII digits can represent every valid input, including
        # at usize.max lengths. Source reads still require separate bounds proofs.
        value = self.bytes[name](pos)
        return z3.If(z3.And(48 <= value, value <= 57), value, 48)

    def prove(self, name, path, goal):
        super().prove(f"{self.phase} {name}", path, goal)

    def usize(self, node, path, env):
        match node:
            case ("variable", name) if name in env:
                return env[name]
            case ("length", name, "len") if name in self.lengths:
                return self.lengths[name]
            case ("number", _) | ("add" | "sub", _, _):
                return super().usize(node, path, env)
        raise ValueError(f"unsupported usize expression {node!r}")

    def byte(self, node, path, env):
        match node:
            case ("index", name, offset) if name in self.lengths:
                pos = self.usize(offset, path, env)
                self.prove(f"{name} index in bounds", path, z3.And(0 <= pos, pos < self.lengths[name]))
                return self.digit(name, pos)
            case ("number", _):
                value = self.usize(node, path, env)
                if value.as_long() <= 255:
                    return value
        raise ValueError(f"unsupported byte expression {node!r}")

    def boolean(self, node, path, env):
        match node:
            case ("compare", left, op, right) if op in scan.RELATIONS:
                if left[0] == "index" or right[0] == "index":
                    return scan.RELATIONS[op](self.byte(left, path, env), self.byte(right, path, env))
                return super().boolean(node, path, env)
            case ("both" | "either", _, _) | ("negate", _) | ("yes" | "no",):
                return super().boolean(node, path, env)
        raise ValueError(f"unsupported Bool expression {node!r}")

    def loop(self, path, env, name, init, loop, invariant):
        match loop:
            case ("loop", guard, measure, ("assign", target, step)) if target == name:
                pass
            case _:
                raise ValueError(f"unsupported {self.phase} loop")
        self.prove("initial invariant", path, invariant(self.usize(init, path, env)))
        index = z3.Int(name)
        head = z3.And(path, invariant(index))
        current = {**env, name: index}
        test = self.boolean(guard, head, current)
        entered = z3.And(head, test)
        before = self.usize(measure, entered, current)
        updated = self.usize(step, entered, current)
        self.prove("inductive invariant", entered, invariant(updated))
        after = self.usize(measure, entered, {**env, name: updated})
        self.prove("measure decreases", entered, z3.And(0 <= after, after < before))
        return z3.And(head, z3.Not(test)), current

    def normalize(self, init, loop, name):
        n, k = self.length, self.k
        domain = z3.And(1 <= n, self.fits(n), self.fits(k))
        if self.function == "fits":
            m = self.lengths["bound"]
            domain = z3.And(domain, 1 <= m, self.fits(m), z3.Or(m == 1, self.digit("bound", 0) != 48))
        if not self.satisfiable(f"{self.function} entry", domain):
            raise ValueError(f"empty {self.function} domain")

        # k is arbitrary and never appears in either program. Induction rules
        # out a skipped nonzero at *any* position, even in a very long prefix.
        def invariant(pos):
            return z3.And(0 <= pos, pos < n, z3.Implies(k < pos, self.digit(self.source, k) == 48))

        self.phase = self.function + " zero scan"
        path, env = self.loop(domain, {}, name, init, loop, invariant)
        start = env[name]
        self.prove("canonical nonempty suffix", path,
                   z3.And(start < n, z3.Or(n - start == 1, self.digit(self.source, start) != 48)))
        return path, env

    def check_decimal(self, body):
        match body:
            case ("block", ("mutable", "i", init), loop,
                  ("call", "write", ("string", '"((size_t)"')),
                  ("call", "write", ("slice", "s", lo, hi)),
                  ("call", "write", ("string", '")"'))):
                path, env = self.normalize(init, loop, "i")
            case _:
                raise ValueError("unsupported decimal block or write sequence")
        self.phase = "decimal output"
        first = self.usize(lo, path, env)
        end = self.usize(hi, path, env)
        self.prove("slice in bounds", path, z3.And(0 <= first, first <= end, end <= self.length))
        self.prove("complete normalized suffix", path, z3.And(first == env["i"], end == self.length))

    def check_fits(self, body):
        match body:
            case ("block", ("mutable", "start", init), zeros, ("bind", "length", length),
                  ("mutable", "i", first), compare, result):
                path, env = self.normalize(init, zeros, "start")
            case _:
                raise ValueError("unsupported fits block")
        self.phase = "fits comparison"
        start, k = env["start"], self.k
        size, m = self.usize(length, path, env), self.lengths["bound"]
        self.prove("normalized length", path, size == self.length - start)

        def equal(j):
            return self.digit("digits", start + j) == self.digit("bound", j)

        def invariant(pos):
            return z3.And(0 <= pos, pos <= size, pos <= m, z3.Implies(k < pos, equal(k)))

        path, env = self.loop(path, {**env, "length": size}, "i", first, compare, invariant)
        i = env["i"]
        # The invariant excludes every earlier difference. The negated guard
        # must give an actual difference here unless one input is exhausted.
        self.prove("first difference or end", path, z3.Or(i == size, i == m, z3.Not(equal(i))))
        self.phase = "fits result"
        out = self.boolean(result, path, env)
        self.prove("shorter fits", z3.And(path, size < m), out)
        self.prove("longer rejected", z3.And(path, size > m), z3.Not(out))
        self.prove("equal fits", z3.And(path, size == m, i == size), out)
        self.prove("first different digit decides", z3.And(path, size == m, i < size),
                   out == (self.digit("digits", start + i) < self.digit("bound", i)))


def verify(data=None, compiler=DEFAULT_COMPILER):
    check_runtime()
    data = compiler_source().encode() if data is None else data
    compiler = Path(compiler).resolve()
    binary = sha256(compiler.read_bytes()).hexdigest()
    bodies = checked_bodies(compiler, data)
    if sha256(compiler.read_bytes()).hexdigest() != binary:
        raise ValueError("compiler changed during check")
    checks = {}
    for bits in scan.WIDTHS:
        fits, decimal = Proof(bits, "fits"), Proof(bits, "decimal")
        fits.check_fits(bodies["fits"])
        decimal.check_decimal(bodies["decimal"])
        checks[bits] = {"usize_max": fits.maximum, "fits": fits.goals, "decimal": decimal.goals}
    return {
        "proved": ["fits", "decimal"], "checks": checks,
        "compiler_source_sha256": sha256(data).hexdigest(), "slopc_sha256": binary,
        "runtime_helpers_sha256": HELPERS, "buffer_helpers_sha256": BUFFER,
        "solver": {"z3": z3.get_version_string(), "logic": scan.LOGIC, **scan.OPTIONS},
        "requires": ["valid immutable nonempty ASCII digit slices with lengths through usize.max",
                     "bound has no leading zero unless it is the single digit 0"],
        "invariants": ["the cursor stays inside the input and every skipped byte is zero",
                       "the comparison cursor stays within both lengths and all earlier digits match"],
        "ensures": {
            "fits": "true exactly when the normalized digits are shorter than bound or of equal "
                    "length and lexicographically <= bound",
            "decimal": "writes ((size_t)D) where D removes leading zeros and keeps one zero for zero",
        },
        "assumes": ["native parser and type checker", "this translation and Z3",
                    "checked usize arithmetic, byte reads, half-open slices and short-circuit logic",
                    "the prelude registers the declared helper signatures",
                    "buf_append successfully appends its argument and preserves input bytes"],
        "unproved": ["caller preconditions and literal limits", "output buffer growth and allocation",
                     "C interpretation, code generation, runtime and the rest of the compiler"],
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
