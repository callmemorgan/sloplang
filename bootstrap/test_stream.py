"""Shared input cursors, byte snapshots and the lifetime of file descriptors."""

import errno
import json
import os
from pathlib import Path
import resource
import shlex
import subprocess
import sys
import tempfile
import unittest

from bootstrap.test_compiler import ROOT


MAIN = "fn main()->Unit = ()\n"


def build_c(exe, source):
    cc = shlex.split(os.environ.get("CC", "cc"))
    subprocess.run([*cc, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic",
                    "-Wstrict-prototypes", "-pthread", "-I", ROOT / "bootstrap",
                    "-x", "c", "-", "-lm", "-o", exe], cwd=exe.parent, input=source,
                   check=True, timeout=60)


class StreamChecks:
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.exe = self.work / "program"

    def compile(self, source, *flags):
        return subprocess.run([*self.compiler, *flags], cwd=self.work, input=source.encode(),
                              capture_output=True, timeout=10)

    def generate(self, source, *flags):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        self.assertTrue(result.stdout)
        return result.stdout

    def build(self, source, *flags):
        build_c(self.exe, self.generate(source, *flags))

    def invoke(self, *args, data=b"", stdin=None, error=None):
        run = subprocess.run([self.exe, *args], cwd=self.work, stdin=stdin,
                             input=data if stdin is None else None, capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 2 if error else 0, run.stderr)
        if error:
            self.assertIn(error, run.stderr)
        else:
            self.assertEqual(run.stderr, b"")
        return run.stdout

    def reject(self, source, reason=None):
        result = self.compile(source)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertRegex(result.stderr, rb"compile \d+ \d+ .+")
        self.assertNotIn(b"Traceback", result.stderr)
        if reason:
            self.assertIn(reason, result.stderr)

    def test_shared_position_independent_opens_and_retained_chunks(self):
        self.build("""
fn main()->Unit !{fs,io,alloc,state} = {
  let f = open_input("a b")
  let alias = f
  let other = open_input("a b")
  let first = input_chunk(alias,usize_max())
  let second = input_chunk(f,2)
  let last = input_chunk(alias,65536)
  print_num(first.len)
  print_num(second.len)
  print_num(last.len)
  print_num(input_chunk(f,1).len)
  print_num(input_chunk(alias,1).len)
  print_num(input_error(f))
  input_reopen(alias,"a b")
  print_bytes(input_chunk(f,4))
  input_close(f)
  input_close(alias)
  print_num(input_chunk(alias,4).len)
  print_bytes(input_chunk(other,4))
  print_bytes(first)
  print_bytes(second)
  print_bytes(last)
}
""")
        data = bytes(range(256)) * 257
        (self.work / "a b").write_bytes(data)
        self.assertEqual(self.invoke(), b"65536\n2\n254\n0\n0\n0\n" + data[:4] + b"0\n"
                         + data[:4] + data)

    def test_failures_keep_their_error_until_reopen(self):
        self.build("""
fn main(in path:[u8])->Unit = {
  let f = open_input(path)
  print_num(input_chunk(f,8).len)
  print_num(input_error(f))
  input_close(f)
  print_num(input_chunk(f,8).len)
  print_num(input_error(f))
  input_reopen(f,"file")
  print_num(input_error(f))
  print_line(input_chunk(f,1))
  input_reopen(f,path)
  print_num(input_chunk(f,8).len)
  print_num(input_error(f))
  input_reopen(f,"empty")
  print_num(input_chunk(f,1).len)
  print_num(input_error(f))
}
""")
        (self.work / "file").write_bytes(b"xy")
        (self.work / "empty").touch()
        for path, code in ((b"missing", errno.ENOENT), (b"", errno.ENOENT),
                           (b"file\0suffix", errno.EINVAL), (b"file/child", errno.ENOTDIR),
                           (b".", errno.EISDIR)):
            with self.subTest(path=path):
                pair = f"0\n{code}\n".encode()
                self.assertEqual(self.invoke(data=path), pair*2 + b"0\nx\n" + pair + b"0\n0\n")

    def test_nested_scratch_keeps_the_enclosing_record_cursor_alive(self):
        (self.work / "source.slop").write_text("""
pub type File = {cursor:Input}
pub type Read = fn(Input)->Bytes !{io,state,alloc}
pub fn step(f:File,take:Read)->Bytes = take(f.cursor)
pub fn start(path:Bytes)->Result[Input,usize] = {
  let src = open_input(path)
  if input_error(src)==0 then Ok(src) else Err(input_error(src))
}
""")
        entry = self.work / "main.slop"
        entry.write_text("""use source.{File,Read,step,start}
fn one(f:Input)->Bytes = input_chunk(f,1)
fn consume(f:File)->Unit = {
  let first = step(f,one)
  scratch {
    let second = step(f,one)
    scratch {
      input_reopen(f.cursor,join_bytes("ot","her"))
      print_bytes(step(f,one))
    }
    print_bytes(second)
  }
  print_bytes(step(f,one))
  print_bytes(first)
  input_close(f.cursor)
}
fn main()->Unit = match start("file") {
  Ok(f) => consume(File(f)), Err(e) => print_num(e)
}
""")
        (self.work / "file").write_bytes(b"ab")
        (self.work / "other").write_bytes(b"xy")
        self.build("", "--file", entry)
        self.assertEqual(self.invoke(), b"xbya")

    def test_mixed_stdin_readers_share_position_and_never_close_stdin(self):
        self.build("""
fn main()->Unit = {
  let f = open_input("-")
  let a = input_chunk(f,1)
  let b = stdin_chunk(2)
  input_reopen(f,"-")
  let c = input_chunk(f,1)
  input_close(f)
  let d = stdin_chunk(2)
  scratch {
    let temp = open_input("-")
    print_bytes(input_chunk(temp,1))
  }
  let tail = buffer()
  print_num(read_into(tail,"-"))
  print_bytes(a)
  print_bytes(b)
  print_bytes(c)
  print_bytes(d)
  buf_write(tail)
  input_reopen(f,"-")
  print_num(input_chunk(f,9).len)
  print_num(input_error(f))
}
""")
        data = b"abcdefg\x00\xffend"
        expected = b"g0\nabcdef\x00\xffend0\n0\n"
        self.assertEqual(self.invoke(data=data), expected)
        with tempfile.TemporaryFile() as regular:
            regular.write(data)
            regular.seek(0)
            self.assertEqual(self.invoke(stdin=regular), expected)

    def test_bounded_then_whole_stdin_preserves_every_byte(self):
        self.build("""
fn main()->Unit = {
  let a = stdin_chunk(17)
  let f = open_input("-")
  let b = input_chunk(f,1)
  input_close(f)
  let c = read_file("-")
  print_bytes(a)
  print_bytes(b)
  print_bytes(c)
  print_num(stdin_chunk(4096).len)
}
""")
        data = bytes(range(256)) * 513
        for length in (0, 15, 17, 18, 19, len(data)):
            with self.subTest(length=length):
                prefix = data[:length]
                self.assertEqual(self.invoke(data=prefix), prefix + b"0\n")
                with tempfile.TemporaryFile() as source:
                    source.write(prefix)
                    source.seek(0)
                    self.assertEqual(self.invoke(stdin=source), prefix + b"0\n")

    @unittest.skipUnless(hasattr(os, "openpty"), "requires a pseudo-terminal")
    def test_one_terminal_eof_is_shared_by_all_stdin_readers(self):
        import termios

        body = """
  let cursor = open_input("-")
  let sink = buffer()
  if arg(0)=="chunk" then print_num(stdin_chunk(1).len)
  else if arg(0)=="cursor" then print_num(input_chunk(cursor,1).len)
  else if arg(0)=="buffer" then print_num(read_into(sink,"-"))
  else print_num(read_file("-").len)
  print_num(map_file("-").len)
  print_num(read_file("-").len)
  print_num(stdin_chunk(2).len)
  print_num(input_chunk(open_input("-"),1).len)
  print_num(read_into(sink,"-"))
}
"""
        for form, readers in (("", ("chunk", "cursor", "buffer", "file")), ("in src:[u8]", ("auto",))):
            self.build("fn main(" + form + ")->Unit = {" + body)
            for first in readers:
                with self.subTest(first=first):
                    master, slave = os.openpty()
                    try:
                        attrs = termios.tcgetattr(slave)
                        attrs[3] |= termios.ICANON
                        termios.tcsetattr(slave, termios.TCSANOW, attrs)
                        # A single EOF on an empty line. Keeping the writer open
                        # makes a second read block, unlike a closed pipe.
                        os.write(master, attrs[6][termios.VEOF])
                        self.assertEqual(self.invoke(first, stdin=slave), b"0\n" * 6)
                    finally:
                        os.close(master)
                        os.close(slave)

    def test_pipe_delivers_a_short_chunk_with_the_writer_still_open(self):
        self.build('fn main()->Unit = print_bytes(input_chunk(open_input("-"),usize_max()))')
        with subprocess.Popen([self.exe], cwd=self.work, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
            try:
                process.stdin.write(b"short")
                process.stdin.flush()
                self.assertEqual(process.wait(timeout=5), 0)
                self.assertEqual(process.stdout.read(), b"short")
                self.assertEqual(process.stderr.read(), b"")
            finally:
                if process.poll() is None:
                    process.kill()

    def test_reopen_after_nonblocking_read_error_keeps_stdin_open(self):
        self.build("""
fn main()->Unit = {
  let f = open_input("-")
  for i in 0..2 {
    print_num(input_error(f))
    print_num(input_chunk(f,1).len)
    print_num(input_error(f))
    input_reopen(f,"-")
  }
}
""")
        reader, writer = os.pipe()
        with os.fdopen(reader, "rb") as stdin, os.fdopen(writer, "wb"):
            os.set_blocking(reader, False)
            self.assertEqual(self.invoke(stdin=stdin), f"0\n0\n{errno.EAGAIN}\n".encode()*2)

    def test_an_open_file_never_stands_in_for_closed_stdin(self):
        self.build("""
fn main()->Unit = {
  let f = open_input("file")
  let g = open_input("file")
  input_reopen(f,"file")
  print_num(input_error(f))
  print_num(input_error(g))
  let from = open_input("-")
  print_line(input_chunk(from,2))
  print_num(input_error(from))
  print_line(if stdin_is_pipe() then "pipe" else "closed")
  print_line(input_chunk(f,4))
  print_line(input_chunk(g,4))
  flush_stdout()
  print_bytes(stdin_chunk(2))
}
""")
        (self.work / "file").write_bytes(b"text")
        self.assertEqual(self.invoke(data=b"abcd"), b"0\n0\nab\n0\npipe\ntext\ntext\ncd")
        # With a limit of 3, no descriptor above the standard ones is left.
        for limit, code, text in ((None, 0, "text"), (3, errno.EINVAL, "")):
            def prepare():
                os.close(0)
                if limit:
                    resource.setrlimit(resource.RLIMIT_NOFILE, (limit, limit))
            with self.subTest(limit=limit):
                run = subprocess.run([self.exe], cwd=self.work, capture_output=True, timeout=10, preexec_fn=prepare)
                expected = f"{code}\n{code}\n\n{errno.EBADF}\nclosed\n{text}\n{text}\n"
                self.assertEqual((run.returncode, run.stdout, run.stderr),
                                 (2, expected.encode(), b"Slop runtime error: input error\n"))

    def test_zero_request_does_not_masquerade_as_eof(self):
        self.build('fn main()->Unit = print_bytes(input_chunk(open_input("-"),0))')
        self.assertEqual(self.invoke(data=b"x", error=b"positive chunk size"), b"")

    def test_individual_effect_bounds(self):
        for signature, labels, body in (
            ("(p:Bytes)->Input", "fs,io,alloc", "open_input(p)"),
            ("(h:Input,p:Bytes)->Unit", "fs,io,state", "input_reopen(h,p)"),
            ("(h:Input)->usize", "state", "input_error(h)"),
            ("(h:Input)->Bytes", "io,state,alloc", "input_chunk(h,1)"),
            ("(h:Input)->Unit", "io,state", "input_close(h)"),
        ):
            source = f"fn check{signature} !{{{labels}}} = {body}\n" + MAIN
            self.generate(source)
            for missing in labels.split(","):
                with self.subTest(call=body, missing=missing):
                    kept = ",".join(k for k in labels.split(",") if k != missing)
                    self.reject(source.replace(labels, kept), reason=b"missing effect")

    def test_type_mismatches_escaping_handles_and_workers(self):
        for declaration in (
            "fn bad()->Input = open_input(1)",
            "fn bad(h:Input)->Unit = input_reopen(h)",
            "fn bad(h:Input)->Bytes = input_chunk(h,false)",
            "fn bad()->usize = input_error(buffer())",
            "fn bad(h:Input)->usize = input_close(h)",
            "fn bad(mut h:Input)->Unit = ()",
            'fn bad()->Input = { scratch { return open_input("-") }\n open_input("-") }',
            'fn bad()->Unit = { let mut f = open_input("-")\n scratch { f = open_input("x") } }',
        ):
            with self.subTest(declaration=declaration):
                self.reject(MAIN + declaration)
        self.reject("""
type Work = {cursor:Input}
fn visit(w:Work,p data:Bytes)->usize = 1
fn main()->usize = sum_files(".",0,1,Work(open_input("-")),visit)
""", reason=b"mutable")
        self.reject("""
fn visit(n:usize,p data:Bytes)->usize = {
  if false then input_close(open_input(p)) else ()
  n
}
fn main()->usize = sum_files(".",0,1,1,visit)
""", reason=b"visitor")


class NativeStreamTests(StreamChecks, unittest.TestCase):
    compiler = [ROOT / "build/slopc"]

    def test_wasi_rejects_types_and_operations_before_c_generation(self):
        for declaration in ("type Box = {h:Input}", "fn bad(f:Input)->Unit = ()",
                            'fn bad()->Unit = { let f = open_input("-") }'):
            with self.subTest(declaration=declaration):
                source = MAIN + declaration
                self.generate(source)
                bad = self.compile(source, "--target", "wasm32-wasi", "--json")
                self.assertEqual((bad.returncode, bad.stdout), (1, b""))
                self.assertEqual(json.loads(bad.stderr)["code"], "unsupported_target")


class PythonStreamTests(StreamChecks, unittest.TestCase):
    compiler = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]


class StreamRuntimeTests(unittest.TestCase):
    def test_stdin_chunk_fills_short_reads_without_read_ahead(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        exe = work / "probe"
        build_c(exe, br"""
#define _GNU_SOURCE
#undef NDEBUG
#include <assert.h>
#include <errno.h>
#include <unistd.h>
#include "runtime.h"
static int calls;
static ssize_t fragmented(int fd, void *data, size_t n) {
    assert(fd == STDIN_FILENO);
    switch (++calls) {
    case 1: case 3: errno = EINTR; return -1;
    case 2: assert(n == 3); memcpy(data, "ab", 2); return 2;
    case 4: assert(n == 1); memcpy(data, "c", 1); return 1;
    case 5: assert(n == 65536); memcpy(data, "d", 1); return 1;
    case 6: return 0;
    default: abort();
    }
}
#define read fragmented
#include "system.h"
int main(void) {
    Bytes a = sl_stdin_chunk(3);
    assert(a.len == 3 && !memcmp(a.data, "abc", 3) && calls == 4);
    Bytes b = sl_stdin_chunk(SIZE_MAX);
    assert(b.len == 1 && b.data[0] == 'd' && calls == 6);
    assert(!sl_stdin_chunk(1).len && calls == 6);
    return 0;
}
""")
        run = subprocess.run([exe], input=b"", cwd=work, capture_output=True, timeout=10)
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, b"", b""))

    def test_descriptor_lifetime_interruption_and_error_priority(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        exe = work / "probe"
        (work / "file").write_bytes(b"abc")
        # Count actual opens and closes, including the final arena teardown.
        # Inject errors at the system call boundary without exposing an fd to Slop.
        build_c(exe, br"""
#define _GNU_SOURCE
#undef NDEBUG
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <unistd.h>
#include "runtime.h"

static int opens, reads, live, read_error, close_error;

static int watched_open(const char *path, int flags, ...) {
    if (!opens++) { errno = EINTR; return -1; }
    int fd = open(path, flags);
    if (fd >= 0) {
        int mode = fcntl(fd, F_GETFD);
        assert(mode >= 0 && (mode & FD_CLOEXEC));
        ++live;
    }
    return fd;
}
static ssize_t watched_read(int fd, void *data, size_t n) {
    if (!reads++) { errno = EINTR; return -1; }
    if (read_error) { errno = read_error; return -1; }
    return read(fd, data, n);
}
static int watched_close(int fd) {
    assert(fd != STDIN_FILENO && live > 0);
    assert(close(fd) == 0);
    --live;
    if (close_error) { errno = close_error; return -1; }
    return 0;
}
#define open watched_open
#define read watched_read
#define close watched_close
#include "system.h"

static void after_cleanup(void) { assert(live == 0); }
#define STR(s) ((Bytes){(const uint8_t *)(s), sizeof(s)-1})

int main(void) {
    assert(atexit(after_cleanup) == 0);
    Input f = sl_open_input(STR("file"));
    assert(opens == 2 && live == 1 && !sl_input_error(f));
    Bytes first = sl_input_chunk(f, 9);
    assert(reads == 2 && equal(first, STR("abc")));
    assert(!sl_input_chunk(f, 9).len && live == 0 && !sl_input_error(f));
    sl_input_close(f);
    sl_input_close(f);
    assert(!sl_input_chunk(f, 1).len && reads == 3);

    for (int i = 0; i < 64; ++i) {
        sl_input_reopen(f, STR("file"));
        assert(live == 1 && !sl_input_error(f));
        assert(slop_current_arena->external && !slop_current_arena->external->next);
    }
    slop_scratch_enter();
    Input inner = sl_open_input(STR("file"));
    assert(live == 2);
    slop_scratch_enter();
    sl_input_reopen(f, sl_join_bytes(STR("fi"), STR("le")));
    assert(sl_input_chunk(inner, 1).len == 1);
    slop_scratch_leave();
    assert(live == 2 && sl_input_chunk(inner, 8).len == 2);
    slop_scratch_leave();
    assert(live == 1 && equal(sl_input_chunk(f, 3), first));

    close_error = EIO;
    assert(!sl_input_chunk(f, 1).len && live == 0 && sl_input_error(f) == EIO);
    sl_input_reopen(f, STR("file"));
    read_error = EACCES;
    assert(!sl_input_chunk(f, 1).len && live == 0 && sl_input_error(f) == EACCES);
    sl_input_close(f);
    assert(sl_input_error(f) == EACCES);
    read_error = close_error = 0;
    sl_input_reopen(f, STR("file"));
    sl_input_reopen(f, STR("absent"));
    assert(live == 0 && sl_input_error(f) == ENOENT);
    sl_input_reopen(f, STR("-"));
    assert(!sl_input_error(f));
    sl_input_reopen(f, STR("file"));
    assert(live == 1 && !sl_input_error(f));
    return 0;
}
""")
        run = subprocess.run([exe], input=b"", cwd=work, capture_output=True, timeout=10)
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, b"", b""))


if __name__ == "__main__":
    unittest.main()
