"""Exercise the prefix predicate and final visitor through both compilers."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from bootstrap.test_compiler import SCANNER
from bootstrap.test_file_input import ROOT, build_c


LIMIT = 65536
HEAD = bytes(range(256)) * 256
SORT, HIDE, IGNORE, FOLLOW = 32, 1, 2, 512

WORKER = """
pub type Policy = {wanted:Bytes,extra:usize,mode:Bytes}

// The subtraction traps if an empty, short or exactly full file is probed.
pub fn enough(self:Policy,prefix:Bytes,size:usize)->Bool !{} =
  size-65537==self.extra && prefix==self.wanted

pub fn visit(self:Policy,path data:Bytes)->usize !{io} = {
  if self.mode=="max" then { return usize_max() } else ()
  if self.mode=="near" then { return usize_max()-1 } else ()
  print_bytes(path)
  write_byte(9)
  print_num(data.len)
  print_bytes(data)
  data.len+1
}
"""

MAIN = """
use worker.{Policy,enough,visit}

fn main(in wanted:[u8])->Unit !{args,io,fs,alloc,parallel} = {
  let policy = Policy(wanted,parse_num(arg(3)),arg(4))
  let n = probe_files(arg(0),parse_num(arg(1)),parse_num(arg(2)),policy,enough,visit)
  if n==usize_max() then print_line("failed") else print_num(n)
}
"""

# Interpose only in this test program. Fault runs use one explicit file
# with one worker. They force short reads and fail before or after the prefix.
READ_HOOK = br"""
#include <errno.h>
#include <unistd.h>
static ssize_t probe_test_read(int fd, void *data, size_t count) {
    const char *mode = getenv("PROBE_TEST_READ");
    if (!mode || fd <= 2) return read(fd, data, count);
    static size_t consumed;
    if ((*mode == 'e' && consumed == 65536) || (*mode == 'b' && consumed == 0)) {
        errno = EIO;
        return -1;
    }
    if (count > 4093) count = 4093;
    if (consumed < 65536 && count > 65536 - consumed) count = 65536 - consumed;
    ssize_t n = read(fd, data, count);
    if (n > 0) consumed += (size_t)n;
    return n;
}
#define read probe_test_read
"""

SIMPLE = """
fn enough(c:usize,p:Bytes,n:usize)->Bool = true
fn visit(c:usize,path data:Bytes)->usize = 1
fn main()->usize = probe_files(".",0,1,0,enough,visit)
"""


def output(files, *, failed=False):
    rows = bytearray()
    total = 0
    for path, data in sorted(files.items()):
        rows.extend(os.fsencode(path) + f"\t{len(data)}\n".encode() + data)
        total += len(data) + 1
    return bytes(rows) + (b"failed\n" if failed else f"{total}\n".encode())


class ProbeChecks:
    @classmethod
    def setUpClass(cls):
        folder = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        (folder / "worker.slop").write_text(WORKER)
        (folder / "main.slop").write_text(MAIN)
        code = subprocess.check_output([*cls.compiler, "--file", "main.slop"], cwd=folder, timeout=10)
        header = b'#include "system.h"'
        if code.count(header) != 1:
            raise AssertionError("expected one runtime include for the read hook")
        cls.exe = folder / "probe"
        build_c(cls.exe, code.replace(header, READ_HOOK + header))

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def put(self, name, data):
        path = self.work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def run_probe(self, path="tree", *, wanted=HEAD, size=LIMIT + 1, flags=SORT, jobs=4,
                  mode="show", fault=None, overflow=False):
        result = subprocess.run([self.exe, path, str(flags), str(jobs), str(size - LIMIT - 1), mode],
                                input=wanted, cwd=self.work, capture_output=True, timeout=10,
                                env={"PROBE_TEST_READ": fault} if fault else {})
        self.assertEqual(result.returncode, 2 if overflow else 0, result.stderr)
        if overflow:
            self.assertIn(b"overflow", result.stderr)
        else:
            self.assertEqual(result.stderr, b"")
        return result.stdout

    def test_boundary_prefix_bytes_and_stat_size_in_sorted_groups(self):
        files = {
            "tree/Z-empty": b"", "tree/small": HEAD[:-1], "tree/sub/exact": HEAD,
            "tree/sub/accepted": HEAD + b"\0", "tree/other-size": HEAD + b"\xff\0",
            "tree/other-prefix": HEAD[:-1] + b"\0!", "tree/long": HEAD * 5 + b"end",
        }
        # Give the root enough entries to distribute reads across workers.
        files.update({f"tree/item-{i}": bytes([i]) * i for i in range(12)})
        for name, data in files.items():
            self.put(name, data)
        expected = output({**files, "tree/sub/accepted": HEAD})
        for jobs in (1, 4):
            with self.subTest(jobs=jobs):
                self.assertEqual(self.run_probe(jobs=jobs), expected)
        self.assertEqual(self.run_probe(size=len(files["tree/long"])), output({**files, "tree/long": HEAD}))

    def test_accepted_probe_skips_tail_rejected_probe_resumes_or_fails(self):
        data = HEAD * 3 + b"\xff\0tail"
        self.put("file", data)
        options = {"size": len(data), "jobs": 1, "flags": 0}
        self.assertEqual(self.run_probe("file", **options, fault="before"), b"failed\n")
        self.assertEqual(self.run_probe("file", **options, fault="error"), output({"file": HEAD}))
        self.assertEqual(self.run_probe("file", **options, wanted=b"", fault="short"), output({"file": data}))
        self.assertEqual(self.run_probe("file", **options, wanted=b"", fault="error"), b"failed\n")

    def test_ignore_rules_are_read_in_full(self):
        # The predicate would accept these bytes if the control file were probed.
        prefix = b"# watch\n" * (LIMIT // 8)
        rules = prefix + b"secret\n"
        self.put("tree/.ignore", rules)
        self.put("tree/secret", b"hidden")
        self.put("tree/keep", b"visible")
        actual = self.run_probe(wanted=prefix, size=len(rules), flags=SORT | HIDE | IGNORE)
        self.assertEqual(actual, output({"tree/keep": b"visible"}))

    def test_errors_preserve_successful_siblings_and_reserve_the_sentinel(self):
        self.assertEqual(self.run_probe("missing"), b"failed\n")
        self.put("tree/good", b"ok")
        (self.work / "tree/bad").symlink_to("missing")
        self.assertEqual(self.run_probe(flags=SORT | FOLLOW), output({"tree/good": b"ok"}, failed=True))
        self.assertIn(int(self.run_probe("tree/good", mode="near")), (2**32 - 2, 2**64 - 2))
        self.run_probe("tree/good", mode="max", overflow=True)
        self.put("tree/also", b"ok")
        self.run_probe(mode="near", overflow=True)

    def reject(self, source, *flags, reason=None):
        run = subprocess.run([*self.compiler, *flags], cwd=self.work, input=source.encode(),
                             capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertEqual(run.stdout, b"")
        self.assertRegex(run.stderr, rb"^(compile|syntax) \d+ \d+ ")
        if reason:
            self.assertIn(reason, run.stderr)

    def test_both_named_signatures_and_shared_context(self):
        for old, new in (
            ("0,enough,visit", "0,visit"), ("0,enough,visit", "0,0,enough,visit"),
            ("0,enough", "false,enough"), ("0,1,0", "0,false,0"),
            ("enough,visit", "true,visit"), ("enough,visit", "enough,unknown"),
            ("enough,visit", "visit,enough"), ("p:Bytes,n:usize", "p:Bytes,n:Bytes"),
            ("enough(c:usize", "enough(c:Bool"), ("path data:Bytes", "path:Bytes,data:usize"),
            ("->Bool = true", "->usize = 1"), ("->usize = 1", "->Bool = true"),
        ):
            with self.subTest(old=old, new=new):
                self.reject(SIMPLE.replace(old, new))
        self.reject(SIMPLE.replace("c:usize", "c:Buffer").replace("0,enough", "buffer(),enough"),
                    reason=b"mutable")
        self.reject("type Cache = None | Shared(Words)\ntype Policy = {cache:Cache}\n"
                    + SIMPLE.replace("c:usize", "c:Policy").replace("0,enough", "Policy(None),enough"),
                    reason=b"mutable")
        for name in ("enough", "visit"):
            self.reject(SIMPLE.replace("= probe_files", f"= {{ let {name} = 0\nprobe_files") + "}")
        self.reject(SCANNER + SIMPLE.split("fn main")[0] + """
fn compile(mut self:Compiler)->Unit = { let n = probe_files(".",0,1,0,enough,visit) }
""", "--compiler")

    def test_effects_and_worker_safety(self):
        writes = SIMPLE.replace("= 1\n", "= { print_line(path)\n  1 }\n")
        for missing in ("fs", "alloc", "parallel", "io"):
            row = ",".join(x for x in ("fs", "alloc", "parallel", "io") if x != missing)
            with self.subTest(missing=missing):
                self.reject(writes.replace("main()->usize", f"main()->usize !{{{row}}}"), reason=b"missing effect")
        for action in ("print_num(n)", "let v = byte_vec()", "let now = monotonic_ms()"):
            with self.subTest(action=action):
                self.reject(SIMPLE.replace("= true", f"= {{ {action}\n true }}"),
                            reason=b"probe_files requires a pure predicate")
        tree = 'fn walk()->PathTree = scan_tree_if(".",0,1,0,enough)\n'
        shared = SIMPLE.replace("= true", "= helper()") + 'fn helper()->Bool !{io} = true\n'
        for source in (tree + shared, shared + tree):
            self.reject(source, reason=b"requires a pure")
        for action in ('err_line(path)', 'let input = read_file(path)',
                       'let n = probe_files(".",0,1,0,enough,visit)'):
            with self.subTest(action=action):
                self.reject(SIMPLE.replace("= 1\n", f"= {{ {action}\n 1 }}\n"), reason=b"visitor")


class NativeProbeTests(ProbeChecks, unittest.TestCase):
    compiler = [ROOT / "build/slopc"]

    def test_wasi_rejection(self):
        self.reject(SIMPLE, "--target", "wasm32-wasi", reason=b"unavailable on wasm32-wasi")


class PythonProbeTests(ProbeChecks, unittest.TestCase):
    compiler = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]
