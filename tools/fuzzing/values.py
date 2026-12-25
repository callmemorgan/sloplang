"""Concrete Slop values, and how to compare, print and read them.

An integer is an int, f64 a float, Bool a bool and Bytes a bytes object. A
vector or slice is a tuple, because no value here ever changes in place.
"""

from dataclasses import dataclass
import json
import math
import struct

from .syntax import INTEGERS, Type, Unsupported


UNIT = ()


@dataclass(frozen=True, slots=True)
class Record:
    type: Type
    values: tuple


@dataclass(frozen=True, slots=True)
class Case:
    """The active case of a union or Result. The type is None for a Result written in a contract."""

    type: Type | None
    label: str
    payload: object = None

    @property
    def owner(self):
        return None if self.type is None or self.type.kind == "result" else self.type.decl


def equal(left, right):
    """Compare two values as == does in Slop. None means that their types differ."""
    if isinstance(left, bool) or isinstance(right, bool):
        return left is right if isinstance(left, bool) and isinstance(right, bool) else None
    if isinstance(left, (int, float)) and type(left) is type(right):
        return left == right
    if isinstance(left, (bytes, tuple)) and isinstance(right, (bytes, tuple)):
        if type(left) is type(right) is bytes:
            return left == right
        return all_equal(left, right) if len(left) == len(right) else False
    if isinstance(left, Record) and isinstance(right, Record) and left.type.decl is right.type.decl:
        return all_equal(left.values, right.values)
    if isinstance(left, Case) and isinstance(right, Case) and left.owner is right.owner:
        if left.label != right.label:
            return False
        if left.payload is None or right.payload is None:
            return left.payload is right.payload
        return equal(left.payload, right.payload)
    return None


def all_equal(left, right):
    # Tuples would treat a NaN as equal to itself.
    answers = [equal(a, b) for a, b in zip(left, right)]
    return None if None in answers else all(answers)


def bits(number):
    return struct.unpack(">Q", struct.pack(">d", number))[0]


def from_bits(pattern):
    return struct.unpack(">d", struct.pack(">Q", pattern))[0]


def fits(program, value, ty):
    """Decide whether a value belongs to a type, including the invariant of each private record's shape."""
    kind = ty.kind
    if kind == "int":
        lo, hi = INTEGERS[ty.name]
        return type(value) is int and lo <= value <= hi
    if kind in ("bool", "real", "bytes"):
        return type(value) is {"bool": bool, "real": float, "bytes": bytes}[kind]
    if kind == "unit":
        return value == UNIT and type(value) is tuple
    if kind == "byte_vec":
        return type(value) is bytes
    if kind in ("vec", "slice"):
        if type(value) is bytes:
            return ty.args[0].name == "u8"
        return type(value) is tuple and all(fits(program, item, ty.args[0]) for item in value)
    if kind == "record":
        return (isinstance(value, Record) and value.type.decl is ty.decl
                and all(fits(program, v, t) for v, t in zip(value.values, program.fields(ty).values(), strict=True)))
    if kind in ("union", "result"):
        if not isinstance(value, Case) or value.owner is not (ty.decl if kind == "union" else None):
            return False
        cases = program.variants(ty)
        payload = cases.get(value.label, False)
        if payload is False:
            return False
        return value.payload is None if payload is None else fits(program, value.payload, payload)
    return False


# Reading and writing JSON. The layout matches the inputs in a report from the
# verifier, so a counterexample from one can be tried in the other.

def encode(program, value, ty):
    kind = ty.kind
    if kind in ("bytes", "byte_vec"):
        try:
            return value.decode()
        except UnicodeDecodeError:
            return {"hex": value.hex()}
    if kind == "real":
        return value if math.isfinite(value) else {"bits": f"{bits(value):016x}"}
    if kind in ("vec", "slice"):
        return [encode(program, item, ty.args[0]) for item in value]
    if kind == "record":
        return {name: encode(program, item, part)
                for item, (name, part) in zip(value.values, program.fields(ty).items(), strict=True)}
    if kind in ("union", "result"):
        payload = program.variants(ty)[value.label]
        return value.label if payload is None else {value.label: encode(program, value.payload, payload)}
    return None if kind == "unit" else value


def decode(program, data, ty, place):
    """Read one value. Reject anything that the type doesn't allow."""
    def bad(expected):
        raise Unsupported(f"{place}: expected {expected}, got {json.dumps(data)[:80]}")

    kind = ty.kind
    if kind == "int":
        lo, hi = INTEGERS[ty.name]
        if type(data) is not int or not lo <= data <= hi:
            bad(f"{ty} from {lo} to {hi}")
        return data
    if kind == "bool":
        return data if type(data) is bool else bad("true or false")
    if kind == "real":
        if isinstance(data, dict) and set(data) == {"bits"}:
            try:
                return from_bits(int(data["bits"], 16))
            except (ValueError, TypeError, struct.error):
                bad("16 hexadecimal digits")
        try:
            return float(data) if type(data) in (int, float) else bad("a number")
        except OverflowError:
            bad("a number that fits f64")
    if kind == "unit":
        return UNIT if data is None else bad("null")
    if isinstance(data, dict) and kind in ("bytes", "byte_vec", "vec", "slice") and "len" in data:
        # The verifier describes a slice by its length, a default and the exceptions.
        extra = set(data) - {"len", "default", "items", "text"}
        if extra or type(data["len"]) is not int or not 0 <= data["len"] <= 2**20:
            bad("a length of at most 1,048,576, a default and a list of items")
        cells, items = [data.get("default", 0)] * data["len"], data.get("items", [])
        if not isinstance(items, list) or not all(isinstance(pair, list) and len(pair) == 2 for pair in items):
            bad("items as a list of positions and values")
        for index, item in items:
            if type(index) is not int or not 0 <= index < len(cells):
                bad("item positions below the length")
            cells[index] = item
        data = cells
    if kind in ("bytes", "byte_vec"):
        try:
            if isinstance(data, str):
                return data.encode()
            if isinstance(data, dict) and set(data) == {"hex"}:
                return bytes.fromhex(data["hex"])
            if isinstance(data, list) and all(type(item) is int for item in data):
                return bytes(data)
        except (ValueError, TypeError):
            pass
        bad('text, {"hex": "00ff"} or a list of bytes')
    if kind in ("vec", "slice"):
        if not isinstance(data, list):
            bad("a list")
        return tuple(decode(program, item, ty.args[0], f"{place}[{i}]") for i, item in enumerate(data))
    if kind == "record":
        fields = program.fields(ty)
        if not isinstance(data, dict) or set(data) != set(fields):
            bad(f"{ty} with {', '.join(fields)}")
        return Record(ty, tuple(decode(program, data[name], part, f"{place}.{name}") for name, part in fields.items()))
    if kind in ("union", "result"):
        cases = program.variants(ty)
        label, payload = data, None
        if isinstance(data, dict) and len(data) == 1:
            (label, payload), = data.items()
        if not isinstance(label, str) or label not in cases or (cases[label] is None) == isinstance(data, dict):
            bad(f"a case of {ty}: {', '.join(cases)}")
        if cases[label] is not None:
            payload = decode(program, payload, cases[label], f"{place}.{label}")
        return Case(ty, label, payload)
    raise Unsupported(f"{place}: can't read a value of type {ty}")


ESCAPES = {10: "\\n", 13: "\\r", 9: "\\t", 34: '\\"', 92: "\\\\"}


def show(value, limit=400):
    """Print a value roughly as Slop source would write it."""
    text = _show(value)
    return text if len(text) <= limit else text[:limit] + f"… ({len(text)} characters)"


def _show(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, bytes):
        # A byte that isn't printable ASCII has no spelling in a Slop literal. \x is easier to read than nothing.
        return '"' + "".join(ESCAPES.get(b) or (chr(b) if 32 <= b < 127 else f"\\x{b:02x}") for b in value) + '"'
    if isinstance(value, Record):
        return f"{value.type.name}({', '.join(map(_show, value.values))})"
    if isinstance(value, Case):
        if value.payload is None:
            return value.label
        return f"{value.label}({'' if value.payload == UNIT and type(value.payload) is tuple else _show(value.payload)})"
    if isinstance(value, tuple):
        return "[" + ", ".join(map(_show, value)) + "]"
    return repr(value)
