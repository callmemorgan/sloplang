"""Check nominal records through both Slop-to-C compilers."""

import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent.parent
IDS = """
type Edge = {node:NodeId,child:ChildIndex}
type NodeId = {value:usize}
type ChildIndex = {value:usize}
type ByteOffset = {value:usize}
"""
SCANNER = """
type Token = Eof(usize)
fn next_token(src:Bytes,i:usize)->Token = Eof(i)
fn parse(mut self:Parser)->Unit = finish(mark(),"file")
"""


class RecordChecks:
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def compile(self, source, *flags):
        return subprocess.run([*self.compiler, *flags], cwd=self.work, input=source.encode(),
                              capture_output=True, timeout=10)

    def check_program(self, source, expected, *flags):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        exe = self.work / "program"
        cc = shlex.split(os.environ.get("CC", "cc"))
        subprocess.run([*cc, "-std=c11", "-O2", "-I", ROOT / "bootstrap", "-x", "c", "-", "-o", exe],
                       cwd=self.work, input=result.stdout, check=True, timeout=60)
        run = subprocess.run([exe], cwd=self.work, input=b"", capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stderr, b"")
        self.assertEqual(run.stdout, expected)

    def reject(self, prefix, cases, *flags):
        for case in cases:
            with self.subTest(case=case):
                result = self.compile(prefix + case, *flags)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout, b"")
                self.assertRegex(result.stderr, rb"^(syntax|compile) \d+ \d+ .+(?:\n  .+){0,2}\n$")

    def test_forward_records_and_value_semantics(self):
        self.check_program("""
fn shift(p:Span)->Span = Span(p.file,p.end,ByteOffset(p.end.value+1))
fn main()->Unit = {
  let mut p = Span(FileId(0),ByteOffset(3),ByteOffset(5))
  let original = p
  p = shift(p)
  print_num(original.start.value)
  print_num(p.file.value)
  print_num(p.start.value)
  print_num(shift(p).end.value)
  print_num((if p.end.value == 6 then original else p).end.value)
}
type Span = {file:FileId,start:ByteOffset,end:ByteOffset}
type FileId = {value:usize}
type ByteOffset = {value:usize}
""", b"3\n0\n5\n7\n5\n")

    def test_scalar_fields_user_token_and_c_names(self):
        self.check_program("""
type size_t = {switch:Bool,int:u8,union:Bytes,len:Token}
type Token = Word(usize) | End
fn main()->Unit = {
  let r = size_t(true,255,"abc",Word(9))
  if r.switch then print_num(widen(r.int)) else ()
  print_line(r.union)
  print_num(r.union.len)
  match r.len { Word(n) => print_num(n), End => () }
}
""", b"255\nabc\n3\n9\n")

    def test_constructor_and_projection_evaluation_order(self):
        self.check_program(IDS + """
fn tick(n:usize)->usize = {
  print_num(n)
  n
}
fn make(n:usize)->NodeId = NodeId(tick(n))
type Message = {text:Bytes}
fn message()->Message = {
  print_num(6)
  Message("ab")
}
fn main()->Unit = {
  print_num(Edge(make(1),ChildIndex(tick(2))).node.value+make(3).value)
  print_num((if false then make(9) else make(5)).value)
  print_num(message().text.len+tick(7))
}
""", b"1\n2\n3\n4\n5\n5\n6\n7\n9\n")

    def test_compiler_private_types(self):
        self.check_program(SCANNER + """
type Label = {text:Bytes}
fn compile(mut self:Compiler)->Unit = write(Label("ok").text)
""", b"ok", "--compiler")
        self.reject(SCANNER + "fn compile(mut self:Compiler)->Unit = ()\n",
                    [f"type Bad = {{field:{t}}}" for t in ("Token", "Mark", "Compiler", "Parser")],
                    "--compiler")

    def test_record_as_union_payload(self):
        self.check_program("""
type R = {x:usize}
type Sum = Wrap(R)
fn main()->Unit = match Wrap(R(7)) { Wrap(r) => print_num(r.x) }
""", b"7\n")

    def test_invalid_declarations(self):
        self.reject("fn main()->Unit = ()\n", [
            "type Empty = {}",
            "type Bad = {x:usize,y:Bool,x:Bytes}",
            "type Bad = {x:Unit}",
            "type Bad = {x:Unknown}",
            "type Bad[T] = {x:Bad[T,T]}",
            "type Bad = {x:Bytes[u8]}",
            "type Bad = {x:usize} where true",
            "type Bad = {x:Bad}",
            "type A = {x:B}\ntype B = {y:C}\ntype C = {z:A}",
            "type R = {x:usize}\ntype R = {y:Bytes}",
            "type R = {x:usize}\ntype R = Other",
            "type R = Other\ntype R = {x:usize}",
            "type R = {x:usize}\ntype Other = R",
            "type Other = R\ntype R = {x:usize}",
            "fn R()->Unit = ()\ntype R = {x:usize}",
            "type R = {x:usize}\nfn R()->Unit = ()",
            "type print_num = {x:usize}",
            "type usize = {x:Bool}",
            "type Buffer = {x:usize}",
        ])

    def test_invalid_construction_and_nominal_types(self):
        self.reject(IDS + "fn main()->Unit = ()\nfn take(n:NodeId)->usize = n.value\n", [
            "fn f()->NodeId = NodeId",
            "fn f()->NodeId = NodeId()",
            "fn f()->NodeId = NodeId(1,2)",
            "fn f()->NodeId = NodeId(true)",
            "fn f(self:NodeId)->Edge = Edge(ChildIndex(1))",
            "fn f()->Edge = Edge(ChildIndex(1),NodeId(2))",
            "fn f()->Edge = Edge(NodeId(1),ByteOffset(2))",
            "fn f()->usize = take(ByteOffset(1))",
            "fn f()->usize = take(1)",
            "type Wide = {value:usize,extra:Bool}\nfn f(w:Wide)->usize = take(w)",
            "type A = One\ntype B = Two\ntype S = {kind:A}\nfn f()->S = S(Two)",
            "fn f()->NodeId = ChildIndex(1)",
            "fn f()->Unit = { let mut n = NodeId(0)\nn = ByteOffset(0) }",
            "fn f()->Unit = { let n = if true then NodeId(1) else ChildIndex(2) }",
            "type Small = {x:u8}\nfn f()->Small = Small(256)",
        ])

    def test_deep_forward_chain_and_impossible_layout(self):
        chain = "".join(f"type R{i} = {{x:R{i+1}}}\n" for i in range(1024))
        result = self.compile(chain + "type R1024 = {x:usize}\nfn main()->Unit = ()")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(result.stdout.index(b"R1024;"), result.stdout.index(b"R0;"))
        growing = "".join(f"type R{i} = {{a:R{i-1},b:R{i-1}}}\n" for i in range(1, 62))
        result = self.compile("type R0 = {raw:usize}\n" + growing + "fn main()->Unit = ()")
        self.assertEqual(result.returncode, 1)
        self.assertIn(b"record layout too large", result.stderr)
        self.assertEqual(result.stdout, b"")

    def test_layout_diagnostic_points_to_a_cycle_member(self):
        result = self.compile("type A = {a:A}\ntype B = {a:A}\nfn main()->Unit = ()")
        self.assertEqual(result.returncode, 1)
        self.assertRegex(result.stderr, rb"^compile (0|5) \d+ recursive record")
        self.assertFalse(result.stdout)

    def test_invalid_projections_and_operations(self):
        self.reject(IDS + "fn main()->Unit = ()\n", [
            "fn f(n:NodeId)->usize = n.len",
            "fn f(n:NodeId)->usize = n.missing",
            "fn f(n:NodeId)->usize = n.value.value",
            "fn f(n:NodeId)->Bool = n.value",
            "fn f(n:Bytes)->usize = n.value",
            "fn f()->Unit = { let n = NodeId(0)\nn.value = 1 }",
            "fn f()->Unit = { let e = Edge(NodeId(1),ChildIndex(2))\ne.node.value = 3 }",
            "fn f(n:NodeId)->Bool = n == ByteOffset(n.value)",
            "fn f(n:NodeId)->Bool = n != ChildIndex(n.value)",
            "fn f(n:NodeId)->usize = match n { NodeId(x) => x }",
        ])


class NativeRecordTests(RecordChecks, unittest.TestCase):
    compiler = [ROOT / "build/slopc"]


class PythonRecordTests(RecordChecks, unittest.TestCase):
    compiler = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]

    def test_frozen_compiler_predates_record_equality(self):
        self.reject(IDS + "fn main()->Unit = ()\n",
                    [f"fn f(n:NodeId)->Bool = n {op} n" for op in ("==", "!=")])


if __name__ == "__main__":
    unittest.main()
