"""Check sequential writes against the original source and the compiled bytes."""

from itertools import product
import json
import shlex
import subprocess
import sys
import unittest
from unittest.mock import patch

import z3

from lab import (certificates, integer_kernel as k, integer_terms, local_ranges, output_logic,
                 range_kernel as rk, replay_terms as rt, test_byte_contracts as binary,
                 test_output_contracts as streams, test_output_coverage as coverage,
                 test_policy as policy, test_verified as builds, verified)
from tools import certify


WASI = "wasm32-wasi"
FIRST = builds.EXAMPLES/"first_line.slop"
SAVED = FIRST.with_name("first_line-wasm.proof")


class ComputedArrays(unittest.TestCase):
    def test_nested_arrays_bind_the_right_offsets_under_a_quantifier(self):
        def facts(ops):
            source = ops.Array("s", ops.IntSort(), ops.IntSort())
            i, j = ops.Int("i"), ops.Int("j")
            shifted = ops.Lambda(j, source[j+3])
            twice = ops.Lambda(j, shifted[j-1]+i)
            return [ops.Not(ops.ForAll(i, twice[i-2] == source[i]+i))]

        raw = rt.encode(facts(rt))
        self.assertEqual(integer_terms.encode(facts(z3), ranges=True)[0], raw)
        evidence = local_ranges.evidence(raw, k.Budget())["refutation"]
        rk.check(raw, evidence, k.Budget(), witness=False)
        with self.assertRaises(k.Invalid):
            rk.check(raw, dict(evidence, instances=[]), k.Budget(), witness=False)
        with self.assertRaises(k.Unsupported):
            k.Problem(raw)
        with self.assertRaises(k.Unsupported):
            k.value_of(raw, [])

    def test_a_join_reads_the_correct_side_at_every_boundary(self):
        i, offset = rt.Int("i"), rt.Int("offset")
        left = rt.Array("left", rt.IntSort(), rt.IntSort())
        right = rt.Array("right", rt.IntSort(), rt.IntSort())
        joined = rt.Lambda(i, rt.If(i < offset, left[i+2], right[i-offset+5]))
        raw = rt.encode([joined[i]==17])
        for pos, split in product(range(-2, 4), repeat=2):
            names = {("Int","i"):pos, ("Int","offset"):split,
                     ("Array","left"):[0,[[pos+2,17],[pos+3,0]]],
                     ("Array","right"):[0,[[pos-split+5,17],[pos-split+6,0]]]}
            args = [names[n] for n in rk.inputs(raw)]
            rk.Ground(raw, k.Budget(), values=args).problem().refute([], k.Budget())
            names["Array", "left" if pos < split else "right"] = [0, []]
            wrong = [names[n] for n in rk.inputs(raw)]
            with self.assertRaises(k.Invalid):
                rk.Ground(raw, k.Budget(), values=wrong).problem().refute([], k.Budget())

    def test_an_array_definition_cannot_escape_as_a_scalar_or_exceed_nesting_limits(self):
        i = rt.Int("i")
        with self.assertRaises(k.Unsupported):
            rt.Lambda(i+1, 42)
        with self.assertRaises(TypeError):
            rt.Lambda(i, True)
        with self.assertRaises(k.Invalid):
            rk.Ground([("bound",0),("lambda",0)], k.Budget())
        expression = i
        for _ in range(rk.MAX_BINDERS+1):
            expression = rt.Lambda(i, expression)[i]
        with self.assertRaises(k.Unsupported):
            rk.Ground(rt.encode([expression==i]), k.Budget())


class OutputCertificates(unittest.TestCase):
    call = policy.ProofPolicy.call
    script = builds.VerifiedBuild.script

    def setUp(self):
        builds.VerifiedBuild.setUp(self)
        self.env["PYTHON"] = self.script("bare", "exec "+shlex.quote(sys.executable)+' -I -S "$@"')
        self.proof = self.work/"output proof"

    def test_both_writers_and_the_independent_reader_agree_on_the_questions(self):
        for body in (streams.HELLO, streams.ECHO, streams.LINE, streams.PRINT, streams.NUMBERS,
                     streams.REPEAT, streams.PATHS):
            self.source.write_text(body)
            expected = None
            for local in (True, False):
                original = certify.certify(self.source, compiler=builds.COMPILER, output=self.proof, no_z3=local)
                doc = json.loads(self.proof.read_bytes())
                self.assertEqual(doc["unit"]["format"], certificates.OUTPUT_FORMAT)
                questions = [(q["question"], "witness" in q) for q in doc["questions"]]
                if expected is not None:
                    self.assertEqual(questions, expected)
                expected = questions
                replay = json.loads(self.call("check", self.source, "--proof", self.proof, "--json").stdout)
                self.assertEqual(replay["certificate"]["solver_queries"], 0)
                self.assertEqual(replay["output"], original["output"])
                self.assertEqual(replay["functions"], original["functions"])
                self.assertTrue(replay["output"]["requires_successful_flush"])

    def test_output_mismatches_are_real_failures_and_preserve_the_old_file(self):
        self.output.write_bytes(b"previous")
        self.env["CC"] = self.script("forbidden", "touch invoked; exit 71")
        cases = ((streams.HELLO.replace("print_line", "print_bytes"), "postcondition"),
                 (streams.ECHO.replace("emit(src[i])", "emit(0)"), "invariant_step"),
                 (streams.LINE.replace("print_line", "print_bytes"), "postcondition"),
                 (streams.NUMBERS.replace("write_byte(32)", "write_byte(31)"), "postcondition"),
                 (streams.PRINT.replace('err_line("empty")', 'err_line("other")'), "postcondition"),
                 (coverage.PRINT, "vacuous_output"))
        for source, code in cases:
            self.source.write_text(source)
            result = self.call("build", self.source, "--no-z3", "--json", "-o", self.output, status=1)
            error = json.loads(result.stderr)
            self.assertEqual(error["code"], code, error)
            if "write_byte(31)" in source:
                self.assertIn(31, binary.materialize(error["outcome"]["stdout"]))
            if 'err_line("other")' in source:
                self.assertEqual(binary.materialize(error["outcome"]["stderr"]), b"other\n")
            self.assertEqual(self.output.read_bytes(), b"previous")
        self.assertFalse((self.work/"invoked").exists())

    def test_compiled_native_and_saved_wasm_evidence_bind_sources_and_helpers(self):
        args = ("certify", FIRST, "--target", WASI, "--json")
        saved = json.loads(self.call(*args, "--recheck", SAVED).stdout)
        self.assertEqual(saved["certificate"]["format"], certificates.OUTPUT_FORMAT)
        self.assertEqual(saved["obligations"], 23)
        self.assertEqual(saved["certificate"]["solver_queries"], 0)
        with patch.object(output_logic, "source_digest", return_value="different"):
            with self.assertRaises(verified.Failure) as refused:
                certify.certify(FIRST, compiler=builds.COMPILER, recheck=SAVED, target=WASI)
        self.assertEqual(refused.exception.fields["code"], "output_model")
        doc = json.loads(SAVED.read_bytes())
        row = next(q["refutation"] for q in doc["questions"] if q.get("refutation", {}).get("instances"))
        row["instances"].clear()
        self.proof.write_text(json.dumps(doc))
        broken = self.call(*args, "--recheck", self.proof, status=1)
        self.assertEqual(json.loads(broken.stderr)["code"], "certificate_invalid")
        built = json.loads(self.call("build", FIRST, "--no-z3", "-o", self.output, "--json").stdout)
        self.assertNotIn("executable_proof", built)
        for data in (b"", b"a\0b\rtrailing", bytes(range(256)), b"z"*65537+b"\nmore"):
            expected = data.split(b"\r", 1)[0].split(b"\n", 1)[0]+b"\n"
            self.assertEqual(subprocess.check_output([self.output], input=data, timeout=8), expected)
        previous = self.output.read_bytes()
        fail = self.call("build", FIRST, "--no-z3", "-o", self.output, "--require-code-proof", "--json", status=1)
        self.assertEqual(json.loads(fail.stderr)["code"], "code_profile")
        self.assertEqual(self.output.read_bytes(), previous)
