import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import cover  # noqa: E402
from names import Problem  # noqa: E402
from tools.test_pkg import digest, project  # noqa: E402

COMPILER = Path(shutil.which(os.environ.get("SLOPC", str(ROOT / "build/slopc")))).resolve()


class CoverTest(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="slop cover "))).resolve()
        self.enterContext(mock.patch.dict(os.environ, SLOPC=str(COMPILER)))

    def test_coverage_build_keeps_the_launcher_stack_guards(self):
        commands = mock.Mock()
        commands.run.return_value.returncode = 0
        cover.Suite.cc(SimpleNamespace(commands=commands), self.work, "main.c")
        flags = commands.run.call_args.args[0]
        self.assertTrue({"-fno-optimize-sibling-calls", "-Wframe-larger-than=262144", "-DSLOP_CHECK_FRAMES"} <= set(flags))

    def write(self, files, tests):
        """Write programs and a suite. A test is its name, program, expected stdout and arguments. It can also have an exit code."""
        for name, text in files.items():
            (self.work / name).parent.mkdir(parents=True, exist_ok=True)
            (self.work / name).write_text(text)
        rows = []
        for name, program, output, *arguments in tests:
            code = arguments.pop(0) if arguments and isinstance(arguments[0], int) else 0
            errors = arguments.pop(0).decode() if arguments and isinstance(arguments[0], bytes) else ""
            rows.append("\t".join([name, str(self.work / program), "", output, errors, str(code), *arguments]))
        (self.work / "tests.tsv").write_text("# name\n\n" + "\n".join(rows) + "\n")

    def cover(self, files, suite, **options):
        self.write(files, suite)
        args = SimpleNamespace(**{"tests": [], "suite": str(self.work / "tests.tsv"), "root": str(self.work), "std_root": None, "jobs": 4,
                                  "timeout": None, "file": None, "function": None, "variant": None, "since": None, "std": False, **options})
        return cover.cover(args)

    def rows(self, *args, **options):
        """Every branch: its line, what it belongs to, what it does and the tests that do it."""
        result = self.cover(*args, **options)
        self.assertEqual({test["status"] for test in result["tests"]}, {"passed"}, result["tests"])
        self.assertNotIn(None, [row["covered"] for row in result["branches"]])
        for row in result["branches"]:
            self.assertEqual(row["covered"], bool(row["tests"]))
        return [(row["line"], row["text"], cover.RAN[row["branch"]], " ".join(row["tests"])) for row in result["branches"]]


class BranchTests(CoverTest):
    SOURCE = """use std.option.{Option}
type Reply = Ready(usize) | Failed(Bytes) | Gone

fn show(r:Reply)->usize = match r {
  Ready(n) => n,
  Failed(text) => {
    print_line(text)
    0
  },
  Gone => if argc()>2 then 7 else 8
}

fn unused(n:usize)->usize = if n==0 then 1 else 2

fn main()->Unit = {
  let n=argc()
  if n==1 { print_num(show(Ready(3))) } else if n==2 { print_num(show(Failed("no"))) }
  let mut i=0
  while i<n decreases n-i { i=i+1 }
  for j in 1..n { print_num(j) }
}
"""
    TESTS = [("none", "main.slop", ""), ("one", "main.slop", "3\\n", "a"), ("two", "main.slop", "no\\n0\\n1\\n", "a", "b"),
             ("three", "main.slop", "1\\n2\\n", "a", "b", "c")]

    def test_every_kind_of_branch(self):
        self.assertEqual(self.rows({"main.slop": self.SOURCE}, self.TESTS), [
            (4, "fn show", "called", "one two"),
            (5, "Ready(n)", "matched", "one"),
            (6, "Failed(text)", "matched", "two"),
            (10, "Gone", "matched", ""),
            (10, "if argc()>2", "true", ""),
            (10, "if argc()>2", "false", ""),
            (13, "fn unused", "called", ""),
            (13, "if n==0", "true", ""),
            (13, "if n==0", "false", ""),
            (15, "fn main", "called", "none one two three"),
            (17, "if n==1", "true", "one"),
            (17, "if n==1", "false", "none two three"),
            (17, "if n==2", "true", "two"),
            (17, "if n==2", "false", "none three"),
            (19, "while i<n", "ran", "one two three"),
            (20, "for j in 1..n", "ran", "two three"),
        ])

    def test_leaving_out_a_test_shows_what_only_it_ran(self):
        rows = {name: self.rows({"main.slop": self.SOURCE}, [test for test in self.TESTS if test[0] != name])
                for name in ("none", "one", "two", "three")}
        ran = {name: {row[:3] for row in found if row[3]} for name, found in rows.items()}
        every = {row[:3] for row in self.rows({"main.slop": self.SOURCE}, self.TESTS) if row[3]}
        self.assertEqual({name: sorted(every - found) for name, found in ran.items()}, {
            "none": [],
            "one": [(5, "Ready(n)", "matched"), (17, "if n==1", "true")],
            "two": [(6, "Failed(text)", "matched"), (17, "if n==2", "true")],
            "three": [],
        })

    def test_question_marks(self):
        source = """fn check(n:usize,ok:Bool)->Result[usize,usize] = if ok then Ok(n) else Err(n)
fn add(a b:usize)->usize = a+b
fn run(n:usize)->Result[usize,usize] = {
  let a=add(check(1,n!=1)?,check(2,n!=2)?)
  let b=check(check(3,n!=3)?,n!=4)?+check(5,n!=5)?
  if check(6,n!=6)?==6 && check(7,n!=7)?==7 { print_num(a) }
  for i in 0..check(1,n!=8)? { print_num(check(9,n!=9)?) }
  print_num(check(10,n!=10)?)
  Ok(check(11,n!=11)?+b)
}
fn main()->Unit = match run(argc()) { Ok(n) => print_num(n), Err(e) => print_num(100+e) }
"""
        before = {6: "3\\n", 7: "3\\n", 8: "3\\n", 9: "3\\n", 10: "3\\n9\\n", 11: "3\\n9\\n10\\n", 12: "3\\n9\\n10\\n19\\n"}
        code = {1: 1, 2: 2, 3: 3, 4: 3, 5: 5, 6: 6, 7: 7, 8: 1, 9: 9, 10: 10, 11: 11}
        before[6] = before[7] = ""
        tests = [(f"t{n}", "main.slop", before.get(n, "") + (f"{100 + code[n]}\\n" if n < 12 else ""), *"x" * n) for n in range(1, 13)]
        rows = [row for row in self.rows({"main.slop": source}, tests) if row[1].endswith("?")]
        order = ["check(1,n!=1)?", "check(2,n!=2)?", "check(3,n!=3)?", "check(check(3,n!=3)?,n!=4)?", "check(5,n!=5)?", "check(6,n!=6)?",
                 "check(7,n!=7)?", "check(1,n!=8)?", "check(9,n!=9)?", "check(10,n!=10)?", "check(11,n!=11)?"]
        found = {(text, way): tests.split() for _, text, way, tests in rows}
        for index, text in enumerate(order, 1):
            with self.subTest(text=text):
                self.assertEqual(found[text, "failed"], [f"t{index}"])
                self.assertEqual(found[text, "succeeded"], [f"t{n}" for n in range(index + 1, 13)])

    def test_a_question_mark_on_a_result_that_holds_an_owner(self):
        source = """fn make(n:usize)->Result[Vec[usize],Bytes] = {
  if n==0 { return Err("empty") }
  let mut v=Vec[usize]()
  v.push(n)
  Ok(move(v))
}
fn size(n:usize)->Result[usize,Bytes] = {
  let v=make(n)?
  Ok(v.len)
}
fn main()->Unit = match size(argc()) { Ok(n) => print_num(n), Err(e) => print_line(e) }
"""
        rows = self.rows({"main.slop": source}, [("no", "main.slop", "empty\\n"), ("yes", "main.slop", "1\\n", "x")], function=["size"])
        self.assertEqual(rows, [(7, "fn size", "called", "no yes"), (8, "make(n)?", "succeeded", "yes"), (8, "make(n)?", "failed", "no")])

    def test_a_question_mark_inside_a_lambda(self):
        source = """use std.result.{and_then}
fn half(n:usize)->Result[usize,Bytes] = if n%2==0 then Ok(n/2) else Err("odd")
fn work(n:usize)->Result[usize,Bytes] = {
  let a=half(n)?
  let b=and_then[usize,usize,Bytes](half(a),|x| Ok(half(x)?+1))?
  let c=and_then[usize,usize,Bytes](half(4),|x| { let y=half(x)?
    Ok(if y>5 then y else half(6)?) })?
  Ok(half(8)?+b+c)
}
fn main()->Unit = match work(argc()*2+4) { Ok(n) => print_num(n), Err(e) => print_line(e) }
"""
        rows = self.rows({"main.slop": source}, [("a", "main.slop", "odd\\n"), ("b", "main.slop", "odd\\n", "x"), ("c", "main.slop", "9\\n", "x", "x")],
                         function=["work"])
        self.assertEqual(rows, [
            (3, "fn work", "called", "a b c"),
            (4, "half(n)?", "succeeded", "a b c"), (4, "half(n)?", "failed", ""),
            (5, "and_then[usize,usize,Bytes](half(a),|x| Ok(half(x)?+1))?", "succeeded", "c"),
            (5, "and_then[usize,usize,Bytes](half(a),|x| Ok(half(x)?+1))?", "failed", "a b"),
            (5, "half(x)?", "succeeded", "c"), (5, "half(x)?", "failed", "a"),
            (6, "and_then[usize,usize,Bytes](half(4),|x| { let y=half(x)? ...", "succeeded", "c"),
            (6, "and_then[usize,usize,Bytes](half(4),|x| { let y=half(x)? ...", "failed", ""),
            (6, "half(x)?", "succeeded", "c"), (6, "half(x)?", "failed", ""),
            (7, "if y>5", "true", ""), (7, "if y>5", "false", "c"),
            (7, "half(6)?", "succeeded", "c"), (7, "half(6)?", "failed", ""),
            (8, "half(8)?", "succeeded", "c"), (8, "half(8)?", "failed", "")])

    def test_a_question_mark_in_a_function_with_a_mut_parameter(self):
        source = """fn digit(s:Bytes,mut at:usize)->Result[usize,Bytes] = {
  if at==s.len { return Err("end") }
  at=at+1
  Ok(widen(s[at-1])-48)
}
fn pair(s:Bytes,mut at:usize,n:usize,mut seen:usize)->Result[usize,Bytes] = {
  let a=digit(s,mut at)?
  seen=seen+n
  let b=digit(s,mut at)?
  Ok(a*10+b)
}
fn main()->Unit = {
  let mut at=0
  let mut seen=0
  match pair(arg(0),mut at,1,mut seen) { Ok(n) => print_num(n+seen), Err(e) => print_line(e) }
}
"""
        rows = self.rows({"main.slop": source}, [("no", "main.slop", "end\\n", ""), ("half", "main.slop", "end\\n", "4"), ("yes", "main.slop", "43\\n", "42")],
                         function=["pair"])
        self.assertEqual(rows, [
            (6, "fn pair", "called", "no half yes"),
            (7, "digit(s,mut at)?", "succeeded", "half yes"), (7, "digit(s,mut at)?", "failed", "no"),
            (9, "digit(s,mut at)?", "succeeded", "yes"), (9, "digit(s,mut at)?", "failed", "half")])

    def test_a_question_mark_in_a_function_with_a_writable_slice(self):
        source = """fn digit(s:Bytes,at:usize)->Result[u8,Bytes] = if at<s.len then Ok(s[at]) else Err("end")
fn fill(src:Bytes,mut dst:[u8],mut done:usize)->Result[usize,Bytes] = {
  dst.set(0,digit(src,0)?)
  done=done+1
  if dst.len>1 { dst.set(1,digit(src,1)?) }
  Ok(done)
}
fn main()->Unit = {
  let mut row=Vec[u8]()
  for i in 0..4 { row.push(7) }
  let mut done=0
  match fill(arg(0),mut row[1..3],mut done) { Ok(n) => print_num(n), Err(e) => print_line(e) }
  print_num(widen(row[1])+widen(row[2]))
}
"""
        rows = self.rows({"main.slop": source}, [("no", "main.slop", "end\\n14\\n", ""), ("half", "main.slop", "end\\n55\\n", "0"),
                                                 ("yes", "main.slop", "1\\n97\\n", "01")], function=["fill"])
        self.assertEqual(rows, [
            (2, "fn fill", "called", "no half yes"),
            (3, "digit(src,0)?", "succeeded", "half yes"), (3, "digit(src,0)?", "failed", "no"),
            (5, "if dst.len>1", "true", "half yes"), (5, "if dst.len>1", "false", ""),
            (5, "digit(src,1)?", "succeeded", "yes"), (5, "digit(src,1)?", "failed", "half")])

    def test_the_measure_of_a_loop_runs(self):
        source = """use std.result.{and_then}
fn left(i:usize)->Result[usize,usize] = if i<=2 then Ok(2-i) else Err(i)
fn half(n:usize)->Result[usize,usize] = if n%2==0 then Ok(n/2) else Err(n)
fn run(n:usize)->Result[usize,usize] = {
  let a=and_then[usize,usize,usize](half(1),|x| Ok(half(x)?+1))
  let mut i=0
  while i<2 decreases left(i+n)?+(if i==0 then 1 else 0) { i=i+half(2)? }
  Ok(left(i)?+i)
}
fn main()->Unit = match run(argc()) { Ok(n) => print_num(n), Err(e) => print_num(100+e) }
"""
        rows = self.rows({"main.slop": source}, [("a", "main.slop", "2\\n"), ("b", "main.slop", "2\\n", "x"), ("c", "main.slop", "103\\n", "x", "x", "x")],
                         function=["run"])
        self.assertEqual(rows, [
            (4, "fn run", "called", "a b c"),
            (5, "half(x)?", "succeeded", ""), (5, "half(x)?", "failed", ""),
            (7, "while i<2", "ran", "a b c"),
            (7, "left(i+n)?", "succeeded", "a b"), (7, "left(i+n)?", "failed", "c"),
            (7, "if i==0", "true", "a b"), (7, "if i==0", "false", "a b"),
            (7, "half(2)?", "succeeded", "a b"), (7, "half(2)?", "failed", ""),
            (8, "left(i)?", "succeeded", "a b"), (8, "left(i)?", "failed", "")])

    def test_question_marks_that_cannot_be_matched(self):
        """The C has text like that of a question mark, or no code for the function."""
        source = """fn check(n:usize)->Result[usize,usize] = Ok(n)
fn odd(n:usize)->Result[usize,usize] = {
  print_line("if (try_t_1.tag == 2) {")
  Ok(check(n)?)
}
fn unused(n:usize)->Result[usize,usize] = Ok(check(n)?)
fn main()->Unit = match odd(3) { Ok(n) => print_num(n), Err(e) => print_num(e) }
"""
        result = self.cover({"main.slop": source}, [("t", "main.slop", "if (try_t_1.tag == 2) {\\n3\\n")])
        self.assertEqual([(row["line"], row["branch"], row["covered"]) for row in result["branches"] if row["kind"] == "try"],
                         [(4, "ok", None), (4, "error", None), (6, "ok", False), (6, "error", False)])

    def test_generic_functions_and_lambdas(self):
        source = """use std.iter.{collect}
use std.option.{Option}
fn largest[T:Copy](in xs:[T],n:usize)->Option[T] = if n<xs.len then Some(xs[n]) else None
fn main()->Unit = {
  let mut a=Vec[usize]()
  let mut b=Vec[u8]()
  a.push(4)
  a.push(5)
  let small=a |> collect(|n| if n==4 then Some(n*2) else None)
  print_num(small.len)
  match largest(a,argc()) { Some(n) => print_num(n), None => print_line("no") }
  match largest(b,argc()) { Some(n) => print_num(n), None => print_line("no") }
}
"""
        rows = self.rows({"main.slop": source}, [("one", "main.slop", "1\\n5\\nno\\n", "x"), ("two", "main.slop", "1\\nno\\nno\\n", "x", "y")])
        self.assertEqual(rows, [
            (3, "fn largest", "called", "one two"), (3, "if n<xs.len", "true", "one"), (3, "if n<xs.len", "false", "one two"),
            (4, "fn main", "called", "one two"), (9, "if n==4", "true", "one two"), (9, "if n==4", "false", "one two"),
            (11, "Some(n)", "matched", "one"), (11, "None", "matched", "two"), (12, "Some(n)", "matched", ""), (12, "None", "matched", "one two")])

    def test_contracts_do_not_run(self):
        source = """fn small(n:usize)->Bool !{} = n<10
fn tiny(n:usize)->Bool !{} = if n<3 then true else small(n)
fn next(n:usize)->usize !{}
  requires tiny(n)
  ensures out==(if n==0 then 1 else n+1)
= {
  ghost before=saved(n)
  prove before==n
  n+1
}
fn saved(n:usize)->usize !{} = n
fn main()->Unit = {
  let mut i=0
  while i<3 invariant i<=3 && (if i==0 then true else i>0) decreases 3-i { i=next(i) }
  print_num(i)
}
"""
        self.assertEqual(self.rows({"main.slop": source}, [("t", "main.slop", "3\\n")]),
                         [(3, "fn next", "called", "t"), (12, "fn main", "called", "t"), (14, "while i<3", "ran", "t")])

    def test_which_functions_only_contracts_use(self):
        """Another meaning of the same name says nothing about a function."""
        files = {"lib.slop": """pub type Limits = {small:usize,odd:usize}
fn fits(n:usize)->Bool !{} = n<100
fn even(n:usize)->Bool !{} = if n==0 then true else if n==1 then false else even(n-2)
fn first(n:usize)->Bool !{} decreases n = if n==0 then true else second(n-1)
fn second(n:usize)->Bool !{} decreases n = if n==0 then true else first(n-1)
fn tiny(n:usize)->Bool !{} = n<9
pub type Digit = private {n:usize} where tiny(n)
pub fn add(n:usize)->usize requires fits(n) && even(n) && first(n) = n+1
pub fn small()->usize = 3
""", "main.slop": """use lib.{add,Limits}
fn small(n:usize)->Bool !{} = n<100
fn odd()->usize = 3
fn fits(n:usize)->Bool !{} = n>3
fn next(n:usize,m:Limits)->usize requires small(n) && n<m.odd = n+1
fn lost(n:usize)->usize = if n>0 then lost(n-1) else 0
fn main()->Unit = {
  let even=argc()
  let limits=Limits(1,9)
  print_num(next(add(even),limits)+limits.small)
}
"""}
        rows = self.rows(files, [("t", "main.slop", "3\\n")])
        self.assertEqual([row for row in rows if row[1].startswith("fn")], [
            (8, "fn add", "called", "t"), (9, "fn small", "called", ""), (3, "fn odd", "called", ""), (4, "fn fits", "called", ""),
            (5, "fn next", "called", "t"), (6, "fn lost", "called", ""), (7, "fn main", "called", "t")])
        with self.assertRaises(Problem) as caught:
            self.cover(files, [("t", "main.slop", "3\\n")], function=["tiny"])
        self.assertEqual(str(caught.exception), "only contracts use tiny, so it never runs")

    def test_claims_inside_a_loop(self):
        source = """fn main()->Unit = {
  for i in 0..argc() invariant i<=argc() {
    prove i<argc()
    if i==5 { print_line("five") }
  }
  for i in 0..3 {
    let j=i
    prove j==i
    print_num(j)
  }
}
"""
        self.assertEqual(self.rows({"main.slop": source}, [("t", "main.slop", "0\\n1\\n2\\n", "x")]), [
            (1, "fn main", "called", "t"), (2, "for i in 0..argc()", "ran", "t"), (4, "if i==5", "true", ""), (4, "if i==5", "false", "t"),
            (6, "for i in 0..3", "ran", "t")])

    def test_an_expression_on_two_lines(self):
        source = """type Kind = A | B | C
fn kind(n:usize)->Kind = if n==0 then A else if n==1 then B else C
fn pick(k:Kind,a b:usize)->usize = 1+(match k { A => a
   -b, B => { a
  }, C => sum(a,
  b) })
fn sum(a b:usize)->usize = a+b
fn main()->Unit = print_num(pick(kind(argc()),5,2))
"""
        rows = self.rows({"main.slop": source}, [("a", "main.slop", "4\\n"), ("b", "main.slop", "6\\n", "x"), ("c", "main.slop", "8\\n", "x", "x")],
                         function=["pick"])
        self.assertEqual([row[1:] for row in rows], [("fn pick", "called", "a b c"), ("A", "matched", "a"), ("B", "matched", "b"), ("C", "matched", "c")])

    def test_labels_and_comments(self):
        source = """fn main()->Unit = { // {
  if ((argc()==0)) // } then
  { print_num(1) } else { // {
    print_num(2) }
  let n=if (argc()>1) then (3) else (4)
  for i in 0..(n+1) { // a { b
    if i==1 && // both
      n==4 { print_num(i) }
  }
  for i in 0..0 {}
  let mut k=0
  while (k<(2)) decreases (2-k) { k=k+1 }
}
"""
        rows = self.rows({"main.slop": source}, [("t", "main.slop", "1\\n1\\n")])
        self.assertEqual(rows, [
            (1, "fn main", "called", "t"), (2, "if ((argc()==0))", "true", "t"), (2, "if ((argc()==0))", "false", ""),
            (5, "if (argc()>1)", "true", ""), (5, "if (argc()>1)", "false", "t"), (6, "for i in 0..(n+1)", "ran", "t"),
            (7, "if i==1 && n==4", "true", "t"), (7, "if i==1 && n==4", "false", "t"),
            (10, "for i in 0..0", "ran", ""), (12, "while (k<(2))", "ran", "t")])

    def test_names_that_look_like_marks(self):
        source = "fn zqm(n:usize)->usize = n\nfn main()->Unit = { let zqb=zqm(1)\n  print_line(\"if (try_t_1.tag == 2) {\")\n  print_num(zqb) }\n"
        rows = self.rows({"main.slop": source}, [("t", "main.slop", "if (try_t_1.tag == 2) {\\n1\\n")])
        self.assertEqual([row[1:] for row in rows], [("fn zqm", "called", "t"), ("fn main", "called", "t")])

    def test_a_mark_that_the_compiler_refuses(self):
        mark = cover.Build.mark

        def wrong(build, file, node, form, *branches):
            # A number is no condition.
            mark(build, file, node, "test" if branches[0].kind == "for" else form, *branches)
        with mock.patch.object(cover.Build, "mark", wrong):
            result = self.cover({"main.slop": self.SOURCE}, self.TESTS)
        found = {row["text"]: row["covered"] for row in result["branches"]}
        self.assertEqual(found["for j in 1..n"], None)
        self.assertEqual(found["while i<n"], True)
        self.assertEqual(result["summary"]["branches"], {"covered": 7, "total": 12, "unmeasured": 1})
        self.assertEqual({test["status"] for test in result["tests"]}, {"passed"})

    def test_a_folder_behind_a_link(self):
        """The compiler names files by their real paths when it refuses a mark."""
        (self.work / "real").mkdir()
        (self.work / "link").symlink_to("real")
        self.addCleanup(setattr, tempfile, "tempdir", tempfile.tempdir)
        tempfile.tempdir = str(self.work / "link")
        self.test_a_mark_that_the_compiler_refuses()


class ProgramTests(CoverTest):
    def test_several_programs_share_a_file(self):
        files = {"lib/sign.slop": "pub fn sign(n:usize)->usize = if n>3 then 1 else 0\n",
                 "a.slop": "use lib.sign.{sign}\nfn main()->Unit = print_num(sign(9))\n",
                 "b.slop": "use lib.sign.{sign}\nfn main()->Unit = print_num(sign(argc()))\n"}
        rows = self.rows(files, [("a", "a.slop", "1\\n"), ("b", "b.slop", "0\\n"), ("c", "b.slop", "0\\n", "x")], file=[str(self.work / "lib/sign.slop")])
        self.assertEqual(rows, [(1, "fn sign", "called", "a b c"), (1, "if n>3", "true", "a"), (1, "if n>3", "false", "b c")])

    def test_a_program_that_cannot_measure_a_shared_branch(self):
        """Nobody knows if the branch ran, unless another program saw it."""
        files = {"lib.slop": """fn check(n:usize)->Result[usize,usize] = if n==0 then Err(n) else Ok(n)
pub fn odd[T:Copy](t:T,n:usize)->Result[usize,usize] = {
  print_line("if (try_t_1.tag == 2) {")
  Ok(check(n)?)
}
pub fn one()->usize = 1
""", "a.slop": "use lib.{odd}\nfn main()->Unit = match odd(3,argc()) { Ok(n) => print_num(n), Err(e) => print_num(e) }\n",
                 "b.slop": "use lib.{one}\nfn main()->Unit = print_num(one())\n"}
        result = self.cover(files, [("a", "a.slop", "if (try_t_1.tag == 2) {\\n0\\n"), ("b", "b.slop", "1\\n")], file=[str(self.work / "lib.slop")])
        self.assertEqual([(row["branch"], row["covered"], row["tests"]) for row in result["branches"] if row["function"] == "odd"],
                         [("call", True, ["a"]), ("ok", None, []), ("error", None, [])])

    def test_an_escaped_path(self):
        self.write({"a b/m\\n.slop": "fn main()->Unit = print_num(1)\n"}, [])
        (self.work / "tests.tsv").write_text(f"t\t{self.work}/a\\x20b/m\\\\n.slop\t\t1\\n\t\t0\n".replace("slop cover ", "slop\\x20cover\\x20"))
        result = cover.cover(SimpleNamespace(tests=[], suite=str(self.work / "tests.tsv"), root=str(self.work), std_root=None, jobs=1, timeout=None,
                                             file=None, function=None, variant=None, since=None, std=False))
        self.assertEqual([test["status"] for test in result["tests"]], ["passed"])

    def test_an_import_through_a_link(self):
        (self.work / "lib").mkdir()
        (self.work / "lib/sign.slop").symlink_to("../real.slop")
        files = {"real.slop": "pub fn sign(n:usize)->usize = if n>3 then 1 else 0\n",
                 "a.slop": "use lib.sign.{sign}\nfn main()->Unit = print_num(sign(9))\n"}
        self.assertEqual(self.rows(files, [("a", "a.slop", "1\\n")])[2:], [(1, "if n>3", "true", "a"), (1, "if n>3", "false", "")])

    def test_locked_packages(self):
        # A mark in a package would break its lock. One of these is next to the root, and it locks another one.
        proj = project(self.work, {"proj/main.slop": "use math.calc.{answer}\nuse near.{less}\nuse box.lid.{shut}\n"
                                   "fn main()->Unit !{io,args} = if answer()==42 { print_num(less(shut())) } else { print_num(0) }\n",
                                   "proj/near.slop": "pub fn less(n:usize)->usize = if n>1 then 1 else 2\n",
                                   "proj/deep/box/lid.slop": "pub fn shut()->usize = if argc()==9 then 7 else 3\n"})
        with open(proj / "slop.packages", "a") as out:
            out.write(f"box deep/box {digest(proj / 'deep/box')}\n")
        tests = [("one", "proj/main.slop", "1\\n")]
        for std in (False, True):
            rows = [row for row in self.cover({}, tests, root=str(proj), std=std)["branches"] if row["file"].startswith(str(self.work))]
            self.assertEqual([(Path(row["file"]).name, row["text"], row["branch"], row["covered"]) for row in rows], [
                ("main.slop", "fn main", "call", True), ("main.slop", "if answer()==42", "then", True), ("main.slop", "if answer()==42", "else", False),
                ("near.slop", "fn less", "call", True), ("near.slop", "if n>1", "then", True), ("near.slop", "if n>1", "else", False)])
        with self.assertRaisesRegex(Problem, r"calc\.slop is in the locked package math, which slop cover doesn't measure"):
            self.cover({}, tests, root=str(proj), file=[str(self.work / "pkg/calc.slop")])
        (self.work / "util/bits.slop").write_text("pub fn number()->usize = 42\n")
        with self.assertRaisesRegex(Problem, "util: expected SHA-256"):
            self.cover({}, tests, root=str(proj))

    def test_the_standard_library(self):
        files = {"a.slop": "use std.option.{Option,unwrap_or}\nfn main()->Unit = print_num(unwrap_or(Some(3),4))\n"}
        self.assertEqual(self.rows(files, [("a", "a.slop", "3\\n")]), [(2, "fn main", "called", "a")])
        rows = self.rows(files, [("a", "a.slop", "3\\n")], std=True, function=["unwrap_or"])
        self.assertEqual([row[1:] for row in rows], [("fn unwrap_or", "called", "a"), ("None", "matched", ""), ("Some(value)", "matched", "a")])

    def test_a_program_that_stops_early(self):
        source = """fn main()->Unit = {
  let mut v=Vec[usize]()
  v.push(1)
  let mut i=0
  if argc()==1 { print_num(v[argc()]) }
  if argc()==2 { while i<900000000000 decreases 900000000000-i { i=i+argc()-1 } }
  if argc()==3 { while i<900000000000 decreases 900000000000-i { i=i+argc()-2
    print_line("on and on") } }
  print_num(1)
}
"""
        result = self.cover({"main.slop": source}, [("bad", "main.slop", "", "x"), ("stuck", "main.slop", "", "x", "y"), ("long", "main.slop", "", "x", "y", "z"),
                                                    ("fine", "main.slop", "1\\n")], timeout=700)
        self.assertEqual({test["name"]: test["status"] for test in result["tests"]},
                         {"bad": "failed", "stuck": "timed out", "long": "output limit", "fine": "passed"})
        self.assertEqual([(row["line"], row["branch"], row["tests"]) for row in result["branches"]], [
            (1, "call", ["bad", "stuck", "long", "fine"]), (5, "then", ["bad"]), (5, "else", ["stuck", "long", "fine"]),
            (6, "then", ["stuck"]), (6, "else", ["long", "fine"]), (6, "body", ["stuck"]),
            (7, "then", ["long"]), (7, "else", ["fine"]), (7, "body", ["long"])])

    def test_another_standard_library(self):
        shutil.copytree(ROOT / "std", self.work / "other")
        path = self.work / "other/option.slop"
        path.write_text(path.read_text() + "\npub fn extra(n:usize)->usize = if n==0 then 7 else 8\n")
        files = {"a.slop": "use std.option.{extra}\nfn main()->Unit = print_num(extra(0))\n"}
        rows = self.rows(files, [("a", "a.slop", "7\\n")], std=True, std_root=str(self.work / "other"), function=["extra"])
        self.assertEqual([row[1:] for row in rows], [("fn extra", "called", "a"), ("if n==0", "true", "a"), ("if n==0", "false", "")])

    def test_a_program_does_not_notice(self):
        """The environment, the open files and the arguments are the same as in a normal build."""
        source = """fn main()->Unit = {
  print_num(argc())
  print_line(env_value("SLOP_COVER"))
}
"""
        self.assertEqual(len(self.rows({"main.slop": source}, [("t", "main.slop", "1\\n\\n", "x")])), 1)

    def test_choosing_tests(self):
        rows = self.rows({"main.slop": BranchTests.SOURCE}, BranchTests.TESTS, tests=["two"], function=["show"])
        self.assertEqual([row[3] for row in rows], ["two", "", "two", "", "", ""])

    def test_the_arms_for_a_variant(self):
        files = {"reply.slop": "pub type Reply = Sent(usize) | Lost | Late\n",
                 "main.slop": """use reply.{Reply}
use std.option.{Option}
type Mine = Gone | Found
fn a(r:Reply)->usize = match r { Sent(n) => n, Lost | Late => 0 }
fn b(m:Mine)->usize = match m { Gone => 1, Found => 2 }
fn main()->Unit = { print_num(a(Late))
  print_num(b(Found)) }
"""}
        tests = [("t", "main.slop", "0\\n2\\n")]
        self.assertEqual(self.rows(files, tests, variant="Lost"), [(4, "Lost | Late", "matched", "t")])
        self.assertEqual(self.rows(files, tests, variant="Mine.Gone"), [(5, "Gone", "matched", "")])
        for name, message in (("Reply.Gone", "no match in these programs handles Reply.Gone. Did you mean Mine.Gone, Reply.Late, Reply.Lost, Reply.Sent?"),
                              ("nope", "no match in these programs handles nope")):
            with self.subTest(name=name), self.assertRaises(Problem) as caught:
                self.cover(files, tests, variant=name)
            self.assertEqual(str(caught.exception), message)
        # A filter that leaves nothing would pass --check.
        for options in ({"variant": "Gone", "function": ["a"]}, {"variant": "Some", "tests": ["t"]}):
            with self.subTest(options=options), self.assertRaisesRegex(Problem, "is outside the code that you chose|no match in these programs"):
                self.cover(files, tests, **options)

    def test_branches_that_changed(self):
        source = "fn f(n:usize)->usize = {\n  if n==0 {\n    return 1\n  }\n  let mut k=3\n  if n==1 {\n    k=2\n  } else {\n    k=5\n  }\n  k\n}\n"
        source += "fn main()->Unit = {\n  print_num(f(argc()))\n}\n"
        tests = [("t", "main.slop", "1\\n")]
        self.write({"main.slop": source}, tests)

        def git(*command):
            subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a", *command], cwd=self.work, check=True, capture_output=True)
        git("init", "-q")
        git("add", "main.slop")
        git("commit", "-qm", "first")
        self.assertEqual(self.rows({}, tests, since="HEAD"), [])
        self.assertEqual(self.rows({"main.slop": source.replace("k=5", "k=6")}, tests, since="HEAD"),
                         [(1, "fn f", "called", "t"), (6, "if n==1", "false", "")])
        self.assertEqual(self.rows({"main.slop": source.replace("n==0", "n<1")}, tests, since="HEAD"),
                         [(1, "fn f", "called", "t"), (2, "if n<1", "true", "t"), (2, "if n<1", "false", "")])
        for attributes in ("", "*.slop -diff\n", "*.slop binary\n"):
            # Deleting a line changes the branch around it, whatever Git thinks of the file.
            (self.work / ".gitattributes").write_text(attributes)
            with self.subTest(attributes=attributes):
                self.assertEqual(self.rows({"main.slop": source.replace("    k=2\n", "")}, tests, since="HEAD"),
                                 [(1, "fn f", "called", "t"), (6, "if n==1", "true", "")])
        self.assertEqual(self.rows({"main.slop": source.replace("fn main", "\nfn main")}, tests, since="HEAD"), [])
        with self.assertRaises(Problem) as caught:
            self.cover({}, tests, since="^HEAD")
        self.assertEqual(str(caught.exception), "--since needs a Git revision, and ^HEAD is not one")
        rows = self.rows({"main.slop": "use new.{one}\n" + source.replace("f(argc())", "one()"), "new.slop": "pub fn one()->usize = 1\n"}, tests, since="HEAD")
        self.assertEqual([row[1] for row in rows], ["fn main", "fn one"])

    def test_problems(self):
        good = "fn main()->Unit = print_num(1)\n"
        tests = [("t", "main.slop", "1\\n")]
        for files, options, message in (
            ({"main.slop": "fn main()->Unit = print_num(one())\n"}, {}, "unknown function one"),
            ({"main.slop": "fn main()->Unit = {\n  let a=\n}\n"}, {}, "expected an expression here, found }. The line above is not finished"),
            ({"main.slop": good}, {"variant": ""}, "no match in these programs handles "),
            ({"main.slop": good}, {"function": ["nope"]}, "no program in this suite has a function nope"),
            ({"main.slop": good}, {"file": ["nope.slop"]}, "no program in this suite uses nope.slop"),
            ({"main.slop": "use lib.{one}\nfn main()->Unit = print_num(one())\n", "lib.slop": "pub fn one()->usize = 1\n"},
             {"function": ["one"], "file": [str(self.work / "main.slop")]}, "no program in this suite has a function one in the chosen files"),
            ({"main.slop": good}, {"tests": ["nope"]}, f"{self.work}/tests.tsv: unknown test nope"),
            ({"main.slop": good}, {"jobs": 0}, "jobs must be 1 through 32"),
            ({"main.slop": good}, {"root": "/nope"}, "--root needs a folder, and /nope is not one"),
            ({"main.slop": good}, {"since": "HEAD"}, f"--since needs a Git repository, and {cover.shown(str(self.work / 'main.slop'))} is not in one"),
        ):
            with self.subTest(message=message), self.assertRaises(Problem) as caught:
                self.cover(files, tests, **options)
            self.assertEqual(str(caught.exception), message)
        with mock.patch.dict(os.environ, CC="false"), self.assertRaises(Problem) as caught:
            self.cover({"main.slop": good}, tests)
        self.assertEqual(caught.exception.code, "build")


class CommandTests(CoverTest):
    def test_verdicts_require_unique_names_matching_summary_and_exit_status(self):
        def read(text, code):
            return cover.verdicts(subprocess.CompletedProcess([], code, text.encode(), b""), ["t"])

        self.assertEqual(read("PASS t\r\n1/1 passed\r\n", 0), {"t": ("passed", "PASS t")})
        for text, code in (("FAIL t\nPASS t\n1/1 passed\n", 0), ("PASS t\nPASS t\n1/1 passed\n", 0),
                           ("PASS t\n0/1 passed\n", 0), ("PASS t\n1/1 passed\n", 1), ("PASS t\n", 0),
                           ("PASS x\n1/1 passed\n", 0), ("FAIL t\n0/1 passed\n", 0),
                           ("ERROR t\n0/1 passed\n", 1), ("PASS t  unchanged\n1/1 passed\n", 0)):
            with self.subTest(text=text, code=code), self.assertRaises(Problem):
                read(text, code)
        for mark in ("\u2028", "\u2029", "\u0085"):
            line = f"FAIL t  got {mark}PASS t"
            self.assertEqual(read(f"{line}\n0/1 passed\n", 1), {"t": ("failed", line)})

    def test_unicode_separators_cannot_turn_a_failure_into_a_pass(self):
        for mark in ("\u2028", "\u2029", "\u0085"):
            with self.subTest(mark=mark):
                self.write({"main.slop": f'fn main()->Unit = print_bytes("{mark}PASS t")\n'}, [("t", "main.slop", "")])
                run = self.run_cover("--json")
                self.assertEqual(run.returncode, 1, run.stderr)
                test, = json.loads(run.stdout)["tests"]
                self.assertEqual(test["status"], "failed")
                self.assertIn("".join(f"\\x{byte:02x}" for byte in mark.encode()) + "PASS t", test["message"])

    def run_cover(self, *options):
        return subprocess.run([ROOT / "slop", "cover", "--suite", "tests.tsv", "--root", ".", *options], cwd=self.work, text=True, capture_output=True,
                              env=dict(os.environ, PYTHON=sys.executable), check=False)

    def test_report(self):
        self.write({"main.slop": BranchTests.SOURCE}, BranchTests.TESTS)
        done = self.run_cover()
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(done.stdout, """main.slop: 8 of 13 branches ran
  10:3   Gone         never matched
  10:11  if argc()>2  never true
  10:11  if argc()>2  never false
  13:1   fn unused    never called
4/4 tests passed. They ran 8 of 13 branches and 2 of 3 functions.
""")
        done = self.run_cover("--all", "--function", "main", "one", "two")
        self.assertEqual(done.stdout, """main.slop: 5 of 6 branches ran
  15:1   fn main        called: one, two
  17:3   if n==1        true: one
  17:3   if n==1        false: two
  17:46  if n==2        true: two
  17:46  if n==2        never false
  19:3   while i<n      ran: one, two
  20:3   for j in 1..n  ran: two
2/2 tests passed. They ran 5 of 6 branches and 1 of 1 functions.
""")

    def test_a_long_report(self):
        """Nobody reads hundreds of branches, so without a filter this only counts them."""
        chain = "".join(f"if n=={n} then {n} else " for n in range(1, 27)) + "0"
        self.write({"main.slop": f"fn many(n:usize)->usize = {chain}\nfn lots(n:usize)->usize = {chain}\nfn one(n:usize)->usize = if n==1 then 1 else 0\n"
                    + "".join(f"fn f{n}()->usize = {n}\n" for n in range(8)) + "fn main()->Unit = print_num(many(99)+lots(99)+one(1)+one(2))\n"}, [("t", "main.slop", "1\\n")])
        self.assertEqual(self.run_cover().stdout, """main.slop: 54 of 106 branches ran
  missed most: many 26, lots 26
  never called: f0, f1, f2, f3, f4, f5 and 2 more
To list the branches, add --file, --function or --since. Add --all to list every branch.
1/1 tests passed. They ran 54 of 106 branches and 4 of 12 functions.
""")
        self.assertEqual(self.run_cover("--file", "main.slop").stdout.count(" never "), 60)
        self.assertEqual(len(self.run_cover("--all").stdout.splitlines()), 106 + 12 + 2)
        self.assertEqual(self.run_cover("--function", "f1").stdout.splitlines()[1], "  5:1  fn f1  never called")

    def test_a_report_with_an_unmeasured_branch(self):
        """It has a line of its own, and --check doesn't pass."""
        names = ", ".join(f"t{n}" for n in range(1, 5))
        self.write({"main.slop": """fn check(n:usize)->Result[usize,usize] = Ok(n)
fn main()->Unit = {
  print_line(match odd(1000000+1000000+1000000,1000000+1000000+1000000) { Ok(n) => "yes", Err(e) => "no" })
}
fn odd(n:usize,m:usize)->Result[usize,usize] = {
  print_line("if (try_t_1.tag == 2) {")
  Ok(check(n)?)
}
"""}, [(f"t{n}", "main.slop", "if (try_t_1.tag == 2) {\\nyes\\n") for n in range(1, 7)])
        done = self.run_cover("--check", "--function", "odd")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (1, """main.slop: 0 of 0 branches ran
  7:6  check(n)?  can't be measured
  7:6  check(n)?  can't be measured
6/6 tests passed. They ran 0 of 0 branches and 1 of 1 functions, and 2 can't be measured.
""", ""))
        self.assertIn(f"called: {names} and 2 more\n", self.run_cover("--all", "--function", "odd").stdout)

    def test_status(self):
        self.write({"main.slop": BranchTests.SOURCE}, [*BranchTests.TESTS, ("wrong", "main.slop", "4\\n", "a")])
        self.assertEqual(self.run_cover("--check", "one").returncode, 1)
        self.assertEqual(self.run_cover("--check", "--function", "main", "none", "one", "two", "three").returncode, 0)
        done = self.run_cover("one", "wrong")
        self.assertEqual((done.returncode, done.stdout.split("\n")[0]), (1, "FAIL wrong  stdout byte 0 expected 52, got 51: line 1 expected \"4\\n\", got \"3\\n\""))
        self.assertIn("1/2 tests passed.", done.stdout)

    def test_json(self):
        self.write({"main.slop": BranchTests.SOURCE}, BranchTests.TESTS)
        done = self.run_cover("--json", "--variant", "Reply.Failed")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        result = json.loads(done.stdout)
        source, start = BranchTests.SOURCE, BranchTests.SOURCE.index("Failed(text)")
        self.assertEqual(result["branches"], [{
            "file": str(self.work / "main.slop"), "line": 6, "column": 3, "start": start, "end": source.index("  },\n  Gone") + 3, "function": "show",
            "kind": "match", "branch": "arm", "text": "Failed(text)", "covered": True, "tests": ["two"]}])
        self.assertEqual(result["summary"], {"branches": {"covered": 1, "total": 1, "unmeasured": 0},
                                             "functions": {"covered": 0, "total": 0, "unmeasured": 0}})
        self.assertEqual(result["tests"][0], {"name": "none", "program": str(self.work / "main.slop"), "status": "passed", "message": "PASS none"})
        done = self.run_cover("--json", "--function", "nope")
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertEqual(json.loads(done.stderr), {"category": "cover", "code": "usage", "message": "no program in this suite has a function nope"})

    def test_a_program_that_does_not_compile(self):
        self.write({"main.slop": "fn main()->Unit = one()\n"}, [("t", "main.slop", "")])
        done = self.run_cover()
        self.assertEqual((done.returncode, done.stdout, done.stderr), (2, "", "main.slop:1:19: unknown function one\n"))

    def test_nothing_is_left_behind(self):
        self.write({"main.slop": BranchTests.SOURCE}, BranchTests.TESTS)
        temporary = self.work / "tmp"
        temporary.mkdir()
        with mock.patch.dict(os.environ, TMPDIR=str(temporary)):
            self.assertEqual(self.run_cover().returncode, 0)
        self.assertEqual(list(temporary.iterdir()), [])
        self.assertEqual(sorted(path.name for path in self.work.iterdir()), ["main.slop", "tests.tsv", "tmp"])

    def test_a_signal_at_the_worst_moment(self):
        """Right after a folder or a command is made, and while a folder goes away."""
        for wrapped in ("tempfile.mkdtemp", "tempfile._get_default_tempdir", "tempfile.TemporaryDirectory._rmtree", "subprocess.Popen"):
            place, _, name = wrapped.rpartition(".")
            script = f"""
import os, signal, subprocess, sys, tempfile
sys.path.insert(0, {str(ROOT / "tools")!r})
import cover
real = {wrapped}
def wrapper(*arguments, **options):
    {place}.{name} = {"staticmethod(real)" if place.count(".") else "real"}
    found = real(*arguments, **options) if {name != "_rmtree"} else None
    os.kill(os.getpid(), signal.SIGTERM)
    sum(range(1000))
    return found if {name != "_rmtree"} else real(*arguments, **options)
cover.handle_signals()
{place}.{name} = {"staticmethod(wrapper)" if place.count(".") else "wrapper"}
with cover.temporary(".test.") as folder:
    cover.Commands(folder).run(["sleep", "3"] if {name == "Popen"} else ["true"])
print("not stopped")
"""
            with self.subTest(wrapped=wrapped):
                self.work.joinpath("temporary").mkdir(exist_ok=True)
                started = time.monotonic()
                done = subprocess.run([sys.executable, "-c", script], env={**os.environ, "TMPDIR": str(self.work / "temporary")}, capture_output=True, text=True, check=False)
                self.assertEqual((done.returncode, done.stdout, done.stderr, list(self.work.joinpath("temporary").iterdir())), (143, "", "", []))
                self.assertLess(time.monotonic() - started, 2.5)

    def test_a_signal_stops_the_tests(self):
        """Only the tool itself gets the signal. The test says that it runs by making a file."""
        source = """use std.fs.{replace_durable}
fn main()->Unit = {
  match replace_durable(arg(0),"") { Ok => (), Err(e) => print_line("no") }
  let mut i=0
  while i<900000000000 decreases 900000000000-i { i=i+argc() }
}
"""
        temporary, ready = self.work / "tmp", self.work / "ready"
        temporary.mkdir()
        self.write({"main.slop": source}, [("t", "main.slop", "", str(ready))])
        for number, code in ((signal.SIGTERM, 143), (signal.SIGINT, 130), (signal.SIGINT, 130)):
            with self.subTest(number=number):
                process = subprocess.Popen([sys.executable, ROOT / "tools/cover.py", "--suite", "tests.tsv", "--root", "."], cwd=self.work,
                                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=dict(os.environ, TMPDIR=str(temporary)),
                                           # A job in the background starts without Ctrl-C.
                                           preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
                while not ready.exists() and process.poll() is None:
                    time.sleep(.02)
                process.send_signal(number)
                process.communicate(timeout=30)
                self.assertEqual(process.returncode, code)
                self.assertEqual(list(temporary.iterdir()), [])
                ready.unlink()


if __name__ == "__main__":
    unittest.main()
