"""Publish a record through std.fs, including interruptions around the rename."""

from concurrent.futures import ThreadPoolExecutor
import errno
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import sys
import unittest

from bootstrap.sources import compiler_path
from bootstrap.test_file_input import ROOT, build_c


SLOPC = compiler_path()
PROGRAM = r'''
use std.fs.{replace_durable,ReplaceError}

fn save(path data:Bytes)->Result[Unit,ReplaceError] !{io,fs,alloc} = {
  replace_durable(path,data)?
  Ok()
}

fn main(in data:[u8])->Unit = {
  let path=if argc()==0 then data else arg(0)
  match save(path,data) {
    Ok => print_line("saved"),
    Err(error) => match error {
      NotReplaced(e) => {
        print_line("unchanged")
        print_num(e.code)
        print_bytes(e.path)
      },
      DurabilityUnknown(e) => {
        print_line("uncertain")
        print_num(e.code)
        print_bytes(e.path)
      }
    }
  }
}
'''

# Interpose only on the record helper in an otherwise real generated program.
# Trace the syscall order independently of the public result and file bytes.
INJECT = rb'''
#define SLOP_DURABLE_H
#include "system.h"
#undef SLOP_DURABLE_H
static int fail(const char *stage) { return !strcmp(getenv("STAGE"),stage); }
static int folder(int fd) {
    struct stat st;
    if (fstat(fd,&st)) abort();
    return S_ISDIR(st.st_mode);
}
static ssize_t record_write(int fd, const void *data, size_t len) {
    static int calls;
    fputc('W', stderr);
    ++calls;
    if (fail("zero")) return 0;
    if (fail("write") && calls>1) { errno=ENOSPC; return -1; }
    if (fail("interrupt") && calls==1) { errno=EINTR; return -1; }
    if ((fail("interrupt") || fail("write")) && len>4) len=4;
    return write(fd,data,len);
}
static int record_sync(int fd) {
    static int interrupted[2];
    int dir=folder(fd);
    fputc(dir?'D':'F', stderr);
    if (fail(dir?"directory":"file")) { errno=EIO; return -1; }
    if (fail("interrupt") && !interrupted[dir]++) { errno=EINTR; return -1; }
    return fsync(fd);
}
static int record_close(int fd) {
    int dir=folder(fd);
    fputc(dir?'d':'f', stderr);
    int rc=close(fd);
    if (fail(dir?"dir-close":"file-close")) { errno=EIO; return -1; }
    return rc;
}
static int record_rename(int dir, const char *tmp, int dest, const char *leaf) {
    if (dest!=dir) abort();
    fputc('R', stderr);
    if (fail("rename")) { errno=EACCES; return -1; }
    if (fail("rename-io")) { errno=EIO; return -1; }
    if (fail("stop-before")) _exit(81);
    int rc=renameat(dir,tmp,dest,leaf);
    if (fail("stop-after")) _exit(82);
    if (fail("lost-result")) { errno=EIO; return -1; }
    return rc;
}
#define write record_write
#define fsync record_sync
#define close record_close
#define renameat record_rename
#include "durable.h"
#undef write
#undef fsync
#undef close
#undef renameat
'''


def translate(source, *options):
    return subprocess.run([SLOPC, "--root", ROOT, "--file", ROOT / "examples/hello.slop",
                           "--overlay-stdin", *options], input=source.encode(),
                          capture_output=True, timeout=20)


class DurableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.exe, cls.faults = folder / "save", folder / "fail"
        native = translate(PROGRAM)
        if native.returncode:
            raise RuntimeError(native.stderr)
        build_c(cls.exe, native.stdout)
        build_c(cls.faults, native.stdout.replace(b'#include "system.h"', INJECT))

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="Slop record "))).resolve()

    def save(self, path, data=b"new", *, fault="", status=0, trace=b""):
        args = [self.faults if fault else self.exe]
        if path is not None:
            args.append(path)
        p = subprocess.run(args, input=data, cwd=self.work, env={"STAGE": fault},
                           capture_output=True, timeout=15)
        self.assertEqual((p.returncode, p.stderr), (status, trace), p)
        return p.stdout

    def test_binary_content_empty_file_and_replaced_inode(self):
        folder = self.work / "attempts 1"
        folder.mkdir()
        record = folder / "answer"
        data = bytes(range(256)) * 257
        self.assertEqual(self.save("attempts 1/answer", data), b"saved\n")
        self.assertEqual(record.read_bytes(), data)
        self.assertEqual(stat.S_IMODE(record.stat().st_mode) & 0o177, 0)
        record.chmod(0o755)
        with record.open("rb") as prior:
            self.assertEqual(self.save(record, b""), b"saved\n")
            self.assertEqual(record.read_bytes(), b"")
            self.assertEqual(stat.S_IMODE(record.stat().st_mode) & 0o177, 0)
            self.assertEqual(prior.read(), data)
        self.assertEqual(list(folder.iterdir()), [record])

    def test_literal_dash_byte_paths_and_errors(self):
        raw = "raw漢".encode() if sys.platform == "darwin" else b"raw\xff"
        for path in (b"-", raw, b"a" * 255):
            self.assertEqual(self.save(path), b"saved\n")
            self.assertEqual((self.work / os.fsdecode(path)).read_bytes(), b"new")
        for path, code in [(b"", errno.EINVAL), (b"bad\0tail", errno.EINVAL),
                           (b".", errno.EINVAL), (b"..", errno.EINVAL),
                           (b"nonexistent/name", errno.ENOENT),
                           (b"-/file", errno.ENOTDIR), (b"foo/", errno.EINVAL)]:
            with self.subTest(path=path):
                self.assertEqual(self.save(None, path), f"unchanged\n{code}\n".encode()+path)
        self.assertFalse((self.work / "bad").exists())

    def test_refuses_links_and_special_files(self):
        source = self.work / "source"
        source.write_bytes(b"old")
        (self.work / "alias").symlink_to(source)
        (self.work / "dangling").symlink_to("absent")
        (self.work / "folder").mkdir()
        os.mkfifo(self.work / "fifo")
        before = set(self.work.iterdir())
        for name, code in [("alias", errno.ELOOP), ("dangling", errno.ELOOP),
                           ("folder", errno.EISDIR), ("fifo", errno.EINVAL)]:
            self.assertEqual(self.save(name), f"unchanged\n{code}\n{name}".encode())
        self.assertEqual(set(self.work.iterdir()), before)
        self.assertEqual(source.read_bytes(), b"old")
        self.assertTrue((self.work / "alias").is_symlink())
        self.assertTrue((self.work / "dangling").is_symlink())

    def test_sync_order_failure_stage_and_cleanup(self):
        file = self.work / "job"
        for fault, trace, code, published in [
            ("none", b"WFfRDd", 0, True),
            ("interrupt", b"WWWFFfRDDd", 0, True),
            ("write", b"WWfd", errno.ENOSPC, False),
            ("zero", b"Wfd", errno.EIO, False),
            ("file", b"WFfd", errno.EIO, False),
            ("file-close", b"WFfd", errno.EIO, False),
            ("rename", b"WFfRd", errno.EACCES, False),
            ("lost-result", b"WFfRd", errno.EIO, True),
            ("directory", b"WFfRDd", errno.EIO, True),
            ("dir-close", b"WFfRDd", errno.EIO, True),
        ]:
            with self.subTest(fault=fault):
                file.write_bytes(b"old")
                outcome = "uncertain" if published else "unchanged"
                expected = f"{outcome}\n{code}\njob".encode() if code else b"saved\n"
                self.assertEqual(self.save("job", b"attempt", fault=fault, trace=trace), expected)
                self.assertEqual(file.read_bytes(), b"attempt" if published else b"old")
                self.assertEqual(list(self.work.iterdir()), [file])

    def test_ambiguous_rename_can_also_leave_the_old_record_visible(self):
        file = self.work / "job"
        file.write_bytes(b"old")
        self.assertEqual(self.save("job", fault="rename-io", trace=b"WFfRd"),
                         f"uncertain\n{errno.EIO}\njob".encode())
        self.assertEqual(file.read_bytes(), b"old")
        self.assertEqual(list(self.work.iterdir()), [file])

    def test_process_interruption_on_both_sides_of_rename(self):
        file = self.work / "record"
        file.write_bytes(b"old")
        for fault, status, expected in [("stop-before", 81, b"old"), ("stop-after", 82, b"new")]:
            self.assertEqual(self.save(file, fault=fault, status=status, trace=b"WFfR"), b"")
            self.assertEqual(file.read_bytes(), expected)

    def test_failed_first_save_leaves_no_record_or_staging_file(self):
        self.assertEqual(self.save("first", fault="file", trace=b"WFfd"),
                         f"unchanged\n{errno.EIO}\nfirst".encode())
        self.assertEqual(list(self.work.iterdir()), [])

    def test_concurrent_readers_see_only_complete_records(self):
        path = self.work / "attempt"
        contents = [bytes([n]) * (65536+n) for n in range(13)]
        path.write_bytes(contents[0])
        with ThreadPoolExecutor(4) as pool:
            writers = [pool.submit(self.save, path, data) for data in contents[1:]]
            while not all(f.done() for f in writers):
                self.assertIn(path.read_bytes(), contents)
            for result in writers:
                self.assertEqual(result.result(), b"saved\n")
        self.assertIn(path.read_bytes(), contents[1:])
        self.assertEqual(list(self.work.iterdir()), [path])

    def test_native_only_and_checked_effects(self):
        for missing in ("io", "fs", "alloc"):
            row = ",".join(x for x in ("io", "fs", "alloc") if x != missing)
            result = translate(PROGRAM.replace("io,fs,alloc", row))
            self.assertEqual((result.returncode, result.stdout), (1, b""))
            self.assertIn(b"missing effect", result.stderr)
        result = translate(PROGRAM, "--target", "wasm32-wasi")
        self.assertEqual((result.returncode, result.stdout), (1, b""))
        self.assertIn(b"unavailable on wasm32-wasi", result.stderr)
