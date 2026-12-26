"""Filtered directory snapshots, including uncertain and changing entry kinds."""

import errno
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from bootstrap.test_file_input import ROOT, build_c


DUMP = """
type Choice = {prefix:Bytes,skip:Bytes}
fn accept(c:Choice,name:Bytes,kind:usize)->Bool !{} =
  if kind==2 then name!=c.skip else starts_with(name,0,c.prefix)
fn main()->Unit = {
  let root = arg(0)
  let flags = parse_num(arg(1))
  let jobs = parse_num(arg(2))
  let t = if arg(3)=="all" then scan_tree(root,flags,jobs)
          else scan_tree_if(root,flags,jobs,Choice(arg(3),arg(4)),accept)
  for i in 0..tree_len(t) {
    print_bytes(tree_path(t,i))
    write_byte(9)
    print_bytes(tree_path(t,tree_parent(t,i)))
    write_byte(9)
    write_num(tree_kind(t,i))
    write_byte(9)
    write_num(tree_error(t,i))
    write_byte(9)
    write_num(if tree_empty(t,i) then 1 else 0)
    write_byte(9)
    write_num(tree_size(t,i))
    write_byte(9)
    print_line(tree_bytes(t,i))
  }
}
"""

BASIC = """fn accept(c:usize,name:Bytes,k:usize)->Bool !{} = k==c
fn scan()->PathTree !{fs,alloc,parallel} = scan_tree_if(".",4,2,1,accept)
fn main()->Unit = ()
"""

WALK = """fn accept(skip name:Bytes,kind:usize)->Bool !{} = kind!=1 || !starts_with(name,0,skip)
fn visit(skip path data:Bytes)->usize !{} = 1
fn main()->Unit = {
  let n = walk_files("tree",512,2,usize_max(),"",arg(0),accept,visit)
  if n==usize_max() then print_line("failed") else print_num(n)
}
"""


class ScanIfChecks:
    @classmethod
    def setUpClass(cls):
        cls.exe = Path(cls.enterClassContext(tempfile.TemporaryDirectory())) / "scan"
        code = subprocess.check_output(cls.compiler, input=DUMP.encode(), cwd=cls.exe.parent, timeout=10)
        build_c(cls.exe, code)

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.tree = self.work / "tree"
        self.tree.mkdir()

    def compile(self, source, *flags):
        return subprocess.run([*self.compiler, *flags], input=source.encode(), cwd=self.work,
                              capture_output=True, timeout=10)

    def reject(self, source, reason):
        result = self.compile(source)
        self.assertEqual((result.returncode, result.stdout), (1, b""), result.stderr)
        self.assertIn(reason, result.stderr)

    def scan(self, flags, jobs=1, prefix="ok", skip="skip", root="tree"):
        out = subprocess.run([self.exe, root, str(flags), str(jobs), prefix, skip],
                             cwd=self.work, capture_output=True, timeout=10)
        self.assertEqual((out.returncode, out.stderr), (0, b""))
        rows = {}
        for line in out.stdout.split(b"\n")[:-1]:
            path, parent, kind, error, empty, size, data = line.split(b"\t", 6)
            self.assertTrue(parent == path or parent in rows)
            self.assertNotIn(path, rows)
            rows[path] = parent, int(kind), int(error), int(empty), int(size), data
        if flags & 32:
            self.assertEqual(list(rows), sorted(rows))
        return rows

    def test_filter_before_prefetch_and_parallel_batches(self):
        for name in ("sub", "empty", "skip"):
            (self.tree / name).mkdir()
        (self.tree / "skip/ok").touch()
        (self.tree / "sub/drop").touch()
        (self.tree / "sub" / ("ok漢" if sys.platform == "darwin" else os.fsdecode(b"ok\xff"))).write_bytes(b"raw\x00")
        for i in range(80):
            (self.tree / f"ok{i}").write_bytes(b"x" * (i % 5))
            (self.tree / f"drop{i}").touch()
        for flags in (0, 4 + 8, 4 + 8 + 32, (2 << 16) + 4):
            all_rows = self.scan(flags, prefix="all")
            expected = {p: row for p, row in all_rows.items() if b"/skip" not in p
                        and (row[1] == 2 or p.rsplit(b"/", 1)[-1].startswith(b"ok"))}
            for jobs in (1, 8):
                with self.subTest(flags=flags, jobs=jobs):
                    self.assertEqual(self.scan(flags, jobs), expected)
                    self.assertEqual(self.scan(flags, jobs, "", ""), all_rows)

    def test_control_files_still_apply_and_empty_counts_rejected_children(self):
        (self.tree / ".git").mkdir()
        for source, target in ((".gitignore", "okgit"), (".ignore", "okignore"), (".fdignore", "okfd")):
            (self.tree / source).write_text(target + "\n")
            (self.tree / target).touch()
        (self.tree / "filtered").mkdir()
        (self.tree / "filtered/drop").touch()
        (self.tree / ".hidden").mkdir()
        (self.tree / ".hidden/ok").touch()
        for flags in (1 + 2 + 4 + 16, 2 + 4 + 16 + 1024):
            rows = self.scan(flags, 4)
            self.assertEqual(set(rows), {b"tree", b"tree/filtered"})
            self.assertEqual(rows[b"tree/filtered"][3], 0)

    def test_followed_links_use_target_kind_and_keep_errors(self):
        target = self.work / "outside"
        target.mkdir()
        (target / "ok").write_bytes(b"x")
        (self.tree / "alias").symlink_to("../outside")
        (self.tree / "skip").symlink_to("../outside")
        (self.tree / "broken").symlink_to("missing")
        (self.tree / "okbroken").symlink_to("missing")
        (self.tree / "cycle").symlink_to(".")
        (self.tree / "okself").symlink_to("okself")
        self.assertEqual(set(self.scan(0)), {b"tree", b"tree/okbroken", b"tree/okself"})
        for flags in (512, 512 + 4 + 8 + 32):
            rows = self.scan(flags, 4)
            self.assertEqual(rows[b"tree/alias"][1], 2)
            self.assertEqual(rows[b"tree/alias/ok"][1], 1)
            self.assertNotIn(b"tree/skip", rows)
            self.assertEqual(rows[b"tree/broken"][1:3], (0, errno.ENOENT))
            self.assertEqual(rows[b"tree/cycle"][1:3], (0, errno.ELOOP))
            kept = self.scan(flags + 8192, 4)
            self.assertNotIn(b"tree/broken", kept)
            self.assertEqual(kept[b"tree/okbroken"][1:3], (3, 0))
            # A loop is a failure, not a missing target.
            self.assertEqual(kept[b"tree/okself"][1:3], (0, errno.ELOOP))

    def test_a_file_walk_filters_links_that_lead_nowhere(self):
        exe = self.work / "walk"
        build_c(exe, self.compile(WALK).stdout)

        def walk(skip):
            out = subprocess.run([exe, skip], cwd=self.work, capture_output=True, timeout=10)
            self.assertEqual((out.returncode, out.stderr), (0, b""))
            return out.stdout
        (self.tree / "sub").mkdir()
        for name in ("a", "sub/b"):
            (self.tree / name).touch()
        for name, target in (("dead", "missing"), ("sub/deadlock", "deadlock")):
            (self.tree / name).symlink_to(target)
            self.assertEqual((walk("dead"), walk("deadl")), (b"2\n", b"failed\n"))
        # A loop leads to a directory, and those always report their failures.
        (self.tree / "dead").unlink()
        self.assertEqual(walk("deadl"), b"2\n")
        (self.tree / "deadloop").symlink_to(".")
        self.assertEqual(walk("dead"), b"failed\n")

    def test_explicit_roots_are_never_filtered(self):
        (self.tree / "drop").write_bytes(b"root")
        (self.tree / "skip").mkdir()
        (self.tree / "skip/ok").touch()
        for path in ("tree/drop", "tree/skip", "missing"):
            self.assertEqual(self.scan(4 + 8, root=path), self.scan(4 + 8, prefix="all", root=path))

    def test_callback_type_purity_and_context(self):
        result = self.compile(BASIC)
        self.assertEqual(result.returncode, 0, result.stderr)
        for old, new, reason in (
            ("4,2,1", "4,2", b"scan_tree_if expects five arguments"),
            ("4,2,1", "4,true,1", b"type mismatch"),
            ("1,accept", "true,accept", b"type mismatch"),
            ("1,accept", "1,1", b"named visitor"),
            ("Bool !{} = k==c", "usize !{} = k", b"predicate(T,Bytes,usize)->Bool"),
            ("k:usize)->Bool !{} = k==c", "k:Bytes)->Bool = true", b"predicate(T,Bytes,usize)->Bool"),
            ("fs,", "", b"missing effect fs"),
            ("alloc,", "", b"missing effect alloc"),
            (",parallel", "", b"missing effect parallel"),
        ):
            with self.subTest(old=old, new=new):
                self.reject(BASIC.replace(old, new), reason)

    def test_indirect_predicate_effects(self):
        source = """fn accept(c:usize,name:Bytes,k:usize)->Bool = relay()
fn relay()->Bool = if false then noisy() else true
fn noisy()->Bool = { ACTION
  true }
fn main()->Unit = { let t = scan_tree_if(".",4,2,1,accept) }
"""
        for action in ('print_line("oops")', "let x = unix_seconds()", "let b = buffer()",
                       'let x = glob_test("*","a",false)'):
            with self.subTest(action=action):
                self.reject(source.replace("ACTION", action), b"visitor")
        self.reject(source.replace("ACTION", "()").replace("noisy()->Bool", "noisy()->Bool !{io}"),
                    b"pure visitor")

    def test_nested_context_must_be_shareable(self):
        for typ, value in (("Words", "words(1)"), ("Buffer", "buffer()"), ("Strings", "strings()")):
            with self.subTest(typ=typ):
                self.reject(f"""type Outer = {{value:Inner}}
type Inner = Some({typ}) | Empty
fn accept(c:Outer,name:Bytes,k:usize)->Bool = true
fn main()->Unit = {{ let t = scan_tree_if(".",4,2,Outer(Some({value})),accept) }}
""", b"mutable")


class NativeScanIfTests(ScanIfChecks, unittest.TestCase):
    compiler = [ROOT / "build/slopc"]

    def test_json_argument_and_effect_locations(self):
        for source, token, expected in (
            (BASIC.replace("1,accept", "true,accept"), b"true",
             dict(code="argument_type", callee="scan_tree_if", argument=4, expected="usize", actual="Bool")),
            (BASIC.replace("alloc,", ""), b"scan_tree_if",
             dict(code="missing_effect", expected="alloc", callee="scan_tree_if", via=["scan", "scan_tree_if"])),
            (BASIC.replace("k==c", "relay()") +
             'fn relay()->Bool = noisy()\nfn noisy()->Bool = { print_line("oops")\n true }',
             b"relay", dict(code="missing_effect", expected="io", callee="relay",
                            via=["accept", "relay", "noisy", "print_line"])),
        ):
            with self.subTest(token=token):
                result = self.compile(source, "--json")
                self.assertEqual((result.returncode, result.stdout), (1, b""))
                error = json.loads(result.stderr)
                start = source.encode().index(token)
                self.assertEqual((error["start"], error["end"]), (start, start + len(token)))
                self.assertEqual({key: error[key] for key in expected}, expected)

    def test_wasi_rejects_scan_tree_if(self):
        result = subprocess.run([*self.compiler, "--target", "wasm32-wasi"],
                                input=b'fn keep(c:usize,p:Bytes,k:usize)->Bool = true\n'
                                      b'fn main()->Unit = { let t = scan_tree_if(".",0,1,0,keep) }',
                                cwd=self.work, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse(result.stdout)
        self.assertIn(b"unavailable on wasm32-wasi", result.stderr)


class PythonScanIfTests(ScanIfChecks, unittest.TestCase):
    compiler = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]


class ScanIfRuntimeTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform.startswith("linux"), "uses Linux d_type")
    def test_known_unknown_changed_and_failed_entries(self):
        # Force the readdir path to simulate stale and missing type hints
        # without depending on filesystem behavior or scheduler timing.
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        tree = work / "tree"
        tree.mkdir()
        (tree / "changed").mkdir()
        (tree / "changed/child").touch()
        for name in ("skip", "late", "error", "kept"):
            (tree / name).touch()
        exe = work / "check"
        build_c(exe, br"""
#define _GNU_SOURCE
#define _FILE_OFFSET_BITS 64
#undef NDEBUG
#include "runtime.h"
#include <assert.h>
#include <dirent.h>
#include <errno.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#undef SYS_getdents64
static struct dirent *entries(DIR *dir) {
    struct dirent *d = readdir(dir);
    if (!d) return NULL;
    static struct dirent copy;
    assert(strlen(d->d_name) < sizeof copy.d_name);
    const char *name = strcpy(copy.d_name, d->d_name);
    copy.d_type = !strcmp(name, "late") || !strcmp(name, "error") ? DT_UNKNOWN : DT_REG;
    return &copy;
}
static int checked_stat(int fd, const char *name, struct stat *st, int flags) {
    assert(strcmp(name, "skip") && strcmp(name, "child"));
    if (!strcmp(name, "error")) { errno = EACCES; return -1; }
    return fstatat(fd, name, st, flags);
}
#undef readdir
#undef fstatat
#define readdir entries
#define fstatat checked_stat
#include "path_tree.h"
#define B(s) ((Bytes){(const uint8_t *)(s), sizeof(s) - 1})
static int changed, late;
static bool accept(const void *ctx, Bytes name, size_t kind) {
    assert(kind && ctx == &changed);
    if (equal(name, B("changed"))) {
        ++changed;
        return kind == PT_FILE;
    }
    assert(kind == PT_FILE);
    if (equal(name, B("late"))) ++late;
    else assert(equal(name, B("skip")) || equal(name, B("kept")));
    return equal(name, B("kept"));
}
int main(void) {
    PathTree t = slop_scan_tree_if(B("tree"), PT_STAT | PT_SORT, 1, &changed, accept);
    assert(changed == 2 && late == 1);
    assert(sl_tree_len(t) == 3 && !sl_tree_empty(t, 0));
    assert(equal(sl_tree_name(t, 1), B("error")) && sl_tree_error(t, 1) == EACCES);
    assert(equal(sl_tree_name(t, 2), B("kept")) && sl_tree_kind(t, 2) == PT_FILE);
}
""")
        subprocess.run([exe], cwd=work, check=True, timeout=10)


if __name__ == "__main__":
    unittest.main()
