"""Make, repair and shrink inputs."""

from dataclasses import dataclass
from itertools import product
import math

from .contracts import Scope, entry
from .syntax import INTEGERS, Type, Unsupported, walk
from .values import Case, Record, UNIT
from .words import of_record


U8 = Type("int", "u8")
LISTS = ("vec", "slice")
# How simple a byte looks in a report, simplest first.
ORDER = bytes(range(97, 123)) + bytes(range(48, 58)) + b" " + bytes(range(65, 91)) + b"\n"
ORDER += bytes(b for b in range(33, 127) if b not in ORDER)
ORDER += bytes(b for b in range(256) if b not in ORDER)
RANK = {byte: i for i, byte in enumerate(ORDER)}
# Digits, lower case and upper case letters
CLASSES = bytes(range(48, 58)), bytes(range(97, 123)), bytes(range(65, 91))


# A place inside an input is a path: the parameter's name, then a position in
# a vector or record, or "payload" for the value of a case.

def children(program, value, ty):
    if ty.kind in LISTS:
        return [(i, item, ty.args[0]) for i, item in enumerate(value)]
    if ty.kind == "record":
        return [(i, item, part) for i, (item, part) in enumerate(zip(value.values, program.fields(ty).values()))]
    if ty.kind in ("union", "result") and value.payload is not None:
        return [("payload", value.payload, program.variants(ty)[value.label])]
    return []


def places(program, params, values):
    """List every part of an input as (path, value, type), outermost first."""
    todo = [((name,), values[name], ty) for name, ty in reversed(params.items())]
    while todo:
        path, value, ty = item = todo.pop()
        yield item
        todo.extend(((*path, step), part, kind) for step, part, kind in reversed(children(program, value, ty)))


def replace(values, path, new):
    """Copy an input with one part changed."""
    def change(value, steps):
        if not steps:
            return new
        step, rest = steps[0], steps[1:]
        if isinstance(value, Case):
            return Case(value.type, value.label, change(value.payload, rest))
        parts = value.values if isinstance(value, Record) else value
        parts = parts[:step] + (change(parts[step], rest),) + parts[step+1:]
        return Record(value.type, parts) if isinstance(value, Record) else parts
    return values | {path[0]: change(values[path[0]], path[1:])}


def freeze(values):
    """A key that tells any two inputs apart, including 0.0 from -0.0 and 1 from True."""
    return repr(list(values.items()))


def rules(program, types):
    """List each record type inside these types that has an invariant, with its where clause."""
    seen, todo = set(), list(types)
    while todo:
        ty = todo.pop()
        if ty in seen:
            continue
        seen.add(ty)
        todo += ty.args
        if ty.kind == "record":
            todo += program.fields(ty).values()
            if program.invariant(ty) is not None:
                yield ty, program.invariant(ty)
        elif ty.kind in ("union", "result"):
            todo += [part for part in program.variants(ty).values() if part is not None]


def protected(program, fn, values):
    """List each record in an input that has an invariant, with its type."""
    if not any(program.remember("ruled", ty, lambda ty: any(rules(program, [ty]))) for ty in fn.params.values()):
        return []
    return [(value, ty) for _, value, ty in places(program, fn.params, values)
            if ty.kind == "record" and program.invariant(ty) is not None]


def permitted(contracts, fn, values):
    """Decide whether an input meets the invariant of every record in it and each requires clause."""
    if not all(intact(contracts, value, ty) for value, ty in protected(contracts.program, fn, values)):
        return False
    return contracts.first_broken(fn.pre, entry(fn, values)) is None


def intact(contracts, value, ty):
    """Decide whether one record keeps the rule that its type declares."""
    program = contracts.program
    rule = program.invariant(ty) if ty.kind == "record" else None
    return rule is None or contracts.holds(rule, inside(program, value, ty))


def inside(program, value, ty):
    return Scope(None, ty.decl.module, dict(zip(program.fields(ty), value.values)), of_record(program, ty))


def distances(contracts, fn, values):
    """How far an input is from keeping the rules of its records, and from each requires clause."""
    program, scope = contracts.program, entry(fn, values)
    rules = sum(contracts.distance(program.invariant(ty).args[0], inside(program, value, ty))
                for value, ty in protected(program, fn, values))
    return [rules, *(contracts.distance(clause.args[0], scope) for clause in fn.pre)]


def count(program, ty, limit):
    """The number of values of a type, or None above the limit."""
    if ty.kind == "int":
        lo, hi = INTEGERS[ty.name]
        total = hi - lo + 1
    elif ty.kind in ("bool", "unit"):
        total = 2 if ty.kind == "bool" else 1
    elif ty.kind == "record":
        total = 1
        for part in program.fields(ty).values():
            size = count(program, part, limit)
            if size is None:
                return None
            total *= size
    elif ty.kind in ("union", "result"):
        total = 0
        for payload in program.variants(ty).values():
            size = 1 if payload is None else count(program, payload, limit)
            if size is None:
                return None
            total += size
    else:
        return None
    return total if total <= limit else None


def every(program, ty):
    """All values of a small type."""
    if ty.kind == "int":
        lo, hi = INTEGERS[ty.name]
        return list(range(lo, hi + 1))
    if ty.kind == "bool":
        return [False, True]
    if ty.kind == "record":
        return [Record(ty, parts) for parts in product(*(every(program, p) for p in program.fields(ty).values()))]
    if ty.kind in ("union", "result"):
        return [Case(ty, label, payload) for label, part in program.variants(ty).items()
                for payload in ([None] if part is None else every(program, part))]
    return [UNIT]


def all_inputs(program, fn, limit):
    """Every input of a function with few of them, or None."""
    total = 1
    for ty in fn.params.values():
        size = count(program, ty, limit)
        if size is None or (total := total * size) > limit:
            return None
    return (dict(zip(fn.params, parts)) for parts in product(*(every(program, ty) for ty in fn.params.values())))


class Constants:
    """What a piece of code mentions. Code often goes wrong close to the values that it names."""

    def __init__(self, contracts, nodes):
        self.numbers, self.reals, self.texts, self.sizes = [], [], [], []
        compared = []
        for node in nodes:
            if node.kind == "NUMBER":
                self.numbers.append(int(node.text))
            elif node.kind == "real":
                self.reals.append(contracts.on_real(node, None, None))
            elif node.kind == "STRING":
                text = contracts.on_string(node, None, None)
                self.texts.append(text)
                self.numbers += list(text[:4])
            elif node.kind == "NAME" and node.text in ("u8", "i8"):
                # A counter of this type overflows here.
                self.sizes.append(256)
            elif node.kind == "compare":
                compared += [int(part.text) for part in node.args if part.text.isdecimal()]
        # Code that compares one byte at a time spells a word as numbers.
        self.words = [bytes(run) for size in (2, 3, 4) for i in range(len(compared) - size + 1)
                      if max(run := compared[i:i+size]) < 256]
        self.bytes = [n for n in self.numbers if n < 256]
        self.sizes += [n for n in self.numbers if 16 < n <= 4096]


def constants(contracts, fn):
    """Read the function itself, then what it calls, then the rest of its file."""
    own, reached, seen = fn.decl, [], {fn.decl: None}
    todo = [own]
    while todo and len(seen) < 100:
        decl = todo.pop(0)
        for node in walk(decl.node):
            other = decl.module.functions.get(node.text) if node.kind == "NAME" else None
            if other is not None and other not in seen:
                seen[other] = None
                reached.append(other)
                todo.append(other)
    return [Constants(contracts, walk(own.node)), Constants(contracts, (n for decl in reached for n in walk(decl.node))),
            Constants(contracts, walk(fn.module.tree))]


@dataclass(eq=False, slots=True)
class Goal:
    """A condition in the function that an input should make true, or false. Bugs often hide behind a rare one."""

    node: object
    want: bool
    names: set
    hits: int = 0
    misses: int = 0


def goals(fn):
    """List the conditions in the ensures clauses and the body, each with both results."""
    skip = {node for clause in fn.pre for node in walk(clause)}
    seen = {}
    for node in walk(fn.decl.node):
        helper = node.kind == "call" and node.args[0].text in fn.module.functions
        if (helper or node.kind in ("compare", "both", "either")) and node not in skip:
            seen.setdefault(node.text, node)
    return [Goal(node, want, mentioned(fn, node)) for node in seen.values() for want in (True, False)]


def mentioned(fn, node):
    return {part.text for part in walk(node) if part.kind == "NAME"} & set(fn.params)


class Generator:
    def __init__(self, contracts, fn, random):
        self.contracts, self.program, self.fn, self.random = contracts, contracts.program, fn, random
        self.constants = constants(contracts, fn)
        # Numbers, lengths and other values that this input has so far
        self.pool, self.lengths, self.made, self.size = [], [], {}, 0
        # In a narrow input almost every number is close to zero, so that some of them match or add up.
        self.narrow = False
        self.mentions, self.focus = [mentioned(fn, clause) for clause in fn.pre], []
        self.goals = [goal for goal in goals(fn) if goal.names]
        # The share of integers to choose evenly from their whole range. The search raises
        # it whenever the usual ones repeat an input, and lowers it after each new input.
        self.even = 0.0
        # Most integers stay below this, once larger ones have taken too long.
        self.ceiling = 2**64

    def named(self, what):
        """Choose a constant of one kind from the source, or return None."""
        found = [getattr(part, what) for part in self.constants if getattr(part, what)]
        while len(found) > 1 and self.random.random() < 0.4:
            found.pop(0)
        return self.random.choice(found[0]) if found else None

    def largest(self, values):
        return max((abs(value) for _, value, ty in places(self.program, self.fn.params, values) if ty.kind == "int"), default=0)

    def slow(self, values):
        """Learn from an input that hit a limit. A function often loops as many times as an integer says."""
        self.ceiling = min(self.ceiling, max(math.isqrt(self.largest(values)), 256))

    def input(self, progress):
        """Make a new input. Inputs grow as the run goes on."""
        self.size = 1 + int(12 * progress)
        self.pool, self.lengths, self.made, self.narrow = [], [], {}, self.random.random() < 0.2
        return {name: self.value(ty) for name, ty in self.fn.params.items()}

    def aim(self, values):
        """Change an input until it reaches one of the goals. Return None if it doesn't meet the contract."""
        while True:
            if not self.goals:
                return None
            goal = self.random.choice(self.goals)
            try:
                values = self.repair(values, goal=goal)
                reached = values is not None and not self.contracts.distance(goal.node, entry(self.fn, values), goal.want)
                break
            except Unsupported:
                # It isn't a condition, or it depends on something other than the input, such as a local variable.
                self.focus = []
                self.goals = [other for other in self.goals if other.node is not goal.node]
        goal.hits, goal.misses = goal.hits + reached, goal.misses + (not reached)
        if goal.hits == 6 or goal.misses == 3:
            self.goals.remove(goal)
        return values

    def vary(self, values):
        """Change a few parts of an input."""
        for _ in range(self.random.randrange(1, 4)):
            values = self.mutate(values)
        return values

    def value(self, ty, depth=0):
        random, kind = self.random, ty.kind
        if kind == "int":
            value = self.integer(*INTEGERS[ty.name])
            self.pool.append(value)
            return value
        if kind == "bool":
            return random.random() < 0.5
        if kind == "unit":
            return UNIT
        made = self.made.setdefault(ty, [])
        if made and random.random() < (0.12 if depth else 0.25):
            # Repeat an earlier value. Many functions compare two of them.
            value, pick = random.choice(made), random.random()
            if pick < 0.2 and isinstance(value, (bytes, tuple)):
                # One text is often looked for in another.
                a, b = random.randrange(len(value) + 1), random.randrange(len(value) + 1)
                return value[:a] + value if a <= b else value[b:a]
            if pick < 0.6:
                value = self.mutate({"": value}, {"": ty})[""]
                if kind == "record" and self.program.invariant(ty) is not None:
                    value = self.mend(value, ty)
            return value
        value = self.fresh(ty, depth)
        made.append(value)
        return value

    def fresh(self, ty, depth):
        random, kind = self.random, ty.kind
        if kind == "real":
            return self.real()
        if kind in ("bytes", "byte_vec"):
            return self.text(self.length(depth))
        if kind in LISTS:
            size = self.length(depth)
            if size and random.random() < (0.15 if size < 80 else 0.5):
                return (self.value(ty.args[0], depth + 1),) * size
            items = [self.value(ty.args[0], depth + 1) for _ in range(size)]
            if ty.args[0].kind == "int" and random.random() < 0.4:
                items.sort(reverse=random.random() < 0.2)
            return tuple(items)
        if kind == "record":
            value = Record(ty, tuple(self.value(part, depth) for part in self.program.fields(ty).values()))
            return value if self.program.invariant(ty) is None else self.mend(value, ty)
        if kind in ("union", "result"):
            label, payload = random.choice(list(self.program.variants(ty).items()))
            return Case(ty, label, None if payload is None else self.value(payload, depth))
        raise Unsupported(f"can't generate a value of type {ty}")

    def length(self, depth):
        random = self.random
        if self.lengths and random.random() < 0.35:
            size = random.choice(self.lengths)
        elif random.random() < 0.04:
            size = random.randrange(16, 80)
        elif not depth and random.random() < 0.03 and (size := self.named("sizes")):
            # Code often goes wrong at a size that it names, such as a block of 256 bytes.
            size += random.choice((-1, 0, 0, 1, 1, random.randrange(size)))
        else:
            size = random.randrange(0, max(2, self.size >> depth) + 1)
        self.lengths.append(size)
        self.pool.append(size)
        return size

    def integer(self, lo, hi):
        random, pick = self.random, self.random.random()
        if self.even and random.random() < self.even:
            return random.randrange(max(lo, -self.ceiling), min(hi, self.ceiling) + 1)
        if self.narrow and random.random() < 0.9:
            return random.randrange(-2 if lo < 0 else 0, 3)
        if pick < 0.35:
            value = random.randrange(0, 11)
            if lo < 0 and random.random() < 0.5:
                value = -value
        elif pick < 0.5 and (value := self.named("numbers")) is not None:
            value += random.choice((0, 0, -1, 1))
            if lo < 0 and random.random() < 0.3:
                value = -value
        elif pick < 0.65 and self.pool:
            value = random.choice(self.pool)
            value += random.choice(self.pool) if random.random() < 0.2 else random.choice((0, 0, -1, 1))
        elif pick < 0.8:
            value = random.choice((lo, hi, hi - 1, lo + 1, hi // 2, hi // 2 + 1))
        elif pick < 0.88:
            value = (1 << random.randrange((hi - lo).bit_length())) + random.choice((0, -1, 1))
        else:
            value = random.getrandbits(random.randrange(1, (hi - lo).bit_length() + 1))
            if lo < 0 and random.random() < 0.5:
                value = -value
        if abs(value) > self.ceiling and random.random() < 0.997:
            value = abs(value) % (self.ceiling + 1)
        return value if lo <= value <= hi else lo + (value - lo) % (hi - lo + 1)

    def real(self):
        random, pick = self.random, self.random.random()
        if self.narrow and pick < 0.9:
            return float(random.randrange(-2, 3))
        if pick < 0.35:
            return float(random.randrange(-10, 11))
        if pick < 0.5:
            return random.choice((0.5, -0.5, 0.1, 1.5, 1e-3, 1e3, 1e15, 2.0**53, 1e300, 5e-324, 1.7976931348623157e308))
        if pick < 0.58:
            return random.choice((-0.0, math.inf, -math.inf, math.nan))
        if pick < 0.75 and (value := self.named("reals")) is not None:
            return self.beside(value)
        if pick < 0.85 and (value := self.named("numbers")) is not None:
            return self.beside(float(min(value, 2**64)))
        return random.uniform(-1, 1) * 10.0**random.randrange(-6, 12)

    def beside(self, value):
        """A real number, or one of its neighbors."""
        value = self.random.choice((value, value, math.nextafter(value, math.inf), math.nextafter(value, -math.inf)))
        return -value if self.random.random() < 0.1 else value

    def text(self, size):
        random, pick = self.random, self.random.random()
        if pick < 0.3 and (word := self.named("texts")) is not None or (
                pick < 0.36 and (word := self.named("words")) is not None):
            return word if random.random() < 0.5 else self.misspell(word)
        if pick < 0.4:
            return b"%d" % self.integer(-2**63 if random.random() < 0.2 else 0, 2**64 - 1)
        known = [n for part in self.constants for n in part.bytes] if pick < 0.65 else None
        alphabet = (b"ab" if pick < 0.5 or self.narrow else bytes(known) if known else b"0123456789 .-" if pick < 0.75
                    else b"abcxyzABC \n\t,;:/=" if pick < 0.88 else bytes(range(256)))
        return bytes(random.choice(alphabet) for _ in range(size))

    def misspell(self, word):
        """Change a word a little. Code often accepts too much or too little."""
        random, pick, end = self.random, self.random.random(), len(word)
        at = random.choice((0, end, max(end - 1, 0), *(random.randrange(end + 1) for _ in range(4))))
        if pick < 0.4 or not word:
            return word[:at] + self.text(random.randrange(0, 4)) + word[at:]
        if pick < 0.5:
            return word[:at]
        if pick < 0.65:
            return word[:at] + word[at+1:]
        if pick < 0.7:
            return word.swapcase()
        if pick < 0.85:
            return word[:at] + word[at:at+1].swapcase() + word[at+1:]
        return word[:at] + bytes([self.integer(0, 255)]) + word[at+1:]

    # Repairing an input that breaks a requires clause

    def mend(self, value, ty, steps=60):
        """Repair a new record on its own. A list of them would hardly ever become valid all at once."""
        rule, params, values = self.program.invariant(ty), {"": ty}, {"": value}
        self.contracts.misses.clear()
        gap = self.contracts.distance(rule.args[0], inside(self.program, value, ty))
        while gap and steps:
            steps -= 1
            changed = self.mutate(values, params)
            if self.random.random() < 0.4:
                changed = self.mutate(changed, params)
            self.contracts.misses.clear()
            new = self.contracts.distance(rule.args[0], inside(self.program, changed[""], ty))
            if new <= gap:
                values, gap = changed, new
        return values[""]

    def repair(self, values, steps=250, goal=None):
        """Change one part at a time, as long as that brings the input no further from the contract and the goal."""
        def measured(values):
            self.contracts.misses.clear()
            gaps = distances(self.contracts, self.fn, values)
            return gaps if goal is None else [*gaps, self.contracts.distance(goal.node, entry(self.fn, values), goal.want)]

        gaps, mentions = measured(values), [*self.mentions, *([goal.names] if goal else [])]
        while any(gaps) and steps:
            steps -= 1
            # Mostly change what the broken clauses mention.
            self.focus = [name for name in values if any(gap and name in names for gap, names in zip(gaps[1:], mentions))]
            changed = self.mutate(values)
            if self.random.random() < 0.4:
                # Two lists that have to be equally long can only grow together.
                changed = self.mutate(changed)
            new = measured(changed)
            if sum(new) <= sum(gaps):
                values, gaps = changed, new
        self.focus = []
        return values if not any(gaps[:1+len(self.fn.pre)]) else None

    def pick(self, values, params=None):
        """Walk down to a random part of an input."""
        random = self.random
        focus = [name for name in self.focus if name in values]
        name = random.choice(focus if focus and random.random() < 0.9 else list(values))
        path, value, ty = (name,), values[name], (params or self.fn.params)[name]
        while (inner := children(self.program, value, ty)) and not (ty.kind != "record" and random.random() < 0.3):
            step, value, ty = random.choice(inner)
            path = (*path, step)
        return path, value, ty

    def match(self, values, params):
        """Make both sides of a recent comparison equal, if one of them is a part of this input."""
        random = self.random
        old, new = random.choice(self.contracts.misses)
        if random.random() < 0.3:
            old, new = new, old
        if type(old) is int:
            new += random.choice((0, 0, 0, -1, 1))
        spots = []
        for path, value, ty in places(self.program, params, values):
            if type(value) is type(old) and value == old:
                spots.append((path, None, ty))
            elif type(value) is bytes and type(old) is int and 0 <= old < 256 and 0 <= new < 256:
                spots += [(path, i, ty) for i, byte in enumerate(value[:1000]) if byte == old]
        if not spots:
            return None
        path, at, ty = random.choice(spots)
        if at is not None:
            text = next(value for place, value, _ in places(self.program, params, values) if place == path)
            new = text[:at] + bytes([new]) + text[at+1:]
        elif ty.kind == "int" and not INTEGERS[ty.name][0] <= new <= INTEGERS[ty.name][1]:
            return None
        return replace(values, path, new)

    def mutate(self, values, params=None):
        if not values:
            return values
        random = self.random
        if self.contracts.misses and random.random() < 0.3 and (
                changed := self.match(values, params or self.fn.params)) is not None:
            return changed
        path, value, ty = self.pick(values, params)
        kind = ty.kind
        if kind == "int":
            lo, hi = INTEGERS[ty.name]
            pick = random.random()
            if pick < 0.2 and self.contracts.misses:
                # Move by exactly as much as a comparison was off, or by a multiple as in n/10==7.
                a, b = random.choice(self.contracts.misses)
                step = b - a if type(a) is int else 1
                if random.random() < 0.2:
                    step *= self.named("numbers") or 1
                new = value + random.choice((-step, step))
            elif pick < 0.6:
                most = (hi - lo).bit_length()
                step = 1 << random.randrange(most if random.random() < 0.1 else max(1, min(most, value.bit_length() + 2)))
                new = value + random.choice((-step, step))
            elif pick < 0.8:
                _, other, _ = self.pick(values, params)
                new = len(other) if isinstance(other, (bytes, tuple)) else other if type(other) is int else value
                new += random.choice((0, 0, -1, 1))
            else:
                new = self.integer(lo, hi)
            return replace(values, path, min(max(new, lo), hi))
        if kind in ("bytes", "byte_vec", *LISTS):
            item = U8 if kind in ("bytes", "byte_vec") else ty.args[0]
            wrap = bytes if isinstance(value, bytes) else tuple
            items, pick = list(value), random.random()
            if items and item == U8 and random.random() < 0.4:
                at = random.randrange(len(items))
                step = 1 << random.randrange(5)
                near = next((group for group in CLASSES if items[at] in group), [(items[at] + s) % 256 for s in (-step, step)])
                items[at] = random.choice(near)
            elif not items or pick < 0.3:
                for _ in range(1 if random.random() < 0.7 else random.randrange(2, 9)):
                    self.insert(items, item)
            elif pick < 0.55:
                at = random.randrange(len(items))
                del items[at:at + (1 if random.random() < 0.7 else random.randrange(2, 9))]
            elif pick < 0.7:
                a, b = random.randrange(len(items)), random.randrange(len(items))
                items[a], items[b] = items[b], items[a]
            elif pick < 0.73:
                items.reverse()
            elif pick < 0.8 and item.kind == "int":
                items.sort()
            elif pick < 0.9:
                _, other, part = self.pick(values, params)
                items = list(other) if part == ty else items
            else:
                items[random.randrange(len(items))] = self.value(item)
            return replace(values, path, wrap(items))
        if kind == "real" and math.isfinite(value) and random.random() < 0.6:
            return replace(values, path, random.choice((self.beside(value), value + 1, value - 1, value * 2, value / 2)))
        return replace(values, path, self.value(ty))

    def insert(self, items, item):
        """Add one item to a list."""
        random = self.random
        fresh = random.choice(items) if items and random.random() < 0.5 else self.value(item)
        at = random.randrange(len(items) + 1)
        if item.kind == "int" and len(items) > 1 and random.random() < 0.7 and items == sorted(items):
            # Keep a sorted list sorted, and its items different if there is room.
            lo, hi = INTEGERS[item.name]
            lo = max(lo, items[at-1] + 1) if at else lo
            hi = min(hi, items[at] - 1) if at < len(items) else hi
            fresh = random.randrange(lo, min(hi, lo + 1000) + 1) if lo <= hi else items[at-1 if at else 0]
        items.insert(at, fresh)


# Shrinking. An input is simpler when it has fewer parts or, with as many,
# when the first part that differs is simpler. Each accepted step is simpler
# than the last, so shrinking always ends.

def rank(program, fn, values):
    parts = [measure(program, values[name], ty) for name, ty in fn.params.items()]
    return sum(size for size, _ in parts), [detail for _, detail in parts]


def measure(program, value, ty):
    kind = ty.kind
    if kind == "int":
        return 0, (abs(value), value < 0)
    if kind == "bool":
        return 0, value
    if kind == "real":
        if math.isnan(value):
            return 0, (4,)
        if math.isinf(value):
            return 0, (3, value < 0)
        negative = math.copysign(1.0, value) < 0
        if value == int(value) and abs(value) < 2**53:
            return 0, (0, abs(value), negative)
        return 0, (1, len(repr(abs(value))), abs(value), negative)
    if kind in ("bytes", "byte_vec"):
        return len(value), [RANK[byte] for byte in value]
    if kind in ("union", "result"):
        place = list(program.variants(ty)).index(value.label)
        if value.payload is None:
            return 0, (0, place)
        size, detail = measure(program, value.payload, program.variants(ty)[value.label])
        return size + 1, (1, place, detail)
    parts = [measure(program, part, inner) for _, part, inner in children(program, value, ty)]
    return sum(size for size, _ in parts) + (len(parts) if kind in LISTS else 0), [detail for _, detail in parts]


def simplest(program, ty):
    """The simplest value of a type."""
    if ty.kind == "int":
        return 0
    if ty.kind in ("bytes", "byte_vec"):
        return b""
    if ty.kind in LISTS:
        return ()
    if ty.kind == "record":
        return Record(ty, tuple(simplest(program, part) for part in program.fields(ty).values()))
    if ty.kind in ("union", "result"):
        cases = program.variants(ty)
        label = next((name for name, payload in cases.items() if payload is None), next(iter(cases)))
        return Case(ty, label, None if cases[label] is None else simplest(program, cases[label]))
    return {"bool": False, "real": 0.0}.get(ty.kind, UNIT)


def smaller(value):
    """Integers nearer to zero, the largest steps first."""
    if value < 0:
        yield -value
    step = value
    while step:
        yield value - step
        step = int(step / 2) if abs(step) < 2**52 else (abs(step) // 2) * (1 if step > 0 else -1)


def simpler_reals(value):
    yield from (0.0, 1.0, abs(value))
    if not math.isfinite(value):
        yield from (1e308, -1e308)
        return
    sign = math.copysign(1.0, value)
    for power in range(max(math.frexp(value)[1] * 301 // 1000 + 1, 0)):
        yield sign * float(f"1e{power}")
    yield float(int(value))
    if abs(value) < 2**53:
        yield from map(float, smaller(int(value)))
    yield from (float(f"{value:.{digits}g}") for digits in (1, 2, 3, 6))


def cuts(size):
    """Ranges to remove from a list, the longest first."""
    width = size
    while width:
        for start in range(size - width, -1, -max(1, width)):
            yield start, start + width
        if size % width and width != size:
            yield 0, width
        width //= 2


def simpler(program, fn, values):
    """Suggest simpler inputs. The caller checks each one against the contract and the rank."""
    spots = list(places(program, fn.params, values))
    lists = [(path, value) for path, value, ty in spots if ty.kind in ("bytes", "byte_vec", *LISTS)]
    numbers = [(path, value) for path, value, ty in spots if ty.kind == "int"]
    kinds = {path: ty for path, _, ty in spots}
    # Whole parts
    for path, value, ty in spots:
        if ty.kind in ("record", "union", "result"):
            yield replace(values, path, simplest(program, ty))
        if ty.kind in ("union", "result"):
            for label, payload in program.variants(ty).items():
                if label != value.label:
                    yield replace(values, path, Case(ty, label, None if payload is None else simplest(program, payload)))
            for _, part, inner in children(program, value, ty):
                if inner == ty:
                    yield replace(values, path, part)
    # Items of a list, alone or together with whatever has to change along with them
    for path, value in lists:
        twins = []
        for other, item in lists:
            # Leave out a list that holds this one or lies inside another twin.
            if len(item) == len(value) and all(other[:len(near)] != near and near[:len(other)] != other
                                               for near in (path, *(twin for twin, _ in twins))):
                twins.append((other, item))
        free = [(spot, number) for spot, number in numbers
                if spot[:len(path)] != path and all(spot[:len(other)] != other for other, _ in twins)]

        def follow(changed, width):
            """Lower the numbers outside these lists that could be a length or a position in them."""
            yield changed
            lengths = [spot for spot, number in free if number == len(value)]
            if len(lengths) > 1:
                lowered = changed
                for spot in lengths:
                    lowered = replace(lowered, spot, len(value) - width)
                yield lowered
            for spot, number in free:
                if number >= width:
                    yield replace(changed, spot, number - width)

        for lo, hi in cuts(len(value)):
            shorter = replace(values, path, value[:lo] + value[hi:])
            yield from follow(shorter, hi - lo)
            if twins:
                for other, item in twins:
                    shorter = replace(shorter, other, item[:lo] + item[hi:])
                yield from follow(shorter, hi - lo)
        # Lists that belong to a product, such as a grid of w*h cells, lose several items for one step of a number.
        for spot, number in free if 0 < len(value) <= 256 else ():
            if number > 1:
                for width in range(1, len(value)):
                    yield replace(replace(values, path, value[:-width]), spot, number - 1)
        # A text can hold its own length.
        if isinstance(value, bytes) and len(value) <= 256:
            for at, byte in enumerate(value[:4]):
                for lo, hi in cuts(len(value)):
                    if at < lo and byte >= hi - lo:
                        yield replace(values, path, value[:at] + bytes([byte - (hi - lo)]) + value[at+1:lo] + value[hi:])
        # The items that matter can be at different positions in lists of the same length.
        for other, item in twins if len(value) <= 8 else ():
            for i, j in product(range(len(value)), repeat=2):
                if i != j:
                    shorter = replace(values, path, value[:i] + value[i+1:])
                    yield from follow(replace(shorter, other, item[:j] + item[j+1:]), 1)
    # Runs of items that could all be as simple as possible
    for path, value in lists:
        plain = ORDER[:1] if isinstance(value, bytes) else (simplest(program, kinds[path].args[0]),)
        for lo, hi in cuts(len(value)):
            if hi - lo > 1:
                yield replace(values, path, value[:lo] + plain * (hi - lo) + value[hi:])
    # Numbers, alone, together with equal ones, and in pairs
    for path, value in numbers:
        for new in smaller(value):
            yield replace(values, path, new)
        if value > 0:
            # Code that masks bits may only need one of them.
            yield replace(values, path, value & -value)
            yield replace(values, path, value - (1 << value.bit_length() - 1))
    for shared in {value for _, value in numbers}:
        same = [path for path, value in numbers if value == shared]
        for new in smaller(shared) if len(same) > 1 else ():
            changed = values
            for path in same:
                changed = replace(changed, path, new)
            yield changed
    halved = values
    for path, value in numbers:
        halved = replace(halved, path, value // 2 if value > 0 else -(-value // 2))
    # Numbers that add up often still do when all of them are half as large.
    yield halved
    for path, value in numbers[:24]:
        for other, second in numbers[:24]:
            # One number can be a multiple of the other.
            if path != other and value > 1 and second and second % value == 0:
                for new in smaller(value):
                    yield replace(replace(values, path, new), other, second // value * new)
    for i, (path, value) in enumerate(numbers[:24]):
        for other, second in numbers[i+1:24]:
            for new in smaller(value):
                if value > 0 and (second >= value - new):
                    yield replace(replace(values, path, new), other, second - (value - new))
                yield replace(replace(values, path, new), other, second + (value - new))
    for path, value, ty in spots:
        if ty.kind == "bool" and value:
            yield replace(values, path, False)
        elif ty.kind == "real":
            for new in simpler_reals(value):
                yield replace(values, path, new)
        elif ty.kind in ("bytes", "byte_vec"):
            same = [other for other, item in lists if item == value and type(item) is bytes]
            for i, byte in enumerate(value):
                for place in smaller(RANK[byte]):
                    changed = value[:i] + ORDER[place:place+1] + value[i+1:]
                    yield replace(values, path, changed)
                    if len(same) > 1:
                        together = values
                        for other in same:
                            together = replace(together, other, changed)
                        yield together
            for byte in set(value):
                for place in smaller(RANK[byte]) if value.count(byte) > 1 else ():
                    yield replace(values, path, value.replace(bytes([byte]), ORDER[place:place+1]))
        elif ty.kind in LISTS and len(value) > 1:
            ordered = tuple(sorted(value, key=lambda item: measure(program, item, ty.args[0])[1]))
            yield replace(values, path, ordered)
            for i in range(len(value) - 1):
                yield replace(values, path, value[:i] + (value[i+1], value[i]) + value[i+2:])

