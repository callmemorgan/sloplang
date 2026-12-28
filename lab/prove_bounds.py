"""Check the source rules for SL_AT_PROVEN in byte ranges and guarded subtrees."""

import sys
from collections import Counter
from hashlib import sha256

import z3

from lab import prove_scan as scan
from lab.proof_cli import run_compiler
from lab.proof_kinds import (
    check_facts,
    check_kinds,
    check_types,
    kind_cases,
    kind_is,
    node_is,
    string,
    type_is,
)
from tools.focus import DEFAULT_COMPILER, ROOT, declarations, native

# Bytes, at and the two macro expansions. This detects drift in the reviewed
# snippets only. It does not verify C evaluation or backing storage lifetimes.
HELPERS = "39430d0fb53c974bb5b2f7b0911e0e4611f1925f9500c1fd3e6b22bbe5bd06d1"


def check_runtime():
    data = (ROOT / "bootstrap/runtime.h").read_bytes().replace(b"\r\n", b"\n")
    trusted = (scan.reviewed_bytes(data) + scan.reviewed_section(data, b"static inline uint8_t at(")
               + scan.reviewed_section(data, b"#ifdef SLOP_KEEP_CHECKS\n#define SL_AT_PROVEN(", b"#endif"))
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


def check_node_table_use(node):
    """Only fresh constructors may append to the table. No slot replacement."""
    table = ("field", "self", "nodes")
    match node:
        case ("project", _, "len") | ("slot_index", _, _):
            return
        case ("method", _, "push", ("call", "SyntaxNode", *_)):
            # host_functions checks each constructor and its owner.
            return
        case ("borrow_mut", "self", "nodes"):
            raise ValueError("review mutable syntax node table loan")
        case _ if table in node:
            raise ValueError("review syntax node table mutation")
    if node[0] == "store":
        place = node[1]
        if place[:2] == ("slot_index", table):
            raise ValueError("review whole syntax node write")
        # A write through a subfield of a protected field is also a write.
        while place[0] == "project":
            place = place[1]
            if (place[0] == "project" and place[1][:2] == ("slot_index", table)
                    and place[2] in ("fact", "kind", "first", "count")):
                raise ValueError("review nested syntax node write")


def check_lambda_nodes(functions, calls):
    """Only a lambda can turn into a provider. Restore only its saved arity."""
    slot = ("slot_index", ("field", "self", "nodes"), ID)
    link, kind, count = (("project", slot, f) for f in ("link", "kind", "count"))
    size = ("call", "arity", ID)
    saved = scan.var("count")
    test = ("both", node_is(ID, "lambda"), ("compare", size, ">", ONE))
    bind = ("block", ("call", "ensure", test, string("expected lambda syntax")),
            ("bind", "count", size), ("store", link, ("call", "InlineArgs", saved)),
            ("store", kind, scan.var("KVariable")), ("store", count, ONE))
    undo = ("block", ("store", kind, scan.var("KLambda")), ("store", count, saved))
    restore = ("match", link, ("arm", "InlineArgs", "count", undo),
               ("arm", "LambdaPart", "node", ("unit",)), ("arm", "ImportedFile", "file", ("unit",)),
               ("arm", "InstanceParent", "parent", ("unit",)), ("arm", "NoLink", ("unit",)))
    if (functions["bind_lambda"][-1] != bind or functions["restore_lambda"][-1] != restore
            or any(calls[name] != 1 for name in ("InlineArgs", "bind_lambda", "restore_lambda"))
            or ("call", "bind_lambda", ID) not in nodes(functions["lift_lambda"])
            or ("call", "restore_lambda", scan.var("before")) not in nodes(functions["isolate_case"])):
        raise ValueError("review lambda provider or preview transformation")
    # Synthetic headers cannot supply expression nodes or proven reads.
    headers = {scan.var(k) for k in ("KName", "KValues", "KParams", "KFunction")}
    for name, fn in functions.items():
        for call in nodes(fn):
            if call[:2] == ("call", "header_node") and call[2] not in headers:
                if name != "infer_result" or call != (
                        "call", "header_node", scan.var("KTypeApply"), ID, scan.var("start"), string("")):
                    raise ValueError("review synthetic header kind")
    n, first, offset, item = map(scan.var, ("n", "first", "offset", "item"))
    table = ("field", "self", "nodes")
    children = ("field", "self", "children")
    copy = ("range_loop", "i", ZERO, ("field", "node", "count"),
            ("bind", "item", ("call", "child", n, scan.var("i"))),
            ("call", "ensure", ("both", ("compare", item, ">=", first), ("compare", item, "<", n)),
             string("invalid lambda tree")),
            ("method", children, "push", ("call", "NodeId", ("add", item, offset))))
    body = functions["lambda_body"][-1]
    if (body[-2] != ("bind", "offset", ("sub", ("project", table, "len"), first))
            or body[-1][:-1] != ("range_loop", "n", first, scan.var("site"),
                                 ("bind", "node", ("slot_index", table, n)),
                                 ("bind", "start", ("project", children, "len")), copy)
            or body[-1][-1][:3] != ("method", table, "push")):
        raise ValueError("review lambda body copy")


def check_filter_nodes(functions, calls):
    """Only the consumer's child interval can change. Keep all operands once, in order."""
    def call(name, *args):
        return ("call", name, *args)

    stage, count, head, first, i = map(scan.var, ("stage", "count", "head", "first", "i"))
    args, saved = ("field", "self", "children"), ("field", "self", "filters")
    slot = ("slot_index", ("field", "self", "nodes"), ID)
    start, size = ("project", slot, "first"), ("project", slot, "count")
    length = ("bind", "count", call("arity", ID))

    def guard(node, n, op, bound, message):
        return call("ensure", ("both", node_is(node, "call"), ("compare", n, op, bound)), string(message))

    def push(name):
        return ("method", args, "push", call("NodeId", scan.var(name)))

    target = ("branch", node_is(head, "type_apply"), call("child", head, ZERO), head)
    fuse = (
        "block", guard(ID, call("arity", ID), ">", ONE, "expected a consumer call"),
        ("bind", "stage", OFFSET),
        guard(stage, call("arity", stage), "==", THREE, "expected a filter stage"),
        length, ("bind", "first", ("project", args, "len")), ("bind", "head", NAME),
        ("bind", "source", call("child", stage, ONE)), ("bind", "keep", call("child", stage, TWO)),
        push("head"), push("source"), push("keep"),
        ("range_loop", "i", TWO, count, ("bind", "arg", call("child", ID, i)), push("arg")),
        ("bind", "saved", start),
        ("method", saved, "push", call("FilterSite", call("NodeId", ID), scan.var("saved"))),
        ("store", start, call("ChildOffset", first)), ("store", size, ("add", count, ONE)),
        call("rename_node", call("child", stage, ZERO), string("0S_filter")),
        call("rename_node", stage, call("original", target)))
    restore = ("range_loop", "i", ZERO, ("project", saved, "len"),
               ("bind", "run", ("slot_index", saved, i)),
               ("bind", "id", ("project", ("field", "run", "call"), "raw")), length,
               guard(ID, count, ">=", THREE, "invalid filter expansion"),
               ("store", start, ("field", "run", "first")), ("store", size, ("sub", count, ONE)))
    if (functions["fuse_filter"][-1] != fuse or functions["restore_filters"][-1] != (
            "block", restore, ("method", saved, "clear"))
            or calls["fuse_filter"] != 1
            or call("fuse_filter", ID) not in nodes(functions["resolve_filter"])
            or calls["restore_filters"] != 1
            or functions["reparse_case"][-1][1] != call("restore_filters")):
        raise ValueError("review scoped filter operand order or restoration")
    for name, fn in functions.items():
        if name not in ("fuse_filter", "restore_filters") and any(
                saved in node or node[:3] == ("borrow_mut", "self", "filters") for node in nodes(fn)):
            raise ValueError("review scoped filter table use")


def host_functions(compiler, data):
    """Check the live Slop tables that supply mutability and marker facts."""
    program = [scan.tree(node, data) for node in declarations(compiler, data)]
    functions = {fn[1]: fn for fn in program if fn[0] == "function"}
    records = {r[1]: r for r in program if r[0] == "record"}
    check_kinds(program, functions, records)
    check_types(program, functions, records)
    calls = scan.call_counts(*functions.values())
    check_facts(program, functions)
    check_lambda_nodes(functions, calls)
    check_filter_nodes(functions, calls)
    signatures = scan.prelude_signatures(functions)
    scan.check_registration(signatures, "baseline", "host", "in Compiler", "")
    if any(scope != "legacy" and functions.keys() & set(names.split(" ")) for scope, _, _, names in signatures):
        raise ValueError("prelude shadows a Slop function")
    if records.get("Binding") != ("record", "Binding", ("field_decl", "name", "Bytes"),
                                  ("field_decl", "ty", "Type"), ("field_decl", "writable", "Bool")):
        raise ValueError("review local binding layout")
    for ty_name in ("NodeId", "ChildOffset"):
        if records.get(ty_name) != ("record", ty_name, ("field_decl", "raw", "usize")):
            raise ValueError("review compiler tree index types")
    for field, item in (("locals", "Binding"), ("nodes", "SyntaxNode"),
                        ("stack", "NodeId"), ("children", "NodeId")):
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
            or functions["bind_local"][2] != (
                "params", exclusive, ("values", "name", "Bytes"), ("values", "ty", "Type"),
                ("values", "can_write", "Bool"))
            or functions["bind_local"][-1] != (
                "method", table, "push", ("call", "Binding", name, ty, scan.var("can_write")))
            or functions["find_local"][-1] != (
                "block", ("mutable", "i", length), ("loop", search, i, ("assign", "i", prev)), i)
            or functions["binding_type"][-1] != (
                "block", lookup, ("branch", found, ("project", item, "ty"), scan.var("TUnknown")))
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
    position = syntax.index(("field_decl", "fact", "NodeFact"))
    constructors = [(name, call) for name, fn in functions.items() for call in nodes(fn)
                    if call[:2] == ("call", "SyntaxNode")]
    sources = {"append_node": scan.var("kind"), "clone_tree": ("field", "node", "kind"),
               "header_node": scan.var("kind"), "lambda_body": ("field", "node", "kind")}
    kind = syntax.index(("field_decl", "kind", "NodeKind"))
    if (sorted(name for name, _ in constructors) != sorted(sources)
            or any(len(call) != len(syntax) or call[position] != scan.var("NoFact") for _, call in constructors)):
        raise ValueError("review initial numeric markers")
    for field in ("restricted", "hidden"):
        visibility = syntax.index(("field_decl", field, "Bool"))
        flags = {"append_node": ("no",), "clone_tree": ("field", "node", field),
                 "header_node": ("no",), "lambda_body": ("no",)}
        if any(call[visibility] != flags[name] for name, call in constructors):
            raise ValueError("review record constructor visibility")
    entry = scan.var("entry")
    root = ("call", "append_node", ("call", "node_kind", entry), ("call", "source_start", entry),
            ("call", "source_end", entry), ("project", ("field", "self", "stack"), "len"))
    if (any(call[kind] != sources[name] for name, call in constructors)
            or ("bind", "node", ("slot_index", ("field", "self", "nodes"), ID)) not in nodes(functions["clone_tree"])
            or functions["collect_declarations"][-1][-2:] != (("bind", "entry", ("call", "module_root", ZERO)), root)
            or calls["append_node"] != 2):
        raise ValueError("review syntax node kind storage")
    # Assigning one union value replaces the previous variant. The
    # arguments of note_number must retain their order as both are usize.
    n = scan.var("n")
    checked = ("call", "check_node", n)
    slot = ("slot_index", ("field", "self", "nodes"), n)
    # The third child of a conditional exists only when count is three.
    # Check the stored child interval on both fresh and cloned nodes.
    children, start = ("field", "self", "children"), scan.var("start")
    first_at = syntax.index(("field_decl", "first", "ChildOffset"))
    count_at = syntax.index(("field_decl", "count", "usize"))
    intervals = {"append_node": (("call", "ChildOffset", scan.var("first")), count),
                 "clone_tree": (("call", "ChildOffset", start), ("sub", ("project", children, "len"), start)),
                 "lambda_body": (("call", "ChildOffset", start), ("field", "node", "count"))}
    intervals["header_node"] = intervals["clone_tree"]
    size = ("project", slot, "count")
    first = ("project", ("project", slot, "first"), "raw")
    child = ("project", ("slot_index", children, ("add", first, i)), "raw")
    if (any((call[first_at], call[count_at]) != intervals[name] for name, call in constructors)
            or functions["arity"][-1] != ("block", checked, size)
            or functions["child"][-1] != (
                "block", checked, ("call", "ensure", ("compare", i, "<", size),
                                   ("string", '"child index out of range"')), child)):
        raise ValueError("review syntax child count or lookup")
    fact = ("project", slot, "fact")
    if (functions["node_fact"][-1] != ("block", checked, fact)
            or functions["set_fact"][-1] != ("block", checked, ("store", fact, scan.var("fact")))
            or functions["note_number"][2] != ("params", exclusive, ("values", "n", "value", "usize"))
            or functions["note_number"][-1] != ("call", "set_fact", n, ("call", "NumberFact", scan.var("value")))
            or functions["annotate"][-1] != ("call", "set_fact", ID, ("call", "HasType", scan.var("t")))):
        raise ValueError("review numeric marker storage")
    # Public declaration offsets now live outside the fact slot. Only
    # note_number may construct a numeric fact. The lambda and filter
    # updates checked above never touch a marked read or addition.
    stores = []
    roles = {scan.var(role) for role in ("ResultCall", "EmptyConstructor", "GenericCase", "VectorCall", "OwningRecord")}
    for name, fn in functions.items():
        for node in nodes(fn):
            check_node_table_use(node)
            if name in ("bind_lambda", "restore_lambda", "fuse_filter", "restore_filters"):
                continue
            match node:
                case ("store", ("project", ("slot_index", ("field", "self", "nodes"), _), "fact" | "kind"), _):
                    stores.append((name, node))
                case ("store", ("project", ("slot_index", ("field", "self", "nodes"), target), "first" | "count"), _):
                    # Only the program root grows or loses declarations.
                    if (name not in ("append_declaration", "detach_template") or target != scan.var("program")
                            or fn[-1][:2] != ("block", ("bind", "program", ("call", "root")))):
                        raise ValueError("review syntax child interval write")
                case ("call", "set_fact", _, value) if name not in ("annotate", "note_number") and value not in roles:
                    raise ValueError("review direct numeric marker write")
    if (stores != [("set_fact", ("store", fact, scan.var("fact")))]
            or calls["NumberFact"] != 1):
        raise ValueError("review direct numeric marker or syntax kind writes")
    return functions


def check_state_writes(functions):
    # Only the compiler path may write context fields or table slots.
    n, t, writing, place, slot = map(scan.var, ("n", "t", "writing", "place", "slot"))
    local = ("call", "binding_type", ("call", "spelling", n, ZERO))
    field = ("both", node_is(n, "field"), ("call", "context_type", ("call", "read_type", local)))
    baseline = ("call", "return_type", ("string", '"baseline"'))
    state = ("call", "TNamed", ("string", '"CompilerState"'))
    if (functions["hosted"][-1] != ("both", ("call", "compiler_mode"), type_is(baseline, "TCompilerIn"))
            or functions["state_type"][-1] != ("both", ("compare", t, "==", state), ("call", "hosted"))
            or functions["context_type"][-1] != ("either", type_is(t, "TCompilerIn"), type_is(t, "TParserIn"))
            or functions["state_field"][-1] != field):
        raise ValueError("review compiler context fields")
    # Reads erase the permission on a mutable context. Named record and
    # vector loans must retain the underlying key. Ordinary values pass through.
    ty = scan.var("ty")
    key = ("call", "type_key", ty)
    read = ("branch", ("call", "record_loan", ty), ("call", "parse_type", key), ty)
    read = ("branch", ("call", "slice_loan", ty), ("call", "TVectorView", key), read)
    read = ("branch", ("call", "vector_loan", ty), ("call", "TVector", key), read)
    read = ("branch", ("either", type_is(ty, "TByteSlot"), type_is(ty, "TByteLoan")), scan.var("TByteVec"), read)
    for context in ("TCompiler", "TParser"):
        read = ("branch", type_is(ty, context + "Mut"), scan.var(context + "In"), read)
    if functions["read_type"][-1] != read:
        raise ValueError("review context or loan read type")
    match functions["check_state_field"][-1], functions["check_table"][-1]:
        case (("block", ("call", "need", valid, _, _), ("bind", "t", base), ("call", "need", permission, _, _), _),
              ("block", check, ("call", "need", vector, _, _))) if (
                valid == ("both", ("call", "state_field", n), ("call", "hosted")) and base == local
                and permission == ("either", ("either", ("negate", writing), type_is(t, "TCompilerMut")),
                                   type_is(t, "TParserMut"))
                and check == ("call", "check_state_field", n, writing)
                and vector == ("call", "vector", ("call", "inferred_type", n))):
            pass
        case _:
            raise ValueError("review compiler state write permission")
    dispatch = [a[2] for a in nodes(functions["check_stmt"]) if a[:2] == ("branch", kind_is(KIND, "store"))]
    child = ("call", "child", place, ZERO)
    nested = ("both", node_is(place, "project"), node_is(child, "slot_index"))
    for action in ("check", "emit"):
        if functions[action + "_store"][-1] != (
                "branch", ("call", "compiler_mode"), ("call", action + "_state_store", ID),
                ("call", action + "_field_store", ID)):
            raise ValueError("review compiler state stores")
    check_field_stores(functions)
    match functions["check_state_store"][-1]:
        case ("block", ("call", "need", ("call", "hosted"), _, _), ("bind", "place", target), _,
              ("branch", test, ("block", ("bind", "slot", source), table, _, _), direct), _, _) if (
                dispatch == [("call", "check_store", ID)] and target == NAME and test == nested and source == child
                and table == ("call", "check_table", ("call", "child", slot, ZERO), ("yes",))
                and direct == ("call", "check_state_field", place, ("yes",))):
            return
    raise ValueError("review compiler state stores")


def check_field_stores(functions):
    # Follow only the base of each projection or index. A store must end
    # at a writable binding, never an immutable Bytes or a guarded index.
    base, site, place = map(scan.var, ("base", "site", "place"))
    match functions["check_field_store"][-1]:
        case ("block", ("bind", "place", target), _, _, ("call", "check_named_path", checked),
              ("call", "check_store_path", path, store), *_) if target == NAME and checked == path == place and store == ID:
            pass
        case _:
            raise ValueError("review field store permission")
    fields = ("either", ("either", kind_is(KIND, "field"), kind_is(KIND, "length")), kind_is(KIND, "project"))
    indices = ("either", kind_is(KIND, "index"), kind_is(KIND, "slot_index"))
    descend = ("call", "check_store_path", base, site)
    immutable = ("negate", ("call", "writable", ("call", "text", ID)))
    match functions["check_store_path"][-1]:
        case ("block", ("bind", "k", tag),
              ("branch", field, ("block", ("bind", "base", parent), _, _, ("call", "field_access", _, _, ("yes",)), first),
               ("branch", index, ("block", ("bind", "base", vector), ("call", "need", ("both", ("both", kind, _), _), _, _), second),
                ("branch", variable, third, ("block", ("call", "need", name, _, _),
                 ("branch", guard, ("block", ("call", "error_at", *_)))))))) if (
                tag == ("call", "node_kind", ID) and field == fields and index == indices
                and parent == vector == NAME and first == second == descend
                and kind == ("call", "vector", ("call", "inferred_type", base))
                and variable == kind_is(KIND, "variable") and third == ("call", "check_store_path", NAME, site)
                and name == kind_is(KIND, "name") and guard == immutable):
            return
    raise ValueError("review field store path")


def check_bindings(functions):
    # These checks tie the frame assumptions to the active binding rules.
    # They do not model all scopes or the implementation of the local table.
    # A stored function's name gets two more checks, which only report.
    name, ty, target = map(scan.var, ("name", "ty", "target"))
    stored = ("branch", ("call", "function_value", ty), ("block", ("call", "callback_binding", ID)))
    match functions["callback_binding"][-1]:
        case ("block", ("bind", "n", _), ("bind", "conflict", _), ("call", "need", entry, ("variable", "site"), _),
              ("call", "need", _, ("variable", "site"), _)) if entry == ("compare", scan.var("n"), "!=", string("old")):
            pass
        case _:
            raise ValueError("review stored function names")
    match functions["bind"][-1]:
        case ("block", ("bind", "name", ("call", "text", ("variable", "id"))), _,
              ("call", "need", unique, ("variable", "id"), _), named, push):
            if (named != stored or unique != type_is(("call", "binding_type", name), "TUnknown")
                    or push != ("call", "bind_local", name, ty, scan.var("can_write"))):
                raise ValueError("review shadowing and binding mutability")
        case _:
            raise ValueError("unsupported binding setup")
    check_state_writes(functions)
    kind, value = KIND, scan.var("value")
    typed = ("either", kind_is(kind, "typed_bind"), kind_is(kind, "typed_mutable"))
    binding = ("either", ("either", kind_is(kind, "bind"), kind_is(kind, "mutable")),
               ("call", "typed_binding", kind))
    changing = ("either", kind_is(kind, "mutable"), kind_is(kind, "typed_mutable"))
    if (functions["typed_binding"][-1] != typed or functions["is_binding"][-1] != binding
            or functions["initializer"][-1] != ("call", "child", ID, ("sub", ("call", "arity", ID), ONE))):
        raise ValueError("review typed binding or initializer")
    # Both the baseline reference and an owning union Result must stay immutable.
    prior = ("both", ("both", ("both", type_is(ty, "TCompilerIn"), kind_is(kind, "bind")), ("call", "hosted")),
             ("call", "named_call", value, ("string", '"baseline"')))
    basic = ("either", ("call", "value_type", ty), ("call", "scoped_type", ty))
    file = ("call", "staged_type", ty)
    immutable_file = ("either", ("negate", scan.var("changing")), ("negate", file))
    union = ("both", ("negate", scan.var("changing")), ("call", "union_result", ty))
    allowed = ("either", ("either", ("either", basic, file), union), scan.var("prior"))
    assignment = kind_is(kind, "assign")
    dispatch = ("either", assignment, ("call", "is_binding", kind))
    match_value = ("both", node_is(value, "match"), ("negate", ("call", "compiler_mode")))
    assign = ("branch", ("call", "scoped_type", ty),
              ("call", "error_at", target, ("call", "replace_hint", target, value, ty)),
              ("branch", match_value, ("call", "check_match", value, ty, ("yes",)), ("call", "check", value, ty)))
    initialize = ("branch", match_value, ("call", "check_match", value, scan.var("want"), ("yes",)),
                  ("call", "check_init", value, scan.var("changing"), scan.var("want")))
    arms = [n[2] for n in nodes(functions["check_stmt"]) if n[:2] == ("branch", dispatch)]
    match arms:
        case [("block", ("bind", "target", dest), ("bind", "value", initializer),
               ("branch", test,
                ("block", ("bind", "name", read), ("bind", "ty", local), _, ("call", "need", writable, _, _), write),
                ("block", ("bind", "changing", mutable), ("mutable", "want", ("variable", "TUnknown")),
                 ("branch", annotated, ("block", ("bind", "ref", ref), _, ("assign", "want", want), _, _)),
                 init, ("bind", "ty", actual), ("bind", "prior", special),
                 ("call", "need", immutable, _, _), ("call", "need", valid, _, _),
                 bind, note)))]:
            if (dest == NAME and initializer == ("call", "initializer", ID) and test == assignment
                    and read == ("call", "text", target) and local == ("call", "binding_type", name)
                    and writable == ("call", "writable", name) and mutable == changing
                    and annotated == ("call", "typed_binding", kind) and ref == OFFSET
                    and want == ("call", "type_at", scan.var("ref"))
                    and write == assign and init == initialize and immutable == immutable_file
                    and actual == ("call", "inferred_type", value) and special == prior and valid == allowed
                    and bind == ("call", "bind", target, ty, scan.var("changing"), ("no",))
                    and note == ("call", "annotate", ID, ty)):
                return
    raise ValueError("review assignment or local mutability")


def check_comparison(functions, comparison):
    # Guards compare scalar usize values. They must reach operation, while
    # NodeKind and Type use the generated structural comparison.
    def tests(tree, connective):
        if tree[0] == connective:
            yield from tests(tree[1], connective)
            yield from tests(tree[2], connective)
        else:
            yield tree

    t = scan.var("t")
    builtins = tuple(type_is(t, tag) for tag in ("TUsize", "TU8", "TBool", "TBytes"))
    numeric = ("both", ("negate", ("call", "compiler_mode")),
               ("either", type_is(t, "TF64"), ("call", "integer_type", t)))
    if (tuple(tests(functions["scalar"][-1], "either")) != (*builtins, numeric)
            or ("negate", ("call", "scalar", t)) not in tests(functions["nominal_name"][-1], "both")
            or functions["type_id"][-1] != (
                "branch", ("call", "nominal_name", t), ("call", "declaration_id", ("call", "type_key", t), ("yes",)), ZERO)):
        raise ValueError("review scalar comparison dispatch")
    prefix = ("branch", equals(("call", "spelling", ID, ONE), "=="), string("(eq_"), string("(!eq_"))
    if comparison != (
            "block", ("bind", "t", ("call", "inferred_type", NAME)),
            ("branch", ("compare", ("call", "type_id", t), "==", ZERO),
             ("call", "render", ID, ("call", "operation", ID, KIND)),
             ("block", ("call", "write", prefix), ("call", "write", ("call", "type_key", t)),
              ("call", "render", ID, string("($0, $2))"))))):
        raise ValueError("review comparison lowering in write_expr")


def expression_cases(functions):
    # Arithmetic on non-usize types, explicit binary modes and bitwise
    # operators can bypass the main match. Comparisons and indices must reach their own cases.
    add, sub, binary, minus, complement = [
        kind_is(KIND, name) for name in ("add", "sub", "binary", "minus", "complement")]
    arithmetic = ("either", ("either", ("either", ("either", add, sub), binary), minus), complement)
    explicit = ("both", binary, ("call", "machine_op", ("call", "spelling", ID, ONE)))
    bypass = ("both", ("call", "arithmetic_op", KIND),
              ("either", ("either", ("compare", ("call", "inferred_type", ID), "!=", scan.var("TUsize")), complement), explicit))
    binding = ("bind", "k", ("call", "node_kind", ID))
    want = scan.var("want")
    # Only a callback type can leave the match. Everything after that test
    # decides which callback values still need a signature check.
    match functions["supplies_callback"][-1]:
        case ("both", callback, _) if callback == ("compare", ("call", "callback_id", want), "!=", ZERO):
            pass
        case _:
            raise ValueError("review callback values")
    match functions["write_expr"][-1], functions["check_as"][-1]:
        case (("block", writer, ("branch", guard, _, emitted)),
              ("block", checker, _, ("branch", callback, _, checked), *_)) if (
                writer == checker == binding and guard == bypass and functions["arithmetic_op"][-1] == arithmetic
                and callback == ("call", "supplies_callback", ID, want)):
            arms = kind_cases(emitted, "write_expr")
            check_comparison(functions, arms["KCompare"])
            return kind_cases(checked, "check_as"), arms
    raise ValueError("review expression kind or arithmetic dispatch")


def range_guard(functions):
    # The induction variable is immutable. Check both endpoints before
    # binding it. From slot three skip only contiguous logical clauses.
    is_range = kind_is(KIND, "range_loop")
    loop = kind_is(KIND, "loop")
    group = ("either", ("either", kind_is(KIND, "block"), loop), is_range)
    binding = ("bind", "k", ("call", "node_kind", ID))
    i = scan.var("i")
    end = ("call", "arity", ID)
    more = ("both", ("compare", i, "<", end), node_is(("call", "child", ID, i), "invariant"))
    advance = ("loop", more, ("sub", end, i), ("assign", "i", ("add", i, ONE)))
    if (functions["after_invariants"][-1] != (
            "block", ("mutable", "i", scan.var("first")),
            ("branch", ("call", "contracts_allowed"), ("block", advance)), i)
            or functions["statement_start"][-1] != (
                "block", binding, ("branch", is_range, ("call", "after_invariants", ID, THREE),
                                   ("branch", loop, ("add", ("call", "after_invariants", ID, ONE), ONE), ZERO)))):
        raise ValueError("unsupported loop body boundary")
    # The same boundary must select the emitted statements. A logical
    # clause must never be substituted for the executable measure.
    key = scan.var("key")
    dispatch = ("either", ("either", kind_is(KIND, "block"), is_range), loop)
    arm = ("block", binding, ("bind", "first", ("branch", dispatch, ("call", "statement_start", ID), ONE)),
           ("call", "sequence", ID, scan.var("first"), end))
    measure = ("call", "operand", ID, ("call", "after_invariants", ID, ONE))
    for char, expected in (("*", arm), ("m", measure)):
        pick = ("compare", key, "==", string(char))
        if [n[2] for n in nodes(functions["render"]) if n[:2] == ("branch", pick)] != [expected]:
            raise ValueError("review loop statement or measure slot")
    match functions["check_stmt"][-1]:
        case ("block", kind, ("branch", dispatch, ("block", ("bind", "base", ("call", "local_count")),
              ("bind", "range", test), ("branch", ("variable", "range"), setup, _), body, rewind), _)):
            usize = scan.var("TUsize")
            expected = ("block", ("call", "check", OFFSET, usize),
                        ("call", "check", ("call", "child", ID, TWO), usize),
                        ("call", "mark_range", ID), ("call", "bind", NAME, usize, ("no",), ("no",)))
            first = ("call", "statement_start", ID)
            if (kind != binding or dispatch != group or test != is_range or setup != expected
                    or body != ("call", "statements_of", ID, first, ("call", "arity", ID))
                    or rewind != ("call", "rewind_locals", scan.var("base"))):
                raise ValueError("unsupported range setup")
        case _:
            raise ValueError("unsupported statement checker")
    if functions["spelling"][-1] != ("call", "text", ("call", "child", ID, INDEX)):
        raise ValueError("review spelling lookup")
    # Keep the C loop skeleton fixed, but actually prove its guard. The
    # lower bound and snapshot precede the test. ++ also runs on continue.
    writer = functions["write_stmt"][-1]
    if (writer[:2] != ("block", binding) or scan.call_counts(writer)["emit_loop"] != 1
            or not any(n[:3] == ("branch", ("either", is_range, loop), ("call", "emit_loop", ID, is_range))
                       for n in nodes(writer))):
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

    return guard


def check_hooks(functions, emitted):
    guard = range_guard(functions)
    events = Counter(n[:2] for fn in functions.values() for n in nodes(fn) if n[0] in ("call", "string"))
    for name, count in (("mark_range", 1), ("mark_guarded", 3), ("mark_range_reads", 3)):
        if events["call", name] != count:
            raise ValueError(f"unexpected callers of {name}")
    if sum(n for (kind, text), n in events.items() if kind == "string" and "SL_AT_PROVEN" in text) != 1:
        raise ValueError("unexpected use of the byte access macro")
    for name in ("check_local", "check_stmt", "check_as", "check_op"):
        if scan.call_counts(functions[name])["note_number"]:
            raise ValueError(f"review extra numeric annotations in {name}")

    base_type = ("call", "inferred_type", NAME)
    vector = ("either", ("call", "vector", base_type), ("call", "vector_view", base_type))
    match emitted["KIndex"]:
        case ("branch", test, ("call", "emit_vector_read", vector_node), ("call", "render", byte_node,
              ("branch", ("compare", ("call", "number_of", leaf), op, ("number", "1")),
               ("string", '"SL_AT_PROVEN(v_$0, $1)"'), ("string", '"at(v_$0, $1)"')))) if (
                test == vector and vector_node == byte_node == ID and leaf == NAME and op in scan.RELATIONS):
            return guard, op
    raise ValueError("unsupported index emitter")


def check_guard_context(functions, checked):
    # Each call sees the active environment of its test. No intervening
    # bindings or rewinds. Only a value-producing branch needs both arms.
    boolean = scan.var("TBool")
    condition = ("call", "check", NAME, boolean)
    hook = ("call", "mark_guarded", ID)
    other = ("call", "child", ID, TWO)
    branch = kind_is(KIND, "branch")
    logical = ("either", kind_is(KIND, "both"), kind_is(KIND, "either"))
    full = ("compare", ("call", "arity", ID), "==", THREE)
    statement = ("block", condition, hook, ("call", "check_stmt", OFFSET),
                 ("branch", full, ("block", ("call", "check_stmt", other))))
    if [n[2] for n in nodes(functions["check_stmt"]) if n[:2] == ("branch", branch)] != [statement]:
        raise ValueError("unsupported guarded read hook in check_stmt")
    last = ("call", "child", ID, ("sub", ("call", "arity", ID), ONE))
    pair = ("call", "check_pair", scan.var("first"), scan.var("last"), boolean)
    match functions["check_op"][-1]:
        case ("block", ("bind", "first", first), ("bind", "last", end),
              ("branch", comparison, _, ("branch", short_circuit, arm, _))) if (
                first == NAME and end == last and comparison == kind_is(KIND, "compare") and short_circuit == logical
                and arm == ("block", pair, hook, ("call", "annotate", ID, boolean))):
            pass
        case _:
            raise ValueError("unsupported guarded read hook in check_op")
    if (checked["KBranch"] != (
            "block", ("call", "need", full, ID, string(
                "an if without else gives no value. Write if c then a else b, or put a value on the line below it")),
            condition, hook, ("bind", "yes", OFFSET),
            ("call", "check_pair", scan.var("yes"), other, scan.var("want")),
            ("bind", "ty", ("call", "inferred_type", scan.var("yes"))), ("call", "annotate", ID, scan.var("ty")))
            or any(checked[k] != ("call", "check_op", ID, KIND, scan.var("want"))
                   for k in ("KBoth", "KEither", "KCompare"))):
        raise ValueError("unsupported guarded read hook in check_as")

    check_loans(functions)


def check_loans(functions):
    # An exclusive parameter or explicit loan can update a place. The
    # checker must mark the former writable and reject the latter on a let.
    g, mode, t = map(scan.var, ("g", "mode", "t"))
    reference = ("call", "child_type", g, ("sub", ("call", "arity", g), ONE))
    plain = ("either", ("call", "value_type", t), ("compare", ("call", "callback_id", t), "!=", ZERO))
    byte_name = equals(("call", "original", ("call", "child", g, reference[-1])), "u8")
    legacy = ("both", ("both", kind_is(mode, "borrowed"), type_is(t, "TU8")), byte_name)
    slice_mode = ("both", kind_is(mode, "borrowed"), ("negate", ("call", "compiler_mode")))
    slice_input = ("both", ("call", "value_type", t), ("negate", ("call", "resource", t)))
    view = ("call", "TVectorView", ("call", "join_bytes", string("0V"), ("call", "type_key", t)))
    file = ("both", ("either", kind_is(mode, "values"), kind_is(mode, "shared")), ("call", "staged_file", t))
    match functions["param_type"][-1]:
        case ("block", ("bind", "mode", kind), ("bind", "t", ty),
              ("branch", staged, handle, ("branch", value, result, ("branch", borrowed, byte_slice, ("branch", typed, form,
               ("branch", lent, loan, _)))))) if (
                staged == file and handle == t
                and kind == ("call", "node_kind", g) and ty == reference
                and value == ("both", kind_is(mode, "values"), plain) and result == t
                and borrowed == legacy and byte_slice == scan.var("TBytes")
                and typed == slice_mode and form == ("call", "slice_type", t)
                and functions["slice_type"][-1] == ("branch", slice_input, view, scan.var("TUnknown"))
                and lent == ("both", kind_is(mode, "exclusive_slice"), ("negate", ("call", "compiler_mode")))
                and loan == ("call", "writable_slice", t)
                and functions["writable_slice"][-1] == ("block", ("bind", "view", form), (
                    "branch", type_is(scan.var("view"), "TUnknown"), scan.var("TUnknown"),
                    ("call", "TSliceLoan", ("call", "type_key", scan.var("view")))))):
            pass
        case _:
            raise ValueError("review parameter type conversion")
    slot = ("both", ("negate", ("call", "compiler_mode")), ("call", "writable_group", g))
    if functions["writable_group"][-1] != ("either", node_is(g, "exclusive"), node_is(g, "exclusive_slice")):
        raise ValueError("review writable parameter modes")
    inspect = list(nodes(functions["inspect"]))
    parameter = ("call", "child", scan.var("g"), scan.var("j"))
    bindings = [n for n in inspect if n[:3] == ("call", "bind", parameter)]
    key = ("call", "type_key", t)
    loan = ("branch", ("call", "aggregate_owner", t), ("call", "TRecordLoan", key), t)
    loan = ("branch", type_is(t, "TByteVec"), scan.var("TByteLoan"), loan)
    loan = ("branch", ("call", "vector", t), ("call", "TVectorLoan", key), loan)
    # A by-value specialization can take ownership, but this must never
    # turn a shared or exclusive parameter into a transferable owner.
    scope = ("call", "enclosing", g)
    ref = ("call", "child", g, reference[-1])
    formal = ("call", "formal", ("call", "template_of", scope), ("call", "original", scan.var("ref")))
    takes = ("negate", ("call", "compiler_mode"))
    for condition in (node_is(g, "values"), ("call", "owner", t), node_is(scan.var("ref"), "name"),
                      ("compare", scope, "!=", ZERO), ("compare", formal, "!=", ZERO)):
        takes = "both", takes, condition
    binding = ("branch", ("call", "takes_parameter", g, t), t, ("call", "loan_type", t))
    if (functions["takes_parameter"][-1] != ("block", ("bind", "ref", ref), takes)
            or ("bind", "slot", slot) not in inspect or functions["loan_type"][-1] != loan
            or len(bindings) != 1 or bindings[0][3:5] != (binding, scan.var("slot"))):
        raise ValueError("review writable parameter bindings")
    index = scan.var("i")
    loan = ("call", "mutable_arg", scan.var("decl"), ("add", index, scan.var("skip")))
    check = ("call", "check_place", ("field", "arg", "raw"), scan.var("t"), scan.var("name"), ("add", index, ONE))
    lend = ("branch", ("call", "slice_loan", scan.var("t")), ("call", "check_slice_loan", *check[2:]))
    if not any(n[:3] == lend and n[3][:3] == ("branch", loan, check) for n in nodes(functions["check_call"])):
        raise ValueError("review mutable argument dispatch")
    # A writable slice goes through the same permission check as any other
    # loan. The type test then keeps every Bytes binding out.
    place, given = scan.var("place"), ("call", "child", ID, ZERO)
    borrowed = ("call", "check_place", place, scan.var("TUnknown"), scan.var("name"), INDEX)
    kinds = ("either", ("either", ("call", "vector", t), type_is(t, "TByteVec")), ("call", "slice_loan", t))
    match functions["check_slice_loan"][-1]:
        case ("block", ("bind", "range", span), ("bind", "place", source),
              ("branch", fresh, ("block", permission, ("bind", "t", kind), ("call", "need", storage, _, _), *_)), *_) if (
                span == ("call", "lent_range", ID) and source == ("branch", scan.var("range"), given, ID)
                and functions["lent_range"][-1] == ("both", node_is(ID, "slice"), node_is(given, "borrow_mut"))
                and fresh == type_is(("call", "inferred_type", place), "TUnknown") and permission == borrowed
                and kind == ("call", "inferred_type", place) and storage == kinds):
            pass
        case _:
            raise ValueError("review writable slice loans")
    # An indexed loan checks the mut path under the index. Only a Vec
    # may supply the slot, so this cannot turn a Bytes into mutable storage.
    path = scan.var("path")
    indexed = ("both", ("call", "lent_slot", ID), ("negate", ("call", "compiler_mode")))
    if functions["lent_slot"][-1] != ("both", node_is(ID, "slot_index"), node_is(given, "borrow_mut")):
        raise ValueError("review indexed loans")
    match functions["check_place"][-1]:
        case ("block", ("bind", "indexed", test), ("bind", "path", selected), ("call", "need", explicit, _, _),
              ("bind", "name", read), *body) if (
                test == indexed and selected == ("branch", scan.var("indexed"), given, ID)
                and explicit == node_is(path, "borrow_mut") and read == ("call", "spelling", path, ZERO)):
            immutable = ("negate", ("call", "writable", scan.var("name")))
            permission = False
            for statement in body:
                match statement:
                    case ("branch", test, ("block", ("call", "report", *_))) if test == immutable:
                        permission = True
                    case ("branch", test, ("block", ("call", "need", required, _, _), _, _, ("assign", "t", item))) if (
                            permission and test == scan.var("indexed") and required == ("call", "vector", t)
                            and item == ("call", "element", t)):
                        return
    raise ValueError("review mutable loans")


def check_guard_lowering(functions, checked, emitted):
    # Simple expressions use C short-circuiting. A ? or a value match
    # introduces statements. Pin both paths and the scalar comparison.
    def require(fn, test, value):
        if [n[2] for n in nodes(functions[fn]) if n[:2] == ("branch", test)] != [value]:
            raise ValueError(f"unsupported guard lowering in {fn}")

    def render(fmt):
        return ("call", "render", ID, ("string", f'"{fmt}"'))

    branch, both, either = [kind_is(KIND, name) for name in ("branch", "both", "either")]
    if checked["KMatch"] != ("branch", ("call", "compiler_mode"), ("call", "bad_expr", ID),
                             ("call", "check_match", ID, scan.var("want"), ("yes",))):
        raise ValueError("unsupported guard lowering for a match expression")
    match_value = ("both", node_is(ID, "match"), ("compare", ("call", "inferred_type", ID),
                                                   "!=", scan.var("TUnknown")))
    special = ("either", ("either", ("either", node_is(ID, "try"), match_value),
                          ("call", "unit_success", ID)), ("call", "slot_method", ID))
    special = ("either", special, ("call", "lent_slot", ID))
    # Only a method can require the extra statements for swap removal.
    special = ("either", special, ("call", "swap_remove", ID))
    if functions["swap_remove"][-1] != ("both", node_is(ID, "method"),
                                         equals(("call", "spelling", ID, ONE), "swap_remove")):
        raise ValueError("review swap removal dispatch")
    require("prepare", ("call", "swap_remove", ID), ("call", "prepare_swap_remove", ID))
    found = scan.var("found")
    child = ("call", "needs_steps", ("call", "child", ID, scan.var("i")))
    descend = ("range_loop", "i", ZERO, ("call", "arity", ID), ("assign", "found", ("either", found, child)))
    if functions["needs_steps"][-1] != (
            "block", ("mutable", "found", ("no",)), ("branch", ("negate", ("call", "compiler_mode")),
            ("block", ("assign", "found", special), descend)), found):
        raise ValueError("unsupported guard lowering in needs_steps")
    require("write_stmt", ("either", branch, kind_is(KIND, "match")), ("call", "prepare", NAME))
    require("write_stmt", branch,
            ("call", "render", ID, ("branch", ("compare", ("call", "arity", ID), "==", TWO),
                                    ("string", r'"if $? {\n$1}\n"'), ("string", r'"if $? {\n$1} else {\n$2}\n"'))))
    base_type = ("call", "inferred_type", NAME)
    local = render("v_$0")
    # Other KVariable arms reference constructors or callbacks. A direct
    # read of a local variable must still render the original spelling.
    variable = ("branch", ("call", "is_fact", NAME, scan.var("GenericCase")), ("call", "emit_generic_case", ID),
                ("branch", ("call", "is_fact", NAME, scan.var("EmptyConstructor")), render("sl_$0()"),
                 ("branch", ("compare", ("call", "number_of", NAME), "!=", ZERO),
                  ("call", "emit_provider", ID), local)))
    place = ("either", ("negate", ("call", "compiler_mode")), ("call", "vector", ("call", "inferred_type", ID)))
    expected = {
        "KBranch": render("($0 ? $1 : $2)"), "KBoth": render("($0 && $1)"), "KEither": render("($0 || $1)"),
        "KBinary": ("call", "render", ID, ("call", "operation", ID, KIND)),
        "KVariable": variable, "KBorrowMut": ("branch", place, ("call", "write_place", ID), local),
        "KLength": ("call", "render", ID, ("call", "field_format", ID, ("no",))),
        "KField": ("call", "render", ID, ("call", "field_format", ID, ("no",))),
        "KProject": ("call", "render", ID, ("call", "field_format", ID, ("yes",))),
        "KSlotIndex": render("SL_VEC_AT($T, $0, ($1))"),
    }
    if any(emitted[k] != body for k, body in expected.items()):
        raise ValueError("unsupported guard lowering in write_expr")
    # Compiler tables always use a checked slot access, even for u8.
    if (checked["KSlotIndex"] != ("call", "check_slot", ID)
            or checked["KIndex"] != ("call", "check_local", ID, KIND)):
        raise ValueError("unsupported guard lowering in check_as")
    require("write_stmt", kind_is(KIND, "store"), ("call", "emit_store", ID))
    require("prepare", ("call", "lent_slot", ID),
            ("block", ("call", "prepare_operand", ID, ONE), render("$T *$i = &SL_VEC_SLOT($T, "),
             ("call", "write_path", NAME), render(r", ($1));\n")))
    match functions["operation"][-1]:
        case ("block", ("bind", "op", op), ("branch", binary, _, ("branch", scalar, fmt, _))) if (
                op == ("call", "text", OFFSET) and binary == kind_is(KIND, "binary")
                and scalar == ("compare", base_type, "!=", scan.var("TBytes"))
                and fmt == ("string", '"($0$1$2)"')):
            pass
        case _:
            raise ValueError("unsupported guard lowering in operation")
    # Vector lengths use the same field spelling. The proof still grants
    # check elision only to an immutable Bytes source.
    require("field_format", ("call", "context_type", base_type),
            ("branch", scan.var("nested"), ("string", '"($0)->f_$1"'), ("string", '"v_$0->f_$1"')))
    lengths = ("either", ("either", type_is(base_type, "TBytes"), ("call", "view_type", base_type)),
               ("call", "vector", base_type))
    require("field_format", ("either", lengths, type_is(base_type, "TByteVec")),
            ("branch", scan.var("nested"), ("string", '"($0).len"'), ("string", '"v_$0.len"')))
    # Both statement and fallible-expression tests use $?. Both expansion
    # paths must use child zero, including a precomputed conditional.
    match [n[2] for n in nodes(functions["render"]) if n[:2] == ("branch", equals(scan.var("key"), "?"))]:
        case [("block", ("bind", "test", test), ("branch", _, plain, wrapped))] if (
                test == NAME and plain == ("call", "operand", ID, ZERO) and wrapped == render("($0)")):
            pass
        case _:
            raise ValueError("unsupported guard test slot")

    match functions["prepare"][-1]:
        case ("block", ("branch", steps, ("block", ("bind", "k", tag),
              ("branch", attempt, _, ("branch", pattern, produce, ("branch", choice, prepare, _)))))) if (
                steps == ("call", "needs_steps", ID) and tag == ("call", "node_kind", ID)
                and pattern == kind_is(KIND, "match")
                and produce == ("block", ("call", "prepare", NAME), render(r"$T $i;\n"),
                                ("call", "emit_match", ID, scan.var("TUnit")))
                and attempt == kind_is(KIND, "try") and choice == ("either", ("either", branch, both), either)
                and prepare == ("call", "prepare_choice", ID, KIND)):
            pass
        case _:
            raise ValueError("unsupported guard lowering in prepare")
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
              ("branch", ("both", eager, _), ("block", *_)), recurse), _) if (
                child == ("call", "child", ID, i) and eager == ("call", "needs_temp", ID, i)
                and recurse == ("branch", ("both", scan.var("declare_only"),
                                           ("negate", ("call", "proof_only", ("call", "node_kind", n)))),
                                ("block", ("call", "lower", n, ("yes",))))):
            pass
        case _:
            raise ValueError("review eager evaluation of guarded operands")
    # Save a nested slice or an indexed receiver exactly where it is
    # evaluated. This rule must never select a conditional arm.
    container = ("either", kind_is(KIND, "slot_index"), kind_is(KIND, "slice"))
    receiver = ("either", ("call", "indexed_path", NAME), kind_is(scan.var("t"), "slice"))
    parent_test = ("both", ("both", ("both", container, ("compare", i, "==", ZERO)),
                            ("negate", ("call", "compiler_mode"))), receiver)
    if (functions["slot_method"][-1] !=
            ("both", ("both", ("negate", ("call", "compiler_mode")), ("call", "mutating_method", ID)),
             ("call", "indexed_path", NAME)) or functions["mutating_method"][-1] !=
            ("both", node_is(ID, "method"), ("compare", ("call", "spelling", ID, ONE), "!=", string("view")))):
        raise ValueError("review eager evaluation of indexed receivers")
    match functions["needs_temp"][-1]:
        case ("block", ("bind", "k", tag), ("bind", "left", ("both", _, left)),
              ("bind", "arg", ("both", _, arg)), ("bind", "bound", ("both", ("both", _, bound), _)),
              ("bind", "t", child_kind), ("bind", "parent", parent), result):
            while result[0] == "both":
                result = result[1]
            if (tag == ("call", "node_kind", ID) and parent == parent_test and
                    child_kind == ("call", "node_kind", ("call", "child", ID, i)) and
                    result == ("either", ("either", ("either", scan.var("left"), scan.var("arg")),
                                          scan.var("bound")), scan.var("parent")) and
                    left == ("either", ("either", ("either", kind_is(KIND, "add"), kind_is(KIND, "sub")),
                                        kind_is(KIND, "binary")), kind_is(KIND, "compare")) and
                    arg == ("either",
                            ("both", ("compare", i, ">", ZERO),
                             ("either", kind_is(KIND, "call"), kind_is(KIND, "slice"))),
                            ("both", ("compare", i, ">", ONE), kind_is(KIND, "method"))) and
                    bound == kind_is(KIND, "range_loop")):
                return
    raise ValueError("review eager evaluation of guarded operands")


def guarded_rule(functions, checked, emitted):
    check_guard_context(functions, checked)
    check_guard_lowering(functions, checked, emitted)
    match functions["mark_guarded"]:
        case ("function", "mark_guarded", ("params", ("exclusive", "self", "Compiler"),
              ("values", "id", "usize")), "Unit", ("block", ("bind", "test", test),
              ("branch", shape, ("block", ("bind", "index", cursor), ("bind", "src", src),
               ("bind", "k", kind), ("bind", "op", op), ("branch", select, ("block",
                ("bind", "arm", ("branch", second, ("number", "2"), ("number", "1"))),
                visit)))))):
            if (test == NAME and cursor == ("call", "spelling", LEFT, ZERO)
                    and src == ("call", "spelling", RIGHT, ZERO) and kind == ("call", "node_kind", ID)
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
    checked, emitted = expression_cases(functions)
    guard, marked = check_hooks(functions, emitted)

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
                roots)))))) if roots == walk("3"):
            pass
        case _:
            raise ValueError("unsupported mark_range traversal")
    match functions["mark_range_reads"]:
        case ("function", "mark_range_reads", ("params", ("exclusive", "self", "Compiler"),
              ("values", "id", "usize"), ("values", "src", "index", "Bytes")), "Unit",
              ("block", ("branch", read, ("block", ("call", "note_number", leaf, ("number", "1")))),
               descent)) if leaf == NAME and descent == walk("0"):
            return upper, local, read, guard, marked, guarded_rule(functions, checked, emitted)
    raise ValueError("unsupported mark_range_reads traversal")


class Proof(scan.Proof):
    def match_order(self):
        """Relate the checked arm permutation to the source-order switch."""
        n, first, i, j = z3.Ints("match_arity first_arm slot other_slot")
        valid = z3.And(self.fits(n), 1 <= first, first < n, 1 <= i, i < n)

        def visit(slot):
            return z3.If(slot == 1, first, z3.If(slot <= first, slot-1, slot))

        # Child zero is the subject. The checker starts at 1, so a
        # match with no arms has no iterations and performs no lookup.
        index = visit(i)
        inverse = z3.If(i == first, 1, z3.If(i < first, i+1, i))
        self.prove("inference checks only match arms", valid, z3.And(1 <= index, index < n))
        self.prove("inference visits every arm", valid,
                   z3.And(1 <= inverse, inverse < n, visit(inverse) == i))
        self.prove("inference never repeats an arm", z3.And(valid, 1 <= j, j < n, i != j),
                   index != visit(j))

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
            node_is(STOP, "length"): (length, None),
            equals(("call", "spelling", STOP, ONE), "len"): (field, length),
        }, always)
        self.prove("upper bound has a base name", stop, length)
        binding = {
            type_is(("call", "binding_type", SRC), "TBytes"): (byte_slice, None),
            ("call", "writable", SRC): (z3.Not(immutable), None),
        }
        eligible = z3.And(stop, self.predicate(local, binding, stop))
        direct = self.predicate(read, {
            node_is(ID, "index"): (access, None),
            ("compare", ("call", "spelling", ID, ZERO), "==", SRC): (same_src, access),
            node_is(OFFSET, "variable"): (variable, access),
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
            node_is(TEST, "compare"): (compare, None),
            ("compare", ("call", "arity", TEST), "==", THREE): (triple, None),
            node_is(LEFT, "variable"): (cursor, binary),
            node_is(RIGHT, "length"): (length, binary),
            equals(("call", "spelling", RIGHT, ONE), "len"): (field, z3.And(binary, length)),
        }, always)
        self.prove("guard operands have names", shaped, z3.And(binary, cursor, length))

        # Finite tags with an additional unconstrained 'other' case. Map
        # every scalar comparison to its actual relation on usize values.
        kind, op = z3.Ints("choice_kind comparison_operator")
        choices = {k: kind == j for j, k in enumerate(("branch", "both", "either"))}
        # The choice and its comparison test are distinct nodes. The test
        # needs three children even when the choice has no else child.
        third = z3.Bool("choice_arity_three")
        relations = {k: op == j for j, k in enumerate(scan.RELATIONS)}
        facts = {
            **binding,
            ("compare", ("call", "arity", ID), "==", THREE): (third, None),
            ("compare", ("call", "arity", TEST), "==", THREE): (triple, None),
            type_is(("call", "binding_type", INDEX), "TUsize"): (usize, None),
            ("call", "writable", INDEX): (z3.Not(fixed), None),
            **{kind_is(KIND, k): (v, None) for k, v in choices.items()},
            **{equals(OP, k): (v, None) for k, v in relations.items()},
        }
        visit = z3.And(shaped, self.predicate(select, facts, shaped))
        other = self.predicate(second, facts, visit)
        branch, both, either = choices.values()
        has_else = z3.And(branch, third)
        positive = z3.And(relations["<"], z3.Or(branch, both))
        negative = z3.And(relations[">="], z3.Or(has_else, either))
        self.prove("only a branch with an else child can visit it", visit, z3.Implies(other, has_else))
        self.prove("no negative guard traversal without else",
                   z3.And(branch, z3.Not(third), relations[">="]), z3.Not(visit))
        selected = z3.And(visit, direct)
        raw = scan.RELATIONS[marked](z3.If(selected, 1, 0), 1)
        self.prove("exact immutable guarded read", always,
                   raw == z3.And(match, binary, cursor, usize, fixed, z3.Or(positive, negative)))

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
        for name, role in (("guard", z3.And(branch, z3.Not(third), positive)),
                           ("then", z3.And(has_else, positive)), ("else", z3.And(has_else, negative)),
                           ("&&", z3.And(both, z3.Not(third))), ("||", z3.And(either, z3.Not(third)))):
            if not self.satisfiable(name, path, role, n == self.maximum, i == n - 1):
                raise ValueError(f"missing last-byte witness for {name}")


def verify(data=None, compiler=DEFAULT_COMPILER):
    check_runtime()
    data, binary, rule = scan.against(checked_rule, compiler, data)
    checks = {}
    for bits in scan.WIDTHS:
        proof = Proof(bits)
        proof.rule(*rule)
        proof.bindings()
        proof.match_order()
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
                    "WordMap returns the last value stored for a name or zero for a missing name",
                    "unshadowed active locals, correct writable flags and no mutation of immutable bindings",
                    "numeric annotations on other node roles never alias the private index NAME",
                    "C template expansion, expression evaluation and control flow preserve the checked guards"],
        "unproved": ["body termination", "backing storage lifetime", "other compiler tables and their callers",
                     "C compiler, runtime and other passes"],
    }


def main():
    return run_compiler(verify, __doc__,
                        errors=(KeyError, IndexError, TypeError, AttributeError, RecursionError))


if __name__ == "__main__":
    sys.exit(main())
