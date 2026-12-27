"""Check register-only AArch64 leaf functions under the macOS calling convention."""

from copy import copy
import struct

from . import codeproof, machine_words, macho_library
from .contracts import Rejected, solver_problem, truncating_division
from .x86_proof import logical, product, signed


RET = 0xd65f03c0  # ret x30
MAX_STEPS = 128
MAX_VISITS = 1024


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
    def __init__(self, proof, code):
        self.proof, self.ops = proof, proof.ops
        self.code = code
        self.pos = 0
        self.path = self.ops.BoolVal(True)
        self.flags = self.division = None
        self.disjunction = self.shifted_or = self.join = None
        self.xor = self.negative = self.positive = None
        self.extensions = self.products = ()
        self.high = self.low = None
        if len(proof.params) > 6:
            self.invalid("more than six arguments")
        # The caller supplies no guarantees about bits 32..63 of a w argument.
        self.regs = dict(enumerate(zip(proof.raw, proof.params, strict=True)))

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
        guard = self.condition(word >> 12 & 15)
        x, y = self.get(rn, bits), self.get(rm, bits)
        if word & (1 << 30):
            y = -1-y
        if word & 0x400:
            y += 1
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
        x = self.get(rn, bits)
        if word & 0x1f000000 == 0x0a000000:
            y = self.shifted(word, rm, bits)
            if word & (1 << 21):
                y = (1 << bits)-1-y
        else:
            immediate = mask(word, bits)
            if immediate is None or rd == 31 and op != 3:
                self.invalid("invalid logical immediate or stack write")
            y = ops.IntVal(immediate)
        value = logical(ops, ("and", "or", "xor", "and")[op], x, y, bits)
        result = self.put(rd, bits, value)
        if op == 3:
            self.positive = None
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
        x = self.get(rn, bits)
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

    def step(self, word):
        ops = self.ops
        bits = 64 if word >> 31 else 32
        rd, rn, rm, ra = word & 31, word >> 5 & 31, word >> 16 & 31, word >> 10 & 31
        op = word >> 29 & 3
        flags, sub = op & 1, op & 2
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
            self.positive = None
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
            return self.condition(word & 15), word >> 5 & 0x7ffff, 19
        if word & 0x7e000000 == 0x34000000:  # CBZ / CBNZ
            test = self.get(word & 31, 64 if word >> 31 else 32) == 0
            return (self.ops.Not(test) if word & (1 << 24) else test), word >> 5 & 0x7ffff, 19
        if word & 0x7e000000 == 0x36000000:  # TBZ / TBNZ
            bit = (word >> 31)*32 + (word >> 19 & 31)
            test = self.get(word & 31, 64 if bit >= 32 else 32) / (1 << bit) % 2 == 0
            return (self.ops.Not(test) if word & (1 << 24) else test), word >> 5 & 0x3fff, 14
        if word & 0xfc000000 == 0x14000000:  # B, never BL
            return None, word & 0x3ffffff, 26
        return None

    def verify(self):
        if not self.code or len(self.code) % 4 or len(self.code) > 4*MAX_STEPS:
            self.invalid("invalid function length")
        pending, cases, visited = [(self, set())], [], set()
        visits = 0
        while pending:
            state, path = pending.pop()
            while True:
                at = state.pos
                if at in path or not 0 <= at < len(self.code):
                    state.invalid("cycle or out-of-body control flow")
                visits += 1
                if visits > MAX_VISITS:
                    state.invalid("function exceeds instruction budget")
                path.add(at)
                visited.add(at)
                word, = struct.unpack_from("<I", self.code, at)
                if word == RET:
                    result = state.get(0, self.proof.results[0])
                    if state.join and result.eq(state.join[0]) and self.proof.implied(state.path, state.join[2]):
                        result = state.join[1]
                    cases.append((state.path, result))
                    break
                if word == 0xd4200020:  # Clang's __builtin_trap
                    self.proof.require(self.ops.Not(state.path), "can reach a native trap")
                    break
                if edge := state.branch(word):
                    guard, offset, width = edge
                    target = at + 4*(offset if offset < 1 << (width-1) else offset-(1 << width))
                    if guard is None:
                        state.pos = target
                        continue
                    taken = copy(state)
                    taken.regs = state.regs.copy()
                    taken.pos = target
                    taken.path = self.ops.And(state.path, guard)
                    pending.append((taken, path.copy()))
                    state.path = self.ops.And(state.path, self.ops.Not(guard))
                else:
                    state.step(word)
                state.pos += 4
        if 4*len(visited) != len(self.code):
            self.invalid("unreachable instructions in function")
        codeproof.finish_paths(self.proof, cases)
        return {**self.proof.report(), "instructions": len(visited), "symbol": "slop_export_"+self.proof.name}


def validate(raw, spec, *, filename=None):
    _, bodies = macho_library.bodies(raw, spec.exports, filename=filename)
    errors, too_deep = codeproof.undecided(spec.program)
    rows, count = [], 0
    try:
        for name in spec.exports:
            proof = codeproof.Obligation(spec, name)
            rows.append(Machine(proof, bodies[name]).verify())
            count += proof.integer_refutations
    except errors as exc:
        codeproof.fail("code_unknown", f"could not decide a native function obligation. {solver_problem(exc)}")
    except too_deep:
        codeproof.fail("code_unknown", "could not decide a native function obligation. It chains too many operations")
    except Rejected as exc:
        codeproof.fail("code_unknown", f"could not decide a native function obligation. {exc}",
                       **{key: value for key, value in exc.diagnostic.items() if key not in ("category", "code", "message")})
    return {"format": "macos-arm64-macho", "functions": rows, "imports": [],
            **codeproof.engine(spec, count), "obligations": sum(row["obligations"] for row in rows)}
