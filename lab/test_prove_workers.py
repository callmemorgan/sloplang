"""Challenge the worker model at the acknowledgement and ownership boundaries."""

from pathlib import Path
import unittest
from unittest.mock import patch

from lab import prove_receipts as receipts, prove_workers as workers


class WorkerProof(unittest.TestCase):
    def test_both_targets(self):
        checks = workers.verify()["checks"]
        self.assertEqual(set(checks), {32, 64})
        self.assertEqual(checks[32], checks[64])
        self.assertIn("lost acknowledgement preserves an uncertain publication", checks[64])
        self.assertIn("only confirmed selections reach the caller", checks[64])
        self.assertIn("any receipt advances once and excludes reissue", checks[64])

    def test_counterexamples_to_actual_guard_changes(self):
        original = workers.read_sources()
        for before, after, goal in [
            ("s->ticket == stamp", "s->ticket != stamp", "old ticket"),
            ("count >= slop_crew->rows", "count > slop_crew->rows", "append guard"),
            ("issued >= SIZE_MAX - 2", "issued >= SIZE_MAX - 1", "admission excludes"),
            ("task.number != p->next", "task.number == p->next", "oldest pending"),
            ("packet.number == p->next", "packet.number != p->next", "matching publication"),
            ("s->published && n == 1", "s->published || n == 1", "confirmation requires"),
            ("confirmed && s->marks", "confirmed || s->marks", "confirmed selections"),
            ("++p->next", "--p->next", "any receipt"),
            ("if n>usize_max()-total", "if n>=usize_max()-total", "selected duration"),
        ]:
            self.assertEqual(original.count(before), 1)
            with self.subTest(change=after), self.assertRaisesRegex(ValueError, goal + ".*counterexample"):
                workers.verify(original.replace(before, after))

    def test_other_protocol_changes_require_review(self):
        original = workers.read_sources()
        for before, after in [
            ("s->ticket = 0;", "s->ticket = 1;"),
            ("s->pending = false;", "s->pending = true;"),
            ("s->task.number = slop_crew->issued++;", "s->task.number = slop_crew->issued;"),
            ("mprotect(data, bytes, PROT_READ)", "mprotect(data, bytes, PROT_WRITE)"),
            ("else Uncertain(None)", "else Confirmed(answer)"),
        ]:
            self.assertIn(before, original)
            with self.subTest(change=after), self.assertRaisesRegex(ValueError, "review"):
                workers.verify(original.replace(before, after))

    def test_a_larger_worker_limit_requires_review(self):
        read = Path.read_text
        with patch.object(Path, "read_text", lambda path: read(path).replace("JOB_LIMIT 32", "JOB_LIMIT 64")):
            for check in (workers.verify, lambda: receipts.check(64)):
                with self.assertRaisesRegex(ValueError, "review changed worker limit"):
                    check()
