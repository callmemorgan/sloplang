"""Live process slots, independent deadlines, input readiness and cleanup."""

import errno
from itertools import combinations, count
import os
from pathlib import Path
import resource
import select
import signal
import subprocess
import sys
import tempfile
import time
import unittest

from bootstrap.sources import compiler_path
from bootstrap.test_file_input import ROOT, build_c

# helper() starts a process that adds a line to "late" once "go" exists. It
# keeps the pipes of its job open and ends when its folder is removed. With
# flood, it writes to stdout from the moment its job exits until that fails.
HELPER = r'''
import os, time
def helper(flood=False):
    ready = os.pipe()
    leader = os.getpid()
    if os.fork():
        os.close(ready[1])
        assert os.read(ready[0], 1)
        return
    with open("helpers", "a") as f:
        print(os.getpid(), file=f)
    os.write(ready[1], b"x")
    until = time.monotonic() + 15
    if flood:
        os.close(2)
        while os.getppid() == leader:
            pass
        open("flood", "w").close()
        try:
            while time.monotonic() < until:
                os.write(1, b"y"*4096)
        except BrokenPipeError:
            pass
    while os.path.exists("helpers") and time.monotonic() < until:
        if os.path.exists("go"):
            with open("late", "a") as f:
                print("done", file=f)
            break
        time.sleep(.005)
    os._exit(0)
'''


def finish_helpers(root):
    """Let the helpers finish. Count those that started and those that were not killed."""
    pids = (root / "helpers").read_text().split()
    (root / "go").touch()
    for pid in pids:
        until = time.monotonic() + 20
        while running(pid):
            if time.monotonic() > until:
                raise AssertionError(f"helper {pid} still runs")
            time.sleep(.005)
    late = root / "late"
    finished = len(late.read_text().split()) if late.exists() else 0
    for name in ("helpers", "go", "late"):
        (root / name).unlink(missing_ok=True)
    return len(pids), finished


def running(pid):
    if sys.platform == "darwin":
        result = subprocess.run(["ps", "-p", str(int(pid)), "-o", "state="], capture_output=True)
        return bool(result.stdout.strip()) and not result.stdout.lstrip().startswith(b"Z")
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except (FileNotFoundError, ProcessLookupError):
        return False
    return stat.rsplit(")", 1)[1].split()[0] not in ("Z", "X")


DRIVER = r'''
use std.process.{Pool,Event,Status,Report,open_pool,submit,submit_args,wait_event,poll_event,
                 cancel_job,close_pool,capture}

fn show(status:Status)->Unit = match status {
  Exited(n) => print_line(join_bytes("exit ",number_text(n))),
  Signalled(n) => print_line(join_bytes("signal ",number_text(n))),
  LaunchError(n) => print_line(join_bytes("launch ",number_text(n))),
  CaptureError(n) => print_line(join_bytes("capture ",number_text(n))),
  TimedOut => print_line("timeout"),
  OutputLimit => print_line("limit")
}

fn display(event:Event)->Unit = {
  match event {
    Completed(job) => {
      write_num(job.id)
      print_bytes(" ")
      show(job.report.status)
      if job.report.status==Exited(0) {
        print_num(job.report.stdout.len)
        print_num(job.report.stderr.len)
      }
    },
    EndOfInput => print_line("end"),
    InputData(bytes) => print_line(join_bytes("input ",bytes)),
    Idle => print_line("idle")
  }
  flush_stdout()
}

fn worker(p:Pool,id:usize,mode:Bytes,ms:usize)->Result[Unit,usize] = {
  let mut cmd=Vec[Bytes]()
  cmd.push(arg(1))
  cmd.push("-S")
  cmd.push(arg(2))
  cmd.push(mode)
  submit(p,id,cmd,"input",ms)
}

fn admission(result:Result[Unit,usize])->Unit = match result {
  Ok => print_line("ok"),
  Err(code) => print_num(code)
}

fn drive(p:Pool,mode:Bytes)->Result[Unit,usize] = {
  if mode=="slots" {
    let args=strings()
    text_set(args,0,"/usr/bin/printf")
    text_set(args,1,"[%s]")
    text_set(args,2,"first")
    submit_args(p,1,args,4,"",0)?
    text_set(args,2,"last")
    submit_args(p,2,args,3,"",0)?
    text_set(args,2,"changed")
    for i in 0..2 {
      match wait_event(p,0)? {
        Completed(job) => print_line(job.report.stdout),
        InputData(bytes) => print_line("unexpected input"),
        EndOfInput | Idle => print_line("unexpected event")
      }
    }
    return Ok()
  }
  if mode=="quiet" {
    let mut cmd=Vec[Bytes]()
    cmd.push("/usr/bin/true")
    for i in 0..96 {
      scratch {
        submit(p,i,cmd,"",5000)?
        display(wait_event(p,0)?)
      }
    }
    worker(p,96,"quiet",350)?
    worker(p,97,"quiet-error",5000)?
    display(wait_event(p,0)?)
    display(wait_event(p,0)?)
    return Ok()
  }
  if mode=="admit" {
    display(poll_event(p)?)
    display(wait_event(p,0)?)
    let mut bad=Vec[Bytes]()
    bad.push("/no/such/slop-test-program")
    submit(p,1,bad,"",0)?
    admission(submit(p,1,bad,"",0))
    submit(p,2,bad,"",0)?
    admission(submit(p,3,bad,"",0))
    admission(cancel_job(p,9))
    match open_pool(1) { Ok(nested) => print_line("nested"), Err(code) => print_num(code) }
    show(capture(bad,"").status)
    display(wait_event(p,0)?)
    display(wait_event(p,0)?)
    display(poll_event(p)?)
    return Ok()
  }
  if mode=="read" {
    for i in 0..2 {
      let ev=wait_event(p,16)?
      display(ev)
      worker(p,i,"echo",5000)?
      display(wait_event(p,16)?)
    }
    display(wait_event(p,16)?)
    return Ok()
  }
  if mode=="one" {
    worker(p,1,arg(3),5000)?
    display(wait_event(p,0)?)
    return Ok()
  }
  if mode=="close-late" || mode=="cancel-late" {
    worker(p,1,"leave",0)?
    print_bytes(stdin_chunk(1))
    if mode=="cancel-late" {
      cancel_job(p,1)?
      display(wait_event(p,0)?)
    }
    return Ok()
  }
  if mode=="close" || mode=="trap" || mode=="signal" || mode=="scratch" {
    worker(p,1,"sleep",0)?
    worker(p,2,"started",5000)?
    display(wait_event(p,0)?)
    if mode=="signal" { display(wait_event(p,0)?) }
    if mode=="trap" { print_num(parse_num(arg(0))) }
    return Ok()
  }
  if mode=="replace" || mode=="cancel" {
    worker(p,1,"sleep",4000)?
    worker(p,2,"started",4000)?
    display(wait_event(p,0)?)
    if mode=="cancel" { cancel_job(p,1)? }
    worker(p,3,if mode=="cancel" then "echo" else "release",4000)?
    display(wait_event(p,0)?)
    display(wait_event(p,0)?)
    return Ok()
  }
  if mode=="timeout" {
    worker(p,1,"sleep",350)?
    worker(p,2,"streams",5000)?
  } else {
    worker(p,1,"overflow",5000)?
    worker(p,2,"echo",5000)?
  }
  display(wait_event(p,0)?)
  display(wait_event(p,0)?)
  Ok()
}

fn exercise()->Result[Unit,usize] = {
  let mode=arg(0)
  if mode=="scratch" {
    scratch {
      let scoped=open_pool(2)?
      drive(scoped,mode)?
    }
    let next=open_pool(1)?
    close_pool(next)?
    return Ok()
  }
  let p=open_pool(if mode=="invalid" then 33 else 2)?
  drive(p,mode)?
  close_pool(p)?
  if mode=="admit" {
    let fresh=open_pool(1)?
    admission(close_pool(p))
    display(wait_event(fresh,0)?)
    close_pool(fresh)?
  }
  Ok()
}

fn main()->usize = match exercise() {
  Ok => 0,
  Err(code) => {
    print_num(code)
    2
  }
}
'''

WORKER = HELPER + r'''
import fcntl, sys
mode = sys.argv[1]
assert sys.stdin.buffer.read() == b"input"
if mode in ("sleep", "leave", "leave-error", "leave-signal", "leave-flood", "overflow", "late-output",
            "late-overflow"):
    helper(mode == "leave-flood")
    with open("attempts", "a") as f:
        print(os.getpid(), file=f)
if mode == "leave":
    pass
elif mode in ("leave-error", "leave-flood"):
    sys.exit(7)
elif mode == "leave-signal":
    os.kill(os.getpid(), 9)
elif mode == "sleep":
    open("started", "w").close()
    while not os.path.exists("release"):
        time.sleep(.005)
elif mode == "started":
    while not os.path.exists("started"):
        time.sleep(.005)
elif mode == "release":
    open("release", "w").close()
elif mode == "streams":
    for _ in range(256):
        sys.stdout.buffer.write(b"o"*4096)
        sys.stderr.buffer.write(b"e"*4096)
elif mode == "overflow":
    sys.stdout.buffer.write(b"x"*1048577)
elif mode in ("late-output", "late-overflow"):
    if mode == "late-overflow":
        os.write(1, b"x"*1048576)
    open("full", "w").close()
    while not os.path.exists("exiting"):
        time.sleep(.005)
    if mode == "late-overflow":
        os.write(1, b"x")
    else:
        for fd in 1, 2:
            if hasattr(fcntl, "F_SETPIPE_SZ"):
                fcntl.fcntl(fd, fcntl.F_SETPIPE_SZ, 262144)
            os.write(fd, b"x"*(4096 if sys.platform == "darwin" else 262144))
elif mode in ("quiet", "quiet-error"):
    os.close(1)
    os.close(2)
    time.sleep(30 if mode == "quiet" else .01)
    os._exit(42)
elif mode == "echo":
    sys.stdout.buffer.write(b"received")
else:
    raise AssertionError(mode)
'''

# Runs two jobs and returns the sum of their launch errors, because stdout
# may be closed. Any other wrong reply counts 100.
CLOSED = r'''
use std.process.{Report,Event,Status,capture,capture_in,batch,enqueue,enqueue_in,run_batch,
                 open_pool,submit,wait_event,close_pool}

fn score(r:Report)->usize = match r.status {
  Exited(n) => if n==0 && r.stdout=="out" && r.stderr=="err" then 0 else 100,
  LaunchError(n) => n,
  Signalled(n) => 100,
  CaptureError(n) => 100,
  TimedOut | OutputLimit => 100
}

fn pooled(in cmd:Vec[Bytes],input:Bytes)->Result[usize,usize] = {
  let p=open_pool(2)?
  submit(p,1,cmd,input,0)?
  submit(p,2,cmd,input,0)?
  let mut total=0
  for i in 0..2 {
    match wait_event(p,0)? {
      Completed(job) => { total=total+score(job.report) },
      InputData(bytes) => { total=total+100 },
      EndOfInput | Idle => { total=total+100 }
    }
  }
  close_pool(p)?
  Ok(total)
}

fn main()->usize = {
  let mode=arg(0)
  let mut cmd=Vec[Bytes]()
  for i in 1..argc() { cmd.push(arg(i)) }
  if mode=="one" { return score(capture(cmd,"input"))+score(capture(cmd,"input")) }
  if mode=="directory" {
    return score(capture_in("child",cmd,"input",0))+score(capture_in("child",cmd,"input",0))
  }
  if mode=="batch" {
    let mut jobs=batch()
    enqueue(mut jobs,cmd,"input")
    enqueue_in(mut jobs,"child",cmd,"input")
    let replies=run_batch(jobs,0)
    return score(replies[0])+score(replies[1])
  }
  match pooled(cmd,if mode=="null" then "" else "input") { Ok(total) => total, Err(code) => 100+code }
}
'''

# Refuse the chosen call that opens or changes a descriptor. Exit with 99 if
# the program ends with other descriptors than it started with.
REFUSAL = rb'''
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
static int test_calls;
static int test_refused(void) {
    const char *turn = getenv("TEST_REFUSE");
    if (!turn || ++test_calls != atoi(turn)) return 0;
    errno = EMFILE;
    return 1;
}
static unsigned test_open(void) {
    unsigned found = 0;
    for (int fd = 0; fd < 32; ++fd) found |= (unsigned)(fcntl(fd, F_GETFD) >= 0) << fd;
    return found;
}
static unsigned test_before;
__attribute__((constructor)) static void test_start(void) { test_before = test_open(); }
__attribute__((destructor)) static void test_end(void) { if (test_open() != test_before) _exit(99); }
#define tmpfile() (test_refused() ? NULL : tmpfile())
#define pipe(fds) (test_refused() ? -1 : pipe(fds))
#define pipe2(fds, flags) (test_refused() ? -1 : pipe2(fds, flags))
#define posix_spawn_file_actions_addopen(...) (test_refused() ? EMFILE : posix_spawn_file_actions_addopen(__VA_ARGS__))
#define fcntl(...) (test_refused() ? -1 : fcntl(__VA_ARGS__))
#define posix_spawn(...) (test_refused() ? EMFILE : posix_spawn(__VA_ARGS__))
'''

# Report an error for one call as soon as the job runs. After it has created
# "full", a job writes and exits between the last read and waitid.
# With TEST_FAULT=flood, a helper always refills the pipe before the next read.
FAULTS = rb'''
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>
static int test_named(const char *name) {
    const char *fault = getenv("TEST_FAULT");
    return fault && !strcmp(fault, name);
}
static int test_fault(const char *name) {
    if (!test_named(name) || access("started", F_OK)) return 0;
    errno = EIO;
    return 1;
}
static int test_wait(idtype_t type, id_t id, siginfo_t *info, int flags) {
    static int full;
    if (test_fault("waitid")) return -1;
    if (!access("full", F_OK) && full++) {
        close(open("exiting", O_CREAT | O_WRONLY, 0600));
        flags = WEXITED | WNOWAIT;
    }
    int rc = waitid(type, id, info, flags);
    while (!rc && info->si_pid && test_named("flood") && access("flood", F_OK)) usleep(1000);
    return rc;
}
static ssize_t test_read(int fd, void *data, size_t size) {
    if (test_fault("read")) return -1;
    if (test_named("flood") && !access("flood", F_OK)) poll(&(struct pollfd){fd, POLLIN, 0}, 1, 1000);
    return read(fd, data, size);
}
#define waitid test_wait
#define read(...) test_read(__VA_ARGS__)
'''

INSPECT = r'''
import os, stat, sys
from pathlib import Path
# The listing holds descriptor 3 itself.
found = sorted(map(int, os.listdir("/dev/fd" if sys.platform == "darwin" else "/proc/self/fd")))
modes = [os.fstat(fd).st_mode for fd in range(3)]
pipes = {os.fstat(fd).st_ino for fd in (1, 2) if stat.S_ISFIFO(modes[fd])}
with open(sys.argv[1], "a") as f:
    print(found, stat.S_ISREG(modes[0]), len(pipes), sys.stdin.read(), Path.cwd().name, file=f)
sys.stdout.write("out")
sys.stderr.write("err")
'''


class PoolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.exe = tmp / "driver"
        exe = [compiler_path(), "--file", ROOT / "examples/dispatch.slop", "--overlay-stdin"]
        code = subprocess.run(exe, input=DRIVER.encode(), capture_output=True, timeout=20)
        if code.returncode:
            raise RuntimeError(code.stderr.decode())
        build_c(cls.exe, code.stdout)
        cls.fallback = tmp / "driver-fallback"
        build_c(cls.fallback, b"#define SLOP_NO_PIDFD\n" + code.stdout)
        cls.faults = tmp / "driver-faults"
        build_c(cls.faults, FAULTS + code.stdout)
        cls.script = tmp / "worker helper.py"
        cls.script.write_text(WORKER)

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def args(self, mode, *extra):
        return [self.exe, mode, sys.executable, self.script, *extra]

    def invoke(self, mode, *extra, status=0, exe=None, env=None):
        p = subprocess.run(self.args(mode, *extra), executable=exe, cwd=self.root, env=env,
                           capture_output=True, input=b"", timeout=10)
        self.assertEqual(p.returncode, status, p)
        if not status:
            self.assertFalse(p.stderr)
        return p.stdout.decode().splitlines()

    def check_reaped(self, helpers=0):
        self.assertEqual(finish_helpers(self.root), (1, helpers))
        attempts = (self.root / "attempts").read_text().splitlines()
        self.assertEqual(len(attempts), 1)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(attempts[0]), 0)

    def test_argument_slots_can_be_reused_before_collecting_a_reply(self):
        self.assertCountEqual(self.invoke("slots"), ["[first][]", "[last]"])

    def test_admission_errors_and_stale_handle(self):
        self.assertEqual(self.invoke("invalid", status=2), [str(errno.EINVAL)])
        self.assertEqual(self.invoke("admit"), [
            "idle", "idle", str(errno.EEXIST), str(errno.EAGAIN), str(errno.ENOENT),
            str(errno.EBUSY), "launch " + str(errno.EBUSY), "1 launch " + str(errno.ENOENT),
            "2 launch " + str(errno.ENOENT), "idle", str(errno.EBADF), "idle"])

    def test_first_job_needs_third_job_to_finish(self):
        lines = self.invoke("replace")
        self.assertEqual(lines[:3], ["2 exit 0", "0", "0"])
        self.assertCountEqual(lines[3:], ["1 exit 0", "3 exit 0", "0", "0", "0", "0"])
        self.check_reaped(helpers=1)

    def test_cancel_after_side_effect_keeps_sibling_and_never_retries(self):
        self.assertEqual(self.invoke("cancel"), ["2 exit 0", "0", "0", f"1 signal {signal.SIGKILL}",
                                                "3 exit 0", "8", "0"])
        self.check_reaped()

    def test_dual_stream_limit_and_independent_timeout(self):
        self.assertCountEqual(self.invoke("overflow"), ["1 limit", "2 exit 0", "8", "0"])
        self.check_reaped()
        self.assertCountEqual(self.invoke("timeout"), ["2 exit 0", "1048576", "1048576", "1 timeout"])

    def test_closed_pipes_still_wait_for_exit_and_recycle_descriptors(self):
        def low_limit():
            soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
            resource.setrlimit(resource.RLIMIT_NOFILE, (min(32, soft), hard))

        for exe in (self.exe, self.fallback):
            with self.subTest(exe=exe):
                p = subprocess.run([exe, *self.args("quiet")[1:]], cwd=self.root, preexec_fn=low_limit,
                                   capture_output=True, timeout=10)
                self.assertEqual((p.returncode, p.stderr), (0, b""), p)
                lines = p.stdout.decode().splitlines()
                self.assertEqual(lines[:-2], [s for i in range(96) for s in (f"{i} exit 0", "0", "0")])
                self.assertCountEqual(lines[-2:], ["96 timeout", "97 exit 42"])

    def test_normal_close_scratch_exit_and_fatal_check_reap_children(self):
        for mode in ("close", "scratch", "trap"):
            with self.subTest(mode=mode):
                self.assertEqual(self.invoke(mode, status=2 if mode == "trap" else 0), ["2 exit 0", "0", "0"])
                self.check_reaped()
                (self.root / "attempts").unlink()
                (self.root / "started").unlink()

    def test_job_that_exits_by_itself_leaves_its_helper_running(self):
        for mode, reply in [("leave", ["1 exit 0", "0", "0"]), ("leave-error", ["1 exit 7"]),
                            ("leave-signal", [f"1 signal {signal.SIGKILL}"])]:
            with self.subTest(mode=mode):
                self.assertEqual(self.invoke("one", mode), reply)
                self.check_reaped(helpers=1)
                (self.root / "attempts").unlink()

    def test_close_and_cancel_leave_the_helper_of_a_job_that_already_exited(self):
        attempts = self.root / "attempts"
        for mode, reply in ("close-late", b"x"), ("cancel-late", b"x1 exit 0\n0\n0\n"):
            with self.subTest(mode=mode):
                p = self.start(mode)
                until = time.monotonic() + 10
                while not attempts.exists() or not attempts.read_text() or running(attempts.read_text().strip()):
                    self.assertLess(time.monotonic(), until)
                    time.sleep(.005)
                self.assertEqual(p.communicate(b"x", timeout=5), (reply, b""))
                self.check_reaped(helpers=1)
                attempts.unlink()

    def test_helper_that_fills_the_pipe_does_not_change_the_reply(self):
        self.assertEqual(self.invoke("one", "leave-flood", exe=self.faults,
                                     env=dict(os.environ, TEST_FAULT="flood")), ["1 exit 7"])
        self.check_reaped(helpers=1)

    def test_stream_and_wait_errors_stop_the_helper(self):
        for call in ("read", "waitid"):
            with self.subTest(call=call):
                self.assertEqual(self.invoke("one", "sleep", exe=self.faults,
                                             env=dict(os.environ, TEST_FAULT=call)), [f"1 capture {errno.EIO}"])
                self.check_reaped()
                (self.root / "attempts").unlink()
                (self.root / "started").unlink()

    def test_output_written_as_the_job_exits_is_complete(self):
        # Both writes must fit while the dispatcher is waiting for exit.
        size = "4096" if sys.platform == "darwin" else "262144"
        self.assertEqual(self.invoke("one", "late-output", exe=self.faults), ["1 exit 0", size, size])
        self.check_reaped(helpers=1)

    def test_output_limit_reached_as_the_job_exits_stops_the_helper(self):
        self.assertEqual(self.invoke("one", "late-overflow", exe=self.faults), ["1 limit"])
        self.check_reaped()

    def start(self, mode):
        p = subprocess.Popen(self.args(mode), cwd=self.root, bufsize=0, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.enterContext(p)
        self.addCleanup(lambda: p.terminate() if p.poll() is None else None)
        return p

    def line(self, p):
        self.assertTrue(select.select([p.stdout], [], [], 5)[0], "no reply while input pipe open")
        return p.stdout.readline()

    def test_wait_completes_on_either_stream_before_eof(self):
        p = self.start("read")
        for i, data in enumerate((b"first", b"next")):
            p.stdin.write(data)
            self.assertEqual(self.line(p), b"input " + data + b"\n")
            self.assertEqual(self.line(p), f"{i} exit 0\n".encode())
            self.assertEqual((self.line(p), self.line(p)), (b"8\n", b"0\n"))
        self.assertEqual(p.communicate(timeout=5), (b"end\n", b""))
        self.assertEqual(p.returncode, 0)

    def test_signal_is_propagated_after_cleanup(self):
        p = self.start("signal")
        self.assertEqual(self.line(p), b"2 exit 0\n")
        p.terminate()
        p.communicate(timeout=5)
        self.assertEqual(p.returncode, -signal.SIGTERM)
        self.check_reaped()


class ClosedStandardDescriptors(unittest.TestCase):
    closed = [fds for n in range(4) for fds in combinations(range(3), n)]

    @classmethod
    def setUpClass(cls):
        cls.exe = Path(cls.enterClassContext(tempfile.TemporaryDirectory())) / "driver"
        code = subprocess.run([compiler_path(), "--file", ROOT / "examples/dispatch.slop", "--overlay-stdin"],
                              input=CLOSED.encode(), capture_output=True, timeout=20)
        if code.returncode:
            raise RuntimeError(code.stderr.decode())
        build_c(cls.exe, REFUSAL + code.stdout)

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "child").mkdir()

    def invoke(self, closed, *args, refuse=0):
        def close():
            for fd in closed:
                os.close(fd)

        p = subprocess.run([self.exe, *args], cwd=self.root, preexec_fn=close, input=b"", timeout=20,
                           capture_output=True, env=dict(os.environ, TEST_REFUSE=str(refuse)))
        self.assertEqual((p.stdout, p.stderr), (b"", b""))
        return p.returncode

    def test_jobs_get_their_own_streams_and_nothing_else(self):
        seen = self.root / "seen"
        for mode, folders in [("one", [self.root.name]*2), ("directory", ["child"]*2),
                              ("batch", [self.root.name, "child"]), ("pool", [self.root.name]*2)]:
            for closed in self.closed:
                with self.subTest(mode=mode, closed=closed):
                    seen.write_bytes(b"")
                    self.assertEqual(self.invoke(closed, mode, sys.executable, "-IS", "-c", INSPECT, seen), 0)
                    self.assertCountEqual(seen.read_text().splitlines(),
                                          [f"[0, 1, 2, 3] True 2 input {name}" for name in folders])

    def test_only_a_pool_leaves_helpers_of_finished_jobs_running(self):
        script = HELPER + r'''
import sys
os.chdir(sys.argv[1])
helper()
sys.stdout.write("out")
sys.stderr.write("err")
'''
        for mode in ("one", "directory", "batch", "pool"):
            with self.subTest(mode=mode):
                self.assertEqual(self.invoke((), mode, sys.executable, "-IS", "-c", script, self.root), 0)
                self.assertEqual(finish_helpers(self.root), (2, 2 if mode == "pool" else 0))

    def test_empty_input_and_closed_descriptors(self):
        seen = self.root / "seen"
        for closed in self.closed:
            with self.subTest(closed=closed):
                seen.write_bytes(b"")
                self.assertEqual(self.invoke(closed, "null", sys.executable, "-IS", "-c", INSPECT, seen), 0)
                self.assertEqual(seen.read_text().splitlines(), [f"[0, 1, 2, 3] False 2  {self.root.name}"] * 2)
                self.assertEqual(self.invoke(closed, "null", "/bin/sh", "-c", "printf out; printf err >&2",
                                             refuse=1), errno.EMFILE)

    def test_refused_calls_fail_one_job_and_release_its_descriptors(self):
        calls = {}
        for closed in self.closed:
            with self.subTest(closed=closed):
                for turn in count(1):
                    status = self.invoke(closed, "pool", "/bin/sh", "-c", "printf out; printf err >&2",
                                         refuse=turn)
                    if not status:
                        break
                    self.assertEqual(status, errno.EMFILE, turn)
                calls[closed] = turn - 1
        # Each launch opens three things, changes four descriptors and
        # spawns. Only a closed descriptor may cost more than that.
        self.assertLessEqual(calls[()], 2*8)
        self.assertEqual(max(calls, key=calls.get), (0, 1, 2))
