"""Exercise guarded byte reads in the native compiler without a solver."""

import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import unittest

from bootstrap.test_compiler import ROOT


class GuardedReads(unittest.TestCase):
    compiler = ROOT / "build/slopc"

    def compile(self, source, error=None):
        result = subprocess.run([self.compiler], input=source.encode(), capture_output=True, timeout=10)
        if error:
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn(error, result.stderr)
            self.assertEqual(result.stdout, b"")
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, b"")
        return result.stdout

    def compare(self, code, cases, failure=False):
        cc = shlex.split(os.environ.get("CC", "cc"))
        with tempfile.TemporaryDirectory() as tmp:
            for keep in (False, True):
                exe = Path(tmp) / ("checked" if keep else "optimized")
                flags = ["-DSLOP_KEEP_CHECKS"] if keep else []
                subprocess.run([*cc, "-std=c11", "-O2", "-Ibootstrap", "-pthread", *flags,
                                "-x", "c", "-", "-lm", "-o", exe], cwd=ROOT, input=code,
                               check=True, timeout=60)
                for data, expected in cases:
                    with self.subTest(keep=keep, data=data[:20], length=len(data)):
                        run = subprocess.run([exe], input=data, capture_output=True, timeout=5)
                        error = b"Slop runtime error: index out of range\n" if failure else b""
                        self.assertEqual((run.returncode, run.stdout, run.stderr),
                                         (2 if failure else 0, expected, error))

    def test_only_the_dominated_arm_for_each_relation(self):
        for op in ("<", "<=", ">", ">=", "==", "!="):
            with self.subTest(op=op):
                code = self.compile("""
fn main(in s:[u8])->Unit = {
 let i=0
 if iOPs.len then write_byte(s[i]) else write_byte(s[i])
 write_byte(if iOPs.len then s[i] else s[i])
 let a=iOPs.len && s[i]==0
 let b=iOPs.len || s[i]==0
 write_byte(s[i])
}
""".replace("OP", op))
                reads = re.findall(rb"\b(at|SL_AT_PROVEN)\(v_s, v_i\)", code)
                self.assertEqual([r == b"SL_AT_PROVEN" for r in reads],
                                 [op == "<", op == ">="] * 3 + [False])

    def test_guarded_paths_and_skipped_reads(self):
        code = self.compile("""
fn probe(s:Bytes,i:usize)->Unit = {
 if i<s.len then write_byte(s[i]) else write_byte(46)
 if i>=s.len then write_byte(46) else write_byte(s[i])
 write_byte(if i<s.len then s[i] else 46)
 write_byte(if i>=s.len then 46 else s[i])
 write_byte(if i<s.len && s[i]==65 then 49 else 48)
 write_byte(if i>=s.len || s[i]!=65 then 48 else 49)
}
fn main(in s:[u8])->Unit = {
 probe(s,0)
 probe(s,1)
 probe(s,s.len)
 probe(s,usize_max())
}
""")
        self.assertEqual(code.count(b"SL_AT_PROVEN(v_s, v_i)"), 6)
        cases = []
        for data in (b"", b"A", b"xA", b"\x00\xff", bytes(range(256)), b"A" * 4097):
            expected = b"".join(data[i:i+1] * 4 + (b"11" if data[i] == 65 else b"00")
                                if i < len(data) else b"....00" for i in (0, 1, len(data), 2**64 - 1))
            cases.append((data, expected))
        self.compare(code, cases)

    def test_fallible_operands_stay_inside_the_guard(self):
        code = self.compile("""
fn step(c:u8)->Result[u8,usize] = if c==255 then Err(999) else Ok(c)
fn probe(s:Bytes,i:usize)->Result[usize,usize] = {
 let a=if i<s.len then widen(step(s[i])?) else 256
 let b=if i>=s.len then 256 else widen(step(s[i])?)
 let c=i<s.len && step(s[i])?==65
 let d=i>=s.len || step(s[i])?==65
 Ok(a+b+(if c then 1 else 0)+(if d then 10 else 0))
}
fn main(in s:[u8])->Unit = match probe(s,0) {
 Ok(n) => print_num(n), Err(e) => print_num(e)
}
""")
        self.assertEqual(code.count(b"SL_AT_PROVEN(v_s, v_i)"), 4)
        self.compare(code, [(b"", b"522\n"), (b"A", b"141\n"), (b"x", b"240\n"), (b"\xff", b"999\n")])

    def test_only_exact_names_and_immutable_bytes(self):
        code = self.compile("""
type Limit = {len:usize}
fn probe(mut s:Bytes,mut i:usize)->Unit = {
 if i<s.len then write_byte(s[i]) else ()
}
fn main(in s:[u8])->Unit = {
 let t=s
 let i=0
 let j=i
 let n=Limit(s.len)
 let mut m=s
 let mut k=i
 if i<s.len then {
  if i<1 then write_byte(s[i]) else ()
  write_byte(s[j])
  write_byte(t[i])
  write_byte(s[i+1])
 } else ()
 if i<n.len then write_byte(s[i]) else ()
 if i<m.len then write_byte(m[i]) else ()
 if k<s.len then write_byte(s[k]) else ()
 if i+1<s.len then write_byte(s[i]) else ()
 if i<s.len+1 then write_byte(s[i]) else ()
 let v=byte_vec()
 let view=vec_view(v)
 if i<view.len then write_byte(view[i]) else ()
}
""")
        self.assertEqual(code.count(b"SL_AT_PROVEN("), 1)
        self.assertEqual(code.count(b"at(v_"), 10)

    def test_checks_fire_after_mutation_and_on_wrong_paths(self):
        code = self.compile("""
fn bump(mut n:usize)->Unit = { n=1 }
fn clear(mut value:Bytes)->Unit = { value="" }
fn main(in src:[u8])->Unit = {
 let s="a"
 let t=""
 let i=0
 let end=s.len
 let mut m=s
 let mut j=i
 if src.len==0 then {
  if j<s.len then {
   bump(mut j)
   write_byte(s[j])
  } else ()
 } else if src.len==1 then {
  if i<m.len then {
   clear(mut m)
   write_byte(m[i])
  } else ()
 } else if src.len==2 then {
  if end<=s.len then write_byte(s[end]) else ()
 } else if src.len==3 then {
  if i<s.len then write_byte(t[i]) else ()
 } else if src.len==4 then {
  if i<s.len then write_byte(s[i+1]) else ()
 } else if src.len==5 then {
  if end<s.len then () else write_byte(s[end])
 } else if src.len==6 then {
  if end>=s.len then write_byte(s[end]) else ()
 } else if src.len==7 then {
  if end<s.len || s[end]==0 then () else ()
 } else if end>=s.len && s[end]==0 then () else ()
}
""")
        self.assertNotIn(b"SL_AT_PROVEN(", code)
        self.compare(code, [(b"x" * n, b"") for n in range(9)], failure=True)

    def test_rebinding_shadowing_and_mutable_loans_are_rejected(self):
        for statement, error in (
            ("i=1", b"immutable binding"), ('s=""', b"immutable binding"),
            ("let i=0", b"duplicate local"), ('let s=""', b"duplicate local"),
            ("for i in 0..2 { write_byte(s[i]) }", b"duplicate local"),
            ("match Item(0) { Item(i) => write_byte(s[i]) }", b"duplicate local"),
            ("bump(mut i)", b"cannot borrow an immutable place"),
            ("clear(mut s)", b"cannot borrow an immutable place"),
        ):
            with self.subTest(statement=statement):
                self.compile("""
type Value = Item(usize)
fn bump(mut n:usize)->Unit = { n=1 }
fn clear(mut value:Bytes)->Unit = { value="" }
fn main(in s:[u8])->Unit = {
 let i=0
 if i<s.len then {
  STATEMENT
  write_byte(s[i])
 } else ()
}
""".replace("STATEMENT", statement), error)


if __name__ == "__main__":
    unittest.main()
