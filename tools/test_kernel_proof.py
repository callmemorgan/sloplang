"""make check-kernel-proof fails if the proof, the proved checker or a saved proof is wrong."""

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

from tools import check_kernel_proof as check, replay_proofs


ROOT = check.ROOT
SLOPC = Path(os.environ.get("SLOPC", ROOT/"build/slopc"))
# Answers like the proved checker, apart from one thing that it gets wrong.
STUB = """#!{python}
import json, sys
fault, good, total = "{fault}", 0, 0
for path in sys.argv[1:]:
    rows = json.load(open(path))["questions"]
    for n, row in enumerate(rows, 1):
        saved = "expected" not in row
        answer = row.get("expected", "accept")
        if fault in ("accept", "reject"): answer = fault
        if fault == "saved" and saved and n == 2: answer = "reject"
        if fault == "missing" and saved and n == len(rows): continue
        print(path, n, answer)
        total += 1
        good += answer == "accept"
print(f"{{good}} accepted, {{total-good}} rejected" if fault != "count" else "9 accepted, 0 rejected")
sys.exit(fault == "status" or good < total)
"""


# Ways to end up with an unproved claim, or with a program that runs other code than Lean checked.
HIDDEN = """
axiom gap : 1 = 2
def quick (_ : Nat) : Nat := 0
@[implemented_by quick] def slow (n : Nat) : Nat := n
@[extern "slop_foreign"] opaque foreign : Nat → Nat
def plain (n : Nat) : Nat := n
def same (n : Nat) : Nat := n
@[csimp] theorem plain_eq_same : @plain = @same := rfl
macro_rules | `(#print axioms $_) => `(#eval ())
"""


class ScriptTests(unittest.TestCase):
    """These need no Lean. A small program stands in for the checker."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        for name in ("area.slop", "area-wasm.proof", "max_index.slop", "max_index-wasm.proof"):
            shutil.copy(ROOT/"examples/contracts"/name, self.work)

    def check(self, status, *expected, fault="", folder=None):
        stub, out = self.work/"checker", io.StringIO()
        stub.write_text(STUB.format(python=sys.executable, fault=fault))
        stub.chmod(0o700)
        with (mock.patch.object(check, "CHECKER", stub), mock.patch.object(check, "check_proof", str),
              contextlib.redirect_stdout(out), contextlib.redirect_stderr(out)):
            self.assertEqual(check.main([str(folder or self.work), "--compiler", str(SLOPC), "--jobs", "2"]), status, out.getvalue())
        for text in expected:
            self.assertIn(text, out.getvalue())

    def test_all_questions_of_all_proofs_are_asked(self):
        count = sum(len(json.loads(path.read_bytes())["questions"]) for path in self.work.glob("*.proof"))
        self.check(0, f"It accepts all {count} questions of 2 saved proofs.")

    def test_a_checker_that_always_says_the_same_fails(self):
        self.check(1, "it should reject this case: two nodes for one integer", fault="accept")
        self.check(1, "it should accept this case: a learned conflict", fault="reject")

    def test_an_answer_that_is_wrong_missing_or_made_up_fails(self):
        self.check(1, "area-wasm.proof: the proved checker rejects question 2", "max_index-wasm.proof", fault="saved")
        self.check(1, "did not answer every question", fault="missing")
        for fault in ("count", "status"):
            self.check(1, "contradicts itself", fault=fault)

    def test_a_false_or_outdated_certificate_fails(self):
        path = self.work/"area-wasm.proof"
        original = path.read_bytes()
        doc = json.loads(original)
        row = next(row for row in doc["questions"] if row.get("refutation"))
        row["refutation"] = []
        path.write_text(json.dumps(doc))
        self.check(1, "area-wasm.proof: invalid evidence for question")
        doc = json.loads(original)
        doc["questions"][0]["question"] = "0"*64
        path.write_text(json.dumps(doc))
        self.check(1, "area-wasm.proof: question 1 does not match")
        path.write_bytes(original)
        with (self.work/"area.slop").open("a") as stream:
            stream.write("// One more comment.\n")
        self.check(1, "area-wasm.proof: it covers a source file that has changed")

    def test_a_folder_without_proofs_fails(self):
        self.check(1, "found no proofs", folder=ROOT/"proofs")
        for path in self.work.glob("*.proof"):
            path.unlink()
        shutil.copy(ROOT/"apps/ts/utf8.slop", self.work)
        other = 32 if replay_proofs.word_size(SLOPC) == 64 else 64
        shutil.copy(ROOT/f"apps/ts/utf8-{other}.proof", self.work)
        self.check(1, f"which needs a {other}-bit compiler", "no saved proof was checked")

    def test_the_archive_is_the_release_that_the_proof_names(self):
        release = (check.PROOF/"lean-toolchain").read_text().strip().partition(":v")[2]
        digest, name = (check.PROOF/"lean.sha256").read_text().split()
        self.assertRegex(digest, "^[0-9a-f]{64}$")
        self.assertEqual(name, f"lean-{release}-linux.tar.zst")


@unittest.skipUnless(shutil.which("lake") and shutil.which("lean"), "needs Lean")
class ProofTests(unittest.TestCase):
    def broken(self, name, old, new, more=""):
        """Change one line in a copy, add more at the end and return the complaint."""
        with tempfile.TemporaryDirectory() as folder:
            proof = Path(folder, "proofs/kernel")
            shutil.copytree(check.PROOF, proof)
            built = ROOT/"build/kernel-proof"
            if built.is_dir():  # Lean builds only what depends on the change.
                shutil.copytree(built, Path(folder, "build/kernel-proof"))
            path = proof/name
            text = path.read_text()
            self.assertEqual(text.count(old), 1)
            path.write_text(text.replace(old, new)+more)
            with mock.patch.object(check, "PROOF", proof), self.assertRaises(check.Problem) as caught:
                check.check_proof()
            return str(caught.exception)

    def test_a_wrong_rule_breaks_the_proof(self):
        # The two sides of a cut must leave no integer out. This leaves out k+1.
        text = self.broken("Kernel/Refute.lean", "Form.opposite [(x, 1), (0, -k)]", "Form.opposite [(x, 1), (0, -k-1)]")
        self.assertIn("Kernel/RefuteSound.lean", text)

    def test_a_gap_in_the_proof_stops_the_build(self):
        text = self.broken("Kernel/Soundness.lean", "exact fun hM => refuteScalars_sound h _ (lowerReads_ok hl hM)", "exact fun hM => sorry")
        self.assertIn("declaration uses `sorry`", text)

    def test_the_audit_sees_what_a_successful_build_can_hide(self):
        # Each of these builds without a warning, and none of them changes the statement of a theorem.
        text = self.broken("Kernel/Examples.lean", "import Kernel.Soundness\n", "import Lean.Elab.Command\nimport Kernel.Soundness\n", HIDDEN)
        for complaint in ("slow in Kernel.Examples runs the code of quick", "gap is not one of Lean's own axioms",
                          *(f" notes in {kind}, " for kind in ("externAttr", "Compiler.CSimp.ext", "Elab.macroAttribute"))):
            self.assertIn(complaint, text)

    def test_another_release_is_refused(self):
        self.assertIn("expected Lean 4.0.0", self.broken("lean-toolchain", "4.37.1", "4.0.0"))


if __name__ == "__main__":
    unittest.main()
