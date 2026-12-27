"""Compile the small programs of the tests here and build them with the runtime."""

import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

from bootstrap.sources import HERE, compiler_path


ROOT = HERE.parent
STRICT = ["-Wall", "-Wextra", "-Werror", "-pedantic"]
PYTHON_COMPILER = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]


def c_compiler():
    return shlex.split(os.environ.get("CC", "cc"))


CC = c_compiler()


def build_c(exe, source, *flags, timeout=60):
    # A test can choose another compiler for a while.
    subprocess.run([*c_compiler(), "-std=c11", "-O2", "-pthread", "-I", HERE, *flags, "-x", "c", "-", "-lm", "-o", exe],
                   input=source, check=True, timeout=timeout)


class Programs:
    """Mix this into a TestCase and set `compiler` to test another one."""
    compiler = [compiler_path()]

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.exe = self.work / "program"

    def compile(self, source, *flags):
        return subprocess.run([*self.compiler, *flags], cwd=self.work, input=source.encode(),
                              capture_output=True, timeout=10)

    def generated(self, source, *flags):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        self.assertTrue(result.stdout)
        return result.stdout

    def reject(self, source, *flags, reason=None):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertRegex(result.stderr, rb"(syntax|compile|module) \d+ \d+ .+")
        self.assertNotIn(b"Traceback", result.stderr)
        if reason:
            self.assertIn(reason, result.stderr)
        return result.stderr
