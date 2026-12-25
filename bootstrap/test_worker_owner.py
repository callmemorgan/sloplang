"""Worker-local vector ownership and stdout accounting through both compilers."""

import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest

from bootstrap.test_compiler import ROOT
from bootstrap.test_ownership import ALLOC, FREE


FOLD = """
fn append(mut dst:ByteVec,s:Bytes)->Unit !{alloc,state} = vec_extend(mut dst,s)
fn boxed(s:Bytes)->ByteVec !{alloc,state} = {
  let mut v = byte_vec()
  vec_push(mut v,91)
  append(mut v,s)
  vec_push(mut v,93)
  move(v)
}
fn load(data:Bytes)->ByteVec = boxed(unpack(data))
fn snapshot(in src:ByteVec)->Bytes !{alloc} = {
  let view = vec_view(src)
  view_bytes(view)
}
fn save(in src:ByteVec,mut copy:Bytes,mut size:usize)->Unit !{alloc,state} = {
  copy = snapshot(src)
  size = vec_len(src)
}
fn rewrite(mut dst:ByteVec,path:Bytes)->Unit = {
  vec_clear(mut dst)
  append(mut dst,path)
}
fn keep(prefix name:Bytes,kind:usize)->Bool !{} = name!="skip"
fn visit(prefix path data:Bytes)->usize !{io,alloc,state} = {
  let mut first = ""
  let mut second = ""
  let mut n = 0
  {
    let mut v = load(data)
    save(v,mut first,mut n)
    second = vec_bytes(v)
    if data=="quiet" then { return n } else ()
    rewrite(mut v,path)
    let moved = move(v)
    print_bytes(prefix)
    print_view(vec_view(moved))
    write_byte(58)
  }
  print_line(first)
  print_bytes(path)
  write_byte(58)
  print_bytes(second)
  write_byte(58)
  print_num(n)
  n
}
fn main()->Unit !{args,fs,alloc,state,parallel,io} = {
  let flags = parse_num(arg(0))
  let jobs = parse_num(arg(1))
  let mode = arg(2)
  let limit = parse_num(arg(3))
  let mut owner = byte_vec()
  vec_push(mut owner,64)
  let prefix = vec_bytes(owner)
  vec_clear(mut owner)
  print_bytes("start")
  let start = stdout_bytes()
  let n = if mode=="limited" then sum_files_limited("tree",flags,jobs,limit,prefix,visit)
          else if mode=="joined" then sum_files_joined("tree",flags,jobs,"☃|",prefix,visit)
          else if mode=="walk" then walk_files("tree",flags,jobs,limit,"☃|",prefix,keep,visit)
          else sum_files("tree",flags,jobs,prefix,visit)
  let written = stdout_bytes()-start
  print_num(n)
  print_num(written)
  print_num(stdout_bytes())
}
"""


class WorkerOwnerChecks:
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.exe = self.work / "program"

    def compile(self, source):
        return subprocess.run(self.compiler, input=source.encode(), cwd=self.work,
                              capture_output=True, timeout=10)

    def reject(self, source, reason=None):
        result = self.compile(source)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse(result.stdout)
        self.assertRegex(result.stderr, rb"^compile \d+ \d+ ")
        if reason:
            self.assertIn(reason, result.stderr)

    def build(self, source):
        result = self.compile(source)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        cc = shlex.split(os.environ.get("CC", "cc"))
        subprocess.run([*cc, "-std=c11", "-O2", "-pthread", "-DSLOP_VEC_TRACE",
                        "-I", ROOT / "bootstrap", "-x", "c", "-", "-lm", "-o", self.exe],
                       cwd=self.work, input=result.stdout, check=True, timeout=60)

    def run_fold(self, files, flags, jobs, mode, limit):
        run = subprocess.run([self.exe, str(flags), str(jobs), mode, str(limit)], cwd=self.work,
                             capture_output=True, timeout=15)
        self.assertEqual(run.returncode, 0, run.stderr)
        groups = []
        total = 0
        owners = 1  # The caller shares an immutable snapshot of its own vector.
        for path, data in sorted(files.items()):
            if mode in ("limited", "walk") and len(data) > limit:
                continue
            if mode == "walk" and path.name == "skip":
                continue
            owners += 1
            saved = b"[" + data + b"]"
            total += len(saved)
            if data != b"quiet":
                line = os.fsencode(path) + b":" + saved
                groups.append(b"@" + line + b"\n" + line + b":" + str(len(saved)).encode() + b"\n")
        self.assertCountEqual(run.stderr.splitlines(keepends=True), [ALLOC, FREE] * owners)

        separator = "☃|".encode() if mode in ("joined", "walk") else b""
        expected = separator.join(groups)
        counts = f"{total}\n{len(expected)}\n".encode()
        trailer = counts + f"{len(b'start' + expected + counts)}\n".encode()
        self.assertTrue(run.stdout.startswith(b"start"))
        self.assertTrue(run.stdout.endswith(trailer), run.stdout[-80:])
        body = run.stdout[len(b"start"):-len(trailer)]
        if flags & 32 or not groups:
            self.assertEqual(body, expected)
        elif separator:
            self.assertCountEqual(body.split(separator), groups)
        else:
            # Unsorted traversals may reorder files, but never the lines within a visit.
            lines = body.splitlines(keepends=True)
            self.assertEqual(len(lines), 2 * len(groups))
            self.assertCountEqual([a + b for a, b in zip(lines[::2], lines[1::2])], groups)

    def test_snapshots_survive_move_drop_and_grouped_publication(self):
        self.build(FOLD)
        files = {Path(f"tree/d{i%8}/file{i}"): f"id{i}".encode() for i in range(96)}
        files.update({Path("tree/empty"): b"", Path("tree/quiet"): b"quiet",
                      Path("tree/skip"): b"skip", Path("tree/exact"): b"\0\xffabc",
                      Path("tree/over"): b"123456", Path("tree/large"): b"x" * 70000})
        for path, data in files.items():
            target = self.work / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        for flags in (0, 32):
            for jobs in (1, 8):
                for mode in ("plain", "limited", "joined", "walk"):
                    with self.subTest(flags=flags, jobs=jobs, mode=mode):
                        self.run_fold(files, flags, jobs, mode, 5)

    def test_silent_workers_contribute_to_sum_without_separators(self):
        self.build(FOLD)
        (self.work / "tree").mkdir()
        files = {Path(f"tree/{i}"): b"quiet" for i in range(40)}
        for path, data in files.items():
            (self.work / path).write_bytes(data)
        for flags in (0, 32):
            self.run_fold(files, flags, 4, "joined", 5)
            self.run_fold(files, flags, 4, "limited", 0)

    def test_stdout_bytes_counts_buffered_bytes_and_excludes_stderr(self):
        source = """
fn count()->usize !{io} = stdout_bytes()
fn main()->Unit !{io} = {
  print_num(count())
  print_bytes("é")
  write_byte(0)
  write_num(12004)
  print_line("")
  err_line("ignored")
  print_num(count())
  flush_stdout()
  print_num(count())
}
"""
        self.build(source)
        run = subprocess.run([self.exe], cwd=self.work, capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stderr, b"ignored\n")
        self.assertEqual(run.stdout, b"0\n\xc3\xa9\x0012004\n11\n14\n")
        self.reject(source.replace("usize !{io}", "usize !{}"), b"missing effect")
        self.reject(source.replace("stdout_bytes()", "stdout_bytes(0)"))

    def test_worker_helpers_cannot_access_process_services_or_shared_storage(self):
        for row, action in (
            ("io", "let n = stdout_bytes()"),
            ("io", "flush_stdout()"),
            ("io", "let tty = stdout_is_tty()"),
            ("env,alloc", 'let text = env_value("SLOP_TEST")'),
            ("alloc", "let b = buffer()"),
            ("alloc", "let w = words(1)"),
            ("alloc", "let m = word_map()"),
            ("alloc", "let s = strings()"),
            ("alloc", 'let s = join_bytes("a","b")'),
            ("alloc", "scratch {}"),
        ):
            with self.subTest(action=action):
                self.reject(f"""
fn hidden()->Unit !{{{row}}} = {{ {action} }}
fn visit(c:usize,path data:Bytes)->usize = {{
  if false then hidden() else ()
  c
}}
fn main()->usize = sum_files(".",0,1,0,visit)
""", b"visitor")

    def test_visitors_cannot_borrow_or_capture_the_callers_owner(self):
        for param, init, arg in (
            ("in c:ByteVec", "let v = byte_vec()", "v"),
            ("c:ByteView", "let v = byte_vec()\nlet w = vec_view(v)", "w"),
            ("c:usize", "let v = byte_vec()", "0"),
        ):
            with self.subTest(param=param):
                value = "vec_len(v)" if param == "c:usize" else "1"
                self.reject(f"""
fn visit({param},path data:Bytes)->usize = {value}
fn main()->usize = {{
  {init}
  sum_files(".",0,2,{arg},visit)
}}
""")
        self.reject("""
type Cache = Present(Buffer) | Missing
type Config = {cache:Cache}
fn visit(c:Config,path data:Bytes)->usize = data.len
fn main()->usize = sum_files(".",0,2,Config(Missing),visit)
""", b"mutable")

    def test_local_loans_and_predicates_keep_their_restrictions(self):
        self.reject(FOLD.replace("rewrite(mut v,path)", "let w = vec_view(v)\n    rewrite(mut v,path)\n    print_view(w)"),
                    b"live")
        self.reject(FOLD.replace("print_bytes(prefix)", "print_num(vec_len(v))"), b"after move")
        self.reject(FOLD.replace('name!="skip"', "{ let v = byte_vec()\nvec_len(v)==0 }")
                    .replace("->Bool !{}", "->Bool"), self.predicate_error)


class NativeWorkerOwnerTests(WorkerOwnerChecks, unittest.TestCase):
    compiler = [ROOT / "build/slopc"]
    predicate_error = b"walk_files requires a pure predicate"


class PythonWorkerOwnerTests(WorkerOwnerChecks, unittest.TestCase):
    compiler = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]
    # The frozen Python comparison predates the separate walk_files diagnostic.
    predicate_error = b"scan_tree_if requires a pure visitor"


if __name__ == "__main__":
    unittest.main()
