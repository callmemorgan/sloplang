import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
COMPILER = Path(shutil.which(os.environ.get("SLOPC", str(ROOT / "build/slopc")))).resolve()


class RefsTests(unittest.TestCase):
    maxDiff = None
    SHAPES = """\
pub type Shape = Square(usize) | Empty
pub type Side = {n:usize,unit:usize}
pub fn area(s:Shape)->usize !{} = match s {
  Square(n) => n*n,
  Empty => 0
}
fn n()->usize !{} = 3
pub fn twice(n:usize)->usize !{}
  requires n<100
= n+n
"""
    APP = """\
use lib.shapes.{Shape,Side,area,twice}
type Step = fn(usize)->usize !{}
// area is only a word here.
fn apply(f:Step,n:usize)->usize = f(n)
fn show(s:Shape)->Unit = {
  print_num(area(s))
  print_num(apply(twice,twice(2)))
}
fn main()->Unit = {
  let mut side=Side(2,1)
  side.n=4
  Square(side.n) |> show
  show(Empty)
  let small=area(Empty)
  print_num(small)
}
"""

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="slop refs "))).resolve()
        # Without --root, the search covers the Git repository.
        (self.work / ".git").mkdir()
        self.write({"lib/shapes.slop": self.SHAPES, "app.slop": self.APP})

    def write(self, files):
        for path, source in files.items():
            (self.work / path).parent.mkdir(parents=True, exist_ok=True)
            (self.work / path).write_text(source)

    def refs(self, *arguments, code=0):
        done = subprocess.run([sys.executable, str(ROOT / "tools/refs.py"), *arguments], cwd=self.work, capture_output=True, text=True, check=False,
                              env={**os.environ, "SLOPC": str(COMPILER)})
        self.assertEqual(done.returncode, code, done.stderr)
        return done.stdout.splitlines() if not code else done.stderr.splitlines()

    def test_a_function(self):
        expected = [
            "lib/shapes.slop:3:8: function area: pub fn area(s:Shape)->usize !{} = match s {",
            "app.slop:1:28: import: use lib.shapes.{Shape,Side,area,twice}",
            "app.slop:6:13: call in show: print_num(area(s))",
            "app.slop:14:13: call in main: let small=area(Empty)",
            "3 references in 1 file"]
        for arguments in (("lib/shapes.slop", "--symbol", "area"), ("app.slop", "--symbol", "area"), ("lib/shapes.slop:3:9",), ("app.slop:6:16",),
                          ("app.slop:14", "--symbol", "area"), ("app.slop:14:13", "--symbol", "area")):
            with self.subTest(arguments):
                self.assertEqual(self.refs(*arguments), expected)

    def test_a_hole_in_another_function(self):
        self.write({"draft.slop": "type Row = {tag:usize}\nfn unfinished[T](xx:T)->usize = _\n"
                    "fn get[T](x:Row)->usize = {\n  let y = 1 << x\n  y.tag\n}\nfn main()->Unit = ()\n"})
        result = json.loads(self.refs("draft.slop", "--symbol", "Row.tag", "--json")[0])
        self.assertEqual(result["references"], [])
        self.assertIn("nothing there declares or imports it", result["skipped"][0]["message"])

    def test_an_unreadable_name(self):
        result = json.loads(self.refs("app.slop", "--symbol", os.fsdecode(b"\xff"), "--json", code=1)[0])
        self.assertEqual(result["code"], "unknown_name")

    def test_where_it_looks(self):
        self.write({"lib/unused.slop": "fn alone()->Unit = ()\n"})
        self.assertEqual(self.refs("lib/unused.slop", "--symbol", "alone")[1:], ["No references under ."])
        (self.work / ".git").rmdir()
        self.assertEqual(self.refs("lib/shapes.slop", "--symbol", "area")[1:], ["No references under lib"])
        self.assertEqual(self.refs("lib/shapes.slop", "--symbol", "area", "--root", ".")[-1], "3 references in 1 file")

    def test_callers(self):
        self.assertEqual(self.refs("app.slop", "--symbol", "area", "--callers"), [
            "lib/shapes.slop:3:8: function area: pub fn area(s:Shape)->usize !{} = match s {",
            "app.slop:5:4: show calls it at 6:13", "app.slop:9:4: main calls it at 14:13", "2 functions use it"])
        # A function can also be passed on, and a pipe calls it too.
        self.assertEqual(self.refs("app.slop", "--symbol", "twice", "--callers")[1:], ["app.slop:5:4: show uses it at 7:19; calls it at 7:25", "1 function uses it"])
        self.assertEqual(self.refs("app.slop", "--symbol", "show", "--callers")[1:], ["app.slop:9:4: main calls it at 12:21, 13:3", "1 function uses it"])
        self.assertEqual(self.refs("app.slop", "--symbol", "main", "--callers")[1:], ["No function under . uses it"])

    def test_variants_types_fields_and_locals(self):
        self.assertEqual(self.refs("app.slop", "--symbol", "Empty")[1:], [
            "lib/shapes.slop:5:3: match in area: Empty => 0", "app.slop:13:8: value in main: show(Empty)", "app.slop:14:18: value in main: let small=area(Empty)",
            "3 references in 2 files"])
        self.assertEqual(self.refs("app.slop", "--symbol", "Shape")[1:], [
            "lib/shapes.slop:3:15: type in area: pub fn area(s:Shape)->usize !{} = match s {", "app.slop:1:17: import: use lib.shapes.{Shape,Side,area,twice}",
            "app.slop:5:11: type in show: fn show(s:Shape)->Unit = {", "3 references in 2 files"])
        self.assertEqual(self.refs("app.slop", "--symbol", "Side.n"), [
            "lib/shapes.slop:2:18: field Side.n: pub type Side = {n:usize,unit:usize}",
            "app.slop:11:8: write in main: side.n=4", "app.slop:12:15: value in main: Square(side.n) |> show", "2 references in 1 file"])
        self.assertEqual(self.refs("lib/shapes.slop:10", "--symbol", "n")[0], "lib/shapes.slop:8:14: parameter twice.n: pub fn twice(n:usize)->usize !{}")
        self.assertEqual(self.refs("lib/shapes.slop", "--symbol", "twice.n")[1:], [
            "lib/shapes.slop:9:12: contract in twice: requires n<100", "lib/shapes.slop:10:3: value in twice: = n+n", "lib/shapes.slop:10:5: value in twice: = n+n",
            "3 references in 1 file"])

    def test_json(self):
        result = json.loads(self.refs("app.slop", "--symbol", "area", "--json")[0])
        self.assertEqual({key: result[key] for key in ("symbol", "name", "kind", "file", "line", "column", "skipped")}, {
            "symbol": "lib/shapes.slop.area", "name": "area", "kind": "function", "file": str(self.work / "lib/shapes.slop"), "line": 3, "column": 8, "skipped": []})
        row = result["references"][1]
        self.assertEqual(self.APP[row.pop("start"):row.pop("end")], "area")
        self.assertEqual(row, {"file": str(self.work / "app.slop"), "line": 6, "column": 13, "use": "call", "certain": True, "in": "show", "text": "print_num(area(s))"})
        callers = json.loads(self.refs("app.slop", "--symbol", "area", "--callers", "--json")[0])["callers"]
        self.assertEqual([(row["name"], row["line"], [use["line"] for use in row["uses"]]) for row in callers], [("show", 5, [6]), ("main", 9, [14])])
        error = json.loads(self.refs("app.slop", "--symbol", "nope", "--json", code=1)[0])
        self.assertEqual((error["category"], error["code"]), ("refs", "unknown_name"))

    def test_names_that_mean_more_than_one_thing(self):
        lines = self.refs("lib/shapes.slop", "--symbol", "n", code=1)
        self.assertEqual(lines[0], "slop refs: n has 4 meanings here. Choose one")
        self.assertIn("  lib/shapes.slop:8:14\tparameter lib/shapes.slop.twice.n", lines)
        # Each choice can be used as it is.
        for line in lines[1:]:
            self.refs(line.split("\t")[0].strip())

    def test_the_launcher(self):
        done = subprocess.run([str(ROOT / "slop"), "refs", "app.slop", "--symbol", "small", "--json"], cwd=self.work, capture_output=True, text=True, check=True,
                              env={**os.environ, "SLOPC": str(COMPILER), "PYTHON": sys.executable})
        self.assertEqual([row["line"] for row in json.loads(done.stdout)["references"]], [15])

    def test_errors(self):
        for arguments, code, message in (
                (("app.slop",), 2, "write FILE --symbol NAME, or FILE:LINE:COLUMN"), (("gone.slop", "--symbol", "x"), 2, "cannot find gone.slop"),
                (("app.slop:6:1",), 1, "there is no name at app.slop:6:1"), (("app.slop:6:13", "--symbol", "show"), 1, "this is area, not show"),
                (("app.slop:3", "--symbol", "area"), 1, "there is no area on line 3 of app.slop"),
                (("app.slop", "--symbol", "print_num"), 1, "print_num is built in, so no file declares it"),
                (("app.slop", "--symbol", "nope"), 1, "cannot find nope in app.slop")):
            with self.subTest(arguments):
                self.assertTrue(self.refs(*arguments, code=code)[0].endswith(message), self.refs(*arguments, code=code))

    def test_files_that_do_not_work(self):
        # One broken file doesn't hide the rest, but it's named if it might refer to the function.
        self.write({"broken.slop": "use lib.shapes.{area}\nfn bad( = area\n", "other.slop": "fn bad( = 1\n"})
        done = subprocess.run([sys.executable, str(ROOT / "tools/refs.py"), "app.slop", "--symbol", "area"], cwd=self.work, capture_output=True, text=True,
                              check=True, env={**os.environ, "SLOPC": str(COMPILER)})
        self.assertEqual(done.stdout.splitlines()[-1], "3 references in 1 file")
        self.assertRegex(done.stderr, r"\Abroken\.slop: not searched\. broken\.slop:2:9: expected .*\n\Z")

    def test_calls(self):
        self.write({"calls.slop": "fn id[T](x:T)->T = x\nfn main()->Unit = {\n  let y=id[usize](3)\n  y |> id |> print_num\n}\n"})
        self.assertEqual(self.refs("calls.slop", "--symbol", "id", "--callers")[1:], ["calls.slop:2:4: main calls it at 3:9, 4:8", "1 function uses it"])

    def test_writes_and_recursion(self):
        self.write({"count.slop": "fn inc(mut x:usize)->Unit = {\n  x=x+1\n}\nfn down(n:usize)->usize = if n==0 then 0 else down(n-1)\n"
                                  "fn main()->Unit = {\n  let mut n=0\n  n=n+1\n  inc(mut n)\n  print_num(down(n))\n}\n"})
        self.assertEqual([line.split(": ")[1] for line in self.refs("count.slop", "--symbol", "main.n")[1:-1]], ["write in main", "value in main", "write in main", "value in main"])
        self.assertEqual(self.refs("count.slop", "--symbol", "down", "--callers")[1:], ["count.slop:4:4: down calls it at 4:47", "count.slop:5:4: main calls it at 9:13", "2 functions use it"])

    def test_uses_that_nobody_can_be_sure_about(self):
        self.write({"ok.slop": "type Reply = Ok(usize) | Failed(Bytes)\ntype Wrong = Wrong\nfn half(n:usize)->Result[usize,Wrong] = {\n  if n&1==1 { return Err(Wrong) }\n  Ok(n/2)\n}\n",
                    "draft.slop": "fn main()->Unit = print_num(area(Empty))\n"})
        self.assertIn("ok.slop:5:3: maybe in half: Ok(n/2)", self.refs("ok.slop", "--symbol", "Reply.Ok"))
        done = subprocess.run([sys.executable, str(ROOT / "tools/refs.py"), "app.slop", "--symbol", "area"], cwd=self.work, capture_output=True, text=True,
                              check=True, env={**os.environ, "SLOPC": str(COMPILER)})
        self.assertEqual(done.stderr, "draft.slop: not searched. line 1 uses area, but nothing there declares or imports it\n")

    def test_empty_blocks(self):
        self.write({"empty.slop": "type R = A | B\nfn quiet()->Unit !{} = {}\nfn both(r:R,n:usize)->Unit = {\n  match r { A => {}, B => {} }\n  if n>1 {} else {}\n"
                                  "  for i in 0..n {}\n  scratch {}\n}\nfn main()->Unit = {\n  quiet()\n  both(A,1)\n}\n"})
        self.assertEqual(self.refs("empty.slop", "--symbol", "quiet"), ["empty.slop:2:4: function quiet: fn quiet()->Unit !{} = {}", "empty.slop:10:3: call in main: quiet()",
                                                                       "1 reference in 1 file"])
        self.assertEqual(self.refs("empty.slop", "--symbol", "R.A")[1:3], ["empty.slop:4:13: match in both: match r { A => {}, B => {} }", "empty.slop:11:8: value in main: both(A,1)"])

    def test_an_owner_on_a_line(self):
        self.write({"add.slop": "type P = {n:usize}\nfn add(p:P,n:usize)->usize = p.n+n\n"})
        self.assertEqual(self.refs("add.slop:2", "--symbol", "P.n")[0], "add.slop:1:11: field P.n: type P = {n:usize}")
        self.assertEqual(self.refs("add.slop:2", "--symbol", "add.n")[0], "add.slop:2:12: parameter add.n: fn add(p:P,n:usize)->usize = p.n+n")
        self.assertEqual(self.refs("add.slop", "--symbol", "P", "--callers")[-1], "1 function uses it")

    def test_a_function_of_the_standard_library(self):
        self.write({"lines.slop": "use std.option.{Option}\nfn main()->Unit = {\n  let x:Option[usize]=Some(3)\n  match x {\n    Some(n) => print_num(n),\n    None => ()\n  }\n}\n"})
        lines = self.refs("lines.slop", "--symbol", "Option")
        self.assertIn("type Option", lines[0])
        self.assertIn("lines.slop:1:17: import: use std.option.{Option}", lines)


if __name__ == "__main__":
    unittest.main()
