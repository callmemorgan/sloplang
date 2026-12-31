"""Symbolically check x86-64 functions using the System V ABI.

Only caller-saved registers may change across a call. Memory operands
must be declared stack arguments or proved accesses to borrowed slices. We use unsigned
mathematical integers at every instruction boundary and explicitly model
the flags read by a conditional move or a setcc.
"""

from copy import copy
from dataclasses import dataclass, replace
import operator

from . import bit_logic, codeproof, elf_library, machine_words, replay_terms, wasm_loops
from .contracts import Rejected, solver_problem, truncating_division
from .wasm_binary import Invalid


ARGUMENTS = (7, 6, 2, 1, 8, 9)
VOLATILE = {0, 1, 2, 6, 7, 8, 9, 10, 11}
PRESERVED = {3, 5, 12, 13, 14, 15}
MAX_STEPS = 128
MAX_VISITS = 1024


def signed(ops, value, bits):
    return ops.If(value < 1 << (bits-1), value, value - (1 << bits))


def product(ops, left, right):
    # A multiplier loaded into a register may still be a constant
    # after sign extension and truncation. Fold either closed operand.
    # Preserve the structure of open terms. Reassociating an addition
    # can hide the high-word multiple from a later narrowing operation.
    def fold(term):
        n = machine_words.constant(ops, term)
        return term if n is None else ops.IntVal(n)

    return fold(left) * fold(right)


def logical(ops, op, x, y, bits):
    if x.eq(y):
        return ops.IntVal(0) if op == "xor" else x
    if (result := machine_words.combine_flags(ops, op, x, y)) is not None:
        return result
    m = machine_words.constant(ops, y)
    if m is None and (first := machine_words.constant(ops, x)) is not None:
        x, m = y, first  # A compiler can load the constant first. The result is the same.
    if m is not None:
        # Extract a run of set bits by dividing and taking a remainder.
        # Constant sign and extension masks then stay in integer logic.
        both = ops.IntVal(0)
        i = 0
        while i < bits:
            if not (m >> i) & 1:
                i += 1
                continue
            start = i
            while (m >> i) & 1:
                i += 1
            both += ((x / (1 << start)) % (1 << (i-start))) * (1 << start)
        if op == "and":
            return both
        return x+m-both*(2 if op == "xor" else 1)
    if not hasattr(ops, "Int2BV"):
        symbol = {"and": "&", "or": "|", "xor": "^"}[op]
        return bit_logic.Words(ops).expand(symbol, x, y, 0, (1 << bits)-1)
    fn = {"and": operator.and_, "or": operator.or_, "xor": operator.xor}[op]
    return ops.BV2Int(fn(ops.Int2BV(x, bits), ops.Int2BV(y, bits)))


@dataclass(frozen=True)
class SignedWrite:
    word: object
    width: int
    value: object
    source: int


@dataclass(frozen=True)
class XorWrite:
    reg: int
    width: int
    sign_width: int
    left: object
    right: object
    inverted: bool = False

    def shifted_sign(self, ops, bits, count, arithmetic):
        # If both inputs were sign-extended, their XOR repeats its sign
        # from the larger source width. Only sar copies it back down.
        width = min(bits, self.sign_width)
        if bits > self.width or count < (width if arithmetic else bits)-1:
            return None
        sign = machine_words.xor_sign(self.left, self.right, width)
        return ops.Not(sign) if self.inverted else sign


@dataclass(frozen=True, eq=False)
class Memory:
    address: object
    stack: bool = False


class Scan(wasm_loops.Trial):
    """Decode both successors of every branch without adding proof facts."""

    def load(self, *args):
        return self.ops.IntVal(0)

    def store(self, *args):
        return object()


class Machine:
    def __init__(self, proof, code, *, external_trap=None, image=None):
        self.proof = proof
        self.ops = proof.ops
        self.path = self.ops.BoolVal(True)
        self.or_value = self.shifted_or = self.xor_value = None
        self.comparison = None
        self.signed_writes = {}
        self.code = code
        self.memory = getattr(proof, "start", None)
        self.image = image
        self.base = image.start if image else 0
        self.returns = ()
        self.saved = ()
        self.external_trap = external_trap
        self.pos = 0
        self.start = 0
        self.rex = None
        self.carry = self.overflow = self.zero = self.sign = None
        if len(proof.params) > (8 if getattr(proof, "regions", ()) else len(ARGUMENTS)):
            self.invalid("too many arguments")
        # A write to a low byte or word preserves the upper register.
        # Each entry holds the value, defined bits, most recent low word
        # and its width. At entry only the declared arguments are defined.
        self.regs = {reg: (value, bits, value, bits) for reg, value, bits in zip(ARGUMENTS, proof.raw, proof.params)}

    def invalid(self, reason):
        codeproof.fail("code_format", f"{self.proof.name} at instruction byte {self.start}. {reason}",
                       function=self.proof.name, offset=self.start)

    def read(self, size=1, *, extend=False):
        if self.pos + size > len(self.code):
            self.invalid("truncated instruction")
        start = self.pos
        self.pos += size
        return int.from_bytes(self.code[start:self.pos], "little", signed=extend)

    def allowed(self, reg):
        if reg not in VOLATILE and reg not in self.saved:
            self.invalid("stack pointer or callee-saved register")

    def get(self, reg, bits):
        if isinstance(reg, Memory):
            if reg.stack:
                # Return address at RSP, then one eight-byte slot per
                # additional input. Padding in a slot is unspecified.
                offset = reg.address - 8*len(self.saved)
                index = len(ARGUMENTS) + offset//8 - 1
                if (self.returns or offset not in (8, 16) or index >= len(self.proof.params)
                        or bits > self.proof.params[index]):
                    self.invalid("not a declared stack argument")
                return self.proof.raw[index] % (1 << bits)
            value = self.proof.load(reg.address, 0, bits//8, self.path, self.memory)
            if not self.proof.trial:
                self.proof.reads.add(self.base+self.start)
            return value
        if bits == 8 and self.rex is None and 4 <= reg < 8:
            return self.get(reg-4, 16) / 256  # ah, ch, dh or bh
        return self.low(reg, bits)

    def low(self, reg, bits):
        # Here reg is the decoded register, never a high-byte alias.
        self.allowed(reg)
        if reg not in self.regs:
            self.invalid("read of unspecified register bits")
        value, available, low, written = self.regs[reg]
        if bits > available:
            self.invalid("read of unspecified register bits")
        # A read confined to the last write cannot observe older high
        # bits. In particular cwd overwrites all of dx, but not rdx.
        if bits <= written:
            return low if bits == written else low % (1 << bits)
        return value if bits == available else value % (1 << bits)

    def forget(self, reg):
        self.signed_writes.pop(reg, None)
        if self.xor_value and self.xor_value.reg == reg:
            self.xor_value = None

    def put(self, reg, bits, value):
        if isinstance(reg, Memory):
            if reg.stack or not self.proof.outputs:
                self.invalid("store without a writable slice")
            self.memory = self.proof.store(reg.address, 0, bits//8, value, self.path, self.memory)
            if not self.proof.trial:
                self.proof.writes.add(self.base+self.start)
            return
        if bits == 8 and self.rex is None and 4 <= reg < 8:
            self.put(reg-4, 16, self.get(reg-4, 8) + 256*(value % 256))
            return
        self.allowed(reg)
        self.forget(reg)
        low = value % (1 << bits)
        if bits >= 32:
            self.regs[reg] = (low, 64, low, bits)
            return
        previous, available, _, _ = self.regs.get(reg, (None, 0, None, 0))
        value = low
        if available > bits:
            prior = machine_words.constant(self.ops, previous)
            if prior is None or not 0 <= prior < 1 << bits:
                value = previous - previous % (1 << bits) + low
        self.regs[reg] = (value, max(available, bits), low, bits)

    def put_signed(self, reg, bits, value, source=None):
        # Use only for a value known to fit the signed destination.
        self.put(reg, bits, value)
        self.signed_writes[reg] = SignedWrite(self.get(reg, bits), bits, value, source or bits)

    def sign_width(self, reg, bits):
        saved = self.signed_writes.get(reg)
        # A 32-bit write clears the upper half. Its sign may change if
        # the register is subsequently read as a 64-bit operand.
        return min(bits, saved.source) if saved and bits <= saved.width else bits

    def as_signed(self, word, bits):
        for saved in self.signed_writes.values():
            if saved.width == bits and saved.word is word:
                return saved.value
            if saved.source <= bits < saved.width and word.eq(saved.word % (1 << bits)):
                return saved.value
        return signed(self.ops, word, bits)

    def arithmetic(self, op, bits, x, y):
        modulus = 1 << bits
        if op in ("adc", "sbb"):
            compute = operator.add if op == "adc" else operator.sub
            carry = self.ops.If(self.condition(2), 1, 0)
            total = compute(compute(x, y), carry)
            exact = compute(compute(signed(self.ops, x, bits), signed(self.ops, y, bits)), carry)
            self.carry = total >= modulus if op == "adc" else total < 0
            self.overflow = self.ops.Or(exact < -(modulus//2), exact >= modulus//2)
            value = total % modulus
        elif op in ("sub", "cmp", "dec", "add", "inc"):
            subtract = op in ("sub", "cmp", "dec")
            compute = operator.sub if subtract else operator.add
            if op not in ("inc", "dec"):
                self.carry = (machine_words.unsigned_less(self.ops, x, y, self.or_value, bits)
                              if subtract else x+y >= modulus)
            exact = compute(signed(self.ops, x, bits), signed(self.ops, y, bits))
            self.overflow = self.ops.Or(exact < -(modulus//2), exact >= modulus//2)
            value = compute(x, y) % modulus
        else:
            name = "and" if op == "test" else op
            value = None
            if getattr(self.proof, "regions", ()):
                value = machine_words.with_flag(self.ops, name, self.proof.simplify(x), self.proof.simplify(y))
            if value is None:
                value = logical(self.ops, name, x, y, bits)
            self.carry = self.overflow = self.ops.BoolVal(False)
        if op == "or":
            self.zero = self.ops.And(x == 0, y == 0)
            self.sign = self.ops.Or(x >= modulus//2, y >= modulus//2)
        elif op == "xor":
            self.sign = machine_words.xor_sign(x, y, bits)
            self.zero = x == y
        elif op == "test" and x is y:
            value_signed = self.as_signed(x, bits)
            self.sign = value_signed < 0
            self.zero = value_signed == 0
            if self.shifted_or and x is self.shifted_or[0]:
                self.zero = self.shifted_or[1]
        else:
            self.zero = value == 0
            self.sign = value >= modulus//2
        if op == "test" and self.or_value:
            empty = machine_words.masked_or_zero(self.ops, x, y, self.or_value, bits)
            if empty is not None:
                self.zero = empty
        if op == "cmp":
            # SF != OF exactly when the left signed operand is smaller.
            # Keep this shortcut only for the flags written by this cmp.
            self.zero = x == y
            less = self.as_signed(x, bits) < self.as_signed(y, bits)
            self.comparison = self.sign, self.overflow, less
        return value

    def condition(self, cc):
        def known(value):
            if value is None:
                self.invalid("condition uses undefined flags")
            return value

        if cc < 2:
            result = known(self.overflow)
        elif cc < 4:
            result = known(self.carry)
        elif cc < 6:
            result = known(self.zero)
        elif cc < 8:
            result = self.ops.Or(known(self.carry), known(self.zero))
        elif cc < 10:
            result = known(self.sign)
        elif cc < 12:
            self.invalid("parity conditions are unsupported")
        else:
            if self.comparison and self.sign is self.comparison[0] and self.overflow is self.comparison[1]:
                result = self.comparison[2]
            else:
                result = known(self.sign) != known(self.overflow)
            if cc >= 14:
                result = self.ops.Or(result, known(self.zero))
        return self.ops.Not(result) if cc % 2 else result

    def modrm(self, *, group=False, memory=False):
        part = self.read()
        if group and self.r:
            self.invalid("unexpected extension on a grouped opcode")
        reg = (part >> 3 & 7) + self.r
        if part >= 0xc0:
            return reg, (part & 7) + self.b
        if not memory or not getattr(self.proof, "regions", ()):
            self.invalid("memory access")
        if (part & 7 == 4 and self.code[self.pos:self.pos+1] == b"\x24" and
                not self.b and not self.x and part >> 6 in (1, 2)):
            self.read()
            return reg, Memory(self.read(1 if part >> 6 == 1 else 4, extend=True), stack=True)
        # The proof must place the full sum in a valid slice. Wrapping an
        # out-of-range address into a borrowed range cannot justify a read.
        return reg, Memory(self.address(part, 64))

    def address(self, part, bits, *, lea=False):
        mode, base = part >> 6, part & 7
        if mode == 3 or (mode == 0 and base == 5):
            self.invalid("register or instruction-relative lea")
        # LEA may use an address only for arithmetic on a low byte. A
        # dereference always needs every bit of the base and index.
        width = bits

        def read(reg):
            nonlocal width
            if lea and reg in self.regs:
                width = min(width, self.regs[reg][1])
            return self.low(reg, width)

        value = None
        if base == 4:
            sib = self.read()
            base, index = sib & 7, (sib >> 3 & 7) + self.x
            if index != 4:
                value = read(index)
                if sib >> 6:
                    value *= 1 << (sib >> 6)
        if base != 5 or mode != 0:
            start = read(base+self.b)
            value = start if value is None else start + value
        if value is None:
            value = self.ops.IntVal(0)
        if mode or base == 5:
            value += self.read(1 if mode == 1 else 4, extend=True)
        if not lea:
            return value
        dst = (part >> 3 & 7)+self.r
        if width == bits:
            self.put(dst, bits, value)
        else:
            self.put_partial(dst, width, value, flags=False)

    def operand(self, value, *, magnitudes=False):
        if self.ops is replay_terms:
            from . import linked_integer
            return linked_integer.operand(self.proof, value, self.path, magnitudes=magnitudes)
        if getattr(self.proof, "product_guards", False):
            return self.proof.operand(value, path=self.path, magnitudes=magnitudes)
        return self.proof.operand(value)

    def divide(self, bits, denominator, is_signed):
        # div and idiv read the entire high:low pair and can fault even
        # when only the remainder is used. Read all operands before
        # updating either result register.
        modulus = 1 << bits
        low = self.get(0, bits)
        high = self.get(0, 16) / 256 if bits == 8 else self.get(2, bits)
        self.proof.require(self.ops.Implies(self.path, denominator != 0), "can divide by zero")
        if is_signed:
            d = signed(self.ops, denominator, bits)
            extension = self.ops.If(low < modulus//2, 0, modulus-1)
            # put/get narrows a register value. Narrowing this particular
            # expression cannot change either of its two possible words.
            expected = extension % modulus
            if high.eq(expected) or self.ops.is_true(self.ops.simplify(high == expected)):
                dividend = signed(self.ops, low, bits)
            else:
                dividend = signed(self.ops, high, bits)*modulus + low
            dividend, d = self.operand(dividend), self.operand(d)
            q, r = truncating_division(self.ops, dividend, d)
            fits = self.ops.And(-(modulus//2) <= q, q < modulus//2)
        else:
            dividend = high*modulus + low
            if self.ops is replay_terms or getattr(self.proof, "product_guards", False):
                dividend = self.operand(dividend)
                denominator = self.operand(denominator, magnitudes=True)
            q, r = dividend / denominator, dividend % denominator
            # q < 2^bits iff the upper word is below the divisor.
            fits = high < denominator
        self.proof.require(self.ops.Implies(self.path, fits), "can overflow the machine quotient")
        if bits == 8:
            self.put(0, 16, (q % 256) + 256*(r % 256))
        else:
            if is_signed:
                # The quotient bound was checked on this path above.
                self.put_signed(0, bits, q)
            else:
                self.put(0, bits, q)
            self.put(2, bits, r)
        self.overflow = self.carry = self.sign = self.zero = None

    def wide_multiply(self, bits, right, is_signed):
        # The one-operand forms produce a double-width product. The
        # source may be part of either destination register.
        left = self.get(0, bits)
        modulus = 1 << bits
        if is_signed:
            left, right = signed(self.ops, left, bits), signed(self.ops, right, bits)
        value = product(self.ops, left, right)
        if is_signed:
            carry = self.ops.Or(value < -(modulus//2), value >= modulus//2)
        else:
            carry = value >= modulus
        if bits == 8:
            self.put(0, 16, value)
        else:
            self.put(0, bits, value)
            # Floor division gives the high bits even for a negative
            # product. put retains just the low word of that quotient.
            self.put(2, bits, value / modulus)
        self.carry = self.overflow = carry
        self.zero = self.sign = None

    def multiply(self, reg, bits, x, y):
        value = product(self.ops, x, y)
        self.put(reg, bits, value)
        half = 1 << (bits-1)
        self.overflow = self.carry = self.ops.Or(value < -half, value >= half)
        self.zero = self.sign = None

    def shift(self, bits, one):
        action, reg = self.modrm(group=True)
        count = 1 if one else self.read() & (63 if bits == 64 else 31)
        if not 0 < count < bits or action not in (4, 5, 7):
            self.invalid("unsupported shift or count")
        x = self.get(reg, bits)
        high = 1 << (bits-1)
        if action == 4:  # shl
            out = (x * (1 << count)) % (1 << bits)
            self.carry = (x / (1 << (bits-count))) % 2 == 1
            overflow = (out >= high) != self.carry
        else:  # shr or sar
            negative = None
            high_byte = bits == 8 and self.rex is None and 4 <= reg < 8
            if self.xor_value and not high_byte and self.xor_value.reg == reg:
                negative = self.xor_value.shifted_sign(self.ops, bits, count, action == 7)
            if negative is None and count == bits-1:
                negative = x >= high
            if negative is not None:
                out = self.ops.If(negative, 1 if action == 5 else (1 << bits)-1, 0)
            else:
                out = ((x if action == 5 else signed(self.ops, x, bits)) / (1 << count)) % (1 << bits)
            self.carry = (x / (1 << (count-1))) % 2 == 1
            overflow = x >= high if action == 5 else self.ops.BoolVal(False)
        self.overflow = overflow if count == 1 else None
        self.sign, self.zero = out >= high, out == 0
        # A common width test is (x | y) >> 32 == 0. The high
        # bits of the OR vanish exactly when both inputs fit.
        self.put(reg, bits, out)
        if action == 5 and self.or_value and x is self.or_value[0]:
            _, a, b = self.or_value
            self.zero = self.ops.And(a < 1 << count, b < 1 << count)
            # A later test of the shifted register can restore this flag.
            self.shifted_or = (self.get(reg, bits), self.zero)

    def second(self, bits):
        op = self.read()
        reg, rm = self.modrm(memory=op in (0xb6, 0xb7, 0xbe, 0xbf))
        if 0x90 <= op <= 0x9f:
            if reg:
                self.invalid("unexpected setcc encoding")
            self.put(rm, 8, self.ops.If(self.condition(op & 15), 1, 0))
        elif 0x40 <= op <= 0x4f:
            self.put(reg, bits, self.ops.If(self.condition(op & 15), self.get(rm, bits), self.get(reg, bits)))
        elif op == 0xa3:  # BT register, register (a constant character mask)
            mask = machine_words.constant(self.ops, self.get(rm, bits))
            if mask is None:
                self.invalid(f"unsupported two-byte opcode 0x{op:02x}")
            index = self.low(reg, 8) % bits
            self.carry = self.ops.Or(*(index == i for i in range(bits) if mask >> i & 1))
            self.zero = self.sign = self.overflow = None
        elif op == 0xba and reg == 7:  # btc register, imm8
            # The carry flag receives the old bit. No other flag may be
            # consumed afterwards. Intel preserves ZF, but AMD's manual
            # leaves it undefined along with SF and OF.
            unit = 1 << (self.read() % bits)
            prior = self.get(rm, bits)
            self.carry = (prior / unit) % 2 == 1
            self.zero = self.sign = self.overflow = None
            self.put(rm, bits, self.ops.If(self.carry, prior-unit, prior+unit))
        elif op == 0xaf:
            self.multiply(reg, bits, signed(self.ops, self.get(reg, bits), bits), signed(self.ops, self.get(rm, bits), bits))
        elif op in (0xb6, 0xb7, 0xbe, 0xbf):
            source = 16 if op & 1 else 8
            if bits <= source:
                self.invalid("invalid register extension")
            x = self.get(rm, source)
            if op >= 0xbe:
                self.put_signed(reg, bits, signed(self.ops, x, source), source)
            else:
                self.put(reg, bits, x)
        else:
            self.invalid(f"unsupported two-byte opcode 0x{op:02x}")

    def step(self):
        self.start = self.pos
        op = self.read()
        if op == 0xc3:
            return self.get(0, self.proof.results[0]) if self.proof.results else self.ops.IntVal(0)
        small = op == 0x66
        if small:
            op = self.read()
        self.rex = op if 0x40 <= op <= 0x4f else None
        extension = self.rex or 0
        if self.rex:
            op = self.read()
        self.r = (extension & 4) << 1
        self.x = (extension & 2) << 2
        self.b = (extension & 1) << 3
        bits = 64 if extension & 8 else 16 if small else 32
        if op == 0x0f:
            self.second(bits)
        elif 0x50 <= op <= 0x5f and not small and self.rex in (None, 0x41) and getattr(self.proof, "regions", ()):
            # Only paired saves and restores. The saved word is opaque
            # and no stack operand can address it as a declared input.
            reg = (op & 7) + self.b
            if reg not in PRESERVED or self.returns:
                self.invalid("invalid call frame")
            if op < 0x58 and reg not in self.saved:
                self.saved += (reg,)
            elif op >= 0x58 and self.saved and self.saved[-1] == reg:
                self.saved = self.saved[:-1]
                self.forget(reg)
                self.regs.pop(reg, None)
            else:
                self.invalid("invalid call frame")
        elif op == 0x8d:
            self.address(self.read(), bits, lea=True)
        elif 0xb0 <= op <= 0xb7:
            self.put(op-0xb0+self.b, 8, self.ops.IntVal(self.read()))
        elif 0xb8 <= op <= 0xbf:
            self.put(op-0xb8+self.b, bits, self.ops.IntVal(self.read(bits//8)))
        elif op == 0x63 and bits == 64:
            reg, rm = self.modrm()
            self.put_signed(reg, 64, signed(self.ops, self.get(rm, 32), 32), 32)
        elif op in (0xa8, 0xa9):  # test accumulator, immediate
            width = 8 if op == 0xa8 else bits
            mask = self.read(min(width//8, 4), extend=True) % (1 << width)
            self.arithmetic("test", width, self.get(0, width), self.ops.IntVal(mask))
        elif op in (0x88, 0x89, 0x8a, 0x8b):
            reg, rm = self.modrm(memory=True)
            width = bits if op & 1 else 8
            dst, src = (reg, rm) if op & 2 else (rm, reg)
            if width == 32 and not isinstance(dst, Memory) and src in self.regs and self.regs[src][1] < width:
                # A 32-bit move can copy a byte or word result of div.
                # Keep only its known low bits. Never widen an incoming
                # ABI argument or reuse any of the old destination bits.
                self.allowed(dst)
                self.forget(dst)
                self.regs[dst] = self.regs[src]
            else:
                self.put(dst, width, self.get(src, width))
        elif op == 0x98:
            self.put_signed(0, bits, signed(self.ops, self.get(0, bits//2), bits//2), bits//2)
        elif op == 0x99:  # cwd, cdq or cqo
            x = self.get(0, bits)
            self.put(2, bits, self.ops.If(x < 1 << (bits-1), 0, (1 << bits)-1))
        elif op in (0xc0, 0xc1, 0xd0, 0xd1):
            self.shift(bits if op & 1 else 8, op >= 0xd0)
        elif op in (0x69, 0x6b):
            reg, rm = self.modrm()
            factor = self.read(1 if op == 0x6b else min(bits//8, 4), extend=True)
            self.multiply(reg, bits, signed(self.ops, self.get(rm, bits), bits), self.ops.IntVal(factor))
        elif op in (0xf6, 0xf7):
            action, dst = self.modrm(group=True)
            width = 8 if op == 0xf6 else bits
            x = self.get(dst, width)
            if action in (4, 5):
                self.wide_multiply(width, x, action == 5)
            elif action in (6, 7):
                self.divide(width, x, action == 7)
            elif action == 2:
                previous = self.xor_value
                self.put(dst, width, (1 << width)-1-x)
                if previous and (previous.reg, previous.width) == (dst, width):
                    self.xor_value = replace(previous, inverted=not previous.inverted)
            elif action == 3:
                self.put(dst, width, self.arithmetic("sub", width, self.ops.IntVal(0), x))
            elif action == 0:
                mask = self.read(min(width//8, 4), extend=True) % (1 << width)
                self.arithmetic("test", width, x, self.ops.IntVal(mask))
            else:
                self.invalid("unsupported unary arithmetic")
        elif op in (0xfe, 0xff):
            action, dst = self.modrm(group=True)
            if action > 1:
                self.invalid("unsupported indirect operation")
            width = 8 if op == 0xfe else bits
            x = self.get(dst, width)
            self.put(dst, width, self.arithmetic("dec" if action else "inc", width, x, self.ops.IntVal(1)))
        else:
            self.compute(op, bits)
        return None

    def partial(self, name, dst, src, bits):
        """Keep just the defined low bits of a wider operation."""
        if bits == 8 or name not in ("add", "and", "or") or dst not in self.regs or src not in self.regs:
            return False
        width = min(self.regs[dst][1], self.regs[src][1])
        if width >= bits:
            return False
        x, y = self.low(dst, width), self.low(src, width)
        if name == "and":
            for reg in (dst, src):
                value, available, low, written = self.regs[reg]
                if available >= bits and value is low and written <= width:
                    # One operand is zero above width. AND masks every
                    # unspecified bit, so even the full flags are known.
                    self.put(dst, bits, self.arithmetic("and", bits, x, y))
                    return True
        self.put_partial(dst, width, self.arithmetic(name, width, x, y))
        return True

    def put_partial(self, dst, width, result, *, flags=True):
        # A high bit cannot carry into a lower one. Discard all other
        # bits, including previously known ones, and the full-width flags.
        low = result % (1 << width)
        self.allowed(dst)
        self.forget(dst)
        self.regs[dst] = low, width, low, width
        if flags:
            self.zero = self.sign = self.carry = self.overflow = self.comparison = None

    def compute(self, op, bits):
        src = None
        group = ("add", "or", "adc", "sbb", "and", "sub", "xor", "cmp")
        if op in (0x80, 0x81, 0x83, 0xc6, 0xc7):
            action, dst = self.modrm(group=True, memory=True)
            if op in (0x80, 0xc6):
                bits = 8
            size = 1 if op in (0x80, 0x83, 0xc6) else min(bits//8, 4)
            y = self.ops.IntVal(self.read(size, extend=True) % (1 << bits))
            if op in (0xc6, 0xc7):
                if action != 0:
                    self.invalid("invalid immediate move")
                self.put(dst, bits, y)
                return
            name = group[action]
            if isinstance(dst, Memory) and name != "cmp":
                self.invalid("unsupported memory arithmetic")
            if name == "sub" and dst in self.regs and (width := self.regs[dst][1]) < bits:
                self.put_partial(dst, width, self.low(dst, width)-y)
                return
            x = self.get(dst, bits)
        elif op <= 0x3d and (op & 7) in (4, 5):
            name, dst = group[op >> 3], 0
            if not op & 1:
                bits = 8
            y = self.ops.IntVal(self.read(min(bits//8, 4), extend=True) % (1 << bits))
            x = self.get(dst, bits)
        elif (op <= 0x3b and (op & 7) <= 3) or op in (0x84, 0x85):
            reg, rm = self.modrm(memory=op in (0x38, 0x39, 0x3a, 0x3b, 0x84, 0x85))
            name = "test" if op >= 0x84 else group[op >> 3]
            dst, src = (reg, rm) if op & 2 else (rm, reg)
            if not op & 1:
                bits = 8
            if dst == src and name in ("xor", "sub", "sbb"):
                # The old value doesn't matter. The first two write zero and the last one copies the carry flag to every bit.
                x = y = self.ops.IntVal(0)
            elif self.partial(name, dst, src, bits):
                return
            else:
                x, y = self.get(dst, bits), self.get(src, bits)
        else:
            self.invalid(f"unsupported opcode 0x{op:02x}")
        if name == "xor" and bits >= 32:
            width = bits
            if src is not None:
                width = max(self.sign_width(dst, bits), self.sign_width(src, bits))
            xor = XorWrite(dst, bits, width, x, y)
        result = self.arithmetic(name, bits, x, y)
        if name not in ("cmp", "test"):
            self.put(dst, bits, result)
            if name == "or" and bits >= 32:
                self.or_value = (self.get(dst, bits), x, y)
            elif name == "xor" and bits >= 32:
                self.xor_value = xor

    def jump(self):
        # Direct relative branches use the end of the instruction as base.
        op = self.read()
        near = op in (0x0f, 0xe9)
        guard = None
        if op not in (0xe9, 0xeb):
            cc = (self.read() if near else op) & 15
            guard = self.condition(cc)
        offset = self.read(4 if near else 1, extend=True)
        return guard, self.pos + offset

    def fork(self):
        other = copy(self)
        other.regs = self.regs.copy()
        other.signed_writes = self.signed_writes.copy()
        return other

    def slots(self, registers):
        return [(bits, self.low(reg, bits)) for reg, bits in registers] + [(0, self.memory)]

    def resume(self, registers, slots):
        # A flag or a temporary needed before its first write would
        # itself have to be carried through the loop. Forget them all.
        self.regs = {reg: (value, bits, value, bits) for (reg, bits), (_, value) in zip(registers, slots)}
        self.signed_writes = {}
        self.or_value = self.shifted_or = self.xor_value = self.comparison = None
        self.carry = self.overflow = self.zero = self.sign = None
        self.memory = slots[-1][1]

    def enter(self, at, writes, follow):
        from .arm64_proof import loop_guesses, simplify_counters

        proof = self.proof
        registers = tuple((reg, min(parts[1], writes.get(reg, 64))) for reg, parts in sorted(self.regs.items()))
        changed = tuple(i for i, (reg, _) in enumerate(registers) if reg in writes)
        slots = self.slots(registers)
        proof.loops.add(at)
        self.path = proof.admitted(self.path)
        simplify_counters(proof, self.path, changed, slots)
        # Another path can arrive with other registers. What it learned about its slots says nothing about these.
        place = at, tuple(reg for reg, _ in registers)
        loop_guesses(proof, place, changed, slots)

        def trial(check, loop, head):
            state = self.fork()
            state.proof, state.path = check, self.ops.BoolVal(True)
            state.resume(registers, head)
            follow(state, loop, registers)

        indexes = (*changed, -1) if -1 in writes else changed
        loop = wasm_loops.enter(proof, self.path, slots, indexes, len(changed), trial, place)
        self.resume(registers, slots)
        return loop, registers

    def again(self, loop, registers):
        slots = self.slots(registers)
        for i, ((_, before), (_, after)) in enumerate(zip(loop.head, slots, strict=True)):
            if (i if i < len(registers) else -1) not in loop.changed and not before.eq(after):
                self.invalid("unexpected change on a loop back-edge")
        loop.again(self.proof, self.path, slots)

    def verify(self):
        # Keep absolute addresses for instruction ownership. Return PCs
        # distinguish visits to one helper from different call sites.
        starts, owners, cases, calls = set(), {}, [], set()
        heads = {}
        last = self.base + len(self.code) - 1
        visits = 0

        def visit(state, at):
            nonlocal visits
            visits += 1
            starts.add(at)
            if visits > MAX_VISITS or len(starts) > MAX_STEPS:
                state.invalid("function exceeds instruction budget")

        def stop(proof, path):
            if getattr(proof, "regions", ()):
                proof.stop(path)
                if not proof.trial:
                    cases.append((path, None))
            else:
                proof.require(self.ops.Not(path), "can reach a native trap")

        def trace(state, path, loops, *, discover=False, trial=None):
            while True:
                at = state.start = state.pos
                pc = state.base + at
                point = pc, state.returns, state.saved
                if trial and point not in heads[trial][0]:
                    return
                if point in path:
                    if discover:
                        # Trace each simple path once to find loop heads
                        # and a candidate set of changing registers.
                        body, writes = heads.setdefault(point, (set(), {}))
                        points = list(path)
                        body.update(points[points.index(point):])
                        regs, memory = path[point]
                        for reg, old in regs.items():
                            if reg not in state.regs:
                                state.invalid("unexpected change on a loop back-edge")
                            if state.regs[reg] is not old:
                                writes[reg] = min(writes.get(reg, 64), state.regs[reg][1])
                        if memory is not state.memory:
                            writes[-1] = 0
                    elif point in loops:
                        state.again(*loops[point])
                        if not trial:
                            cases.append((state.path, None))
                    else:
                        state.invalid("cycle in native function")
                    return
                path[point] = (state.regs.copy(), state.memory) if discover else None
                if point in heads and not discover and not trial:
                    def follow(check, loop, registers):
                        trace(check, {}, {point: (loop, registers)}, trial=point)

                    loops = {**loops, point: state.enter(pc, heads[point][1], follow)}
                visit(state, pc)
                prefix = state.code[at:at+2]
                if state.saved and prefix[:1] in (b"\xc3", b"\xe8"):
                    state.invalid("unrestored call frame")
                edge = out = call = None
                trap = prefix == b"\x0f\x0b"
                returning = prefix[:1] == b"\xc3" and state.returns
                if trap:
                    state.pos += 2
                elif returning:
                    state.pos += 1
                elif prefix[:1] == b"\xe8" and state.image:
                    state.pos += 1
                    distance = state.read(4, extend=True)
                    call = state.base + state.pos + distance
                elif at == 0 and state.code.startswith(b"\xf3\x0f\x1e\xfa"):
                    state.pos += 4
                elif (prefix and (0x70 <= prefix[0] <= 0x7f or prefix[0] in (0xeb, 0xe9))
                      or len(prefix) == 2 and prefix[0] == 0x0f and 0x80 <= prefix[1] <= 0x8f):
                    edge = state.jump()
                else:
                    out = state.step()
                for i in range(pc, state.base+state.pos):
                    if owners.setdefault(i, pc) != pc:
                        state.invalid("overlapping instructions")
                if call is not None:
                    # CALL pushes the one valid return address. The
                    # restricted helper cannot read or overwrite it.
                    end = next((hi for lo, hi in state.image.gaps if lo == call), None)
                    if end is None or len(state.returns) >= 8 or state.pos >= len(state.code):
                        state.invalid("invalid helper call or return address")
                    calls.add(pc)
                    state.returns += ((state.base, state.pos, len(state.code)),)
                    state.base, state.pos, state.code = call, 0, state.image.raw[call:end]
                    continue
                if returning:
                    state.base, state.pos, length = state.returns[-1]
                    state.returns = state.returns[:-1]
                    state.code = state.image.raw[state.base:state.base+length]
                    continue
                if trap:
                    stop(state.proof, state.path)
                    return
                if out is not None:
                    if discover or trial:
                        return
                    if len(cases) >= MAX_STEPS:
                        state.invalid("too many return paths")
                    result = state.path, out
                    cases.append((*result, state.memory) if getattr(state.proof, "outputs", ()) else result)
                    return
                if edge:
                    guard, target = edge
                    if not 0 <= target < len(state.code):
                        if state.returns or self.external_trap is None or not self.external_trap(target):
                            state.invalid("out-of-body jump")
                        trap_pc = state.base+target
                        visit(state, trap_pc)
                        for i in (trap_pc, trap_pc+1):
                            if owners.setdefault(i, trap_pc) != trap_pc:
                                state.invalid("overlapping instructions")
                        stop(state.proof, state.path if guard is None else self.ops.And(state.path, guard))
                        if guard is None:
                            return
                        state.path = self.ops.And(state.path, self.ops.Not(guard))
                        continue
                    if guard is None:
                        state.pos = target
                        continue
                    taken = state.fork()
                    taken.pos = target
                    taken.path = self.ops.And(state.path, guard)
                    state.path = self.ops.And(state.path, self.ops.Not(guard))
                    trace(taken, path.copy(), loops, discover=discover, trial=trial)

        if getattr(self.proof, "regions", ()) or self.image and self.proof.depth:
            scan = self.fork()
            scan.proof = Scan(self.proof)
            trace(scan, {}, {}, discover=True)
            if any(a != b and a in body for a in heads for b, (body, _) in heads.items()):
                self.invalid("nested or overlapping loops")
            visits = 0
        trace(self, {}, {})
        if last not in owners:
            self.invalid("trailing code after return")
        codeproof.finish_paths(self.proof, cases)
        row = {**self.proof.report(), "instructions": len(starts),
               "symbol": elf_library.PREFIX + self.proof.name}
        if calls:
            row["calls"] = len(calls)
        return row


def validate(raw, spec):
    from .arm64_proof import Obligation, Profile, library_profile

    if spec.program.data["usize_bits"] != 64:
        codeproof.fail("code_profile", "x86-64 requires a 64-bit source proof")
    if not isinstance(spec, Profile):
        spec = library_profile(spec.program, tuple(spec.exports))
    errors, too_deep = codeproof.undecided(spec.program)
    functions = elf_library.functions(raw, spec.exports, machine=elf_library.X86_64)
    try:
        rows = []
        count = 0
        for name in spec.exports:
            image = functions[name]
            proof = Obligation(spec, name)
            if proof.regions:
                proof.settle()
                proof.caller()
            row, proof = proof.patiently(
                lambda proof: Machine(proof, image.code, external_trap=image.external_trap, image=image).verify())
            rows.append(row)
            count += proof.integer_refutations
    except Invalid as exc:
        codeproof.fail("code_format", f"invalid x86-64 loop. {exc}")
    except errors as exc:
        codeproof.fail("code_unknown", f"could not decide a native function obligation. {solver_problem(exc)}")
    except too_deep:
        codeproof.fail("code_unknown", "could not decide a native function obligation. It chains too many operations")
    except Rejected as exc:
        # The source proof got past this contract, but the linked code asks for more.
        codeproof.fail("code_unknown", f"could not decide a native function obligation. The contract has {exc}"
                       if exc.diagnostic["code"] == "proof_limit" else f"could not decide a native function obligation. {exc}",
                       **{key: value for key, value in exc.diagnostic.items() if key not in ("category", "code", "message")})
    return {"format": "linux-x86_64-sysv", "functions": rows, "imports": [],
            **codeproof.engine(spec, count),
            "obligations": sum(row["obligations"] for row in rows)}
