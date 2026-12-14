"""Independent Python implementation of the Slop compiler subset. UTF-8 in, C11 out."""

from dataclasses import dataclass
import json
import re
import sys


class Error(Exception):
    """A source diagnostic with a half-open byte range."""


@dataclass(frozen=True)
class Token:
    kind: str
    text: str
    start: int
    end: int
    newline: bool = False

    def fail(self, message, category="compile"):
        raise Error(f"{category} {self.start} {self.end} {message}")


KEYWORDS = set("""
    fn type let mut in if then else match while for true false requires ensures
    invariant decreases where old out pub use move
""".split())

LEXEME = re.compile(
    rb'(?P<space>[ \t\r\n]+|//[^\r\n]*)'
    rb'|(?P<name>[a-zA-Z_][a-zA-Z_0-9]*)'
    rb'|(?P<number>[0-9]+)'
    rb'|(?P<string>"(?:[^"\\\r\n]|\\[^\r\n])*")'
    rb'|(?P<symbol>==>|->|=>|==|!=|<=|>=|&&|\|\||\|>|\.\.|[+*-][?%|]|[(){}\[\],:.+*/%=<>!?|-])'
)


def lex(data):
    try:
        data.decode()
    except UnicodeDecodeError as error:
        raise Error(f"lexical {error.start} {error.end} invalid UTF-8") from error
    pos, newline = 0, False
    while pos < len(data):
        match = LEXEME.match(data, pos)
        if not match:
            if data[pos] == 34:
                end = re.compile(rb'[\r\n]|\Z').search(data, pos).start()
                raise Error(f"lexical {pos} {end} UnclosedString")
            end = pos + 1
            while end < len(data) and 128 <= data[end] < 192:
                end += 1
            raise Error(f"lexical {pos} {end} Invalid")
        kind, text = match.lastgroup, match[0].decode()
        if kind == "space":
            newline |= "\n" in text or "\r" in text
        else:
            if kind == "name" and text in KEYWORDS:
                kind = "keyword"
            if kind == "string" and any(c not in '"\\nrt' for c in re.findall(r'\\(.)', text)):
                raise Error(f"lexical {pos} {match.end()} BadEscape")
            yield Token(kind, text, pos, match.end(), newline)
            newline = False
        pos = match.end()
    yield Token("eof", "", pos, pos, newline)


@dataclass
class Node:
    op: str
    token: Token
    args: tuple = ()


@dataclass
class Function:
    name: Token
    params: list
    result: str
    body: Node


COMPARISONS = {"==", "!=", "<", ">", "<=", ">="}
PRECEDENCE = {"||": 1, "&&": 2, **dict.fromkeys(COMPARISONS, 3),
              "+": 4, "-": 4, "*": 5, "/": 5, "%": 5}


class Parser:
    def __init__(self, data):
        self.tokens = list(lex(data))
        self.i = 0
        self.wrapped = False

    @property
    def token(self):
        return self.tokens[self.i]

    def take(self, expected=None):
        token = self.token
        if expected is not None and token.text != expected:
            token.fail(expected, "syntax")
        self.i += 1
        return token

    def accept(self, spelling):
        if self.token.text != spelling:
            return False
        self.take()
        return True

    def name(self):
        if self.token.kind != "name":
            self.token.fail("identifier", "syntax")
        return self.take()

    def program(self, compiler):
        variants, functions, sums = {}, [], {}
        reserved = {*C_TYPES, "Parser", "Compiler"}
        if compiler:
            reserved.add("Token")
            self.take("type")
            self.take("Token")
            self.take("=")
            while True:
                variants[self.name()] = ("Token", SIZE)
                self.take("(")
                self.take("usize")
                self.take(")")
                if not self.accept("|"):
                    break
        while self.token.kind != "eof":
            if self.accept("type"):
                name = self.name()
                if name.text in sums or name.text in reserved:
                    name.fail("duplicate or reserved type")
                self.take("=")
                cases = sums[name.text] = {}
                while True:
                    case = self.name()
                    payload = None
                    if self.accept("("):
                        payload = self.name()
                        if payload.text not in (SIZE, BYTE, DATA, BOOL):
                            payload.fail("unsupported constructor payload")
                        if self.token.text == ",":
                            self.token.fail("expected a variant with at most one payload")
                        self.take(")")
                    cases[case.text] = payload.text if payload else None
                    variants[case] = (name.text, payload.text) if payload else (name.text,)
                    if not self.accept("|"):
                        break
                continue
            self.take("fn")
            name = self.name()
            self.take("(")
            params = []
            if not self.accept(")"):
                while True:
                    mode = self.take().text if self.token.text in ("in", "mut") else ""
                    names = [self.name()]
                    while self.token.kind == "name":
                        names.append(self.name())
                    self.take(":")
                    if mode == "in" and self.accept("["):
                        self.take("u8")
                        self.take("]")
                        typ = DATA
                    else:
                        typ = self.name().text
                        if mode:
                            typ = f"{mode} {typ}"
                        elif not compiler and name.text == "main" and typ == DATA:
                            # Only an explicit borrowed slice opts main into stdin.
                            names[0].fail("expected in name:[u8] for main")
                    params.extend((param, typ) for param in names)
                    if not self.accept(","):
                        break
                self.take(")")
            self.take("->")
            result = self.name().text
            self.take("=")
            functions.append(Function(name, params, result, self.expr()))
        return variants, functions, sums

    def block(self):
        start = self.take("{")
        outer, self.wrapped = self.wrapped, False
        items = []
        while not self.accept("}"):
            t = self.token
            if self.accept("let"):
                op = "mutable" if self.accept("mut") else "bind"
                name = self.name()
                self.take("=")
                item = Node(op, name, (self.expr(),))
            elif self.accept("while"):
                cond = self.expr()
                self.take("decreases")
                item = Node("loop", t, (cond, self.expr(), self.block()))
            elif self.accept("for"):
                name = self.name()
                self.take("in")
                lo = self.expr()
                self.take("..")
                item = Node("for", name, (lo, self.expr(), self.block()))
            elif t.kind == "name" and self.tokens[self.i+1].text == "=" and not self.tokens[self.i+1].newline:
                self.take()
                self.take("=")
                item = Node("assign", t, (self.expr(),))
            else:
                item = self.expr()
            items.append(item)
            if self.token.text != "}" and not self.token.newline:
                self.token.fail("newline or }", "syntax")
        self.wrapped = outer
        return Node("block", start, tuple(items))

    def expr(self, minimum=0):
        t = self.token
        if minimum == 0 and self.accept("match"):
            value = self.expr()
            self.take("{")
            arms = []
            while True:
                case = self.name()
                binder = None
                if self.accept("("):
                    binder = self.name()
                    self.take(")")
                self.take("=>")
                arms.append((case, binder, self.expr()))
                if not self.accept(","):
                    break
            self.take("}")
            return Node("match", t, (value, *arms))
        if minimum == 0 and self.accept("if"):
            test = self.expr()
            self.take("then")
            yes = self.expr()
            self.take("else")
            return Node("if", t, (test, yes, self.expr()))
        left = self.atom()
        while self.wrapped or not self.token.newline:
            power = PRECEDENCE.get(self.token.text, 0)
            if power <= minimum:
                break
            op = self.take()
            left = Node(op.text, op, (left, self.expr(power)))
            if power == 3 and self.token.text in COMPARISONS:
                self.token.fail("chained comparisons are unsupported")
        return left

    def atom(self):
        if self.token.text == "{":
            return self.block()
        t = self.take()
        if t.text == "!":
            return Node("!", t, (self.atom(),))
        if t.text == "(":
            if self.accept(")"):
                return Node("unit", t)
            outer, self.wrapped = self.wrapped, True
            value = self.expr()
            self.take(")")
            self.wrapped = outer
            return value
        if t.kind in ("number", "string") or t.text in ("true", "false"):
            return Node(t.kind, t)
        if t.kind != "name":
            t.fail("expression", "syntax")
        if self.wrapped or not self.token.newline:
            if self.accept("."):
                self.take("len")
                return Node("length", t)
            if self.accept("["):
                outer, self.wrapped = self.wrapped, True
                args = [self.expr()]
                if self.accept(".."):
                    args.append(self.expr())
                self.take("]")
                self.wrapped = outer
                return Node("index" if len(args) == 1 else "slice", t, tuple(args))
            if self.accept("("):
                args = []
                outer, self.wrapped = self.wrapped, True
                if not self.accept(")"):
                    while True:
                        args.append(Node("borrow", self.name()) if self.accept("mut") else self.expr())
                        if not self.accept(","):
                            break
                    self.take(")")
                self.wrapped = outer
                return Node("call", t, tuple(args))
        return Node("local", t)


# Runtime declarations. Each signature lists the result followed by the parameters.
SIZE, BYTE, DATA, BOOL, VOID = "usize", "u8", "Bytes", "Bool", "Unit"
P, MP, C, MC = "in Parser", "mut Parser", "in Compiler", "mut Compiler"
C_TYPES = {SIZE: "size_t", BYTE: "uint8_t", DATA: "Bytes", BOOL: "bool", VOID: "void",
           "Mark": "Mark", P: "const Parser *", MP: "Parser *",
           C: "const Compiler *", MC: "Compiler *"}
STANDARD = {
    "contains": (BOOL, DATA, BYTE), "starts_with": (BOOL, DATA, SIZE, DATA),
    "widen": (SIZE, BYTE), "print_num": (VOID, SIZE), "print_line": (VOID, DATA),
    "print_bytes": (VOID, DATA), "utf8_error": (SIZE, DATA), "report_error": (VOID, DATA, SIZE),
    "mul": (SIZE, SIZE, SIZE), "div": (SIZE, SIZE, SIZE), "rem": (SIZE, SIZE, SIZE),
}
INTERNAL = {
    "at": (BOOL, P, DATA), "ahead": (BOOL, P, DATA), "kind": (BOOL, P, DATA),
    "line_break": (BOOL, P), "wrapped": (BOOL, P), "set_wrap": (VOID, MP, BOOL),
    "last_is": (BOOL, P, DATA), "remaining": (SIZE, P), "mark": ("Mark", P),
    "advance": (VOID, MP), "leaf": (VOID, MP, DATA), "finish": (VOID, MP, "Mark", DATA),
    "fail": (VOID, MP, DATA),
    "root": (SIZE, C), "tag": (DATA, C, SIZE), "text": (DATA, C, SIZE),
    "arity": (SIZE, C, SIZE), "child": (SIZE, C, SIZE, SIZE),
    "note": (VOID, MC, SIZE, DATA), "type_of": (DATA, C, SIZE),
    "set_receiver": (VOID, MC, SIZE, BOOL), "uses_receiver": (BOOL, C, SIZE),
    "declare": (VOID, MC, DATA, DATA, BOOL), "has_self": (BOOL, C, DATA),
    "parameter": (VOID, MC, DATA),
    "result_type": (DATA, C, DATA), "arg_count": (SIZE, C, DATA),
    "arg_type": (DATA, C, DATA, SIZE), "local_count": (SIZE, C),
    "push_local": (VOID, MC, DATA, DATA, BOOL), "rewind_locals": (VOID, MC, SIZE),
    "local_type": (DATA, C, DATA), "writable": (BOOL, C, DATA),
    "error_at": (VOID, MC, SIZE, DATA), "write": (VOID, MC, DATA),
    "problem": (VOID, MC, SIZE, DATA, DATA, DATA, DATA, DATA, SIZE),
    "compiler_mode": (BOOL, C),
}
ARITHMETIC = {"+": "add", "-": "sub", "*": "sl_mul", "/": "sl_div", "%": "sl_rem"}


def signatures(variants, functions, sums, compiler):
    table = STANDARD | INTERNAL if compiler else STANDARD.copy()
    receivers = {"contains", "starts_with"}
    if compiler:
        receivers.update(INTERNAL)
    for name, signature in variants.items():
        if name.text in table:
            name.fail("duplicate constructor")
        table[name.text] = signature
    values = {SIZE, BYTE, DATA, BOOL, *sums}
    if compiler:
        values.update(("Token", "Mark"))
    params = values | ({P, MP, C, MC} if compiler else set())
    for fn in functions:
        if fn.name.text in table:
            fn.name.fail("duplicate function or primitive")
        if fn.result not in values | {VOID}:
            fn.name.fail("unsupported result type")
        for name, typ in fn.params:
            if typ not in params:
                name.fail("unsupported parameter type or mode")
        contexts = [typ for _, typ in fn.params if typ in (P, MP, C, MC)]
        if (MP in contexts or MC in contexts) and (len(contexts) != 1 or fn.result != VOID):
            fn.name.fail("expected one exclusive context and Unit result")
        if fn.params and fn.params[0][0].text == "self":
            receivers.add(fn.name.text)
        table[fn.name.text] = (fn.result, *(typ for _, typ in fn.params))
    if compiler:
        for entry, sig in (("next_token", ("Token", DATA, SIZE)), ("parse", (VOID, MP)),
                           ("compile", (VOID, MC))):
            if table.get(entry) != sig:
                raise Error("compile 0 0 invalid compiler entry points")
    elif table.get("main") not in ((SIZE,), (VOID,), (SIZE, DATA), (VOID, DATA)):
        raise Error("compile 0 0 expected main() or main(in src:[u8]) returning Unit or usize")
    return table, receivers


def prototype(fn, types):
    typed = ", ".join(f"{types[typ]} v_{name.text}" for name, typ in fn.params)
    return f"static inline {types[fn.result]} sl_{fn.name.text}({typed or 'void'})"


class Emitter:
    """Type-check a function while building its C body. No output escapes on error."""

    def __init__(self, table, receivers, sums, types):
        self.table = table
        self.receivers = receivers
        self.sums = sums
        self.types = types
        self.locals = {}
        self.temps = []

    def bind(self, token, typ, mutable=False, *, first=False):
        if token.text == "self" and not first:
            token.fail("self must be the first parameter")
        if token.text in self.locals:
            token.fail("duplicate local or parameter")
        self.locals[token.text] = (typ, mutable)

    def lookup(self, token):
        if token.text not in self.locals:
            token.fail("unknown local")
        return self.locals[token.text]

    def ordered(self, args, render):
        # C leaves argument order open. Assign each eager operand in turn.
        # The comma expression sits inside any surrounding conditional or loop.
        if len(args) < 2:
            return render(*(code for _, code in args))
        steps, names = [], []
        for typ, code in args:
            name = f"t{len(self.temps)}"
            self.temps.append(f"{self.types[typ]} {name};")
            steps.append(f"{name} = {code}")
            names.append(name)
        steps.append(render(*names))
        return "(" + ", ".join(steps) + ")"

    def expr(self, node, wanted=None):
        typ, code = self.lower(node, wanted)
        if wanted and typ != wanted:
            node.token.fail(f"type mismatch, expected {wanted}, got {typ}")
        return typ, code

    def pair(self, a, b, wanted=None):
        if not wanted and a.op == "number":
            right = self.expr(b)
            return self.expr(a, right[0]), right
        left = self.expr(a, wanted)
        return left, self.expr(b, left[0])

    def lower(self, node, wanted):
        op, t, args = node.op, node.token, node.args
        name = t.text
        if op == "number":
            typ = BYTE if wanted == BYTE else SIZE
            digits = name.lstrip("0") or "0"
            if len(digits) > 10 or int(digits) > (255 if typ == BYTE else 4294967295):
                t.fail("integer literal out of range")
            return typ, f"(({self.types[typ]}){digits})"
        if op == "keyword":
            return BOOL, name
        if op == "string":
            data = json.loads(name, strict=False).encode()
            escaped = "".join(f"\\{b:03o}" for b in data)
            return DATA, f'(Bytes){{(const uint8_t *)"{escaped}", {len(data)}}}'
        if op in ("local", "borrow"):
            if op == "local" and name not in self.locals and name in self.table:
                result, *params = self.table[name]
                if not params and name in self.sums.get(result, {}):
                    return self.lower(Node("call", t), wanted)
            typ, _ = self.lookup(t)
            if op == "borrow":
                if typ not in (MP, MC):
                    t.fail("cannot borrow mutably")
            else:
                typ = {MP: P, MC: C}.get(typ, typ)
            return typ, f"v_{name}"
        if op in ("length", "index", "slice"):
            if self.lookup(t)[0] != DATA:
                t.fail("expected a byte slice")
            if op == "length":
                return SIZE, f"v_{name}.len"
            indices = [self.expr(x, SIZE) for x in args]
            if op == "index":
                return BYTE, f"at(v_{name}, {indices[0][1]})"
            return DATA, self.ordered(indices, lambda lo, hi: f"slice(v_{name}, {lo}, {hi})")
        if op == "call":
            if name not in self.table:
                t.fail("unknown function")
            result, *params = self.table[name]
            if len(params) == len(args) + 1 and name in self.receivers and "self" in self.locals:
                # Apply the usual argument and loan checks at the call site.
                mode = "borrow" if params[0] in (MP, MC) else "local"
                receiver = Token("name", "self", t.start, t.end)
                args = (Node(mode, receiver), *args)
            if len(params) != len(args):
                t.fail("wrong number of arguments")
            values = [self.expr(a, typ) for a, typ in zip(args, params)]
            if name in self.sums.get(result, {}):
                field = f", .data.f_{name} = {values[0][1]}" if values else ""
                return result, f"({self.types[result]}){{.tag = tag_{name}{field}}}"
            return result, self.ordered(values, lambda *xs: f"sl_{name}({', '.join(xs)})")
        if op == "if":
            test = self.expr(args[0], BOOL)[1]
            (typ, yes), (_, no) = self.pair(args[1], args[2], wanted)
            return typ, f"({test} ? {yes} : {no})"
        if op == "!":
            return BOOL, f"(!{self.expr(args[0], BOOL)[1]})"
        if op in ("&&", "||"):
            a, b = (self.expr(arg, BOOL)[1] for arg in args)
            return BOOL, f"({a} {op} {b})"
        if op in ARITHMETIC:
            values = [self.expr(arg, SIZE) for arg in args]
            return SIZE, self.ordered(values, lambda a, b: f"{ARITHMETIC[op]}({a}, {b})")
        if op in COMPARISONS:
            pair = self.pair(*args)
            typ = pair[0][0]
            if typ not in (SIZE, BYTE) and not (op in ("==", "!=") and typ in (BOOL, DATA)):
                t.fail("unsupported comparison")
            if typ == DATA:
                prefix = "!" if op == "!=" else ""
                return BOOL, self.ordered(pair, lambda a, b: f"{prefix}equal({a}, {b})")
            return BOOL, self.ordered(pair, lambda a, b: f"({a} {op} {b})")
        t.fail("unsupported expression")

    def statement(self, node):
        op, t, args = node.op, node.token, node.args
        if op == "match":
            return self.match(node, VOID)
        if op == "unit":
            return ""
        if op == "block":
            saved = self.locals.copy()
            code = "\n".join(self.statement(x) for x in args)
            self.locals = saved
            return "{\n" + code + "\n}"
        if op == "if":
            test = self.expr(args[0], BOOL)[1]
            yes, no = self.statement(args[1]), self.statement(args[2])
            return f"if ({test}) {{ {yes} }} else {{ {no} }}"
        if op == "loop":
            test = self.expr(args[0], BOOL)[1]
            measure = self.expr(args[1], SIZE)[1]
            body = self.statement(args[2])
            return (f"while ({test}) {{\nsize_t before = {measure};\n{body}\n"
                    f'require({measure} < before, "loop measure did not decrease");\n}}')
        if op == "for":
            lo, hi = (self.expr(bound, SIZE)[1] for bound in args[:2])
            self.bind(t, SIZE)
            body = self.statement(args[2])
            del self.locals[t.text]
            index = f"v_{t.text}"
            return (f"{{ size_t {index} = {lo};\nsize_t stop = {hi};\n"
                    f"for (; {index} < stop; ++{index}) {body}\n}}")
        if op == "assign":
            typ, mutable = self.lookup(t)
            if not mutable:
                t.fail("cannot assign to immutable binding")
            return f"v_{t.text} = {self.expr(args[0], typ)[1]};"
        if op in ("bind", "mutable"):
            typ, value = self.expr(args[0])
            if typ in (VOID, MP, MC, P, C):
                t.fail("cannot bind Unit or a loan")
            self.bind(t, typ, op == "mutable")
            return f"{self.types[typ]} v_{t.text} = {value}; (void)v_{t.text};"
        if op == "call":
            return self.expr(node, VOID)[1] + ";"
        t.fail("unsupported statement")

    def match(self, node, result):
        value, *arms = node.args
        typ, code = self.expr(value)
        if typ not in self.sums:
            value.token.fail("expected a tagged union")
        remaining = self.sums[typ].copy()
        lines = [f"{{ {self.types[typ]} subject = {code};", "switch (subject.tag) {"]
        for case, binder, body in arms:
            if case.text not in remaining:
                case.fail("unknown or repeated variant")
            payload = remaining.pop(case.text)
            if bool(payload) != bool(binder):
                case.fail("wrong number of pattern bindings")
            lines.append(f"case tag_{case.text}: {{")
            saved = self.locals.copy()
            if binder:
                self.bind(binder, payload)
                var = f"v_{binder.text}"
                lines.append(f"{self.types[payload]} {var} = subject.data.f_{case.text}; (void){var};")
            lines.append(self.tail(body, result))
            self.locals = saved
            lines.append("break; }" if result == VOID else "}")
        if remaining:
            node.token.fail("non-exhaustive match")
        lines.append("} }" if result == VOID else "} abort(); }")
        return "\n".join(lines)

    def tail(self, body, result):
        if result == VOID:
            return self.statement(body)
        items = body.args if body.op == "block" else (body,)
        if not items:
            body.token.fail("missing return value")
        lines = [self.statement(item) for item in items[:-1]]
        last = items[-1]
        if last.op == "match":
            lines.append(self.match(last, result))
        else:
            lines.append(f"return {self.expr(last, result)[1]};")
        return "\n".join(lines)

    def function(self, fn):
        lines = []
        for i, (name, typ) in enumerate(fn.params):
            self.bind(name, typ, first=i == 0)
            lines.append(f"(void)v_{name.text};")
        cursor = next((name.text for name, typ in fn.params if typ == MP), None)
        if cursor:
            lines.append(f"enter(v_{cursor});")
        lines.append(self.tail(fn.body, fn.result))
        if cursor:
            lines.append(f"--v_{cursor}->depth;")
        return "\n".join([prototype(fn, self.types) + " {", *self.temps, *lines, "}"])


def compile_source(data, compiler=False):
    variants, functions, sums = Parser(data).program(compiler)
    table, receivers = signatures(variants, functions, sums, compiler)
    types = C_TYPES | {name: f"sum_{name}" for name in sums}
    output = ['#include "runtime.h"']
    for typ, cases in sums.items():
        tags = ", ".join(f"tag_{case}" for case in cases)
        fields = " ".join(f"{types[p]} f_{case};" for case, p in cases.items() if p)
        data_field = f" union {{ {fields} }} data;" if fields else ""
        output.append(f"typedef struct {{ enum {{ {tags} }} tag;{data_field} }} {types[typ]};")
    if compiler:
        types["Token"] = "Token"
        output.extend(['static inline Token sl_next_token(Bytes, size_t);',
                       '#include "input.h"', '#include "parser_runtime.h"',
                       '#include "compiler_runtime.h"'])
        for variant, signature in variants.items():
            if signature[0] != "Token":
                continue
            name = variant.text
            output.append(f'static inline Token sl_{name}(size_t n) {{ return (Token){{"{name}", n}}; }}')
    for fn in functions:
        if not compiler or fn.name.text != "next_token":
            output.append(prototype(fn, types) + ";")
    for fn in functions:
        output.append(Emitter(table, receivers, sums, types).function(fn))
    if compiler:
        output.append('#include "compile_driver.c"')
    elif len(table["main"]) == 2:
        runner = "run_input_unit" if table["main"][0] == VOID else "run_input_status"
        output.append('#include "program_input.h"')
        output.append(f"int main(void) {{ return {runner}(sl_main); }}")
    elif table["main"] == (VOID,):
        output.append("int main(void) { sl_main(); return finish_program(0); }")
    else:
        output.append("int main(void) { return finish_program(sl_main()); }")
    return "\n".join(output) + "\n"


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--compiler"]):
        print("usage: slopc.py [--compiler] < source.slop > program.c", file=sys.stderr)
        sys.exit(2)
    try:
        sys.stdout.write(compile_source(sys.stdin.buffer.read(), len(sys.argv) == 2))
    except Error as error:
        sys.exit(str(error))
    except RecursionError:
        sys.exit("limit 0 0 nesting")
