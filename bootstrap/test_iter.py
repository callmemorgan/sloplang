"""Check filter-map consumers as compiled Slop programs, including early cleanup."""

import json
import random
import subprocess
import tempfile
import unittest
from pathlib import Path

from bootstrap.sources import compiler_path
from bootstrap.test_file_input import ROOT, build_c


REPORT = ROOT / "examples/report.slop"
HEADER = REPORT.read_text().split("fn main()", 1)[0]
EXITS = HEADER + """fn run(in rows:Vec[Request],seed:usize)->Unit = {
  match rows |> try_collect(duration,seed,add) {
    Ok(r) => { print_num(r.values.len)
      print_num(r.total) },
    Err(e) => print_num(e.row)
  }
}
fn main()->Unit = {
  let mut rows=Vec[Request]()
  rows.push(Request(503,1))
  run(rows,usize_max())
  rows.push(Request(500,2))
  run(rows,usize_max()-1)
  rows.set(1,Request(599,5))
  run(rows,0)
  rows.clear()
  run(rows,0)
}
"""
DRIVER = """fn display(in values:Vec[usize])->Unit = {
  for i in 0..values.len {
    write_num(values[i])
    write_byte(32)
  }
  write_byte(10)
}
fn main()->Unit = {
  let mut rows=Vec[Request]()
  for i in 0..(argc()/2) {
    rows.push(Request(u32(parse_num(arg(2*i))),parse_num(arg(2*i+1))))
  }
  print_num(usize_max())
  match sum(rows) { Ok(n)=>print_num(n), Err(e)=>{ write_byte(33)
    print_num(e.row) } }
  let mut hits=rows |> durations
  display(hits)
  match report(rows) {
    Ok(r) => {
      print_num(r.total)
      display(r.values)
    },
    Err(e) => { write_byte(33)
      print_num(e.row) }
  }
}
"""
TRACE = """use std.option.{Option}
use std.iter.{Collected,try_collect,try_fold,collect}
fn pick(v:usize)->Option[usize] = {
  write_byte(u8(65+v))
  if v%2==0 then None else Some(v)
}
fn step(total n index:usize)->Result[usize,usize] = {
  write_byte(u8(48+index))
  if n==3 then Err(index) else Ok(total+n)
}
fn main()->Unit = {
  let mut rows=Vec[usize]()
  for i in 0..7 { rows.push(i) }
  match rows |> try_fold(pick,0,step) { Ok(n)=>print_num(n), Err(i)=>print_num(i) }
  match rows |> try_collect(pick,0,step) { Ok(r)=>print_num(r.total), Err(i)=>print_num(i) }
  let mut values=rows |> collect(pick)
  for i in 0..values.len { print_num(values[i]) }
}
"""


class Iteration(unittest.TestCase):
    def compile(self, source, *flags, status=0):
        result = subprocess.run([compiler_path(), "--json", "--file", REPORT, "--overlay-stdin", *flags],
                                input=source.encode(), capture_output=True, timeout=15)
        self.assertEqual(result.returncode, status, result.stderr[:500])
        if status:
            self.assertFalse(result.stdout)
            return json.loads(result.stderr)
        self.assertFalse(result.stderr)
        return result.stdout

    def traced(self, source):
        exe = Path(self.enterContext(tempfile.TemporaryDirectory())) / "program"
        build_c(exe, b"#define SLOP_VEC_TRACE\n" + self.compile(source))
        return exe

    def run_checked(self, exe, allocs, *args):
        run = subprocess.run([exe, *args], capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertCountEqual(run.stderr.splitlines(), [b"vec alloc", b"vec free"] * allocs)
        return run.stdout.decode().splitlines()

    def test_borrow_ends_after_first_error_later_error_and_return(self):
        # One input allocation, one failed prefix and one successful
        # collection. Failure before the first append and empty need none.
        self.assertEqual(self.run_checked(self.traced(EXITS), 3), ["0", "1", "2", "6", "0", "0"])

    def test_an_outer_view_is_still_live_after_the_fold(self):
        viewed = EXITS.replace("run(rows,usize_max())", "let outer=rows.view()\n  run(rows,usize_max())")
        push = "rows.push(Request(500,2))"
        bad = viewed.replace(push, push + "\n  print_num(outer.len)")
        issue = self.compile(bad, status=1)
        self.assertEqual(issue["code"], "live_view")
        self.assertEqual(bad[issue["start"]:issue["end"]], push)
        good = viewed.replace(push, "print_num(outer.len)\n  " + push)
        self.assertEqual(self.run_checked(self.traced(good), 3), ["0", "1", "1", "2", "6", "0", "0"])

    def test_select_once_in_order_and_stop_at_first_error(self):
        # B and D are the only selected inputs before failure at row 3.
        # The two reductions must not even call pick on E, F or G.
        exe = self.traced(TRACE)
        self.assertEqual(self.run_checked(exe, 3), ["AB1CD33", "AB1CD33", "ABCDEFG1", "3", "5"])
        empty = TRACE.replace("0..7", "0..0")
        self.assertEqual(self.run_checked(self.traced(empty), 0), ["0", "0"])

    def test_sum_never_allocates_an_output_vector(self):
        program = HEADER + """fn main()->Unit = {
  let mut rows=Vec[Request]()
  for i in 0..10000 { rows.push(Request(503,2)) }
  match sum(rows) { Ok(n)=>print_num(n), Err(e)=>print_num(e.row) }
}
"""
        self.assertEqual(self.run_checked(self.traced(program), 1), ["20000"])
        problem = program.replace("503,2", "503,usize_max()")
        self.assertEqual(self.run_checked(self.traced(problem), 1), ["1"])

    def test_report_against_unbounded_integer_reference(self):
        exe = self.traced(HEADER + DRIVER)
        limit = int(self.run_checked(exe, 0)[0])
        rng = random.Random(905)
        batches = [
            [], [(503, 137), (200, 200), (404, 53)],
            [(499, 2), (500, 3), (599, 5), (600, 7)],
            [(99, limit), (600, limit), (2**32 - 1, limit)],
            [(500, limit), (599, 0)], [(500, limit), (400, limit), (599, 1), (500, 9)],
            [(503, 1)] * 257 + [(500, limit), (501, limit)],
        ]
        codes = [0, 99, 100, 400, 499, 500, 501, 503, 599, 600, 601, 2**32 - 1]
        for i in range(64):
            batches.append([(rng.choice(codes), rng.choice([0, rng.randrange(10**6), limit if i % 2 else 7]))
                            for _ in range(rng.randrange(1, 200))])
        for batch in batches:
            hits = [ms for code, ms in batch if 500 <= code < 600]
            total, failure = 0, None
            for j, (code, ms) in enumerate(batch):
                if 500 <= code < 600:
                    total += ms
                    if total > limit:
                        failure = j
                        break
            result = str(total) if failure is None else f"!{failure}"
            listing = "".join(f"{n} " for n in hits)
            # A failed checked sum always has a nonempty successful prefix.
            count = int(bool(batch)) + 2 * int(bool(hits))
            args = [str(x) for pair in batch for x in pair]
            actual = self.run_checked(exe, count, *args)
            expected = [str(limit), result, listing, result] + ([listing] if failure is None else [])
            self.assertEqual(actual, expected, batch[:8])

    def test_native_effects_and_call_facts(self):
        source = REPORT.read_text()
        self.compile(source, "--target", "wasm32-wasi")
        data = json.loads(self.compile(source, "--symbols", "--checked"))["effects"]
        self.assertEqual(data["sum"], [])
        self.assertEqual(data["durations"], ["alloc", "state"])
        self.assertEqual(data["report"], ["alloc", "state"])
        noisy = TRACE.replace("fn main()->Unit =", "fn main()->Unit !{alloc,state} =")
        self.assertEqual(self.compile(noisy, status=1)["expected"], "io")
        bad = source.replace("!{alloc,state}", "!{}", 1)
        self.assertEqual(self.compile(bad, status=1)["expected"], "alloc")
        declared = source.replace("!{} =\n  if ms>", "!{io} =\n  if ms>")
        issue = self.compile(declared, status=1)
        self.assertEqual(issue["expected"], "io")
        self.assertEqual(issue["via"][-1], "report.slop.add")
