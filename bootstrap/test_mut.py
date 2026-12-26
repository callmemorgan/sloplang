"""Check scoped writable arguments through both ordinary Slop compilers."""

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest

from bootstrap.test_compiler import ROOT, SCANNER


PAIR = """
type Cell = {n:usize}
type Pair = {left:Cell,right:Cell}
"""
TRANSFER = """
fn credit(mut n:usize,amount:usize)->Unit !{state} = { n = n+amount }
fn transfer(mut left right:usize,amount:usize)->Unit !{state} = {
  if left<amount then { return () } else ()
  left = left-amount
  if amount==2 then { return credit(mut right,amount) } else ()
  right = right+amount
}
"""
SET = "fn set(mut target:usize,n:usize)->Unit = { target = n }\n"
MAIN = "fn main()->Unit = ()\n"


class MutChecks:
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def compile(self, source, *flags):
        return subprocess.run([*self.compiler, *flags], cwd=self.work, input=source.encode(),
                              capture_output=True, timeout=10)

    def check(self, source, expected, *flags, error=None):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        exe = self.work / "program"
        cc = shlex.split(os.environ.get("CC", "cc"))
        subprocess.run([*cc, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic",
                        "-pthread", "-I", ROOT / "bootstrap", "-x", "c", "-", "-o", exe],
                       cwd=self.work, input=result.stdout, check=True, timeout=60)
        run = subprocess.run([exe], cwd=self.work, input=b"", capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 2 if error else 0, run.stderr)
        self.assertEqual(run.stdout, expected)
        if error:
            self.assertIn(error, run.stderr)
        else:
            self.assertEqual(run.stderr, b"")

    def reject(self, source, *flags, reason=None):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertRegex(result.stderr, rb"(syntax|compile|module) \d+ \d+ .+")
        self.assertNotIn(b"Traceback", result.stderr)
        if reason:
            self.assertIn(reason, result.stderr)

    def test_disjoint_reborrows_and_early_writeback(self):
        self.check(PAIR + TRANSFER + """
fn exchange(mut p:Pair,n:usize)->Unit =
  transfer(mut p.left.n,mut p.right.n,n)
fn display(p:Pair)->Unit = {
  print_num(p.left.n)
  print_num(p.right.n)
}
fn main()->Unit !{state,io} = {
  let mut p = Pair(Cell(9),Cell(4))
  exchange(mut p,2)
  display(p)
  exchange(mut p,8)
  display(p)
  exchange(mut p,3)
  display(p)
}
""", b"7\n6\n7\n6\n4\n9\n")

    def test_values_are_copied_before_a_later_loan(self):
        self.check(PAIR + """
fn store(original:Pair,mut x:usize,peer:usize,mut y:usize)->Unit = {
  x = original.right.n+peer
  y = original.left.n
}
fn copy(before:usize,mut dst:usize)->Unit = { dst = before+1 }
fn main()->Unit = {
  let mut p = Pair(Cell(3),Cell(7))
  store(p,mut p.left.n,p.right.n,mut p.right.n)
  copy(p.right.n,mut p.right.n)
  print_num(p.left.n)
  print_num(p.right.n)
}
""", b"14\n4\n")

    def test_scalar_places_and_immutable_byte_snapshots(self):
        self.check("""
type Text = {len:usize,data:Bytes}
fn revise(mut len:usize,mut s:Bytes,mut byte:u8,mut flag:Bool)->Unit = {
  s = s[1..s.len]
  len = s.len
  byte = s[0]
  flag = !flag
}
fn main()->Unit = {
  let mut text = Text(4,"abcd")
  let copy = text
  let mut byte = narrow(0)
  let mut flag = false
  revise(mut text.len,mut text.data,mut byte,mut flag)
  print_line(copy.data)
  print_line(text.data)
  print_num(text.len)
  print_num(widen(byte))
  if flag then print_line("yes") else ()
}
""", b"abcd\nbcd\n3\n98\nyes\n")

    def test_receiver_can_read_and_explicitly_reborrow(self):
        self.check(PAIR + SET + """
fn total(self:Pair)->usize !{} = self.left.n+self.right.n
fn revise(mut self:Pair)->Unit !{state} = {
  let n = total()
  set(mut self.left.n,self.right.n)
  set(mut self.right.n,n)
}
fn main()->Unit = {
  let mut pair = Pair(Cell(2),Cell(3))
  revise(mut pair)
  print_num(total(pair))
}
""", b"8\n")
        self.reject(PAIR + MAIN + """
fn edit(mut self:Pair,n:usize)->Unit = { self = Pair(Cell(n),Cell(n)) }
fn bad(mut self:Pair)->Unit = edit(1)
""")
        # The implicit read passes the whole receiver, even if the body
        # of the called method only reads the other field.
        self.reject(PAIR + SET + MAIN + """
fn right(self:Pair)->usize = self.right.n
fn bad(mut self:Pair)->Unit = set(mut self.left.n,right())
""")
        self.reject(MAIN + """
fn clear_if(mut b:Bytes,flag:Bool)->Unit = ()
fn bad(mut self:Bytes)->Unit = clear_if(mut self,contains(32))
""", reason=b"overlapping access")

    def test_implicit_copy_before_a_loan_and_similarly_named_siblings(self):
        self.check(SET + """
type Fields = {a:usize,ab:usize}
fn from_copy(self:Fields,mut value:usize)->Unit = { value = self.a+self.ab }
fn relay(mut self:Fields)->Unit = {
  from_copy(mut self.a)
  set(mut self.ab,self.a+1)
}
fn main()->Unit = {
  let mut x = Fields(5,2)
  relay(mut x)
  print_num(x.a)
  print_num(x.ab)
}
""", b"7\n8\n")

    def test_view_requires_a_snapshot_and_builtin_push_can_be_an_expression(self):
        source = """
fn save(mut dst:Bytes,src:Bytes)->Unit = { dst = src }
fn saved()->Result[Unit,Bytes] = {
  let mut v = byte_vec()
  Ok(vec_push(mut v,1))
}
fn main()->Unit = {
  let mut v = byte_vec()
  vec_extend(mut v,"abc")
  let mut text = ""
  {
    let w = vec_view(v)
    save(mut text,view_bytes(w))
  }
  vec_clear(mut v)
  vec_extend(mut v,"xyz")
  print_line(text)
  match saved() { Ok => print_line("ok"), Err(e) => print_line(e) }
}
"""
        self.check(source, b"abc\nok\n")
        self.reject(source.replace("view_bytes(w)", "w"))
        self.reject(source.replace("mut text,view_bytes(w)", 'mut w,"x"'))

    def test_whole_values_through_union_and_result_arms(self):
        self.check("""
type Step = Ready(usize) | Done
fn finish(mut step:Step,mut r:Result[usize,Bytes])->Unit = {
  match step {
    Ready(n) => {
      step = Done
      r = Ok(n)
      return ()
    },
    Done => { r = Err("done") }
  }
}
fn initial()->Result[usize,Bytes] = Err("empty")
fn show(r:Result[usize,Bytes])->Unit = match r {
  Ok(n) => print_num(n),
  Err(e) => print_line(e)
}
fn main()->Unit = {
  let mut step = Ready(42)
  let mut r = initial()
  finish(mut step,mut r)
  show(r)
  finish(mut step,mut r)
  show(r)
}
""", b"42\ndone\n")

    def test_fallible_argument_precedes_the_writer(self):
        self.check("""
fn amount(ok:Bool)->Result[usize,Bytes] = if ok then Ok(8) else Err("stop")
fn store(mut n:usize,value:usize)->Unit = {
  print_line("store")
  n = value
}
fn run(ok:Bool)->Result[usize,Bytes] = {
  let mut n = 1
  store(mut n,amount(ok)?)
  Ok(n)
}
fn main()->Unit = {
  for i in 0..2 {
    match run(i==1) { Ok(n) => print_num(n), Err(e) => print_line(e) }
  }
}
""", b"stop\nstore\n8\n")

    def test_mutated_bytes_invalidate_the_original_range(self):
        self.check("""
fn clear(mut s:Bytes)->Unit = { s = "" }
fn visit(mut s:Bytes)->Unit = {
  for i in 0..s.len {
    clear(mut s)
    write_byte(s[i])
  }
}
fn main()->Unit = {
  let mut data = "abc"
  visit(mut data)
}
""", b"", error=b"index out of range")

    def test_imported_writer_keeps_mode_and_nominal_identity(self):
        (self.work / "account.slop").write_text("""
pub type Id = {n:usize}
pub fn replace(mut id:Id,n:usize)->Unit = { id = Id(n) }
""")
        path = self.work / "main.slop"
        source = """use account.{Id,replace}
type Boxed = {id:Id}
fn main()->Unit !{io,state} = {
  let mut b = Boxed(Id(1))
  replace(mut b.id,2)
  print_num(b.id.n)
}
"""
        path.write_text(source)
        self.check("", b"2\n", "--file", path)
        other = source.replace("type Boxed", "type Other = {n:usize}\ntype Boxed")
        for invalid in (source.replace("mut b.id", "b.id"), source.replace(",state", ""),
                        other.replace("id:Id", "id:Other").replace("Id(1)", "Other(1)")):
            path.write_text(invalid)
            self.reject("", "--file", path)

    def test_overlap_includes_prefixes_and_nested_reads(self):
        prefix = PAIR + TRANSFER + SET + """
fn both(mut cell:Cell,mut n:usize)->Unit = ()
fn reverse(mut n:usize,mut cell:Cell)->Unit = ()
fn read_pair(mut n:usize,p:Pair)->Unit = ()
fn value(c:Cell)->usize = c.n
fn main()->Unit = {
  let mut p = Pair(Cell(3),Cell(7))
"""
        for call in (
            "transfer(mut p.left.n,mut p.left.n,1)",
            "transfer(mut p.left.n,mut p.right.n,p.right.n)",
            "both(mut p.left,mut p.left.n)",
            "reverse(mut p.left.n,mut p.left)",
            "read_pair(mut p.left.n,p)",
            "set(mut p.left.n,p.left.n)",
            "set(mut p.left.n,(p.left).n)",
            "set(mut p.left.n,value(p.left))",
            "set(mut p.left.n,if false then p.left.n else 0)",
            "set(mut p.left.n,1+value(Cell(p.left.n)))",
        ):
            with self.subTest(call=call):
                self.reject(prefix + call + "\n}")

    def test_borrowed_bytes_block_index_slice_and_length_reads(self):
        prefix = """
fn resize(mut b:Bytes,n:usize)->Unit = ()
fn replace(mut b:Bytes,v:Bytes)->Unit = ()
fn main()->Unit = {
  let mut s = "abc"
"""
        for call in (
            "resize(mut s,s.len)", "resize(mut s,(s).len)", "resize(mut s,widen(s[0]))",
            "replace(mut s,s[0..1])", "replace(mut s,s)",
        ):
            with self.subTest(call=call):
                self.reject(prefix + call + "\n}")

    def test_only_writable_named_places_in_the_exact_mode(self):
        prefix = PAIR + SET + """
fn value(n:usize)->usize = n
fn main()->Unit = {
  let mut p = Pair(Cell(1),Cell(2))
  let fixed = p
  let mut s = "x"
"""
        for statement in (
            "set(p.left.n,3)", "set(mut fixed.left.n,3)", "set(mut absent,1)",
            "set(mut p.missing,1)", "set(mut p.left,1)", "set(mut s.len,1)",
            "set(mut s[0],1)", "set(mut (p.left.n),1)", "set(mut value(1),2)",
            "set(mut p.left.n+1,2)", "set(mut p.left.n,mut p.right.n)",
            "fixed.left.n = 3", "for i in 0..2 { set(mut i,0) }",
        ):
            with self.subTest(statement=statement):
                self.reject(prefix + statement + "\n}")
        self.reject(MAIN + SET + "fn bad(x:usize)->Unit = set(mut x,1)")
        self.reject(MAIN + "fn edit(mut x:Bytes)->Unit = ()\n"
                    "fn bad(in x:[u8])->Unit = edit(mut x)")

    def test_state_effect_and_statement_only_calls(self):
        idle = "fn idle(mut x:usize)->Unit = ()\n"
        self.reject(SCANNER + "fn compile(mut self:Compiler)->Unit = ()\n" + idle,
                    "--compiler", reason=b"parameter")
        self.reject("fn idle(mut x:usize)->Unit !{} = ()\n" + MAIN, reason=b"missing effect")
        self.reject(idle + "fn main()->Unit !{} = { let mut n=0\nidle(mut n) }",
                    reason=b"missing effect")
        self.reject(idle + MAIN + """
fn bad()->Result[Unit,Bytes] = {
  let mut n = 0
  Ok(idle(mut n))
}
""", reason=b"statement")
        (self.work / "item").write_bytes(b"x")
        self.check(idle + """
fn visit(c:usize,p data:Bytes)->usize = {
  let mut n = c
  idle(mut n)
  n
}
fn main()->Unit = print_num(sum_files("item",0,1,7,visit))
""", b"7\n")

    def test_opaque_handles_and_unshareable_payloads(self):
        for typ in ("Buffer", "Words", "WordMap", "PathTree", "Pattern", "ByteView",
                    "Result[Words,usize]", "Result[usize,WordMap]", "Outer", "State"):
            with self.subTest(typ=typ):
                self.reject(MAIN + "type Outer = {inner:State}\ntype State = Live(Buffer) | Empty\n"
                            f"fn bad(mut value:{typ})->Unit = ()")


class NativeMutTests(MutChecks, unittest.TestCase):
    compiler = [ROOT / "build/slopc"]

    def test_nested_field_updates_and_copying_before_a_later_write(self):
        self.check(PAIR + """
type Table = {rows:Vec[Pair],top:usize}
type Choice = Reset | Keep
fn update(mut data:Table,choice:Choice)->Unit !{state} = {
 data.rows[0].left.n=data.rows[0].right.n+1
 data.top=match choice { Reset => 0, Keep => data.rows[0].left.n }
}
fn pair(p:Pair,v:usize)->usize = p.left.n+v
fn main()->Unit = {
 let mut p=Pair(Cell(3),Cell(9))
 let mut t=Table(Vec[Pair](),1)
 t.rows.push(p)
 update(mut t,Keep)
 print_num(t.top)
 print_num(t.rows[0].right.n)
 print_num(pair(p,match Reset { Reset => { p.left.n=6
  4 }, Keep => 0 }))
 print_num(p.left.n)
}
""", b"10\n9\n7\n6\n")

    def test_field_updates_require_writable_storage_and_non_escaping_values(self):
        prefix = PAIR + """
type Data = {buf:Vec[usize],cell:Cell,s:Bytes}
type Name = {text:Bytes}
fn grow(mut xs:Vec[Cell])->usize = {
 xs.push(Cell(0))
 1
}
fn main()->Unit = {
 let mut r=Data(Vec[usize](),Cell(2),"old")
 let mut xs=Vec[Cell]()
 xs.push(Cell(3))
 let mut names=Vec[Name]()
 names.push(Name("old"))
"""
        for body in (
                "r.cell.n=false", "r.missing=1", "r.buf=Vec[usize]()", "r.buf.len=9", "r.s.len=0",
                "xs.len=1", "xs[0].n=grow(mut xs)", "xs[grow(mut xs)].n=1", "Cell(1).n=0",
                "let view=xs.view()\nxs[0].n=2\nprint_num(view[0].n)", "let v=xs.view()\nv[0].n=2",
                "let t=move(r)\nr.cell.n=0", "let t=move(xs)\nxs[0].n=0",
                "scratch { r.s=number_text(1) }", "scratch { names[0].text=number_text(2) }"):
            with self.subTest(body=body):
                self.reject(prefix + body + "\n}")
        self.check(prefix + """let v=xs.view()
 print_num(v[0].n)
 xs[0].n=4
 let w=r.buf.view()
 scratch { r.cell.n=xs[0].n }
 print_num(r.cell.n+w.len)
}
""", b"3\n4\n")
        self.reject(PAIR + "fn bad(in xs:Vec[Cell])->Unit = { xs[0].n=2 }\n" + MAIN)
        self.reject(PAIR + "fn bad(in xs:[Cell])->Unit = { xs[0].n=2 }\n" + MAIN)

    def test_read_only_record_abi_recursion_callbacks_and_aliases(self):
        source = """
type Big = {a:usize,b:usize,c:usize,d:usize,e:usize}
type Small = {n:usize}
type Step = static fn(Big)->usize !{}
type Read = fn(Big)->usize !{}
fn apply(f:Read,b:Big)->usize = f(b)
fn get(b:Big)->usize = b.a
fn small(s:Small)->usize = s.n
fn rec(self:Big,n:usize)->usize = if n==0 then get(self) else rec(n-1)
fn before(b:Big,mut dst:Big)->usize = {
 dst.a=77
 b.a
}
fn main()->Unit = {
 let mut b=Big(1,2,3,4,5)
 let saved=b
 let f:Step=get
 print_num(before(b,mut b))
 print_num(rec(b,3))
 print_num(apply(get,b))
 print_num(f(b))
 print_num(apply(|x| saved.a+x.a,b))
 print_num(get(Big(8,0,0,0,0)))
}
"""
        self.check(source, b"1\n77\n77\n77\n78\n8\n")
        code = self.compile(source).stdout
        self.assertIn(b"sl_get(const ty_Big *ref_b)", code)
        self.assertIn(b"sl_rec(&v_b,", code)
        self.assertIn(b"sl_small(ty_Small v_s)", code)
        self.assertIn(b"sl_before(ty_Big v_b, ty_Big *slot_dst)", code)

    def test_structured_errors_locate_the_offending_access(self):
        prefix = "// 🦕\r\n" + PAIR + SET + TRANSFER + """
fn read(self:Pair)->usize = self.right.n
fn probe(mut self:Pair)->Unit = {
  let fixed = self
"""
        for call, code, span in (
            ("set(mut self.left.n,self.left.n)", "loan_conflict", "self.left.n"),
            ("set(mut self.left.n,read())", "loan_conflict", "read()"),
            ("transfer(mut self.left.n,mut self.left.n,1)", "loan_conflict", "mut self.left.n"),
            ("set(mut fixed.left.n,1)", "borrow_mode", "mut fixed.left.n"),
            ("set(mut self.left,1)", "argument_type", "mut self.left"),
        ):
            with self.subTest(call=call):
                source = prefix + call + "\n}\n" + MAIN
                result = self.compile(source, "--json")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout, b"")
                err = json.loads(result.stderr)
                start = source.encode().rindex(span.encode())
                self.assertEqual((err["code"], err["start"], err["end"]),
                                 (code, start, start + len(span)))


class PythonMutTests(MutChecks, unittest.TestCase):
    compiler = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]

    def test_the_reference_compiler_only_returns_unit(self):
        self.reject("fn bad(mut n:usize)->usize = n\n" + MAIN)


if __name__ == "__main__":
    unittest.main()
