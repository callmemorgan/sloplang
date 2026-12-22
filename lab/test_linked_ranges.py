"""Linked range claims need fresh proofs about the actual instructions."""

from itertools import product
import shutil
import unittest
from unittest.mock import patch

import z3

from lab import (certificates, certified_exit, codeproof, integer_kernel as kernel, integer_search,
                 linked_ranges, machine_words, range_kernel, replay_terms as rt, test_byte_contracts as binary,
                 test_linked_proof as linked, test_verified as builds, test_wasm_proof as fixtures, verified,
                 wasm_proof)
from tools import certify


PAIRS = builds.EXAMPLES / "pairs.slop"
NAME = "complete_pairs"
WASI = PAIRS.with_name("pairs-wasm.proof")
LIB = PAIRS.with_name("pairs-native.proof")
FLAGS = ("--export", NAME)
WASM = ("wasm", PAIRS, "--proof", WASI, *FLAGS)
LIBRARY = ("lib", PAIRS, "--proof", LIB, *FLAGS)
RIGHT = bytes.fromhex("20 00 41 01 76")  # x >> 1 unsigned
WRONG = bytes.fromhex("20 00 20 00 41 01 76 6b")  # x - (x >> 1)


def claim(i, lo, hi, body):
    return rt.ForAll(i, rt.Implies(rt.And(i>=lo, i<hi), body))


def decide(expr):
    return linked_ranges.answer(rt.encode([expr]), kernel.Budget())


class RangeProofs(unittest.TestCase):
    def test_agreement_with_nested_finite_ranges_and_either_polarity(self):
        i, j = rt.Int("i"), rt.Int("j")
        for hi, hi2, a, b, delta in product(range(-1, 3), range(-1, 3), (False, True),
                                             (False, True), (-1, 0, 1)):
            inner = claim(j, -1, hi2, i+delta<j)
            outer = claim(i, -1, hi, rt.Not(inner) if b else inner)
            expected = a ^ all(b ^ all(x+delta<y for y in range(-1,hi2)) for x in range(-1,hi))
            self.assertEqual(decide(rt.Not(outer) if a else outer), [] if expected else None)

    def test_every_machine_size_and_one_failing_index(self):
        n, i = rt.Int("n"), rt.Int("i")
        self.assertEqual(decide(rt.ForAll(i, n==37)), [37])
        for width in (8, 16, 32, 64):
            limit = 1 << width
            domain = rt.And(n>=0, n<limit)
            fits = claim(i, 0, n/2, 2*i+1 < n)
            self.assertIsNone(decide(rt.And(domain, rt.Not(fits))))
            bad = claim(i, 0, n, i!=limit-2)
            self.assertEqual(decide(rt.And(domain, rt.Not(bad))), [limit-1])
            nested = claim(i, 0, n, claim(rt.Int("j"), i, n, rt.Int("j")>=i))
            self.assertIsNone(decide(rt.And(domain, rt.Not(nested))))

    def test_low_bits_of_the_entry_status_may_be_ambiguous(self):
        out, i = rt.Int("out"), rt.Int("i")
        maxval = (1 << 64) - 1
        for predicate, expected in (
            (claim(i,0,8,i+out<8), 0),
            (claim(i,0,3,i+out<4), None),
            (rt.And(out>=256, claim(i,0,256,i+out<512)), 0),
            (claim(i,0,1,rt.Or(out==37, out==293)), 37),
            (claim(i,0,1,rt.Or(out==37, out==294)), None),
            (rt.Not(claim(i,0,1,out!=maxval)), 255),
        ):
            answers = [out>=0, out<=maxval, predicate]
            self.assertEqual(certified_exit.status(answers, out, maxval), expected)

    def test_a_binder_cannot_inherit_the_bounds_of_an_input_word(self):
        for ops in (z3, rt):
            x = ops.Int("x")
            # x%256==x holds on an eight-bit input, but not under this binder.
            term = ops.ForAll(x, x%256==x)
            simple = machine_words.simplify(ops, term, [(x,8)])
            self.assertTrue(simple.eq(term))
        self.assertIsNone(decide(simple))

    def test_no_success_from_a_missing_proof_or_an_unchecked_assignment(self):
        n, i = rt.Int("n"), rt.Int("i")
        expr = rt.And(n>=0, n<100, rt.Not(claim(i,0,n,i<98)))
        self.assertEqual(decide(expr), [99])
        with patch.object(integer_search, "assignments", return_value=iter(())), \
                patch.object(integer_search, "refutation", return_value=[]), self.assertRaises(kernel.Invalid):
            decide(expr)
        with patch.object(integer_search, "assignments", side_effect=lambda *a, **k: iter([({}, set())])), \
                self.assertRaises(kernel.Invalid):
            decide(expr)
        with patch.object(range_kernel, "MAX_INSTANCES", 0), self.assertRaises(kernel.Unsupported):
            decide(expr)
        with self.assertRaises(kernel.Unsupported):
            decide(rt.ForAll(i, rt.Array("a", "Int", "Int")[i]>=0))
        with self.assertRaises(kernel.Unsupported):
            decide(rt.ForAll(i, rt.Bool("x")))


class LinkedRanges(unittest.TestCase):
    call = linked.LinkedEvidence.call
    script = linked.LinkedEvidence.script
    setUp = linked.LinkedEvidence.setUp
    check = linked.LinkedEvidence.check
    error = linked.LinkedEvidence.error

    def test_replay_uses_no_linker_or_solver_and_rejects_each_direction(self):
        self.env["ZIG"] = self.script("forbidden", "touch invoked; exit 84")
        self.output.write_bytes(fixtures.module(RIGHT, name=NAME))
        checked = self.check(*WASM, "--recheck", self.output)
        self.assertEqual(checked["exit_status"], 0)
        self.assertEqual(checked["functions"][1]["name"], NAME)
        for instructions, n, out in ((WRONG, 1, 1), (bytes.fromhex("20 00 41 02 76"), 2, 0)):
            self.output.write_bytes(fixtures.module(instructions, name=NAME))
            issue = self.error(*WASM, "--recheck", self.output, expected="code_mismatch")
            self.assertEqual(issue["inputs"], {"n": n})
            self.assertEqual(issue["abi_inputs"], [n])
            self.assertEqual(issue["outcome"], {"out": out})
        self.assertFalse((self.work/"invoked").exists())

    def test_compiler_and_replay_both_check_the_command_postcondition(self):
        self.source.write_text(PAIRS.read_text().replace("out==0", "all(0,8,|i| i+out<8)"))
        cmd = verified.command_for(builds.COMPILER, builds.ROOT, self.source, target="wasm32-wasi")
        made = certificates.Evidence()
        solved = verified.prove_unit(cmd, evidence=made)[2]
        replayed = verified.prove_unit(cmd, evidence=certificates.Evidence(made.serialize()))[2]
        for program in (solved, replayed):
            spec = codeproof.profile(program, [NAME], required=True)
            self.assertEqual(spec.status, 0)
            wasm_proof.validate(fixtures.module(RIGHT, name=NAME), spec)
            with self.assertRaises(verified.Failure) as bad:
                wasm_proof.validate(fixtures.module(WRONG, name=NAME), spec)
            self.assertEqual(bad.exception.fields["code"], "code_mismatch")

    def test_replay_rejects_an_unproved_answer_without_reporting_a_guessed_input(self):
        cmd = verified.command_for(builds.COMPILER, builds.ROOT, PAIRS, target="wasm32-wasi")
        spec = codeproof.profile(verified.replay_unit(cmd, WASI)[2], [NAME])
        module = fixtures.module(WRONG, name=NAME)
        with patch.object(range_kernel, "check", side_effect=kernel.Invalid("bad evidence")), \
                self.assertRaises(verified.Failure) as bad:
            wasm_proof.validate(module, spec)
        self.assertEqual(bad.exception.fields["code"], "code_unknown")
        self.assertNotIn("inputs", bad.exception.fields)

    @unittest.skipUnless(linked.NATIVE, "Linux x86-64 required")
    def test_native_links_and_separate_rechecks(self):
        for cc in ("cc", "clang"):
            if not shutil.which(cc):
                continue
            self.env["CC"] = cc
            linked_proof = self.check(*LIBRARY, "-o", self.output)
            self.env["CC"] = "/no-compiler"
            self.assertEqual(linked_proof, self.check(*LIBRARY, "--recheck", self.output))
        self.source.write_text("""pub fn complete_pairs(n:usize)->usize
  ensures out==(n+1)/2
= n-n/2
""")
        self.env["CC"] = "cc"
        certify.certify(self.source, compiler=builds.COMPILER, output=self.proof, library=NAME)
        self.check("lib", self.source, "--proof", self.proof, *FLAGS, "-o", self.output)
        issue = self.error(*LIBRARY, "--recheck", self.output, expected="code_mismatch")
        self.assertEqual(issue["inputs"], {"n": 1})

    @unittest.skipUnless(binary.ZIG, "Zig required to link a new WASI module")
    def test_zig_link_and_recheck(self):
        proof = self.check(*WASM, "--zig", binary.ZIG, "-o", self.output)
        self.assertEqual(self.check(*WASM, "--zig", "/no-linker", "--recheck", self.output), proof)
