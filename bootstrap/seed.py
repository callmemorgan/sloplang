"""Translate the tokenizer's small Slop subset to C11 for the first build."""

import json
from pathlib import Path

from lark import Lark


HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "compiler" / "tokenizer.slop"
PARSER = Lark.open(str(HERE / "seed.lark"), parser="lalr", lexer="basic")
TYPES = {"usize": "size_t", "u8": "uint8_t", "Bool": "bool", "[u8]": "Bytes", "Token": "Token"}
BUILTINS = {"contains": (["[u8]", "u8"], "Bool"), "starts_with": (["[u8]", "usize", "[u8]"], "Bool")}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def parameters(groups):
    for group in groups.children:
        *names, typ = group.children
        if group.data == "borrowed":
            check(typ == "u8", "only byte slices supported")
            typ = "[u8]"
        check(typ in TYPES, f"unknown type {typ}")
        for name in names:
            yield name, typ


class Function:
    """Check local types while lowering one function. Expressions have no side effects."""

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
            return "[u8]", f'(Bytes){{(const uint8_t *)"{literal}", {len(data)}}}'
        if kind == "variable":
            name, = args
            check(name in self.types, f"unknown local {name}")
            return self.types[name], f"v_{name}"
        if kind in ("length", "index", "slice"):
            name, *indices = args
            check(self.types.get(name) == "[u8]", f"expected byte slice {name}")
            if kind == "length":
                check(indices == ["len"], "the only slice field is len")
                return "usize", f"v_{name}.len"
            offsets = ", ".join(self.expect(i, "usize") for i in indices)
            if kind == "index":
                return "u8", f"at(v_{name}, {offsets})"
            return "[u8]", f"slice(v_{name}, {offsets})"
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
            if typ == "[u8]" and op in ("==", "!="):
                test = f"equal({a}, {b})"
                return "Bool", test if op == "==" else f"(!{test})"
            check(typ in ("u8", "usize"), f"cannot compare {typ}")
            return "Bool", f"({a} {op} {b})"
        raise AssertionError(kind)

    def statement(self, node):
        kind, args = node.data, node.children
        if kind == "loop":
            condition, measure, *body = args
            cond = self.expect(condition, "Bool")
            size = self.expect(measure, "usize")
            local = Function(self.signatures, list(self.types.items()))
            local.mutable = self.mutable.copy()
            statements = "\n".join(local.statement(s) for s in body)
            return (f"while ({cond}) {{\nsize_t before = {size};\n{statements}\n"
                    f'require({size} < before, "loop measure did not decrease");\n}}')
        name, value = args
        if kind == "assign":
            check(name in self.mutable, f"cannot assign to {name}")
            return f"v_{name} = {self.expect(value, self.types[name])};"
        check(name not in self.types, f"duplicate local {name}")
        typ, code = self.expr(value)
        self.types[name] = typ
        if kind == "mutable":
            self.mutable.add(name)
        return f"{TYPES[typ]} v_{name} = {code};"

    def body(self, node, result):
        *statements, tail = node.children if node.data == "block" else [node]
        lines = [self.statement(stmt) for stmt in statements]
        lines.append(f"return {self.expect(tail, result)};")
        return "\n".join(lines)


def emit_c(tree):
    tags, *functions = tree.children
    typename, *variants = tags.children
    check(typename == "Token", "seed expects a Token declaration")
    lines = [(HERE / "runtime.h").read_text()]
    signatures = BUILTINS.copy()
    for variant in variants:
        name, typ = variant.children
        check(typ == "usize" and name not in signatures, f"invalid variant {name}")
        signatures[name] = (["usize"], "Token")
        lines.append(f'static Token sl_{name}(size_t i) {{ return (Token){{"{name}", i}}; }}')

    definitions = []
    for fn in functions:
        name, groups, result, body = fn.children
        check(name not in signatures and result in TYPES, f"invalid function {name}")
        params = list(parameters(groups))
        signatures[name] = ([t for _, t in params], result)
        decl = ", ".join(f"{TYPES[t]} v_{n}" for n, t in params)
        head = f"static {TYPES[result]} sl_{name}({decl})"
        lines.append(head + ";")
        definitions.append((head, params, result, body))

    check(signatures.get("next_token") == (["[u8]", "usize"], "Token"), "bad entry point")
    for head, params, result, body in definitions:
        code = Function(signatures, params).body(body, result)
        lines.append(f"{head} {{\n{code}\n}}")
    lines.append((HERE / "driver.c").read_text())
    return "\n".join(lines)
