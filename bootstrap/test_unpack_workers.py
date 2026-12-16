"""Visitor-local byte snapshots and gzip/Zstandard decoding."""

import gzip
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent.parent
COMPILERS = ([ROOT / "build/slopc"], [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"])


def zstd(data):
    # A single literal block with a one-byte content size. No encoder dependency.
    return (bytes.fromhex("28 b5 2f fd 20") + bytes([len(data)]) +
            (8 * len(data) + 1).to_bytes(3, "little") + data)


def build(exe, code):
    cc = shlex.split(os.environ.get("CC", "cc"))
    subprocess.run([*cc, "-std=c11", "-O2", "-pthread", "-I", ROOT / "bootstrap",
                    "-DSLOP_UNPACK_LIMIT=131072", "-x", "c", "-", "-lm", "-o", exe],
                   cwd=exe.parent, input=code, check=True, timeout=60)


FOLD = b"""
fn decode(src:Bytes)->Bytes !{alloc} = unpack(src)
fn keep(prefix name:Bytes,kind:usize)->Bool !{} = name!="skip"
fn visit(prefix:Bytes,path data:Bytes)->usize !{alloc,io} = {
  let outer = decode(data)
  let inner = decode(outer)
  let start = if inner.len>0 then 1 else 0
  let tail = inner[start..inner.len]
  let another = decode(data)
  let copy = decode(another)
  if outer!=another || inner!=copy then print_line("changed") else ()
  print_bytes(prefix)
  print_bytes(inner[0..start])
  print_line(tail)
  inner.len
}
fn main()->Unit !{fs,parallel,alloc,args,io} = {
  let jobs = parse_num(arg(0))
  let flags = parse_num(arg(1))
  let n = if arg(2)=="limited" then sum_files_limited("tree",flags,jobs,200000,">",visit)
          else if arg(2)=="joined" then sum_files_joined("tree",flags,jobs,"|",">",visit)
          else if arg(2)=="filter" then walk_files("tree",flags,jobs,200000,"|",">",keep,visit)
          else sum_files("tree",flags,jobs,">",visit)
  print_num(n)
}
"""


# The Slop interface intentionally hides allocation identity. Observe the
# boundary here so a leak into the global arena cannot pass by printing
# the right answer. The first codec load occurs inside the traversal.
STORAGE = br"""
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include "runtime.h"
#include "system.h"
#include <stdatomic.h>
static atomic_uint parallel;

static size_t visit(const void *context, Bytes path, Bytes src) {
    (void)path;
    require(slop_out.active && !slop_out.snapshots, "old visitor storage");
    if (slop_workers_active) atomic_fetch_add(&parallel, 1);
    ByteVec v = sl_byte_vec();
    Bytes empty = sl_vec_bytes(v);
    require(empty.data && !empty.len && !slop_out.snapshots, "empty snapshot allocated");
    Bytes first = sl_unpack(src);
    Bytes inside = sl_unpack(first);
    if (first.data != src.data) require(slop_out.snapshots, "missing decode storage");
    sl_vec_extend(&v, inside);
    Bytes saved = sl_view_bytes(sl_vec_view(v));
    sl_vec_push(&v, '!');
    Bytes more = sl_vec_bytes(v);
    sl_vec_clear(&v);
    sl_vec_push(&v, '?');
    slop_drop_vec(&v);
    Bytes last = sl_unpack(src);
    require(slop_out.snapshots && equal(first, last) && equal(inside, *(const Bytes *)context),
            "lost earlier decode");
    require(equal(saved, inside) && more.len == 4 && more.data[3] == '!' &&
            equal(slice(more, 0, 3), saved), "lost vector snapshot");
    sl_print_bytes(saved);
    return 1;
}

int main(void) {
    Bytes root = {(const uint8_t *)"tree", 4};
    Bytes path = {(const uint8_t *)"tree/0/0", 8};
    Bytes expected = {(const uint8_t *)"a\0b", 3};
    slop_output_begin();
    slop_output_end();
    require(!slop_out.snapshots && !slop_out.data, "empty visit allocated");
    size_t count = slop_sum_files(root, 0, 8, &expected, visit);
    require(count == 128 && atomic_load(&parallel), "missing parallel visit");
    require(slop_sum_files(root, PT_SORT, 8, &expected, visit) == count, "sorted visit");
    require(!slop_out.snapshots && !slop_root_arena.blocks, "escaped visitor storage");

    slop_scratch_enter();
    Bytes file = sl_read_file(path);
    Bytes saved = sl_unpack(sl_unpack(file));
    ByteVec v = sl_byte_vec();
    sl_vec_extend(&v, saved);
    Bytes copy = sl_vec_bytes(v);
    slop_drop_vec(&v);
    SlByteBlock *block = slop_current_arena->blocks;
    require(block && !slop_out.snapshots, "missing scratch allocation");
    size_t used = block->used;
    require(slop_sum_files(root, PT_SORT, 1, &expected, visit) == count, "serial visit");
    require(slop_sum_files(path, 0, 8, &expected, visit) == 1, "explicit file visit");
    require(!slop_out.active && !slop_out.snapshots && block == slop_current_arena->blocks &&
            block->used == used && equal(copy, expected) && equal(saved, expected),
            "changed parent storage");
    slop_scratch_leave();
    require(!slop_root_arena.blocks, "changed root storage");
    require(sl_stdout_bytes() == (3 * count + 1) * expected.len, "wrong output count");
    return 0;
}
"""


class UnpackWorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.apps = []
        for i, command in enumerate(COMPILERS):
            app = base / f"fold{i}"
            build(app, subprocess.check_output(command, input=FOLD, cwd=base, timeout=15))
            cls.apps.append(app)

    def setUp(self):
        self.tree = Path(self.enterContext(tempfile.TemporaryDirectory())) / "tree"
        self.tree.mkdir()

    def run_fold(self, app, jobs=1, flags=0, mode="plain", error=False):
        got = subprocess.run([app, str(jobs), str(flags), mode], cwd=self.tree.parent,
                             capture_output=True, timeout=15)
        # Parallel first use can report either or both missing libraries.
        errors = set(got.stderr.splitlines())
        if got.returncode == 2 and errors and errors <= {
            b"Slop runtime error: gzip decoder unavailable",
            b"Slop runtime error: zstd decoder unavailable",
        }:
            self.skipTest(" / ".join(sorted(e.decode() for e in errors)))
        self.assertEqual(got.returncode, 2 if error else 0, got.stderr)
        if error:
            self.assertIn(b"Slop runtime error:", got.stderr)
            self.assertFalse(got.stdout)
        else:
            self.assertEqual(got.stderr, b"")
        return got.stdout

    def test_raw_bytes_and_empty_files(self):
        (self.tree / "a").write_bytes(b"\xff\0x")
        (self.tree / "b").touch()
        for app in self.apps:
            self.assertEqual(self.run_fold(app, 4, 32), b">\xff\0x\n>\n3\n")

    def nested_files(self, payload, compressed=True):
        expected = {}
        for i in range(128):
            file = self.tree / str(i % 16) / str(i)
            file.parent.mkdir(exist_ok=True)
            raw = payload(i)
            member = raw
            if compressed:
                member = zstd(gzip.compress(raw)) if i % 2 else gzip.compress(zstd(raw))
            file.write_bytes(member)
            expected[file] = raw
        return expected

    def test_parallel_nested_codecs_and_output_groups(self):
        expected = self.nested_files(lambda i: f"v{i}".encode() + b"\0\xff")
        rows = [b">" + expected[path] + b"\n" for path in sorted(expected)]
        total = str(sum(map(len, expected.values()))).encode() + b"\n"
        for app in self.apps:
            self.assertEqual(self.run_fold(app, 8, 32), b"".join(rows) + total)
            self.assertEqual(self.run_fold(app, 4, 32, "joined"), b"|".join(rows) + total)
            self.assertCountEqual(self.run_fold(app, 8, 0, "limited").splitlines(keepends=True),
                                  [*rows, total])

    def check_storage(self):
        probe = self.tree.parent / "storage"
        build(probe, STORAGE)
        output = subprocess.check_output([probe], cwd=probe.parent, timeout=15)
        self.assertEqual(output, b"a\0b" * (128 * 3 + 1))

    def test_vector_storage_without_decoders(self):
        self.nested_files(lambda i: b"a\0b", compressed=False)
        self.check_storage()

    def test_storage_released_between_callbacks(self):
        self.nested_files(lambda i: b"a\0b")
        self.run_fold(self.apps[0])  # Check target library availability in a separate process.
        self.check_storage()

    def test_filter_skips_bad_stream_before_visiting(self):
        for i in range(16):
            sub = self.tree / f"part-{i:02}"
            sub.mkdir()
            (sub / "data").write_bytes(gzip.compress(bytes([65 + i])))
            (sub / "skip").write_bytes(b"\x1f\x8b")
        expected = b"|".join(b">" + bytes([65 + i]) + b"\n" for i in range(16)) + b"16\n"
        for app in self.apps:
            self.assertEqual(self.run_fold(app, 8, 32, "filter"), expected)
            self.run_fold(app, 8, 32, error=True)

    def test_concatenation_limits_and_corruption(self):
        item = self.tree / "item"
        for name, encode, n in (("gzip", gzip.compress, 65536), ("zstd", zstd, 128)):
            with self.subTest(codec=name):
                chunk = encode(b"x" * n)
                exact = chunk * (131072 // n)
                for app in self.apps:
                    item.write_bytes(encode(b""))
                    self.assertEqual(self.run_fold(app), b">\n0\n")
                    item.write_bytes(exact)
                    self.assertEqual(self.run_fold(app), b">" + b"x" * 131072 + b"\n131072\n")
                    for bad in (chunk[:-1], exact + encode(b"y"), encode(chunk[:-1])):
                        item.write_bytes(bad)
                        self.run_fold(app, error=True)

    def test_unrelated_allocations_and_scratch_stay_out_of_workers(self):
        for command in COMPILERS:
            for extra in (b"let x = buffer()", b'let x = join_bytes(src,"x")', b"scratch {}"):
                code = FOLD.replace(b"= unpack(src)", b"= {\n" + extra + b"\nunpack(src)\n}")
                failed = subprocess.run(command, input=code, capture_output=True, timeout=10)
                self.assertEqual((failed.returncode, failed.stdout), (1, b""))
                self.assertIn(b"visitor", failed.stderr)
            failed = subprocess.run(command, input=FOLD.replace(b"!{alloc} =", b"!{} ="),
                                    capture_output=True, timeout=10)
            self.assertEqual(failed.returncode, 1)
            self.assertIn(b"missing effect", failed.stderr)
