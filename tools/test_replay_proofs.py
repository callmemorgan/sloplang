"""One command replays every saved proof and notices each one that is out of date."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from lab import count_kernel, division_kernel, integer_kernel, product_kernel, range_kernel, slice_terms
from tools import replay_proofs
from tools.test_native_kernel import shared_native_binary


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT/"examples/contracts"


class ReplayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        for name in ("area.slop", "area-wasm.proof", "max_index.slop", "max_index-wasm.proof"):
            shutil.copy(EXAMPLES/name, self.work)

    def replay(self, status, *expected, compiler=None):
        env = {**os.environ, "SLOPC": str(compiler or os.environ.get("SLOPC", ROOT/"build/slopc"))}
        ran = subprocess.run([sys.executable, "-I", "-S", ROOT/"tools/replay_proofs.py", self.work],
                             env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(ran.returncode, status, ran.stdout+ran.stderr)
        for text in expected:
            self.assertIn(text, ran.stdout+ran.stderr)

    def test_a_program_and_a_library_replay_from_any_folder(self):
        self.replay(0, "Replayed 2 saved proofs without Z3. 0 failed.")

    def test_a_proof_is_found_by_the_content_of_its_source(self):
        (self.work/"deep").mkdir()
        (self.work/"area.slop").rename(self.work/"deep/other.slop")
        self.replay(0, "Replayed 2 saved proofs")

    def test_a_changed_source_fails(self):
        with (self.work/"area.slop").open("a") as stream:
            stream.write("// One more comment.\n")
        self.replay(1, "area-wasm.proof: it covers a source file that has changed or is missing",
                    "Replayed 1 saved proofs without Z3. 1 failed.")

    def test_a_proof_saved_under_the_wrong_name_fails(self):
        shutil.copy(self.work/"area-wasm.proof", self.work/"max_index-wasm.proof")
        self.replay(1, "max_index-wasm.proof: it covers area.slop, not max_index.slop", "1 failed")

    def test_the_longest_matching_name_wins(self):
        shutil.copy(self.work/"max_index.slop", self.work/"area-wide.slop")
        shutil.copy(self.work/"max_index-wasm.proof", self.work/"area-wide-wasm.proof")
        self.replay(0, "Replayed 3 saved proofs without Z3. 0 failed.")
        shutil.copy(self.work/"area-wasm.proof", self.work/"area-wide-wasm.proof")
        self.replay(1, "area-wide-wasm.proof: it covers area.slop, not area-wide.slop", "1 failed")

    def test_a_changed_proof_fails_with_a_command_to_repeat(self):
        path = self.work/"max_index-wasm.proof"
        proof = json.loads(path.read_bytes())
        proof["questions"].pop()
        path.write_text(json.dumps(proof, separators=(",", ":"), sort_keys=True))
        self.replay(1, "max_index-wasm.proof: ", "Run it again with: ", "--library max_index", "1 failed")

    def test_a_changed_import_fails(self):
        path = self.work/"max_index-wasm.proof"
        proof = json.loads(path.read_bytes())
        proof["unit"]["modules"].append("0"*64)
        path.write_text(json.dumps(proof, separators=(",", ":"), sort_keys=True))
        self.replay(1, "does not match these sources", "1 failed")

    def test_a_file_that_is_not_a_proof_fails(self):
        (self.work/"empty.proof").write_text("{}")
        self.replay(1, "empty.proof: cannot read this proof", "Replayed 2 saved proofs without Z3. 1 failed.")

    def test_a_native_proof_for_another_word_size_is_left_out(self):
        for name in ("utf8.slop", "utf8-32.proof", "utf8-64.proof"):
            shutil.copy(ROOT/"apps/ts"/name, self.work)
        self.replay(0, "-bit compiler.", "Replayed 3 saved proofs without Z3. 0 failed.")

    def test_generated_and_hidden_folders_are_left_out(self):
        for folder in ("build", ".cache"):
            (self.work/folder).mkdir()
            (self.work/folder/"broken.proof").write_text("")
        self.replay(0, "Replayed 2 saved proofs")

    def test_a_broken_link_does_not_stop_the_run(self):
        (self.work/".#area.slop").symlink_to("someone@somewhere.1")
        self.replay(0, "Replayed 2 saved proofs")
        (self.work/"gone.proof").symlink_to("nowhere.proof")
        self.replay(1, "gone.proof: cannot read this proof", "Replayed 2 saved proofs without Z3. 1 failed.")

    @unittest.skipUnless((ROOT/".git").exists(), "needs a Git checkout")
    def test_every_saved_proof_in_the_repository_is_found(self):
        ran = subprocess.run(["git", "ls-files", "-z", "*.proof"], cwd=ROOT, capture_output=True, text=True, check=True)
        saved = {ROOT/name for name in ran.stdout.split("\0") if name}
        self.assertTrue(saved)
        self.assertLessEqual(saved, {*replay_proofs.find(ROOT)[0]})

    def test_no_proofs_is_an_error(self):
        for path in self.work.glob("*.proof"):
            path.unlink()
        self.replay(2, "found no proofs in")

    def test_a_missing_compiler_is_an_error(self):
        self.replay(2, "cannot use this compiler", compiler=self.work/"missing")


class NativeKernelReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.verifier = shared_native_binary()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        for name in ("area.slop", "area-wasm.proof", "max_index.slop", "max_index-wasm.proof"):
            shutil.copy(EXAMPLES/name, self.work)

    def replay_native(self, status, *expected, extra=(), env_extra=None):
        env = {**os.environ, "SLOPC": str(os.environ.get("SLOPC", ROOT/"build/slopc"))}
        if env_extra:
            env.update(env_extra)
        cmd = [sys.executable, "-I", "-S", ROOT/"tools/replay_proofs.py", "--native-kernel", *extra, self.work]
        ran = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(ran.returncode, status, ran.stdout+ran.stderr)
        for text in expected:
            self.assertIn(text, ran.stdout+ran.stderr)

    def test_native_kernel_replays_program_and_library_single_and_parallel(self):
        self.replay_native(
            0, "Replayed 2 saved proofs with the native kernel. 0 failed.",
            extra=("--verifier", str(self.verifier), "--jobs", "1"),
        )
        self.replay_native(
            0, "Replayed 2 saved proofs with the native kernel. 0 failed.",
            extra=("--jobs", "2"),
            env_extra={"SLOP_VERIFY": str(self.verifier)},
        )

    def test_native_kernel_replays_when_tmpdir_contains_a_symlink(self):
        real_tmp = self.work/"real-tmp"
        real_tmp.mkdir()
        link_tmp = self.work/"link-tmp"
        link_tmp.symlink_to(real_tmp)
        self.replay_native(
            0, "Replayed 2 saved proofs with the native kernel. 0 failed.",
            extra=("--verifier", str(self.verifier), "--jobs", "1"),
            env_extra={"TMPDIR": str(link_tmp)},
        )

    def test_native_kernel_skips_other_word_size(self):
        for name in ("utf8.slop", "utf8-32.proof", "utf8-64.proof"):
            shutil.copy(ROOT/"apps/ts"/name, self.work)
        self.replay_native(
            0, "-bit compiler.", "Replayed 3 saved proofs with the native kernel. 0 failed.",
            extra=("--verifier", str(self.verifier)),
        )

    def test_native_kernel_checks_the_bytes_used_to_record_questions(self):
        proof = self.work/"area-wasm.proof"
        _, sources = replay_proofs.find(self.work)
        original = proof.read_bytes()
        doc = json.loads(original)
        row = next(row for row in doc["questions"] if "witness" in row)
        row["refutation"] = row.pop("witness")
        swapped = json.dumps(doc).encode()
        run = subprocess.run

        # Swap the evidence kind only while the native checker runs, so
        # comparing the file before and after replay cannot see the change.
        def swap_during_check(command, **kwargs):
            if "--cert" not in command:
                return run(command, **kwargs)
            proof.write_bytes(swapped)
            try:
                return run(command, **kwargs)
            finally:
                proof.write_bytes(original)

        with mock.patch.object(subprocess, "run", side_effect=swap_during_check):
            result = replay_proofs.replay(proof, sources, 64, verifier=self.verifier)
        self.assertEqual(result, ("", ""))

    def test_native_kernel_rejects_forged_refutation_corrupted_witness_schema_and_symlink(self):
        # 1. Forged empty refutation (valid JSON, valid unit, valid question hashes -> caught by slop-verify!)
        area = self.work/"area-wasm.proof"
        orig_area = area.read_bytes()
        doc = json.loads(orig_area)
        for row in doc["questions"]:
            if "refutation" in row:
                row["refutation"] = []
                break
        area.write_text(json.dumps(doc, separators=(",", ":")))
        self.replay_native(
            1, "area-wasm.proof: ", "invalid evidence for question",
            "Replayed 1 saved proofs with the native kernel. 1 failed.",
            extra=("--verifier", str(self.verifier)),
        )
        area.write_bytes(orig_area)

        # 2. Corrupted witness (valid JSON, valid unit, valid question hashes -> caught by slop-verify!)
        doc = json.loads(orig_area)
        for row in doc["questions"]:
            if "witness" in row:
                row["witness"] = [True]
                break
        area.write_text(json.dumps(doc, separators=(",", ":")))
        self.replay_native(
            1, "area-wasm.proof: ", "invalid evidence for question",
            "Replayed 1 saved proofs with the native kernel. 1 failed.",
            extra=("--verifier", str(self.verifier)),
        )
        area.write_bytes(orig_area)

        # 3. Duplicate key in JSON (rejected by slop-verify --parse-cert!)
        text = orig_area.decode("ascii").rstrip()
        dup = text[:-1] + ',"unit":' + json.dumps(json.loads(orig_area)["unit"], separators=(",", ":")) + "}\n"
        area.write_text(dup)
        self.replay_native(
            1, "area-wasm.proof: ", "duplicate certificate field", "1 failed.",
            extra=("--verifier", str(self.verifier)),
        )
        area.write_bytes(orig_area)

        # 4. Floating-point value in JSON (rejected by slop-verify --parse-cert!)
        doc = json.loads(orig_area)
        for row in doc["questions"]:
            if "witness" in row:
                row["witness"] = [1.5]
                break
        area.write_text(json.dumps(doc, separators=(",", ":")))
        self.replay_native(
            1, "area-wasm.proof: ", "expected an integer in the certificate", "1 failed.",
            extra=("--verifier", str(self.verifier)),
        )
        area.write_bytes(orig_area)

        # 5. Symlink pointing to a valid certificate (rejected by slop-verify --parse-cert!)
        target_copy = self.work/"real.data"
        target_copy.write_bytes(orig_area)
        area.unlink()
        area.symlink_to(target_copy)
        self.replay_native(
            1, "area-wasm.proof: ", "expected a regular certificate file", "1 failed.",
            extra=("--verifier", str(self.verifier)),
        )

    def test_native_kernel_never_invokes_python_kernel_checkers(self):
        # Cover all 4 saved-proof checkers (scalar products/divisions, slices, ranges + model, counts).
        _, sources = replay_proofs.find(EXAMPLES)
        selected = [
            EXAMPLES/name for name in (
                "area-wasm.proof",
                "split-wasm.proof",
                "window-wasm.proof",
                "countdown-wasm.proof",
                "trees-wasm.proof",
            )
        ]
        compiler = Path(os.environ.get("SLOPC", ROOT/"build/slopc"))
        bits = replay_proofs.word_size(compiler)

        def forbid(*args, **kwargs):
            raise AssertionError("Python proof kernel must not be invoked under --native-kernel")

        with (
            mock.patch.object(integer_kernel, "evaluate", side_effect=forbid),
            mock.patch.object(integer_kernel, "Problem", side_effect=forbid),
            mock.patch.object(product_kernel, "ModelProblem", side_effect=forbid),
            mock.patch.object(product_kernel, "Problem", side_effect=forbid),
            mock.patch.object(division_kernel, "Problem", side_effect=forbid),
            mock.patch.object(division_kernel, "InstructionProblem", side_effect=forbid),
            mock.patch.object(slice_terms, "lower", side_effect=forbid),
            mock.patch.object(range_kernel, "check", side_effect=forbid),
            mock.patch.object(range_kernel, "Ground", side_effect=forbid),
            mock.patch.object(count_kernel, "free", side_effect=forbid),
            mock.patch.object(count_kernel, "actual", side_effect=forbid),
            mock.patch.object(count_kernel, "reduced", side_effect=forbid),
        ):
            for proof in selected:
                left_out, problem = replay_proofs.replay(
                    proof, sources, bits, compiler=compiler, verifier=self.verifier,
                )
                self.assertEqual((left_out, problem), ("", ""), f"{proof.name} failed: {left_out} {problem}")

    def test_native_kernel_cli_argument_errors(self):
        self.replay_native(
            2, "cannot use native proof kernel", "make build/slop-verify",
            extra=("--verifier", str(self.work/"missing-verifier")),
        )
        env = {**os.environ, "SLOPC": str(os.environ.get("SLOPC", ROOT/"build/slopc"))}
        ran = subprocess.run(
            [sys.executable, "-I", "-S", ROOT/"tools/replay_proofs.py", "--verifier", str(self.verifier), self.work],
            env=env, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(ran.returncode, 2)
        self.assertIn("--verifier requires --native-kernel", ran.stderr)


class NativeEncodeReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.verifier = shared_native_binary()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        for name in ("area.slop", "area-wasm.proof", "max_index.slop", "max_index-wasm.proof"):
            shutil.copy(EXAMPLES/name, self.work)

    def run_cli(self, status, *expected, extra=(), folder=None, env_extra=None):
        env = {**os.environ, "SLOPC": str(os.environ.get("SLOPC", ROOT/"build/slopc"))}
        if env_extra:
            env.update(env_extra)
        cmd = [sys.executable, "-I", "-S", ROOT/"tools/replay_proofs.py", *extra, folder or self.work]
        ran = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(ran.returncode, status, ran.stdout + ran.stderr)
        for text in expected:
            self.assertIn(text, ran.stdout + ran.stderr)
        return ran

    def test_native_encode_replays_and_reports_counts_single_and_parallel(self):
        self.run_cli(
            0, "Replayed 2 saved proofs (", "native-encoded,", "fallback). 0 failed.",
            extra=("--native-encode", "--verifier", str(self.verifier), "--jobs", "1"),
        )
        self.run_cli(
            0, "Replayed 2 saved proofs (", "native-encoded,", "fallback). 0 failed.",
            extra=("--native-encode", "--jobs", "2"),
            env_extra={"SLOP_VERIFY": str(self.verifier)},
        )

    def test_native_encode_does_not_invoke_python_encoder_for_supported_proofs(self):
        compiler = Path(os.environ.get("SLOPC", ROOT/"build/slopc"))
        bits = replay_proofs.word_size(compiler)
        _, sources = replay_proofs.find(self.work)

        def forbid(*args, **kwargs):
            raise AssertionError("Python question encoder must not run for natively encoded proofs")

        with mock.patch.object(replay_proofs.verified, "prove_unit", side_effect=forbid):
            left_out, problem, mode = replay_proofs.replay_native_encode(
                self.work/"area-wasm.proof", sources, bits, compiler, self.verifier, strict=True,
            )
        self.assertEqual((left_out, problem, mode), ("", "", "native"))

    def test_strict_native_encode_passes_on_supported_and_fails_on_unsupported(self):
        supported_dir = self.work/"supported"
        supported_dir.mkdir()
        for name in ("area.slop", "area-wasm.proof"):
            shutil.copy(EXAMPLES/name, supported_dir)
        self.run_cli(
            0, "Replayed 1 saved proofs (1 native-encoded, 0 fallback). 0 failed.",
            extra=("--strict-native-encode", "--verifier", str(self.verifier)),
            folder=supported_dir,
        )
        # Deterministic unsupported_native_encode wrapper (stable even once all saved proofs are natively encoded).
        stub = self.work/"stub-unsupported"
        stub.write_text("#!/bin/sh\necho unsupported_native_encode >&2\nexit 2\n")
        stub.chmod(0o755)
        self.run_cli(
            1, "unsupported_native_encode", "0 native-encoded, 0 fallback, 1 unsupported). 1 failed.",
            extra=("--strict-native-encode", "--verifier", str(stub)),
            folder=supported_dir,
        )

    def test_native_encode_fails_closed_on_tampered_proof_and_spoofed_verifier(self):
        supported_dir = self.work/"tamper"
        supported_dir.mkdir()
        for name in ("area.slop", "area-wasm.proof"):
            shutil.copy(EXAMPLES/name, supported_dir)
        area = supported_dir/"area-wasm.proof"
        orig = area.read_bytes()

        # 1. Tampered refutation fails closed without falling back.
        doc = json.loads(orig)
        for row in doc["questions"]:
            if "refutation" in row:
                row["refutation"] = []
                break
        area.write_text(json.dumps(doc, separators=(",", ":")))
        with mock.patch.object(replay_proofs, "replay_native", side_effect=AssertionError("must not fall back")):
            _, sources = replay_proofs.find(supported_dir)
            compiler = Path(os.environ.get("SLOPC", ROOT/"build/slopc"))
            left_out, problem, mode = replay_proofs.replay_native_encode(
                area, sources, replay_proofs.word_size(compiler), compiler, self.verifier,
            )
            self.assertEqual((left_out, mode), ("", ""))
            self.assertIn("invalid evidence", problem)
        area.write_bytes(orig)

        # 2. Spoofed verifier exiting 0 with empty stdout fails closed.
        spoof = self.work/"spoof-true"
        spoof.write_text("#!/bin/sh\nexit 0\n")
        spoof.chmod(0o755)
        self.run_cli(
            1, "unexpected output", "0 native-encoded, 0 fallback). 1 failed.",
            extra=("--native-encode", "--verifier", str(spoof)),
            folder=supported_dir,
        )

    def test_native_encode_cli_conflicts(self):
        self.run_cli(
            2, "--native-kernel cannot be combined with --native-encode",
            extra=("--native-kernel", "--native-encode", "--verifier", str(self.verifier)),
        )


if __name__ == "__main__":
    unittest.main()
