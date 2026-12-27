"""run_copies: private copies of a program, whole replies in order or none."""

import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

from bootstrap.test_compiler import ROOT
from bootstrap.test_file_sink import raw_sink_library

COMPILER = os.environ.get("SLOPC") or str(ROOT / "build/slopc")
TYPES = "type State={memo:Words,names:WordMap,dst:Buffer,ends:Words}\n"
CALL = """
fn main()->Unit = {
  let dst=buffer()
  let ends=words(0)
  let ok=run_copies(3,dst,ends,7,work)
  print_num(if ok then 1 else 0)
  print_num(buf_size(dst))
  print_num(word_len(ends))
}
"""
BUSY = """
fn busy(ms:usize)->Unit = {
  let from=monotonic_ms()
  let mut n=usize_max()
  while n>0 && monotonic_ms()-from<ms decreases n { n=n-1 }
}
"""
NESTED = unittest.skipUnless(sys.platform == "linux", "a copy has no copies here")


@unittest.skipUnless(sys.platform in ("linux", "darwin"), "needs fork")
class CopyTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def build(self, source, name="copies", flags=(), runtime=ROOT / "bootstrap", compiler_flags=()):
        path = self.root / f"{name}.slop"
        path.write_text(source)
        made = subprocess.run([COMPILER, "--no-verify", "--file", path, *compiler_flags], cwd=ROOT, capture_output=True)
        self.assertEqual(made.returncode, 0, made.stderr.decode())
        tool = self.root / name
        subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-O1", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function",
                        *flags, f"-I{runtime}", "-pthread", "-x", "c", "-", "-lm", "-o", tool],
                       input=made.stdout, check=True)
        return tool

    def run_tool(self, tool, *args, **options):
        options.setdefault("stdin", subprocess.DEVNULL)
        return subprocess.run([tool, *args], capture_output=True, timeout=60, cwd=self.root, **options)

    def outcome(self, source, *args, **options):
        done = self.run_tool(self.build(source), *args, **options)
        self.assertEqual(done.stderr, b"")
        self.assertEqual(done.returncode, 0)
        return done.stdout.decode().split()

    def rejected(self, source, reason):
        path = self.root / "bad.slop"
        path.write_text(source)
        made = subprocess.run([COMPILER, "--no-verify", "--file", path], cwd=ROOT, capture_output=True, text=True)
        self.assertNotEqual(made.returncode, 0)
        self.assertIn(reason, made.stderr)

    def test_private_memory(self):
        """Every copy starts from the caller's state, and none can change it."""
        source = TYPES + """
fn work(self:State,i:usize)->Bytes = {
  let start=buf_size(self.dst)*10+word_len(self.ends)
  word_set(self.memo,0,word_get(self.memo,0)+i)
  map_put(self.names,"copy",i)
  buf_append(self.dst,"junk")
  word_push(self.ends,99)
  if i==2 then "" else join_bytes(number_text(start),join_bytes(":",join_bytes(number_text(word_get(self.memo,0)),";")))
}
fn main()->Unit = {
  let s=State(words(1),word_map(),buffer(),words(0))
  word_set(s.memo,0,100)
  buf_append(s.dst,"<<")
  word_push(s.ends,2)
  print_bytes("once\\n")
  print_num(if run_copies(4,s.dst,s.ends,s,work) then 1 else 0)
  buf_write(s.dst)
  print_bytes("\\n")
  for i in 0..word_len(s.ends) { print_num(word_get(s.ends,i)) }
  print_num(word_get(s.memo,0))
  print_num(map_len(s.names))
}
"""
        self.assertEqual(self.outcome(source), ["once", "1", "<<21:100;21:101;21:103;", "2", "9", "16", "16", "23", "100", "0"])

    def test_counts(self):
        source = """
fn work(n:usize,i:usize)->Bytes = number_text(n+i)
fn main()->Unit = {
  let n=parse_num(arg(0))
  let dst=buffer()
  let ends=words(0)
  print_num(if run_copies(n,dst,ends,0,work) then 1 else 0)
  print_num(buf_size(dst))
  print_num(word_len(ends))
}
"""
        tool = self.build(source)
        for n, want in ((0, "1 0 0"), (1, "1 1 1"), (256, "1 658 256"), (257, "0 0 0"), (2**64 - 1, "0 0 0")):
            done = self.run_tool(tool, str(n))
            self.assertEqual((done.stdout.decode().split(), done.stderr), (want.split(), b""), n)

    def test_large_replies(self):
        """Replies wider than a pipe finish in any order and keep their places."""
        source = """
fn work(size:usize,i:usize)->Bytes = {
  let b=buffer()
  while buf_size(b)<size*(3-i) decreases size*(3-i)-buf_size(b) { buf_push(b,narrow(97+i)) }
  buf_bytes(b)
}
fn main()->Unit = {
  let dst=buffer()
  let ends=words(0)
  let ok=run_copies(3,dst,ends,700001,work)
  let all=buf_bytes(dst)
  print_num(if ok then 1 else 0)
  let mut start=0
  for i in 0..word_len(ends) {
    let part=all[start..word_get(ends,i)]
    print_num(count_byte(part,narrow(97+i)))
    print_num(part.len)
    start=word_get(ends,i)
  }
}
"""
        self.assertEqual(self.outcome(source), ["1", "2100003", "2100003", "1400002", "1400002", "700001", "700001"])

    def test_nothing_leaves_a_copy(self):
        """An outside effect stops the copy before it happens, also behind a stored function."""
        fifo = self.root / "fifo"
        os.mkfifo(fifo)
        (self.root / "plain").write_text("text")
        uses = "use std.process.{capture}\nuse std.fs.{replace_durable}\n"
        for name, body in {
            "nothing": "let n=i",
            "stdout": 'print_bytes("leak")',
            "byte": "write_byte(65)",
            "stderr": 'err_line("leak")',
            "error": 'report_error("leak",3)',
            "stdin": "let s=stdin_chunk(5)",
            "dash": 'let e=read_into(buffer(),"-")',
            "fifo": 'let e=read_into(buffer(),"fifo")',
            "device": 'let e=read_into(buffer(),"/dev/zero")',
            "trap": 'assert(i>9,"leak")',
            "index": 'let text="abc"\n  let x=text[i+5]',
            "write": 'let r=replace_durable("made","x")',
            "child": "",
            "threads": 'let n=sum_chunks("abc",10,1,0,visit)',
        }.items():
            for indirect in (False, True):
                with self.subTest(name, indirect=indirect):
                    if name == "child":
                        body = ('let mut args=Vec[Bytes]()\n  args.push("/bin/sh")\n  args.push("-c")\n'
                                '  args.push("echo leak > made")\n  let r=capture(args,"")')
                    source = uses + """
type Act=static fn(usize)->Unit !{io,fs,alloc,args,clock,state,parallel,env,process}
type Job={go:Act}
fn visit(c:usize,part:Bytes,at:usize)->usize = part.len
fn act(i:usize)->Unit = {
  if i==1 {
  %s
  }
}
fn work(c:usize,i:usize)->Bytes = {
  %s
  "ok"
}
""" % (body, "let job=Job(act)\n  let go=job.go\n  go(i)" if indirect else "act(i)") + CALL
                    done = self.run_tool(self.build(source), input=b"secret", stdin=None)
                    want = [b"1", b"6", b"3"] if name == "nothing" else [b"0"] * 3
                    self.assertEqual((done.returncode, done.stdout.split(), done.stderr), (0, want, b""))
                    self.assertFalse((self.root / "made").exists())

    @NESTED
    def test_copies_of_a_copy(self):
        """A copy is the caller for its own copies, which start from what it has changed."""
        source = """
type State={memo:Words,depth:usize}
fn work(s:State,i:usize)->Bytes = {
  word_set(s.memo,0,word_get(s.memo,0)*10+i+1)
  if s.depth==3 { assert(i<2,"too many") }
  if s.depth>=3 { return number_text(word_get(s.memo,0)) }
  let dst=buffer()
  let ends=words(0)
  let ok=run_copies(if word_get(s.memo,0)==22 then 3 else 2,dst,ends,State(s.memo,s.depth+1),work)
  assert(word_len(ends)==(if ok then 2 else 0),"replies")
  buf_append(dst,if ok then ";" else "failed;")
  buf_bytes(dst)
}
fn main()->Unit = {
  let dst=buffer()
  let s=State(words(1),1)
  print_num(if run_copies(2,dst,words(0),s,work) then 1 else 0)
  buf_write(dst)
  print_bytes("\\n")
  print_num(word_get(s.memo,0))
}
"""
        self.assertEqual(self.outcome(source), ["1", "111112;121122;;211212;failed;;", "0"])

    @NESTED
    def test_nothing_leaves_a_copy_of_a_copy(self):
        """No copy touches a file that the program is writing, however deep it is."""
        source = """use std.fs.{RawSink,create_new,write_chunk,finish_new,cancel_new,replace_durable}
use std.process.{capture}
type State={file:RawSink,depth:usize}
fn visit(c:usize,part:Bytes,at:usize)->usize = part.len
fn act(file:RawSink)->Unit = {
  let which=parse_num(arg(0))
  if which==1 { let r=finish_new(file) }
  if which==2 { let r=cancel_new(file) }
  if which==3 { let r=write_chunk(file,"leak") }
  if which==4 { let r=replace_durable("other","leak") }
  if which==5 { print_line("leak") }
  if which==6 { err_line("leak") }
  if which==7 { let n=sum_chunks("abc",10,1,0,visit) }
  if which==8 {
    let mut args=Vec[Bytes]()
    args.push("/bin/true")
    let r=capture(args,"")
  }
}
fn work(s:State,i:usize)->Bytes = {
  if s.depth==0 {
    if i==1 && arg(2)=="inside" { act(s.file) }
    return "done"
  }
  let ok=run_copies(2,buffer(),words(0),State(s.file,s.depth-1),work)
  if arg(2)=="after" { act(s.file) }
  if ok then "whole" else "failed"
}
fn main()->Unit = match create_new("result") {
  Err(e)=>print_num(e.code),
  Ok(file)=>{
    let first=write_chunk(file,"one ")
    let dst=buffer()
    let ok=run_copies(1,dst,words(0),State(file,parse_num(arg(1))),work)
    print_line(buf_bytes(dst))
    print_line(if read_into(buffer(),"result")==0 || read_into(buffer(),"other")==0 then "leak" else "clean")
    let second=write_chunk(file,"two")
    match finish_new(file) { Ok=>print_line("new"), Err(e)=>print_line("lost") }
  }
}
"""
        # NewFile itself cannot enter the context of a worker anymore.
        # Keep testing the runtime isolation of the underlying sink.
        raw = raw_sink_library(Path(self.enterContext(tempfile.TemporaryDirectory())))
        tool = self.build(source, compiler_flags=("--std-root", raw))
        for which in range(9):
            for depth, where in ((1, "inside"), (2, "inside"), (1, "after")):
                with self.subTest(which=which, depth=depth, where=where):
                    done = self.run_tool(tool, str(which), str(depth), where)
                    # Only the copy around the one that failed learns about it.
                    reply = ["whole"] if depth == 2 or not which else ["failed"] if where == "inside" else []
                    self.assertEqual((done.returncode, done.stdout.decode().split(), done.stderr), (0, [*reply, "clean", "new"], b""))
                    self.assertEqual((self.root / "result").read_text(), "one two")
                    self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["copies", "copies.slop", "result"])
                    (self.root / "result").unlink()

    def test_a_copy_without_copies(self):
        """Where the copies of a copy could outlive it, it can't start any."""
        source = """
fn inner(c:usize,i:usize)->Bytes = "inner"
fn work(c:usize,i:usize)->Bytes = {
  let dst=buffer()
  let ok=run_copies(i,dst,words(0),0,inner)
  join_bytes(if ok then "yes" else "no",buf_bytes(dst))
}
""" + CALL.replace("print_num(buf_size(dst))", 'buf_write(dst)\n  print_bytes("\\n")')
        elsewhere = self.root / "elsewhere"
        shutil.copytree(ROOT / "bootstrap", elsewhere, ignore=lambda at, names: [n for n in names if not n.endswith(".h")])
        path = elsewhere / "copies.h"
        path.write_text(path.read_text().replace("#ifdef __linux__", "#if 0"))
        for linux in (True, False) if sys.platform == "linux" else (False,):
            with self.subTest(linux=linux):
                done = self.run_tool(self.build(source, runtime=ROOT / "bootstrap" if linux else elsewhere))
                want = "yesyesinneryesinnerinner" if linux else "yesnono"
                self.assertEqual((done.stdout.decode().split(), done.stderr), (["1", want, "3"], b""))

    @unittest.skipUnless(sys.platform == "linux" and sys.maxsize >> 32, "a saved state needs 64-bit Linux")
    def test_no_saved_state_in_a_copy(self):
        """A copy would take the place of the state that the whole program saves."""
        source = """
type G={heap:WordHeap,map:WordMap,state:usize}
fn work(g:G,i:usize)->Bytes = if g.state==1 then number_text(state_open(g.heap,g.map)) else "x"
fn main()->Unit = {
  let dst=buffer()
  print_num(if run_copies(2,dst,words(0),G(word_heap(4096),word_map(),parse_num(arg(0))),work) then 1 else 0)
  print_num(buf_size(dst))
}
"""
        tool = self.build(source, flags=("-DSLOP_HEAP_WORDS=4096", "-DSLOP_NUMBERED_KEYS", "-DSLOP_KEY_BASE=((uintptr_t)1<<42)",
                                         '-DSLOP_SAVED_STATE="KEEP"', "-fPIE", "-pie"))
        for state, want in (("0", ["1", "2"]), ("1", ["0", "0"])):
            with self.subTest(state=state):
                done = self.run_tool(tool, state)
                self.assertEqual((done.returncode, done.stdout.decode().split(), done.stderr), (0, want, b""))

    @NESTED
    def test_a_copy_with_copies_can_fail(self):
        """Nothing goes on after a copy that waits for its own copies has failed or was stopped."""
        source = """
fn deeper(depth:usize,i:usize)->Bytes = {
  if depth==0 { busy(20000) } else { let ok=run_copies(2,buffer(),words(0),depth-1,deeper) }
  "late"
}
fn work(depth:usize,i:usize)->Bytes = {
  if i==1 {
    busy(300)
    assert(false,"leak")
  }
  deeper(depth,0)
}
fn main()->Unit = {
  let dst=buffer()
  print_num(if run_copies(3,dst,words(0),parse_num(arg(0)),work) then 1 else 0)
  print_num(buf_size(dst))
}
""" + BUSY
        tool = self.build(source)
        for depth in "012":
            with self.subTest(depth=depth):
                start = time.monotonic()
                # The pipes only end when no process is left that has them.
                done = self.run_tool(tool, depth)
                self.assertEqual((done.returncode, done.stdout.decode().split(), done.stderr), (0, ["0", "0"], b""))
                self.assertLess(time.monotonic() - start, 15)

    def test_ordinary_files(self):
        """A copy can read files by name, look at them and see clocks and the environment."""
        (self.root / "plain").write_text("text")
        source = """
fn work(c:usize,i:usize)->Bytes = {
  let b=buffer()
  let e=read_into(b,if i==0 then "plain" else "missing")
  let info=words(3)
  let gone=stat_path("missing",info)!=0
  join_bytes(buf_bytes(b),join_bytes(if e==0 then "+" else "-",join_bytes(if gone then "gone" else "",env_value("COPIES"))))
}
""" + CALL.replace("print_num(buf_size(dst))", 'buf_write(dst)\n  print_bytes("\\n")')
        done = self.run_tool(self.build(source), env={"COPIES": "!"})
        self.assertEqual((done.stdout.decode().split(), done.stderr), (["1", "text+gone!-gone!-gone!", "3"], b""))

    def test_failure_is_quick_and_complete(self):
        """One failed copy stops the others, leaves no child and allows another call."""
        source = """

fn slow(c:usize,i:usize)->Bytes = {
  busy(if i==1 then 300 else 20000)
  if i==1 { assert(false,"leak") }
  "late"
}
fn good(c:usize,i:usize)->Bytes = "good"
fn main()->Unit = {
  let dst=buffer()
  let ends=words(0)
  print_num(if run_copies(3,dst,ends,0,slow) then 1 else 0)
  print_num(buf_size(dst)+word_len(ends))
  print_num(if run_copies(2,dst,ends,0,good) then 1 else 0)
  buf_write(dst)
}
""" + BUSY
        tool = self.build(source)
        start = time.monotonic()
        done = self.run_tool(tool)
        self.assertEqual((done.returncode, done.stdout.decode().split(), done.stderr), (0, ["0", "0", "1", "goodgood"], b""))
        self.assertLess(time.monotonic() - start, 15)

    def test_a_caller_that_ignores_children(self):
        """With SIGCHLD ignored, the system would drop the results of the copies."""
        source = "fn work(n i:usize)->Bytes = number_text(n+i)\n"+CALL
        ignore = lambda: signal.signal(signal.SIGCHLD, signal.SIG_IGN)
        self.assertEqual(self.outcome(source, preexec_fn=ignore), ["1", "3", "3"])

    def test_types(self):
        for work, reason in (("fn work(c:usize,i:usize)->usize = i", "expected visitor(T,usize)->Bytes"),
                             ("fn work(c:usize)->Bytes = \"\"", "expected visitor(T,usize)->Bytes"),
                             ("fn work(c:Bytes,i:usize)->Bytes = c", "type mismatch")):
            self.rejected(work + CALL, reason)
        work = 'fn work(c:usize,i:usize)->Bytes = ""\n'
        self.rejected(work + CALL.replace("ends,7,work", "ends,7"), "run_copies expects five arguments")
        self.rejected(work + CALL.replace("main()->Unit", "main()->Unit !{io,alloc,state}"), "missing effect")
        self.rejected("fn run_copies()->usize = 1\nfn main()->Unit = ()", "run_copies is a built-in parallel operation")

    def test_unsupported_builds(self):
        """Proofs and browsers have no model for a second copy of the program."""
        path = self.root / "copies.slop"
        path.write_text('fn work(c:usize,i:usize)->Bytes = ""' + CALL)
        for flags, reason in ((("check", "--no-z3"), "run_copies has no proof rule yet"),
                              (("wasm", "--no-verify", "-o", self.root / "copies.wasm"), "unavailable on wasm32-wasi")):
            made = subprocess.run([ROOT / "slop", *flags, path], cwd=ROOT, capture_output=True, text=True)
            self.assertNotEqual(made.returncode, 0)
            self.assertIn(reason, made.stdout + made.stderr)

    def test_memory_checks(self):
        """The runtime has no leak or bad access on success and on failure."""
        source = """
fn work(c:usize,i:usize)->Bytes = { assert(i!=c,"stop")
 number_text(i) }
fn main()->Unit = {
  for c in 1..6 {
    let dst=buffer()
    let ends=words(0)
    print_num(if run_copies(4,dst,ends,c,work) then buf_size(dst) else 99)
  }
}
"""
        tool = self.build(source, flags=("-fsanitize=address,undefined", "-g"))
        done = self.run_tool(tool)
        self.assertEqual((done.stdout.split(), done.stderr), ([b"99", b"99", b"99", b"4", b"4"], b""))


if __name__ == "__main__":
    unittest.main()
