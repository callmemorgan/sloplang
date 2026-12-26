"""Size-bounded parallel file snapshots, including deterministic file races."""

import errno
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from bootstrap.test_file_input import ROOT, build_c


DUMP = """
fn main()->Unit = {
  let path = arg(0)
  let flags = parse_num(arg(1))
  let jobs = parse_num(arg(2))
  let t = if arg(3)=="all" then scan_tree(path,flags,jobs)
          else scan_tree_limited(path,flags,jobs,parse_num(arg(3)))
  for i in 0..tree_len(t) {
    print_bytes(tree_path(t,i))
    write_byte(9)
    print_bytes(tree_path(t,tree_parent(t,i)))
    write_byte(9)
    write_num(tree_kind(t,i))
    write_byte(9)
    write_num(tree_error(t,i))
    write_byte(9)
    write_num(tree_size(t,i))
    write_byte(9)
    print_line(tree_bytes(t,i))
  }
}
"""

FOLD = """
fn visit(c:Bytes,path data:Bytes)->usize = {
  if data!=c then {
    print_bytes(path)
    write_byte(9)
    print_line(data)
    print_bytes(path)
    write_byte(9)
    print_num(data.len)
  } else ()
  data.len+1
}
fn main()->Unit = {
  let flags = parse_num(arg(0))
  let jobs = parse_num(arg(1))
  let limit = arg(2)
  for i in 3..argc() {
    let total = if limit=="all" then sum_files(arg(i),flags,jobs,"quiet",visit)
                else sum_files_limited(arg(i),flags,jobs,parse_num(limit),"quiet",visit)
    if total==usize_max() then print_line("error") else print_num(total)
  }
}
"""


class LimitedChecks:
    @classmethod
    def setUpClass(cls):
        cls.exe = Path(cls.enterClassContext(tempfile.TemporaryDirectory())) / "scan"
        cls.fold = cls.exe.with_name("fold")
        for exe, source in [(cls.exe, DUMP), (cls.fold, FOLD)]:
            code = subprocess.check_output(cls.compiler, input=source.encode(), cwd=exe.parent, timeout=10)
            build_c(exe, code)

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.tree = self.work / "tree"
        self.tree.mkdir()

    def scan(self, path, flags, jobs, limit):
        result = subprocess.run([self.exe, path, str(flags), str(jobs), str(limit)],
                                cwd=self.work, capture_output=True, timeout=10)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        items = {}
        for line in result.stdout.split(b"\n")[:-1]:
            name, parent, kind, error, size, data = line.split(b"\t", 5)
            self.assertTrue(parent == name or parent in items)
            self.assertNotIn(name, items)
            items[name] = (parent, int(kind), int(error), int(size), data)
        if flags & 32:
            self.assertEqual(list(items), sorted(items, key=lambda p: p.split(b"/")))
        return items

    def test_parallel_size_boundary_preserves_rows_and_metadata(self):
        # More than one batch even in the same directory.
        (self.tree / "sub").mkdir()
        for i in range(96):
            (self.tree / f"item-{i}").write_bytes(b"X" * (i % 7))
        (self.tree / "sub" / "bytes").write_bytes(b"a\0\xffb")
        (self.tree / "link").symlink_to("sub/bytes")
        ordinary = self.scan("tree", 4+8, 1, "all")
        self.assertEqual(len(ordinary), 100)
        for limit in (0, 4, 6):
            expected = {name: (*row[:4], row[4] if row[3] <= limit else b"")
                        for name, row in ordinary.items()}
            for flags, jobs in [(8, 1), (4+8, 8), (4+8+32, 8)]:
                with self.subTest(limit=limit, flags=flags, jobs=jobs):
                    self.assertEqual(self.scan("tree", flags, jobs, limit), expected)
        self.assertEqual(self.scan("tree", 4, 8, 4), self.scan("tree", 4, 8, "all"))

    def test_explicit_root_is_exempt(self):
        (self.tree / "a").write_bytes(b"larger")
        (self.tree / "b").symlink_to("a")
        for path in ("tree/a", "tree/b"):
            self.assertEqual(self.scan(path, 128+8, 4, 0)[os.fsencode(path)][1:],
                             (1, 0, 6, b"larger"))
        self.assertEqual(self.scan("tree", 512+8, 4, 4)[b"tree/b"][1:], (1, 0, 6, b""))

    @unittest.skipUnless(os.geteuid(), "root can search any directory")
    def test_unsearchable_root_lists_like_a_child(self):
        path = self.tree / "sub"
        path.mkdir()
        for i in range(300):
            (path / str(i)).touch()
        self.addCleanup(path.chmod, 0o755)
        path.chmod(0o444)
        for flags, jobs in [(0, 1), (32, 8), (4, 8), (8, 8)]:
            with self.subTest(flags=flags, jobs=jobs):
                child = self.scan("tree", flags, jobs, "all")
                del child[b"tree"]
                root = self.scan("tree/sub", flags, jobs, "all")
                self.assertEqual({n: row[1:] for n, row in root.items()}, {n: row[1:] for n, row in child.items()})
                self.assertEqual(len(root), 301)
                # Names need no search permission. Contents and metadata do.
                self.assertEqual(root[b"tree/sub/7"][1:3],
                                 (0, errno.EACCES) if flags & (4+8) else (1, 0))

    @unittest.skipUnless(os.access("/proc/sys/kernel/pid_max", os.R_OK), "needs Linux procfs")
    def test_files_that_report_no_size_are_read_in_full(self):
        # An integer sysctl answers only a read at offset zero.
        sysctl = Path("/proc/sys/kernel/pid_max")
        argv = ["sh", "-c", "echo; read line", "x" * 9000]
        child = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(child.communicate)
        child.stdout.read(1)
        link = self.tree / "value"
        for target, data in [(sysctl, sysctl.read_bytes()),
                             (f"/proc/{child.pid}/cmdline", "\0".join([*argv, ""]).encode())]:
            link.unlink(missing_ok=True)
            link.symlink_to(target)
            for limit in ("all", len(data), len(data) - 1, 0):
                with self.subTest(target=target, limit=limit):
                    kept = limit == "all" or len(data) <= limit
                    groups = b"tree/value\t%b\ntree/value\t%d\n%d\n" % (data, len(data), len(data) + 1)
                    self.assertEqual(self.run_fold(512, 1, limit, "tree"), groups if kept else b"0\n")
                    out = subprocess.run([self.exe, "tree", str(512+8), "1", str(limit)], cwd=self.work,
                                         capture_output=True, timeout=10, check=True).stdout
                    head, content = out.split(b"\n", 1)[1].rsplit(b"\t", 1)
                    self.assertEqual(content, (data if kept else b"") + b"\n")
                    *names, size = head.split(b"\t")
                    self.assertEqual(names, [b"tree/value", b"tree", b"1", b"0"])
                    if limit != "all":
                        self.assertEqual(int(size) > limit, not kept)

    def run_fold(self, flags, jobs, limit, *roots):
        result = subprocess.run([self.fold, str(flags), str(jobs), str(limit), *roots],
                                cwd=self.work, capture_output=True, timeout=10)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        return result.stdout

    def test_folds_keep_groups_and_sort_only_when_requested(self):
        files = {f"tree/item-{i}".encode(): b"x" * (i % 7) for i in range(101)}
        files.update({b"tree/sub/a": b"quiet", b"tree/sub/B": b"hi", b"tree/sub-z": b"!",
                      b"tree/Z": b"z" * 75000, ("tree/漢".encode() if sys.platform == "darwin" else b"tree/\xff"): b"a\0\xfe", b"tree/A": b""})
        (self.tree / "sub").mkdir()
        for name, data in files.items():
            (self.work / os.fsdecode(name)).write_bytes(data)
        for limit in ("all", 0, 5):
            active = [(name, data) for name, data in sorted(files.items(), key=lambda f: f[0].split(b"/"))
                      if limit == "all" or len(data) <= limit]
            pairs = [(p + b"\t" + d, p + b"\t" + str(len(d)).encode())
                     for p, d in active if d != b"quiet"]
            total = sum(len(d) + 1 for _, d in active)
            for flags in (0, 32):
                for jobs in (1, 8):
                    with self.subTest(flags=flags, jobs=jobs, limit=limit):
                        out = self.run_fold(flags, jobs, limit, "tree").split(b"\n")
                        self.assertEqual(out[-2:], [str(total).encode(), b""])
                        self.assertEqual(len(out), 2 * len(pairs) + 2)
                        actual = list(zip(out[:-2:2], out[1:-2:2]))
                        if flags & 32:
                            self.assertEqual(actual, pairs)
                        else:
                            self.assertCountEqual(actual, pairs)

    def test_failed_folds_flush_good_siblings_then_start_clean(self):
        (self.tree / "good").write_bytes(b"ok")
        (self.tree / "bad").symlink_to("missing")
        (self.tree / "empty").mkdir()
        (self.tree / "sub").mkdir()
        (self.tree / "sub" / "quiet").write_bytes(b"quiet")
        group = b"tree/good\tok\ntree/good\t2\n"
        for flags in (512, 512+32):
            for jobs in (1, 8):
                for limit in ("all", 0, 5):
                    with self.subTest(flags=flags, jobs=jobs, limit=limit):
                        out = self.run_fold(flags, jobs, limit, "tree", "missing", "tree/good",
                                            "tree/empty", "tree/sub", "tree")
                        failed = (group if limit else b"") + b"error\n"
                        self.assertEqual(out, failed + b"error\n" + group + b"3\n0\n" +
                                         (b"6\n" if limit else b"0\n") + failed)

    def test_types_and_effects(self):
        scan = 'fn list()->PathTree !{fs,alloc,parallel} = scan_tree_limited(".",8,1,4)'
        fold = ('fn visit(c:usize,p d:Bytes)->usize = { print_line(p)\n c }\n'
                'fn total()->usize !{fs,alloc,parallel,io} = sum_files_limited(".",8,1,4,0,visit)')
        bad = [fold.replace(",io", ""), fold.replace("print_line", "err_line"),
               fold.replace("4,0,visit", "4,true,visit"), fold.replace("4,0,visit", "4,0,1")]
        for good in (scan, fold):
            bad.extend([good.replace("8,1,4", "8,1"), good.replace("8,1,4", "8,1,true"),
                        good.replace("fs,", ""), good.replace("alloc,", ""), good.replace(",parallel", "")])
        for decl in (scan, fold, *bad):
            with self.subTest(decl=decl):
                result = subprocess.run(self.compiler, input=(decl + "\nfn main()->Unit = ()").encode(),
                                        cwd=self.work, capture_output=True, timeout=10)
                if decl in (scan, fold):
                    self.assertEqual(result.returncode, 0, result.stderr)
                else:
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertIn(b"compile", result.stderr)
                    self.assertFalse(result.stdout)


class PythonLimitedTests(LimitedChecks, unittest.TestCase):
    compiler = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]


class NativeLimitedTests(LimitedChecks, unittest.TestCase):
    compiler = [ROOT / "build/slopc"]

    def test_wasi_rejects_limited_operations(self):
        # Test each primitive alone so an earlier capability failure cannot mask it.
        for source in (b'fn main()->Unit = { let t = scan_tree_limited(".",8,1,4) }',
                       b'fn visit(c:usize,p d:Bytes)->usize = c\n'
                       b'fn main()->usize = sum_files_limited(".",32,1,4,0,visit)'):
            with self.subTest(source=source):
                result = subprocess.run([*self.compiler, "--target", "wasm32-wasi"],
                                        input=source, cwd=self.work, capture_output=True, timeout=10)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertFalse(result.stdout)
                self.assertIn(b"unavailable on wasm32-wasi", result.stderr)

    @unittest.skipUnless(os.access("/proc/self/cmdline", os.R_OK), "needs Linux procfs")
    def test_a_generated_file_past_the_cap_is_an_error(self):
        # A lower cap stands in for the usual 64 MiB.
        code = subprocess.check_output(self.compiler, input=DUMP.encode(), cwd=self.work, timeout=10)
        self.exe = self.work / "capped"
        build_c(self.exe, b"#define PT_GENERATED 8192\n" + code)
        child = subprocess.Popen(["sh", "-c", "echo; read line", "x" * 9000],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(child.communicate)
        child.stdout.read(1)
        (self.tree / "endless").symlink_to(f"/proc/{child.pid}/cmdline")
        (self.tree / "large").write_bytes(b"y" * 20000)
        large = (b"tree", 1, 0, 20000, b"y" * 20000)
        for limit in ("all", 20000, 8191):
            with self.subTest(limit=limit):
                rows = self.scan("tree", 512+8+4, 1, limit)
                self.assertEqual(rows[b"tree/large"], large if limit != 8191 else (*large[:4], b""))
                kind, error, *_, data = rows[b"tree/endless"][1:]
                self.assertEqual((kind, error, data), (1, 0, b"") if limit == 8191 else (0, errno.EFBIG, b""))

    def test_oversized_sparse_file_and_descriptor_races(self):
        # Interpose inside this one C translation unit. Do not depend on
        # scheduler timing or require LD_PRELOAD on static builds.
        exe = self.work / "races"
        build_c(exe, RACES)
        for action in ("skip", "before", "during", "within", "symlink", "follow", "replace"):
            for method in ("snapshot", "fold"):
                with self.subTest(action=action, method=method):
                    victim = self.tree / "item"
                    victim.unlink(missing_ok=True)
                    victim.write_bytes(b"ok")
                    (self.work / "other").write_bytes(b"data")
                    if action == "skip":
                        with victim.open("r+b") as f:
                            f.truncate(1 << 30)
                    result = subprocess.run([exe, action, method], cwd=self.work,
                                            capture_output=True, timeout=10)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    expected = b"ok\0\0" if method == "fold" and action == "within" else b""
                    self.assertEqual(result.stdout, expected)


RACES = br"""
#define _GNU_SOURCE
#define _FILE_OFFSET_BITS 64
#include "runtime.h"
#undef NDEBUG
#include <assert.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

static const char *action;
static int opened, target = -1;
static size_t requested;
static const off_t huge = (off_t)1 << 30;

static int intercept_open(int fd, const char *name, int flags) {
    if (strcmp(name, "item")) return openat(fd, name, flags);
    ++opened;
    assert(strcmp(action, "skip"));
    if (!strcmp(action, "before")) assert(!truncate("tree/item", huge));
    if (!strcmp(action, "symlink") || !strcmp(action, "follow")) {
        assert(!unlink("tree/item"));
        assert(!symlink("../other", "tree/item"));
    }
    if (!strcmp(action, "replace")) assert(!rename("other", "tree/item"));
    return target = openat(fd, name, flags);
}

static ssize_t intercept_read(int fd, void *data, size_t n) {
    if (fd == target) {
        assert(!strcmp(action, "during") || !strcmp(action, "within"));
        if (!requested) assert(!truncate("tree/item", !strcmp(action, "within") ? 4 : huge));
        requested += n;
        assert(requested <= 5);
    }
    return read(fd, data, n);
}

#undef openat
#define openat intercept_open
#define read intercept_read
#include "path_tree.h"

static size_t visitor(const void *ctx, Bytes path, Bytes data) {
    assert(!ctx && path.len == 9 && !strcmp(action, "within"));
    assert(data.len == 4 && !memcmp(data.data, "ok\0\0", 4));
    sl_print_bytes(data);
    return 1;
}

int main(int argc, char **argv) {
    assert(argc == 3);
    action = argv[1];
    unsigned flags = PT_STAT|PT_READ;
    if (!strcmp(action, "follow")) flags |= PT_FOLLOW;
    Bytes root = {(const uint8_t *)"tree", 4};
    bool replaced = !strcmp(action, "replace") || !strcmp(action, "symlink") || !strcmp(action, "follow");
    if (!strcmp(argv[2], "fold")) {
        size_t n = slop_sum_files_limited(root, flags | PT_SORT, 1, 4, NULL, visitor);
        assert(n == (replaced ? SIZE_MAX : (size_t)!strcmp(action, "within")));
        assert(!slop_out.data && !slop_out.len && !slop_out.active);
        return 0;
    }
    PathTree t = sl_scan_tree_limited(root, flags, 1, 4);
    assert(sl_tree_len(t) == 2);
    assert(opened == (strcmp(action, "skip") != 0));
    Bytes bytes = sl_tree_bytes(t,1);
    if (!strcmp(action, "within")) {
        assert(sl_tree_size(t,1) == 4 && bytes.len == 4 && !memcmp(bytes.data, "ok\0\0", 4));
        return 0;
    }
    assert(!bytes.len);
    assert((requested != 0) == (!strcmp(action, "during")));
    if (replaced) {
        assert(sl_tree_kind(t,1) == PT_ERROR && sl_tree_error(t,1));
    } else {
        assert(sl_tree_kind(t,1) == PT_FILE && !sl_tree_error(t,1));
        assert(sl_tree_size(t,1) == (size_t)huge);
    }
}
"""
