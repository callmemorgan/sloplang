"""Closed commands with several exit bytes permitted by their contracts."""

from hashlib import sha256
import json
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

from lab import (codeproof, exact_result, integer_kernel, native_proof,
                 test_linked_proof as linked, test_policy as policy, test_verified as builds, verified)
from tools import certify


CHOICE = """fn choose(n:usize)->usize ensures out<=2 = if n>=500 then 2 else 1
fn main()->usize ensures out<=2 = choose(500)
"""
LOCAL = """fn step(mut n:usize)->usize !{state} requires n<=99 ensures n==old(n)+1 ensures out<=99 = {
  let before=n
  n=n+1
  before
}
fn main()->usize !{state} ensures out<=200 = {
  let mut n=15
  let a=step(mut n)
  n+a
}
"""
RESULT = """use status.{parse_status,is_server_error}
fn classify(code:u32)->usize !{} ensures out<=2 = match parse_status(code) {
  Ok(s)=>if is_server_error(s) then 1 else 0, Err(raw)=>2
}
fn main()->usize ensures out<=2 = classify(503)
"""
OPTION = """type Option[T] = None | Some(T)
fn find(x:u8)->Option[u8] = if x==10 then None else Some(x)
fn main()->usize ensures out<3 = match find(10) { None=>2, Some(n)=>if n==10 then 1 else 0 }
"""
EARLY = """fn choose(n:usize)->usize requires n>0 ensures out<20 = 10/n
fn main()->usize ensures out<20 = if true then 2 else choose(0)
"""


class ClosedResults(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp

    def programs(self, source):
        self.source.write_text(source)
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source, target="wasm32-wasi")
        for local in (True, False):
            yield verified.build_unit(command, no_z3=local)[2]

    def test_contract_or_checked_body_selects_the_byte_on_both_proof_paths(self):
        shutil.copy(builds.EXAMPLES/"status.slop", self.work)
        for source, byte, method in (
                ("fn main()->Unit = ()", 0, "unit"),
                ("fn main()->usize ensures out==1 || out==257 = 257", 1, "unique_contract"),
                ("fn main()->usize ensures out<3 = 1", 1, "body"),
                ("fn main()->usize ensures all(0,out,|i| i<17) = 9", 9, "body"),
                ("fn main()->usize ensures all(0,out,|i| i<257) && out>=257 = 257", 1, "unique_contract"),
                ("fn main()->usize ensures out>0 = usize_max()", 255, "body"),
                ("fn main()->usize ensures out<=42 = usize_max() +% 43", 42, "body"),
                (LOCAL, 31, "body"), (RESULT, 1, "body"), (OPTION, 2, "body"), (EARLY, 2, "body")):
            with self.subTest(source=source):
                for program in self.programs(source):
                    spec = codeproof.profile(program, required=True)
                    self.assertEqual((spec.status, spec.exit_check), (byte, method))
                    self.assertEqual(codeproof.profile(program), spec)

    def test_source_only_commands_have_no_usable_exit_byte(self):
        for name in ("echo", "parity", "countdown"):
            command = verified.command_for(builds.COMPILER, builds.ROOT, builds.EXAMPLES/(name+".slop"))
            program = verified.build_unit(command, no_z3=True)[2]
            self.assertIsNone(codeproof.exit_status(program))
            self.assertIsNone(codeproof.profile(program))

    def test_only_the_source_checker_can_supply_a_missing_equation(self):
        for program in self.programs(CHOICE):
            other = next(n for n in program.functions if n != "main")
            program.bodies.pop(other)
            for strict in (False, True):
                with self.assertRaises(verified.Failure) as error:
                    codeproof.profile(program, required=strict)
                self.assertEqual(error.exception.fields["code"], "code_result")

    def test_failed_evaluation_and_invented_answers_cannot_authorize_code(self):
        for program in self.programs(LOCAL):
            with patch.object(integer_kernel, "MAX_NODES", 1), self.assertRaises(verified.Failure):
                exact_result.command_status(program)
            # Simplification only proposes a result. The checker must
            # compare it with the original integer expression.
            with patch.object(program.ops, "simplify", return_value=program.ops.IntVal(9)):
                with self.assertRaises(verified.Failure) as error:
                    exact_result.command_status(program)
                self.assertEqual(error.exception.fields["code"], "code_result")

    def test_no_equation_is_needed_when_the_contract_fixes_the_byte(self):
        for program in self.programs("fn main()->usize ensures out==2 || out==258 = 258"):
            program.bodies.clear()
            spec = codeproof.profile(program)
            self.assertEqual((spec.status, spec.exit_check), (2, "unique_contract"))


class CommandBuilds(unittest.TestCase):
    setUp = linked.LinkedEvidence.setUp
    call = policy.ProofPolicy.call
    script = builds.VerifiedBuild.script

    def require_native(self):
        if (not native_proof.supported(64) or
                json.loads(self.call("check", self.source, "--no-z3", "--json").stdout)["usize_bits"] != 64):
            self.skipTest("64-bit compiler on Linux x86-64 required")

    def exercise(self, native):
        command, check = ("build", "check") if native else ("wasm", "wasm")
        target = "native" if native else "wasm32-wasi"
        self.source.write_text(CHOICE)
        report = json.loads(self.call(command, self.source, "--json", "--no-z3", "-o", self.output).stdout)
        original = self.output.read_bytes()
        self.assertEqual(sha256(original).hexdigest(), report["executable_sha256"])
        proof = report["executable_proof"]
        self.assertEqual((proof["exit_check"], proof["exit_status"]), ("body", 2))
        if native:
            self.assertEqual(subprocess.run([self.output], timeout=10).returncode, 2)
        self.env["CC"] = self.env["ZIG"] = self.script("forbidden", "touch invoked; exit 81")
        args = (check, self.source, "--json", "--recheck", self.output)
        certify.certify(self.source, target=target, compiler=builds.COMPILER, no_z3=True, output=self.proof)
        rechecked = json.loads(self.call(*args, "--proof", self.proof).stdout)
        self.assertEqual(rechecked["executable_proof"], proof)
        # The helper's contract and the caller are unchanged. A fresh
        # certificate justifies the new source, never the old exit.
        self.source.write_text(CHOICE.replace("n>=500", "n>=501"))
        certify.certify(self.source, target=target, compiler=builds.COMPILER, no_z3=True, output=self.proof)
        for mode in (("--no-z3",), ("--proof", self.proof), ()):
            env = self.env if mode else dict(self.env, PYTHON=sys.executable)
            with patch.object(self, "env", env):
                issue = json.loads(self.call(*args, *mode, status=1).stderr)
            self.assertEqual(issue["code"], "code_mismatch", issue)
            self.assertEqual((issue["witness"], issue["outcome"]["status"]), ("executable", 2))
        self.assertFalse((self.work/"invoked").exists())
        self.assertEqual(self.output.read_bytes(), original)

    def test_recheck_native_body_with_a_fresh_certificate_and_no_c_compiler(self):
        self.require_native()
        self.exercise(True)

    @unittest.skipUnless(policy.ZIG, "Zig required")
    def test_recheck_wasm_body_with_a_fresh_certificate_and_no_linker(self):
        self.env["ZIG"] = policy.ZIG
        self.exercise(False)

    @unittest.skipUnless(policy.ZIG, "Zig required")
    def test_wasm_rechecks_both_a_command_and_its_export_when_both_contracts_are_open(self):
        self.env["ZIG"] = policy.ZIG
        source = """pub fn pick(n:u32)->usize ensures out<=1 = if n==9 then 1 else 0
fn main()->usize ensures out<=1 = pick(0)
"""
        self.source.write_text(source)
        args = ("wasm", self.source, "--no-z3", "--export", "pick", "--json")
        report = json.loads(self.call(*args, "-o", self.output).stdout)["executable_proof"]
        self.assertEqual((report["exit_check"], report["exit_status"]), ("body", 0))
        self.assertEqual(report["functions"][-1]["result_check"], "body")
        for changed, fn in ((source.replace("pick(0)", "pick(9)"), "_start"),
                            (source.replace("n==9", "n==10"), "pick")):
            self.source.write_text(changed)
            error = json.loads(self.call(*args, "--recheck", self.output, status=1).stderr)
            self.assertEqual((error["code"], error["function"]), ("code_mismatch", fn))

    def test_cached_verdict_cannot_stand_in_for_an_equation(self):
        self.require_native()
        self.env["PYTHON"] = sys.executable
        args = ("--cache-dir", self.work/"cache", "--cache-stats", "--json")
        for code, status in ((CHOICE, 2), (CHOICE, 2), (CHOICE.replace("n>=500", "n>=501"), 1)):
            self.source.write_text(code)
            built = self.call("build", self.source, *args, "-o", self.output)
            stats = json.loads(built.stderr)
            if stats["cache"] in ("hit", "partial"):
                self.assertGreater(stats["reused"], 0)
                self.assertEqual(stats["exit_rechecked"], stats["reused"])
            proof = json.loads(built.stdout)["executable_proof"]
            self.assertEqual((proof["exit_status"], proof["exit_check"]), (status, "body"))
            self.assertEqual(subprocess.run([self.output], timeout=5).returncode, status)
        checked = self.call("check", self.source, *args)
        self.assertNotIn("exit_rechecked", json.loads(checked.stderr))
        self.assertNotIn("executable_proof", json.loads(checked.stdout))

    def test_a_wrong_link_cannot_run_or_replace_a_previous_executable(self):
        self.require_native()
        self.source.write_text(CHOICE)
        self.call("build", self.source, "--no-z3", "-o", self.output)
        previous = self.output.read_bytes()
        (self.work/"wrong").write_bytes(previous)
        self.source.write_text(CHOICE.replace("n>=500", "n>=501"))
        self.env["CC"] = self.script("wrong answer", 'for last do :; done\ncp wrong "$last"; chmod +x "$last"')
        for command in (("build", "-o", self.output), ("run", "--require-code-proof")):
            refused = self.call(*command, self.source, "--no-z3", "--json", status=1)
            error = json.loads(refused.stderr)
            self.assertEqual((error["code"], error["expected"], error["outcome"]["status"]),
                             ("code_mismatch", 1, 2))
            self.assertEqual(self.output.read_bytes(), previous)

    def test_different_source_values_with_the_same_byte_can_share_a_binary(self):
        self.require_native()
        source = "fn main()->usize ensures out<=500 = "
        self.source.write_text(source+"257")
        self.call("build", self.source, "--no-z3", "--require-code-proof", "-o", self.output)
        self.source.write_text(source+"1")
        result = self.call("check", self.source, "--no-z3", "--recheck", self.output, "--json")
        proof = json.loads(result.stdout)["executable_proof"]
        self.assertEqual((proof["exit_status"], proof["exit_check"]), (1, "body"))
        hosted = self.call("build", self.source, "--no-z3", "--hosted", "--json", "-o", self.output)
        self.assertNotIn("executable_proof", json.loads(hosted.stdout))
