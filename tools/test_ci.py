"""CI runs every verified group, and the groups cover every check in lab/."""

import pathlib
import re
import shlex
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
LAB = ROOT / "lab"
MAKEFILE = (ROOT / "Makefile").read_text().replace("\\\n", " ")
GROUPS = re.search(r"^check-verified: (.+)$", MAKEFILE, re.M)[1].split()


class WorkflowTests(unittest.TestCase):
    maxDiff = None

    def test_every_verified_group_has_a_job(self):
        workflow = (ROOT / ".github/workflows/ci.yml").read_text()
        jobs = re.search(r"^ +group: \[(.+)\]$", workflow, re.M)[1].split(", ")
        self.assertEqual(sorted(jobs), sorted(GROUPS))

    def test_every_lab_module_belongs_to_one_group(self):
        """Without a job, a proof can stay broken until someone runs it by hand."""
        run = []
        for group in GROUPS:
            recipes = re.findall(rf"^{group}:.*\n((?:\t.*\n)+)", MAKEFILE, re.M)
            self.assertEqual(len(recipes), 1, f"{group} needs exactly one recipe")
            # The shell skips a name after #, and one class is not the whole module.
            run += [word for word in shlex.split(recipes[0], comments=True) if word.startswith("lab.test_")]
        # The Python prototype and the token count need packages that CI leaves out.
        run += ["lab.test_slop", "lab.test_tokens"]
        self.assertCountEqual(run, [f"lab.{path.stem}" for path in LAB.glob("test_*.py")])

    def test_every_proof_has_a_test(self):
        tests = "\n".join(path.read_text() for path in LAB.glob("test_*.py"))
        self.assertEqual([path.name for path in LAB.glob("prove_*.py") if not re.search(rf"\b{path.stem}\b", tests)], [])


if __name__ == "__main__":
    unittest.main()
