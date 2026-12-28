"""Read selected Slop definitions with the native parser and check word expressions.

The translator uses 64-bit word indices. The proof rules consume the actual
expressions at each call site. An unexpected statement, operand or callee
requires review before a proof can be issued.
"""

from hashlib import sha256
import operator
from pathlib import Path
import tempfile

import z3

from bootstrap.sources import BUILTINS, compiler_path
from lab.prove_scan import reviewed_section
from tools.focus import declarations
from tools.ts import capacity


ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "tools/ts/translate/runtime.slop"
WORDS = ROOT / "bootstrap/collections.h"
SHARING = ROOT / "bootstrap/sharing.h"
DESCRIPTORS = ROOT / "bootstrap/descriptors.h"
ASSERT_HELPERS = "2ff89daf38bae0daffaba4a601f1e7244db6d9779fe323dec5a6085ce4fc650c"
WORD_HELPERS = "fe75a211daa4254e5eca2c52e71160adb9e5be54c3e5401514ad3d31426ca89f"
SHARING_HELPERS = "2b7dc0a8374c1158fea941ecfdeeab4e986af8570d2c1d9e681343d10b587cbe"
OPTIONS = {"rlimit": 3_000_000, "random_seed": 0}
BITS = 64
MASK = (1 << BITS)-1
MAX_WORDS = ((1 << (BITS-1))-1) // 8  # sl_word_heap on a 64-bit target
MAX_ROOM = 1 << 31
HALF = (1 << 32)-1


def word_digest(data):
    """Pin the reviewed storage representation, bounds checks and word accessors."""
    data = data.replace(b"\r\n", b"\n")
    word = reviewed_section(data, b"typedef struct {\n    size_t value;\n} SlWord;", b");")
    layout = reviewed_section(data, b"typedef struct SlWordHeap {", b"\n#endif\n\n")
    allocate = reviewed_section(data, b"static inline void *slop_zero_array(")
    # Both ways to keep the heap, up to the end of the function that writes.
    heap = reviewed_section(data, b"static inline WordHeap sl_word_heap(", b".value = value;\n}")
    return sha256(b"\0".join((word, layout, allocate, heap))).hexdigest()


def sharing_digest(data):
    """Pin how copies take parts of one heap, and how it gets back to the caller."""
    return sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def assertion_digest(core, search, runtime):
    """Pin the implementation that must stop before a failed allocation."""
    core = core.replace(b"\r\n", b"\n")
    search = search.replace(b"\r\n", b"\n")
    alias = reviewed_section(core, b"#define sl_core_require", b"\n")
    wrapper = reviewed_section(core, b"SL_LOCAL void sl_assert(bool v_ok, Bytes v_message) {")
    guard = reviewed_section(search, b"static inline void slop_require_bytes(")
    failure = reviewed_section(search, b"static _Noreturn void slop_fail_bytes(")
    # Both the full message and the allocation-free fallback must stop.
    runtime = runtime.replace(b"\r\n", b"\n")
    trap = reviewed_section(runtime, b"static inline _Noreturn void slop_fail_check(")
    stop = reviewed_section(runtime, b"static _Noreturn void slop_stop(")
    fallback = reviewed_section(runtime, b"static _Noreturn void slop_fail_check(")
    return sha256(b"\0".join((alias, wrapper, guard, failure, trap, stop, fallback))).hexdigest()


def check_words():
    expect(BUILTINS.get("assert"), (["Bool", "Bytes"], "Unit"))
    expect(BUILTINS.get("heap_len"), (["WordHeap"], "usize"))
    if assertion_digest((ROOT/"bootstrap/core.h").read_bytes(),
                        (ROOT/"bootstrap/byte_search.h").read_bytes(),
                        (ROOT/"bootstrap/runtime.h").read_bytes()) != ASSERT_HELPERS:
        raise ValueError("review changed assertion helpers")
    expect(BUILTINS.get("word_heap"), (["usize"], "WordHeap"))
    expect(BUILTINS.get("heap_get"), (["WordHeap", "usize"], "usize"))
    expect(BUILTINS.get("heap_set"), (["WordHeap", "usize", "usize"], "Unit"))
    if word_digest(WORDS.read_bytes()) != WORD_HELPERS:
        raise ValueError("review changed word storage helpers")
    expect(BUILTINS.get("heap_part"), (["WordHeap", "usize"], "usize"))
    expect(BUILTINS.get("heap_share"), (["WordHeap", "WordMap", "usize"], "Bool"))
    if sharing_digest(DESCRIPTORS.read_bytes() + SHARING.read_bytes()) != SHARING_HELPERS:
        raise ValueError("review changed operations that share a heap")


def expect(value, wanted):
    if value != wanted:
        raise ValueError(f"review Slop runtime, expected {str(wanted)[:100]}, got {str(value)[:100]}")


def parts(node, kind, count):
    if not isinstance(node, tuple) or node[0] != kind or len(node) != count+1:
        raise ValueError(f"review Slop runtime, expected {kind} with {count} children, got {str(node)[:120]}")
    return node[1:]


def call(node, name, arity):
    found, *args = parts(node, "call", arity+1)
    expect(found, name)
    return tuple(args)


def var(name):
    return ("variable", name)


def value(node, name, kind="bind"):
    slot, expression = parts(node, kind, 2)
    expect(slot, name)
    return expression


def loop(node, index, count):
    name, lo, hi, *body = parts(node, "range_loop", count+3)
    expect(name, index)
    return lo, hi, *body


def read(node):
    heap, address = call(node, "heap_get", 2)
    expect(heap, ("field", "self", "h"))
    return address


def write(node):
    heap, address, expression = call(node, "heap_set", 3)
    expect(heap, ("field", "self", "h"))
    return address, expression


def number(n):
    return "number", str(n)


def empty_return(statement):
    test, body = parts(statement, "branch", 2)
    expect(body, ("block", ("return", ("unit",))))
    return test


def offset_of(c, address, name, env):
    base, offset = parts(address, "add", 2)
    expect(base, var(name))
    return c.expr(offset, env)


class Runtime:
    def __init__(self, text, compiler=None):
        self.data = text
        self.compiler = compiler_path(compiler)
        self.nodes = {}
        self.used = set()
        self.bounds_import = self.offsets_import = None
        for node in declarations(self.compiler, text):
            if node.kind == "use" and capacity.tree(node, text) == ("use", ("path", "std", "bounds"), "fits_range"):
                self.bounds_import = node
            if node.kind == "use" and capacity.tree(node, text) == capacity.OFFSETS_IMPORT:
                self.offsets_import = node
            if node.kind in ("function", "record"):
                name = node.children[0].text(text)
                if name in self.nodes:
                    raise ValueError(f"duplicate runtime definition {name}")
                self.nodes[name] = node
        if not self.bounds_import:
            raise ValueError("runtime must use fits_range from std.bounds")
        if not self.offsets_import:
            raise ValueError("runtime must use std.offsets")
        expect(self.definition("G"), ("record", "G", ("field_decl", "h", "WordHeap"),
                                      ("field_decl", "names", "WordMap")))

    def definition(self, name):
        if name not in self.nodes:
            raise ValueError(f"missing runtime definition {name}")
        self.used.add(name)
        return capacity.tree(self.nodes[name], self.data)

    def body(self, name, params, result="usize", *, pure=False):
        """Match the complete signature. Slop inserts the G receiver at calls."""
        fn = self.definition(name)
        expected = [] if pure else [("values", "self", "G")]
        groups = [(*params.split(), "usize")] if isinstance(params, str) else params
        expected.extend(("values", *group) for group in groups)
        header = ("function", name, ("params", *expected), result)
        if pure:
            header += (("effects",),)
        expect(fn[:-1], header)
        return fn[-1]

    def excerpt(self):
        used = [self.offsets_import, self.bounds_import, *(n for name, n in self.nodes.items() if name in self.used)]
        return b"\n".join(self.data[n.start:n.end] for n in used)

    def compile(self, client):
        """Replay the standard module proofs against the exact C for this excerpt."""
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder)/"unit.slop"
            source.write_bytes(self.excerpt() + b"\n" + client)
            return capacity.prepare_imports(self.compiler, source)

    def check_unit(self):
        """Type-check the same selected bodies together without a test substitution."""
        code, report = self.compile(b"fn main()->Unit = ()\n")
        if not code:
            raise ValueError("empty runtime excerpt translation")
        return {"functions": sorted(self.used - {"G"}), "source_sha256": sha256(self.excerpt()).hexdigest(),
                "bounds_module_sha256": report["bounds_module_sha256"], "assertion_helpers_sha256": ASSERT_HELPERS}


def word(n):
    if not 0 <= n <= MASK:
        raise ValueError("word outside usize")
    return z3.BitVecVal(n, BITS)


def words(names):
    return z3.BitVecs(names, BITS)


def between(x, lo, hi):
    return z3.And(z3.UGE(x, lo), z3.ULT(x, hi))


def block(base, length, limit):
    """Allocated words past the 128-word runtime prefix, without wrapping."""
    return z3.And(z3.UGE(base, 128), z3.UGE(base+length, base), z3.ULE(base+length, limit))


def inside(at, base, length):
    return between(at, base, base+length)


class Checks:
    """Require a reachable premise and an independently discharged conclusion."""

    def __init__(self):
        self.goals = []
        self.safety = []

    def prove(self, name, guard, *claims, logic="QF_BV", witness=None):
        if not claims:
            raise ValueError("missing conclusion")
        if witness is None:
            solver = z3.SolverFor(logic)
            solver.set(**OPTIONS)
            solver.add(guard)
            answer = solver.check()
            if answer != z3.sat:
                raise ValueError(f"{name} requires a reachable case, got {answer}")
        else:
            # Finding a small solution under a machine-sized nonlinear
            # bound can exhaust the solver budget. Check one assignment
            # directly. It must satisfy the entire premise and must never
            # restrict the separate, universal counterexample search.
            sample = z3.substitute(guard, *((x, z3.IntVal(n)) for x, n in witness.items()))
            if not z3.is_true(z3.simplify(sample)):
                raise ValueError(f"{name} needs a valid reachability witness")
        # Start the refutation with the whole formula. In incremental mode
        # the bit-vector solver loses simplifications such as substituting
        # equal inputs before expanding a 64-bit multiplication.
        solver = z3.SolverFor(logic)
        solver.set(**OPTIONS)
        solver.add(guard, z3.Not(z3.And(*self.safety, *claims)))
        answer = solver.check()
        if answer != z3.unsat:
            detail = solver.model() if answer == z3.sat else solver.reason_unknown()
            raise ValueError(f"{name}: {answer}, {detail}")
        self.safety.clear()
        self.goals.append(name)

    def finish(self):
        if self.safety:
            raise ValueError("unchecked word operations")
        return self.goals

    def nat(self, node, env):
        """Evaluate usize address arithmetic as exact nonnegative integers.

        Callers bound the inputs. Check each intermediate too, before
        reasoning about the result of a product or a pair of additions.
        """
        if node in env:
            return env[node]
        match node:
            case ("variable", name) if name in env:
                return env[name]
            case ("number", token) if token.isdecimal() and int(token) <= MASK:
                return z3.IntVal(int(token))
            case ("compare", a, op, b) if op in ("<", ">", "<=", ">=", "==", "!="):
                action = {"<": operator.lt, ">": operator.gt, "<=": operator.le, ">=": operator.ge,
                          "==": operator.eq, "!=": operator.ne}[op]
                return action(self.nat(a, env), self.nat(b, env))
            case ("branch", test, a, b):
                return z3.If(self.nat(test, env), self.nat(a, env), self.nat(b, env))
            case ("add", a, b):
                result = self.nat(a, env) + self.nat(b, env)
            case ("sub", a, b):
                result = self.nat(a, env) - self.nat(b, env)
            case ("binary", a, "*", b):
                result = self.nat(a, env) * self.nat(b, env)
            case ("binary", a, "/", ("number", token)) if token.isdecimal() and 0 < int(token) <= MASK:
                result = self.nat(a, env) / int(token)
            case _:
                raise ValueError(f"review Slop address expression {str(node)[:120]}")
        self.safety.append(z3.And(result >= 0, result <= MASK))
        return result

    def expr(self, node, env):
        # Only explicitly supplied bindings can replace a read or a
        # checked helper result. Arithmetic uses unsigned native words.
        if node in env:
            return env[node]
        match node:
            case ("variable", name) if name in env:
                return env[name]
            case ("number", token) if token.isdecimal():
                return word(int(token))
            case ("yes",) | ("no",):
                return z3.BoolVal(node[0] == "yes")
            case ("complement", arg):
                return ~self.expr(arg, env)
            case ("both", a, b):
                return z3.And(self.expr(a, env), self.expr(b, env))
            case ("either", a, b):
                return z3.Or(self.expr(a, env), self.expr(b, env))
            case ("branch", test, a, b):
                return z3.If(self.expr(test, env), self.expr(a, env), self.expr(b, env))
            case ("add", a, b):
                x, y = self.expr(a, env), self.expr(b, env)
                self.safety.append(z3.UGE(x+y, x))
                return x+y
            case ("sub", a, b):
                x, y = self.expr(a, env), self.expr(b, env)
                self.safety.append(z3.UGE(x, y))
                return x-y
            case ("compare", a, op, b) | ("binary", a, op, b):
                x, y = self.expr(a, env), self.expr(b, env)
                if op in ("<<", ">>"):
                    self.safety.append(z3.ULT(y, BITS))
                if op in ("/", "%"):
                    self.safety.append(y != 0)
                if op == "*":
                    self.safety.append(z3.BVMulNoOverflow(x, y, False))
                action = {"<": z3.ULT, ">": z3.UGT, "<=": z3.ULE, ">=": z3.UGE,
                          "==": operator.eq, "!=": operator.ne, "&": operator.and_,
                          "|": operator.or_, "^": operator.xor, "<<": operator.lshift,
                          ">>": z3.LShR, "/": z3.UDiv, "%": z3.URem, "*": operator.mul,
                          "*%": operator.mul}.get(op)
                if action:
                    return action(x, y)
        raise ValueError(f"review Slop word expression {str(node)[:120]}")
