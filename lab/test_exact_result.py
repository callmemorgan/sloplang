"""A contract can admit many outputs. A rechecked export must match the source."""

from itertools import product
import json
import shutil
import sys
import unittest
from unittest.mock import patch

import z3

from lab import (codeproof, exact_result, integer_kernel, integer_search,
                 linked_integer, machine_words, replay_terms as rt, test_byte_contracts as binary,
                 test_linked_proof as linked, test_verified as builds,
                 test_wasm_proof as wasm, verified, wasm_proof, x86_proof)
from tools import certify


RETRIES = builds.EXAMPLES/"retries.slop"
WEAK = "pub fn pick(x:u8)->u8 !{} ensures out<=1 = 0\n"
SWAP = """fn first(x y:u8)->u8 !{} ensures out<=1 = if x<y then 1 else 0
pub fn pick(x y:u8)->u8 !{} ensures out<=2 = first(x,y)+first(y,x)
"""
STATE = """fn next(mut x:u8)->u8 !{state} ensures x<=1 ensures out<=1 = {
  let y=if x==9 then u8(1) else u8(0)
  x=if x==1 then 1 else 0
  y
}
pub fn pick(x:u8)->u8 !{state} ensures out<=2 = {
  let mut a=x
  let b=next(mut a)
  a+b
}
"""


class ExportFixture:
    setUp = builds.VerifiedBuild.setUp

    def specs(self, source):
        self.source.write_text(source+wasm.STATUS)
        cmd = verified.command_for(builds.COMPILER, builds.ROOT, self.source, target="wasm32-wasi")
        for local in (True, False):
            program = verified.build_unit(cmd, no_z3=local)[2]
            yield codeproof.profile(program, ["pick"])


class ExactResults(ExportFixture, unittest.TestCase):
    def test_exact_equality_in_either_order_and_an_interval(self):
        for clause, how in (("out==x", "definition"), ("x==out", "definition"),
                            ("out<=x ensures x<=out", "unique_contract")):
            source = f"pub fn pick(x:u32)->u32 ensures {clause} = x\n"
            for spec in self.specs(source):
                raw = wasm.module(bytes.fromhex("20 00"), name="pick")
                row = wasm_proof.validate(raw, spec)["functions"][-1]
                self.assertEqual(row["result_check"], how)

    def test_a_conditional_or_self_reference_cannot_stand_in_for_a_definition(self):
        for clause in ("out<=1", "out==0 || out==1", "out==(if out<=1 then out else 0) ensures out<=1",
                       "out==(if x==9 then out else 0)", "x==9 || out==0"):
            for spec in self.specs(WEAK.replace("out<=1", clause)):
                right = wasm.module(b"\x41\x00", name="pick")
                row = wasm_proof.validate(right, spec)["functions"][-1]
                self.assertEqual(row["result_check"], "body")
                # Return 1 only on x=9. Both 0 and 1 meet the contract here.
                raw = wasm.module(bytes.fromhex("20 00 41 09 46"), name="pick")
                with self.assertRaises(verified.Failure) as error:
                    wasm_proof.validate(raw, spec)
                issue = error.exception.fields
                self.assertEqual(issue["code"], "code_mismatch", issue)
                self.assertEqual(issue["inputs"], {"x": 9})
                self.assertEqual(issue["outcome"], {"source": 0, "out": 1})

    def test_a_range_that_allows_several_values_cannot_settle_the_result(self):
        # The text claim holds at every index. Both 3 and 5 meet the bound.
        for claim in ("contains(byte(i),i)", 'starts_with(concat("a",byte(i)),1,byte(i))', "i>0 || contains(decimal(i),48)"):
            for spec in self.specs(f"pub fn pick()->u8 !{{}} ensures out<10 && all(0,10,|i| out<=i+5 && ({claim})) = 5\n"):
                with self.subTest(claim=claim):
                    right, wrong = (wasm.module(bytes((0x41, n)), name="pick", inputs=b"") for n in (5, 3))
                    row = wasm_proof.validate(right, spec)["functions"][-1]
                    self.assertEqual(row["result_check"], "body")
                    with self.assertRaises(verified.Failure) as error:
                        wasm_proof.validate(wrong, spec)
                    issue = error.exception.fields
                    self.assertEqual((issue["code"], issue["outcome"]), ("code_mismatch", {"source": 5, "out": 3}))

    def test_raw_high_argument_bits_do_not_change_the_source_result(self):
        source = WEAK.replace(" = 0", " = if x==0 then 0 else 1")
        # A test of the full ABI word differs from the low byte for 256.
        wrong = wasm.module(bytes.fromhex("20 00 41 00 47"), name="pick")
        right = wasm.module(bytes.fromhex("20 00 41 ff 01 71 41 00 47"), name="pick")
        for spec in self.specs(source):
            wasm_proof.validate(right, spec)
            with self.assertRaises(verified.Failure) as error:
                wasm_proof.validate(wrong, spec)
            issue = error.exception.fields
            self.assertEqual(issue["code"], "code_mismatch", issue)
            self.assertEqual(issue["inputs"], {"x": 0})
            self.assertNotEqual(issue["abi_inputs"], [0])
            self.assertEqual(issue["outcome"], {"source": 0, "out": 1})

    def test_different_implementations_of_the_same_result_still_pass(self):
        for spec in self.specs(WEAK):
            first = wasm.module(b"\x41\x00", name="pick")
            second = wasm.module(bytes.fromhex("20 00 20 00 6b"), name="pick")
            self.assertNotEqual(first, second)
            for data in (first, second):
                row = wasm_proof.validate(data, spec)["functions"][-1]
                self.assertEqual(row["result_check"], "body")

    def test_missing_equations_and_invented_refutations_fail_closed(self):
        raw = wasm.module(b"\x41\x01", name="pick")
        for spec in self.specs(WEAK):
            fn = spec.exports["pick"]
            proof = codeproof.Obligation(spec, "pick")
            with patch.object(integer_search, "refutation", return_value=[]):
                self.assertFalse(exact_result.unique(proof, fn))
            with patch.object(integer_kernel, "MAX_NODES", 0):
                self.assertIsNone(exact_result.direct(proof, fn))
            spec.program.bodies.clear()
            with self.assertRaises(verified.Failure) as error:
                wasm_proof.validate(raw, spec)
            self.assertEqual(error.exception.fields["code"], "code_result")

    def test_check_each_native_return_including_a_late_mismatch(self):
        # The first return is correct. On the other path a second ret
        # returns 1 instead of 0. The bound out<=1 holds on both paths.
        for spec in self.specs(WEAK):
            code = bytes.fromhex("31 c0 40 84 ff 74 01 c3 b8 01 00 00 00 c3")
            with self.assertRaises(verified.Failure) as error:
                x86_proof.Machine(codeproof.Obligation(spec, "pick"), code).verify()
            issue = error.exception.fields
            self.assertEqual(issue["code"], "code_mismatch", issue)
            self.assertEqual(issue["inputs"], {"x": 0})
            self.assertEqual(issue["outcome"], {"source": 0, "out": 1})


class ExactBuilds(unittest.TestCase):
    setUp = linked.LinkedEvidence.setUp
    call = linked.LinkedEvidence.call
    script = linked.LinkedEvidence.script
    check = linked.LinkedEvidence.check
    error = linked.LinkedEvidence.error

    def exercise(self, command):
        native = command == "lib"
        saved = RETRIES.with_name("retries-native.proof" if native else "retries-wasm.proof")
        args = ("--export", "retries")
        proof = self.check(command, RETRIES, *args, "--proof", saved, "-o", self.output)
        self.assertEqual(proof["functions"][-1]["result_check"], "body")
        binary_before = self.output.read_bytes()
        self.source.write_text(RETRIES.read_text().replace(">=500", ">=501"))
        opts = {"library": "retries"} if native else {"target": "wasm32-wasi"}
        certify.certify(self.source, compiler=builds.COMPILER, output=self.proof, no_z3=True, **opts)
        for mode in (("--proof", self.proof), ("--no-z3",), ()):
            env = self.env if mode else dict(self.env, PYTHON=sys.executable)
            with patch.object(self, "env", env):
                issue = self.error(command, self.source, *args, *mode, "--recheck", self.output,
                                   expected="code_mismatch")
            self.assertEqual(issue["inputs"], {"code": 500})
            self.assertEqual(issue["outcome"], {"out": 2, "source": 0})
        human = self.call(command, self.source, *args, "--no-z3", "--recheck", self.output, status=1)
        self.assertIn(b"retries returns a different value", human.stderr)
        self.assertNotIn("retries — retries".encode(), human.stderr)
        self.assertIn(b"out=2, source=0", human.stderr)
        self.assertEqual(self.output.read_bytes(), binary_before)

    def helpers(self, command):
        for source, old, changed in ((SWAP, "first(y,x)", "first(x,y)"), (STATE, "x==9", "x==10")):
            args = (command, self.source, "--export", "pick", "--no-z3")
            self.source.write_text(source+wasm.STATUS)
            row = self.check(*args, "-o", self.output)["functions"][-1]
            self.assertEqual(row["result_check"], "body")
            self.source.write_text(source.replace(old, changed)+wasm.STATUS)
            issue = self.error(*args, "--recheck", self.output, expected="code_mismatch")
            x = issue["inputs"]["x"]
            if source == SWAP:
                y = issue["inputs"]["y"]
                self.assertNotEqual(x, y)
                self.assertEqual(issue["outcome"], {"out": 1, "source": 2*int(x<y)})
            else:
                self.assertIn(x, (9, 10))
                self.assertEqual(issue["outcome"], {"out": int(x==9), "source": int(x==10)})

    @unittest.skipUnless(linked.NATIVE, "native code proof required")
    def test_linux_library_rechecks_with_changed_source_and_fresh_proof(self):
        if json.loads(self.call("check", RETRIES, "--no-z3", "--json").stdout)["usize_bits"] == 32:
            self.skipTest("64-bit library required")
        self.exercise("lib")
        for cc in ("cc", "clang"):
            if shutil.which(cc):
                with self.subTest(cc=cc):
                    self.env["CC"] = cc
                    self.helpers("lib")

    @unittest.skipUnless(binary.ZIG, "Zig required")
    def test_wasm_rechecks_with_changed_source_and_fresh_proof(self):
        self.env["ZIG"] = binary.ZIG
        self.exercise("wasm")
        self.helpers("wasm")


class InstructionTests(ExportFixture, unittest.TestCase):
    def test_add_carry_preserves_the_incoming_bit_and_sets_all_four_flags(self):
        for bits, opcode in ((8, "40 10 f0"), (16, "66 11 f0"), (32, "11 f0"), (64, "48 11 f0")):
            limit = 1 << bits
            half = limit//2
            edges = (0, 1, half-1, half, half+1, limit-1)
            for a, b, carry in product(edges, edges, (0,1)):
                proof = wasm.Concrete((64,64), 64, (a,b))
                machine = x86_proof.Machine(proof, bytes.fromhex("48 89 f8 "+opcode))
                machine.step()
                machine.carry = z3.BoolVal(bool(carry))
                machine.step()
                total = a+b+carry
                exact = total - (int(a>=half)+int(b>=half))*limit
                self.assertEqual(z3.simplify(machine.get(0, bits)).as_long(), total%limit)
                for flag, expected in ((machine.carry, total>=limit), (machine.zero, total%limit==0),
                                       (machine.sign, total%limit>=half),
                                       (machine.overflow, not -half<=exact<half)):
                    self.assertEqual(z3.is_true(z3.simplify(flag)), expected)
        with self.assertRaisesRegex(verified.Failure, "undefined flags"):
            x86_proof.Machine(wasm.Concrete((32,), 32, (0,)), bytes.fromhex("89 f8 83 d0 00 c3")).verify()

    def test_a_constant_can_come_before_the_argument(self):
        # Clang loads some constants first and then combines the argument with them.
        half = 1 << 63
        flip = f"pub fn pick(x:u64)->u64 !{{}} ensures out==(if x<{half} then x+{half} else x-{half}) = x +% {half}\n"
        low = "pub fn pick(x:u64)->u64 !{} ensures out==x%256 = x%256\n"
        for source, load, right, wrong in (
                (flip, "48 b8 00 00 00 00 00 00 00 80", "48 31 f8", "48 09 f8"),  # xor rax,rdi or a wrong or
                (low, "b8 ff 00 00 00", "48 21 f8", "48 31 f8")):                 # and rax,rdi or a wrong xor
            for spec in self.specs(source):
                x86_proof.Machine(codeproof.Obligation(spec, "pick"), bytes.fromhex(f"{load} {right} c3")).verify()
                with self.assertRaises(verified.Failure) as error:
                    x86_proof.Machine(codeproof.Obligation(spec, "pick"), bytes.fromhex(f"{load} {wrong} c3")).verify()
                self.assertEqual(error.exception.fields["code"], "code_mismatch", error.exception.fields)

    def test_accumulator_masks_only_inspect_selected_bits(self):
        for bits, code in ((8, "a8 fc"), (16, "66 a9 fc ff"), (32, "a9 fc ff ff ff"),
                           (64, "48 a9 fc ff ff ff")):
            for a, b in product((0, 3, 4, 256, 2**31, 2**63), repeat=2):
                # Set AL from the zero flag, then extract it.
                body = bytes.fromhex("48 89 f8 48 09 f0 "+code+" 0f 94 c0 0f b6 c0 c3")
                probe = wasm.Concrete((64,64), 32, (a,b))
                x86_proof.Machine(probe, body).verify()
                self.assertEqual(int(probe.answer), int((a|b) % (1<<bits) < 4))
        for ops in (rt, z3):
            a, b = ops.Int("a"), ops.Int("b")
            word = x86_proof.logical(ops, "or", a, b, 8)
            origin = word, a, b
            for mask in (0, 1, 3, 5, 8, 14, 128, 252, 255):
                empty = machine_words.masked_or_zero(ops, word, ops.IntVal(mask), origin, 8)
                if mask in (0, 5):
                    self.assertIsNone(empty)
                    continue
                if ops is z3:
                    check = z3.Solver()
                    expected = z3.Int2BV(word, 8) & mask == 0
                    check.add(0 <= a, a < 256, 0 <= b, b < 256, empty != expected)
                    self.assertEqual(check.check(), z3.unsat)
                else:
                    for x, y in product((0, 3, 4, 7, 128, 255), repeat=2):
                        value = linked_integer.value(empty, {"a": x, "b": y})
                        self.assertEqual(value, ((x | y) & mask) == 0)

    def test_a_masked_or_guard_compares_the_right_source_product(self):
        source = """pub fn pick(x y:u8)->u8 !{} ensures out<=10
= if x<=3 && y<=3 then x*y else 0
"""
        # Return the product only if both low bytes fit two bits.
        body = bytes.fromhex("41 00 20 00 20 01 6c 41 ff 01 71 20 00 20 01 72 41 fc 01 71 1b")
        for spec in self.specs(source):
            for mask in (252, 254):
                code = body.replace(b"\xfc", bytes([mask]))
                raw = wasm.module(code, name="pick", inputs=(32,32))
                if mask == 252:
                    wasm_proof.validate(raw, spec)
                else:
                    with self.assertRaises(verified.Failure) as error:
                        wasm_proof.validate(raw, spec)
                    issue = error.exception.fields
                    self.assertEqual(issue["code"], "code_mismatch", issue)
                    x, y = issue["inputs"]["x"], issue["inputs"]["y"]
                    self.assertEqual(issue["outcome"], {"out": 0, "source": x*y})
                    self.assertTrue(1 <= min(x, y) and 2 <= max(x, y) <= 3)
