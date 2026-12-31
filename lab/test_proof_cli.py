"""Keep proof reports and diagnostics on their original output streams."""

import io
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

import z3

from lab import proof_cli, prove_bounds, prove_scan


class ProofCliTests(unittest.TestCase):
    def setUp(self):
        self.out = self.enterContext(patch.object(sys, "stdout", new_callable=io.StringIO))
        self.err = self.enterContext(patch.object(sys, "stderr", new_callable=io.StringIO))

    def test_compiler_option_and_json_report(self):
        with (patch.object(sys, "argv", ["scan", "--compiler", "my compiler"]),
              patch.object(prove_scan, "verify", return_value={"checks": 3}) as verify):
            self.assertEqual(prove_scan.main(), 0)
        verify.assert_called_once_with(compiler="my compiler")
        self.assertEqual(self.out.getvalue(), '{\n  "checks": 3\n}\n')
        self.assertEqual(self.err.getvalue(), "")

    def test_no_compiler_option_for_standalone_models(self):
        verify = Mock(return_value={})
        self.assertEqual(proof_cli.run(verify), 0)
        verify.assert_called_once_with()

    def test_usage_errors_are_not_proof_failures(self):
        with (patch.object(sys, "argv", ["scan", "--compiler"]),
              patch.object(prove_scan, "verify") as verify, self.assertRaises(SystemExit) as caught):
            prove_scan.main()
        self.assertEqual(caught.exception.code, 2)
        verify.assert_not_called()
        self.assertRegex(self.err.getvalue(), r"^usage: .* \[--compiler COMPILER\]\n")  # Python 3.14 names the program differently.
        self.assertEqual(self.out.getvalue(), "")

    def test_expected_errors_only(self):
        for error in (ValueError, OSError, z3.Z3Exception, subprocess.SubprocessError):
            with self.subTest(error=error):
                verify = Mock(side_effect=error("failed"))
                self.assertEqual(proof_cli.run(verify, errors=(subprocess.SubprocessError,)), 1)
        self.assertEqual(self.err.getvalue(), '{"error": "failed"}\n' * 4)
        self.assertEqual(self.out.getvalue(), "")
        with self.assertRaises(subprocess.SubprocessError):
            proof_cli.run(Mock(side_effect=subprocess.SubprocessError))

    def test_only_some_drivers_report_shape_errors(self):
        with (patch.object(sys, "argv", ["proof"]),
              patch.object(prove_bounds, "verify", side_effect=IndexError("shape")),
              patch.object(prove_scan, "verify", side_effect=IndexError("shape"))):
            self.assertEqual(prove_bounds.main(), 1)
            self.assertEqual(self.err.getvalue(), '{"error": "shape"}\n')
            with self.assertRaises(IndexError):
                prove_scan.main()


if __name__ == "__main__":
    unittest.main()
