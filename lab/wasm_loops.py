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
from operator import le, lt

from . import address_ranges, integer_kernel as kernel, linked_memory, loop_nests, loop_samples, machine_words, replay_terms, search_loops
from .contracts import Rejected
from .induction import PROOF_ONLY, loop_parts
from .wasm_binary import Invalid


MAX_GUESSES = 128  # Guesses to prove, once the runs have ruled out others.
MAX_TRIES = 1024   # Ways to fill in one source claim.
MAX_BOUNDS = 4096  # Simple facts to try. Those about two locals add up quickly.
MAX_FRAMES = 32
MAX_PLACES = 4
MEMORY = -1  # the last item of a state, after all of its locals
BEFORE = -2  # what the memory held when the function that owns a claim began
FIRST = "first"  # marks what a counter held when its loop began
BINDINGS = ("bind", "typed_bind", "mutable", "typed_mutable")
# A guess that has no meaning in some state is simply not a fact about it.
UNUSABLE = (Rejected, KeyError, ValueError, TypeError, AttributeError, IndexError, kernel.Invalid)


@dataclass(eq=False)
class Loop:
    """What every path back to the start of a loop must preserve."""

    changed: frozenset
    head: list
    facts: list = field(default_factory=list)
    measure: object = None
    edges: list | None = None  # Only while looking for facts.
    inner: list = field(default_factory=list)  # The loops that this search met inside.
    begin: tuple = ()          # When such a loop starts and with what state.
    deep: bool = False         # Whether to learn about the loops inside too.
    open: bool = False         # Whether that is going on now.
    at: int = 0                # Where its body starts.
    entry: object = None       # When it runs, and with which locals.
    start: list | None = None
    order: tuple = ()
    carried: tuple = ()        # Changed locals that the body reads before it writes them.
    outer: object = None
    known: list = ()           # What the checker assumes from each fact.
    indexes: list = ()         # Where the source is, as machine expressions.
    otherwise = None           # A loop never has an else branch.

    def inside(self):
        """The loops in its body, in the order in which they start."""
        return [loop for inner in self.inner for loop in (inner, *inner.inside())]

    def again(self, proof, guard, state):
        """Check one path back to the start."""
        if self.edges is not None:
            self.edges.append((guard, state))
            return
        if self.measure is None:
            raise Invalid("unexpected branch back to the start of a loop")
        ops = proof.ops
        for j, fact in enumerate(self.facts):
            known = self.known[j] if self.known else ()
            parts = proof.pieces(fact(state))
            for i, part in enumerate(parts):
                near = known[i:i+1] if len(parts) == len(known) > 1 else ()
                proof.require(ops.Implies(guard, part), "can break a loop invariant", near)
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
    instead: object = None          # A weaker claim to try if this one fails.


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
        if self.head[MEMORY][1] is not state[MEMORY][1]:
            return ops.BoolVal(False)  # Something was written. Whether that changed a byte is another question.
        return ops.And(*(self.head[i][1] == state[i][1] for i in sorted(self.changed) if i != MEMORY))


class Trial:
    """Follow the instructions without proving anything, to see where they lead.

    With a loop this covers one iteration and stops at the end of its body.
    """

    trial = True

    def __init__(self, proof, loop=None, entry=None, *, wraps=None):
        self.wraps = wraps
        self.proof = proof
        self.loop = loop
        self.entry = entry  # what holds whenever the loop begins

    def __getattr__(self, name):
        return getattr(self.proof, name)

    def require(self, condition, message, **observed):
        pass

    def stop(self, guard):
        pass

    def operand(self, value, **options):
        return value

    def within(self, guard):
        return self.proof.ops.And(self.entry, guard) if self.loop else None

    def address(self, word, offset, guard):
        address = self.unwrapped(word, guard, self.simplify(word)) if self.outputs or self.wraps else word
        return address+offset if offset else address

    def load(self, word, offset, size, guard, memory):
        return self.proof.word(self.address(word, offset, guard), size, self.within(guard), memory)

    def store(self, word, offset, size, value, guard, memory):
        return self.proof.stored(self.address(word, offset, guard), size, value, self.within(guard), memory)

    def fill(self, start, length, value, guard, memory):
        return self.proof.filled(start, length, value, self.within(guard), memory)

    def move(self, target, source, length, guard, memory):
        return self.proof.moved(target, source, length, self.within(guard), memory)

    # Dropping a wrap takes a proof. Only the search for facts gains from it.
    def unwrapped(self, word, guard, otherwise):
        if self.wraps:
            return self.wraps.unwrapped(self.proof, word, guard, otherwise)
        return self.proof.unwrapped(word, self.within(guard) if self.outputs else guard, otherwise) if self.loop else otherwise

    def flags(self, both, x, y, guard):
        return self.wraps.flags(self.proof, both, x, y, guard) if self.wraps else None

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
    counters: set = field(default_factory=set)   # the variables of built-in searches
    loops: list = field(default_factory=list)    # the claims of each loop by itself
    frames: dict = field(default_factory=dict)   # a number for each chain of calls
    given: dict = field(default_factory=dict)    # what a local held when it was set, if that can change


@dataclass(frozen=True)
class Part:
    """The claims about one source loop."""

    key: tuple
    facts: list
    measures: list


def source(proof, *, tracked=False):
    """Collect the loops of a function and of every helper that it calls.

    The compiler copies a helper into its caller, where the helper's loop runs
    on the caller's arguments. Each frame gives its parameters those values.
    A local that is set once to a simple expression also has a known value.
    The others could be in any machine local, so the search has to guess. A
    writable slice holds whatever the memory of the state does, and old(...)
    looks at the memory from when its function began.
    """
    program, found = proof.spec.program, Source()
    root = proof.spec.exports.get(proof.name)
    frames = iter(range(MAX_FRAMES))

    def gather(fn, given, path=()):
        frame = next(frames, None)
        if frame is None:
            return
        found.frames[path] = frame
        check, known, nodes = proof.contract(fn), set(), []
        ops = check.ops
        entry = {name: Claim(claim.used, lambda env, claim=claim: claim.build({**env, MEMORY: env.get(BEFORE)}))
                 for name, claim in given.items()}

        def values(claims, env):
            settled = {}
            for name, claim in claims.items():
                with suppress(*UNUSABLE):
                    settled[name] = claim.build(env)
            return settled

        def claim(parts, build):
            # A value can mention only names that come before it.
            words = {part.text for part in preorder_all(*parts) if part.kind == "NAME"}
            words -= {part.args[0].text for part in preorder_all(*parts) if part.kind == "lambda"}
            guessed = [name for name in sorted(words) if name in known]
            settled = {name: given[name] for name in sorted(words) if name in given and name not in known}
            used = [*((frame, name) for name in guessed), *(key for claim in settled.values() for key in claim.used)]

            def filled(env):
                scope = {**values(settled, env), **{name: env[frame, name] for name in guessed if (frame, name) in env}}
                # The limit on proof calls is for one claim. Every guess about this function shares the same check.
                check.expansions = 0
                return build(scope, env)

            return Claim(tuple(dict.fromkeys(used)), filled)

        def value(node):
            return claim([node], lambda scope, _: check.expr(node, scope, None, scope))

        def relate(index, bound, rule):
            limit = value(bound)
            return claim([index, bound], lambda scope, env: rule(scope[index.text], limit.build(env)))

        def unknown(label, ty):
            """A value that only the linked code holds, so the search has to guess where."""
            key = frame, f"{label} {len(found.types)}"
            found.types[key] = ty
            return Claim((key,), lambda env: env[key])

        def scan(name, view, *terms):
            """The loop of a built-in search or test. The linked code has one where the source has a call."""
            if part := search_loops.inner(name, view, terms, unknown):
                scan(*part)
            first, at, terms = search_loops.split(name, terms, Claim((), lambda env: ops.IntVal(0)))
            limit = terms[0] if name in search_loops.COMPARISONS else view
            with suppress(*UNUSABLE):
                if limit.build({}).literal is not None:
                    return  # The compiler tests the bytes of a literal one by one.
            (key,) = unknown(name, "usize").used
            found.initial[key] = first
            found.counters.add(key)

            def about(rule, *parts):
                used = tuple(dict.fromkeys((*(name for part in parts for name in part.used), key)))
                return Claim(used, lambda env: rule(env[FIRST, key], env[key], *(part.build(env) for part in parts)))

            found.facts += [about(lambda *values: search_loops.passed(ops, name, *values), view, at, *terms),
                            about(lambda first, here, all: here <= all.length, limit),
                            about(lambda first, here, all: here < all.length, limit)]
            found.measures.append(about(lambda first, here, all: here if name == "rfind_byte" else all.length-here, limit))

        def visit(node):
            if node.kind in PROOF_ONLY:
                return
            if node.kind in BINDINGS or node.kind == "range_loop":
                name, first = node.args[0].text, node.args[1 if node.kind == "range_loop" else -1]
                start = value(first)
                if node.kind in ("bind", "typed_bind") and simple(program, first) and not (tracked and start.used):
                    given[name] = start
                else:
                    known.add(name)
                    found.types[frame, name] = "usize" if node.kind == "range_loop" else node.ty
                    found.initial[frame, name] = start
                    if node.kind in ("bind", "typed_bind") and simple(program, first):
                        found.given[frame, name] = start
            if node.kind in ("loop", "range_loop"):
                nodes.append(node)
            if node.kind == "slice":
                found.slices.append(value(node))
            for child in node.args:
                visit(child)
            if node.kind == "compare" and node.args[0].ty == "Bytes":
                scan("==", value(node.args[0]), value(node.args[2]))
            if node.kind in ("call", "implicit_call") and node.args[0].text in search_loops.NAMES:
                receiver = [claim([replace(node.args[0], text="self")], lambda scope, _: scope["self"])]
                scan(node.args[0].text, *(receiver if node.kind == "implicit_call" else ()), *map(value, node.args[1:]))
            if node.kind == "call" and (target := program.functions.get(node.args[0].text)) is not None:
                # Any other writable parameter is one of the caller's locals.
                gather(target, {name: value(lent(arg) if mode == "exclusive_slice" else arg)
                                for (name, _, mode), arg in zip(target.params, node.args[1:]) if mode != "exclusive"}, (*path, id(node)))

        visit(fn.body)
        for node in nodes:
            before = len(found.facts), len(found.measures)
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
            found.loops.append(Part((frame, id(node)), found.facts[before[0]:], found.measures[before[1]:]))

    def argument(name):
        value = proof.inputs[name]
        if name not in proof.outputs:
            return Claim((), lambda env: value)
        region = proof.outputs[name]
        return Claim((), lambda env: replace(value, data=env[MEMORY].within(region)) if env.get(MEMORY) else value)

    if root is not None:
        gather(root, {name: argument(name) for name in proof.inputs})
    return found


def lent(node):
    """The slice that a writable loan names, as an expression that reads it."""
    if node.kind == "slice":
        return replace(node, args=(lent(node.args[0]), *node.args[1:]))
    if node.kind == "borrow_mut" and len(node.args) == 1:
        return replace(node, kind="variable")
    return node


def preorder_all(*nodes):
    """Every part of these expressions, including those the compiler erases."""
    for node in nodes:
        yield node
        yield from preorder_all(*node.args)


def simple(program, node):
    """Whether a contract could contain this expression. It then has one value wherever it appears."""
    return not any(part.kind in ("block", "match", "try", "method", "implicit_call", "indirect_call") or part.kind == "call"
                   and (part.args[0].text in program.functions or part.args[0].text in search_loops.byte_logic.SEARCHES)
                   for part in preorder_all(node))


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


def fits(proof, bits, ty):
    """Whether a machine local can hold a source local. On RISC-V, any register might."""
    return proof.extends or bits >= proof.spec.width(ty)


def decoded(proof, local, ty):
    """The source local in a machine local."""
    bits, word = local
    if bits == 32 and proof.spec.width(ty) == 64:
        word = proof.spec.decode(word, "i32")
        return word if ty == "i64" else proof.ops.If(word < 0, word+(1 << 64), word)
    return proof.spec.decode(word, ty)


def held(proof, changed, start, ty, places):
    """Machine expressions for a value that this loop leaves alone, such as the counter of a loop around it."""
    if ty in proof.spec.program.bounds:
        for i, (bits, word) in enumerate(start):
            if (i not in changed and fits(proof, bits, ty) and not proof.ops.is_int_value(word)
                    and not any(word is raw for raw in proof.raw)):
                yield lambda state, i=i: proof.simplify(decoded(proof, state[i], ty))
                for low, _ in places:
                    yield lambda state, i=i, low=low: proof.simplify(state[i][1])-low


def readings(proof, changed, start, ty, places):
    """Machine expressions that might hold a source local of this type."""
    spec = proof.spec
    changed = [i for i in changed if i != MEMORY]
    if ty != "Bool" and ty not in spec.program.bounds:
        return
    words = []
    if ty != "Bool":
        changed.sort(key=lambda i: start[i][0] < spec.width(ty))  # Try those with the full width first.
    for i in changed:
        if ty == "Bool":
            yield lambda state, i=i: state[i][1] != 0
        elif fits(proof, start[i][0], ty):
            words.append(lambda state, i=i: proof.simplify(decoded(proof, state[i], ty)))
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
            claim = reading(start) == source.initial[name].build({MEMORY: start[MEMORY][1]})
            same = (loop_samples.holds(proof.ops, claim, [run.states[0] for run in runs])
                    and proof.implied(entry, claim))
        (first if same else rest).append(reading)
    if proof.skipped and not proof.thorough:
        # A flag that ends the loop has its first value whenever another iteration begins.
        first += usable([lambda state: source.initial[name].build({MEMORY: start[MEMORY][1]})], start)
    return first, rest


def translate(claim, choices, start, begin=None, before=(None,)):
    """Fill in a source claim with combinations of machine expressions, up to a limit."""
    for old, *picks in islice(product(before, *(choices[name] for name in claim.used)), MAX_TRIES):
        chosen = dict(zip(claim.used, picks))
        settled = {BEFORE: old, **{(FIRST, name): begin[name] if begin and name in begin else pick(start) for name, pick in chosen.items()}}
        yield lambda state, chosen=chosen, settled=settled: claim.build(
            {MEMORY: state[MEMORY][1], **settled, **{name: pick(state) for name, pick in chosen.items()}})


def untouched(proof, start):
    """Each writable slice might be one that this loop leaves alone."""
    ops, at = proof.ops, proof.ops.Int("machine_index")
    for region in proof.outputs.values():
        low, length = region
        yield lambda state, region=region, low=low, length=length: ops.ForAll(at, ops.Implies(
            ops.And(low <= at, at < low+length),
            state[MEMORY][1].within(region)[at] == start[MEMORY][1].within(region)[at]))


def steady(proof, changed, start):
    """The locals that this loop leaves alone. It might stop at one of them."""
    found = []
    for i, (bits, word) in enumerate(start[:MEMORY]):
        word = proof.simplify(word)
        if i not in changed and not any(bits == width and word.eq(other) for width, other in found):
            found.append((bits, word))
    return found


def ends(proof, changed, start):
    """More ways to say where a loop stops.

    A compiler can test after the body, so that a counter stays strictly below
    its limit. The limit can be the address where a slice ends, a sum that
    might wrap around. On RISC-V, it can have another width than the counter.
    """
    for i, limit in product((i for i in changed if i != MEMORY), steady(proof, changed, start)):
        if proof.extends or limit[0] == start[i][0]:
            # Most constants have nothing to do with the number of iterations.
            for order in (le,) if proof.ops.is_int_value(limit[1]) else (lt, le):
                yield lambda state, i=i, limit=limit[1], order=order: order(state[i][1], limit)
                yield lambda state, i=i, limit=limit[1], order=order: order(limit, state[i][1])


def bounds(proof, changed, start, places, types, ratios):
    """Simple facts that a compiler relies on, whatever the source says."""
    changed = [i for i in changed if i != MEMORY]
    for (i, j), ratio in ratios.items():
        # An address can take several bytes for each step of a counter.
        yield lambda state, i=i, j=j, ratio=ratio: state[i][1]-start[i][1] == ratio*(state[j][1]-start[j][1])
    if "Bool" in types:
        for i in changed:
            yield lambda state, i=i: state[i][1] <= 1
    for i, ty in product(changed, ("i8", "i16")):
        if proof.extends and ty in types and start[i][0] == 32:
            # A short signed number repeats its sign in the whole register.
            yield lambda state, i=i, ty=ty: proof.spec.decode(state[i][1], "i32") == proof.spec.decode(state[i][1], ty)
    # A bound that wraps around is only good for counting down to it.
    limits = [(bits, word) for bits, word in steady(proof, changed, start)
              if machine_words.unwrapped(proof.ops, word, bits) is None]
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
    for i in changed if not proof.outputs else ():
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


def lockstep(proof, changed, start, head, places, runs):
    """Tie each counter to one that it moves with, up to a multiple of its width.

    Loops that write keep several addresses, and one can wrap to zero at the
    end of a full 4 GiB memory. Count from a constant or a length if possible.
    """
    ops, states = proof.ops, [state for run in runs for state in run.states]

    def simple(i):
        return ops.is_int_value(start[i][1]) or any(start[i][1].eq(length) for _, length in places)

    order = sorted((i for i in changed if i != MEMORY), key=lambda i: not simple(i))
    for n, i in enumerate(order):
        for j, sign in product(order[:n], (1, -1)):
            width = 1 << start[i][0]
            if start[i][0] != start[j][0]:
                continue
            a, b = start[i][1], start[j][1]
            wrapped = lambda state, i=i, j=j, a=a, b=b, sign=sign, width=width: (
                state[i][1] == (a + (state[j][1]-b if sign > 0 else b-state[j][1])) % width)
            if loop_samples.holds(ops, wrapped(head), states):
                yield lambda state, i=i, j=j, a=a, b=b, sign=sign: (
                    state[i][1]-state[j][1] == a-b if sign > 0 else state[i][1]+state[j][1] == a+b)
                yield wrapped
                if states:
                    break


def remainders(proof, changed, start, head, runs):
    """A counter that starts over each time another one passes a multiple of an argument."""
    states = [state for run in runs for state in run.states]
    counters = [i for i in changed if i != MEMORY]
    for i, j in product(counters, counters):
        for word, bits in proof.parts:
            if i == j or bits != start[i][0] or start[i][0] != start[j][0] or any(word.eq(head[k][1]) for k in counters):
                continue
            claim = lambda state, i=i, j=j, word=word: proof.ops.Implies(word > 0, state[i][1] == state[j][1] % word)
            if (states and loop_samples.holds(proof.ops, claim(head), states)
                    and not loop_samples.holds(proof.ops, head[i][1] == head[j][1], states)):
                yield claim


def distinct(proof, entry, state, readings, runs, **options):
    """Keep one of several machine expressions that always agree."""
    found, states = [], [state for run in runs for state in run.states]

    def agree(reading, other):
        claim = reading(state) == other(state)
        return loop_samples.holds(proof.ops, claim, states) and proof.implied(entry, claim, **options)

    for reading in usable(readings, state):
        if not any(agree(reading, other) for other in found):
            found.append(reading)
    return found


def usable(facts, state):
    """Drop guesses that have no meaning for this state."""
    for fact in facts:
        with suppress(*UNUSABLE):
            fact(state)
            yield fact


def plausible(proof, guesses, start, head, runs):
    """The first few guesses that no run contradicts."""
    ops, states, seen = proof.ops, [state for run in runs for state in run.states], {}

    def new(guess):
        """Different readings of the source often lead to the same claim, and a range on its own needs no guess."""
        if ops is replay_terms:
            claim = proof.simplify(guess(head))
            key = tuple(map(tuple, replay_terms.encode_value(claim)))
        else:
            claim = ops.simplify(guess(head))
            key = claim.get_id()
        if key in seen or ops.is_true(claim):
            return False
        seen[key] = claim  # Keeping the claim keeps its key.
        return True

    return list(islice((guess for guess in usable(guesses, start)
                        if new(guess) and loop_samples.holds(ops, guess(head), states)), MAX_GUESSES))


def changing(ops, start, head):
    """The names of the locals and memories that a loop changes."""
    return {loop_samples.name(ops, part) for (_, was), (_, now) in zip(start, head) if was is not now
            for part in ([array for _, array in now.changed] if isinstance(now, linked_memory.Unknown) else [now])}


def scan(ops, term):
    """The names of the words and memories in an expression, and whether it contains all(...)."""
    bare, ranged, words = ops is replay_terms, False, set()
    for part in address_ranges.visit(ops, term):
        if part.op == "forall" if bare else ops.is_quantifier(part):
            ranged = True
        if part.op in ("Int", "array", "read") if bare else ops.is_const(part) and part.decl().kind() == ops.Z3_OP_UNINTERPRETED:
            words.add(loop_samples.name(ops, part))
    return words, ranged


def noted(ops, guess, start, head):
    """A guess as a fact about the start of an iteration."""
    now = guess(head)
    words, ranged = scan(ops, now)
    equation = now.op == "=" if ops is replay_terms else ops.is_eq(now)
    return Fact(guess, now, ranged, frozenset(words & changing(ops, start, head)), equation and not ranged)


def follows(proof, guard, facts, claim, own=None, *, quick=False):
    """Which of these facts imply a claim, or None. The claim can be what one of them says after another iteration.

    Most facts need only the ones about the same locals, perhaps with the
    equations. A solver can lose its way among the others, so add those last.
    """
    tries = [facts]
    if own is not None:
        same = [fact for fact in facts if fact.words <= own.words]
        near = [fact for fact in facts if fact.words <= own.words or fact.equation]
        tries = [some for some, more in ((same, near), (near, facts)) if len(some) < len(more)] + [facts]
    for some in tries:
        ranges = [fact.now for fact in some if fact.ranged]
        if proof.implied(proof.ops.And(guard, *(fact.now for fact in some if not fact.ranged)), claim,
                         ranges if some is facts or own.ranged else (), quick=quick):
            return some
    return None


def inductive(proof, entry, start, head, edges, guesses, known=(), proved=None):
    """The largest set of guesses that survives entry and every path back."""
    ops = proof.ops
    # An earlier loop can have left a range as this one needs it.
    pool = [fact for fact in (noted(ops, guess, start, head) for guess in guesses)
            if proof.implied(entry, fact.at(start), proof.ranges if fact.ranged else ())]
    reasons, basis = {}, []

    def alive(facts, left):
        return {id(fact) for fact in facts} <= {id(fact) for fact in left}

    def survives(fact, n, facts):
        """An earlier answer still stands while every fact that it used does."""
        used = reasons.get((id(fact), n))
        if used is None or not alive(used, facts):
            guard, state = edges[n]
            used = reasons[id(fact), n] = follows(proof, ops.And(entry, guard), facts, fact.at(state), fact)
        return used is not None

    # Many guesses only repeat what others say. One that follows from the rest
    # in every state also holds in the next one, so prove the rest instead.
    # Look at it again if any of them fails.
    spare = {}
    while True:
        spare = {key: used for key, used in spare.items() if alive(used, [*known, *pool])}
        basis = [fact for fact in pool if id(fact) not in spare]
        for fact in reversed(basis.copy()):
            others = [other for other in basis if other is not fact]
            used = follows(proof, entry, [*known, *others], fact.now, quick=True)
            if used is not None:
                spare[id(fact)] = used
                basis = others
        failed = [fact for fact in basis if not all(survives(fact, n, [*known, *basis]) for n in range(len(edges)))]
        if not failed:
            break
        pool = [fact for fact in pool if not any(fact is other for other in failed)]
    if proved is not None:
        proved.extend(fact.at for fact in pool)
    return basis


def enter_nest(proof, live, slots, changed, follow, *, at, carried, outer):
    """Replace what the loop changes by arbitrary values, then learn about them."""
    if MEMORY in changed or proof.outputs:
        raise Invalid("nested read proof needs a constant memory")
    start = slots.copy()
    if not proof.trial:
        for loop in proof.planned:
            if loop.at == at and resumes(proof, live, start, loop):
                # The search for the loop around this one has already settled it.
                proof.planned = [other for other in proof.planned if other is not loop]
                if not loop.edges:
                    return Loop(frozenset(changed), start)
                return adopt(proof, live, slots, loop)
    before = len(proof.domain), len(proof.parts)
    head = slots.copy()
    for i in changed:
        head[i] = (slots[i][0], proof.wraps.word(proof, slots[i][0]) if proof.trial and proof.wraps else
                   proof.arbitrary(slots[i][0]))
    loop = Loop(frozenset(changed), head, edges=[], at=at, entry=live, start=start, order=changed, carried=carried,
                outer=outer)
    if proof.trial:
        # Assume nothing about it yet. The search for the loop around it settles both.
        if outer is not None:
            outer.inner.append(loop)
        slots[:] = head
        return loop
    loop = loop_nests.search(proof, loop, follow)
    if loop.edges:
        proof.passed.append(loop)
        proof.planned += loop.inside()
    del proof.domain[before[0]:], proof.parts[before[1]:]
    # Without a branch back, the body runs once from the actual state.
    return adopt(proof, live, slots, loop) if loop.edges else Loop(frozenset(changed), start)


def resumes(proof, live, start, loop):
    """Whether a loop starts here in the state that an earlier search expected."""
    ops = proof.ops
    return proof.implied(live, ops.And(loop.entry, *(now[1] == then[1] for now, then in zip(start[:-1], loop.start[:-1]))))


def adopt(proof, live, slots, loop):
    """Prove what the search suggested about a loop like any other claim. Then rely on it."""
    from .codeproof import fail

    ops, start = proof.ops, slots.copy()
    if loop.measure is None:
        why = ". It has to stop even if a caller breaks a requires clause" if proof.promised is not None else ""
        fail("code_loop", f"cannot show that a loop in {proof.name} stops{why}", function=proof.name)
    # A claim about any state can name only words that the checker knew before the loop. One from this
    # iteration, or from a loop inside it, is another one next time. Then induction would show nothing.
    given = {loop_samples.name(ops, word) for word, _ in proof.parts}
    new = {f"machine_word_{k}" for k in range(proof.arbitrary_words)} - given
    new.update(f"machine_memory_{k}" for k in range(1, proof.arbitrary_memories+1))
    # A range can be empty on entry. Check dependencies at independent
    # symbolic values too, before any constant bounds can erase them.
    symbolic = start.copy()
    for i in loop.order:
        symbolic[i] = start[i][0], ops.Int(f"scope_check_{i}")
    if (not {loop_samples.name(ops, loop.head[i][1]) for i in loop.order} <= new or
            any(new & scan(ops, claim(state))[0] for claim in (*(fact.at for fact in loop.facts), loop.measure)
                for state in (symbolic, start))):
        raise Invalid("a fact about a loop depends on one of its iterations")
    head = slots.copy()
    for i in loop.order:
        head[i] = loop.head[i]
        proof.add(*head[i])
    for fact in loop.facts:
        for part in proof.pieces(fact.at(start)):
            proof.require(ops.Implies(live, part), "can enter a loop in an unexpected state")
    known, path = [], proof.simplify(live)
    for fact in loop.facts:
        known.append([ops.Implies(path, part) for part in proof.pieces(fact.at(head))])
        (proof.ranges if fact.ranged else proof.domain).extend(known[-1])
    proof.indexes += loop.indexes
    slots[:] = head
    return Loop(loop.changed, head, [fact.at for fact in loop.facts], loop.measure, known=known)


def enter(proof, live, slots, changed, needed, follow, position, *, outer=None, nested=False):
    """Replace what the loop changes by arbitrary values, then learn about them.

    Only the first few locals, as many as needed, matter to the next iteration.
    """
    from .codeproof import fail

    if not proof.outputs and MEMORY not in changed:
        if proof.trial and proof.wraps:
            return enter_nest(proof, live, slots, changed, follow, at=position, outer=outer, carried=changed[:needed])
        if not proof.trial and (nested or proof.depth > 1 or any(loop.at == position for loop in proof.planned)):
            # The compiler can introduce a nest with no matching source
            # loop. If matching fails, try the ordinary proof on a fresh
            # pass, which can establish independent counters separately.
            if not source(proof).counters and (proof.depth > 1 or not proof.thorough):
                if proof.depth <= 1:
                    proof.skipped = True
                return enter_nest(proof, live, slots, changed, follow, at=position, outer=outer, carried=changed[:needed])
    ops = proof.ops
    start = slots.copy()
    head = slots.copy()
    for i in changed:
        head[i] = (slots[i][0], proof.unknown_memory() if i == MEMORY else proof.arbitrary(slots[i][0]))
    if proof.trial and not (proof.loop and proof.loop.deep):
        # An outer loop is looking for facts. Assume nothing about this one.
        loop = Loop(frozenset(changed), head, edges=[], begin=(live, start))
        if proof.loop is not None:
            proof.loop.inner.append(loop)
        slots[:] = head
        return loop
    assumed = proof.domain, proof.parts, proof.unknown, proof.ranges
    before = [len(items) for items in assumed]
    proof.imagine(live, [word for i, (_, word) in enumerate(head) if i in changed and i != MEMORY])

    def forget():
        for items, size in zip(assumed, before):
            del items[size:]

    def attempt(deep=False):
        trial = Loop(frozenset(changed), head, edges=[], begin=(live, start), deep=deep)
        follow(Trial(proof, trial, live), trial, head.copy())
        return trial

    trial = attempt()
    if not trial.edges:
        # Nothing branches back, so the body runs once from the actual state.
        forget()
        return Loop(frozenset(changed), start)
    known = source(proof)
    if known.counters:
        runs = loop_samples.sequences(proof, proof.domain[:before[0]], proof.ranges, trial)
        proof.entered.append(trial)
        entered = len(proof.entered)
    else:
        runs = [] if trial.inner else loop_samples.runs(
            proof, [*proof.domain[:before[0]], *proof.ranges], live, changed, start, head, trial.edges)
    proof.samples.extend(state for run in runs for state in run.states)
    if runs:
        proof.pool.states.extend(state for run in runs for state in run.states)
    near = places(proof, known)
    order = changed[:needed]
    if needed < sum(i != MEMORY for i in changed):
        if proof.thorough or known.counters:
            order = tuple(i for i in changed if i != MEMORY)
        else:
            proof.skipped = True
    tried = (*order, *(i for i in changed if i == MEMORY))
    ratios = {(order[i], order[j]): ratio
              for (i, j), ratio in loop_samples.ratios(ops, [head[i][1] for i in order], runs).items()}
    choices = {name: ranked(proof, live, tried, start, known, name, near, runs)
               for name in dict.fromkeys(name for claim in (*known.facts, *known.measures) for name in claim.used)}
    likely = {name: first if not known.counters or name in known.counters else [
                  *first, *distinct(proof, live, start, held(proof, tried, start, known.types[name], near), runs, quick=True)]
              for name, (first, _) in choices.items()}
    begin = {}
    for name in known.counters:
        if likely.get(name):
            with suppress(*UNUSABLE):
                begin[name] = known.initial[name].build({MEMORY: start[MEMORY][1]})
    others = {name: rest for name, (_, rest) in choices.items()}
    # The compiler can start a counter elsewhere, for instance after moving
    # one iteration out of the loop. Try that only for facts on one local.
    single = [] if proof.trial else [claim for claim in known.facts if len(claim.used) == 1 and
                                     not (claim.used[0] in known.counters and likely[claim.used[0]])]
    # A helper can begin with the memory of this loop or that of the call.
    olds = [start[MEMORY][1], *([proof.start] if start[MEMORY][1] is not proof.start else [])]

    def suggest(likely, wanted=None):
        # A trial may have used temporary names from the outer search.
        # Only carry guesses over if their dependencies still exist here.
        suggestions = proof.suggestions.get(position, ())
        if suggestions:
            available = {loop_samples.name(ops, term) for term in (*(word for word, _ in proof.parts), *proof.unknown)}
            suggestions = [guess for guess in usable(suggestions, start)
                           if not any(name.startswith(("machine_word_", "machine_memory_"))
                                      for name in scan(ops, guess(start))[0]-available)]
        guesses = [*suggestions,
                   *(fact for claim in known.facts for fact in translate(claim, likely, start, begin, olds)),
                   *(untouched(proof, start) if MEMORY in tried else ()),
                   *(lockstep(proof, tried, start, head, near, runs) if proof.outputs else ()),
                   *(remainders(proof, order, start, head, runs) if proof.outputs else ()),
                   *islice(bounds(proof, tried, start, near, known.types.values(), ratios), MAX_BOUNDS),
                   *(fact for claim in single for fact in translate(claim, others, start)),
                   *islice(ends(proof, tried, start), MAX_BOUNDS)]
        if wanted is not None:
            guesses = [guess for guess in usable(guesses, start) if noted(ops, guess, start, head).ranged == wanted]
        return plausible(proof, guesses, start, head, runs)

    def shrinks(measure):
        return loop_samples.shrinks(ops, measure(head), runs) and all(
            follows(proof, ops.And(live, guard), kept,
                    ops.And(0 <= measure(state), measure(state) < measure(head))) is not None
            for guard, state in trial.edges)

    kept, measure = [], None
    recipe = None if proof.thorough or known.counters else proof.recipes.get(position)
    if recipe is not None:
        # An earlier path came here with other values. Its facts often hold for this one as well.
        plain, ranged, tried_before = recipe
        kept = inductive(proof, live, start, head, trial.edges, plain)
        if len(kept) == len(plain):
            del proof.domain[before[0]:]
            for fact in kept:
                proof.learn(live, fact.now)
            trial = attempt()
            kept += inductive(proof, live, start, head, trial.edges, ranged, kept)
        if len(kept) == len(plain)+len(ranged) and shrinks(tried_before):
            measure, proof.reused = tried_before, True
        else:
            del proof.domain[before[0]:]
            trial, kept = attempt(), []
    if measure is not None:
        pass
    elif proof.outputs or trial.inner and known.counters:
        # Which slice an address belongs to is only clear once the counters
        # have bounds. Learn those first and follow the body again.
        guesses, settled = suggest(likely, False), []
        kept = inductive(proof, live, start, head, trial.edges, guesses, proved=settled)
        # What the body read may have been at an address that these facts now simplify.
        del proof.domain[before[0]:]
        for fact in kept:
            proof.learn(live, fact.now)
        if trial.inner and known.counters:
            size = len(proof.ranges)
            proof.domain.append(live)
            trial.open = True
            trial = attempt(deep=True)
            proof.entered[entered-1].open = False
            del proof.entered[entered:]
            trial.edges = [(ops.And(guard, *proof.ranges[size:]), state) for guard, state in trial.edges]
        else:
            trial = attempt()
        likely = {name: distinct(proof, live, head, some, runs) for name, some in likely.items()}
        guesses = [*suggest(likely, True), *(guess for guess in guesses if not any(guess is fact for fact in settled))]
    else:
        guesses = suggest(likely)
    if measure is None:
        kept += inductive(proof, live, start, head, trial.edges, guesses, kept)
    if measure is None and proof.promised is not None:
        # An invariant can depend on a precondition, such as sorted input.
        rest = (fact for claim in known.facts for fact in translate(claim, likely, start, begin, olds))
        rest = plausible(proof, rest, start, head, [run for run in runs if run.kept])
        rest = [lambda state, fact=fact: proof.kept(fact(state)) for fact in rest]
        kept += inductive(proof, live, start, head, trial.edges, rest, kept)

    if proof.trial:
        # Suggestions from finding an inner loop can guide the real proof.
        # Check each one again on entry and on every branch back.
        forget()
        proof.suggestions.setdefault(position, []).extend(fact.at for fact in kept)
        for fact in kept:
            proof.learn(live, fact.now, ranged=fact.ranged)
        slots[:] = head
        return Loop(frozenset(changed), head, edges=[])
    options = [*(m for claim in known.measures for m in translate(claim, likely, start, begin)),
               *readings(proof, tried, start, "usize", near)]
    measure = measure or next(filter(shrinks, usable(options, start)), None)
    if measure is not None and proof.outputs:
        proof.recipes[position] = ([fact.at for fact in kept if not fact.ranged], [fact.at for fact in kept if fact.ranged], measure)
    forget()
    if measure is None:
        why = ". It has another loop inside, which this checker can rarely follow" if trial.inner or trial.deep else ""
        if proof.promised is not None:
            why += ". It has to stop even if a caller breaks a requires clause"
        fail("code_loop", f"cannot show that a loop in {proof.name} stops{why}", function=proof.name)
    # The search only suggested these. Prove each one like any other claim.
    for fact in kept:
        proof.require(ops.Implies(live, fact.at(start)), "can enter a loop in an unexpected state")
    for fact in kept:
        proof.learn(live, fact.now, ranged=fact.ranged)
    slots[:] = head
    return Loop(frozenset(changed), head, [fact.at for fact in kept], measure)
