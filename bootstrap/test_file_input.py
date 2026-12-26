"""Recoverable file reads through both compilers and the native runtime."""

import errno
import os
from pathlib import Path
import resource
import shlex
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ("--root", ROOT, "--file", ROOT / "examples/read_sizes.slop")


def build_c(exe, source):
    cc = shlex.split(os.environ.get("CC", "cc"))
    subprocess.run([*cc, "-std=c11", "-O2", "-pthread", "-I", ROOT / "bootstrap",
                    "-x", "c", "-", "-o", exe], input=source, check=True, timeout=60)


class FileInputChecks:
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.exe = self.work / "program"

    def compile(self, source, *flags):
        return subprocess.run([*self.compiler, *flags], input=source.encode(), cwd=self.work,
                              capture_output=True, timeout=10)

    def build(self, source, *flags):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        build_c(self.exe, result.stdout)

    def run_program(self, *args, data=b"", stdin=None, status=0, stderr=b""):
        result = subprocess.run([self.exe, *args], cwd=self.work, stdin=stdin,
                                input=data if stdin is None else None,
                                capture_output=True, timeout=10)
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertEqual(result.stderr, stderr)
        return result.stdout

    def test_replacement_aliases_snapshots_and_stdin(self):
        self.build("""
fn main()->Unit = {
  let b = buffer()
  let alias = b
  buf_append(b,"before")
  print_num(read_into(b,"a b"))
  let saved = buf_bytes(alias)
  for i in 0..argc() {
    print_num(read_into(b,arg(i)))
    buf_write(alias)
  }
  print_bytes(saved)
}
""")
        binary = bytes(range(256)) * 67 + b"\x00"
        (self.work / "a b").write_bytes(binary)
        (self.work / "empty").touch()
        raw = b"\0\xff\r\ninput"
        out = self.run_program("missing", "empty", "-", "-", data=raw)
        self.assertEqual(out, f"0\n{errno.ENOENT}\n".encode() + binary + b"0\n0\n" + raw +
                         b"0\n" + binary)

    def test_path_errors_leave_the_buffer_unchanged(self):
        self.build("""
fn main(in path:[u8])->Unit = {
  let b = buffer()
  buf_append(b,"old")
  print_num(read_into(b,path))
  buf_write(b)
}
""")
        (self.work / "exists").write_bytes(b"never read a truncated name")
        for path, code in [(b"exists\0suffix", errno.EINVAL), (b"", errno.ENOENT),
                           (b"exists/child", errno.ENOTDIR), (b".", errno.EISDIR)]:
            with self.subTest(path=path):
                self.assertEqual(self.run_program(data=path), f"{code}\nold".encode())

    @unittest.skipIf(sys.platform == "darwin", "needs an enforced address-space limit")
    def test_files_too_large_to_read_are_errors(self):
        self.build("""
fn main()->Unit = {
  let b = buffer()
  buf_append(b,"old")
  for i in 0..argc() {
    print_num(read_into(b,arg(i)))
    buf_write(b)
  }
}
""")
        with open(self.work / "sparse", "wb") as f:
            f.truncate(300 << 20)
        (self.work / "small").write_bytes(b"new")
        # pagemap reports no size and covers the whole address space.
        endless = f"/proc/{os.getpid()}/pagemap"
        paths, codes = ["sparse"], [errno.ENOMEM]
        if os.access(endless, os.R_OK):
            paths.append(endless)
            codes.append(errno.EFBIG)
        result = subprocess.run([self.exe, *paths, "small"], cwd=self.work, capture_output=True, timeout=20,
                                preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_AS, (200 << 20,) * 2))
        expected = "".join(f"{code}\nold" for code in codes) + "0\nnew"
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, expected.encode(), b""))

    def test_partial_read_error_does_not_commit_or_close_stdin(self):
        self.build("""
fn main()->Unit = {
  let b = buffer()
  buf_append(b,"old")
  print_num(read_into(b,"-"))
  print_num(read_into(b,"-"))
  buf_write(b)
}
""")
        # The open writer makes a second nonblocking read fail instead of returning EOF.
        reader, writer = os.pipe()
        with os.fdopen(reader, "rb") as source, os.fdopen(writer, "wb", buffering=0) as sink:
            os.set_blocking(reader, False)
            sink.write(b"partial")
            expected = f"{errno.EAGAIN}\n{errno.EAGAIN}\nold".encode()
            self.assertEqual(self.run_program(stdin=source), expected)

    def test_signature_and_effects(self):
        effects = ["io", "fs", "alloc", "state"]
        probe = 'fn probe(b:Buffer)->usize !{io,fs,alloc,state} = read_into(b,"-")'
        self.build(probe + "\nfn main()->Unit = ()")
        for bad in [
            'fn f()->usize = read_into("",buffer())',
            "fn f()->usize = read_into(buffer())",
            'fn f()->Unit = read_into(buffer(),"")',
            *(probe.replace(",".join(effects), ",".join(e for e in effects if e != missing))
              for missing in effects),
        ]:
            with self.subTest(bad=bad):
                result = self.compile(bad + "\nfn main()->Unit = ()")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertFalse(result.stdout)
                self.assertRegex(result.stderr, rb"^compile \d+ \d+ .+")
                if bad.startswith("fn probe"):
                    self.assertIn(b"missing effect", result.stderr)

    def test_read_sizes_continues_after_errors(self):
        self.build("", *EXAMPLE)
        (self.work / "first").write_bytes(b"a\0\xff")
        (self.work / "empty").touch()
        self.assertEqual(self.run_program("first", "empty"), b"3\n0\n")
        message = f"missing: {os.strerror(errno.ENOENT)}\n".encode()
        out = self.run_program("missing", "first", "missing", "-", "empty",
                               data=b"\xff\n", status=1, stderr=message * 2)
        self.assertEqual(out, b"3\n2\n0\n")

    def test_public_read_preserves_bytes_and_error_path(self):
        self.build("""
use std.io.{FileError,read}
fn main(in path:[u8])->Unit = match read(path) {
  Ok(data) => print_bytes(data),
  Err(error) => {
    print_num(error.code)
    print_bytes(error.path)
  }
}
""", *EXAMPLE, "--overlay-stdin")
        raw = b"\x00\xff\r\n"
        (self.work / "file").write_bytes(raw)
        self.assertEqual(self.run_program(data=b"file"), raw)
        bad = b"file\x00tail"
        self.assertEqual(self.run_program(data=bad), f"{errno.EINVAL}\n".encode() + bad)


class NativeFileInputTests(FileInputChecks, unittest.TestCase):
    compiler = [ROOT / "build/slopc"]

    def test_wasi_rejects_read_into(self):
        src = 'fn main()->usize = read_into(buffer(),"-")'
        result = self.compile(src, "--target", "wasm32-wasi")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse(result.stdout)
        self.assertIn(b"unavailable on wasm32-wasi", result.stderr)

    def test_close_error_after_successful_read(self):
        # Inject a late failure after releasing the real descriptor.
        build_c(self.exe, b"""
#define _GNU_SOURCE
#include <errno.h>
#include <unistd.h>
static int fail_close(int fd) {
    if (close(fd) == 0) errno = EIO;
    return -1;
}
#define close fail_close
#include "runtime.h"
#include "system.h"
_Static_assert(_Generic(&sl_read_into, size_t (*)(Buffer, Bytes): 1, default: 0), "read_into");
int main(void) {
    Buffer b = sl_buffer();
    sl_buf_append(b, (Bytes){(const uint8_t *)"old", 3});
    size_t code = sl_read_into(b, (Bytes){(const uint8_t *)"file", 4});
    sl_buf_write(b);
    return code == EIO ? 0 : 1;
}
""")
        (self.work / "file").write_bytes(b"new")
        self.assertEqual(self.run_program(), b"old")


class PythonFileInputTests(FileInputChecks, unittest.TestCase):
    compiler = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]


if __name__ == "__main__":
    unittest.main()
