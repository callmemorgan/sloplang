"""Check tag, payload and local state through a scalar interface."""

from dataclasses import replace
from itertools import product
import json
import random
import shutil
import unittest

import z3

from lab import (codeproof, contracts, exact_result, integer_kernel, machine_words,
                 replay_terms as rt, test_byte_contracts as binary, test_exact_result as exports,
                 test_linked_proof as linked, test_verified as builds, test_wasm_proof as wasm,
                 verified, wasm_proof, x86_proof)
from lab.data_types import Product


WAIT = builds.EXAMPLES/"wait_seconds.slop"
RECORD = """type Inner = {n:u8}
type Pair = {a:Inner,b:Inner}
fn make(x y:u8)->Pair = Pair(Inner(y),Inner(x))
fn adjust(mut p:Pair)->u8 !{state} ensures out<=1 ensures p.a.n<=1 = {
  let a=if p.a.n==9 then u8(1) else u8(0)
  p=Pair(Inner(if p.b.n==8 then 1 else 0),p.b)
  a
}
pub fn pick(x y:u8)->u8 !{state} ensures out<=2 = {
  let mut p=make(x,y)
  let a=adjust(mut p)
  a+p.a.n
}
"""
VARIANT = """type Reading[T] = Pending | Dropped | Sample(T)
type Packet = Empty | Value(Reading[u8]) | Error(u8)
fn read(x:u8)->Packet = if x==0 then Empty else if x<10 then Value(Sample(x)) else Error(x)
fn hit(p:Packet)->Bool = match p {
  Empty=>false, Error(code)=>code==10, Value(r)=>match r { Sample(n)=>n==9, Dropped | Pending=>false }
}
pub fn pick(x:u8)->u8 ensures out<=1 = if hit(read(x)) then 1 else 0
"""
RESULT = """type Status = private {code:u32} where 100<=code<600
fn read(code:u32)->Result[Status,u32] = if code>=100 && code<600 then Ok(Status(code)) else Err(code)
fn forward(x:u32)->Result[u32,u32] = {
  let s=read(x)?
  Ok(s.code)
}
pub fn pick(x:u32)->u8 ensures out<=2 = match forward(x) {
  Ok(n)=>if n>=500 then 2 else 0,
  Err(e)=>if e==600 then 1 else 0
}
"""
NAMES = """type Option[T] = None | Some(T)
fn find(x:u8)->Option[u8] = if x==10 then None else Some(x)
fn present(v:Option[u8])->Bool = match v { None=>false, Some(n)=>n==9 }
pub fn pick(x y:u8)->u8 ensures out<=1 = if present(find(x)) && !present(find(y)) then 1 else 0
"""
MARKER = """use std.arithmetic.{Overflow}
fn plus(a b:u8)->Result[u8,Overflow] = a +? b
pub fn pick(x y:u8)->u8 ensures out<=1 = match plus(x,y) {
  Ok(n)=>if n==9 then 1 else 0,
  Err(e)=>0
}
"""


class StructuredResults(exports.ExportFixture, unittest.TestCase):
    def test_nested_record_write_and_result_travel_together(self):
        # Both SETEs only set a byte. Observe just the low byte of their sum.
        code = bytes.fromhex("40 80 ff 08 0f 94 c0 40 80 fe 09 0f 94 c2 01 d0 0f b6 c0 c3")
        for spec in self.specs(RECORD):
            proof = codeproof.Obligation(spec, "pick")
            x86_proof.Machine(proof, code).verify()
            self.assertEqual(proof.result_check, "body")
            with self.assertRaises(verified.Failure) as error:
                x86_proof.Machine(codeproof.Obligation(spec, "pick"), code.replace(b"\x08", b"\x07")).verify()
            issue = error.exception.fields
            self.assertEqual(issue["code"], "code_mismatch", issue)
            x, y = issue["inputs"]["x"], issue["inputs"]["y"]
            self.assertEqual(issue["outcome"], {"out": (x==7)+(y==9), "source": (x==8)+(y==9)})

    def test_nested_variants_and_propagated_errors_match_an_independent_expression(self):
        for source in (VARIANT, RESULT):
            for spec in self.specs(source):
                proof = codeproof.Obligation(spec, "pick")
                ops, x = proof.ops, proof.inputs["x"]
                if source == VARIANT:
                    expected = ops.If(ops.Or(x == 9, x == 10), 1, 0)
                else:
                    expected = ops.If(ops.And(x >= 500, x < 600), 2, ops.If(x == 600, 1, 0))
                proof.finish(expected)
                self.assertEqual(proof.result_check, "body")
                with self.assertRaises(verified.Failure) as error:
                    proof.finish(ops.If(x == (9 if source == VARIANT else 600), 0, expected))
                self.assertEqual(error.exception.fields["code"], "code_mismatch")
                self.assertEqual(error.exception.fields["outcome"], {"out": 0, "source": 1})

    def test_two_calls_with_distinct_option_payloads_and_a_fallible_add(self):
        # Each AND combines two comparisons. The addition test additionally
        # checks that an overflowing sum cannot be observed as a wrapped byte.
        for source, asm in (
            (NAMES, "20 00 41 ff 01 71 41 09 46 20 01 41 ff 01 71 41 09 47 71"),
            (MARKER, "20 00 41 ff 01 71 20 01 41 7f 73 41 ff 01 71 4d "
                     "20 01 20 00 6a 41 ff 01 71 41 09 46 71"),
        ):
            for spec in self.specs(source):
                raw = wasm.module(bytes.fromhex(asm), name="pick", inputs=(32, 32))
                report = wasm_proof.validate(raw, spec)
                self.assertEqual(report["functions"][-1]["result_check"], "body")
                wrong = wasm.module(bytes.fromhex(asm[:-2]+"72"), name="pick", inputs=(32, 32))
                with self.assertRaises(verified.Failure) as error:
                    wasm_proof.validate(wrong, spec)
                self.assertEqual(error.exception.fields["code"], "code_mismatch")

    def test_no_arbitrary_slot_can_determine_the_answer(self):
        for ty, value in (("u8", "0"), ("Bool", "false")):
            source = f"""fn next(x:u8)->{ty} = {value}
pub fn pick(x:u8)->u8 ensures out<=1 = if next(x)==next(x) then 1 else 0
"""
            for spec in self.specs(source):
                f = next(f for f in spec.program.functions.values() if f.name == "next")
                body = spec.program.bodies[f.symbol]
                # The two calls need separate values. Reusing one symbol
                # would turn their comparison into a false proof.
                fresh = spec.program.ops.Bool if ty == "Bool" else spec.program.ops.Int
                spec.program.bodies[f.symbol] = replace(body, changes={"out": fresh("unresolved")})
                with self.assertRaises(verified.Failure) as error:
                    codeproof.Obligation(spec, "pick").finish(spec.program.ops.IntVal(1))
                self.assertEqual(error.exception.fields["code"], "code_result")

    def test_incompatible_shapes_never_match_by_position(self):
        for spec in self.specs(NAMES):
            visit = exact_result.Expansion(spec.program).visit
            x, y = spec.program.ops.Ints("x y")
            for a, b in ((Product("A", {"n": x}), Product("B", {"n": y})),
                         (contracts.Option("A", x == 0, x), contracts.Option("B", y == 0, y)),
                         (contracts.Marker("a"), contracts.Marker("b")),
                         (contracts.Union("A", x, {"a": x, "b": None}),
                          contracts.Union("A", y, {"b": None, "a": y})),
                         ({"n": x}, {"m": y}), (x, y == 0)):
                with self.assertRaises(integer_kernel.Unsupported):
                    visit(a, b, lambda left, right: left)


class PartialRegisters(unittest.TestCase):
    def test_a_wider_add_does_not_define_its_upper_bits_or_flags(self):
        # AL, DL are defined. EAX can also start with a known value,
        # which the addition of an arbitrary EDX must invalidate.
        for prefix in ("", "31 c0 "):
            start = prefix+"b0 fd b2 07 01 d0 "
            p = wasm.Concrete((), 32, ())
            x86_proof.Machine(p, bytes.fromhex(start+"0f b6 c0 c3")).verify()
            self.assertEqual(p.answer, "4")
            for end, reason in (("c3", "unspecified register bits"),
                                ("0f 94 c0 0f b6 c0 c3", "undefined flags"),
                                ("83 d0 00 c3", "unspecified register bits")):
                with self.assertRaisesRegex(verified.Failure, reason):
                    x86_proof.Machine(p, bytes.fromhex(start+end)).verify()

    def test_only_a_known_mask_can_hide_unspecified_high_bits(self):
        # Set both low bytes, then AND the full words. The high bits
        # of EDX can be anything. Zero above AL makes them irrelevant.
        for start in ("31 c0", "b8 ff 00 00 00"):
            p = wasm.Concrete((), 32, ())
            x86_proof.Machine(p, bytes.fromhex(start+" b0 05 b2 06 21 d0 c3")).verify()
            self.assertEqual(p.answer, "4")
        for start in ("", "b8 00 01 00 00 "):
            with self.assertRaisesRegex(verified.Failure, "unspecified register bits"):
                x86_proof.Machine(p, bytes.fromhex(start+"b0 05 b2 06 21 d0 c3")).verify()

    def test_a_16_bit_mask_cannot_clear_the_upper_half_of_the_destination(self):
        # EAX is clear above AL. Only CL is defined in ECX before AND CX,AX.
        start = "31 c0 b0 05 b1 06 66 21 c1 "
        p = wasm.Concrete((), 32, ())
        with self.assertRaisesRegex(verified.Failure, "unspecified register bits"):
            x86_proof.Machine(p, bytes.fromhex(start+"89 c8 c3")).verify()
        x86_proof.Machine(p, bytes.fromhex(start+"0f b7 c1 c3")).verify()
        self.assertEqual(p.answer, "4")

    def test_a_word_operation_on_edi_uses_dil_instead_of_bh(self):
        p = wasm.Concrete((32,), 32, (258,))
        # MOV AL,5; ADD EAX,EDI; MOVZX EAX,AL. The ADD has no REX prefix.
        x86_proof.Machine(p, bytes.fromhex("b0 05 01 f8 0f b6 c0 c3")).verify()
        self.assertEqual(p.answer, "7")

    def test_truncation_preserves_a_comparison_bit_only_at_nonzero_width(self):
        for ops in (rt, z3):
            a, b = ops.Ints("a b")
            x = ops.If(a == 0, 1, 0)
            y = ops.If(b == 0, 1, 0)
            self.assertIsNone(machine_words.predicate_bit(ops, x % 1))
            self.assertIsNone(machine_words.predicate_bit(ops, ops.If(a == 0, 2, 0)))
            for name in ("and", "or", "xor"):
                result = machine_words.combine_flags(ops, name, x % 256, y % 2)
                for i, j in product((0, 1), repeat=2):
                    value = ops.substitute(result, (a, ops.IntVal(i)), (b, ops.IntVal(j)))
                    expected = {"and": not (i or j), "or": not (i and j), "xor": i != j}
                    self.assertEqual(ops.simplify(value).as_long(), int(expected[name]))

    def test_a_flag_can_be_the_outcome_of_several_branches(self):
        rng = random.Random(36)
        for ops in (rt, z3):
            tests = [x == 0 for x in ops.Ints("a b c d")]

            def grow(depth):
                """A word and what it holds for each outcome of the tests."""
                if not depth or rng.random() < .1:
                    n = 2 if rng.random() < .04 else rng.randrange(2)
                    return ops.IntVal(n), lambda known: n
                i, (yes, left), (no, right) = rng.randrange(4), grow(depth-1), grow(depth-1)
                word, m = ops.If(tests[i], yes, no), rng.choice((1, 2, 256))
                if rng.random() < .8:
                    return word, lambda known: left(known) if known[i] else right(known)
                return word % m, lambda known: (left(known) if known[i] else right(known)) % m
            found = 0
            for _ in range(200):
                word, value = grow(4)
                flag = machine_words.predicate_bit(ops, word)
                outcomes = {known: value(known) for known in product((False, True), repeat=4)}
                found += flag is not None
                if flag is not None:
                    for known, n in outcomes.items():
                        fixed = ops.substitute(flag, *((x, ops.IntVal(1-k)) for x, k in zip(ops.Ints("a b c d"), known)))
                        self.assertEqual(ops.is_true(ops.simplify(fixed)), n == 1, (word, known))
                        self.assertIn(n, (0, 1))
            self.assertGreater(found, 30)
            # A long chain keeps its ordinary meaning.
            word = ops.IntVal(1)
            for _ in range(machine_words.MAX_CHOICES+1):
                word = ops.If(tests[0], ops.IntVal(0), word)
            self.assertIsNone(machine_words.predicate_bit(ops, word))


class DelayBuilds(unittest.TestCase):
    setUp = linked.LinkedEvidence.setUp
    call = linked.LinkedEvidence.call
    script = linked.LinkedEvidence.script
    check = linked.LinkedEvidence.check
    error = linked.LinkedEvidence.error

    def exercise(self, command):
        saved = WAIT.with_name("wait_seconds-native.proof" if command == "lib" else "wait_seconds-wasm.proof")
        args = ("--export", "wait_seconds")
        proof = self.check(command, WAIT, *args, "--proof", saved, "-o", self.output)
        self.assertEqual(proof["functions"][-1]["result_check"], "body")
        shutil.copy(WAIT.with_name("status.slop"), self.work)
        # Change the helper's cutoff and its contract, retaining all
        # the public postconditions and a freshly verified source.
        self.source.write_text(WAIT.read_text().replace("<=60 then", "<=59 then"))
        issue = self.error(command, self.source, *args, "--no-z3", "--recheck", self.output,
                           expected="code_mismatch")
        self.assertEqual(issue["inputs"]["seconds"], 60)
        self.assertIn(issue["inputs"]["code"], (429, *range(500, 600)))
        self.assertEqual(issue["outcome"], {"out": 60, "source": 1})

    @unittest.skipUnless(linked.NATIVE, "native code proof required")
    def test_native_saved_proof_with_imports_and_changed_helper(self):
        if json.loads(self.call("check", WAIT, "--no-z3", "--json").stdout)["usize_bits"] == 32:
            self.skipTest("64-bit library required")
        self.exercise("lib")

    @unittest.skipUnless(binary.ZIG, "Zig required")
    def test_wasm_saved_proof_with_imports_and_changed_helper(self):
        self.env["ZIG"] = binary.ZIG
        self.exercise("wasm")
