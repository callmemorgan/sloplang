"""Use a saved proof as evidence for real native checks, links and executions."""

from hashlib import sha256
import json
import shlex
import subprocess
import sys
import unittest
from unittest.mock import patch

from lab import (certificates, codeproof, integer_search, native_proof, test_policy as policy,
                 test_verified as builds, verified)
from tools import certify


SERVICE = builds.EXAMPLES/"service.slop"
BATCHES = builds.EXAMPLES/"batches.slop"
MIDPOINT = builds.EXAMPLES/"midpoint.slop"


class ProofBuilds(unittest.TestCase):
    call = policy.ProofPolicy.call
    script = builds.VerifiedBuild.script

    def setUp(self):
        builds.VerifiedBuild.setUp(self)
        self.proof = self.work/"source proof"
        self.env["PYTHON"] = self.script("plain", 'exec '+shlex.quote(sys.executable)+' -I -S "$@"')

    def save(self, source=None, **options):
        return certify.certify(source or self.source, output=self.proof, compiler=builds.COMPILER, **options)

    def test_native_check_binds_fresh_evidence_to_the_original_questions(self):
        from lab import native_kernel
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source)
        check = native_kernel.check

        def missing(data, unit, asked):
            return check(data, unit, asked[:-1])

        def changed(data, unit, asked):
            asked[0]["question"] = "0"*64
            return check(data, unit, asked)

        def forged(data, unit, asked):
            doc = json.loads(data)
            doc["questions"][0]["witness"] = [255]
            return check(certificates.packed(doc), unit, asked)

        for edit in (missing, changed, forged):
            with self.subTest(edit=edit.__name__), patch.object(native_kernel, "check", edit):
                with self.assertRaises(verified.Failure) as error:
                    verified.prove_unit(command, evidence=native_kernel.Fresh())
                self.assertEqual(error.exception.fields["code"], "certificate_invalid")

    def test_source_edit_during_native_replay_invalidates_the_checked_unit(self):
        from lab import native_kernel
        self.save(no_z3=True)
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source)
        check = native_kernel.check

        def edit(*args):
            check(*args)
            self.source.write_text(builds.INCREMENT.replace("add_one(41)", "add_one(255)"))

        with patch.object(native_kernel, "check", edit), self.assertRaises(verified.Failure) as error:
            verified.replay_unit(command, self.proof)
        self.assertEqual(error.exception.fields["code"], "stale_context")

    def test_only_an_open_search_can_retry_a_complete_local_proof(self):
        from lab import native_kernel
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source)
        with verified.ProofCache(self.work/"cache", builds.COMPILER) as cache:
            def prove():
                return verified.checked_unit(command, cache, library=False, reader=None, lazy=True)

            with patch.object(native_kernel.Fresh, "record", side_effect=verified.Failure("certificate_open", "limit")), \
                    patch.object(native_kernel, "check", wraps=native_kernel.check) as check:
                _, report, program = prove()
                check.assert_called_once()
                self.assertTrue(program.replaying)
                self.assertTrue(report["certificate"]["replayed"])
                self.assertFalse(list((self.work/"cache").glob("slop-proof-*")))

            refused = verified.Failure("certificate_invalid", "rejected")
            with patch.object(native_kernel, "check", side_effect=refused), patch.object(verified, "build_unit") as retry:
                with self.assertRaises(verified.Failure) as error:
                    prove()
                self.assertIs(error.exception, refused)
                retry.assert_not_called()

    def test_check_build_run_and_source_identity(self):
        for source in (SERVICE, BATCHES, builds.EXAMPLES/"swap.slop", MIDPOINT, builds.EXAMPLES/"balance.slop"):
            original = self.save(source)
            args = (source, "--proof", self.proof, "--json")
            check = json.loads(self.call("check", *args).stdout)
            self.assertEqual(check["functions"], original["functions"])
            self.assertNotIn("solver", check)
            info = check["certificate"]
            self.assertEqual(info["path"], str(self.proof))
            self.assertTrue(info["replayed"])
            self.assertEqual((info["solver_queries"], info["sha256"]),
                             (0, sha256(self.proof.read_bytes()).hexdigest()))
            build = json.loads(self.call("build", *args, "-o", self.output).stdout)
            self.assertEqual(build.pop("executable_sha256"), sha256(self.output.read_bytes()).hexdigest())
            linked = build.pop("executable_proof", None)
            self.assertEqual(linked is not None, source != BATCHES and native_proof.supported(check["usize_bits"]))
            self.assertEqual(build, check)
            self.assertEqual(subprocess.check_output([self.output], timeout=5), b"")
            run = self.call("run", *args)
            self.assertEqual((run.stdout, run.stderr), (b"", b""))
        text = self.call("check", source, "--proof", self.proof).stdout
        self.assertIn(b"Replayed ", text)

    def test_builds_can_generate_and_replay_their_own_certificate(self):
        for source in (self.source, builds.EXAMPLES/"lower_bound.slop"):
            reference = self.save(source, no_z3=True)
            self.proof.unlink()
            args = (source, "--verify", "--no-z3", "--json")
            check = json.loads(self.call("check", *args).stdout)
            self.assertEqual(check["functions"], reference["functions"])
            self.assertNotIn("solver", check)
            self.assertEqual(check["certificate"], dict(reference["certificate"], replayed=True))
            build = json.loads(self.call("build", *args, "-o", self.output).stdout)
            self.assertEqual(build.pop("executable_sha256"), sha256(self.output.read_bytes()).hexdigest())
            linked = build.pop("executable_proof", None)
            self.assertEqual(build, check)
            if source == self.source and native_proof.supported(check["usize_bits"]):
                self.assertEqual(linked["exit_status"], 0)
                again = self.call("check", *args, "--recheck", self.output)
                self.assertEqual(json.loads(again.stdout)["executable_proof"], linked)
            self.assertEqual(self.call("run", *args, "--", "--no-verify").stdout, b"")
            self.assertFalse(self.proof.exists())
        self.assertIn(b"Generated and replayed ", self.call("check", self.source, "--no-z3").stdout)

    def test_local_build_checks_the_serialized_steps_and_source_identity(self):
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source)
        self.save(no_z3=True)
        invalid = json.loads(self.proof.read_bytes())
        invalid["questions"].pop()
        with patch.object(certificates.Evidence, "serialize", return_value=certificates.packed(invalid)):
            with self.assertRaises(verified.Failure) as bad:
                verified.build_unit(command, no_z3=True)
        self.assertEqual(bad.exception.fields["code"], "certificate_invalid")
        self.output.write_bytes(b"prior")
        self.env["CC"] = self.script("stale", "cc \"$@\"\necho >> 'my main.slop'")
        fail = self.call("build", self.source, "--hosted", "--no-z3", "--json", "-o", self.output, status=1)
        self.assertEqual(json.loads(fail.stderr)["code"], "stale_context")
        self.assertEqual(self.output.read_bytes(), b"prior")

    def test_generated_code_has_to_match_both_checks_of_the_source(self):
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source)
        native = verified.native
        attempts = 0

        def changed(args):
            nonlocal attempts
            result = native(args)
            if "--proof-unit" in args:
                attempts += 1
                if attempts == 2:
                    result["candidate_c"] += "\n"
            return result

        with patch.object(verified, "native", side_effect=changed):
            with self.assertRaises(verified.Failure) as stale:
                verified.build_unit(command, no_z3=True)
        self.assertEqual(attempts, 2)
        self.assertEqual(stale.exception.fields["code"], "stale_context")

    def test_no_solver_build_fails_closed_before_linking(self):
        self.output.write_bytes(b"previous")
        self.env["CC"] = self.env["ZIG"] = self.script("forbidden", "touch invoked; exit 83")
        for text, code in ((builds.INCREMENT.replace("41", "255"), "precondition"),
                           ((builds.EXAMPLES/"divide_or.slop").read_text().replace("d==0 ||", "", 2), "zero_divisor")):
            self.source.write_text(text)
            for command in (("run",), ("build", "-o", self.output), ("wasm", "-o", self.output)):
                failure = self.call(*command, self.source, "--no-z3", "--json", status=1)
                self.assertEqual(json.loads(failure.stderr)["code"], code)
                self.assertEqual(failure.stdout, b"")
        self.assertFalse((self.work/"invoked").exists())
        self.assertEqual(self.output.read_bytes(), b"previous")
        self.env["PYTHON"] = "/missing"
        failed = self.call("check", self.source, "--no-z3", "--json", status=2)
        message = json.loads(failed.stderr)
        self.assertEqual(message["code"], "proof_dependencies")
        self.assertNotIn("Z3", message["message"])

    def test_local_proof_policy_is_explicit_in_suites_and_builds(self):
        failed = self.call("run", self.source, "--json", "--", "--no-z3", status=2)
        message = json.loads(failed.stderr)
        self.assertEqual(message["code"], "proof_dependencies")
        self.assertIn("--no-z3", message["message"])
        for command in (("test", "--list"), ("check", self.source), ("wasm", self.source)):
            for flag in ("--no-z3", "--no-verify"):
                for left, right in (("--no-z3", flag), (flag, "--no-z3")):
                    self.call(*command, left, right, status=2)
        for command in (("check", self.source), ("wasm", self.source), ("lib", SERVICE, "--export", "selected")):
            dest = () if command[0] != "lib" else ("-o", self.output)
            self.call(*command, *dest, "--no-z3", "--proof", self.proof, status=2)
            self.call(*command, *dest, "--proof", self.proof, "--no-z3", status=2)
        self.call("check", self.source, "--cache-dir", self.work/"cache", "--no-z3", status=2)
        suite = self.work/"suite.tsv"
        suite.write_text(f"sample\t{self.source.name}\t\t\t\t0\n")
        opts = ("test", "--no-z3", "--verify", "--suite", suite)
        self.assertIn(b"1/1 passed", self.call(*opts).stdout)
        self.source.write_text(policy.BAD)
        fail = self.call(*opts, status=2)
        self.assertIn(b"postcondition", fail.stdout + fail.stderr)
        self.call(*opts, "--built", self.work, status=2)

    def test_invalid_or_stale_proof_stops_before_any_link_or_run(self):
        self.save()
        self.env["CC"] = self.script("forbidden", "touch invoked; exit 83")
        self.output.write_bytes(b"prior")
        proof = self.proof.read_bytes()
        missing = json.loads(proof)
        missing["questions"].pop()
        for data, code in ((b"{}", "certificate_invalid"), (certificates.packed(missing), "certificate_invalid"),
                           (proof, "certificate_context")):
            self.proof.write_bytes(data)
            if data == proof:
                self.source.write_text(builds.INCREMENT.replace("add_one(41)", "add_one(255)"))
            for args in (("check",), ("build", "-o", self.output), ("run",)):
                failed = self.call(*args, self.source, "--proof", self.proof, "--json", status=1)
                self.assertEqual(json.loads(failed.stderr)["code"], code)
                self.assertFalse(failed.stdout)
        self.assertEqual(self.output.read_bytes(), b"prior")
        self.assertFalse((self.work/"invoked").exists())

    def test_modes_aliases_and_program_arguments(self):
        self.save()
        saved = self.proof.read_bytes()
        self.output.hardlink_to(self.proof)
        args = (self.source, "--proof", self.proof)
        for output in (self.proof, self.output):
            self.call("build", *args, "-o", output, status=2)
        self.assertEqual(self.proof.read_bytes(), saved)
        for flag in (("--no-verify",), ("--cache-dir", self.work/"cache"), ("--proof", self.proof),
                     ("--proof",), ("--cache-stats",)):
            self.call("check", *args, *flag, status=2)
        self.call("run", *args, "--", "--proof", "missing", "--no-verify")
        self.env["PYTHON"] = "/no-python"
        result = self.call("check", *args, "--json", status=2)
        message = json.loads(result.stderr)
        self.assertEqual(message["code"], "proof_dependencies")
        self.assertNotIn("Z3", message["message"])

    def test_wrong_target_and_required_code_proof_cannot_downgrade(self):
        self.env["CC"] = self.script("forbidden", "touch invoked; exit 83")
        def denied(source, code):
            result = self.call("build", source, "--proof", self.proof, "--require-code-proof",
                               "--json", "-o", self.output, status=1)
            self.assertEqual(json.loads(result.stderr)["code"], code)
        self.save(target="wasm32-wasi")
        denied(self.source, "certificate_context")
        self.save(BATCHES)
        denied(BATCHES, "code_profile")
        self.assertFalse(self.output.exists())
        self.assertFalse((self.work/"invoked").exists())

    def test_changed_proof_during_link_blocks_publication(self):
        self.save()
        self.output.write_bytes(b"previous")
        self.env["CC"] = self.script("stale", """cc "$@"
printf '\\n' >> 'source proof'
""")
        result = self.call("build", self.source, "--proof", self.proof, "--json", "--hosted",
                           "-o", self.output, status=1)
        self.assertEqual(json.loads(result.stderr)["code"], "stale_context")
        self.assertEqual(self.output.read_bytes(), b"previous")

    def exit_result(self, program):
        if native_proof.supported(program.data["usize_bits"]):
            return native_proof.select(program)
        # The source-level exit proof also works on targets without an ELF checker.
        self.assertIsNone(native_proof.select(program))
        spec = codeproof.profile(program, required=True)
        return spec.status, spec.exit_check

    def test_certified_exit_matches_normal_profile_including_ambiguous_contracts(self):
        cases = (("out==231", 231, 231), ("out==0 || out==256", 256, 0), ("out%256==13", 269, 13),
                 ("out==(42+5)*3", 141, 141), ("out==usize.max", "usize_max()", 255), ("out/2==257", 514, None),
                 ("out==900+19 || out==900+23", 919, None), ("out<2", 1, None))
        for contract, result, status in cases:
            with self.subTest(contract=contract):
                self.source.write_text(f"fn main()->usize ensures {contract} = {result}\n")
                command = verified.command_for(builds.COMPILER, builds.ROOT, self.source)
                evidence = certificates.Evidence()
                _, _, original = verified.prove_unit(command, evidence=evidence)
                source_proof = evidence.serialize()
                expected = self.exit_result(original)
                self.assertEqual(source_proof, evidence.serialize())
                _, _, replay = verified.prove_unit(command, evidence=certificates.Evidence(source_proof))
                self.assertEqual(self.exit_result(replay), expected)
                if status is None:
                    self.assertEqual(expected, (result % 256, "body"))
                else:
                    self.assertEqual(expected, (status, "unique_contract"))

    def test_replay_rechecks_a_native_exit_and_rejects_a_changed_binary_before_running(self):
        self.source.write_text("fn main()->usize ensures out==59367 = 59367\n")
        saved = self.save()
        args = (self.source, "--proof", self.proof)
        if not native_proof.supported(saved["usize_bits"]):
            denied = self.call("build", *args, "--require-code-proof", "-o", self.output, "--json", status=1)
            self.assertEqual(json.loads(denied.stderr)["code"], "code_profile")
            self.assertFalse(self.output.exists())
            return
        result = self.call("build", *args, "--require-code-proof", "-o", self.output, "--json")
        code = json.loads(result.stdout)["executable_proof"]
        self.assertEqual(code["exit_status"], 231)
        self.call("run", *args, status=231)
        self.env["CC"] = self.script("forbidden", "touch invoked; exit 83")
        check = self.call("check", *args, "--recheck", self.output, "--json")
        self.assertEqual(json.loads(check.stdout)["executable_proof"], code)
        self.assertFalse((self.work/"invoked").exists())
        old = self.output.read_bytes()
        (self.work/"wrong").write_bytes(old)
        self.source.write_text("fn main()->usize ensures out==27 = 27\n")
        self.save()
        self.env["CC"] = self.script("wrong link", 'for last do :; done\ncp wrong "$last"\nchmod +x "$last"')
        for head in (("check", "--recheck", self.output), ("run",), ("build", "-o", self.output)):
            issue = self.call(*head, *args, "--json", status=1)
            error = json.loads(issue.stderr)
            self.assertEqual((error["code"], error["expected"], error["outcome"]["status"]),
                             ("code_mismatch", 27, 231))
        self.assertEqual(self.output.read_bytes(), old)

    def test_an_invalid_arithmetic_derivation_never_authorizes_an_exit(self):
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source)
        self.source.write_text("fn main()->usize ensures out==37 = 37\n")
        self.save()
        evidence = certificates.Evidence(self.proof.read_bytes())
        program = verified.prove_unit(command, evidence=evidence)[2]
        with patch.object(integer_search, "refutation", return_value=[]), self.assertRaises(verified.Failure) as issue:
            self.exit_result(program)
        self.assertEqual(issue.exception.fields["code"], "code_unknown")
