"""Translate the compiler's small Slop subset to C11 for the first build."""

import json
from pathlib import Path

from lark import Lark


HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "compiler" / "tokenizer.slop"
PARSER = Lark.open(str(HERE / "seed.lark"), parser="lalr", lexer="basic")
TYPES = {
    "usize": "size_t", "u8": "uint8_t", "Bool": "bool", "Bytes": "Bytes", "Token": "Token",
    "in Parser": "const Parser *", "mut Parser": "Parser *", "Mark": "Mark", "Unit": "void",
    "in Compiler": "const Compiler *", "mut Compiler": "Compiler *",
}
READ_MODE = {"mut Parser": "in Parser", "mut Compiler": "in Compiler"}
BUILTINS = {
    "contains": (["Bytes", "u8"], "Bool"),
    "starts_with": (["Bytes", "usize", "Bytes"], "Bool"),
    "print_line": (["Bytes"], "Unit"),
    "print_num": (["usize"], "Unit"),
    "widen": (["u8"], "usize"),
    "mul": (["usize", "usize"], "usize"),
    "div": (["usize", "usize"], "usize"),
    "rem": (["usize", "usize"], "usize"),
}
CURSOR = {
    "at": (["in Parser", "Bytes"], "Bool"),
    "ahead": (["in Parser", "Bytes"], "Bool"),
    "kind": (["in Parser", "Bytes"], "Bool"),
    "line_break": (["in Parser"], "Bool"),
    "wrapped": (["in Parser"], "Bool"),
    "set_wrap": (["mut Parser", "Bool"], "Unit"),
    "last_is": (["in Parser", "Bytes"], "Bool"),
    "remaining": (["in Parser"], "usize"),
    "mark": (["in Parser"], "Mark"),
    "advance": (["mut Parser"], "Unit"),
    "leaf": (["mut Parser", "Bytes"], "Unit"),
    "finish": (["mut Parser", "Mark", "Bytes"], "Unit"),
    "fail": (["mut Parser", "Bytes"], "Unit"),
}
COMPILER = {
    "tag": (["in Compiler", "usize"], "Bytes"),
    "text": (["in Compiler", "usize"], "Bytes"),
    "arity": (["in Compiler", "usize"], "usize"),
    "child": (["in Compiler", "usize", "usize"], "usize"),
    "root": (["in Compiler"], "usize"),
    "note": (["mut Compiler", "usize", "Bytes"], "Unit"),
    "type_of": (["in Compiler", "usize"], "Bytes"),
    "declare": (["mut Compiler", "Bytes", "Bytes"], "Unit"),
    "parameter": (["mut Compiler", "Bytes"], "Unit"),
    "result_type": (["in Compiler", "Bytes"], "Bytes"),
    "arg_count": (["in Compiler", "Bytes"], "usize"),
    "arg_type": (["in Compiler", "Bytes", "usize"], "Bytes"),
    "local_count": (["in Compiler"], "usize"),
    "push_local": (["mut Compiler", "Bytes", "Bytes", "Bool"], "Unit"),
    "rewind_locals": (["mut Compiler", "usize"], "Unit"),
    "local_type": (["in Compiler", "Bytes"], "Bytes"),
    "writable": (["in Compiler", "Bytes"], "Bool"),
    "error_at": (["mut Compiler", "usize", "Bytes"], "Unit"),
    "write": (["mut Compiler", "Bytes"], "Unit"),
    "compiler_mode": (["in Compiler"], "Bool"),
}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def parameters(groups):
    for group in groups.children:
        *names, typ = group.children
        if group.data == "borrowed":
            check(typ == "u8", "only byte slices supported")
            typ = "Bytes"
        elif group.data in ("shared", "exclusive"):
            typ = f"mut {typ}" if group.data == "exclusive" else f"in {typ}"
        check(typ in TYPES and typ != "Unit", f"invalid parameter type {typ}")
        for name in names:
            yield name, typ


class Function:
    """Check local types while lowering one function. Only Unit calls can mutate."""

    def __init__(self, signatures, params):
        self.signatures = signatures
        self.types = dict(params)
        self.mutable = set()
        check(len(self.types) == len(params), "duplicate parameter")

    def expect(self, node, typ):
        actual, code = self.expr(node)
        check(typ == actual, f"expected {typ}, found {actual}")
        return code

    def expr(self, node):
        kind, args = node.data, node.children
        if kind == "number":
            n = int(args[0])
            check(n <= 2**32 - 1, "seed integer too large")
            return "usize", f"((size_t){n})"
        if kind in ("yes", "no"):
            return "Bool", "true" if kind == "yes" else "false"
        if kind == "string":
            data = json.loads(args[0]).encode("utf-8")
            # Fixed-width escapes avoid C's escape and character-set rules.
            literal = "".join(f"\\{b:03o}" for b in data)
            return "Bytes", f'(Bytes){{(const uint8_t *)"{literal}", {len(data)}}}'
        if kind == "variable":
            name, = args
            check(name in self.types, f"unknown local {name}")
            typ = self.types[name]
            return READ_MODE.get(typ, typ), f"v_{name}"
        if kind == "borrow_mut":
            name, = args
            typ = self.types.get(name)
            check(typ in READ_MODE, f"cannot borrow {name} mutably")
            return typ, f"v_{name}"
        if kind in ("length", "index", "slice"):
            name, *indices = args
            check(self.types.get(name) == "Bytes", f"expected byte slice {name}")
            if kind == "length":
                check(indices == ["len"], "the only slice field is len")
                return "usize", f"v_{name}.len"
            offsets = ", ".join(self.expect(i, "usize") for i in indices)
            if kind == "index":
                return "u8", f"at(v_{name}, {offsets})"
            return "Bytes", f"slice(v_{name}, {offsets})"
        if kind == "call":
            name, *values = args
            check(name in self.signatures, f"unknown function {name}")
            types, result = self.signatures[name]
            check(len(values) == len(types), f"wrong number of arguments to {name}")
            params = ", ".join(self.expect(v, t) for v, t in zip(values, types))
            return result, f"sl_{name}({params})"
        if kind == "branch":
            test, yes, no = args
            cond = self.expect(test, "Bool")
            typ, a = self.expr(yes)
            b = self.expect(no, typ)
            return typ, f"({cond} ? {a} : {b})"
        if kind == "negate":
            return "Bool", f"(!{self.expect(args[0], 'Bool')})"
        if kind in ("both", "either"):
            a, b = (self.expect(x, "Bool") for x in args)
            op = "&&" if kind == "both" else "||"
            return "Bool", f"({a} {op} {b})"
        if kind in ("add", "sub"):
            a, b = (self.expect(x, "usize") for x in args)
            return "usize", f"{kind}({a}, {b})"
        if kind == "compare":
            left, op, right = args
            typ, a = self.expr(left)
            if typ == "u8" and right.data == "number":
                value = int(right.children[0])
                check(value <= 255, "byte literal out of range")
                b = str(value)
            else:
                b = self.expect(right, typ)
            if typ == "Bytes" and op in ("==", "!="):
                test = f"equal({a}, {b})"
                return "Bool", test if op == "==" else f"(!{test})"
            check(typ in ("u8", "usize"), f"cannot compare {typ}")
            return "Bool", f"({a} {op} {b})"
        raise AssertionError(kind)

    def scope(self):
        local = Function(self.signatures, list(self.types.items()))
        local.mutable = self.mutable.copy()
        return local

    def statement(self, node):
        kind, args = node.data, node.children
        if kind == "unit":
            return ""
        if kind == "call":
            return self.expect(node, "Unit") + ";"
        if kind == "branch":
            condition, yes, no = args
            cond = self.expect(condition, "Bool")
            return (f"if ({cond}) {{\n{self.scope().statement(yes)}\n}} "
                    f"else {{\n{self.scope().statement(no)}\n}}")
        if kind == "block":
            local = self.scope()
            return "{\n" + "\n".join(local.statement(s) for s in args) + "\n}"
        if kind == "loop":
            condition, measure, *body = args
            cond = self.expect(condition, "Bool")
            size = self.expect(measure, "usize")
            local = self.scope()
            statements = "\n".join(local.statement(s) for s in body)
            return (f"while ({cond}) {{\nsize_t before = {size};\n{statements}\n"
                    f'require({size} < before, "loop measure did not decrease");\n}}')
        check(kind in ("assign", "bind", "mutable"), f"unexpected statement {kind}")
        name, value = args
        if kind == "assign":
            check(name in self.mutable, f"cannot assign to {name}")
            return f"v_{name} = {self.expect(value, self.types[name])};"
        check(name not in self.types, f"duplicate local {name}")
        typ, code = self.expr(value)
        check(typ != "Unit" and typ not in READ_MODE.values(), f"cannot bind {typ}")
        self.types[name] = typ
        if kind == "mutable":
            self.mutable.add(name)
        return f"{TYPES[typ]} v_{name} = {code};"

    def body(self, node, result):
        if result == "Unit":
            return self.statement(node)
        *statements, tail = node.children if node.data == "block" else [node]
        lines = [self.statement(stmt) for stmt in statements]
        lines.append(f"return {self.expect(tail, result)};")
        return "\n".join(lines)


def emit_c(tree, *, parser=False, compiler=False):
    parser = parser or compiler
    tags, *functions = tree.children
    typename, *variants = tags.children
    check(typename == "Token", "seed expects a Token declaration")
    lines = [(HERE / "runtime.h").read_text()]
    signatures = BUILTINS.copy()
    if parser:
        signatures.update(CURSOR)
    if compiler:
        signatures.update(COMPILER)
    for variant in variants:
        name, typ = variant.children
        check(typ == "usize" and name not in signatures, f"invalid variant {name}")
        signatures[name] = (["usize"], "Token")
        lines.append(f'static Token sl_{name}(size_t i) {{ return (Token){{"{name}", i}}; }}')

    lines.append("static Token sl_next_token(Bytes, size_t);")
    lines.append((HERE / "input.h").read_text())
    if parser:
        lines.append((HERE / "parser_runtime.h").read_text())
    if compiler:
        lines.append((HERE / "compiler_runtime.h").read_text())
    definitions = []
    for fn in functions:
        name, groups, result, body = fn.children
        check(name not in signatures and result in TYPES, f"invalid function {name}")
        params = list(parameters(groups))
        writes = [n for n, t in params if t in READ_MODE]
        check(not writes or (result == "Unit" and len(writes) == 1),
              "seed allows one mutable reference in Unit functions")
        signatures[name] = ([t for _, t in params], result)
        decl = ", ".join(f"{TYPES[t]} v_{n}" for n, t in params)
        head = f"static {TYPES[result]} sl_{name}({decl})"
        if name != "next_token":
            lines.append(head + ";")
        definitions.append((head, params, result, body))

    check(signatures.get("next_token") == (["Bytes", "usize"], "Token"), "bad entry point")
    if parser:
        check(signatures.get("parse") == (["mut Parser"], "Unit"), "bad parser entry point")
    if compiler:
        check(signatures.get("compile") == (["mut Compiler"], "Unit"), "bad compiler entry point")
    for head, params, result, body in definitions:
        code = Function(signatures, params).body(body, result)
        for name, typ in params:
            if typ == "mut Parser":
                code = f"enter(v_{name});\n{code}\n--v_{name}->depth;"
        lines.append(f"{head} {{\n{code}\n}}")
    driver = "compile_driver.c" if compiler else "parse_driver.c" if parser else "driver.c"
    lines.append((HERE / driver).read_text())
    return "\n".join(lines)
