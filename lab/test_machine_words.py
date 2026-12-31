"""Branch targets, cold traps and exact low-bit reads in linked functions."""

from itertools import product
import json
import operator
import random
import shutil
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import z3

from lab import (codeproof, contracts, elf_library, linked_integer, loop_samples, machine_words, native_proof,
                 replay_terms, test_byte_contracts as binary, test_linked_proof as linked,
                 test_policy as policy, test_verified as builds, test_wasm_proof as wasm,
                 verified, wasm_proof, x86_proof)
from tools import certify


SOURCE = builds.EXAMPLES/"midpoint.slop"
IDENTITY = """pub fn same_word(x:u32)->u32 ensures out==x = x
pub fn low_byte(x:u8)->u8 ensures out==x = x
fn main()->usize ensures out==0 = 0
"""


class WordTests(unittest.TestCase):
    def test_a_flag_changes_only_the_lowest_bit_of_a_word(self):
        for ops in (replay_terms, z3):
            word, flag = ops.Int("word"), ops.Int("flag")
            bit = ops.If(flag == 1, 1, 0)

            def value(term, **given):
                if ops is replay_terms:
                    return linked_integer.value(term, given)
                names = ((ops.Int(name), ops.IntVal(n)) for name, n in given.items())
                return ops.simplify(ops.substitute(term, *names)).as_long()

            for name, join in (("and", operator.and_), ("or", operator.or_), ("xor", operator.xor)):
                for left, right in ((word, bit), (bit, word), (word, bit % 256)):
                    term = machine_words.with_flag(ops, name, left, right)
                    for n, f in product((*range(9), 2**31, 2**32-2, 2**32-1, 2**64-1), (0, 1)):
                        self.assertEqual(value(term, word=n, flag=f), join(n, f), (name, n, f))
                # Neither of these is known to be 0 or 1.
                self.assertIsNone(machine_words.with_flag(ops, name, word, flag))

    def test_large_constants_become_small_ones_below_zero(self):
        rng = random.Random(6)
        for ops in (replay_terms, z3):
            words = x, y = ops.Int("x"), ops.Int("y")

            def total(depth):
                if not depth or rng.random() < .2:
                    return rng.choice((*words, *(ops.IntVal(n) for n in (0, 1, 2**31-1, 2**31, 2**32-1, 2**32, 2**63, 2**64-1))))
                a, b = total(depth-1), total(depth-1)
                return rng.choice((lambda: a+b, lambda: a-b, lambda: ops.If(x < y, a, b), lambda: a*2))()

            for _ in range(150):
                bits, before = rng.choice((32, 64)), total(3)
                same = before % (1 << bits) == machine_words.recentred(ops, before, bits) % (1 << bits)
                question = loop_samples.Question(ops, same)
                for a, b in ((0, 0), (1, 2**32-1), (2**31, 5), (2**64-1, 2**63)):
                    self.assertIs(question.value(loop_samples.State({"x": a, "y": b}, {}, ())), True)
            back = machine_words.recentred(ops, x+(2**32-1), 32)
            self.assertTrue(back.eq(x+ops.IntVal(-1)), back)

    def test_a_shared_word_is_read_once_for_its_low_zeros(self):
        # Each step uses the last word twice, so a walk over every path to it would never end.
        visits, read = 0, machine_words.low_zeros

        def counted(*args):
            nonlocal visits
            visits += 1
            self.assertLess(visits, 1000)
            return read(*args)

        for ops, scale in product((replay_terms, z3), (1, 4)):
            word = ops.Int("x") * scale
            for k in range(60):
                word = ops.If(word < k, word * 3, word + 8*k) % 2**32
            visits = 0
            with patch.object(machine_words, "low_zeros", counted):
                whole = machine_words.joined(ops, word, ops.IntVal(3), ())
            if scale == 1:
                self.assertIsNone(whole)  # The word can be odd.
            else:
                self.assertTrue(whole.eq(word+3))

    def test_low_bit_simplifications_preserve_the_original_terms(self):
        # Compare both expression builders to ordinary arithmetic over
        # complete small words. Include negative values and nonpower moduli.
        for ops in (replay_terms, z3):
            x, y = ops.Int("x"), ops.Int("y")
            a, b = x+8*y, y-8*x
            parts = [(x, 3), (y, 3)]
            terms = [a, b, a-b, b-a, (a+b)*4, (a-b)*ops.If(a>b, 4, 9),
                     (a-32) % 64, b % 12, a/7, b/8, (a-8*y)/2, (a%16)/2*2,
                     ops.If(a <= 9, a+1, b-5), (a%32)*(b%16), a*(b-a),
                     ((a*3)%15)/3, ((2*b)%8)/2, ((2*b)%7)/2, ((a*2)%7)/3,
                     a*b%(ops.IntVal(10)-3), (x*y)%(ops.IntVal(2)*3),
                     (x+32*y)/4, (x-32*y)/4, (x+27*y)/3, (x+32*y)/5, (x+y*6)/2,
                     ops.If(x<4, x, -8+x)*ops.If(y<4, y, -8+y), (x-32)*y, (-33+x)*y]
            for value, modulus in product(terms, (2, 3, 4, 8, 9, 32)):
                term = value % modulus
                simplified = machine_words.simplify(ops, term, parts)
                if ops is z3:
                    check = z3.Solver()
                    check.add(x>=0, y>=0, x<8, y<8, term!=simplified)
                    self.assertEqual(check.check(), z3.unsat, (term, simplified))
                else:
                    for i, j in product(range(8), repeat=2):
                        env = {"x": i, "y": j}
                        self.assertEqual(linked_integer.value(term, env), linked_integer.value(simplified, env))

    def test_repeated_squares_do_not_repeat_the_search_for_low_zeros(self):
        for ops in (replay_terms, z3):
            odd = ops.Int("x")
            even = odd*2
            for _ in range(16):
                odd, even = odd*odd, even*even
            with patch.object(ops, "is_int_value", wraps=ops.is_int_value) as asked:
                self.assertEqual(machine_words.low_zeros(ops, odd), 1)
                self.assertEqual(machine_words.low_zeros(ops, even), 1 << 64)
            self.assertLess(asked.call_count, 100)

    def test_a_named_product_can_hide_an_answer_but_never_change_one(self):
        x, y = z3.Ints("x y")
        inputs = tuple(product(range(5), repeat=2))
        chooser, named, open_, proved = random.Random(1), 0, 0, 0
        for _ in range(150):
            term = x
            for _ in range(chooser.randrange(2, 5)):
                other = chooser.choice((x, y, term, term+y, z3.IntVal(3)))
                term = chooser.choice((term*other, term*other % 7, z3.If(y < 2, term*other, term-other), term*other/2))
            claim = chooser.choice((term % 7 != 3, term % 5 < 4, term*0 == 0, term % 7 < 7))
            facts = 0 <= x, x < 5, 0 <= y, y < 5, z3.Not(claim)
            with patch.object(contracts, "FACTORS", 2):
                products = contracts.Products(z3)
                hidden = products.hide(*facts)
                self.assertEqual(contracts.Products(z3).hide(*hidden), hidden)  # Nothing large is left.
            named += bool(products.names)
            solver = z3.Solver()
            solver.set(rlimit=100_000)
            solver.add(*hidden)
            answer = solver.check()
            fails = [pair for pair in inputs if z3.is_true(z3.simplify(z3.substitute(
                z3.Not(claim), (x, z3.IntVal(pair[0])), (y, z3.IntVal(pair[1])))))]
            if answer == z3.unsat:
                self.assertFalse(fails, claim)
                proved += bool(products.names)
            elif answer == z3.sat:
                model = solver.model()
                pair = tuple(model.eval(n, model_completion=True).as_long() for n in (x, y))
                self.assertEqual(products.confirm(model, facts), pair in fails, claim)
                open_ += pair not in fails
        self.assertTrue(named > 50 and open_ and proved, (named, open_, proved))
        # An index of all() means nothing outside it.
        i = z3.Int("i")
        inside = z3.ForAll(i, z3.Implies(0 < i, i*x*x*x*x*x*x*x*x*x*x > y))
        products = contracts.Products(z3)
        products.hide(inside)
        self.assertFalse(any(i in z3.z3util.get_vars(part) for part, _ in products.names))

    def test_division_guards_and_large_products_keep_their_full_operands(self):
        for ops in (replay_terms, z3):
            x, high = ops.Int("x"), ops.Int("high")
            word = x+256*high
            result = ops.If(word<256, word, word/256) % 256
            condition = ops.And(result==x, word%256==x)
            parts = [(x, 8), (high, 24)]
            simple = machine_words.simplify(ops, condition, parts)
            if ops is z3:
                check = z3.Solver()
                check.add(x>=0, x<256, high>=0, high<1<<24, simple!=condition)
                self.assertEqual(check.check(), z3.unsat)
            else:
                for upper in (0, 1, 255, 256, (1<<24)-1):
                    self.assertEqual(linked_integer.value(simple, {"x": 9, "high": upper}), upper == 0)
            term = (x*high)*(x*high) % (1<<16)
            with patch.object(machine_words, "MAX_NODES", 1):
                self.assertTrue(term.eq(machine_words.simplify(ops, term, parts)))

    def test_products_use_both_halves_and_define_only_carry_and_overflow(self):
        # mov rax,rdi; mul/imul sil, si, esi or rsi. Check the full
        # registers afterwards, including all untouched upper bits.
        for bits, prefix in ((8,"40 f6"), (16,"66 f7"), (32,"f7"), (64,"48 f7")):
            modulus = 1 << bits
            half = modulus//2
            def decode(n):
                return n-modulus if signed and n>=half else n

            top = (1<<64)-1
            prior = 0x89abcdef12345678
            numbers = (0, 1, 2, half-1, half, half+1, modulus-1)
            for signed, a, b in product((False,True), numbers, numbers):
                raw = top-(modulus-1)+a
                code = bytes.fromhex("48 89 f8 "+prefix+(" ee" if signed else " e6"))
                exact = decode(a)*decode(b)
                carry = not -half<=exact<half if signed else exact>=modulus
                low = exact%modulus
                high = (exact//modulus)%modulus
                if bits==8:
                    low, high = raw-(raw%65536)+exact%65536, prior
                if bits==16:
                    low += raw-(raw%65536)
                    high += prior-(prior%65536)
                for ops in replay_terms, z3:
                    probe = wasm.Concrete((64,64,64), 64, ())
                    probe.ops = ops
                    probe.raw = tuple(map(ops.IntVal, (raw,b,prior)))
                    cpu = x86_proof.Machine(probe,code)
                    cpu.step()
                    cpu.step()
                    self.assertEqual(cpu.pos,len(code))
                    self.assertEqual(ops.simplify(cpu.get(0,64)).as_long(), low)
                    self.assertEqual(ops.simplify(cpu.get(2,64)).as_long(), high)
                    self.assertTrue(ops.is_true(ops.simplify(cpu.carry==carry)))
                    self.assertTrue(ops.is_true(ops.simplify(cpu.overflow==carry)))
                    self.assertIsNone(cpu.sign)
                    self.assertIsNone(cpu.zero)

    def test_product_sources_can_alias_the_accumulator_and_the_high_register(self):
        for code, result in (
                ("f6 e4", 0xfe*0x81),              # mul ah
                ("f6 ec", (-2 * -127)%65536),      # imul ah
                ("48 f7 e0", 0x81fe**2),           # mul rax
                ("48 f7 e2 48 89 d0", 0x81fd)):   # mul rdx; mov rax,rdx
            probe = wasm.Concrete((64,64,64), 64, (0x81fe,0,(1<<64)-1))
            x86_proof.Machine(probe,bytes.fromhex("48 89 f8 "+code+" c3")).verify()
            self.assertEqual(int(probe.answer),result)
        for op, flag in product(("e7","ef"), ("94","98")):
            probe = wasm.Concrete((32,), 32, (2,))
            code = bytes.fromhex(f"89 f8 f7 {op} 0f {flag} c0 c3")
            with self.assertRaisesRegex(verified.Failure, "undefined flags"):
                x86_proof.Machine(probe,code).verify()

    def test_immediate_byte_writes_preserve_the_rest_of_the_register(self):
        word = 0x9876543210abcdef
        for code, wanted in (("b0 12", word-0xef+0x12), ("b4 33", word-0xcd00+0x3300),
                             ("66 b0 12", word-0xef+0x12), ("48 b0 12", word-0xef+0x12)):
            proof = wasm.Concrete((64,), 64, (word,))
            x86_proof.Machine(proof, bytes.fromhex("48 89 f8 "+code+" c3")).verify()
            self.assertEqual(int(proof.answer), wanted)
        for body in ("b0 01 c3", "40 b4 00 c3", "b0"):
            with self.assertRaises(verified.Failure):
                x86_proof.Machine(wasm.Concrete((), 32, ()), bytes.fromhex(body)).verify()

    def test_width_test_uses_only_the_word_produced_by_or(self):
        for ops in (z3, replay_terms):
            x, y = ops.Int("x"), ops.Int("y")
            word = x86_proof.logical(ops, "or", x, y, 4)
            prior = word, x, y
            for n in (0, 1, 2, 3, 4, 5, 7, 8, 13, 14, 15):
                limit = ops.IntVal(n)
                for a, b in ((word, limit), (limit, word), (word % 4, limit), (limit, word % 4)):
                    test = machine_words.unsigned_less(ops, a, b, prior)
                    if ops is z3:
                        solver = z3.Solver()
                        solver.add(0 <= x, x < 16, 0 <= y, y < 16, test != (a < b))
                        self.assertEqual(solver.check(), z3.unsat)
                    else:
                        for i, j in product(range(4, 9), repeat=2):
                            env = {"x": i, "y": j}
                            expected = linked_integer.value(a, env) < linked_integer.value(b, env)
                            self.assertEqual(linked_integer.value(test, env), expected)

    def test_shifted_or_retest_observes_overwrites_and_operand_width(self):
        # mov rax,rdi; or rax,rsi; shr rax,16. Replace or narrow the
        # shifted word before test. A stale zero flag would be unsound.
        for a, b in ((0, 0), (1, 65535), (65536, 0), (3, 1 << 63)):
            shifted = (a|b) >> 16
            for body, zero in (("48 85 c0", shifted == 0), ("85 c0", shifted % 2**32 == 0),
                               ("b0 01 48 85 c0", False), ("31 c0 48 85 c0", True),
                               ("48 85 f8", shifted & a == 0)):
                probe = wasm.Concrete((64, 64), 32, (a, b))
                data = bytes.fromhex("48 89 f8 48 09 f0 48 c1 e8 10 "+body+" 0f 94 c0 0f b6 c0 c3")
                x86_proof.Machine(probe, data).verify()
                self.assertEqual(int(probe.answer), int(zero))

    def test_shifting_every_bit_but_the_sign_keeps_the_architectural_flags(self):
        for bits, prefix in ((8,"c0"), (16,"66 c1"), (32,"c1"), (64,"48 c1")):
            mask = (1 << bits)-1
            args = (0, 1, mask//4, mask//2, mask//2+1, mask-1, mask)
            for ops, action, n in product((replay_terms,z3), ("e8","f8"), args):
                high = 0x76129381aceb1234 & ~mask
                raw = high+n
                code = bytes.fromhex(f"48 89 f8 {prefix} {action} {bits-1:02x}")
                proof = wasm.Concrete((64,), 64, ())
                proof.raw, proof.ops = (ops.IntVal(raw),), ops
                cpu = x86_proof.Machine(proof,code)
                cpu.step()
                cpu.step()
                sign = n > mask//2
                expected = (1 if action=="e8" else mask) if sign else 0
                self.assertEqual(ops.simplify(cpu.get(0,64)).as_long(),
                                 expected + (high if bits<32 else 0))
                self.assertTrue(ops.is_true(ops.simplify(cpu.zero==(not sign))))
                self.assertTrue(ops.is_true(ops.simplify(cpu.sign==(expected==mask))))
                self.assertTrue(ops.is_true(ops.simplify(cpu.carry==bool(n & (1 << (bits-2))))))
                self.assertIsNone(cpu.overflow)

    def test_register_bit_operations_without_a_solver(self):
        x, y = map(replay_terms.Int, ("x","y"))
        for width in (8,16,32,64):
            top = (1<<width)-1
            nums = (0,1,42,top//3,top//2,top-1,top)
            expr = [x86_proof.logical(replay_terms, op, x, y, width) for op in ("and","or","xor")]
            for a,b in product(nums,repeat=2):
                env = {"x":a,"y":b}
                self.assertEqual([linked_integer.value(v,env) for v in expr], [a&b,a|b,a^b])

    def test_bit_operations_on_two_stored_comparisons(self):
        # A true comparison is stored as one and a false one as zero. Any
        # other pair of numbers needs the full operation.
        pairs = ((1, 0), (0, 1), (1, 1), (2, 0))
        for ops in (replay_terms, z3):
            x, y = ops.Int("x"), ops.Int("y")
            for (a, b), (c, d), modulus in product(pairs, pairs, (1, 2, 4)):
                left, right = ops.If(x < 5, a, b) % modulus, ops.If(y < 5, c, d)
                for name, op in (("and", operator.and_), ("or", operator.or_), ("xor", operator.xor)):
                    term = x86_proof.logical(ops, name, left, right, 32)
                    for i, j in product((4, 5), repeat=2):
                        value = (linked_integer.value(term, {"x": i, "y": j}) if ops is replay_terms else ops.simplify(
                            ops.substitute(term, (x, ops.IntVal(i)), (y, ops.IntVal(j)))).as_long())
                        expected = op((a, b)[i-4] % modulus, (c, d)[j-4])
                        self.assertEqual(value, expected, (name, left, right, i, j))

    def test_constants_on_either_side_of_an_instruction(self):
        """Compare each integer instruction to ordinary arithmetic, for every place a constant can be."""
        def expected(op, bits, a, b):
            half, count = 1 << (bits-1), b % bits
            s, t = (n-2*half if n >= half else n for n in (a, b))
            q = 0 if t == 0 else abs(s)//abs(t)*(1 if (s < 0) == (t < 0) else -1)
            return (a+b, a-b, a*b, q, a//(b or 1), s-t*q, a % (b or 1), a & b, a | b, a ^ b, a << count, s >> count,
                    a >> count, a << count | a >> (bits-count), a >> count | a << (bits-count))[op] % (1 << bits)

        for ops in (replay_terms, z3):
            x, y = ops.Int("x"), ops.Int("y")
            proof = SimpleNamespace(ops=ops, require=lambda *args: None, operand=lambda term, **options: term,
                                    amount=lambda word, bits, live: word % bits, flags=lambda *args: None)
            for bits, op in product((32, 64), range(15)):
                top = (1 << bits)-1
                constants = (0, 1, 5, 6, 7, 0xff00, top//2, top//2+1, top-5, top-1, top)
                words = [(ops.IntVal(n), lambda a, b, n=n: n) for n in constants]
                left, right = (x, lambda a, b: a), (y, lambda a, b: b)
                sides = [(left, right), (right, left), (left, left)]
                sides += [pair for word in words for pair in ((left, word), (word, left), (word, words[2]))]
                for (first, one), (second, two) in sides:
                    term = wasm_proof.binary(proof, op, bits, first, second, ops.BoolVal(True))
                    for a, b in ((0, 9), (1, 0), (5, 3), (6, top), (255, 5), (top//2, 32), (top//2+1, top), (top, 1)):
                        n, m = one(a, b), two(a, b)
                        if 3 <= op <= 6 and m == 0 or op == 3 and (n, m) == (top//2+1, top):
                            continue  # The instruction traps here. The checker asks for a proof that it cannot.
                        value = (linked_integer.value(term, {"x": a, "y": b}) if ops is replay_terms else ops.simplify(
                            ops.substitute(term, (x, ops.IntVal(a)), (y, ops.IntVal(b)))).as_long())
                        self.assertEqual(value % (1 << bits), expected(op, bits, n, m), (op, bits, first, second, a, b))

    def test_masks_and_complements_at_both_widths(self):
        class Proof:
            ops = replay_terms

        for bits in (32, 64):
            top = (1<<bits)-1
            vals = (0, 1, (top+1)//2, top-1, top, 0x917c)
            for x, mask in product(vals, (0, 1, 6, 254, 65534, 0xff00, top-1, top)):
                a, b = map(Proof.ops.IntVal, (x, mask))
                actual = wasm_proof.binary(Proof, 7, bits, a, b, None)
                self.assertEqual(linked_integer.value(actual, {}) & top, x & mask)
            for x in vals:
                a, b = map(Proof.ops.IntVal, (x, top))
                for first, second in ((a, b), (b, a)):
                    actual = wasm_proof.binary(Proof, 9, bits, first, second, None)
                    self.assertEqual(linked_integer.value(actual, {}) & top, top ^ x)


class MachineTests(unittest.TestCase):
    def setUp(self):
        builds.VerifiedBuild.setUp(self)
        self.source.write_text(IDENTITY)
        compiler = builds.COMPILER
        certify.certify(self.source, compiler=compiler, output=self.output)
        args = verified.command_for(compiler, builds.ROOT, self.source)
        programs = [verified.prove_unit(args)[2], verified.replay_unit(args, self.output)[2]]
        self.specs = [codeproof.profile(p, ("same_word", "low_byte")) for p in programs]

    def test_shared_return_in_either_direction(self):
        # An earlier ret is a valid destination. The jump reaches it
        # with the register state from this branch, including the change.
        for spec, back in product(self.specs, ("eb fb", "e9 f8 ff ff ff")):
            prefix = "89 f8 85 ff 74 01 c3 "
            for edit in ("31 c0 ", "ff c0 "):
                data = bytes.fromhex(prefix+edit+back)
                machine = x86_proof.Machine(codeproof.Obligation(spec, "same_word"), data)
                if edit.startswith("31"):
                    machine.verify()
                else:
                    with self.assertRaises(verified.Failure) as error:
                        machine.verify()
                    self.assertEqual(error.exception.fields["inputs"], {"x": 0})
                    self.assertEqual(error.exception.fields["outcome"], {"out": 1})

    def test_reject_cycles_even_if_the_branch_cannot_be_taken(self):
        for code in ("89 f8 eb fe c3", "89 f8 39 ff 75 fc c3",
                     "89 f8 85 ff 74 01 c3 31 c0 eb f9", "89 f8 85 ff 74 01 c3 e9 f8 ff ff ff"):
            with self.subTest(code=code), self.assertRaisesRegex(verified.Failure, "cycle"):
                x86_proof.Machine(codeproof.Obligation(self.specs[0], "same_word"), bytes.fromhex(code)).verify()

    def test_only_disjoint_trap_bytes_outside_the_symbol_are_allowed(self):
        for spec in self.specs:
            for jump, target, gaps, error in (
                    ("75 f8", "0f 0b", ((0,2),), None),  # jne after cmp x,x
                    ("74 f8", "0f 0b", ((0,2),), "code_mismatch"),
                    ("75 f8", "90 c3", ((0,2),), "code_format"),
                    ("75 f7", "0f 0b", ((0,2),), "code_format"),
                    ("75 f8", "0f 0b", ((0,1),), "code_format"),
                    ("75 f8", "0f 0b", ((1,2),), "code_format"),
                    ("75 f8", "0f 0b", (), "code_format")):
                raw = bytes.fromhex(target+" 89 f8 39 ff "+jump+" c3")
                image = elf_library.Function(raw, 2, len(raw), gaps)
                machine = x86_proof.Machine(codeproof.Obligation(spec, "same_word"), image.code,
                                            external_trap=image.external_trap)
                if error:
                    with self.assertRaises(verified.Failure) as issue:
                        machine.verify()
                    self.assertEqual(issue.exception.fields["code"], error)
                else:
                    self.assertEqual(machine.verify()["instructions"], 5)

    def test_upper_input_bits_cannot_be_assumed_zero(self):
        # Return the low byte of x+(x>>8). This agrees with the specification for
        # every value in 0..255, yet fails for a wider ABI input.
        x86 = bytes.fromhex("89 f8 c1 e8 08 01 f8 0f b6 c0 c3")
        module = bytes.fromhex("00 20 00 20 00 41 08 76 6a 41 ff 01 71 0b")
        for spec, target in product(self.specs, ("native", "wasm")):
            proof = codeproof.Obligation(spec, "low_byte")
            with self.assertRaises(verified.Failure) as issue:
                if target == "native":
                    x86_proof.Machine(proof, x86).verify()
                else:
                    wasm_proof.body(proof, module, False)
            info = issue.exception.fields
            self.assertEqual(info["code"], "code_mismatch", (target, spec.program.replaying, info))
            word, = info["abi_inputs"]
            self.assertGreater(word, 255)
            self.assertLess(word, 1<<32)
            self.assertEqual(info["inputs"], {"x": word % 256})
            self.assertEqual(info["outcome"], {"out": (word+(word>>8))%256})
            self.assertNotEqual(info["inputs"]["x"], info["outcome"]["out"])


class MidpointBuilds(unittest.TestCase):
    setUp = linked.LinkedEvidence.setUp
    script = builds.VerifiedBuild.script
    call = policy.ProofPolicy.call
    check = linked.LinkedEvidence.check

    def exercise(self, mode, bits, *, target_bits=64):
        native = mode == "lib"
        name = "midpoint-native.proof" if native else "midpoint-wasm.proof"
        source, proof = SOURCE, SOURCE.with_name(name)
        if bits != 32:
            source, proof = self.source, self.proof
            helpers = SOURCE.read_text().split("fn main(")[0]
            source.write_text(helpers.replace("u32", "u"+str(bits)) + wasm.STATUS)
            opts = {"library": "average"} if native else {"target": "wasm32-wasi"}
            certify.certify(source, compiler=builds.COMPILER, output=proof, **opts)
        # Use only the standard library at link time. Recheck the same
        # binary with Z3, reconstructing the source obligations afresh.
        args = (mode, source, "--export", "average")
        saved = (*args, "--proof", proof)
        if native and target_bits == 32:
            # The shipped proof targets 64-bit Linux. A fresh 32-bit
            # proof can validate the source but cannot authorize an ELF64 library.
            failure = self.call(*saved, "-o", self.output, "--json", status=1)
            code = "certificate_context" if bits == 32 else "code_profile"
            self.assertEqual(json.loads(failure.stderr)["code"], code)
            self.assertFalse(self.output.exists())
            return
        checked = self.check(*saved, "-o", self.output)
        self.assertEqual(self.check(*saved, "--recheck", self.output), checked)
        row = checked["functions"][-1]
        self.assertEqual((row["name"], row["parameters"]), ("average", [max(32, bits)]*2))
        with patch.dict(self.env, PYTHON=sys.executable):
            fresh = self.call(*args, "--recheck", self.output, "--json")
            result = json.loads(fresh.stdout)["executable_proof"]
            self.assertEqual(result["functions"], checked["functions"])
            self.assertIn("solver", result)

    @unittest.skipUnless(native_proof.supported(64), "native code proof required")
    def test_link_and_recheck_midpoint_across_register_widths(self):
        target = json.loads(self.call("check", SOURCE, "--no-z3", "--json").stdout)["usize_bits"]
        for cc in ("cc", "clang"):
            if shutil.which(cc):
                for bits in (8, 16, 32, 64):
                    with self.subTest(cc=cc, bits=bits):
                        self.env["CC"] = cc
                        self.exercise("lib", bits, target_bits=target)

    @unittest.skipUnless(binary.ZIG, "Zig required for WebAssembly")
    def test_wasm_shift_mask_and_complement(self):
        for bits in (8, 16, 32, 64):
            with self.subTest(bits=bits):
                self.exercise("wasm", bits)
