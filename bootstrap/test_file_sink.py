"""Staged output, scratch lifetimes, no-replace races and binary copies."""

from concurrent.futures import ThreadPoolExecutor
import errno
from itertools import combinations
import json
import os
from pathlib import Path
import resource
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

from bootstrap.program_test import ROOT
from bootstrap.sources import compiler_path
from bootstrap.test_stream import build_strict


ENTRY = ROOT / "examples/copy_file.slop"
CLI = ENTRY.read_text()
PROGRAM = r'''use std.fs.{copy_new,CopyError,CreateError}
fn report(src dst:Bytes)->Unit = match copy_new(src,dst) {
 Ok=>print_line("ok"),
 Err(e)=>match e {
   SourceError(cause)=>{ write_byte(73)
     print_num(cause.code) },
   DestinationError(reason)=>match reason {
     NotCreated(cause)=>{ write_byte(79)
       print_num(cause.code) },
     CreationUnknown(cause)=>{ write_byte(63)
       print_num(cause.code) }
   },
   CopyLimit=>print_line("limit")
 }
}
fn main()->Unit = {
 if argc()==0 {
   report("src","dst")
   return ()
 }
 for i in 0..parse_num(arg(0)) { report("src","dst") }
}
'''
SESSION = r'''use std.fs.{RawSink,CreateError,create_new,write_chunk,finish_new,cancel_new}

fn print_status(file:RawSink)->Unit = match finish_new(file) {
  Ok=>print_line("new"),
  Err(problem)=>match problem {
    NotCreated(e)=>print_num(e.code),
    CreationUnknown(e)=>print_line("unknown")
  }
}
fn write(file:RawSink,chunk:Bytes)->Unit = match write_chunk(file,chunk) {
  Ok=>print_line("wrote"), Err(e)=>print_num(e.code)
}
fn cancel(file:RawSink)->Unit = match cancel_new(file) {
  Ok=>print_line("cancel"), Err(e)=>print_num(e.code)
}
fn main()->Unit = {
  for i in 0..argc() {
    scratch {
      match create_new("result") {
        Err(e)=>print_num(e.code),
        Ok(file)=>{
          let alias=file
          write(file,"hello")
          write(alias,"")
          write(file,"world")
          if arg(i)=="cancel" {
            cancel(file)
            cancel(alias)
            print_status(file)
            write(file,"late")
          }
          if arg(i)=="finish" {
            print_status(alias)
            print_status(file)
            cancel(alias)
            write(alias,"late")
          }
        }
      }
    }
  }
}
'''
# Prints to the chosen stream after each chunk. The exit status is the first error.
PROGRESS = r'''use std.fs.{create_new,write_chunk,finish_new,cancel_new}
fn main()->usize = match create_new("dst") {
  Err(e)=>e.code,
  Ok(file)=>{
    for i in 0..2 {
      match write_chunk(file,"data\n") { Err(e)=>{ let cancelled=cancel_new(file)
        return e.code }, Ok=>() }
      if arg(0)=="out" then {
        print_line("progress")
        flush_stdout()
      } else err_line("progress")
    }
    match finish_new(file) { Err(e)=>1, Ok=>0 }
  }
}
'''
FAULTS = rb'''// Instrument the actual input and output helpers in an ordinary translation.
#define SLOP_STREAM_H
#define SLOP_FILE_SINK_H
#include "system.h"
#include <sys/syscall.h>
#undef SLOP_STREAM_H
#undef SLOP_FILE_SINK_H

static int fault(const char *stage) { return !strcmp(getenv("INJECT"),stage); }
static ssize_t observed_read(int fd, void *data, size_t size) {
    static unsigned calls;
    ++calls;
    if (size > 65536) abort();
    if (fault("read") && calls>1) { errno=EIO; return -1; }
    if (fault("short-read") && calls==1) { errno=EINTR; return -1; }
    return read(fd,data,(fault("short-read") || fault("read")) && size>3 ? 3 : size);
}
static int input_end(int fd) {
    fputc('I',stderr);
    int rc=close(fd);
    if (fault("input-close")) { errno=EIO; return -1; }
    return rc;
}
#define read observed_read
#define close input_end
#include "stream.h"
#undef read
#undef close

static ssize_t observed_write(int fd, const void *data, size_t size) {
    static unsigned calls;
    if (size>65536 || !size) abort();
    ++calls;
    fputc('W',stderr);
    if (fault("short-write") && calls==1) { errno=EINTR; return -1; }
    if (fault("space") && calls>1) { errno=ENOSPC; return -1; }
    if (fault("zero")) return 0;
    return write(fd,data,(fault("short-write") || fault("space")) && size>3 ? 3 : size);
}
static int output_end(int fd) {
    struct stat st;
    if (fstat(fd,&st)) abort();
    int dir=S_ISDIR(st.st_mode);
    fputc(dir?'D':'F',stderr);
    int rc=close(fd);
    if (fault(dir?"dir-close":"output-close") || fault("space")) { errno=EIO; return -1; }
    return rc;
}
static long publish(long op, int dir, const char *tmp, int dest, const char *leaf, unsigned flags) {
    if (op!=SYS_renameat2 || dir!=dest || flags!=1) abort();
    fputc('P',stderr);
    if (fault("denied")) { errno=EACCES; return -1; }
    if (fault("unknown")) { errno=EIO; return -1; }
    if (fault("race")) {
        int fd=openat(dir,leaf,O_WRONLY|O_CREAT|O_EXCL,0600);
        if (fd<0 || write(fd,"winner",6)!=6 || close(fd)) abort();
    }
    if (fault("before")) _exit(81);
    long rc=syscall(op,dir,tmp,dest,leaf,flags);
    if (fault("after")) _exit(82);
    if (fault("lost")) { errno=EIO; return -1; }
    return rc;
}
#define write observed_write
#define close output_end
#define syscall publish
#include "file_sink.h"
#undef write
#undef close
#undef syscall
'''


def raw_sink_library(root):
    """Expose the raw runtime ABI in a private test library to exercise its
    defensive handling of operations now rejected on std.fs.NewFile.
    The native operations remain private to the standard library.
    """
    std = root / "std"
    std.mkdir()
    for name in ("io", "process", "option"):
        shutil.copy(ROOT / f"std/{name}.slop", std)
    api = (ROOT / "std/fs.slop").read_text()
    (std / "fs.slop").write_text(api.replace("NewFile", "RawSink").replace("in file:RawSink", "file:RawSink"))
    return std


def translate(source, *flags):
    return subprocess.run([compiler_path(), "--json", "--file", ENTRY, "--overlay-stdin", *flags],
                          input=source.encode(), capture_output=True, timeout=15)


def generate(source, *flags):
    result = translate(source, *flags)
    if result.returncode:
        raise ValueError(result.stderr)
    return result.stdout


class SinkTypes(unittest.TestCase):
    API = """use std.fs.{NewFile,create_new,finish_new,cancel_new,write_chunk}
use std.io.{FileError}
"""
    MAIN = "\nfn main()->Unit = ()\n"

    def file_check(self, text, code=None):
        result = translate(self.API + text + self.MAIN)
        self.assertEqual(result.returncode, int(code is not None), (text, result.stderr))
        if code is not None:
            self.assertFalse(result.stdout)
            detail = json.loads(result.stderr)
            self.assertEqual(detail["code"], code, (text, detail))
            self.assertIn("file", detail["message"], detail)
        else:
            self.assertTrue(result.stdout)

    def test_each_continuation_owns_exactly_one_file(self):
        header = "fn use_it(file:NewFile,flag:Bool)->Unit = {\n"
        cancel = "let c=cancel_new(file)"
        finish = "let f=finish_new(file)"
        write = 'let w=write_chunk(file,"data")'
        for body in (cancel, finish, write+"\n"+finish, finish+"\nfor i in 0..2 { break }",
                     "if flag { "+cancel+" } else { "+finish+" }",
                     "if flag { "+cancel+"\nreturn () }\n"+finish,
                     "for i in 0..4 { "+write+" }\n"+cancel,
                     "for i in 0..4 { if flag { "+cancel+"\nreturn () } }\n"+finish,
                     "let other=file\nlet c=cancel_new(other)"):
            with self.subTest(body=body):
                self.file_check(header + body + "\n}")
        for body, code in [
                ("()", "unclosed_file"), (write, "unclosed_file"),
                ("if flag { "+cancel+" }", "unclosed_file"),
                ("if flag { return () }\n"+finish, "unclosed_file"),
                (finish+"\n"+write, "closed_file"), (finish+"\n"+cancel, "closed_file"),
                ("let other=file\n"+write+"\nlet c=cancel_new(other)", "closed_file"),
                ("for i in 0..4 { "+cancel+" }", "closed_file"),
                ("for i in 0..4 { "+cancel+"\nbreak }\n"+finish, "closed_file"),
                ("if flag { "+cancel+" } else { "+finish+" }\n"+write, "closed_file")]:
            with self.subTest(body=body):
                self.file_check(header + body + "\n}", code)

    def test_success_and_error_paths_including_early_exits(self):
        start = 'fn save()->Result[Unit,FileError] = {\n let file=create_new("out")?\n'
        self.file_check('fn save()->Unit = { let opened=create_new("out") }', "unclosed_file")
        self.file_check(start + 'write_chunk(file,"x")\n}', "unclosed_file")
        self.file_check(start + 'write_chunk(file,"x")?\n cancel_new(file)\n}', "unclosed_file")
        self.file_check(start + """match write_chunk(file,"x") {
 Ok=>(), Err(e)=>{ let c=cancel_new(file)
 return Err(e) }
}
cancel_new(file)
}""")
        self.file_check("""fn save()->Unit = {
 let opened=create_new("out")
 match opened { Err(e)=>(), Ok(file)=>{ let c=cancel_new(file) } }
}""")
        self.file_check("""fn save()->Unit = {
 match create_new("out") { Err(e)=>(), Ok(file)=>() }
}""", "unclosed_file")
        self.file_check("""fn f()->Unit = {
 for i in 0..2 {
  match create_new("out") { Err(e)=>(), Ok(file)=>{ continue } }
 }
}""", "unclosed_file")

    def test_helpers_borrow_or_consume_and_cannot_alias(self):
        helpers = """fn put(in file:NewFile)->Unit = { let w=write_chunk(file,"x") }
fn close(file:NewFile)->Unit = { let c=cancel_new(file) }
"""
        self.file_check(helpers+"fn test(file:NewFile)->Unit = { put(file)\n put(file)\n close(file) }")
        self.file_check(helpers+"fn test(file:NewFile)->Unit = { close(file)\n put(file) }", "closed_file")
        self.file_check(helpers+"fn test(in file:NewFile)->Unit = close(file)", "borrowed_file")
        self.file_check(helpers+"fn bad(in file:NewFile)->NewFile = file", "borrowed_file")
        self.file_check("""fn pair(in first:NewFile,last:NewFile)->Unit = { let c=cancel_new(last) }
fn bad(file:NewFile)->Unit = pair(file,file)
""", "borrowed_file")
        self.file_check("""fn take(first:NewFile,last:NewFile)->Unit = {
 let a=cancel_new(first)
 let b=cancel_new(last)
}
fn bad(file:NewFile)->Unit = take(file,file)
""", "closed_file")
        for declaration in ("type Box={file:NewFile}", "type U=Some(NewFile)",
                            "type F=fn(NewFile)->Unit !{}", "fn f()->Vec[NewFile]=Vec[NewFile]()",
                            "type Pair={x:Result[NewFile,FileError]}",
                            "fn bad(in file:NewFile)->Unit = { let mut copy=file }"):
            with self.subTest(declaration=declaration):
                self.assertEqual(translate(self.API + declaration + self.MAIN).returncode, 1)

    def test_user_defined_file_names_keep_their_ordinary_meaning(self):
        self.assertEqual(translate("""type NewFile = {n:usize}
fn finish_new(file:NewFile)->usize = file.n
fn main()->Unit = {
 let file=NewFile(8)
 print_num(finish_new(file)+finish_new(file))
}
""").returncode, 0)

    def test_protected_state_effects_and_native_target(self):
        for effect in ("io", "fs", "alloc", "state"):
            others = ",".join(e for e in ("io", "fs", "alloc", "state") if e != effect)
            code = """use std.fs.{copy_new,CopyError}
fn run()->Result[Unit,CopyError] !{EFFECTS} = copy_new("src","dst")
fn main()->Unit = ()
""".replace("EFFECTS", others)
            with self.subTest(effect=effect):
                error = translate(code)
                self.assertEqual(error.returncode, 1)
                detail = json.loads(error.stderr)
                self.assertEqual((detail["code"], detail["expected"], detail["callee"]),
                                 ("missing_effect", effect, "std/fs.slop.copy_new"))
        rejected = translate(CLI, "--target", "wasm32-wasi")
        self.assertEqual(rejected.returncode, 1)
        self.assertIn(b"wasm32-wasi", rejected.stderr)
        for body in ("file.sink", "file.path", "NewFile(path,file.sink)", "file==file", "duplicate(file)"):
            with self.subTest(body=body):
                source = """use std.fs.{NewFile}
fn duplicate[T:Copy](x:T)->T = x
fn test(file:NewFile,path:Bytes)->Unit = { let x=""" + body + " }\nfn main()->Unit = ()\n"
                self.assertEqual(translate(source).returncode, 1)
        code = """use std.fs.{NewFile}
fn test(file:NewFile)->NewFile = {
 scratch { return file }
 file
}
fn main()->Unit = ()
"""
        self.assertIn(b"scratch value cannot escape", translate(code).stderr)

    def test_file_sink_does_not_expose_raw_native_operations(self):
        for name, args in [("file_stage", '"foo"'), ("file_stage_error", "x"),
                           ("file_stage_write", 'x,"abc"'), ("file_stage_finish", "x,true")]:
            result = translate(f"fn bad(x:FileSink)->Unit = {{ let y={name}({args}) }}\nfn main()->Unit=()")
            self.assertEqual(result.returncode, 1)
            self.assertEqual(json.loads(result.stderr)["code"], "private_native")


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux no-replace publication")
class FileSinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.cli, cls.session, cls.inject = folder / "copy", folder / "session", folder / "faults"
        cls.trace, cls.repeat, cls.progress = folder / "scratch", folder / "repeat", folder / "progress"
        build_strict(cls.cli, generate(CLI))
        cls.raw = raw_sink_library(folder)
        build_strict(cls.session, generate(SESSION, "--std-root", cls.raw))
        generated = generate(PROGRAM)
        build_strict(cls.repeat, generated)
        build_strict(cls.progress, generate(PROGRESS))
        build_strict(cls.inject, generated.replace(b'#include "system.h"', FAULTS))
        build_strict(cls.trace, b"#define SLOP_SCRATCH_TRACE\n" + generated)

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="Slop sink "))).resolve()
        self.src = self.work / "src"
        self.dst = self.work / "dst"

    def run_in(self, *args, data=b"", fault="", status=0):
        result = subprocess.run(args, cwd=self.work, input=data, env=dict(os.environ, INJECT=fault),
                                capture_output=True, timeout=20)
        self.assertEqual(result.returncode, status, (args, result.stdout[:180], result.stderr[:180]))
        return result

    def clean(self):
        self.assertEqual(list(self.work.rglob(".slop-out-*")), [])

    def test_text_for_a_closed_stream_never_reaches_the_new_file(self):
        def start(stream, closed, files=None):
            def prepare():
                for fd in closed:
                    os.close(fd)
                if files:
                    resource.setrlimit(resource.RLIMIT_NOFILE, (files, files))
            return subprocess.run([self.progress, stream], cwd=self.work, stdin=subprocess.DEVNULL,
                                  capture_output=True, timeout=20, preexec_fn=prepare)

        for closed in (fds for n in range(4) for fds in combinations(range(3), n)):
            for number, stream in ((1, "out"), (2, "err")):
                with self.subTest(closed=closed, stream=stream):
                    self.dst.unlink(missing_ok=True)
                    p = start(stream, closed)
                    if number in closed:
                        said = b"" if 2 in closed else b"Slop runtime error: output error\n"
                        self.assertEqual((p.returncode, p.stdout, p.stderr), (2, b"", said))
                        self.assertFalse(self.dst.exists())
                    else:
                        text = b"progress\n"*2
                        self.assertEqual((p.returncode, p.stdout, p.stderr),
                                         (0, *((text, b"") if stream == "out" else (b"", text))))
                        self.assertEqual(self.dst.read_bytes(), b"data\n"*2)
                    self.clean()
        # The directory and the file take 0 and 1. With a limit of 3, the file can't move.
        self.dst.unlink(missing_ok=True)
        for limit, code in ((3, errno.EINVAL), (4, 0)):
            with self.subTest(limit=limit):
                self.assertEqual(start("err", (0, 1), limit).returncode, code)
                self.assertEqual(self.dst.exists(), not code)
                self.clean()

    def test_binary_sizes_stdin_and_empty_input(self):
        target = self.work / "with spaces"
        target.mkdir()
        for size in (0, 1, 1024, 65535, 65536, 65537, 3*65536+37):
            data = (bytes(range(256)) * (size//256+1))[:size]
            self.src.write_bytes(data)
            for name in ("src", "-"):
                dst = target / f"{name}-{size}"
                p = self.run_in(self.cli, name, dst, data=data if name == "-" else b"unused")
                self.assertEqual((p.stdout, p.stderr), (b"", b""))
                self.assertTrue(dst.read_bytes() == data)
                self.assertEqual(stat.S_IMODE(dst.stat().st_mode) & 0o177, 0)
                self.clean()
        self.assertIn(b"usage:", self.run_in(self.cli, status=2).stderr)

    def test_existing_files_links_directories_and_invalid_paths(self):
        self.src.write_bytes(b"keep")
        self.dst.write_bytes(b"other")
        os.link(self.src, self.work / "same")
        (self.work / "link").symlink_to(self.dst)
        (self.work / "dangling").symlink_to("absent")
        (self.work / "dir").mkdir()
        os.mkfifo(self.work / "pipe")
        for name in ("src", "same", "dst", "link", "dangling", "dir", "pipe", "dir/", "", ".", "..", "no/child"):
            with self.subTest(name=name):
                self.assertTrue(self.run_in(self.cli, "src", name, status=1).stderr.startswith(b"create "))
                self.assertEqual(self.src.read_bytes(), b"keep")
                self.assertEqual(self.dst.read_bytes(), b"other")
                self.assertTrue((self.work / "link").is_symlink())
                self.assertTrue((self.work / "dangling").is_symlink())
                self.assertFalse((self.work / "absent").exists())
                self.clean()
        for name in ("absent", "dir"):
            self.assertTrue(self.run_in(self.cli, name, "out", status=1).stderr.startswith(b"read "))
            self.assertFalse((self.work / "out").exists())
        self.clean()

    def test_scratch_releases_each_block_and_unfinished_output(self):
        self.src.write_bytes(b"a"*(2*65536+1))
        p = self.run_in(self.trace)
        self.assertEqual(p.stdout, b"ok\n")
        self.assertEqual(p.stderr, b"scratch enter\n" + b"scratch enter\nscratch leave\n"*4 + b"scratch leave\n")
        p = self.run_in(self.session, "drop")
        self.assertEqual(p.stdout, b"wrote\n"*3)
        self.assertFalse((self.work / "result").exists())
        self.clean()

    def test_aliases_share_one_terminal_state(self):
        p = self.run_in(self.session, "cancel", "finish")
        expect = ["wrote"]*3 + ["cancel", "cancel", str(errno.ECANCELED), str(errno.EBADF)]
        expect += ["wrote"]*3 + ["new", "new", str(errno.EALREADY), str(errno.EBADF)]
        self.assertEqual(p.stdout.decode().splitlines(), expect)
        self.assertEqual((self.work / "result").read_bytes(), b"helloworld")
        self.clean()

    def test_large_and_empty_writes_and_first_error_across_aliases(self):
        program = SESSION.split("fn main()")[0] + """
fn main(in data:[u8])->Unit = match create_new("result") {
 Err(e)=>print_num(e.code),
 Ok(file)=>{
  let alias=file
  write(file,data)
  write(alias,"")
  print_status(alias)
  print_status(file)
 }
}
"""
        exe = self.work / "chunks"
        build_strict(exe, generate(program, "--std-root", self.raw).replace(b'#include "system.h"', FAULTS))
        data = b"x"*131072 + b"\0"
        failed = self.run_in(exe, data=data, fault="space")
        self.assertEqual((failed.stdout, failed.stderr), (f"{errno.ENOSPC}\n".encode()*4, b"WWFD"))
        self.assertFalse((self.work / "result").exists())
        self.clean()
        good = self.run_in(exe, data=data)
        self.assertEqual((good.stdout, good.stderr), (b"wrote\nwrote\nnew\nnew\n", b"WWWFPD"))
        self.assertTrue((self.work / "result").read_bytes() == data)
        self.clean()

    def test_paths_with_nul_cannot_select_a_different_file(self):
        self.src.write_bytes(b"hello")
        exe = self.work / "names"
        source = PROGRAM.split("fn main()")[0] + """
fn main(in data:[u8])->Unit = {
 report("src",data)
 report(data,"out")
}
"""
        build_strict(exe, generate(source))
        for prefix in (b"src", b"dst"):
            p = self.run_in(exe, data=prefix+b"\0suffix")
            self.assertEqual(p.stdout, f"O{errno.EINVAL}\nI{errno.EINVAL}\n".encode())
            self.assertEqual(self.src.read_bytes(), b"hello")
            self.assertFalse(self.dst.exists() or (self.work / "out").exists())
            self.clean()

    def test_errors_and_partial_writes_keep_the_first_failure(self):
        data = b"0123456789"
        self.src.write_bytes(data)
        for fault, trace, response, expected in [
                ("short-read", "WWWWIFPD", "ok", data),
                ("short-write", "WWWWWIFPD", "ok", data),
                ("zero", "WIFD", f"O{errno.EIO}", None),
                ("space", "WWIFD", f"O{errno.ENOSPC}", None),
                ("read", "WIFD", f"I{errno.EIO}", None),
                ("input-close", "WIFD", f"I{errno.EIO}", None),
                ("output-close", "WIFD", f"O{errno.EIO}", None),
                ("race", "WIFPD", f"O{errno.EEXIST}", b"winner"),
                ("denied", "WIFPD", f"O{errno.EACCES}", None),
                ("unknown", "WIFPD", f"?{errno.EIO}", None),
                ("lost", "WIFPD", f"?{errno.EIO}", data),
                ("dir-close", "WIFPD", f"?{errno.EIO}", data)]:
            with self.subTest(fault=fault):
                self.dst.unlink(missing_ok=True)
                p = self.run_in(self.inject, fault=fault)
                self.assertEqual(p.stderr.decode(), trace)
                self.assertEqual(p.stdout.decode(), response+"\n")
                self.assertEqual(self.dst.read_bytes() if self.dst.exists() else None, expected)
                self.clean()

    def test_interruption_on_both_sides_of_publication(self):
        self.src.write_bytes(b"all the bytes")
        self.run_in(self.inject, fault="before", status=81)
        self.assertFalse(self.dst.exists())
        stage, = self.work.glob(".slop-out-*")
        self.assertEqual(stage.read_bytes(), self.src.read_bytes())
        stage.unlink()
        self.run_in(self.inject, fault="after", status=82)
        self.assertEqual(self.dst.read_bytes(), self.src.read_bytes())
        self.clean()

    def test_competing_writers_never_replace_the_winner(self):
        entries = [self.work / f"input-{i}" for i in range(8)]
        for i, path in enumerate(entries):
            path.write_bytes(bytes([i])*200003)

        def run(path):
            p = subprocess.run([self.cli, path, self.dst], capture_output=True, cwd=self.work, timeout=15)
            self.assertIn(p.returncode, (0, 1))
            if p.returncode == 1:
                self.assertTrue(p.stderr.startswith(b"create "))
            return p.returncode

        with ThreadPoolExecutor(max_workers=8) as pool:
            statuses = list(pool.map(run, entries))
        self.assertEqual(statuses.count(0), 1)
        self.assertTrue(self.dst.read_bytes() == entries[statuses.index(0)].read_bytes())
        self.clean()

    def test_repeated_failed_opens_and_read_errors(self):
        self.src.write_bytes(b"keep")
        self.dst.write_bytes(b"keep")
        self.assertEqual(self.run_in(self.repeat, "1024").stdout, f"O{errno.EEXIST}\n".encode()*1024)
        self.dst.unlink()
        self.src.unlink()
        self.src.mkdir()
        self.assertEqual(self.run_in(self.repeat, "1024").stdout, f"I{errno.EISDIR}\n".encode()*1024)
        self.assertFalse(self.dst.exists())
        self.clean()

    def test_read_budget_never_publishes_a_truncated_file(self):
        std = self.work / "std"
        std.mkdir()
        shutil.copy(ROOT / "std/io.slop", std)
        fs = (ROOT / "std/fs.slop").read_text()
        self.assertEqual(fs.count("0..usize_max()"), 1)
        (std / "fs.slop").write_text(fs.replace("0..usize_max()", "0..2"))
        exe = self.work / "short"
        build_strict(exe, generate(PROGRAM, "--std-root", std))
        self.src.write_bytes(b"x"*131072)
        self.assertEqual(self.run_in(exe).stdout, b"limit\n")
        self.assertFalse(self.dst.exists())
        self.clean()


if __name__ == "__main__":
    unittest.main()
