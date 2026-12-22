"""Use a saved proof as evidence for real native checks, links and executions."""

from hashlib import sha256
import json
import shlex
import subprocess
import sys
import unittest
from unittest.mock import patch

from lab import certificates, integer_search, native_proof, test_policy as policy, test_verified as builds, verified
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
            self.assertEqual(linked is not None, source in (SERVICE, MIDPOINT) and native_proof.supported(64))
            self.assertEqual(build, check)
            self.assertEqual(subprocess.check_output([self.output], timeout=5), b"")
            run = self.call("run", *args)
            self.assertEqual((run.stdout, run.stderr), (b"", b""))
        text = self.call("check", source, "--proof", self.proof).stdout
        self.assertIn(b"Replayed ", text)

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

    def test_certified_exit_matches_normal_profile_including_ambiguous_contracts(self):
        if not native_proof.supported(64):
            self.skipTest("Linux x86-64 required")
        cases = (("out==231", 231, 231), ("out==0 || out==256", 256, 0), ("out%256==13", 269, 13),
                 ("out==(42+5)*3", 141, 141), ("out==usize.max", 2**64-1, 255), ("out/2==257", 514, None),
                 ("out==900+19 || out==900+23", 919, None), ("out<2", 1, None))
        for contract, result, status in cases:
            with self.subTest(contract=contract):
                self.source.write_text(f"fn main()->usize ensures {contract} = {result}\n")
                command = verified.command_for(builds.COMPILER, builds.ROOT, self.source)
                evidence = certificates.Evidence()
                _, _, original = verified.prove_unit(command, evidence=evidence)
                source_proof = evidence.serialize()
                expected = native_proof.select(original)
                self.assertEqual(source_proof, evidence.serialize())
                _, _, replay = verified.prove_unit(command, evidence=certificates.Evidence(source_proof))
                self.assertEqual(native_proof.select(replay), expected)
                self.assertEqual(expected, status)

    @unittest.skipUnless(native_proof.supported(64), "Linux x86-64 required")
    def test_replay_rechecks_a_native_exit_and_rejects_a_changed_binary_before_running(self):
        self.source.write_text("fn main()->usize ensures out==59367 = 59367\n")
        self.save()
        args = (self.source, "--proof", self.proof)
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

    @unittest.skipUnless(native_proof.supported(64), "Linux x86-64 required")
    def test_an_invalid_arithmetic_derivation_never_authorizes_an_exit(self):
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source)
        self.source.write_text("fn main()->usize ensures out==37 = 37\n")
        self.save()
        evidence = certificates.Evidence(self.proof.read_bytes())
        program = verified.prove_unit(command, evidence=evidence)[2]
        with patch.object(integer_search, "refutation", return_value=[]), self.assertRaises(verified.Failure) as issue:
            native_proof.select(program)
        self.assertEqual(issue.exception.fields["code"], "code_unknown")
