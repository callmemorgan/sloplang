"""Run the native suite through the public launcher, including its error paths."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
import json
import os
from pathlib import Path
import random
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import unittest

from bootstrap.test_packages import digest


ROOT = Path(__file__).resolve().parents[1]
REAL_CC = shutil.which("cc")


def setUpModule():
    """Use a copy so that tests can replace tools without disturbing the checkout."""
    global SLOP
    folder = tempfile.TemporaryDirectory(prefix="slop copy ")
    unittest.addModuleCleanup(folder.cleanup)
    SLOP = install(Path(folder.name) / "slop") / "slop"


def install(root):
    (root / "build").mkdir(parents=True)
    (root / "tools").mkdir()
    for name in ("slop", "tools/command.ld", "build/slopc", "build/slop-test", "build/slop-verify"):
        shutil.copy2(ROOT / name, root / name)
    shutil.copytree(ROOT / "bootstrap", root / "bootstrap", ignore=shutil.ignore_patterns("*.py", "__pycache__"))
    for name in ("std", "lab", "compiler"):
        (root / name).symlink_to(ROOT / name)
    return root


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="slop suite ")))
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.tmp = self.root / "temp"
        self.tmp.mkdir()
        self.env = dict(os.environ, TMPDIR=str(self.tmp), PYTHON="/missing")
        # The copy has its own compiler.
        self.env.pop("SLOPC", None)
        self.suite = self.root / "a suite.tsv"

    def write(self, name, contents):
        path = self.bin / name
        path.write_text("#!/bin/sh\n" + contents + "\n")
        path.chmod(0o755)
        return path

    def invoke(self, *args, status=0, built=True):
        flags = ["--built", self.bin] if built else []
        p = subprocess.run([SLOP, "test", "--no-verify", "--suite", self.suite, *flags, *args], cwd=self.root,
                           env=self.env, capture_output=True, timeout=30)
        self.assertEqual((p.returncode, list(self.tmp.iterdir())), (status, []), (p.stdout, p.stderr))
        return p

    def test_default_names_and_filter(self):
        lines = subprocess.check_output([SLOP, "test", "--list"], cwd=ROOT).splitlines()
        self.assertEqual(len(set(lines)), 40)
        self.assertIn(b"cheapest", lines)
        self.assertIn(b"check_utf8", lines)
        self.assertIn(b"text", lines)
        self.assertIn(b"inspect_file", lines)
        self.assertIn(b"copy_file", lines)
        self.assertIn(b"adjust", lines)
        self.assertIn(b"row_error", lines)
        self.assertIn(b"pipeline", lines)
        self.assertIn(b"stream", lines)
        self.assertIn(b"sum_even", lines)
        self.assertIn(b"threshold", lines)
        self.assertIn(b"worker_filter", lines)
        self.assertIn(b"workers", lines)
        self.assertIn(b"history", lines)
        self.assertIn(b"report", lines)
        self.assertIn(b"status", lines)
        self.assertIn(b"accumulate", lines)
        self.assertIn(b"inventory", lines)
        self.assertEqual(lines[:2], [b"hello", b"factorial"])
        result = subprocess.check_output([SLOP, "test", "--no-verify", "reply", "hello", "reply"], cwd=ROOT, timeout=30)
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

    def test_help_and_option_errors_use_separate_streams(self):
        help_text = subprocess.run([SLOP, "test", "--help"], cwd=self.root, env=self.env,
                                   capture_output=True, check=True, timeout=5)
        self.assertTrue(help_text.stdout.startswith(b"usage: slop test "))
        self.assertFalse(help_text.stderr)
        for args in (("--bogus",), ("--suite", "other"), ("--built", "other"),
                     ("--root", ".", "--root", "other"), ("--std-root", ".", "--std-root", "other")):
            with self.subTest(args=args):
                result = self.invoke(*args, status=2)
                self.assertFalse(result.stdout)
                self.assertTrue(result.stderr.endswith(help_text.stdout), result.stderr)
                self.assertIn(args[0].encode(), result.stderr.splitlines()[0])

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

    def test_a_mismatch_shows_the_line(self):
        cases = {
            "json": (b'{"a":1}\n', b'{"a":2}\n', r'byte 5 expected 49, got 50: line 1 expected "{"a":1}\n", got "{"a":2}\n"'),
            "third": (b"x\ny\nsum 2\n", b"x\ny\nsum 1\nz\n", r'byte 8 expected 50, got 49: line 3 expected "sum 2\n", got "sum 1\n"'),
            "short": (b"ab\n", b"ab", r'byte 2 expected 10, got EOF: line 1 expected "ab\n", got "ab"'),
            "extra": (b"one\n", b"one\ntwo\n", r'byte 4 expected EOF, got 116: line 2 expected nothing, got "two\n"'),
            "empty": (b"one\n", b"", r'byte 0 expected 111, got EOF: line 1 expected "one\n", got nothing'),
            "breaks": (b"a\tb\\\r\n", b"a\tb\\\n", r'byte 4 expected 13, got 10: line 1 expected "a\tb\\\r\n", got "a\tb\\\n"'),
            "binary": (b"a\0\xff\x1b\n", b"a\0\xfe\x7f\n", r'byte 2 expected 255, got 254: line 1 expected "a\x00\xff\x1b\n", got "a\x00\xfe\x7f\n"'),
            # A long line is cut on both sides, but never inside a character.
            "long": (b"a" * 90 + b"b" * 90, b"a" * 90 + b"c" * 90, 'byte 90 expected 98, got 99: line 1 expected ..."%s"..., got ..."%s"...' % ("a" * 40 + "b" * 40, "a" * 40 + "c" * 40)),
            "marks": (("\N{EURO SIGN}" * 30 + "x" + "\N{EURO SIGN}" * 30).encode(), ("\N{EURO SIGN}" * 30 + "y").encode(),
                      'byte 90 expected 120, got 121: line 1 expected ..."%s"..., got ..."%s"' % (r"\xe2\x82\xac" * 13 + "x" + r"\xe2\x82\xac" * 13, r"\xe2\x82\xac" * 13 + "y")),
        }
        escaped = {name: "".join(f"\\x{byte:02x}" for byte in wanted) for name, (wanted, _, _) in cases.items()}
        self.suite.write_text("".join(f"{name}\tx\t\t{text}\t\t0\n" for name, text in escaped.items()))
        for name, (_, found, _) in cases.items():
            (self.root / f"{name}.out").write_bytes(found)
            self.write(name, f"cat {shlex.quote(str(self.root / name))}.out")
        self.assertEqual(self.invoke(status=1).stdout.decode().splitlines(), [*(f"FAIL {name}  stdout {told}" for name, (_, _, told) in cases.items()), f"0/{len(cases)} passed"])

    def test_unicode_separators_stay_in_the_mismatch(self):
        self.suite.write_text("t\tx\t\t\t\t0\n")
        for mark in ("\u2028", "\u2029", "\u0085"):
            with self.subTest(mark=mark):
                self.write("t", f"printf '{mark}PASS t'")
                output = self.invoke(status=1).stdout.decode("ascii")
                escaped = "".join(f"\\x{byte:02x}" for byte in mark.encode())
                self.assertIn(f'got "{escaped}PASS t"\n0/1 passed\n', output)
                self.assertEqual(len(output.splitlines()), 2)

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
        source = b"""use std.process.{capture_for,Report}
fn work(in cmd:Vec[Bytes])->Report !{io,alloc,state,clock,process} =
 capture_for(cmd,"",0)
fn main()->Unit = ()
"""
        def compile_program(data, *flags):
            return subprocess.run([ROOT / "build/slopc", "--json", "--file", ROOT / "examples/hello.slop",
                                   "--overlay-stdin", *flags],
                                  input=data, capture_output=True, timeout=10)
        index = json.loads(compile_program(source, "--index").stdout)
        self.assertIn("process", next(row for row in index if row["name"] == "work")["effects"])
        for data, flags, code in (
            (source.replace(b",process", b""), [], "missing_effect"),
            (source, ["--target", "wasm32-wasi"], "unsupported_target"),
        ):
            p = compile_program(data, *flags)
            self.assertEqual((p.returncode, p.stdout), (1, b""), p.stderr)
            self.assertEqual(json.loads(p.stderr)["code"], code)

    def test_deadline_and_crash_are_not_exit_codes(self):
        self.suite.write_text("normal\tx\t\t\t\t124\n"
                              "die\tx\t\t\t\t143\n"
                              "sleepy\tx\t\t\t\t124\n"
                              "last\tx\t\t\t\t0\n")
        self.write("normal", "exit 124")
        self.write("die", "kill -TERM $$")
        self.write("sleepy", "exec 1>&- 2>&-; exec sleep 20")
        self.write("last", "exit 0")
        p = self.invoke("--timeout", "2000", status=1)
        self.assertEqual(p.stdout, b"PASS normal\nCRASH die  signal 15  attempt 1 interrupted, result unknown\n"
                                   b"TIMEOUT sleepy  attempt 1 interrupted, result unknown\nPASS last\n2/4 passed\n")
        for value in ["0", "-1", "99999999999999", "3.5", "", "3600001"]:
            self.assertIn(b"timeout", self.invoke("--timeout", value, status=2).stderr)

    def test_timeout_kills_the_group_and_drains_open_streams(self):
        # A descendant retains both pipes. Its delayed marker must never be written.
        self.write("slow", "(sleep 0.5; touch late) &\nwait")
        self.write("other", "sleep 0.6; test ! -f late")
        self.suite.write_text("slow\tx\t\t\t\t0\n")
        self.assertIn(b"TIMEOUT slow", self.invoke("--timeout", "100", status=1).stdout)
        self.suite.write_text("other\tx\t\t\t\t0\n")
        self.assertIn(b"PASS other", self.invoke().stdout)
        self.assertFalse((self.root / "late").exists())

    def test_output_limit_is_live_and_independent_for_each_pipe(self):
        for suffix in ("", " >&2"):
            with self.subTest(stream=suffix):
                self.write("noisy", "exec yes X" + suffix)
                self.suite.write_text("noisy\tx\t\t\t\t0\n")
                p = self.invoke("--timeout", "3000", status=1)
                self.assertEqual(p.stdout, b"OUTPUT LIMIT noisy  attempt 1 interrupted, result unknown\n0/1 passed\n")

    def test_termination_reaps_worker_and_cleans_private_directory(self):
        self.check_worker_shutdown(interrupt=False)

    def test_terminal_interrupt_reaps_the_worker_without_a_shell_diagnostic(self):
        self.check_worker_shutdown(interrupt=True)

    def check_worker_shutdown(self, *, interrupt):
        import time
        self.write("active", "echo $$ > active.pid; exec sleep 60")
        self.suite.write_text("active\tx\t\t\t\t0\n")
        with subprocess.Popen([SLOP, "test", "--no-verify", "--suite", self.suite, "--built", self.bin],
                              cwd=self.root, env=self.env, start_new_session=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as parent:
            marker = self.root / "active.pid"
            pid = None
            try:
                end = time.monotonic() + 5
                while not (marker.is_file() and marker.stat().st_size) and time.monotonic() < end:
                    time.sleep(0.01)
                pid = int(marker.read_text())
                if interrupt:
                    # Ctrl-C reaches the launcher's entire foreground group.
                    os.killpg(parent.pid, signal.SIGINT)
                else:
                    parent.terminate()
                output = parent.communicate(timeout=5)
                self.assertEqual((parent.returncode, output), (130, (b"", b"")))
                with self.assertRaises(ProcessLookupError):
                    os.kill(pid, 0)
                self.assertEqual(list(self.tmp.iterdir()), [])
            finally:
                # The launcher and runner share one group. Capture starts
                # the worker in its own group within this private session.
                with suppress(ProcessLookupError):
                    os.killpg(parent.pid, signal.SIGKILL)
                with suppress(ProcessLookupError):
                    if pid and os.getsid(pid) == parent.pid:
                        os.killpg(pid, signal.SIGKILL)

    def test_borrowed_data_cannot_be_a_child_input(self):
        data = b"""use std.process.{capture_for}
fn main()->Unit = {
 let cmd=Vec[Bytes]()
 let mut b=byte_vec()
 let view=vec_view(b)
 let report=capture_for(cmd,view,40)
}
"""
        command = [ROOT / "build/slopc", "--json", "--file", ROOT / "examples/hello.slop", "--overlay-stdin"]
        p = subprocess.run(command, input=data, capture_output=True)
        self.assertEqual((p.returncode, p.stdout), (1, b""))
        issue = json.loads(p.stderr)
        self.assertEqual((issue["code"], issue["actual"], issue["argument"]), ("byte_loan", "ByteView", 2))
        self.assertIn("vec_bytes(view)", issue["message"])
        fixed = subprocess.run(command, input=data.replace(b",view,", b",vec_bytes(view),"), capture_output=True)
        self.assertEqual((fixed.returncode, fixed.stderr), (0, b""))

    def test_worker_loss_does_not_implicitly_replay_side_effects(self):
        self.suite.write_text("charge\tx\t\t\t\t0\nsibling\tx\t\tgood\\n\t\t0\n")
        self.write("charge", "echo billed >> account; kill -KILL $$")
        self.write("sibling", "echo good")
        p = self.invoke("--retry-safe", "sibling", status=1)
        self.assertEqual((self.root / "account").read_text(), "billed\n")
        self.assertIn(b"CRASH charge  signal 9  attempt 1 interrupted, result unknown\n", p.stdout)
        self.assertTrue(p.stdout.endswith(b"PASS sibling\n1/2 passed\n"))
        self.assertNotIn(b"retrying", p.stdout)

    def test_explicit_restart_preserves_history_but_counts_one_job(self):
        self.suite.write_text("repeat\tx\tabc\tabc\t\t0\n")
        for failure in ("kill -KILL $$", "exec sleep 20"):
            with self.subTest(failure=failure):
                self.write("repeat", f"if ! test -f seen; then touch seen; {failure}; fi; cat")
                p = self.invoke("--retry-safe", "repeat", "--timeout", "2000")
                self.assertIn(b"attempt 1 interrupted, result unknown, retrying", p.stdout)
                self.assertTrue(p.stdout.endswith(b"PASS repeat  attempt 2\n1/1 passed\n"))
                (self.root / "seen").unlink()

    def test_bad_outputs_and_normal_failures_never_restart(self):
        self.suite.write_text("bad\tx\t\tgood\\n\t\t0\n")
        for command in ("echo wrong", "exit 1", "exec yes"):
            with self.subTest(command=command):
                self.write("bad", "echo ran >> trace; " + command)
                p = self.invoke("--retry-safe", "bad", "--retries", "3", status=1)
                self.assertEqual((self.root / "trace").read_text(), "ran\n")
                (self.root / "trace").unlink()
                self.assertNotIn(b"retrying", p.stdout)

    def test_restart_budget_and_explicit_opt_in(self):
        self.suite.write_text("bad\tx\t\t\t\t0\nnext\tx\t\t\t\t0\n")
        self.write("bad", "echo loss >> count; kill -KILL $$")
        self.write("next", ":")
        for options in (["--retries", "1"], ["--retry-safe", "missing"], ["--retry-safe", "bad", "next"],
                        ["--retry-safe", "bad", "--retries", "4"], ["--retry-safe", "bad", "--retries", "-1"]):
            self.invoke(*options, status=2)
        self.assertFalse((self.root / "count").exists())
        for budget in (0, 1, 3):
            p = self.invoke("--retry-safe", "bad", "--retries", str(budget), status=1)
            self.assertEqual((self.root / "count").read_text(), "loss\n" * (budget + 1))
            (self.root / "count").unlink()
            self.assertEqual(p.stdout.count(b"retrying"), budget)
            self.assertTrue(p.stdout.endswith(b"PASS next\n1/2 passed\n"))

    def test_parallel_peers_really_overlap_and_keep_reports_ordered(self):
        self.suite.write_text("slow\tx\t\tfirst\\n\t\t0\nfast\tx\t\tsecond\\n\t\t0\n")
        self.write("slow", "touch started; while ! test -f ready; do sleep 0.01; done; echo first")
        self.write("fast", "while ! test -f started; do sleep 0.01; done; echo second; touch ready")
        p = self.invoke("--jobs", "2", "--timeout", "2000")
        self.assertEqual(p.stdout, b"PASS slow\nPASS fast\n2/2 passed\n")
        self.assertEqual(self.invoke("--jobs", "1").stdout, p.stdout)

    def test_worker_dies_after_start_without_restarting_a_sibling(self):
        self.suite.write_text("killed\tx\t\t\t\t0\nok\tx\t\tok\\n\t\t0\n")
        self.write("killed", "echo $$ > worker.pid; exec sleep 10")
        self.write("ok", """echo once >> trace
while ! test -s worker.pid; do sleep 0.01; done
kill -KILL "$(cat worker.pid)"
sleep 0.1
echo ok""")
        p = self.invoke("--jobs", "2", "--timeout", "2000", status=1)
        self.assertIn(b"CRASH killed  signal 9  attempt 1 interrupted, result unknown", p.stdout)
        self.assertTrue(p.stdout.endswith(b"PASS ok\n1/2 passed\n"))
        self.assertEqual((self.root / "trace").read_bytes(), b"once\n")

    def test_multiple_windows_retries_and_per_worker_deadlines(self):
        self.suite.write_text("slow\tx\t\t\t\t0\nok\tx\t\tok\\n\t\t0\n"
                              "retry\tx\t\tready\\n\t\t0\nlast\tx\t\t\t\t0\n")
        self.write("slow", "exec sleep 10")
        self.write("ok", "echo ok")
        self.write("retry", "if ! test -f tried; then touch tried; kill -TERM $$; fi; echo ready")
        self.write("last", "echo once >> trace")
        outputs = []
        for jobs in ("1", "2", "3", "4", "32"):
            p = self.invoke("--jobs", jobs, "--timeout", "2000", "--retry-safe", "retry", status=1)
            self.assertIn(b"TIMEOUT slow", p.stdout)
            self.assertIn(b"PASS retry  attempt 2", p.stdout)
            self.assertTrue(p.stdout.endswith(b"PASS last\n3/4 passed\n"))
            (self.root / "tried").unlink()
            outputs.append(p.stdout)
        self.assertEqual(len(set(outputs)), 1)
        self.assertEqual((self.root / "trace").read_bytes(), b"once\n" * len(outputs))

    def test_bad_launch_or_flood_does_not_cancel_others(self):
        self.write("flood", "exec yes")
        self.write("fine", "cat")
        text = "abcdef" * 120000
        self.suite.write_text("missing\tx\t\t\t\t0\nflood\tx\t\t\t\t0\n"
                              f"fine\tx\t{text}\t{text}\t\t0\n")
        p = self.invoke("--jobs", "3", status=2)
        self.assertIn(b"ERROR missing", p.stdout)
        self.assertIn(b"OUTPUT LIMIT flood", p.stdout)
        self.assertTrue(p.stdout.endswith(b"PASS fine\n1/3 passed\n"))

    def test_parallel_source_builds_and_invalid_job_counts(self):
        (self.root / "ok.slop").write_text('fn main()->Unit=print_line("ok")')
        self.suite.write_text("a\tok.slop\t\tok\\n\t\t0\nbad\tmissing.slop\t\t\t\t0\n"
                              "b\tok.slop\t\tok\\n\t\t0\n")
        p = self.invoke("--jobs", "3", built=False, status=2)
        self.assertTrue(p.stdout.startswith(b"PASS a\nERROR bad"))
        self.assertTrue(p.stdout.endswith(b"PASS b\n2/3 passed\n"))
        for count in ["0", "-1", "33", "x", "99999999"]:
            self.assertIn(b"jobs", self.invoke("--jobs", count, status=2).stderr)

    def test_parallelism_bound_and_no_output_mixing(self):
        worker = self.bin / "worker"
        worker.write_text(f"""#!{sys.executable}
import fcntl, os, sys, time
def change(n):
    with open("lock", "a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        lock.seek(0)
        values = [int(x) for x in lock.read().split()] or [0]
        lock.write(str(values[-1]+n) + " ")
        return max(values)
change(1)
# Wait for a peer, however slowly it starts.
while change(0) < 2: time.sleep(0.01)
time.sleep(0.035)
sys.stdout.write(sys.argv[1] * 20000)
sys.stderr.write(sys.argv[1] * 20000)
change(-1)
""")
        worker.chmod(0o755)
        rows = []
        for i in range(11):
            name = f"job{i}"
            (self.bin / name).symlink_to(worker)
            text = str(i) * 20000
            rows.append(f"{name}\tx\t\t{text}\t{text}\t0\t{i}\n")
        self.suite.write_text("".join(rows))
        self.assertIn(b"11/11 passed", self.invoke("--jobs", "3").stdout)
        counts = list(map(int, (self.root / "lock").read_text().split()))
        self.assertLessEqual(max(counts), 3)
        self.assertGreaterEqual(max(counts), 2)
        self.assertEqual(counts[-1], 0)


class UnchangedTests(unittest.TestCase):
    """A test that passed runs again only after something it depends on has changed."""

    PROGRAMS = {
        "one.slop": 'use lib.shared.{word}\nfn main()->usize = if word()=="hi" then 0 else 1\n',
        "two.slop": '// use lib.other.{none} to unpack pcre_available()\nuse // odd } but valid\n  lib . shared.{ word,\n second }\n'
                    'fn main()->usize = if word()=="hi" && second()=="!" then 0 else 1\n',
        "alone.slop": "fn main()->usize = 0\n",
        "lib/shared.slop": 'use lib.deep.{deep}\npub fn word()->Bytes = deep()\npub fn second()->Bytes = "!"\n',
        "lib/deep.slop": 'pub fn deep()->Bytes = "hi"\n',
    }
    SUITE = "one\tone.slop\t\t\t\t0\ntwo\ttwo.slop\t\t\t\t0\nalone\talone.slop\tabc\t\t\t0\n"

    # Each of these can lead the tools to files that nobody has listed.
    LOOKUPS = ("CPATH", "C_INCLUDE_PATH", "LIBRARY_PATH", "COMPILER_PATH", "GCC_EXEC_PREFIX", "CCC_OVERRIDE_OPTIONS",
               "LD_LIBRARY_PATH", "LD_PRELOAD", "LD_AUDIT", "LD_RUN_PATH", "GNUTARGET", "GLIBC_TUNABLES",
               "DEPENDENCIES_OUTPUT", "SUNPRO_DEPENDENCIES", "PYTHONPATH", "PYTHONHOME", "Z3_LIBRARY_PATH")

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="slop saved "))).resolve()
        self.slop = install(self.work / "slop")
        self.launcher = self.slop / "slop"
        self.project = self.root = self.work / "project"
        self.tmp = self.work / "temp"
        for folder in (self.tmp, self.project / "lib"):
            folder.mkdir(parents=True)
        # Each tool notes that it ran, except when it only describes itself.
        self.log = self.work / "log"
        self.cc = self.tool("cc", f'if [ "$1" = --version ]; then echo "${{CC_VERSION-1}}"; exit; fi\nexec {REAL_CC} "$@"')
        compiler = self.slop / "build/slopc"
        real = compiler.rename(self.work / "slopc")
        self.tool("compiler", f'exec "{real}" --std-root "{ROOT}/std" "$@"', compiler)
        self.store = self.work / "shared"
        self.env = dict(os.environ, TMPDIR=str(self.tmp), PYTHON=sys.executable, CC=str(self.cc),
                        SLOP_CACHE_DIR=str(self.store))
        for name in ("SLOPC", *self.LOOKUPS):
            self.env.pop(name, None)
        for name, text in self.PROGRAMS.items():
            (self.project / name).write_text(text)
        self.suite = self.project / "tests.tsv"
        self.suite.write_text(self.SUITE)

    def tool(self, name, script, path=None):
        """Build a program that runs a script, because the launcher doesn't trust a tool that is one."""
        path = path or self.work / name
        body = self.work / f"{name}.sh"
        body.write_text(f'#!/bin/sh\ncase $* in --version|-print-*|*/lab/solver.py) ;; *) echo {name} >> "{self.log}" ;; esac\n{script}\n')
        body.chmod(0o755)
        if not path.exists():
            subprocess.run([REAL_CC, "-x", "c", "-", "-o", path], input=textwrap.dedent(f"""
                #include <unistd.h>
                int main(int argc, char **argv) {{ execv("{body}", argv); return 127; }}
            """), text=True, check=True, timeout=60)
        return path

    def change(self, path):
        """Change a program without changing what it does."""
        with path.open("ab") as file:
            file.write(b"\n")

    def run_suite(self, *flags, ran, status=0, policy="--no-verify", env=(), limits="", folder=None):
        """Run the suite and check exactly which tests ran."""
        self.log.unlink(missing_ok=True)
        run = subprocess.run(["sh", "-c", f'{limits}\nexec "$@"', "sh", self.launcher, "test",
                              *([policy] if policy else []), "--suite", self.suite, "--root", self.root, *flags],
                             cwd=folder or self.project, env=self.env | dict(env), capture_output=True,
                             text=True, timeout=60)
        self.assertEqual((run.returncode, run.stderr, list(self.tmp.iterdir())), (status, "", []), run.stdout)
        # A build error can take several lines, and a retried test has one for each attempt.
        lines = [line.split(None, 2) for line in run.stdout.splitlines() if re.match(r"[A-Z ]+ \w", line)]
        skipped = [line[1] for line in lines if line[2:] == ["unchanged"]]
        self.assertEqual([line[1] for line in lines if line[1] not in skipped], ran.split(), run.stdout)
        passed = sum(line[0] == "PASS" for line in lines)
        self.assertEqual(run.stdout.splitlines()[-1], f"{passed}/{len({line[1] for line in lines})} passed" + (
            f", {len(skipped)} unchanged" if skipped else ""))
        if not ran:
            # Hits still ask the native compiler for the current effect row.
            self.assertNotIn("cc", self.log.read_text().splitlines() if self.log.exists() else [])
        return run.stdout

    def stand_in(self, script):
        """Let the C compiler do something else, except when it describes itself."""
        self.tool("cc", f'case $1 in --version) echo "${{CC_VERSION-1}}"; exit ;; -print-*) exec {REAL_CC} "$@" ;; esac\n{script}', self.cc)

    def records(self):
        return [p for p in self.store.glob("slop-test-*.cache") if p.is_file() and p.read_bytes()[-17:-16] == b"+"]

    def test_nothing_runs_twice_without_a_change(self):
        first = self.run_suite(ran="one two alone")
        self.assertEqual(first, "PASS one\nPASS two\nPASS alone\n3/3 passed\n")
        second = self.run_suite(ran="")
        self.assertEqual(second, "PASS one  unchanged\nPASS two  unchanged\nPASS alone  unchanged\n3/3 passed, 3 unchanged\n")
        # Saving a file without a change to its contents doesn't count, and neither does another selection.
        shared = self.project / "lib/shared.slop"
        shared.write_text(shared.read_text())
        self.run_suite("--jobs", "8", "two", "one", ran="")
        self.run_suite("--all", ran="one two alone")
        self.run_suite("--timing", ran="")

    def test_every_way_to_name_the_launcher_finds_the_same_results(self):
        self.run_suite(ran="one two alone")
        self.launcher = os.path.relpath(self.launcher, self.project)
        self.run_suite(ran="")
        (self.work / "link").symlink_to(self.slop)
        self.launcher = self.work / "link/slop"
        self.run_suite(ran="")
        self.run_suite(ran="", env={"SLOPC": "slopc", "PATH": f"{self.slop}/build:{os.environ['PATH']}"})
        if "en_US.utf8" in subprocess.run(["locale", "-a"], capture_output=True, text=True).stdout.split():
            for locale in ("C", "en_US.UTF-8"):
                self.run_suite(ran="", env={"LC_ALL": locale})

    def test_skipped_tests_leave_no_worker_idle(self):
        self.run_suite(ran="one two alone")
        for name in ("one", "alone"):
            path = self.project / f"{name}.slop"
            path.write_text(path.read_text().replace(" 0", " (0+0)"))
        # Each build waits for the other one.
        self.stand_in(f"""echo >> "{self.work}/started"
for i in $(seq 100); do
    if [ "$(wc -l < "{self.work}/started")" -ge 2 ]; then exec {REAL_CC} "$@"; fi
    sleep 0.1
done
exit 1""")
        self.run_suite("--all", "two", ran="two", status=2)
        (self.work / "started").unlink()
        self.assertEqual(self.run_suite("--jobs", "2", ran="one two alone"), "PASS one\nPASS two\nPASS alone\n3/3 passed\n")
        for name in ("one", "alone"):
            path = self.project / f"{name}.slop"
            path.write_text(path.read_text().replace("(0+0)", "(0+0+0)"))
        (self.work / "started").unlink()
        self.assertEqual(self.run_suite("--jobs", "2", ran="one alone"),
                         "PASS one\nPASS two  unchanged\nPASS alone\n3/3 passed, 1 unchanged\n")

    def test_an_edited_helper_reruns_the_programs_that_import_it(self):
        self.run_suite(ran="one two alone")
        for name, ran in (("lib/shared.slop", "one two"), ("lib/deep.slop", "one two"), ("two.slop", "two"),
                          ("alone.slop", "alone")):
            for jobs in ("1", "3"):
                with self.subTest(name=name, jobs=jobs):
                    path = self.project / name
                    before = path.read_text()
                    path.write_text("// moved\n\n" + before)
                    self.run_suite("--jobs", jobs, ran="")
                    path.write_text(before + f"\nfn extra{jobs}()->usize = {jobs}\n")
                    self.run_suite("--jobs", jobs, ran=ran)
                    self.run_suite("--jobs", jobs, ran="")
                    path.write_text(before)
                    self.run_suite(ran="")

    def test_a_helper_that_breaks_a_test_is_noticed(self):
        self.run_suite(ran="one two alone")
        deep = self.project / "lib/deep.slop"
        good = deep.read_text()
        for bad, status, word in ((good.replace("hi", "ho"), 1, "FAIL"), ("oops", 2, "ERROR")):
            with self.subTest(word):
                deep.write_text(bad)
                for _ in range(2):
                    self.assertIn(f"{word} one", self.run_suite(ran="one two", status=status))
                deep.write_text(good)
                self.run_suite(ran="")
        deep.unlink()
        self.run_suite(ran="one two", status=2)

    def test_the_settings_of_a_test_count(self):
        self.run_suite(ran="one two alone")
        for fields, status in (("abd\t\t\t0", 0), ("abd\t\t\t0\tan argument", 0),
                               ("abd\t\t\t3\tan argument", 1), ("abd\tabc\t\t0", 1),
                               ("abd\t\tnoise\t0", 1), ("abd\t\t\t0\ta\tb", 0)):
            with self.subTest(fields):
                self.suite.write_text(self.SUITE.replace("abc\t\t\t0", fields))
                self.run_suite(ran="alone", status=status)
                self.run_suite(ran="alone" if status else "", status=status)
        self.run_suite("--timeout", "9000", ran="one two alone")
        self.run_suite("--timeout", "9000", ran="")
        (self.project / "other.slop").write_text("fn main()->usize = 7\n")
        self.suite.write_text(self.SUITE)
        self.run_suite(ran="")
        self.suite.write_text(self.SUITE.replace("one\tone.slop", "one\tother.slop"))
        self.run_suite(ran="one", status=1)

    def test_the_folders_of_a_run_count(self):
        """The same program finds another helper under another root or in another working directory."""
        inner = self.project / "inner"
        shutil.copytree(self.project / "lib", inner / "lib")
        (inner / "lib/deep.slop").write_text('pub fn deep()->Bytes = "ho"\n')
        shutil.copy(self.project / "one.slop", inner)
        (inner / "inner").symlink_to(".")
        self.suite.write_text("one\tinner/one.slop\t\t\t\t0\n")
        self.run_suite(ran="one")
        self.root = inner
        self.run_suite(ran="one", status=1)
        self.root = "."
        self.run_suite(ran="")
        self.run_suite(ran="one", status=1, folder=inner)
        self.assertIn("FAIL", self.run_suite(ran="one", status=1, folder=inner))

    def test_a_different_tool_reruns_everything(self):
        self.run_suite(ran="one two alone")
        for path in (self.slop / "bootstrap/runtime.h", self.slop / "slop", self.slop / "build/slopc",
                     self.slop / "build/slop-test", self.slop / "tools/command.ld", self.cc):
            with self.subTest(path.name):
                self.change(path)
                self.run_suite(ran="one two alone")
                self.run_suite(ran="")
        # The same size and time don't make it the same compiler.
        before = self.cc.stat()
        self.cc.write_bytes(self.cc.read_bytes()[:-1] + b" ")
        os.utime(self.cc, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.run_suite(ran="one two alone")
        self.run_suite(ran="one two alone", env={"CC_VERSION": "2"})
        self.run_suite(ran="")
        self.run_suite(ran="one two alone", limits="ulimit -s 4096")
        self.run_suite(ran="", limits="ulimit -s 4096; ulimit -c 0; ulimit -n 200")
        # Clang's code generator is a library. The new one here differs only in its time.
        part = self.work / "libpart.so"
        main = (f'#include <unistd.h>\nint part(void);\n'
                f'int main(int argc, char **argv) {{ execv("{self.work}/cc.sh", argv); return part(); }}\n')
        for source, output, *flags in (("int part(void) { return 0; }\n", part, "-shared", "-fPIC"),
                                       (main, self.cc, part, f"-Wl,-rpath,{self.work}")):
            subprocess.run([REAL_CC, "-x", "c", "-", "-x", "none", *flags, "-o", output], input=source, text=True, check=True,
                           timeout=60)
        self.run_suite(ran="one two alone")
        self.run_suite(ran="")
        os.utime(part)
        self.run_suite(ran="one two alone")
        # GCC finds the assembler and the linker through PATH.
        path = {"PATH": f"{self.work}:{os.environ['PATH']}"}
        self.tool("cc", f'case $1 in -print-prog-name=*) echo "${{1#*=}}"; exit ;; esac\nexec {REAL_CC} "$@"', self.cc)
        for name in ("as", "ld"):
            with self.subTest(name):
                self.tool(name, f'exec {shutil.which(name)} "$@"')
                self.run_suite(ran="one two alone", env=path)
                self.run_suite(ran="", env=path)
                self.change(self.work / name)
                self.run_suite(ran="one two alone", env=path)
        # The host processor count is part of the tool profile.
        self.tool("getconf", "echo 1000")
        self.run_suite(ran="one two alone", env=path)

    def test_a_tool_that_cannot_be_described_turns_skipping_off(self):
        self.run_suite(ran="one two alone")
        records = {path: path.read_bytes() for path in self.records()}
        script = self.work / "script"
        for name, target in (("CC", self.cc), ("SLOPC", self.slop / "build/slopc")):
            script.write_text(f'#!/bin/sh\nexec "{target}" "$@"\n')
            script.chmod(0o755)
            with self.subTest(name):
                self.run_suite(ran="one two alone", env={name: str(script)})
                self.run_suite(ran="one two alone", env={name: str(script)})
                self.assertEqual({path: path.read_bytes() for path in self.records()}, records)
                self.run_suite(ran="")
        for name in self.LOOKUPS:
            with self.subTest(name):
                # The build may fail with some of them, which is fine here.
                run = subprocess.run([self.slop / "slop", "test", "--no-verify", "--suite", self.suite, "alone"],
                                     cwd=self.project, env=self.env | {name: "/none"}, capture_output=True, text=True,
                                     timeout=60)
                self.assertRegex(run.stdout, r"\A(PASS|FAIL|ERROR|CRASH) alone")
                self.assertNotIn("unchanged", run.stdout)
        # A long record would break a limit on file sizes and end the runner.
        self.run_suite("one", ran="", limits="ulimit -f unlimited")
        self.run_suite("one", ran="one", limits="ulimit -f 100000")

    def test_a_tool_that_changes_during_the_run_saves_nothing(self):
        header = self.slop / "bootstrap/runtime.h"
        copy, real = self.work / "copy.h", self.work / "real.h"
        for change in (f'echo >> "{header}"', f'cp "{header}" "{copy}"; cat "{copy}" > "{header}"',
                       f'cp -p "{header}" "{copy}"; mv "{header}" "{copy}.old"; mv "{copy}" "{header}"; mv "{copy}.old" "{header}"',
                       f'ln -sf "{copy}" "{header}"; ln -sf "{real}" "{header}"',
                       f'cp -p "{real}" "{copy}"; mv "{real}" "{copy}.old"; mv "{copy}" "{real}"; mv "{copy}.old" "{real}"'):
            with self.subTest(change):
                if str(real) in change and not real.exists():
                    header.rename(real)
                    header.symlink_to(real)
                self.stand_in(f'{change}\nexec {REAL_CC} "$@"')
                self.run_suite("one", ran="one")
                self.assertEqual(self.records(), [])
        self.stand_in(f'exec {REAL_CC} "$@"')
        self.run_suite("one", ran="one")
        self.run_suite("one", ran="")

    def test_a_test_can_have_the_name_of_any_file_in_the_work_folder(self):
        """Programs are built next to the launcher's own files."""
        header = self.slop / "bootstrap/runtime.h"
        names = set(re.findall(r'\$work/([\w.-]+)', (ROOT / "slop").read_text())) | {"start"}
        self.suite.write_text(self.SUITE.replace("two\t", "start\t"))
        for name in sorted(names):
            with self.subTest(name):
                self.suite.write_text(self.SUITE.replace("two\t", f"{name}\t"))
                self.stand_in(f'if [ ! -e "{self.work}/seen" ]; then touch "{header}" "{self.work}/seen"; fi\nexec {REAL_CC} "$@"')
                self.run_suite("one", name, ran=f"one {name}")
                self.assertEqual(self.records(), [])
                (self.work / "seen").unlink()

    def test_the_launcher_and_the_runner_agree_on_the_policy(self):
        """An option's value can look like --no-verify. The run is still verified."""
        (self.slop / "lab").unlink()
        shutil.copytree(ROOT / "lab", self.slop / "lab", ignore=shutil.ignore_patterns("test_*", "__pycache__"))
        shutil.copy(ROOT / "examples/contracts/increment.slop", self.project)
        (self.project / "--no-verify").write_text("increment\tincrement.slop\t\t\t\t0\n")
        self.suite = "--no-verify"
        self.run_suite(ran="increment", policy=None)
        self.run_suite(ran="", policy=None)
        self.change(self.slop / "lab/contracts.py")
        self.run_suite(ran="increment", policy=None)

    def test_a_missing_compiler_leaves_nothing_behind(self):
        run = subprocess.run([self.slop / "slop", "test", "--no-verify", "--suite", self.suite], cwd=self.project,
                             env=self.env | {"SLOPC": "/none/slopc"}, capture_output=True, text=True, timeout=60)
        self.assertEqual((run.returncode, run.stderr), (2, ""))
        self.assertIn("cannot find /none/slopc", run.stdout)
        self.assertEqual((self.records(), list((self.slop / "build/tests").glob(".*")), list(self.tmp.iterdir())), ([], [], []))

    def test_a_program_that_reaches_outside_always_runs(self):
        (self.project / "note.txt").write_text("a")
        programs = {
            "io": "fn main()->Unit !{io} = ()",
            "alloc": "fn main()->Unit !{alloc} = ()",
            "state": "fn main()->Unit !{state} = ()",
            "args": "fn main()->Unit = { if argc()>0 { return () } }",
            "dynamic": "fn main()->Unit = { if pcre_available() { return () } }",
            "files": 'use std.io.{read}\nfn main()->Unit = match read("note.txt") {\n  Ok(data) => (),\n  Err(e) => ()\n}\n',
            "clock": "fn main()->Unit = { if monotonic_ms()>999999999 { print_line(\"\") } }\n",
            "date": "fn helper()->usize = unix_seconds()\nfn main()->Unit = { if helper()==0 { print_line(\"\") } }\n",
            "environment": 'fn main()->Unit = { if env_value("SLOP_NONE")!="" { print_line("") } }\n',
            "process": 'use std.process.{capture}\nfn main()->Unit = {\n  let mut cmd=Vec[Bytes]()\n  cmd.push("/usr/bin/true")\n'
                       '  let report=capture(cmd,"")\n}\n',
            "library": "fn main()->Unit = { if pcre_available() && false { print_line(\"\") } }\n",
            "archive": "fn main(in s:[u8])->Unit = { if s.len>0 { print_bytes(unpack(s)) } }\n",
        }
        for name, text in programs.items():
            (self.project / f"{name}.slop").write_text(text)
        self.suite.write_text("".join(f"{name}\t{name}.slop\t\t\t\t0\n" for name in programs) + self.SUITE)
        always = " ".join(programs)
        self.run_suite("--jobs", "4", ran=f"{always} one two alone")
        self.run_suite("--jobs", "4", ran=always)
        self.run_suite("files", "alone", ran="files")
        self.assertEqual(len(self.records()), 3)

    def test_a_link_to_another_file_counts(self):
        shared = self.project / "lib/shared.slop"
        shared.rename(self.project / "lib/first.slop")
        (self.project / "lib/second.slop").write_text((self.project / "lib/first.slop").read_text() + "// other\n")
        shared.symlink_to("first.slop")
        self.run_suite(ran="one two alone")
        self.run_suite(ran="")
        shared.unlink()
        shared.symlink_to("second.slop")
        self.run_suite(ran="")
        (self.project / "one.slop").rename(self.project / "real.slop")
        (self.project / "one.slop").symlink_to("real.slop")
        self.run_suite(ran="")

    def test_a_moved_link_to_a_whole_folder_counts(self):
        """The same names can lead to another root, library or compiler."""
        (self.project / "option.slop").write_text("use std.choice.{value}\nfn main()->usize = value()\n")
        self.suite.write_text("option\toption.slop\t\t\t\t0\n")
        for number in "12":
            # Any name will do for the compiler.
            (self.work / f"release{number}/build").mkdir(parents=True)
            shutil.copy2(self.work / "slopc", self.work / f"release{number}/build/slop-new")
            std = self.work / f"release{number}/std"
            std.mkdir()
            (std / "choice.slop").write_text(f"pub fn value()->usize = {number}-{number}\n")
        link = self.work / "release"
        for flags, env in ((["--std-root", link / "std"], {"SLOPC": str(self.work / "slopc")}),
                           ([], {"SLOPC": str(link / "build/slop-new")})):
            for number in "12":
                with self.subTest(env, number=number):
                    link.unlink(missing_ok=True)
                    link.symlink_to(f"release{number}")
                    self.run_suite(*flags, ran="option", env=env)
                    self.run_suite(*flags, ran="", env=env)
                    self.change(link / "std/choice.slop")
                    self.run_suite(*flags, ran="", env=env)
        # The program lies under both roots.
        shutil.copytree(self.project, self.work / "copy")
        shutil.move(self.work / "copy", self.project / "sub")
        self.suite.write_text("one\tsub/one.slop\t\t\t\t0\n")
        self.root = self.work / "root"
        for target in (self.project, self.project / "sub"):
            with self.subTest(target.name):
                self.root.unlink(missing_ok=True)
                self.root.symlink_to(target)
                self.run_suite(ran="one" if target == self.project else "")
                self.run_suite(ran="")

    def test_the_reader_of_imports_agrees_with_the_compiler(self):
        """A link that only one import mentions may move, however the imports are written."""
        (self.project / "lib/a.slop").write_text(
            "use lib.b.{g}\nuse lib.c.{h}\npub fn f()->Bytes = if g()==h() then g() else h()\n")
        (self.project / "lib/b.slop").write_text('pub fn g()->Bytes = "1"\npub fn k()->Bytes = "1"\n')
        (self.project / "lib/c.slop").write_text('pub fn h()->Bytes = "1"\npub fn k()->Bytes = "1"\n')
        (self.project / "std.slop").write_text('pub fn own()->Bytes = ""\n')
        alias = self.project / "lib/alias.slop"
        main = "fn main()->usize = if k()==\"1\" then 0 else 1\n"
        texts = {
            "return": "use lib.a.{f}\n// note\ruse lib.alias.{k}\n",
            "brace": "use lib.a.{f // the } of it\n}\nuse lib.alias.{k}\n",
            "project": "use lib.a.{f}\nuse std.{own}\nuse lib.alias.{k}\n",
            "spread": "use lib.a.{f}use\tlib//.\n.\ralias\n.{\nk}",
        }
        for name, text in texts.items():
            # One file ends without a line break.
            (self.project / f"{name}.slop").write_text(text + (main.rstrip() if name == "spread" else main), newline="")
        self.suite.write_text("".join(f"{name}\t{name}.slop\t\t\t\t0\n" for name in texts))
        for i, number in enumerate("bcb"):
            alias.unlink(missing_ok=True)
            alias.symlink_to(f"{number}.slop")
            self.run_suite(ran=" ".join(texts) if i < 2 else "")
            self.run_suite(ran="")

    def test_a_module_list_that_differs_from_the_imports_saves_nothing(self):
        real = f'"{self.work}/slopc" --std-root "{ROOT}/std" "$@"'
        for change in ('s|"modules":\\[|&{"path":"/extra","source":""},|', "s|/lib/deep.slop|/lib/deeq.slop|"):
            with self.subTest(change):
                self.tool("compiler", f"""case "$*" in *--module-map*) {real} | sed '{change}' ;; *) exec {real} ;; esac""",
                          self.slop / "build/slopc")
                self.run_suite("one", ran="one")
                self.assertEqual(self.records(), [])

    def test_workers_that_race_to_an_error_always_run(self):
        shutil.copy(ROOT / "examples/contracts/parallel_count.slop", self.project / "count.slop")
        (self.project / "race.slop").write_text(textwrap.dedent("""\
            fn visit(ctx:usize,part:Bytes,base:usize)->usize = {
              assert(ctx==0,"stop")
              part.len
            }
            fn main(in src:[u8])->Unit = print_num(sum_chunks(src,10,4,1,visit))
        """))
        self.suite.write_text("count\tcount.slop\ta\\nb\\n\t2\\n\t\t0\n"
                              "race\trace.slop\ta\\nb\\n\t\tSlop runtime error: stop\\n\t2\n")
        self.run_suite(ran="count race")
        self.run_suite(ran="count race")

    def test_only_a_first_time_pass_is_saved(self):
        # The first run of this program ends before its answer. Only a retry passes.
        (self.project / "flaky.slop").write_text("fn main()->Unit = ()\n")
        self.suite.write_text("flaky\tflaky.slop\t\tok\\n\t\t0\n")
        self.stand_in(f"""while [ "$#" -gt 1 ]; do shift; done
printf '#!/bin/sh\\nif mkdir "{self.work}/seen" 2>/dev/null; then kill -KILL $$; fi\\necho ok\\n' > "$1"
chmod +x "$1" """)
        self.assertIn("attempt 2", self.run_suite("--retry-safe", "flaky", ran="flaky flaky"))
        self.assertEqual(self.records(), [])
        self.run_suite("--retry-safe", "flaky", ran="flaky")
        self.run_suite(ran="")
        # A forced failure must retire the previous pass for that key.
        (self.work / "seen").rmdir()
        self.assertIn("CRASH flaky", self.run_suite("--all", ran="flaky", status=1))
        self.assertEqual(self.records(), [])
        self.run_suite(ran="flaky")
        self.run_suite(ran="")

    def test_passes_need_no_find_at_all(self):
        tools = self.work / "path"
        tools.mkdir()
        for name in ("find", "gfind"):
            path = tools / name
            path.write_text(f'#!/bin/sh\ntouch "{self.work}/called"\nexit 1\n')
            path.chmod(0o755)
        env = {"PATH": f"{tools}:{os.environ['PATH']}"}
        self.run_suite("one", ran="one", env=env)
        self.run_suite("one", ran="", env=env)
        self.assertFalse((self.work / "called").exists())

    def test_the_clock_does_not_hide_an_edit(self):
        """After somebody sets the clock back, a new edit looks older than the start of the run."""
        deep = self.project / "lib/deep.slop"
        good, broken = deep.read_text(), deep.read_text().replace("hi", "BROKEN")
        deep.write_text(broken)
        for name, text in (("good", good), ("broken", broken)):
            (self.work / name).write_text(text)
        python = self.tool("python", f"""case "$*" in *saved_passes.py" tools "*) exit 0 ;; esac
exec "{sys.executable}" "$@" """)
        env = {"PYTHON": str(python)}
        real = f'"{self.work}/slopc" --std-root "{ROOT}/std" "$@"'
        compiler = self.slop / "build/slopc"
        self.tool("compiler", f"""case "$*" in *--index*|*--module-map*) exec {real} ;; esac
cat "{self.work}/good" > "{deep}"
{real}
status=$?
cat "{self.work}/broken" > "{deep}"
exit $status""", compiler)
        self.run_suite("one", ran="one", env=env)
        self.assertEqual(self.records(), [])
        # A new file in a folder on the way doesn't matter.
        deep.write_text(good)
        self.tool("compiler", f"""{real}
status=$?
: > "{deep.parent}/note.$$"
exit $status""", compiler)
        self.run_suite("one", ran="one", env=env)
        self.assertEqual(len(self.records()), 1)
        self.run_suite("one", ran="", env=env)

    def test_a_failure_never_replaces_an_untrusted_path(self):
        self.run_suite("one", ran="one")
        record, = self.records()
        saved = self.work / "outside"
        record.rename(saved)
        original = saved.read_bytes()
        self.stand_in("exit 1")
        for kind in ("symlink", "hardlink", "fifo", "directory"):
            with self.subTest(kind=kind):
                if kind == "symlink":
                    record.symlink_to(saved)
                elif kind == "hardlink":
                    record.hardlink_to(saved)
                elif kind == "fifo":
                    os.mkfifo(record, 0o600)
                else:
                    record.mkdir()
                self.run_suite("one", ran="one", status=2)
                self.assertEqual(saved.read_bytes(), original)
                if kind == "directory":
                    record.rmdir()
                else:
                    record.unlink()

    def test_no_crash_or_power_failure_hides_a_failed_test(self):
        """Simulate them at every step. Then break the code and check that the simulation notices."""
        library, simulation = "tools/saved_passes.slop", "tools/saved_passes_test.slop"
        text, test = ((ROOT / name).read_text() for name in (library, simulation))

        def simulate(item):
            number, (before, after, expected) = item
            folder = self.work / f"simulated{number}"
            shutil.copytree(ROOT / "compiler", folder / "compiler", ignore=lambda _, names: {*names} - {"tokenizer.slop"})
            (folder / "tools").mkdir()
            in_test = "save_sim" in before
            (folder / library).write_text(text if in_test else text.replace(before, after))
            (folder / simulation).write_text(test.replace(before, after).replace("{Sim,", "{Sim,overwrite_sim,") if in_test else test)
            run = subprocess.run([SLOP, "run", "--no-verify", "--root", folder, folder / simulation], capture_output=True,
                                 text=True, timeout=60)
            return before, before in (test if in_test else text), run.returncode != 0, expected, run.stdout + run.stderr

        cases = [("", "", "no failed test was skipped\n"),
                 ("in 0..2 {", "in 0..1 {", "a single error keeps the old result\n"),
                 ("then Unsure else Nothing", "then Nothing else Nothing", "seed 0\n"),
                 ("e.code!=13 && e.code!=30", "e.code!=13 && e.code!=30 && e.code!=28", "seed 0\n"),
                 ("e.code!=13 && e.code!=30", "e.code!=13 && e.code!=30 && e.code!=5", "seed "),
                 ("DurabilityUnknown(e) => { unsure=true }", "DurabilityUnknown(e) => ()", "seed "),
                 ("DurabilityUnknown(e) => { unsure=true }", "DurabilityUnknown(e) => { return Nothing }",
                  "an old result is left, but forget doesn't say so\n"),
                 ("match save_sim(", "match overwrite_sim(", "seed 0\n")]
        with ThreadPoolExecutor(3) as pool:
            for before, found, failed, expected, output in pool.map(simulate, enumerate(cases)):
                with self.subTest(before):
                    self.assertTrue(found)
                    self.assertEqual(failed, bool(before), output)
                    self.assertIn(expected, output)

    def test_a_swap_during_the_build_is_noticed(self):
        """A move, a copy with its time or a link leaves no trace in the file itself."""
        compiler = self.slop / "build/slopc"
        deep = self.project / "lib/deep.slop"
        good, broken = deep.read_text(), deep.read_text().replace("hi", "BROKEN")
        deep.write_text(broken)
        (self.project / "good.slop").write_text(good)
        (self.project / "broken.slop").write_text(broken)
        self.project.rename(self.work / "fresh")
        library = "cp -r project/lib project/library; cp project/good.slop project/library/deep.slop; "
        linked = library + "mv project/lib project/real; ln -s real project/lib"
        root = """mkdir project/sub; mv project/one.slop project/sub; cp -r project/lib project/sub; ln -s project/sub current
            cp project/good.slop project/lib/deep.slop; sed -i.bak s,one.slop,sub/one.slop, project/tests.tsv"""
        standard = f"""for v in 1 2; do mkdir v$v; cp -r "{ROOT}/std" v$v; done; ln -s v2 current; sed -i.bak s/lib.deep/std.deep/ project/lib/shared.slop
            cp project/good.slop v1/std/deep.slop; cp project/broken.slop v2/std/deep.slop"""
        file, base = "project/lib/deep.slop", "project/broken.slop"
        # Prepare the files, put the good version in place for the build and take it back.
        cases = {
            "file": ("", f"mv {file} aside; cp project/good.slop {file}", f"mv aside {file}"),
            "old time": ("", f"cp -p {file} aside; cat project/good.slop > {file}", f"cp -p aside {file}"),
            "link": (f"ln -sf ../broken.slop {file}", f"ln -sf ../good.slop {file}", f"ln -sf ../broken.slop {file}"),
            "file behind a link": (f"ln -sf ../broken.slop {file}", f"mv {base} aside; cp project/good.slop {base}", f"mv aside {base}"),
            "link behind a link": (f"ln -s broken.slop project/current.slop; ln -sf ../current.slop {file}",
                                   "ln -sf good.slop project/current.slop", "ln -sf broken.slop project/current.slop"),
            "folder": (library, "mv project/lib aside; mv project/library project/lib", "mv project/lib project/library; mv aside project/lib"),
            "link to a folder": (linked, "ln -sfn library project/lib", "ln -sfn real project/lib"),
            "folder behind a link": (linked, "mv project/real aside; mv project/library project/real",
                                     "mv project/real project/library; mv aside project/real"),
            "root": (root, "ln -sfn project current", "ln -sfn project/sub current"),
            "standard library": (standard, "ln -sfn v1 current", "ln -sfn v2 current"),
        }
        for name, (prepare, swap, back) in cases.items():
            with self.subTest(name):
                place = self.work / name
                place.mkdir()
                shutil.copytree(self.work / "fresh", place / "project")
                subprocess.run(["sh", "-ec", prepare], cwd=place, check=True, timeout=60)
                self.project = self.root = place / "project"
                self.suite = self.project / "tests.tsv"
                real, flags = f'"{self.work}/slopc" --std-root "{ROOT}/std" "$@"', []
                if name == "root":
                    self.root = place / "current"
                if name == "standard library":
                    real, flags = f'"{self.work}/slopc" "$@"', ["--std-root", place / "current/std"]
                self.tool("compiler", f"""case "$*" in *--index*|*--module-map*) exec {real} ;; esac
(cd "{place}" && {{ {swap}; }})
{real}
status=$?
(cd "{place}" && {{ {back}; }})
exit $status""", compiler)
                self.run_suite("one", *flags, ran="one")
                self.assertEqual(self.records(), [])
                self.tool("compiler", f"exec {real}", compiler)
                self.run_suite("one", *flags, ran="one", status=1)

    PACKAGES = {
        "pkg/calc.slop": "use more.deep.{hi}\nuse util.bits.{end}\npub fn word()->Bytes = if end()==\"!\" then hi() else end()\n",
        "pkg/more/deep.slop": "use local.{as_is}\npub fn hi()->Bytes = as_is()\n",
        "pkg/local.slop": 'pub fn as_is()->Bytes = "hi"\n',
        "pkg/spare.slop": "pub fn spare()->usize = 1\n",
        "util/bits.slop": 'pub fn end()->Bytes = "!"\n',
        "util/spare.slop": "// Nothing imports this.\n",
        "project/pack.slop": 'use math.calc.{word}\nfn main()->usize = if word()=="hi" then 0 else 1\n',
    }

    def packages(self):
        """Lock a package next to the project, which locks another one. The test pack uses both, and the test alone neither."""
        for name, text in self.PACKAGES.items():
            path = self.work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.suite.write_text("pack\tpack.slop\t\t\t\t0\nalone\talone.slop\t\t\t\t0\n")
        self.lock, self.nested = self.project / "slop.packages", self.work / "pkg/slop.packages"
        self.relock()

    def relock(self):
        self.nested.write_text(f"util ../util {digest(self.work / 'util')}\n")
        self.lock.write_text(f"math ../pkg {digest(self.work / 'pkg')}\n")

    def test_locked_packages(self):
        self.packages()
        self.run_suite(ran="pack alone")
        self.run_suite(ran="")
        # A lock covers every file of a package, so a change in any of them counts for every program of the project.
        for name in ("pkg/calc.slop", "pkg/more/deep.slop", "pkg/spare.slop", "util/bits.slop", "util/spare.slop"):
            with self.subTest(name):
                self.change(self.work / name)
                self.relock()
                self.run_suite(ran="pack alone")
                self.run_suite(ran="")
                (self.work / name).write_text(self.PACKAGES[name])
                self.relock()
                self.run_suite(ran="")
        (self.work / "util/bits.slop").write_text(self.PACKAGES["util/bits.slop"].replace("!", "BROKEN"))
        self.relock()
        self.run_suite("pack", ran="pack", status=1)
        self.run_suite("pack", ran="pack", status=1)
        # Only what a manifest says matters, not how.
        (self.work / "util/bits.slop").write_text(self.PACKAGES["util/bits.slop"])
        self.relock()
        self.lock.write_text("# Numbers\n\n" + self.lock.read_text().replace(" ", "\t"))
        self.run_suite(ran="")

    def test_a_broken_lock_is_never_an_old_pass(self):
        """Nobody locks these changes, so every program of the project has to fail, whatever it uses."""
        self.packages()
        self.run_suite(ran="pack alone")
        lock, nested = self.lock.read_text(), self.nested.read_text()
        cases = {
            "a file that the program uses": lambda: self.change(self.work / "pkg/calc.slop"),
            "a file further down": lambda: self.change(self.work / "util/bits.slop"),
            "a file that no program uses": lambda: self.change(self.work / "util/spare.slop"),
            "a new file": lambda: (self.work / "pkg/new.slop").write_text(""),
            "a file is gone": (self.work / "pkg/spare.slop").unlink,
            "a link to the same file": lambda: ((self.work / "pkg/spare.slop").rename(self.work / "spare"), (self.work / "pkg/spare.slop").symlink_to(self.work / "spare")),
            "the lock of the project": lambda: self.lock.write_text(lock.replace(lock[-9:-1], "00000000")),
            "the lock of the package": lambda: self.nested.write_text(nested.replace(nested[-9:-1], "00000000")),
            "the package has no manifest": self.nested.unlink,
            "a row without a digest": lambda: self.lock.write_text("math ../pkg\n"),
            "a zero byte": lambda: self.lock.write_text(lock + "\0"),
            "the manifest is a link": lambda: (self.lock.rename(self.work / "lock"), self.lock.symlink_to(self.work / "lock")),
            "a folder with the name of the package": (self.project / "math").mkdir,
        }
        for name, damage in cases.items():
            with self.subTest(name):
                damage()
                for flags in ((), ("--jobs", "1")):
                    shown = self.run_suite(*flags, ran="pack alone", status=2)
                    self.assertNotIn("PASS", shown)
                    self.assertNotIn("unchanged", shown)
                for path in (self.work / "pkg", self.work / "util", self.project / "math"):
                    shutil.rmtree(path, ignore_errors=True)
                self.lock.unlink()
                self.packages()
                # The old passes are still about these files.
                self.run_suite(ran="")
        # Without a manifest, only one of the programs still compiles.
        self.lock.unlink()
        self.run_suite(ran="pack alone", status=2)

    def test_a_manifest_that_changes_during_the_build_is_noticed(self):
        self.packages()
        shutil.copytree(self.work / "pkg", self.work / "good")
        (self.work / "pkg/local.slop").write_text(self.PACKAGES["pkg/local.slop"].replace("hi", "BROKEN"))
        good = self.work / "manifest"
        good.write_text(f"math ../good {digest(self.work / 'good')}\n")
        self.relock()
        compiler, real = self.slop / "build/slopc", f'"{self.work}/slopc" --std-root "{ROOT}/std" "$@"'
        self.tool("compiler", f"""case "$*" in *--index*|*--module-map*) exec {real} ;; esac
mv "{self.lock}" "{self.work}/aside"; cp "{good}" "{self.lock}"
{real}
status=$?
mv "{self.work}/aside" "{self.lock}"
exit $status""", compiler)
        self.run_suite("pack", ran="pack")
        self.assertEqual(self.records(), [])
        self.tool("compiler", f"exec {real}", compiler)
        self.run_suite("pack", ran="pack", status=1)

    def test_an_edit_next_to_a_look_at_the_files_is_noticed(self):
        """The files are read between the two looks. Change one right before the first and right after the second."""
        deep = self.project / "lib/deep.slop"
        for name, text in (("good", deep.read_text()), ("broken", deep.read_text().replace("hi", "BROKEN"))):
            (self.work / name).write_text(text)
        deep.write_text((self.work / "broken").read_text())
        python = self.tool("python", f"""case "$*" in *saved_passes.py" look "*lib/deep.slop*) ;; *) exec "{sys.executable}" "$@" ;; esac
if mkdir "{self.work}/looked" 2>/dev/null; then
    cat "{self.work}/good" > "{deep}"
    exec "{sys.executable}" "$@"
fi
"{sys.executable}" "$@"
cat "{self.work}/broken" > "{deep}"
""")
        self.run_suite("one", ran="one", env={"PYTHON": str(python)})
        self.assertTrue((self.work / "looked").exists())
        self.assertEqual(self.records(), [])
        deep.write_text((self.work / "broken").read_text())
        self.run_suite("one", ran="one", status=1)

    def test_a_failure_is_recorded_before_it_is_reported(self):
        """Nobody reads the report here, so the runner stops at its first line."""
        self.run_suite("one", ran="one")
        self.stand_in("exit 1")
        reader, writer = os.pipe()
        os.close(reader)
        with os.fdopen(writer, "w") as closed:
            subprocess.run([self.launcher, "test", "--no-verify", "--all", "--suite", self.suite, "one"], cwd=self.project,
                           env=self.env, stdout=closed, stderr=subprocess.DEVNULL, timeout=60)
        self.assertEqual(self.records(), [])

    def test_a_newer_result_of_another_run_wins(self):
        self.run_suite("one", ran="one")
        record, = self.records()
        # Another run finds a failure while this one builds.
        self.stand_in(f': > "{record}"\nexec {REAL_CC} "$@"')
        self.run_suite("--all", "one", ran="one")
        self.assertEqual(record.read_bytes(), b"")
        self.stand_in(f'exec {REAL_CC} "$@"')
        self.run_suite("one", ran="one")
        self.assertNotEqual(record.read_bytes(), b"")
        self.run_suite("one", ran="")

    def test_an_edit_during_the_run_is_not_mistaken_for_what_ran(self):
        shared, deep = self.project / "lib/shared.slop", self.project / "lib/deep.slop"
        good = deep.read_text()
        plain = f'exec {REAL_CC} "$@"'
        for edit in (f'echo "// edited" >> "{shared}"',
                     f'touch -r "{shared}" "{self.work}/time"; echo "// edited" >> "{shared}"; touch -r "{self.work}/time" "{shared}"'):
            for change in ("", self.PROGRAMS["lib/shared.slop"]):
                with self.subTest(edit, change=change):
                    shutil.rmtree(self.store, ignore_errors=True)
                    shared.write_text(self.PROGRAMS["lib/shared.slop"])
                    self.stand_in(f"{edit}\n{plain}")
                    self.run_suite("one", ran="one")
                    self.stand_in(plain)
                    if change:
                        shared.write_text(change)
                    self.run_suite("one", ran="one")
        shared.write_text(self.PROGRAMS["lib/shared.slop"])
        self.run_suite("two", ran="two")
        # An edit while another test runs doesn't matter, and the older result still holds for the older files.
        self.stand_in(f'echo "// edited" >> "{shared}"\n{plain}')
        self.run_suite("alone", ran="alone")
        self.run_suite("--all", "two", ran="two")
        self.stand_in(plain)
        self.run_suite("alone", ran="")
        shared.write_text(self.PROGRAMS["lib/shared.slop"])
        self.run_suite("two", ran="two")
        # Somebody undoes a change while the compiler reads the file and then takes that back.
        real = f'"{self.work}/slopc" --std-root "{ROOT}/std" "$@"'
        broken = good.replace("hi", "BROKEN")
        deep.write_text(broken)
        (self.work / "good").write_text(good)
        (self.work / "broken").write_text(broken)
        compiler = self.slop / "build/slopc"
        self.tool("compiler", f"""case "$*" in *--index*|*--module-map*) exec {real} ;; esac
cat "{self.work}/good" > "{deep}"
{real}
status=$?
cat "{self.work}/broken" > "{deep}"
exit $status""", compiler)
        self.run_suite("one", ran="one")
        self.tool("compiler", f"exec {real}", compiler)
        self.run_suite("one", ran="one", status=1)
        shutil.rmtree(self.store, ignore_errors=True)
        # A new helper reads the clock, but only after the compiler was asked about that.
        deep.write_text(good)
        (self.work / "clock").write_text("pub fn deep()->Bytes = if unix_seconds()>0 then \"hi\" else \"\"\n")
        self.tool("compiler", f"""{real}
status=$?
case "$*" in *--proof-tree*) cat "{self.work}/clock" > "{deep}" ;; esac
exit $status""", compiler)
        self.run_suite("one", ran="one")
        self.tool("compiler", f"exec {real}", compiler)
        self.run_suite("one", ran="one")
        self.run_suite("one", ran="one")

    def test_damaged_records_and_a_missing_folder_only_cost_time(self):
        self.run_suite("alone", ran="alone")
        path, = self.records()
        data = path.read_bytes()
        self.assertNotIn(b"alone.slop", data)
        self.assertNotIn(b"fn main", data)
        for bad in (b"", b"9", data[:-1], data[:-1] + bytes([data[-1] ^ 1]), data + b"x", bytes(300)):
            with self.subTest(bad=bad[:20], size=len(bad)):
                path.write_bytes(bad)
                self.run_suite("alone", ran="alone")
                self.run_suite("alone", ran="")
        shutil.rmtree(self.store)
        self.run_suite(ran="one two alone")
        self.run_suite(ran="")
        self.store.chmod(0o755)
        self.run_suite(ran="one two alone")
        self.store.chmod(0o700)
        self.stand_in(f'rm -rf "{self.store}"\nexec {REAL_CC} "$@"')
        self.run_suite("--all", "one", ran="one")
        self.assertEqual(self.records(), [])
        shutil.rmtree(self.store, ignore_errors=True)
        self.store.touch()
        self.stand_in(f'exec {REAL_CC} "$@"')
        self.run_suite(ran="one two alone")
        self.run_suite(ran="one two alone")

    def test_a_signal_while_a_folder_is_made_leaves_nothing_behind(self):
        """Stop the launcher just after mktemp has made its first or its second folder."""
        tools = self.work / "path"
        tools.mkdir()
        for number in (1, 2):
            with self.subTest(number):
                (self.work / "made").write_text("")
                (tools / "mktemp").write_text(f"""#!/bin/sh
{shutil.which("mktemp")} "$@"
echo >> "{self.work}/made"
if [ "$(wc -l < "{self.work}/made")" -eq {number} ]; then kill -TERM "$(cat "{self.work}/launcher")"; fi
""")
                (tools / "mktemp").chmod(0o755)
                run = subprocess.run(["sh", "-c", f'echo $$ > "{self.work}/launcher"; exec "$@"', "sh", self.launcher, "test",
                                      "--no-verify", "--suite", self.suite, "one"], cwd=self.project,
                                     env=self.env | {"PATH": f"{tools}:{os.environ['PATH']}"}, capture_output=True, text=True, timeout=60)
                self.assertEqual((run.returncode, run.stdout, run.stderr), (130, "", ""))
                store = self.slop / "build/tests"
                self.assertEqual(list(self.tmp.iterdir()) + (list(store.iterdir()) if store.exists() else []), [])

    def test_a_run_that_builds_nothing_saves_nothing(self):
        for flags in (["--list"], ["--built", self.work]):
            subprocess.run([self.slop / "slop", "test", "--no-verify", "--suite", self.suite, *flags], cwd=self.project,
                           env=self.env, capture_output=True, timeout=60)
        self.assertFalse((self.slop / "build/tests").exists())

    def test_old_in_tree_records_have_no_authority(self):
        self.run_suite("one", ran="one")
        legacy = self.slop / "build/tests"
        self.store.rename(legacy)
        (legacy / "notes").write_text("keep")
        self.run_suite("one", ran="one")
        self.run_suite("one", ran="")
        self.assertEqual((legacy / "notes").read_text(), "keep")
        (self.project / ".git").mkdir()
        for _ in range(2):
            self.run_suite("one", ran="one", env={"SLOP_CACHE_DIR": str(self.project / "cache")})
        self.assertFalse((self.project / "cache").exists())

    def test_a_verified_test_depends_on_the_verifier(self):
        """Skip a verified test only while the verifier is the same, and never because it passed unverified."""
        contracts = ROOT / "examples/contracts"
        for name in ("increment", "echo"):
            shutil.copy(contracts / f"{name}.slop", self.project)
        self.suite.write_text("increment\tincrement.slop\t\t\t\t0\necho\techo.slop\tabc\tabc\t\t0\n")
        (self.slop / "lab").unlink()
        shutil.copytree(ROOT / "lab", self.slop / "lab", ignore=shutil.ignore_patterns("test_*", "__pycache__"))
        (self.slop / "tools").rename(self.work / "tools")
        shutil.copytree(ROOT / "tools", self.slop / "tools", ignore=shutil.ignore_patterns("test_*", "__pycache__", "ts"))
        self.run_suite("--jobs", "2", ran="increment echo")
        self.run_suite("--jobs", "2", ran="increment echo", policy=None)
        self.run_suite(ran="echo", policy="--verify")
        # The name of the checkout doesn't matter.
        self.slop = self.slop.rename(self.work / "test_slop")
        self.launcher = self.slop / "slop"
        self.run_suite("--jobs", "2", ran="echo", policy=None)
        self.run_suite(ran="echo", policy=None)
        self.change(self.slop / "build/slop-verify")
        self.run_suite("--jobs", "2", ran="increment echo", policy=None)
        self.run_suite(ran="echo", policy=None)
        self.change(self.slop / "lab/contracts.py")
        self.run_suite("--jobs", "2", ran="increment echo", policy=None)
        # Another version of Python or Z3 can come to another result.
        python = self.tool("python", f"""case "$OTHER $*" in
    yes*/lab/solver.py) echo other; exit ;;
    no*/lab/solver.py) exit 1 ;;
esac
exec "{sys.executable}" "$@" """)
        for other, ran in (("", "increment"), ("", ""), ("yes", "increment"), ("yes", ""), ("no", "increment"), ("no", "increment")):
            with self.subTest(other=other, ran=ran):
                self.run_suite("increment", ran=ran, policy=None, env={"PYTHON": str(python), "OTHER": other})
        # The kind of proof is part of the result.
        self.run_suite("--jobs", "2", "--no-z3", ran="increment echo", policy=None)
        source = self.project / "increment.slop"
        source.write_text(source.read_text().replace("add_one(41)", "add_one(255)"))
        self.assertIn("ERROR increment", self.run_suite(ran="increment echo", policy=None, status=2))

    def test_pure_passes_match_cold_runs_across_random_edits(self):
        """Exercise the real CLI twice per edit, including a fresh compiler snapshot on a hit."""
        rng = random.Random(90210)
        trees = [self.project, self.work / "other"]
        shutil.copytree(self.project, trees[1])
        modes = ["pure", "state", "file", "environment"]
        hits = 0
        failures = set()
        for step in range(64):
            # Repeat each mode across two roots, changing only the external inputs.
            if step % 2 == 0:
                mode = modes[step // 2] if step < 8 else rng.choice(modes)
                result = rng.randrange(2) if step >= 8 else 0
                variant = rng.choice(("value()", "value()+0"))
            root = trees[step % 2]
            suite = root / "probe.tsv"
            suite.write_text("probe\tmain.slop\t\t\t\t0\n")
            (root / "main.slop").write_text("use lib.shared.{relay}\nfn main()->usize = relay()\n")
            (root / "lib/shared.slop").write_text(
                f"use lib.deep.{{value}}\npub fn relay()->usize = {variant}\n")
            source = {
                "pure": f"pub fn value()->usize !{{}} ensures out<=1 = {result}",
                "state": f"pub fn value()->usize !{{state}} = {result}",
                "file": 'use std.io.{read}\npub fn value()->usize = match read("input") { '
                        'Ok(s) => if s=="ok" then 0 else 1, Err(e) => 1 }',
                "environment": 'pub fn value()->usize = if env_value("SLOP_PROBE")=="ok" then 0 else 1',
            }[mode]
            (root / "lib/deep.slop").write_text(f"// edit {step}\n" + "\n" * rng.randrange(5) + source + "\n")
            external = "bad" if step % 2 else "ok"
            (root / "input").write_text(external)
            env = self.env | {"SLOP_PROBE": external}
            command = [self.launcher, "test", "--no-verify", "--suite", suite, "--root", root]
            cold = subprocess.run(command, cwd=root, capture_output=True, timeout=30,
                                  env=env | {"SLOP_CACHE_MAX_GB": "0"})
            warm = subprocess.run(command, cwd=root, capture_output=True, timeout=30, env=env)
            with self.subTest(step=step, mode=mode):
                expected = step % 2 if mode in ("file", "environment") else result
                self.assertEqual(cold.returncode, expected, cold.stdout)
                if expected:
                    failures.add(mode)
                if b"unchanged" in warm.stdout:
                    hits += 1
                    self.assertEqual((mode, expected), ("pure", 0))
                if step == 1:
                    self.assertIn(b"unchanged", warm.stdout)
                normalized = warm.stdout.replace(b"  unchanged", b"").replace(b", 1 unchanged", b"")
                self.assertEqual((warm.returncode, normalized, warm.stderr),
                                 (cold.returncode, cold.stdout, cold.stderr))
        self.assertGreater(hits, 2)
        self.assertEqual(failures, set(modes))

    def test_the_launcher_lists_every_file_that_a_verified_build_opens(self):
        hook = self.work / "hook.py"
        opened = self.work / "opened"
        hook.write_text(textwrap.dedent(f"""
            import runpy, sys
            log = open({str(opened)!r}, "a")
            def note(name, args):
                if name == "open" and isinstance(args[0], str):
                    log.write(args[0] + chr(10)), log.flush()
            sys.addaudithook(note)
            sys.argv = sys.argv[next(n for n, arg in enumerate(sys.argv) if arg.endswith("/lab/verified.py")):]
            sys.path[0] = {str(ROOT / "lab")!r}
            runpy.run_path(sys.argv[0], run_name="__main__")
        """))
        python = self.work / "python"
        python.write_text(f'''#!/bin/sh
case "$*" in */lab/verified.py*) exec "{sys.executable}" "{hook}" "$@" ;; esac
exec "{sys.executable}" "$@"
''')
        python.chmod(0o755)
        for name in ("increment", "first_line", "parallel_count", "supervised_count", "reserve", "readings"):
            subprocess.run([ROOT / "slop", "check", ROOT / f"examples/contracts/{name}.slop"], check=True,
                           capture_output=True, timeout=60, env=dict(os.environ, PYTHON=str(python)))
        ours = {Path(line).relative_to(ROOT).as_posix() for line in opened.read_text().splitlines()
                if Path(line).is_relative_to(ROOT) and not Path(line).is_relative_to(ROOT / ".venv")}
        ours = {re.sub(r"__pycache__/(\w+)\..*", r"\1.py", name) for name in ours
                if not name.startswith(("build/", "examples/contracts/"))}
        self.assertTrue({"lab/verified.py", "compiler/effects.slop"} <= ours, ours)
        # Let the launcher ask another program for the hashes to see what it lists.
        listed = self.work / "listed"
        self.tool("sha256sum", f'printf "%s\\n" "$@" >> "{listed}"\nexec {shutil.which("sha256sum")} "$@"')
        self.run_suite("alone", ran="alone", policy="--verify", status=2, env={"PATH": f"{self.work}:{os.environ['PATH']}"})
        names = {Path(line).relative_to(self.slop).as_posix() for line in listed.read_text().splitlines()
                 if line.startswith(str(self.slop))}
        self.assertEqual(ours - names, set())


if __name__ == "__main__":
    unittest.main()
