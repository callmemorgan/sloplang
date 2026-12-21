"""Live process slots, independent deadlines, input readiness and cleanup."""

import errno
import os
from pathlib import Path
import resource
import select
import signal
import subprocess
import sys
import tempfile
import unittest

from bootstrap.sources import compiler_path
from bootstrap.test_file_input import ROOT, build_c

DRIVER = r'''
use std.process.{Pool,Event,Status,Report,open_pool,submit,wait_event,poll_event,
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
  if mode=="quiet" {
    let mut cmd=Vec[Bytes]()
    cmd.push("/bin/true")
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

WORKER = r'''
import os, sys, time
mode = sys.argv[1]
assert sys.stdin.buffer.read() == b"input"
if mode == "sleep":
    with open("attempts", "a") as f:
        print(os.getpid(), file=f)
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
        cls.script = tmp / "worker helper.py"
        cls.script.write_text(WORKER)

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def args(self, mode):
        return [self.exe, mode, sys.executable, self.script]

    def invoke(self, mode, status=0):
        p = subprocess.run(self.args(mode), cwd=self.root, capture_output=True, input=b"", timeout=10)
        self.assertEqual(p.returncode, status, p)
        if not status:
            self.assertFalse(p.stderr)
        return p.stdout.decode().splitlines()

    def check_reaped(self):
        attempts = (self.root / "attempts").read_text().splitlines()
        self.assertEqual(len(attempts), 1)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(attempts[0]), 0)

    def test_admission_errors_and_stale_handle(self):
        self.assertEqual(self.invoke("invalid", 2), [str(errno.EINVAL)])
        self.assertEqual(self.invoke("admit"), [
            "idle", "idle", str(errno.EEXIST), str(errno.EAGAIN), str(errno.ENOENT),
            str(errno.EBUSY), "launch " + str(errno.EBUSY), "1 launch " + str(errno.ENOENT),
            "2 launch " + str(errno.ENOENT), "idle", str(errno.EBADF), "idle"])

    def test_first_job_needs_third_job_to_finish(self):
        lines = self.invoke("replace")
        self.assertEqual(lines[:3], ["2 exit 0", "0", "0"])
        self.assertCountEqual(lines[3:], ["1 exit 0", "3 exit 0", "0", "0", "0", "0"])
        self.check_reaped()

    def test_cancel_after_side_effect_keeps_sibling_and_never_retries(self):
        self.assertEqual(self.invoke("cancel"), ["2 exit 0", "0", "0", f"1 signal {signal.SIGKILL}",
                                                "3 exit 0", "8", "0"])
        self.check_reaped()

    def test_dual_stream_limit_and_independent_timeout(self):
        self.assertCountEqual(self.invoke("timeout"), ["2 exit 0", "1048576", "1048576", "1 timeout"])
        self.assertCountEqual(self.invoke("overflow"), ["1 limit", "2 exit 0", "8", "0"])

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
                self.assertEqual(self.invoke(mode, 2 if mode == "trap" else 0), ["2 exit 0", "0", "0"])
                self.check_reaped()
                (self.root / "attempts").unlink()
                (self.root / "started").unlink()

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
