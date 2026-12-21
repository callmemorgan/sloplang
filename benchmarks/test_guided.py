"""The scripted edits should account for every message, including failed work."""

import json
import unittest

from benchmarks import guided


class GuidedRepairs(unittest.TestCase):
    def test_every_round_trip_and_a_separate_clean_proof(self):
        for key, case in guided.CASES.items():
            with self.subTest(case=key):
                trials = guided.transcripts(key)
                # A fixed cost per message catches accidentally joining
                # messages before counting, or leaving one out.
                measured = guided.measure({key: trials}, {"probe": lambda text: 1 + len(text)})
                for mode, phases in trials.items():
                    self.assertEqual(list(phases), ["task", "open", "reject", "repair"])
                    self.assertEqual([len(step) for step in phases.values()], [1, 2, 2, 2])
                    cost = measured["probe"][key][mode]
                    expected = 7 + sum(len(text) for group in phases.values() for text in group)
                    self.assertEqual(cost["total"], expected)
                    self.assertEqual(cost["reject"], sum(len(text)+1 for text in phases["reject"]))
                    self.assertTrue(all(text.endswith("\n") for pair in phases.values() for text in pair))
                cli = trials["commands"]
                rev = json.loads(cli["open"][1])["revision"]
                for round_, body in (("reject", case.rejected), ("repair", case.accepted)):
                    self.assertIn("--against " + rev, cli[round_][0])
                    self.assertEqual(json.loads(trials["session"][round_][0]), {"body": body})
                    self.assertEqual(trials["session"][round_][0], trials["details"][round_][0])
