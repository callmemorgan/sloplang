"""Immutable byte strings use the same array and offset model as typed slices."""

from __future__ import annotations

from dataclasses import dataclass, replace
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


def literal_array(ops, data):
    cells = ops.K(ops.IntSort(), ops.IntVal(0))
    for i, byte in enumerate(data):
        cells = ops.Store(cells, i, byte)
    return cells


def same_content(ops, left, right, at=0):
    # The caller supplies the separate length or fit check. Small fixed
    # patterns need no quantified search, even against a symbolic input.
    if right.literal is not None and len(right.literal) <= 128:
        return ops.And(*[left.data[left.start + at + i] == b for i, b in enumerate(right.literal)])
    index = ops.Int("byte_offset")
    return ops.ForAll(index, ops.Implies(ops.And(0 <= index, index < right.length),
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


def concat(ops, left, right):
    if left.literal == b"":
        return right
    if right.literal == b"":
        return left
    if left.literal is not None and right.literal is not None and len(left.literal)+len(right.literal) <= 128:
        raw = left.literal + right.literal
        return replace(left, data=literal_array(ops, raw), start=ops.IntVal(0),
                       length=ops.IntVal(len(raw)), reads=[], literal=raw, fixed=False)
    i = ops.Int("output_offset")
    data = ops.Lambda(i, ops.If(i < left.length, left.data[left.start+i],
                                right.data[right.start+i-left.length]))
    encoding = None
    if isinstance(left.encoding, Decimal) and right.literal is not None:
        encoding = replace(left.encoding, after=left.encoding.after+right.literal)
    if isinstance(right.encoding, Decimal) and left.literal is not None:
        encoding = replace(right.encoding, before=left.literal+right.encoding.before)
    return replace(left, data=data, start=ops.IntVal(0), length=left.length+right.length,
                   reads=[], literal=None, encoding=encoding, parts=(left, right), fixed=False)


def pieces(view):
    # A short expression can double a string many times. Leave large
    # trees intact and fall back to ordinary array equality.
    todo, result = [view], []
    while todo:
        if len(todo)+len(result) > 128:
            return [view]
        item = todo.pop()
        if item.parts:
            todo.extend(reversed(item.parts))
        else:
            result.append(item)
    return result


def identical(a, b):
    if a is b or a.literal is not None and a.literal == b.literal:
        return True
    x, y = a.encoding, b.encoding
    return (isinstance(x, Decimal) and isinstance(y, Decimal) and x.before == y.before
            and x.after == y.after and x.value.eq(y.value))


def residual(ops, parts):
    result = parts[0]
    for part in parts[1:]:
        result = concat(ops, result, part)
    return result


def cancel(ops, left, right):
    """Cancel the same prefix or suffix from both sides of a byte-string equality."""
    a, b = pieces(left), pieces(right)
    lo, n = 0, min(len(a), len(b))
    while lo < n and identical(a[lo], b[lo]):
        lo += 1
    hi = 0
    while hi < n-lo and identical(a[-1-hi], b[-1-hi]):
        hi += 1
    if not (lo or hi):
        return None
    a, b = a[lo:len(a)-hi], b[lo:len(b)-hi]
    if not a or not b:
        return ops.And(*(part.length == 0 for part in a+b))
    return equal(ops, residual(ops, a), residual(ops, b))


def equal(ops, left, right):
    # Keep the full array for indexing and witnesses. Whole-string
    # equality can use the unique canonical decimal spelling instead of
    # splitting into up to twenty digit cases and a quantified comparison.
    a, b = left.encoding, right.encoding
    if isinstance(a, Choice):
        return ops.If(a.test, equal(ops, a.yes, right), equal(ops, a.no, right))
    if isinstance(b, Choice):
        return ops.If(b.test, equal(ops, left, b.yes), equal(ops, left, b.no))
    if (isinstance(a, Decimal) and isinstance(b, Decimal)
            and a.before == b.before and a.after == b.after):
        return a.value == b.value
    if left.parts or right.parts:
        reduced = cancel(ops, left, right)
        if reduced is not None:
            return reduced
    if left.literal is not None:
        left, right = right, left
    return ops.And(left.length == right.length, same_content(ops, left, right))


def starts_with(ops, view, at, pattern):
    return ops.And(0 <= at, at <= view.length, pattern.length <= view.length - at,
                  same_content(ops, view, pattern, at))


def contains(ops, view, byte):
    if view.literal is not None:
        return ops.Or(*[byte == b for b in sorted(set(view.literal))])
    index = ops.Int("byte_member")
    # Express membership with the same universal rule used for all().
    missing = ops.Implies(ops.And(0 <= index, index < view.length),
                          view.data[view.start + index] != byte)
    return ops.Not(ops.ForAll(index, missing))


PREDICATES = {"contains", "starts_with", "is_ascii", "ascii_eq"}
SEARCHES = {"find_byte", "rfind_byte", "find_bytes", "find_any", "skip_any",
            "skip_range", "find_control", "find_non_ascii"}
MARKS = {"mark_byte", "mark_any"}
PRIMITIVES = PREDICATES | SEARCHES | MARKS | {"widen", "narrow", "trailing_zeros"}


def marks(ops, name, view, start, term):
    """Which bits mark_byte and mark_any turn on. The C code in bootstrap/marks.h has to keep to this."""
    def test(k):
        byte = view.data[view.start+start+k]
        return ops.And(start+k < view.length, byte == term if name == "mark_byte" else contains(ops, term, byte))
    return test


def is_ascii(ops, view):
    i = ops.Int("ascii_offset")
    return ops.ForAll(i, ops.Implies(ops.And(0 <= i, i < view.length), view.data[view.start+i] < 128))


def fold(ops, x):
    return ops.If(ops.And(65 <= x, x <= 90), x+32, x)


def ascii_equal(ops, left, right):
    literal, other = (left.literal, right) if right.literal is None else (right.literal, left)
    if getattr(ops, "linked", False) and literal is not None and len(literal) <= 128:
        # The compiler tests one position after another, so name the bytes that each one allows.
        cases = (sorted({b, *bytes([b]).swapcase()}) for b in literal)
        return ops.And(other.length == len(literal), *(ops.Or(*(other.data[other.start+i] == b for b in both))
                                                       for i, both in enumerate(cases)))
    i = ops.Int("ascii_offset")
    match = fold(ops, left.data[left.start+i]) == fold(ops, right.data[right.start+i])
    return ops.And(left.length == right.length,
                  ops.ForAll(i, ops.Implies(ops.And(0 <= i, i < left.length), match)))


def stops(ops, name, view, i, terms):
    """Whether a search ends at this offset."""
    if name == "find_bytes":
        return starts_with(ops, view, i, terms[0])
    byte = view.data[view.start+i]
    if name in ("find_byte", "rfind_byte"):
        return byte == terms[0]
    if name in ("skip_any", "find_any"):
        hit = contains(ops, terms[0], byte)
        return ops.Not(hit) if name == "skip_any" else hit
    if name == "skip_range":
        return ops.Or(byte < terms[0], byte > terms[1])
    if name == "find_control":
        return ops.Or(byte < 32, byte == terms[0], byte == terms[1])
    if name == "find_non_ascii":
        return byte >= 128
    raise ValueError("invalid byte search")


def search(ops, name, view, start, terms, out):
    """Postcondition of the runtime search on a checked input interval."""
    def match(i):
        return stops(ops, name, view, i, terms)

    i = ops.Int("search_offset")
    absent = out == view.length
    if name == "rfind_byte":
        # The endpoint is exclusive. Absence still returns the full length.
        later = ops.And(0 <= i, i < start, ops.Or(absent, out < i))
        return ops.And(ops.Or(absent, ops.And(0 <= out, out < start, match(out))),
                      ops.ForAll(i, ops.Implies(later, ops.Not(match(i)))))
    return ops.And(start <= out, out <= view.length, ops.Or(absent, match(out)),
                  ops.ForAll(i, ops.Implies(ops.And(start <= i, i < out), ops.Not(match(i)))))


def exceptions(array):
    """The only positions that can hold another value than all the rest, or None if a model's array doesn't say."""
    import z3

    if not (z3.is_quantifier(array) and array.is_lambda()):
        return None
    found, seen, todo = set(), set(), [array.body()]
    while todo:
        part = todo.pop()
        if part.get_id() in seen:
            continue
        seen.add(part.get_id())
        parts = part.children()
        if z3.is_eq(part) and any(map(z3.is_var, parts)):
            place = parts[z3.is_var(parts[0])]
            if not z3.is_int_value(place):
                return None
            found.add(place.as_long())
        elif z3.is_var(part) or z3.is_quantifier(part):
            return None  # It does more than compare the position with a few numbers.
        else:
            todo += parts
    return found


def describe(model, data, start, size):
    """Show finite models sparsely. Don't invent a default for a symbolic array."""
    import z3

    def cell(i):
        return model.eval(data[start+i], model_completion=True)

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
            value = cell(i)
            if not z3.is_int_value(value):
                return {"len": size, "symbolic": True}
            items[i] = value.as_long()
    else:
        places = exceptions(array)
        if places is None:
            return {"len": size, "symbolic": True}
        places = {i for place in places if 0 <= (i := place-start) < size} | items.keys()
        other = next((i for i in range(size) if i not in places), 0)
        cells = {i: cell(i) for i in (*places, other)}
        if not all(map(z3.is_int_value, cells.values())):
            return {"len": size, "symbolic": True}
        items = {i: value.as_long() for i, value in cells.items()}
        default = items[other]
    return {"len": size, "default": default,
            "items": [[i, v] for i, v in sorted(items.items()) if v != default]}
