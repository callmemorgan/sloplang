"""Validate the discriminants, payloads and decoders used by the compiler proofs."""

from lab.prove_scan import literal, var

# The parser distinguishes leaf tokens from productions, including NUMBER
# versus number. KInvalid is the fallback and has no parser spelling.
EVENTS = (
    "NAME", "NUMBER", "REAL", "STRING", "CMP", "OP", "start", "public", "path", "use", "function",
    "params", "values", "borrowed", "shared", "exclusive", "exclusive_slice", "record", "field_decl",
    "tags", "variant", "callback", "callback_args", "effects", "generics", "generic", "type_apply",
    "where", "requires", "ensures", "decreases", "invariant", "block", "bind", "mutable", "typed_bind",
    "typed_mutable", "assign", "store", "return", "break", "continue", "scratch", "range_loop", "loop",
    "branch", "match", "arm", "alternatives", "lambda", "unit", "number", "real", "string", "yes", "no", "variable",
    "borrow_mut", "index", "slice", "field", "length", "project", "slot_index", "call", "method", "try",
    "negate", "minus", "add", "sub", "both", "either", "binary", "compare", "prove", "ghost", "complement",
)


def variant(name):
    suffix = "Token" if name in ("NUMBER", "REAL", "STRING") else ""
    return "K" + name.title().replace("_", "") + suffix


KINDS = {variant(name): name for name in EVENTS} | {"KInvalid": ""}


def kind_is(k, name):
    return ("compare", k, "==", var(variant(name)))


def node_is(n, name):
    return ("call", "is_kind", n, var(variant(name)))


def type_is(t, name):
    return ("compare", t, "==", var(name))


def equality(name, ty):
    return ("function", name, ("params", ("values", "a", "b", ty)), "Bool",
            ("compare", var("a"), "==", var("b")))


def check_union(program, name, variants):
    declarations = [d[2:] for d in program if d[:2] == ("tags", name)]
    expected = {("variant", tag, payload) if payload else ("variant", tag) for tag, payload in variants.items()}
    if len(declarations) != 1 or len(declarations[0]) != len(expected) or set(declarations[0]) != expected:
        raise ValueError(f"review {name} declaration")


def cases(tree, function, subject, variants):
    """Require exact coverage and retain each payload binding and its body."""
    if tree[:2] != ("match", subject):
        raise ValueError(f"review dispatch in {function}")
    result = {}
    for arm in tree[2:]:
        match arm:
            case ("arm", ("alternatives", first, second, *rest), body):
                names, args = (first, second, *rest), ()
            case ("arm", str(name), *args, body):
                names = (name,)
            case _:
                raise ValueError(f"review match arm in {function}")
        for name in names:
            if not isinstance(name, str) or name not in variants or name in result:
                raise ValueError(f"review match arm in {function}")
            # Shared labels have no payload binding. They must all be nullary.
            if len(args) != (1 if variants[name] else 0) or (args and not isinstance(args[0], str)):
                raise ValueError(f"review {name} payload in {function}")
            result[name] = (var(args[0]) if args else None, body)
    if result.keys() != variants.keys():
        raise ValueError(f"incomplete match in {function}")
    return result


def kind_cases(tree, function):
    arms = cases(tree, function, var("k"), dict.fromkeys(KINDS))
    return {kind: body for kind, (_, body) in arms.items()}


def check_codes(name, values):
    # Equality needs distinct integer values on both targets. Leading
    # zeroes may give the same code two different spellings.
    codes = set()
    for body in values:
        match body:
            case ("number", digits) if digits.isascii() and digits.isdecimal() and int(digits) < 2**32:
                code = int(digits)
            case _:
                raise ValueError(f"review {name} code")
        if code in codes:
            raise ValueError(f"duplicate {name} code")
        codes.add(code)


def check_decoder(tree, function, argument, names, default, special):
    # Each length guard must admit every spelling in its group and no
    # earlier group may intercept it. Check every fallback, too.
    seen, lengths = set(), set()
    while tree != default:
        match tree:
            case ("branch", ("compare", ("length", arg, "len"), "==", ("number", digits)),
                  group, tree) if arg == argument:
                size = int(digits)
                if size in lengths:
                    raise ValueError(f"duplicate {function} length guard")
                lengths.add(size)
            case _:
                raise ValueError(f"review {function} length guard or fallback")
        while group != special.get(size, default):
            match group:
                case ("branch", ("compare", ("variable", arg), "==", text),
                      ("variable", tag), group) if arg == argument:
                    name = literal(text)
                    if not name or len(name) != size or names.get(tag) != name or tag in seen:
                        raise ValueError(f"review {function} spelling or length")
                    seen.add(tag)
                case _:
                    raise ValueError(f"review {function} spelling guard or fallback")
    if seen != names.keys() or not lengths.issuperset(special):
        raise ValueError(f"incomplete {function} decoder")


def check_kinds(program, functions, records):
    # Swapping equal-typed arguments leaves both the function body and
    # every call well typed, but can change the selected child or tag.
    for function, names in (
        ("store_node", "start end count"), ("append_node", "start end count"),
        ("child", "n i"), ("spelling", "id index"), ("child_type", "d i"),
        ("member_type", "d i"), ("variant_name", "d i"), ("arm_label", "pattern i"),
        ("match_cases", "id d"), ("digits", "n base width"),
    ):
        if functions[function][2][-1] != ("values", *names.split(), "usize"):
            raise ValueError(f"review index parameter order in {function}")
    check_union(program, "NodeKind", dict.fromkeys(KINDS))
    events = {kind: name for kind, name in KINDS.items() if name}
    check_decoder(functions["parse_kind"][-1], "parse_kind", "name", events, var("KInvalid"), {})
    names = kind_cases(functions["kind_name"][-1], "kind_name")
    if {kind: literal(body) for kind, body in names.items()} != KINDS:
        raise ValueError("review NodeKind spellings")

    n, k = map(var, ("n", "k"))
    if (functions["same_kind"] != equality("same_kind", "NodeKind")
            or functions["is_kind"][-1] != ("call", "same_kind", ("call", "node_kind", n), k)):
        raise ValueError("review NodeKind equality")
    checks = ("either", kind_is(k, "invariant"), kind_is(k, "prove"))
    if functions["proof_only"][-1] != ("either", checks, kind_is(k, "ghost")):
        raise ValueError("review proof-only kinds")

    kind, start, end, count = map(var, ("kind", "start", "end", "count"))
    # A private record keeps its fields. A static callback is a callback
    # with the same mark. A pipe swaps the input and name in the parser's
    # pending stack before constructing one ordinary call.
    table = ("field", "self", "nodes")
    last = ("slot_index", table, ("sub", ("project", table, "len"), ("number", "1")))
    hidden, stored, restricted = var("hidden"), var("stored"), var("restricted")
    piped = var("piped")
    if functions["store_node"][-1] != (
            "block", ("bind", "hidden", ("compare", var("name"), "==", string("opaque_record"))),
            ("bind", "stored", ("compare", var("name"), "==", string("static_callback"))),
            ("bind", "restricted", ("either", ("either", hidden, ("compare", var("name"), "==",
                                                                  string("private_record"))), stored)),
            ("bind", "piped", ("compare", var("name"), "==", string("pipe"))),
            ("bind", "kind", ("branch", stored, var("KCallback"),
                              ("branch", restricted, var("KRecord"),
                               ("branch", piped, var("KCall"), ("call", "parse_kind", var("name")))))),
            ("branch", piped, ("block", ("call", "pipe_arguments", count))),
            ("branch", kind_is(kind, "invalid"),
             ("call", "syntax_issue", string("syntax"), start, end, string("unknown syntax node kind")),
             ("call", "append_node", kind, start, end, count)),
            ("branch", restricted, ("block", ("store", ("project", last, "restricted"), ("yes",)),
                                    ("store", ("project", last, "hidden"), hidden)))):
        raise ValueError("review syntax event decoding")
    stack = ("field", "self", "stack")
    length = ("project", stack, "len")
    first = var("first")
    second = ("add", first, ("number", "1"))
    valid = ("both", ("compare", count, ">=", ("number", "2")), ("compare", count, "<=", length))
    if functions["pipe_arguments"][-1] != (
            "block", ("call", "ensure", valid, string("invalid pipe arguments")),
            ("bind", "first", ("sub", length, count)),
            ("bind", "input", ("slot_index", stack, first)),
            ("bind", "site", ("slot_index", stack, second)),
            ("method", stack, "set", first, var("site")),
            ("method", stack, "set", second, var("input"))):
        raise ValueError("review pipe argument order")
    match functions["append_node"][-1]:
        case ("block", _, ("branch", test, _, _)) if test == kind_is(kind, "public"):
            pass
        case _:
            raise ValueError("review public syntax event handling")
    if (("field_decl", "kind", "NodeKind") not in records["SyntaxNode"]
            or functions["node_kind"][-1] != (
                "block", ("call", "check_node", n), ("project", ("slot_index", ("field", "self", "nodes"), n), "kind"))):
        raise ValueError("review stored NodeKind lookup")


# Distinct variants may share a key or a C representation. The type code
# must also distinguish vectors, views and parameter loans.
TYPES = {
    "TUnknown": ("", ""), "TUnit": ("Unit", "void"), "TBool": ("Bool", "bool"),
    "TUsize": ("usize", "size_t"), "TIsize": ("isize", "ptrdiff_t"), "TF64": ("f64", "double"),
    "TByteSlot": ("mut ByteVec", "ByteVec *"), "TByteLoan": ("loan ByteVec", "ByteVec"),
    "TParserIn": ("in Parser", "const Parser *"), "TParserMut": ("mut Parser", "Parser *"),
    "TCompilerIn": ("in Compiler", "const Compiler *"), "TCompilerMut": ("mut Compiler", "Compiler *"),
    **{f"T{sign.upper()}{bits}": (f"{sign}{bits}", f"{prefix}int{bits}_t")
       for sign, prefix in (("u", "u"), ("i", "")) for bits in (8, 16, 32, 64)},
    **{"T" + name: (name, name) for name in ("Bytes", "ByteVec", "ByteView", "Token", "Mark", "Buffer",
                                              "Words", "WordHeap", "WordMap", "Strings", "Input", "FileSink", "PathTree", "Pattern", "FileMapping")},
}
KEYED = {
    "TNamed": None, "TInstance": None, "TResult": None, "TRecordLoan": None,
    "TVector": "SlopVec", "TVectorView": "SlopView", "TVectorLoan": "SlopVec",
    "TSliceLoan": "SlopSlice",
}


def string(text):
    return ("string", f'"{text}"')


def local_match_loop(functions, loop):
    """Move one in-range arm first for inference. Visit every other arm once."""
    node, i, first = map(var, ("id", "i", "first"))
    one, four = ("number", "1"), ("number", "4")
    # best.first starts at 1 and can only be replaced with a loop index.
    # The ranking policy doesn't change the set of labels. The checker
    # visits first, then [1, first), then (first, arity) in order.
    match functions["leading_arm"][-1]:
        case ("block", initial, (*header, ("bind", "tail", _), ("bind", "k", _),
              ("bind", "rank", _), ("branch", _, ("block", update))), end) if (
                initial == ("mutable", "best", ("call", "ArmOrder", one, four))
                and tuple(header) == loop[:4]
                and update == ("assign", "best", ("call", "ArmOrder", i, var("rank")))
                and end == var("best")):
            pass
        case _:
            raise ValueError("review match inference order")
    pos = ("branch", ("compare", i, "==", one), first,
           ("branch", ("compare", i, "<=", first), ("sub", i, one), i))
    return (*loop[:4], ("bind", "arm", ("call", "child", node, pos)), loop[-1])


def match_value(t):
    return ("either", ("call", "value_type", t), ("both", var("transfer"), ("call", "owner", t)))


def check_local_arm(functions):
    """Check and emit the same statements and the same last expression."""
    arm, body, tail, target, want = map(var, ("arm", "body", "tail", "target", "want"))
    zero, one = ("number", "0"), ("number", "1")
    last = ("sub", ("call", "arity", body), one)
    block = node_is(body, "block")
    present = ("compare", ("call", "arity", body), ">", zero)
    if functions["arm_tail"][-1] != ("branch", ("both", block, present), ("call", "child", body, last), body):
        raise ValueError("review match arm tail")
    k = var("k")
    if functions["arm_exit"][-1] != ("either", ("either", kind_is(k, "return"), kind_is(k, "break")),
                                      kind_is(k, "continue")):
        raise ValueError("review match arm exits")
    read = ("bind", "body", ("call", "arm_body", arm))
    final = ("bind", "tail", ("call", "arm_tail", body))
    exit_test = ("call", "arm_exit", ("call", "node_kind", tail))
    check = ("branch", node_is(tail, "match"), ("call", "check_match", tail, want, ("yes",)),
             ("branch", var("transfer"), ("call", "check_init", tail, ("no",), want), ("call", "check", tail, want)))
    match functions["check_local_arm"][-1]:
        case ("block", source, ("branch", test, ("block", ("call", "need", valid, _, _), prefix)), end,
              ("branch", exits, jump, ("block", value, ty, ("call", "need", plain, _, _), note))) if (
                source == read and test == block and valid == present and end == final
                and prefix == ("call", "statements_of", body, zero, last)
                and exits == exit_test and jump == ("call", "check_stmt", tail) and value == check
                and ty == ("bind", "ty", ("call", "inferred_type", tail))
                and plain == match_value(var("ty")) and note == ("call", "annotate", arm, var("ty"))):
            pass
        case _:
            raise ValueError("review local match checking")
    write = ("block", ("call", "prepare", tail), ("call", "render", target, string("$i = ")),
             ("call", "prepared", tail), ("call", "write", string(r";\n")))
    if functions["emit_local_arm"][-1] != (
            "block", read, ("branch", block, ("block", ("call", "sequence", body, zero, last))), final,
            ("branch", exit_test, ("call", "write_stmt", tail), write)):
        raise ValueError("review local match emission")


def union_match(functions, name, unpack, *args):
    """A record pattern has no tag. Its own function handles it, and every other match keeps the body returned here."""
    node = var("id")
    match functions[name][-1]:
        case ("branch", test, divert, body) if (
                test == ("compare", ("call", "record_pattern", node), "!=", ("number", "0"))
                and divert == ("call", unpack, node, *args)):
            return body
    raise ValueError("review record pattern dispatch")


def check_match_labels(functions):
    """Follow each case number from its declaration to the shared C body."""
    node, arm, pattern, label = map(var, ("id", "arm", "pattern", "label"))
    d, i, j, table, name, index = map(var, ("d", "i", "j", "cases", "name", "index"))
    zero, one = ("number", "0"), ("number", "1")
    shared = node_is(pattern, "alternatives")
    if (functions["label_count"][-1] != ("branch", shared, ("call", "arity", pattern), one)
            or functions["arm_label"][-1] != ("branch", shared, ("call", "child", pattern, i), pattern)
            or functions["arm_name"][-1] != (
                "branch", node_is(d, "type_apply"), ("call", "original", label), ("call", "text", label))
            or functions["match_cases"][-1] != (
                "block", ("bind", "cases", ("call", "word_map")),
                ("range_loop", "i", one, ("call", "arity", d),
                 ("call", "map_put", table, ("call", "variant_name", d, i), i)), table)
            or functions["claim_case"][-1] != (
                "block", ("bind", "index", ("call", "map_get", table, name)),
                ("call", "map_put", table, name, zero), index)):
        raise ValueError("review match label lookup")

    # The checker records an index on each NAME. Emission must use that
    # same leaf for every label and evaluate the final child as the body.
    loop = ("range_loop", "i", one, ("call", "arity", node),
            ("bind", "arm", ("call", "child", node, i)), ("bind", "pattern", ("call", "child", arm, zero)))
    count = ("call", "label_count", pattern)
    leaf = ("call", "arm_label", pattern, j)
    if functions["arm_body"][-1] != ("call", "child", arm, ("sub", ("call", "arity", arm), one)):
        raise ValueError("review match label emission")
    body = ("call", "arm_body", arm)
    check_local_arm(functions)
    checked_loop = local_match_loop(functions, loop)
    local, result, output = map(var, ("local", "result", "output"))
    select = ("branch", ("both", local, type_is(result, "TUnknown")),
              ("project", ("call", "leading_arm", node), "first"), one)
    ty = ("call", "inferred_type", arm)
    checked = ("block", ("call", "check_local_arm", arm, output, var("transfer")),
               ("branch", ("compare", ty, "!=", var("TUnknown")),
                ("block", ("assign", "output", ty), ("assign", "yields", ("yes",)))))
    # A named place lends its payload. A bare constructor also has a
    # variable-shaped expression but produces a fresh value.
    v, subject_type, payload_type = map(var, ("value", "subject", "payload"))
    inferred = ("call", "inferred_type", v)
    place = ("either", ("compare", ("call", "path_parts", v), ">", zero), ("call", "indexed_path", v))
    # Named success wrappers now participate in the same borrow check.
    # Pin their exact domain as well as the two callers below.
    t = var("t")
    success = ("call", "child_type", ("call", "type_id", t), one)
    if (functions["local_owner"][-1] != ("either", ("call", "owner", t), ("call", "union_result", t))
            or functions["union_result"][-1] != ("both", ("call", "owner_result", t),
                                                 ("compare", ("call", "sum_id", success), "!=", zero))
            or functions["owner_result"][-1] != ("both", ("call", "result_key", t), ("call", "owner", success))):
        raise ValueError("review ownership of named results")
    borrowed = ("both", ("call", "local_owner", inferred), place)
    for role in ("EmptyConstructor", "GenericCase"):
        borrowed = ("both", borrowed, ("negate", ("call", "is_fact", ("call", "child", v, zero), var(role))))
    if functions["borrowed_subject"][-1] != borrowed:
        raise ValueError("review borrowed match subject")
    native = ("negate", ("call", "compiler_mode"))
    path = ("both", ("both", native, var("path")), ("negate", node_is(v, "borrow_mut")))
    named = ("compare", ("call", "binding_type", ("call", "place_root", v)), "!=", var("TUnknown"))
    inspect = ("branch", ("both", path, named), ("call", "check_named_path", v),
               ("branch", native, ("call", "check_init", v, ("no",), var("TUnknown")),
                ("call", "check", v, var("TUnknown"))))
    match union_match(functions, "check_match", "check_unpack", result, local):
        case ("block", value, ("bind", "path", paths), visit, ("bind", "subject", observed), ("bind", "d", decl), _,
              ("bind", "transfer", transfer), ("bind", "lent", lent),
              ("branch", constrained, ("block", ("call", "need", allowed, _, _))),
              source, _, ("bind", "first", order),
              ("mutable", "output", initial), ("mutable", "yields", ("no",)),
              (*head, ("bind", "count", size), _, _, labels, check, _), _,
              ("branch", flag, ("block", ("call", "need", some, _, _), finish))) if (
                value == ("bind", "value", ("call", "child", node, zero))
                and paths == place and visit == inspect and observed == inferred
                and decl == ("call", "sum_id", subject_type)
                and transfer == ("call", "local_owner", subject_type) and lent == ("call", "borrowed_subject", v)
                and constrained == ("both", local, ("compare", result, "!=", var("TUnknown")))
                and allowed == match_value(result)
                and source == ("bind", "cases", ("call", "match_cases", node, d))
                and order == select and initial == result and tuple(head) == checked_loop and size == count
                and check == ("branch", local, checked, ("call", "check_body", body, result))
                and flag == local and some == var("yields") and finish == ("call", "annotate", node, output)):
            pass
        case _:
            raise ValueError("review checked match subject or traversal")
    match labels:
        case ("range_loop", "j", ("number", "0"), ("variable", "count"), target, spelling, claim,
              ("branch", invalid, ("block", ("call", "error_at", _, _))), note, payload,
              ("branch", many, ("call", "need", empty, where, _),
               ("block", _, ("branch", present, ("block", validate, bind))))) if (
                target == ("bind", "label", leaf)
                and spelling == ("bind", "name", ("call", "arm_name", d, label))
                and claim == ("bind", "index", ("call", "claim_case", table, name))
                and invalid == ("compare", index, "==", zero) and note == ("call", "note_number", label, index)
                and payload == ("bind", "payload", ("call", "member_type", d, index))
                and many == ("compare", var("count"), ">", one)
                and empty == type_is(payload_type, "TUnit") and where == label
                and present == ("compare", payload_type, "!=", var("TUnit"))
                and validate == ("call", "check_payload", arm, payload_type)
                and bind == ("call", "bind", ("call", "child", arm, one),
                             ("branch", var("lent"), ("call", "loan_type", payload_type), payload_type),
                             ("no",), ("no",))):
            pass
        case _:
            raise ValueError("review match label annotation")
    cases = ("range_loop", "j", zero, count, ("call", "write", string("case ")),
             ("call", "digits", ("call", "number_of", leaf), ("number", "10"), one), ("call", "write", string(": ")))
    subject = ("branch", local, string(r" subject_$i = $0;\nswitch (subject_$i.tag) {\n"),
               string(r" $i = $0;\nswitch ($i.tag) {\n"))
    prefix = ("branch", local, ("block", ("call", "write", string("subject_"))))
    cleanup = ("branch", ("both", ("call", "owner", payload_type), ("negate", ("call", "borrowed_subject", v))),
               ("block", ("call", "bind_local", ("call", "spelling", arm, one), payload_type, ("no",))))
    match union_match(functions, "emit_match", "emit_unpack", result):
        case ("block", read, ("bind", "t", actual), _, _, _, ("bind", "local", kind), switch,
              (*head, emitted, _, _, ("branch", binds, ("block", _, member, _, drop, _, marker, temp, *_)),
               emit, _, _, _), _) if (
                kind == ("compare", ("call", "inferred_type", node), "!=", var("TUnknown"))
                and read == value and actual == inferred
                and member == ("bind", "payload", ("call", "member_type", d, ("call", "number_of", pattern)))
                and drop == cleanup and switch == ("call", "render", node, subject)
                and tuple(head) == loop and emitted == cases
                and binds == ("both", ("compare", ("call", "arity", arm), "==", ("number", "3")),
                              ("compare", member[2], "!=", var("TUnit")))
                and marker == prefix and temp == ("call", "temp", node)
                and emit == ("branch", local, ("call", "emit_local_arm", arm, node),
                             ("call", "function_body", body, result))):
            return
    raise ValueError("review match label emission")


def check_union_equality(functions):
    """NodeKind and Type use the tag and, for keyed types, active Bytes only."""
    d, i, t, field, record, direct, path, name = map(var, ("d", "i", "t", "field", "record", "direct", "path", "name"))
    zero, one = ("number", "0"), ("number", "1")
    item = ("call", "child", d, i)
    applied = node_is(d, "type_apply")

    def choice(test, yes, no):
        return ("branch", test, string(yes), string(no))

    def write(value):
        return ("call", "write", string(value) if isinstance(value, str) else value)

    # A nullary variant has one child. Every Type payload is Bytes. The
    # constructor and comparator must number the same variants from one.
    member = ("branch", ("compare", ("call", "arity", item), "==", one),
              var("TUnit"), ("call", "child_type", item, one))
    if (functions["member_type"][-1] != ("branch", applied, ("call", "child_type", d, i), member)
            or functions["variant_name"][-1] != (
                "branch", applied, choice(("compare", i, "==", one), "Ok", "Err"), ("call", "spelling", item, zero))):
        raise ValueError("review union payload lookup")
    # Constructors, case labels and comparators all write their tags in
    # decimal. A changed digit alphabet could collapse distinct ordinals.
    n, base, width = map(var, ("n", "base", "width"))
    padded = ("compare", width, ">", one)
    recurse = ("call", "digits", ("call", "div", n, base), base, ("branch", padded, ("sub", width, one), one))
    if functions["digits"][-1] != (
            "block", ("branch", ("either", padded, ("compare", n, ">=", base)), ("block", recurse)),
            ("bind", "alphabet", string("0123456789")), ("bind", "i", ("call", "rem", n, base)),
            write(("slice", "alphabet", i, ("add", i, one)))):
        raise ValueError("review decimal tag emission")
    digits = ("call", "digits", i, ("number", "10"), one)
    constructors = functions["emit_sum"][-1][-1]
    skip = ("either", var("applied"), ("compare", ("call", "template_of", d), "!=", zero))
    if (functions["emit_sum"][-1][:2] != ("block", ("bind", "applied", applied))
            or constructors[:6] != (
                "range_loop", "i", one, ("branch", skip, one, ("call", "arity", d)), ("bind", "v", item),
                ("bind", "payload", ("compare", ("call", "arity", var("v")), "==", ("number", "2"))))
            or constructors[-4:] != (
                write("){.tag="), digits,
                ("branch", var("payload"), ("block", ("call", "render", var("v"), string(",.data.p_$0=x")))),
                write(r"}; }\n"))):
        raise ValueError("review union constructor tags")

    # A record invariant is outside its layout. Unions must still visit
    # every tag, including the last one, even in a proof-enabled build.
    if functions["layout_end"][-1] != (
            "branch", node_is(d, "record"), ("call", "record_end", d), ("call", "arity", d)):
        raise ValueError("review union layout bound")

    # Pin the template itself. A same-tag default is valid for nullary
    # variants only. Each nonempty variant must return its own comparison.
    payload = (
        "block",
        ("branch", record, write(choice(("compare", i, "==", one), "return ", " && ")),
         ("block", write("case "), digits, write(": return "))),
        ("bind", "path", choice(record, ".f_", ".data.p_")),
        ("bind", "name", ("call", "variant_name", d, i)),
        ("bind", "direct", ("both", ("call", "scalar", field), ("compare", field, "!=", var("TBytes")))),
        ("branch", type_is(field, "TBytes"), write("equal("),
         ("branch", ("negate", direct), ("block", write("eq_"), write(("call", "type_key", field)), write("(")))),
        write("a"), write(path), write(name), write(choice(direct, "==b", ", b")), write(path), write(name),
        ("branch", ("negate", direct), ("block", write(")"))),
        ("branch", ("negate", record), ("block", write(r";\n"))),
    )
    if functions["emit_equality"][-1] != (
            "block", ("bind", "record", node_is(d, "record")), write("SL_LOCAL bool eq_"),
            write(("call", "type_key", t)), write("("), ("call", "write_type", t), write(" a, "), ("call", "write_type", t),
            write(choice(record, r" b) {\n", r" b) {\nif (a.tag != b.tag) return false;\nswitch (a.tag) {\n")),
            ("range_loop", "i", one, ("call", "layout_end", d), ("bind", "field", ("call", "member_type", d, i)),
             ("branch", ("compare", field, "!=", var("TUnit")), payload)),
            write(choice(record, r";\n}\n", r"default: return true;\n}}\n"))):
        raise ValueError("review structural equality emitter")


def check_types(program, functions, records):
    variants = dict.fromkeys(TYPES) | dict.fromkeys(KEYED, "Bytes")
    check_union(program, "Type", variants)
    if records["TypeInfo"] != ("record", "TypeInfo", ("field_decl", "key", "Bytes"), ("field_decl", "native", "Bytes")):
        raise ValueError("review TypeInfo layout")
    t, a, b, key = map(var, ("t", "a", "b", "key"))
    codes = cases(functions["type_code"][-1], "type_code", t, variants)
    check_codes("Type", (body for _, body in codes.values()))
    for tag, (payload, body) in cases(functions["type_info"][-1], "type_info", t, variants).items():
        if tag in TYPES:
            expected = tuple(map(string, TYPES[tag]))
        else:
            expected = (payload, string(KEYED[tag]) if KEYED[tag] else payload)
        if body != ("call", "TypeInfo", *expected):
            raise ValueError(f"review type_info key or C type for {tag}")

    info = ("call", "type_info", t)
    if (functions["type_key"][-1] != ("project", info, "key")
            or functions["c_type"][-1] != ("project", info, "native")
            or functions["same_form"][-1] != ("compare", ("call", "type_code", a), "==", ("call", "type_code", b))
            or functions["same_type"] != equality("same_type", "Type")):
        raise ValueError("review type projections or equality")

    names = {tag: spelling for tag, (spelling, _) in TYPES.items() if spelling}
    named = ("call", "TNamed", key)
    check_decoder(functions["parse_type"][-1], "parse_type", "key", names, ("call", "named_type", key),
                  {0: var("TUnknown"), 2: named})
    for prefix, tag in (("0G", "TInstance"), ("0R", "TResult"), ("0V", "TVector")):
        test = ("call", "starts_with", key, ("number", "0"), string(prefix))
        named = ("branch", test, ("call", tag, key), named)
    if (functions["named_type"][-1] != named
            or functions["type_at"][-1] != ("call", "parse_type", ("call", "text", var("node")))
            or functions["child_type"][-1] != ("call", "type_at", ("call", "child", var("d"), var("i")))):
        raise ValueError("review named type decoding")
    if (functions["declare"][-1] != (
            "call", "declare_function", var("name"), ("call", "parse_type", var("result")), var("receiver"))
            or functions["parameter"][-1] != ("call", "add_parameter", ("call", "parse_type", key))):
        raise ValueError("review prelude type conversion")
    for fn, tag in (("vector", "TVector"), ("vector_view", "TVectorView"),
                    ("vector_loan", "TVectorLoan"), ("slice_loan", "TSliceLoan"),
                    ("record_loan", "TRecordLoan")):
        if functions[fn][-1] != ("call", "same_form", t, ("call", tag, string(""))):
            raise ValueError(f"review {fn} type test")
    if functions["view_type"][-1] != ("either", type_is(t, "TByteView"), ("call", "vector_view", t)):
        raise ValueError("review view_type test")
    check_union_equality(functions)
    if records.get("ArmOrder") != ("record", "ArmOrder", ("field_decl", "first", "usize"),
                                   ("field_decl", "rank", "usize")):
        raise ValueError("review match inference layout")
    check_match_labels(functions)


def check_facts(program, functions):
    # Numeric markers, types and constructor roles occupy a single union
    # field. Reads of the wrong variant must always yield zero or TUnknown.
    variants = {"HasType": "Type", "NumberFact": "usize",
                **dict.fromkeys(("NoFact", "ResultCall", "GenericCase", "VectorCall", "EmptyConstructor", "OwningRecord"))}
    check_union(program, "NodeFact", variants)
    f, n, node = map(var, ("f", "n", "id"))
    codes = cases(functions["fact_code"][-1], "fact_code", f, variants)
    check_codes("NodeFact", (body for _, body in codes.values()))
    if functions["is_fact"][-1] != (
            "compare", ("call", "fact_code", ("call", "node_fact", node)), "==", ("call", "fact_code", f)):
        raise ValueError("review NodeFact equality")
    for fn, arg, active, fallback in (("number_of", n, "NumberFact", ("number", "0")),
                                      ("inferred_type", node, "HasType", var("TUnknown"))):
        arms = cases(functions[fn][-1], fn, ("call", "node_fact", arg), variants)
        if any(body != (payload if tag == active else fallback) for tag, (payload, body) in arms.items()):
            raise ValueError(f"review numeric marker storage in {fn}")
