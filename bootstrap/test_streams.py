"""Scoped filter from parsing through code generation and vector lifetime checks."""

import random
import unittest

from bootstrap import test_iter
from bootstrap.test_file_input import ROOT


STREAM = (ROOT / "examples/stream.slop").read_text()
TRACE = """use std.stream.{try_fold_at,collect}
fn keep(x:usize)->Bool = {
  write_byte(u8(65+x))
  x%2==1
}
fn step(a x i:usize)->Result[usize,usize] = {
  write_num(i)
  if i>=3 then Err(i) else Ok(a+x)
}
fn seed()->usize = {
  write_byte(83)
  0
}
fn main()->Unit = {
  let mut xs=Vec[usize]()
  for i in 0..7 { xs.push(i) }
  match xs |> filter(keep) |> try_fold_at(seed(),step) {
    Ok(n)=>print_num(n),
    Err(i)=>print_num(i)
  }
  xs.push(7)
  let ys=collect(filter(xs,keep))
  for i in 0..ys.len { write_num(ys[i]) }
  write_byte(10)
  xs.clear()
}
"""
ALIAS = """use std.stream.{try_fold}
fn step(a:Result[Unit,usize],x:usize)->Result[Result[Unit,usize],usize] = Ok(a)
fn main()->Unit = {
  let mut xs=Vec[usize]()
  xs.push(1)
  let check:Result[Result[Unit,usize],usize]=xs |> filter(|x| true) |> try_fold(Ok(xs.push(2)),step)
}
"""
DRIVER = """use std.stream.{try_fold,try_fold_at}
use std.arithmetic.{Overflow}
use std.result.{map_error}
type At = {row:usize}
fn indexed(in xs:Vec[u32],min:u32)->Result[u32,At] !{} =
  xs |> filter(|x| x>=min && x%2==0)
     |> try_fold_at(0,|a x i| map_error(a +? x,|e| At(i)))
fn plain(in xs:Vec[u32],min:u32)->Result[u32,Overflow] !{} =
  xs |> filter(|x| x>=min && x%2==0)
     |> try_fold[u32,u32,Overflow](0,|a x| a +? x)
fn main()->Unit = {
  let min=u32(parse_num(arg(0)))
  let mut xs=Vec[u32]()
  for i in 1..argc() { xs.push(u32(parse_num(arg(i)))) }
  match indexed(xs,min) {
    Ok(n)=>print_num(n),
    Err(at)=>{ write_byte(33)
      print_num(at.row) }
  }
  match plain(xs,min) { Ok(n)=>print_num(n),Err(e)=>print_line("!") }
  xs.clear()
}
"""
NESTED = """use std.stream.{try_fold,collect}
use std.arithmetic.{Overflow}
fn total(in xs:Vec[usize])->Result[usize,Overflow] =
  xs |> filter(|x| x>0) |> try_fold(0,|a x| {
    let mut inner=Vec[usize]()
    inner.push(a)
    inner.push(x)
    let even=inner |> filter(|n| n%2==0) |> collect
    a +? even.len
  })
fn main()->Unit = {
  let mut xs=Vec[usize]()
  for i in 0..5 { xs.push(i) }
  match total(xs) { Ok(n)=>print_num(n),Err(e)=>() }
}
"""
PREVIEW = """use std.stream.{collect}
type Reply = Start | Stop
fn main()->Unit = {
 let mut xs=Vec[Reply]()
 xs.push(Start)
 xs.push(Stop)
 let ys=xs |> filter(|r| match r { Start=>true,Stop=>false }) |> collect
 print_num(ys.len)
}
"""

EARLY = """use std.stream.{try_fold}
fn seed(n:usize)->Result[usize,usize] = {
  write_byte(83)
  if n==0 then Err(77) else Ok(n)
}
fn evaluate(n:usize)->Result[usize,usize] = {
  let mut xs=Vec[usize]()
  xs.push(10)
  let total=xs |> filter(|x| {
    write_byte(80)
    x>0
  }) |> try_fold(seed(n)?,|a x| {
    write_byte(70)
    if a==1 then Err(88) else Ok(a+x)
  })?
  xs.push(total)
  Ok(xs[1])
}
fn main()->Unit = {
  for i in 0..3 {
    match evaluate(i) { Ok(n)=>print_num(n),Err(e)=>print_num(e) }
  }
}
"""


class Streams(unittest.TestCase):
    compile = test_iter.Iteration.compile
    traced = test_iter.Iteration.traced
    run_checked = test_iter.Iteration.run_checked

    def test_order_including_seed_and_first_failure(self):
        # One input and one explicit collect. The failure occurs on D, after
        # visiting B and D. Appending H immediately afterwards is allowed.
        self.assertEqual(self.run_checked(self.traced(TRACE), 2), ["SAB1CD33", "ABCDEFGH1357"])
        direct = TRACE.replace("xs |> filter(keep) |> try_fold_at(seed(),step)",
                               "try_fold_at(xs,keep,seed(),step)").replace("collect(filter(xs,keep))", "collect(xs,keep)")
        self.assertEqual(self.run_checked(self.traced(direct), 2), ["SAB1CD33", "ABCDEFGH1357"])

    def test_no_intermediate_vector_and_unbounded_oracle(self):
        exe = self.traced(DRIVER)
        limit = 2**32 - 1
        cases = [(0, []), (0, [1, 3]), (7, [4, 6, 7]), (0, [2, 3, 4, limit-1, 6]),
                 (99, [100, limit, 3, limit-1, 100]), (0, [2]*600)]
        rng = random.Random(440)
        choices = (0, 1, 2, 4, 5, 100, limit//2 + 1, limit-1, limit)
        for _ in range(48):
            cases.append((rng.choice(choices), rng.choices(choices, k=rng.randrange(40))))
        for minimum, rows in cases:
            total = 0
            for i, n in enumerate(rows):
                if n >= minimum and n % 2 == 0:
                    total += n
                    if total > limit:
                        expected = [f"!{i}", "!"]
                        break
            else:
                expected = [str(total)] * 2
            with self.subTest(minimum=minimum, rows=rows[:5]):
                self.assertEqual(self.run_checked(exe, int(bool(rows)), str(minimum), *map(str, rows)), expected)

    def test_generic_forwarding_and_both_call_orders(self):
        source = """use std.stream.{try_fold,collect,Predicate}
use std.arithmetic.{Overflow}

fn positive(x:usize)->Bool !{} = x>0
fn selected[T](in xs:Vec[T],keep:Predicate[T])->Vec[T] =
  xs |> filter(keep) |> collect

fn count(in xs:Vec[usize],minimum:usize)->Result[usize,Overflow] !{} =
  try_fold(filter(xs,|x| x>=minimum),0,|n x| n +? 1)

fn more(in xs:Vec[usize],limit:usize)->Vec[usize] =
  xs |> filter(|x| x>=limit) |> collect[usize]()

fn main()->Unit = {
  let mut xs=Vec[usize]()
  for i in 0..6 { xs.push(i) }
  let first=selected(xs,positive)
  print_num(first.len)
  let second=more(xs,3)
  print_num(second.len)
  match count(xs,2) { Ok(n)=>print_num(n),Err(e)=>() }
  xs.clear()
  match count(xs,0) { Ok(n)=>print_num(n),Err(e)=>() }
}
"""
        self.assertEqual(self.run_checked(self.traced(source), 3), ["5", "3", "4", "0"])

    def test_exits_from_seed_and_step_release_storage(self):
        self.assertEqual(self.run_checked(self.traced(EARLY), 3), ["S77", "SPF88", "SPF12"])

    def test_nested_stage_in_an_inline_step(self):
        # Four positive inputs each build two local vectors. One input
        # vector belongs to the caller and is dropped after the fold.
        self.assertEqual(self.run_checked(self.traced(NESTED), 9), ["4"])

    def test_scope_covers_seed_and_ends_after_the_call(self):
        issue = self.compile(ALIAS, status=1)
        self.assertEqual(issue["code"], "loan_conflict")
        self.assertEqual(ALIAS[issue["start"]:issue["end"]], "xs.push(2)")
        safe = ALIAS.replace("let check:", "let mut other=Vec[usize]()\n  let check:").replace(
            "xs.push(2)", "other.push(2)").replace(",step)\n}", ",step)\n  xs.push(3)\n}")
        self.assertEqual(self.run_checked(self.traced(safe), 2), [])
        outer = TRACE.replace("match xs |>", "let v=xs.view()\n  match xs |>")
        late = outer.replace("xs.push(7)", "xs.push(7)\n  print_num(v.len)")
        issue = self.compile(late, status=1)
        self.assertEqual((issue["code"], late[issue["start"]:issue["end"]]), ("live_view", "xs.push(7)"))
        early = outer.replace("xs.push(7)", "print_num(v.len)\n  xs.push(7)")
        self.assertEqual(self.run_checked(self.traced(early), 2), ["SAB1CD33", "7", "ABCDEFGH1357"])
        captured = STREAM.replace("x>=limit", "x>=xs[0]")
        self.assertIn("capture", self.compile(captured, status=1)["message"])

    def test_stage_cannot_be_bound_returned_or_passed_to_arbitrary_functions(self):
        base = """use std.stream.{collect}
fn other(in xs:Vec[usize])->usize = xs.len
fn bad(in xs:Vec[usize])->Vec[usize] = {
  EXPR
}
fn main()->Unit = ()
"""
        for expr in ("xs |> filter(|x| true)", "let p=filter(xs,|x| true)\n  p |> collect",
                     "let n=other(filter(xs,|x| true))\n  Vec[usize]()",
                     "xs |> filter(|x| true) |> filter(|x| false) |> collect"):
            with self.subTest(expr=expr):
                issue = self.compile(base.replace("EXPR", expr), status=1)
                self.assertEqual(issue["code"], "scoped_filter")
        for expr, message in (("xs |> filter() |> collect", "needs a vector and a predicate"),
                              ("filter(xs,|x| true,7) |> collect", "needs a vector and a predicate"),
                              ("filter[usize](xs,|x| true) |> collect", "specialize the stream consumer")):
            self.assertIn(message, self.compile(base.replace("EXPR", expr), status=1)["message"])

    def test_name_resolution_respects_user_calls_and_callback_parameters(self):
        source = """use std.stream.{try_fold,collect}
fn filter(a b:usize)->usize = a+b
fn step(a b:usize)->Result[usize,usize] = Ok(a+b)
fn main()->Unit = {
  let mut xs=Vec[usize]()
  xs.push(4)
  match try_fold(xs,|x| true,filter(2,3),step) { Ok(n)=>print_num(n),Err(e)=>() }
  print_num(3 |> filter(9))
}
"""
        self.assertEqual(self.run_checked(self.traced(source), 1), ["9", "12"])
        callback = """type Choice = fn(usize,usize)->usize !{}
fn apply(filter:Choice)->usize = 2 |> filter(3)
fn plus(a b:usize)->usize = a+b
fn main()->Unit = print_num(apply(plus))
"""
        self.assertEqual(self.run_checked(self.traced(callback), 0), ["5"])
        shadow = """fn collect(a b:usize)->usize = a+b
fn filter(a b:usize)->usize = a*b
fn main()->Unit = print_num(2 |> filter(3) |> collect(4))
"""
        self.assertEqual(self.run_checked(self.traced(shadow), 0), ["10"])
        bad = shadow.replace("fn filter(a b:usize)->usize = a*b\n", "")
        self.assertEqual(self.compile(bad, status=1)["code"], "scoped_filter")

    def test_only_used_callback_effects_reach_the_consumer(self):
        pure = "fn pure(in xs:Vec[usize])->Result[usize,usize] !{} = xs |> filter(keep) |> try_fold_at(0,step)"
        issue = self.compile(TRACE.replace("fn main()", pure + "\nfn main()"), status=1)
        self.assertEqual((issue["code"], issue["expected"]), ("missing_effect", "io"))
        self.assertTrue(issue["via"][-2].endswith(".keep"))
        self.assertEqual(issue["via"][-1], "write_byte")
        bad = STREAM.replace("acc +? x", "{\n       print_num(x)\n       acc +? x\n     }")
        issue = self.compile(bad, status=1)
        self.assertEqual((issue["code"], issue["via"][-1]), ("missing_effect", "print_num"))
        output = STREAM.replace("limit:u32)->Vec[u32] =", "limit:u32)->Vec[u32] !{} =")
        self.assertIn(self.compile(output, status=1)["expected"], ("alloc", "state"))


if __name__ == "__main__":
    unittest.main()
