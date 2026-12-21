"""Check comparisons and reference counts from the actual history source."""

import unittest

from lab import prove_history as history


class HistoryProof(unittest.TestCase):
    def test_coverage(self):
        checks = history.verify()["checks"]
        self.assertEqual(set(checks), {32, 64})
        self.assertEqual(checks[32], checks[64])
        self.assertIn("only the final reference recycles a page", checks[64])
        self.assertIn("rank maps into a partial page", checks[64])
        self.assertIn("a reused slot rejects earlier and foreign stamps", checks[64])

    def test_changed_expressions_get_counterexamples(self):
        source = history.read_sources()
        for before, after, goal in [
            ("needle>=p.past", "needle>p.past", "rank search"),
            ("needle>p.high", "needle>=p.high", "key search"),
            ("[mid].key<key", "[mid].key<=key", "row search"),
            ("users+1", "users+2", "link adds"),
            ("h.refs[page]-1", "h.refs[page]-2", "release preserves"),
            ("if left==0", "if left!=0", "only the final"),
            ("revision==v.revision", "revision!=v.revision", "released slots"),
            ("last == SIZE_MAX", "last != SIZE_MAX", "fresh stamps"),
        ]:
            self.assertEqual(source.count(before), 1)
            with self.subTest(change=after), self.assertRaisesRegex(ValueError, goal + ".*counterexample"):
                history.verify(source.replace(before, after))

    def test_unmodeled_drift_needs_review(self):
        source = history.read_sources()
        for before, after in [
            ("lo+(hi-lo)/2", "(lo+hi)/2"),
            ("h.free_pages.push(page)", "h.free_pages.push(0)"),
            ("static size_t last;", "size_t last=0;"),
            ("if !active(h,v)", "if active(h,v)"),
            ("h.pages.set(page,b.pages.pop())", "h.pages.set(0,b.pages.pop())"),
        ]:
            self.assertIn(before, source)
            with self.subTest(change=after), self.assertRaisesRegex(ValueError, "review changed"):
                history.verify(source.replace(before, after))
