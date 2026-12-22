"""Immutable byte strings use the same array and offset model as typed slices."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import z3


ESCAPES = {ord('"'): 34, ord("\\"): 92, ord("n"): 10, ord("r"): 13, ord("t"): 9}


def decode_literal(spelling):
    """Match the tokenizer's five escapes. The native representation is UTF-8."""
    raw = spelling.encode("utf-8")
    if len(raw) < 2 or raw[0] != 34 or raw[-1] != 34:
        raise ValueError("missing native string literal")
    data = bytearray()
    i = 1
    while i < len(raw)-1:
        value = raw[i]
        if value == 92:
            i += 1
            if i >= len(raw)-1 or raw[i] not in ESCAPES:
                raise ValueError("invalid string escape")
            value = ESCAPES[raw[i]]
        elif value in (0, 10, 13, 34):
            raise ValueError("invalid string content")
        data.append(value)
        i += 1
    return bytes(data)


def literal_array(data):
    import z3

    cells = z3.K(z3.IntSort(), z3.IntVal(0))
    for i, byte in enumerate(data):
        cells = z3.Store(cells, i, byte)
    return cells


def same_content(left, right, at=0):
    import z3

    # The caller supplies the separate length or fit check. Small fixed
    # patterns need no quantified search, even against a symbolic input.
    if right.literal is not None and len(right.literal) <= 128:
        return z3.And(*[left.data[left.start + at + i] == b for i, b in enumerate(right.literal)])
    index = z3.Int("byte_offset")
    return z3.ForAll(index, z3.Implies(z3.And(0 <= index, index < right.length),
                                     left.data[left.start + at + index] == right.data[right.start + index]))


@dataclass(frozen=True, slots=True)
class Decimal:
    value: z3.ArithRef
    before: bytes = b""
    after: bytes = b""


@dataclass(frozen=True, slots=True)
class Choice:
    test: z3.BoolRef
    yes: object
    no: object


def choice(test, yes, no):
    # Keep only a single branch level to avoid expanding arbitrary trees.
    if all(v.literal is not None or isinstance(v.encoding, Decimal) for v in (yes, no)):
        return Choice(test, yes, no)
    return None


def equal(left, right):
    import z3

    # Keep the full array for indexing and witnesses. Whole-string
    # equality can use the unique canonical decimal spelling instead of
    # splitting into up to twenty digit cases and a quantified comparison.
    a, b = left.encoding, right.encoding
    if isinstance(a, Choice):
        return z3.If(a.test, equal(a.yes, right), equal(a.no, right))
    if isinstance(b, Choice):
        return z3.If(b.test, equal(left, b.yes), equal(left, b.no))
    if (isinstance(a, Decimal) and isinstance(b, Decimal)
            and a.before == b.before and a.after == b.after):
        return a.value == b.value
    if left.literal is not None:
        left, right = right, left
    return z3.And(left.length == right.length, same_content(left, right))


def starts_with(view, at, pattern):
    import z3

    return z3.And(0 <= at, at <= view.length, pattern.length <= view.length - at,
                  same_content(view, pattern, at))


def contains(view, byte):
    import z3

    if view.literal is not None:
        return z3.Or(*[byte == b for b in sorted(set(view.literal))])
    index = z3.Int("byte_member")
    return z3.Exists(index, z3.And(0 <= index, index < view.length,
                                  view.data[view.start + index] == byte))


PREDICATES = {"contains", "starts_with", "is_ascii", "ascii_eq"}
SEARCHES = {"find_byte", "rfind_byte", "find_bytes", "find_any", "skip_any",
            "skip_range", "find_control", "find_non_ascii"}
PRIMITIVES = PREDICATES | SEARCHES | {"widen", "narrow"}


def is_ascii(view):
    import z3

    i = z3.Int("ascii_offset")
    return z3.ForAll(i, z3.Implies(z3.And(0 <= i, i < view.length), view.data[view.start+i] < 128))


def ascii_equal(left, right):
    import z3

    def fold(x):
        return z3.If(z3.And(65 <= x, x <= 90), x+32, x)

    i = z3.Int("ascii_offset")
    match = fold(left.data[left.start+i]) == fold(right.data[right.start+i])
    return z3.And(left.length == right.length,
                  z3.ForAll(i, z3.Implies(z3.And(0 <= i, i < left.length), match)))


def search(name, view, start, terms, out):
    """Postcondition of the runtime search on a checked input interval."""
    import z3

    def match(i):
        byte = view.data[view.start+i]
        if name in ("find_byte", "rfind_byte"):
            return byte == terms[0]
        if name == "find_bytes":
            return starts_with(view, i, terms[0])
        if name in ("skip_any", "find_any"):
            hit = contains(terms[0], byte)
            return z3.Not(hit) if name == "skip_any" else hit
        if name == "skip_range":
            return z3.Or(byte < terms[0], byte > terms[1])
        if name == "find_control":
            return z3.Or(byte < 32, byte == terms[0], byte == terms[1])
        if name == "find_non_ascii":
            return byte >= 128
        raise ValueError("invalid byte search")

    i = z3.Int("search_offset")
    absent = out == view.length
    if name == "rfind_byte":
        # The endpoint is exclusive. Absence still returns the full length.
        later = z3.And(0 <= i, i < start, z3.Or(absent, out < i))
        return z3.And(z3.Or(absent, z3.And(0 <= out, out < start, match(out))),
                      z3.ForAll(i, z3.Implies(later, z3.Not(match(i)))))
    return z3.And(start <= out, out <= view.length, z3.Or(absent, match(out)),
                  z3.ForAll(i, z3.Implies(z3.And(start <= i, i < out), z3.Not(match(i)))))


def describe(model, data, start, size):
    """Show finite models sparsely. Don't invent a default for a symbolic array."""
    import z3

    array = model.eval(data, model_completion=True)
    items = {}
    while z3.is_store(array):
        base, key, value = array.children()
        if not (z3.is_int_value(key) and z3.is_int_value(value)):
            break
        array = base
        i = key.as_long() - start
        if 0 <= i < size:
            items.setdefault(i, value.as_long())
    if z3.is_const_array(array) and z3.is_int_value(array.arg(0)):
        default = array.arg(0).as_long()
    elif size <= 128:
        items = {}
        default = 0
        for i in range(size):
            value = model.eval(data[start+i], model_completion=True)
            if not z3.is_int_value(value):
                return {"len": size, "symbolic": True}
            items[i] = value.as_long()
    else:
        return {"len": size, "symbolic": True}
    return {"len": size, "default": default,
            "items": [[i, v] for i, v in sorted(items.items()) if v != default]}
