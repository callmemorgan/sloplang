"""Independent Python implementation of the Slop compiler subset. UTF-8 in, C11 out."""

from contextlib import contextmanager
from dataclasses import dataclass, replace
from graphlib import CycleError, TopologicalSorter
import json
import math
import os
from pathlib import Path
import re
import stat
import struct
import sys


class Error(Exception):
    """A source diagnostic with a half-open byte range."""

    def __init__(self, category, start, end, message, module=None):
        prefix = ""
        if module:
            prefix_bytes = module.data[:start]
            line = 1 + prefix_bytes.count(b"\n") + prefix_bytes.count(b"\r") - prefix_bytes.count(b"\r\n")
            column = start - max(prefix_bytes.rfind(b"\n"), prefix_bytes.rfind(b"\r"))
            prefix = f"{module.path}:{line}:{column}: "
        super().__init__(f"{prefix}{category} {start} {end} {message}")


@dataclass(frozen=True)
class Token:
    kind: str
    text: str
    start: int
    end: int
    newline: bool = False
    module: "Module | None" = None

    @property
    def symbol(self):
        if self.module is None or self.kind == "resolved":
            return self.text
        # Imports precede declarations, so forward references belong to this file.
        return self.module.names.get(self.text, self.module.prefix + self.text)

    def fail(self, message, category="compile"):
        raise Error(category, self.start, self.end, message, self.module)


KEYWORDS = set("""
    fn type let mut in if then else match while for true false requires ensures
    invariant decreases where old out pub use move return break continue
""".split())

LEXEME = re.compile(
    rb'(?P<space>[ \t\r\n]+|//[^\r\n]*)'
    rb'|(?P<name>[a-zA-Z_][a-zA-Z_0-9]*)'
    rb'|(?P<real>[0-9]+(?:\.[0-9]+(?:[eE][+-]?[0-9]+)?|[eE][+-]?[0-9]+))'
    rb'|(?P<number>[0-9]+)'
    rb'|(?P<string>"(?:[^"\\\r\n]|\\[^\r\n])*")'
    rb'|(?P<symbol>==>|->|=>|==|!=|<=|>=|&&|\|\||\|>|\.\.|[+*-][?%|]|[(){}\[\],:.+*/%=<>!?|-])'
)


def lex(data, module=None):
    try:
        data.decode()
    except UnicodeDecodeError as error:
        raise Error("lexical", error.start, error.end, "invalid UTF-8", module) from error
    pos, newline = 0, False
    while pos < len(data):
        match = LEXEME.match(data, pos)
        if not match:
            if data[pos] == 34:
                end = re.compile(rb'[\r\n]|\Z').search(data, pos).start()
                raise Error("lexical", pos, end, "UnclosedString", module)
            end = pos + 1
            while end < len(data) and 128 <= data[end] < 192:
                end += 1
            raise Error("lexical", pos, end, "Invalid", module)
        kind, text = match.lastgroup, match[0].decode()
        if kind == "space":
            newline |= "\n" in text or "\r" in text
        else:
            if kind == "name" and text in KEYWORDS:
                kind = "keyword"
            if kind == "string" and any(c not in '"\\nrt' for c in re.findall(r'\\(.)', text)):
                raise Error("lexical", pos, match.end(), "BadEscape", module)
            yield Token(kind, text, pos, match.end(), newline, module)
            newline = False
        pos = match.end()
    yield Token("eof", "", pos, pos, newline, module)


@dataclass
class Node:
    op: str
    token: Token
    args: tuple = ()
    type_args: tuple = ()


@dataclass(frozen=True)
class TypeRef:
    name: Token
    args: tuple["TypeRef", ...] = ()
    mode: str = ""

    @property
    def head(self):
        # A bare Result can be a user declaration. Only its application
        # names the built-in sum, even when a module imports a Result.
        return "Result" if self.args and self.name.text == "Result" else self.name.symbol


@dataclass
class Template:
    name: Token
    parameters: tuple[Token, ...]
    params: list[tuple[Token, TypeRef]]
    result: TypeRef
    body: Node | None = None  # A constructor has no function body.
    effects: frozenset[str] | None = None


@dataclass
class Function:
    name: Token
    params: list[tuple[Token, str]]
    result: str
    body: Node
    effects: frozenset[str] | None
    bindings: dict[str, str]
    depth: int


@dataclass
class Aggregate:
    name: Token
    kind: str
    members: dict[str, TypeRef | Token | None]
    parameters: tuple[Token, ...] = ()


@dataclass(frozen=True)
class Callback:
    params: tuple[TypeRef | Token, ...]
    result: TypeRef | Token
    effects: frozenset[str]
    parameters: tuple[Token, ...] = ()

    @property
    def signature(self):
        return self.result.symbol, *(param.symbol for param in self.params)


COMPARISONS = {"==", "!=", "<", ">", "<=", ">="}
PRECEDENCE = {"||": 1, "&&": 2, **dict.fromkeys(COMPARISONS, 3),
              "+": 4, "-": 4, "*": 5, "/": 5, "%": 5}


class Parser:
    def __init__(self, data, module=None):
        self.module = module
        self.tokens = list(lex(data, module))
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

    def imports(self):
        while self.accept("use"):
            start = self.token.start
            path = []
            while True:
                part = self.name()
                path.append(part.text)
                self.take(".")
                if self.accept("{"):
                    break
            items = [self.name()]
            while self.accept(","):
                items.append(self.name())
            self.take("}")
            site = Token("path", "", start, part.end, module=self.module)
            yield site, Path(*path).with_suffix(".slop"), items

    def declaration(self, public, owner=None):
        token = self.name()
        if token.text in PARALLEL_OPS:
            token.fail("reserved function name")
        if self.module:
            self.module.declare(token, public, owner)
        return token

    def type_parameters(self):
        self.parameters = {}
        if self.accept("["):
            while True:
                param = self.name()
                if param.text in self.parameters:
                    param.fail("duplicate type parameter")
                if (param.text in C_TYPES or param.text in ("Parser", "Compiler", "Result")
                        or self.compiler and param.text == "Token"):
                    param.fail("reserved type parameter name")
                self.parameters[param.text] = param
                if self.token.text == ":":
                    self.token.fail("unsupported type parameter constraint")
                if not self.accept(","):
                    break
            self.take("]")
        return tuple(self.parameters.values())

    def type_arguments(self, public):
        self.take("[")
        args = [self.type_name(public)]
        while self.accept(","):
            args.append(self.type_name(public))
        self.take("]")
        return tuple(args)

    def type_name(self, public, mode=""):
        token = self.name()
        args = self.type_arguments(public) if self.token.text == "[" else ()
        if token.text in self.parameters:
            if args:
                token.fail("a type parameter cannot take type arguments")
        elif token.text == "Result" and args:
            if self.compiler:
                token.fail("Result is unavailable in compiler mode")
            if len(args) != 2:
                token.fail("Result expects two type arguments")
        elif self.module:
            self.module.references.append((token, public))
        return TypeRef(token, args, mode)

    def effect_row(self, compiler):
        if self.token.text != "!":
            return None
        if compiler:
            self.token.fail("effect annotations are unsupported in compiler mode")
        self.take("!")
        self.take("{")
        effects = set()
        if not self.accept("}"):
            while True:
                label = self.name()
                if label.text not in EFFECTS:
                    label.fail("unknown effect")
                if label.text in effects:
                    label.fail("duplicate effect")
                effects.add(label.text)
                if not self.accept(","):
                    break
            self.take("}")
        return frozenset(effects)

    def program(self, compiler):
        self.compiler = compiler
        self.types = {}
        constructors, functions, callbacks = {}, [], {}
        reserved = {*C_TYPES, "Parser", "Compiler"}
        if compiler:
            reserved.add("Token")
            self.accept("pub")
            self.take("type")
            self.take("Token")
            self.take("=")
            while True:
                constructors[self.declaration(False)] = ("Token", SIZE)
                self.take("(")
                self.take("usize")
                self.take(")")
                if not self.accept("|"):
                    break
        while self.token.kind != "eof":
            if self.token.text == "use":
                message = "use must precede declarations" if self.module else "use requires --file"
                self.token.fail(message, "module")
            public = self.accept("pub")
            if self.accept("type"):
                name = self.declaration(public)
                if self.module and name.text == "main":
                    name.fail("main must be a function")
                if name.text in reserved:
                    name.fail("duplicate or reserved type")
                reserved.add(name.text)
                parameters = self.type_parameters()
                if parameters and name.text in ("Result", "main"):
                    name.fail("reserved generic type name")
                self.take("=")
                if self.accept("fn"):
                    if compiler:
                        name.fail("callbacks are unavailable in compiler mode")
                    if name.text in STANDARD:
                        name.fail("reserved callback type name")
                    self.take("(")
                    params = []
                    if not self.accept(")"):
                        while True:
                            params.append(self.type_name(public))
                            if not self.accept(","):
                                break
                        self.take(")")
                    self.take("->")
                    result = self.type_name(public)
                    effects = self.effect_row(compiler)
                    if effects is None:
                        name.fail("a callback requires an explicit effect row")
                    callbacks[name.symbol] = Callback(tuple(params), result, effects, parameters)
                    continue
                if self.accept("{"):
                    fields = {}
                    self.types[name.symbol] = Aggregate(name, "record", fields, parameters)
                    while True:
                        field = self.name()
                        if field.text in fields:
                            field.fail("duplicate record field")
                        self.take(":")
                        fields[field.text] = self.type_name(public)
                        if not self.accept(","):
                            break
                    self.take("}")
                    constructors[name] = (name.symbol, *fields.values())
                    continue
                cases = {}
                self.types[name.symbol] = Aggregate(name, "sum", cases, parameters)
                while True:
                    case = self.declaration(public, name)
                    payload = None
                    if self.accept("("):
                        payload = self.type_name(public)
                        if self.token.text == ",":
                            self.token.fail("expected a variant with at most one payload")
                        self.take(")")
                    cases[case.symbol] = payload
                    constructors[case] = (name.symbol, payload) if payload else (name.symbol,)
                    if not self.accept("|"):
                        break
                continue
            self.take("fn")
            name = self.declaration(public)
            parameters = self.type_parameters()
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
                        typ = TypeRef(replace(names[0], kind="resolved", text=DATA))
                    else:
                        typ = self.type_name(public, mode)
                        if not compiler and name.text == "main" and typ.head == DATA:
                            # Only an explicit borrowed slice opts main into stdin.
                            names[0].fail("expected in name:[u8] for main")
                    params.extend((param, typ) for param in names)
                    if not self.accept(","):
                        break
                self.take(")")
            self.take("->")
            result = self.type_name(public)
            effects = self.effect_row(compiler)
            self.take("=")
            functions.append(Template(name, parameters, params, result, self.expr(), effects))
        return constructors, functions, self.types, callbacks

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
            elif t.text == "scratch" and self.tokens[self.i + 1].text == "{":
                self.take()
                item = Node("scratch", t, self.block().args)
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
            elif self.accept("return"):
                item = Node("return", t, (self.expr(),))
            elif self.accept("break") or self.accept("continue"):
                item = Node(t.text, t)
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
        value = self.primary()
        while self.wrapped or not self.token.newline:
            if self.accept("."):
                value = Node("field", self.name(), (value,))
            elif self.token.text == "?":
                value = Node("try", self.take(), (value,))
            else:
                break
        return value

    def applied_call(self):
        # Only a following argument list distinguishes f[T](x) from a
        # byte index. Nested applications and nested indices both balance.
        depth = 0
        for i in range(self.i, len(self.tokens)):
            token = self.tokens[i]
            if token.text == "[":
                depth += 1
            elif token.text == "]":
                depth -= 1
                if not depth:
                    after = self.tokens[i+1]
                    return after.text == "(" and (self.wrapped or not after.newline)
        return False

    def primary(self):
        if self.token.text == "{":
            return self.block()
        t = self.take()
        if t.text == "!":
            return Node("!", t, (self.atom(),))
        if t.text == "-":
            return Node("negate", t, (self.atom(),))
        if t.text == "(":
            if self.accept(")"):
                return Node("unit", t)
            outer, self.wrapped = self.wrapped, True
            value = self.expr()
            self.take(")")
            self.wrapped = outer
            return value
        if t.kind in ("number", "real", "string") or t.text in ("true", "false"):
            return Node(t.kind, t)
        if t.kind != "name" and t.text != "move":
            t.fail("expression", "syntax")
        if self.wrapped or not self.token.newline:
            type_args = ()
            if self.token.text == "[" and self.applied_call():
                if t.text in STANDARD or t.text in PARALLEL_OPS or t.text == "move":
                    t.fail("expected a generic function or constructor")
                type_args = self.type_arguments(False)
            elif self.accept("["):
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
                        if self.accept("mut"):
                            root = self.name()
                            fields = []
                            while self.accept("."):
                                fields.append(self.name())
                            args.append(Node("borrow", root, tuple(fields)))
                        else:
                            args.append(self.expr())
                        if not self.accept(","):
                            break
                    self.take(")")
                self.wrapped = outer
                return Node("call", t, tuple(args), type_args)
        return Node("local", t)


# Runtime declarations. Each signature lists the result followed by the parameters.
SIZE, BYTE, WORD, REAL, DATA, BOOL, VOID = "usize", "u8", "u64", "f64", "Bytes", "Bool", "Unit"
VEC, VIEW, IN_VEC, MUT_VEC = "ByteVec", "ByteView", "in ByteVec", "mut ByteVec"
P, MP, C, MC = "in Parser", "mut Parser", "in Compiler", "mut Compiler"
HANDLES = ("Buffer", "Words", "WordHeap", "WordMap", "Pattern", "PathTree", "Strings", "FileMapping", "Input")
SCRATCH_SAFE = {VOID, SIZE, REAL, BOOL, BYTE, WORD, VEC}
SUM_FILES = {
    "walk_files": (DATA, SIZE, SIZE, SIZE, DATA),
    "probe_files": (DATA, SIZE, SIZE),
    "scan_tree_if": (DATA, SIZE, SIZE),
    "sum_files": (DATA, SIZE, SIZE),
    "sum_files_limited": (DATA, SIZE, SIZE, SIZE),
    "sum_files_joined": (DATA, SIZE, SIZE, DATA),
}
PARALLEL_OPS = {**SUM_FILES, "sum_chunks": (DATA, BYTE, SIZE)}
C_TYPES = {SIZE: "size_t", BYTE: "uint8_t", WORD: "uint64_t", REAL: "double", DATA: "Bytes", BOOL: "bool", VOID: "void",
           VEC: VEC, VIEW: VIEW, IN_VEC: VEC, MUT_VEC: "ByteVec *",
           "Mark": "Mark", P: "const Parser *", MP: "Parser *",
           C: "const Compiler *", MC: "Compiler *", **{t: t for t in HANDLES}}
VECTOR_OPS = {
    "byte_vec": (VEC,), "vec_view": (VIEW, VEC), "vec_len": (SIZE, VEC),
    "vec_push": (VOID, MUT_VEC, BYTE), "vec_extend": (VOID, MUT_VEC, DATA),
    "vec_clear": (VOID, MUT_VEC), "vec_bytes": (DATA, VEC),
    "view_bytes": (DATA, VIEW), "print_view": (VOID, VIEW),
}
REAL_OPS = {
    "real": (REAL, SIZE), "real_uint": (SIZE, REAL), "real_fits": (BOOL, REAL),
    "real_trunc": (REAL, REAL), "real_finite": (BOOL, REAL),
    "real_pow": (REAL, REAL, REAL), "real_rem": (REAL, REAL, REAL),
    "real_lo": (SIZE, REAL), "real_hi": (SIZE, REAL), "real_bits": (REAL, SIZE, SIZE),
    "real_end": (SIZE, DATA), "parse_real": (REAL, DATA),
    "real_text": (DATA, REAL), "real_format": (DATA, REAL, DATA, SIZE),
}
STANDARD = {
    **VECTOR_OPS,
    **REAL_OPS,
    "read_into": (SIZE, "Buffer", DATA),
    "buf_truncate": (VOID, "Buffer", SIZE),
    "contains": (BOOL, DATA, BYTE), "starts_with": (BOOL, DATA, SIZE, DATA),
    "widen": (SIZE, BYTE), "print_num": (VOID, SIZE), "print_line": (VOID, DATA),
    "print_bytes": (VOID, DATA), "utf8_error": (SIZE, DATA), "report_error": (VOID, DATA, SIZE),
    "mul": (SIZE, SIZE, SIZE), "div": (SIZE, SIZE, SIZE), "rem": (SIZE, SIZE, SIZE),
    "argc": (SIZE,), "arg": (DATA, SIZE), "working_dir": (DATA,),
    "monotonic_ms": (SIZE,), "unix_seconds": (SIZE,),
    "stdin_is_pipe": (BOOL,), "stdin_chunk": (DATA, SIZE),
    "stdout_is_tty": (BOOL,), "flush_stdout": (VOID,), "stdout_bytes": (SIZE,), "env_value": (DATA, DATA),
    "read_file": (DATA, DATA), "read_prefix": (DATA, DATA, SIZE), "real_path": (DATA, DATA),
    "map_file": (DATA, DATA), "unpack": (DATA, DATA), "usize_max": (SIZE,),
    "stat_path": (SIZE, DATA, "Words"), "try_mapping": ("FileMapping", DATA),
    "mapping_error": (SIZE, "FileMapping"), "mapping_bytes": (DATA, "FileMapping"),
    "error_text": (DATA, SIZE), "err_line": (VOID, DATA), "err_bytes": (VOID, DATA),
    "write_num": (VOID, SIZE), "write_byte": (VOID, BYTE), "narrow": (BYTE, SIZE),
    "number_text": (DATA, SIZE), "parse_num": (SIZE, DATA),
    "count_byte": (SIZE, DATA, BYTE),
    "find_byte": (SIZE, DATA, SIZE, BYTE), "rfind_byte": (SIZE, DATA, SIZE, BYTE),
    **dict.fromkeys(("find_control", "skip_range"), (SIZE, DATA, SIZE, BYTE, BYTE)),
    "find_non_ascii": (SIZE, DATA, SIZE), "trailing_zeros": (SIZE, WORD),
    "mark_byte": (WORD, DATA, SIZE, BYTE), "mark_any": (WORD, DATA, SIZE, DATA),
    **dict.fromkeys(("find_bytes", "find_ascii_fold", "find_any", "skip_any"), (SIZE, DATA, SIZE, DATA)),
    "assert": (VOID, BOOL, DATA), "is_ascii": (BOOL, DATA), "pcre_available": (BOOL,),
    "ascii_eq": (BOOL, DATA, DATA), "compare_bytes": (SIZE, DATA, DATA),
    "join_bytes": (DATA, DATA, DATA), "glob_test": (BOOL, DATA, DATA, BOOL),
    **dict.fromkeys(("regex_compile", "pcre_compile", "pcre_bytes_compile"), ("Pattern", DATA, BOOL)),
    **dict.fromkeys(("regex_error", "pcre_error", "pcre_bytes_error"), (DATA, DATA, BOOL)),
    "regex_test": (BOOL, "Pattern", DATA),
    "regex_found": (BOOL, "Pattern", DATA, SIZE), "regex_start": (SIZE, "Pattern", DATA, SIZE),
    "regex_end": (SIZE, "Pattern", DATA, SIZE),
    **dict.fromkeys(("regex_capture_start", "regex_capture_end"), (SIZE, "Pattern", DATA, SIZE, SIZE)),
    "buffer": ("Buffer",), "buf_push": (VOID, "Buffer", BYTE), "buf_append": (VOID, "Buffer", DATA),
    "buf_clear": (VOID, "Buffer"), "buf_size": (SIZE, "Buffer"),
    "buf_bytes": (DATA, "Buffer"), "buf_take_bytes": (DATA, "Buffer"), "buf_write": (VOID, "Buffer"),
    "words": ("Words", SIZE), "word_len": (SIZE, "Words"), "word_get": (SIZE, "Words", SIZE),
    "word_set": (VOID, "Words", SIZE, SIZE), "word_push": (VOID, "Words", SIZE),
    "word_pop": (SIZE, "Words"), "word_truncate": (VOID, "Words", SIZE),
    "word_heap": ("WordHeap", SIZE), "heap_len": (SIZE, "WordHeap"), "heap_get": (SIZE, "WordHeap", SIZE),
    "heap_set": (VOID, "WordHeap", SIZE, SIZE), "heap_share": (BOOL, "WordHeap", "WordMap", SIZE),
    "heap_part": (SIZE, "WordHeap", SIZE), "heap_swap": (BOOL, "WordHeap", SIZE, SIZE, SIZE),
    **dict.fromkeys(("heap_add", "heap_wait"), (SIZE, "WordHeap", SIZE, SIZE)),
    "state_open": (SIZE, "WordHeap", "WordMap"), "state_save": (BOOL, "WordHeap", "WordMap", DATA, BOOL, DATA, SIZE),
    "state_wanted": (BOOL,), "state_changes": (DATA,), "state_restart": (VOID,), "state_hash": (DATA, DATA),
    "strings": ("Strings",), "text_set": (VOID, "Strings", SIZE, DATA),
    "open_input": ("Input", DATA), "input_reopen": (VOID, "Input", DATA),
    "input_error": (SIZE, "Input"), "input_chunk": (DATA, "Input", SIZE), "input_close": (VOID, "Input"),
    "text_get": (DATA, "Strings", SIZE), "text_append": (VOID, "Buffer", "Strings", SIZE),
    "text_length": (SIZE, "Strings", SIZE),
    "word_map": ("WordMap",), "map_len": (SIZE, "WordMap"), "map_get": (SIZE, "WordMap", DATA), "map_number": (SIZE, "WordMap", DATA),
    "map_has": (BOOL, "WordMap", DATA), "map_put": (VOID, "WordMap", DATA, SIZE),
    "map_add": (VOID, "WordMap", DATA, SIZE), "map_key": (DATA, "WordMap", SIZE),
    "scan_tree": ("PathTree", DATA, SIZE, SIZE),
    "scan_tree_limited": ("PathTree", DATA, SIZE, SIZE, SIZE), "tree_len": (SIZE, "PathTree"),
    "scan_tree_rules": ("PathTree", DATA, SIZE, SIZE, SIZE, SIZE, DATA),
    "tree_empty": (BOOL, "PathTree", SIZE),
    **dict.fromkeys(("tree_path", "tree_name", "tree_bytes"), (DATA, "PathTree", SIZE)),
    **dict.fromkeys(("tree_kind", "tree_parent", "tree_depth", "tree_error", "tree_size",
                     "tree_mtime", "tree_mtime_ns", "tree_blocks", "tree_dev", "tree_inode", "tree_links", "tree_mode"),
                    (SIZE, "PathTree", SIZE)),
}
INTERNAL = {
    "after_brackets": (BOOL, P, DATA),
    "generic_count": (SIZE, C), "generic_at": (SIZE, C, SIZE),
    "template_of": (SIZE, C, SIZE), "enclosing": (SIZE, C, SIZE), "instance": (SIZE, C, SIZE),
    "type_arg": (DATA, C, SIZE, SIZE), "detach_template": (VOID, MC, SIZE),
    "instantiate": (VOID, MC, SIZE), "begin_types": (VOID, MC, SIZE, SIZE),
    "assign_type": (VOID, MC, SIZE, SIZE, DATA), "rename_node": (VOID, MC, SIZE, DATA),
    "copy_pattern": (VOID, MC, SIZE, SIZE), "copied_pattern": (SIZE, C),
    "local_name": (DATA, C, SIZE), "via": (VOID, MC, DATA),
    "begin_reuse": (VOID, MC), "cached": (DATA, C, SIZE),
    "write_real": (VOID, MC, SIZE),
    "specialize": (VOID, MC, SIZE),
    "section": (VOID, MC, SIZE), "relative_id": (SIZE, C, SIZE),
    "wasm_mode": (BOOL, C), "index_mode": (BOOL, C),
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
    "problem": (VOID, MC, SIZE, SIZE, SIZE, DATA, DATA, DATA, DATA, DATA, SIZE),
    "compiler_mode": (BOOL, C),
    "module_count": (SIZE, C), "module_of": (SIZE, C, SIZE),
    "module_root": (SIZE, C, SIZE), "use_target": (SIZE, C, SIZE),
    "is_public": (BOOL, C, SIZE), "source_start": (SIZE, C, SIZE),
    "source_end": (SIZE, C, SIZE), "original": (DATA, C, SIZE),
    "lookup": (SIZE, C, SIZE, DATA, BOOL),
    "add_binding": (VOID, MC, SIZE, DATA, BOOL, SIZE),
    "qualify": (VOID, MC, SIZE, SIZE),
    "record_limit": (SIZE, C), "number_of": (SIZE, C, SIZE), "note_number": (VOID, MC, SIZE, SIZE),
}
ARITHMETIC = {"+": "add", "-": "sub", "*": "sl_mul", "/": "sl_div", "%": "sl_rem"}


class Module:
    """One file's bindings. An exported type brings its constructors with it."""

    def __init__(self, path, data, index, labels):
        self.path = path
        self.data = data
        self.labels = labels
        self.entry = index == 0
        self.prefix = f"m{index}_"
        self.names = {n: n for n in (*STANDARD, *C_TYPES, "Parser", "Compiler", *PARALLEL_OPS)}
        self.exports = {}
        self.private = set()
        self.references = []

    def bind(self, token, name, symbol):
        if name in self.names:
            token.fail(f"duplicate declaration or import {name}")
        self.names[name] = symbol

    def declare(self, token, public, owner):
        name = token.text
        if name == "main" and (not self.entry or owner):
            token.fail("main must be a function in the entry file")
        if not owner or owner.text != name:
            self.bind(token, name, name if name == "main" else self.prefix + name)
        if public:
            self.exports.setdefault((owner or token).text, {})[name] = self.names[name]
        else:
            self.private.add(name)

    def include(self, target, items):
        for item in items:
            if item.text not in target.exports:
                item.fail(f"unknown or private import {item.text}")
            for name, symbol in target.exports[item.text].items():
                self.bind(item, name, symbol)

    def check_types(self):
        for token, public in self.references:
            if token.text not in self.names:
                token.fail(f"unknown type {token.text}")
            if public and token.text in self.private:
                token.fail("public signature exposes a private type")


def is_result(typ):
    return bool(typ and typ.startswith("Result["))


def owned(typ):
    # Applications use canonical, module-resolved names. These are the
    # only two types that can transfer ownership across a function return.
    return typ == VEC or typ.startswith("Result[ByteVec,")


class Specializations:
    """Intern concrete types and queue function bodies as calls discover them."""

    def __init__(self, constructors, functions, declarations, callbacks, compiler, entry=None):
        self.compiler = compiler
        self.declarations = declarations
        self.callback_templates = callbacks
        self.labels = entry.labels if entry else {}
        self.templates = {}
        self.instances = {}
        self.applications = {}
        self.pending = {}
        self.order = []
        self.records = {}
        self.sums = {}
        self.shareable = {SIZE, BYTE, DATA, BOOL, "Pattern"}
        self.weights = {SIZE: 1, BYTE: 1, BOOL: 1, DATA: 2, VEC: 3, **dict.fromkeys(HANDLES, 1)}
        self.weights["FileMapping"] = 4
        self.types = C_TYPES.copy()
        self.inputs = {SIZE, BYTE, DATA, BOOL, *HANDLES}
        self.results = self.inputs | {VOID}
        if compiler:
            self.types["Token"] = "Token"
            self.results.update(("Token", "Mark"))
            self.inputs.update(("Token", "Mark", P, MP, C, MC))
        else:
            self.weights[REAL] = 4
            self.shareable.add(REAL)
            self.results.update((VEC, REAL))
            self.inputs.update((IN_VEC, MUT_VEC, REAL))
            self.inputs.update("mut " + typ for typ in self.shareable if typ not in HANDLES)
        self.count = 0
        self.active = 0
        self.constructors = {}
        self.functions = []
        self.callbacks = {}
        self.values = (self.weights.keys() - {VEC}) | declarations.keys()
        self.known = self.values | callbacks.keys() | {VOID, VEC, VIEW, "Parser", "Compiler", "Mark"}
        if compiler:
            self.known.add("Token")

        # Reserve even unused templates. A later nongeneric declaration must
        # not silently override a template, or vice versa.
        names = set(STANDARD) | set(callbacks)
        if compiler:
            names.update(INTERNAL)
        generic_types = {name: decl for name, decl in declarations.items() if decl.parameters}
        for head in generic_types:
            if head in names or head == "main":
                declarations[head].name.fail("duplicate or reserved generic name")
        for token, (owner, *_) in constructors.items():
            clash = token.symbol != owner and (token.symbol in generic_types
                                               or owner in generic_types and token.symbol in self.known)
            if token.symbol in names or clash or owner in generic_types and token.text == "main":
                token.fail("duplicate function, constructor or primitive")
            names.add(token.symbol)
        for fn in functions:
            if (fn.name.symbol in names or fn.name.symbol in generic_types
                    or fn.parameters and fn.name.symbol in self.known):
                fn.name.fail("duplicate function, type or primitive")
            names.add(fn.name.symbol)
        self.callables = names
        for decl in declarations.values():
            bound = {param.text for param in decl.parameters}
            for ref in decl.members.values():
                if ref:
                    self.check_type(ref, bound, value=True)
        self.check_template_layouts(generic_types)
        # Check every pattern before a forward reference can instantiate it.
        for decl in declarations.values():
            if not decl.parameters:
                self.pending[decl.name.symbol] = self.aggregate(decl, {})
        for name, (owner, *params) in constructors.items():
            if compiler and owner == "Token":
                self.constructors[name] = (owner, SIZE)
                continue
            decl = declarations[owner]
            if decl.parameters:
                result = TypeRef(decl.name, tuple(TypeRef(t) for t in decl.parameters))
                inputs = [(t.name, t) for t in params]
                self.templates[name.symbol] = Template(name, decl.parameters, inputs, result)
            else:
                self.constructors[name] = (owner, *(self.resolve(p, {}) for p in params))
        for name, callback in callbacks.items():
            bound = {param.text for param in callback.parameters}
            for ref in callback.params:
                self.check_type(ref, bound, value=True)
            self.check_type(callback.result, bound, value=True, unit=True)
            if not bound:
                self.callback(name, callback, {})
        for fn in functions:
            bound = {param.text for param in fn.parameters}
            self.check_function_type(fn.result, bound, result=True)
            seen = set()
            for name, param in fn.params:
                if name.text in seen:
                    name.fail("duplicate function parameter")
                if seen and name.text == "self":
                    name.fail("self must be the first parameter")
                seen.add(name.text)
                self.check_function_type(param, bound)
                if bound and param.mode:
                    if param.mode != "mut" or compiler or param.head in HANDLES:
                        name.fail("unsupported parameter type or mode")
                    if fn.result.head != VOID:
                        name.fail("a function with writable parameters must return Unit")
                    if fn.effects is not None and "state" not in fn.effects:
                        name.fail("missing effect state")
            if fn.parameters:
                if fn.name.text == "main" or compiler and fn.name.text in ("next_token", "parse", "compile"):
                    fn.name.fail("an entry point cannot have type parameters")
                self.templates[fn.name.symbol] = fn
            else:
                self.functions.append(self.function(fn, fn.name, {}, 0))
        self.layouts()

    def check_template_layouts(self, generic_types):
        # A by-value cycle is invalid even in an unused template. Follow
        # arguments only when the receiving parameter contributes storage.
        # A phantom Tag[Node[T]] need not contain a Node[T] at all.
        graph = TopologicalSorter()
        stored, waiting = set(), {}
        work = [(owner, ref) for owner in generic_types
                for ref in self.declarations[owner].members.values() if ref]
        while work:
            owner, ref = work.pop()
            if not ref.args:
                key = owner, ref.name.text
                stored.add(key)
                work.extend(waiting.pop(key, ()))
            elif ref.head == "Result":
                work.extend((owner, arg) for arg in ref.args)
            else:
                graph.add(owner, ref.head)
                for param, arg in zip(self.declarations[ref.head].parameters, ref.args):
                    key = ref.head, param.text
                    if key in stored:
                        work.append((owner, arg))
                    else:
                        waiting.setdefault(key, []).append((owner, arg))
        try:
            graph.prepare()
        except CycleError as error:
            decl = self.declarations[error.args[1][0]]
            decl.name.fail(f"recursive {decl.kind} layout")

    def check_function_type(self, ref, parameters, *, result=False):
        # Token and Mark have a fixed compiler ABI. They can appear in a
        # function signature but cannot substitute for a type parameter.
        private = self.compiler and ref.head in ("Token", "Mark")
        callback = (ref.name.text not in parameters and ref.head in self.callback_templates
                    and not (ref.head == "Result" and ref.args))
        if callback and (result or ref.mode):
            ref.name.fail("callbacks require a plain function parameter")
        self.check_type(ref, parameters, value=bool(parameters) and not (private or callback), unit=result)

    def check_type(self, ref, parameters, *, value=False, unit=False):
        if ref.name.text in parameters:
            return
        head = ref.head
        if head == "Result" and ref.args:
            ok, err = ref.args
            self.check_type(ok, parameters, value=value, unit=True)
            if err.head == VOID:
                err.name.fail("Unit cannot be a Result error")
            self.check_type(err, parameters, value=True)
            return
        if head not in self.known:
            ref.name.fail(f"unknown type {ref.name.text}")
        decl = self.declarations.get(head) or self.callback_templates.get(head)
        arity = len(decl.parameters) if decl else 0
        if len(ref.args) != arity:
            ref.name.fail(f"{ref.name.text} expects {arity} type arguments")
        if value and head not in self.values and not (unit and head == VOID):
            ref.name.fail("expected a copyable value type")
        for arg in ref.args:
            self.check_type(arg, parameters, value=True)

    def reserve(self, token, depth):
        if depth > 64 or self.count >= 4096:
            token.fail("generic specialization limit exceeded")
        self.count += 1

    def member(self, ref, bindings):
        return replace(ref.name, kind="resolved", text=self.resolve(ref, bindings))

    def aggregate(self, decl, bindings):
        fields = {name: self.member(ref, bindings) if ref else None
                  for name, ref in decl.members.items()}
        return Aggregate(decl.name, decl.kind, fields)

    def callback(self, symbol, decl, bindings):
        params = tuple(self.member(p, bindings) for p in decl.params)
        self.callbacks[symbol] = Callback(params, self.member(decl.result, bindings), decl.effects)
        self.types[symbol] = f"cb_0g{len(self.callbacks)}" if decl.parameters else f"cb_{symbol}"
        self.inputs.add(symbol)

    def resolve(self, ref, bindings):
        if ref.args:
            args = tuple(self.resolve(arg, bindings) for arg in ref.args)
            typ = self.apply(ref.name, ref.head, args)
        else:
            typ = bindings.get(ref.name.text, ref.head)
        return f"{ref.mode} {typ}" if ref.mode else typ

    def apply(self, token, head, args):
        # Intern children by number so a repeated parameter in Pair[T,T]
        # cannot double the length of a generated identifier at each level.
        keys = [f"#{self.applications[a][2]}" if a in self.applications else a for a in args]
        symbol = f"{head}[{','.join(keys)}]"
        if symbol in self.applications:
            return symbol
        self.applications[symbol] = head, args, len(self.applications)
        detail = ",".join(self.labels.get(a, a) for a in args)
        if len(detail) > 1024:
            detail = detail[:1024] + "..."
        self.labels[symbol] = f"{self.labels.get(head, head)}[{detail}]"
        if head == "Result":
            ok, err = (replace(token, kind="resolved", text=arg) for arg in args)
            cases = {"Ok": None if ok.symbol == VOID else ok, "Err": err}
            self.pending[symbol] = Aggregate(token, "result", cases)
        else:
            decl = self.declarations.get(head) or self.callback_templates[head]
            self.reserve(token, self.active + 1)
            self.active += 1
            bindings = {p.text: arg for p, arg in zip(decl.parameters, args)}
            if isinstance(decl, Callback):
                self.callback(symbol, decl, bindings)
            else:
                self.pending[symbol] = self.aggregate(decl, bindings)
            self.active -= 1
        return symbol

    def function(self, template, name, bindings, depth):
        params = [(p, self.resolve(t, bindings)) for p, t in template.params]
        result = self.resolve(template.result, bindings)
        return Function(name, params, result, template.body, template.effects, bindings, depth)

    def layouts(self):
        # Completed layouts stay valid as more specializations are discovered.
        # A new cycle must lie entirely in the pending dependency graph.
        if not self.pending:
            return
        graph = TopologicalSorter()
        for typ, decl in self.pending.items():
            graph.add(typ)
            for name, member in decl.members.items():
                if member is None:
                    continue
                if owned(member.symbol) and not (decl.kind == "result" and name == "Ok" and member.symbol == VEC):
                    member.fail("cannot store an owner in a field or payload")
                if member.symbol in self.pending:
                    graph.add(typ, member.symbol)
                elif member.symbol not in self.weights:
                    member.fail("unsupported field or payload type")
        try:
            order = list(graph.static_order())
        except CycleError as error:
            decl = self.pending[error.args[1][0]]
            decl.name.fail(f"recursive {decl.kind} layout")
        for typ in order:
            decl = self.pending[typ]
            fields = {k: v.symbol if v else None for k, v in decl.members.items()}
            members = [value for value in fields.values() if value is not None]
            sizes = [self.weights[m] for m in members]
            if decl.kind == "record":
                self.records[typ] = fields
                words = sum(sizes)
            else:
                self.sums[typ] = fields
                words = 1 + max(sizes, default=1)
            if words > sys.maxsize // struct.calcsize("N"):
                decl.name.fail(f"{decl.kind} layout too large")
            self.weights[typ] = words
            self.results.add(typ)
            if not owned(typ):
                self.inputs.add(typ)
            if self.shareable.issuperset(members):
                self.shareable.add(typ)
                if not self.compiler:
                    self.inputs.add("mut " + typ)
            if typ in self.applications:
                prefix = "result" if is_result(typ) else "generic"
                self.types[typ] = f"{prefix}_{len(self.order)}"
            else:
                prefix = "rec" if decl.kind == "record" else "sum"
                self.types[typ] = f"{prefix}_{typ}"
            self.order.append(typ)
        self.pending.clear()

    def signature(self, fn):
        if fn.result not in self.results:
            fn.name.fail("unsupported result type")
        for name, typ in fn.params:
            if typ not in self.inputs:
                name.fail("unsupported parameter type or mode")
            if writable(typ):
                if fn.result != VOID:
                    name.fail("a function with writable parameters must return Unit")
                self.types[typ] = self.types[typ[4:]] + " *"
            if typ in self.callbacks and (name.symbol in self.callables or name.text in (*PARALLEL_OPS, "Ok", "Err")):
                name.fail("callback parameter shadows a function or constructor")
        contexts = [typ for _, typ in fn.params if typ in (P, MP, C, MC)]
        if (MP in contexts or MC in contexts) and (len(contexts) != 1 or fn.result != VOID):
            fn.name.fail("expected one exclusive context and Unit result")
        if (fn.params and fn.params[0][0].text == "self"
                and not writable(fn.params[0][1]) and fn.params[0][1] not in self.callbacks):
            self.receivers.add(fn.name.symbol)
        self.table[fn.name.symbol] = (fn.result, *(typ for _, typ in fn.params))

    def signatures(self, entry):
        self.table = STANDARD | INTERNAL if self.compiler else STANDARD.copy()
        self.receivers = {"contains", "starts_with"}
        if self.compiler:
            self.receivers.update(INTERNAL)
        for name, signature in self.constructors.items():
            self.table[name.symbol] = signature
        for fn in self.functions:
            self.signature(fn)
        if self.compiler:
            for name, sig in (("next_token", ("Token", DATA, SIZE)), ("parse", (VOID, MP)),
                              ("compile", (VOID, MC))):
                if self.table.get(name) != sig:
                    raise Error("compile", 0, 0, "invalid compiler entry points")
        elif self.table.get("main") not in ((SIZE,), (VOID,), (SIZE, DATA), (VOID, DATA)):
            message = "expected main() or main(in src:[u8]) returning Unit or usize"
            raise Error("compile", 0, 0, message, entry)
        self.graph = CallGraph(self.functions, self.callbacks, self.shareable)

    def specialize(self, template, bindings, depth):
        key = template.name.symbol, tuple(bindings[p.text] for p in template.parameters)
        if key in self.instances:
            return self.instances[key]
        self.reserve(template.name, depth)
        # No source identifier begins with a digit. C adds a sl_ prefix.
        name = f"0g{len(self.instances)}_{template.name.symbol}"
        fn = self.function(template, replace(template.name, kind="resolved", text=name), bindings, depth)
        self.layouts()
        self.signature(fn)
        self.graph.add(fn)
        self.instances[key] = name
        self.functions.append(fn)
        return name


def writable(typ):
    # Ordinary writable parameters copy in and write back on every return.
    # The compiler's private contexts use their existing pointer ABI.
    return typ.startswith("mut ") and typ not in (MP, MC)


def prototype(fn, types):
    typed = ", ".join(f"{types[typ]} {'slot' if writable(typ) else 'v'}_{name.text}"
                      for name, typ in fn.params)
    return f"SL_LOCAL {types[fn.result]} sl_{fn.name.symbol}({typed or 'void'})"


VISITOR_PRIMITIVES = set("""
    assert contains starts_with widen mul div rem utf8_error narrow count_byte find_byte rfind_byte
    find_bytes find_ascii_fold find_any skip_any skip_range find_control ascii_eq is_ascii find_non_ascii compare_bytes parse_num
    mark_byte mark_any trailing_zeros mapping_error mapping_bytes unpack
    real real_uint real_fits real_trunc real_finite real_pow real_rem real_lo real_hi real_bits real_end parse_real
    regex_test regex_start regex_end regex_found regex_capture_start regex_capture_end usize_max
    print_num print_line print_bytes write_num write_byte print_view vec_len vec_view
    byte_vec vec_clear vec_push vec_extend view_bytes vec_bytes
""".split())

EFFECTS = {
    "io": set("""print_num print_line print_bytes write_num write_byte err_bytes err_line
                 report_error stdin_is_pipe stdout_is_tty flush_stdout stdout_bytes stdin_chunk read_file map_file read_into buf_write print_view
                 open_input input_reopen input_chunk input_close""".split()),
    "fs": {"read_file", "map_file", "read_into", "read_prefix", "real_path", "working_dir", "stat_path", "try_mapping",
           "open_input", "input_reopen", "scan_tree", "scan_tree_limited", "scan_tree_rules", *SUM_FILES},
    "alloc": set("""read_file map_file read_into stdin_chunk read_prefix real_path working_dir
                    scan_tree scan_tree_limited scan_tree_rules try_mapping word_map open_input input_chunk
                    words word_heap buffer strings text_get text_append text_set number_text real_text real_format
                    join_bytes error_text env_value unpack regex_compile pcre_compile regex_error pcre_error
                    pcre_bytes_compile pcre_bytes_error
                    buf_bytes buf_take_bytes map_add map_put map_number heap_share heap_part buf_push buf_append word_push
                    byte_vec vec_bytes view_bytes vec_push vec_extend""".split()) | set(PARALLEL_OPS),
    "args": {"argc", "arg"},
    "clock": {"monotonic_ms", "unix_seconds"},
    "state": {n for n in STANDARD if n.startswith(("tree_", "word_", "heap_", "map_", "buf_", "text_"))}
             - {"word_map", "word_heap", "map_file"} | {"read_into", "stat_path", "vec_clear", "vec_push", "vec_extend",
                                            "input_chunk", "input_reopen", "input_error", "input_close"},
    "parallel": {"scan_tree", "scan_tree_limited", "scan_tree_rules", *PARALLEL_OPS},
    "env": {"env_value"},
}


class CallGraph:
    def __init__(self, functions, callbacks, shareable):
        self.functions = {}
        self.edges = {}
        self.callbacks = callbacks
        self.invoked = {}
        self.supplied = []
        self.writers = set()
        self.scratch = set()
        self.visitors = {}
        self.predicates = {}
        self.shareable = shareable
        for fn in functions:
            self.add(fn)

    def add(self, fn):
        name = fn.name.symbol
        self.functions[name] = fn
        self.edges[name] = {}
        self.invoked[name] = set()
        if any(writable(t) for _, t in fn.params):
            self.writers.add(name)

    def check(self):
        # An explicit bound, even !{}, is the interface seen by a caller.
        # Only inferred functions propagate later changes up the call graph.
        bounds = {name: fn.effects for name, fn in self.functions.items() if fn.effects is not None}
        if not bounds and not self.visitors and not self.supplied:
            return
        needs = {name: set() for name in self.functions}
        callers = {name: [] for name in self.functions}
        for name, fn in self.functions.items():
            if name == "main" and fn.params:
                needs[name].update(("io", "alloc"))
            if name in self.writers:
                needs[name].add("state")
            if name in self.scratch:
                needs[name].add("alloc")
            for typ in self.invoked[name]:
                needs[name].update(self.callbacks[typ].effects)
            for callee in self.edges[name]:
                if callee in bounds:
                    needs[name].update(bounds[callee])
                elif callee in callers:
                    callers[callee].append(name)
                else:
                    needs[name].update(label for label, prims in EFFECTS.items() if callee in prims)
        pending = {name for name in needs if needs[name]}
        while pending:
            callee = pending.pop()
            for caller in callers[callee]:
                if not needs[callee] <= needs[caller]:
                    needs[caller].update(needs[callee])
                    pending.add(caller)
        for name, bound in bounds.items():
            missing = needs[name] - bound
            if missing:
                self.functions[name].name.fail(f"missing effect {sorted(missing)[0]}")

        # Invocation incurs the declared row. Passing a function is pure,
        # but even an unused argument must honor that row after inference.
        for token, typ in self.supplied:
            actual = bounds.get(token.symbol, needs[token.symbol])
            excess = actual - self.callbacks[typ].effects
            if excess:
                token.fail(f"callback exceeds effect bound for {sorted(excess)[0]}")

        # Output primitives can participate in file-local buffering. Other
        # services, including input and stderr, cannot run inside a worker.
        for name, primitive in self.predicates.items():
            if bounds.get(name, needs[name]):
                message = ("probe_files requires a pure predicate" if primitive == "probe_files"
                           else "scan_tree_if requires a pure visitor")
                self.functions[name].name.fail(message)
        pending = list(self.visitors)
        seen = set()
        while pending:
            caller = pending.pop()
            if caller in seen:
                continue
            seen.add(caller)
            if self.invoked[caller]:
                self.functions[caller].name.fail("callback invocation in a parallel visitor")
            if caller in self.scratch or not bounds.get(caller, needs[caller]) <= {"io", "alloc", "state"}:
                self.functions[caller].name.fail("unsupported effects in a parallel visitor")
            for name, token in self.edges[caller].items():
                if name in self.edges:
                    pending.append(name)
                elif name in PARALLEL_OPS or name in STANDARD and name not in VISITOR_PRIMITIVES:
                    token.fail("unsupported call in a parallel visitor")

    def bridges(self, table, types):
        for name, bridge in self.visitors.items():
            result, context, first, second = (types[t] for t in table[name])
            yield (f"static {result} {bridge}(const void *ctx, {first} a, {second} b) {{\n"
                   f"return sl_{name}(*(const {context} *)ctx, a, b);\n}}")


@dataclass(frozen=True)
class Value:
    """Execute steps, then evaluate code exactly once on the same path."""

    typ: str
    code: str
    steps: str = ""


@dataclass(frozen=True)
class Local:
    typ: str | None  # A moved owner keeps its name but has no value.
    mutable: bool = False
    owner: str | None = None  # A live ByteView keeps its source borrowed.
    loan: bool = False  # A ByteVec parameter never owns the allocation.


class Emitter:
    """Type-check a function while building its C body. No output escapes on error."""

    def __init__(self, program):
        self.program = program
        self.table = program.table
        self.receivers = program.receivers
        self.sums = program.sums
        self.records = program.records
        self.types = program.types
        self.graph = program.graph
        self.locals = {}
        self.parent = {}
        self.exclusive = []
        self.shared = []
        self.temps = []
        self.loops = []
        self.regions = []
        self.releases = []
        self.hints = {}

    def describe(self, typ):
        return self.program.labels.get(typ, typ)

    @contextmanager
    def scope(self, *, scratch=False):
        # Only a return can move an enclosing owner. Every path reaching
        # the end of this scope therefore preserves the enclosing bindings.
        outer = self.parent
        self.parent, self.locals = self.locals, self.locals.copy()
        base = len(self.releases)
        if scratch:
            self.regions.append(self.parent)
            self.releases.append(None)
        try:
            yield base
        finally:
            if scratch:
                self.regions.pop()
            del self.releases[base:]
            self.locals, self.parent = self.parent, outer

    def cleanup(self, base=0):
        # Owners and allocation regions share one LIFO order. A loop jump
        # releases only entries introduced after that loop's boundary.
        steps = []
        for name in reversed(self.releases[base:]):
            if name is None:
                steps.append("slop_scratch_leave();\n")
            elif self.locals[name].typ == VEC:
                steps.append(f"slop_drop_vec(&v_{name});\n")
        return "".join(steps)

    def check_write(self, token, typ):
        # Active names cannot be shadowed. The innermost region therefore
        # sees every binding that predates any enclosing scratch block.
        if self.regions and token.text in self.regions[-1] and typ not in SCRATCH_SAFE:
            token.fail("write could escape scratch storage")

    def bind(self, token, typ, mutable=False, *, first=False, owner=None, loan=False):
        if token.text == "self" and not first:
            token.fail("self must be the first parameter")
        if token.text in self.locals:
            token.fail("duplicate local or parameter")
        self.locals[token.text] = Local(typ, mutable, owner, loan)
        if typ == VEC and not loan:
            self.releases.append(token.text)

    def lookup(self, token, fields=()):
        if token.text not in self.locals:
            token.fail("unknown local")
        if self.locals[token.text].typ is None:
            token.fail("use after move")
        if self.exclusive:
            path = (token.text, *(field.text for field in fields))
            for loan in self.exclusive:
                common = min(len(path), len(loan))
                if path[:common] == loan[:common]:
                    token.fail("overlapping access to a mutable argument")
        return self.locals[token.text]

    def unborrowed(self, token):
        if token.text in self.shared:
            token.fail("overlapping ByteVec loans")
        if any(local.owner == token.text for local in self.locals.values()):
            token.fail("owner has a live ByteView")

    def vector_call(self, node, *, initializer=False):
        token, args = node.token, node.args
        name = token.symbol
        if self.return_type is None:
            token.fail("vector operations are unavailable in compiler mode")
        self.calls.setdefault(name, token)
        result, *params = VECTOR_OPS[name]
        if len(args) != len(params):
            token.fail("wrong number of arguments")
        if result in (VEC, VIEW) and not initializer:
            token.fail("expected a direct vector or view binding")
        if not params:
            return Value(VEC, "sl_byte_vec()")

        first = args[0]
        mode = params[0]
        if mode == VIEW and first.op == "call" and first.token.symbol == "vec_view":
            value = self.vector_call(first, initializer=True)
            return Value(result, f"sl_{name}({value.code})", value.steps)

        write = mode == MUT_VEC
        if first.op != ("borrow" if write else "local") or first.args:
            first.token.fail("expected mut owner" if write else "expected a named owner or view")
        local = self.lookup(first.token)
        if local.typ != (VEC if write else mode):
            first.token.fail(f"expected {mode}")
        owner = first.token.text
        if not write:
            return Value(result, f"sl_{name}(v_{owner})")
        if not local.mutable:
            first.token.fail("expected a mutable owner")
        self.unborrowed(first.token)

        # The first argument holds a writable loan until this call finishes.
        # Even a read in a later argument would overlap it.
        values = [Value(MUT_VEC, f"&v_{owner}")]
        self.exclusive.append((owner,))
        values.extend(self.expr(arg, typ) for arg, typ in zip(args[1:], params[1:]))
        self.exclusive.pop()
        return self.ordered(result, values, lambda *xs: f"sl_{name}({', '.join(xs)})")

    def vector_source(self, node, *, returning=False):
        if node.op not in ("call", "try"):
            node.token.fail("expected a vector factory or move")
        if node.op == "call" and node.token.text == "move":
            if len(node.args) != 1 or node.args[0].op != "local":
                node.token.fail("move requires an owner name")
            source = node.args[0].token
            if self.return_type is None or self.lookup(source).typ != VEC:
                source.fail("move requires a ByteVec owner")
            if self.locals[source.text].loan:
                source.fail("cannot move a borrowed ByteVec")
            if not returning and source.text in self.parent:
                source.fail("cannot move an owner from an enclosing scope")
            self.unborrowed(source)
            self.locals[source.text] = Local(None)
            return Value(VEC, f"slop_move_vec(&v_{source.text})")
        if node.op == "call" and node.token.symbol == "byte_vec":
            return self.vector_call(node, initializer=True)
        return self.expr(node, VEC, transfer=True)

    def initializer(self, node, mutable):
        if node.op == "call":
            if node.token.symbol == "vec_view":
                if mutable:
                    node.token.fail("a ByteView binding must be immutable")
                return self.vector_call(node, initializer=True), node.args[0].token.text
            sig = self.table.get(node.token.symbol)
            if node.token.text == "move" or (sig and sig[0] == VEC):
                return self.vector_source(node), None
        return self.expr(node, transfer=node.op == "try"), None

    def returned(self, node, result):
        if result == VEC:
            return self.vector_source(node, returning=True)
        if owned(result):
            if node.op != "call":
                node.token.fail("expected a direct Result constructor or factory")
            if node.token.text == "Ok" and not node.type_args:
                if len(node.args) != 1:
                    node.token.fail("expected one owned payload")
                value = self.vector_source(node.args[0], returning=True)
                return self.variant(result, "Ok", value)
        return self.expr(node, result, transfer=owned(result))

    def temp(self, typ):
        name = f"t{len(self.temps)}"
        self.temps.append(f"{self.types[typ]} {name};")
        return name

    def ordered(self, typ, values, render):
        # A later operand may return Err. Finish each earlier operand before
        # starting the next one, regardless of C's argument evaluation order.
        steps, names = [], []
        for i, value in enumerate(values):
            steps.append(value.steps)
            if i + 1 == len(values):
                names.append(value.code)
            else:
                temp = self.temp(value.typ)
                steps.append(f"{temp} = {value.code};\n")
                names.append(temp)
        return Value(typ, render(*names), "".join(steps))

    def expr(self, node, wanted=None, *, statement=False, transfer=False):
        value = self.lower(node, wanted, statement)
        if owned(value.typ) and not transfer:
            node.token.fail("owner needs a direct binding, return, match or ?")
        if wanted and value.typ != wanted:
            node.token.fail(f"type mismatch, expected {self.describe(wanted)}, got {self.describe(value.typ)}")
        return value

    def project(self, base, fields, *, write=False):
        typ, code = base.typ, base.code
        for field in fields:
            if not write and typ in (DATA, VIEW) and field.text == "len":
                typ, code = SIZE, code + ".len"
            else:
                if field.text not in self.records.get(typ, {}):
                    field.fail(f"unknown field {field.text} on {self.describe(typ)}")
                typ = self.records[typ][field.text]
                code += ".f_" + field.text
        return Value(typ, code, base.steps)

    def projection(self, node):
        # Resolve a whole place before testing for overlap. Reading p.right
        # does not read p.left, even though both paths start at p.
        fields = []
        while node.op == "field":
            fields.append(node.token)
            node, = node.args
        fields.reverse()
        if node.op == "local" and node.token.text in self.locals:
            local = self.lookup(node.token, fields)
            base = Value(local.typ, f"v_{node.token.text}")
        else:
            base = self.expr(node)
        return self.project(base, fields)

    def provider(self, token):
        if token.symbol not in self.graph.functions or token.symbol in self.graph.writers:
            token.fail("expected a named Slop function without writable arguments")
        return self.table[token.symbol]

    def callback_argument(self, node, typ):
        token = node.token
        if node.op != "local":
            token.fail("expected a named callback")
        if token.text in self.locals:
            actual = self.lookup(token).typ
            if actual != typ:
                token.fail(f"expected callback {self.describe(typ)}, got {self.describe(actual)}")
            return Value(typ, f"v_{token.text}")
        if self.provider(token) != self.graph.callbacks[typ].signature:
            token.fail(f"expected callback signature {self.describe(typ)}")
        self.graph.supplied.append((token, typ))
        return Value(typ, f"sl_{token.symbol}")

    def arguments(self, args, params):
        values = []
        outer, shared = len(self.exclusive), len(self.shared)
        for arg, mode in zip(args, params):
            if mode == IN_VEC:
                if arg.op != "local" or self.lookup(arg.token).typ != VEC:
                    arg.token.fail("expected a named ByteVec for an in parameter")
                self.shared.append(arg.token.text)
                values.append(Value(IN_VEC, f"v_{arg.token.text}"))
                continue
            if mode in self.graph.callbacks:
                values.append(self.callback_argument(arg, mode))
                continue
            if not writable(mode):
                values.append(self.expr(arg, mode))
                continue
            token, fields = arg.token, arg.args
            if arg.op != "borrow":
                token.fail("expected an explicit mut argument")
            local = self.lookup(token, fields)
            if not local.mutable:
                token.fail("expected a writable place")
            if mode == MUT_VEC:
                if fields or local.typ != VEC:
                    token.fail("expected a named mutable ByteVec")
                self.unborrowed(token)
            place = self.project(Value(local.typ, f"v_{token.text}"), fields, write=True)
            if place.typ != mode[4:]:
                token.fail(f"type mismatch, expected {self.describe(mode[4:])}, got {self.describe(place.typ)}")
            self.check_write(token, place.typ)
            self.exclusive.append((token.text, *(field.text for field in fields)))
            values.append(Value(mode, "&" + place.code))
        # Nested calls release their own arguments. The caller's loans
        # remain live until all remaining arguments have been evaluated.
        del self.exclusive[outer:]
        del self.shared[shared:]
        return values

    def priority(self, node):
        # Context flows from typed expressions to literals and from either
        # of those to constructors that cannot infer their own type.
        op, token, args = node.op, node.token, node.args
        if op == "number":
            return 1
        if op == "if":
            return min(self.priority(args[1]), self.priority(args[2]))
        if op == "call" and token.text in ("Ok", "Err") and token.symbol not in self.table:
            return 2
        template = self.program.templates.get(token.symbol)
        if template and not node.type_args:
            if op == "local" and token.text not in self.locals:
                return 2
            if op == "call":
                if not template.body:
                    if not args or (len(template.parameters) > 1
                                    and self.program.declarations[template.result.head].kind == "sum"):
                        return 2
                    return max(self.priority(arg) for arg in args)

                def mentions(ref):
                    if not ref.args:
                        return {ref.name.text}
                    return set().union(*(mentions(t) for t in ref.args))

                params = {p.text for p in template.parameters}
                if (len(template.params) == len(args) + 1 and template.params[0][0].text == "self"
                        and "self" in self.locals):
                    args = (None, *args)
                complete, partial = [], []
                for (_, ref), arg in zip(template.params, args):
                    evidence = params & mentions(ref)
                    if evidence:
                        rank = self.priority(arg) if arg else 0
                        (complete if evidence == params else partial).append(rank)
                return min(complete) if complete else max(partial, default=2)
        return 0

    def hint(self, node, guide=()):
        # Find evidence for a missing type parameter without lowering any
        # arguments. The normal checker will still visit them once, in order,
        # with concrete types, active loans and the right literal ranges.
        op, token, args = node.op, node.token, node.args
        if op in ("local", "borrow") and token.text in self.locals:
            typ = self.locals[token.text].typ
            for field in args:
                typ = self.records.get(typ, {}).get(field.text)
            return typ
        if op in ("local", "call"):
            if token.text in self.locals and self.locals[token.text].typ in self.graph.callbacks:
                return self.graph.callbacks[self.locals[token.text].typ].result.symbol
            if token.symbol in self.program.templates:
                key = id(node), guide
                if key not in self.hints:
                    template = self.program.templates[token.symbol]
                    bindings, _ = self.infer(node, template, None, guide)
                    typ = None
                    if bindings is not None:
                        typ = self.program.resolve(template.result, bindings)
                        self.program.layouts()
                    self.hints[key] = typ
                return self.hints[key]
            if token.symbol in PARALLEL_OPS:
                return "PathTree" if token.text == "scan_tree_if" else SIZE
            return self.table.get(token.symbol, (None,))[0]
        if op == "field":
            base = self.hint(args[0])
            if base in (DATA, VIEW) and token.text == "len":
                return SIZE
            return self.records.get(base, {}).get(token.text)
        if op == "try":
            return self.sums.get(self.hint(args[0]), {}).get("Ok")
        if op == "if":
            left, right = args[1:]
            if self.priority(left) > self.priority(right):
                left, right = right, left
            return self.hint(left) or self.hint(right)
        if op in ARITHMETIC:
            return self.hint(args[0]) or self.hint(args[1])
        if op in COMPARISONS or op in ("!", "&&", "||", "keyword"):
            return BOOL
        return {"string": DATA, "slice": DATA, "index": BYTE, "number": SIZE,
                "real": REAL, "negate": REAL, "unit": VOID}.get(op)

    def infer(self, node, template, wanted, guide=()):
        token, args = node.token, node.args
        parameters = [p.text for p in template.parameters]
        if (template.body and len(template.params) == len(args)+1 and "self" in self.locals
                and template.params[0][0].text == "self"):
            receiver = template.params[0][1]
            if receiver.mode == "mut":
                token.fail("write mut self explicitly")
            if receiver.name.text not in parameters and receiver.head in self.program.callback_templates:
                token.fail("pass a callback explicitly")
            args = (Node("local", replace(token, text="self")), *args)
        if len(template.params) != len(args):
            token.fail("wrong number of arguments")
        bindings = {name: typ for name, typ in zip(parameters, guide) if typ}

        def unbound(ref):
            if ref.args:
                return any(unbound(arg) for arg in ref.args)
            return ref.name.text in parameters and ref.name.text not in bindings

        def collect(ref, actual, substitution=None):
            if not actual:
                return
            if not ref.args:
                name = ref.name.text
                if substitution is not None:
                    if name in substitution:
                        collect(substitution[name], actual)
                elif name in parameters:
                    bindings.setdefault(name, actual)
            elif ref.args and actual in self.program.applications:
                head, children, _ = self.program.applications[actual]
                if head == ref.head:
                    for arg, child in zip(ref.args, children):
                        collect(arg, child, substitution)

        if node.type_args:
            if len(node.type_args) != len(parameters):
                token.fail(f"expected {len(parameters)} type arguments")
            for name, ref in zip(parameters, node.type_args):
                self.program.check_type(ref, self.bindings, value=True)
                bindings[name] = self.program.resolve(ref, self.bindings)
            self.program.layouts()
        else:
            collect(template.result, wanted)
            for (_, ref), arg in sorted(zip(template.params, args), key=lambda pair: self.priority(pair[1])):
                if len(bindings) == len(parameters):
                    break
                if unbound(ref):
                    callback = self.program.callback_templates.get(ref.head)
                    if (ref.args and callback and callback.parameters and arg.op == "local"
                            and arg.token.text not in self.locals):
                        # The declaration may reorder or nest the function's
                        # type parameters. Match its whole signature against
                        # the provider, then check the concrete callback below.
                        actual = self.provider(arg.token)
                        if len(actual) != len(callback.params)+1:
                            arg.token.fail("wrong number of callback arguments")
                        subst = {p.text: a for p, a in zip(callback.parameters, ref.args)}
                        for pattern, typ in zip((callback.result, *callback.params), actual):
                            collect(pattern, typ, subst)
                        continue
                    # left(Pair(None, 7)) can know its first field from
                    # the result context before the second has a type.
                    nested = self.program.templates.get(arg.token.symbol)
                    partial = ()
                    if (ref.args and arg.op == "call" and not arg.type_args and nested
                            and not nested.body and nested.result.head == ref.head):
                        partial = tuple(None if unbound(part) else self.program.resolve(part, bindings)
                                        for part in ref.args)
                        self.program.layouts()
                    collect(ref, self.hint(arg, partial))
        if len(bindings) != len(parameters):
            return None, args
        for actual in bindings.values():
            if actual not in self.program.weights or owned(actual):
                token.fail("expected a copyable type argument")
        return bindings, args

    def generic_call(self, node, wanted, statement):
        template = self.program.templates[node.token.symbol]
        bindings, args = self.infer(node, template, wanted)
        if bindings is None:
            node.token.fail("cannot infer all type arguments")
        if template.body is None:
            result = self.program.resolve(template.result, bindings)
            self.program.layouts()
            if result in self.records:
                values = self.arguments(args, self.records[result].values())
                return self.ordered(result, values, lambda *xs: f"({self.types[result]}){{{', '.join(xs)}}}")
            payload = self.sums[result][node.token.symbol]
            value = self.expr(args[0], payload) if payload else None
            return self.variant(result, node.token.symbol, value)
        name = self.program.specialize(template, bindings, self.depth + 1)
        if not statement and name in self.graph.writers:
            node.token.fail("a call with writable parameters must be a statement")
        self.calls.setdefault(name, node.token)
        result, *params = self.table[name]
        values = self.arguments(args, params)
        return self.ordered(result, values, lambda *xs: f"sl_{name}({', '.join(xs)})")

    def pair(self, a, b, wanted=None):
        # A literal or contextual constructor can borrow its type from the
        # other operand. The evaluation order is chosen later, by ordered().
        if not wanted and (self.priority(a) > self.priority(b) or self.priority(a) == 2 and not self.hint(a)):
            right = self.expr(b)
            return self.expr(a, right.typ), right
        left = self.expr(a, wanted)
        return left, self.expr(b, left.typ)

    def branch(self, test, yes, no):
        if not yes.steps and not no.steps:
            return Value(yes.typ, f"({test.code} ? {yes.code} : {no.code})", test.steps)
        # Keep every setup statement (including ?) inside its chosen path.
        result = self.temp(yes.typ)
        steps = (test.steps + f"if ({test.code}) {{\n{yes.steps}{result} = {yes.code};\n}} "
                 f"else {{\n{no.steps}{result} = {no.code};\n}}\n")
        return Value(yes.typ, result, steps)

    def worker(self, arg, primitive, *, predicate=False):
        target = arg.token
        name = target.symbol
        if arg.op != "local" or target.text in self.locals or name not in self.graph.edges:
            target.fail("expected a named visitor function")
        signature = self.table[name]
        if predicate:
            if signature[0] != BOOL or signature[2:] != (DATA, SIZE):
                target.fail("expected predicate(T,Bytes,usize)->Bool")
            self.graph.predicates[name] = primitive
        else:
            last = SIZE if primitive == "sum_chunks" else DATA
            if signature[0] != SIZE or signature[2:] != (DATA, last):
                target.fail(f"expected visitor(T,Bytes,{last})->usize")
        context = signature[1]
        if context not in self.graph.shareable:
            target.fail("visitor context contains a mutable or unsupported resource")
        self.calls.setdefault(name, target)
        bridges = self.graph.visitors
        return context, bridges.setdefault(name, f"visit_{len(bridges)}")

    def parallel_call(self, token, args):
        primitive = token.symbol
        inputs = PARALLEL_OPS[primitive]
        if self.return_type is None:
            token.fail(f"{primitive} is unsupported in compiler mode")
        paired = primitive in ("walk_files", "probe_files")
        arity = len(inputs) + 2 + paired
        if len(args) != arity:
            count = {5: "five", 6: "six", 8: "eight"}[arity]
            token.fail(f"{primitive} expects {count} arguments")
        predicate = primitive == "scan_tree_if"
        context, bridge = self.worker(args[-1], primitive, predicate=predicate)
        if paired:
            other, accept = self.worker(args[-2], primitive, predicate=True)
            if other != context:
                args[-2].token.fail("predicate and visitor need the same context")
            bridge = f"{accept}, {bridge}"
        values = [self.expr(a, typ) for a, typ in zip(args, (*inputs, context))]
        return self.ordered("PathTree" if predicate else SIZE, values, lambda *xs:
            f"slop_{primitive}({', '.join(xs[:-1])}, ({self.types[context]}[]){{{xs[-1]}}}, {bridge})")

    def tag(self, typ, name):
        return tuple(self.sums[typ]).index(name)

    def variant(self, typ, name, payload=None):
        field = f", .data.f_{name} = {payload.code}" if payload else ""
        return Value(typ, f"({self.types[typ]}){{.tag = {self.tag(typ, name)}{field}}}",
                     payload.steps if payload else "")

    def result_case(self, typ, token, args):
        payload = self.sums[typ][token.text]
        if payload is None:
            if len(args) > 1 or args and args[0].op not in ("unit", "call", "try"):
                token.fail("expected Unit success")
            value = self.variant(typ, token.text)
            if not args or args[0].op == "unit":
                return value
            action = self.expr(args[0], VOID)
            return Value(typ, value.code, action.steps + action.code + ";\n")
        if len(args) != 1:
            token.fail("expected one Result payload")
        return self.variant(typ, token.text, self.expr(args[0], payload))

    def propagate(self, token, operand):
        value = self.expr(operand, transfer=operand.op == "call")
        if not is_result(value.typ):
            token.fail("? requires a Result value")
        if not is_result(self.return_type):
            token.fail("? requires a function returning Result")
        cases = self.sums[value.typ]
        if cases["Err"] != self.sums[self.return_type]["Err"]:
            token.fail("incompatible Result error types")
        if self.regions and cases["Err"] not in SCRATCH_SAFE:
            token.fail("propagated error could escape scratch storage")
        tmp = self.temp(value.typ)
        err = self.variant(self.return_type, "Err", Value(cases["Err"], f"{tmp}.data.f_Err"))
        steps = (value.steps + f"{tmp} = {value.code};\n"
                 f"if ({tmp}.tag == {self.tag(value.typ, 'Err')}) {{ {self.cleanup()}return {err.code}; }}\n")
        if cases["Ok"] is None:
            return Value(VOID, "(void)0", steps)
        if cases["Ok"] == VEC:
            return Value(VEC, f"slop_move_vec(&{tmp}.data.f_Ok)", steps)
        return Value(cases["Ok"], f"{tmp}.data.f_Ok", steps)

    def lower(self, node, wanted, statement):
        op, t, args = node.op, node.token, node.args
        name = t.text
        if op == "try":
            return self.propagate(t, args[0])
        if op == "real":
            if self.return_type is None:
                t.fail("f64 is unavailable in compiler mode")
            value = float(name)
            if not math.isfinite(value):
                t.fail("floating literal out of range")
            return Value(REAL, f"((double){value.hex()})")
        if op == "number":
            typ = BYTE if wanted == BYTE else SIZE
            digits = name.lstrip("0") or "0"
            if len(digits) > 10 or int(digits) > (255 if typ == BYTE else 4294967295):
                t.fail("integer literal out of range")
            return Value(typ, f"(({self.types[typ]}){digits})")
        if op == "keyword":
            return Value(BOOL, name)
        if op == "string":
            data = json.loads(name, strict=False).encode()
            escaped = "".join(f"\\{b:03o}" for b in data)
            return Value(DATA, f'(Bytes){{(const uint8_t *)"{escaped}", {len(data)}}}')
        if op in ("local", "borrow"):
            if op == "local" and name not in self.locals and t.symbol in self.program.templates:
                template = self.program.templates[t.symbol]
                if not template.body and not template.params:
                    return self.generic_call(node, wanted, statement)
            if op == "local" and name not in self.locals and t.symbol in self.table:
                result, *params = self.table[t.symbol]
                if not params and not is_result(result) and t.symbol in self.sums.get(result, {}):
                    return self.variant(result, t.symbol)
            typ = self.lookup(t).typ
            if typ in self.graph.callbacks:
                t.fail("a callback may only be invoked or forwarded")
            if typ in (VEC, VIEW):
                t.fail("cannot copy an owner or view")
            if op == "borrow":
                if args or typ not in (MP, MC):
                    t.fail("cannot borrow mutably")
            else:
                typ = {MP: P, MC: C}.get(typ, typ)
            return Value(typ, f"v_{name}")
        if op == "field":
            return self.projection(node)
        if op in ("index", "slice"):
            typ = self.lookup(t).typ
            if typ != DATA and not (typ == VIEW and op == "index"):
                t.fail("expected a byte slice")
            indices = [self.expr(x, SIZE) for x in args]
            if op == "index":
                return Value(BYTE, f"at(v_{name}, {indices[0].code})", indices[0].steps)
            return self.ordered(DATA, indices, lambda lo, hi: f"slice(v_{name}, {lo}, {hi})")
        if op == "call":
            if node.type_args and t.symbol not in self.program.templates:
                t.fail("expected a generic function or constructor")
            if name in ("Ok", "Err") and is_result(wanted) and not node.type_args:
                return self.result_case(wanted, t, args)
            if name in self.locals and self.locals[name].typ in self.graph.callbacks:
                typ = self.lookup(t).typ
                self.invoked.add(typ)
                result, *params = self.graph.callbacks[typ].signature
                if len(args) != len(params):
                    t.fail("wrong number of callback arguments")
                values = self.arguments(args, params)
                return self.ordered(result, values, lambda *xs: f"v_{name}({', '.join(xs)})")
            name = t.symbol
            if name in self.program.templates:
                return self.generic_call(node, wanted, statement)
            if name in VECTOR_OPS:
                return self.vector_call(node)
            if self.return_type is None and name in REAL_OPS and REAL in REAL_OPS[name]:
                t.fail("f64 is unavailable in compiler mode")
            if not statement and name in self.graph.writers:
                t.fail("a call with writable parameters must be a statement")
            self.calls.setdefault(name, t)
            if name in PARALLEL_OPS:
                return self.parallel_call(t, args)
            if name not in self.table:
                if t.text in ("Ok", "Err"):
                    t.fail("ambiguous Result constructor")
                t.fail("unknown function")
            result, *params = self.table[name]
            if len(params) == len(args) + 1 and name in self.receivers and "self" in self.locals:
                # Apply the usual argument and loan checks at the call site.
                mode = "borrow" if params[0] in (MP, MC) else "local"
                receiver = Token("name", "self", t.start, t.end, module=t.module)
                args = (Node(mode, receiver), *args)
            if len(params) != len(args):
                t.fail("wrong number of arguments")
            values = self.arguments(args, params)
            if name in self.records:
                record = self.types[result]
                return self.ordered(result, values, lambda *xs: f"({record}){{{', '.join(xs)}}}")
            if not is_result(result) and name in self.sums.get(result, {}):
                return self.variant(result, name, values[0] if values else None)
            return self.ordered(result, values, lambda *xs: f"sl_{name}({', '.join(xs)})")
        if op == "if":
            test = self.expr(args[0], BOOL)
            return self.branch(test, *self.pair(args[1], args[2], wanted))
        if op == "!":
            operand = self.expr(args[0], BOOL)
            return Value(BOOL, f"(!{operand.code})", operand.steps)
        if op == "negate":
            operand = self.expr(args[0], REAL)
            return Value(REAL, f"(-{operand.code})", operand.steps)
        if op in ("&&", "||"):
            a, b = (self.expr(arg, BOOL) for arg in args)
            if not b.steps:
                return Value(BOOL, f"({a.code} {op} {b.code})", a.steps)
            if op == "&&":
                return self.branch(a, b, Value(BOOL, "false"))
            return self.branch(a, Value(BOOL, "true"), b)
        if op in ARITHMETIC:
            values = self.pair(*args)
            if values[0].typ == REAL:
                if op == "%":
                    t.fail("use real_rem for f64 remainders")
                if op == "/":
                    return self.ordered(REAL, values, lambda a, b: f"slop_real_div({a}, {b})")
                return self.ordered(REAL, values, lambda a, b: f"({a} {op} {b})")
            if values[0].typ != SIZE:
                t.fail("arithmetic requires matching usize or f64 operands")
            return self.ordered(SIZE, values, lambda a, b: f"{ARITHMETIC[op]}({a}, {b})")
        if op in COMPARISONS:
            pair = self.pair(*args)
            typ = pair[0].typ
            if typ not in (SIZE, BYTE, REAL) and not (op in ("==", "!=") and typ in (BOOL, DATA)):
                t.fail("unsupported comparison")
            if typ == DATA:
                prefix = "!" if op == "!=" else ""
                return self.ordered(BOOL, pair, lambda a, b: f"{prefix}equal({a}, {b})")
            # C comparison expressions have type int, including == on bools.
            return self.ordered(BOOL, pair, lambda a, b: f"(bool)({a} {op} {b})")
        t.fail("unsupported expression")

    def loop_body(self, body):
        # A C break inside a match would leave its switch, and a C continue
        # would skip a while's measure. Label only the jumps referenced
        # by this loop's body, right before the measure or after the loop.
        labels = {}
        self.loops.append((body.token.start, labels, len(self.releases)))
        code = self.statement(body)
        self.loops.pop()
        again = f"\n{labels['continue']}: ;" if "continue" in labels else ""
        done = f"\n{labels['break']}: ;" if "break" in labels else ""
        return code, again, done

    def statement(self, node):
        op, t, args = node.op, node.token, node.args
        if op in ("return", "break", "continue"):
            if self.return_type is None:
                t.fail(f"{op} is unsupported in compiler mode")
            if op == "return":
                if self.regions and self.return_type not in SCRATCH_SAFE:
                    t.fail("return value could escape scratch storage")
                value, = args
                # A direct return move consumes the binding even for diagnostics
                # on subsequent dead code. Only a block introduces new locals.
                if value.op == "block":
                    with self.scope():
                        code = self.tail(value, self.return_type)
                else:
                    code = self.tail(value, self.return_type)
                if self.return_type == VOID:
                    return code + "\n" + self.cleanup() + self.writeback + "return;"
                return "{\n" + code + "\n}" if value.op == "block" else code
            if not self.loops:
                t.fail(f"{op} outside a loop")
            start, labels, base = self.loops[-1]
            return self.cleanup(base) + f"goto {labels.setdefault(op, f'{op}_{start}')};"
        if op == "match":
            return self.match(node, VOID)
        if op == "unit":
            return ""
        if op in ("block", "scratch"):
            scratch = op == "scratch"
            if scratch:
                if self.return_type is None:
                    t.fail("scratch is unavailable in compiler mode")
                self.graph.scratch.add(self.function_name)
            with self.scope(scratch=scratch) as base:
                code = "\n".join(self.statement(x) for x in args)
                enter = "slop_scratch_enter();\n" if scratch else ""
                return "{\n" + enter + code + "\n" + self.cleanup(base) + "}"
        if op == "if":
            test = self.expr(args[0], BOOL)
            yes, no = self.statement(args[1]), self.statement(args[2])
            return f"{test.steps}if ({test.code}) {{ {yes} }} else {{ {no} }}"
        if op == "loop":
            test = self.expr(args[0], BOOL)
            measure = self.expr(args[1], SIZE)
            body, again, done = self.loop_body(args[2])
            return (f"for (;;) {{\n{test.steps}if (!({test.code})) break;\n"
                    f"{measure.steps}size_t before = {measure.code};\n{body}{again}\n"
                    f'{measure.steps}require({measure.code} < before, "loop measure did not decrease");\n}}{done}')
        if op == "for":
            lo, hi = (self.expr(bound, SIZE) for bound in args[:2])
            self.bind(t, SIZE)
            body, again, done = self.loop_body(args[2])
            del self.locals[t.text]
            index = f"v_{t.text}"
            return (f"{{ {lo.steps}size_t {index} = {lo.code};\n{hi.steps}size_t stop = {hi.code};\n"
                    f"for (; {index} < stop; ++{index}) {{ {body}{again} }}\n}}{done}")
        if op == "assign":
            local = self.lookup(t)
            if local.typ in (VEC, VIEW):
                t.fail("cannot assign to an owner or view")
            if not local.mutable:
                t.fail("cannot assign to immutable binding")
            self.check_write(t, local.typ)
            value = self.expr(args[0], local.typ)
            return f"{value.steps}v_{t.text} = {value.code};"
        if op in ("bind", "mutable"):
            value, owner = self.initializer(args[0], op == "mutable")
            typ = value.typ
            if typ in (VOID, MP, MC, P, C):
                t.fail("cannot bind Unit or a loan")
            self.bind(t, typ, op == "mutable", owner=owner)
            return f"{value.steps}{self.types[typ]} v_{t.text} = {value.code}; (void)v_{t.text};"
        if op in ("call", "try"):
            value = self.expr(node, VOID, statement=True)
            return value.steps + value.code + ";"
        t.fail("unsupported statement")

    def match(self, node, result):
        value, *arms = node.args
        subject = self.expr(value, transfer=value.op == "call")
        typ = subject.typ
        if typ not in self.sums:
            value.token.fail("expected a tagged union")
        remaining = self.sums[typ].copy()
        lines = [f"{{ {subject.steps}{self.types[typ]} subject = {subject.code};", "switch (subject.tag) {"]
        for case, binder, body in arms:
            name = case.text if is_result(typ) else case.symbol
            if name not in remaining:
                case.fail("unknown or repeated variant")
            payload = remaining.pop(name)
            if bool(payload) != bool(binder):
                case.fail("wrong number of pattern bindings")
            lines.append(f"case {self.tag(typ, name)}: {{")
            with self.scope() as base:
                if binder:
                    self.bind(binder, payload)
                    var = f"v_{binder.text}"
                    field = f"subject.data.f_{name}"
                    if payload == VEC:
                        field = f"slop_move_vec(&{field})"
                    lines.append(f"{self.types[payload]} {var} = {field}; (void){var};")
                # A pattern owner belongs to the arm, outside its body.
                # It can transfer out on return but cannot move into a let.
                with self.scope():
                    lines.append(self.tail(body, result))
                if result == VOID and payload == VEC:
                    lines.append(self.cleanup(base))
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
        if last.op == "return":
            lines.append(self.statement(last))
        elif last.op == "match":
            lines.append(self.match(last, result))
        else:
            value = self.returned(last, result)
            drops = self.cleanup()
            if drops:
                temp = self.temp(result)
                lines.append(f"{value.steps}{temp} = {value.code};\n{drops}return {temp};")
            else:
                lines.append(f"{value.steps}return {value.code};")
        return "\n".join(lines)

    def function(self, fn, compiler):
        self.bindings = fn.bindings
        self.depth = fn.depth
        self.return_type = None if compiler else fn.result
        self.function_name = fn.name.symbol
        self.calls = self.graph.edges[self.function_name]
        self.invoked = self.graph.invoked[self.function_name]
        self.writeback = ""
        lines = []
        for i, (name, typ) in enumerate(fn.params):
            changes = writable(typ)
            loan = typ in (IN_VEC, MUT_VEC)
            if changes:
                typ = typ[4:]
                lines.append(f"{self.types[typ]} v_{name.text} = *slot_{name.text};")
                self.writeback += f"*slot_{name.text} = v_{name.text};\n"
            elif typ == IN_VEC:
                typ = VEC
            self.bind(name, typ, changes, first=i == 0, loan=loan)
            lines.append(f"(void)v_{name.text};")
        cursor = next((name.text for name, typ in fn.params if typ == MP), None)
        if cursor:
            lines.append(f"enter(v_{cursor});")
        lines.append(self.tail(fn.body, fn.result))
        if self.writeback:
            lines.append(self.writeback)
        if cursor:
            lines.append(f"--v_{cursor}->depth;")
        return "\n".join([prototype(fn, self.types) + " {", *self.temps, *lines, "}"])


def compile_source(data, compiler=False):
    return emit_program(*Parser(data).program(compiler), compiler=compiler)


def compile_file(entry, root=None, overlay=None):
    entry = Path(entry).absolute()
    labels = {}
    origin = Token("file", "", 0, 0, module=Module(entry, b"", 0, labels))
    try:
        root = (Path(root) if root else entry.parent).resolve(strict=True)
        if not root.is_dir():
            origin.fail(f"invalid module root: {root}", "module")
    except (OSError, RuntimeError) as error:
        origin.fail(f"invalid module root: {error}", "module")
    modules, stack = {}, []
    constructors, functions, declarations, callbacks = {}, [], {}, {}

    def load(path, site):
        try:
            path = path.resolve(strict=True)
            if not path.is_relative_to(root):
                site.fail(f"file outside module root: {path}", "module")
            if path in modules:
                if modules[path] is None:
                    site.fail(f"cyclic import: {path}", "module")
                return modules[path]
            expected = path.stat()
            if not stat.S_ISREG(expected.st_mode):
                site.fail(f"expected a regular file: {path}", "module")
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOCTTY", 0))
            with os.fdopen(fd, "rb") as source:
                if path.resolve(strict=True) != path or not os.path.samestat(expected, os.fstat(fd)):
                    site.fail(f"module changed while opening: {path}", "module")
                data = (overlay if not modules and overlay is not None else source).read()
        except (OSError, RuntimeError) as error:
            site.fail(f"cannot read module {path}: {error}", "module")
        module = Module(path, data, len(modules), labels)
        modules[path] = None
        parser = Parser(data, module)
        stack.append((parser, parser.imports(), []))
        return module

    # Parse each file's declarations after its imports. An active path maps to
    # None until complete, so back edges fail and diamonds reuse one module.
    main = load(entry, origin)
    while stack:
        parser, imports, dependencies = stack[-1]
        edge = next(imports, None)
        if edge:
            site, relative, items = edge
            target = load(root / relative, site)
            dependencies.append((target, items))
            continue
        stack.pop()
        module = parser.module
        for target, items in dependencies:
            module.include(target, items)
        ctors, fns, types, local_callbacks = parser.program(False)
        module.check_types()
        owner = ".".join(module.path.relative_to(root).with_suffix("").parts)
        for symbol in (*local_callbacks, *types):
            labels[symbol] = f"{owner}.{symbol.removeprefix(module.prefix)}"
        constructors.update(ctors)
        functions.extend(fns)
        declarations.update(types)
        callbacks.update(local_callbacks)
        modules[module.path] = module
    return emit_program(constructors, functions, declarations, callbacks, entry=main)


def emit_program(constructors, functions, declarations, callbacks, compiler=False, entry=None):
    program = Specializations(constructors, functions, declarations, callbacks, compiler, entry)
    program.signatures(entry)
    # New specializations join the same queue. Every body is checked once,
    # and even mutually recursive calls see a signature before their bodies.
    bodies = [Emitter(program).function(fn, compiler) for fn in program.functions]
    graph, table, types = program.graph, program.table, program.types
    graph.check()
    output = ["#ifndef _GNU_SOURCE", "#define _GNU_SOURCE", "#endif",
              "#ifndef _FILE_OFFSET_BITS", "#define _FILE_OFFSET_BITS 64", "#endif",
              '#include "runtime.h"', '#include "system.h"']
    for name in program.order:
        if name in program.records:
            members = " ".join(f"{types[typ]} f_{field};" for field, typ in program.records[name].items())
        else:
            fields = " ".join(f"{types[p]} f_{case};" for case, p in program.sums[name].items() if p)
            members = "size_t tag;" + (f" union {{ {fields} }} data;" if fields else "")
        output.append(f"typedef struct {{ {members} }} {types[name]};")
    for name, callback in program.callbacks.items():
        result, *params = callback.signature
        args = ", ".join(types[t] for t in params) or "void"
        output.append(f"typedef {types[result]} (*{types[name]})({args});")
    if compiler:
        output.extend(['static inline Token sl_next_token(Bytes, size_t);',
                       '#include "input.h"', '#include "parser_runtime.h"',
                       '#include "compiler_runtime.h"'])
        for variant, signature in constructors.items():
            if signature[0] != "Token":
                continue
            name = variant.text
            output.append(f'static inline Token sl_{name}(size_t n) {{ return (Token){{"{name}", n}}; }}')
    for fn in program.functions:
        if not compiler or fn.name.text != "next_token":
            output.append(prototype(fn, types) + ";")
    output.extend(graph.bridges(table, types))
    output.extend(bodies)
    if compiler:
        output.append('#include "compile_driver.c"')
    else:
        if len(table["main"]) == 2:
            runner = "run_input_unit" if table["main"][0] == VOID else "run_input_status"
            output.append('#include "program_input.h"')
            run = f"return {runner}(sl_main);"
        elif table["main"] == (VOID,):
            run = "sl_main(); return finish_program(0);"
        else:
            run = "return finish_program(sl_main());"
        output.append(f"int main(int argc, char **argv) {{ slop_program_init(argc, argv); {run} }}")
    return "\n".join(output) + "\n"


def main(args):
    if args in ([], ["--compiler"]):
        return compile_source(sys.stdin.buffer.read(), bool(args))
    options = {}
    remaining = iter(args)
    for option in remaining:
        if option in options:
            break
        if option == "--overlay-stdin":
            options[option] = sys.stdin.buffer
        elif option in ("--file", "--root"):
            value = next(remaining, "")
            if not value or value.startswith("--"):
                break
            options[option] = value
        else:
            break
    else:
        if "--file" in options:
            return compile_file(options["--file"], options.get("--root"),
                                options.get("--overlay-stdin"))
    print("usage: slopc.py [--compiler] < source.slop\n"
          "       slopc.py --file PATH [--root DIR] [--overlay-stdin]", file=sys.stderr)
    sys.exit(2)


if __name__ == "__main__":
    try:
        sys.stdout.write(main(sys.argv[1:]))
    except Error as error:
        sys.exit(str(error))
    except RecursionError:
        sys.exit("limit 0 0 nesting")
