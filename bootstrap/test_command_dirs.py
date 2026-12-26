"""Exercise std.process on independent workspace roots with real child processes."""

import errno
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from bootstrap.sources import compiler_path
from bootstrap.test_file_input import ROOT, build_c


SLOPC = compiler_path()
PROGRAM = r'''
use std.process.{Status,Report,capture_for,capture_in,batch,enqueue,enqueue_in,run_batch}

fn show(r:Report)->Unit = {
  match r.status {
    Exited(n) => print_line(join_bytes("exit ",number_text(n))),
    LaunchError(n) => print_line(join_bytes("launch ",number_text(n))),
    CaptureError(n) => print_line(join_bytes("capture ",number_text(n))),
    Signalled(n) => print_line(join_bytes("signal ",number_text(n))),
    TimedOut => print_line("timeout"),
    OutputLimit => print_line("limit")
  }
  if r.status==OutputLimit {
    if r.stdout.len>1048576 || r.stderr.len>1048576 { print_line("over limit") }
  } else if r.stdout.len+r.stderr.len>4096 {
    print_num(r.stdout.len)
    print_num(r.stderr.len)
  } else {
    print_bytes(r.stdout)
    print_bytes(r.stderr)
  }
}

fn main(in src:[u8])->Unit = {
  let here=working_dir()
  let pwd=env_value("PWD")
  let ms=parse_num(arg(1))
  let mut cmd=Vec[Bytes]()
  cmd.push(arg(2))
  cmd.push("-I")
  cmd.push("-S")
  cmd.push(arg(3))
  cmd.push(here)
  cmd.push("literal $HOME * ; two words")
  let mut jobs=batch()
  for i in 4..argc() {
    let dir=if arg(i)=="@bytes" then src else arg(i)
    if arg(0)=="one" {
      if dir=="@parent" then show(capture_for(cmd,src,ms))
      else show(capture_in(dir,cmd,src,ms))
    } else if dir=="@empty" {
      let empty=Vec[Bytes]()
      enqueue_in(mut jobs,".",empty,src)
    } else if dir=="@parent" { enqueue(mut jobs,cmd,src) }
    else { enqueue_in(mut jobs,dir,cmd,src) }
  }
  cmd.clear()
  if arg(0)=="many" {
    let replies=run_batch(jobs,ms)
    for i in 0..replies.len { show(replies[i]) }
  }
  if here!=working_dir() || pwd!=env_value("PWD") { print_line("parent changed") }
}
'''

WORKER = r'''
import os, sys, time
from pathlib import Path
parent = Path(sys.argv[1])
assert sys.argv[2:] == ["literal $HOME * ; two words"]
assert os.getcwd() == os.environ['PWD']
assert os.environ.get('SLOP_TEST_KEEP') == 'yes'
if sys.platform.startswith("linux"):
    assert os.path.samefile('/proc/%d/cwd' % os.getppid(), parent)
name = Path.cwd().name
if name in ('workspace first', 'workspace second'):
    # Neither command can succeed if the batch runs sequentially.
    first = name == 'workspace first'
    (parent / ('first' if first else 'second')).touch()
    other = parent / ('second' if first else 'first')
    until = time.monotonic()+3
    while not other.exists():
        if time.monotonic()>until: sys.exit(91)
        time.sleep(.01)
    if first: time.sleep(.08)
data = Path("value.txt").read_bytes()
if data == b'wait': time.sleep(10)
if data == b'125': sys.exit(125)
if data == b'127': sys.exit(127)
if data == b'large': sys.stdout.buffer.write(b'x'*(2**20+1))
elif data == b'errors': sys.stderr.buffer.write(b'y'*(2**20+1))
elif data == b'exact':
    sys.stdout.buffer.write(b'x'*(2**20))
    sys.stderr.buffer.write(b'y'*(2**20))
else:
    sys.stdout.buffer.write(data + b'/' + sys.stdin.buffer.read() + b'\n')
    sys.stderr.buffer.write(data + b'!\n')
'''


def compile_program(text, *flags):
    return subprocess.run([SLOPC, "--root", ROOT, "--file", ROOT / "examples/hello.slop",
                           "--overlay-stdin", *flags], input=text.encode(),
                          capture_output=True, timeout=20)


def launch(code):
    return f"launch {code}\n".encode()


class CommandDirectories(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bin = Path(cls.enterClassContext(tempfile.TemporaryDirectory())) / "program"
        unit = compile_program(PROGRAM)
        if unit.returncode:
            raise RuntimeError(unit.stderr)
        build_c(cls.bin, unit.stdout)

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="Slop root "))).resolve()
        self.script = self.work / "worker script.py"
        self.script.write_text(WORKER)
        (self.work / "value.txt").write_bytes(b"parent")

    def folder(self, value):
        root = self.work / ("workspace " + value)
        root.mkdir()
        (root / "value.txt").write_bytes(value.encode())
        return root

    def run_in(self, *directories, mode="many", exe=sys.executable, data=b"", ms=6000):
        result = subprocess.run([self.bin, mode, str(ms), exe, self.script, *directories],
                                cwd=self.work, env={"PWD": str(self.work), "PATH": "",
                                                    "SLOP_TEST_KEEP": "yes"},
                                input=data, capture_output=True, timeout=12)
        self.assertEqual((result.returncode, result.stderr), (0, b""), result)
        return result.stdout

    def test_concurrent_roots_inherited_command_and_failed_sibling(self):
        first, second = self.folder("first"), self.folder("second")
        self.assertEqual(self.run_in(first, "missing", second.name, "@parent", data=b"\x00\xff"),
                         b"exit 0\nfirst/\x00\xff\nfirst!\n" + launch(errno.ENOENT) +
                         b"exit 0\nsecond/\x00\xff\nsecond!\nexit 0\nparent/\x00\xff\nparent!\n")

    def test_literal_paths_symlink_and_existing_capture(self):
        child = self.folder("a $ * ; b")
        alias = self.work / "alias"
        alias.symlink_to(child)
        self.assertEqual(self.run_in(alias.name, "@parent", mode="one", ms=0),
                         b"exit 0\na $ * ; b/\na $ * ; b!\nexit 0\nparent/\nparent!\n")
        raw = self.work / ("directory-漢" if sys.platform == "darwin" else os.fsdecode(b"directory-\xff"))
        raw.mkdir()
        (raw / "value.txt").write_bytes(b"raw")
        self.assertEqual(self.run_in(raw), b"exit 0\nraw/\nraw!\n")

    def test_invalid_directories_and_executables_are_launch_errors(self):
        a, b = self.folder("125"), self.folder("127")
        for mode in ("one", "many"):
            with self.subTest(mode=mode):
                self.assertEqual(self.run_in("missing", "", "value.txt", "@bytes", a, b,
                                             data=b".\x00more", mode=mode),
                                 launch(errno.ENOENT) + launch(errno.EINVAL) +
                                 launch(errno.ENOTDIR) + launch(errno.EINVAL) +
                                 b"exit 125\nexit 127\n")
                self.assertEqual(self.run_in(a, mode=mode, exe="./worker"), launch(errno.EINVAL))
                self.assertEqual(self.run_in(a, mode=mode, exe=self.work / "missing"), launch(errno.ENOENT))

    def test_timeouts_and_both_stream_limits(self):
        wait, large, errors, exact = map(self.folder, ("wait", "large", "errors", "exact"))
        for mode in ("one", "many"):
            with self.subTest(mode=mode):
                self.assertEqual(self.run_in(wait, mode=mode, ms=100), b"timeout\n")
                self.assertEqual(self.run_in(large, errors, exact, mode=mode),
                                 b"limit\nlimit\nexit 0\n1048576\n1048576\n")
        self.assertEqual(self.run_in(wait, self.folder("ready"), ms=3000),
                         b"timeout\nexit 0\nready/\nready!\n")

    def test_queued_empty_argument_list_fails_only_its_own_slot(self):
        self.assertEqual(self.run_in("@empty", self.folder("ready")),
                         launch(errno.EINVAL) + b"exit 0\nready/\nready!\n")

    def test_later_batch_windows_keep_directory_and_error_slots_in_order(self):
        # Two complete windows followed by one job. Keep this cheap by
        # using mostly failed launches, with real calls at the boundaries.
        a, b = self.folder("a"), self.folder("b")
        jobs = ["missing"] * 65
        expected = [launch(errno.ENOENT)] * len(jobs)
        for i, path, name in ((0, a, "a"), (31, b, "b"), (32, "@parent", "parent"),
                              (63, a, "a"), (64, b, "b")):
            jobs[i] = path
            expected[i] = f"exit 0\n{name}/input\n{name}!\n".encode()
        self.assertEqual(self.run_in(*jobs, data=b"input"), b"".join(expected))

    def test_unsupported_spawn_action_fails_without_running_in_wrong_directory(self):
        self.bin = self.work / "older libc"
        build_c(self.bin, b"#define SLOP_HAVE_SPAWN_CHDIR 0\n" + compile_program(PROGRAM).stdout)
        folder = self.folder("child")
        for mode in ("one", "many"):
            with self.subTest(mode=mode):
                self.assertEqual(self.run_in(folder, "@parent", mode=mode),
                                 launch(errno.ENOTSUP) + b"exit 0\nparent/\nparent!\n")

    def test_effects_target_and_directory_lifetime(self):
        for broken, flags, reason in [
            (PROGRAM, ["--target", "wasm32-wasi"], b"unavailable on wasm32-wasi"),
            (PROGRAM + 'fn bad(in v:Vec[Bytes])->Report !{io,alloc,state,clock} = capture_in(".",v,"",1)',
             [], b"missing effect"),
            (PROGRAM + '''
fn bad(in v:Vec[Bytes])->Unit = {
  let mut jobs=batch()
  scratch {
    let dir=join_bytes("candidate ",number_text(1))
    enqueue_in(mut jobs,dir,v,"")
  }
}
''', [], b"scratch value cannot escape"),
        ]:
            result = compile_program(broken, *flags)
            self.assertEqual((result.returncode, result.stdout), (1, b""), result)
            self.assertIn(reason, result.stderr)
