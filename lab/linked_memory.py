"""The one memory of linked code, as a value that changes along each path.

A load asks which earlier write its address meets and what was there before
all of them. The answer names only bytes of memories with no known contents,
so neither the solver nor the kernels need to know about a write. Those
memories are the one at the start of the call and one for each loop that
writes, at the start of an arbitrary iteration.

A region is a slice argument, given as its address and length. The code
refuses a call where a writable one overlaps another, so a write to one
region changes no byte of the rest. Each writable region therefore has a
history of its own. It holds the memory as it would be if nobody had written
to the other regions. Inside the region that is what the memory really holds.
Outside it a history can differ from the memory, so facts about one region
must never be used for a byte of another.
"""

from dataclasses import dataclass, field

from . import machine_words, replay_terms
from .address_ranges import operands


def same(left, right):
    """Whether two regions are the same argument. Each has an address of its own."""
    return left[0].eq(right[0])


def linear(ops, term):
    """A sum as the multiple of each part, with the constant under None."""
    bare, total, parts = ops is replay_terms, {}, {}
    if not bare:
        from .integer_terms import OPS
    todo = [(term, 1)]
    while todo:
        term, k = todo.pop()
        if ops.is_int_value(term):
            total[None] = total.get(None, 0) + k*term.as_long()
            continue
        op, args = (term.op, term.args) if bare else (OPS.get(term.decl().kind(), (None,))[0], term.children())
        if op == "+":
            todo.extend((arg, k) for arg in args)
        elif op == "-":
            todo.extend(((args[0], k), *((arg, -k) for arg in args[1:])))
        elif op == "neg":
            todo.append((args[0], -k))
        elif op == "*" and len(args) == 2 and any(map(ops.is_int_value, args)):
            factor, other = args if ops.is_int_value(args[0]) else args[::-1]
            todo.append((other, k*factor.as_long()))
        else:
            key = tuple(replay_terms.encode_value(term)) if bare else term.get_id()
            parts[key] = term
            total[key] = total.get(key, 0) + k
    return {key: n for key, n in total.items() if n}, parts


def distance(ops, left, right):
    """How far one address lies past another, if that is the same for every input."""
    total, _ = linear(ops, left-right)
    return total.get(None, 0) if total.keys() <= {None} else None


def further(ops, address, n):
    """An address some bytes past another. Add the constants first, so it looks the same as in a contract about the byte."""
    if not n:
        return address
    op, args = operands(ops, address)
    if op == "+" and len(args) == 2 and ops.is_int_value(args[1]):
        return args[0] + (args[1].as_long()+n)
    return address+n


def split(proof, word, size):
    """The bytes that a store writes, lowest first.

    A word put together from several fields is a sum. If no two fields reach
    into the same byte, nothing carries and each byte comes from one of them.
    """
    ops, word = proof.ops, proof.simplify(word)
    for bits in (32, 64):
        # Bits above the word never reach a byte of it.
        if bits >= 8*size and (sum_ := machine_words.unwrapped(ops, word, bits)) is not None:
            word = sum_

    def byte(term, i):
        return proof.simplify((term / 256**i if i else term) % 256)

    total, parts = linear(ops, word)
    owners = {}
    for key, n in total.items() if size > 1 and len(total) > 1 else ():
        if key is None:
            term, low, high = ops.IntVal(n), n & -n, n+1
        else:
            term, bound = machine_words.bounded(ops, parts[key], proof.parts)
            # Only the power of two in a factor moves the field. 257 times a byte also fills the lowest one.
            low, high = (n & -n)*machine_words.low_zeros(ops, term), 256**size if bound is None else n*(bound-1)+1
        if n < 0:
            return tuple(byte(word, i) for i in range(size))
        for i in range(size):
            if low < 256**(i+1) and high > 256**i:
                if i in owners:
                    return tuple(byte(word, i) for i in range(size))
                # Division by the whole factor keeps the field itself in sight.
                step = 256**i
                owners[i] = (ops.IntVal(n // step % 256) if key is None else byte(term, 0) if n == step else
                             proof.simplify(term / (step//n) % 256) if step % n == 0 else byte(term*n, i))
    if owners:
        return tuple(owners.get(i, ops.IntVal(0)) for i in range(size))
    return tuple(byte(word, i) for i in range(size))


class Query:
    """One question about a memory. A load can also settle on its path which write it meets."""

    def __init__(self, ops, region=None, settle=None):
        self.ops = ops
        self.region = region
        self.settle = settle or (lambda claim: False)
        self.cells = []  # the bytes of unknown memories in the answer
        self.seen = {}

    def byte(self, memory, address):
        # Two paths can share most of their history.
        if (key := id(memory)) not in self.seen:
            self.seen[key] = memory.at(self, address)
        return self.seen[key]

    def elsewhere(self, write):
        """Whether this write is missing from the history of the region in question."""
        return self.region is not None and write.region is not None and not same(self.region, write.region)


class Memory:
    def eq(self, other):
        return self is other

    def within(self, region):
        """The history of one region, for a contract to read by address.

        The source checker makes sure that no promise depends on an index
        outside its slice.
        """
        return View(self, region)


@dataclass(frozen=True)
class View:
    memory: Memory
    region: tuple

    def __getitem__(self, address):
        return Query(self.memory.ops, self.region).byte(self.memory, address)


@dataclass(frozen=True, eq=False)
class Unknown(Memory):
    """What the caller left behind, except that each of some regions can hold anything."""

    ops: object
    initial: object
    changed: tuple = ()  # pairs of a region and an array

    def at(self, query, address):
        def cell(array):
            query.cells.append(array[address])
            return query.cells[-1]

        if not self.changed:
            return cell(self.initial)
        if query.region is not None:
            array, = (array for region, array in self.changed if same(region, query.region))
            return cell(array)
        ops, result = self.ops, cell(self.initial)
        for (start, length), array in self.changed:
            inside = ops.And(start <= address, address < start+length)
            if not query.settle(ops.Not(inside)):
                result = ops.If(inside, cell(array), result)
        return result


@dataclass(frozen=True, eq=False)
class Stored(Memory):
    """Some bytes in a row, each less than 256."""

    before: Memory
    region: tuple | None  # the slice that holds all of them, if there is only one candidate
    address: object
    word: object
    bytes: tuple

    @property
    def ops(self):
        return self.before.ops

    def at(self, query, address):
        if query.elsewhere(self):
            return query.byte(self.before, address)
        ops, size = self.ops, len(self.bytes)
        gap = distance(ops, address, self.address)
        if gap is not None and 0 <= gap < size:
            return self.bytes[gap]
        prior = query.byte(self.before, address)
        if gap is not None or query.settle(ops.Or(address < self.address, address >= self.address+size)):
            return prior
        for i in reversed(range(size)):
            prior = ops.If(address == (self.address+i if i else self.address), self.bytes[i], prior)
        return prior


@dataclass(frozen=True, eq=False)
class Filled(Memory):
    """A range written at once. The new byte is a function of its address."""

    before: Memory
    region: tuple | None
    start: object
    length: object
    source: object = field(repr=False)

    @property
    def ops(self):
        return self.before.ops

    def at(self, query, address):
        if query.elsewhere(self):
            return query.byte(self.before, address)
        ops = self.ops
        inside = ops.And(self.start <= address, address < self.start+self.length)
        prior = query.byte(self.before, address)
        return prior if query.settle(ops.Not(inside)) else ops.If(inside, self.source(address), prior)


@dataclass(frozen=True, eq=False)
class Either(Memory):
    """Two paths meet again. The first one applies if its guard holds."""

    guard: object
    yes: Memory
    no: Memory

    @property
    def ops(self):
        return self.yes.ops

    def at(self, query, address):
        yes, no = query.byte(self.yes, address), query.byte(self.no, address)
        return yes if yes is no or yes.eq(no) else self.ops.If(self.guard, yes, no)


def merge(ops, guard, yes, no):
    return Either(guard, yes, no) if isinstance(yes, Memory) else ops.If(guard, yes, no)
