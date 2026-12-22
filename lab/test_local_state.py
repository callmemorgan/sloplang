"""Internal mutation can be proved behind a closed, scalar interface."""

import json
import shutil
import subprocess
import unittest

from lab import codeproof, native_proof, test_policy as policy, test_verified as builds, verified
from tools import certify, library, wasm


AFTER = builds.EXAMPLES / "after_transfer.slop"
NAME = "after_transfer"
BALANCE = builds.EXAMPLES / "balance.slop"
SWAP = builds.EXAMPLES / "swap.slop"
CLOSED = """fn bump(mut n:usize)->Unit !{state} requires n<usize.max ensures n==old(n)+1 = { n=n+1 }
fn main()->usize !{state} ensures out==259 = {
 let mut a=258
 bump(mut a)
 a
}
"""


class LocalState(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp
    script = builds.VerifiedBuild.script
    call = policy.ProofPolicy.call

    def unit(self, source):
        return verified.prove_unit(verified.command_for(builds.COMPILER, builds.ROOT, source))[2]

    def test_state_can_be_local_to_a_scalar_boundary(self):
        unit = self.unit(AFTER)
        spec = codeproof.profile(unit, [NAME], required=True)
        self.assertEqual((spec.status, spec.signature(NAME)), (0, ((32, 32, 32, 32), (32,))))
        self.assertEqual(spec.exports[NAME].effects, ["state"])
        self.assertTrue(codeproof.local_computation(unit, spec.exports[NAME]))
        transfer = next(f for f in unit.functions.values() if f.name=="transfer")
        self.assertFalse(codeproof.local_computation(unit, transfer))
        self.source.write_text(CLOSED)
        self.assertEqual(codeproof.exit_status(self.unit(self.source)), 3)

    def test_a_writable_interface_is_never_treated_as_local(self):
        self.source.write_text("""pub fn change(mut balance:u32)->Unit !{state}
 ensures balance==0 = { balance=0 }
pub fn first(in xs:[u32])->u32
 ensures out==(if xs.len==0 then 0 else xs[0])
= if xs.len==0 then 0 else xs[0]
fn main()->Unit = ()
""")
        unit = self.unit(self.source)
        for name in ("change", "first"):
            for profile in (codeproof.profile, codeproof.library_profile):
                with self.assertRaises(verified.Failure) as caught:
                    profile(unit, [name])
                self.assertEqual(caught.exception.fields["code"], "code_export")

    def test_earlier_operand_retains_its_value_across_a_write(self):
        self.source.write_text("""fn next(mut at:usize)->usize requires at<9 ensures out==old(at) && at==old(at)+1
= { let before=at
 at=at+1
 before }
fn main()->usize ensures out==22 = { let mut at=2
 at*10+next(mut at) }
""")
        self.assertEqual(codeproof.exit_status(self.unit(self.source)), 22)
        self.source.write_text(self.source.read_text().replace("out==22", "out==32"))
        with self.assertRaises(verified.Failure) as caught:
            self.unit(self.source)
        self.assertEqual(caught.exception.fields["code"], "postcondition")

    def test_other_effects_arrays_and_control_flow_are_still_outside_the_profile(self):
        for name in ("echo", "hello", "countdown", "batches", "parity", "lower_bound"):
            with self.subTest(program=name):
                unit = self.unit(builds.EXAMPLES / (name+".slop"))
                self.assertIsNone(codeproof.profile(unit))
                with self.assertRaises(verified.Failure) as failure:
                    codeproof.profile(unit, required=True)
                self.assertEqual(failure.exception.fields["code"], "code_profile")
        # One stateful helper with an output also excludes its caller.
        self.source.write_text("""fn reset(mut n:usize)->Unit !{io,state} ensures n==0 ensures stdout=="x" = {
 n=0
 print_bytes("x")
}
fn main()->Unit !{io,state} ensures stdout=="x" = {
 let mut a=1
 reset(mut a)
}
""")
        self.assertIsNone(codeproof.profile(self.unit(self.source)))

    def test_wrong_mutation_or_alias_stops_before_the_backend(self):
        shutil.copyfile(AFTER.with_name("accounts.slop"), self.work/"accounts.slop")
        self.output.write_bytes(b"old executable")
        self.env["CC"] = self.env["ZIG"] = self.script("forbidden", "touch invoked; exit 81")
        for before, after, error in (("mut b,amount", "mut a,amount", "loan_conflict"),
                                     ("amount<=a", "amount<a", "postcondition"),
                                     ("amount<=a", "amount<=a || true", "precondition")):
            self.source.write_text(AFTER.read_text().replace(before, after))
            for target in ("build", "wasm"):
                with self.subTest(change=after, target=target):
                    result = self.call(target, self.source, "--json", "--require-code-proof",
                                       "-o", self.output, status=1)
                    self.assertEqual(json.loads(result.stderr)["code"], error)
                    self.assertFalse((self.work/"invoked").exists())
                    self.assertEqual(self.output.read_bytes(), b"old executable")

    @unittest.skipUnless(native_proof.supported(64), "native commands require Linux x86-64")
    def test_real_native_commands_and_a_wrong_status(self):
        self.source.write_text(CLOSED)
        for cc in ("cc", "clang"):
            if not shutil.which(cc):
                continue
            self.env["CC"] = cc
            for program, status in ((BALANCE, 0), (SWAP, 0), (self.source, 3)):
                with self.subTest(cc=cc, program=program.name):
                    build = self.call("build", program, "--json", "-o", self.output)
                    report = json.loads(build.stdout)
                    self.assertEqual(report["effects"], ["state"])
                    self.assertEqual(report["executable_proof"]["exit_status"], status)
                    self.assertEqual(subprocess.run([self.output], timeout=5).returncode, status)
                    again = self.call("check", program, "--recheck", self.output, "--json")
                    self.assertEqual(json.loads(again.stdout)["executable_proof"], report["executable_proof"])
            failure = self.call("check", BALANCE, "--recheck", self.output, "--json", status=1)
            issue = json.loads(failure.stderr)
            self.assertEqual((issue["code"], issue["outcome"]["status"], issue["expected"]),
                             ("code_mismatch", 3, 0))
        standard = self.call("build", BALANCE, "--json", "--hosted", "-o", self.output)
        self.assertNotIn("executable_proof", json.loads(standard.stdout))

    def check_export(self, recheck, **options):
        target = "wasm" if options.get("target") == wasm.TARGET else "native"
        supplied = AFTER.with_name(f"{NAME}-{target}.proof")
        ordinary = recheck(AFTER, None)
        replayed = recheck(AFTER, supplied)
        linked = replayed["executable_proof"]
        self.assertEqual(linked["functions"], ordinary["executable_proof"]["functions"])
        self.assertEqual(linked["checker"], "integer_kernel")
        self.assertEqual(replayed["certificate"]["solver_queries"], 0)
        fn = next(row for row in linked["functions"] if row["name"] == NAME)
        self.assertEqual(fn["parameter_types"], ["u32", "u32", "u32", "Bool"])
        # Both versions satisfy their own source contract. They disagree
        # only when a positive transfer empties the debit account.
        shutil.copyfile(AFTER.with_name("accounts.slop"), self.work/"accounts.slop")
        strict = AFTER.read_text().replace("amount<=src", "amount<src").replace("amount<=a", "amount<a")
        self.source.write_text(strict)
        saved = self.work / "strict.proof"
        certify.certify(self.source, compiler=builds.COMPILER, output=saved, **options)
        for proof in (None, saved):
            with self.assertRaises(verified.Failure) as caught:
                recheck(self.source, proof)
            issue = caught.exception.fields
            self.assertEqual((issue["code"], issue["function"]), ("code_mismatch", NAME))
            a, b, n, select = issue["abi_inputs"]
            self.assertTrue(a == n and n > 0 and b+n < 1<<32)
            self.assertEqual(issue["outcome"]["out"], b+n if select else 0)
            self.assertNotEqual(issue["outcome"]["out"], b if select else a)

    @unittest.skipUnless(native_proof.supported(64), "native exports require Linux x86-64")
    def test_linked_library_with_local_mutation(self):
        def recheck(source, proof):
            return library.build(source, [NAME], compiler=builds.COMPILER, recheck=self.output, proof=proof)

        for cc in ("cc", "clang"):
            if shutil.which(cc):
                with self.subTest(cc=cc):
                    library.build(AFTER, [NAME], cc=cc, compiler=builds.COMPILER, output=self.output)
                    self.check_export(recheck, library=NAME)

    @unittest.skipUnless(policy.ZIG, "Zig required for linked WebAssembly")
    def test_linked_wasm_with_local_mutation(self):
        opts = dict(root=None, compiler=builds.COMPILER, zig=policy.ZIG)

        def recheck(source, proof):
            return wasm.build(source, None, exports=[NAME], recheck=self.output, proof=proof, **opts)

        proof = self.work/"command.proof"
        for entry in (SWAP, BALANCE):
            certify.certify(entry, compiler=builds.COMPILER, output=proof, target=wasm.TARGET)
            report = wasm.build(entry, self.output, proof=proof, require_code=True, **opts)
            self.assertEqual(report["executable_proof"]["exit_status"], 0)
        wasm.build(AFTER, self.output, exports=[NAME], **opts)
        self.check_export(recheck, target=wasm.TARGET)
