"""Check the integer proof and seek counterexamples to weakened guards."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import z3

from lab import prove_integers as proof


class IntegerProof(unittest.TestCase):
    def test_offline_job(self):
        data = subprocess.check_output([sys.executable, "-B", "-m", "lab.prove_integers"],
                                       cwd=proof.ROOT, timeout=30)
        direct = subprocess.check_output([sys.executable, "-B", proof.__file__],
                                         cwd=proof.ROOT.parent, timeout=30)
        self.assertEqual(data, direct)
        report = json.loads(data)
        self.assertEqual(report["runtime_helpers_sha256"], proof.HELPERS)
        self.assertTrue(report["requires"] and report["assumes"] and report["unproved"])
        signed = report["checks"]["signed"]
        self.assertIn("add threshold fits", signed)
        self.assertIn("sub guard exact", signed)
        self.assertIn("negation guard exact", signed)
        self.assertIn("division and remainder reject MIN / -1 even with zero remainder", signed)
        self.assertEqual(sum(g.startswith("multiplication guard exact") for g in signed), 4)
        self.assertIn("multiplication guard exact", report["checks"]["unsigned"])
        for checks in report["checks"].values():
            self.assertIn("division and remainder reject zero", checks)

    def test_signed_counterexamples(self):
        add, sub, mul = proof.signed_add, proof.signed_sub, proof.signed_mul

        def skip_negative_pair(a, b, q):
            return z3.Or(z3.And(a < 0, b < 0), mul(a, b, q))

        for name, change, goal in (
            ("signed_add", lambda a, b, lo, hi: (hi - b, a <= hi - b), "add threshold"),
            ("signed_add", lambda a, b, lo, hi: (add(a, b, lo, hi)[0], a <= hi - b), "add guard"),
            ("signed_sub", lambda a, b, lo, hi: (lo + b, a >= lo + b), "sub threshold"),
            ("signed_sub", lambda a, b, lo, hi: (sub(a, b, lo, hi)[0], a >= lo + b), "sub guard"),
            ("mul_threshold", lambda a, b, lo, hi: (lo, a), "multiplication threshold"),
            ("signed_mul", lambda a, b, q: z3.Or(a < 0, mul(a, b, q)), "multiplication guard"),
            ("signed_mul", lambda a, b, q: z3.Or(b < 0, mul(a, b, q)), "multiplication guard"),
            ("signed_mul", skip_negative_pair, "a < 0, b <= 0"),
            ("signed_div_rem", lambda a, b, lo: b != 0, "reject MIN"),
            ("signed_div_rem", lambda a, b, lo: z3.And(b != 0, a != lo), "remainder guard exact"),
            ("signed_div_rem", lambda a, b, lo: z3.Or(a != lo, b != -1), "reject zero"),
        ):
            with (self.subTest(name=name, goal=goal), patch.object(proof, name, change),
                  self.assertRaisesRegex(ValueError, goal + ".*counterexample")):
                proof.check_signed()

    def test_unsigned_counterexamples(self):
        for name, change, goal in (
            ("unsigned_mul", lambda a, b, q: a <= q, "zero multiplier"),
            ("unsigned_mul", lambda a, b, q: z3.Or(b == 0, a < q), "multiplication guard"),
            ("unsigned_div_rem", lambda b: b >= 0, "reject zero"),
        ):
            with (self.subTest(name=name, goal=goal), patch.object(proof, name, change),
                  self.assertRaisesRegex(ValueError, goal + ".*counterexample")):
                proof.check_unsigned()

    def test_rejects_vacuous_and_unknown_goals(self):
        with (patch.object(proof, "truncation", return_value=False),
              self.assertRaisesRegex(ValueError, "reachable path")):
            proof.check_signed()
        with (patch.object(z3.Solver, "check", side_effect=[z3.sat, z3.unknown]),
              self.assertRaisesRegex(ValueError, "unknown")):
            proof.check_signed()

    def test_reviewed_sections(self):
        source = (proof.ROOT / "bootstrap/integers.h").read_bytes().replace(b"\r\n", b"\n")
        for before, after in (
            (b"hi - b", b"hi + b"), (b"lo + b", b"lo - b"), (b"hi / a", b"lo / a"),
            (b"b != -1", b"b != 1"), (b"a % b", b"a / b"), (b"INT16_MIN", b"INT32_MIN"),
            (b"!b ||", b"b ||"), (b"PTRDIFF_MAX", b"SIZE_MAX"),
        ):
            with (self.subTest(before=before),
                  patch.object(Path, "read_bytes", return_value=source.replace(before, after)),
                  self.assertRaisesRegex(ValueError, "review changed integer")):
                proof.verify()
        for edit in (source.replace(b"\n", b"\r\n"), source.replace(b"buf[20]", b"buf[21]")):
            with patch.object(Path, "read_bytes", return_value=edit):
                self.assertEqual(proof.source_digest(), proof.HELPERS)


if __name__ == "__main__":
    unittest.main()
