"""Compile and run Vec[T] programs with the native Slop compiler."""

from pathlib import Path
import random
import subprocess
import tempfile
import unittest

from bootstrap.program_test import STRICT, build_c
from bootstrap.sources import compiler_path
from bootstrap.test_ownership import ALLOC, FREE


NODE = "type NodeId = {raw:usize}\n"
LOANS = """
fn append[T](mut xs:Vec[T],x:T)->Unit !{state,alloc} = xs.push(x)
fn first[T](in xs:Vec[T])->T !{} = xs[0]
"""


class NativeVectorPrograms(unittest.TestCase):
    compiler = compiler_path()

    def build(self, source, trace=False):
        result = subprocess.run([self.compiler], input=source.encode(), capture_output=True,
                                timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        exe = Path(self.enterContext(tempfile.TemporaryDirectory())) / "program"
        flags = ["-DSLOP_VEC_TRACE"] if trace else []
        build_c(exe, result.stdout, *STRICT, *flags)
        return exe

    def check(self, source, output, trace=None):
        exe = self.build(source, trace is not None)
        run = subprocess.run([exe], input=b"", capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, output)
        self.assertEqual(run.stderr, trace or b"")

    def test_byte_vectors_have_the_same_methods_everywhere(self):
        self.check("""
type Page = {bytes:ByteVec}
fn fill(mut b:ByteVec,n:usize)->Unit = { for i in 0..n { b.push(u8(65+i)) } }
fn mark(mut b:ByteVec)->Unit = b.set(0,42)
fn early(mut b:ByteVec,stop:Bool)->usize = {
 b.push(33)
 if stop { return b.len }
 let last=b.pop()
 usize(last)
}
fn main()->Unit = {
 let mut b=byte_vec()
 b.push(90)
 fill(mut b,3)
 mark(mut b)
 print_line(b)
 let last=b.pop()
 print_num(usize(last))
 let w=b.view()
 print_bytes(w)
 print_num(w.len)
 print_num(early(mut b,true))
 print_num(early(mut b,false))
 let mut p=Page(move(b))
 p.bytes.push(90)
 print_line(p.bytes)
 p.bytes.clear()
 print_num(p.bytes.len)
}
""", b"*ABC\n67\n*AB3\n4\n33\n*AB!Z\n0\n")
        for body, reason in (
                ("let b=byte_vec()\n b.push(1)", b"cannot borrow an immutable place"),
                ("let mut b=byte_vec()\n let w=b.view()\n b.push(1)\n print_num(w.len)", b"live view"),
                ("let mut b=byte_vec()\n b.push(300)", b""),
                ('let mut b=byte_vec()\n b.push("a")', b"type mismatch"),
                ("let mut b=byte_vec()\n let x=b.swap_remove(0)", b"unknown Vec method"),
                ("let mut b=byte_vec()\n b.push(b.pop())", b"overlapping access"),
                ("let mut b=byte_vec()\n let c=move(b)\n b.push(1)", b"use after move")):
            with self.subTest(body=body):
                run = subprocess.run([self.compiler], input=f"fn main()->Unit = {{\n {body}\n}}".encode(),
                                     capture_output=True, timeout=10)
                self.assertEqual((run.returncode, run.stdout), (1, b""))
                self.assertIn(reason, run.stderr)

    def test_growth_order_and_scoped_views(self):
        ordered = b"".join(f"{i}\n".encode() for i in range(4097))
        self.check(NODE + """
fn main()->Unit !{alloc,state,io} = {
  let mut ids = Vec[NodeId]()
  {
    let empty = ids.view()
    print_num(empty.len)
  }
  for i in 0..4097 { ids.push(NodeId(i)) }
  print_num(ids.len)
  {
    let w = ids.view()
    let other = ids.view()
    for i in 0..w.len {
      let item = w[i]
      print_num(item.raw)
    }
    let saved = other[256]
    print_num(saved.raw)
  }
  let original = ids[256]
  ids.set(256,NodeId(9000))
  let updated = ids[256]
  print_num(original.raw)
  print_num(updated.raw)
  let last = ids.pop()
  print_num(last.raw)
  print_num(ids.len)
  ids.clear()
  print_num(ids.len)
  ids.push(NodeId(11))
  let reused = ids[0]
  print_num(reused.raw)
}
""", b"0\n4097\n" + ordered + b"256\n256\n9000\n4096\n4096\n0\n11\n", ALLOC + FREE)

    def test_generic_loans_reborrow_and_write_back_after_growth(self):
        self.check(NODE + LOANS + """
fn fill(mut ids:Vec[NodeId])->Unit !{alloc,state} = {
  for i in 1..4097 { append(mut ids,NodeId(i)) }
}
fn last[T](in xs:Vec[T])->T !{} = {
  let w = xs.view()
  w[w.len-1]
}
fn main()->Unit !{alloc,state,io} = {
  let mut ids = Vec[NodeId]()
  append[NodeId](mut ids,NodeId(7))
  fill(mut ids)
  let frozen = move(ids)
  let a = first(frozen)
  let b = last[NodeId](frozen)
  print_num(a.raw)
  print_num(b.raw)
  let mut bytes = Vec[u8]()
  append(mut bytes,255)
  append[u8](mut bytes,65)
  print_num(widen(first[u8](bytes)))
  print_num(widen(last(bytes)))
}
""", b"7\n4096\n255\n65\n", ALLOC * 2 + FREE * 2)

    def test_nested_generic_records_and_sums_keep_value_semantics(self):
        self.check(NODE + LOANS + """
type Pair[A,B] = {left:A,right:B}
type Option[T] = None | Some(T)
fn show(value:Option[Pair[NodeId,u8]])->Unit = match value {
  Some(pair) => {
    print_num(pair.left.raw)
    print_num(widen(pair.right))
  },
  None => print_line("empty")
}
fn main()->Unit = {
  let mut items = Vec[Option[Pair[NodeId,u8]]]()
  items.push(Some(Pair(NodeId(8),255)))
  append(mut items,None)
  let saved = first(items)
  items.set(0,Some(Pair(NodeId(42),0)))
  {
    let w = items.view()
    show(w[0])
    show(w[1])
  }
  let removed = items.pop()
  items.clear()
  show(removed)
  show(saved)
}
""", b"42\n0\nempty\nempty\n8\n255\n")

    def test_byte_snapshots_outlive_both_kinds_of_owner(self):
        self.check("""
fn saved()->Bytes = {
  let mut parts = Vec[Bytes]()
  {
    let mut text = byte_vec()
    vec_extend(mut text,"alpha")
    parts.push(vec_bytes(text))
    vec_clear(mut text)
    vec_extend(mut text,"beta")
    parts.push(vec_bytes(text))
  }
  err_line("released source")
  let w = parts.view()
  print_line(w[1])
  w[0]
}
fn main()->Unit = print_line(saved())
""", b"beta\nalpha\n", ALLOC * 2 + FREE + b"released source\n" + FREE)

    def test_mutations_and_arguments_run_once_in_source_order(self):
        self.check("""
fn tick(n:usize)->usize !{io} = {
  print_num(n)
  n
}
fn report(a b:usize)->Unit !{io} = {
  print_num(a)
  print_num(b)
}
fn before_clear(n:usize,done:Result[Unit,usize])->Unit !{io} = print_num(n)
fn reset(mut xs:Vec[usize])->Unit !{state} = {
  let last = xs.pop()
  xs.set(0,last)
  xs.clear()
}
fn main()->Unit !{alloc,state,io} = {
  let mut xs = Vec[usize]()
  xs.push(tick(5))
  xs.push(6)
  xs.push(7)
  xs.set(tick(1),tick(8))
  print_num(xs[tick(1)])
  report(xs.len,xs.pop())
  report(xs.pop(),xs.pop())
  print_num(xs.len)
  xs.push(10)
  xs.push(11)
  reset(mut xs)
  print_num(xs.len)
  xs.push(12)
  before_clear(xs.len,Ok(xs.clear()))
  print_num(xs.len)
}
""", b"5\n1\n8\n1\n8\n3\n7\n8\n5\n0\n0\n1\n0\n")

    def test_loop_jumps_and_early_return_release_only_exited_scopes(self):
        jump = ALLOC + FREE
        early = ALLOC + jump * 2 + FREE
        normal = ALLOC + jump + ALLOC + b"body\n" + FREE + jump + b"tail\n" + FREE
        self.check("""
fn find(stop:Bool)->usize = {
  let mut outer = Vec[usize]()
  outer.push(20)
  for i in 0..4 {
    let mut inner = Vec[usize]()
    inner.push(i)
    let w = inner.view()
    if i==0 then { continue } else ()
    if stop then { return outer[0]+w[0] } else ()
    if i==2 then { break } else ()
    err_line("body")
  }
  err_line("tail")
  outer[0]
}
fn main()->Unit = {
  print_num(find(true))
  err_line("between")
  print_num(find(false))
}
""", b"21\n20\n", early + b"between\n" + normal)

    def test_return_move_and_propagate_owned_results(self):
        missing = ALLOC + FREE + b"done\n"
        stopped = ALLOC * 2 + FREE * 2 + b"done\n"
        success = ALLOC * 2 + FREE + b"inside\n" + FREE + b"done\n"
        self.check(NODE + """
fn make()->Vec[NodeId] !{alloc,state} = {
  let mut ids = Vec[NodeId]()
  ids.push(NodeId(3))
  move(ids)
}
fn start(ok:Bool)->Result[Vec[NodeId],Bytes] = {
  if !ok then { return Err("missing") } else ()
  Ok(make())
}
fn next(ok:Bool)->Result[NodeId,Bytes] = if ok then Ok(NodeId(7)) else Err("stopped")
fn load(ready finish:Bool)->Result[Vec[NodeId],Bytes] = {
  let mut local = Vec[usize]()
  local.push(1)
  let original = start(ready)?
  let mut ids = move(original)
  ids.push(next(finish)?)
  Ok(move(ids))
}
fn run(ready finish:Bool)->Unit = {
  match load(ready,finish) {
    Ok(ids) => {
      for i in 0..ids.len {
        let id = ids[i]
        print_num(id.raw)
      }
      err_line("inside")
    },
    Err(msg) => print_line(msg)
  }
  err_line("done")
}
fn main()->Unit = {
  run(false,true)
  run(true,false)
  run(true,true)
}
""", b"missing\nstopped\n3\n7\n", missing + stopped + success)

    def test_owner_view_set_and_pop_check_logical_bounds(self):
        exe = self.build("""
fn main(in data:[u8])->Unit = {
  let mut xs = Vec[usize]()
  xs.push(11)
  let end = xs.len
  if data.len==0 then print_num(xs[end])
  else if data.len==1 then {
    let w = xs.view()
    print_num(w[w.len])
  } else if data.len==2 then xs.set(end,12)
  else if data.len==3 then print_num(xs[usize_max()])
  else {
    xs.clear()
    if data.len==4 then print_num(xs[0]) else print_num(xs.pop())
  }
}
""")
        for i, case in enumerate(("index", "view", "set", "maximum", "cleared", "pop")):
            with self.subTest(case=case):
                run = subprocess.run([exe], input=b"x" * i, capture_output=True, timeout=5)
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertEqual(run.stdout, b"")
                self.assertIn(b"pop from empty vector" if case == "pop" else b"index out of range",
                              run.stderr)

    def test_mixed_operations_match_a_list_after_every_step(self):
        # Mix records with different alignment requirements. Include both
        # repeated growth and many short clear-and-reuse cycles.
        exe = self.build("""
type Item = {value:usize,fraction:f64}
fn add_item[T](mut xs:Vec[T],v:T)->Unit = xs.push(v)
fn build(n:usize)->Item = Item(n,real(n)+0.125)
fn show(x:Item)->Unit = print_num(x.value+real_uint(x.fraction))
fn main(in data:[u8])->Unit = {
 let mut v=Vec[Item]()
 for i in 0..data.len {
  let n=v.len
  let op=widen(data[i])
  if op<138 || n==0 then add_item(mut v,build(i+op))
  else if op<182 then show(v.pop())
  else if op<215 then v.set(i%n,build(op))
  else if op<234 then {
   let w=v.view()
   show(w[i%w.len])
  } else if op<255 then {
   let x=v[i%n]
   v.push(x)
  } else v.clear()
  print_num(v.len)
 }
 let saved=move(v)
 for i in 0..saved.len { show(saved[i]) }
}
""")
        streams = [b"", bytes(range(256))*5, b"\0"*65536 + b"\xb2"*65536,
                   random.Random(349).randbytes(150000), random.Random(34915).randbytes(150000)]
        for data in streams:
            items = []
            expected = []
            for i, op in enumerate(data):
                n = len(items)
                if op < 138 or not n:
                    items.append(i + op)
                elif op < 182:
                    expected.append(2 * items.pop())
                elif op < 215:
                    items[i % n] = op
                elif op < 234:
                    expected.append(2 * items[i % n])
                elif op < 255:
                    items.append(items[i % n])
                else:
                    items.clear()
                expected.append(len(items))
            expected.extend(2*x for x in items)
            output = b"".join(f"{n}\n".encode() for n in expected)
            run = subprocess.run([exe], input=data, capture_output=True, timeout=15)
            self.assertEqual((run.returncode, run.stderr), (0, b""))
            self.assertTrue(run.stdout == output, f"list model mismatch on {len(data)} input bytes")

    def test_set_evaluates_both_arguments_before_bounds_failure(self):
        exe = self.build("""
fn tick(x:usize)->usize = {
  err_line(number_text(x))
  x
}
fn main()->Unit = {
  let mut xs = Vec[usize]()
  xs.set(tick(0),tick(1))
}
""")
        result = subprocess.run([exe], input=b"", capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout), (2, b""))
        self.assertTrue(result.stderr.startswith(b"0\n1\n"), result.stderr)
        self.assertIn(b"vector index out of range", result.stderr)

    def test_generic_owner_factories_and_copyable_result_elements(self):
        self.check("""
fn single[T](x:T)->Vec[T] = {
  let mut xs = Vec[T]()
  xs.push(x)
  move(xs)
}
fn empty[T]()->Vec[T] = Vec[T]()
fn tags()->Vec[Result[usize,Bytes]] = empty()
fn main()->Unit = {
  let mut words = single("plain")
  print_line(words.pop())
  let mut a = tags()
  a.push(Ok(42))
  a.push(Err("absent"))
  for i in 0..a.len {
    match a[i] { Ok(n) => print_num(n), Err(e) => print_line(e) }
  }
  let mut real_numbers = single(1.25)
  real_numbers.push(2.75)
  print_num(real_uint(real_numbers[0]+real_numbers[1]))
}
""", b"plain\n42\nabsent\n4\n", ALLOC * 3 + FREE * 3)


if __name__ == "__main__":
    unittest.main()
