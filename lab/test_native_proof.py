"""Link, inspect and recheck native commands. Altered artifacts never run."""

from hashlib import sha256
import json
import shutil
import subprocess
import unittest
from unittest.mock import patch

from lab import native_proof as native, test_policy as policy, test_verified as builds, verified


SERVICE = builds.EXAMPLES / "service.slop"
RETURN = "fn main()->usize ensures out=={0} = {0}\n"


def changed(raw, at, value):
    return raw[:at] + value + raw[at + len(value):]


class NativePolicy(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp
    script = builds.VerifiedBuild.script
    call = policy.ProofPolicy.call

    def test_hosted_preserves_source_proof_and_standard_linking(self):
        output = self.call("build", self.source, "--json", "--hosted", "-o", self.output)
        report = json.loads(output.stdout)
        self.assertEqual(report["verification"], "source")
        self.assertNotIn("executable_proof", report)
        self.assertEqual(subprocess.check_output([self.output]), b"")
        self.source.write_text(policy.BAD)
        for mode in ("--hosted", "--require-code-proof"):
            self.assertEqual(json.loads(self.call("run", self.source, "--json", mode, status=1).stderr)["code"],
                             "postcondition")

    def test_code_policy_cannot_bypass_proof_or_consume_program_arguments(self):
        for flags in (("--no-verify", "--require-code-proof"), ("--require-code-proof", "--no-verify"),
                      ("--require-code-proof", "--hosted"), ("--hosted", "--hosted"),
                      ("--require-code-proof", "--require-code-proof"), ("--recheck", "input")):
            with self.subTest(flags=flags):
                self.call("build", self.source, "-o", self.output, *flags, status=2)
        for flags in (("--recheck", "a", "--recheck", "b"), ("--no-verify", "--recheck", "a"),
                      ("--hosted",), ("--require-code-proof",)):
            self.call("check", self.source, *flags, status=2)
        self.source.write_text(policy.BAD)
        failure = self.call("run", self.source, "--json", "--", "--hosted", "--no-verify", status=1)
        self.assertEqual(json.loads(failure.stderr)["code"], "postcondition")

    def test_requires_an_eligible_program_before_compilation(self):
        self.env["CC"] = self.script("forbidden", "touch invoked; exit 94")
        for program in (builds.EXAMPLES/"countdown.slop", builds.EXAMPLES/"echo.slop", builds.EXAMPLES/"batches.slop"):
            error = self.call("build", program, "--require-code-proof", "--json", "-o", self.output, status=1)
            self.assertEqual(json.loads(error.stderr)["code"], "code_profile")
        self.assertFalse((self.work/"invoked").exists())
        self.assertFalse(native.supported(32))
        with patch.object(native.sys, "platform", "unsupported"):
            self.assertFalse(native.supported(64))

    def test_a_changed_proof_record_cannot_lower_the_guarantee(self):
        self.output.write_bytes(b"last good")
        self.env["CC"] = self.script("change receipt", """
cc "$@"
printf '\\n' >> "$TMPDIR/verification.json"
cp "$TMPDIR/verification.json" "$TMPDIR/prepared"
""")
        error = self.call("build", self.source, "--json", "-o", self.output, status=1)
        self.assertEqual(json.loads(error.stderr)["code"], "stale_context")
        self.assertEqual(self.output.read_bytes(), b"last good")


@unittest.skipUnless(native.supported(64), "native code proof required")
class NativeCommands(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp
    script = builds.VerifiedBuild.script
    call = policy.ProofPolicy.call

    def build(self, value, *options):
        self.source.write_text(RETURN.format(value))
        result = self.call("build", self.source, "--json", *options, "-o", self.output)
        return json.loads(result.stdout)

    def refused(self, raw, expected=0, error="code_format"):
        with self.assertRaises(verified.Failure) as issue:
            native.validate(raw, expected)
        self.assertEqual(issue.exception.fields["code"], error)
        return issue.exception.fields

    def test_actual_entry_point_and_all_exit_bytes(self):
        for value in (0, 1, 127, 128, 231, 255, 256, 512 + 99, 2**64-1):
            with self.subTest(value=value):
                report = self.build(value)
                raw = self.output.read_bytes()
                self.assertEqual(report["executable_sha256"], sha256(raw).hexdigest())
                self.assertEqual(report["executable_proof"]["exit_status"], value % 256)
                result = subprocess.run([self.output], capture_output=True, timeout=5)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (value % 256, b"", b""))
        if native.apple_arm64():
            from lab import macho_library
            pos, _ = macho_library.bodies(raw)
            loads = [(0x52800000 | status << 5).to_bytes(4, "little") for status in range(256)]
        elif native.linux_riscv64():
            loads = [(0x00000513 | status << 20).to_bytes(4, "little") for status in range(256)]  # li a0, status
            pos = raw.index(loads[255], native.START)
        else:
            pos = raw.index(b"\xbf\xff\x00\x00\x00", native.START) + 1
            loads = [bytes([status]) for status in range(256)]
        for status, load in enumerate(loads):
            image = changed(raw, pos, load)
            self.assertEqual(native.validate(image, status)["exit_status"], status)
            self.refused(image, (status+1) % 256, "code_mismatch")

    @unittest.skipUnless(native.linux_x86_64(), "Linux x86-64 required")
    def test_reused_syscall_number_needs_an_initialized_register(self):
        load = bytes.fromhex("b8 e7 00 00 00")
        copy = bytes.fromhex("48 89 c7")
        exit_ = bytes.fromhex("0f 05")
        with patch.object(native, "instructions", return_value=(native.X86_64, load+copy+exit_)):
            self.assertEqual(native.validate(b"", 231)["exit_status"], 231)
            self.refused(b"", 230, "code_mismatch")
        for raw in (copy+load+exit_, load+bytes.fromhex("48 89 cf")+exit_,
                    load+copy+copy+exit_, load+copy[:-1]+exit_):
            with self.subTest(raw=raw), patch.object(native, "instructions", return_value=(native.X86_64, raw)):
                self.refused(b"")

    def test_recheck_uses_entry_bytes_and_current_source(self):
        report = self.build(37)
        self.env["CC"] = self.script("forbidden", "touch invoked; exit 94")
        args = ("check", self.source, "--json", "--recheck", self.output)
        proof = json.loads(self.call(*args).stdout)
        self.assertEqual(proof["executable_proof"], report["executable_proof"])
        self.assertEqual(proof["executable_sha256"], report["executable_sha256"])
        self.assertNotIn("c_sha256", proof)
        self.source.write_text(RETURN.format(38))
        error = json.loads(self.call(*args, status=1).stderr)
        self.assertEqual((error["code"], error["expected"], error["outcome"]["status"]),
                         ("code_mismatch", 38, 37))
        self.source.write_text(policy.BAD)
        self.assertEqual(json.loads(self.call(*args, status=1).stderr)["code"], "postcondition")
        self.assertFalse((self.work/"invoked").exists())

    @unittest.skipUnless(native.linux_x86_64(), "Linux x86-64 required")
    def test_load_commands_and_every_instruction_byte_matter(self):
        self.build(37)
        image = self.output.read_bytes()
        _, code = native.instructions(image)
        end = native.START + len(code)
        for n in range(end):
            self.refused(image[:n], 37)
        for pos in (0, 4, 5, 6, 16, 18, 20, 24, 32, 48, 52, 54, 56,
                    64, 68, 72, 80, 96, 104, 112, 120, 124, 128, 136, 152, 160, 168):
            with self.subTest(header_offset=pos):
                self.refused(changed(image, pos, bytes([image[pos]^4])), 37)
        for offset in range(native.START, end):
            # Deliberately damage the code. A different exit or a malformed
            # image are both valid reasons to block this build.
            with self.subTest(code_offset=offset), self.assertRaises(verified.Failure):
                native.validate(changed(image, offset, bytes([image[offset]^128])), 37)
        self.refused(changed(image, image.index(b"\xb8", native.START), b"\xbf"), 37)
        self.refused(changed(image, image.index(b"\xbf", native.START), b"\xb8"), 37)
        pos = image.index(b"\xbf", native.START)
        self.refused(changed(image, pos+1, (293).to_bytes(4, "little")), 37)
        self.refused(image + bytes(native.MAX_SIZE), 37)
        # Section names and debug information beyond the loadable segment
        # do not determine the entry point or its behavior.
        native.validate(image[:end], 37)
        native.validate(image + b"ignored metadata", 37)

    def test_wrong_linked_code_cannot_run_or_replace_a_good_binary(self):
        self.build(47)
        original = self.output.read_bytes()
        self.source.write_text(RETURN.format(48))
        self.env["CC"] = self.script("fake linker", """
for last do :; done
cp fixture "$last"
chmod +x "$last"
""")
        for raw, code in ((original, "code_mismatch"), (b"#!/bin/sh\ntouch invoked\n", "code_format")):
            (self.work/"fixture").write_bytes(raw)
            for args in (("build", "-o", self.output), ("run",)):
                error = self.call(*args, self.source, "--json", status=1)
                self.assertEqual(json.loads(error.stderr)["code"], code)
                self.assertEqual(self.output.read_bytes(), original)
                self.assertFalse((self.work/"invoked").exists())

    def test_cache_hits_still_validate_the_new_binary_and_changes_during_validation(self):
        cache = self.work / "cache"
        self.build(2, "--cache-dir", cache)
        bad = self.output.read_bytes()
        self.build(3, "--cache-dir", cache)
        original = self.output.read_bytes()
        self.env["CC"] = self.script("wrong", 'for last do :; done\ncp fixture "$last"; chmod +x "$last"')
        (self.work/"fixture").write_bytes(bad)
        result = self.call("build", self.source, "--cache-dir", cache, "-o", self.output, "--json", status=1)
        self.assertEqual(json.loads(result.stderr)["code"], "code_mismatch")
        self.assertEqual(self.output.read_bytes(), original)
        validate = native.validate

        def change(data, expected):
            proof = validate(data, expected)
            self.output.write_bytes(bad)
            return proof

        cmd = verified.command_for(builds.COMPILER, builds.ROOT, self.source)
        _, report = verified.prove(cmd)
        with patch.object(native, "validate", change), self.assertRaises(verified.Failure) as raised:
            verified.check_linked(cmd, report, self.output, (3, "unique_contract"))
        self.assertEqual(raised.exception.fields["code"], "stale_context")

    def test_reachable_slop_calls_inline_even_without_optimizer_heuristics(self):
        # GCC 13 can leave a helper call and a cold reference to abort
        # when the tag and payload are both compile-time constants.
        self.env["CC"] = self.script("limited inlining", 'exec cc -fno-inline "$@"')
        self.source.write_text((builds.EXAMPLES/"reading.slop").read_text() +
                               "\nfn main()->usize ensures out==0 = if alert(Sample(100)) then 0 else 1\n")
        result = self.call("build", self.source, "--require-code-proof", "-o", self.output, "--json")
        self.assertEqual(json.loads(result.stdout)["executable_proof"]["exit_status"], 0)
        self.assertEqual(subprocess.check_output([self.output]), b"")

    @unittest.skipUnless(shutil.which("clang"), "Clang required")
    @unittest.skipIf(native.apple_arm64(), "Linux required")
    def test_two_compilers_and_optional_control_flow_markers(self):
        markers = "-fcf-protection=branch" if native.linux_x86_64() else ""
        for cc in ("cc", "clang"):
            self.env["CC"] = self.script("wrapper", f'exec {cc} {markers} "$@"')
            result = self.call("build", SERVICE, "--require-code-proof", "-o", self.output, "--json")
            report = json.loads(result.stdout)
            self.assertEqual(report["executable_proof"]["exit_status"], 0)
            self.assertEqual(subprocess.check_output([self.output]), b"")
