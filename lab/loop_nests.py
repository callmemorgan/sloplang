"""Find what each loop of a nest preserves, for all of them together.

An inner loop needs the bounds that the outer one keeps, and the outer one
needs whatever the inner one found out. So guess facts about every loop,
assume them all, and drop those that do not follow until the rest support
each other. To see which machine local holds which source local, run both the
linked code and the source on the same small inputs and line up their loops.

As in wasm_loops, nothing here is evidence. The checker proves each fact again
on entry to its loop and on every path back.
"""

from contextlib import suppress
from dataclasses import dataclass, field, replace
from itertools import islice
from random import Random

from . import (address_ranges, bit_logic, byte_logic, evaluate, integer_kernel as kernel, loop_samples, machine_words,
               wasm_loops)
from .induction import PROOF_ONLY


RUNS = 32
ALIKE = 4          # Runs to keep in which each loop goes around about as often.
TRIES = 3000       # Inputs to consider,
FOLLOWED = 120     # and those to run.
TURNS = 80         # Follow an inner loop this far before giving up on a run.
STATES = 60        # The most states to test a guess against.
STEPS = 20_000     # For one run of the source.
PICKS = 3          # Machine expressions to try for one source local.
MAX_GUESSES = 96   # For each loop.
MAX_QUESTIONS = 2000


class Spent(Exception):
    """The search has used up its budget."""


class Record(evaluate.Run):
    """A run of the source that keeps the scalar locals whenever a loop decides whether to go on."""

    def __init__(self, program, frames):
        super().__init__(program, STEPS)
        self.frames = frames
        self.path = ()
        self.active = []
        self.loops = {}

    def invoke(self, fn, env, call=None):
        before = self.path
        if self.active:
            self.path += (id(call),)
        self.active.append((self.frames.get(self.path), env))
        try:
            return super().invoke(fn, env, call)
        finally:
            self.active.pop()
            self.path = before

    def head(self, node, env, turn, more):
        names = {(frame, name): value for frame, env in self.active for name, value in env.items()
                 if type(value) in (int, bool)}
        entries = self.loops.setdefault((self.frames.get(self.path), id(node)), [])
        if turn == 0:
            entries.append([])
        entries[-1].append((more, names))


class Bytes(dict):
    """A memory that repeats a few bytes for ever."""

    def __init__(self, items):
        super().__init__(enumerate(items))

    def get(self, address, default=0):
        return self[address % len(self)]


@dataclass
class Ready:
    """A loop's guards and states, prepared for many evaluations."""

    entry: object
    first: list
    names: list
    steps: list
    inner: list

    @classmethod
    def of(cls, ops, loop):
        def ask(term):
            return loop_samples.Question(ops, term)

        order = sorted(loop.changed)
        return cls(ask(loop.entry), [ask(loop.start[i][1]) for i in order],
                   [loop_samples.name(ops, loop.head[i][1]) for i in order],
                   [(ask(guard), [ask(state[i][1]) for i in order]) for guard, state in loop.edges],
                   [(inner, cls.of(ops, inner)) for inner in loop.inner])


def follow(loop, ready, state, log):
    """Run a loop to its end. Later code sees the locals as its last iteration found them."""
    values, turns, ends = ready.first, [], []
    log.append((loop, turns, ends))
    for _ in range(TURNS):
        words = dict(zip(ready.names, [question.value(state) for question in values]))
        state = loop_samples.State({**state.words, **words}, state.cells, state.points)
        turns.append(state)
        for inner, prepared in ready.inner:
            state = loop_samples.State({**dict.fromkeys(prepared.names, 0), **state.words}, state.cells, state.points)
            if prepared.entry.value(state) is True:
                state = follow(inner, prepared, state, log)
        ends.append(state)
        values = next((after for guard, after in ready.steps if guard.value(state) is True), None)
        if values is None:
            return state
    raise kernel.Unsupported("a run takes too long")


def numbers(proof):
    """Constants in the source. An input often has to match one before anything happens."""
    program, found = proof.spec.program, set()
    todo, seen = [proof.spec.exports[proof.name].symbol], set()
    while todo:
        if (symbol := todo.pop()) not in seen:
            seen.add(symbol)
            for node in wasm_loops.preorder_all(program.functions[symbol].node):
                if node.kind == "number":
                    found.add(int(node.args[0].text))
                elif node.kind == "string":
                    found.update(byte_logic.decode_literal(node.args[0].text))
                elif node.kind == "NAME" and node.text in program.functions:
                    todo.append(node.text)
    return sorted(found)


def inputs(proof, rng, constants):
    """Slices that are often long enough for a few rows, over few or many distinct bytes."""
    ops = proof.ops
    likely = [n for n in constants if n < 256] or [0]
    kind = rng.random()
    if kind < .5:
        letters = [rng.choice(likely) for _ in range(rng.choice((1, 2, 3, 4)))]
    elif kind < .75:
        letters = [*rng.sample(loop_samples.BYTES, rng.choice((1, 2, 3))),
                   *(max(0, min(255, rng.choice(likely)+rng.choice((-1, 0, 1)))) for _ in range(2))]
    else:
        letters = rng.sample(range(256), 16)
    cells = [rng.choice(letters) for _ in range(rng.choice((16, 61, 256)))]
    if rng.random() < .3:
        cells.sort(reverse=rng.random() < .2)
    words, places = {}, []
    lengths = [0, 1, 2, 3, 4, 5, 7, 9, 12]
    long = [n*k for n in constants for k in (1, 1, 2, 3) if 3 < n*k <= 4096]
    for start, length in proof.regions:
        place = rng.choice((0, 1, 3, 16)), rng.choice(long if long and rng.random() < .3 else lengths)
        places.extend(place)
        words[loop_samples.name(ops, start)], words[loop_samples.name(ops, length)] = place
    for word, bits in proof.parts:
        if (key := loop_samples.name(ops, word)) not in words:
            top = (1 << bits)-1
            rows = [place//n for place in places for n in constants if n > 1]
            near = rng.choice((0, 1, 2, 3, 5, top, *letters, *places, sum(places[:2]), *rows))
            words[key] = 1 if proof.regions and word is proof.pages else min(near, top)
    return loop_samples.State(words, {loop_samples.name(ops, proof.memory): Bytes(cells)}, tuple(range(-1, 17)))


@dataclass
class Trip:
    """One input, with what each loop of the linked code and of the source did."""

    kept: bool
    linked: list
    source: dict | None


def trips(proof, loop, known):
    """Run the linked nest and the source function on the same inputs."""
    ops, rng, found, shapes, followed = proof.ops, Random(0), [], {}, {True: 0, False: 0}
    earlier = [*proof.passed, loop]
    with suppress(*loop_samples.UNREADABLE):
        arguments = loop_samples.Question(ops, ops.And(*proof.arguments))
        prepared = [Ready.of(ops, item) for item in earlier]
        promised = None if proof.promised is None else loop_samples.Question(ops, proof.promised)
        constants = numbers(proof)
        for _ in range(TRIES):
            if len(found) >= RUNS or followed[True] >= FOLLOWED:
                break
            state, log = inputs(proof, rng, constants), []
            if arguments.value(state) is not True:
                continue
            kept = promised is None or promised.value(state) is True
            if not kept and followed[False] >= FOLLOWED//4:
                continue
            whole = False
            with suppress(kernel.Unsupported):
                for item, ready in zip(earlier, prepared):
                    state = loop_samples.State({**dict.fromkeys(ready.names, 0), **state.words}, state.cells, state.points)
                    if ready.entry.value(state) is True:
                        state = follow(item, ready, state, log)
                whole = True
            if not any(item is loop for item, *_ in log):
                continue
            followed[kept] += 1
            shape = kept, frozenset((item.at, min(len(turns), 3)) for item, turns, _ in log)
            shapes[shape] = shapes.get(shape, 0)+1
            if shapes[shape] <= ALIKE:
                found.append(Trip(kept, log, sources(proof, known, state) if kept and whole else None))
    return found


def sources(proof, known, state):
    fn, env = proof.spec.exports[proof.name], {}
    for name, value in proof.inputs.items():
        def read(term):
            return loop_samples.Question(proof.ops, term).value(state)
        if hasattr(value, "length"):
            start, length = read(value.start), read(value.length)
            env[name] = evaluate.Cells("u8", [state.cells[loop_samples.name(proof.ops, proof.memory)].get(start+i) for i in range(length)])
        else:
            env[name] = read(value)
    record = Record(proof.spec.program, known.frames)
    with suppress(evaluate.Stopped, evaluate.Unsupported), evaluate.limits():
        record.invoke(fn, env)
        return record.loops
    return None


def matched(trips, position, key, skipped=0):
    """Pair up the iterations of a linked loop with those of a source loop, if enough runs agree on their number."""
    pairs, same, total = [], 0, 0
    for trip in trips:
        if trip.source is None:
            continue
        linked = [(loop, turns) for loop, turns, _ in trip.linked if loop.at == position]
        rounds = [entry[skipped:] for entry in trip.source.get(key, []) if len(entry) > skipped]
        if len(linked) != len(rounds):
            # A test before the loop can skip it.
            rounds = [entry for entry in rounds if entry[0][0]]
        total += bool(linked or rounds)
        # The last test can come before or after the code goes back to the start.
        if linked and len(linked) == len(rounds) and all(
                sum(more for more, _ in entry) <= len(turns) <= len(entry) for (_, turns), entry in zip(linked, rounds)):
            same += 1
            pairs += [(loop, turns[0], state, names) for (loop, turns), entry in zip(linked, rounds)
                      for state, (_, names) in zip(turns, entry)]
    return pairs if same*2 >= total else []


def fits(proof, loop, near, ty, pairs, key):
    """Machine expressions that agreed with a source local in every iteration of every run.

    Each is a function of the loop and its state, because one position in the
    code can stand for several loops, one for each path that leads there.
    """
    ops, spec = proof.ops, proof.spec
    if any(key not in names for *_, names in pairs):
        return
    want = [names[key] for *_, names in pairs]
    asked = {}

    def column(term, first=False):
        """What an expression about a loop was in each iteration."""
        for inside in {id(pair[0]): pair[0] for pair in pairs}.values():
            asked[id(inside)] = loop_samples.Question(ops, term(inside))
        return [asked[id(inside)].value(entry if first else state) for inside, entry, state, _ in pairs]

    def always(loop, state):
        return ops.BoolVal(want[0]) if type(want[0]) is bool else ops.IntVal(want[0])

    atoms, bases = [], [(None, [0]*len(want))]
    with suppress(*loop_samples.UNREADABLE):
        for i in sorted(loop.changed):
            row = column(lambda loop: loop.head[i][1])
            atoms.append((lambda loop, state, i=i: state[i][1], row))
            if ty in spec.program.bounds and spec.width(ty) < loop.head[i][0]:
                narrow = column(lambda loop: spec.decode(loop.head[i][1], ty))
                if narrow != row:
                    atoms.append((lambda loop, state, i=i: spec.decode(state[i][1], ty), narrow))
        for i in sorted(loop.changed):
            if not ops.is_int_value(loop.start[i][1]):
                atoms.append((lambda loop, state, i=i: loop.start[i][1], column(lambda loop: loop.head[i][1], True)))
        for i, (_, word) in enumerate(loop.start[:-1]) if loop.outer is not None else ():
            # What the outer loop worked out just before this one.
            if i not in loop.changed and word is not loop.outer.head[i][1] and not ops.is_int_value(word):
                atoms.append((lambda loop, state=None, i=i: loop.start[i][1], column(lambda loop: loop.start[i][1])))
        above, outer = 1, loop.outer
        while outer is not None:
            for i in sorted(outer.changed):
                def around(loop, state=None, i=i, above=above):
                    for _ in range(above):
                        loop = loop.outer
                    return loop.head[i][1]
                atoms.append((around, column(around)))
            above, outer = above+1, outer.outer
        for low, length in near:
            for term in (low, length, low+length):
                bases.append((lambda loop, state=None, term=term: term, column(lambda loop: term)))
    if type(want[0]) is bool:
        for build, row in atoms:
            if [n != 0 for n in row] == want:
                yield lambda loop, state, build=build: build(loop, state) != 0
            elif [n == 0 for n in row] == want:
                yield lambda loop, state, build=build: build(loop, state) == 0
            elif [n % 2 != 0 for n in row] == want:
                yield lambda loop, state, build=build: build(loop, state) % 2 != 0
        if len({*want}) == 1:
            yield always
        return
    lookup, fixed = {}, len(bases)
    for k, (build, row) in enumerate([*bases, *atoms]):
        lookup.setdefault(tuple(n-row[0] for n in row), (k < fixed, build, row[0]))
    found = []
    for sign, other in ((1, 1), (1, -1), (-1, 1)):
        for build, row in atoms:
            if len({*row}) == 1 and row != want:
                continue
            # The local equals sign*atom + other*base + a constant.
            rest = [n-sign*m for n, m in zip(want, row)]
            outside, base, at = lookup.get(tuple(other*(n-rest[0]) for n in rest), (False, None, None))
            if at is None or base is None and other < 0 or sign < 0 and not outside:
                continue

            def reading(loop, state, build=build, base=base, gap=rest[0]-other*at, sign=sign, other=other):
                value = build(loop, state)
                if base is not None:
                    far = base(loop, state)
                    value = far-value if sign < 0 else value+far if other > 0 else value-far
                elif sign < 0:
                    value = -value
                return value if gap == 0 else value+gap
            found.append((base is not None, reading))
    for _, reading in sorted(found, key=lambda item: item[0]):
        yield reading
    if len({*want}) == 1:
        yield always


def steady(proof, loop, runs, near, shy=False):
    """What the counters of a loop did in every run: how they move together and which limits they reach.

    Each fact can come with weaker ones to fall back on. Everything is measured
    against as few counters as possible. An index stays far from any wrap, but an
    address can reach the end of memory. A shy search leaves addresses for last.
    """
    ops, rows = proof.ops, [(run.states[0], state) for run in runs for state in run.states]
    limits, leaders = [], []
    if not rows:
        return

    def limit(term):
        if not ops.is_int_value(term):
            with suppress(*loop_samples.UNREADABLE):
                question = loop_samples.Question(ops, term)
                limits.append((lambda state: term, [question.value(state) for _, state in rows]))

    def falls(i):
        """Whether a counter runs down from zero, so that it wraps on its first step."""
        name = loop_samples.name(ops, loop.head[i][1])
        return is_zero(ops, loop.start[i][1]) and any(state.words[name] >> loop.head[i][0]-1 for _, state in rows)

    def order(i):
        kind = 1+shy if not ops.is_int_value(loop.start[i][1]) else 2-shy if falls(i) else 0
        name = loop_samples.name(ops, loop.head[i][1])
        return kind, min((abs(state.words[name]-entry.words[name]) or 1 << 64 for entry, state in rows))

    for low, length in near:
        for term in (low, length, low+length):
            limit(term)
    outer = loop.outer
    while outer is not None:
        for i in outer.carried:
            word = outer.head[i][1]
            limit(word)
            for _, length in near:
                limit(length-word)
        outer = outer.outer
    for i, (_, word) in enumerate(loop.start[:-1]):
        if i not in loop.changed:
            limit(word)
    for i in loop.order:
        # The loop can set a flag without ever reading it.
        name = loop_samples.name(ops, loop.head[i][1])
        if i not in loop.carried and {state.words[name] for _, state in rows} == {0, 1}:
            yield lambda state, i=i: state[i][1] <= 1,
    for i in sorted(loop.carried, key=order):
        name, whole = loop_samples.name(ops, loop.head[i][1]), 1 << loop.head[i][0]
        now = [state.words[name] for _, state in rows]
        moved = [state.words[name]-entry.words[name] for entry, state in rows]
        if not any(moved):
            yield lambda state, i=i: state[i][1] == loop.start[i][1],
            continue
        if {*now} <= {0, 1}:
            yield lambda state, i=i: state[i][1] <= 1,
            continue

        def value(state, i=i):
            return state[i][1]

        links = (tuple(link(ops, loop, moved, value, *leader, whole)) for leader in leaders)
        if linked := next(filter(None, links), None):
            yield linked
            if max(moved) <= 0:
                # The weakest of these claims allows for a wrap. This says that the count never had one.
                yield lambda state, i=i: state[i][1] <= loop.start[i][1],
            continue
        # A count of rows can come after a count of bytes that takes larger steps.
        links = (tuple(link(ops, loop, *leader, moved, value, whole)) for leader in leaders)
        yield from islice(filter(None, links), 1)
        if shy and falls(i):
            now = moved = [-n % whole for n in now]

            def value(state, i=i, whole=whole):
                return ops.If(state[i][1] == 0, 0, whole-state[i][1])
        steps = [b-a for (one, _), (two, _), a, b in zip(rows, rows[1:], now, now[1:]) if one is two]
        step = max(map(abs, steps), default=0)
        if min(moved) >= 0:
            yield lambda state, value=value: value(loop.start) <= value(state),
        if max(moved) <= 0:
            yield lambda state, value=value: value(state) <= value(loop.start),
        if max(now) <= 255 and len({*steps}) > 1:
            yield lambda state, value=value: value(state) <= 255,
        for term, column in limits:
            gaps = [n-m for n, m in zip(column, now)]
            if 0 <= min(gaps) <= step:
                below = [lambda state, value=value, term=term: value(state) < term(state),
                         lambda state, value=value, term=term: value(state) <= term(state)]
                yield tuple(below[min(gaps) == 0:])
            if -step <= max(gaps) <= 0:
                yield lambda state, value=value, term=term: term(state) <= value(state),
        leaders.append((moved, value))
        # The next counters can run into this one.
        limits.append((value, now))


def is_zero(ops, term):
    return ops.is_int_value(term) and term.as_long() == 0


def link(ops, loop, moved, value, other, leader, whole):
    """A local that always moves a fixed number of times as far as a leading counter. The strongest claim comes first."""
    first, near = value(loop.start), [(m, n) for m, n in zip(moved, other) if n]
    if not near:
        return
    step = min((n for _, n in near), key=abs)
    ratio, rest = divmod((next(m for m, n in near if n == step)+whole//2) % whole - whole//2, step)
    if rest or not ratio or any((m-ratio*n) % whole for m, n in zip(moved, other)):
        return

    def gone(state):
        distance = leader(state)-leader(loop.start)
        return distance if ratio == 1 else ratio*distance

    if all(m == ratio*n for m, n in zip(moved, other)):
        yield lambda state: value(state)-first == gone(state)
    elif is_zero(ops, first) and ratio < 0:
        # This one runs down from zero, so it wraps on its first step.
        yield lambda state: value(state) == ops.If(leader(state) == leader(loop.start), 0, whole+gone(state))
    # An address one past the end of a full memory wraps to zero. This allows for that.
    yield lambda state: value(state) == (first+gone(state)) % whole


def locate(proof, trips, known, near, loops):
    """For each linked loop, the source loop that it came from and the places of its locals."""
    found = {}
    for loop in loops:
        if loop.at in found:
            continue
        best = None
        for part in known.loops:
            # The compiler can move the first iteration out of the loop.
            pairs = matched(trips, loop.at, part.key) or matched(trips, loop.at, part.key, 1)
            if not pairs:
                continue
            choices = {}
            names = dict.fromkeys(name for claim in (*part.facts, *part.measures) for name in claim.used)
            todo = [*names]
            for name in todo:
                if name in known.given:
                    todo.extend(other for other in known.given[name].used if other not in todo)
            for name in reversed(dict.fromkeys(todo)):
                picks = [*islice(fits(proof, loop, near, known.types.get(name), pairs, name), PICKS)]
                if (given := known.given.get(name)) is not None and all(choices.get(other) for other in given.used):
                    env = {other: choices[other][0] for other in given.used}
                    picks.append(lambda loop, state, given=given, env=env: given.build(
                        {other: pick(loop, state) for other, pick in env.items()}))
                choices[name] = picks
            score = sum(bool(choices[name]) for name in names)/max(1, len(names)), len(pairs)
            if best is None or score > best[0]:
                best = score, part, choices
        found[loop.at] = best and best[1:]
    return found


class Counted:
    """Note each sum that could pass 2**32 and each pair of words that could be flags, without deciding anything."""

    def __init__(self):
        self.words = []
        self.sums = []

    def word(self, proof, bits):
        self.words.append(proof.arbitrary(bits))
        return self.words[-1]

    def unwrapped(self, proof, word, guard, otherwise):
        total = machine_words.unwrapped(proof.ops, proof.simplify(word), 32)
        self.sums.append(None if total is None else (guard, total))
        return otherwise

    def flags(self, proof, both, x, y, guard):
        ops = proof.ops
        self.sums.append((guard, ops.If(small(ops, x, y), 0, 1 << 32)))
        # Small runs cannot follow the bit operations of the solver.
        return ops.If(small(ops, x, y), flag(ops, both, x, y),
                      bit_logic.Words(ops).expand("&" if both else "|", x, y, 0, (1 << 32)-1))


class Hoped(Counted):
    """Follow the same instructions, but leave out the wraps that no run needed.

    Bounds on a sum are easier to use than a remainder. Each path that relies
    on one has to show that it holds there.
    """

    def __init__(self, counted, turns):
        super().__init__()
        self.words = counted.words[::-1]
        self.turns = turns[::-1]
        self.found = {}

    def word(self, proof, bits):
        return self.words.pop()

    def unwrapped(self, proof, word, guard, otherwise):
        turns = self.turns.pop()
        if turns is None or (total := machine_words.unwrapped(proof.ops, proof.simplify(word), 32)) is None:
            return otherwise
        value = proof.simplify(total-(turns << 32) if turns else total)
        return self.hope(proof.ops, value, proof.ops.And(0 <= value, value < 1 << 32))

    def flags(self, proof, both, x, y, guard):
        ops = proof.ops
        if self.turns.pop() != 0:
            return None
        value = ops.simplify(flag(ops, both, x, y))
        return self.hope(ops, value, small(ops, x, y))

    def hope(self, ops, value, claim):
        self.found[address_ranges.identity(ops, value)] = value, claim
        return value

    def within(self, ops, terms):
        """What a path takes for granted."""
        values = {}
        for term in terms if self.found else ():
            for part in address_ranges.visit(ops, term):
                if (key := address_ranges.identity(ops, part)) in self.found and not ops.is_int_value(part):
                    values[key] = self.found[key][1]
        return [*values.values()]


def small(ops, *words):
    return ops.And(*(part for word in words for part in (0 <= word, word <= 1)))


def flag(ops, both, x, y):
    return ops.If((ops.And if both else ops.Or)(x != 0, y != 0), 1, 0)


@dataclass(eq=False)
class Way:
    """A path into a loop, or back to its start."""

    guard: object
    state: list
    hopes: list = field(default_factory=list)
    plain: object = None  # The same path without them.


class Search:
    """Facts about every loop of a nest, each kept only while the others support it."""

    def __init__(self, proof, loops):
        self.proof = proof
        self.loops = loops
        self.facts = {id(loop): [] for loop in loops}
        self.left = MAX_QUESTIONS
        self.settled = {}

    def ask(self, guard, claim, ranges=()):
        self.left -= 1
        if self.left < 0:
            raise Spent
        return self.proof.entails(guard, claim, ranges)

    def assumed(self, loop, guard, inclusive=True):
        """Facts about this loop, those around it and those that ran before it."""
        ops = self.proof.ops
        def parts(claim):
            return {address_ranges.identity(ops, part) for part in machine_words.conjuncts(ops, claim)}

        path = parts(guard)
        for other in self.loops:
            if other is loop and not inclusive:
                return
            inside = any(parts(entry) <= path for entry in other.entries)
            for fact in self.facts[id(other)]:
                yield other, fact, fact.now if inside else ops.Implies(other.into.guard, fact.now)

    def follows(self, loop, guard, claim, own=None, *, entering=False, without=None):
        """Whether the facts so far imply a claim on this path. Remember what that took."""
        ops = self.proof.ops
        facts = [row for row in self.assumed(loop, guard, not entering) if row[1] is not without]
        if without is not None:
            # An inner loop may only know this from here.
            facts = [row for row in facts if row[0] not in loop.inside()]
        key = id(own), id(guard)
        if without is None and own is not None and key in self.settled:
            if self.settled[key] <= {id(fact) for _, fact, _ in facts}:
                return True
        plain = [row for row in facts if not row[1].ranged]
        ranges = [row for row in facts if row[1].ranged]
        close = plain
        if own is not None:
            close = [row for row in plain if row[0] is not loop or row[1].words <= own.words or row[1].equation]
        for some in ([close, plain] if len(close) < len(plain) else [plain]):
            more = ranges if own is None or own.ranged else []
            path, ranged = ops.And(guard, *(now for _, _, now in some)), [now for _, _, now in more]
            parts = self.proof.pieces(claim)
            # Each part of a claim about ranges usually follows from what it said before.
            before = self.proof.pieces(own.now) if own is not None and own.ranged and not entering else ()
            if len(parts) == 1 or len(before) != len(parts):
                before = [None]*len(parts)
            if all(was is not None and self.ask(path, part, [was]) or self.ask(path, part, ranged)
                   for part, was in zip(parts, before)):
                if without is None and own is not None:
                    self.settled[key] = {id(fact) for _, fact, _ in (*some, *more)}
                return True
        return False

    def settle(self, guesses):
        """Assume all of these and keep the largest set that survives entry and every path back."""
        # Claims about ranges take the most work. By then the others are certain.
        for ranged in (False, True):
            new = {id(fact) for facts in guesses.values() for fact in facts if fact.ranged == ranged}
            for loop in self.loops:
                self.facts[id(loop)] = [*self.facts[id(loop)], *(fact for fact in guesses[id(loop)] if id(fact) in new)]
            while new and not all([self.pruned(loop, new) for loop in self.loops]):
                pass

    def pruned(self, loop, new):
        """Drop what no longer follows. Return whether everything did."""
        ways = [loop.into, *loop.ways]
        for k, way in enumerate(ways):
            if any(not self.follows(loop, way.guard, hope.now, hope, entering=k == 0) for hope in way.hopes):
                ways[k] = way.plain
        loop.into, *loop.ways = ways
        facts, kept = self.facts[id(loop)], []
        for fact in facts:
            if id(fact) not in new or all(self.follows(loop, way.guard, fact.at(way.state), fact, entering=k == 0)
                                          for k, way in enumerate(ways)):
                kept.append(fact)
            elif fact.instead is not None:
                kept.append(fact.instead)
                new.add(id(fact.instead))
        self.facts[id(loop)] = kept
        return all(a is b for a, b in zip(facts, kept)) and len(kept) == len(facts)

    def trim(self, loop):
        """Leave out whatever the other facts already say."""
        for fact in reversed(self.facts[id(loop)].copy()):
            if self.follows(loop, loop.into.guard, fact.now, without=fact):
                self.facts[id(loop)] = [other for other in self.facts[id(loop)] if other is not fact]


def ways(proof, trial, known, explore):
    """Find every path into and around the loops of a nest, and run them on small inputs."""
    ops, counted = proof.ops, Counted()
    explore(wasm_loops.Trial(proof, trial, trial.entry, wraps=counted), trial, trial.head.copy())
    loops = [trial, *trial.inside()]
    runs = trips(proof, trial, known)
    ends = thin([state for trip in runs for *_, ends in trip.linked for state in ends], 4*STATES)
    hoped = Hoped(counted, [turns(ops, ends, item) for item in counted.sums])
    again = replace(trial, edges=[], inner=[])
    try:
        explore(wasm_loops.Trial(proof, again, trial.entry, wraps=hoped), again, trial.head.copy())
    except IndexError:
        # Different paths can ask about different sums. Use only the complete pass.
        others = loops
    else:
        others = [again, *again.inside()]
    if [len(loop.edges) for loop in loops] != [len(loop.edges) for loop in others]:
        others = loops  # A shorter sum settled some branch, so the two no longer line up.
    entry = proof.simplify(trial.entry)

    def way(loop, guard, state, hopeful):
        terms = [guard, *(state[i][1] for i in loop.order)]
        hopes = [wasm_loops.noted(ops, lambda _, hope=hope: hope, loop.start, loop.head) for hope in
                 (hoped.within(ops, terms) if hopeful else ())]
        # Everything here happens after the outermost loop has started.
        return Way(proof.simplify(ops.And(entry, guard)), [
            (bits, proof.simplify(word)) if i in loop.changed else loop.head[i] for i, (bits, word) in enumerate(state)], hopes)

    for loop, other in zip(loops, others):
        paths = [*zip([(loop.entry, loop.start), *loop.edges], [(other.entry, other.start), *other.edges])]
        loop.into, *loop.ways = [replace(way(loop, *new, others is not loops), plain=way(loop, *old, False)) for old, new in paths]
        if loop is trial:
            loop.into = Way(entry, [(bits, proof.exact(word, entry)) if i in loop.changed else loop.start[i]
                                    for i, (bits, word) in enumerate(loop.start)])
        loop.entries = [part.guard for part in (loop.into, loop.into.plain) if part is not None]
        loop.start = loop.into.state
    return loops, runs


def turns(ops, states, item):
    """How often a sum went around 2**32, if every run that got there agrees."""
    if item is None:
        return None
    with suppress(*loop_samples.UNREADABLE):
        guard, total = (loop_samples.Question(ops, term) for term in item)
        found = {total.value(state) >> 32 for state in states if guard.value(state) is True}
        return found.pop() if len(found) == 1 else None
    return None


def thin(items, limit):
    return items[::max(1, len(items)//limit)]


def depth(program, symbol):
    """How many loops of the source run inside each other at most, also through helpers."""
    # Look at each helper once. There can be far more chains of calls than helpers.
    around, known, todo = {}, {}, [symbol]
    while todo:
        name = todo[-1]
        if name in around:
            todo.pop()
            # A recursive call adds nothing.
            known.setdefault(name, max(loops + known.get(called, 0) for called, loops in around[name].items()))
        else:
            around[name] = calls(program, program.functions[name].body)
            todo.extend(called for called in around[name] if called is not None and called not in around)
    return known[symbol]


def calls(program, body):
    """How many loops surround each call to a helper at most, and with the name None any part at all."""
    found, todo = {None: 0}, [(body, 0)]
    while todo:
        node, loops = todo.pop()
        loops += node.kind in ("loop", "range_loop")
        name = node.args[0].text if node.kind == "call" else None
        for key in (None, name if name in program.functions else None):
            found[key] = max(found.get(key, 0), loops)
        todo.extend((child, loops) for child in node.args if child.kind not in PROOF_ONLY)
    return found


def search(proof, trial, explore):
    """Settle facts and a measure for each loop of a nest."""
    from .codeproof import fail

    ops = proof.ops
    known = wasm_loops.source(proof, tracked=True)
    near = wasm_loops.places(proof, known)
    loops, runs = ways(proof, trial, known, explore)
    states = {}
    for trip in runs:
        for loop, turns, _ in trip.linked:
            states.setdefault(id(loop), []).append(loop_samples.Run(trip.kept, turns))
    located = locate(proof, runs, known, near, loops)

    def note(loop, guess, *weaker):
        fact = wasm_loops.noted(ops, guess, loop.start, loop.head)
        return replace(fact, instead=note(loop, *weaker)) if weaker else fact

    result = Search(proof, loops)
    for shy in (False, True):
        result.facts, result.settled = {id(loop): [] for loop in loops}, {}
        guesses, later = {}, {}
        for loop in loops:
            loop.runs = states.get(id(loop), [])
            part, choices = located[loop.at] or (wasm_loops.Part(None, [], []), {})

            def translate(claims, loop=loop, choices=choices):
                for claim in claims:
                    if all(choices[name] for name in claim.used):
                        yield lambda state, claim=claim: claim.build(
                            {name: choices[name][0](loop, state) for name in claim.used}),

            every = thin([state for run in loop.runs for state in run.states], STATES)
            options = [*translate(part.facts), *steady(proof, loop, loop.runs, near, shy)]
            guesses[id(loop)] = [note(loop, *guess) for guess in plausible(proof, options, loop, every)]
            if proof.promised is not None:
                fair = thin([state for run in loop.runs if run.kept for state in run.states], STATES)
                later[id(loop)] = [(spelling(ops, fact(loop.head)), note(loop, lambda state, fact=fact: proof.kept(fact(state))))
                                   for fact, in plausible(proof, translate(part.facts), loop, fair)]
            loop.options = [*(measure for measure, in translate(part.measures)),
                            *wasm_loops.readings(proof, loop.carried, loop.start, "usize", near)]
        try:
            result.settle(guesses)
            if later:
                # An invariant can depend on a precondition, such as sorted input.
                certain = {id(loop): {spelling(ops, fact.now) for fact in result.facts[id(loop)]} for loop in loops}
                result.settle({key: [fact for plain, fact in facts if plain not in certain[key]]
                               for key, facts in later.items()})
            for loop in loops:
                result.trim(loop)
                loop.facts = result.facts[id(loop)]
                loop.measure = next((measure for measure in wasm_loops.usable(loop.options, loop.start)
                                     if shrinks(result, loop, measure)), None)
        except Spent:
            fail("code_loop", f"finding out what the loops in {proof.name} preserve takes too much work",
                 function=proof.name)
        if all(loop.measure for loop in loops):
            break
    for loop in loops:
        loop.entry = loop.into.guard
        _, choices = located[loop.at] or (None, {})
        loop.indexes = [picks[0](loop, loop.head) for name, picks in choices.items() if picks and known.types.get(name) == "usize"]
    return trial


def shrinks(result, loop, measure):
    ops = result.proof.ops
    before = measure(loop.head)
    return loop_samples.shrinks(ops, before, loop.runs) and all(
        result.follows(loop, way.guard, ops.And(0 <= measure(way.state), measure(way.state) < before))
        for way in loop.ways)


def spelling(ops, claim):
    """What two equal claims have in common, apart from the names of their bound variables."""
    try:
        return tuple(tuple(loop_samples.Question(ops, part).nodes) for part in machine_words.conjuncts(ops, claim))
    except loop_samples.UNREADABLE:
        return object()


def plausible(proof, guesses, loop, states):
    """The first few guesses that no run contradicts. Each can come with a weaker one to fall back on."""
    found, seen = [], set()
    for guess, *weaker in guesses:
        if not any(wasm_loops.usable([guess], loop.start)):
            continue
        now = guess(loop.head)
        if (key := spelling(proof.ops, now)) in seen:
            continue
        seen.add(key)
        if loop_samples.holds(proof.ops, now, states):
            found.append((guess, *weaker))
            if len(found) == MAX_GUESSES:
                break
    return found
