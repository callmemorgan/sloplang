"""Work out a contract on concrete values.

Integers have no limits here, as in the verifier. A clause that would divide
by zero or read outside a slice has no meaning, and that is a mistake in the
contract. It never counts as true or false.
"""

from contextlib import contextmanager
from dataclasses import dataclass, field, replace
import math
import operator
import sys

from .syntax import INTEGERS, Function, TooLong, Type, Unsupported, walk
from .values import Case, Record, UNIT, equal, fits
from .words import MIXED, SHIFTS, Words, of_function


STEPS = 200_000
# The search measures many distances, so it gives up on each one sooner.
GAP_STEPS = 20_000
# Nested calls to helpers, and the Python frames that they need
DEPTH, FRAMES = 1000, 25_000
# The distance of an input for which a clause has no meaning at all
FAR = 1e6
COMPARE = {"==": None, "!=": None, "<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}
BITS = {"&": operator.and_, "|": operator.or_, "^": operator.xor}
# The verifier gives these names a meaning of their own in every contract.
OPERATORS = {"old", "all", "byte", "decimal", "concat", "count_byte", "trunc_div", "trunc_rem"}


class Undefined(Exception):
    """The clause has no meaning for these values."""

    def __init__(self, node, reason):
        super().__init__(reason)
        self.node, self.reason = node, reason


def truncate(left, right):
    quotient = abs(left) // abs(right)
    return quotient if (left < 0) == (right < 0) else -quotient


def search(found):
    """The first position at or after a start that passes a test, or the length."""
    def run(text, at, *rest):
        return next((i for i in range(at, len(text)) if found(text, i, *rest)), len(text))
    return run


# Letters for the arguments: b for bytes, n for an integer, r for f64.
FUNCTIONS = {
    "contains": ("bn", lambda text, byte: byte in tuple(text)),
    "starts_with": ("bnb", lambda text, at, word: 0 <= at <= len(text) and text[at:at+len(word)] == word),
    "is_ascii": ("b", lambda text: max(text, default=0) < 128),
    "ascii_eq": ("bb", lambda a, b: bytes(a).lower() == bytes(b).lower()),
    "widen": ("n", lambda byte: byte),
    "count_byte": ("bn", lambda text, byte: text.count(byte)),
    "byte": ("n", lambda byte: bytes([byte])),
    "decimal": ("n", lambda value: b"%d" % value),
    "trailing_zeros": ("n", lambda word: (word & -word).bit_length() - 1 if word else 64),
    "find_byte": ("bnn", search(lambda text, i, byte: text[i] == byte)),
    "find_bytes": ("bnb", search(lambda text, i, word: text[i:i+len(word)] == word)),
    "find_any": ("bnb", search(lambda text, i, word: text[i] in word)),
    "skip_any": ("bnb", search(lambda text, i, word: text[i] not in word)),
    "skip_range": ("bnnn", search(lambda text, i, lo, hi: not lo <= text[i] <= hi)),
    "find_non_ascii": ("bn", search(lambda text, i: text[i] >= 128)),
    "real_finite": ("r", math.isfinite),
    "real": ("n", float),
}
STARTS = {"find_byte", "find_bytes", "find_any", "skip_any", "skip_range", "find_non_ascii"}
BYTE_ARGUMENTS = {"count_byte": (1,), "byte": (0,), "find_byte": (2,), "skip_range": (2, 3)}


@dataclass(slots=True)
class Scope:
    """The names that a clause can use, with the state at entry for old(...)."""

    fn: Function | None
    module: object
    values: dict
    words: Words
    old: "Scope | None" = None

    def bind(self, name, value):
        old = self.old and self.old.bind(name, value)
        return Scope(self.fn, self.module, self.values | {name: value}, self.words, old)

    def each(self, name, values):
        """Give the name each value in turn. This reuses one scope, so use it before taking the next."""
        inner = self.bind(name, None)
        places = [scope.values for scope in (inner, inner.old) if scope is not None]
        for value in values:
            for place in places:
                place[name] = value
            yield inner


def entry(fn, values):
    return Scope(fn, fn.module, dict(values), of_function(fn))


def after(fn, before, outcome):
    """The scope of a postcondition. The outcome gives each writable parameter, out and any stream."""
    start = entry(fn, before)
    # A function that never writes leaves its streams empty.
    streams = {name: b"" for name in ("stdout", "stderr") if name not in fn.params}
    return Scope(fn, fn.module, start.values | streams | outcome, start.words, start)


@contextmanager
def room():
    """Allow deep recursion, and give up on one input if even that isn't enough."""
    before = sys.getrecursionlimit()
    sys.setrecursionlimit(max(before, FRAMES))
    try:
        yield
    except RecursionError:
        raise TooLong("its contract takes too long to work out for one input") from None
    finally:
        sys.setrecursionlimit(before)


def uses_result(node):
    """Does this part of an ensures clause mention out? A field can have that name too."""
    if node.kind == "NAME":
        return node.text == "out"
    member = node.kind in ("field", "length", "project")
    return any(uses_result(part) for i, part in enumerate(node.args) if not (member and i))


def equation(fn):
    """The value that a helper's contract gives to out, if one clause spells it out."""
    for clause in fn.post:
        term = clause.args[0]
        if term.kind == "compare" and len(term.args) == 3 and term.args[1].text == "==":
            for result, value in ((term.args[0], term.args[2]), (term.args[2], term.args[0])):
                if result.kind == "variable" and result.args[0].text == "out" and not uses_result(value):
                    return value
    return None


@dataclass(slots=True)
class Contracts:
    program: object
    # Calls a compiled function. A contract only needs it for a helper whose own contract has no equation.
    native: object = None
    steps: int = 0
    # The steps spent on earlier clauses
    work: int = 0
    depth: int = 0
    orders: dict = field(default_factory=dict)
    # Both sides of recent comparisons that differed
    misses: list = field(default_factory=list)

    def holds(self, clause, scope):
        self.steps, self.depth = STEPS, 0
        try:
            with room():
                return self.boolean(clause.args[0], scope)
        finally:
            self.work += STEPS - max(self.steps, 0)

    def first_broken(self, clauses, scope):
        """The first clause that is false here, or None. Each one can rely on those before it."""
        return next((clause for clause in clauses if not self.holds(clause, scope)), None)

    def spend(self, node, count=1):
        # Work that is never done doesn't count.
        if count > self.steps:
            raise TooLong("its contract takes too long to work out for one input")
        self.steps -= count

    # Expressions

    def boolean(self, node, scope):
        value = self.value(node, scope)
        if type(value) is not bool:
            raise Unsupported(f"expected a condition in the contract, got {node.text[:60]!r}")
        return value

    def integer(self, node, scope):
        value = self.value(node, scope)
        if type(value) is not int:
            raise Unsupported(f"expected an integer in the contract, got {node.text[:60]!r}")
        return value

    def value(self, node, scope, hint=None):
        self.steps -= 1
        if self.steps < 0:
            self.spend(node)
        kind, args = node.kind, node.args
        method = METHODS.get(kind)
        if method is not None:
            return method(self, node, scope, hint)
        if kind in ("yes", "no"):
            return kind == "yes"
        if kind == "unit":
            return UNIT
        if kind == "both":
            return self.boolean(args[0], scope) and self.boolean(args[1], scope)
        if kind == "either":
            return self.boolean(args[0], scope) or self.boolean(args[1], scope)
        if kind == "negate":
            return not self.boolean(args[0], scope)
        if kind == "block" and len(args) == 1:
            return self.value(args[0], scope, hint)
        raise Unsupported(f"a contract with {node.text[:60]!r} can't be tested")

    def on_number(self, node, scope, hint):
        return int(node.text)

    def on_real(self, node, scope, hint):
        return float(node.text)

    def on_string(self, node, scope, hint):
        raw, out, i = node.text[1:-1].encode(), bytearray(), 0
        plain = {ord(b"n"): 10, ord(b"r"): 13, ord(b"t"): 9, ord(b"\\"): 92, ord(b'"'): 34}
        while i < len(raw):
            if raw[i] == 92 and i + 1 < len(raw):
                if raw[i+1] not in plain:
                    raise Unsupported(f"unknown escape in {node.text[:60]!r}")
                out.append(plain[raw[i+1]])
                i += 2
            else:
                out.append(raw[i])
                i += 1
        return bytes(out)

    def on_variable(self, node, scope, hint):
        name = node.args[0].text
        if name in scope.values:
            return scope.values[name]
        built = self.construct(node, name, (), scope, hint)
        if built is None:
            raise Unsupported(f"the contract uses the unknown name {name}")
        return built

    def on_NAME(self, node, scope, hint):
        # The base of name.field or name[i] has no variable node around it.
        if node.text in scope.values:
            return scope.values[node.text]
        raise Unsupported(f"the contract uses the unknown name {node.text}")

    def on_field(self, node, scope, hint):
        base, name = node.args
        if base.kind == "NAME" and base.text not in scope.values and name.text in ("min", "max"):
            ty = scope.fn.types.get(base.text) if scope.fn else None
            bounds = INTEGERS.get(ty.name if ty else base.text)
            if bounds:
                return bounds[name.text == "max"]
        value = self.value(base, scope)
        if name.text == "len" and isinstance(value, (bytes, tuple)):
            return len(value)
        if isinstance(value, Record):
            names = list(self.program.fields(value.type))
            if name.text in names:
                return value.values[names.index(name.text)]
        raise Unsupported(f"can't read {node.text[:60]!r} in a contract")

    on_length = on_project = on_field

    def on_index(self, node, scope, hint, later=None):
        base, at = self.value(node.args[0], scope), self.integer(node.args[1], later or scope)
        if not isinstance(base, (bytes, tuple)):
            raise Unsupported(f"can't index {node.args[0].text[:60]!r} in a contract")
        if not 0 <= at < len(base):
            raise Undefined(node, f"index {at} is outside a length of {len(base)}")
        return base[at]

    on_slot_index = on_index

    def on_slice(self, node, scope, hint):
        base = self.value(node.args[0], scope)
        lo, hi = self.integer(node.args[1], scope), self.integer(node.args[2], scope)
        if not isinstance(base, (bytes, tuple)):
            raise Unsupported(f"can't slice {node.args[0].text[:60]!r} in a contract")
        if not 0 <= lo <= hi <= len(base):
            raise Undefined(node, f"slice {lo}..{hi} is outside a length of {len(base)}")
        return base[lo:hi]

    def on_minus(self, node, scope, hint):
        value = self.value(node.args[0], scope)
        if type(value) not in (int, float):
            raise Unsupported(f"can't negate {node.args[0].text[:60]!r} in a contract")
        return -value

    def on_add(self, node, scope, hint):
        return self.arithmetic(node, "+", node.args[0], node.args[1], scope)

    def on_sub(self, node, scope, hint):
        return self.arithmetic(node, "-", node.args[0], node.args[1], scope)

    def on_binary(self, node, scope, hint):
        left, op, right = node.args[0], node.args[1].text, node.args[2]
        if op == "==>":
            return not self.boolean(left, scope) or self.boolean(right, scope)
        if op in BITS or op in SHIFTS:
            return self.bitwise(node, op, scope)
        return self.arithmetic(node, op, left, right, scope)

    def arithmetic(self, node, op, left, right, scope):
        a, b = self.value(left, scope), self.value(right, scope)
        if type(a) is float and type(b) is float:
            return self.real_arithmetic(node, op, a, b)
        if type(a) is not int or type(b) is not int:
            raise Unsupported(f"can't work out {node.text[:60]!r} in a contract")
        if a.bit_length() + b.bit_length() > 8192:
            raise Unsupported(f"the integers in {node.text[:60]!r} are too large")
        if op in ("/", "%"):
            # In a contract these round down. Only trunc_div and trunc_rem follow the machine.
            if b <= 0:
                raise Undefined(node, f"{op} needs a positive divisor, not {b}")
            return a // b if op == "/" else a % b
        if op == "*":
            return a * b
        if op in ("+", "-"):
            return a + b if op == "+" else a - b
        raise Unsupported(f"the operator {op} can't be used in a contract")

    @staticmethod
    def real_arithmetic(node, op, a, b):
        try:
            if op in ("+", "-", "*"):
                return a + b if op == "+" else a - b if op == "-" else a * b
            if op == "/":
                return a / b
        except ZeroDivisionError:
            raise Undefined(node, "division by zero") from None
        raise Unsupported(f"the operator {op} can't be used on f64 in a contract")

    def bitwise(self, node, op, scope):
        # An unknown name has a clearer error than the word without a type.
        values = [self.integer(part, scope) for part in (node.args if op == "~" else node.args[::2])]
        ty = scope.words.word(node)
        if ty == MIXED:
            raise Unsupported(f"the operands of {node.text[:60]!r} have different integer types")
        if not isinstance(ty, Type) or ty.kind != "int":
            first = node.args[0].text[:60]
            raise Unsupported(f"the integer type of {first} is unclear in a contract. Write the one you mean around it, "
                              f"as in u8({first})")
        lo, hi = INTEGERS[ty.name]
        size = (hi - lo).bit_length()
        for part, value in zip(node.args[::2], values if op in BITS else values[:1]):
            if not lo <= value <= hi:
                raise Undefined(part, f"{value} is outside {ty}")
        if op == "~":
            raw = ~values[0]
        elif op in SHIFTS:
            if not 0 <= values[1] < size:
                raise Undefined(node, f"a shift by {values[1]} is outside {ty}")
            raw = values[0] << values[1] if op == "<<" else values[0] >> values[1]
        else:
            raw = BITS[op](*values)
        return lo + (raw - lo) % 2**size

    def on_complement(self, node, scope, hint):
        return self.bitwise(node, "~", scope)

    # Choices

    def on_branch(self, node, scope, hint):
        if len(node.args) != 3:
            raise Unsupported("an if in a contract needs an else")
        return self.value(node.args[1 if self.boolean(node.args[0], scope) else 2], scope, hint)

    def select(self, node, scope):
        """Find the arm of a match for the current value. Return its expression and scope."""
        subject = self.value(node.args[0], scope)
        if not isinstance(subject, Case):
            raise Unsupported(f"can't match on {node.args[0].text[:60]!r} in a contract")
        for arm in node.args[1:]:
            head, *names, body = arm.args
            labels = [part.text for part in head.args] if head.kind == "alternatives" else [head.text]
            if subject.label not in labels:
                continue
            if names:
                if subject.payload is None or len(names) != 1:
                    raise Unsupported(f"the case {subject.label} has no value to name")
                inner = subject.payload.type if isinstance(subject.payload, Case) else None
                if inner is not None and names[0].text in self.program.variants(inner):
                    raise Unsupported(f"{subject.label}({names[0].text}) would accept any payload, because a pattern cannot look inside one")
                return body, scope.bind(names[0].text, subject.payload)
            if subject.payload is not None and subject.payload != UNIT:
                raise Unsupported(f"the case {subject.label} needs a name for its value")
            return body, scope
        raise Unsupported(f"the match has no arm for {subject.label}")

    def on_match(self, node, scope, hint):
        body, local = self.select(node, scope)
        return self.value(body, local, hint)

    # Comparisons

    def typed_later(self, node, scope):
        """A constructor takes its type from the other side of a comparison."""
        if node.kind not in ("variable", "call"):
            return False
        head = node.args[0]
        name = head.args[0].text if head.kind == "type_apply" else head.text
        return name not in scope.values and (name in ("Ok", "Err") or len(scope.module.labels.get(name, ())) > 1)

    def on_compare(self, node, scope, hint):
        values = self.terms(node, scope)
        # Go through every pair, because each one has to make sense.
        return all([self.relate(node, op.text, a, b) for op, a, b in zip(node.args[1::2], values, values[1:])])

    def terms(self, node, scope):
        terms = node.args[::2]
        values = [None] * len(terms)
        order = self.orders.get(node)
        if order is None:
            # Work out the terms with a type of their own first.
            order = self.orders[node] = sorted(range(len(terms)), key=lambda i: self.typed_later(terms[i], scope))
        for i in order:
            near = next((v for v in (values[i-1] if i else None, values[i+1] if i+1 < len(terms) else None)
                         if isinstance(v, Case)), None)
            values[i] = self.value(terms[i], scope, near.type if near is not None else None)
        return values

    def relate(self, node, op, a, b):
        if op in ("==", "!="):
            same = equal(a, b)
            if same is None:
                raise Unsupported(f"{node.text[:60]!r} compares two different types")
            return same if op == "==" else not same
        if type(a) is not type(b) or type(a) not in (int, float):
            raise Unsupported(f"{node.text[:60]!r} needs two numbers")
        return COMPARE[op](a, b)

    # Calls and constructors

    def construct(self, node, label, args, scope, hint, written=None):
        """Build a union case, Result or record. Return None for any other name."""
        if label in ("Ok", "Err") and label not in scope.module.labels:
            ty = hint if hint is not None and hint.kind == "result" else None
            payload = self.value(args[0], scope, ty and self.program.variants(ty)[label]) if args else UNIT
            return Case(ty, label, payload)
        found = scope.module.labels.get(label, ())
        if hint is not None and hint.decl in found:
            found = [hint.decl]
        if not found:
            return None
        if len(found) > 1:
            raise Unsupported(f"{label} could belong to more than one type")
        decl = found[0]
        ty = hint if hint is not None and hint.decl is decl else None
        if ty is None:
            arguments = tuple(self.program.resolve(part, scope.module, scope.fn.types if scope.fn else None)
                              for part in written or ())
            if len(arguments) != len(decl.generics):
                # Comparisons ignore the arguments, so any stand-in will do.
                arguments = tuple(Type("unknown", "?") for _ in decl.generics)
            kind = "union" if decl.node.kind == "tags" else "record"
            ty = Type(kind, decl.name, arguments, decl)
        if ty.kind == "record":
            parts = self.program.fields(ty)
            if len(parts) != len(args):
                raise Unsupported(f"{label} takes {len(parts)} values")
            # Its integers have no limits either. Point(300,0) just differs from any point with bytes.
            return Record(ty, tuple(self.value(arg, scope, part) for arg, part in zip(args, parts.values())))
        payload = self.program.variants(ty)[label]
        if (payload is None) != (not args) or len(args) > 1:
            raise Unsupported(f"wrong number of values for {label}")
        return Case(ty, label, None if payload is None else self.value(args[0], scope, payload))

    def on_pipe(self, node, scope, hint):
        first, head, *rest = node.args
        return self.call(node, head, (first, *rest), scope, hint)

    def on_call(self, node, scope, hint):
        return self.call(node, node.args[0], node.args[1:], scope, hint)

    def call(self, node, head, args, scope, hint):
        name, written = (head.args[0].text, head.args[1:]) if head.kind == "type_apply" else (head.text, None)
        if name == "old" and len(args) == 1:
            if scope.old is None:
                raise Unsupported("old only has a meaning in an ensures clause")
            if args[0].kind in ("index", "slot_index"):
                # A name that came later, such as out, has only its current value.
                later = replace(scope, values=scope.values | scope.old.values, old=None)
                return self.on_index(args[0], scope.old, hint, later)
            return self.value(args[0], scope.old, hint)
        if name == "all":
            return self.every(node, args, scope)
        decl = scope.module.functions.get(name)
        if decl is not None:
            if name in OPERATORS:
                raise Unsupported(f"in a contract, {name} is a built-in operator, not your own {name}. Rename yours")
            return self.apply(node, decl, written, args, scope)
        built = self.construct(node, name, args, scope, hint, written)
        if built is not None:
            return built
        values = [self.text(arg, scope) for arg in args]
        if name in INTEGERS:
            lo, hi = INTEGERS[name]
            if len(values) != 1 or type(values[0]) is not int:
                raise Unsupported(f"can't work out {node.text[:60]!r} in a contract")
            if not lo <= values[0] <= hi:
                raise Undefined(node, f"{values[0]} is outside {name}")
            return values[0]
        self.spend(node, sum(len(value) for value in values if isinstance(value, bytes)) // 16)
        shape = "".join("n" if type(v) is int else "b" if type(v) is bytes else "r" if type(v) is float else "?"
                        for v in values)
        if name == "concat" and len(values) > 1 and set(shape) == {"b"}:
            return b"".join(values)
        if name in ("trunc_div", "trunc_rem") and shape == "nn":
            if values[1] == 0:
                raise Undefined(node, "division by zero")
            quotient = truncate(*values)
            return quotient if name == "trunc_div" else values[0] - quotient * values[1]
        expected, rule = FUNCTIONS.get(name, (None, None))
        if shape != expected:
            raise Unsupported(f"can't work out {node.text[:60]!r} in a contract")
        for i in BYTE_ARGUMENTS.get(name, ()):
            if not 0 <= values[i] <= 255:
                raise Undefined(node, f"{values[i]} is not a byte")
        if name in STARTS and not 0 <= values[1] <= len(values[0]):
            raise Undefined(node, f"offset {values[1]} is outside a length of {len(values[0])}")
        if name in ("decimal", "real") and not -2**63 <= values[0] < 2**64:
            raise Undefined(node, f"{values[0]} doesn't fit 64 bits")
        if name == "trailing_zeros" and not 0 <= values[0] < 2**64:
            raise Undefined(node, f"{values[0]} is outside u64")
        return rule(*values)

    def text(self, node, scope):
        """Work out an argument. A vector of u8 counts as bytes."""
        value = self.value(node, scope)
        if type(value) is tuple and isinstance(ty := scope.words.type(node), Type) and ty.args[0].name == "u8":
            return bytes(value)
        return value

    def every(self, node, args, scope):
        if len(args) != 3 or args[2].kind != "lambda" or len(args[2].args) != 2:
            raise Unsupported(f"expected all(first,end,|i| condition), got {node.text[:60]!r}")
        lo, hi = self.integer(args[0], scope), self.integer(args[1], scope)
        name, claim = args[2].args
        # Go on after a false one, because the condition has to make sense at every index.
        fits = hi - lo <= self.steps
        answer = all([self.boolean(claim, inner) for inner in scope.each(name.text, range(lo, hi if fits else lo + 100))])
        if not fits:
            # The start of a huge range is enough to see that the end is out of bounds.
            self.spend(node, hi - lo)
        return answer

    def prepare(self, node, decl, written, args, scope):
        """Work out which helper a call means and what it gets. Its requires clauses have to hold."""
        types = scope.fn.types if scope.fn else None
        arguments = tuple(self.program.resolve(part, scope.module, types) for part in written or ())
        if decl.generics and not written:
            raise Unsupported(f"write the type arguments of {decl.name} in the contract")
        target = self.program.instance(decl, arguments)
        if len(args) != len(target.params) or target.writable:
            raise Unsupported(f"can't call {target.name} like this in a contract")
        values = {}
        for (name, ty), arg in zip(target.params.items(), args):
            value = self.value(arg, scope, ty)
            if type(value) is bytes and ty.kind in ("vec", "slice"):
                value = tuple(value)
            if not fits(self.program, value, ty):
                if type(value) is int and ty.kind == "int":
                    raise Undefined(arg, f"{value} is outside {ty}, the type of {name} in {target.name}")
                raise Unsupported(f"argument {name} of {target.name} has another type")
            values[name] = value
        if self.depth > DEPTH:
            raise TooLong(f"the calls to {target.name} in the contract nest too deeply for one input")
        inner = entry(target, values)
        if not all(self.boolean(clause.args[0], inner) for clause in target.pre):
            raise Undefined(node, f"the call breaks a requires clause of {target.name}")
        return target, values

    def apply(self, node, decl, written, args, scope):
        """Call a helper. Use the equation in its contract, as the verifier does, or else run it."""
        self.depth += 1
        try:
            target, values = self.prepare(node, decl, written, args, scope)
            term = equation(target)
            if term is not None:
                return self.value(term, after(target, values, {}), target.result)
        finally:
            self.depth -= 1
        if self.native is None:
            raise Unsupported(f"the contract of {target.name} has no equation for out")
        return self.native(node, target, values)

    # How far a condition is from being true. Zero means that it holds. The
    # search uses this to repair inputs that break a requires clause.

    def distance(self, node, scope, want=True):
        self.steps, self.depth = GAP_STEPS, 0
        try:
            with room():
                return self.gap(node, scope, want)
        except TooLong:
            return FAR
        finally:
            self.work += GAP_STEPS - max(self.steps, 0)

    def gap(self, node, scope, want):
        try:
            return self._gap(node, scope, want)
        except Undefined:
            return FAR

    def _gap(self, node, scope, want):
        kind, args = node.kind, node.args
        if kind == "negate":
            return self.gap(args[0], scope, not want)
        implies = kind == "binary" and args[1].text == "==>"
        if kind in ("both", "either") or implies:
            first = self.gap(args[0], scope, not want if implies else want)
            together = want == (kind == "both")
            # The second part can depend on the first, so it may have no meaning yet.
            second = self.gap(args[-1], scope, want)
            return first + second if together else min(first, second)
        if kind == "branch" and len(args) == 3:
            return self.gap(args[1 if self.boolean(args[0], scope) else 2], scope, want)
        if kind == "match":
            body, local = self.select(node, scope)
            return self.gap(body, local, want)
        if kind == "call" and args[0].text == "all" and len(args) == 4 and args[3].kind == "lambda":
            lo, hi = self.integer(args[1], scope), self.integer(args[2], scope)
            name, claim = args[3].args
            self.spend(node, max(0, hi - lo))
            gaps = []
            for inner in scope.each(name.text, range(lo, hi)):
                gaps.append(self.gap(claim, inner, want))
                if gaps[-1] == FAR:
                    return FAR
            return sum(gaps) if want else min(gaps, default=1.0)
        if kind == "call" and args[0].kind == "NAME" and args[0].text not in OPERATORS and (
                decl := scope.module.functions.get(args[0].text)) and not decl.generics:
            # Follow the equation of a helper, so that the parts inside it count too.
            self.depth += 1
            try:
                target, values = self.prepare(node, decl, None, args[1:], scope)
                term = equation(target)
                if term is not None:
                    return self.gap(term, after(target, values, {}), want)
            finally:
                self.depth -= 1
        if kind == "compare":
            values = self.terms(node, scope)
            self.misses += [(a, b) for a, b in zip(values, values[1:])
                            if type(a) is type(b) and type(a) in (int, float, bytes) and a != b][:16]
            gaps = [apart(op.text, a, b, want) for op, a, b in zip(args[1::2], values, values[1:])]
            return sum(gaps) if want else min(gaps)
        return 0.0 if self.boolean(node, scope) is want else 1.0


METHODS = {name[3:]: method for name, method in vars(Contracts).items() if name.startswith("on_")}
OPPOSITE = {"==": "!=", "!=": "==", "<": ">=", "<=": ">", ">": "<=", ">=": "<"}


def apart(op, a, b, want):
    if not want:
        op = OPPOSITE[op]
    if type(a) is type(b) and type(a) in (int, float) and not isinstance(a, bool):
        if a != a or b != b:
            return 0.0 if op == "!=" else 64.0
        miss = {"==": abs(a - b), "!=": 1 if a == b else 0, "<": a - b + 1 if a >= b else 0,
                "<=": max(a - b, 0), ">": b - a + 1 if a <= b else 0, ">=": max(b - a, 0)}[op]
        if isinstance(miss, float) and not math.isfinite(miss):
            return 2048.0
        return min(math.log2(1 + miss), 2048.0) if miss else 0.0
    if isinstance(a, (bytes, tuple)) and isinstance(b, (bytes, tuple)) and op == "==":
        wrong = sum(equal(x, y) is not True for x, y in zip(a, b)) + 2 * abs(len(a) - len(b))
        return math.log2(1 + wrong)
    same = equal(a, b)
    return 0.0 if same is not None and same == (op == "==") else 1.0
