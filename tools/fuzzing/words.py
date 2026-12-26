"""Find the integer type of each bit operation in a contract.

The compiler leaves a contract without types, so the verifier settles them
once, where a clause is written. This module follows the rules of
lab/bit_logic.py on the syntax tree. Both have to read a clause alike.
"""

from itertools import zip_longest

from .syntax import BOOL, BYTES, INTEGERS, REAL, Type, Unsupported


SHIFTS = {"<<", ">>"}
BITS = {"&", "|", "^"}
U8, I64, U64, USIZE = (Type("int", name) for name in ("u8", "i64", "u64", "usize"))
# No single type. An open expression can still take one from its context.
OPEN, SIGNED, UNKNOWN, MIXED = "", "-", "?", "!"
# What the compiler gives a literal that nothing else decides. Two types nearby decide nothing.
DEFAULTS = {OPEN: USIZE, SIGNED: I64, MIXED: UNKNOWN}
# The types of the arguments, as far as a literal needs them, and of the result
FUNCTIONS = {
    "all": ((), BOOL),
    "contains": ((OPEN, U8), BOOL),
    "starts_with": ((OPEN, USIZE), BOOL),
    "is_ascii": ((), BOOL),
    "ascii_eq": ((), BOOL),
    "widen": ((U8,), USIZE),
    "count_byte": ((OPEN, U8), USIZE),
    "trailing_zeros": ((U64,), USIZE),
    "byte": ((U8,), BYTES),
    "decimal": ((), BYTES),
    "concat": ((), BYTES),
    "find_byte": ((OPEN, USIZE, U8), USIZE),
    "find_bytes": ((OPEN, USIZE), USIZE),
    "find_any": ((OPEN, USIZE), USIZE),
    "skip_any": ((OPEN, USIZE), USIZE),
    "skip_range": ((OPEN, USIZE, U8, U8), USIZE),
    "find_non_ascii": ((OPEN, USIZE), USIZE),
    "real_finite": ((), BOOL),
    "real": ((USIZE,), REAL),
}
# Their result has the type of their arguments.
SAME = {"old", "trunc_div", "trunc_rem"}


def operation(node):
    return node.kind == "complement" or node.kind == "binary" and node.args[1].text in BITS | SHIFTS


def join(*types):
    """The one type of these operands. A literal or a generic constructor takes that of the others."""
    found = {*types} - {OPEN}
    if UNKNOWN in found:
        return UNKNOWN
    if len(found) > 1:
        found.discard(SIGNED)
    return OPEN if not found else found.pop() if len(found) == 1 else MIXED


def callee(node):
    """The name, the written type arguments and the arguments of a call. A pipe puts its first argument in front."""
    first = node.args[:1] if node.kind == "pipe" else ()
    head, *rest = node.args[len(first):]
    name, written = (head.args[0].text, head.args[1:]) if head.kind == "type_apply" else (head.text, ())
    return name, written, (*first, *rest)


class Words:
    """The types inside one function or the rule of one record."""

    def __init__(self, program, module, scopes, generics):
        self.program, self.module, self.scopes, self.generics = program, module, scopes, generics
        self.known, self.chosen = {}, None

    def type(self, node):
        """The type of an expression in a clause, before its context has a say."""
        self.start()
        return self.known.get(node, UNKNOWN)

    def word(self, node):
        """The type that a bit operation works with."""
        self.start()
        return self.chosen.get(node, UNKNOWN)

    def start(self):
        # Most contracts have no bit operations, so wait until something asks.
        if self.chosen is None:
            self.known, chosen = {}, {}
            for names, roots in self.scopes:
                for root in roots:
                    self.settle(root, names, chosen)
            self.chosen = chosen

    def read(self, node, names):
        if node not in self.known:
            self.known[node] = self.infer(node, names)
        return self.known[node]

    def infer(self, node, names):
        kind, args = node.kind, node.args
        if kind in ("number", "minus"):
            ty = OPEN if kind == "number" else self.read(args[0], names)
            return SIGNED if kind == "minus" and ty == OPEN else ty
        if kind in ("string", "real"):
            return BYTES if kind == "string" else REAL
        if kind in ("complement", "slice") or kind == "binary" and args[1].text in SHIFTS or (
                kind == "block" and len(args) == 1):
            return self.read(args[0], names)
        if kind in ("add", "sub", "binary", "branch"):
            return join(self.read(args[1 if kind == "branch" else 0], names), self.read(args[-1], names))
        if kind == "match":
            return join(*[self.read(arm.args[-1], inner) for arm, inner in self.arms(node, names)])
        if kind in ("index", "slot_index"):
            base = self.read(args[0], names)
            if isinstance(base, Type):
                return U8 if base.kind in ("bytes", "byte_vec") else base.args[0] if base.kind in ("vec", "slice") else UNKNOWN
            return UNKNOWN
        if kind in ("field", "project", "length"):
            base, name = args[0], args[1].text
            if base.kind == "NAME" and base.text not in names and name in ("min", "max"):
                return self.generics.get(base.text) or (Type("int", base.text) if base.text in INTEGERS else UNKNOWN)
            ty = self.read(base, names)
            fields = self.program.fields(ty) if isinstance(ty, Type) and ty.kind == "record" else {}
            return fields.get(name) or (USIZE if name == "len" else UNKNOWN)
        if kind in ("NAME", "variable"):
            name = args[0].text if args else node.text
            return names[name] if name in names else self.constructor(name)
        if kind not in ("call", "pipe"):
            return UNKNOWN
        name, written, parts = callee(node)
        if target := self.signature(name, written):
            return target.result
        if name in SAME:
            return join(*[self.read(part, names) for part in parts])
        return Type("int", name) if name in INTEGERS else FUNCTIONS[name][1] if name in FUNCTIONS else self.constructor(name)

    def constructor(self, name):
        found = self.module.labels.get(name, ())
        if len(found) != 1 or found[0].generics:
            # Its context decides which type this is.
            return OPEN if found or name in ("Ok", "Err") else UNKNOWN
        decl = found[0]
        return Type("union" if decl.node.kind == "tags" else "record", decl.name, (), decl)

    def signature(self, name, written):
        """A function that a clause calls, or None if its name or its type arguments say too little."""
        decl = self.module.functions.get(name)
        try:
            return decl and self.program.instance(decl, tuple(self.program.resolve(part, self.module, self.generics)
                                                              for part in written))
        except Unsupported:
            return None

    def arms(self, node, names):
        """The arms of a match, each with the names that it can use."""
        payloads = self.payloads(self.read(node.args[0], names))
        for arm in node.args[1:]:
            head, *bound, _ = arm.args
            yield arm, names | {name.text: payloads.get(head.text) or UNKNOWN for name in bound}

    def payloads(self, ty):
        return self.program.variants(ty) if isinstance(ty, Type) and ty.kind in ("union", "result") else {}

    def arguments(self, name, written, ty):
        """The types that the arguments of a call take from it."""
        if target := self.signature(name, written):
            return target.params.values()
        if name in SAME:
            return ty, ty
        if name in INTEGERS or name in FUNCTIONS:
            return FUNCTIONS[name][0] if name in FUNCTIONS else ()
        if isinstance(ty, Type) and ty.kind == "record":
            return self.program.fields(ty).values()
        return (self.payloads(ty).get(name) or UNKNOWN,)

    def settle(self, node, names, chosen, want=OPEN):
        """Choose the type of each bit operation. Pass a type on where the compiler does."""
        kind, args = node.kind, node.args
        if not args:
            return
        own = self.read(node, names)
        ty = join(own, want)
        takes = ()
        if operation(node):
            # A typed operand keeps its own type. A literal takes one from its context.
            ty = chosen[node] = own if own not in (OPEN, SIGNED) else DEFAULTS.get(ty, ty)
            takes = (ty, OPEN, OPEN) if kind == "binary" and args[1].text in SHIFTS else (ty,) * 3
        elif kind in ("add", "sub", "binary", "minus") or kind == "block" and len(args) == 1:
            takes = (ty,) * 3
        elif kind == "compare":
            found = [self.read(part, names) if part.args else OPEN for part in args]
            takes = [join(*found[max(i-2, 0):i+3]) for i in range(len(args))]
        elif kind == "branch":
            takes = OPEN, ty, ty
        elif kind == "match":
            self.settle(args[0], names, chosen)
            for arm, inner in self.arms(node, names):
                self.settle(arm.args[-1], inner, chosen, ty)
            return
        elif kind in ("call", "pipe"):
            name, written, args = callee(node)
            takes = self.arguments(name, written, ty)
        elif kind in ("index", "slot_index", "slice"):
            takes = OPEN, USIZE, USIZE
        elif kind == "lambda":
            # Only all(lo,hi,|i| claim) has one. Its index counts like that of a for loop.
            names = names | {args[0].text: USIZE}
        for part, want in zip_longest(args, takes, fillvalue=OPEN):
            if part:
                self.settle(part, names, chosen, want)


def of_function(fn):
    # Only an ensures clause can mention the result. The search also works out conditions from the body.
    streams = {"stdout": BYTES, "stderr": BYTES}
    return fn.program.remember("words", fn, lambda fn: Words(
        fn.program, fn.module, ((streams | fn.params, (*fn.pre, fn.body)), (streams | fn.params | {"out": fn.result}, fn.post)),
        fn.types))


def of_record(program, ty):
    return program.remember("words", ty, lambda ty: Words(
        program, ty.decl.module, ((program.fields(ty), (program.invariant(ty),)),), dict(zip(ty.decl.generics, ty.args))))
