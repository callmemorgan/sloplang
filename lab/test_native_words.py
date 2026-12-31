"""Compare the native reader with the processor on short random functions.

The reader follows each function with unknown inputs, with Z3 and without it.
The processor runs the same bytes on words near the constants in the code.
Every register and flag that the reader defines must hold the same value.
The rewriting of each claim before its proof has a test of its own.
"""

from copy import copy
from itertools import product
import operator
from pathlib import Path
import random
import re
import struct
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import z3

from lab import (codeproof, integer_kernel, integer_terms, linked_integer, machine_words, native_proof,
                 replay_terms, verified, x86_proof)
from lab.contracts import truncating_division


# Load nine registers and the flags, call the code and store them all again.
# After a trap every word is zero, including the flags.
HARNESS = r"""
#include <setjmp.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>

static sigjmp_buf stopped;
static void stop(int number) { siglongjmp(stopped, number); }

int main(void) {
    unsigned char *code = mmap(0, 4096, PROT_READ|PROT_WRITE|PROT_EXEC, MAP_PRIVATE|MAP_ANONYMOUS, -1, 0);
    uint32_t head[2];
    uint64_t w[10];
    if (code == MAP_FAILED) return 2;
    signal(SIGFPE, stop);
    signal(SIGILL, stop);
    while (fread(head, 4, 2, stdin) == 2) {
        if (head[0] > 4096 || fread(code, 1, head[0], stdin) != head[0]) return 1;
        while (head[1]--) {
            if (fread(w, 8, 10, stdin) != 10) return 1;
            if (sigsetjmp(stopped, 1)) memset(w, 0, sizeof w);
            else {
                register uint64_t r8 __asm__("r8") = w[5], r9 __asm__("r9") = w[6];
                register uint64_t r10 __asm__("r10") = w[7], r11 __asm__("r11") = w[8];
                __asm__ volatile("push %[flags]; popfq; call *%[code]; pushfq; pop %[flags]"
                    : "+a"(w[0]), "+c"(w[1]), "+d"(w[2]), "+S"(w[3]), "+D"(w[4]),
                      "+r"(r8), "+r"(r9), "+r"(r10), "+r"(r11), [flags] "+r"(w[9])
                    : [code] "r"(code) : "cc", "memory");
                w[5] = r8; w[6] = r9; w[7] = r10; w[8] = r11;
            }
            fwrite(w, 8, 10, stdout);
        }
    }
    return 0;
}
"""
REGISTERS = (0, 1, 2, 6, 7, 8, 9, 10, 11)
CONDITIONS = (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 12, 13, 14, 15)
FLAGS = 0x8d5  # overflow, sign, zero, adjust, parity and carry
BOUNDS = {"u64": (0, 2**64-1), "i64": (-2**63, 2**63-1), "u32": (0, 2**32-1), "i32": (-2**31, 2**31-1),
          "u16": (0, 65535), "i8": (-128, 127)}

# Opcodes by purpose, first those with two registers. A digit after the slash
# goes in the register field. Clearing the lowest bit gives the byte form.
# The sign of rax fills more of rax for "widen" and all of rdx for "high".
OPCODES = {
    "add": "01 03 05 81/0 83/0 ff/0", "or": "09 0b 0d 81/1 83/1", "adc": "11 13 15 81/2 83/2",
    "sbb": "19 1b 1d 81/3 83/3",
    "and": "21 23 25 81/4 83/4", "sub": "29 2b 2d 81/5 83/5 ff/1 f7/3", "xor": "31 33 35 81/6 83/6",
    "cmp": "39 3b 3d 81/7 83/7", "test": "85 85 a9 f7/0", "load": "b8 c7/0", "move": "89 8b",
    "sign": "0fbf 63", "widen": "98", "high": "99", "zero": "0fb7", "not": "f7/2", "lea": "8d", "left": "c1/4",
    "right": "c1/5 c1/7", "top": "c1/5 c1/7", "once": "c1/4 c1/5 c1/7", "mul": "0faf 0faf 69 6b",
    "wide": "f7/4 f7/5", "div": "f7/6 f7/7", "set": "0f90/0", "choose": "0f40", "flip": "0fba/7"}
ACCUMULATOR = "05 0d 15 25 2d 35 3d a9".split()  # These always use rax and a constant.
WITHOUT_NUMBER = "sign zero move widen high not wide div set choose".split()
FIXED = {"start64": "48 89 f8", "start32": "89 f8", "byte": "b0 05", "return": "c3", "trap": "0f 0b", "else": "eb 00"}
PLACES = (0, 1, 2, 3, 7, 8, 9, 15, 16, 31, 32, 33, 63, 64)
COUNTS = (1, 7, 8, 15, 16, 31, 32, 63)

# Orders of instructions that the reader treats specially. A number is the
# width of an instruction. W and V stand for one width each in a function.
# The letters after a colon name its operands: a register and a constant, or
# two registers. The letters a, b and c are any registers, x is rax, y is rdx
# and s is rsi. The rest is random.
SHAPES = """
signW:a signW:c xorW:ac rightV:a
signW:a signW:c xorW:ac notW:a rightV:a
signW:a signW:c xorW:ac notV:a rightW:a
sign32:a sign32:c xor32:ac right64:a
sign32:a sign32:c xor64:ac right64:a
signW:a xorW:a topW:a
signW:a xorW:a notW:a topW:a
xorW:ac rightV:a
xor64:ac topV:a
xorW:ac topW:c
xorW:sc top8:s
xorW:ac load:a rightV:a
signW:a moveV:ab signW:c xorW:ac rightW:a
byte xorW:bc move32:bx top8:b
byte xorW:bc addW:bx top8:b
orW:ac cmpV:a
or64:ac cmpV:a
orW:ac testV:a
orW:ac testW:a
load64:b orW:ac testV:ab
load64:b orW:ac cmpV:ab
load64:b orW:ac cmpW:ba
load64:b or64:ac cmpV:ba
orW:ac rightV:a
orW:ac rightW:c
orW:ac rightW:a testV:aa
orW:ac rightW:a load:a testW:aa
orW:ac rightW:a loadW:b testW:bb
orW:ac leftW:a
signW:a testV:aa
sign32:a test64:aa
signW:a cmpV:ac
sign64:a cmp8:ac
signW:a load:a testV:aa
load64:a loadV:a
topW:a topW:c andW:ac
topW:a topW:c orW:ac
topW:a topW:c xorW:ac
cmp set:a cmp set:c and8:ac
cmp set:a cmp set:c or8:ac
cmp set:a cmp set:c xor8:ac
cmp set:a zero32:aa cmp set:c zero32:cc xor32:ac
moveW:ab moveW:cb xorW:ac
add adcV
sub add adcV
sub not adc
right adc
flip adc
add sbbV
sub add sbbV
sub not sbb
cmp sbbV:aa
sub sbbV:cc
cmp sbbW:aa andW:a addW:a
cmp sbbW:aa sbbV:cc
load64:a andV:ab
load64:b andV:ab
load64:a orV:ab
load64:b orV:ab
load64:a xorV:ab
load64:b xorV:ab
load64:a mulW:ab
load64:b mulW:ab
load64:c wideV:c rightV:y
byte cmp addV:ax
byte andW:ax
byte load8:a andW:ax
byte load8:a andW:xa
byte signV:ax
byte load8:x moveV:ax
byte xorV:xx
highV divV:c rightV:x
highV divV:c testV:xx
subW:yy divW:c
cmp jump highV divV:c land add
signW:c test jump xorW:ac rightW:a return land signW:a
test jump trap land lea
cmp jump add else sub land set
cmp jump load return land cmp set
cmp choose set
test jump cmp jump add return land sub land set
lea64 lea64 leaV
wide8 mulW:bc
test64:x
any any any any
""".strip().splitlines()+[f"cmp {name}V" for name in OPCODES]
ROUNDS = 12


def choices(seed):
    """Pick from any sequence. The same seed always gives the same items."""
    chance = random.Random(seed).random
    return lambda items: items[int(chance()*len(items))]


class Recorder(codeproof.Obligation):
    """Keep what the reader claims instead of proving it."""

    def __init__(self, ops, types):
        node = SimpleNamespace(has_variable_divisor=lambda bounds: False, nonlinear=lambda: True)
        params = [(f"x{i}", ty, "values") for i, ty in enumerate(types)]
        program = SimpleNamespace(ops=ops, replaying=ops is replay_terms, bounds=BOUNDS)
        exports = {"f": SimpleNamespace(node=node, params=params, result="u64", pre=())}
        super().__init__(codeproof.Profile(program, None, exports), "f")
        self.claims, self.ends = [], []

    def operand(self, value, **options):
        return value

    def require(self, condition, message, **observed):
        self.claims.append(condition)

    def finish(self, result, *, guard=None):
        pass

    def report(self):
        return {}

    def question(self):
        """Does the processor trap when a claim fails, and otherwise leave the same registers and flags?"""
        ops, facts = self.ops, []
        for state, result in self.ends:
            known = [result == ops.Int("r0") % 2**state.regs[0][1]]
            for reg, (value, defined, _, _) in state.regs.items():
                unchanged = any(value is word for word in self.raw)
                known += [state.low(reg, bits) == ops.Int(f"r{reg}") % 2**bits
                          for bits in (8, 16, 32, 64) if bits == defined or bits < defined and not unchanged]
            for cc in CONDITIONS:
                try:
                    known.append(state.condition(cc) == ops.Bool(f"cc{cc}"))
                except verified.Failure:
                    pass
            facts.append(ops.Implies(state.path, ops.And(*known)))
        returned = ops.Bool("returned")
        return ops.And(ops.And(*self.claims) == returned, ops.Implies(returned, ops.And(*facts)))


def unsearched(proof, value, *args, **options):
    """Stand in for the search for an argument with the same value, which has its own tests."""
    return value


class Reader(x86_proof.Machine):
    """Keep the registers and flags at each return."""

    def step(self):
        if self.code[self.pos] == 0xc3 and 0 in self.regs:
            self.proof.results = (self.regs[0][1],)  # Read every defined bit of rax.
        result = super().step()
        if result is not None:
            self.proof.ends.append((self, result))
        return result


class Function:
    """Fill in one shape. The same seed always gives the same function."""

    def __init__(self, shape, seed):
        self.pick = choices(f"{shape} {seed}")
        self.registers = {"x": 0, "y": 2, "s": 6}
        for letter in "abc":
            used = [self.registers.get(other) for other in "abc"]
            self.registers[letter] = self.pick([n for n in (0, 1, 2, 6, 7, 8) if n not in used])
        wide = self.pick((32, 32, 64))
        other = self.pick((8, 16, 32, 64, wide, wide))
        full = wide == 64 or "64" in shape or self.pick((True, False))
        self.types = [self.pick(("u64", "i64") if full else ("u32", "i32", "u16", "i8")) for _ in range(6)]
        self.numbers = [0, 1, 1 << (wide-1), 1 << (other-1)]
        steps = shape.replace("W", str(wide)).replace("V", str(other)).split()
        self.code = self.build(steps if steps[0] == "byte" else ["start64" if full else "start32", *steps])

    def number(self, bits):
        """A run of ones, often a single one or from the lowest bit, or a number close to it."""
        places = [n for n in PLACES if n <= bits]
        low, high = sorted((self.pick(places), self.pick(places)))
        run = self.pick((1 << low, (1 << high)-1, (1 << high)-(1 << low)))
        return self.pick((run, run, run, -run, run+1, run-1, run ^ 1 << self.pick(places))) % 2**64

    def word(self):
        """An input near a number in the code, sometimes with unrelated high bits."""
        n = self.pick(self.numbers)+self.pick((0, 0, 1, -1))
        if self.pick(range(10)) < 3:
            bits = self.pick((8, 16, 32))
            n = n % 2**bits+(self.pick(self.numbers) << bits)
        return self.pick((n, n, n, ~n, -n)) % 2**64

    def inputs(self, count):
        """Rows of nine registers and the flags. Two registers often hold the same word."""
        words = [self.word() for _ in range(32)]
        return [[*(self.pick(words) for _ in REGISTERS), 0x202 | self.pick(range(4096)) & FLAGS] for _ in range(count)]

    def instruction(self, step):
        """Bytes of one instruction, with more after it than the reader needs."""
        if step in FIXED:
            return bytes.fromhex(FIXED[step])
        if step == "jump":
            cc = self.pick(CONDITIONS)
            return bytes([15, 0x80 | cc, 0, 0, 0, 0]) if self.pick(range(10)) > 6 else bytes([0x70 | cc, 0])
        name, digits, letters = re.fullmatch(r"([a-z]+)(\d*):?([a-z]*)", step).groups()
        bits = int(digits or self.pick((8, 16, 32, 32, 64, 64)))
        if name == "any":
            name = self.pick(sorted(OPCODES))
        if name in ("widen", "high") and bits == 8:
            return b"\x66\x98"  # Extend al to ax.
        options = OPCODES[name].split()
        if letters:
            options = options[:2] if len(letters) == 2 else options[2:] or options
            options = [text for text in options if not (text in ACCUMULATOR and self.registers[letters[0]])]
        text, _, action = self.pick(options).partition("/")
        op = int(text, 16)
        if bits == 8:
            op &= ~8 if op == 0xb8 else ~1
        elif name in ("sign", "zero"):
            op &= ~self.pick((0, 1))  # Here the byte is the source.
        if name in ("set", "choose"):
            op |= self.pick(CONDITIONS)

        left, right = (self.registers[letter] if letter else self.pick(range(10))
                       for letter in (letters[:1], letters[1:]))
        index = 0
        number = self.number(bits)
        if name in ("left", "right", "top", "once"):
            number = {"top": bits-1, "once": 1}.get(name) or self.pick((*COUNTS, bits-1, bits-2))
            op |= 16*(number == 1)  # A shift by one has a form without a count.
            self.numbers.append(1 << number)
        if len(letters) < 2 and name not in WITHOUT_NUMBER:
            self.numbers += [number, number]
        tail = number.to_bytes(8, "little")

        if op & 0xf0 == 0xb0 and op < 256:
            op += left & 7
            left, right = 0, left
        elif not (text in ACCUMULATOR or name in ("widen", "high")):
            if action or not (op & 2 or name in ("choose", "lea") or op == 0x69):
                left, right = right, left  # The destination is in the other field.
            if action:
                left = int(action)
            part = 0xc0 | (left & 7) << 3 | right & 7
            if name == "lea":
                part ^= self.pick((0x40, 0x40, 0x80, 0xc0))
                if self.pick(range(10)) < 7:
                    scale, index, right = self.pick(range(4)), self.pick(range(10)), self.pick(range(10))
                    part, tail = part & 0xf8 | 4, bytes([scale << 6 | (index & 7) << 3 | right & 7])+tail
            tail = bytes([part])+tail
        # The highest bit of each register number goes in the REX prefix.
        rex = 8*(bits == 64) | (left >> 3) << 2 | (index >> 3) << 1 | right >> 3
        if rex or bits == 8 and self.pick((True, False)):
            rex |= 0x40
        small = bits == 16 or bits == 64 and self.pick(range(10)) == 0  # No effect on 64 bits.
        return b"\x66"*small+bytes([rex])*(rex > 0)+b"\x0f"*(op > 255)+bytes([op & 255])+tail

    def extend(self, state, step):
        """Choose an instruction again until the reader accepts it after the earlier ones."""
        for _ in range(40):
            result = copy(state)
            result.regs, result.signed_writes = state.regs.copy(), state.signed_writes.copy()
            result.code, result.pos = self.instruction(step), 0
            try:
                result.jump() if step == "jump" else result.step()
            except verified.Failure:
                continue
            result.code = result.code[:result.pos]
            return result
        return None

    def build(self, steps):
        state = x86_proof.Machine(Recorder(replay_terms, self.types), b"")
        code, jumps = bytearray(), []

        def land():
            at, size, before = jumps.pop()
            code[at-size:at] = (len(code)-at).to_bytes(size, "little")
            return before

        for step in steps:
            if step in ("return", "trap", "else"):
                # Only the last jump reaches the next instruction.
                code += bytes.fromhex(FIXED[step])
                after, state = state, jumps[-1][2]
                if step == "else":
                    land()
                    jumps.append((len(code), 1, after))
            elif step == "land":
                land()
            else:
                state = self.extend(state, step)
                if state is None:
                    return None
                code += state.code
                if step == "jump":
                    jumps.append((len(code), 1 if state.pos == 2 else 4, state))
        return bytes(code+b"\xc3")


OPERATIONS = {
    "+": operator.add, "-": operator.sub, "*": operator.mul, "neg": operator.neg, "not": operator.not_,
    "=": operator.eq, "!=": operator.ne, "<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge,
    "and": lambda *items: all(items), "or": lambda *items: any(items), "=>": lambda test, claim: not test or claim,
    "if": lambda test, yes, no: yes if test else no, "div": operator.floordiv, "mod": operator.mod,
    "quot": integer_kernel.trunc_div}


def evaluate(nodes, columns, count):
    """Answer a question for every input at once."""
    results = []
    for op, *args in nodes:
        if op in ("int", "bool"):
            result = args*count
        elif op in ("Int", "Bool"):
            result = columns[args[0]]
        else:
            args = [results[arg] for arg in args]
            if op in ("div", "mod", "quot"):
                args[1] = [divisor or 1 for divisor in args[1]]  # A claim has already failed for zero.
            result = list(map(OPERATIONS[op], *args)) if args else [op == "and"]*count
        results.append(result)
    return results[-1]


@unittest.skipUnless(native_proof.linux_x86_64(), "Linux x86-64 required to run the same instructions")
class ProcessorTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.work/"run.c").write_text(HARNESS)
        subprocess.run(["cc", "-O1", "-mno-red-zone", self.work/"run.c", "-o", self.work/"run"], check=True, timeout=30)
        self.enterContext(patch.object(linked_integer, "operand", unsearched))

    def run_all(self, jobs):
        """Run each function on its rows of nine registers and the flags."""
        data = bytearray()
        for code, rows in jobs:
            data += struct.pack("<II", len(code), len(rows))+code
            data += b"".join(struct.pack("<10Q", *row) for row in rows)
        result = subprocess.run([self.work/"run"], input=data, capture_output=True, timeout=30, check=True).stdout
        answers = struct.iter_unpack("<10Q", result)
        return [[next(answers) for _ in rows] for _, rows in jobs]

    def compare(self, proof, rows, answers, *, simplify=False):
        """Put what the processor did into the question about it."""
        inputs, outputs = (dict(zip((*REGISTERS, "flags"), zip(*table))) for table in (rows, answers))
        columns = {f"r{reg}": outputs[reg] for reg in REGISTERS}
        for i, (_, ty, _) in enumerate(proof.spec.exports["f"].params):
            words, bits = inputs[x86_proof.ARGUMENTS[i]], proof.spec.width(ty)
            columns[f"machine_arg_{i}"] = [word % 2**bits for word in words]
            columns[f"machine_high_{i}"] = [word % 2**proof.params[i] >> bits for word in words]
        carry, zero, sign, overflow = ([flags & bit != 0 for flags in outputs["flags"]] for bit in (1, 64, 128, 2048))
        less = list(map(operator.ne, sign, overflow))
        tests = (overflow, carry, zero, list(map(operator.or_, carry, zero)), sign, None, less,
                 list(map(operator.or_, less, zero)))
        columns |= {f"cc{cc}": [value != cc % 2 for value in tests[cc//2]] for cc in CONDITIONS}
        columns["returned"] = [flags != 0 for flags in outputs["flags"]]
        question = proof.question()
        if proof.ops is replay_terms:
            if simplify:
                question = machine_words.simplify(replay_terms, question, proof.parts, proof.signed_parts)
            return evaluate(replay_terms.encode([question]), columns, len(rows))
        same = []
        for i in range(len(rows)):
            words = [(z3.Bool(name), z3.BoolVal(column[i])) if type(column[i]) is bool else
                     (z3.Int(name), z3.IntVal(column[i])) for name, column in columns.items()]
            same.append(z3.is_true(z3.simplify(z3.substitute(question, *words))))
        return same

    def test_each_shape_on_both_routes(self):
        jobs, proofs = [], []
        for shape, seed in product(SHAPES, range(ROUNDS)):
            function = Function(shape, seed)
            for ops, count in ((replay_terms, 48), (z3, 4))[:1+(seed % 8 == 0)]:
                if function.code is None:
                    continue
                proof = Recorder(ops, function.types)
                try:
                    Reader(proof, function.code).verify()
                except verified.Failure:
                    continue  # Another path can leave a register or flag undefined.
                proofs.append((shape, seed, proof))
                jobs.append((function.code, function.inputs(count)))
        self.assertGreater(len(jobs), len(SHAPES)*ROUNDS)
        for (shape, seed, proof), (code, rows), answers in zip(proofs, jobs, self.run_all(jobs), strict=True):
            # A proof starts with the same simplification of every claim.
            agrees = self.compare(proof, rows, answers, simplify=seed % 4 == 1)
            for row, answer, same in zip(rows, answers, agrees, strict=True):
                self.assertTrue(same, (shape, seed, code.hex(" "), row, answer))
            if seed == 0:
                # The question has to notice a single wrong bit. After a trap there is nothing to compare.
                rax, *others = answers[0]
                self.assertEqual(self.compare(proof, rows[:1], [(rax ^ 1, *others)]), [others[-1] == 0])


class RefusalTests(unittest.TestCase):
    def test_registers_of_the_caller_cannot_be_used(self):
        # A function has to preserve rbx, rsp, rbp and r12 to r15.
        for reg in (3, 4, 5, 12, 13, 14, 15):
            low, high = reg & 7, reg >> 3
            codes = [[0x48 | high, 0x89, 0xf8 | low],              # mov reg,rdi
                     [0x48 | high << 2, 0x89, 0xc7 | low << 3],    # mov rdi,reg
                     [0x40 | high, 0xb0 | low, 5],                 # mov reg8,5
                     [0x48 | high, 0x8d, 0x44, 0x38 | low, 0],     # lea rax,[reg+rdi]
                     [0x48 | high << 1, 0x8d, 0x04, 7 | low << 3]]  # lea rax,[rdi+reg]
            if reg == 3:
                codes.append([0xb7, 5])  # mov bh,5
            elif reg == 4:
                codes.pop()  # This is an address without an index.
            for code in map(bytes, codes):
                with self.subTest(code=code.hex(" ")), self.assertRaisesRegex(verified.Failure, "callee-saved"):
                    x86_proof.Machine(Recorder(replay_terms, ["u64"]), code).step()

    @patch.object(linked_integer, "operand", unsearched)
    def test_undefined_flags_cannot_be_used(self):
        # The manual of Intel or AMD leaves these flags undefined. They can
        # hold any value, so running the code cannot show a mistake.
        overflow, carry, zero, sign = 0, 2, 4, 8
        uses = {0: {overflow}, 2: {carry}, 4: {zero}, 6: {carry, zero}, 8: {sign},
                12: {sign, overflow}, 14: {sign, overflow, zero}}
        for codes, undefined in (
                ("d0 e0, d1 e8, d1 f8, 48 d1 e0, f7 d0, 66 98, 99, 48 8d 04 08, 0f b6 c1, 0f 44 c1", set()),
                ("c0 e0 02, 66 c1 e8 02, c1 f8 02, 48 c1 e0 3f, 48 c1 f8 3f", {overflow}),
                ("f6 e1, 66 f7 e9, f7 e1, 48 f7 e9, 66 0f af c1, 0f af c1, 6b c1 03, 48 6b c1 03", {sign, zero}),
                ("0f ba f8 03, 66 0f ba f8 03, 48 0f ba f8 03", {sign, zero, overflow}),
                ("f6 f1, 66 f7 f9, f7 f1, 48 f7 f9", {sign, zero, overflow, carry})):
            for ops, code in product((replay_terms, z3), codes.split(", ")):
                # mov rax,rdi; cmp rax,rcx defines every flag before the instruction.
                state = x86_proof.Machine(Recorder(ops, ["u64"]*4), bytes.fromhex("48 89 f8 48 39 c8 "+code))
                for _ in range(3):
                    state.step()
                for cc in CONDITIONS:
                    with self.subTest(code=code, cc=cc):
                        if uses[cc & 14] & undefined:
                            with self.assertRaisesRegex(verified.Failure, "undefined flags"):
                                state.condition(cc)
                        else:
                            state.condition(cc)

    @patch.object(linked_integer, "operand", unsearched)
    def test_every_opcode_has_a_place_in_the_flag_tables(self):
        # The letters stand for the carry, zero, sign and overflow flags. An
        # instruction writes a flag (w), keeps it (k) or leaves it undefined
        # in the manual of Intel or AMD (u). BTC keeps the zero flag in one of
        # them only. A digit after a slash is part of the opcode. The shifts
        # c0 and c1 are by two here. The reader cannot learn an opcode without
        # a new entry, so look it up in both manuals.
        tables = {
            "wwww": "00-05 08-0d 10-15 18-1d 20-25 28-2d 30-35 38-3d 80/01234567 81/01234567 83/01234567 "
                    "84 85 a8 a9 d0/457 d1/457 f6/03 f7/03",
            "wwwu": "c0/457 c1/457", "kwww": "fe/01 ff/01", "wuuw": "69 6b 0faf f6/45 f7/45",
            "wuuu": "0fa3 0fba/7", "uuuu": "f6/67 f7/67",
            "kkkk": "63 88-8b 8d 98 99 b0-b2 b4-ba be bf c3 c6/0 c7/0 f6/2 f7/2 "
                    "0f40-0f49 0f4c-0f4f 0f90-0f99/0 0f9c-0f9f/0 0fb6 0fb7 0fbe 0fbf"}
        expected = {}
        for effect, items in tables.items():
            for item in items.split():
                opcodes, _, digits = item.partition("/")
                first, _, last = opcodes.partition("-")
                for op in range(int(first, 16), int(last or first, 16)+1):
                    expected |= {f"{op:02x}/{digit}": {effect} for digit in digits or [""]}
        found = {}
        proof = Recorder(replay_terms, [])
        words = {reg: replay_terms.Int(f"r{reg}") for reg in REGISTERS}
        before = [replay_terms.Bool(name) for name in ("carry", "zero", "sign", "overflow")]
        opcodes = {*range(256), *range(0xf00, 0x1000)}-{0x0f, 0x66, *range(0x40, 0x50)}
        for op, digit, mode, prefix in product(opcodes, range(8), (0xc1, 1), ("", "66", "48")):
            # The operand is rcx or an address in it.
            code = bytes.fromhex(f"{prefix}{op:0{4 if op > 255 else 2}x}{mode | digit << 3:02x} 02")+bytes(8)
            state = x86_proof.Machine(proof, code)
            state.regs = {reg: (word, 64, word, 64) for reg, word in words.items()}
            if op == 0x0fa3:  # Only BT with a known bit table is supported.
                mask = replay_terms.IntVal(0x2600)
                state.regs[1] = mask, 64, mask, 64
            state.carry, state.zero, state.sign, state.overflow = before
            try:
                state.step()
            except verified.Failure:
                continue
            after = state.carry, state.zero, state.sign, state.overflow
            effect = "".join("u" if new is None else "k" if new is old else "w" for old, new in zip(before, after))
            name = f"{op:02x}/"
            found.setdefault(name if name in expected else f"{name}{digit}", set()).add(effect)
        wrong = {name: (found.get(name), expected.get(name)) for name in found.keys() | expected.keys()
                 if found.get(name) != expected.get(name)}
        self.assertEqual(wrong, {})


class ClaimTests(unittest.TestCase):
    def test_rewriting_keeps_the_value_of_random_terms(self):
        # Every claim is rewritten before its proof. Compare short terms for
        # all values of a word with three bits and one with four.
        rows = list(product(range(8), range(16)))
        columns = dict(zip("xy", zip(*rows)))
        for ops, count in ((replay_terms, 4000), (z3, 100)):
            x, y = ops.Int("x"), ops.Int("y")
            for seed in range(count):
                pick = choices(seed)
                # Nested divisions are special when their numbers fit together.
                k, m = 1 << pick(range(1, 5)), 1 << pick(range(1, 5))
                numbers = (k, k, m, k*m, k*m, k*(m-1), m-1, 7*k)

                def term(depth):
                    n = pick(numbers)
                    if depth == 0 or pick(range(5)) == 0:
                        return pick((x, y, x, y, ops.IntVal(n), ops.IntVal(-n)))
                    a, b = term(depth-1), term(depth-1)
                    return pick((a+b, a-b, a*b, n-a, a % n, a % n, a % n, a / n, a / n, ops.If(a < b, a, b),
                                 truncating_division(ops, a, ops.IntVal(n))[0],
                                 (pick((x, y))+a*pick(numbers)) / n, a*n % pick(numbers) / k))

                value = term(3)
                claim = value == machine_words.simplify(ops, value, [(x, 3), (y, 4)], [(x, 3), (y, 4)])
                nodes = integer_terms.encode([claim])[0] if ops is z3 else replay_terms.encode([claim])
                self.assertTrue(all(evaluate(nodes, columns, len(rows))), (seed, value))
