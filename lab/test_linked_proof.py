"""Check a freshly linked export using a source certificate, without Z3."""

import json
import shlex
import shutil
import sys
import unittest
from unittest.mock import patch

from lab import codeproof, integer_search, native_proof, test_byte_contracts as binary
from lab import test_library as native, test_policy as policy, test_verified as builds
from lab import test_wasm_proof as fixtures, verified, wasm_proof
from tools import certify, wasm


WASM = ("wasm", fixtures.SERVICE, "--proof", fixtures.SERVICE.with_suffix(".proof"), "--export", "selected")
LIB = ("lib", native.STATUS, "--proof", native.STATUS.with_suffix(".proof"), "--export", "selected")
NATIVE = native_proof.supported(64)


class LinkedEvidence(unittest.TestCase):
    call = policy.ProofPolicy.call
    script = builds.VerifiedBuild.script

    def setUp(self):
        builds.VerifiedBuild.setUp(self)
        self.env["PYTHON"] = self.script("bare", "exec "+shlex.quote(sys.executable)+' -I -S "$@"')
        self.proof = self.work/"proof file"

    def check(self, *args):
        success = self.call(*args, "--json", timeout=180)
        report = json.loads(success.stdout)
        self.assertTrue(report["certificate"]["replayed"])
        self.assertEqual(report["certificate"]["solver_queries"], 0)
        linked = report["executable_proof"]
        self.assertEqual(linked["checker"], "integer_kernel")
        self.assertNotIn("solver", linked)
        return linked

    def error(self, *args, expected):
        failure = self.call(*args, "--json", status=1)
        self.assertFalse(failure.stdout)
        error = json.loads(failure.stderr)
        self.assertEqual(error["code"], expected, error)
        return error

    def test_recheck_never_executes_or_links_the_module(self):
        self.env["ZIG"] = self.script("forbidden", "touch invoked; exit 81")
        self.output.write_bytes(fixtures.module())
        args = (*WASM, "--recheck", self.output)
        result = self.check(*args)
        self.assertEqual((result["exit_status"], result["obligations"]), (0, 3))
        for n, byte, value in ((599, 0xe3, False), (600, 0xe5, True)):
            self.output.write_bytes(fixtures.module(fixtures.SELECT.replace(b"\xe4", bytes([byte]))))
            error = self.error(*args, expected="code_mismatch")
            self.assertEqual(error["inputs"], {"code": n})
            self.assertEqual(error["abi_inputs"], [n])
            self.assertEqual(error["outcome"], {"out": value})
        self.assertFalse((self.work/"invoked").exists())

    def test_reject_unjustified_inputs_and_instructions(self):
        self.output.write_bytes(fixtures.module(start=b"\x00"))
        self.error(*WASM, "--recheck", self.output, expected="code_mismatch")
        # A true predicate with a noncanonical ABI result is not enough.
        for body, issue in (("41 02", "code_mismatch"), ("20 00 20 00 73", "code_format"),
                            ("20 00 20 00 6c", "code_unknown"), ("20 00 28 00 00", "code_format")):
            with self.subTest(body=body):
                self.output.write_bytes(fixtures.module(bytes.fromhex(body)))
                self.error(*WASM, "--recheck", self.output, expected=issue)

    def test_source_and_destination_are_bound_before_and_after_linking(self):
        self.proof.write_bytes(WASM[3].read_bytes())
        self.output.write_bytes(b"old")
        args = ("wasm", fixtures.SERVICE, "--export", "selected", "--proof", self.proof)
        self.env["ZIG"] = self.script("link", """cat >/dev/null
while [ "$1" != -o ]; do shift; done
cp fixture "$2"
printf '\\n' >> 'proof file'
""")
        (self.work/"fixture").write_bytes(fixtures.module())
        self.error(*args, "-o", self.output, expected="stale_context")
        self.assertEqual(self.output.read_bytes(), b"old")
        self.call(*args, "-o", self.proof, status=2)
        self.call(*args, "--proof", self.proof, "-o", self.output, status=2)
        self.call(*args, "--no-verify", "-o", self.output, status=2)
        self.error("wasm", fixtures.SERVICE, "--proof", LIB[3], "-o", self.output,
                   expected="certificate_context")

    def test_no_solver_fallback_on_forged_answer_or_unchecked_witness(self):
        cmd = verified.command_for(builds.COMPILER, builds.ROOT, fixtures.SERVICE, target=wasm.TARGET)
        program = verified.replay_unit(cmd, WASM[3])[2]
        spec = codeproof.profile(program, ["selected"])
        with patch.object(integer_search, "refutation", return_value=[]), self.assertRaises(verified.Failure) as exc:
            wasm_proof.validate(fixtures.module(), spec)
        self.assertEqual(exc.exception.fields["code"], "code_unknown")
        bad = fixtures.module(fixtures.SELECT.replace(b"\xe4", b"\xe3"))
        with patch.object(integer_search, "assignments", return_value=[{1: 598}]), \
                self.assertRaises(verified.Failure) as exc:
            wasm_proof.validate(bad, spec)
        self.assertEqual(exc.exception.fields["code"], "code_unknown")
        self.assertNotIn("inputs", exc.exception.fields)

    @unittest.skipUnless(binary.ZIG, "Zig required for linked modules")
    def test_zig_build_and_recheck_with_only_a_source_certificate(self):
        for args in (WASM, WASM[:4]):
            proof = self.check(*args, "--zig", binary.ZIG, "-o", self.output)
            self.assertEqual(self.check(*args, "--zig", "/no-zig", "--recheck", self.output), proof)
        self.source.write_text(fixtures.TYPED)
        certify.certify(self.source, output=self.proof, target=wasm.TARGET, compiler=builds.COMPILER)
        exports = [s for name in fixtures.EXPORTS for s in ("--export", name)]
        linked = self.check("wasm", self.source, "--proof", self.proof, "--zig", binary.ZIG,
                            *exports, "-o", self.output)
        self.assertEqual([f["name"] for f in linked["functions"]], ["_start", *fixtures.EXPORTS])
        self.assertEqual(linked["exit_status"], 73)

    @unittest.skipUnless(NATIVE, "Linux x86-64 required")
    def test_native_library_mismatch_without_loading_the_library(self):
        expected = self.check(*LIB, "-o", self.output)
        self.env["CC"] = self.script("forbidden", "touch invoked; exit 82")
        self.assertEqual(self.check(*LIB, "--recheck", self.output), expected)
        self.assertFalse((self.work/"invoked").exists())
        # Use a source change because compilers can use different instructions.
        self.source.write_text(native.FILTER.replace("600", "599"))
        certify.certify(self.source, output=self.proof, library="selected", compiler=builds.COMPILER)
        args = ("lib", self.source, "--export", "selected", "--proof", self.proof)
        error = self.error(*args, "--recheck", self.output, expected="code_mismatch")
        self.assertEqual((error["inputs"], error["outcome"]), ({"code": 599}, {"out": True}))
        self.call(*args, "--proof", self.proof, "-o", self.output, status=2)
        self.call(*args, "-o", self.proof, status=2)
        self.error("lib", self.source, "--export", "selected", "--proof", WASM[3],
                   "-o", self.output, expected="certificate_context")
        self.assertFalse((self.work/"invoked").exists())

    @unittest.skipUnless(NATIVE, "Linux x86-64 required")
    def test_all_parser_position_exports_replay_and_hold_for_the_linked_words(self):
        src = builds.ROOT/"apps/ts/positions.slop"
        names = ["raw_tag", "raw_start", "raw_end", "stored_tag", "list_base", "node_id",
                 "list_id", "node_index", "list_index", "child_index", "last_child"]
        flags = [part for name in names for part in ("--export", name)]
        args = ("lib", src, "--proof", src.with_suffix(".proof"), *flags)
        for compiler in ("cc", "clang"):
            if not shutil.which(compiler):
                continue
            with self.subTest(compiler=compiler):
                self.env["CC"] = compiler
                checked = self.check(*args, "-o", self.output)
                self.assertEqual([f["name"] for f in checked["functions"]], names)
                self.assertEqual(self.check(*args, "--recheck", self.output), checked)
                # The compiler may choose any correct division sequence.
                # If it used this multiplier, changing the last bit must
                # invalidate the proof even though the file still parses.
                raw = self.output.read_bytes()
                factor = ((2**66+4)//5).to_bytes(8, "little")
                if factor in raw:
                    changed = raw.replace(factor, (2**66//5).to_bytes(8, "little"))
                    self.output.write_bytes(changed)
                    error = self.error(*args, "--recheck", self.output, expected="code_mismatch")
                    words = error["inputs"]["words"]
                    self.assertGreater(words,0)
                    self.assertEqual(words%5,0)
                    self.assertIn(error["function"], ("list_id","list_index"))

    @unittest.skipUnless(NATIVE, "Linux x86-64 required")
    def test_integer_proofs_for_registers_shifts_and_constant_division(self):
        self.source.write_text(native.TYPED)
        names = native.EXPORTED
        certify.certify(self.source, output=self.proof, library=names[0], compiler=builds.COMPILER)
        flags = [item for name in names for item in ("--export", name)]
        for compiler in ("cc", "clang"):
            if not shutil.which(compiler):
                continue
            with self.subTest(compiler=compiler):
                self.env["CC"] = compiler
                args = ("lib", self.source, "--proof", self.proof, *flags)
                checked = self.check(*args, "-o", self.output)
                self.assertEqual([f["name"] for f in checked["functions"]], names)
                self.assertEqual(self.check(*args, "--recheck", self.output), checked)
