"""Translate the compiler's small Slop subset to C11 for the first build."""

import json

from lark import Lark

from .sources import BUILTINS, COMPILER, CURSOR, HERE, RECEIVERS, SOURCE


PARSER = Lark.open(str(HERE / "seed.lark"), parser="lalr", lexer="basic")
TYPES = {
    "f64": "double",
    "usize": "size_t", "u8": "uint8_t", "Bool": "bool", "Bytes": "Bytes", "Token": "Token",
    "in Parser": "const Parser *", "mut Parser": "Parser *", "Mark": "Mark", "Unit": "void",
    "in Compiler": "const Compiler *", "mut Compiler": "Compiler *",
    **{t: t for t in ("Words", "WordHeap", "Strings", "WordMap", "Buffer", "Pattern", "PathTree",
                       "FileMapping", "Input", "ByteVec", "ByteView")},
    "mut ByteVec": "ByteVec *",
}
READ_MODE = {"mut Parser": "in Parser", "mut Compiler": "in Compiler"}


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

    def __init__(self, signatures, params, receivers):
        self.signatures = signatures
        self.receivers = receivers
        self.temps = []
        self.types = dict(params)
        self.mutable = set()
        check(all(n != "self" for n, _ in params[1:]), "self must be the first parameter")
        check(len(self.types) == len(params), "duplicate parameter")

    def expect(self, node, typ):
        actual, code = self.expr(node)
        check(typ == actual, f"expected {typ}, found {actual}")
        return code

    def ordered(self, nodes, types, codes, render):
        # C can reorder eager operands. Bind all nontrivial ones before
        # the last in a comma expression, inside any enclosing guard or loop.
        assignments = []
        for i, node in enumerate(nodes[:-1]):
            if node.data in ("variable", "borrow_mut", "length", "number", "string", "yes", "no"):
                continue
            tmp = f"t_{len(self.temps)}"
            self.temps.append(f"{TYPES[types[i]]} {tmp};")
            assignments.append(f"{tmp} = {codes[i]}")
            codes[i] = tmp
        code = render(*codes)
        return f"({', '.join(assignments)}, {code})" if assignments else code

    def expr(self, node):
        kind, args = node.data, node.children
        if kind == "number":
            n = int(args[0])
            check(n <= 2**32 - 1, "seed integer too large")
            return "usize", f"((size_t){n})"
        if kind in ("yes", "no"):
            return "Bool", "true" if kind == "yes" else "false"
        if kind == "string":
            # The scanner already restricts escapes to the five shared with
            # JSON. Slop also permits literal tabs and other control bytes.
            data = json.loads(args[0], strict=False).encode("utf-8")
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
            if kind == "index":
                return "u8", f"at(v_{name}, {self.expect(indices[0], 'usize')})"
            offsets = [self.expect(i, "usize") for i in indices]
            return "Bytes", self.ordered(indices, ["usize", "usize"], offsets,
                                         lambda a, b: f"slice(v_{name}, {a}, {b})")
        if kind == "call":
            name, *values = args
            check(name in self.signatures, f"unknown function {name}")
            types, result = self.signatures[name]
            params = []
            receiver = self.types.get("self")
            if receiver is not None and name in self.receivers and len(types) == len(values) + 1:
                check(types[0] in (receiver, READ_MODE.get(receiver)),
                      f"expected {types[0]} for implicit self, found {receiver}")
                params.append("v_self")
                types = types[1:]
            check(len(values) == len(types), f"wrong number of arguments to {name}")
            codes = [self.expect(v, t) for v, t in zip(values, types)]
            return result, self.ordered(values, types, codes,
                                        lambda *args: f"sl_{name}({', '.join([*params, *args])})")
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
            codes = [self.expect(x, "usize") for x in args]
            return "usize", self.ordered(args, ["usize", "usize"], codes,
                                         lambda a, b: f"{kind}({a}, {b})")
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
                test = self.ordered([left, right], [typ, typ], [a, b],
                                    lambda x, y: f"equal({x}, {y})")
                return "Bool", test if op == "==" else f"(!{test})"
            check(typ in ("u8", "usize"), f"cannot compare {typ}")
            return "Bool", self.ordered([left, right], [typ, typ], [a, b],
                                        lambda x, y: f"({x} {op} {y})")
        raise ValueError(f"unsupported expression {kind}")

    def scope(self):
        local = Function(self.signatures, list(self.types.items()), self.receivers)
        local.temps = self.temps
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
        if kind == "range_loop":
            name, start, end, *body = args
            check(name != "self", "self is reserved for the first parameter")
            check(name not in self.types, f"duplicate local {name}")
            lo = self.expect(start, "usize")
            hi = self.expect(end, "usize")
            local = self.scope()
            local.types[name] = "usize"
            statements = "\n".join(local.statement(s) for s in body)
            return (f"{{\nsize_t v_{name} = {lo};\nsize_t stop = {hi};\n"
                    f"for (; v_{name} < stop; ++v_{name}) {{\n{statements}\n}}\n}}")
        if kind == "loop":
            condition, measure, *body = args
            cond = self.expect(condition, "Bool")
            size = self.expect(measure, "usize")
            local = self.scope()
            statements = "\n".join(local.statement(s) for s in body)
            return ("{\nsize_t previous = 0;\nbool entered = false;\n"
                    f"while ({cond}) {{\nsize_t before = {size};\n"
                    'if (entered) require(before < previous, "loop measure did not decrease");\n'
                    f"previous = before;\nentered = true;\n{statements}\n}}\n}}")
        check(kind in ("assign", "bind", "mutable"), f"unexpected statement {kind}")
        name, value = args
        if kind == "assign":
            check(name in self.mutable, f"cannot assign to {name}")
            return f"v_{name} = {self.expect(value, self.types[name])};"
        check(name != "self", "self is reserved for the first parameter")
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


def emit_c(tree, *, parser=False, compiler=False, headers=False):
    def include(name):
        if headers:
            return f'#include "{name}"'
        legacy = HERE / "legacy"
        text = ((legacy if (legacy / name).is_file() else HERE) / name).read_text()
        if name == "compiler_runtime.h":
            text = text.replace('#include "instances.h"', (legacy / "instances.h").read_text())
            text = text.replace('#include "recheck.h"', (legacy / "recheck.h").read_text())
        if name == "compile_driver.c":
            text = text.replace('#include "modules.h"', (legacy / "modules.h").read_text())
        return text

    parser = parser or compiler
    tags, *functions = (node.children[0] if node.data == "public" else node for node in tree.children)
    typename, *variants = tags.children
    check(typename == "Token", "seed expects a Token declaration")
    lines = [include("runtime.h")]
    signatures = BUILTINS.copy()
    if parser:
        signatures.update(CURSOR)
    if compiler:
        signatures.update(COMPILER)
    receivers = signatures.keys() & RECEIVERS
    for variant in variants:
        name, typ = variant.children
        check(typ == "usize" and name not in signatures, f"invalid variant {name}")
        signatures[name] = (["usize"], "Token")
        lines.append(f'static Token sl_{name}(size_t i) {{ return (Token){{"{name}", i}}; }}')

    lines.append("static Token sl_next_token(Bytes, size_t);")
    lines.append(include("input.h"))
    if parser:
        lines.append(include("parser_runtime.h"))
    if compiler:
        lines.append(include("compiler_runtime.h"))
    definitions = []
    for fn in functions:
        name, groups, result, body = fn.children
        check(name not in signatures and result in TYPES, f"invalid function {name}")
        params = list(parameters(groups))
        contexts = [t for _, t in params if t in READ_MODE or t in READ_MODE.values()]
        if any(t in READ_MODE for t in contexts):
            check(result == "Unit" and len(contexts) == 1,
                  "a mutable context requires a Unit result and no other context")
        if params and params[0][0] == "self":
            receivers.add(name)
        signatures[name] = ([t for _, t in params], result)
        decl = ", ".join(f"{TYPES[t]} v_{n}" for n, t in params) or "void"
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
        function = Function(signatures, params, receivers)
        code = function.body(body, result)
        for name, typ in params:
            if typ == "mut Parser":
                code = f"enter(v_{name});\n{code}\n--v_{name}->depth;"
        lines.extend([f"{head} {{", *function.temps, code, "}"])
    driver = "compile_driver.c" if compiler else "parse_driver.c" if parser else "driver.c"
    lines.append(include(driver))
    return "\n".join(lines) + ("\n" if headers else "")
