"""Signed product checks for optimized native and WebAssembly instructions."""

from itertools import product
import json
import shutil
import sys
import unittest
from unittest.mock import patch

import z3

from lab import (codeproof, division_kernel, integer_kernel, integer_search,
                 linked_integer, machine_words, replay_terms as rt,
                 test_byte_contracts as binary, test_linked_proof as linked,
                 test_verified as builds, test_wasm_proof as fixtures,
                 verified, wasm_proof, x86_proof)


class ProductPaths(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp

    def specs(self, body):
        self.source.write_text(body+fixtures.STATUS)
        cmd = verified.command_for(builds.COMPILER, builds.ROOT, self.source, target="wasm32-wasi")
        for local in (True, False):
            program = verified.build_unit(cmd, no_z3=local)[2]
            yield codeproof.profile(program, ["f"])

    @staticmethod
    def branched(wrong, count):
        # One shared return. Each incoming edge remembers its own local.
        code = bytearray.fromhex("02 40")
        for i in range(count):
            code.extend((0x41, int(i == wrong), 0x21, 2))
            code.extend((0x20, 0, 0x41, i, 0x46, 0x0d, 0))
        code.extend((0x41, int(wrong == count), 0x21, 2, 0x0b, 0x20, 2))
        return fixtures.module(bytes(code), name="f", inputs=(32, 32), locals_=b"\x01\x01\x7f")

    def test_saturating_product_with_separate_sign_paths(self):
        # Clang 18 uses four guarded divisions for signed saturation.
        # Exercise the same code even when the local compiler emits a
        # single multiply and a conditional move.
        source = """pub fn sat(x y:i32)->i32 !{}
  ensures out==(if x*y<i32.min then i32.min else if x*y>i32.max then i32.max else x*y)
= x *| y
"""
        self.source.write_text(source)
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source, subject="sat")
        _, _, program = verified.build_unit(command, library=True, no_z3=True)
        spec = codeproof.library_profile(program, ["sat"])
        code = bytes.fromhex("""
            4c 63 c6 85 ff 7e 18 85 f6 7e 1d b9 ff ff ff 7f
            b8 ff ff ff 7f 31 d2 f7 f6 39 f8 72 08 eb 5c 31
            c9 85 ff 78 22 89 c8 c3 b8 00 00 00 80 31 d2 f7
            f7 48 f7 d8 4c 39 c0 7e 42 31 fe c1 ee 1f 81 c6
            ff ff ff 7f 89 f0 c3 85 f6 7e 1b 4c 63 c7 b9 00
            00 00 80 b8 00 00 00 80 31 d2 f7 f6 48 f7 d8 4c
            39 c0 77 c1 eb 15 89 f9 f7 d9 b8 ff ff ff 7f 31
            d2 f7 f1 48 f7 d8 4c 39 c0 7f be 0f af f7 89 f0
            c3
        """)
        result = x86_proof.Machine(codeproof.Obligation(spec, "sat"), code).verify()
        self.assertEqual(result["result_check"], "definition")
        # Change only the value returned on positive overflow.
        self.assertEqual(code[12], 255)
        with self.assertRaises(verified.Failure) as failed:
            x86_proof.Machine(codeproof.Obligation(spec, "sat"), code[:12]+b"\xfe"+code[13:]).verify()
        issue = failed.exception.fields
        self.assertEqual(issue["code"], "code_mismatch")
        x, y = issue["inputs"]["x"], issue["inputs"]["y"]
        self.assertGreater(x*y, (1 << 31)-1)
        self.assertEqual(issue["outcome"]["out"], (1 << 31)-2)

    def test_a_path_limit_merges_the_rest_without_losing_a_bad_edge(self):
        source = "pub fn f(x y:i32)->i32 !{} ensures out==0 = (x *% y) *% 0\n"
        for spec in self.specs(source):
            count = 6
            for limit in (1, 3, 8):
                with patch.object(wasm_proof, "MAX_PATHS", limit):
                    valid = self.branched(None, count)
                    report = wasm_proof.validate(valid, spec)
                    row = report["functions"][-1]
                    self.assertEqual(row["instructions"], 6*count+6)
                    self.assertEqual(row["obligations"], 2*min(limit, count+1)+1)
                    for wrong in (0, count-1, count):
                        with self.assertRaises(verified.Failure) as error:
                            wasm_proof.validate(self.branched(wrong, count), spec)
                        issue = error.exception.fields
                        self.assertEqual(issue["code"], "code_mismatch", issue)
                        self.assertEqual(issue["outcome"]["out"], 1)
                        x = issue["abi_inputs"][0]
                        self.assertTrue(x == wrong if wrong < count else x >= count)

    def test_nested_jumps_keep_outer_edges_and_unconsumed_else(self):
        source = "pub fn f(x y:i32)->i32 !{} ensures out==0 = (x *% y) *% 0\n"
        # A jump can leave two nested blocks. The remaining paths
        # meet again inside an if whose else has not yet been decoded.
        code = bytes.fromhex(
            "02 40 20 00 04 40 02 40 02 40 "
            "41 00 21 02 20 01 0d 03 "
            "41 00 21 02 20 00 0d 00 0b 0b "
            "05 41 00 21 02 0b 0b 20 02")
        for spec in self.specs(source):
            for wrong in (None, 11, 19, 30):
                changed = bytearray(code)
                if wrong is not None:
                    self.assertEqual(code[wrong-1:wrong+1], b"\x41\x00")
                    changed[wrong] = 1
                raw = fixtures.module(changed, name="f", inputs=(32,32), locals_=b"\x01\x01\x7f")
                if wrong is None:
                    wasm_proof.validate(raw, spec)
                else:
                    with self.assertRaises(verified.Failure) as error:
                        wasm_proof.validate(raw, spec)
                    issue = error.exception.fields
                    self.assertEqual(issue["code"], "code_mismatch", issue)
                    x, y = issue["abi_inputs"]
                    self.assertEqual(11 if x and y else 19 if x else 30, wrong)

    def test_sign_from_xor_requires_the_correct_extension_and_shift(self):
        # The low byte's sign repeats only after extend8_s. If the
        # checker used the wrong sign bit, an unused high input bit
        # could affect the ABI result.
        body = ("pub fn f(x y:i8)->i32 !{} ensures out==(if (x<0)!=(y<0) then -1 else 0)\n"
                "= if (x<0)!=(y<0) then -1 else 0\n")
        for spec in self.specs(body):
            for suffix, valid in (("c0 41 07 75", True), ("c0 41 1f 75", True),
                                  ("41 07 75", False), ("c0 41 06 75", False),
                                  ("c0 41 07 76", False), ("c1 41 0f 75", False)):
                raw = fixtures.module(bytes.fromhex("20 00 20 01 73 "+suffix), name="f", inputs=(32,32))
                if valid:
                    wasm_proof.validate(raw, spec)
                else:
                    with self.assertRaises(verified.Failure) as error:
                        wasm_proof.validate(raw, spec)
                    self.assertIn(error.exception.fields["code"], ("code_mismatch", "code_unknown"))


class MachineWords(unittest.TestCase):
    def test_btc_flips_one_bit_and_preserves_only_the_defined_flags(self):
        for ops, (bits, prefix) in product((rt, z3), ((16, "66"), (32, ""), (64, "48"))):
            for n in (0, bits-1, bits+1, 255):
                unit = 1 << (n % bits)
                for a, b in product((0, unit, 2**64-1, 0x12345678abcdefff), (0, 1)):
                    # mov rax,rdi; test esi,esi; btc ax/eax/rax,n
                    program = bytes.fromhex(f"48 89 f8 85 f6 {prefix} 0f ba f8 {n:02x}")
                    proof = fixtures.Concrete((64,32), 64, ())
                    proof.ops, proof.raw = ops, (ops.IntVal(a), ops.IntVal(b))
                    cpu = x86_proof.Machine(proof, program)
                    for _ in range(3):
                        cpu.step()
                    expected = (a ^ unit) % 2**32 if bits == 32 else a ^ unit
                    self.assertEqual(ops.simplify(cpu.get(0, 64)).as_long(), expected)
                    self.assertTrue(ops.is_true(ops.simplify(cpu.carry == bool(a & unit))))
                    self.assertTrue(ops.is_true(ops.simplify(cpu.zero == (b == 0))))
                    for flag in (0, 8, 12):
                        with self.assertRaisesRegex(verified.Failure, "undefined flags"):
                            cpu.condition(flag)
        for bad in ("0f ba f0 02", "0f ba f8", "0f ba 38 02", "0f ba fc 02"):
            with self.assertRaises(verified.Failure):
                x86_proof.Machine(fixtures.Concrete((), 32, ()), bytes.fromhex("31 c0 "+bad+" c3")).verify()

    def test_copy_keeps_the_partial_result_and_discards_the_old_destination(self):
        for write, width, expected in (("b0 12", 8, 18), ("66 b8 34 12", 16, 0x1234)):
            # Overwrite ecx with a copy of eax. Only al or ax has a
            # value. Reading the rest of the destination must fail.
            code = bytes.fromhex("b9 ff ff ff ff "+write+" 89 c1")
            cpu = x86_proof.Machine(fixtures.Concrete((), 32, ()), code)
            for _ in range(3):
                cpu.step()
            self.assertEqual(z3.simplify(cpu.get(1, width)).as_long(), expected)
            for bits in (32, 64):
                with self.assertRaisesRegex(verified.Failure, "unspecified register bits"):
                    cpu.get(1, bits)
        with self.assertRaisesRegex(verified.Failure, "unspecified register bits"):
            # A 64-bit read of a 32-bit ABI argument is still unsupported.
            x86_proof.Machine(fixtures.Concrete((32,), 32, (1,)), bytes.fromhex("48 89 f8 c3")).verify()

    def test_shift_of_xor_after_sign_extension_obeys_width_and_overwrites(self):
        cases = (0, 1, 32767, 32768, 65535, 0x12345678)
        for a, b in product(cases, repeat=2):
            def extended(x):
                return ((x+32768) % 65536-32768) % 2**32

            value = extended(a) ^ extended(b)
            for change, word, shift, count in (
                    ("", value, "f8", 15), ("", value, "f8", 14),
                    ("", value, "e8", 15), ("f7 d0", 2**32-1-value, "f8", 15),
                    ("b4 00", value & ~0xff00, "f8", 15),
                    ("66 b8 00 00", value & ~65535, "f8", 15)):
                code = bytes.fromhex("0f bf c7 0f bf ce 31 c8 "+change+f" c1 {shift} {count:02x} c3")
                probe = fixtures.Concrete((32,32), 32, (a,b))
                x86_proof.Machine(probe, code).verify()
                if shift == "f8" and word >= 2**31:
                    word -= 2**32
                self.assertEqual(int(probe.answer), (word >> count) % 2**32)
            # Reading 64 bits after two 32-bit writes sees zero high bits.
            code = bytes.fromhex("0f bf c7 0f bf ce 48 31 c8 48 c1 f8 0f c3")
            probe = fixtures.Concrete((32,32), 64, (a,b))
            x86_proof.Machine(probe, code).verify()
            self.assertEqual(int(probe.answer), value >> 15)
            # The code for dh has the same register number as esi.
            probe = fixtures.Concrete((32, 32, 32), 32, (a, b, 0x8000))
            x86_proof.Machine(probe, bytes.fromhex("31 fe c0 fe 07 0f b6 c6 c3")).verify()
            self.assertEqual(int(probe.answer), 255)

    def test_signed_factors_preserve_only_the_requested_residue(self):
        for ops in (rt, z3):
            x, y = ops.Int("x"), ops.Int("y")
            parts = [(x, 3), (y, 4)]
            for value in (x*y, x*x, x*(y-16), (x*y)%8 + x*y, (x*y-1)*(y+3)):
                for m in (2, 3, 4, 8, 16, 32, 64):
                    term = value % m
                    reduced = machine_words.simplify(ops, term, parts, parts)
                    if ops is z3:
                        proof = z3.Solver()
                        proof.add(0 <= x, x < 8, 0 <= y, y < 16, term != reduced)
                        self.assertEqual(proof.check(), z3.unsat, (term, reduced))
                    else:
                        for i, j in product(range(8), range(16)):
                            env = {"x": i, "y": j}
                            self.assertEqual(linked_integer.value(term, env), linked_integer.value(reduced, env))

    def test_arithmetic_search_cannot_authorize_a_bad_product(self):
        x, y = z3.Ints("x y")
        domain = [x >= 0, x <= 7, y >= 0, y <= 7]
        self.assertTrue(linked_integer.refuted_product(domain, x*y <= 49))
        self.assertFalse(linked_integer.refuted_product(domain, x*y < 49))
        with patch.object(integer_search, "refutation", return_value=[]):
            self.assertFalse(linked_integer.refuted_product(domain, x*y < 49))
        with patch.object(division_kernel.InstructionProblem, "refute",
                          side_effect=integer_kernel.Invalid("bad refutation")):
            self.assertFalse(linked_integer.refuted_product(domain, x*y <= 49))


class LinkedProducts(unittest.TestCase):
    setUp = linked.LinkedEvidence.setUp
    call = linked.LinkedEvidence.call
    script = linked.LinkedEvidence.script
    check = linked.LinkedEvidence.check
    error = linked.LinkedEvidence.error

    def check_products(self, command):
        types = ("i8", "i16", "i32", "i64", "isize")
        lines = ["use std.arithmetic.{Overflow}"]
        for ty in types:
            lines.append(f"""pub fn sat_{ty}(x y:{ty})->{ty} !{{}}
  ensures out==(if x*y<{ty}.min then {ty}.min else if x*y>{ty}.max then {ty}.max else x*y)
= x *| y""")
        lines.append("""pub fn low(x y:i8)->i8 !{}
  ensures out==i8.min+(x*y-i8.min)%(i8.max-i8.min+1)
= x *% y
pub fn fits(x y:i16)->Bool !{}
  ensures out==(i16.min<=x*y<=i16.max)
= match x *? y { Ok(v)=>true, Err(e)=>false }
pub fn checked(x y:i8)->i8 !{}
  ensures out==(if i8.min<=x*y<=i8.max then x*y else 0)
= match x *? y { Ok(v)=>v, Err(e)=>0 }""")
        self.source.write_text("\n".join([*lines, fixtures.STATUS]))
        args = [command, self.source]
        for name in [*("sat_"+ty for ty in types), "low", "fits", "checked"]:
            args.extend(("--export", name))
        proof = self.check(*args, "--no-z3", "-o", self.output)
        with patch.object(self, "env", dict(self.env, PYTHON=sys.executable)):
            response = self.call(*args, "--recheck", self.output, "--json", timeout=180)
        linked_code = json.loads(response.stdout)["executable_proof"]
        self.assertEqual(proof["functions"], linked_code["functions"])
        self.assertGreater(linked_code["integer_refutations"], 0)
        self.assertLessEqual(linked_code["integer_refutations"], linked_code["obligations"])

        # The source with a different overflow policy still verifies.
        # The previously built binary must fail its new contract.
        lines[1] = """pub fn sat_i8(x y:i8)->i8 !{}
  ensures out==(if i8.min<=x*y<=i8.max then x*y else 0)
= match x *? y { Ok(v)=>v, Err(e)=>0 }"""
        self.source.write_text("\n".join([*lines, fixtures.STATUS]))
        issue = self.error(*args, "--no-z3", "--recheck", self.output, expected="code_mismatch")
        x, y = issue["inputs"]["x"], issue["inputs"]["y"]
        self.assertEqual(issue["function"], "sat_i8")
        self.assertFalse(-128 <= x*y < 128)
        self.assertEqual(issue["outcome"]["out"], max(-128, min(127, x*y)))

    @unittest.skipUnless(linked.NATIVE, "Linux x86-64 required")
    def test_native_signed_products(self):
        self.source.write_text(fixtures.STATUS)
        if json.loads(self.call("check", self.source, "--no-z3", "--json").stdout)["usize_bits"] == 32:
            self.skipTest("library proof requires a 64-bit native compiler")
        for cc in ("cc", "clang"):
            if shutil.which(cc):
                with self.subTest(cc=cc):
                    self.env["CC"] = cc
                    self.check_products("lib")

    @unittest.skipUnless(binary.ZIG, "Zig required")
    def test_wasm_signed_products(self):
        self.env["ZIG"] = binary.ZIG
        self.check_products("wasm")
