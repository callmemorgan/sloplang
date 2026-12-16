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
    "branch", "match", "arm", "lambda", "unit", "number", "real", "string", "yes", "no", "variable",
    "borrow_mut", "index", "slice", "field", "length", "project", "slot_index", "call", "method", "try",
    "negate", "minus", "add", "sub", "both", "either", "binary", "compare",
)


def variant(name):
    suffix = "Token" if name in ("NUMBER", "REAL", "STRING") else ""
    return "K" + name.title().replace("_", "") + suffix


KINDS = {variant(name): name for name in EVENTS} | {"KInvalid": ""}


def kind_is(k, name):
    return ("call", "same_kind", k, var(variant(name)))


def node_is(n, name):
    return ("call", "is_kind", n, var(variant(name)))


def type_is(t, name):
    return ("call", "same_type", t, var(name))


def check_union(program, name, variants):
    declarations = [d[2:] for d in program if d[:2] == ("tags", name)]
    expected = {("variant", tag, payload) if payload else ("variant", tag) for tag, payload in variants.items()}
    if len(declarations) != 1 or len(declarations[0]) != len(expected) or set(declarations[0]) != expected:
        raise ValueError(f"review {name} declaration")


def cases(tree, function, subject, variants):
    """Require the exact subject and one arm per variant, retaining each payload variable."""
    if tree[:2] != ("match", subject):
        raise ValueError(f"review dispatch in {function}")
    result = {}
    for arm in tree[2:]:
        match arm:
            case ("arm", name, *args, body) if name in variants and name not in result:
                if len(args) != (1 if variants[name] else 0):
                    raise ValueError(f"review {name} payload in {function}")
                result[name] = (var(args[0]) if args else None, body)
            case _:
                raise ValueError(f"review match arm in {function}")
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
    check_union(program, "NodeKind", dict.fromkeys(KINDS))
    events = {kind: name for kind, name in KINDS.items() if name}
    check_decoder(functions["parse_kind"][-1], "parse_kind", "name", events, var("KInvalid"), {})
    names = kind_cases(functions["kind_name"][-1], "kind_name")
    if {kind: literal(body) for kind, body in names.items()} != KINDS:
        raise ValueError("review NodeKind spellings")

    check_codes("NodeKind", kind_cases(functions["kind_code"][-1], "kind_code").values())
    a, b, n, k = map(var, ("a", "b", "n", "k"))
    if (functions["same_kind"][-1] != ("compare", ("call", "kind_code", a), "==", ("call", "kind_code", b))
            or functions["is_kind"][-1] != ("call", "same_kind", ("call", "node_kind", n), k)):
        raise ValueError("review NodeKind equality")

    kind, start, end, count = map(var, ("kind", "start", "end", "count"))
    match functions["store_node"][-1]:
        case ("block", ("bind", "kind", ("call", "parse_kind", ("variable", "name"))),
              ("branch", test, ("call", "syntax_issue", _, _, _, _), append)) if (
                test == kind_is(kind, "invalid") and append == ("call", "append_node", kind, start, end, count)):
            pass
        case _:
            raise ValueError("review syntax event decoding")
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
                                              "Words", "WordMap", "Strings", "Input", "PathTree", "Pattern", "FileMapping")},
}
KEYED = {
    "TNamed": None, "TInstance": None, "TResult": None, "TRecordLoan": None,
    "TVector": "SlopVec", "TVectorView": "SlopView", "TVectorLoan": "SlopVec",
}


def string(text):
    return ("string", f'"{text}"')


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
            or functions["same_type"][-1] != (
                "both", ("call", "same_form", a, b), ("compare", ("call", "type_key", a), "==", ("call", "type_key", b)))):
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
                    ("vector_loan", "TVectorLoan"), ("record_loan", "TRecordLoan")):
        if functions[fn][-1] != ("call", "same_form", t, ("call", tag, string(""))):
            raise ValueError(f"review {fn} type test")
    if functions["view_type"][-1] != ("either", type_is(t, "TByteView"), ("call", "vector_view", t)):
        raise ValueError("review view_type test")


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
