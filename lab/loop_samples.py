"""Run a linked loop on a few small inputs to spot guesses that are wrong.

Nothing here proves a claim. A guess that no run contradicts still needs a
proof, and one that gets lost here only makes the search less complete.
"""

from contextlib import suppress
from dataclasses import dataclass
from random import Random

from . import integer_kernel as kernel, replay_terms


RUNS = 12
TRIES = 240
ROUNDS = 8
LONGEST = 64  # The longest range to go through from end to end.
BYTES = (0, 1, 32, 97, 127, 128, 255)
UNREADABLE = (kernel.Invalid, KeyError, TypeError, ValueError)


class Question:
    """An expression in either term language, prepared once and evaluated often."""

    def __init__(self, ops, term):
        if ops is replay_terms:
            self.nodes = replay_terms.encode_value(term)
            self.root = len(self.nodes)-1
        else:
            from . import integer_terms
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
                need = max(self.depth[i] for i in args) - (op == "forall")
            self.depth.append(max(0, need))

    def value(self, state):
        """The value in one state, or None if this cannot tell."""
        seen = {}

        def visit(i, binders=()):
            key = i, binders[:self.depth[i]]
            if key not in seen:
                seen[key] = evaluate(*self.nodes[i], binders=binders)
            return seen[key]

        def evaluate(op, *args, binders):
            if op in ("int", "bool"):
                return args[0]
            if op in ("Int", "Bool"):
                return state.words[args[0]]
            if op == "bound":
                return binders[args[0]]
            if op == "read":
                address = visit(args[1], binders)
                return None if address is None else state.cells.get(address, 0)
            if op == "forall":
                points = whole(args[0], binders)
                tried = [visit(args[0], (at, *binders)) for at in (state.points if points is None else points)]
                return False if False in tried else None if points is None or None in tried else True
            if op == "=>" and visit(args[0], binders) is False:
                return True
            if op == "if" and (test := visit(args[0], binders)) is not None:
                return visit(args[1 if test else 2], binders)
            return kernel.operation_value(op, [visit(arg, binders) for arg in args])

        def whole(body, binders):
            """Every index of a range, or None if it is long or written in an unfamiliar way."""
            implies, guard, *_ = self.nodes[body]
            both, *limits = self.nodes[guard] if implies == "=>" else (None,)
            limits = [self.nodes[i] for i in limits] if both == "and" else ()
            if [op for op, *_ in limits] != ["<=", "<"]:
                return None
            (_, low, index), (_, _, high) = limits
            low, high = (visit(i, (None, *binders)) for i in (low, high))
            shift = visit(index, (0, *binders))
            if None in (low, high, shift) or high-low > LONGEST:
                return None
            return range(low-shift, high-shift)

        return visit(self.root)


@dataclass(frozen=True)
class State:
    """The inputs of a call and the locals of its loop at the start of an iteration."""

    words: dict
    cells: dict
    points: tuple


@dataclass(frozen=True)
class Run:
    kept: bool  # Whether the caller kept the preconditions.
    states: list


def name(ops, word):
    return word.args[0] if ops is replay_terms else word.decl().name()


def inputs(proof, rng):
    """Short slices close together, with few distinct bytes, and scalars that often match them."""
    ops = proof.ops
    letters = rng.sample(BYTES, rng.choice((1, 2, 3)))
    size = 16
    data = [rng.choice(letters) for _ in range(size)]
    if rng.random() < .5:
        data.sort(reverse=rng.random() < .2)
    words, places = {}, []
    for start, length in proof.regions:
        place = rng.choice((0, 1, 3)), rng.choice((0, 1, 2, 3, 5, 9, 12))
        places.extend(place)
        words[name(ops, start)], words[name(ops, length)] = place
    for word, bits in proof.parts:
        if (key := name(ops, word)) not in words:
            top = (1 << bits)-1
            near = rng.choice((0, 1, 2, 3, top, *letters, *places, sum(places[:2])))
            words[key] = 1 if proof.regions and word is proof.pages else min(near, top)
    return State(words, dict(enumerate(data)), tuple(range(-1, size+1)))


def runs(proof, known, entry, changed, start, head, edges):
    """Follow the loop from inputs that meet every known fact, or give up without a run."""
    ops, rng, found = proof.ops, Random(0), []
    with suppress(*UNREADABLE):
        ready = Question(ops, ops.And(*known, entry))
        promised = None if proof.promised is None else Question(ops, proof.promised)
        names = [name(ops, head[i][1]) for i in changed]
        first = [Question(ops, start[i][1]) for i in changed]
        steps = [(Question(ops, guard), [Question(ops, state[i][1]) for i in changed]) for guard, state in edges]
        for _ in range(TRIES):
            state = inputs(proof, rng)
            if ready.value(state) is not True:
                continue
            kept = promised is None or promised.value(state) is True
            if sum(run.kept == kept for run in found) >= RUNS:
                continue
            states, values = [], first
            for _ in range(ROUNDS):
                state = State({**state.words, **dict(zip(names, [q.value(state) for q in values]))},
                              state.cells, state.points)
                states.append(state)
                values = next((after for guard, after in steps if guard.value(state) is True), None)
                if values is None:
                    break
            found.append(Run(kept, states))
        return found
    return []


def holds(ops, claim, states):
    """Whether no state contradicts a claim. An answer that this cannot find counts as yes."""
    with suppress(*UNREADABLE):
        question = Question(ops, claim)
        return all(question.value(state) is not False for state in states)
    return True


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
