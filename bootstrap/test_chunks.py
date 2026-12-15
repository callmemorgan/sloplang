"""Ordered parallel folds over immutable delimiter-aligned byte slices."""

import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest

from bootstrap.test_compiler import ROOT, SCANNER
from bootstrap.test_ownership import ALLOC, FREE


BLOCK = 262144
VISITOR = """
pub type Config = {source:Bytes,prefix:Bytes,delim:u8,echo:Bool}

pub fn describe(self:Config,part:Bytes,offset:usize)->usize !{io,alloc,state} = {
  let mut v = byte_vec()
  vec_extend(mut v,self.prefix)
  vec_push(mut v,part[0])
  vec_push(mut v,part[part.len-1])
  let saved = vec_bytes(v)
  vec_clear(mut v)
  if self.echo && offset==0 then vec_extend(mut v,part) else ()
  vec_push(mut v,58)
  print_bytes(saved)
  print_view(vec_view(v))
  write_num(offset)
  write_byte(58)
  write_num(part.len)
  write_byte(58)
  print_num(count_byte(part,self.delim))
  let source = self.source
  if part==source[offset..offset+part.len] then part.len+1 else 0
}
"""

MAIN = """
use worker.{Config,describe}

fn edge(bias:usize,part:Bytes,offset:usize)->usize !{} =
  if offset==0 then usize_max()-bias else 1

fn total(data:Bytes,delim:u8,jobs bias:usize)->usize !{alloc,parallel} =
  sum_chunks(data,delim,jobs,bias,edge)

fn report(data:Bytes,delim:u8,jobs:usize,echo:Bool)->Unit !{io,alloc,parallel,state} = {
  scratch {
    let cfg = Config(data,join_bytes("@","="),delim,echo)
    print_bytes("B")
    let before = stdout_bytes()
    let n = sum_chunks(data,delim,jobs,cfg,describe)
    let written = stdout_bytes()-before
    print_num(n)
    print_num(written)
  }
}

fn main(in data:[u8])->Unit !{io,args,alloc,parallel,state} = {
  let jobs = if arg(0)=="max" then usize_max() else parse_num(arg(0))
  let delim = narrow(parse_num(arg(1)))
  let mode = arg(2)
  if mode=="show" || mode=="echo" then {
    report(data,delim,jobs,mode=="echo")
    report(data,delim,1,false)
  } else {
    print_num(usize_max())
    print_num(total(data,delim,jobs,parse_num(mode)))
  }
}
"""

VALID = """
fn visit(c:usize,p:Bytes,i:usize)->usize = {
  print_num(i)
  c
}
fn main()->usize !{alloc,parallel,io} = sum_chunks("abc",10,2,1,visit)
"""


class ChunkChecks:
    @classmethod
    def setUpClass(cls):
        cls.work = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.exe = cls.work / "fold"
        (cls.work / "worker.slop").write_text(VISITOR)
        (cls.work / "main.slop").write_text(MAIN)

    def compile(self, source, *flags):
        return subprocess.run([*self.compiler, *flags], cwd=self.work, input=source.encode(),
                              capture_output=True, timeout=10)

    def reject(self, source, *flags, reason=None):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertRegex(result.stderr, rb"^(compile|syntax) \d+ \d+ ")
        if reason:
            self.assertIn(reason, result.stderr)

    def execute(self, raw, jobs, delim=b"\n", mode="show"):
        if not self.exe.exists():
            result = self.compile("", "--file", "main.slop")
            self.assertEqual(result.returncode, 0, result.stderr)
            cc = shlex.split(os.environ.get("CC", "cc"))
            subprocess.run([*cc, "-std=c11", "-O2", "-pthread", "-DSLOP_VEC_TRACE",
                            "-I", ROOT / "bootstrap", "-x", "c", "-", "-o", self.exe],
                           cwd=self.work, input=result.stdout, timeout=60, check=True)
        return subprocess.run([self.exe, str(jobs), str(delim[0]), mode], cwd=self.work,
                              input=raw, capture_output=True, timeout=10)

    def check_parts(self, parts, jobs, delim=b"\n", mode="show"):
        result = self.execute(b"".join(parts), jobs, delim, mode)
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = bytearray()
        for echo in (mode == "echo", False):
            group = bytearray()
            offset = 0
            for part in parts:
                group.extend(b"@=" + part[:1] + part[-1:])
                if echo and not offset:
                    group.extend(part)
                group.extend(f":{offset}:{len(part)}:{part.count(delim)}\n".encode())
                offset += len(part)
            expected.extend(b"B" + group + f"{offset + len(parts)}\n{len(group)}\n".encode())
        self.assertEqual(result.stdout, bytes(expected))
        self.assertCountEqual(result.stderr.splitlines(keepends=True), [ALLOC, FREE] * (2 * len(parts)))

    def test_inclusive_split_end_and_short_inputs(self):
        for parts in (
            [], [b"\n"], [b"a\n\nb\n"], [b"x" * (BLOCK - 2) + b"\n"],
            [b"x" * (BLOCK - 1) + b"\n"], [b"x" * (BLOCK - 1) + b"\n", b"\n"],
            [b"x" * (BLOCK - 1) + b"\n", b"y" * BLOCK + b"\n"],
            [b"x" * (BLOCK - 2) + b"\ny\n", b"z"], [b"z" * (BLOCK * 2 + 1)],
        ):
            with self.subTest(sizes=list(map(len, parts))):
                self.check_parts(parts, 3)

    def test_parallel_order_binary_data_scratch_and_reuse(self):
        for delim in (b"\0", b"\xff"):
            parts = [bytes([65 + i]) * (BLOCK - 1 + i) + delim for i in range(5)]
            parts.append(b"tail" + delim + b"!")
            for jobs in (1, 0, 3, "max"):
                with self.subTest(delim=delim, jobs=jobs):
                    self.check_parts(parts, jobs, delim, "echo")

    def test_maximum_is_a_result_but_adding_one_fails(self):
        two = b"x" * (BLOCK - 1) + b"\ny"
        for jobs in (1, 4):
            for raw, bias in ((b"one", "0"), (two, "1")):
                result = self.execute(raw, jobs, mode=bias)
                self.assertEqual((result.returncode, result.stderr), (0, b""))
                maximum, actual = map(int, result.stdout.splitlines())
                self.assertIn(maximum, (2**32 - 1, 2**64 - 1))
                self.assertEqual(actual, maximum)
            result = self.execute(two, jobs, mode="0")
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn(b"overflow", result.stderr)

    def test_fold_and_visitor_effects_without_filesystem(self):
        result = self.compile(VALID)
        self.assertEqual(result.returncode, 0, result.stderr)
        for row in ("parallel,io", "alloc,io", "alloc,parallel"):
            with self.subTest(row=row):
                self.reject(VALID.replace("alloc,parallel,io", row), reason=b"missing effect")
        self.reject(VALID.replace("print_num(i)", "let mut v = byte_vec()\n  vec_push(mut v,1)"),
                    reason=b"missing effect")

    def test_named_visitor_signature_and_arguments(self):
        # Each malformed visitor still has a well-typed body on its own.
        source = ('fn visit(c:usize,p:Bytes,i:usize)->usize = 1\n'
                  'fn main()->usize = sum_chunks("abc",10,2,1,visit)')
        for old, new in (
            ('"abc"', "1"), ("10,2", "256,2"), ("10,2", "true,2"), ("10,2", "10,false"),
            ("2,1,visit", "2,false,visit"), ("2,1,visit", "2,visit"), ("2,1,visit", "2,1,1,visit"),
            ("1,visit", "1,unknown"), ("1,visit", "1,if true then visit else visit"),
            ("p:Bytes,i:usize", "p:Bytes,i:Bytes"), ("p:Bytes,i:usize", "p:usize,i:usize"),
            (",i:usize", ""), ("->usize = 1", "->Bool = true"),
            ("c:usize,p:Bytes,i:usize)->usize = 1", "mut c:usize,p:Bytes,i:usize)->Unit = ()"),
        ):
            with self.subTest(old=old, new=new):
                self.reject(source.replace(old, new))
        self.reject(source.replace(" = sum_chunks", " = { let visit = 0\nsum_chunks") + " }")
        self.reject('fn sum_chunks()->usize = 1\nfn main()->usize = sum_chunks()')
        self.reject(SCANNER + """
fn visit(c:usize,p:Bytes,i:usize)->usize = 1
fn compile(mut self:Compiler)->Unit = { let n = sum_chunks("x",10,1,0,visit) }
""", "--compiler")

    def test_shared_or_transient_context(self):
        self.reject("""
type Cache = Present(Buffer) | Missing
type Outer = {cache:Cache}
fn visit(c:Outer,p:Bytes,i:usize)->usize = 1
fn main()->usize = sum_chunks("",0,1,Outer(Missing),visit)
""", reason=b"mutable")
        for param, value in (("c:Words", "words(1)"), ("c:ByteVec", "move(v)"),
                             ("in c:ByteVec", "v"), ("c:ByteView", "vec_view(v)")):
            with self.subTest(param=param):
                self.reject(f"""
fn visit({param},p:Bytes,i:usize)->usize = 1
fn main()->usize = {{
  let v = byte_vec()
  sum_chunks("",0,1,{value},visit)
}}
""")
        self.reject("""
type Task = fn(usize)->usize !{}
fn identity(n:usize)->usize !{} = n
fn visit(c:Task,p:Bytes,i:usize)->usize = c(i)
fn main()->usize = sum_chunks("a",0,1,identity,visit)
""")

    def test_nested_workers_and_process_services_even_on_dead_paths(self):
        for action in ('err_line("no")', "let n = stdout_bytes()", 'let b = read_file("-")',
                       "let b = stdin_chunk(1)", "let n = argc()", "let x = buffer()",
                       'let n = sum_chunks("",0,1,0,visit)', 'let n = sum_files(".",0,1,0,file)'):
            with self.subTest(action=action):
                self.reject(f"""
fn file(c:usize,p data:Bytes)->usize = 0
fn relay()->Unit = if false then {{ {action} }} else ()
fn visit(c:usize,p:Bytes,i:usize)->usize = {{
  relay()
  c
}}
fn main()->usize = sum_chunks("",0,1,0,visit)
""", reason=b"visitor")
        self.reject("""
fn visit(c:usize,p:Bytes,i:usize)->usize = p.len
fn file(c:usize,path data:Bytes)->usize = sum_chunks(data,10,2,c,visit)
fn main()->usize = sum_files(".",0,1,0,file)
""", reason=b"visitor")


class NativeChunkTests(ChunkChecks, unittest.TestCase):
    compiler = [ROOT / "build/slopc"]

    def test_wasi_rejects_sum_chunks(self):
        self.reject(VALID, "--target", "wasm32-wasi", reason=b"unavailable on wasm32-wasi")


class PythonChunkTests(ChunkChecks, unittest.TestCase):
    compiler = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]
