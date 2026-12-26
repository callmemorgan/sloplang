"""Check when the compiler can leave out the check of i+1 for a range index or a simple counter."""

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
from tools.focus import DEFAULT_COMPILER, ROOT, declarations, native

# Checked add and the two expansions of SL_NEXT_PROVEN, with LF endings.
HELPERS = "a202e51c882f9949ad414f8869b40cc7de3ba864bc73f2c7eba0f7fe8ff1b06a"
ID, INDEX, NAME, CURSOR, LITERAL = map(scan.var, ("id", "index", "name", "cursor", "one"))
ZERO, ONE = ("number", "0"), ("number", "1")
LEFT, RIGHT = ("call", "child", ID, ZERO), ("call", "child", ID, ONE)

# The reviewed rule for counters. At each range loop in a statement list, it
# looks back for a usize that starts at 0. No statement in between may write
# this local, and only one place in the loop may, inside no other loop or
# lambda. So the counter is 0 when the loop starts and grows once per pass at
# most. Each new run of the statement list declares the local again.
# Counting stores to the named root adds no writes for a scalar counter.
# Its index and value are still visited for nested calls that might write it.
COUNTERS = b"""
fn mark_counters(mut self:Compiler,block loop:usize)->Unit = {
 for j in (if loop>17 then loop-17 else 0)..loop {
  if starts_at_zero(child(block,j)) { mark_counter(block,j+1,loop,spelling(child(block,j),0)) }
 }
}
fn starts_at_zero(in self:Compiler,id:usize)->Bool =
 if is_kind(id,KMutable) then zero(child(id,1))
 else is_kind(id,KTypedMutable) && spelling(id,1)=="usize" && zero(child(id,2))
fn zero(in self:Compiler,id:usize)->Bool = is_kind(id,KNumber) && spelling(id,0)=="0"
fn mark_counter(mut self:Compiler,block first loop:usize,name:Bytes)->Unit = {
 let mut j=first
 while j<loop && writes_of(child(block,j),name)==0 decreases loop-j { j=j+1 }
 if j==loop && writes_of(child(block,loop),name)==1 {
  for i in 3..arity(child(block,loop)) { mark_step(child(child(block,loop),i),name) }
 }
}
fn writes_of(in self:Compiler,id:usize,name:Bytes)->usize = {
 let mut n=if (is_kind(id,KAssign) || is_kind(id,KBorrowMut)) && spelling(id,0)==name then 1 else 0
 if is_kind(id,KStore) && place_root(child(id,0))==name { n=1 }
 for j in 0..arity(id) { n=n+writes_of(child(id,j),name) }
 n
}
fn mark_step(mut self:Compiler,id:usize,name:Bytes)->Unit = {
 let k=node_kind(id)
 if k==KAssign && spelling(id,0)==name then mark_next(child(id,1),name)
 else if k!=KRangeLoop && k!=KLoop && k!=KLambda {
  for j in 0..arity(id) { mark_step(child(id,j),name) }
 }
}
"""


# Review the checked syntax of the second counter pass, its emission
# hook and the guards that prove room on a final, possibly exiting pass.
# The separate progress job also pins the one-call analysis and proves
# the arithmetic of its increasing steps.
PASS_RULE = "822f3a1300d52e89a48195396ea0eadc93227f2d89e900625278035d0f52e208"


def pass_digest(functions):
    names = ("sequence", "mark_pass_counters", "pass_counter", "counter_site",
             "counter_room", "exits_at_limit", "counted_match", "first_test",
             "strict_test", "cursor_measure", "cursor_name", "same_bound",
             "count_literal", "fixed", "may_write", "writes_name", "writes_part",
             "strict_progress", "tried_call", "passes_cursor")
    code = json.dumps([functions.get(n) for n in names], separators=(",", ":"))
    return sha256(code.encode()).hexdigest()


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
    part = scan.var("part")
    visit = (("bind", "part", ("call", "child", ID, scan.var("i"))),
             ("branch", node_is(part, "range_loop"), ("block", ("call", "mark_counters", ID, scan.var("i")))),
             ("call", "locate_exits", part, scan.var("nested"), scan.var("fn_id")))
    if ("call", "locate_exits", scan.var("body"), ZERO, ID) not in nodes(functions["inspect"]):
        raise ValueError("unsupported function traversal")
    match functions["locate_exits"][-1]:
        case ("block", binding, ("branch", inline, ("unit",), ("branch", jumps, _, ("block", *_, hook, _, loop)))):
            if (binding != tag or inline != ("either", kind_is(kind, "lambda"), ("call", "proof_only", kind))
                    or jumps != ("either", kind_is(kind, "break"), kind_is(kind, "continue"))
                    or hook != ("branch", is_range, ("block", ("call", "mark_successors", ID)))
                    or loop != ("range_loop", "i", ZERO, ("call", "arity", ID), *visit)):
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
    # A number on the literal 1 of any other addition would drop a check that it needs. Before you
    # change the last count, make sure that no new call can write one there.
    for name, count in (("locate_exits", 2), ("mark_successors", 1), ("mark_counters", 1), ("mark_next_body", 2),
                        ("mark_next", 3), ("mark_next_pair", 2), ("proven_next", 1), ("marked_one", 2),
                        ("mark_counter", 1), ("mark_step", 2), ("mark_pass_counters", 1),
                        ("pass_counter", 1), ("note_number", 35)):
        if events["call", name] != count:
            raise ValueError(f"unexpected callers of {name}")
    if pass_digest(functions) != PASS_RULE:
        raise ValueError("review the loop counter pass and its emission hook")
    for fn in declarations(compiler, COUNTERS):
        if (reviewed := scan.tree(fn, COUNTERS)) != functions.get(reviewed[1]):
            raise ValueError(f"review the counter rule in {reviewed[1]}")

    def routine(name, *args, mut=True):
        params = ("params", ("exclusive" if mut else "shared", "self", "Compiler"), *args)
        fn = functions[name]
        if fn[:-1] != ("function", name, params, "Unit" if mut else "Bool"):
            raise ValueError(f"unsupported {name} signature")
        return fn[-1]

    # The only roots are body statements. All recursive descents retain
    # the same active name. The two calls feed opposite operand orders.
    def walk(start):
        return ("range_loop", "j", ("number", start), ("call", "arity", ID),
                ("call", "mark_next_body", ("call", "child", ID, scan.var("j")), INDEX))

    node = ("values", "id", "usize")
    index, name = ("values", "index", "Bytes"), ("values", "name", "Bytes")
    if routine("mark_successors", node) != (
            "block", ("bind", "index", ("call", "spelling", ID, ZERO)), walk("3")):
        raise ValueError("unsupported successor body roots")
    a, b = scan.var("left"), scan.var("right")
    pair = ("block", ("bind", "left", LEFT), ("bind", "right", RIGHT),
            ("call", "mark_next_pair", a, b, NAME), ("call", "mark_next_pair", b, a, NAME))
    if (routine("mark_next", node, name) != ("block", ("branch", node_is(ID, "add"), pair))
            or routine("mark_next_body", node, index) != ("block", ("call", "mark_next", ID, INDEX), walk("0"))):
        raise ValueError("unsupported successor traversal")
    match routine("mark_next_pair", ("values", "cursor", "one", "usize"), name):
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
        self.same, self.exact = z3.Bools(f"{side}_same_name {side}_spells_one")
        self.cursor = z3.And(self.variable, self.same)
        self.one = z3.And(self.number, self.exact)

    def frame(self, proof, named):
        return z3.And(proof.fits(self.value), z3.Implies(self.cursor, self.value == named),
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
                ("compare", ("call", "spelling", CURSOR, ZERO), "==", NAME): (cursor.same, cursor.variable),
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
        n = z3.Int("n")

        def counts(n, i):
            """The counter is at most the number of passes before this one."""
            return z3.And(0 <= n, n <= i - lo)

        self.prove("a counter before the first pass", self.fits(lo), counts(z3.IntVal(0), lo))
        self.prove("a counter after a pass", z3.And(tested, counts(n, i)), z3.And(counts(n, i + 1), counts(n + 1, i + 1)))
        total = left.value + right.value
        for name, value, fact in (("i", i, always), ("n", n, counts(n, i))):
            path = z3.And(tested, fact, raw, left.frame(self, value), right.frame(self, value))
            for label, order in ((f"{name}+1", forward), (f"1+{name}", reverse)):
                case = z3.And(path, order)
                if not self.satisfiable(label, case, hi == self.maximum, i == hi - 1, value == i):
                    raise ValueError(f"missing {label} maximum witness")
                self.prove(f"{label} fits usize", case, z3.And(self.fits(total), total == value + 1, total <= hi))


    def passes(self):
        # The counter is at most the old cursor at the head. A reset
        # or a checked decrement can only reduce it. A completed pass
        # increases the cursor because limit-cursor strictly decreases.
        n, i, limit, after, high, reduced = z3.Ints("n i limit after high reduced")
        head = z3.And(self.fits(limit), 0 <= i, i <= limit, 0 <= n, n <= i)
        self.prove("initial zero fits any starting cursor", self.fits(i), 0 <= i)
        step = z3.And(head, self.fits(after), 0 <= limit - after, limit - after < limit - i)
        self.prove("one increment per completed pass", step, z3.And(n + 1 <= after, self.fits(n + 1)))
        # The same argument applies to a counted loop with i = passes
        # completed. Resets and decrements may come before or after +1.
        self.prove("reset and decrement preserve the bound", z3.And(head, n > 0),
                   z3.And(0 <= n - 1, n - 1 <= i, 0 <= i))
        for name, evidence in (("strict guard", z3.And(self.fits(high), i < high)),
                               ("exit at the limit", i != limit),
                               ("helper already advanced", z3.And(self.fits(after), i < after))):
            path = z3.And(head, evidence, 0 <= reduced, reduced <= n)
            if not self.satisfiable(name, path, reduced == self.maximum - 1):
                raise ValueError(f"missing {name} maximum witness")
            self.prove(f"{name} leaves room on the last pass", path, self.fits(reduced + 1))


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
        proof.passes()
        checks[bits] = {"usize_max": proof.maximum, "goals": proof.goals}
    return {
        "proved": ["mark_successors", "mark_counters", "mark_pass_counters"], "checks": checks,
        "compiler_source_sha256": sha256(data).hexdigest(), "pass_rule_sha256": PASS_RULE,
        "slopc_sha256": binary, "runtime_helpers_sha256": HELPERS,
        "solver": {"z3": z3.get_version_string(), "logic": scan.LOGIC, **scan.OPTIONS},
        "requires": "a counted range or a while loop with a fixed limit minus a usize cursor",
        "ensures": "a marked i+1 or 1+i with the exact literal 1 equals the mathematical successor and fits usize, "
                   "where i is the index or a counter that starts at 0 and grows at most once per pass",
        "assumes": ["native parser and type checker", "this translation and Z3",
                    "WordMap returns the last value stored for a name or zero for a missing name",
                    "unshadowed active index and counter, unique NUMBER leaves with no other numeric writers",
                    "only an assignment or a mut argument can change a local number",
                    "a range snapshots its usize endpoint, and the loop test dominates body evaluation",
                    "a while back edge decreases the measure, and its test does not rewind the cursor",
                    "the progress analysis identifies advancing calls and exits correctly",
                    "the statements of a block run in order, and only a loop or a lambda can repeat a part of a pass"],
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
