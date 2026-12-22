"""Branch targets, cold traps and exact low-bit reads in linked functions."""

from itertools import product
import json
import shutil
import sys
import unittest
from unittest.mock import patch

import z3

from lab import (codeproof, elf_library, linked_integer, machine_words, native_proof,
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
    def test_low_bit_simplifications_preserve_the_original_terms(self):
        # Compare both expression builders to ordinary arithmetic over
        # complete small words. Include negative values and nonpower moduli.
        for ops in (replay_terms, z3):
            x, y = ops.Int("x"), ops.Int("y")
            a, b = x+8*y, y-8*x
            parts = [(x, 3), (y, 3)]
            terms = [a, b, a-b, b-a, (a+b)*4, (a-b)*ops.If(a>b, 4, 9),
                     (a-32) % 64, b % 12, a/7, b/8, (a-8*y)/2, (a%16)/2*2,
                     ops.If(a <= 9, a+1, b-5), (a%32)*(b%16), a*(b-a)]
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

    def exercise(self, mode, bits):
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
        checked = self.check(*saved, "-o", self.output)
        self.assertEqual(self.check(*saved, "--recheck", self.output), checked)
        row = checked["functions"][-1]
        self.assertEqual((row["name"], row["parameters"]), ("average", [max(32, bits)]*2))
        with patch.dict(self.env, PYTHON=sys.executable):
            fresh = self.call(*args, "--recheck", self.output, "--json")
            result = json.loads(fresh.stdout)["executable_proof"]
            self.assertEqual(result["functions"], checked["functions"])
            self.assertIn("solver", result)

    @unittest.skipUnless(native_proof.supported(64), "Linux x86-64 required")
    def test_link_and_recheck_midpoint_across_register_widths(self):
        for cc in ("cc", "clang"):
            if shutil.which(cc):
                for bits in (8, 16, 32, 64):
                    with self.subTest(cc=cc, bits=bits):
                        self.env["CC"] = cc
                        self.exercise("lib", bits)

    @unittest.skipUnless(binary.ZIG, "Zig required for WebAssembly")
    def test_wasm_shift_mask_and_complement(self):
        for bits in (8, 16, 32, 64):
            with self.subTest(bits=bits):
                self.exercise("wasm", bits)
