"""Proof certificates must follow the current program, even in a fresh checkout."""

from copy import deepcopy
from hashlib import sha256
import json
import shlex
import shutil
import sys
import unittest
from unittest.mock import patch

import z3

from lab import certificates as cert, integer_search, native_kernel, test_policy as policy, test_verified as builds, verified
from tools import certify, library, wasm


class Certificates(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp
    call = policy.ProofPolicy.call
    script = builds.VerifiedBuild.script

    def write(self, name="increment", **options):
        src = builds.EXAMPLES/(name+".slop")
        return certify.certify(src, compiler=builds.COMPILER, output=self.output, **options)

    def replay(self, name="increment", **options):
        src = builds.EXAMPLES/(name+".slop")
        return certify.certify(src, compiler=builds.COMPILER, recheck=self.output, **options)

    def denied(self, call, code="certificate_invalid"):
        with self.assertRaises(verified.Failure) as issue:
            call()
        self.assertEqual(issue.exception.fields["code"], code, issue.exception.fields)

    def test_native_kernel_can_refuse_every_build_and_recheck_before_linking(self):
        # Change the inputs after Python has checked them. Only the native
        # verifier can notice this damage, even on a saved proof's replay.
        module = self.work/"library.slop"
        module.write_text("pub fn same(x:u8)->u8 ensures out==x = x\n")
        saved = self.work/"source.proof"
        certify.certify(self.source, compiler=builds.COMPILER, output=saved, no_z3=True)
        original = saved.read_bytes()
        self.output.write_bytes(b"previous")
        check = native_kernel.check

        def forged(data, unit, asked):
            document = cert.parse(data)
            next(row for row in document["questions"] if "witness" in row)["witness"] = [True]
            check(cert.packed(document), unit, asked)

        def missing(data, unit, asked):
            check(data, unit, asked[:-1])

        def changed(data, unit, asked):
            asked[0]["question"] = "0"*64
            check(data, unit, asked)

        def refuse(driver, *args, **kwargs):
            with self.subTest(driver=driver.__module__, recheck=bool(kwargs.get("recheck")), edit=edit.__name__), \
                    patch.object(verified, "cache_directory", return_value=None), \
                    patch.object(native_kernel, "check", side_effect=edit) as kernel:
                self.denied(lambda: driver(*args, compiler=builds.COMPILER, **kwargs))
                kernel.assert_called_once()
                self.assertEqual(self.output.read_bytes(), b"previous")
                self.assertEqual(saved.read_bytes(), original)

        for edit in (forged, missing, changed):
            refuse(certify.certify, self.source, recheck=saved)
            for recheck in (None, self.output):
                refuse(library.build, module, ["same"], output=None if recheck else self.output, recheck=recheck)
                refuse(wasm.build, self.source, self.output, root=None, zig="unused", recheck=recheck)
                refuse(wasm.build, module, self.output, root=None, zig="unused", library="same", recheck=recheck)

    def test_replay_uses_no_solver_search_or_cache_and_checks_all_loaded_functions(self):
        for name in ("increment", "service", "parity", "batches", "swap", "readings", "midpoint", "balance", "pages",
                     "upper_half"):
            for target in ("native", "wasm32-wasi"):
                with self.subTest(name=name, target=target):
                    original = self.write(name, target=target)
                    with patch.object(z3, "SolverFor", side_effect=AssertionError("solver")), \
                            patch.object(z3.Solver, "check", side_effect=AssertionError("solver")), \
                            patch.object(integer_search, "refutation", side_effect=AssertionError("search")), \
                            patch.object(verified.ProofCache, "lookup", side_effect=AssertionError("cache")):
                        again = self.replay(name, target=target)
                    self.assertEqual(again["functions"], original["functions"])
                    self.assertNotIn("solver", again)
                    self.assertNotIn("executable_proof", again)
                    self.assertEqual(again["revision"], original["revision"])
                    info = again["certificate"]
                    self.assertTrue(info["replayed"])
                    self.assertEqual(info["solver_queries"], 0)
                    self.assertEqual(info["questions"], info["witnesses"]+info["refutations"])
                    self.assertGreaterEqual(info["refutations"], again["obligations"])
                    self.assertGreaterEqual(info["witnesses"], len(again["functions"]))
                    self.assertEqual(info["sha256"], sha256(self.output.read_bytes()).hexdigest())
                    self.assertEqual(original["certificate"]["sha256"], info["sha256"])
                    self.assertNotIn(str(builds.ROOT).encode(), self.output.read_bytes())

    def test_replay_when_the_last_step_leaves_the_measure_out_of_range(self):
        source = self.work/"exit.slop"
        source.write_text("""fn main()->usize ensures out==2 = {
 let mut n=0
 while n<1 invariant n<=2 && n!=1 decreases 1-n { n=n+2 }
 n
}
""")
        original = certify.certify(source, compiler=builds.COMPILER, output=self.output)
        with patch.object(z3, "SolverFor", side_effect=AssertionError("solver")):
            again = certify.certify(source, compiler=builds.COMPILER, recheck=self.output)
        self.assertEqual(original["functions"], again["functions"])
        self.assertEqual(again["certificate"]["solver_queries"], 0)
        doc = json.loads(self.output.read_bytes())
        doc["questions"].pop()
        self.output.write_bytes(cert.packed(doc))
        self.denied(lambda: certify.certify(source, compiler=builds.COMPILER, recheck=self.output))

    def test_recheck_with_only_the_standard_library(self):
        self.env["PYTHON"] = self.script("bare-python", 'exec '+shlex.quote(sys.executable)+' -I -S "$@"')
        for name in ("increment", "service", "swap", "batches", "readings", "parity"):
            with self.subTest(program=name):
                original = self.write(name)
                source = builds.EXAMPLES/(name+".slop")
                result = self.call("certify", source, "--recheck", self.output, "--json")
                again = json.loads(result.stdout)
                self.assertEqual(again["functions"], original["functions"])
                self.assertEqual(again["certificate"]["solver_queries"], 0)
        # The default path still needs the solver. Missing dependencies
        # must leave the last good proof and executable alone.
        proof = self.output.read_bytes()
        binary = self.work/"program"
        for args in (("certify", "-o", self.output), ("check",), ("build", "-o", binary)):
            result = self.call(*args, source, "--json", status=2)
            self.assertEqual(json.loads(result.stderr)["code"], "proof_dependencies")
        self.assertEqual(self.output.read_bytes(), proof)
        self.assertFalse(binary.exists())
        doc = json.loads(proof)
        doc["questions"][0]["witness"] = [False]
        self.output.write_bytes(cert.packed(doc))
        result = self.call("certify", source, "--recheck", self.output, "--json", status=1)
        self.assertEqual(json.loads(result.stderr)["code"], "certificate_invalid")

    def test_fresh_proofs_from_the_standard_library_reproduce_every_question(self):
        self.env["PYTHON"] = self.script("plain", 'exec '+shlex.quote(sys.executable)+' -I -S "$@"')
        for name, subject, target in (("increment", None, "native"), ("service", None, "native"),
                                      ("parity", None, "wasm32-wasi"), ("flags", None, "native"),
                                      ("readings", None, "native"), ("batches", None, "native"),
                                      ("window", "window_at", "wasm32-wasi"),
                                      ("cursor", "reserve", "native"), ("steps", None, "native")):
            with self.subTest(name=name, target=target):
                expected = self.write(name, target=target, library=subject)
                solver = json.loads(self.output.read_bytes())
                self.output.unlink()
                source = builds.EXAMPLES/(name+".slop")
                args = ["certify", source, "--target", target, "--json"]
                if subject:
                    args += ["--library", subject]
                result = self.call(*args, "--no-z3", "-o", self.output)
                local = json.loads(result.stdout)
                self.assertNotIn("solver", local)
                self.assertEqual(local["functions"], expected["functions"])
                self.assertEqual(local["c_sha256"], expected["c_sha256"])
                info = local["certificate"]
                self.assertEqual(info["generator"], "integer_search")
                self.assertEqual(info["solver_queries"], 0)
                self.assertFalse(info["replayed"])
                proof = json.loads(self.output.read_bytes())
                self.assertEqual(proof["unit"], solver["unit"])
                self.assertEqual([(q["question"], set(q)) for q in proof["questions"]],
                                 [(q["question"], set(q)) for q in solver["questions"]])
                again = json.loads(self.call(*args, "--recheck", self.output).stdout)
                self.assertTrue(again["certificate"]["replayed"])
                self.assertEqual(again["certificate"]["sha256"], info["sha256"])
                if target == "native" and subject is None:
                    self.call("run", source, "--proof", self.output)

    def test_untrusted_suggestions_and_search_exhaustion_cannot_publish(self):
        self.output.write_bytes(b"previous")
        for wrong in ({"witness": [255]}, {"witness": [True]}, {"refutation": []}):
            with patch.object(integer_search, "evidence", return_value=wrong):
                self.denied(lambda: self.write(no_z3=True), "certificate_open")
            self.assertEqual(self.output.read_bytes(), b"previous")
        with patch.object(integer_search, "evidence", side_effect=cert.kernel.Unsupported("budget")):
            self.denied(lambda: self.write(no_z3=True), "certificate_open")
        with patch.object(cert, "MAX_WORK", 1):
            self.denied(lambda: self.write(no_z3=True), "certificate_open")
        self.assertEqual(self.output.read_bytes(), b"previous")
        self.assertFalse(list(self.work.glob(".slop-cert-*")))

    def test_local_search_rejects_a_bad_program_without_z3(self):
        self.env["PYTHON"] = self.script("bare", 'exec '+shlex.quote(sys.executable)+' -I -S "$@"')
        self.output.write_bytes(b"previous")
        for text, code in ((builds.INCREMENT.replace("41", "255"), "precondition"),
                           (builds.INCREMENT.replace("= n+1\n", "= n\n"), "postcondition"),
                           (builds.INCREMENT.replace("< 255", "< 256"), "out_of_range"),
                           (builds.INCREMENT.replace("n < 255", "n > 255"), "empty_domain"),
                           ("fn main()->usize ensures out>=0 = 0\n", "vacuous_postcondition"),
                           ((builds.EXAMPLES/"parallel_count.slop").read_text().replace("jobs,10,count", "jobs,11,count"),
                            "postcondition")):
            with self.subTest(expected=code):
                self.source.write_text(text)
                error = self.call("certify", self.source, "--no-z3", "-o", self.output, "--json", status=1)
                self.assertEqual(json.loads(error.stderr)["code"], code, error.stderr[:300])
                self.assertEqual(error.stdout, b"")
                self.assertEqual(self.output.read_bytes(), b"previous")

    def test_local_search_checks_the_file_again_before_replacing_an_old_proof(self):
        self.output.write_bytes(b"prior")
        generate = integer_search.evidence

        def edit(*args, **kwargs):
            if self.source.read_text() == builds.INCREMENT:
                self.source.write_text(builds.INCREMENT + "// edit\n")
            return generate(*args, **kwargs)

        with patch.object(integer_search, "evidence", side_effect=edit):
            self.denied(lambda: certify.certify(self.source, compiler=builds.COMPILER, output=self.output,
                                                no_z3=True), "stale_context")
        self.assertEqual(self.output.read_bytes(), b"prior")

    def test_commands_use_no_compiler_backend_and_allow_moving_the_tree(self):
        self.env["CC"] = self.env["ZIG"] = self.script("forbidden", "touch invoked; exit 83")
        name = builds.EXAMPLES/"service.slop"
        report = json.loads(self.call("certify", name, "-o", self.output, "--json").stdout)
        for file in ("status.slop","service.slop","validated.slop"):
            shutil.copyfile(builds.EXAMPLES/file, self.work/file)
        moved = self.work/"service.slop"
        args = ("certify", moved, "--recheck", self.output)
        self.assertIn(b"0 solver queries", self.call(*args).stdout)
        relocated = json.loads(self.call(*args, "--json").stdout)
        self.assertEqual(relocated["certificate"]["sha256"], report["certificate"]["sha256"])
        self.assertEqual(relocated["modules"][0]["path"], str(moved))
        self.assertFalse((self.work/"invoked").exists())
        before = self.output.read_bytes()
        old = (self.work/"status.slop").read_bytes()
        (self.work/"status.slop").write_bytes(old+b"\n// a changed dependency\n")
        error = json.loads(self.call(*args, "--json", status=1).stderr)
        self.assertEqual(error["code"], "certificate_context")
        self.assertEqual(self.output.read_bytes(), before)
        self.call(*args, "--no-verify", status=2)
        self.call(*args, "--cache-dir", self.work/"cache", status=2)
        self.call(*args, "-o", self.output, status=2)

    def test_library_and_target_are_part_of_the_claim(self):
        result = self.write("validated", library="selected")
        self.assertEqual(len(result["functions"]), 4)
        self.replay("validated", library="selected")
        self.write("payment", library="pay")
        self.denied(lambda: self.replay("payment", library="example"), "certificate_context")
        self.write()
        self.denied(lambda: self.replay(target="wasm32-wasi"), "certificate_context")
        proof = json.loads(self.output.read_bytes())
        for field, value in (("usize_bits",16), ("format","slop-integer-0"), ("library",0)):
            other = deepcopy(proof)
            other["unit"][field] = value
            self.output.write_bytes(cert.packed(other))
            self.denied(self.replay, "certificate_context")

    def test_omissions_changes_and_extra_questions_do_not_replay(self):
        self.write()
        original = json.loads(self.output.read_bytes())

        def invalid(edit):
            doc = deepcopy(original)
            edit(doc["questions"])
            self.output.write_bytes(cert.packed(doc))
            self.denied(self.replay)

        invalid(lambda xs: xs.pop())
        invalid(lambda xs: xs.insert(0, xs[0]))
        invalid(lambda xs: xs.append(xs[0]))
        invalid(lambda xs: xs.reverse())
        invalid(lambda xs: xs[0].update(question="0"*64))
        invalid(lambda xs: xs[0].update(witness=[255]))  # contradicts n < 255
        invalid(lambda xs: xs[0].update(witness=[True]))
        invalid(lambda xs: xs[0].update(witness=[-1]))
        invalid(lambda xs: xs[1].update(witness=[0,1]))  # fails to witness a forbidden result
        invalid(lambda xs: xs[0].update(proved=True))
        invalid(lambda xs: xs[2].update(refutation=[]))
        invalid(lambda xs: xs[2].update(refutation=[[0,0,1]]))
        invalid(lambda xs: xs[2].update(witness=[0,0]))

    def test_a_forged_metadata_match_cannot_supply_a_question_or_a_verdict(self):
        self.write()
        self.source.write_text(builds.INCREMENT.replace("add_one(41)", "add_one(255)"))
        doc = json.loads(self.output.read_bytes())
        doc["unit"]["modules"][0] = sha256(self.source.read_bytes()).hexdigest()
        self.output.write_bytes(cert.packed(doc))
        self.denied(lambda: certify.certify(self.source, compiler=builds.COMPILER, recheck=self.output))
        # Even if a forged producer knows the new question digest, it
        # still needs a valid refutation of a *satisfiable* violation.
        with patch.object(integer_search, "refutation", return_value=[]):
            self.denied(self.write, "certificate_open")

    def test_replacing_a_real_counterexample_with_an_empty_refutation_fails(self):
        # Capture the correct context, hashes and preceding answers, even
        # for the final failing question. Only the evidence is forged.
        self.source.write_text("fn main()->usize ensures out==0 = 1\n")
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source)
        evidence = cert.Evidence()
        self.denied(lambda: verified.prove_unit(command, evidence=evidence), "postcondition")
        self.assertIn("witness", evidence.questions[-1])
        proof = evidence.serialize()
        # A witness of failure can never justify success on replay.
        self.denied(lambda: verified.prove_unit(command, evidence=cert.Evidence(proof)), "postcondition")
        evidence.questions[-1].pop("witness")
        evidence.questions[-1]["refutation"] = []
        forged = cert.Evidence(evidence.serialize())
        self.denied(lambda: verified.prove_unit(command, evidence=forged))

    def test_unsupported_unsound_and_inconclusive_runs_preserve_last_good_file(self):
        self.output.write_bytes(b"previous")
        self.denied(lambda: self.write("parallel_count", target="wasm32-wasi"), "unsupported_target")
        for edit, code in (("add_one(255)", "precondition"), ("add_one(40)", "postcondition")):
            self.source.write_text(builds.INCREMENT.replace("add_one(41)", edit))
            self.denied(lambda: certify.certify(self.source, compiler=builds.COMPILER, output=self.output), code)
        with patch.object(z3.Solver, "check", return_value=z3.unknown):
            self.denied(self.write, "unknown")
        self.assertEqual(self.output.read_bytes(), b"previous")
        self.assertFalse(list(self.work.glob(".slop-cert-*")))

    def test_size_limits_malformed_json_and_wrong_types(self):
        for data in (b"", b"\xff", b"{}", b'{"unit":{}, "questions":{}, "questions":[]}',
                     b'{"unit":{}, "questions":[1.1]}', b'{"unit":NaN, "questions":[]}',
                     b'{"unit":{}, "questions":' + b"["*5000 + b"]"*5000 + b"}",
                     b'{"unit":{}, "questions":[], "verified":true}'):
            with self.subTest(prefix=data[:30]):
                self.denied(lambda: cert.Evidence(data))
        self.output.write_bytes(b" "*(cert.MAX_SIZE+1))
        self.denied(self.replay, "certificate_limit")
        with patch.object(cert, "MAX_QUESTIONS", 2):
            self.denied(self.write, "certificate_limit")

    def test_aliases_and_changes_during_proof_or_replay(self):
        self.output.hardlink_to(self.source)
        self.denied(lambda: certify.certify(self.source, compiler=builds.COMPILER, output=self.output),
                    "source_output")
        self.output.unlink()
        self.output.symlink_to(self.source)
        self.denied(self.write, "certificate_output")
        self.denied(self.replay, "certificate_input")
        self.output.unlink()
        self.write()
        original = self.output.read_bytes()
        raw = self.source.read_bytes()
        real = cert.Evidence.serialize

        def edit(proof):
            self.source.write_bytes(raw+b"\n")
            return real(proof)

        with patch.object(cert.Evidence, "serialize", edit):
            self.denied(lambda: certify.certify(self.source, compiler=builds.COMPILER, output=self.output),
                        "stale_context")
        self.assertEqual(self.output.read_bytes(), original)
        self.assertFalse(list(self.work.glob(".slop-cert-*")))
        finish = cert.Evidence.finish

        def stale(proof):
            self.output.write_bytes(original+b"\n")
            return finish(proof)

        with patch.object(cert.Evidence, "finish", stale):
            self.denied(self.replay, "stale_context")
