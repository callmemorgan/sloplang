"""No-follow regular inputs, raw link targets and pin lifetimes on Linux."""

import errno
import json
import os
from pathlib import Path
import resource
import socket
import subprocess
import sys
import tempfile
import unittest

from bootstrap.program_test import ROOT
from bootstrap.sources import compiler_path
from bootstrap.test_stream import build_strict


ENTRY = ROOT / "examples/inspect_file.slop"
CLI = ENTRY.read_bytes()
PROBE = b"""use std.inspect.{InspectError,open_regular,read_link}
use std.io.{FileError}
fn emit(prefix:Bytes,error:FileError,path:Bytes)->Unit = {
 if error.path!=path { print_line("wrong path") }
 print_bytes(prefix)
 print_num(error.code)
}
fn bad(e:InspectError,path:Bytes)->Unit = match e {
 MissingPath(f)=>emit("M",f,path),
 WrongKind(f)=>emit("W",f,path),
 InspectFailed(f)=>emit("E",f,path)
}
fn inspect(path:Bytes)->Unit = {
 match open_regular(path) {
  Ok(input)=>{
    let alias=input
    let first=input_chunk(input,1)
    let rest=input_chunk(alias,65536)
    input_close(input)
    print_bytes(first)
    print_bytes(rest)
    print_num(input_error(alias))
  },
  Err(e)=>bad(e,path)
 }
 match read_link(path) {
  Ok(target)=>print_bytes(target),
  Err(e)=>bad(e,path)
 }
}
fn main(in path:[u8])->Unit = inspect(path)
"""

# Replace a name only after openat has pinned it. Fail on a second
# lookup of the caller's final name. Verify that no data FD is acquired
# for links or other special files.
HOOKS = rb"""
#define SLOP_INSPECT_H
#include "system.h"
#undef SLOP_INSPECT_H
static int mode(const char *name) { return !strcmp(getenv("MODE"),name); }
static int pin_at(int dir, const char *name, int flags) {
    if (!(flags&O_NOFOLLOW) || !(flags&O_CLOEXEC) || !(flags&O_PATH)) abort();
    static int calls;
    if (mode("interrupt") && !calls++) { errno=EINTR; return -1; }
    int fd = openat(dir,name,flags);
    if (fd < 0) return fd;
    if (mode("swap") && !strcmp(name,"entry") && rename("new","entry")) abort();
    if (mode("parent") && !strcmp(name,"root")) {
        if (rename("root","old") || symlink("other","root")) abort();
    }
    return fd;
}
static int acquire(const char *name, int flags) {
    if (strncmp(name,"/proc/self/fd/",14) || !(flags&O_CLOEXEC) || mode("special")) abort();
    static int calls;
    if (mode("interrupt") && !calls++) { errno=EINTR; return -1; }
    if (mode("no-proc")) { errno=ENOENT; return -1; }
    if (mode("different")) return open("new",flags);
    return open(name,flags);
}
static ssize_t read_target(int fd, const char *name, char *buffer, size_t cap) {
    static int calls;
    if (*name) abort();
    if (mode("interrupt") && !calls++) { errno=EINTR; return -1; }
    if (mode("link-failure")) { errno=EIO; return -1; }
    ssize_t n=readlinkat(fd,name,buffer,cap);
    if (mode("grow") && !calls++ && rename("new","entry")) abort();
    return n;
}
static int release(int fd) {
    if (close(fd)) abort();
    if (mode("close") || mode("parent-close")) { errno=EIO; return -1; }
    return 0;
}
#define openat pin_at
#define open acquire
#define readlinkat read_target
#define close release
#include "inspect.h"
#undef openat
#undef open
#undef readlinkat
#undef close
"""


def compile_program(code, *args, error=False):
    result = subprocess.run([compiler_path(), "--json", "--file", ENTRY, "--overlay-stdin", *args],
                            input=code, capture_output=True, timeout=20)
    if result.returncode != int(error):
        raise AssertionError((result.returncode, result.stderr[:400], code[:300]))
    return json.loads(result.stderr) if error else result.stdout


class InspectTypes(unittest.TestCase):
    @unittest.skipUnless(sys.platform.startswith("linux") or sys.platform == "darwin", "pinned regular files")
    def test_read_regular_pins_every_component(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        demo = root / "demo"
        build_strict(demo, compile_program(CLI))
        (root / "dir").mkdir()
        (root / "dir/file").write_bytes(b"pinned\0bytes")
        (root / "dir/link").symlink_to("file")
        (root / "alias").symlink_to("dir")
        os.mkfifo(root / "dir/pipe")
        self.assertEqual(subprocess.check_output([demo, "file", root / "dir/file"], timeout=10), b"pinned\0bytes")
        for path in ("dir/link", "alias/file", "dir/pipe", "dir"):
            with self.subTest(path=path):
                run = subprocess.run([demo, "file", root / path], capture_output=True, timeout=10)
                self.assertEqual((run.returncode, run.stdout), (1, b""))
                self.assertTrue(run.stderr.startswith(b"wrong kind "), run.stderr)

    @unittest.skipUnless(sys.platform.startswith("linux") or sys.platform == "darwin", "pinned links")
    def test_read_link_pins_each_component(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        demo = root / "demo"
        build_strict(demo, compile_program(CLI))
        (root / "dir").mkdir()
        (root / "alias").symlink_to("dir")
        link = root / "dir/link"
        for size in (255, 256, 257, 512):
            target = b"a" * size
            os.symlink(target, link)
            self.assertEqual(subprocess.check_output([demo, "link", link], timeout=10), target)
            link.unlink()
        link.symlink_to("missing")
        result = subprocess.run([demo, "link", root / "alias/link"], capture_output=True, timeout=10)
        self.assertEqual((result.returncode, result.stdout), (1, b""))
        self.assertTrue(result.stderr.startswith(b"wrong kind "), result.stderr)

    def test_effects_target_and_cursor_lifetime(self):
        for function, kind in (("open_regular", "Input"), ("read_link", "Bytes")):
            src = ("use std.inspect.{InspectError," + function + "}\n"
                   "fn run(path:Bytes)->Result[" + kind + ",InspectError] !{EFFECTS} = " + function + "(path)\n"
                   "fn main()->Unit = ()\n")
            effects = ["io", "fs", "state", "alloc"]
            for omit in effects:
                other = ",".join(e for e in effects if e != omit)
                detail = compile_program(src.replace("EFFECTS", other).encode(), error=True)
                self.assertEqual((detail["code"], detail["expected"]), ("missing_effect", omit))
            full = src.replace("EFFECTS", ",".join(effects)).encode()
            compile_program(full)
            detail = compile_program(full, "--target", "wasm32-wasi", error=True)
            self.assertEqual(detail["code"], "unsupported_target")
            escape = src.split("!{")[0] + "= {\n scratch { return " + function + "(path) }\n" + function + '(path)\n}\nfn main()->Unit = ()'
            self.assertIn("scratch value cannot escape", compile_program(escape.encode(), error=True)["message"])


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux pinned input and links")
class InspectFiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = Path(cls.enterClassContext(tempfile.TemporaryDirectory())).resolve()
        cls.demo, cls.probe, cls.hooks = (cls.folder / n for n in ("demo", "probe", "hooks"))
        cli = compile_program(CLI)
        build_strict(cls.demo, cli)
        build_strict(cls.probe, compile_program(PROBE))
        build_strict(cls.hooks, cli.replace(b'#include "system.h"', HOOKS))

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="Slop inspect "))).resolve()
        self.entry = self.work / "entry"
        self.new = self.work / "new"

    def invoke(self, *args, data=b"", mode="", status=0, exe=None):
        command = [exe or (self.hooks if mode else self.demo), *args]
        result = subprocess.run(command, input=data, capture_output=True, cwd=self.work, timeout=10,
                                env=dict(os.environ, MODE=mode))
        self.assertEqual(result.returncode, status, (args, mode, result.stderr[:350]))
        if status:
            self.assertEqual(result.stdout, b"")
            return result.stderr
        self.assertEqual(result.stderr, b"")
        return result.stdout

    def test_binary_file_chunks_and_literal_dash(self):
        data = bytes(range(256))*769
        self.entry.write_bytes(data)
        (self.work / "-").write_bytes(b"dash")
        (self.work / "dir").mkdir()
        for path in (self.entry, "./entry", "dir//../entry", "entry"):
            self.assertTrue(self.invoke("file", path) == data)
        self.assertEqual(self.invoke("file", "-", data=b"stdin"), b"dash")
        self.entry.write_bytes(b"")
        self.assertEqual(self.invoke("file", "entry"), b"")
        self.assertIn(b"usage:", self.invoke("other", "entry", status=2))

    def test_missing_wrong_kind_bad_bytes_and_shared_cursor(self):
        self.entry.write_bytes(b"first\0last")
        os.mkfifo(self.work / "pipe")
        (self.work / "dangling").symlink_to("missing")
        (self.work / "loop").symlink_to("loop")
        cases = [
            (b"missing", "M", errno.ENOENT), (b"gone/file", "M", errno.ENOENT),
            (b"entry/child", "W", errno.ENOTDIR), (b"entry/", "W", errno.ENOTDIR),
            (b"pipe", "W", errno.EINVAL), (b"/", "W", errno.EISDIR),
            (b".", "W", errno.EISDIR), (b"", "E", errno.EINVAL),
            (b"entry\0other", "E", errno.EINVAL), (b"dangling\0suffix", "E", errno.EINVAL),
        ]
        for path, label, code in cases:
            with self.subTest(path=path):
                self.assertEqual(self.invoke(data=path, exe=self.probe), f"{label}{code}\n".encode()*2)
        for path, value in [(b"dangling", b"missing"), (b"loop", b"loop")]:
            self.assertEqual(self.invoke(data=path, exe=self.probe), f"W{errno.ELOOP}\n".encode() + value)
        expected = b"first\0last0\n" + f"W{errno.EINVAL}\n".encode()
        self.assertEqual(self.invoke(data=b"entry", exe=self.probe), expected)

    def test_symlinked_parents_and_special_files_never_open_for_reading(self):
        (self.work / "dir").mkdir()
        (self.work / "dir/file").write_bytes(b"hidden")
        (self.work / "dir/link").symlink_to("hidden")
        self.entry.symlink_to("dir")
        os.mkfifo(self.work / "pipe")
        with socket.socket(socket.AF_UNIX) as sock:
            sock.bind(str(self.work / "socket"))
            for name in ("entry/file", "entry/link", "entry/.", "entry/", "pipe", "socket", "/dev/null"):
                for action in ("file", "link"):
                    message = self.invoke(action, name, status=1, mode="special")
                    self.assertTrue(message.startswith(b"wrong kind "), message)
        self.assertEqual(self.invoke("link", "entry", mode="special"), b"dir")
        self.assertTrue(self.invoke("file", "entry", status=1, mode="special").startswith(b"wrong kind "))

    def test_raw_link_bytes_and_growth_boundaries(self):
        leaf = b"file-\xfe"
        (self.work / os.fsdecode(leaf)).write_bytes(b"bytes")
        self.assertEqual(self.invoke("file", leaf), b"bytes")
        for size in (1, 255, 256, 257, 511, 512, 513, 2049):
            value = (b"\xff\n./x" * size)[:size]
            os.symlink(value, os.fsencode(self.entry))
            self.assertEqual(self.invoke("link", "entry"), value)
            self.entry.unlink()

    def test_name_replacement_cannot_redirect_an_open_file_or_link(self):
        self.entry.write_bytes(b"original\0data")
        self.new.write_bytes(b"replacement")
        self.assertEqual(self.invoke("file", "entry", mode="swap"), b"original\0data")
        self.assertEqual(self.entry.read_bytes(), b"replacement")
        self.entry.unlink()
        self.entry.symlink_to("old")
        self.new.symlink_to("different")
        self.assertEqual(self.invoke("link", "entry", mode="swap"), b"old")
        self.assertEqual(os.readlink(self.entry), "different")
        self.entry.unlink()
        self.entry.symlink_to("a"*512)
        self.new.symlink_to("b"*512)
        self.assertEqual(self.invoke("link", "entry", mode="grow"), b"a"*512)
        self.assertEqual(os.readlink(self.entry), "b"*512)

    def test_name_replacement_during_directory_walk(self):
        for directory in ("root", "other"):
            (self.work / directory).mkdir()
            (self.work / directory / "entry").write_text(directory)
        self.assertEqual(self.invoke("file", "root/entry", mode="parent"), b"root")
        self.assertTrue((self.work / "root").is_symlink())
        self.assertEqual((self.work / "root/entry").read_text(), "other")

    def test_interruptions_close_failures_and_missing_proc(self):
        self.entry.write_bytes(b"contents")
        self.new.write_bytes(b"different")
        self.assertEqual(self.invoke("file", "entry", mode="interrupt"), b"contents")
        for mode, name in (("close", "entry"), ("no-proc", "entry"),
                           ("different", "entry"), ("parent-close", "./entry")):
            self.assertTrue(self.invoke("file", name, mode=mode, status=1).startswith(b"inspect "))
        self.entry.unlink()
        self.entry.symlink_to("target")
        self.assertEqual(self.invoke("link", "entry", mode="interrupt"), b"target")
        for mode in ("link-failure", "close"):
            self.assertTrue(self.invoke("link", "entry", mode=mode, status=1).startswith(b"inspect "))

    def test_retained_bytes_exact_fit_short_read_and_limit(self):
        src = b"""use std.inspect.{ReadError,InspectError,read_regular}
fn main()->Unit = match read_regular(arg(0),parse_num(arg(1))) {
  Ok(data)=>print_bytes(data),
  Err(e)=>match e {
    TooLarge(path)=>print_line("large"),
    ReadFailed(problem)=>match problem {
      WrongKind(f)=>print_line("wrong"),
      MissingPath(f)=>print_line("missing"),
      InspectFailed(f)=>print_line("failed")
    }
  }
}
"""
        code = compile_program(src)
        exe = self.work / "keep"
        build_strict(exe, code)
        for n in (0, 1, 255, 65535, 65536, 65537, 131072):
            data = (bytes(range(256))*(n//256+1))[:n]
            self.entry.write_bytes(data)
            for limit in {0, max(n-1, 0), n, n+1, 2**32-1}:
                actual = self.invoke("entry", str(limit), exe=exe)
                self.assertTrue(actual == (data if n <= limit else b"large\n"), (n, limit))
        self.assertEqual(self.invoke("gone", "1", exe=exe), b"missing\n")
        self.assertEqual(self.invoke(".", "1", exe=exe), b"wrong\n")
        self.new.write_bytes(b"new")
        injected = self.work / "keep-fault"
        build_strict(injected, code.replace(b'#include "system.h"', HOOKS))
        self.assertTrue(self.invoke("entry", "200000", exe=injected, mode="swap") == data)
        self.assertEqual(self.entry.read_bytes(), b"new")
        self.assertEqual(self.invoke("entry", "3", exe=injected, mode="no-proc"), b"failed\n")

    def test_retained_bytes_never_expose_a_prefix_on_read_or_close_error(self):
        src = b"""use std.inspect.{ReadError,InspectError,read_regular}
fn main()->Unit = match read_regular("entry",usize_max()) {
 Ok(bytes)=>print_bytes(bytes),
 Err(e)=>match e {
  TooLarge(path)=>print_line("large"),
  ReadFailed(f)=>match f {
   InspectFailed(cause)=>print_num(cause.code),
   MissingPath(cause)=>(), WrongKind(cause)=>()
  }
 }
}
"""
        injected = rb"""
#define SLOP_STREAM_H
#include "system.h"
#undef SLOP_STREAM_H
static ssize_t partial(int fd, void *p, size_t n) {
    static int reads;
    if (reads++ && !strcmp(getenv("MODE"),"read")) { errno=EIO; return -1; }
    return read(fd,p,n > 3 ? 3 : n);
}
static int broken_close(int fd) {
    int flags=fcntl(fd,F_GETFL);
    if (flags < 0 || close(fd)) abort();
    if (flags & O_PATH) return 0;
    errno=EBADF;
    return -1;
}
#define read partial
#define close broken_close
#include "stream.h"
#undef read
#undef close
"""
        self.entry.write_bytes(b"some bytes")
        exe = self.work / "read-fault"
        build_strict(exe, compile_program(src).replace(b'#include "system.h"', injected))
        for mode, code in [("read", errno.EIO), ("close", errno.EBADF)]:
            self.assertEqual(self.invoke(exe=exe, mode=mode), f"{code}\n".encode())

    def test_an_open_file_never_stands_in_for_closed_stdin(self):
        exe = self.work / "closed"
        build_strict(exe, compile_program(b"""use std.inspect.{open_regular}
fn main()->Unit = match open_regular(arg(0)) {
 Ok(input)=>{
  let from=open_input("-")
  print_line(input_chunk(from,9))
  print_num(input_error(from))
  print_bytes(input_chunk(input,9))
 },
 Err(e)=>print_line("error")
}
"""))
        (self.work / "a/b").mkdir(parents=True)
        # The path is followed one name at a time, so the number that is free at the end depends on its depth.
        for path in ("file", "a/file", "a/b/file", str(self.work / "file")):
            with self.subTest(path=path):
                (self.work / path).write_bytes(b"text")
                run = subprocess.run([exe, path], cwd=self.work, capture_output=True, timeout=10,
                                     preexec_fn=lambda: os.close(0))
                self.assertEqual((run.returncode, run.stdout, run.stderr),
                                 (0, f"\n{errno.EBADF}\ntext".encode(), b""))

    def test_no_descriptor_leak_under_repeated_open_and_failure(self):
        source = b"""use std.inspect.{InspectError,open_regular,read_link}
fn main()->usize = {
 let mut visits=0
 for i in 0..256 {
  scratch {
   match open_regular("dir/data") {
    Ok(input)=>{ visits=visits+input_chunk(input,1).len },
    Err(e)=>()
   }
   match read_link("dir/link") {
    Ok(bytes)=>{ if bytes=="data" { visits=visits+1 } },
    Err(e)=>()
   }
   match open_regular("dir/link") {
    Ok(input)=>(),
    Err(e)=>match e {
      WrongKind(f)=>{ visits=visits+1 },
      MissingPath(f)=>(), InspectFailed(f)=>()
    }
   }
  }
 }
 print_num(visits)
 0
}
"""
        exe = self.work / "repeat"
        build_strict(exe, compile_program(source))
        (self.work / "dir").mkdir()
        (self.work / "dir/data").write_bytes(b"test")
        (self.work / "dir/link").symlink_to("data")

        def limit():
            resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))
        result = subprocess.run([exe], cwd=self.work, preexec_fn=limit, capture_output=True, timeout=10)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"768\n", b""))


if __name__ == "__main__":
    unittest.main()
