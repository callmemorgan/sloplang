"""CI runs every test module once, and every proof in lab/ has a test."""

import pathlib
import re
import shlex
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
LAB = ROOT / "lab"
MAKEFILE = (ROOT / "Makefile").read_text().replace("\\\n", " ")
WORKFLOW = re.sub(r"^ *#.*\n", "", (ROOT / ".github/workflows/ci.yml").read_text(), flags=re.M)
GROUPS = " ".join(re.findall(r"^(?:check-verified:|TESTS :=) (.+)$", MAKEFILE, re.M)).split()


class WorkflowTests(unittest.TestCase):
    maxDiff = None

    def test_every_group_has_a_job(self):
        jobs = ", ".join(re.findall(r"^ +group: \[(.+)\]$", WORKFLOW, re.M)).split(", ")
        self.assertEqual(sorted(jobs), sorted(GROUPS))
        for job in re.split(r"^  (?=\w)", WORKFLOW, flags=re.M):
            if "matrix:" in job:
                self.assertIn("make -s ${{ matrix.group }} ", job)

    def test_the_proof_of_the_kernel_has_a_job(self):
        job = WORKFLOW.partition("\n  kernel-proof:\n")[2].partition("\n\n")[0]
        for command in ("make -s fetch-lean", "make -s build/slopc32 ", "make -s check-kernel-proof 2>&1 | tee tests.log",
                        "! grep -E '^Skipped|skipped=' tests.log"):
            self.assertIn(command, job)

    def test_every_module_runs_once(self):
        """Without a job, a test can stay broken until someone runs it by hand."""
        commands = [line for line in WORKFLOW.splitlines() if "-m unittest" in line]
        made = " ".join(re.findall(r"\bmake -s ([^|\n]+)", WORKFLOW)).split()
        for target in {*GROUPS, *made}:
            recipes = re.findall(rf"^{re.escape(target)}:.*\n((?:\t.*\n)+)", MAKEFILE, re.M)
            if target in GROUPS:
                self.assertEqual(len(recipes), 1, f"{target} needs exactly one recipe")
            for recipe in recipes:
                self.assertNotRegex(recipe, r"(?m)^\t[@+]*-", "make would ignore a failure")
            commands += [recipe for recipe in recipes if "-m unittest" in recipe]
        # The shell skips a name after #, and one class is not the whole module.
        run = [word for command in commands for word in shlex.split(command, comments=True)
               if re.match(r"(bootstrap|benchmarks|lab|tools)\.(\w+\.)*test_", word)]
        found = [".".join(path.relative_to(ROOT).with_suffix("").parts)
                 for folder in ("bootstrap", "benchmarks", "lab", "tools")
                 for path in (ROOT / folder).rglob("test_*.py")]
        self.assertCountEqual(run, found)

    def test_every_proof_has_a_test(self):
        tests = "\n".join(path.read_text() for path in LAB.glob("test_*.py"))
        self.assertEqual([path.name for path in LAB.glob("prove_*.py") if not re.search(rf"\b{path.stem}\b", tests)], [])


if __name__ == "__main__":
    unittest.main()
