"""Run the same programs via the standalone Python implementation."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from bootstrap.test_compiler import ProgramChecks, ROOT, build_native
from bootstrap.sources import previous_source


PYTHON = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]


class PythonCompilerTests(ProgramChecks, unittest.TestCase):
    slopc = ROOT / "build/slopc"  # Native parser for projecting real compiler functions.

    @classmethod
    def setUpClass(cls):
        cls.work = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.env = {"PATH": str(cls.work)}

    def compile(self, program, *options):
        source = program.encode() if isinstance(program, str) else program
        return subprocess.run([*PYTHON, *options], input=source, cwd=self.work, env=self.env,
                              capture_output=True, timeout=10)

    def test_primitive_signatures(self):
        from benchmarks.python.slopc import INTERNAL, STANDARD
        from bootstrap.sources import BUILTINS, COMPILER, CURSOR

        for actual, expected in ((STANDARD, BUILTINS), (INTERNAL, COMPILER | CURSOR)):
            self.assertEqual(actual, {name: (result, *args) for name, (args, result) in expected.items()})

    def test_python_build_converges(self):
        # Independent implementations can format C differently. Once the
        # resulting executables run the Slop emitter, its output must agree.
        sources = (ROOT / "build/compiler.slop").read_bytes()
        # Keep Python at f9d9ee0. Its intermediate uses the archived C host
        # and linear lookups, then compiles the full Slop implementation.
        python_c = subprocess.check_output([*PYTHON, "--compiler"], input=previous_source(),
                                           cwd=self.work, env=self.env, timeout=30)
        compiler = self.work / "slopc"
        build_native(python_c, compiler)
        outputs = [
            subprocess.check_output([exe, "--compiler"], input=sources, cwd=self.work,
                                    env=self.env, timeout=30)
            for exe in (compiler, ROOT / "build/slopc")
        ]
        self.assertTrue(outputs[0] and outputs[0] == outputs[1], "different Slop-generated C")
