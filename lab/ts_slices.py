"""Proofs for slices whose elements fill whole words.

The runtime takes the width of an element as an argument, so addresses depend
on a length times a width. The solver sees each of these products as a function
of the length. A few facts about products are proved once. After that they may
describe the function for any lengths that come up.
"""

import z3

from lab.ts_heap import MASK, MAX_WORDS, expect
from lab.ts_paths import HEAP, INT, MAX_INT, Integers, Span, isize, larger, overlay, smaller, usize


RESERVED = 128  # Words that the runtime keeps for itself.


def alone(size, width, n):
    return z3.And(z3.Implies(z3.Or(width == 0, n == 0), size(n) == 0),
                  z3.Implies(z3.And(width > 0, n >= 0), size(n) >= n))


def ordered(size, width, m, n):
    return z3.And(z3.Implies(m < n, size(m)+width <= size(n)), z3.Implies(n < m, size(n)+width <= size(m)))


def joined(size, m, n, total):
    return z3.Implies(m+n == total, size(m)+size(n) == size(total))


def check_products(c):
    """The facts above hold when size multiplies by a width."""
    m, n, total, w = z3.Ints("m n total w")

    def size(k):
        return k*w

    for name, fact in (("elements take no words if they are empty and at least one each otherwise", alone(size, w, n)),
                       ("a smaller number leaves room for another element", ordered(size, w, m, n)),
                       ("two runs of elements take as much room as one", joined(size, m, n, total))):
        c.prove(name, w >= 0, fact, logic="QF_NIA", witness={w: 3})


def owned(at, size, limit):
    """A range in the words that slices can use. An empty range can have any address."""
    return z3.And(0 <= at, at <= MASK, 0 <= size, z3.Or(size == 0, z3.And(RESERVED <= at, at+size <= limit)))


class Elements(Integers):
    """The operations on a heap of whole words."""

    units = "words"
    turns = {1: "word loop"}
    inlined = {"grown", "make_slice", "count"}

    def __init__(self, c, runtime, domain, limit, width):
        super().__init__(c, runtime, domain, limit)
        self.width, self.size, self.lengths = width, z3.Function("size", INT, INT), []

    def room(self, n):
        """The words that n elements take. This also adds what that says about the lengths so far."""
        n, size = z3.simplify(n), self.size
        if not any(n.eq(m) for m in self.lengths):
            self.lengths.append(n)
            self.facts.append(alone(size, self.width, n))
            for x in self.lengths:
                self.facts.append(ordered(size, self.width, x, n))
                self.facts += [joined(size, *sums) for y in self.lengths for sums in ((x, y, n), (x, n, y))
                               if z3.is_true(z3.simplify(sums[0]+sums[1] == sums[2]))]
        return size(n)

    def touch(self, at, size, state):
        """Every read and write has to stay in the words that slices can use."""
        state.require(owned(at, size, self.limit))

    def outcomes(self, node, state):
        old = state.heap
        match node:
            case ("call", "word_set", heap, index, item):
                expect(heap, HEAP)
                at, content = self.term(index, state), self.typed(self.value(item, state), "usize").term
                self.touch(at, 1, state)
                state.heap = overlay(old, at, 1, lambda j: content)
                yield None, state
            case ("call", "copy_words", to, source, size):
                target, start, n = (self.term(x, state) for x in (to, source, size))
                self.touch(target, n, state)
                self.touch(start, n, state)
                state.heap = overlay(old, target, n, lambda j: old(start+j))
                yield None, state
            case ("call", "clear_frame", at, size):
                place, n = self.term(at, state), self.term(size, state)
                self.touch(place, n, state)
                state.heap = overlay(old, place, n, lambda j: z3.IntVal(0))
                yield usize(place), state
            case _:
                yield from super().outcomes(node, state)

    def value(self, node, state):
        match node:
            case ("call", "word_get", heap, index):
                expect(heap, HEAP)
                at = self.term(index, state)
                self.touch(at, 1, state)
                return usize(state.heap(at))
        return super().value(node, state)

    def arithmetic(self, op, x, b, state):
        if op == "*" and b == ("variable", "w") and state.env["w"].term.eq(self.width):
            n = self.room(self.typed(x, "usize").term)
            state.path.append(n <= MASK)  # A product that overflows stops the program here.
            return usize(n)
        return super().arithmetic(op, x, b, state)


def check_elements(c, runtime):
    """Growing, appending, copying and swapping keep the right words for elements of any width."""
    check_products(c)
    top, limit, n, m, extra, source, q, a, b, w = z3.Ints("top limit n m extra source q a b w")
    initial = z3.Function("initial", INT, INT)
    s, t = (Span(usize(z3.Int(name+".at")), isize(z3.Int(name+".len")), isize(z3.Int(name+".cap")))
            for name in "st")
    domain = z3.And(RESERVED <= top, top <= limit, limit <= MAX_WORDS, 0 <= w, w <= MASK, 0 <= q,
                    *(z3.And(-MAX_INT-1 <= k, k <= MAX_INT) for k in (n, m)))
    paths = Elements(c, runtime, domain, limit, w)
    room, width = paths.room, usize(w)

    def before(at):
        # Unused words have been zero since the heap was allocated.
        return z3.If(at >= top, 0, initial(at))

    def check(name, inputs, expected, when=lambda: True, given=True):
        """The last claim describes the heap. Any before it describe the result."""
        paths.facts, paths.lengths = [domain], []
        paths.facts += [valid(s, top), valid(t, top), given]
        needed = when()
        ways = paths.run(name, inputs, before, top=top)
        paths.returns(name+" stops only when it has to", ways, needed)
        for k, (result, state) in enumerate(ways, 1):
            *shape, contents = expected(result, state)
            if shape:
                paths.prove(f"{name} case {k} gives the right result", state, *shape)
            paths.prove(f"{name} case {k} leaves the right words", state, contents)

    def valid(s, top):
        """A slice keeps its capacity inside the words in use."""
        at, length, cap = s.at.term, s.len.term, s.cap.term
        return z3.And(0 <= length, length <= cap, cap <= MAX_INT, room(length) <= room(cap), owned(at, room(cap), top))

    def holds(state, *writes):
        """Compare every word of the heap, not only those the operation should write."""
        heap = before
        for at, length, item in writes:
            heap = overlay(heap, at, length, item)
        return state.heap(q) == heap(q)

    def zero(j):
        return z3.IntVal(0)

    def words_of(r):
        return lambda j: before(r.at.term+j)

    def made(r, state, length, cap):
        """A new slice is all zeros. Its address is never nil, even with no storage."""
        return (r.len.term == length, r.cap.term == cap, valid(r, state.top),
                r.at.term > 0, z3.Implies(room(cap) > 0, r.at.term == top),
                holds(state, (r.at.term, room(cap), zero)))

    def grown(r, state, more, item=None):
        """Stay in place while there is room. Otherwise move to a new block with a quarter more room."""
        total, start = s.len.term+more, room(s.len.term)
        same = z3.And(r.at.term == s.at.term, r.cap.term == s.cap.term, state.top == top)
        moved = z3.And(r.at.term == top, state.top == top+room(r.cap.term), 4*r.cap.term >= 5*s.cap.term)
        # Elements without a size need no block.
        empty = z3.And(r.at.term > 0, state.top == top)
        writes = [(r.at.term, start, words_of(s))]
        if item is not None:
            writes.append((r.at.term+start, room(more), item))
        return (r.len.term == total, valid(r, state.top),
                z3.If(total <= s.cap.term, same, z3.If(w == 0, empty, moved)), holds(state, *writes))

    def fits(more):
        """Growing never needs more than twice the elements, or four."""
        total, cap = s.len.term+more, s.cap.term
        return z3.And(total <= MAX_INT, z3.Or(room(total) <= room(cap), top+room(larger(4, 2*larger(total, cap))) <= limit))

    check("make_slice", {"n": isize(n), "c": isize(m), "w": width}, lambda r, state: made(r, state, n, m),
          lambda: z3.And(0 <= n, n <= m, top+room(m) <= limit))
    check("make_list", {"n": isize(n), "w": width}, lambda r, state: made(r, state, n, n),
          lambda: z3.And(0 <= n, top+room(n) <= limit))
    check("copied", {"from": usize(source), "n": usize(extra)},
          lambda r, state: (r.term == top, state.top == top+extra,
                            holds(state, (top, extra, lambda j: before(source+j)))),
          lambda: top+extra <= limit, given=owned(source, extra, top))
    # Its callers never pass a negative count.
    check("grown", {"s": s, "n": isize(n), "w": width}, lambda r, state: grown(r, state, n), lambda: fits(n), given=0 <= n)
    # Here a negative count has to stop the program, never shorten the slice.
    check("append_zero", {"s": s, "n": isize(n), "w": width},
          lambda r, state: (0 <= n, *grown(r, state, n, zero)), lambda: z3.And(0 <= n, fits(n)))
    check("append_all", {"s": s, "t": t, "w": width},
          lambda r, state: grown(r, state, t.len.term, words_of(t)), lambda: fits(t.len.term))

    both = smaller(s.len.term, t.len.term)
    # The rest leave the heap cursor alone, so they run even when no word is free.
    check("copy_slice", {"to": s, "from": t, "w": width},
          lambda r, state: (r.term == both, holds(state, (s.at.term, room(both), words_of(t)))))

    paths.filled, paths.steps = lambda done, backward: {"heap": overlay(before, s.at.term, done, zero)}, [1]
    check("clear_slice", {"s": s, "w": width}, lambda _, state: (holds(state, (s.at.term, room(s.len.term), zero)),))

    def swapped(done, backward=False):
        first, second = s.at.term+room(a), s.at.term+room(b)
        heap = overlay(before, first, done, lambda j: before(second+j))
        return {"heap": overlay(heap, second, done, lambda j: before(first+j))}

    paths.filled, paths.steps = swapped, [1]
    # The largest width stands for single bytes, which have a proof of their own.
    check("swap_items", {"at": s.at, "w": width, "i": usize(a), "j": usize(b)},
          lambda _, state: (state.heap(q) == swapped(w)["heap"](q),),
          given=z3.And(w < MASK, *(z3.And(0 <= k, k < s.len.term) for k in (a, b))))
    expect(paths.steps, [])
