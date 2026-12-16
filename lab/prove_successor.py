"""Check the compiler's narrow range-index successor rule for both operand orders."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

import z3

from bootstrap.sources import compiler_source
from lab import prove_scan as scan
from lab.prove_bounds import check_bindings, equals, nodes
from tools.focus import DEFAULT_COMPILER, ROOT, declarations, native


# Checked add and the two expansions of SL_NEXT_PROVEN, with LF endings.
HELPERS = "a202e51c882f9949ad414f8869b40cc7de3ba864bc73f2c7eba0f7fe8ff1b06a"
ID, INDEX, CURSOR, LITERAL = map(scan.var, ("id", "index", "cursor", "one"))
ZERO, ONE = ("number", "0"), ("number", "1")
LEFT, RIGHT = ("call", "child", ID, ZERO), ("call", "child", ID, ONE)


def check_runtime():
    data = (ROOT / "bootstrap/runtime.h").read_bytes().replace(b"\r\n", b"\n")
    start = data.index(b"static inline size_t add(")
    add = data[start:data.index(b"\n}", start) + 2]
    start = data.rindex(b"#ifdef SLOP_KEEP_CHECKS", 0, data.index(b"#define SL_NEXT_PROVEN("))
    macro = data[start:data.index(b"#endif", start) + 6]
    if sha256(add + macro).hexdigest() != HELPERS or data.count(b"SL_NEXT_PROVEN") != 2:
        raise ValueError("review changed successor helpers")


def check_context(functions):
    # Reuse the AST checks for reassignment and shadowing. No byte-range
    # proof result or assumption about the upper bound's spelling is needed.
    check_bindings(functions)
    kind = scan.var("k")
    is_range = equals(kind, "range_loop")
    tag = ("bind", "k", ("call", "tag", ID))
    match functions["check_stmt"][-1]:
        case ("block", binding, ("branch", _, ("block", _, ("bind", "range", condition),
              ("branch", ("variable", "range"), ("block", lo, hi, *_, index), _), _, _), _)):
            ty = ("string", '"usize"')
            if (binding != tag or condition != is_range or lo != ("call", "check", RIGHT, ty)
                    or hi != ("call", "check", ("call", "child", ID, ("number", "2")), ty)
                    or index != ("call", "bind", LEFT, ty, ("no",), ("no",))):
                raise ValueError("unsupported range binding")
        case _:
            raise ValueError("unsupported range checker")
    borrow = ("negate", ("call", "writable", scan.var("name")))
    if not any(n[:2] == ("branch", borrow) and n[2][:2] == ("call", "report")
               for n in nodes(functions["check_place"])):
        raise ValueError("review mutable loans of the index")
    # The traversal carries the concrete function ID. Its return type is
    # available even when a generic argument needs to be checked before its
    # siblings. Require the same ID at every recursive step.
    visit = ("call", "locate_exits", ("call", "child", ID, scan.var("i")),
             scan.var("nested"), scan.var("fn_id"))
    if ("call", "locate_exits", scan.var("body"), ZERO, ID) not in nodes(functions["inspect"]):
        raise ValueError("unsupported function traversal")
    match functions["locate_exits"][-1]:
        case ("block", binding, ("branch", jumps, _, ("block", *_, hook, _, loop))):
            if (binding != tag or jumps != ("either", equals(kind, "break"), equals(kind, "continue"))
                    or hook != ("branch", is_range, ("call", "mark_successors", ID), ("unit",))
                    or loop != ("range_loop", "i", ZERO, ("call", "arity", ID), visit)):
                raise ValueError("unsupported successor hook")
        case _:
            raise ValueError("unsupported loop traversal")
    for clause in nodes(functions["check_as"]):
        if clause[:2] == ("branch", equals(kind, "number")) and scan.call_count(clause[2], "note_number"):
            raise ValueError("review extra numeric annotations on number literals")
    arm = ("branch", ("call", "proven_next", ID),
           ("string", '"SL_NEXT_PROVEN($0, $1)"'), ("string", '"add($0, $1)"'))
    if not any(n[:3] == ("branch", equals(kind, "add"), arm) for n in nodes(functions["write_expr"])):
        raise ValueError("unsupported addition emitter")
    if ("call", "emit_loop", ID, is_range) not in nodes(functions["write_stmt"]):
        raise ValueError("unsupported range dispatch")
    match functions["emit_loop"][-1]:
        case ("block", ("branch", ("variable", "range"),
                        ("call", "render", ("variable", "id"), ("string", fmt)), _), *_):
            prefix = r'"{\nsize_t v_$0 = $1;\nsize_t stop = $2;\nfor (; v_$0 '
            suffix = r' stop; ++v_$0) {\n$*"'
            for op in scan.RELATIONS:
                if fmt == prefix + op + suffix:
                    return op
    raise ValueError("unsupported range template")


def checked_rule(compiler, data):
    if not native(compiler, data, "--compiler"):
        raise ValueError("empty compiler output")
    functions = {fn.children[0].text(data): scan.tree(fn, data) for fn in declarations(compiler, data)
                 if fn.kind == "function"}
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
            "block", ("branch", equals(("call", "tag", ID), "add"), pair, ("unit",)), walk("0")):
        raise ValueError("unsupported successor traversal")
    match routine("mark_next_pair", ("values", "cursor", "one", "usize"), index):
        case ("branch", select, ("call", "note_number", leaf, ("number", "1")), ("unit",)):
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
                equals(("call", "tag", CURSOR), "variable"): (cursor.variable, None),
                ("compare", ("call", "spelling", CURSOR, ZERO), "==", INDEX): (cursor.same, cursor.variable),
                equals(("call", "tag", LITERAL), "number"): (one.number, None),
                equals(("call", "spelling", LITERAL, ZERO), "1"): (one.exact, one.number),
            }, always)
            self.prove("mark only the direct pair", always, chosen == z3.And(cursor.cursor, one.one))
            return self.predicate(leaf, {
                equals(("call", "tag", ID), "number"): (one.number, None),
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
    compiler = Path(compiler).resolve()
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
                    "unshadowed active index, unique NUMBER leaves with no other numeric writers",
                    "the emitted loop test dominates body evaluation and the endpoint is a usize snapshot"],
        "unproved": ["other arithmetic including the bounds", "body termination", "C compiler and runtime"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, default=DEFAULT_COMPILER)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(compiler=args.compiler), indent=2))
    except (KeyError, ValueError, OSError, RecursionError, z3.Z3Exception) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
