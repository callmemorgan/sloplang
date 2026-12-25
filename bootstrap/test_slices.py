"""Read-only typed slices across calls, generic helpers and lexical scopes."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest

from bootstrap import test_iter
from bootstrap.test_file_input import ROOT


PIPELINE = (ROOT / "examples/pipeline.slop").read_text()
FIELDS = """type Store = {ids:Vec[u32],other:Vec[usize]}
fn mark(i:usize)->usize = {
 write_num(i)
 i
}
fn first(in xs:[u32])->u32 = xs[0]
fn main()->Unit = {
 let mut ids=Vec[u32]()
 ids.push(31)
 ids.push(42)
 let mut store=Store(move(ids),Vec[usize]())
 {
  let window=store.ids[0..2][1..2]
  store.other.push(3)
  print_num(first(window))
  print_num(store.ids[0..2].len)
  print_num(store.ids[mark(0)..mark(2)][mark(1)..mark(2)][mark(0)])
 }
 store.ids.push(53)
 print_num(first(store.ids[2..3]))
 let s="hello"
 print_line(s[0..5][2..4])
 print_num(s[1..3][1])
}
"""
NESTED = """fn mark(n:usize)->usize = {
 write_num(n)
 n
}
fn main()->Unit = {
 let mut rows=Vec[Vec[usize]]()
 let mut row=Vec[usize]()
 row.push(42)
 row.push(73)
 rows.push(move(row))
 {
  let section=rows[mark(0)][mark(1)..mark(2)]
  print_num(section[0])
 }
 rows[0].push(4)
 print_num(rows[0][1..3][1])
}
"""
BYTES = """fn id(in xs:[u8])->Bytes = xs
fn head[T](in xs:[T])->T = xs[0]
fn main()->Unit = {
 let mut bytes=Vec[u8]()
 bytes.push(65)
 bytes.push(66)
 print_num(head(bytes))
 print_num(head[u8](bytes[1..2]))
 print_line(id("ASCII"))
}
"""
INDEXED = """use std.stream.{try_fold_at}
use std.result.{map_error}
use std.arithmetic.{Overflow}
fn end(n:usize)->Result[usize,usize] = if n==0 then Err(11) else Ok(n)
fn limit(in a:[u8])->usize = a.len
fn f(in xs:[u8])->usize = limit(xs)
fn subtotal(in xs:[u32],hi:usize)->Result[u32,usize] =
  xs[1..end(hi)?] |> filter(|x| x>0)
    |> try_fold_at(0,|a x i| map_error(a +? x,|e| i))
fn main()->Unit = {
 let mut xs=Vec[u32]()
 xs.push(1)
 xs.push(3)
 xs.push(0)
 xs.push(4294967295)
 for n in 0..4 {
  let hi=if n==0 then 0 else n+1
  match subtotal(xs,hi) { Ok(v)=>print_num(v),Err(i)=>print_num(i) }
 }
 xs.clear()
 print_num(f("bytes"))
}
"""
HELPERS = """use std.vec.{first,last,copy,extend,get}
use std.option.{Option,unwrap_or}
fn main()->Unit = {
 let mut xs=Vec[u64]()
 for i in 0..5 { xs.push(u64(i)+4294967296) }
 let mut ys=copy(xs[1..4])
 extend(mut ys,xs[4..5])
 xs.clear()
 print_num(unwrap_or(first(ys),0))
 print_num(unwrap_or(last(ys),0))
 print_num(unwrap_or(get(ys[1..2],1),12))
 print_num(unwrap_or(first(ys[4..4]),13))
}
"""
RECORDS = """type Item = {code:u8,n:u64}
fn sum(in values:[Item])->u64 !{} = {
 let mut n:u64=0
 for i in 0..values.len { n=n+values[i].n }
 n
}
fn main()->Unit = {
 let mut rows=Vec[Item]()
 print_num(sum(rows[0..0]))
 for i in 0..36 { rows.push(Item(9,u64(i)+4294967296)) }
 for lo in 0..37 {
  for hi in lo..37 {
   let part=rows[lo..hi]
   print_num(sum(part))
   let middle=part.len/2
   print_num(sum(part[middle..part.len]))
  }
 }
 rows.clear()
 print_num(sum(rows[0..0]))
}
"""
CONFLICT = """fn use_range(in part:[usize],mut xs:Vec[usize])->Unit = xs.push(part.len)
fn main()->Unit = {
 let mut xs=Vec[usize]()
 xs.push(3)
 use_range(xs[0..1],mut xs)
}
"""


class SliceTests(unittest.TestCase):
    compile = test_iter.Iteration.compile
    traced = test_iter.Iteration.traced
    run_checked = test_iter.Iteration.run_checked

    def test_original_pipeline_and_empty_tail(self):
        code = self.compile(PIPELINE)
        self.assertIn(b"sl_0_sum_even(SlopView v_xs)", code)
        self.assertIn(b"slop_vec_slice(slop_vec_view(v_xs)", code)
        self.assertEqual(self.run_checked(self.traced(PIPELINE), 1),
                         ["overflow", "10", "3", "4", "8", "0"])

    def test_all_record_ranges_and_second_slices_against_lists(self):
        values = [i + 2**32 for i in range(36)]
        expected = ["0"]
        for lo in range(37):
            for hi in range(lo, 37):
                window = values[lo:hi]
                expected.extend((str(sum(window)), str(sum(window[len(window)//2:]))))
        expected.append("0")
        self.assertEqual(self.run_checked(self.traced(RECORDS), 1), expected)

    def test_generic_receiver_and_nested_element_pattern(self):
        source = """type Pair[T] = {left:T,right:T}
fn size[T](in self:[T])->usize = self.len
fn count[T](in self:[T])->usize = size()
fn middle[T](in items:[Pair[T]])->T = items[items.len/2].right
fn main()->Unit = {
 let mut xs=Vec[Pair[u16]]()
 xs.push(Pair(3,4))
 xs.push(Pair(5,6))
 print_num(count(xs))
 print_num(middle(xs[0..1]))
 print_num(middle(xs))
}
"""
        self.assertEqual(self.run_checked(self.traced(source), 1), ["2", "4", "6"])

    def test_copy_extend_and_read_only_helpers(self):
        self.assertEqual(self.run_checked(self.traced(HELPERS), 2),
                         ["4294967297", "4294967300", "12", "13"])

    def test_effectful_bounds_once_in_order_and_independent_fields(self):
        self.assertEqual(self.run_checked(self.traced(FIELDS), 2), ["42", "2", "0212042", "53", "ll", "108"])
        self.assertEqual(self.run_checked(self.traced(NESTED), 2), ["01273", "4"])
        conflict = FIELDS.replace("store.other.push(3)", "store.ids.push(3)")
        issue = self.compile(conflict, status=1)
        self.assertEqual((issue["code"], issue["owner"], issue["view"]), ("live_view", "store.ids", "window"))
        self.assertEqual(conflict[issue["start"]:issue["end"]], "store.ids.push(3)")
        self.assertEqual([(r["role"], conflict[r["start"]:r["end"]]) for r in issue["related"]],
                         [("view_created", "let window=store.ids[0..2][1..2]"), ("view_used", "window")])
        self.assertEqual(issue["related"][1]["start"], conflict.index("first(window)") + len("first("))
        read = "print_num(first(window))"
        after = conflict.replace("store.ids.push(3)\n  " + read, read + "\n  store.ids.push(3)")
        self.assertEqual(self.run_checked(self.traced(after), 1), ["42", "2", "0212042", "3", "ll", "108"])
        read = "print_num(section[0])"
        self.assertEqual(self.compile(NESTED.replace(read, "rows[0].push(9)\n  " + read), status=1)["owner"], "rows")
        self.compile(NESTED.replace(read, read + "\n  rows[0].push(9)"))

    def test_early_return_in_upper_bound_and_relative_error_position(self):
        self.assertEqual(self.run_checked(self.traced(INDEXED), 1), ["11", "3", "3", "2", "5"])

    def test_u8_vector_views_stay_distinct_from_immutable_bytes(self):
        self.assertEqual(self.run_checked(self.traced(BYTES), 1), ["65", "66", "ASCII"])
        for temporary in ("bytes", "bytes[0..1]", "bytes.view()"):
            with self.subTest(temporary=temporary):
                issue = self.compile(BYTES.replace('id("ASCII")', f'id({temporary})'), status=1)
                self.assertEqual(issue["code"], "byte_loan")
        leaked = "fn leak[T](in xs:[T])->Bytes = xs\n" + BYTES.replace('id("ASCII")', 'leak(bytes)')
        self.assertEqual(self.compile(leaked, status=1)["code"], "byte_loan")

    def test_incompatible_places_and_lifetimes(self):
        for value in ("xs", "xs[0..1]", "xs[0..1][0..0]", "xs.view()"):
            issue = self.compile(CONFLICT.replace("xs[0..1]", value), status=1)
            self.assertEqual(issue["code"], "loan_conflict")
        reverse = CONFLICT.replace("in part:[usize],mut xs:Vec[usize]", "mut xs:Vec[usize],in part:[usize]")
        self.assertEqual(self.compile(reverse.replace("xs[0..1],mut xs", "mut xs,xs[0..1]"),
                                      status=1)["code"], "loan_conflict")
        for expr in ("xs[xs.pop()..1].len", "xs[0..xs.pop()].len", "xs[0..1][xs.pop()]"):
            with self.subTest(expr=expr):
                bad = CONFLICT.replace("use_range(xs[0..1],mut xs)", f"print_num({expr})")
                self.assertEqual(self.compile(bad, status=1)["code"], "loan_conflict")
        bad = NESTED.replace("mark(1)..mark(2)", "0..rows[0].pop()")
        self.assertEqual(self.compile(bad, status=1)["code"], "loan_conflict")
        view = CONFLICT.replace("use_range(xs[0..1],mut xs)", "let v=xs[0..1]\n BODY")
        issue = self.compile(view.replace("BODY", "let moved=move(xs)\n print_num(v.len)"), status=1)
        self.assertEqual((issue["code"], issue["view"]), ("live_view", "v"))
        self.compile(view.replace("BODY", "print_num(v.len)\n let moved=move(xs)"))
        source = CONFLICT.replace("use_range(xs[0..1],mut xs)", "let moved=move(xs)\n let v=xs[0..1]")
        self.assertEqual(self.compile(source, status=1)["code"], "use_after_move")

    def test_reject_copy_capture_owner_elements_and_storage(self):
        invalid = [
            "fn bad(in xs:[usize])->Vec[usize] = xs",
            "fn bad(in xs:[usize])->Vec[usize] = move(xs)",
            "fn bad(in xs:[usize])->Unit = xs.clear()",
            "fn bad(mut xs:[Vec[usize]])->Unit = ()",
            "fn bad(in xs:[Vec[usize]])->usize = xs.len",
            "fn bad(in xs:[Buffer])->usize = xs.len",
            "type R = {handle:Buffer}\nfn bad(in xs:[R])->usize = xs.len",
            "fn bad(in xs:[usize])->Unit = { let alias=xs }",
            "fn bad(in xs:[usize])->Unit = { let mut w=xs[0..0] }",
            "fn bad(in xs:Vec[Vec[u8]])->Unit = { let w=xs[0..1] }",
            "fn bad(in xs:Vec[u32])->Unit = { let v=xs[0..1]\n let stored=Vec[u32]()\n let y=v }",
            "fn take(in xs:[usize])->Unit = ()\nfn bad(in xs:Vec[u32])->Unit = take(xs)",
            "fn take(in xs:[usize])->Unit = ()\nfn bad()->Unit = take(Vec[usize]())",
            "fn take(in xs:[usize])->Unit = ()\nfn bad(mut xs:Vec[usize])->Unit = take(mut xs)",
        ]
        for case in invalid:
            with self.subTest(source=case):
                self.assertEqual(self.compile(case + "\nfn main()->Unit = ()", status=1)["category"], "compile")
        self.compile("fn main(in xs:[u32])->Unit = ()", status=1)
        captured = PIPELINE.replace("x%2 == 0", "x>=xs[0]")
        self.assertIn("capture", self.compile(captured, status=1)["message"])

    def test_out_of_range_checks_before_dereference(self):
        source = """fn main()->Unit = {
 let mut xs=Vec[u16]()
 xs.push(7)
 xs.push(9)
 let i=parse_num(arg(0))
 if i==0 { print_num(xs[1..0].len) }
 if i==1 { print_num(xs[0..3].len) }
 if i==2 { print_num(xs[2..usize_max()].len) }
 if i==3 { print_num(xs[1..2][1]) }
 if i==4 { print_num(xs[2..2][0]) }
 if i==5 { print_num(xs[0..1][0..2].len) }
 if i==6 { print_num(xs[usize_max()..usize_max()].len) }
}
"""
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        exe = work / "bounds"
        cc = shlex.split(os.environ.get("CC", "cc"))
        subprocess.run([*cc, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic",
                        "-I", ROOT / "bootstrap", "-pthread", "-x", "c", "-", "-lm", "-o", exe],
                       input=self.compile(source), check=True, timeout=60)
        for case in range(7):
            with self.subTest(case=case):
                p = subprocess.run([exe, str(case)], capture_output=True, timeout=10)
                self.assertEqual((p.returncode, p.stdout), (2, b""), p.stderr[:300])
                self.assertIn(b"vector index" if case in (3, 4) else b"vector slice", p.stderr)


if __name__ == "__main__":
    unittest.main()
