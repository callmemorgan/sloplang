"""Run the same programs via the standalone Python implementation."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from bootstrap.program_test import ROOT
from bootstrap.test_compiler import ProgramChecks, build_native
from bootstrap.sources import lower_previous, previous_source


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
        from bootstrap.sources import BUILTINS, COMPILER, CURSOR, NATIVE_ONLY

        self.assertTrue(BUILTINS.keys().isdisjoint(NATIVE_ONLY))
        for actual, expected in ((STANDARD, BUILTINS), (INTERNAL, COMPILER | CURSOR)):
            self.assertEqual(actual, {name: (result, *args) for name, (args, result) in expected.items()})

    def test_historical_syntax_expansion(self):
        # Run the result with the frozen compiler. Both copies of the shared
        # arm need the inner guard, while the string must remain unchanged.
        source = b"""
type NodeKind = KCall | KName | KField
type Type = TNamed(Bytes)
fn kind_of(k:NodeKind)->usize = match k { KCall => 1, KName => 2, KField => 3 }
fn text_of(t:Type)->Bytes = match t { TNamed(s) => s }
fn same_kind(a b:NodeKind)->Bool = kind_of(a)==kind_of(b)
fn same_type(a b:Type)->Bool = text_of(a)==text_of(b)
fn show(k:NodeKind,t:Type)->Unit = {
 if k!=KCall {
  match k {
   KCall => print_line("unexpected"),
   KName | KField => { if t==TNamed("ok") { print_line("if a { k==KName }") } }
  }
 }
 if KName==k then print_line("name") else ()
 if k==KCall // then in a comment
 { print_line("call") } else if k==KField { print_line("field") }
 else { print_line("other") }
}
fn main()->Unit = {
 show(KName,TNamed("ok"))
 show(KField,TNamed("ok"))
 show(KCall,TNamed("ok"))
 show(KField,TNamed("no"))
}
"""
        result = self.execute(lower_previous(source, PYTHON))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b"if a { k==KName }\nname\nother\nif a { k==KName }\nfield\ncall\nfield\n")

    def test_python_build_converges(self):
        # Independent implementations can format C differently. Once the
        # resulting executables run the Slop emitter, its output must agree.
        sources = (ROOT / "build/compiler.slop").read_bytes()
        # Keep Python at f9d9ee0. It builds the adapter and the intermediate
        # compiler, which then reads the full Slop implementation.
        python_c = subprocess.check_output([*PYTHON, "--compiler"], input=previous_source(PYTHON),
                                           cwd=self.work, env=self.env, timeout=30)
        compiler = self.work / "slopc"
        build_native(python_c, compiler)
        outputs = [
            subprocess.check_output([exe, "--compiler"], input=sources, cwd=self.work,
                                    env=self.env, timeout=30)
            for exe in (compiler, ROOT / "build/slopc")
        ]
        self.assertTrue(outputs[0] and outputs[0] == outputs[1], "different Slop-generated C")
