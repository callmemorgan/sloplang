"""Exercise the POSIX runner with short, self-contained child programs."""

import fcntl
from pathlib import Path
import sys
import tempfile
import time
import unittest

from benchmarks.process import ProcessLimit, run


class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.cwd = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def python(self, code, **options):
        return run([sys.executable, "-I", "-S", "-c", code], cwd=self.cwd, **options)

    def test_full_pipes_and_independent_limits(self):
        data = bytes(range(256)) * 4096
        result = self.python("""
import sys
sys.stderr.buffer.write(b'e' * 1048576)
sys.stdout.buffer.write(sys.stdin.buffer.read())
sys.exit(7)
""", data=data, limit=len(data))
        self.assertEqual(result.returncode, 7)
        self.assertEqual(result.stdout, data)
        self.assertEqual(result.stderr, b"e" * len(data))

    def test_child_closes_stdin_early(self):
        result = self.python("import os; os.close(0); print('ok')", data=b"x" * 1048576)
        self.assertEqual(result.stdout, b"ok\n")

    def test_excess_output_before_exit(self):
        for fd, stream in ((1, "stdout"), (2, "stderr")):
            with self.subTest(fd=fd), self.assertRaisesRegex(ProcessLimit, f"{stream} output limit"):
                self.python(f"import os, time; os.write({fd}, b'abc'); time.sleep(5)", limit=2)

    def test_timeout_with_blocked_input_or_closed_pipes(self):
        for setup in ("pass", "os.close(0); os.close(1); os.close(2)"):
            with self.subTest(setup=setup), self.assertRaisesRegex(ProcessLimit, "timeout"):
                self.python(f"import os, time; {setup}; time.sleep(5)", data=b"x" * 1048576, timeout=0.2)

    def test_timeout_kills_child_holding_inherited_pipes(self):
        with self.assertRaisesRegex(ProcessLimit, "timeout"):
            self.python("""
import fcntl, os, time
if os.fork():
    os._exit(0)
with open('running', 'w') as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    time.sleep(30)
""", timeout=2)

        self.assert_child_stopped()

    def test_successful_parent_cannot_leave_a_background_child(self):
        result = self.python("""
import fcntl, os, time
read, write = os.pipe()
if os.fork():
    os.close(write)
    assert os.read(read, 1) == b'x'
    os._exit(0)
for fd in (0, 1, 2):
    os.close(fd)
with open('running', 'w') as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    os.write(write, b'x')
    time.sleep(30)
""")
        self.assertEqual(result.returncode, 0)
        self.assert_child_stopped()

    def assert_child_stopped(self):
        # A killed grandchild may briefly remain in the process table.
        with (self.cwd / "running").open("r+") as lock:
            for _ in range(1000):
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    return
                except BlockingIOError:
                    time.sleep(0.01)
        self.fail("grandchild still holds its lock")
