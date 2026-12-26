"""Compile requires clauses to a C condition, so a function can test them when it starts.

The condition is true exactly when the clauses hold. C computes every number in
a type that has room for all values it can have, so nothing wraps. The test
takes constant time. A clause with a loop or a call has none.
"""

import operator

from .contracts import OWN_OUT, preorder


# Each operation uses the first type with room for its values.
TYPES = (("uint64_t", 0, 2**64 - 1), ("int64_t", -2**63, 2**63 - 1),
         ("unsigned __int128", 0, 2**128 - 1), ("__int128", -2**127, 2**127 - 1))
ARITHMETIC = {"+": operator.add, "-": operator.sub, "*": operator.mul}


class Untestable(Exception):
    pass


def condition(program, fn):
    """Compile the requires clauses of a function. The verifier has already checked their types.

    Return nothing for a function without a loop, where a test costs more than
    it saves. Return None if a clause has no quick test.
    """
    if not any(node.kind in ("loop", "range_loop") for node in preorder(fn.body)):
        return ""
    clauses = Clauses(program, fn)
    try:
        return " && ".join(f"({clauses.value(clause.args[0])})" for clause in fn.pre)
    except Untestable:
        return None


def conditions(program):
    """Return the conditions of all functions that have one. Name each by its module number and its C name."""
    found = {(f.file, f"slop_body_{f.symbol}".encode()): condition(program, f) for f in program.functions.values()}
    return {name: test.encode() for name, test in found.items() if test}


class Clauses:
    """A condition is C text. A number is C text with the least and the greatest value it can have."""

    def __init__(self, program, fn):
        self.program, self.fn = program, fn
        # A 32-bit target has no 128-bit type.
        self.types = TYPES if program.bounds["usize"][1] >= 2**32 else TYPES[:2]
        # The tree gives a slice parameter the type of its elements. Only its length has a quick test.
        # A clause about a writable parameter has none yet.
        self.places = {name: (f"v_{'out' if name == OWN_OUT else name}", "Bytes" if mode == "borrowed" else ty)
                       for name, ty, mode in fn.params if not mode.startswith("exclusive")}
        self.names = {name for name, *_ in fn.params}

    def room(self, *numbers):
        lo, hi = min(n[1] for n in numbers), max(n[2] for n in numbers)
        for name, least, most in self.types:
            if least <= lo and hi <= most:
                return name
        raise Untestable

    def place(self, node):
        """Find a parameter or a field of one. Return its C text and type."""
        if node.kind == "variable":
            node = node.args[0]
        if node.kind == "NAME" and node.text in self.places:
            return self.places[node.text]
        if node.kind in ("field", "length", "project"):
            text, ty = self.place(node.args[0])
            name = node.args[1].text
            if name == "len" and (ty in ("Bytes", "ByteVec") or ty.startswith("0V")):
                return f"{text}.len", "usize"
            if name in self.program.records.get(ty, ()):
                return f"{text}.f_{name}", self.program.records[ty][name]
        raise Untestable

    def value(self, node):
        k, a = node.kind, node.args
        if k == "number":
            return self.constant(int(a[0].text))
        if k in ("yes", "no"):
            return "true" if k == "yes" else "false"
        if k == "field" and a[0].text not in self.names and a[1].text in ("min", "max"):
            name = next((key for name, key, _ in self.fn.substitution if name == a[0].text), a[0].text)
            if name in self.program.bounds:
                return self.constant(self.program.bounds[name][a[1].text == "max"])
        if k in ("variable", "field", "length", "project"):
            text, ty = self.place(node)
            if ty in self.program.bounds:
                return text, *self.program.bounds[ty]
            if ty == "Bool":
                return text
        if k == "minus":
            return self.combine(self.constant(0), "-", self.value(a[0]))
        if k in ("add", "sub", "binary"):
            op = {"add": "+", "sub": "-"}.get(k) or a[1].text
            x, y = self.value(a[0]), self.value(a[-1])
            return f"!({x}) || ({y})" if op == "==>" else self.combine(x, op, y)
        if k in ("both", "either"):
            return f"({self.value(a[0])}) {'&&' if k == 'both' else '||'} ({self.value(a[1])})"
        if k == "negate":
            return f"!({self.value(a[0])})"
        if k == "compare":
            terms = list(map(self.value, a[::2]))
            text = " && ".join(f"({self.compare(x, op.text, y)})" for x, op, y in zip(terms, a[1::2], terms[1:]))
            # A chain repeats the terms in the middle, so nested chains could grow without end.
            if len(text) > 4096:
                raise Untestable
            return text
        if k == "branch" and len(a) == 3:
            test, x, y = map(self.value, a)
            if isinstance(x, str):
                return f"({test}) ? ({x}) : ({y})"
            ty = self.room(x, y)
            return f"(({test}) ? ({ty}){x[0]} : ({ty}){y[0]})", min(x[1], y[1]), max(x[2], y[2])
        if k == "call" and len(a) == 2 and (a[0].text == "widen" or a[0].text in self.program.bounds):
            # In a contract, a conversion never changes the value.
            return self.value(a[1])
        raise Untestable

    def constant(self, n):
        # C has no negative literals, so the least i64 needs a detour.
        return f"UINT64_C({n})" if n >= 0 else f"(-INT64_C({-n - 1})-1)", n, n

    def compare(self, x, op, y):
        if isinstance(x, str):
            return f"({x}){op}({y})"
        ty = self.room(x, y)
        return f"({ty}){x[0]}{op}({ty}){y[0]}"

    def combine(self, x, op, y):
        (_, a, b), (_, c, d) = x, y
        if op in ARITHMETIC:
            ends = [ARITHMETIC[op](p, q) for p in (a, b) for q in (c, d)]
        elif op in ("/", "%") and a >= 0 and c > 0:
            # Here C divides as a contract does, and never by zero.
            ends = [a // d, b // c] if op == "/" else [0, min(b, d - 1)]
        else:
            raise Untestable
        lo, hi = min(ends), max(ends)
        ty = self.room(x, y, ("", lo, hi))
        return f"(({ty}){x[0]}{op}({ty}){y[0]})", lo, hi
