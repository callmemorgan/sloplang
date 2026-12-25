"""One command replays every saved proof and notices each one that is out of date."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from tools import replay_proofs


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT/"examples/contracts"


class ReplayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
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


if __name__ == "__main__":
    unittest.main()
