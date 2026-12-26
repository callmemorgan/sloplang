"""Run owned vector and record combinations, and reject unsafe aliases."""

import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest

from bootstrap.sources import compiler_path
from bootstrap.test_compiler import ROOT

SLOPC = compiler_path()

HELPERS = """
type Box[T] = {value:T}
type Grid[T] = {rows:Vec[Vec[T]]}
fn size[T](in xs:Vec[T])->usize = xs.len
fn grid_size[T](in grid:Grid[T])->usize = grid.rows.len
fn raw_size[T](in value:T)->usize = value.len
fn row(n:usize)->Vec[usize] = {
  let mut xs=Vec[usize]()
  xs.push(n)
  move(xs)
}
fn read(in xs:Vec[usize])->usize = xs[0]
fn see(in xs:Vec[usize],n:usize)->usize = xs.len+n
fn borrow(in xs:Vec[usize],mut all:Vec[Vec[usize]])->Unit = ()
"""
SETUP = """let mut m=Vec[Vec[usize]]()
m.push(row(3))
m.push(row(4))
"""


class NestedVectors(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def compile(self, source):
        p = subprocess.run([SLOPC, "--json"], input=source.encode(), capture_output=True, timeout=10)
        self.assertEqual((p.returncode, p.stderr), (0, b""), p.stderr)
        return p.stdout

    def reject(self, source, code=None):
        p = subprocess.run([SLOPC, "--json"], input=source.encode(), capture_output=True, timeout=10)
        self.assertEqual((p.returncode, bool(p.stdout)), (1, False), (source, p.stderr))
        issue = json.loads(p.stderr)
        self.assertEqual(issue["category"], "compile", issue)
        if code:
            self.assertEqual(issue["code"], code, issue)
        return issue

    def run_slop(self, source, expected, *, allocations=None):
        c = self.compile(source)
        exe = self.work / "test"
        cc = shlex.split(os.environ.get("CC", "cc"))
        subprocess.run([*cc, "-std=c11", "-O1", "-I", ROOT / "bootstrap", "-pthread", "-pedantic",
                        "-Wall", "-Wextra", "-Werror", "-DSLOP_VEC_TRACE", "-x", "c", "-", "-lm",
                        "-o", exe], input=c, check=True, timeout=60)
        p = subprocess.run([exe], capture_output=True, timeout=10)
        self.assertEqual((p.returncode, p.stdout), (0, expected), p.stderr[-512:])
        balance = total = 0
        for line in p.stderr.splitlines():
            self.assertIn(line, (b"vec alloc", b"vec free"))
            if line == b"vec alloc":
                balance += 1
                total += 1
            else:
                balance -= 1
            self.assertGreaterEqual(balance, 0)
        self.assertGreater(total, 0)
        self.assertEqual(balance, 0)
        if allocations is not None:
            self.assertEqual(total, allocations)
        return c

    def test_concrete_ownership_per_specialization_and_mixed_drop(self):
        self.run_slop(HELPERS + """
fn main()->Unit = {
  let plain=Box(3)
  let copied=plain
  print_num(copied.value)
  let mut values=Vec[Box[Vec[usize]]]()
  for i in 0..130 {
    let xs=row(i)
    values.push(Box(move(xs)))
  }
  print_num(raw_size(values))
  values[1].value.push(9)
  print_num(values[1].value[1])
  values.set(2,Box[Vec[usize]](row(7)))
  print_num(read(values[2].value))
  let last=values.pop()
  values.clear()
  print_num(last.value[0])
  values.push(Box(row(88)))
  let mut nested=Vec[Vec[Box[Vec[usize]]]]()
  nested.push(move(values))
  nested[0][0].value.set(0,42)
  print_num(nested[0][0].value[0])
}
""", b"3\n130\n9\n7\n129\n42\n", allocations=134)

    def test_nested_helpers_replacement_clear_and_disjoint_fields(self):
        self.run_slop(HELPERS + """
type Pair = {left:Vec[Vec[usize]],right:Vec[Vec[usize]]}
fn append[T](mut dst:Vec[Vec[T]],value:T)->Unit = dst[0].push(value)
fn make[T]()->Vec[T] = Vec[T]()
fn main()->Unit = {
  let mut p=Pair(make[Vec[usize]](),Vec[Vec[usize]]())
  p.left.push(row(5))
  p.right.push(row(8))
  append(mut p.left,9)
  {
    let view=p.left[0].view()
    p.right[0].clear()
    p.right.set(0,row(view[1]))
    print_num(view[0])
  }
  p.left.push(p.right.pop())
  print_num(p.left[1][0])
  let mut grid=Grid(Vec[Vec[usize]]())
  grid.rows.push(p.left.pop())
  print_num(grid_size(grid))
  print_num(size(grid.rows[0]))
  print_num(p.left[0].pop())
}
""", b"5\n9\n1\n1\n9\n")

    def test_index_order_and_lifetime_during_fallible_operations(self):
        self.run_slop(HELPERS + """
fn step(n:usize)->usize = {
  print_num(n)
  0
}
fn ask(ok:Bool)->Result[usize,Bytes] = if ok then Ok(0) else Err("stopped")
fn get(ok:Bool)->Result[Vec[Vec[usize]],Bytes] = {
  let mut m=Vec[Vec[usize]]()
  m.push(row(5))
  m[step(1)].set(step(2),step(3))
  print_num(m[step(4)][step(5)])
  m[ask(ok)?].push(step(6))
  m[0].set(ask(ok)?,7)
  Ok(move(m))
}
fn run(ok:Bool)->Unit = match get(ok) {
  Ok(grid) => print_num(grid[0][0]),
  Err(message) => print_line(message)
}
fn main()->Unit = {
  run(false)
  run(true)
}
""", b"1\n2\n3\n4\n5\n0\nstopped\n1\n2\n3\n4\n5\n0\n6\n7\n", allocations=4)

    def test_bytevec_pop_and_early_loop_exit(self):
        self.run_slop(HELPERS + """
fn bytes(n:u8)->ByteVec = {
  let mut v=byte_vec()
  vec_push(mut v,n)
  move(v)
}
fn main()->Unit = {
  for i in 0..8 {
    let mut xs=Vec[ByteVec]()
    xs.push(bytes(65))
    xs[0].push(66)
    if i==0 { continue }
    xs.set(0,bytes(67))
    let saved=xs.pop()
    print_view(vec_view(saved))
    if i==1 { break }
  }
  let mut more=Vec[ByteVec]()
  more.push(bytes(68))
  print_num(more[0][0])
  print_num(vec_len(more[0]))
}
""", b"C68\n1\n", allocations=7)

    def test_cleanup_on_failed_try_after_transfer(self):
        self.run_slop(HELPERS + """
type Pair = {one:Vec[usize],two:usize}
fn fail()->Result[usize,Bytes] = Err("oops")
fn read_all()->Result[Unit,Bytes] = {
  let mut outer=Vec[Pair]()
  let xs=row(42)
  outer.push(Pair(move(xs),fail()?))
  Ok()
}
fn main()->Unit = match read_all() {
  Ok => print_line("bad"),
  Err(e) => print_line(e)
}
""", b"oops\n", allocations=1)

    def test_views_moves_and_borrows(self):
        prefix = HELPERS + "fn main()->Unit = {\n" + SETUP
        for bad, code in (
            ("let copy=m[0]", None),
            ("let x=Box(m[0])", None),
            ("let x=move(m[0])", None),
            ("m.push(m[0])", None),
            ("m.set(0,m[1])", None),
            ("let x=row(42)\nm.push(move(x))\nprint_num(x.len)", "use_after_move"),
            ("let x=row(42)\nm.set(0,move(x))\nlet y=move(x)", "use_after_move"),
            ("let x=row(42)\nif true { m.push(move(x)) }", None),
            ("let x=row(42)\nfor i in 0..2 { m.push(move(x)) }", None),
            ("let v=m[0].view()\nm.push(row(1))\nprint_num(v[0])", "live_view"),
            ("let v=m[0].view()\nm[1].clear()\nprint_num(v[0])", "live_view"),
            ("let v=m[0].view()\nlet x=move(m)\nprint_num(v[0])", "live_view"),
            ("let w=m.view()\nw[0].push(3)", "borrow_mode"),
            ("let w=m.view()\nlet x=w[0]", None),
            ("let x=see(m[0],m[1].pop())", "loan_conflict"),
            ("borrow(m[0],mut m)", "loan_conflict"),
            ("m[0].push(m[1].pop())", "loan_conflict"),
            ("let x=m[0][m[1].pop()]", "loan_conflict"),
            ("m[0].set(m[0].len,m[0].pop())", "loan_conflict"),
            ("let x=m[false][0]", None),
            ("let x=m[0][false]", None),
            ("let x=m[0][0][0]", None),
            ("let saved=move(m)\nprint_num(m[0][0])", "use_after_move"),
            ("let boxes=Vec[Vec[Bytes]]()\nboxes[0].push(\"oops\")", "borrow_mode"),
        ):
            with self.subTest(bad=bad):
                self.reject(prefix + bad + "\n}", code)
        self.compile(prefix + "m[0].push(m[1][0])\n m[0].set(m[0].len-1,1)\n}")
        for write in ("m.push(row(1))", "m[1].clear()", "let x=move(m)"):
            with self.subTest(after_last_read=write):
                self.compile(prefix + "let v=m[0].view()\nprint_num(v[0])\n" + write + "\n}")

    def test_no_hidden_owners_or_escaped_scratch_storage(self):
        for bad in [
            "type Loop = {nodes:Vec[Loop]}",
            "type A = {bs:Vec[B]}\ntype B = {a:A}",
            "type Holder = {v:Buffer}\nfn bad()->Vec[Vec[Holder]] = Vec[Vec[Holder]]()",
            "type U[T] = Item(T)\nfn bad()->U[Vec[usize]] = Item(row(1))",
            "type Task[T] = fn(T)->Unit !{}\nfn bad(x:Task[ByteVec])->Unit = ()",
            "fn bad(in x:Vec[Vec[usize]])->Unit = x[0].clear()",
            "fn bad(in x:Vec[Vec[usize]])->Vec[usize] = x[0]",
            "fn bad(in x:Vec[Vec[usize]])->Vec[usize] = move(x[0])",
            "fn bad(in x:Vec[Vec[usize]])->Unit = { let copy=Box(x[0]) }",
            "fn bad(in x:Vec[Vec[usize]])->Unit = { let v=x[0].view()\nlet bad=Box(v) }",
            "fn bad(in x:Vec[Vec[usize]])->Unit = { let z=Vec[ByteView]() }",
            "fn bad()->Vec[Vec[Bytes]] = { scratch { let xs=Vec[Vec[Bytes]]()\n"
            "return move(xs) }\nVec[Vec[Bytes]]() }",
            "fn bad(mut xs:Vec[Vec[Bytes]])->Unit = { scratch { xs[0].push(number_text(1)) } }",
            "fn bad(mut xs:Vec[Vec[Bytes]])->Unit = { scratch { let mut v=Vec[Bytes]()\n"
            "v.push(number_text(1))\nxs.push(move(v)) } }",
        ]:
            with self.subTest(bad=bad):
                self.reject(HELPERS + bad + "\nfn main()->Unit = ()\n")

    def test_value_and_owner_instances_keep_separate_layouts_even_in_forward_references(self):
        self.run_slop("""
type Container = {b:Box[Table]}
fn read(in xs:Vec[Container])->usize = xs[0].b.value.ids[0]
type Box[T] = {value:T}
type Table = {ids:Vec[usize]}
fn main()->Unit = {
  let mut xs=Vec[Container]()
  let mut q=Vec[usize]()
  q.push(4)
  xs.push(Container(Box(Table(move(q)))))
  xs[0].b.value.ids.set(0,8)
  print_num(read(xs))
  let x=Box(4)
  let y=x
  print_num(y.value)
}
""", b"8\n4\n", allocations=2)

    def test_value_push_and_nested_pop_do_not_duplicate_index_evaluation(self):
        self.run_slop(HELPERS + """
fn log(n:usize)->usize = {
  print_num(n)
  0
}
fn main()->Unit = {
  let mut m=Vec[Vec[Vec[usize]]]()
  m.push(Vec[Vec[usize]]())
  m[log(1)].push(row(8))
  m[log(2)][log(3)].push(log(4))
  print_num(m[log(5)][log(6)][log(7)])
  let xs=m[log(8)].pop()
  print_num(xs[0])
}
""", b"1\n2\n3\n4\n5\n6\n7\n8\n8\n8\n", allocations=3)

    def test_transpose_example_on_ragged_and_binary_rows(self):
        import random
        code = self.compile((ROOT / "examples/transpose.slop").read_text())
        exe = self.work / "transpose"
        subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-I", ROOT / "bootstrap",
                        "-pthread", "-x", "c", "-", "-lm", "-o", exe], input=code, check=True, timeout=60)
        rng = random.Random(1701)
        inputs = [b"", b"\n", b"a", b"dog\ncat\n", b"\n\n\n", b"\0z\n\n\xff\n\n"]
        inputs.extend(b"\n".join(rng.randbytes(rng.randrange(50)) for _ in range(rng.randrange(80)))
                      for _ in range(25))
        for src in inputs:
            rows = src.split(b"\n")
            if not rows[-1]:
                rows.pop()
            want = b"".join(bytes(row[i] if len(row) > i else 32 for row in rows) + b"\n"
                            for i in range(max(map(len, rows), default=0)))
            self.assertEqual(subprocess.check_output([exe], input=src, timeout=5), want)

    def test_phantom_parameters_do_not_introduce_storage(self):
        prefix = """
type Phantom[T] = {id:usize}
type Container = {tag:Phantom[Vec[usize]]}
type More[T] = {tag:Phantom[Vec[T]]}
"""
        source = prefix + """fn main()->Unit = {
  let x=Container(Phantom[Vec[usize]](1))
  let y=x
  let m=More[usize](Phantom[Vec[usize]](2))
  let n=m
  let mut cs=Vec[Container]()
  cs.push(y)
  print_num(cs[0].tag.id+n.tag.id)
}
"""
        self.run_slop(source, b"3\n", allocations=1)
        issue = self.reject(prefix + """type Broken[T] = {field:Phantom[T,Vec[T]]}
fn main()->Unit = ()
""")
        self.assertIn("number of type arguments", issue["message"])
