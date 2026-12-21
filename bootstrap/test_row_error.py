"""Preserve typed causes, row numbers and the stack budget of a stream fold."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from benchmarks.lambdas import row_spellings
from bootstrap import test_iter
from bootstrap.test_file_input import build_c


TRACE = """use std.stream.{try_fold_at,RowError,at_row}

type Cause = Invalid(usize) | Missing
fn keep(x:usize)->Bool = {
  write_byte(u8(65+x))
  x%2==1
}
fn add(total x:usize)->Result[usize,Cause] = {
  write_num(x)
  if x>2 then Err(Invalid(x)) else Ok(total+x)
}
fn run(in xs:[usize])->Result[usize,RowError[Cause]] =
  xs |> filter(keep) |> try_fold_at(0,|n x i| at_row(add(n,x),i))
fn show(in xs:[usize])->Unit = match run(xs) {
  Ok(n)=>print_num(n),
  Err(e)=>{
    write_num(e.row)
    match e.error { Invalid(x)=>print_num(x),Missing=>print_line("missing") }
  }
}
fn main()->Unit = {
  let mut xs=Vec[usize]()
  for i in 0..6 { xs.push(i) }
  show(xs)
  show(xs[1..xs.len])
  show(xs[1..3])
  xs.clear()
  show(xs)
}
"""
ORDER = """use std.stream.{RowError,at_row}
fn mark(i:usize)->usize = {
  write_byte(73)
  i
}
fn read(ok:Bool)->Result[usize,Bytes] = {
  write_byte(82)
  if ok then Ok(7) else Err("bad")
}
fn example(ok:Bool)->Result[usize,RowError[Bytes]] = read(ok) |> at_row(mark(4))
fn show(ok:Bool)->Unit = match example(ok) {
  Ok(n)=>print_num(n),
  Err(e)=>{ write_num(e.row)
            print_line(e.error) }
}
fn main()->Unit = {
  show(true)
  show(false)
}
"""
LINES = ["6", "overflow at row 3", "overflow at row 2"]


class RowErrors(unittest.TestCase):
    compile = test_iter.Iteration.compile
    traced = test_iter.Iteration.traced
    run_checked = test_iter.Iteration.run_checked

    def test_typed_cause_and_original_index_before_filtering(self):
        # D (3) fails. Its input position is 3 in the full vector and 2
        # in the subrange. No call visits E or F after that first error.
        self.assertEqual(self.run_checked(self.traced(TRACE), 1), ["AB1CD333", "B1CD323", "B1C1", "0"])

    def test_the_row_argument_runs_once_on_success_and_failure(self):
        self.assertEqual(self.run_checked(self.traced(ORDER), 0), ["RI7", "RI4bad"])
        self.assertEqual(self.run_checked(self.traced(ORDER.replace("read(ok) |> at_row(mark(4))",
                                                                  "at_row(read(ok),mark(4))")), 0),
                         ["RI7", "RI4bad"])

    def test_a_nested_resource_is_not_a_copyable_error(self):
        bad = """use std.stream.{RowError,at_row}
type Cause = {handle:Buffer}
fn wrap(v:Result[usize,Cause])->Result[usize,RowError[Cause]] = at_row(v,7)
fn main()->Unit = ()
"""
        issue = self.compile(bad, status=1)
        self.assertEqual((issue["code"], issue["expected"], issue["actual"]),
                         ("copy_bound", "E:Copy", "report.slop.Cause"))

    def test_the_same_result_in_all_three_spelling_controls(self):
        for label, source in row_spellings().items():
            with self.subTest(mode=label):
                self.assertEqual(self.run_checked(self.traced(source), 1), LINES)

    def test_only_the_callback_version_needs_a_second_guarded_entry(self):
        exe = Path(self.enterContext(tempfile.TemporaryDirectory())) / "limited"
        for label, source in row_spellings().items():
            with self.subTest(mode=label):
                generated = self.compile(source)
                self.assertIn(b"recursion limit exceeded in try_fold_at", generated)
                build_c(exe, b"#define SLOP_RECURSION_LIMIT 1\n" + generated)
                result = subprocess.run([exe], capture_output=True, timeout=10)
                if label == "map_error":
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertEqual(result.stderr, b"Slop runtime error: recursion limit exceeded in map_error\n")
                    self.assertFalse(result.stdout)
                else:
                    self.assertEqual((result.returncode, result.stderr), (0, b""))
                    self.assertEqual(result.stdout.decode().splitlines(), LINES)
