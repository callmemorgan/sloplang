"""Check the source rules for SL_AT_PROVEN in byte ranges and guarded subtrees."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

import z3

from bootstrap.sources import compiler_source
from lab import prove_scan as scan
from tools.focus import DEFAULT_COMPILER, ROOT, declarations, native


# Bytes, at and the two macro expansions. This detects drift in the reviewed
# snippets only. It does not verify C evaluation or backing storage lifetimes.
HELPERS = "39430d0fb53c974bb5b2f7b0911e0e4611f1925f9500c1fd3e6b22bbe5bd06d1"


def check_runtime():
    data = (ROOT / "bootstrap/runtime.h").read_bytes().replace(b"\r\n", b"\n")

    def section(first, last):
        start = data.index(first)
        return data[start:data.index(last, start) + len(last)]

    trusted = (section(b"typedef struct", b"} Bytes;") + section(b"static inline uint8_t at(", b"\n}")
               + section(b"#ifdef SLOP_KEEP_CHECKS", b"#endif"))
    if sha256(trusted).hexdigest() != HELPERS or data.count(b"SL_AT_PROVEN") != 2:
        raise ValueError("review changed byte access helpers")


def nodes(tree):
    if isinstance(tree, tuple):
        yield tree
        for child in tree[1:]:
            yield from nodes(child)


ID, SRC, INDEX, STOP = map(scan.var, ("id", "src", "index", "stop"))
ZERO, ONE, TWO, THREE = (("number", str(i)) for i in range(4))
NAME, OFFSET = ("call", "child", ID, ZERO), ("call", "child", ID, ONE)
TEST, KIND, OP = map(scan.var, ("test", "k", "op"))
LEFT, RIGHT = ("call", "child", TEST, ZERO), ("call", "child", TEST, TWO)


def equals(expr, text):
    return ("compare", expr, "==", ("string", f'"{text}"'))


def host_functions(compiler, data):
    """Check the live Slop tables that supply mutability and marker facts."""
    program = [scan.tree(node, data) for node in declarations(compiler, data)]
    functions = {fn[1]: fn for fn in program if fn[0] == "function"}
    records = {r[1]: r for r in program if r[0] == "record"}
    signatures = scan.prelude_signatures(functions)
    scan.check_registration(signatures, "baseline", "host", "in Compiler", "")
    if any(scope != "legacy" and functions.keys() & set(names.split(" ")) for scope, _, _, names in signatures):
        raise ValueError("prelude shadows a Slop function")
    if records.get("Binding") != ("record", "Binding", ("field_decl", "name", "Bytes"),
                                  ("field_decl", "ty", "Bytes"), ("field_decl", "writable", "Bool")):
        raise ValueError("review local binding layout")
    for field, item in (("locals", "Binding"), ("nodes", "SyntaxNode")):
        if ("field_decl", field, ("type_apply", "Vec", item)) not in records.get("CompilerState", ()):
            raise ValueError(f"review compiler {field} table")

    # The active stack is searched backwards. A successful lookup returns
    # the slot plus one, and both accessors must use that same slot.
    i, name, ty, count = map(scan.var, ("i", "name", "ty", "count"))
    table = ("field", "self", "locals")
    length, prev = ("project", table, "len"), ("sub", i, ONE)
    item = ("slot_index", table, prev)
    found = ("compare", i, ">", ZERO)
    lookup = ("bind", "i", ("call", "find_local", name))
    search = ("both", found, ("compare", ("project", item, "name"), "!=", name))
    exclusive = ("exclusive", "self", "Compiler")
    if (functions["local_count"][-1] != length
            or functions["push_local"][2] != (
                "params", exclusive, ("values", "name", "ty", "Bytes"), ("values", "can_write", "Bool"))
            or functions["push_local"][-1] != (
                "method", table, "push", ("call", "Binding", name, ty, scan.var("can_write")))
            or functions["find_local"][-1] != (
                "block", ("mutable", "i", length), ("loop", search, i, ("assign", "i", prev)), i)
            or functions["local_type"][-1] != (
                "block", lookup, ("branch", found, ("project", item, "ty"), ("string", '""')))
            or functions["writable"][-1] != ("block", lookup, ("both", found, ("project", item, "writable")))):
        raise ValueError("review local table lookup or mutability")
    match functions["rewind_locals"][-1]:
        case ("block", ("call", "ensure", test, _), loop) if (
                test == ("compare", count, "<=", length)
                and loop == ("loop", ("compare", length, ">", count), length,
                             ("bind", "removed", ("method", table, "pop")))):
            pass
        case _:
            raise ValueError("review local scope rewind")

    # Both fresh and cloned nodes begin unmarked. The field and the
    # constructor argument have the same offset in their respective trees.
    syntax = records["SyntaxNode"]
    position = syntax.index(("field_decl", "number", "usize"))
    constructors = [(name, call) for name, fn in functions.items() for call in nodes(fn)
                    if call[:2] == ("call", "SyntaxNode")]
    if (sorted(name for name, _ in constructors) != ["clone_tree", "store_node"]
            or any(len(call) != len(syntax) or call[position] != ZERO for _, call in constructors)):
        raise ValueError("review initial numeric markers")
    # A type annotation clears any previous marker, and a numeric write
    # clears the type. Check the argument order as both values are usize.
    n = scan.var("n")
    checked = ("call", "check_node", n)
    slot = ("slot_index", ("field", "self", "nodes"), n)
    number, annotation = ("project", slot, "number"), ("project", slot, "annotation")
    if (functions["number_of"][-1] != ("block", checked, number)
            or functions["note_number"][2] != ("params", exclusive, ("values", "n", "value", "usize"))
            or functions["note_number"][-1] != (
                "block", checked, ("store", number, scan.var("value")), ("store", annotation, ("string", '""')))
            or functions["note"][-1] != ("block", checked, ("store", annotation, ty), ("store", number, ZERO))):
        raise ValueError("review numeric marker storage")
    return functions


def check_state_writes(functions):
    # A store must not provide a second assignment route for a local. Its
    # target is a field on a writable context, directly or via a table slot.
    n, t, writing, place, slot = map(scan.var, ("n", "t", "writing", "place", "slot"))
    local = ("call", "local_type", ("call", "spelling", n, ZERO))
    field = ("both", equals(("call", "tag", n), "field"), ("call", "context_type", ("call", "read_type", local)))
    baseline = ("call", "result_type", ("string", '"baseline"'))
    if (functions["hosted"][-1] != ("both", ("call", "compiler_mode"), equals(baseline, "in Compiler"))
            or functions["state_type"][-1] != ("both", equals(t, "CompilerState"), ("call", "hosted"))
            or functions["context_type"][-1] != ("either", equals(t, "in Compiler"), equals(t, "in Parser"))
            or functions["state_field"][-1] != field):
        raise ValueError("review compiler context fields")
    match functions["check_state_field"][-1], functions["check_table"][-1]:
        case (("block", ("call", "need", valid, _, _), ("bind", "t", base), ("call", "need", permission, _, _), _),
              ("block", check, ("call", "need", vector, _, _))) if (
                valid == ("both", ("call", "state_field", n), ("call", "hosted")) and base == local
                and permission == ("either", ("either", ("negate", writing), equals(t, "mut Compiler")),
                                   equals(t, "mut Parser"))
                and check == ("call", "check_state_field", n, writing)
                and vector == ("call", "vector", ("call", "type_of", n))):
            pass
        case _:
            raise ValueError("review compiler state write permission")
    dispatch = [a[2] for a in nodes(functions["check_stmt"]) if a[:2] == ("branch", equals(KIND, "store"))]
    child = ("call", "child", place, ZERO)
    nested = ("both", equals(("call", "tag", place), "project"), equals(("call", "tag", child), "slot_index"))
    match functions["check_store"][-1]:
        case ("block", ("call", "need", ("call", "hosted"), _, _), ("bind", "place", target), _,
              ("branch", test, ("block", ("bind", "slot", source), table, _, _), direct), _, _) if (
                dispatch == [("call", "check_store", ID)] and target == NAME and test == nested and source == child
                and table == ("call", "check_table", ("call", "child", slot, ZERO), ("yes",))
                and direct == ("call", "check_state_field", place, ("yes",))):
            return
    raise ValueError("review compiler state stores")


def check_bindings(functions):
    # These checks tie the frame assumptions to the active binding rules.
    # They do not model all scopes or the implementation of the local table.
    name, ty, target = map(scan.var, ("name", "ty", "target"))
    match functions["bind"][-1]:
        case ("block", ("bind", "name", ("call", "text", ("variable", "id"))), _,
              ("call", "need", unique, ("variable", "id"), _), push):
            if (unique != equals(("call", "local_type", name), "")
                    or push != ("call", "push_local", name, ty, scan.var("can_write"))):
                raise ValueError("review shadowing and binding mutability")
        case _:
            raise ValueError("unsupported binding setup")
    check_state_writes(functions)
    kind, value = scan.var("k"), scan.var("value")
    # The sole additional binding is an immutable reference to the baseline.
    prior = ("both", ("both", ("both", equals(ty, "in Compiler"), equals(kind, "bind")), ("call", "hosted")),
             ("call", "named_call", value, ("string", '"baseline"')))
    allowed = ("either", ("either", ("call", "value_type", ty), ("call", "scoped_type", ty)), scan.var("prior"))
    arms = [n for n in nodes(functions["check_stmt"]) if n[:2] == ("branch", equals(kind, "assign"))]
    match arms:
        case [(_, _, ("block", ("bind", "name", read), _, _, ("call", "need", writable, _, _), _),
               ("block", init, ("bind", "ty", actual), ("bind", "prior", special),
                ("call", "need", valid, _, _), bind, _))]:
            if (read == ("call", "text", target) and writable == ("call", "writable", name)
                    and init == ("call", "check_init", value, equals(kind, "mutable"))
                    and actual == ("call", "type_of", value) and special == prior and valid == allowed
                    and bind == ("call", "bind", target, ty, equals(kind, "mutable"), ("no",))):
                return
    raise ValueError("review assignment or local mutability")


def check_hooks(functions):
    # A unique call, inside the range arm, after checking both endpoints.
    # Bind the induction variable as immutable. The body is checked normally.
    stmt = functions["check_stmt"][-1]
    match stmt:
        case ("block", ("bind", "k", tag), ("branch", _, ("block", _, ("bind", "range", test),
              ("branch", ("variable", "range"), setup, _), _, _), _)):
            expected = ("block", ("call", "check", OFFSET, ("string", '"usize"')),
                        ("call", "check", ("call", "child", ID, ("number", "2")), ("string", '"usize"')),
                        ("call", "mark_range", ID),
                        ("call", "bind", NAME, ("string", '"usize"'), ("no",), ("no",)))
            if (tag != ("call", "tag", ID) or test != equals(scan.var("k"), "range_loop")
                    or setup != expected):
                raise ValueError("unsupported range setup")
        case _:
            raise ValueError("unsupported statement checker")
    events = Counter(n[:2] for fn in functions.values() for n in nodes(fn) if n[0] in ("call", "string"))
    for name, count in (("mark_range", 1), ("mark_guarded", 3), ("mark_range_reads", 3)):
        if events["call", name] != count:
            raise ValueError(f"unexpected callers of {name}")
    if sum(n for (kind, text), n in events.items() if kind == "string" and "SL_AT_PROVEN" in text) != 1:
        raise ValueError("unexpected use of the byte access macro")
    for name in ("check_local", "check_stmt", "check_as", "check_op"):
        if scan.call_count(functions[name], "note_number"):
            raise ValueError(f"review extra numeric annotations in {name}")
    if functions["spelling"][-1] != ("call", "text", ("call", "child", ID, INDEX)):
        raise ValueError("review spelling lookup")

    # Keep the C loop skeleton fixed, but actually prove its guard. The
    # lower bound and snapshot precede the test. ++ also runs on continue.
    kind = scan.var("k")
    if ("call", "emit_loop", ID, equals(kind, "range_loop")) not in nodes(functions["write_stmt"]):
        raise ValueError("unsupported range dispatch")
    match functions["emit_loop"][-1]:
        case ("block", ("branch", ("variable", "range"),
                        ("call", "render", ("variable", "id"), ("string", fmt)), _), *_):
            prefix = r'"{\nsize_t v_$0 = $1;\nsize_t stop = $2;\nfor (; v_$0 '
            suffix = r' stop; ++v_$0) {\n$*"'
            guard = next((op for op in scan.RELATIONS if fmt == prefix + op + suffix), None)
            if guard is None:
                raise ValueError("unsupported range template")
        case _:
            raise ValueError("unsupported loop emitter")

    arms = [n[2] for n in nodes(functions["write_expr"]) if n[:2] == ("branch", equals(kind, "index"))]
    match arms:
        case [("branch", ("compare", ("call", "number_of", leaf), op, ("number", "1")),
               ("string", '"SL_AT_PROVEN(v_$0, $1)"'), ("string", '"at(v_$0, $1)"'))] if leaf == NAME:
            if op in scan.RELATIONS:
                return guard, op
    raise ValueError("unsupported index emitter")


def check_guard_context(functions):
    # Each call sees the active environment of its test. No intervening
    # bindings or rewinds. A successful check still requires both arms.
    boolean = ("string", '"Bool"')
    condition = ("call", "check", NAME, boolean)
    hook = ("call", "mark_guarded", ID)
    other = ("call", "child", ID, TWO)
    branch = equals(KIND, "branch")
    logical = ("either", equals(KIND, "both"), equals(KIND, "either"))
    for fn, test, block in (
        ("check_stmt", branch, ("block", condition, hook,
                                ("call", "check_stmt", OFFSET), ("call", "check_stmt", other))),
        ("check_as", branch, ("block", condition, hook, ("bind", "yes", OFFSET),
                              ("call", "check_pair", scan.var("yes"), other, scan.var("want")),
                              ("bind", "ty", ("call", "type_of", scan.var("yes"))),
                              ("call", "note", ID, scan.var("ty")))),
        ("check_op", logical, ("block", ("call", "check_pair", scan.var("first"), scan.var("last"), boolean),
                               hook, ("call", "note", ID, boolean))),
    ):
        if [n[2] for n in nodes(functions[fn]) if n[:2] == ("branch", test)] != [block]:
            raise ValueError(f"unsupported guarded read hook in {fn}")

    # An exclusive parameter or explicit loan can update a place. The
    # checker must mark the former writable and reject the latter on a let.
    slot = ("both", ("negate", ("call", "compiler_mode")), equals(("call", "tag", scan.var("g")), "exclusive"))
    inspect = list(nodes(functions["inspect"]))
    parameter = ("call", "child", scan.var("g"), scan.var("j"))
    bindings = [n for n in inspect if n[:3] == ("call", "bind", parameter)]
    if (("bind", "slot", slot) not in inspect or len(bindings) != 1 or bindings[0][4] != scan.var("slot")):
        raise ValueError("review writable parameter bindings")
    index = scan.var("i")
    loan = ("call", "mutable_arg", scan.var("decl"), ("add", index, scan.var("skip")))
    check = ("call", "check_place", ("field", "arg", "raw"), scan.var("t"), scan.var("name"), ("add", index, ONE))
    if not any(n[:3] == ("branch", loan, check) for n in nodes(functions["check_call"])):
        raise ValueError("review mutable argument dispatch")
    match functions["check_place"][-1]:
        case ("block", _, ("bind", "name", read), *body) if read == ("call", "spelling", ID, ZERO):
            immutable = ("negate", ("call", "writable", scan.var("name")))
            if any(n[:2] == ("branch", immutable) and n[2][:2] == ("call", "report") for n in body):
                return
    raise ValueError("review mutable loans")


def check_guard_lowering(functions):
    # Simple expressions use C short-circuiting. A ? in an arm instead
    # introduces statements. Pin both paths and the scalar comparison.
    def require(fn, test, value):
        if [n[2] for n in nodes(functions[fn]) if n[:2] == ("branch", test)] != [value]:
            raise ValueError(f"unsupported guard lowering in {fn}")

    def render(fmt):
        return ("call", "render", ID, ("string", f'"{fmt}"'))

    branch, both, either = [equals(KIND, name) for name in ("branch", "both", "either")]
    require("write_stmt", ("either", branch, equals(KIND, "match")), ("call", "prepare", NAME))
    require("write_stmt", branch, render(r"if $? {\n$1} else {\n$2}\n"))
    for test, fmt in ((branch, "($0 ? $1 : $2)"), (both, "($0 && $1)"), (either, "($0 || $1)")):
        require("write_expr", test, ("string", f'"{fmt}"'))
    require("write_expr", ("either", equals(KIND, "compare"), equals(KIND, "binary")),
            ("call", "operation", ID, KIND))
    require("write_expr", ("either", equals(KIND, "variable"), equals(KIND, "borrow_mut")), ("string", '"v_$0"'))
    project = equals(KIND, "project")
    require("write_expr", ("either", ("either", equals(KIND, "length"), equals(KIND, "field")), project),
            ("call", "field_format", ID, project))
    # Compiler tables are distinct from a named byte slice even when the
    # element type is u8. Keep their checked slot path separate.
    require("check_as", equals(KIND, "slot_index"), ("call", "check_slot", ID))
    require("write_expr", equals(KIND, "slot_index"), render("SL_VEC_AT($T, $0, ($1))"))
    require("write_stmt", equals(KIND, "store"), ("call", "emit_store", ID))
    require("operation", ("compare", ("call", "type_of", NAME), "!=", ("string", '"Bytes"')),
            ("string", '"($0$1$2)"'))
    # Vector lengths use the same field spelling. The proof still grants
    # check elision only to an immutable Bytes source.
    base_type = ("call", "type_of", NAME)
    require("field_format", ("call", "context_type", base_type),
            ("branch", scan.var("nested"), ("string", '"($0)->f_$1"'), ("string", '"v_$0->f_$1"')))
    require("field_format", ("either", ("either", equals(base_type, "Bytes"),
                                        ("call", "view_type", base_type)),
                             ("call", "vector", base_type)),
            ("branch", scan.var("nested"), ("string", '"($0).len"'), ("string", '"v_$0.len"')))
    # Both statement and fallible-expression tests use $?. Both expansion
    # paths must use child zero, including a precomputed conditional.
    match [n[2] for n in nodes(functions["render"]) if n[:2] == ("branch", equals(scan.var("key"), "?"))]:
        case [("block", ("bind", "test", test), ("branch", _, plain, wrapped))] if (
                test == NAME and plain == ("call", "operand", ID, ZERO) and wrapped == render("($0)")):
            pass
        case _:
            raise ValueError("unsupported guard test slot")

    require("prepare", ("either", ("either", branch, both), either), ("call", "prepare_choice", ID, KIND))
    if functions["prepare_choice"][-1] != (
            "block", ("call", "prepare", NAME), render(r"$T $i;\nif $? {\n"),
            ("branch", either, render(r"$i = true;\n"), ("call", "choose_value", ID, ONE)),
            ("call", "write", ("string", r'"} else {\n"')),
            ("branch", both, render(r"$i = false;\n"), ("call", "choose_value", ID, ("branch", either, ONE, TWO))),
            ("call", "write", ("string", r'"}\n"'))):
        raise ValueError("unsupported fallible guard lowering")
    if functions["choose_value"][-1] != (
            "block", ("bind", "value", ("call", "child", ID, INDEX)), ("call", "prepare", scan.var("value")),
            render("$i = "), ("call", "prepared", scan.var("value")), ("call", "write", ("string", r'";\n"'))):
        raise ValueError("unsupported fallible arm lowering")

    # An eager temporary for either arm would evaluate a guarded read
    # before the test. Require that each route to saving a child excludes
    # branch, both and either, irrespective of child index or child kind.
    i, n = scan.var("i"), scan.var("n")
    match functions["lower"][-1]:
        case ("block", _, ("range_loop", "i", ("number", "0"), _, ("bind", "n", child),
              ("branch", ("both", eager, _), _, ("unit",)), recurse), _) if (
                child == ("call", "child", ID, i) and eager == ("call", "needs_temp", ID, i)
                and recurse == ("branch", scan.var("declare_only"), ("call", "lower", n, ("yes",)), ("unit",))):
            pass
        case _:
            raise ValueError("review eager evaluation of guarded operands")
    match functions["needs_temp"][-1]:
        case ("block", ("bind", "k", tag), ("bind", "left", ("both", _, left)),
              ("bind", "arg", ("both", _, arg)), ("bind", "bound", ("both", ("both", _, bound), _)),
              ("bind", "t", _), result):
            while result[0] == "both":
                result = result[1]
            if (tag == ("call", "tag", ID) and
                    result == ("either", ("either", scan.var("left"), scan.var("arg")), scan.var("bound")) and
                    left == ("either", ("either", ("either", equals(KIND, "add"), equals(KIND, "sub")),
                                        equals(KIND, "binary")), equals(KIND, "compare")) and
                    arg == ("either",
                            ("both", ("compare", i, ">", ZERO),
                             ("either", equals(KIND, "call"), equals(KIND, "slice"))),
                            ("both", ("compare", i, ">", ONE), equals(KIND, "method"))) and
                    bound == equals(KIND, "range_loop")):
                return
    raise ValueError("review eager evaluation of guarded operands")


def guarded_rule(functions):
    check_guard_context(functions)
    check_guard_lowering(functions)
    match functions["mark_guarded"]:
        case ("function", "mark_guarded", ("params", ("exclusive", "self", "Compiler"),
              ("values", "id", "usize")), "Unit", ("block", ("bind", "test", test),
              ("branch", shape, ("block", ("bind", "index", cursor), ("bind", "src", src),
               ("bind", "k", kind), ("bind", "op", op), ("branch", select, ("block",
                ("bind", "arm", ("branch", second, ("number", "2"), ("number", "1"))),
                visit), ("unit",))), ("unit",)))):
            if (test == NAME and cursor == ("call", "spelling", LEFT, ZERO)
                    and src == ("call", "spelling", RIGHT, ZERO) and kind == ("call", "tag", ID)
                    and op == ("call", "spelling", TEST, ONE)
                    and visit == ("call", "mark_range_reads", ("call", "child", ID, scan.var("arm")), SRC, INDEX)):
                return shape, select, second
    raise ValueError("unsupported mark_guarded traversal")


def checked_rule(compiler, data):
    # Require successful type checking of exactly the unit parsed by --tree.
    if not native(compiler, data, "--compiler"):
        raise ValueError("empty compiler output")
    functions = host_functions(compiler, data)
    check_bindings(functions)
    guard, marked = check_hooks(functions)

    # The only roots visited are body children, never either bound. Every
    # recursive descent passes both spellings unchanged to a strict child.
    def walk(first):
        return ("range_loop", "j", ("number", first), ("call", "arity", ID),
                ("call", "mark_range_reads", ("call", "child", ID, scan.var("j")), SRC, INDEX))

    match functions["mark_range"]:
        case ("function", "mark_range", ("params", ("exclusive", "self", "Compiler"),
              ("values", "id", "usize")), "Unit", ("block",
              ("bind", "stop", ("call", "child", ("variable", "id"), ("number", "2"))),
              ("branch", upper, ("block",
               ("bind", "src", ("call", "spelling", ("variable", "stop"), ("number", "0"))),
               ("branch", local, ("block",
                ("bind", "index", ("call", "spelling", ("variable", "id"), ("number", "0"))),
                roots), ("unit",))), ("unit",)))) if roots == walk("3"):
            pass
        case _:
            raise ValueError("unsupported mark_range traversal")
    match functions["mark_range_reads"]:
        case ("function", "mark_range_reads", ("params", ("exclusive", "self", "Compiler"),
              ("values", "id", "usize"), ("values", "src", "index", "Bytes")), "Unit",
              ("block", ("branch", read, ("call", "note_number", leaf, ("number", "1")), ("unit",)),
               descent)) if leaf == NAME and descent == walk("0"):
            return upper, local, read, guard, marked, guarded_rule(functions)
    raise ValueError("unsupported mark_range_reads traversal")


class Proof(scan.Proof):
    def bindings(self):
        """Model the two exact local-table loops checked by host_functions."""
        n, i, k, count = z3.Ints("locals_len cursor position saved_count")
        matches = z3.Function("name_matches", z3.IntSort(), z3.BoolSort())

        # A free k stands for any position in the table. Every matching
        # binding is strictly below the cursor, even if a name repeats.
        match = z3.And(0 <= k, k < n, matches(k))

        def invariant(pos):
            return z3.And(0 <= pos, pos <= n, z3.Implies(match, k < pos))

        head = z3.And(self.fits(n), invariant(i))
        read = z3.And(head, i > 0)
        step = z3.And(read, z3.Not(matches(i - 1)))
        done = z3.And(head, z3.Or(i == 0, matches(i - 1)))
        for name, path in (("skip", step), ("found", z3.And(done, i > 0)),
                           ("missing", z3.And(done, i == 0))):
            if not self.satisfiable(name, path, n == self.maximum):
                raise ValueError(f"unreachable local lookup path: {name}")
        self.prove("start at the local count", self.fits(n), invariant(n))
        self.prove("local lookup index in bounds", read, z3.And(self.fits(i - 1), i - 1 < n))
        self.prove("local lookup decreases", step, z3.And(invariant(i - 1), i - 1 < i))
        self.prove("zero means no binding", z3.And(done, i == 0), z3.Not(match))
        self.prove("most recent matching binding", z3.And(done, i > 0),
                   z3.And(0 <= i - 1, i - 1 < n, matches(i - 1), z3.Implies(match, k <= i - 1)))

        # rewind_locals checks its saved count before popping. A successful
        # pop shortens the vector by one and preserves its remaining prefix.
        rewind = z3.And(self.fits(n), 0 <= count, count <= n, count <= i, i <= n)
        pop = z3.And(rewind, i > count)
        if not self.satisfiable("rewind", pop, count == 0, i == n, n == self.maximum):
            raise ValueError("unreachable local rewind")
        self.prove("local pop always has an element", pop, i > 0)
        self.prove("rewind decreases and preserves saved prefix", pop,
                   z3.And(self.fits(i - 1), count <= i - 1, i - 1 < i,
                          z3.Implies(z3.And(0 <= k, k < count), k < i - 1)))
        self.prove("rewind restores the saved count", z3.And(rewind, i <= count), i == count)

    def predicate(self, node, facts, path):
        # Independent atoms overapproximate parser states. Even a rejected
        # node must have enough children for each inspection along its path.
        if node in facts:
            value, required = facts[node]
            if required is not None:
                self.prove(f"child shape before inspection of {value}", path, required)
            return value
        match node:
            case ("both" | "either" as op, left, right):
                a = self.predicate(left, facts, path)
                if op == "both":
                    return z3.And(a, self.predicate(right, facts, z3.And(path, a)))
                return z3.Or(a, self.predicate(right, facts, z3.And(path, z3.Not(a))))
            case ("negate", arg):
                return z3.Not(self.predicate(arg, facts, path))
            case ("compare", a, "!=", b):
                return z3.Not(self.predicate(("compare", a, "==", b), facts, path))
            case ("yes" | "no" as value,):
                return z3.BoolVal(value == "yes")
        raise ValueError(f"unsupported selection predicate {node!r}")

    def rule(self, upper, local, read, guard, marked, guarded):
        always = z3.BoolVal(True)
        length, field, byte_slice, immutable = z3.Bools("length_node len_field Bytes immutable")
        access, variable, same_src, same_i = z3.Bools("index_node variable same_src same_i")
        stop = self.predicate(upper, {
            equals(("call", "tag", STOP), "length"): (length, None),
            equals(("call", "spelling", STOP, ONE), "len"): (field, length),
        }, always)
        self.prove("upper bound has a base name", stop, length)
        binding = {
            equals(("call", "local_type", SRC), "Bytes"): (byte_slice, None),
            ("call", "writable", SRC): (z3.Not(immutable), None),
        }
        eligible = z3.And(stop, self.predicate(local, binding, stop))
        direct = self.predicate(read, {
            equals(("call", "tag", ID), "index"): (access, None),
            ("compare", ("call", "spelling", ID, ZERO), "==", SRC): (same_src, access),
            equals(("call", "tag", OFFSET), "variable"): (variable, access),
            ("compare", ("call", "spelling", OFFSET, ZERO), "==", INDEX):
                (same_i, z3.And(access, variable)),
        }, always)
        selected = z3.And(eligible, direct)
        if not self.satisfiable("marking rule", selected):
            raise ValueError("empty marking domain")
        match = z3.And(length, field, byte_slice, immutable, access, variable, same_src, same_i)
        self.prove("exact immutable range read", always, selected == match)
        raw = scan.RELATIONS[marked](z3.If(selected, 1, 0), 1)
        self.prove("only marked reads use the macro", always, raw == selected)

        # Even a reversed range has a well-defined initial cursor. In that
        # case it executes zero iterations. A back edge preserves the same
        # endpoint snapshot through branches, nested loops and continue.
        lo, n, i = self.start, self.length, self.i
        end = z3.If(lo <= n, n, lo)
        domain = z3.And(self.fits(lo), self.fits(n))

        def invariant(pos):
            return z3.And(lo <= pos, pos <= end, self.fits(pos))

        self.prove("initial invariant", domain, invariant(lo))
        head = z3.And(domain, invariant(i))
        test = scan.RELATIONS[guard](i, n)
        entered = z3.And(head, test)
        if not self.satisfiable("last byte", entered, n == self.maximum, i == n - 1):
            raise ValueError("missing last-byte witness")
        self.prove("empty and reversed ranges skip the body", z3.And(head, n <= lo), z3.Not(test))
        self.prove("increment fits usize", entered, self.fits(i + 1))
        self.prove("inductive invariant", entered, invariant(i + 1))
        self.prove("measure decreases", entered, z3.And(0 <= n - (i + 1), n - (i + 1) < n - i))
        self.prove("normal exit", z3.And(head, z3.Not(test)), i == end)

        # Only matching immutable bindings let us identify a live length or
        # subscript with the snapshot and cursor. All others remain arbitrary.
        size, pos = z3.Ints("live_length subscript")
        frame = z3.And(self.fits(size), self.fits(pos),
                       z3.Implies(z3.And(length, field, byte_slice, immutable, same_src), size == n),
                       z3.Implies(z3.And(access, variable, same_i), pos == i))
        path = z3.And(entered, raw, frame)
        if not self.satisfiable("marked read", path):
            raise ValueError("empty read domain")
        self.prove("elided index in bounds", path, z3.And(0 <= pos, pos < size))

        # The same recursive marker and macro serve both rules. The source
        # and cursor of a comparison must each be independently immutable.
        shape, select, second = guarded
        compare, triple, cursor = z3.Bools("comparison arity_three cursor")
        usize, fixed = z3.Bools("usize fixed_index")
        binary = z3.And(compare, triple)
        shaped = self.predicate(shape, {
            equals(("call", "tag", TEST), "compare"): (compare, None),
            ("compare", ("call", "arity", TEST), "==", THREE): (triple, None),
            equals(("call", "tag", LEFT), "variable"): (cursor, binary),
            equals(("call", "tag", RIGHT), "length"): (length, binary),
            equals(("call", "spelling", RIGHT, ONE), "len"): (field, z3.And(binary, length)),
        }, always)
        self.prove("guard operands have names", shaped, z3.And(binary, cursor, length))

        # Finite tags with an additional unconstrained 'other' case. Map
        # every scalar comparison to its actual relation on usize values.
        kind, op = z3.Ints("choice_kind comparison_operator")
        choices = {k: kind == j for j, k in enumerate(("branch", "both", "either"))}
        relations = {k: op == j for j, k in enumerate(scan.RELATIONS)}
        facts = {
            **binding,
            equals(("call", "local_type", INDEX), "usize"): (usize, None),
            ("call", "writable", INDEX): (z3.Not(fixed), None),
            **{equals(KIND, k): (v, None) for k, v in choices.items()},
            **{equals(OP, k): (v, None) for k, v in relations.items()},
        }
        visit = z3.And(shaped, self.predicate(select, facts, shaped))
        other = self.predicate(second, facts, visit)
        branch, both, either = choices.values()
        positive = z3.And(relations["<"], z3.Or(branch, both))
        negative = z3.And(relations[">="], z3.Or(branch, either))
        selected = z3.And(visit, direct)
        raw = scan.RELATIONS[marked](z3.If(selected, 1, 0), 1)
        self.prove("exact immutable guarded read", always,
                   raw == z3.And(match, binary, cursor, usize, fixed, z3.Or(positive, negative)))
        self.prove("only a branch has an else child", visit, z3.Implies(other, branch))

        # The checked C templates enter the first arm or && operand on
        # true, and the second arm or || operand on false. A read nested in
        # the chosen subtree may be skipped, but cannot precede this test.
        test = z3.Or(*(z3.And(relations[k], relation(i, n)) for k, relation in scan.RELATIONS.items()))
        entered = z3.Or(z3.And(branch, z3.If(other, z3.Not(test), test)),
                        z3.And(both, test), z3.And(either, z3.Not(test)))
        frame = z3.And(self.fits(i), self.fits(n), self.fits(size), self.fits(pos),
                       z3.Implies(z3.And(length, field, byte_slice, immutable, same_src), size == n),
                       z3.Implies(z3.And(cursor, usize, fixed, access, variable, same_i), pos == i))
        path = z3.And(frame, raw, entered)
        self.prove("guarded index in bounds", path, z3.And(0 <= pos, pos < size))
        self.prove("empty input and end position skip the guarded read",
                   z3.And(frame, raw, i >= n), z3.Not(entered))
        for name, role in (("then", z3.And(branch, positive)), ("else", z3.And(branch, negative)),
                           ("&&", both), ("||", either)):
            if not self.satisfiable(name, path, role, n == self.maximum, i == n - 1):
                raise ValueError(f"missing last-byte witness for {name}")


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
        proof.bindings()
        checks[bits] = {"usize_max": proof.maximum, "goals": proof.goals}
    return {
        "proved": ["mark_range", "mark_guarded"], "checks": checks,
        "supporting_loops": ["find_local", "rewind_locals"],
        "compiler_source_sha256": sha256(data).hexdigest(),
        "slopc_sha256": binary, "runtime_helpers_sha256": HELPERS,
        "solver": {"z3": z3.get_version_string(), "logic": scan.LOGIC, **scan.OPTIONS},
        "requires": "valid immutable Bytes storage and usize indices or endpoints, including reversed ranges",
        "invariant": "lo <= i <= max(lo, stop) and both the length snapshot and binding are stable",
        "ensures": "direct reads marked by a range or a branch or short-circuit guard satisfy 0 <= i < s.len",
        "assumes": ["native parser, unique child nodes and typed compiler input", "this translation and Z3",
                    "valid local storage, stable name equality, pop preserves the remaining prefix",
                    "unshadowed active locals, correct writable flags and no mutation of immutable bindings",
                    "numeric annotations on other node roles never alias the private index NAME",
                    "C template expansion, expression evaluation and control flow preserve the checked guards"],
        "unproved": ["body termination", "backing storage lifetime", "other compiler tables and their callers",
                     "C compiler, runtime and other passes"],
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
