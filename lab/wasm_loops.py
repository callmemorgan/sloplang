"""Prove facts about a linked loop that hold on every iteration.

The compiler renames, combines and shifts the variables of a source loop, and
often moves its test. It also copies a helper's loop into the caller. The
source invariants still say what matters. Try them with several machine
expressions in place of each source variable, along with a few simple bounds.
Every guess is untrusted. A fact is used only after the checker proves that
it holds on entry and along every path back to the start. A decreasing
measure then rules out an endless loop.
"""

from contextlib import suppress
from dataclasses import dataclass, field, replace
from itertools import islice, product

from . import integer_kernel as kernel, loop_samples, machine_words, replay_terms
from .contracts import Rejected
from .induction import PROOF_ONLY, loop_parts
from .wasm_binary import Invalid


MAX_GUESSES = 128  # Guesses to prove, once the runs have ruled out others.
MAX_TRIES = 1024   # Ways to fill in one source claim.
MAX_BOUNDS = 4096  # Simple facts to try. Those about two locals add up quickly.
MAX_FRAMES = 32
MAX_PLACES = 4
BINDINGS = ("bind", "typed_bind", "mutable", "typed_mutable")
# A guess that has no meaning in some state is simply not a fact about it.
UNUSABLE = (Rejected, KeyError, ValueError, TypeError, AttributeError, IndexError, kernel.Invalid)


@dataclass
class Loop:
    """What every path back to the start of a loop must preserve."""

    changed: frozenset
    head: list
    facts: list = field(default_factory=list)
    measure: object = None
    edges: list | None = None  # Only while looking for facts.
    nested: bool = False       # Whether that search met another loop inside.
    otherwise = None           # A loop never has an else branch.

    def again(self, proof, guard, state):
        """Check one path back to the start."""
        if self.edges is not None:
            self.edges.append((guard, state))
            return
        if self.measure is None:
            raise Invalid("unexpected branch back to the start of a loop")
        ops = proof.ops
        for fact in self.facts:
            proof.require(ops.Implies(guard, fact(state)), "can break a loop invariant")
        before, after = self.measure(self.head), self.measure(state)
        proof.require(ops.Implies(guard, ops.And(0 <= after, after < before)), "can repeat a loop without progress",
                      before=before, after=after)


@dataclass(frozen=True)
class Fact:
    """A claim about any state, with what it says at the start of an iteration."""

    at: object
    now: object
    ranged: bool                   # Whether it contains all(...).
    words: frozenset = frozenset()  # The names of the changing locals in it.
    equation: bool = False          # Whether it ties some of them together exactly.


@dataclass(frozen=True)
class Rounds:
    """A loop to run a few times with its actual state, to find a failing input."""

    position: int
    left: int
    changed: frozenset
    head: list
    otherwise = None

    def same(self, ops, state):
        """Nothing else can change here, so an unchanged state repeats forever."""
        return ops.And(*(self.head[i][1] == state[i][1] for i in sorted(self.changed)))


class Trial:
    """Follow the instructions without proving anything, to see where they lead.

    With a loop this covers one iteration and stops at the end of its body.
    """

    trial = True

    def __init__(self, proof, loop=None):
        self.proof = proof
        self.loop = loop

    def __getattr__(self, name):
        return getattr(self.proof, name)

    def require(self, condition, message, **observed):
        pass

    def stop(self, guard):
        pass

    def operand(self, value, **options):
        return value

    def load(self, address, offset, size, guard):
        return self.proof.word(address+offset if offset else address, size)

    # Dropping a wrap takes a proof. Only the search for facts gains from it.
    def unwrapped(self, word, guard, otherwise):
        return self.proof.unwrapped(word, guard, otherwise) if self.loop else otherwise

    def amount(self, word, bits, guard):
        return self.proof.amount(word, bits, guard) if self.loop else word % bits


def conjuncts(node):
    """Either side of && can hold without the other."""
    if node.kind == "both":
        for side in node.args:
            yield from conjuncts(side)
    else:
        yield node


@dataclass(frozen=True)
class Claim:
    """What the source says, as a function of the locals that it depends on."""

    used: tuple
    build: object


@dataclass
class Source:
    """The loops that may appear in the linked code of one function."""

    facts: list = field(default_factory=list)
    measures: list = field(default_factory=list)
    types: dict = field(default_factory=dict)
    initial: dict = field(default_factory=dict)  # each local's first value
    slices: list = field(default_factory=list)   # parts of an argument that a loop may walk through


def source(proof):
    """Collect the loops of a function and of every helper that it calls.

    The compiler copies a helper into its caller, where the helper's loop runs
    on the caller's arguments. Each frame gives its parameters those values.
    A local that is set once to a simple expression also has a known value.
    The others could be in any machine local, so the search has to guess.
    """
    program, found = proof.spec.program, Source()
    root = proof.spec.exports.get(proof.name)
    frames = iter(range(MAX_FRAMES))

    def gather(fn, given):
        frame = next(frames, None)
        if frame is None:
            return
        check, known, nodes, entry = proof.contract(fn), set(), [], given.copy()

        def values(claims, env):
            settled = {}
            for name, claim in claims.items():
                with suppress(*UNUSABLE):
                    settled[name] = claim.build(env)
            return settled

        def claim(parts, build):
            # A value can mention only names that come before it.
            words = {part.text for part in preorder_all(*parts) if part.kind == "NAME"}
            guessed = [name for name in sorted(words) if name in known]
            settled = {name: given[name] for name in sorted(words) if name in given and name not in known}
            used = [*((frame, name) for name in guessed), *(key for claim in settled.values() for key in claim.used)]
            return Claim(tuple(dict.fromkeys(used)), lambda env: build(
                {**values(settled, env), **{name: env[frame, name] for name in guessed if (frame, name) in env}}, env))

        def value(node):
            return claim([node], lambda scope, _: check.expr(node, scope, None, scope))

        def relate(index, bound, rule):
            limit = value(bound)
            return claim([index, bound], lambda scope, env: rule(scope[index.text], limit.build(env)))

        def visit(node):
            if node.kind in PROOF_ONLY:
                return
            if node.kind in BINDINGS or node.kind == "range_loop":
                name, first = node.args[0].text, node.args[1 if node.kind == "range_loop" else -1]
                if node.kind in ("bind", "typed_bind") and simple(program, first):
                    given[name] = value(first)
                else:
                    known.add(name)
                    found.types[frame, name] = "usize" if node.kind == "range_loop" else node.ty
                    found.initial[frame, name] = value(first)
            if node.kind in ("loop", "range_loop"):
                nodes.append(node)
            if node.kind == "slice":
                found.slices.append(value(node))
            for child in node.args:
                visit(child)
            if node.kind == "call" and (target := program.functions.get(node.args[0].text)) is not None:
                # A helper's writable parameter is one of the caller's locals.
                gather(target, {name: value(arg) for (name, _, mode), arg in zip(target.params, node.args[1:])
                                if mode != "exclusive"})

        visit(fn.body)
        for node in nodes:
            rules, measure, _ = loop_parts(node)
            for rule in rules:
                for part in conjuncts(rule.args[0]):
                    clause = replace(rule, args=(part,))
                    found.facts.append(claim([part], lambda scope, env, clause=clause: check.predicate(
                        clause, scope, values(entry, env))))
            if measure is None:
                index, lower, upper = node.args[:3]
                found.facts += [relate(index, lower, lambda i, low: low <= i),
                                relate(index, upper, lambda i, high: i <= high),
                                # The compiler usually moves the test to the end of the loop.
                                relate(index, upper, lambda i, high: i < high)]
                found.measures.append(relate(index, upper, lambda i, high: high-i))
            else:
                found.facts += [value(part) for part in conjuncts(node.args[0])]
                found.measures.append(value(measure))

    if root is not None:
        gather(root, {name: Claim((), lambda env, name=name: proof.inputs[name]) for name in proof.inputs})
    return found


def preorder_all(*nodes):
    """Every part of these expressions, including those the compiler erases."""
    for node in nodes:
        yield node
        yield from preorder_all(*node.args)


def simple(program, node):
    """Whether a contract could contain this expression. It then has one value wherever it appears."""
    return not any(part.kind in ("block", "match", "try", "method", "implicit_call", "indirect_call") or
                   part.kind == "call" and part.args[0].text in program.functions for part in preorder_all(node))


def places(proof, source):
    """The start and length of each slice argument, and of the parts of one that a loop walks through."""
    found = proof.regions.copy()
    for claim in source.slices:
        with suppress(*UNUSABLE):
            part = claim.build({})
            place = proof.simplify(part.start), proof.simplify(part.length)
            if not any(a.eq(c) and b.eq(d) for (a, b), (c, d) in product([place], found)):
                found.append(place)
    return found[:MAX_PLACES]


def readings(proof, changed, start, ty, places):
    """Machine expressions that might hold a source local of this type."""
    spec = proof.spec
    if ty != "Bool" and ty not in spec.program.bounds:
        return
    words = []
    for i in changed:
        if ty == "Bool":
            yield lambda state, i=i: state[i][1] != 0
        elif start[i][0] >= spec.width(ty):
            words.append(lambda state, i=i: proof.simplify(spec.decode(state[i][1], ty)))
    # A local that still holds the variable itself is the best guess.
    yield from words
    if ty == "Bool":
        # A loop that ends as soon as a flag changes needs no local for it.
        for flag in (True, False):
            yield lambda state, flag=flag: proof.ops.BoolVal(flag)
    for word in words:
        for low, length in places:
            yield lambda state, word=word, low=low: word(state)-low
            yield lambda state, word=word, length=length: length-word(state)
            yield lambda state, word=word, low=low, length=length: low+length-word(state)
        yield lambda state, word=word: word(state)-1
        yield lambda state, word=word: word(state)+1


def ranked(proof, entry, changed, start, source, name, places, runs):
    """Readings that begin with the source local's own first value, then the others."""
    first, rest = [], []
    for reading in usable(readings(proof, changed, start, source.types[name], places), start):
        same = False
        with suppress(*UNUSABLE):
            claim = reading(start) == source.initial[name].build({})
            same = (loop_samples.holds(proof.ops, claim, [run.states[0] for run in runs])
                    and proof.implied(entry, claim))
        (first if same else rest).append(reading)
    return first, rest


def translate(claim, choices):
    """Fill in a source claim with combinations of machine expressions, up to a limit."""
    for picks in islice(product(*(choices[name] for name in claim.used)), MAX_TRIES):
        yield lambda state, picks=picks: claim.build({name: pick(state) for name, pick in zip(claim.used, picks)})


def bounds(proof, changed, start, places, flags, ratios):
    """Simple facts that a compiler relies on, whatever the source says."""
    for (i, j), ratio in ratios.items():
        # An address can take several bytes for each step of a counter.
        yield lambda state, i=i, j=j, ratio=ratio: state[i][1]-start[i][1] == ratio*(state[j][1]-start[j][1])
    if flags:
        for i in changed:
            yield lambda state, i=i: state[i][1] <= 1
    limits = []
    for i, (bits, word) in enumerate(start):
        word = proof.simplify(word)
        # A bound that wraps around is only good for counting down to it.
        if (i not in changed and machine_words.unwrapped(proof.ops, word, bits) is None and
                not any(word.eq(other) for _, other in limits)):
            limits.append((bits, word))
    for i in changed:
        first = start[i][1]
        yield lambda state, i=i, first=first: first <= state[i][1]
        yield lambda state, i=i, first=first: state[i][1] <= first
        for low, length in places:
            yield lambda state, i=i, length=length: state[i][1] <= length
            yield lambda state, i=i, length=length: state[i][1] < length
            yield lambda state, i=i, low=low: low <= state[i][1]
            yield lambda state, i=i, low=low, length=length: state[i][1] <= low+length
            yield lambda state, i=i, low=low, length=length: state[i][1] < low+length
        for bits, limit in limits:
            # A compiler tests i != n where the source has i < n.
            if bits == start[i][0]:
                yield lambda state, i=i, limit=limit: state[i][1] <= limit
                yield lambda state, i=i, limit=limit: limit <= state[i][1]
    for i in changed:
        for j in changed:
            if i != j and proof.ops.is_int_value(start[j][1]) and start[j][1].as_long() == 0:
                # The second counter runs down from zero, so it wraps on its first step.
                yield lambda state, i=i, j=j: (state[i][1]-start[i][1] ==
                                               proof.simplify(-state[j][1] % (1 << start[j][0])))
            if i < j:
                # Two counters that move together, or in opposite directions.
                a, b = start[i][1], start[j][1]
                yield lambda state, i=i, j=j, a=a, b=b: state[i][1]-state[j][1] == a-b
                yield lambda state, i=i, j=j, a=a, b=b: state[i][1]+state[j][1] == a+b
                # An address one past the end of a full 4 GiB memory wraps to
                # zero. By then nothing is left to count, so it goes unused.
                for k in (i, j):
                    yield lambda state, i=i, j=j, k=k, a=a, b=b: proof.ops.Or(
                        state[k][1] == 0, state[i][1]+state[j][1] == a+b)


def usable(facts, state):
    """Drop guesses that have no meaning for this state."""
    for fact in facts:
        with suppress(*UNUSABLE):
            fact(state)
            yield fact


def plausible(proof, guesses, start, head, runs):
    """The first few guesses that no run contradicts."""
    states = [state for run in runs for state in run.states]
    return list(islice((guess for guess in usable(guesses, start)
                        if loop_samples.holds(proof.ops, guess(head), states)), MAX_GUESSES))


def noted(ops, guess, start, head):
    """A guess as a fact about the start of an iteration."""
    now = guess(head)
    changing = {loop_samples.name(ops, now) for (_, was), (_, now) in zip(start, head) if was is not now}
    bare, ranged, words = ops is replay_terms, False, set()
    todo, seen = [now], set()
    while todo:
        term = todo.pop()
        key = id(term) if bare else term.get_id()
        if key in seen:
            continue
        seen.add(key)
        if term.op == "forall" if bare else ops.is_quantifier(term):
            ranged = True
        if term.op == "Int" if bare else ops.is_const(term) and term.decl().kind() == ops.Z3_OP_UNINTERPRETED:
            words.add(loop_samples.name(ops, term))
        todo.extend((arg for arg in term.args if isinstance(arg, replay_terms.Term)) if bare else term.children())
    equation = now.op == "=" if bare else ops.is_eq(now)
    return Fact(guess, now, ranged, frozenset(words & changing), equation and not ranged)


def follows(proof, guard, facts, claim, own=None):
    """Whether these facts imply a claim, which can be what one of them says after another iteration.

    Most facts need only the ones about the same locals and the equations. A
    solver can lose its way among the others, so add those last.
    """
    near = facts if own is None else [fact for fact in facts if fact.words <= own.words or fact.equation]
    for some in ([near, facts] if len(near) < len(facts) else [facts]):
        ranges = [fact.now for fact in some if fact.ranged]
        if proof.implied(proof.ops.And(guard, *(fact.now for fact in some if not fact.ranged)), claim,
                         ranges if some is facts or own.ranged else ()):
            return True
    return False


def inductive(proof, entry, start, head, edges, guesses, known=()):
    """The largest set of guesses that survives entry and every path back."""
    ops = proof.ops
    kept = [noted(ops, guess, start, head) for guess in guesses if proof.implied(entry, guess(start))]
    while True:
        survivors = [fact for fact in kept if all(follows(
            proof, ops.And(entry, guard), [*known, *kept], fact.at(state), fact) for guard, state in edges)]
        if len(survivors) == len(kept):
            break
        kept = survivors
    # Leave out whatever the other facts already say. That changes neither
    # what they assume together nor what they have to preserve.
    for fact in reversed(kept.copy()):
        others = [f for f in kept if f is not fact]
        if follows(proof, entry, [*known, *others], fact.now):
            kept = others
    return kept


def enter(proof, live, slots, changed, follow):
    """Replace what the loop changes by arbitrary values, then learn about them."""
    from .codeproof import fail

    ops = proof.ops
    start = slots.copy()
    head = slots.copy()
    for i in changed:
        head[i] = (slots[i][0], proof.arbitrary(slots[i][0]))
    if proof.trial:
        # An outer loop is looking for facts. Assume nothing about this one.
        if proof.loop is not None:
            proof.loop.nested = True
        slots[:] = head
        return Loop(frozenset(changed), head, edges=[])
    before = len(proof.domain), len(proof.parts)
    trial = Loop(frozenset(changed), head, edges=[])
    follow(Trial(proof, trial), trial, head.copy())
    if not trial.edges:
        # Nothing branches back, so the body runs once from the actual state.
        del proof.domain[before[0]:], proof.parts[before[1]:]
        return Loop(frozenset(changed), start)
    # A loop inside this one has an unknown state, which no run can follow.
    runs = [] if trial.nested else loop_samples.runs(
        proof, [*proof.domain[:before[0]], *proof.ranges], live, changed, start, head, trial.edges)
    known = source(proof)
    near = places(proof, known)
    order = [*changed]
    ratios = {(order[i], order[j]): ratio
              for (i, j), ratio in loop_samples.ratios(ops, [head[i][1] for i in order], runs).items()}
    choices = {name: ranked(proof, live, changed, start, known, name, near, runs)
               for name in dict.fromkeys(name for claim in (*known.facts, *known.measures) for name in claim.used)}
    likely = {name: first for name, (first, _) in choices.items()}
    others = {name: rest for name, (_, rest) in choices.items()}
    # The compiler can start a counter elsewhere, for instance after moving
    # one iteration out of the loop. Try that only for facts on one local.
    single = [claim for claim in known.facts if len(claim.used) == 1]
    guesses = [*(fact for claim in known.facts for fact in translate(claim, likely)),
               *islice(bounds(proof, changed, start, near, "Bool" in known.types.values(), ratios), MAX_BOUNDS),
               *(fact for claim in single for fact in translate(claim, others))]
    kept = inductive(proof, live, start, head, trial.edges, plausible(proof, guesses, start, head, runs))
    if proof.promised is not None:
        # An invariant can depend on a precondition, such as sorted input.
        rest = (fact for claim in known.facts for fact in translate(claim, likely))
        rest = plausible(proof, rest, start, head, [run for run in runs if run.kept])
        rest = [lambda state, fact=fact: proof.kept(fact(state)) for fact in rest]
        kept += inductive(proof, live, start, head, trial.edges, rest, kept)

    def shrinks(measure):
        return loop_samples.shrinks(ops, measure(head), runs) and all(
            follows(proof, ops.And(live, guard), kept, ops.And(0 <= measure(state), measure(state) < measure(head)))
            for guard, state in trial.edges)

    options = [*(m for claim in known.measures for m in translate(claim, likely)),
               *readings(proof, changed, start, "usize", near)]
    measure = next(filter(shrinks, usable(options, start)), None)
    del proof.domain[before[0]:], proof.parts[before[1]:]
    if measure is None:
        why = ". It has another loop inside, which this checker can rarely follow" if trial.nested else ""
        if proof.promised is not None:
            why += ". It has to stop even if a caller breaks a requires clause"
        fail("code_loop", f"cannot show that a loop in {proof.name} stops{why}", function=proof.name)
    # The search only suggested these. Prove each one like any other claim.
    for fact in kept:
        proof.require(ops.Implies(live, fact.at(start)), "can enter a loop in an unexpected state")
    for fact in kept:
        (proof.ranges if fact.ranged else proof.domain).append(ops.Implies(proof.simplify(live), fact.now))
    slots[:] = head
    return Loop(frozenset(changed), head, [fact.at for fact in kept], measure)
