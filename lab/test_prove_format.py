"""Check the number_text proof and expose mistakes in its two loops."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import z3

from lab import prove_format as proof


class FormatProof(unittest.TestCase):
    def test_all_decimal_lengths_on_both_targets(self):
        output = subprocess.check_output([sys.executable, "-B", "-m", "lab.prove_format"],
                                         cwd=proof.SOURCE.parents[1], timeout=30)
        direct = subprocess.check_output([sys.executable, "-B", proof.__file__],
                                         cwd=proof.SOURCE.parents[2], timeout=30)
        self.assertEqual(output, direct)
        report = json.loads(output)
        self.assertEqual(report["number_text_sha256"], proof.FORMATTER)
        self.assertEqual(set(report["checks"]), {"32", "64"})
        for bits, result in report["checks"].items():
            maximum = 2**int(bits) - 1
            digits = len(str(maximum))
            self.assertEqual(result["usize_max"], maximum)
            self.assertEqual(result["decimal_lengths"], digits)
            self.assertIn("all inputs covered", result["goals"])
            self.assertIn("zero stops both loops and writes one zero", result["goals"])
            for k in range(1, digits+1):
                self.assertIn(f"split {k}-digit input", result["goals"])
                if k < digits:
                    self.assertIn(f"reverse {k}-digit prefix", result["goals"])
                    self.assertIn(f"undo reversal of {k}-digit prefix", result["goals"])

    def test_broken_models_produce_counterexamples(self):
        for name, broken, reason in (
            ("split", lambda n: (n, 48 + n % 10), "split"),
            ("reverse", lambda p, r, c: (p >= 0, p / 10, r * 10 + p % 10, c + 1), "zero stops"),
            ("reverse", lambda p, r, c: (p > 0, p, r * 10 + p % 10, c + 1), "reverse"),
            ("reverse", lambda p, r, c: (p > 0, p / 10, r * 100 + p % 10, c + 1), "reverse"),
            # Using the saved value as a guard loses zeroes in numbers such as 100.
            ("emit", lambda r, c: (r > 0, 48 + r % 10, r / 10, c - 1), "undo reversal"),
            ("emit", lambda r, c: (c > 0, 49 + r % 10, r / 10, c - 1), "undo reversal"),
            ("emit", lambda r, c: (c > 0, 48 + r % 10, r / 10, c), "undo reversal"),
        ):
            for bits in (32, 64):
                with (
                    self.subTest(name=name, bits=bits, broken=broken),
                    patch.object(proof, name, broken),
                    self.assertRaisesRegex(ValueError, reason + ".*counterexample"),
                ):
                    proof.check_width(bits)

    def test_changed_or_ambiguous_function_requires_review(self):
        data = proof.SOURCE.read_bytes().replace(b"\r\n", b"\n")
        with patch.object(Path, "read_bytes", return_value=data.replace(b"\n", b"\r\n")):
            proof.check_source()
        for changed in (data.replace(b"prefix = n/10", b"prefix = n"), data + data, b""):
            with (
                patch.object(Path, "read_bytes", return_value=changed),
                self.assertRaisesRegex(ValueError, "review changed number_text"),
            ):
                proof.verify()

    def test_unreachable_and_unknown_are_not_proofs(self):
        for answers, reason in (([z3.unsat], "reachable path"), ([z3.sat, z3.unknown], "unknown")):
            with (
                patch.object(z3.Solver, "check", side_effect=answers),
                self.assertRaisesRegex(ValueError, reason),
            ):
                proof.check_width(64)


if __name__ == "__main__":
    unittest.main()
