"""Run the native suite through the public launcher, including its error paths."""

from contextlib import suppress
import json
import os
from pathlib import Path
import signal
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
        p = subprocess.run([SLOP, "test", "--no-verify", "--suite", self.suite, *flags, *args], cwd=self.root,
                           env=self.env, capture_output=True, timeout=30)
        self.assertEqual((p.returncode, list(self.tmp.iterdir())), (status, []), (p.stdout, p.stderr))
        return p

    def test_default_names_and_filter(self):
        lines = subprocess.check_output([SLOP, "test", "--list"], cwd=ROOT).splitlines()
        self.assertEqual(len(set(lines)), 34)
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
        p = self.invoke("--timeout", "150", status=1)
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
        p = subprocess.run([ROOT / "build/slopc", "--json", "--file", ROOT / "examples/hello.slop",
                            "--overlay-stdin"], input=data, capture_output=True)
        self.assertEqual((p.returncode, p.stdout), (1, b""))
        self.assertIn(b"scoped storage", p.stderr)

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
                p = self.invoke("--retry-safe", "repeat", "--timeout", "150")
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
            p = self.invoke("--jobs", jobs, "--timeout", "150", "--retry-safe", "retry", status=1)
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
        import sys
        worker = self.bin / "worker"
        worker.write_text(f"""#!{sys.executable}
import fcntl, os, sys, time
def change(n):
    with open("lock", "a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        lock.seek(0)
        values = [int(x) for x in lock.read().split()] or [0]
        lock.write(str(values[-1]+n) + " ")
change(1)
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
