"""Check the compiler's narrow range-index successor rule for both operand orders."""

import argparse
import json
import sys
from collections import Counter
from hashlib import sha256

import z3

from bootstrap.sources import compiler_path, compiler_source
from lab import prove_scan as scan
from lab.proof_kinds import kind_is, node_is, type_is
from lab.prove_bounds import (
    check_bindings,
    check_loans,
    equals,
    expression_cases,
    host_functions,
    nodes,
    range_guard,
)
from tools.focus import DEFAULT_COMPILER, ROOT, native

# Checked add and the two expansions of SL_NEXT_PROVEN, with LF endings.
HELPERS = "a202e51c882f9949ad414f8869b40cc7de3ba864bc73f2c7eba0f7fe8ff1b06a"
ID, INDEX, CURSOR, LITERAL = map(scan.var, ("id", "index", "cursor", "one"))
ZERO, ONE = ("number", "0"), ("number", "1")
LEFT, RIGHT = ("call", "child", ID, ZERO), ("call", "child", ID, ONE)


def check_runtime():
    data = (ROOT / "bootstrap/runtime.h").read_bytes().replace(b"\r\n", b"\n")
    add = scan.reviewed_section(data, b"static inline size_t add(")
    start = data.rindex(b"#ifdef SLOP_KEEP_CHECKS", 0, data.index(b"#define SL_NEXT_PROVEN("))
    macro = data[start:data.index(b"#endif", start) + 6]
    if sha256(add + macro).hexdigest() != HELPERS or data.count(b"SL_NEXT_PROVEN") != 2:
        raise ValueError("review changed successor helpers")


def check_context(functions):
    # Reuse the AST checks for reassignment and shadowing. No byte-range
    # proof result or assumption about the upper bound's spelling is needed.
    check_bindings(functions)
    kind = scan.var("k")
    is_range = kind_is(kind, "range_loop")
    tag = ("bind", "k", ("call", "node_kind", ID))
    check_loans(functions)
    checked, emitted = expression_cases(functions)
    # The traversal carries the concrete function ID. Its return type is
    # available even when a generic argument needs to be checked before its
    # siblings. Require the same ID at every recursive step.
    visit = ("call", "locate_exits", ("call", "child", ID, scan.var("i")),
             scan.var("nested"), scan.var("fn_id"))
    if ("call", "locate_exits", scan.var("body"), ZERO, ID) not in nodes(functions["inspect"]):
        raise ValueError("unsupported function traversal")
    match functions["locate_exits"][-1]:
        case ("block", binding, ("branch", inline, ("unit",), ("branch", jumps, _, ("block", *_, hook, _, loop)))):
            if (binding != tag or inline != ("either", kind_is(kind, "lambda"), ("call", "proof_only", kind))
                    or jumps != ("either", kind_is(kind, "break"), kind_is(kind, "continue"))
                    or hook != ("branch", is_range, ("block", ("call", "mark_successors", ID)))
                    or loop != ("range_loop", "i", ZERO, ("call", "arity", ID), visit)):
                raise ValueError("unsupported successor hook")
        case _:
            raise ValueError("unsupported loop traversal")
    for name in ("check_as", "check_literal", "check_op", "check_local", "check_stmt"):
        if scan.call_count(functions[name], "note_number"):
            raise ValueError(f"review extra numeric annotations in {name}")
    want, t = scan.var("want"), scan.var("t")
    integer = ("both", ("negate", ("call", "compiler_mode")), ("call", "integer_type", want))
    selection = ("branch", ("either", scan.var("byte"), integer), want, scan.var("TUsize"))
    if (checked["KAdd"] != ("call", "check_op", ID, kind, want)
            or checked["KNumber"] != (
                "block", ("bind", "byte", type_is(want, "TU8")), ("bind", "t", selection),
                ("call", "check_literal", ID, t, ("no",)))
            or emitted["KNumber"] != ("call", "emit_integer_literal", ID, ("no",))):
        raise ValueError("review integer literal or addition dispatch")

    # A positive usize literal 1 must take the ordinary decimal path, in
    # compiler mode and in a user program. No sign or type conversion.
    s = scan.var("s")
    positive = ("negate", ("call", "fits", s, ("string", '"0"')))
    signed = ("call", "fits", s, ("string", '"9223372036854775807"'))
    plain = ("either", ("call", "compiler_mode"), ("both", ("both", type_is(t, "TUsize"), positive), signed))
    literal = ("branch", scan.var("negative"), LEFT, ID)
    match functions["emit_integer_literal"][-1]:
        case ("block", ("bind", "s", digits), ("bind", "t", ty), ("branch", test, decimal, _)) if (
                digits == ("call", "spelling", literal, ZERO) and ty == ("call", "inferred_type", ID)
                and test == plain and decimal == ("call", "decimal", s)):
            pass
        case _:
            raise ValueError("review positive usize literal emission")
    arm = ("branch", ("call", "proven_next", ID),
           ("string", '"SL_NEXT_PROVEN($0, $1)"'), ("string", '"add($0, $1)"'))
    if emitted["KAdd"] != ("call", "render", ID, arm):
        raise ValueError("unsupported addition emitter")
    return range_guard(functions)


def checked_rule(compiler, data):
    if not native(compiler, data, "--compiler"):
        raise ValueError("empty compiler output")
    functions = host_functions(compiler, data)
    guard = check_context(functions)
    events = Counter(n[:2] for fn in functions.values() for n in nodes(fn) if n[0] in ("call", "string"))
    if sum(count for (kind, value), count in events.items() if kind == "string" and "SL_NEXT_PROVEN" in value) != 1:
        raise ValueError("unexpected use of the successor macro")
    for name, count in (("locate_exits", 2), ("mark_successors", 1), ("mark_next_body", 2), ("mark_next_pair", 2),
                        ("proven_next", 1), ("marked_one", 2)):
        if events["call", name] != count:
            raise ValueError(f"unexpected callers of {name}")

    def routine(name, *args, mut=True):
        params = ("params", ("exclusive" if mut else "shared", "self", "Compiler"), *args)
        fn = functions[name]
        if fn[:-1] != ("function", name, params, "Unit" if mut else "Bool"):
            raise ValueError(f"unsupported {name} signature")
        return fn[-1]

    # The only roots are body statements. All recursive descents retain
    # the same active index. The two calls feed opposite operand orders.
    def walk(start):
        return ("range_loop", "j", ("number", start), ("call", "arity", ID),
                ("call", "mark_next_body", ("call", "child", ID, scan.var("j")), INDEX))

    node = ("values", "id", "usize")
    index = ("values", "index", "Bytes")
    if routine("mark_successors", node) != (
            "block", ("bind", "index", ("call", "spelling", ID, ZERO)), walk("3")):
        raise ValueError("unsupported successor body roots")
    a, b = scan.var("left"), scan.var("right")
    pair = ("block", ("bind", "left", LEFT), ("bind", "right", RIGHT),
            ("call", "mark_next_pair", a, b, INDEX), ("call", "mark_next_pair", b, a, INDEX))
    if routine("mark_next_body", node, index) != (
            "block", ("branch", node_is(ID, "add"), pair), walk("0")):
        raise ValueError("unsupported successor traversal")
    match routine("mark_next_pair", ("values", "cursor", "one", "usize"), index):
        case ("branch", select, ("block", ("call", "note_number", leaf, ("number", "1")))):
            if leaf == ("call", "child", LITERAL, ZERO):
                return (guard, select, routine("marked_one", node, mut=False),
                        routine("proven_next", node, mut=False))
    raise ValueError("unsupported successor marker")


class Operand:
    """One arbitrary usize expression. A direct name or literal adds value facts."""

    def __init__(self, side):
        self.value = z3.Int(side)
        tag = z3.Int(side + "_tag")
        self.variable, self.number = tag == 1, tag == 2
        self.same, self.exact = z3.Bools(f"{side}_same_index {side}_spells_one")
        self.cursor = z3.And(self.variable, self.same)
        self.one = z3.And(self.number, self.exact)

    def frame(self, proof):
        return z3.And(proof.fits(self.value), z3.Implies(self.cursor, self.value == proof.i),
                      z3.Implies(self.one, self.value == 1))


class Proof(scan.Proof):
    def predicate(self, node, atoms, path):
        if node in atoms:
            value, required = atoms[node]
            if required is not None:
                self.prove("operand shape before reading its leaf", path, required)
            return value
        match node:
            case ("both" | "either" as op, left, right):
                a = self.predicate(left, atoms, path)
                both = op == "both"
                b = self.predicate(right, atoms, z3.And(path, a if both else z3.Not(a)))
                return z3.And(a, b) if both else z3.Or(a, b)
            case ("negate", arg):
                return z3.Not(self.predicate(arg, atoms, path))
            case ("compare", a, "!=", b):
                return z3.Not(self.predicate(("compare", a, "==", b), atoms, path))
            case ("yes" | "no" as value,):
                return z3.BoolVal(value == "yes")
        raise ValueError(f"unsupported successor predicate {node!r}")

    def rule(self, guard, select, leaf, emit):
        always = z3.BoolVal(True)
        left, right = Operand("left"), Operand("right")

        def marked(cursor, one):
            chosen = self.predicate(select, {
                node_is(CURSOR, "variable"): (cursor.variable, None),
                ("compare", ("call", "spelling", CURSOR, ZERO), "==", INDEX): (cursor.same, cursor.variable),
                node_is(LITERAL, "number"): (one.number, None),
                equals(("call", "spelling", LITERAL, ZERO), "1"): (one.exact, one.number),
            }, always)
            self.prove("mark only the direct pair", always, chosen == z3.And(cursor.cursor, one.one))
            return self.predicate(leaf, {
                node_is(ID, "number"): (one.number, None),
                ("compare", ("call", "number_of", LEFT), "==", ONE): (chosen, one.number),
            }, always)

        raw = self.predicate(emit, {
            ("call", "marked_one", LEFT): (marked(right, left), None),
            ("call", "marked_one", RIGHT): (marked(left, right), None),
        }, always)
        forward, reverse = z3.And(left.cursor, right.one), z3.And(right.cursor, left.one)
        self.prove("exact emission in either order", always, raw == z3.Or(forward, reverse))

        # No assumption that lo <= hi or that hi came from a slice. A
        # successful test is required before any evaluation inside the body.
        lo, hi, i = self.start, self.length, self.i
        tested = z3.And(self.fits(lo), self.fits(hi), self.fits(i), lo <= i, scan.RELATIONS[guard](i, hi))
        self.prove("strict upper bound", tested, i < hi)
        path = z3.And(tested, raw, left.frame(self), right.frame(self))
        total = left.value + right.value
        for name, order in (("i+1", forward), ("1+i", reverse)):
            case = z3.And(path, order)
            if not self.satisfiable(name, case, hi == self.maximum, i == hi - 1, lo == i):
                raise ValueError(f"missing {name} maximum witness")
            self.prove(f"{name} fits usize", case, z3.And(self.fits(total), total == i + 1, total <= hi))


def verify(data=None, compiler=DEFAULT_COMPILER):
    check_runtime()
    data = compiler_source().encode() if data is None else data
    compiler = compiler_path(compiler)
    binary = sha256(compiler.read_bytes()).hexdigest()
    rule = checked_rule(compiler, data)
    if sha256(compiler.read_bytes()).hexdigest() != binary:
        raise ValueError("compiler changed during check")
    checks = {}
    for bits in scan.WIDTHS:
        proof = Proof(bits)
        proof.rule(*rule)
        checks[bits] = {"usize_max": proof.maximum, "goals": proof.goals}
    return {
        "proved": "mark_successors", "checks": checks, "compiler_source_sha256": sha256(data).hexdigest(),
        "slopc_sha256": binary, "runtime_helpers_sha256": HELPERS,
        "solver": {"z3": z3.get_version_string(), "logic": scan.LOGIC, **scan.OPTIONS},
        "requires": "a reached body of for i in lo..hi with usize endpoints and an immutable index",
        "ensures": "marked i+1 and 1+i with the exact literal 1 equal the mathematical successor and fit usize",
        "assumes": ["native parser and type checker", "this translation and Z3",
                    "WordMap returns the last value stored for a name or zero for a missing name",
                    "unshadowed active index, unique NUMBER leaves with no other numeric writers",
                    "the emitted loop test dominates body evaluation and the endpoint is a usize snapshot"],
        "unproved": ["other arithmetic including the bounds", "compiler state and table slot bounds",
                     "body termination", "C compiler and runtime"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler")
    args = parser.parse_args()
    try:
        print(json.dumps(verify(compiler=args.compiler), indent=2))
    except (KeyError, IndexError, TypeError, AttributeError, ValueError, OSError,
            RecursionError, z3.Z3Exception) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
