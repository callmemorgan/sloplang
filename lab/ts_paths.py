"""Follow every path through a function in the translator's Slop runtime.

Paths takes a function apart into its statements. Integers adds the arithmetic
on lengths and addresses. A subclass knows what the heap holds and what each
operation on it does.
"""

from dataclasses import dataclass, field, replace
import operator

import z3

from lab.ts_heap import BITS, MASK, OPTIONS, expect


INT = z3.IntSort()
MAX_INT = (1 << (BITS-1))-1
RANGES = {"usize": (0, MASK), "isize": (-MAX_INT-1, MAX_INT), "u8": (0, 255)}
HEAP = ("field", "self", "h")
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
        self.c, self.runtime, self.logic, self.facts = c, runtime, logic, [domain]
        self.name = None

    @property
    def domain(self):
        return z3.And(*self.facts)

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
                sides = [(state.fork(fact), arm) for fact, arm in ((taken, [yes]), (z3.Not(taken), no))]
                sides = [(side, arm) for side, arm in sides if self.possible(side)]
                if not sides:
                    self.stop(state)
                for side, arm in sides:
                    yield from self.follow([*arm, *rest], side)
            case ("range_loop", index, lo, hi, *body):
                self.loop(index, lo, hi, body, state)
                yield from self.follow(rest, state)
            case ("call", "trap", _) | ("call", "assert", ("no",), _):
                self.stop(state)
            case _ if rest:
                for _, after in self.outcomes(step, state):
                    yield from self.follow(rest, after)
            case _:
                yield from self.outcomes(step, state)

    def stop(self, state):
        """Nothing follows on this path, but its claims still have to hold."""
        self.settle(f"{self.name} stays within bounds until it stops", state)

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


def overlay(old, start, size, item):
    """The heap after writing a range. item gives each byte by its distance from the start."""
    return lambda q: z3.If(z3.And(start <= q, q < start+size), item(q-start), old(q))


def larger(a, b):
    return z3.If(a > b, a, b)


def smaller(a, b):
    return z3.If(a < b, a, b)


def mask_bits(token):
    """Return 2**k for a literal mask of k low bits."""
    size = int(token)+1
    if size & (size-1):
        raise ValueError(f"review Slop byte expression, mask {token}")
    return size


class Integers(Paths):
    """Follow slice operations in exact integers. The heap is a function from an address to what it holds."""

    units = ""      # What the heap holds at an address.
    turns = {}      # A name for each kind of loop, by how much one turn fills. Backward loops are negative.
    inlined = set() # Functions to follow at each call instead of relying on a rule.

    def __init__(self, c, runtime, domain, limit):
        super().__init__(c, runtime, "QF_UFLIA", domain)
        self.limit = limit
        self.filled, self.steps, self.turning = None, [], False

    def outcomes(self, node, state):
        match node:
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
            case ("add" | "sub" as op, a, b) | ("binary", a, op, b):
                return self.arithmetic(op, self.value(a, state), b, state)
        raise ValueError(f"review Slop expression {str(node)[:120]}")

    def arithmetic(self, op, x, b, state):
        """Combine a value with an operand that is still to be evaluated."""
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
        raise ValueError(f"review Slop operator {op} with {str(b)[:80]}")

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
        """Check one turn from any index. Each turn has to fill the next part of the range."""
        if self.turning or not self.steps or any(any(nodes(tuple(body), exit)) for exit in ("return", "break", "continue")):
            raise ValueError(f"review Slop runtime, loop in {self.name}")
        step = self.steps.pop(0)
        start, stop, done, i = self.term(lo, state), self.term(hi, state), state.done, z3.Int("turn")

        def reached(turn):
            return self.filled(done+abs(step)*(turn-start), step < 0)

        what = self.turns[step]
        self.prove(f"{self.name} enters its {what} with the {self.units} so far", replace(state, claims=[]),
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
