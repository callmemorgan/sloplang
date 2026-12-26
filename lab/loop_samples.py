"""Run a linked loop on a few small inputs to spot guesses that are wrong.

Nothing here proves a claim. A guess that no run contradicts still needs a
proof, and one that gets lost here only makes the search less complete.
"""

from contextlib import suppress
from dataclasses import dataclass
from functools import reduce
import operator
from itertools import islice
from random import Random

from . import integer_kernel as kernel, replay_terms


RUNS = 12
POOL = 48  # Runs to choose from. The longest ones tell the most.
TRIES = 240
STATES = 16  # Kinds of input to look at before a proof.
ROUNDS = 8
LONGEST = 64  # The longest range to go through from end to end.
BYTES = (0, 1, 32, 97, 127, 128, 255)
LENGTHS = (0, 1, 2, 3, 5, 9, 12)
CELL = "machine_cell"
UNREADABLE = (kernel.Invalid, KeyError, TypeError, ValueError)


class Question:
    """An expression in either term language, prepared once and evaluated often."""

    def __init__(self, ops, term):
        self.run = None
        self.bits = []  # the names of and, or and xor on two words, with a question for each word
        if ops is replay_terms:
            self.nodes = replay_terms.encode_value(term)
            self.root = len(self.nodes)-1
        else:
            from . import integer_terms
            term = self.name_bits(ops, term)
            # Only claims can be encoded, so take a number from one side of a comparison.
            claim = term if ops.is_bool(term) else term <= ops.Int("sample")
            self.nodes, _ = integer_terms.encode([claim], ranges=True)
            self.root = self.nodes[-1][1]
            if claim is not term:
                self.root = self.nodes[self.root][1]
        # Count the enclosing ranges that each part depends on.
        self.depth = []
        for op, *args in self.nodes:
            if op == "bound":
                need = args[0]+1
            elif op in ("int", "bool", "Int", "Bool"):
                need = 0
            elif op == "read":
                need = self.depth[args[1]]
            else:
                need = max((self.depth[i] for i in args), default=0) - (op == "forall")
            self.depth.append(max(0, need))

    def name_bits(self, ops, term):
        """Only Z3 has a term for bits. Give each its own name and work it out separately."""
        kinds = {ops.Z3_OP_BAND: operator.and_, ops.Z3_OP_BOR: operator.or_, ops.Z3_OP_BXOR: operator.xor}
        todo, seen, found = [term], set(), []
        while todo:
            part = todo.pop()
            if part.get_id() in seen or not ops.is_app(part):
                continue
            seen.add(part.get_id())
            if part.decl().kind() != ops.Z3_OP_BV2INT:
                todo.extend(part.children())
                continue
            word = part.arg(0)
            if word.decl().kind() not in kinds or not all(
                    arg.decl().kind() == ops.Z3_OP_INT2BV for arg in word.children()):
                raise kernel.Unsupported("unfamiliar bit operation")
            name = f"machine_bits_{len(found)}"
            found.append((part, ops.Int(name)))
            self.bits.append((name, kinds[word.decl().kind()], (1 << word.size())-1,
                              [Question(ops, arg.arg(0)) for arg in word.children()]))
        return ops.substitute(term, *found) if found else term

    def value(self, state):
        """The value in one state, or None if this cannot tell."""
        if self.bits:
            words = {}
            for name, function, mask, parts in self.bits:
                values = [part.value(state) for part in parts]
                if None in values:
                    return None
                words[name] = reduce(function, (n & mask for n in values))
            state = State({**state.words, **words}, state.cells, state.points)
        if self.run is None:
            self.run = compiled(self.nodes, self.root, self.depth)
        return self.run(state.words, state.cells, state.points)


BETWEEN = {"+": "+", "-": "-", "*": "*", "=": "==", "!=": "!=", "<": "<", "<=": "<=", ">": ">", ">=": ">="}


def compiled(nodes, root, depth):
    """Turn an expression into a Python function, since the search asks for its value in hundreds of states.

    Every part becomes a line, in order. Each range becomes a function of its
    own index and those of the ranges around it. A value of None is unknown.
    """
    lines, open_ = [], [False]*len(nodes)  # whether each part can be unknown

    def reach(start, inside):
        """The parts of an expression, without those of the ranges in it. Inside a range, leave out what its index cannot change."""
        todo, found = [start], set()
        while todo:
            i = todo.pop()
            if i in found or inside and not depth[i]:
                continue
            found.add(i)
            op, *args = nodes[i]
            todo.extend(() if op in ("int", "bool", "Int", "Bool", "bound", "forall") else args[1:] if op == "read" else args)
        return sorted(found)

    def emit(i, indent, binders):
        op, *args = nodes[i]
        a = [f"v{arg}" for arg in args if type(arg) is int]
        unsure = [open_[arg] for arg in args if type(arg) is int and op not in ("int", "bool", "bound")]
        open_[i] = any(unsure)
        if op in ("int", "bool"):
            line = repr(args[0])
        elif op in ("Int", "Bool"):
            line = f"words[{args[0]!r}]"
        elif op == "bound":
            line, open_[i] = f"b[{args[0]}]", True
        elif op == "read":
            line = f"cells[{args[0]!r}].get(v{args[1]}, 0)"
            if open_[args[1]]:
                line = f"None if v{args[1]} is None else {line}"
        elif op == "forall":
            line, open_[i] = f"r{i}({binders})", True
        elif op in BETWEEN and not open_[i]:
            line = f"{a[0]} {BETWEEN[op]} {a[1]}"
        elif op in ("and", "or") and not open_[i]:
            line = f" {op} ".join(a) or str(op == "and")
        elif op == "=>" and not open_[i]:
            line = f"not {a[0]} or {a[1]}"
        elif op in ("not", "neg") and not open_[i]:
            line = f"not {a[0]}" if op == "not" else f"-{a[0]}"
        elif op == "if" and not unsure[0]:
            line = f"{a[1]} if {a[0]} else {a[2]}"
        else:
            line, open_[i] = f"value({op!r}, ({', '.join(a)},))", True
        lines.append(f"{'    '*indent}v{i} = {line}")

    def parts(start, indent, binders, inside, done=()):
        wanted = [i for i in reach(start, inside) if i not in done]
        for i in wanted:
            emit(i, indent, binders)
        return wanted

    # What no index can change comes first, wherever it is.
    everything, todo = set(), [root]
    while todo:
        i = todo.pop()
        if i not in everything:
            everything.add(i)
            op, *args = nodes[i]
            todo.extend(() if op in ("int", "bool", "Int", "Bool", "bound") else args[1:] if op == "read" else args)
    ranges = {i for i in everything if nodes[i][0] == "forall"}

    def write_range(i, indent):
        """A function that goes through a range from end to end, or through the points of a state."""
        pad = "    "*indent
        body = nodes[i][1]
        lines.append(f"{pad}def r{i}(b0):")
        for inner in sorted(j for j in ranges if j != i and depth[j] and j in within(body)):
            write_range(inner, indent+1)
        limits = span(body)
        lines.append(f"{pad}    points = state_points")
        if limits:
            low, high, index = limits
            lines.append(f"{pad}    whole = None")
            lines.append(f"{pad}    b = (None, *b0)")
            for term in (low, high):
                parts(term, indent+1, "b", True)
            lines.append(f"{pad}    low, high = v{low}, v{high}")
            lines.append(f"{pad}    b = (0, *b0)")
            parts(index, indent+1, "b", True)
            lines.append(f"{pad}    if None not in (low, high, v{index}) and high-low <= {LONGEST}:")
            lines.append(f"{pad}        points = whole = range(low-v{index}, high-v{index})")
        else:
            lines.append(f"{pad}    whole = None")
        lines.append(f"{pad}    unsure = whole is None")
        lines.append(f"{pad}    for at in points:")
        lines.append(f"{pad}        b = (at, *b0)")
        done = []
        if nodes[body][0] == "=>":
            done = parts(nodes[body][1], indent+2, "b", True)
            lines.append(f"{pad}        if v{nodes[body][1]} is False: continue")
        parts(body, indent+2, "b", True, done)
        lines.append(f"{pad}        if v{body} is False: return False")
        lines.append(f"{pad}        unsure = unsure or v{body} is None")
        lines.append(f"{pad}    return None if unsure else True")

    def within(start):
        found, todo = set(), [start]
        while todo:
            i = todo.pop()
            if i not in found:
                found.add(i)
                op, *args = nodes[i]
                todo.extend(() if op in ("int", "bool", "Int", "Bool", "bound") else args[1:] if op == "read" else args)
        return found

    def span(body):
        """The first index, the one after the last and the index itself, if a range starts by naming them."""
        implies, guard, *_ = nodes[body]
        both, *limits = nodes[guard] if implies == "=>" else (None,)
        limits = [nodes[i] for i in limits] if both == "and" else ()
        if [op for op, *_ in limits] != ["<=", "<"]:
            return None
        (_, low, index), (_, _, high) = limits
        return low, high, index

    lines.append("def run(words, cells, state_points):")
    for i in sorted(everything):
        if nodes[i][0] == "forall":
            if not depth[i]:
                write_range(i, 1)
                emit(i, 1, "()")
        elif not depth[i]:
            emit(i, 1, "()")
    lines.append(f"    return v{root}")
    scope = {"value": kernel.operation_value}
    exec("\n".join(lines), scope)
    return scope["run"]


@dataclass(frozen=True)
class State:
    """The inputs of a call and the locals of its loop at the start of an iteration."""

    words: dict
    cells: dict  # the bytes of each memory
    points: tuple


class Bytes(dict):
    """The contents of a whole memory, with one byte everywhere except at a few addresses."""

    def __init__(self, default, cells=()):
        super().__init__(cells)
        self.default = default

    def get(self, at, other=None):
        return super().get(at, self.default)


class Pool:
    """States that answer a question with no before anyone tries to prove it.

    A claim cannot follow from some facts if they hold in a state where it
    fails. Searching for such a proof takes longest, since it has to give up.
    """

    def __init__(self, ops):
        self.ops = ops
        self.states = []
        self.answers = {}
        self.mixed = None  # the same states with other bytes in memory, and more that a search found
        self.copied = 0    # how many of these states it has seen

    def tell(self, term):
        """The states in which a claim holds and those in which it fails, as two sets of bits."""
        key = id(term) if self.ops is replay_terms else term.get_id()
        if key not in self.answers:
            question = None
            with suppress(*UNREADABLE):
                question = Question(self.ops, term)
            self.answers[key] = [term, question, 0, 0, 0]  # Keeping the term keeps its key.
        answer = self.answers[key]
        _, question, seen, yes, no = answer
        if question is not None and seen < len(self.states):
            for i in range(seen, len(self.states)):
                with suppress(*UNREADABLE):
                    value = question.value(self.states[i])
                    yes |= (value is True) << i
                    no |= (value is False) << i
            answer[2:] = len(self.states), yes, no
        return answer[3], answer[4]

    def refutes(self, facts, claim):
        left = self.tell(claim)[1]
        for fact in facts:
            if not left:
                break
            left &= self.tell(fact)[0]
        return bool(left)


def imagined(proof, guard, unknown):
    """Ordinary inputs, some at the edges of what a word can hold, and some that meet a guard with unknown words."""
    ops, rng = proof.ops, Random(len(proof.pool.states))

    def edge(state, words):
        near = [*state.words.values(), *BYTES]
        changed = {}
        for word, bits in words:
            n = rng.choice(((1 << bits)-1, 1 << (bits-1), *near)) + rng.choice((-3, -2, -1, 0, 0, 0, 1))
            changed[name(ops, word)] = max(0, min((1 << bits)-1, n))
        return State({**state.words, **changed}, state.cells, state.points)

    if guard is None:
        for _ in range(STATES):
            yield inputs(proof, rng)
            yield edge(inputs(proof, rng), proof.parts)
        return
    ready = None
    with suppress(*UNREADABLE):
        ready = Question(ops, ops.And(*proof.domain, guard))
    names = {name(ops, word) for word in unknown}
    free = [(word, bits) for word, bits in proof.parts if name(ops, word) in names]
    found = 0
    for _ in range(TRIES if ready else 0):
        state = inputs(proof, rng)
        with suppress(*UNREADABLE):
            if ready.value(state) is True:
                yield state
                yield from (edge(state, free) for _ in range(3))
                found += 1
        if found == STATES:
            break


@dataclass(frozen=True)
class Run:
    kept: bool  # Whether the caller kept the preconditions.
    states: list


def name(ops, word):
    return word.args[0] if ops is replay_terms else word.decl().name()


def inputs(proof, rng, *, searches=False):
    """Short slices close together, with few distinct bytes, and scalars that often match them."""
    ops = proof.ops
    letters = rng.sample(BYTES, rng.choice((1, 2, 3)))
    # Successive searches often run only when several lengths agree.
    lengths = rng.sample(LENGTHS, rng.choice((1, 2, len(LENGTHS)))) if searches else LENGTHS
    size = 32 if proof.outputs else 16
    data = [rng.choice(letters) for _ in range(size)]
    if rng.random() < .5:
        data.sort(reverse=rng.random() < .2)
    words, places, end = {}, [], 0
    order = rng.sample(proof.regions, len(proof.regions)) if proof.outputs else proof.regions
    for start, length in order:
        place = end+rng.choice((0, 1, 3)), rng.choice(lengths)
        if proof.outputs:
            # None of these may overlap. Equal lengths are common in real calls.
            same = not searches and places and rng.random() < .5
            place = place[0], min(places[1] if same else place[1], size-place[0])
            end = sum(place)
        places.extend(place)
        words[name(ops, start)], words[name(ops, length)] = place
    for word, bits in proof.parts:
        if (key := name(ops, word)) not in words:
            top = (1 << bits)-1
            near = rng.choice((0, 1, 2, 3, top, *letters, *places, sum(places[:2])))
            words[key] = 1 if proof.regions and word is proof.pages else min(near, top)
    return State(words, {name(ops, memory): dict(enumerate(data)) for memory in proof.unknown}, tuple(range(-1, size+1)))


def starts(proof, rng):
    """Where a loop could begin. States that an earlier loop really got to come first.

    Made up contents would rarely fit what is known about the memory that it left.
    """
    for past in proof.samples:
        fresh = inputs(proof, rng)
        yield State({**fresh.words, **past.words}, {**fresh.cells, **past.cells}, fresh.points)
    for _ in range(TRIES):
        yield inputs(proof, rng)


def runs(proof, known, entry, changed, start, head, edges):
    """Follow the loop from inputs that meet every known fact, or give up without a run."""
    ops, rng, found = proof.ops, Random(0), []
    with suppress(*UNREADABLE):
        ready = Question(ops, ops.And(*known, entry))
        promised = None if proof.promised is None else Question(ops, proof.promised)
        order = [i for i in changed if i >= 0]
        names = [name(ops, head[i][1]) for i in order]

        def questions(state):
            return [Question(ops, state[i][1]) for i in order], [
                (name(ops, array), Question(ops, state[-1][1].within(region)[ops.Int(CELL)]))
                for region, array in (head[-1][1].changed if len(order) < len(changed) else ())]

        def after(asked, state):
            """The state that these questions describe, including any new contents of the memory."""
            words, memories = asked
            cells = state.cells.copy()
            for key, question in memories:
                cells[key] = {at: question.value(State({**state.words, CELL: at}, state.cells, state.points))
                              for at in state.points}
                if None in cells[key].values():
                    raise ValueError("unknown contents")
            return State({**state.words, **dict(zip(names, [q.value(state) for q in words]))}, cells, state.points)

        first = questions(start)
        steps = [(Question(ops, guard), questions(state)) for guard, state in edges]
        for state in starts(proof, rng):
            if ready.value(state) is not True:
                continue
            kept = promised is None or promised.value(state) is True
            if sum(run.kept == kept for run in found) >= RUNS:
                continue
            states, asked = [], first
            # Contents tell more after a loop is done, and a later loop starts from there.
            for _ in range(2*ROUNDS if proof.outputs else ROUNDS):
                state = after(asked, state)
                states.append(state)
                asked = next((following for guard, following in steps if guard.value(state) is True), None)
                if asked is None:
                    break
            found.append(Run(kept, states))
        return found
    return []


@dataclass(frozen=True)
class Steps:
    """A loop as questions about a state."""

    names: list
    memories: list  # the names of the memories that it changes
    entry: Question
    first: tuple    # what its locals and memories hold when it starts
    edges: list     # each way to repeat, with what they hold then
    inner: list     # the loops inside, in order
    open: bool


def prepare(ops, loop):
    live, start = loop.begin
    order = sorted(i for i in loop.changed if i >= 0)
    changed = loop.head[-1][1].changed if len(order) < len(loop.changed) else ()

    def values(state):
        return [Question(ops, state[i][1]) for i in order], [
            Question(ops, state[-1][1].within(region)[ops.Int(CELL)]) for region, _ in changed]

    return Steps([name(ops, loop.head[i][1]) for i in order], [name(ops, array) for _, array in changed],
                 Question(ops, live), values(start), [(Question(ops, guard), values(state)) for guard, state in loop.edges],
                 [prepare(ops, item) for item in loop.inner], loop.open)


def clear(state, loops):
    """Give all that these loops change some value, since a loop that never starts gives none."""
    contents = next(iter(state.cells.values()))
    for loop in loops:
        state.words.update(dict.fromkeys(loop.names, 0))
        state.cells.update(dict.fromkeys(loop.memories, contents))
        clear(state, loop.inner)


def advance(state, loop, asked):
    """Start an iteration with what these questions say about the state so far."""
    words, memories = asked
    values, contents = [q.value(state) for q in words], []
    for question in memories:
        contents.append({at: question.value(State({**state.words, CELL: at}, state.cells, state.points))
                         for at in state.points})
        if None in contents[-1].values():
            raise ValueError("unknown contents")
    state.words.update(zip(loop.names, values))
    state.cells.update(zip(loop.memories, contents))


def following(state, loop):
    """What the next iteration starts with, or None after the last one."""
    return next((after for guard, after in loop.edges if guard.value(state) is True), None)


def finish(state, loops, rng):
    """Run these loops one after another, and say whether each one ends soon. Stop anywhere in one that is still open."""
    for loop in loops:
        if loop.entry.value(state) is not True:
            continue
        asked, last = loop.first, rng.randrange(4) if loop.open else LONGEST
        for count in range(LONGEST):
            advance(state, loop, asked)
            if not finish(state, loop.inner, rng):
                return False
            asked = following(state, loop)
            if asked is None or count == last:
                break
        else:
            return False
    return True


def sequences(proof, known, ranges, loop):
    """Follow the loop from inputs that meet every known fact, or give up without a run."""
    ops, rng, found = proof.ops, Random(0), []
    with suppress(*UNREADABLE):
        steps, earlier = prepare(ops, loop), [prepare(ops, item) for item in proof.entered]
        ready, ranged = Question(ops, ops.And(*known)), [Question(ops, fact) for fact in ranges]
        promised = None if proof.promised is None else Question(ops, proof.promised)
        for _ in range(TRIES):
            state = inputs(proof, rng, searches=True)
            clear(state, [*earlier, *steps.inner])
            # The loops before this one leave it a state that random words would hardly ever match.
            if (not finish(state, earlier, rng) or steps.entry.value(state) is not True or ready.value(state) is not True
                    or any(fact.value(state) is False for fact in ranged)):
                continue
            kept = promised is None or promised.value(state) is True
            if sum(run.kept == kept for run in found) >= POOL:
                continue
            states, asked = [], steps.first
            # Contents tell more after a loop is done.
            for _ in range(2*ROUNDS if proof.outputs else ROUNDS):
                state = State(state.words.copy(), state.cells.copy(), state.points)
                advance(state, steps, asked)
                if not finish(state, steps.inner, rng):
                    break
                states.append(state)
                asked = following(state, steps)
                if asked is None:
                    break
            if states:
                found.append(Run(kept, states))
        found.sort(key=lambda run: len(run.states), reverse=True)
        return [run for kept in (True, False) for run in islice((run for run in found if run.kept == kept), RUNS)]
    return []


def holds(ops, claim, states):
    """Whether no state contradicts a claim. An answer that this cannot find counts as yes."""
    with suppress(*UNREADABLE):
        question = Question(ops, claim)
        return all(question.value(state) is not False for state in states)
    return True


class Test:
    """Whether some facts all hold for sure, in one state after another."""

    def __init__(self, ops, facts):
        self.ops, self.facts, self.question = ops, facts, None

    def holds(self, state):
        with suppress(*UNREADABLE):
            if self.question is None:
                self.question = Question(self.ops, self.ops.And(*self.facts))
            return self.question.value(state) is True
        return False


def ratios(ops, words, found):
    """Pairs of locals where the first one moves a fixed number of times as far as the second in one step."""
    names, seen = [name(ops, word) for word in words], {}
    for run in found:
        for before, after in zip(run.states, run.states[1:]):
            moved = [after.words[key]-before.words[key] for key in names]
            for i, a in enumerate(moved):
                for j, b in enumerate(moved):
                    seen.setdefault((i, j), set()).add(a//b if b and a % b == 0 else None)
    return {pair: ratio for pair, (ratio, *others) in seen.items() if not others and ratio not in (None, 0, 1, -1)}


def shrinks(ops, measure, found):
    """Whether a number gets smaller in every step of every run and stays at or above zero."""
    with suppress(*UNREADABLE):
        question = Question(ops, measure)
        for run in found:
            values = [question.value(state) for state in run.states]
            if any(after is not None and before is not None and not 0 <= after < before
                   for before, after in zip(values, values[1:])):
                return False
    return True
