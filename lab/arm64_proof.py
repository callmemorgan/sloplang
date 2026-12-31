"""Check AArch64 functions and define the shared native slice ABI."""

from copy import copy
import itertools
import struct

from . import arm64_flow as flow, codeproof, elf_library, machine_words, macho_library, native_proof, wasm_loops
from .contracts import Rejected, solver_problem, truncating_division
from .focus_proof import Failure
from .wasm_binary import Invalid
from .x86_proof import logical, product, signed


RET = flow.RET


class Profile(codeproof.Profile):
    @property
    def slices(self):
        return any(codeproof.linked_slice(ty, mode) for fn in self.exports.values() for _, ty, mode in fn.params)

    def signature(self, name):
        _, results = super().signature(name)
        native = []
        for _, ty, mode in self.exports[name].params:
            if codeproof.linked_slice(ty, mode):
                native.extend((64, 64))
            else:
                native.append(max(32, self.width(ty)))
        return tuple(native), results


def library_profile(program, names):
    # Share the eligibility checks for loops and byte slices. Keep the
    # established native boundary for functions with only scalar arguments.
    spec = codeproof.library_profile(program, names, wasm=True)
    profile = Profile(program, None, spec.exports)
    for name, fn in spec.exports.items():
        slices = any(codeproof.linked_slice(ty, mode) for _, ty, mode in fn.params)
        if not slices and fn.pre:
            codeproof.export(program, name, local=True)
        limit = 8 if slices else 6
        if len(profile.signature(name)[0]) > limit:
            codeproof.fail("code_export", f"{name} takes more than {limit} argument words")
    return profile


def arguments(fn):
    for i, (param, ty, mode) in enumerate(fn.params):
        # Prefix even a C keyword or a name that would collide with the
        # length of a previous slice. Both words refer to one Slop loan.
        word = f"a{i}_{param}"
        if codeproof.linked_slice(ty, mode):
            yield word + "_addr"
            yield word + "_len"
        else:
            yield word


def declaration(spec, name):
    """The wrapper definition and C header use exactly the same ABI."""
    inputs, results = spec.signature(name)
    words = arguments(spec.exports[name])
    params = ", ".join(f"uint{bits}_t {word}" for bits, word in zip(inputs, words, strict=True)) or "void"
    result = f"uint{results[0]}_t" if results else "void"
    return f"{result} {elf_library.PREFIX}{name}({params})"


def wrappers(code, spec):
    """Guard whole borrowed ranges before constructing any C pointers."""
    lines = []
    for name, fn in spec.exports.items():
        _, results = spec.signature(name)
        lines.append(declaration(spec, name) + " {")
        words = arguments(fn)
        args, slices = [], []
        for _, ty, mode in fn.params:
            word = next(words)
            if codeproof.linked_slice(ty, mode):
                size = next(words)
                writable = codeproof.output_slice(ty, mode)
                lines.append(f"    if ({word} + {size} < {word}) __builtin_trap();")
                slices.append((word, size, writable))
                word = (f"((SlopSlice){{(void *)(uintptr_t){word}, {size}}})" if writable else
                        f"((Bytes){{(const uint8_t *)(uintptr_t){word}, {size}}})")
            args.append(word)
        for (a, n, writes), (b, m, also) in itertools.combinations(slices, 2):
            if writes or also:
                lines.append(f"    if (SL_UNPREDICTABLE(({n} != 0) & ({m} != 0) & "
                             f"({a}+{n} > {b}) & ({b}+{m} > {a}))) __builtin_trap();")
        call = f'sl_{fn.symbol}({", ".join(args)});'
        lines.extend((f"    return {call}" if results else f"    {call}", "}"))
    return b"#define SLOP_VERIFIED_LIBRARY 1\n" + code + b"""
#ifdef __clang__
#define SL_UNPREDICTABLE(x) __builtin_unpredictable(x)
#else
#define SL_UNPREDICTABLE(x) (x)
#endif
""" + ("\n".join(lines)+"\n").encode()


class Obligation(codeproof.Obligation):
    """Native addresses have no page count. The caller supplies live storage.

    Check the entire address and length words, even for empty slices. The
    end must be representable, and no writable byte may have a second loan.
    """

    def __init__(self, spec, name):
        super().__init__(spec, name)
        if not self.regions:
            return
        ops = self.ops
        # Replace the Wasm address domain before asking any questions. Keep
        # the same symbols, views, byte memory, and independent scalar parts.
        wide = {id(word) for region in self.regions for word in region}
        self.parts = [(word, 64 if id(word) in wide else bits)
                      for word, bits in self.parts if word is not self.pages]
        self.domain = [ops.And(0 <= word, word < 1 << bits) for word, bits in self.parts]
        self.arguments = tuple(self.domain)
        fits = [start+length < 1 << 64 for start, length in self.regions]
        self.fits = ops.And(*fits)
        self.valid = ops.And(*fits, *(self.apart(a, b) for a, b in itertools.product(self.outputs.values(), self.readable)),
                             *(self.apart(a, b) for a, b in itertools.combinations(self.outputs.values(), 2)))
        # The shared witness formatter evaluates this field even though
        # native diagnostics report the actual addresses instead of pages.
        self.pages = ops.IntVal(1 << 48)

    def mismatch(self, model, message, observed):
        try:
            super().mismatch(model, message, observed)
        except Failure as error:
            error.fields.pop("memory_pages", None)
            raise

    def unwrapped(self, word, guard, otherwise):
        word = self.simplify(word)
        total = machine_words.unwrapped(self.ops, word, 64)
        if total is not None and self.implied(guard, self.ops.And(0 <= total, total < 1 << 64)):
            return total
        return otherwise

    def caller(self):
        # A proof of a promise for which no native call exists is vacuous.
        if self.promised is not None:
            try:
                self.require(self.ops.Not(self.ops.And(self.valid, self.promised)), "has a caller")
            except Failure as error:
                if error.fields["code"] == "code_mismatch":
                    return
                raise
            codeproof.fail("code_mismatch", f"{self.name} has no valid caller", function=self.name)


def command(raw, expected):
    """LC_MAIN returns a normalized status to dyld, with no arguments observed."""
    start, functions = macho_library.bodies(raw)
    code = functions["_start"]
    if len(code) != 8:
        codeproof.fail("code_format", "expected a status and return at the Mach-O entry point")
    load, ret = struct.unpack("<II", code)
    if load & ~0x1fe0 != 0x52800000 or ret != RET:  # movz w0, #0..255
        codeproof.fail("code_format", "expected a constant exit byte in w0 followed by ret")
    status = (load >> 5) & 255
    if status != expected:
        codeproof.fail("code_mismatch", f"native code exits with {status} instead of {expected}",
                       function="_start", witness="executable", outcome={"status": status}, expected=expected)
    return {"format": "macos-arm64", "exit_status": status, "obligations": 1,
            "entry": macho_library.BASE+start,
            "functions": [{"name": "_start", "instructions": 2, "obligations": 1}]}


def mask(word, bits):
    """Decode the repeated, rotated run of ones in a logical immediate."""
    n, r, s = word >> 22 & 1, word >> 16 & 63, word >> 10 & 63
    length = ((n << 6) | (63-s)).bit_length()-1
    if length < 1 or 1 << length > bits:
        return None
    size = 1 << length
    ones = s % size + 1
    if ones == size:
        return None
    pattern = (1 << ones)-1
    shift = r % size
    value = (pattern >> shift | pattern << (size-shift)) % (1 << size)
    return sum(value << i for i in range(0, bits, size))


class Machine:
    Text, Flow = flow.Text, flow.Flow

    def __init__(self, proof, code):
        self.proof, self.ops = proof, proof.ops
        self.code = code
        self.pos = 0
        self.path = self.ops.BoolVal(True)
        self.memory = proof.start
        self.forget()
        if len(proof.params) > (8 if proof.regions else 6):
            self.invalid("too many arguments")
        # The caller supplies no guarantees about bits 32..63 of a w argument.
        self.regs = dict(enumerate(zip(proof.raw, proof.params, strict=True)))

    def forget(self):
        # Nothing about flags or intermediate values from a particular
        # iteration can be used at the head of an arbitrary iteration.
        self.flags = self.division = None
        self.shift = self.compared = self.trial_choice = None
        self.disjunction = self.shifted_or = self.join = None
        self.xor = self.negative = self.positive = None
        self.extensions = self.products = ()
        self.high = self.low = None

    def invalid(self, message):
        codeproof.fail("code_format", f"{self.proof.name} at instruction byte {self.pos}. {message}",
                       function=self.proof.name, offset=self.pos)

    def get(self, reg, bits):
        if reg == 31:
            return self.ops.IntVal(0)
        if reg not in self.regs or self.regs[reg][1] < bits:
            self.invalid("read of unspecified register bits")
        value, width = self.regs[reg]
        return value if bits == width else value % (1 << bits)

    def put(self, reg, bits, value, *, known=64):
        if reg == 31:  # ZR. Instructions where 31 means SP are checked separately.
            return
        if reg >= 18:
            self.invalid("reserved or callee-saved register")
        # Every W write clears the high half of X, even a move to itself.
        self.regs[reg] = value % (1 << bits), known
        return self.get(reg, bits)

    def condition(self, cc):
        if self.flags is None or cc >= 14:
            self.invalid("undefined flags or unsupported condition")
        n, z, c, v = self.flags
        if self.compared and cc >= 8:
            # After SUBS, use the underlying unsigned or signed comparison
            # directly. This avoids splitting a product proof on overflow.
            x, y, a, b = self.compared
            return (x > y, x <= y, a >= b, a < b, a > b, a <= b)[cc-8]
        test = (z, c, n, v, self.ops.And(c, self.ops.Not(z)), n == v, self.ops.And(n == v, self.ops.Not(z)))[cc//2]
        if cc//2 == 6 and self.positive is not None:
            test = self.positive
        return self.ops.Not(test) if cc & 1 else test

    def fits(self, value, bits):
        half = 1 << (bits-1)
        return self.ops.And(-half <= value, value < half)

    def equality(self, x, y, bits):
        # Compare a full product with its sign-extended low part. Each
        # recorded product fits the full width, so equality means the
        # mathematical product also fits the narrower signed type.
        for full, narrow in ((x, y), (y, x)):
            for result, width, exact in self.products:
                if width == bits and full.eq(result):
                    for extended, source, count, size in self.extensions:
                        if size == bits and narrow.eq(extended) and source.eq(result):
                            return self.fits(exact, count)
        return x == y

    def narrow(self, value, bits):
        for result, source, count, size in self.extensions:
            if size == bits and result.eq(value) and count*2 <= bits:
                return signed(self.ops, source % (1 << count), count)
        return None

    def arithmetic(self, x, y, bits, subtract, flags):
        total = x-y if subtract else x+y
        if flags:
            m = 1 << bits
            a, b = signed(self.ops, x, bits), signed(self.ops, y, bits)
            self.compared = (x, y, a, b) if subtract else None
            exact = a-b if subtract else a+b
            zero = self.equality(x, y, bits) if subtract else total % m == 0
            self.positive = None
            if (not subtract and self.negative and self.negative[2] == bits and
                    x.eq(self.negative[0]) and machine_words.constant(self.ops, y) == 1):
                # Signed GT after CMN x,#1 asks whether x was nonnegative.
                self.positive = self.ops.Not(self.negative[1])
            if subtract and self.shifted_or and x.eq(self.shifted_or[0]) and machine_words.constant(self.ops, y) == 0:
                zero = self.shifted_or[1]
            self.flags = (total % m >= m//2, zero,
                          x >= y if subtract else total >= m,
                          self.ops.Or(exact < -(m//2), exact >= m//2))
        return total

    def shifted(self, word, reg, bits):
        mode, amount = word >> 22 & 3, word >> 10 & 63
        if mode == 3 or amount >= bits:
            self.invalid("invalid or unsupported register shift")
        x = self.get(reg, bits)
        if not amount:
            return x
        if mode == 0:
            return (x * (1 << amount)) % (1 << bits)
        if mode == 2:
            x = signed(self.ops, x, bits)
        return (x / (1 << amount)) % (1 << bits)

    def extended(self, word, reg, bits):
        option, shift = word >> 13 & 7, word >> 10 & 7
        width = 8 << (option & 3)
        if width > bits or shift > 4:
            self.invalid("unsupported register extension")
        x = self.get(reg, width)
        if option & 4:
            x = signed(self.ops, x, width)
        return (x * (1 << shift)) % (1 << bits)

    def divide(self, rd, bits, x, y, is_signed):
        # SDIV and UDIV return zero for a zero divisor. MIN / -1 wraps.
        # Carry the exact remainder through a matching MSUB. This avoids
        # asking the integer checker about a product of two wrapped words.
        a, b = (signed(self.ops, x, bits), signed(self.ops, y, bits)) if is_signed else (x, y)
        a = self.proof.operand(a, path=self.path)
        b = self.proof.operand(b, path=self.path)
        constant = machine_words.constant(self.ops, b)
        if constant == 0:
            q, r = self.ops.IntVal(0), a
        else:
            d = b if constant is None else constant
            q, r = truncating_division(self.ops, a, d) if is_signed else (a/d, a%d)
            if constant is None:
                q, r = self.ops.If(b == 0, 0, q), self.ops.If(b == 0, a, r)
        self.put(rd, bits, q)
        if rd != 31:
            self.division = bits, self.get(rd, bits), y, x, r

    def select(self, word, bits, rd, rn, rm):
        ops = self.ops
        cc = word >> 12 & 15
        guard = self.condition(cc)
        x, y = self.get(rn, bits), self.get(rm, bits)
        if word & (1 << 30):
            y = -1-y
        if word & 0x400:
            y += 1
        if rm == 31:
            # CSET selects 0 or 1. Keep the literal visible so a later
            # TST on two such flags can stay in integer arithmetic.
            y = ops.simplify(y)
        # Opposite conditions on the same flags choose opposite arms.
        if self.trial_choice is not None:
            flags, taken = self.trial_choice
            if flags is self.flags and cc in (taken, taken ^ 1):
                self.put(rd, bits, x if cc == taken else y)
                return
        value = ops.If(guard, x, y)
        result = self.put(rd, bits, value)
        if result is not None and self.join:
            before, total, fits = self.join
            if x.eq(before):
                self.join = result, ops.If(guard, total, y) % (1 << bits), ops.Implies(guard, fits)
            elif y.eq(before):
                self.join = result, ops.If(guard, x, total) % (1 << bits), ops.Or(guard, fits)

    def logic(self, word, bits, rd, rn, rm, op):
        ops = self.ops
        if word & 0x1f000000 == 0x0a000000:
            x = self.get(rn, bits)
            y = self.shifted(word, rm, bits)
            if word & (1 << 21):
                y = (1 << bits)-1-y
        else:
            immediate = mask(word, bits)
            if immediate is None or rd == 31 and op != 3:
                self.invalid("invalid logical immediate or stack write")
            # AND with a low mask cannot observe an unspecified high half.
            x = self.get(rn, 32 if op in (0, 3) and immediate < 1 << 32 else bits)
            y = ops.IntVal(immediate)
        value = None
        if self.shift and op in (0, 3):
            result, amount, table = self.shift
            for shifted, other in ((x, y), (y, x)):
                if shifted.eq(result) and (m := machine_words.constant(ops, other)) is not None:
                    value = self.lookup(amount, [item & m for item in table])
                    break
        if value is None and op == 1 and self.proof.regions:
            value = machine_words.with_flag(ops, "or", self.proof.simplify(x), self.proof.simplify(y))
        if value is None:
            value = logical(ops, ("and", "or", "xor", "and")[op], x, y, bits)
        result = self.put(rd, bits, value)
        if op == 3:
            self.positive = self.compared = None
            self.flags = value >= 1 << (bits-1), value == 0, ops.BoolVal(False), ops.BoolVal(False)
        if result is None:
            return
        if op == 2:
            self.xor = result, x, y
        if op == 1:
            self.disjunction = result, x, y
            # OR packs two fields by addition if their bits don't overlap.
            # A later select may discard the packed value when they do.
            for upper, lower in ((x, y), (y, x)):
                zeros = machine_words.low_zeros(ops, upper)
                if zeros > 1:
                    self.join = result, (x+y) % (1 << bits), lower < zeros
                    break

    def bit_field(self, word, bits, rd, rn):
        ops = self.ops
        unsigned = word & (1 << 30)
        r, s = word >> 16 & 63, word >> 10 & 63
        if word >> 22 & 1 != word >> 31 or max(r, s) >= bits:
            self.invalid("invalid bit field")
        shift, width = (0, s-r+1) if s >= r else (bits-r, s+1)
        # SXTB/SXTH/SXTW to an X register read only a W argument.
        x = self.get(rn, 32 if s < 32 and rn in self.regs and self.regs[rn][1] == 32 else bits)
        data = x % (1 << (s+1))
        if s >= r and r:
            data = data / (1 << r)
        value = (data if unsigned else signed(ops, data, width)) * (1 << shift)
        same_xor = self.xor and x.eq(self.xor[0])
        if not unsigned and r == s == bits-1 and same_xor:
            value = ops.If(machine_words.xor_sign(*self.xor[1:], bits), -1, 0)
        result = self.put(rd, bits, value)
        if result is None:
            return
        if not unsigned and r == 0:
            self.extensions += ((result, x, width, bits),)
            if same_xor:
                self.negative = result, machine_words.xor_sign(*self.xor[1:], width), bits
        if unsigned and s == bits-1 and self.disjunction and x.eq(self.disjunction[0]):
            _, a, b = self.disjunction
            self.shifted_or = result, ops.And(a < 1 << r, b < 1 << r)

    def multiply(self, word, bits, rd, rn, rm, ra):
        ops = self.ops
        x, y, a = self.get(rn, bits), self.get(rm, bits), self.get(ra, bits)
        if word & 0x8000:
            last = self.division
            if last and last[0] == bits and x.eq(last[1]) and y.eq(last[2]) and a.eq(last[3]):
                self.put(rd, bits, last[4])
            else:
                self.put(rd, bits, a-product(ops, x, y))
            return
        if ra != 31:
            self.put(rd, bits, a+product(ops, x, y))
            return
        # For two sign-extended half-width operands the entire signed
        # product fits. Otherwise keep just the low bits of the product.
        left, right = self.narrow(x, bits), self.narrow(y, bits)
        if left is not None and right is not None:
            result = self.put(rd, bits, left*right)
            if result is not None:
                self.products += ((result, bits, left*right),)
        else:
            result = self.put(rd, bits, product(ops, x, y))
        if bits == 64 and result is not None:
            self.low = result, x, y

    def lookup(self, amount, table):
        # A shifted bit AND a character mask leaves very few nonzero cases.
        value = self.ops.IntVal(0)
        for i, item in enumerate(table):
            if item:
                value = self.ops.If(amount == i, item, value)
        return value

    def variable_shift(self, word, bits, rd, rn, rm):
        value = self.get(rn, bits)
        amount = self.get(rm, 32) % bits
        right = word & 0x400
        n = machine_words.constant(self.ops, value)
        if n is not None:
            table = [n >> i if right else (n << i) % (1 << bits) for i in range(bits)]
            result = self.put(rd, bits, self.lookup(amount, table))
            if result is not None:
                self.shift = result, amount, table
        else:
            for i in range(bits.bit_length()-1):
                power = 1 << (1 << i)
                value = self.ops.If(amount / (1 << i) % 2 == 1, value / power if right else value * power, value)
            self.put(rd, bits, value)

    def access(self, word, rt, rn, rm):
        if rn == 31 or not self.proof.regions:
            self.invalid("memory access without a slice base")
        size = 1 << (word >> 30)
        base = self.get(rn, 64)
        if word & (1 << 24):  # Unsigned immediate scaled by access size.
            offset = (word >> 10 & 4095)*size
        elif word & (1 << 21):  # Extended register, optionally scaled.
            option = word >> 13 & 7
            if option not in (2, 3, 6, 7):
                self.invalid("invalid address extension")
            width = 64 if option & 1 else 32
            offset = self.get(rm, width)
            if option & 4:
                offset = signed(self.ops, offset, width)
            if word & (1 << 12):
                offset = offset*size
        else:  # LDUR / STUR or signed pre/post-indexed immediate
            offset = ((word >> 12 & 511) + 256) % 512 - 256
        update = flow.writeback(word)
        if update and rn == rt:
            self.invalid("overlapping address writeback and data register")
        # Proving the exact sum is inside a valid slice proves it fits in
        # 64 bits too. A wrapped address cannot justify an access.
        address = base if update and not word & 0x800 else base + offset
        if word & (1 << 22):
            # Even an LDR to the zero register performs the read.
            value = self.proof.load(address, 0, size, self.path, self.memory)
            self.put(rt, 64 if size == 8 else 32, value)
            if not self.proof.trial:
                self.proof.reads.add(self.pos)
        else:
            if not self.proof.outputs:
                self.invalid("store without a writable slice")
            self.memory = self.proof.store(address, 0, size, self.get(rt, size*8), self.path, self.memory)
            if not self.proof.trial:
                self.proof.writes.add(self.pos)
        if update:
            self.put(rn, 64, base + offset)

    def step(self, word):
        ops = self.ops
        bits = 64 if word >> 31 else 32
        rd, rn, rm, ra = word & 31, word >> 5 & 31, word >> 16 & 31, word >> 10 & 31
        op = word >> 29 & 3
        flags, sub = op & 1, op & 2
        if flow.memory(word):
            return self.access(word, rd, rn, rm)
        if word & 0x7fe0f800 == 0x1ac02000:  # LSLV / LSRV
            return self.variable_shift(word, bits, rd, rn, rm)
        if word & 0x1f800000 == 0x12800000:  # MOVN / MOVZ / MOVK
            shift = (word >> 21 & 3)*16
            if op == 1 or shift >= bits:
                self.invalid("invalid wide move")
            value = ops.IntVal((word >> 5 & 0xffff) << shift)
            if op == 0:
                value = -1-value
            elif op == 3:
                old = self.get(rd, bits)
                value += old - (old / (1 << shift) % 65536) * (1 << shift)
        elif word & 0xffe0ffe0 == 0xaa0003e0 and rm in self.regs and self.regs[rm][1] == 32:
            # MOV Xd,Xm can carry an unspecified high half through to a W return.
            self.put(rd, 32, self.get(rm, 32), known=32)
            return
        elif word & 0xffe00000 == 0x8b000000 and any(
                reg in self.regs and self.regs[reg][1] == 32 for reg in (rn, rm)):
            # ADD Xd,Xn,Xm,LSL #k has no flags. Unspecified upper bits
            # cannot affect the low half, even if the shift exceeds 31.
            value = self.get(rn, 32) + self.get(rm, 32) * (1 << (word >> 10 & 63))
            self.put(rd, 32, value, known=32)
            return
        elif (word & 0x1f800000 == 0x11000000 or word & 0x1f200000 == 0x0b000000
              or word & 0x1fe00000 == 0x0b200000):  # ADD(S) / SUB(S)
            if word & 0x1f200000 == 0x0b000000:
                y = self.shifted(word, rm, bits)
            else:
                if rn == 31 or rd == 31 and not flags:
                    self.invalid("stack pointer access")
                if word & 0x1f800000 == 0x11000000:
                    y = ops.IntVal((word >> 10 & 4095) << (12 if word & (1 << 22) else 0))
                else:
                    y = self.extended(word, rm, bits)
            x = self.get(rn, bits)
            if word & 0x1fe0fc00 in (0x0b208000, 0x0b20a000, 0x0b20c000) and rn == rm:
                self.extensions += ((y, x, 8 << (word >> 13 & 3), bits),)
            value = self.arithmetic(x, y, bits, sub, flags)
            # A signed 64-bit multiply fits iff its upper 64 bits
            # equal an arithmetic right shift by 63 of the lower 64.
            if (word & 0xffe0fc00 == 0xeb80fc00 and self.high and self.low and
                    x.eq(self.high[0]) and self.get(rm, 64).eq(self.low[0])):
                _, left, right, exact = self.high
                _, a, b = self.low
                if left.eq(a) and right.eq(b) or left.eq(b) and right.eq(a):
                    n, _, c, v = self.flags
                    self.flags = n, self.fits(exact, 64), c, v
        elif word & 0x3fe00410 == 0x3a400000:  # CCMP / CCMN
            guard = self.condition(word >> 12 & 15)
            y = ops.IntVal(rm) if word & 0x800 else self.get(rm, bits)
            self.arithmetic(self.get(rn, bits), y, bits, sub, True)
            self.positive = self.compared = None
            self.flags = tuple(ops.If(guard, flag, bool(word & bit))
                               for flag, bit in zip(self.flags, (8, 4, 2, 1)))
            return
        elif word & 0x3fe00800 == 0x1a800000:  # CSEL / CSINC / CSINV / CSNEG
            return self.select(word, bits, rd, rn, rm)
        elif word & 0x1f800000 == 0x12000000 or word & 0x1f000000 == 0x0a000000:
            return self.logic(word, bits, rd, rn, rm, op)
        elif word & 0x3f800000 == 0x13000000:  # SBFM / UBFM
            return self.bit_field(word, bits, rd, rn)
        elif word & 0x7fe0f800 == 0x1ac00800:  # UDIV / SDIV
            return self.divide(rd, bits, self.get(rn, bits), self.get(rm, bits), word & 0x400)
        elif word & 0x7fe00000 == 0x1b000000:  # MADD / MSUB
            return self.multiply(word, bits, rd, rn, rm, ra)
        elif word & 0xff600000 == 0x9b200000:  # (S/U)MADDL / (S/U)MSUBL
            x, y, a = self.get(rn, 32), self.get(rm, 32), self.get(ra, 64)
            if not word & (1 << 23):
                x, y = signed(ops, x, 32), signed(ops, y, 32)
            value = a-product(ops, x, y) if word & 0x8000 else a+product(ops, x, y)
            result = self.put(rd, bits, value)
            if not word & 0x808000 and ra == 31 and result is not None:  # SMULL
                self.products += ((result, bits, value),)
            return
        elif word & 0xff60fc00 == 0x9b407c00:  # SMULH / UMULH
            x, y = self.get(rn, 64), self.get(rm, 64)
            if not word & (1 << 23):
                exact = product(ops, signed(ops, x, 64), signed(ops, y, 64))
                result = self.put(rd, 64, exact / (1 << 64))
                if result is not None:
                    self.high = result, x, y, exact
                return
            value = product(ops, x, y) / (1 << 64)
        else:
            self.invalid(f"unsupported arm64 instruction 0x{word:08x}")
        self.put(rd, bits, value)

    def branch(self, word):
        if word & 0xff000010 == 0x54000000:  # B.cond
            return self.condition(word & 15)
        if word & 0x7e000000 == 0x34000000:  # CBZ / CBNZ
            test = self.get(word & 31, 64 if word >> 31 else 32) == 0
        else:  # TBZ / TBNZ
            bit = (word >> 31)*32 + (word >> 19 & 31)
            value = self.get(word & 31, 64 if bit >= 32 else 32)
            test = value < 1 << bit if bit in (31, 63) else value / (1 << bit) % 2 == 0
        return self.ops.Not(test) if word & (1 << 24) else test

    def slots(self, registers):
        return [(width, self.get(reg, width)) for reg, width in registers] + [(0, self.memory)]

    def resume(self, registers, slots):
        self.forget()
        self.regs = {reg: (word, width) for (reg, width), (_, word) in zip(registers, slots)}
        self.memory = slots[-1][1]

    @staticmethod
    def effects(words):
        """The registers that these instructions can change, and whether one stores."""
        wrote, stores = set(), False
        for word in words:
            if flow.writeback(word):
                wrote.add(word >> 5 & 31)
            if flow.memory(word) and not word & (1 << 22):
                stores = True
            elif (flow.conditional(word) is None and word & 0x7c000000 != 0x14000000
                  and word & 0x3fe00410 != 0x3a400000 and word != RET):
                wrote.add(word & 31)
        return wrote, stores

    def carried(self, graph, point, wrote):
        """Each register that has a value here, with the width to follow through the loop."""
        return tuple((reg, width) for reg, (_, width) in sorted(self.regs.items()))

    def enter(self, graph, point):
        proof = self.proof
        # An overestimate is safe. Each return to the head also checks the
        # unchanged slots, so a new instruction cannot silently escape this list.
        wrote, stores = self.effects(graph.text.words[node.at] for node in graph.heads[point])
        registers = self.carried(graph, point, wrote)
        slots = self.slots(registers)
        changed = tuple(i for i, (reg, _) in enumerate(registers) if reg in wrote)
        if stores and not proof.outputs:
            self.invalid("store without a writable slice")
        proof.loops.add(point.at)
        self.path = proof.admitted(self.path)
        simplify_counters(proof, self.path, changed, slots)
        # Another path can arrive with other registers. What it learned about its slots says nothing about these.
        place = point.at, tuple(reg for reg, _ in registers)
        loop_guesses(proof, place, changed, slots)

        def follow(trial, loop, head):
            state = copy(self)
            state.proof, state.path = trial, self.ops.BoolVal(True)
            state.resume(registers, head)
            state.walk(graph, point, {point: (loop, registers)}, trial_head=point)

        loop = wasm_loops.enter(proof, self.path, slots, (*changed, -1) if stores else changed,
                                len(changed), follow, place)
        self.resume(registers, slots)
        return loop, registers

    def again(self, loop, registers):
        slots = self.slots(registers)
        for i, ((_, before), (_, after)) in enumerate(zip(loop.head, slots, strict=True)):
            index = -1 if i == len(registers) else i
            if index not in loop.changed and not before.eq(after):
                self.invalid("unexpected change on a loop back-edge")
        loop.again(self.proof, self.path, slots)

    def returned(self):
        """The value that the caller sees."""
        proof = self.proof
        result = self.get(0, proof.results[0]) if proof.results else self.ops.IntVal(0)
        if self.join and result.eq(self.join[0]) and proof.implied(self.path, self.join[2]):
            return self.join[1]
        return result

    @staticmethod
    def selects(word):
        return word & 0x7fe00c00 == 0x1a800000  # CSEL / CSINC

    def walk(self, graph, entry, loops, *, trial_head=None):
        proof = self.proof
        pending, cases = [(self, entry, loops)], []
        visits = 0
        while pending:
            state, point, loops = pending.pop()
            while True:
                if trial_head and point not in graph.heads[trial_head]:
                    break
                state.pos = at = point.at
                visits += 1
                if visits > flow.MAX_VISITS:
                    state.invalid("function exceeds instruction budget")
                if point in graph.heads:
                    if point in loops and visits > 1:
                        state.again(*loops[point])
                        cases.append((state.path, None))
                        break
                    if not trial_head:
                        loops = {**loops, point: state.enter(graph, point)}
                if not proof.trial:
                    graph.text.visited.add(at)
                word, edges = graph.text.words[at], graph.edges[point]
                if graph.returns(word) and not edges:
                    result = state.returned()
                    cases.append((state.path, result, state.memory) if proof.outputs else (state.path, result))
                    break
                if graph.traps(word):
                    if proof.regions:
                        proof.stop(state.path)
                    else:
                        proof.require(self.ops.Not(state.path), "can reach a native trap")
                    cases.append((state.path, None))
                    break
                # Binary search often updates both ends with CSEL and
                # CSINC. Try each half separately when guessing invariants
                # that depend on a precondition. Split at most once. The
                # actual proof still checks the original conditional words.
                split = (proof.trial and proof.promised is not None and self.selects(word)
                         and state.trial_choice is None)
                if len(edges) == 2 or split:
                    cc = word >> 12 & 15 if split else None
                    guard = state.condition(cc) if split else state.branch(word)
                    taken = copy(state)
                    taken.regs = state.regs.copy()
                    taken.path = self.ops.And(state.path, guard)
                    if split:
                        taken.trial_choice = state.flags, cc
                        state.trial_choice = state.flags, cc ^ 1
                        taken.step(word)
                        state.step(word)
                    pending.append((taken, edges[0], loops))
                    state.path = self.ops.And(state.path, self.ops.Not(guard))
                elif not graph.moves_only(word):
                    state.step(word)
                point = edges[-1]
        return cases

    def verify(self, text=None):
        standalone = text is None
        if standalone:
            text = self.Text({self.proof.name: self.code})
        graph = self.Flow(text, self.proof.name, self.proof.regions or self.proof.depth)
        cases = self.walk(graph, graph.entry, {})
        if standalone:
            text.complete()
        codeproof.finish_paths(self.proof, cases)
        row = {**self.proof.report(), "instructions": len({point.at for point in graph.edges}),
               "symbol": "slop_export_"+self.proof.name}
        if graph.calls:
            row["calls"] = len(graph.calls)
        return row


def simplify_counters(proof, path, changed, slots):
    # A compiler may initialize a counter from any register that a branch
    # has just found to be zero, such as the carry flag of a range check.
    for i in changed:
        width, value = slots[i]
        if machine_words.constant(proof.ops, value) is None and proof.implied(path, value == 0):
            slots[i] = (width, proof.ops.IntVal(0))


def loop_guesses(proof, at, changed, slots):
    """Suggest relations between registers. Induction checks every guess."""
    zero, one, sizes = [], [], []
    for i in changed:
        value = proof.simplify(slots[i][1])
        n = machine_words.constant(proof.ops, value)
        if n == 0:
            zero.append(i)
        elif n == 1:
            one.append(i)
        elif any(value.eq(length) for _, length in proof.regions):
            sizes.append(i)
    guesses = proof.suggestions.setdefault(at, [])
    for i in changed:
        guesses.append(lambda s, i=i: s[i][1] > 0)
    # Clang can walk up a slice while counting down from zero. The sum
    # of the pointer and counter stays at the base, modulo one word.
    for i, j, (base, _) in itertools.product(changed, zero, proof.regions):
        if slots[i][1].eq(base) and i != j:
            guesses.append(lambda s, i=i, j=j, base=base: proof.ops.Or(
                s[i][1]+s[j][1] == base, s[i][1]+s[j][1] == base+(1 << 64)))
    # A while loop may retain its previous interval and a first-iteration
    # flag. Its upper bound may be a fixed length or another counter.
    for flag, (_, length), low, previous in itertools.product(one, proof.regions, zero, zero):
        if low != previous:
            guesses.append(lambda s, f=flag, n=length, l=low, p=previous: proof.ops.Or(
                s[f][1] % 2 == 1, n-s[l][1] < s[p][1]))
            # Clang can save the negated measure (old index minus length).
            # Adding the length back recovers the old index modulo 2**64.
            guesses.append(lambda s, f=flag, n=length, l=low, p=previous: proof.ops.Or(
                s[f][1] % 2 == 1, (s[p][1]+n) % (1 << 64) < s[l][1]))
    for flag, high, low, previous in itertools.product(one, sizes, zero, zero):
        if low != previous:
            guesses.append(lambda s, f=flag, h=high, l=low, p=previous: proof.ops.Or(
                s[f][1] % 2 == 1, s[h][1]-s[l][1] < s[p][1]))
            guesses.append(lambda s, f=flag, h=high, p=previous: proof.ops.Or(
                s[f][1] % 2 == 1, s[h][1] < s[p][1]))
    # GCC starts an "entered" flag at zero and sets it after the first
    # iteration. The other two zeroes may be the lower bound and measure.
    for high, (flag, low, previous) in itertools.product(sizes, itertools.permutations(zero, 3)):
        guesses.append(lambda s, f=flag, h=high, l=low, p=previous: proof.ops.Or(
            s[f][1] == 0, s[h][1]-s[l][1] < s[p][1]))
    if not sizes:
        for (_, n), (flag, low, prev) in itertools.product(proof.regions, itertools.permutations(zero, 3)):
            guesses.append(lambda s, f=flag, n=n, l=low, p=prev: proof.ops.Or(
                s[f][1] == 0, n-s[l][1]+1 == s[p][1]))


def elf_bodies(raw, names, *, machine=elf_library.AARCH64):
    # The dynamic symbol table is in hash order. Rebuild the complete
    # .text in address order, including any private helpers between
    # exports, so PC-relative instructions retain their real targets.
    functions = elf_library.functions(raw, names, machine=machine)
    spans = [(fn.start, fn.end, name) for name, fn in functions.items()]
    spans.extend((lo, hi, lo) for lo, hi in next(iter(functions.values())).gaps)
    bodies, unit = {}, native_proof.unit(raw) if machine == elf_library.RISCV64 else 4
    for lo, hi, name in sorted(spans):
        elf_library.require(lo % unit == hi % unit == 0, "unaligned instructions")
        bodies[name] = raw[lo:hi]
    return bodies


def prove(spec, bodies, text, machine, target):
    """Check each export against its contract and source, then require that no instruction is left over."""
    errors, too_deep = codeproof.undecided(spec.program)
    rows, count = [], 0
    try:
        for name in spec.exports:
            proof = Obligation(spec, name)
            if proof.regions:
                proof.settle()
                proof.caller()
            row, proof = proof.patiently(lambda proof: machine(proof, bodies[name]).verify(text))
            rows.append(row)
            count += proof.integer_refutations
        text.complete()
    except Invalid as exc:
        codeproof.fail("code_format", f"invalid {target} loop. {exc}")
    except errors as exc:
        codeproof.fail("code_unknown", f"could not decide a native function obligation. {solver_problem(exc)}")
    except too_deep:
        codeproof.fail("code_unknown", "could not decide a native function obligation. It chains too many operations")
    except Rejected as exc:
        codeproof.fail("code_unknown", f"could not decide a native function obligation. {exc}",
                       **{key: value for key, value in exc.diagnostic.items() if key not in ("category", "code", "message")})
    return {"functions": rows, "imports": [], **codeproof.engine(spec, count),
            "obligations": sum(row["obligations"] for row in rows)}


def native_profile(spec, target):
    if spec.program.data["usize_bits"] != 64:
        codeproof.fail("code_profile", f"{target} requires a 64-bit source proof")
    return spec if isinstance(spec, Profile) else library_profile(spec.program, tuple(spec.exports))


def validate(raw, spec, *, filename=None, elf=False):
    spec = native_profile(spec, "arm64")
    if elf:
        bodies = elf_bodies(raw, spec.exports)
    else:
        _, bodies = macho_library.bodies(raw, spec.exports, filename=filename)
    text = flow.Text(bodies)
    if elf:
        # GCC uses BRK #1000 for __builtin_trap, Clang uses BRK #1.
        for at, word in text.words.items():
            if word == 0xd4207d00:
                text.words[at] = flow.TRAP
    return {"format": "linux-arm64-elf" if elf else "macos-arm64-macho", **prove(spec, bodies, text, Machine, "arm64")}
