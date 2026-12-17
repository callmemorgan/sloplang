"""Run the native suite through the public launcher, including its error paths."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SLOP = ROOT / "slop"


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="slop suite ")))
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.tmp = self.root / "temp"
        self.tmp.mkdir()
        self.env = dict(os.environ, TMPDIR=str(self.tmp), PYTHON="/missing")
        self.suite = self.root / "a suite.tsv"

    def write(self, name, contents):
        path = self.bin / name
        path.write_text("#!/bin/sh\n" + contents + "\n")
        path.chmod(0o755)
        return path

    def invoke(self, *args, status=0, built=True):
        flags = ["--built", self.bin] if built else []
        p = subprocess.run([SLOP, "test", "--suite", self.suite, *flags, *args], cwd=self.root,
                           env=self.env, capture_output=True, timeout=30)
        self.assertEqual((p.returncode, list(self.tmp.iterdir())), (status, []), (p.stdout, p.stderr))
        return p

    def test_default_names_and_filter(self):
        lines = subprocess.check_output([SLOP, "test", "--list"], cwd=ROOT).splitlines()
        self.assertEqual(len(set(lines)), 12)
        self.assertEqual(lines[:2], [b"hello", b"factorial"])
        result = subprocess.check_output([SLOP, "test", "reply", "hello", "reply"], cwd=ROOT, timeout=30)
        self.assertEqual(result, b"PASS hello\nPASS reply\n2/2 passed\n")

    def test_compile_from_sources_and_check_binary_data(self):
        (self.root / "helper.slop").write_text("pub fn code()->usize = 19")
        (self.root / "a script.slop").write_text("""
use helper.{code}
fn main(in s:[u8])->usize = {
  print_bytes(s)
  for i in 0..argc() { err_line(arg(i)) }
  code()
}
""")
        self.suite.write_bytes(
            b"# comments and empty lines\r\n\r\n"
            b"one\ta script.slop\t\\x00a\\xff\\t\\r\\n\t\\x00a\\xff\\t\\r\\n\t"
            b"two words\\n$(touch BAD)\\n\\n\t19\ttwo words\t$(touch BAD)\t")
        result = self.invoke("--root", ".", "--timing", built=False)
        self.assertFalse((self.root / "BAD").exists())
        self.assertRegex(result.stdout, rb"^PASS one  \d+ ms\n1/1 passed\n$")
        self.assertEqual(result.stderr, b"")

    def test_check_all_rows_before_running_any_test(self):
        self.write("first", "touch started")
        row = "first\ttest.slop\t\t\t\t0\n"
        for malformed, error in [
            (row, b"duplicate test"), ("second\tx\t", b"expected name"),
            ("bad\tx\t\\q\t\t\t0", b"unknown escape"), ("bad\tx\t\\xg0\t\t\t0", b"hex escape"),
            ("bad\tx\t\t\t\t256", b"status"), ("bad\tx\t\t\t\t9b", b"status"),
            ("../bad\tx\t\t\t\t0", b"invalid name"), ("bad\tx\t\t\t\t0\t\\x00", b"NUL"),
        ]:
            with self.subTest(row=malformed):
                self.suite.write_text(row + malformed)
                self.assertIn(error, self.invoke("first", status=2).stderr)
        self.suite.write_text(row)
        self.assertIn(b"unknown test", self.invoke("first", "other", status=2).stderr)
        self.assertEqual(self.invoke("--list").stdout, b"first\n")
        self.assertFalse((self.root / "started").exists())

    def test_missing_empty_or_invalid_suite(self):
        self.assertIn(b"cannot read suite", self.invoke(status=2).stderr)
        self.suite.write_text("# empty\n")
        self.assertIn(b"empty suite", self.invoke(status=2).stderr)
        self.assertIn(b"unknown test option", self.invoke("--bogus", status=2).stderr)
        self.assertIn(b"expected a value", self.invoke("--root", status=2).stderr)

    def test_failures_compare_both_streams_and_exit_then_continue(self):
        self.suite.write_text("mismatch\tx\t\tok\\n\t\t0\n"
                              "error\tx\t\t\ta\t0\nstatus\tx\t\t\t\t0\n"
                              "last\tx\t\t\t\t0\n")
        self.write("mismatch", "printf ok")
        self.write("error", "printf b >&2")
        self.write("status", "exit 13")
        self.write("last", "exit 0")
        p = self.invoke(status=1)
        self.assertIn(b"stdout byte 2 expected 10, got EOF", p.stdout)
        self.assertIn(b"stderr byte 0 expected 97, got 98", p.stdout)
        self.assertIn(b"expected exit 0, got 13", p.stdout)
        self.assertTrue(p.stdout.endswith(b"PASS last\n1/4 passed\n"))

    def test_build_or_launch_error_is_distinct_from_failed_test(self):
        self.suite.write_text("missing\tnot-there.slop\t\t\t\t127\n")
        self.assertIn(b"could not start", self.invoke(status=2).stdout)
        self.assertIn(b"build failed", self.invoke(built=False, status=2).stdout)

    def test_capture_does_not_deadlock_when_both_streams_are_large(self):
        self.write("copy", "tee /dev/stderr")
        text = "0123456789" * 20000
        self.suite.write_text(f"copy\tx\t{text}\t{text}\t{text}\t0\n")
        self.assertIn(b"PASS copy", self.invoke().stdout)

    def test_process_effect_is_visible_and_native_only(self):
        source = b"""fn work()->usize !{io,alloc,state,process} =
 proc_capture(strings(),0,"",buffer(),buffer())
fn main()->Unit = print_num(work())
"""
        def compile_program(data, *flags):
            return subprocess.run([ROOT / "build/slopc", "--json", *flags],
                                  input=data, capture_output=True, timeout=10)
        index = json.loads(compile_program(source, "--index").stdout)
        self.assertIn("process", index[-1]["effects"])
        for data, flags, code in (
            (source.replace(b",process", b""), [], "missing_effect"),
            (source, ["--target", "wasm32-wasi"], "unsupported_target"),
        ):
            p = compile_program(data, *flags)
            self.assertEqual((p.returncode, p.stdout), (1, b""), p.stderr)
            self.assertEqual(json.loads(p.stderr)["code"], code)
