"""Check RV64IMC functions using the standard Linux calling convention.

A register always holds 64 bits. The convention sign-extends every 32-bit
value to fill them, even an unsigned one, and so do the instructions that end
in W. Compilers rely on that. They compare two 32-bit words with a branch on
the full registers, for example. So assume it of each argument, and prove it
of each result.
"""

from copy import copy
from dataclasses import dataclass, replace
import operator

from . import arm64_proof, codeproof, elf_library, machine_words, native_proof, riscv64_flow as flow, wasm_loops
from .arm64_proof import native_profile, prove
from .contracts import truncating_division
from .x86_proof import logical, product, signed


SMALL, WORD, HALF, FULL = 1 << 31, 1 << 32, 1 << 63, 1 << 64
ARGUMENTS = range(10, 18)
# T0 to T6 and the argument registers. A function has to preserve the others.
VOLATILE = {5, 6, 7, *ARGUMENTS, 28, 29, 30, 31}


@dataclass(frozen=True, eq=False)
class Register:
    """What a register holds, and the shortest word that settles all 64 bits.

    A plain value is the whole register and stays below its limit. An extended
    one is a 32-bit word, and the upper half repeats its top bit. Below 2**31
    the two say the same.
    """

    value: object
    limit: int = FULL
    extended: bool = False
    exact: object = None  # The register as a signed integer, for a sum or product that cannot wrap.
    origin: tuple = ()    # The operation and its operands, for a later instruction that belongs to it.

    @property
    def word(self):
        """Whether the lower half settles the upper half."""
        return self.extended or self.limit <= SMALL

    @property
    def bits(self):
        """The width that keeps everything known here through a loop."""
        return 32 if self.extended else next((bits for bits in (1, 8, 16, 31) if self.limit <= 1 << bits), 64)


class Scan(wasm_loops.Trial):
    """Follow a loop only to see how wide each register is when it starts over."""

    loads = 0

    def load(self, *args):
        # With the same name for two bytes, their difference would be a constant that fits any width.
        self.loads += 1
        return self.ops.Int(f"scan_load_{self.loads}")

    def store(self, *args):
        return self.start


def remembered(ask):
    """Answer each question about a register once. The next one can use it twice, and so on."""
    def answer(self, held, *args):
        key = ask, held, args
        if key not in self.answers:
            self.answers[key] = ask(self, held, *args)
        return self.answers[key]
    return answer


class Machine(arm64_proof.Machine):
    Text, Flow = flow.Text, flow.Flow

    def __init__(self, proof, code):
        self.proof, self.ops = proof, proof.ops
        proof.extends = True
        self.code = code
        self.pos = 0
        self.path = self.ops.BoolVal(True)
        self.memory = proof.start
        self.answers = {}
        if len(proof.params) > (8 if proof.regions else 6):
            self.invalid("too many arguments")
        self.regs = {reg: self.entering(word, bits) for reg, word, bits in zip(ARGUMENTS, proof.raw, proof.params)}

    # Registers

    @staticmethod
    def entering(word, bits):
        return Register(word, 1 << bits, bits == 32)

    def constant(self, n):
        n %= FULL
        if n >= FULL-SMALL:
            return Register(self.ops.IntVal(n % WORD), WORD, True)
        return Register(self.ops.IntVal(n), n+1)

    def flag(self, test):
        return Register(self.ops.If(test, self.ops.IntVal(1), self.ops.IntVal(0)), 2)

    def mask(self, test):
        """All ones or zero. An AND or OR with it takes the place of a conditional move."""
        return Register(self.ops.If(test, self.ops.IntVal(WORD-1), self.ops.IntVal(0)), WORD, True)

    def kept(self, total, limit, bits, **facts):
        """The lowest bits of an integer from zero up to a limit."""
        if limit > 1 << bits:
            total, limit = total % (1 << bits), 1 << bits
        return Register(total, WORD, True, **facts) if bits == 32 and limit > SMALL else Register(total, limit, **facts)

    def held(self, reg):
        if not reg:
            return self.constant(0)
        if reg not in self.regs:
            self.invalid("read of unspecified register bits")
        return self.regs[reg]

    def put(self, reg, held):
        if not reg:
            return
        if reg not in VOLATILE:
            self.invalid("reserved or callee-saved register")
        n = self.known(held)
        self.regs[reg] = held if n is None else self.constant(n)

    def known(self, held):
        """A constant, below zero if it is an extended one with its top bit set. Otherwise None."""
        n = machine_words.constant(self.ops, held.value)
        return n if n is None or n < SMALL or not held.extended else n-WORD

    def test(self, held):
        """The condition behind a flag or a mask, or None."""
        if held.limit == 2:
            return machine_words.predicate_bit(self.ops, held.value)
        if held.extended and (sides := self.sides(held)):
            test, yes, no = sides
            if (yes, no) in ((-1, 0), (0, -1)):
                return test if yes else self.ops.Not(test)
        return None

    def sides(self, held):
        """The test and both numbers of a register that a comparison chose between two, or None."""
        if not (parts := machine_words.choice(self.ops, held.value)):
            return None
        yes, no = (machine_words.constant(self.ops, side) for side in parts[1:])
        if yes is None or no is None:
            return None
        return parts[0], *(n-WORD if held.extended and n >= SMALL else n for n in (yes, no))

    def tests(self, x, y):
        """The conditions behind two flags, or nothing."""
        found = [test for held in (x, y) if held.limit == 2 and (test := self.test(held)) is not None]
        return found if len(found) == 2 else []

    def limit(self, held, bits):
        """No value of these lowest bits reaches this."""
        return min(1 << bits, FULL if held.extended and bits > 32 else held.limit)

    def part(self, held, bits):
        """The lowest bits, as an unsigned integer."""
        value, limit = held.value, held.limit
        if held.extended and bits > 32:
            if (n := self.known(held)) is not None:
                value = self.ops.IntVal(n % FULL)
            elif (test := self.test(held)) is not None:
                value = self.ops.If(test, self.ops.IntVal(FULL-1), self.ops.IntVal(0))
            else:
                value = self.ops.If(value < SMALL, value, value+(FULL-WORD))
            limit = FULL
        return value if limit <= 1 << bits else value % (1 << bits)

    def signed(self, held, bits=64):
        """The lowest 32 or all 64 bits, as a signed integer."""
        if bits == 32 and not held.word:
            return signed(self.ops, self.part(held, 32), 32)
        if held.exact is not None:
            return held.exact
        if held.limit <= (SMALL if held.extended else HALF):
            return held.value
        if (n := self.known(held)) is not None:
            return self.ops.IntVal(n if n < HALF else n-FULL)
        if held.extended and (test := self.test(held)) is not None:
            return self.ops.If(test, self.ops.IntVal(-1), self.ops.IntVal(0))
        return signed(self.ops, held.value, 32 if held.extended else 64)

    def span(self, held):
        """The lowest and highest signed integer that this register can hold, or more than it can."""
        if (n := self.known(held)) is not None:
            n = n if n < HALF else n-FULL
            return n, n
        if held.origin[:1] == ("field",):
            half = 1 << held.origin[1]-1
            return -half, half-1
        return (-SMALL, SMALL-1) if held.extended else (0, held.limit-1) if held.limit <= HALF else (-FULL, FULL)

    def choose(self, test, yes, no):
        """A register that equals one of two others."""
        plain, origin = not yes.extended and not no.extended, ("choice", test, yes, no)
        if plain or yes.word and no.word:
            return Register(self.ops.If(test, yes.value, no.value), max(yes.limit, no.limit), not plain, origin=origin)
        return Register(self.ops.If(test, self.part(yes, 64), self.part(no, 64)), origin=origin)

    def either(self, held, ask):
        """The answer to a question about a register that is one of two numbers, or None."""
        if not (sides := self.sides(held)):
            return None
        test, *sides = sides
        yes, no = (bool(ask(side)) for side in sides)
        return self.ops.BoolVal(yes) if yes == no else test if yes else self.ops.Not(test)

    # Comparisons

    def pair(self, left, right):
        """Two registers as words that keep their order, signed or not, and the width of those."""
        bits = 32 if left.word and right.word else 64
        return self.part(left, bits), self.part(right, bits), bits

    @remembered
    def nonzero(self, held, bits=64):
        """Whether any of these lowest bits is set."""
        ops = self.ops
        if (n := self.known(held)) is not None:
            return ops.BoolVal(n % (1 << bits) != 0)
        if (test := self.test(held)) is not None:
            return test
        if (found := self.either(held, lambda n: n % (1 << bits))) is not None:
            return found
        kind, *facts = held.origin or (None,)
        if kind == "or":
            return ops.Or(*(self.nonzero(term, bits) for term in facts[1:]))
        if kind == "low":
            return self.nonzero(facts[1], min(bits, facts[0]))
        if kind in ("sub", "xor"):
            # Only two equal numbers have no difference, and it is how compilers compare them.
            width, x, y = facts
            bits = min(bits, width)
            if bits == 64 or bits == 32 and x.word and y.word:
                return ops.Not(self.equal(x, y))
            return self.part(x, bits) != self.part(y, bits)
        if kind == "right" and bits == 64:
            return self.reaches(*facts)
        if kind == "upper" and bits == 64:
            total, power = facts
            return total >= power
        return (held.value if bits >= (32 if held.extended else 64) else self.part(held, bits)) != 0

    @remembered
    def reaches(self, held, bits, power):
        """Whether these lowest bits, as an unsigned integer, are at least this power of two."""
        if held.origin[:1] == ("or",):
            # Two numbers are both below it exactly when their OR is.
            return self.ops.Or(*(self.reaches(term, bits, power) for term in held.origin[2:]))
        return self.part(held, bits) >= 1 << power

    @remembered
    def bit(self, held, at):
        """Whether this bit is set. Many instructions only move the bits of their operands or join them one by one."""
        ops = self.ops
        if held.word:
            at = min(at, 31)
        if (n := self.known(held)) is not None:
            return ops.BoolVal(n >> at & 1 == 1)
        if held.limit <= 1 << at:
            return ops.BoolVal(False)
        if (found := self.either(held, lambda n: n >> at & 1)) is not None:
            return found
        kind, *facts = held.origin or (None,)
        if kind in ("and", "or", "xor"):
            x, y = (self.bit(term, at) for term in facts[1:])
            return x != y if kind == "xor" else (ops.And if kind == "and" else ops.Or)(x, y)
        if kind == "left":
            _, source, count = facts
            return self.bit(source, at-count) if at >= count else ops.BoolVal(False)
        if kind == "right":
            source, width, count = facts
            return self.bit(source, at+count) if at+count < width else ops.BoolVal(False)
        if kind == "low":
            return self.bit(facts[1], at)
        if kind == "field":
            width, source = facts
            return self.bit(source, min(at, width-1))
        if held.exact is not None and at == (31 if held.word else 63):
            return held.exact < 0
        test = self.test(held)
        return self.part(held, at+1) >= 1 << at if test is None else test

    def negative(self, held):
        return self.bit(held, 63)

    def equal(self, left, right):
        ops = self.ops
        for held, other in ((left, right), (right, left)):
            if self.known(other) == 0:
                return ops.Not(self.nonzero(held))
            if other.exact is not None and any(wide.exact is not None and wide.exact.eq(other.exact)
                                               for wide in self.widened(held)):
                return self.fits(other.exact, 32)
            # A signed product fits in 64 bits if and only if its upper half
            # repeats the sign of the lower half.
            if held.origin[:1] == ("sign",) and other.origin[:1] == ("high",):
                low, (_, x, y, exact) = held.origin[1], other.origin
                if low.origin[:2] == ("mul", 64) and any(
                        all(self.part(a, 64).eq(self.part(b, 64)) for a, b in zip(low.origin[2:], factors))
                        for factors in ((x, y), (y, x))):
                    return self.fits(exact, 64)
            # A number equals its lowest bits, extended, if and only if it fits in those.
            if held.origin[:1] == ("field",):
                _, width, source = held.origin
                if source is other or source.exact is not None and other.exact is not None and source.exact.eq(other.exact):
                    return self.fits(self.signed(other), width)
        if tests := self.tests(left, right):
            return tests[0] == tests[1]
        a, b, _ = self.pair(left, right)
        return a == b

    def widened(self, held):
        """The 64-bit results of the operation behind a 32-bit one. It equals them if and only if they fit."""
        if held.origin[:2] in (("add", 32), ("sub", 32), ("mul", 32)):
            name, _, x, y = held.origin
            yield self.arithmetic(name, x, y)
            if name != "sub":
                yield self.arithmetic(name, y, x)

    def below(self, left, right):
        """The unsigned comparison behind SLTU, BLTU and BGEU."""
        if self.known(left) == 0:
            return self.nonzero(right)
        if self.known(right) == 1:
            return self.ops.Not(self.nonzero(left))
        a, b, bits = self.pair(left, right)
        if left.origin[:2] == ("add", bits):
            # A sum comes out below one of its terms exactly when it wraps.
            x, y = (self.part(term, bits) for term in left.origin[2:])
            if b.eq(x) or b.eq(y):
                return x+y >= 1 << bits
        if (n := self.known(right)) is not None and n > 0 and n & (n-1) == 0:
            return self.ops.Not(self.reaches(left, 64, n.bit_length()-1))
        if (n := self.known(left)) is not None and n > 0 and n & (n+1) == 0:
            return self.reaches(right, 64, n.bit_length())
        return a < b

    def less(self, left, right):
        """The signed comparison behind SLT, BLT and BGE."""
        if self.known(right) == 0:
            return self.negative(left)
        _, b, bits = self.pair(left, right)
        if left.origin[:2] in (("add", bits), ("sub", bits)):
            name, _, x, y = left.origin
            for term, other in ((x, y), (y, x)) if name == "add" else ((x, y),):
                if b.eq(self.part(term, bits)):
                    # The result drops below the term if the other one lowers it or if
                    # it wraps past the top. Wrapping past the bottom puts it above.
                    change = self.signed(other, bits) if name == "add" else -self.signed(other, bits)
                    total, half = self.signed(term, bits)+change, 1 << (bits-1)
                    return self.ops.Or(self.ops.And(change < 0, total >= -half), total >= half)
        return self.signed(left) < self.signed(right)

    # Arithmetic

    def arithmetic(self, name, x, y):
        """ADD, SUB and MUL on all 64 bits."""
        ops = self.ops
        apply = {"add": operator.add, "sub": operator.sub, "mul": lambda a, b: product(ops, a, b)}[name]
        origin = name, 64, x, y
        if name != "mul" and self.known(y) == 0:
            return x
        if name == "add" and self.known(x) == 0:
            return y
        # The extremes of the exact result come from those of the operands. With two words it always fits.
        ends = [a*b if name == "mul" else a+b if name == "add" else a-b for a in self.span(x) for b in self.span(y)]
        if -HALF <= min(ends) and max(ends) < HALF:
            exact = apply(self.signed(x), self.signed(y))
            if min(ends) >= 0:
                return Register(exact, max(ends)+1, exact=exact, origin=origin)
            extended = min(ends) >= -SMALL and max(ends) < SMALL
            width = WORD if extended else FULL
            return Register(exact % width, width, extended, exact, origin)
        if name != "sub" and not x.extended and not y.extended:
            limit = x.limit+y.limit-1 if name == "add" else (x.limit-1)*(y.limit-1)+1
            return self.kept(apply(x.value, y.value), limit, 64, origin=origin)
        a, b = (self.signed(held) if held.extended or held.exact is not None else self.part(held, 64) for held in (x, y))
        return Register(apply(a, b) % FULL, origin=origin)

    def narrow(self, name, x, y):
        """ADDW, SUBW and MULW keep the lower half of the same result and extend it."""
        wide = self.arithmetic(name, x, y)
        if wide.word:
            return wide
        origin = name, 32, x, y
        a, b = self.part(x, 32), self.part(y, 32)
        n = self.known(y)
        if name == "sub" or name == "add" and n is not None and n <= 0:
            total = a-b if name == "sub" else a+n if n else a  # Adding zero is SEXT.W.
            return Register(total % WORD if n != 0 else total, WORD, True, origin=origin)
        most = self.limit(x, 32)-1, self.limit(y, 32)-1
        if name == "add":
            return self.kept(a+b, sum(most)+1, 32, origin=origin)
        return self.kept(product(self.ops, a, b), most[0]*most[1]+1, 32, origin=origin)

    def high(self, name, x, y):
        """MULH, MULHSU and MULHU, the upper half of a product."""
        if name == "mulhu":
            # Compilers shift a factor up to get rid of the bits above it. Leave out such powers of two.
            (a, i), (b, j) = self.scaled(x), self.scaled(y)
            total, most, rest = product(self.ops, a.value, b.value), (a.limit-1)*(b.limit-1), 64-i-j
            if rest <= 0:
                return Register(total*(1 << -rest) if rest else total, (most << -rest)+1)
            return Register(total/(1 << rest), (most >> rest)+1, origin=("upper", total, 1 << rest))
        exact = product(self.ops, self.signed(x), self.signed(y) if name == "mulh" else self.part(y, 64))
        return Register(exact / FULL % FULL, origin=("high", x, y, exact) if name == "mulh" else ())

    def scaled(self, held):
        """All 64 bits as a plain number times a power of two, and its exponent."""
        if held.origin[:2] == ("left", 64):
            _, _, source, count = held.origin
            return self.low(source, 64-count), count
        if n := self.known(held):
            n %= FULL
            count = (n & -n).bit_length()-1
            return Register(self.ops.IntVal(n >> count), (n >> count)+1), count
        return Register(self.part(held, 64), self.limit(held, 64)), 0

    def divide(self, name, narrow, x, y):
        """No division traps. By zero, the quotient has every bit set and the remainder is the dividend."""
        ops, bits = self.ops, 32 if narrow else 64
        is_signed = not name.endswith("u")
        a, b = (self.proof.operand(self.signed(held, bits) if is_signed else self.part(held, bits), path=self.path)
                for held in (x, y))
        constant = machine_words.constant(ops, b)
        if constant == 0:
            q, r = ops.IntVal(-1), a
        else:
            d = b if constant is None else constant
            # The lowest integer divided by -1 wraps back to itself.
            q, r = truncating_division(ops, a, d) if is_signed else (a/d, a % d)
            if constant is None:
                q, r = ops.If(b == 0, -1, q), ops.If(b == 0, a, r)
        value = (q if name.startswith("div") else r) % (1 << bits)
        return Register(value, 1 << bits, narrow)

    # Bits

    def low(self, held, bits):
        """Only these lowest bits, as after AND with that many ones."""
        if not held.extended and held.limit <= 1 << bits:
            return held
        return Register(self.part(held, bits), self.limit(held, bits), origin=("low", bits, held))

    @remembered
    def possible(self, held, bits):
        """Which of these lowest bits can be set at all, as a mask."""
        every = (1 << bits)-1
        if (n := self.known(held)) is not None:
            return n & every
        found = every if held.extended and bits > 32 else every & (1 << (held.limit-1).bit_length())-1
        kind, *facts = held.origin or (None,)
        if kind in ("or", "xor", "choice"):
            found &= self.possible(facts[1], bits) | self.possible(facts[2], bits)
        elif kind == "low":
            found &= self.possible(facts[1], min(bits, facts[0]))
        elif kind == "left" and bits <= facts[0]:
            found &= self.possible(facts[1], bits) << facts[2]
        elif kind == "mul" and facts[1] is facts[2]:
            found &= ~2  # A square ends in 00 or 01. Clang can leave that bit out of a mask.
        return found

    def bitwise(self, name, x, y):
        ops = self.ops
        if self.known(x) is not None:
            x, y = y, x
        m, n = self.known(x), self.known(y)
        if m is not None:
            return self.constant({"and": operator.and_, "or": operator.or_, "xor": operator.xor}[name](m, n))
        if n == 0:
            return y if name == "and" else x
        if n == -1:
            return x if name == "and" else y if name == "or" else self.inverted(x)
        if name == "xor" and n == 1 and x.limit == 2 and (test := self.test(x)) is not None:
            return self.flag(ops.Not(test))
        if name == "and" and n is not None and n < 0 and n & -n == -n:
            low, high = self.span(x)
            if n <= low and high < -n:
                return self.choose(self.negative(x), y, self.constant(0))  # Every bit that is left repeats the sign.
        if tests := self.tests(x, y):
            return self.flag({"and": ops.And, "or": ops.Or, "xor": operator.ne}[name](*tests))
        if name == "and" and n is None and 2 in (x.limit, y.limit):
            return self.flag(ops.And(self.bit(x, 0), self.bit(y, 0)))
        if pairs := [(sides, other) for held, other in ((x, y), (y, x)) if (sides := self.sides(held))]:
            # Join the other word with each of the two numbers. A mask goes first, for it keeps or drops that word whole.
            (test, *sides), other = min(pairs, key=lambda pair: {*pair[0][1:]} != {-1, 0})
            return self.choose(test, *(self.bitwise(name, other, self.constant(side)) for side in sides))
        if x.origin[:1] == y.origin[:1] == ("choice",) and x.origin[1].eq(y.origin[1]):
            pairs = [*zip(x.origin[2:], y.origin[2:])]
            if all(0 in (self.known(a), self.known(b)) for a, b in pairs):
                # Two opposite masks and an OR also pick one of two words.
                return self.choose(x.origin[1], *(self.bitwise(name, a, b) for a, b in pairs))
        if name == "and" and n is not None and n > 0 and x.origin[:1] != ("table",):
            if n & (n-1) == 0:
                return self.choose(self.bit(x, n.bit_length()-1), y, self.constant(0))
            if not self.possible(x, n.bit_length()) & ~n:
                return self.low(x, n.bit_length())
        plain = [held.limit for held in (x, y) if not held.extended]
        if name == "and" and plain and min(plain) <= WORD:
            # Only the bits that this operand can have count, and they are all in the lower half.
            limit, width, extended = min(plain), 32, False
            a, b = self.part(x, 32), self.part(y, 32)
            if n is not None and n >= 0:
                if x.origin[:1] == ("table",):
                    # A shifted constant AND a mask leaves very few nonzero cases.
                    _, amount, table = x.origin
                    return Register(self.lookup(amount, [item & n for item in table]), n+1)
                a = x.value  # The mask discards everything above it anyway.
        else:
            width = 32 if x.word and y.word else 64
            extended = width == 32 and len(plain) < 2
            limit = WORD if extended else max(plain) if len(plain) == 2 else FULL
            a, b = self.part(x, width), self.part(y, width)
            if name != "and":
                limit = 1 << (limit-1).bit_length()  # They can set any bit up to the highest one.
        value = None
        if name != "and" and not self.possible(x, width) & self.possible(y, width):
            value = a+b  # Two words that share no bit are easier to add.
        elif name == "or":
            for upper, lower, most in ((a, b, self.limit(y, width)), (b, a, self.limit(x, width))):
                # A branch may have tested for that.
                zeros = machine_words.low_zeros(ops, upper)
                if zeros > 1 and (most <= zeros or self.proof.implied(self.path, lower < zeros)):
                    value = upper+lower
                    break
        if value is None and self.proof.regions:
            value = machine_words.with_flag(ops, name, self.proof.simplify(a), self.proof.simplify(b))
        if value is None:
            value = logical(ops, name, a, b, width)
        return Register(value, limit, extended, origin=(name, 64, x, y))

    def inverted(self, held):
        origin = "xor", 64, held, self.constant(-1)
        if held.word:
            return Register(WORD-1-held.value, WORD, True, None if held.exact is None else -1-held.exact, origin)
        return Register(FULL-1-held.value, origin=origin)

    def shift(self, name, narrow, x, count):
        """A shift by a known count."""
        bits = 32 if narrow else 64
        if not count:
            return self.narrow("add", x, self.constant(0)) if narrow else x
        if name == "sll":
            return self.kept(self.part(x, bits)*(1 << count), (self.limit(x, bits)-1 << count)+1, bits,
                             origin=("left", bits, x, count))
        if name == "sra" and narrow and not x.word:
            x = self.narrow("add", x, self.constant(0))
        if count == bits-1:
            # One bit is left, or copies of it.
            test = self.bit(x, count)
            return self.flag(test) if name == "srl" else replace(self.mask(test), origin=("sign", x))
        if x.origin[:2] == ("left", bits):
            # Shifting left and back is how the base instructions extract and
            # extend a field. Take it from the source instead of undoing the wrap.
            _, _, source, left = x.origin
            field, limit = self.part(source, bits-left), self.limit(source, bits-left)
            if name == "sra":
                field = signed(self.ops, field, bits-left)
            if left > count:
                field, limit = field*(1 << left-count), (limit-1 << left-count)+1
            elif left < count:
                field, limit = field/(1 << count-left), (limit-1 >> count-left)+1
            if name == "srl":
                if source.extended and count-left >= 31:
                    # Only copies of the sign are left.
                    return self.choose(self.bit(source, 31), self.constant((1 << bits-count)-1), self.constant(0))
                return Register(field, limit, origin=("low", bits-left, source) if left == count else ())
            origin = ("field", bits-left, source) if left == count else ()
            width = WORD if bits-count <= 32 else FULL
            return Register(field % width, width, width == WORD, field, origin)
        if name == "srl":
            return Register(self.part(x, bits)/(1 << count), (self.limit(x, bits)-1 >> count)+1,
                            origin=("right", x, bits, count))
        # The upper half of a word repeats its sign, so SRAIW does the same as SRAI from here on.
        if x.limit <= SMALL:
            return Register(x.value/(1 << count), (x.limit-1 >> count)+1)
        if count >= 31 and x.word:
            return replace(self.mask(self.negative(x)), origin=("sign", x))
        value = self.signed(x)/(1 << count)
        return Register(value % WORD, WORD, True) if x.word or count >= 32 else Register(value % FULL)

    def variable_shift(self, name, narrow, x, y):
        """Only the lowest five or six bits of the count matter."""
        ops, bits = self.ops, 32 if narrow else 64
        amount, value = self.part(y, 5 if narrow else 6), self.part(x, bits)
        n, origin = machine_words.constant(ops, value), ()
        if name != "sra" and n is not None:
            table = [n >> i if name == "srl" else (n << i) % (1 << bits) for i in range(bits)]
            value, origin = self.lookup(amount, table), ("table", amount, table)
        else:
            if name == "sra":
                value = self.signed(x, bits)
            for i in range(bits.bit_length()-1):
                power = 1 << (1 << i)
                value = ops.If(amount/(1 << i) % 2 == 1, value*power if name == "sll" else value/power, value)
            value = value % (1 << bits)
        return Register(value, 1 << bits, narrow, origin=origin)

    # Memory

    def access(self, word):
        if not self.proof.regions:
            self.invalid("memory access without a slice base")
        size = {"b": 1, "h": 2, "w": 4, "d": 8}[word.op[1]]
        # Proving the exact sum is inside a valid slice proves it fits in
        # 64 bits too. A wrapped address cannot justify an access.
        address = self.part(self.held(word.rs1), 64)
        if word.imm:
            address = address+word.imm
        if size > 1:
            # Not every processor can access a word that is out of line.
            self.proof.require(self.ops.Implies(self.path, address % size == 0), "can access a misaligned word")
        if word.op in flow.STORES.values():
            if not self.proof.outputs:
                self.invalid("store without a writable slice")
            self.memory = self.proof.store(address, 0, size, self.part(self.held(word.rs2), 8*size), self.path, self.memory)
            if not self.proof.trial:
                self.proof.writes.add(self.pos)
            return
        value = self.proof.load(address, 0, size, self.path, self.memory)
        if not self.proof.trial:
            self.proof.reads.add(self.pos)
        held, spare = Register(value, 1 << 8*size, word.op == "lw"), 64-8*size
        if word.op in ("lb", "lh"):
            # These extend the sign like shifting left and back.
            held = self.shift("sra", False, self.shift("sll", False, held, spare), spare)
        # Even a load into x0 performs the read.
        self.put(word.rd, held)

    def step(self, word):
        op = word.op
        if op in flow.LOADS.values() or op in flow.STORES.values():
            return self.access(word)
        if op == "lui":
            return self.put(word.rd, self.constant(word.imm))
        name, narrow = op.removesuffix("w"), op.endswith("w")
        x = self.held(word.rs1)
        if name in flow.IMMEDIATE.values() or name in ("slli", "srli", "srai"):
            name, y = "sltu" if name == "sltiu" else name[:-1], self.constant(word.imm)
        else:
            y = self.held(word.rs2)
        # Whatever happens to one of two constants happens to both. Saturation picks its limit this way.
        for held, other in ((x, y), (y, x)):
            if self.known(other) is not None and (sides := self.sides(held)):
                test, *sides = sides
                yes, no = (self.result(name, narrow, *((side, other) if held is x else (other, side)))
                           for side in map(self.constant, sides))
                return self.put(word.rd, self.choose(test, yes, no))
        self.put(word.rd, self.result(name, narrow, x, y))

    def result(self, name, narrow, x, y):
        if name in ("add", "sub", "mul"):
            result = self.narrow(name, x, y) if narrow else self.arithmetic(name, x, y)
        elif name in ("and", "or", "xor"):
            result = self.bitwise(name, x, y)
        elif name in ("slt", "sltu"):
            result = self.flag(self.less(x, y) if name == "slt" else self.below(x, y))
        elif name in ("mulh", "mulhsu", "mulhu"):
            result = self.high(name, x, y)
        elif name in ("div", "divu", "rem", "remu"):
            result = self.divide(name, narrow, x, y)
        elif name in ("sll", "srl", "sra"):
            count = self.known(y)
            result = (self.variable_shift(name, narrow, x, y) if count is None else
                      self.shift(name, narrow, x, count % (32 if narrow else 64)))
        else:
            self.invalid(f"unsupported riscv64 instruction {name}")
        n = self.known(result)
        return result if n is None else self.constant(n)

    def branch(self, word):
        x, y = self.held(word.rs1), self.held(word.rs2)
        test = (self.equal if word.op in ("beq", "bne") else self.below if word.op.endswith("u") else self.less)(x, y)
        return self.ops.Not(test) if word.op in ("bne", "bge", "bgeu") else test

    @staticmethod
    def selects(word):
        return False  # The base instructions have no conditional move.

    def returned(self):
        if not self.proof.results:
            return self.ops.IntVal(0)
        held = self.held(10)
        if self.proof.results[0] == 32 and not held.word:
            self.proof.require(self.ops.Implies(self.path, self.ops.Or(held.value < SMALL, held.value >= FULL-SMALL)),
                               "can return a register that is not sign-extended", register=held.value)
        return self.part(held, self.proof.results[0])

    # Loops

    @staticmethod
    def effects(words):
        wrote, stores = set(), False
        for word in words:
            if flow.Flow.moves_only(word):
                continue  # The return address in a call's frame is no part of the state.
            if word.op in flow.STORES.values():
                stores = True
            elif word.op not in flow.WRITES_NOTHING:
                wrote.add(word.rd)
        return wrote, stores

    def slots(self, registers):
        found = []
        for reg, bits in registers:
            held = self.held(reg)
            if held.bits > bits:
                self.invalid("unexpected register width on a loop back-edge")
            found.append((bits, self.part(held, bits)))
        return [*found, (0, self.memory)]

    def resume(self, registers, slots):
        # Nothing about an intermediate value from a particular iteration
        # can be used at the head of an arbitrary iteration. A register that no
        # iteration writes still holds what it did before the loop.
        self.regs = {reg: held if word.eq(self.part(held := self.regs[reg], bits)) else self.entering(word, bits)
                     for (reg, bits), (_, word) in zip(registers, slots)}
        self.memory = slots[-1][1]

    def needed(self, graph, point):
        """The registers that some path from here reads before it writes them."""
        live, before = {point: set()}, None
        while live != before:
            before = live.copy()
            for at in before:
                word = graph.text.words[at.at]
                after = [live.setdefault(end, set()) for end in graph.edges[at]]
                reads = {word.rs1, word.rs2} if after or not self.proof.results else {10}
                live[at] = set().union(*after)-{word.rd} | reads
        return live[point]

    def carried(self, graph, point, wrote):
        """Find a width for each register that holds on entry and after every iteration.

        A counter can begin as the constant zero, which fits any width. Start
        with the narrowest one and widen it if some path back needs that.
        Induction checks the outcome, since slots() refuses a wider register.
        Leave out leftovers of earlier work, for they only slow the search down.
        """
        needed = self.needed(graph, point)
        widths = {reg: held.bits for reg, held in sorted(self.regs.items()) if reg in needed}
        while True:
            registers = tuple(widths.items())
            state, ends, slots = copy(self), [], self.slots(registers)
            state.proof, state.path = Scan(self.proof), self.ops.BoolVal(True)
            for i, (reg, bits) in enumerate(registers):
                if reg in wrote:
                    slots[i] = bits, self.ops.Int(f"scan_{reg}")
            state.resume(registers, slots)  # Forget what the proof will forget.
            state.walk(graph, point, {point: (ends, None)}, trial_head=point)
            wider = {reg: max(bits, *(end[reg].bits for end in ends)) if ends and reg in wrote else bits
                     for reg, bits in widths.items()}
            if wider == widths:
                return registers
            widths = wider

    def again(self, loop, registers):
        if registers is None:
            loop.append(self.regs)
        else:
            super().again(loop, registers)


def validate(raw, spec):
    spec = native_profile(spec, "riscv64")
    if flow.REQUEST in raw:
        codeproof.fail("code_format", "found a request to a debugger, which may not stop the program")
    bodies = arm64_proof.elf_bodies(raw, spec.exports, machine=elf_library.RISCV64)
    text = flow.Text(bodies, native_proof.unit(raw))
    return {"format": "linux-riscv64-elf", **prove(spec, bodies, text, Machine, "riscv64")}
