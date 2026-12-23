"""Proofs for bytes that the translator's Slop runtime packs eight to a word.

Check each accessor on the words themselves. From then on, treat the heap as a
function from an address to a byte. Every claim covers that whole function, so
a write outside the intended range fails it too.
"""

from dataclasses import dataclass, field, replace
import operator

import z3

from lab.ts_heap import BITS, MASK, MAX_WORDS, OPTIONS, expect, number, read, word, words


INT, WORD = z3.IntSort(), z3.BitVecSort(BITS)
MAX_INT = (1 << (BITS-1))-1
PREFIX = 8*128  # Bytes in the words that the runtime keeps for itself.
RANGES = {"usize": (0, MASK), "isize": (-MAX_INT-1, MAX_INT), "u8": (0, 255)}
HEAP = ("field", "self", "h")
SLICE = ("record", "Slice", ("field_decl", "at", "usize"), ("field_decl", "len", "isize"),
         ("field_decl", "cap", "isize"))
COMPARE = {"<": operator.lt, ">": operator.gt, "<=": operator.le, ">=": operator.ge,
           "==": operator.eq, "!=": operator.ne}


@dataclass(frozen=True)
class Value:
    """A literal has no type of its own. A word of bytes is a function from a position to a byte."""
    type: str | None
    term: object


@dataclass(frozen=True)
class Span:
    at: Value
    len: Value
    cap: Value
    type: str = "Slice"


@dataclass(frozen=True)
class Text:
    byte: object
    len: Value
    type: str = "Bytes"


@dataclass(frozen=True)
class Buffer:
    """The one output buffer. State holds its contents."""
    type: str = "Buffer"


def usize(term):
    return Value("usize", term)


def isize(term):
    return Value("isize", term)


@dataclass
class State:
    """One path to a point in a function.

    Path conditions include the checks that stop the program when they fail.
    A claim has to hold wherever execution reaches it, even on a path that
    stops later. The model could otherwise lose the path a false claim is on.
    """
    env: dict
    heap: object
    top: object = None   # Words in use.
    out: object = None   # Bytes in the output buffer, by position.
    size: object = None  # Length of that buffer.
    done: object = 0     # Bytes that the loops so far have filled.
    path: list = field(default_factory=list)
    claims: list = field(default_factory=list)

    def fork(self, *facts):
        return replace(self, env=dict(self.env), path=[*self.path, *facts], claims=list(self.claims))

    def require(self, *claims):
        reached = z3.And(z3.BoolVal(True), *self.path)
        self.claims += [z3.Implies(reached, claim) for claim in claims]


def nodes(tree, *head):
    """Find the calls or statements that start with these fields, in source order."""
    if isinstance(tree, tuple):
        if tree[:len(head)] == head:
            yield tree
        for child in tree:
            yield from nodes(child, *head)


class Paths:
    """Follow every way through a function in the runtime."""

    def __init__(self, c, runtime, logic, domain):
        self.c, self.runtime, self.logic, self.domain = c, runtime, logic, domain
        self.name = None

    def signature(self, name):
        _, _, (_, *groups), result, *rest = self.runtime.definition(name)
        return {p: group[-1] for group in groups for p in group[1:-1] if p != "self"}, result, rest[-1]

    def run(self, name, inputs, heap, **start):
        params, kind, body = self.signature(name)
        expect([(p, value.type) for p, value in inputs.items()], list(params.items()))
        self.name = name
        return [(self.typed(result, kind), state)
                for result, state in self.follow([body], State(dict(inputs), heap, **start))]

    def typed(self, x, kind):
        """A literal takes the type its place requires. Anything else must have it already."""
        if x is None and kind == "Unit":
            return None
        if isinstance(x, Value) and x.type is None:
            return Value(kind, x.term)
        expect(getattr(x, "type", None), kind)
        return x

    def settle(self, goal, state):
        """Prove what the steps so far require. This takes no condition of a later step for granted."""
        if state.claims:
            self.c.prove(goal, self.domain, *state.claims, logic=self.logic)
            state.claims = []

    def prove(self, goal, state, *claims):
        """Two small goals leave the solver more room than one."""
        self.settle(goal+" within bounds", state)
        self.c.prove(goal, z3.And(self.domain, *state.path), *claims, logic=self.logic)

    def returns(self, goal, ways, when=True):
        """Stopping can never stand in for a correct result."""
        paths = (z3.And(z3.BoolVal(True), *state.path) for _, state in ways)
        self.c.prove(goal, z3.And(self.domain, when), z3.Or(*paths), logic=self.logic)

    def possible(self, state):
        solver = z3.SolverFor(self.logic)
        solver.set(**OPTIONS)
        answer = solver.check(self.domain, *state.path)
        if answer == z3.unknown:
            raise ValueError(f"could not decide whether a path through {self.name} is reachable")
        return answer == z3.sat

    def follow(self, steps, state):
        """Yield the result and state of each path that returns."""
        if not steps:
            yield None, state
            return
        step, *rest = steps
        match step:
            case ("block", *inner):
                yield from self.follow([*inner, *rest], state)
            case ("bind", name, expression):
                for result, after in self.outcomes(expression, state):
                    after.env[name] = result
                    yield from self.follow(rest, after)
            case ("return", expression):
                yield from self.outcomes(expression, state)
            case ("branch", test, ("block", *_) as yes, *no):
                taken = self.term(test, state)
                for fact, arm in ((taken, [yes]), (z3.Not(taken), no)):
                    side = state.fork(fact)
                    if self.possible(side):
                        yield from self.follow([*arm, *rest], side)
            case ("range_loop", index, lo, hi, *body):
                self.loop(index, lo, hi, body, state)
                yield from self.follow(rest, state)
            case ("call", "trap", _) | ("call", "assert", ("no",), _):
                self.settle(f"{self.name} stays within bounds until it stops", state)
            case _ if rest:
                for _, after in self.outcomes(step, state):
                    yield from self.follow(rest, after)
            case _:
                yield from self.outcomes(step, state)

    def outcomes(self, node, state):
        yield self.value(node, state), state

    def scalar(self, x):
        if not isinstance(x, Value) or x.type == "word":
            raise ValueError(f"review Slop runtime, expected a scalar in {self.name}")
        return x

    def term(self, node, state):
        return self.scalar(self.value(node, state)).term

    def value(self, node, state):
        raise NotImplementedError

    def loop(self, index, lo, hi, body, state):
        raise ValueError(f"review Slop runtime, unexpected loop in {self.name}")


def byte(cell, place):
    """The byte that an address selects in its own word."""
    return z3.LShR(cell, (place & 7) << 3) & 255


def byte_in(heap, place):
    return byte(heap(z3.LShR(place, 3)), place)


def stored(old, index, item):
    return lambda i: z3.If(i == index, item, old(i))


class Words(Paths):
    """Check an accessor's reads and writes in unsigned 64-bit arithmetic."""

    def __init__(self, c, runtime, domain, limit):
        super().__init__(c, runtime, "QF_UFBV", domain)
        self.limit = limit

    def outcomes(self, node, state):
        match node:
            case ("call", "word_set", heap, index, item):
                expect(heap, HEAP)
                at, content = self.term(index, state), self.term(item, state)
                state.require(z3.ULT(at, self.limit))
                state.heap = stored(state.heap, at, content)
                yield None, state
            case _:
                yield from super().outcomes(node, state)

    def value(self, node, state):
        match node:
            case ("variable", name) if name in state.env:
                return state.env[name]
            case ("call", "u8", expression):
                x = self.term(expression, state)
                state.require(z3.ULE(x, 255))
                return Value("u8", x)
        # A byte has to widen first. Arithmetic on the byte itself stops the
        # program past 255, which these words would not show.
        env = {("call", "widen", ("variable", name)) if x.type == "u8" else name: x.term
               for name, x in state.env.items()}
        for fetch in nodes(node, "call", "word_get"):
            index = self.c.expr(read(fetch), env)
            state.require(z3.ULT(index, self.limit))
            env[fetch] = state.heap(index)
        result = self.c.expr(node, env)
        state.require(*self.c.safety)
        self.c.safety.clear()
        return usize(result)


def check_accessors(c, runtime):
    """Every accessor agrees with one view of the heap, where a word holds eight bytes."""
    p, q, v, i, x, limit = words("p q v i x limit")
    heap = z3.Function("heap", WORD, WORD)

    def check(name, size, promise, claims, *facts, **inputs):
        fits = z3.And(z3.ULE(limit, MAX_WORDS), z3.UGE(limit*8, size), z3.ULE(p, limit*8-size), *facts)
        paths = Words(c, runtime, fits, limit)
        ways = paths.run(name, {"p": usize(p), **inputs}, heap)
        paths.returns(name+" never stops inside the heap", ways)
        for k, (result, state) in enumerate(ways, 1):
            paths.prove(f"{name} case {k} {promise}", state, *claims(result, state))

    def reads(size):
        """The bytes from low to high, then zeros. Reading them changes nothing."""
        return lambda result, state: (
            z3.Implies(z3.ULT(q, 8), byte(result.term, q) == z3.If(z3.ULT(q, size), byte_in(heap, p+q), word(0))),
            state.heap(i) == heap(i))

    for name, size in (("byte_at", 1), ("eight_at", 8), ("four_at", 4)):
        check(name, size, "only reads its bytes, from low to high", reads(size))
    check("put_byte", 1, "changes just the byte at its address",
          lambda _, state: (byte_in(state.heap, q) == z3.If(q == p, v, byte_in(heap, q)),),
          z3.ULE(v, 255), v=Value("u8", v))
    c.prove("a stored word replaces exactly its eight bytes", z3.And(z3.ULE(limit, MAX_WORDS), z3.ULT(i, limit)),
            byte_in(stored(heap, i, x), q) ==
            z3.If(z3.And(z3.ULE(i*8, q), z3.ULT(q, i*8+8)), byte(x, q), byte_in(heap, q)), logic="QF_UFBV")


def owned(at, size, limit):
    """A range in the words that slices can use. An empty range can have any address."""
    return z3.And(0 <= at, at <= MASK, 0 <= size, z3.Or(size == 0, z3.And(PREFIX <= at, at+size <= 8*limit)))


def overlay(old, start, size, item):
    """The heap after writing a range. item gives each byte by its distance from the start."""
    return lambda q: z3.If(z3.And(start <= q, q < start+size), item(q-start), old(q))


def choose(items):
    """Select one of the bytes in a word by its position."""
    def select(at):
        result = items[-1]
        for k in range(len(items)-2, -1, -1):
            result = z3.If(at == k, items[k], result)
        return result
    return select


def mask_bits(token):
    """Return 2**k for a literal mask of k low bits."""
    size = int(token)+1
    if size & (size-1):
        raise ValueError(f"review Slop byte expression, mask {token}")
    return size


class Bytes(Paths):
    """Follow slice operations in exact integers on a heap of bytes."""

    fills = "copy_bytes", "clear_byte_range", "text_to"
    inlined = {"grown_bytes", "make_bytes", "append_text", "array_in", "count"}

    def __init__(self, c, runtime, domain, limit):
        super().__init__(c, runtime, "QF_UFLIA", domain)
        self.limit = limit
        self.filled, self.steps, self.turning = None, [], False

    def outcomes(self, node, state):
        old = state.heap
        match node:
            case ("call", name, *_) if name in self.fills and self.name in self.fills[:self.fills.index(name)+1]:
                # The rules below hold once check_fills has proved them.
                raise ValueError(f"review Slop runtime, {self.name} calls {name} before its proof")
            case ("call", "put_byte", at, item):
                place, content = self.term(at, state), self.typed(self.value(item, state), "u8").term
                self.touch(place, 1, state)
                state.heap = overlay(old, place, 1, lambda j: content)
                yield None, state
            case ("call", "word_set", heap, index, item):
                expect(heap, HEAP)
                place, content = 8*self.term(index, state), self.word(item, state)
                self.touch(place, 8, state)
                state.heap = overlay(old, place, 8, content)
                yield None, state
            case ("call", "copy_bytes", to, source, size):
                target, start, n = (self.term(x, state) for x in (to, source, size))
                self.touch(target, n, state)
                self.touch(start, n, state)
                state.heap = overlay(old, target, n, lambda j: old(start+j))
                yield None, state
            case ("call", "clear_byte_range", at, size):
                place, n = self.term(at, state), self.term(size, state)
                self.touch(place, n, state)
                state.heap = overlay(old, place, n, lambda j: z3.IntVal(0))
                yield None, state
            case ("call", "text_to", to, source, size):
                target, text = self.term(to, state), self.typed(self.value(source, state), "Bytes")
                n = self.term(size, state)
                self.touch(target, n, state)
                state.require(n <= text.len.term)
                state.heap = overlay(old, target, n, text.byte)
                yield None, state
            case ("call", "buf_push", buffer, item):
                expect(self.value(buffer, state), Buffer())
                content = self.typed(self.value(item, state), "u8").term
                state.out, state.size = overlay(state.out, state.size, 1, lambda j: content), state.size+1
                yield None, state
            case ("call", name, *args) if name in self.inlined:
                params, returned, body = self.signature(name)
                values = [self.value(arg, state) for arg in args]
                inner = state.fork()
                inner.env = {p: self.typed(x, kind) for (p, kind), x in zip(params.items(), values, strict=True)}
                for result, after in self.follow([body], inner):
                    after.env = dict(state.env)
                    yield self.typed(result, returned), after
            case _:
                yield from super().outcomes(node, state)

    def touch(self, at, size, state):
        """Every read and write has to stay in the words that slices can use."""
        state.require(owned(at, size, self.limit))

    def word(self, node, state):
        """The bytes of a stored word by position, from low to high."""
        if node == number(0):
            return lambda j: z3.IntVal(0)
        leaves = list(nodes(node, "call", "widen"))
        if not leaves:
            content = self.value(node, state)
            expect(getattr(content, "type", None), "word")
            return content.term
        expect(len(leaves), 8)
        bits = z3.BitVecs([f"b{k}" for k in range(8)], 8)
        env = {leaf: z3.ZeroExt(BITS-8, b) for leaf, b in zip(leaves, bits)}
        self.c.prove(f"{self.name} packs eight bytes from low to high", True,
                     self.c.expr(node, env) == z3.Concat(*reversed(bits)))
        return choose([self.term(leaf[2], state) for leaf in leaves])

    def under(self, test, node, state):
        """Evaluate an operand that runs only when the test holds."""
        inner = state.fork(test)
        result = self.scalar(self.value(node, inner))
        state.claims = inner.claims
        state.path += [z3.Implies(test, fact) for fact in inner.path[len(state.path)+1:]]
        if inner.top is not state.top:
            state.top = z3.If(test, inner.top, state.top)
        return result

    def value(self, node, state):
        match node:
            case ("variable", name) if name in state.env:
                return state.env[name]
            case ("number", digits) if digits.isdecimal():
                return Value(None, z3.IntVal(int(digits)))
            case ("unit",):
                return None
            case ("field" | "length", name, part) if part in getattr(state.env.get(name), "__dataclass_fields__", ()):
                return getattr(state.env[name], part)
            case ("negate", a):
                return Value("Bool", z3.Not(self.term(a, state)))
            case ("complement", a):
                return usize(MASK-self.typed(self.value(a, state), "usize").term)
            case ("compare", a, op, b) if op in COMPARE:
                return Value("Bool", COMPARE[op](self.term(a, state), self.term(b, state)))
            case ("both", a, b):
                x = self.term(a, state)
                return Value("Bool", z3.And(x, self.under(x, b, state).term))
            case ("either", a, b):
                x = self.term(a, state)
                return Value("Bool", z3.Or(x, self.under(z3.Not(x), b, state).term))
            case ("branch", test, a, b):
                t = self.term(test, state)
                x, y = self.under(t, a, state), self.under(z3.Not(t), b, state)
                return Value(x.type or y.type, z3.If(t, x.term, y.term))
            case ("call", "usize" | "isize" | "u8" as kind, a):
                x = self.scalar(self.value(a, state))
                if x.type == kind:
                    return x
                least, most = RANGES[kind]
                state.require(z3.And(least <= x.term, x.term <= most))
                return Value(kind, x.term)
            case ("call", "Slice", at, length, cap):
                return Span(self.typed(self.value(at, state), "usize"), self.typed(self.value(length, state), "isize"),
                            self.typed(self.value(cap, state), "isize"))
            case ("call", "alloc", size):
                # check_alloc proves these steps. The program stops when
                # the request does not fit in the rest of the heap.
                if state.top is None:
                    raise ValueError(f"review Slop runtime, unexpected allocation in {self.name}")
                n = self.term(size, state)
                start = state.top
                state.path.append(start+n <= self.limit)
                state.top = start+n
                return usize(start)
            case ("call", "outside"):
                state.path.append(z3.BoolVal(False))
                return usize(z3.IntVal(0))
            case ("call", "has_prefix", a, b):
                # The contract that every translation replays.
                n, length = self.term(a, state), self.term(b, state)
                return Value("Bool", z3.And(0 <= n, n <= length))
            case ("call", "byte_at", at):
                place = self.term(at, state)
                self.touch(place, 1, state)
                return Value("u8", state.heap(place))
            case ("call", "eight_at", at):
                place, heap = self.term(at, state), state.heap
                self.touch(place, 8, state)
                return Value("word", lambda j: heap(place+j))
            case ("index", name, at) if isinstance(state.env.get(name), Text):
                text, i = state.env[name], self.term(at, state)
                state.require(z3.And(0 <= i, i < text.len.term))
                return Value("u8", text.byte(i))
            case ("add" | "sub" as op, a, b) | ("binary", a, op, b):
                return self.arithmetic(op, a, b, state)
        raise ValueError(f"review Slop byte expression {str(node)[:120]}")

    def arithmetic(self, op, a, b, state):
        x = self.value(a, state)
        if getattr(x, "type", None) == "word":
            # Shifting right by whole bytes drops the lowest ones.
            match op, b:
                case ">>", ("number", token) if int(token) in range(8, BITS, 8):
                    drop = int(token)//8
                    return Value("word", lambda j: z3.If(j < 8-drop, x.term(j+drop), 0))
                case "&", ("number", "255"):
                    return Value("u8", x.term(z3.IntVal(0)))
        self.scalar(x)
        match op, b:
            case "&", ("number", token):
                return Value(x.type, x.term % mask_bits(token))
            case "&", ("complement", ("number", token)):
                return Value(x.type, x.term - x.term % mask_bits(token))
            case ">>", ("number", token) if x.type == "usize" and int(token) < BITS:
                return usize(x.term / (1 << int(token)))
            case "<<", ("number", token) if x.type == "usize" and int(token) < BITS:
                # A shift drops the bits past the top. Claim there are none.
                return self.ranged("usize", x.term * (1 << int(token)), state)
            case "/", ("number", token) if int(token) > 0:
                state.require(x.term >= 0)  # Slop rounds toward zero.
                return Value(x.type, x.term / int(token))
            case "add" | "sub" | "*", _:
                y = self.scalar(self.value(b, state))
                action = {"add": operator.add, "sub": operator.sub, "*": operator.mul}[op]
                return self.ranged(x.type or y.type, action(x.term, y.term), state)
        raise ValueError(f"review Slop byte operator {op} with {str(b)[:80]}")

    def ranged(self, kind, term, state):
        if kind not in RANGES:
            raise ValueError(f"review Slop runtime, arithmetic without a type in {self.name}")
        least, most = RANGES[kind]
        fits = z3.And(least <= term, term <= most)
        if kind == "isize":
            state.path.append(fits)  # A length that overflows stops the program here.
        else:
            state.require(fits)
        return Value(kind, term)

    def loop(self, index, lo, hi, body, state):
        """Check one turn from any index. Each turn has to fill the next few bytes of the range."""
        if self.turning or not self.steps or any(any(nodes(tuple(body), exit)) for exit in ("return", "break", "continue")):
            raise ValueError(f"review Slop runtime, loop in {self.name}")
        step = self.steps.pop(0)
        start, stop, done, i = self.term(lo, state), self.term(hi, state), state.done, z3.Int("turn")

        def reached(turn):
            return self.filled(done+abs(step)*(turn-start), step < 0)

        what = {1: "byte loop", 8: "word loop", -1: "backward loop"}[step]
        self.prove(f"{self.name} enters its {what} with the bytes so far", replace(state, claims=[]),
                   start <= stop, *self.same(state, reached(start)))
        turn = replace(state.fork(start <= i, i < stop), claims=[], **reached(i))
        turn.env[index] = usize(i)
        before = turn.fork()
        self.turning = True
        ways = list(self.follow(body, turn))
        self.turning = False
        self.returns(f"{self.name} never stops in its {what}", ways, z3.And(*before.path))
        for _, after in ways:
            for name in {"heap", "top", "out", "size"} - reached(i).keys():
                if getattr(after, name) is not getattr(before, name):
                    raise ValueError(f"review Slop runtime, a loop in {self.name} changes the {name}")
            self.prove(f"{self.name} fills the next part in its {what}", after, *self.same(after, reached(i+1)))
        for name, value in reached(stop).items():
            setattr(state, name, value)
        state.done = done+abs(step)*(stop-start)

    def same(self, state, expected):
        """Compare the whole heap or buffer at an arbitrary position."""
        q = z3.Int("q")
        for name, value in expected.items():
            yield getattr(state, name) == value if name == "size" else getattr(state, name)(q) == value(q)


def check_fills(c, runtime):
    """Copies, clears and text writes fill their range and leave every other byte alone."""
    to, start, n, limit, size = z3.Ints("to from n limit size")
    initial, text = (z3.Function(name, INT, INT) for name in ("initial", "text"))
    region = z3.And(limit <= MAX_WORDS, n <= MAX_INT, owned(to, n, limit), owned(start, n, limit))
    for name, inputs, source, fact in (
        ("copy_bytes", {"to": usize(to), "from": usize(start), "n": usize(n)}, lambda j: initial(start+j), True),
        ("clear_byte_range", {"at": usize(to), "n": usize(n)}, lambda j: z3.IntVal(0), True),
        ("text_to", {"to": usize(to), "t": Text(text, usize(size)), "n": usize(n)}, text, n <= size),
    ):
        def filled(done, backward=False, source=source):
            """The heap once this many bytes have their final value, from either end."""
            first = n-done if backward else 0
            return {"heap": overlay(initial, to+first, done, lambda j: source(first+j))}

        paths = Bytes(c, runtime, z3.And(region, fact), limit)
        paths.filled, paths.steps = filled, [1, 8, 1]
        if name == "copy_bytes":
            paths.steps.append(-1)
        ways = paths.run(name, inputs, initial)
        expect(paths.steps, [])
        paths.returns(name+" never stops for a range inside the heap", ways)
        for k, (_, state) in enumerate(ways, 1):
            paths.prove(f"{name} case {k} fills exactly its range", state, *paths.same(state, filled(n)))
    check_push(Bytes(c, runtime, region, limit), start, n)


def check_push(paths, start, n):
    """A buffer gets each byte of a slice, in order, after whatever it already holds."""
    old, heap = (z3.Function(name, INT, INT) for name in ("output", "initial"))
    size = z3.Int("size")
    s = Span(usize(start), isize(n), isize(z3.Int("cap")))

    def filled(done, backward=False):
        return {"out": overlay(old, size, done, lambda j: heap(start+j)), "size": size+done, "heap": heap}

    paths.filled, paths.steps = filled, [8, 1]
    ways = paths.run("push_slice", {"b": Buffer(), "s": s}, heap, out=old, size=size)
    expect(paths.steps, [])
    paths.returns("push_slice never stops for a range inside the heap", ways)
    for _, state in ways:
        paths.prove("push_slice appends exactly the slice", state, *paths.same(state, filled(n)))


def valid(s, top):
    """A slice keeps its capacity inside the words in use."""
    at, length, cap = s.at.term, s.len.term, s.cap.term
    return z3.And(0 <= length, length <= cap, cap <= MAX_INT, owned(at, cap, top))


def larger(a, b):
    return z3.If(a > b, a, b)


def smaller(a, b):
    return z3.If(a < b, a, b)


def check_slices(c, runtime):
    """Growing, appending and copying keep the right bytes, even when slices overlap."""
    top, limit, n, m, size, p, q, a, b, x = z3.Ints("top limit n m size p q a b x")
    initial, text = (z3.Function(name, INT, INT) for name in ("initial", "text"))
    s, t = (Span(usize(z3.Int(name+".at")), isize(z3.Int(name+".len")), isize(z3.Int(name+".cap")))
            for name in "st")
    literal, empty = Text(text, usize(size)), Span(usize(z3.IntVal(1)), *[isize(z3.IntVal(0))]*2)
    domain = z3.And(128 <= top, top <= limit, limit <= MAX_WORDS, valid(s, top), valid(t, top), 0 <= q,
                    0 <= size, size <= MAX_INT, *(z3.And(-MAX_INT-1 <= k, k <= MAX_INT) for k in (n, m)),
                    *(z3.And(0 <= k, k <= MASK) for k in (p, a, b)), 0 <= x, x <= 255)

    def before(at):
        # Unused words have been zero since the heap was allocated.
        return z3.If(at >= 8*top, 0, initial(at))

    def check(name, inputs, expected, when=True):
        """The last claim describes the heap. Any before it describe the result."""
        ways = paths.run(name, inputs, before, top=top)
        paths.returns(name+" stops only when it has to", ways, when)
        for k, (result, state) in enumerate(ways, 1):
            *shape, contents = expected(result, state)
            if shape:
                paths.prove(f"{name} case {k} gives the right result", state, *shape)
            paths.prove(f"{name} case {k} leaves the right bytes", state, contents)

    def holds(state, *writes):
        """Compare every byte of the heap, not only those the operation should write."""
        heap = before
        for at, length, item in writes:
            heap = overlay(heap, at, length, item)
        return state.heap(q) == heap(q)

    def zero(j):
        return z3.IntVal(0)

    def bytes_of(r):
        return lambda j: before(r.at.term+j)

    def made(r, state, length, cap):
        """A new slice is all zeros. Its address is never nil, even with no storage."""
        return (r.len.term == length, r.cap.term == cap, valid(r, state.top),
                r.at.term > 0, z3.Implies(cap > 0, r.at.term == 8*top),
                holds(state, (r.at.term, cap, zero)))

    def grown(r, state, old, extra, item=None):
        """Stay in place while there is room. Otherwise move to a new block at least twice as large."""
        total = old.len.term+extra
        same = z3.And(r.at.term == old.at.term, r.cap.term == old.cap.term, state.top == top)
        moved = z3.And(r.at.term == 8*top, 8*state.top == r.at.term+r.cap.term, r.cap.term >= 2*old.cap.term)
        writes = [(r.at.term, old.len.term, bytes_of(old))]
        if item is not None:
            writes.append((r.at.term+old.len.term, extra, item))
        return (r.len.term == total, valid(r, state.top), z3.If(total <= old.cap.term, same, moved),
                holds(state, *writes))

    def room(old, extra):
        """Growing never needs more than twice the bytes, rounded up."""
        total = old.len.term+extra
        return z3.Or(total <= old.cap.term, 8*top + 2*larger(total, old.cap.term) + 16 <= 8*limit)

    paths = Bytes(c, runtime, domain, limit)
    expect(paths.run("outside", {}, initial), [])
    check("make_bytes", {"n": isize(n), "c": isize(m)}, lambda r, state: made(r, state, n, m),
          z3.And(0 <= n, n <= m, top+(m+7)/8 <= limit))
    check("make_byte_list", {"n": isize(n)}, lambda r, state: made(r, state, n, n),
          z3.And(0 <= n, top+(n+7)/8 <= limit))
    check("grown_bytes", {"s": s, "n": isize(size)}, lambda r, state: grown(r, state, s, size), room(s, size))
    # A negative count has to stop the program, never shorten the slice.
    check("append_zero_bytes", {"s": s, "n": isize(n)},
          lambda r, state: (0 <= n, *grown(r, state, s, n, zero)), z3.And(0 <= n, room(s, n)))
    check("append_byte", {"s": s, "x": Value("u8", x)},
          lambda r, state: grown(r, state, s, 1, lambda j: x), room(s, 1))
    check("append_bytes", {"s": s, "t": t},
          lambda r, state: grown(r, state, s, t.len.term, bytes_of(t)), room(s, t.len.term))
    check("append_text", {"s": s, "t": literal},
          lambda r, state: grown(r, state, s, size, text), room(s, size))
    check("bytes_from_text", {"s": literal},
          lambda r, state: grown(r, state, empty, size, text), room(empty, size))

    check("array_of_bytes", {"s": s, "n": isize(n)},
          lambda r, state: (n <= s.len.term, r.term == top, holds(state, (8*top, n, bytes_of(s)))),
          z3.And(0 <= n, n <= s.len.term, top+(n+7)/8 <= limit))

    both, fits = smaller(s.len.term, t.len.term), smaller(s.len.term, size)
    # The rest leave the heap cursor alone, so they run even when no word is free.
    check("copy_byte_slice", {"to": s, "from": t},
          lambda r, state: (r.term == both, holds(state, (s.at.term, both, bytes_of(t)))))
    check("copy_text", {"to": s, "t": literal},
          lambda r, state: (r.term == fits, holds(state, (s.at.term, fits, text))))
    check("clear_bytes", {"s": s}, lambda _, state: (holds(state, (s.at.term, s.len.term, zero)),))
    check("word_pointer", {"p": usize(p)}, lambda r, state: (8*r.term == p, holds(state)), p % 8 == 0)

    # This width tells swap_items to swap single bytes.
    paths = Bytes(c, runtime, z3.And(domain, a < s.len.term, b < s.len.term), limit)
    first, second = s.at.term+a, s.at.term+b
    check("swap_items", {"at": s.at, "w": usize(z3.IntVal(MASK)), "i": usize(a), "j": usize(b)},
          lambda _, state: (holds(state, (first, 1, lambda j: before(second)), (second, 1, lambda j: before(first))),))


def check_bytes(c, runtime):
    expect(runtime.definition("Slice"), SLICE)
    check_accessors(c, runtime)
    check_fills(c, runtime)
    check_slices(c, runtime)
