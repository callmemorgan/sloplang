from unittest import TestCase
from unittest.mock import patch

from benchmarks.verified_python import advance, gap, mid, transfer
from benchmarks.verified_python.verify import EXAMPLES, HERE, NAMES, verify
from lab.slop import Check, MAX, Rejected, z3


def source(name):
    return (HERE / f"{name}.py").read_text()


class ScalarProofs(TestCase):
    def test_all_with_live_references(self):
        for name in NAMES:
            with self.subTest(name=name):
                Check((EXAMPLES / f"{name}.slop").read_text()).verify()
                verify(name, source(name))

    def test_callable_examples(self):
        self.assertEqual(mid.mid(1, MAX), (1 + MAX) // 2)
        self.assertEqual(gap.gap(0, MAX), MAX)
        self.assertEqual(advance.advance(MAX, MAX), MAX)
        self.assertEqual(transfer.transfer(MAX, 1, MAX - 1), (1, MAX))

    def reject(self, name, old, new, reason):
        original = source(name)
        changed = original.replace(old, new, 1)
        self.assertNotEqual(original, changed)
        with self.assertRaises(Rejected) as caught:
            verify(name, changed)
        detail = caught.exception.diagnostic
        self.assertEqual(detail["error"], reason, detail)
        return detail.get("inputs")

    def test_wrong_value_and_intermediate_overflow(self):
        body = "return lo + (hi - lo) // 2"
        bad = self.reject("mid", body, "return lo", "postcondition")
        self.assertNotEqual(bad["lo"], mid.mid(**bad))
        bad = self.reject("mid", body, "return (lo + hi) // 2", "out_of_range")
        self.assertGreater(bad["lo"] + bad["hi"], MAX)
        bad = self.reject("advance", "return i if i == limit else i + 1", "return i + 1", "out_of_range")
        self.assertEqual(bad, {"i": MAX, "limit": MAX})
        self.reject("gap", "return x - y if x >= y else y - x", "return x - y", "out_of_range")
        self.reject("transfer", "return src - n, dst + n", "return src, dst", "postcondition")

    def test_weaker_or_stronger_contract_rejected(self):
        self.reject("mid", "lo <= hi", "lo < hi", "precondition_mismatch")
        self.reject("transfer", " and dst + n <= 4294967295", "", "precondition_mismatch")
        self.reject("mid", "out == (lo + hi) // 2", "lo <= out <= hi", "postcondition_mismatch")

    def test_unsupported_or_inconclusive(self):
        self.reject("mid", "return lo", "return int(lo)", "unsupported_python")
        self.reject("mid", "return lo", "return out", "unsupported_python")
        self.reject("mid", "def mid", "@other\ndef mid", "unsupported_python")
        self.reject("mid", "return lo", "return lo // 0", "unsupported_python")
        with patch.object(z3.Solver, "check", return_value=z3.unknown):
            with self.assertRaisesRegex(Rejected, "unknown"):
                verify("mid", source("mid"))
