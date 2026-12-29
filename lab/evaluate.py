"""Run a checked Slop function on one concrete input.

This is for display and cross-checking only. It can show what a body returns
for a witness and test a proposed outcome against a contract. The verifier
reasons about every input and this module about a single one, so nothing it
returns may support a proof.

A body behaves like the compiled program, where a failed check stops the run.
A contract follows Check in contracts.py, where integers have no limits.
"""

from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from functools import reduce
from itertools import count
import math
import operator
import sys

from . import bit_logic, chunk_logic, loan_check, output_logic, proof_calls, storage
from .byte_logic import MARKS, decode_literal
from .contracts import COMPARE, SLICE_ELEMENTS, WRITABLE, Check, update
from .data_types import Product, cases
from .induction import PROOF_ONLY, loop_parts
from .prove_chunks import CHUNK


# One step evaluates an expression, starts a pass of a loop or creates a vector
# cell. A witness can declare a length near usize.max. That uses up the steps
# before anything is allocated.
STEPS = 1_000_000
# The compiled program stops when more calls than this are active in a cycle.
# Count every call here, so that a run which might get there is refused.
CALLS = {64: 512, 32: 128}
# Room for that many calls, each inside an expression nested about ten deep.
PYTHON_FRAMES = 25_000

ARITHMETIC = {"+": operator.add, "-": operator.sub, "*": operator.mul}
NOUNS = {"+": "addition", "-": "subtraction", "*": "multiplication", "/": "division", "%": "remainder"}
BITS = {"&": operator.and_, "|": operator.or_, "^": operator.xor, "<<": operator.lshift, ">>": operator.rshift}
# Functions of bytes and integers. The letters give the argument types, b for
# bytes and n for an integer, because a contract's tree does not have them.
FUNCTIONS = {
    "contains": ("bn", lambda text, byte: byte in text),
    "starts_with": ("bnb", lambda text, at, word: 0 <= at <= len(text) and text[at:at+len(word)] == word),
    "is_ascii": ("b", lambda text: max(text, default=0) < 128),
    "ascii_eq": ("bb", lambda left, right: bytes(left).lower() == bytes(right).lower()),
    "widen": ("n", lambda byte: byte),
    "count_byte": ("bn", lambda text, byte: text.count(byte)),
    "byte": ("n", lambda byte: Cells("u8", [byte])),
    "decimal": ("n", lambda value: Cells("u8", b"%d" % value)),
    "trailing_zeros": ("n", lambda word: (word & -word).bit_length()-1 if word else 64),
    "trunc_div": ("nn", lambda left, right: truncate(left, right)[0]),
    "trunc_rem": ("nn", lambda left, right: truncate(left, right)[1]),
}
RANGES = {"byte": (0, 255), "count_byte": (0, 255), "decimal": (-2**63, 2**64-1), "trailing_zeros": (0, 2**64-1)}
# Each search stops at the first position that passes its test.
SEARCHES = {
    "find_byte": lambda text, i, byte: text[i] == byte,
    "rfind_byte": lambda text, i, byte: text[i] == byte,
    "find_bytes": lambda text, i, word: text[i:i+len(word)] == word,
    "find_any": lambda text, i, word: text[i] in word,
    "skip_any": lambda text, i, word: text[i] not in word,
    "skip_range": lambda text, i, lo, hi: not lo <= text[i] <= hi,
    "find_control": lambda text, i, *stops: text[i] < 32 or text[i] in stops,
    "find_non_ascii": lambda text, i: text[i] >= 128,
}


def swap_remove(cells, index):
    cells[index], cells[-1] = cells[-1], cells[index]
    return cells.pop()


# The compiler has checked that a vector has one owner, so these change it in place.
VECTORS = {"move": lambda cells: cells, "view": lambda cells: cells, "snapshot": lambda cells: Cells("u8", cells),
           "len": len, "push": list.append, "extend": list.extend, "set": list.__setitem__, "pop": list.pop,
           "clear": list.clear, "swap_remove": swap_remove}


class Stopped(Exception):
    """The Slop program itself stops on this input. The message is its run-time error."""


class Unsupported(ValueError):
    """The evaluator could not finish. This says nothing about the program."""


class Invalid(Unsupported):
    """A value lies outside its declared type."""


class Leave(Exception):
    """A return, break or continue on its way out, with any returned value."""


class Cells(list):
    """The contents of a vector, slice or byte string. Only a vector ever changes."""

    def __init__(self, element, items=()):
        super().__init__(items)
        self.element = element


@dataclass(frozen=True, slots=True)
class Case:
    """The active case of a union, Option, Result or marker. A stored function uses its symbol as the label."""

    ty: str
    label: str
    payload: object = None


def element(ty):
    return "u8" if ty == "Bytes" else storage.element(ty)


def parameters(fn):
    return {name: "0V"+ty if mode in ("borrowed", "exclusive_slice") else ty for name, ty, mode in fn.params}


def writable(fn):
    """The streams that a contract lets the function write. It has to mention each of them.

    The current body plays no part in this. A draft might not write anything yet.
    """
    row = next((part for part in fn.node.args if part.kind == "effects"), None)
    if row is not None and all(label.text != "io" for label in row.args):
        return ()
    ordinary = {name for name, _, _ in fn.params}
    return tuple(name for name in output_logic.STREAMS if name not in ordinary
                 and any(name in output_logic.mentions(clause) for clause in fn.post))


def plain(name):
    """Drop the module number that the compiler puts before a resolved name."""
    module, _, label = name.partition("_")
    return label if module.isdecimal() else name


def matches(program, ty, value):
    """Decide whether a value has this type. An integer can still be out of range."""
    if ty == "Bool" or ty in program.bounds:
        return type(value) is (bool if ty == "Bool" else int)
    if kind := element(ty):
        return isinstance(value, Cells) and value.element == kind
    return getattr(value, "ty", None) == ty


def wrap(value, lo, hi):
    return lo + (value-lo) % (hi-lo+1)


def truncate(left, right):
    quotient = abs(left) // abs(right)
    if (left < 0) != (right < 0):
        quotient = -quotient
    return quotient, left - quotient*right


def weight(value):
    """Count the cells that an operation on this value may read."""
    if isinstance(value, Cells):
        return len(value)
    parts = value.values() if isinstance(value, Product) else [value.payload] if isinstance(value, Case) else ()
    return sum(map(weight, parts))


def sparse(value):
    """Read a slice as its length, its default and the cells that differ."""
    if isinstance(value, dict) and value.get("symbolic"):
        raise Unsupported("the witness does not list the contents of a slice")
    if isinstance(value, dict) and value.keys() == {"len", "default", "items"} and type(value["len"]) is int:
        size, items = value["len"], dict(value["items"])
        if size >= 0 and all(type(i) is int and 0 <= i < size for i in items):
            return size, value["default"], items
    raise Invalid(f"{value!r:.80} is not a slice")


class Run:
    """The budget, call depth and output that all frames of one evaluation share."""

    def __init__(self, program, steps=STEPS):
        self.program = program
        self.steps = steps
        self.calls = 0
        self.streams = {name: bytearray() for name in output_logic.STREAMS}

    def spend(self, steps=1):
        self.steps -= steps
        if self.steps < 0:
            raise Unsupported("the run is too long or its data too large")

    def cells(self, kind, items):
        self.spend(len(items))
        return Cells(kind, items)

    def slots(self, types, values):
        if values.keys() != types.keys():
            raise Unsupported("expected a value for each of: " + ", ".join(types))
        return {name: self.decode(ty, values[name]) for name, ty in types.items()}

    def decode(self, ty, value):
        """Read a value in the format of contracts.values."""
        program = self.program
        if kind := element(ty):
            size, default, items = sparse(value)
            self.spend(size)
            return Cells(kind, [self.decode(kind, items.get(i, default)) for i in range(size)])
        if types := program.records.get(ty):
            if isinstance(value, dict) and value.keys() == types.keys():
                record = Product(ty, {key: self.decode(part, value[key]) for key, part in types.items()})
                owner = program.layouts[ty]
                if owner.invariant is None or Clause(self, owner, record).holds([owner.invariant]):
                    return record
        elif ty in program.static.types:
            for symbol, (name, file) in zip(program.static.targets[ty], program.static.labels[ty]):
                if value == {"function": name, "file": file}:
                    return Case(ty, symbol)
        elif tags := cases(program, ty):
            for label, payload in tags.items():
                if payload is None and value == label:
                    return Case(ty, label)
                if payload is not None and isinstance(value, dict) and value.keys() == {label}:
                    return Case(ty, label, self.decode(payload, value[label]))
        elif ty == "Bool" or ty in program.bounds:
            lo, hi = program.bounds.get(ty, (False, True))
            if matches(program, ty, value) and lo <= value <= hi:
                return value
        else:
            raise Unsupported(f"values of type {ty}")
        raise Invalid(f"{value!r:.80} is not a value of type {ty}")

    def encode(self, value):
        """Write a value in that format, choosing a default for each slice."""
        program = self.program
        if isinstance(value, Cells):
            targets = program.static.targets.get(value.element)
            if value.element in program.records:
                # A product is a dictionary, so it cannot be a Counter key.
                default = value[0] if value else None
            else:
                if not targets and value.element not in SLICE_ELEMENTS:
                    raise Unsupported(f"a vector of {value.element} as an output")
                default = Case(value.element, targets[0]) if targets else 0
                if value:
                    default = Counter(value).most_common(1)[0][0]
            return {"len": len(value), "default": self.encode(default),
                    "items": [[i, self.encode(item)] for i, item in enumerate(value) if item != default]}
        if isinstance(value, Product):
            return {key: self.encode(item) for key, item in value.items()}
        if not isinstance(value, Case):
            return value
        if value.ty in program.static.types:
            fn = program.functions[value.label]
            return {"function": fn.name, "file": program.paths[fn.file]}
        return value.label if value.payload is None else {value.label: self.encode(value.payload)}

    def head(self, node, env, turn, more):
        """A loop has just decided whether to go on. A subclass can keep a record."""

    def invoke(self, fn, env, call=None):
        """Run one call. Its writable parameters keep their final values in env."""
        if self.calls == CALLS[self.program.data["usize_bits"]]:
            raise Unsupported("the run has too many active calls")
        self.calls += 1
        try:
            value = Body(self, fn, env).step(fn.body, fn.result != "Unit")
        except Leave as leave:
            _, value = leave.args
        self.calls -= 1
        return value

    def meaning(self, fn, env):
        """What a call in a contract stands for. Nothing there runs, so its depth has no limit."""
        calls, self.calls = self.calls, -math.inf
        try:
            return self.invoke(fn, env)
        finally:
            self.calls = calls


class Frame:
    """The names in scope, and the expressions that mean the same in a body and in a contract."""

    def __init__(self, run, scope, env):
        self.run = run
        self.program = run.program
        self.scope = scope
        self.env = env

    def expr(self, node, want=None):
        self.run.spend()
        k, a = node.kind, node.args
        if k == "number":
            return int(a[0].text)
        if k in ("yes", "no"):
            return k == "yes"
        if k == "string":
            return self.run.cells("u8", decode_literal(a[0].text))
        if k == "negate":
            return not self.expect(bool, a[0])
        if k == "both":
            return self.expect(bool, a[0]) and self.expect(bool, a[1])
        if k == "either":
            return self.expect(bool, a[0]) or self.expect(bool, a[1])
        if k == "branch":
            return self.expr(a[1] if self.expect(bool, a[0]) else a[2], want)
        if k in ("index", "slot_index", "slice"):
            return self.read(node)
        if k not in ("field", "length", "project"):
            return self.special(node, want)
        base, name = a[0], a[1].text
        if k == "field" and base.text not in self.env and name in ("min", "max"):
            types = getattr(self.scope, "substitution", ())
            key = next((key for param, key, _ in types if param == base.text), base.text)
            if bounds := self.program.bounds.get(key):
                return bounds[name == "max"]
        value = self.expr(base) if k == "project" else self.name(base)
        if name == "len" and isinstance(value, Cells):
            return len(value)
        if not isinstance(value, Product) or name not in value:
            raise Unsupported(f"unknown field {name}")
        return value[name]

    def expect(self, kind, node, want=None):
        value = self.expr(node, want)
        if type(value) is not kind:
            raise Unsupported("expected a condition" if kind is bool else "expected an integer")
        return value

    def name(self, node):
        if node.text not in self.env:
            raise Unsupported(f"unknown name {node.text}")
        return self.env[node.text]

    def read(self, node, index=None):
        base, *bounds = node.args
        cells = self.name(base) if base.kind == "NAME" else self.expr(base)
        if not isinstance(cells, Cells):
            raise Unsupported("indexing a value other than a vector or slice")
        lo, *end = [(index or self).expect(int, part) for part in bounds]
        hi = end[0] if end else lo+1
        if not 0 <= lo <= hi <= len(cells):
            # A slot_index reads any base as a vector, even a slice of a byte string.
            kind = "vector " if node.kind == "slot_index" or base.ty.startswith("0V") else ""
            self.fault(kind + ("slice" if end else "index") + " out of range")
        return self.run.cells(cells.element, cells[lo:hi]) if end else cells[lo]

    def arm(self, node):
        """Evaluate the subject of a match once. Return the arm that runs and the names it gives."""
        subject, *arms = node.args
        value = self.expr(subject)
        if isinstance(value, Product):
            arm, = arms
            return arm, {n.text: part for n, part in zip(arm.args[1:-1], value.values(), strict=True) if n.text != "_"}
        if not isinstance(value, Case):
            raise Unsupported("expected a tagged value")
        for arm in arms:
            pattern = arm.args[0]
            labels = pattern.args if pattern.kind == "alternatives" else (pattern,)
            if any(plain(label.text) == value.label for label in labels):
                names = [n.text for n in arm.args[1:-1]]
                if value.payload is None and names in ([], ["_"]):
                    return arm, {}
                if value.payload is not None and len(names) == 1:
                    return arm, {names[0]: value.payload}
        raise Unsupported(f"no arm for {value.label}")

    def relate(self, op, left, right):
        if type(left) is not type(right) or getattr(left, "ty", None) != getattr(right, "ty", None):
            raise Unsupported("a comparison between different types")
        if type(left) is not int:
            if op not in ("==", "!=") or isinstance(left, Cells) and not left.element == right.element == "u8":
                raise Unsupported(f"{op} between these values")
            self.run.spend(weight(left) // 64)
        return COMPARE[op](left, right)

    def word(self, op, left, right, ty):
        """Apply a bit operation to words of this type."""
        lo, hi = self.program.bounds[ty]
        if op in bit_logic.SHIFTS and not 0 <= right < (hi-lo).bit_length():
            self.fault("shift count out of range")
        return wrap(BITS[op](left, right), lo, hi)


class Body(Frame):
    """One active call with machine arithmetic. A failed check stops the program."""

    def fault(self, reason):
        raise Stopped(reason)

    def fit(self, ty, value, reason):
        lo, hi = self.program.bounds[ty]
        if not lo <= value <= hi:
            raise Stopped(reason)
        return value

    def step(self, node, returns=False):
        """Run a statement, or a body whose last item is its value."""
        k, a = node.kind, node.args
        if k == "block":
            for item in a[:-1] if returns else a:
                self.step(item)
            return self.step(a[-1], True) if returns else None
        if k in ("return", "break", "continue"):
            raise Leave(k, self.step(a[0], self.scope.result != "Unit") if a else None)
        if k == "match":
            arm, names = self.arm(node)
            self.env.update(names)
            return self.step(arm.args[-1], returns)
        if returns:
            return self.expr(node)
        if k == "branch":
            if self.expr(a[0]):
                self.step(a[1])
            elif len(a) == 3:
                self.step(a[2])
        elif k in storage.BINDINGS or k == "assign":
            # No live name can be shadowed, so one table serves every block.
            self.env[a[0].text] = self.expr(a[-1])
        elif k == "store":
            slot, fields = storage.indexed_field(a[0])
            if slot is None:
                update(self.env, loan_check.place(a[0]), self.expr(a[1]))
            else:
                base, index = slot.args
                cells = self.name(base) if base.kind == "NAME" else self.expr(base)
                i = self.expect(int, index)
                if not 0 <= i < len(cells):
                    self.fault("vector index out of range")
                update(cells, [i, *(field.text for field in fields)], self.expr(a[1]))
        elif k in ("loop", "range_loop"):
            self.loop(node)
        elif k not in PROOF_ONLY:
            self.expr(node)
        return None

    def loop(self, node):
        _, measure, body = loop_parts(node)
        counted = measure is None
        low, high = (self.expr(part) for part in node.args[1:3]) if counted else (0, None)
        previous = None
        for turn in count():
            self.run.spend()
            if counted:
                self.env[node.args[0].text] = low+turn
            more = low+turn < high if counted else self.expr(node.args[0])
            self.run.head(node, self.env, turn, more)
            if not more:
                break
            if not counted:
                current = self.expr(measure)
                if previous is not None and current >= previous:
                    raise Stopped("loop measure did not decrease")
                previous = current
            try:
                for item in body:
                    self.step(item)
            except Leave as leave:
                if leave.args[0] == "return":
                    raise
                if leave.args[0] == "break":
                    break

    def special(self, node, want):
        k, a = node.kind, node.args
        if k == "variable":
            if a[0].text in self.env:
                return self.env[a[0].text]
            return self.construct(node) or self.name(a[0])
        if k in ("add", "sub", "binary", "minus", "complement"):
            return self.arithmetic(node)
        if k == "compare":
            left, op, right = a
            return self.relate(op.text, self.expr(left), self.expr(right))
        if k in ("call", "implicit_call", "method"):
            return self.call(node)
        if k == "indirect_call":
            return self.apply(self.name(a[0]).label, a[1:])
        if k == "match":
            return self.step(node, True)
        if k == "function_ref":
            return Case(node.ty, node.text)
        if k in ("ok", "err"):
            return Case(node.ty, k.title(), self.expr(a[1]) if len(a) == 2 else None)
        if k == "try":
            value = self.expr(a[0])
            if value.label == "Err":
                raise Leave("return", Case(self.scope.result, "Err", value.payload))
            return value.payload
        if k == "borrow_mut":
            return reduce(operator.getitem, [part.text for part in a], self.env)
        if k == "unit":
            return None
        raise Unsupported(f"no concrete rule for {k}")

    def arithmetic(self, node):
        k, a = node.kind, node.args
        left, ty = self.expr(a[0]), a[0].ty
        lo, hi = self.program.bounds[ty]
        if k == "minus":
            return self.fit(ty, -left, "negation overflow")
        if k == "complement":
            return self.word("^", left, -1, ty)
        op = {"add": "+", "sub": "-"}.get(k) or a[1].text
        right = self.expr(a[-1])
        if op in BITS:
            return self.word(op, left, right, ty)
        if op in ("/", "%"):
            if not right:
                raise Stopped(NOUNS[op] + " by zero")
            # MIN % -1 stops as well, although its remainder is zero.
            quotient, remainder = truncate(left, right)
            self.fit(ty, quotient, NOUNS[op] + " overflow")
            return quotient if op == "/" else remainder
        value, policy = ARITHMETIC[op[0]](left, right), op[1:]
        if policy == "?":
            if lo <= value <= hi:
                return Case(node.ty, "Ok", value)
            return Case(node.ty, "Err", Case(self.program.results[node.ty][1], "Overflow"))
        if policy:
            return wrap(value, lo, hi) if policy == "%" else max(lo, min(value, hi))
        return self.fit(ty, value, NOUNS[op] + (" underflow" if op == "-" and not lo else " overflow"))

    def construct(self, node):
        """Build the case that a resolved name stands for, or return None for any other name."""
        name, *payload = node.args
        if plain(name.text) not in cases(self.program, node.ty):
            return None
        return Case(node.ty, plain(name.text), *map(self.expr, payload))

    def call(self, node):
        if op := storage.operation(node):
            return self.vector(node, op)
        program, implicit = self.program, node.kind == "implicit_call"
        name, args = node.args[0].text, node.args[1:]
        if name in program.functions:
            return self.apply(name, args, implicit, node)
        if built := self.construct(node):
            return built
        if chunk_logic.visitor(node):
            return self.fold(node)
        values = [self.env["self"]] if implicit else []
        values += [self.expr(arg) for arg in args]
        self.run.spend(sum(map(weight, values)) // 64)
        if name in program.records:
            return Product(name, zip(program.records[name], values, strict=True))
        if name == "usize_max":
            return program.bounds["usize"][1]
        if name == "assert":
            if not values[0]:
                raise Stopped(bytes(values[1]).decode(errors="replace"))
            return None
        if name in program.bounds:
            return self.fit(name, *values, "integer conversion out of range")
        if name == "narrow":
            return self.fit("u8", *values, "byte conversion overflow")
        if name in SEARCHES:
            return self.search(name, *values)
        if name in MARKS:
            return self.marks(*values)
        if name in output_logic.WRITERS:
            return self.write(name, *values)
        if name in FUNCTIONS:
            return FUNCTIONS[name][1](*values)
        raise Unsupported(f"no concrete rule for {name}")

    def apply(self, symbol, args, implicit=False, call=None):
        """Call a function, then store its writable parameters in the places they came from."""
        target = self.program.functions[symbol]
        # Arguments run once from left to right. The compiler keeps later
        # ones away from a place that is already lent for writing.
        values, places = ([self.env["self"]], [["self"]]) if implicit else ([], [])
        ranges = {}
        for arg in args:
            place = arg
            if arg.kind == "slice" and arg.args[0].kind == "borrow_mut":
                # The callee works on a copy of the range. It returns below.
                place, *bounds = arg.args
                whole, (lo, hi) = self.expr(place), map(self.expr, bounds)
                if not lo <= hi <= len(whole):
                    self.fault("slice out of range")
                ranges[len(values)] = whole, lo
                values.append(self.run.cells(whole.element, whole[lo:hi]))
            else:
                values.append(self.expr(arg))
            places.append([part.text for part in place.args])
        env = dict(zip(parameters(target), values, strict=True))
        result = self.run.invoke(target, env, call)
        for i, ((name, _, mode), place) in enumerate(zip(target.params, places)):
            if mode in WRITABLE and i not in ranges:
                update(self.env, place, env[name])
        for i, (whole, start) in ranges.items():
            cells = env[target.params[i][0]]
            whole[start:start+len(cells)] = cells
        return result

    def vector(self, node, op):
        if op == "new":
            return Cells(storage.element(node.ty))
        if op not in VECTORS:
            raise Unsupported(f"no concrete rule for {op}")
        receiver, *args = node.args[1:] if node.kind == "call" else (node.args[0], *node.args[2:])
        cells, *values = [self.expr(part) for part in (receiver, *args)]
        if op == "pop" and not cells:
            raise Stopped("pop from empty vector")
        if op in ("set", "swap_remove") and values[0] >= len(cells):
            raise Stopped("vector index out of range")
        if op in ("snapshot", "extend"):
            self.run.spend(len(values[0] if values else cells))
        return VECTORS[op](cells, *values)

    def search(self, name, text, start, *terms):
        size, backward = len(text), name == "rfind_byte"
        if start > size:
            raise Stopped("reverse search offset out of range" if backward else "search offset out of range")
        places = range(start)[::-1] if backward else range(start, size)
        # A test may read a whole word at every place.
        self.run.spend(len(places) * (1 + sum(map(weight, terms)) // 64))
        return next((i for i in places if SEARCHES[name](text, i, *terms)), size)

    def marks(self, text, start, term):
        if start > len(text):
            raise Stopped("search offset out of range")
        stops = term if isinstance(term, Cells) else (term,)
        self.run.spend(1 + len(stops))
        return sum(1 << k for k, byte in enumerate(text[start:start+64]) if byte in stops)

    def write(self, name, value, offset=None):
        raw = [value] if name == "write_byte" else value
        data = b"%d" % value if name in ("write_num", "print_num") else bytes(raw)
        if name == "report_error":
            data += b" at byte %d" % offset
        if name in ("print_num", "print_line", "err_line", "report_error"):
            data += b"\n"
        self.run.spend(len(data))
        self.run.streams[output_logic.destination(name)] += data

    def fold(self, node):
        """Visit the chunks in input order. A real run also publishes their results in that order."""
        source, delimiter, _, context = [self.expr(arg) for arg in node.args[1:5]]
        worker = self.program.functions[chunk_logic.visitor(node)]
        supervised = node.args[0].text == "try_sum_chunks"
        if supervised and source:
            raise Unsupported("try_sum_chunks can lose a worker, so its result can change between runs")
        total = start = 0
        while start < len(source):
            end = len(source)
            if delimiter in source[start+CHUNK-1:]:
                end = source.index(delimiter, start+CHUNK-1) + 1
            chunk = self.run.cells("u8", source[start:end])
            env = dict(zip(parameters(worker), (context, chunk, start), strict=True))
            try:
                total = self.fit("usize", total+self.run.invoke(worker, env), "addition overflow")
            except Stopped as exc:
                if end == len(source):
                    raise
                # A real run may have started a later chunk, which can stop first with another error.
                raise Unsupported("a chunk before the last stops, so the error can change between runs") from exc
            start = end
        return Case(node.ty, "Ok", total) if supervised else total


class Clause(Frame):
    """One contract expression over unbounded integers. It must be defined for these values."""

    # A contract's tree has types only on its bit operations. These rules of
    # the verifier find the others that it spells out.
    application = Check.application
    constructor_type = Check.constructor_type
    logical_constructor = Check.logical_constructor
    type_reference = Check.type_reference
    unsupported = Check.unsupported

    def __init__(self, run, scope, env, old=None):
        super().__init__(run, scope, env)
        self.old = old

    def reject(self, node, code, message, **extra):
        raise Unsupported(message)

    def fault(self, reason):
        raise Unsupported(f"the contract is undefined for these values ({reason})")

    def bind(self, name, value):
        """Add a name. It has the same value inside old(...)."""
        old = None if self.old is None else self.old | {name: value}
        return Clause(self.run, self.scope, self.env | {name: value}, old)

    def holds(self, clauses):
        return all(self.expect(bool, clause.args[0]) for clause in clauses)

    def special(self, node, want):
        k, a = node.kind, node.args
        if k == "variable" and a[0].text in self.env:
            return self.env[a[0].text]
        if k in ("variable", "call") and (built := self.construct(node, want)) is not None:
            return built
        if k == "variable" and node.text in self.program.static.names.get(want, ()):
            return Case(want, node.text)
        if k == "compare":
            return self.compare(node)
        if bit_logic.operation(node):
            return self.bitwise(node)
        if k == "minus":
            return -self.expect(int, a[0])
        if k in ("add", "sub", "binary"):
            return self.arithmetic(node)
        if k == "match":
            arm, names = self.arm(node)
            local = self
            for name, value in names.items():
                local = local.bind(name, value)
            return local.expr(arm.args[-1], want)
        if k == "proof_call":
            return self.apply(node.text, a[1:])
        if k == "call":
            return self.call(node)
        raise Unsupported(f"no concrete rule for {k} {a[0].text if a else ''} in a contract")

    def construct(self, node, want):
        """Build a union case, record or Option, or return None for any other name."""
        built = self.logical_constructor(node, self.env, want, self.expr)
        head, owner = node.args[0], self.program.visible_option[self.scope.file]
        label = head.args[0].text if head.kind == "type_apply" else head.text
        if label not in ("None", "Some") or label in self.env or not owner:
            return built
        ty = self.constructor_type(owner, head, want) if head.kind == "type_apply" else want
        if self.program.options.get(ty, (None,))[0] != owner:
            raise Unsupported(f"the type of {label} is unclear")
        return self.construct_union(ty, label, node, self.expr, True)

    def construct_union(self, ty, label, node, evaluate, logical):
        element = cases(self.program, ty)[label]
        if len(node.args) != (2 if element else 1):
            raise Unsupported(f"wrong number of arguments for {label}")
        payload = evaluate(node.args[1], want=element) if element else None
        if element:
            self.check_payload(element, payload, node)
        return Case(ty, label, payload)

    def check_payload(self, element, payload, node):
        if not matches(self.program, element, payload):
            raise Unsupported("a constructor with an argument of another type")

    def compare(self, node):
        terms, ops = list(node.args[::2]), [op.text for op in node.args[1::2]]
        # A constructor or a function's name takes its type from the other side.
        if len(terms) == 2 and ops[0] in ("==", "!=") and terms[0].kind in ("variable", "call"):
            name, file = terms[0].args[0].text, self.scope.file
            if name not in self.env and (terms[0].text or name in ("None", "Some")
                                         or name in self.program.constructors[file]
                                         or name in self.program.types.visible[file]):
                terms.reverse()
        left = self.expr(terms[0])
        result = True
        for op, term in zip(ops, terms[1:]):
            right = self.expr(term, getattr(left, "ty", None))
            result = self.relate(op, left, right) and result
            left = right
        return result

    def arithmetic(self, node):
        a = node.args
        op = {"add": "+", "sub": "-"}.get(node.kind) or a[1].text
        if op == "==>":
            return not self.expect(bool, a[0]) or self.expect(bool, a[2])
        left, right = self.expect(int, a[0]), self.expect(int, a[-1])
        if left.bit_length() + right.bit_length() > 4096:
            # A product that a match names can be squared again and again.
            raise Unsupported("the integers in the contract are too large")
        if op in ("/", "%"):
            # These round down in a contract. Only trunc_div and trunc_rem
            # follow the machine, and only they take a negative divisor.
            if right <= 0:
                self.fault("/ and % need a positive divisor")
            return left // right if op == "/" else left % right
        if op not in ARITHMETIC:
            raise Unsupported(f"operator {op} in a contract")
        return ARITHMETIC[op](left, right)

    def bitwise(self, node):
        ty = bit_logic.word_type(self, node)
        lo, hi = self.program.bounds[ty]

        def operand(part):
            value = self.expect(int, part)
            if not lo <= value <= hi:
                self.fault(f"{value} is outside {ty}")
            return value

        left = operand(node.args[0])
        if node.kind == "complement":
            return self.word("^", left, -1, ty)
        _, op, right = node.args
        shift = op.text in bit_logic.SHIFTS
        return self.word(op.text, left, self.expect(int, right) if shift else operand(right), ty)

    def call(self, node):
        program, run = self.program, self.run
        head, *args = node.args
        name = head.text
        if id(node) in program.equations.choices:
            return self.apply(self.name(head).label, args)
        if name == "old" and len(args) == 1 and self.old is not None:
            before = Clause(run, self.scope, self.old)
            slot, fields = storage.indexed_field(args[0])
            if slot is not None:
                # A name that came later, such as out, has only its current value.
                value = before.read(slot, Clause(run, self.scope, self.env | self.old))
                for field in fields:
                    if not isinstance(value, Product) or field.text not in value:
                        raise Unsupported(f"unknown field {field.text}")
                    value = value[field.text]
                return value
            return before.expr(args[0])
        if name == "all" and len(args) == 3 and args[2].kind == "lambda" and len(args[2].args) == 2:
            index, claim = args[2].args
            places = range(self.expect(int, args[0]), self.expect(int, args[1]))
            # Go on after a false one, because the claim needs a meaning at every index.
            return all([self.bind(index.text, i).expect(bool, claim) for i in places])
        values = [self.expr(arg, name) for arg in args]
        run.spend(sum(map(weight, values)) // 64)
        shape = "".join("n" if type(value) is int else "b" if matches(program, "Bytes", value) else "?"
                        for value in values)
        if name == "concat" and len(shape) > 1 and set(shape) == {"b"}:
            return run.cells("u8", [byte for value in values for byte in value])
        bounds = program.bounds.get(name) or RANGES.get(name)
        expected, rule = ("n", int) if name in program.bounds else FUNCTIONS.get(name, (None, None))
        if shape != expected:
            raise Unsupported(f"{name} with these arguments in a contract")
        if bounds and not bounds[0] <= values[-1] <= bounds[1]:
            self.fault(f"{name} of {values[-1]}")
        if name in ("trunc_div", "trunc_rem") and not values[1]:
            self.fault("division by zero")
        return rule(*values)

    def apply(self, symbol, args):
        """Read a call through the function's defining equation, as the verifier does."""
        program = self.program
        target = program.functions[symbol]
        if len(args) != len(target.params):
            raise Unsupported(f"{target.name} with the wrong number of arguments")
        env = {}
        for (name, ty), arg in zip(parameters(target).items(), args):
            value = env[name] = self.expr(arg)
            if not matches(program, ty, value):
                raise Unsupported(f"argument {name} to {target.name} has another type")
            if ty in program.bounds and not program.bounds[ty][0] <= value <= program.bounds[ty][1]:
                self.fault(f"argument {name} to {target.name} is {value}")
        if not Clause(self.run, target, env).holds(target.pre):
            self.fault(f"a precondition of {target.name} fails")
        if symbol in program.static.expressions or symbol in program.definitions:
            # The body is the equation of a lifted lambda or a function that calls itself.
            try:
                return self.run.meaning(target, env)
            except Stopped as exc:
                self.fault(str(exc))
        definition = proof_calls.equation(target)
        if definition is None:
            raise Unsupported(f"{target.name} has no defining equation")
        return Clause(self.run, target, env, env).expr(definition)


@contextmanager
def limits():
    """Allow the nesting that a real program allows, and report anything deeper."""
    saved = sys.getrecursionlimit()
    sys.setrecursionlimit(max(saved, PYTHON_FRAMES))
    try:
        yield
    except RecursionError as exc:
        raise Unsupported("the run nests too deeply") from exc
    finally:
        sys.setrecursionlimit(saved)


def call(program, fn, inputs, *, steps=STEPS):
    """Run the body of fn. Return each writable parameter, stream and result it leaves.

    This does not check the precondition, and neither does the compiled program.
    """
    with limits():
        run = Run(program, steps)
        env = run.slots(parameters(fn), inputs)
        env["out"] = run.invoke(fn, env)
        outputs = {name: env[name] for name in fn.output_slots}
        outputs.update((name, Cells("u8", run.streams[name])) for name in program.output.used[fn.symbol])
        return {name: run.encode(value) for name, value in outputs.items()}


def example(program, fn, inputs, *, steps=20_000):
    """Check the shown input independently of the proof's symbolic loop and call results."""
    try:
        if not admits(program, fn, inputs, steps=steps):
            return {"status": "unknown", "detail": "the input does not meet the precondition"}
        try:
            outcome = call(program, fn, inputs, steps=steps)
        except Stopped as error:
            return {"status": "stopped", "detail": str(error)[:160]}
        if not permits(program, fn, inputs, outcome, steps=steps):
            return {"status": "violated"}
        return {"status": "satisfied" if fn.post else "finished"}
    except (ValueError, ArithmeticError, RecursionError, KeyError, IndexError, TypeError, AttributeError) as error:
        # The evaluator may not support this body, or the contract may
        # itself be undefined. Keep the original diagnostic either way.
        return {"status": "unknown", "detail": str(error)[:160]}


def meaning(program, fn, inputs, *, steps=STEPS):
    """The value of a call in a contract for a function that calls itself."""
    with limits():
        run = Run(program, steps)
        return run.encode(run.meaning(fn, run.slots(parameters(fn), inputs)))


def admits(program, fn, inputs, *, steps=STEPS):
    """Decide whether the inputs have their declared types and meet every requires clause."""
    with limits():
        run = Run(program, steps)
        try:
            env = run.slots(parameters(fn), inputs)
        except Invalid:
            return False
        return Clause(run, fn, env).holds(fn.pre)


def permits(program, fn, inputs, outcome, *, steps=STEPS):
    """Decide whether the contract allows this outcome for these inputs.

    A value outside its declared type is never allowed. A clause that is
    undefined for these values raises Unsupported and does not count as false.
    """
    with limits():
        run = Run(program, steps)
        streams = program.output.used[fn.symbol]
        try:
            before = run.slots(parameters(fn), inputs)
            after = run.slots(fn.output_slots | dict.fromkeys(streams, "Bytes"), outcome)
        except Invalid:
            return False
        if any(mode == "exclusive_slice" and len(after[name]) != len(before[name]) for name, _, mode in fn.params):
            return False  # A writable slice keeps its length, whatever its contract says.
        if any(after[name] for name in streams if name not in writable(fn)):
            return False
        if not Clause(run, fn, before).holds(fn.pre):
            return False
        # A requires clause can rely on the ones before it. Each ensures clause needs a meaning of its own.
        return all([Clause(run, fn, before | after, before).holds([clause]) for clause in fn.post])


def same(program, ty, left, right):
    """Decide whether two values in the format of contracts.values are observably equal."""
    run, kind = Run(program), element(ty)
    if not kind:
        return run.decode(ty, left) == run.decode(ty, right)
    # Read only the listed cells and the defaults, so that any length will do.
    (size, a, xs), (other, b, ys) = sparse(left), sparse(right)
    listed = xs.keys() | ys.keys()
    cells = [(xs.get(i, a), ys.get(i, b)) for i in listed] + [(a, b)] * (len(listed) < size)
    return size == other and all(run.decode(kind, x) == run.decode(kind, y) for x, y in cells)
