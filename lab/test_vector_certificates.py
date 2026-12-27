"""Replay proofs of vector models, owner transfers, contents and capacity."""

from itertools import product
import json
import shlex
import subprocess
import sys
import unittest
from unittest.mock import patch

import z3

from lab import (certificates, integer_kernel as k, integer_search, integer_terms, product_kernel,
                 prove_range, prove_vector, replay_terms as rt, test_function_vectors as routes,
                 test_policy as policy, test_storage as storage, test_verified as builds, verified)
from tools import certify


WASI = "wasm32-wasi"
COUNTDOWN = builds.EXAMPLES/"countdown.slop"
SAVED = COUNTDOWN.with_name("countdown-wasm.proof")


class ProductBounds(unittest.TestCase):
    def test_every_runtime_goal_matches_the_standard_verifier(self):
        for bits in (32, 64):
            original, local = [], []

            def collect(proof, name, path, claim):
                original.extend((name, integer_terms.encode(facts)[0])
                                for facts in ([path], [path, z3.Not(claim)]))
                proof.goals.append(name)

            class Questions:
                def model(self, helper, name, facts, *, reachable):
                    local.append((name, rt.encode(facts)))

            with patch.object(prove_range.Proof, "prove", collect):
                prove_vector.byte_arithmetic()
                prove_vector.check_width(bits)
                prove_vector.transfers(bits)
            prove_vector.byte_arithmetic(Questions())
            prove_vector.check_width(bits, Questions())
            prove_vector.transfers(bits, Questions())
            self.assertEqual(len(local), 66)
            self.assertEqual(local, original)

    def test_distributivity_strict_bounds_and_signs(self):
        a, b, c = rt.Ints("a b c")
        for facts in ((a >= 0, b > a, c > 0, a*c+c > c*b),
                      (a < 0, b <= 0, a*b < 0),
                      ((a-b)*c != c*a-b*c,),
                      (a <= -2, b >= 3, a*b > -6)):
            raw = rt.encode(facts)
            problem = product_kernel.Problem(raw, k.Budget())
            steps = integer_search.refutation(problem, k.Budget())
            product_kernel.Problem(raw, k.Budget()).refute(steps, k.Budget())
        with self.assertRaises(k.Unsupported):
            product_kernel.Problem(raw, k.Budget(1))

    def test_unforced_bounds_are_not_assumptions_and_witnesses_use_actual_products(self):
        a, b = rt.Ints("a b")
        for i, j in product(range(-3, 4), repeat=2):
            raw = rt.encode([rt.Or(a <= 0, b <= 0, a*b >= 0), a == i, b == j, a*b == i*j])
            problem = product_kernel.Problem(raw, k.Budget())
            self.assertIsNotNone(next(integer_search.assignments(problem, k.Budget()), None))
            with self.assertRaises(k.Invalid):
                problem.refute([], k.Budget())
            k.evaluate(raw, [i, j])
        # The relaxation can admit a false product. Its assignments may
        # suggest a witness, but the checker must reject it.
        raw = rt.encode([a+b == 4, a*b == 5])
        relaxed = product_kernel.Problem(raw, k.Budget())
        self.assertIsNotNone(next(integer_search.assignments(relaxed, k.Budget()), None))
        with self.assertRaises(k.Invalid):
            k.evaluate(raw, [2, 2])


class VectorCertificates(unittest.TestCase):
    call = policy.ProofPolicy.call
    script = builds.VerifiedBuild.script

    def setUp(self):
        builds.VerifiedBuild.setUp(self)
        self.env["PYTHON"] = self.script("bare", 'exec '+shlex.quote(sys.executable)+' -I -S "$@"')
        self.proof = self.work/"vector proof"

    def test_both_writers_include_the_same_model_and_source_questions(self):
        for body in (storage.COUNTDOWN, storage.TABLE, storage.SUFFIX, storage.OWNED_RESULT,
                     routes.SOURCE, routes.GROW, routes.LOOKUP, routes.ALTERNATE):
            self.source.write_text(body)
            expected = None
            for local in (True, False):
                made = certify.certify(self.source, compiler=builds.COMPILER, output=self.proof, no_z3=local)
                summary = made["certificate"]
                self.assertEqual(summary["format"], certificates.VECTOR_FORMAT)
                self.assertEqual(summary["model_questions"], 2*made["storage"]["arithmetic_checks"])
                self.assertEqual(summary["solver_queries"] == 0, local)
                doc = json.loads(self.proof.read_bytes())
                questions = [(row["question"], "witness" in row) for row in doc["questions"]]
                if expected is not None:
                    self.assertEqual(questions, expected)
                expected = questions
                replay = json.loads(self.call("check", self.source, "--proof", self.proof, "--json").stdout)
                self.assertEqual(replay["certificate"]["solver_queries"], 0)
                self.assertEqual(replay["storage"], made["storage"])
                self.assertEqual(replay["functions"], made["functions"])

    def test_field_write_and_cleanup_model_replays_and_rejects_a_different_transfer(self):
        self.source.write_text(storage.MIXED)
        for target in ("native", WASI):
            made = certify.certify(self.source, compiler=builds.COMPILER, output=self.proof, no_z3=True, target=target)
            self.assertEqual(made["certificate"]["model_questions"], 2*made["storage"]["arithmetic_checks"])
            self.assertGreater(made["storage"]["transfer_checks"], 0)
            def check():
                return certify.certify(self.source, compiler=builds.COMPILER, target=target, recheck=self.proof)
            self.assertEqual(check()["certificate"]["solver_queries"], 0)
            with patch.object(prove_vector, "copy_index", lambda i, n, first: first+i-n+1):
                with self.assertRaises(verified.Failure) as error:
                    check()
                self.assertEqual(error.exception.fields["code"], "certificate_invalid")

    def test_model_replay_needs_no_search_and_rejects_source_or_model_changes(self):
        def check():
            return certify.certify(COUNTDOWN, compiler=builds.COMPILER, recheck=SAVED, target=WASI)

        with patch.object(z3, "SolverFor", side_effect=AssertionError("solver")), \
                patch.object(integer_search, "refutation", side_effect=AssertionError("search")), \
                patch.object(integer_search, "evidence", side_effect=AssertionError("witness")):
            replay = check()
        self.assertEqual(replay["storage"]["arithmetic_checks"], 25)
        self.assertEqual(replay["certificate"]["questions"], 75)
        self.assertEqual(replay["obligations"], 19)
        focus = self.call("focus", "append", "--file", COUNTDOWN, "--prove", "--no-z3")
        self.assertIn(b"25 source questions and 50 runtime model questions", focus.stdout)
        self.assertIn(b"25 source questions and 50 runtime model questions",
                      self.call("check", COUNTDOWN, "--no-z3").stdout)
        with patch.object(prove_vector, "source_digest", return_value="changed"):
            with self.assertRaises(verified.Failure) as failed:
                check()
            self.assertEqual(failed.exception.fields["code"], "storage_model")
        with patch.object(prove_vector, "growth", side_effect=lambda ops, cap, need, slots: cap):
            with self.assertRaises(verified.Failure) as failed:
                check()
            self.assertEqual(failed.exception.fields["code"], "certificate_invalid")
            self.proof.write_bytes(b"prior")
            with self.assertRaises(verified.Failure) as failed:
                certify.certify(COUNTDOWN, compiler=builds.COMPILER, output=self.proof, no_z3=True)
            self.assertEqual(failed.exception.fields["code"], "certificate_open")
            self.assertEqual(self.proof.read_bytes(), b"prior")

    def test_corrupt_storage_evidence_cannot_reach_the_backend(self):
        self.env["ZIG"] = self.script("forbidden", "touch invoked; exit 71")
        self.output.write_bytes(b"prior")
        for attack in ("allocation", "premise", "width", "omit"):
            doc = json.loads(SAVED.read_bytes())
            rows = doc["questions"]
            if attack == "allocation":
                rows[1]["refutation"] = []
            elif attack == "premise":
                rows[0]["witness"][0] = 0
            elif attack == "width":
                rows[9]["refutation"] = []
            else:
                del rows[:50]
            self.proof.write_bytes(certificates.packed(doc))
            fail = self.call("wasm", COUNTDOWN, "--proof", self.proof, "--json", "-o", self.output, status=1)
            self.assertEqual(json.loads(fail.stderr)["code"], "certificate_invalid")
            self.assertEqual(self.output.read_bytes(), b"prior")
        self.assertFalse((self.work/"invoked").exists())

    def test_limits_loans_and_live_elements(self):
        for body, code in (
            (storage.COUNTDOWN.replace("xs.push(n)", "xs.push(n +% 1)"), "postcondition"),
            (storage.COUNTDOWN.replace("old(xs[j])", "old(xs[j+1])"), "contract_bounds"),
            (storage.COUNTDOWN.replace("first=view[0]", "first=xs.pop()+view[0]"), "live_view"),
            (storage.COUNTDOWN.replace("append(mut xs,left)", "append(mut xs,left-1)"), "invariant_step"),
            (storage.TABLE.replace("table.cols.push(6)", "table.vals.push(6)"), "live_view"),
            (storage.SUFFIX.replace(" && src.len<=isize.max-24", ""), "storage_limit"),
            (routes.SOURCE.replace("table.set(i,next)", "table.set(0,next)"), "postcondition"),
            (routes.SOURCE.replace("previous(0)", "current(0)"), "precondition"),
            (routes.SOURCE.replace("let current=table.pop()", "table.clear()\n let current=table.pop()"), "empty_pop"),
        ):
            self.source.write_text(body)
            rejected = self.call("check", self.source, "--no-z3", "--json", status=1)
            self.assertEqual(json.loads(rejected.stderr)["code"], code)
        self.source.write_text(storage.COUNTDOWN.replace("xs.len < isize.max/2", "xs.len <= isize.max/2"))
        for target in ("native", WASI):
            cmd = ("certify", self.source, "--no-z3", "--target", target, "--json", "-o", self.proof)
            error = json.loads(self.call(*cmd, status=1).stderr)
            report = json.loads(self.call("certify", COUNTDOWN, "--no-z3", "--target", target,
                                          "--json", "-o", self.proof).stdout)
            limit = 2**(report["usize_bits"]-2)-1
            self.assertEqual(error["code"], "storage_limit")
            self.assertEqual(error["outcome"], {"length": limit, "limit": limit, "additional": 1})

    def test_byte_snapshot_survives_mutation_before_output(self):
        self.source.write_text("""fn main(in src:[u8])->Unit
  ensures stdout==(if src.len<=1048576 then concat("!",src) else "")
= {
  if src.len<=1048576 {
    let mut b=byte_vec()
    vec_push(mut b,33)
    vec_extend(mut b,src)
    let snapshot=vec_bytes(b)
    vec_clear(mut b)
    vec_push(mut b,63)
    print_bytes(snapshot)
  }
}
""")
        args = ("build", self.source, "--no-z3", "--json", "-o", self.output)
        report = json.loads(self.call(*args).stdout)
        self.assertTrue(report["output"]["requires_successful_flush"])
        self.assertTrue(report["storage"]["requires_successful_allocation"])
        for data in (b"", b"\0bytes\xff", b"a"*1048576, b"a"*1048577):
            expected = b"!"+data if len(data) <= 1048576 else b""
            self.assertEqual(subprocess.check_output([self.output], input=data, timeout=10), expected)

    def test_allocation_assumption_and_machine_proof_boundary(self):
        for program in (COUNTDOWN, routes.ROUTES):
            args = ("build", program, "--no-z3", "--json", "-o", self.output)
            report = json.loads(self.call(*args).stdout)
            self.assertTrue(report["storage"]["requires_successful_allocation"])
            self.assertNotIn("executable_proof", report)
            self.assertEqual(subprocess.check_output([self.output], timeout=10), b"")
            previous = self.output.read_bytes()
            refused = self.call(*args, "--require-code-proof", status=1)
            self.assertEqual(json.loads(refused.stderr)["code"], "code_profile")
            self.assertEqual(self.output.read_bytes(), previous)
