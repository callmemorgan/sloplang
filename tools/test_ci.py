"""CI checks the same verified groups as make check-verified."""

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class WorkflowTests(unittest.TestCase):
    def test_every_verified_group_has_a_job(self):
        makefile = (ROOT / "Makefile").read_text()
        workflow = (ROOT / ".github/workflows/ci.yml").read_text()
        groups = re.search(r"^check-verified: (.+)$", makefile, re.M)[1].split()
        jobs = re.search(r"^ +group: \[(.+)\]$", workflow, re.M)[1].split(", ")
        self.assertEqual(sorted(jobs), sorted(groups))


if __name__ == "__main__":
    unittest.main()
