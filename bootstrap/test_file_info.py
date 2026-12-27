"""File metadata, real paths and recoverable mappings in both Slop compilers."""

import errno
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

from bootstrap.program_test import PYTHON_COMPILER, build_c
from bootstrap.sources import compiler_path
from bootstrap.test_file_input import EXAMPLE


PROGRAM = """
use std.io.{FileError,mapped}

fn inspect(path:Bytes,n:usize)->Unit = {
  let info = words(n)
  for i in 0..n { word_set(info,i,100+i) }
  print_num(stat_path(path,info))
  for i in 0..word_len(info) { print_num(word_get(info,i)) }
}
fn show(path:Bytes)->Unit = match mapped(path) {
  Ok(data) => {
    scratch { print_num(mapping_error(try_mapping(path))) }
    print_bytes(data)
  },
  Err(error) => {
    print_num(error.code)
    print_bytes(error.path)
  }
}
fn main(in path:[u8])->Unit = {
  if arg(0)=="clock" then print_num(unix_seconds())
  else if arg(0)=="max" then print_num(usize_max())
  else if arg(0)=="stat" then inspect(path,parse_num(arg(1)))
  else if arg(0)=="real" then print_bytes(real_path(path))
  else if arg(0)=="tree" then {
    let t = scan_tree(path,parse_num(arg(1)),3)
    for i in 0..tree_len(t) {
      print_line(tree_path(t,i))
      print_num(tree_mtime(t,i))
      print_num(tree_mtime_ns(t,i))
    }
  } else show(path)
}
"""


class FileInfoChecks:
    @classmethod
    def setUpClass(cls):
        cls.exe = Path(cls.enterClassContext(tempfile.TemporaryDirectory())) / "program"
        code = subprocess.check_output([*cls.compiler, *EXAMPLE, "--overlay-stdin"],
                                       input=PROGRAM.encode(), cwd=cls.exe.parent, timeout=10)
        build_c(cls.exe, code)

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def invoke(self, *args, path=b"", env=None):
        result = subprocess.run([self.exe, *args], input=os.fsencode(path), cwd=self.work,
                                capture_output=True, timeout=10, env=env)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        return result.stdout

    def test_epoch_seconds(self):
        start = int(time.time())
        now = int(self.invoke("clock"))
        self.assertLessEqual(start, now)
        self.assertLessEqual(now, int(time.time()))

    def test_entry_metadata_and_tree_snapshots(self):
        root = self.work / "tree"
        root.mkdir()
        (root / "data").write_bytes(b"a\0b")
        (root / "link").symlink_to("data")
        (root / "dangling").symlink_to("missing")
        for name, seconds in (("early", -10), ("late", 5_432_109_876)):
            (root / name).touch()
            stamp = seconds * 10**9 + 123_456_789
            os.utime(root / name, ns=(stamp, stamp))
        limit = int(self.invoke("max"))
        records = []
        for item in [root, *sorted(root.iterdir())]:
            path = item.relative_to(self.work)
            info = item.lstat()
            seconds, nanos = divmod(info.st_mtime_ns, 10**9)
            if seconds < 0:
                seconds = nanos = 0
            seconds = min(limit, seconds)
            records.extend([str(path), str(seconds), str(nanos)])
            for n in (3, 4, 5):
                with self.subTest(path=path, slots=n):
                    out = self.invoke("stat", str(n), path=path)
                    fields = [info.st_mode, info.st_size, seconds, nanos, 104]
                    self.assertEqual(list(map(int, out.splitlines())), [0, *fields[:n]])
        self.assertEqual(self.invoke("tree", "36", path="tree").decode().splitlines(), records)
        self.assertEqual(self.invoke("tree", "0", path="tree/data"), b"tree/data\n0\n0\n")
        self.assertEqual(self.invoke("tree", "4", path="missing"), b"missing\n0\n0\n")
        if limit == 2**32 - 1:
            with (self.work / "huge").open("wb") as stream:
                stream.truncate(limit + 1)
            out = self.invoke("stat", "3", path="huge")
            self.assertEqual(list(map(int, out.splitlines())), [errno.EOVERFLOW, 100, 101, 102])
            self.assertEqual(self.invoke("map", path="huge"), f"{errno.EOVERFLOW}\nhuge".encode())

    def test_stat_errors_preserve_slots_and_real_path_resolves_links(self):
        (self.work / "file").touch()
        (self.work / "link").symlink_to("file")
        (self.work / "dangling").symlink_to("missing")
        self.assertEqual(self.invoke("real", path="link"), os.fsencode(self.work / "file"))
        for path in ("missing", "dangling", "file\0bad", ""):
            self.assertEqual(self.invoke("real", path=path), b"")
        for path, n, code in (("file", 2, errno.EINVAL), ("file\0bad", 4, errno.EINVAL),
                              ("missing", 4, errno.ENOENT), ("file/child", 3, errno.ENOTDIR)):
            with self.subTest(path=path):
                actual = self.invoke("stat", str(n), path=path)
                self.assertEqual(list(map(int, actual.splitlines())), [code, *range(100, 100 + n)])

    def test_mapped_regular_files_links_and_literal_dash(self):
        (self.work / "link").symlink_to("file")
        for n in (0, 3, 4095, 4096, 65537):
            data = (bytes(range(256)) * 257)[:n]
            for name in ("file", "-"):
                (self.work / name).write_bytes(data)
            for path in ("file", "link", "-"):
                with self.subTest(size=n, path=path):
                    self.assertEqual(self.invoke("map", path=path), b"0\n" + data)
        # procfs reports a size of zero for this file, which holds the
        # environment of the program that reads it.
        if os.path.exists("/proc/self/environ"):
            for n in (1, 4094, 70000):
                with self.subTest(size=n, path="environ"):
                    got = self.invoke("map", path="/proc/self/environ", env={"X": "y" * n})
                    self.assertEqual(got, b"0\nX=" + b"y" * n + b"\0")

    def test_mapping_errors_preserve_path_and_do_not_wait_for_fifo(self):
        (self.work / "file").touch()
        (self.work / "dangling").symlink_to("missing")
        os.mkfifo(self.work / "pipe")
        cases = [(b"file\0bad", errno.EINVAL), (b".", errno.EISDIR), (b"pipe", errno.EINVAL),
                 (b"missing", errno.ENOENT), (b"dangling", errno.ENOENT)]
        # No page is mapped at address zero, so the first read fails.
        if os.path.exists("/proc/self/mem"):
            cases.append((b"/proc/self/mem", errno.EIO))
        for path, code in cases:
            with self.subTest(path=path):
                self.assertEqual(self.invoke("map", path=path), f"{code}\n".encode() + path)

    def test_effects(self):
        for signature, effects, body in (
            ("()->usize", "clock", "unix_seconds()"),
            ("(v:Words)->usize", "fs,state", 'stat_path("file",v)'),
            ("(t:PathTree)->usize", "state", "tree_mtime(t,0)"),
            ("(t:PathTree)->usize", "state", "tree_mtime_ns(t,0)"),
            ("()->Bytes", "fs,alloc", 'real_path("file")'),
            ("()->FileMapping", "fs,alloc", 'try_mapping("file")'),
            ("(m:FileMapping)->Bytes", "", "mapping_bytes(m)"),
            ("(m:FileMapping)->usize", "", "mapping_error(m)"),
        ):
            labels = effects.split(",") if effects else []
            for missing in [None, *labels]:
                with self.subTest(body=body, missing=missing):
                    row = ",".join(label for label in labels if label != missing)
                    source = f"fn f{signature} !{{{row}}} = {body}\nfn main()->Unit = ()"
                    result = subprocess.run(self.compiler, input=source.encode(), cwd=self.work,
                                            capture_output=True, timeout=10)
                    self.assertEqual(result.returncode, int(bool(missing)), result.stderr)
                    if missing:
                        self.assertIn(b"missing effect", result.stderr)


class NativeFileInfoTests(FileInfoChecks, unittest.TestCase):
    compiler = [compiler_path()]

    def test_mapping_failures_and_scratch_release(self):
        exe = self.work / "probe"
        (self.work / "data").write_bytes(b"x" * 65536)
        build_c(exe, br"""
#define _GNU_SOURCE
#define _FILE_OFFSET_BITS 64
#undef NDEBUG
#include <assert.h>
#include <errno.h>
#include <sys/mman.h>
#include <unistd.h>
#include "runtime.h"
static int fail, live, closed;
static void *track_map(void *addr, size_t size, int prot, int flags, int fd, off_t offset) {
    if (fail == 1) { errno = ENODEV; return MAP_FAILED; }
    void *p = mmap(addr, size, prot, flags, fd, offset);
    if (p != MAP_FAILED) ++live;
    return p;
}
static int track_unmap(void *addr, size_t size) {
    int status = munmap(addr, size);
    if (!status) --live;
    return status;
}
static int track_close(int fd) {
    assert(!close(fd));
    ++closed;
    if (fail) { errno = EIO; return -1; }
    return 0;
}
#undef mmap
#define mmap track_map
#define munmap track_unmap
#define close track_close
#include "system.h"
int main(void) {
    Bytes path = {(const uint8_t *)"data", 4};
    for (fail = 0; fail < 3; ++fail) {
        slop_scratch_enter();
        FileMapping m = sl_try_mapping(path);
        assert(closed == fail + 1 && live == !fail);
        assert(sl_mapping_error(m) == (fail == 1 ? ENODEV : fail ? EIO : 0));
        assert(sl_mapping_bytes(m).len == (fail ? 0 : 65536));
        slop_scratch_leave();
        assert(!live);
    }
}
""")
        subprocess.run([exe], cwd=self.work, timeout=10, check=True)

    def test_wasi_has_clock_but_no_filesystem(self):
        for body in ("unix_seconds()", 'stat_path("a",words(3))', 'real_path("a").len',
                     'mapping_error(try_mapping("a"))'):
            with self.subTest(body=body):
                result = subprocess.run([*self.compiler, "--target", "wasm32-wasi"],
                                        input=f"fn main()->usize = {body}".encode(), cwd=self.work,
                                        capture_output=True, timeout=10)
                if body == "unix_seconds()":
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn(b"#define SLOP_USE_CLOCK", result.stdout)
                else:
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertIn(b"unavailable on wasm32-wasi", result.stderr)


class PythonFileInfoTests(FileInfoChecks, unittest.TestCase):
    compiler = PYTHON_COMPILER


if __name__ == "__main__":
    unittest.main()
