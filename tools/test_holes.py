"""Whatever is suggested for a hole compiles there, and what the hole stood for is suggested."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from names import CLAUSES, Binding, Problem, Program  # noqa: E402
import holes  # noqa: E402
from rename import walk  # noqa: E402
from tools.test_pkg import project  # noqa: E402

COMPILER = Path(shutil.which(os.environ.get("SLOPC", str(ROOT / "build/slopc")))).resolve()


class HoleTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="slop holes "))).resolve()
        (self.work / ".git").mkdir()

    def find(self, files, first="main.slop", **options):
        """The holes of one file."""
        for name, text in ({first: files} if isinstance(files, str) else files).items():
            path = self.work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        args = SimpleNamespace(**{"file": str(self.work / first), "root": None, "std_root": None, "all": False, **options})
        rows = holes.holes(args)["holes"]
        # A related diagnostic can name a file in a temporary folder that happens to contain "zq".
        prefix = json.dumps(str(self.work) + os.sep)[1:-1]
        details = json.dumps([[row["type"], row["fits"], row["blocked"], row["names"]] for row in rows])
        self.assertNotIn("zq", details.replace(prefix, ""))
        return rows

    def types(self, source, *types):
        self.assertEqual([row["type"] for row in self.find(source)], list(types), source)

    def fits(self, source, *texts, **options):
        """Check everything that fits the only hole."""
        row, = self.find(source, **options)
        self.assertEqual([item["text"] for item in row["fits"]], list(texts), source)
        return row

    def refuse(self, source, message, line=None, code="does_not_compile", **options):
        with self.assertRaises(Problem) as caught:
            self.find(source, **options)
        problem = caught.exception
        self.assertEqual((problem.code, str(problem)), (code, message))
        if line:
            self.assertEqual(problem.module.position(problem.start)[0], line)
        return problem

    def test_a_pattern_can_skip_a_value(self):
        """The compiler has no name for it, so a _ in the arm is still a hole."""
        record = "type Page = {lines:Vec[usize],size:u8}\nfn page()->Page = Page(Vec[usize](),1)\n"
        self.types("fn f(r:Result[usize,u8])->Bool = match r { Ok(_) => _, Err(_) => false }\nfn main()->Unit = ()\n", "Bool")
        self.types("type E = A(u8) | B\nfn f(e:E)->usize = match e { A(_) => _, B => _ }\nfn main()->Unit = ()\n", "usize", "usize")
        self.assertEqual(self.find("fn f(r:Result[usize,u8])->usize = match r { Ok(_) => 1, Err(_) => 2 }\nfn main()->Unit = ()\n"), [])
        row, = self.find(record + "fn f()->usize = match page() { Page(lines,_) => _ }\nfn main()->Unit = ()\n")
        self.assertEqual((row["type"], [(name["name"], name["type"]) for name in row["names"]]), ("usize", [("lines", "Vec[usize]")]))
        self.assertIn("lines.len", [item["text"] for item in row["fits"]])

    def test_a_record_pattern_names_each_field(self):
        record = "type Page[T] = {lines:Vec[T],size:u8}\nfn page()->Page[usize] = Page(Vec[usize](),1)\n"
        main = "fn main()->Unit = ()\n"
        row = self.fits(record + "fn f()->Vec[usize] = { let p=page()\n match move(p) { Page(lines,size) => _ } }\n" + main,
                        "move(lines)", "Vec[usize]()", "f()")
        self.assertEqual([(name["name"], name["type"]) for name in row["names"]], [("p", "Page[usize]"), ("lines", "Vec[usize]"), ("size", "u8")])
        self.fits(record + "fn f()->u8 = match page() { Page(_,size) => _ }\n" + main, "size", "f()")
        # The pattern also says what a hole in the subject is.
        for subject in ("_", "Page(Vec[usize](),_)"):
            row, = self.find(record + f"fn f()->usize = match {subject} {{ Page(lines,_) => lines.len }}\n" + main)
            self.assertTrue(row["type"].startswith("Page[") if subject == "_" else row["type"] == "u8", row["type"])
            self.assertIn("page()" if subject == "_" else None, [item["text"] for item in row["fits"]] + [None])

    def test_locked_packages(self):
        """A hole can need what a package declares, and what only another package can import."""
        project(self.work)
        first = "proj/main.slop"
        (self.work / ".git").rmdir()
        (self.work / "proj/.git").mkdir()
        head = "use math.calc.{Point,answer,origin,wrapped}\n"
        main = "fn main()->Unit = print_num(answer())\n"
        row, = self.find({first: head + "fn f()->Point = _\n" + main}, first)
        self.assertEqual((row["type"], [item["text"] for item in row["fits"]]), ("Point", ["Point(_,_)", "origin()", "f()"]))
        row, = self.find({first: head + "fn f()->usize = { let w=wrapped(3)\n w.n+%_ }\n" + main}, first)
        self.assertEqual(row["type"], "usize")
        self.assertTrue({"w.n", "answer()"} <= {item["text"] for item in row["fits"]})
        self.assertIn(("w", "Bits"), [(name["name"], name["type"]) for name in row["names"]])
        # The project has never declared util, so it can't write the type.
        row, = self.find({first: head + "fn f()->Bool = { let w=wrapped(3)\n let z=_\n w==z }\n" + main}, first)
        self.assertEqual((row["type"], row["imports"]), ("Bits", []))
        row, = self.find({first: "use math.calc.{origin}\nfn f()->u8 = { let p=_\n if p==origin() then 1 else p.y }\n" + main.replace("answer()", "1")}, first)
        self.assertEqual((row["type"], row["imports"]), ("Point", [{"name": "Point", "from": "math.calc"}]))
        # Inside of a package its own manifest counts.
        row, = self.find({"pkg/new.slop": "use util.bits.{Bits}\npub fn f()->Bits = _\n"}, "pkg/new.slop")
        self.assertEqual(row["type"], "Bits")
        (self.work / "pkg/new.slop").unlink()
        self.refuse({first: "use util.bits.{number}\nfn main()->Unit = print_num(_)\n"}, f"util is not declared in {self.work}/proj/slop.packages", 1,
                    "package_undeclared", first=first)
        (self.work / "util/bits.slop").write_text("")
        with self.assertRaises(Problem) as caught:
            self.find({first: head + "fn f()->Point = _\n" + main}, first)
        self.assertEqual((caught.exception.code, caught.exception.module.path), ("package_digest", str(self.work / "pkg/slop.packages")))

    def test_the_type_at_every_place(self):
        for source, *types in (
            ("fn f()->usize = _\n", "usize"),
            ("fn f()->Bytes = {\n  _\n}\n", "Bytes"),
            ("fn f()->Unit = _\n", "Unit"),
            ("fn f(n:usize)->Bytes = { if n>3 { return _ }\n  \"no\" }\n", "Bytes"),
            ("fn f()->Unit = { let x:u8=_\n  let mut y:Vec[i64]=_\n  y.push(_) }\n", "u8", "Vec[i64]", "i64"),
            ("fn f()->Unit = { let mut x=true\n  x=_ }\n", "Bool"),
            ("fn f(mut v:Vec[Bytes])->Unit = v.set(_,_)\n", "usize", "Bytes"),
            ("fn f(n:usize)->usize = if _ then _ else _\n", "Bool", "usize", "usize"),
            ("fn f(n:usize)->Unit = { while _ decreases n { print_num(1) } }\n", "Bool"),
            ("fn f()->Unit = { for i in _.._ { print_num(i) } }\n", "usize", "usize"),
            ("fn f(v:Bytes)->Bool = v[_]==_ && _\n", "usize", "u8", "Bool"),
            ("fn f(x:f64)->f64 = _*x+_\n", "f64", "f64"),
            ("fn f(x:u32)->Bool = _<x\n", "u32"),
            ("fn g(a:u16,b:Bytes)->Unit = ()\nfn f()->Unit = g(_,_)\n", "u16", "Bytes"),
            ("fn g(n:u8)->Unit = ()\nfn f()->Unit = _ |> g\n", "u8"),
            ("type R = {n:usize,s:Bytes}\nfn f()->R = R(_,_)\n", "usize", "Bytes"),
            ("type S = A(u8) | B\nfn f(s:S)->S = match s { A(n) => _, B => A(_) }\n", "S", "u8"),
            ("type S = A(u8) | B\nfn f()->usize = match _ { A(n) => 1, B => 2 }\n", "S"),
            ("fn f()->Result[usize,Bytes] = if _ then Ok(_) else Err(_)\n", "Bool", "usize", "Bytes"),
            ("fn g()->Result[u8,Bytes] = Ok(1)\nfn f()->Result[u8,Bytes] = { let n=_?\n  let m=g()?\n  Ok(n+m) }\n", "Result[u8,Bytes]"),
            ("fn f(in v:[usize])->usize = v[0] |> twice(|x| _)\nfn twice(n:usize,go:F)->usize = go(n)\ntype F = fn(usize)->usize !{}\n", "usize"),
            ("fn f(mut v:Vec[usize])->Unit = ()\nfn g()->Unit = f(mut _)\n", "Vec[usize]"),
            ("fn f(mut v:[usize])->Unit = ()\nfn g()->Unit = f(mut _)\n", "mut [usize]"),
            ("fn f[T:Copy](x:T,mut v:[T])->Unit = ()\nfn g()->Unit = u8(1) |> f(mut _)\n", "mut [u8]"),
            ("fn f(self:u8,in v:[u16],mut w:[u16])->Unit = ()\nfn g(self:u8)->Unit = f(_,mut _)\n", "Vec[u16]", "mut [u16]"),
            ("fn main()->Unit = { let x=_\n  print_num(x)\n  print_line(_) }\n", "integer", "Bytes"),
            ("fn f()->Unit = { scratch {\n  let x=\"ab\"\n  print_line(_)\n} }\n", "Bytes"),
        ):
            with self.subTest(source=source):
                self.types(source, *types)

    def test_a_type_that_another_line_decides(self):
        for source, type, line in (
            ("fn f()->usize = {\n  let n=_\n  n\n}\n", "usize", 3),
            ("fn g(b:Bytes)->Unit = ()\nfn f()->Unit = {\n  let n=_\n  let m=n\n  g(m)\n}\n", "Bytes", 5),
            ("fn f()->i32 = {\n  let mut n=_\n  n=n+1\n  n\n}\n", "i32", 4),
        ):
            with self.subTest(source=source):
                row, = self.find(source)
                self.assertEqual((row["type"], row["use"]["line"]), (type, line))
        row, = self.find("fn f()->usize = _\n")
        self.assertIsNone(row["use"])

    def test_a_number_that_can_have_several_types(self):
        row = self.fits("fn f(a:u8,b:i64,c:f64,d:Bytes)->Unit = { let x=_+1 }\n", "b", "a", "d.len", "d[_]")
        self.assertEqual(row["type"], "integer")

    def test_a_type_that_is_only_partly_known(self):
        row = self.fits("fn g()->Result[usize,Bytes] = Ok(1)\nfn h()->Bytes = \"\"\n"
                        "fn f()->usize = {\n  let r=_\n  match r { Ok(n) => n, Err(_e) => 0 }\n}\n", "g()")
        self.assertEqual(row["type"], "Result[usize,_]")

    def test_a_record_is_known_by_the_fields_it_is_read_for(self):
        source = "type P = {x:usize,y:usize}\ntype Q = {x:usize,z:usize}\nfn f()->usize = {\n  let p=_\n  p.x+p.z\n}\n"
        self.assertEqual(self.fits(source, "Q(_,_)")["type"], "Q")

    def test_names_fields_and_elements(self):
        self.fits("type Row = {name:Bytes,ms:usize}\nfn f(in rows:[Row],row:Row,n:usize,b:Bool)->usize = _\n",
                  "n", "row.ms", "rows.len", "rows[_].ms", "row.name.len", "rows[_].name.len", "f(rows,_,_,_)")
        row = self.fits("fn f(a:usize)->usize = {\n  let b=1\n  for i in 0..3 { let c=true\n    print_num(_) }\n  a\n}\n", "i", "b", "a", "f(_)")
        self.assertEqual([(item["name"], item["type"]) for item in row["names"]], [("a", "usize"), ("b", "usize"), ("i", "usize"), ("c", "Bool")])

    def test_places_inside_a_local(self):
        """An element of a vector in a record is close enough to suggest, and so is one of its fields."""
        types = "type Bed = {id:u32,free:Bool}\ntype Garden = {beds:Vec[Bed],size:usize}\ntype World = {garden:Garden,ids:Vec[u32]}\n"
        self.fits(types + "fn f(in g:Garden,i:usize)->Bed = _\n", "g.beds[_]", "Bed(_,_)", "f(g,_)")
        self.fits(types + "fn f(in w:World,n:u32)->u32 = _\n", "n", "w.ids[_]", "w.garden.beds[_].id", "f(w,_)")
        self.fits(types + "fn f(in w:World)->usize = _\n", "w.garden.size", "w.ids.len", "w.garden.beds.len", "f(w)")
        self.fits(types + "fn g(mut n:usize)->Unit = { n=1 }\nfn f(mut w:World)->Unit = g(mut _)\n", "w.garden.size")
        fields = ",".join(f"a{n}:usize" for n in range(60))
        source = f"type In = {{{fields}}}\ntype Out = {{inner:In}}\nfn f(o:Out)->usize = _\n"
        row, = self.find(source)
        self.assertEqual([item["text"] for item in row["fits"]][5:8], ["o.inner.a5", "f(_)", "o.inner.a6"])
        self.assertEqual((len(row["fits"]), row["unchecked"]), (41, 20))
        self.assertEqual(len(self.find(source, all=True)[0]["fits"]), 61)

    def test_what_a_call_takes(self):
        source = ("use std.option.{Option}\ntype Row = {id:u32,name:Bytes}\ntype Reply = Sent(Row) | Lost\n"
                  "fn first[T:Copy](in xs:[T], // the list\n  n:usize)->Option[T] = if n<xs.len then Some(xs[n]) else None\n"
                  "fn none()->Reply = Lost\n")
        for body, signatures in (
            ("fn f(in xs:[u16])->Option[u16] = _\n", [None, "Some(T)", "first[T:Copy](in xs:[T], n:usize)->Option[T]", "f(in xs:[u16])->Option[u16]"]),
            ("fn f(r:Row)->Reply = _\n", ["Sent(Row)", None, "none()->Reply", "f(r:Row)->Reply"]),
            ("fn f(n:u8)->Row = _\n", ["Row(id:u32,name:Bytes)", "f(n:u8)->Row"]),
        ):
            with self.subTest(body=body):
                self.assertEqual([item.get("signature") for item in self.find(source + body)[0]["fits"]], signatures)

    def test_constructors_calls_and_lambdas(self):
        self.fits("type S = A(u8) | B | C(Bytes)\nfn g(n:usize)->S = B\nfn h()->usize = 1\nfn f()->S = _\n", "A(_)", "B", "C(_)", "g(_)", "f()")
        self.fits("type Step = fn(usize)->usize !{}\nfn run(s:Step)->usize = s(1)\nfn f()->usize = run(_)\nfn twice(n:usize)->usize = n+n\n"
                  "fn two(a b:usize)->usize = a+b\nfn text(n:usize)->Bytes = \"\"\n", "|x| _", "twice")
        self.fits("fn f()->Vec[u8] = _\n", "Vec[u8]()", "f()")
        self.fits("fn f()->Bool = _\n", "true", "false", "f()")

    def test_a_call_shows_which_locals_it_can_borrow(self):
        self.fits("fn grow(mut v:Vec[usize])->Bool = { v.push(1)\n  true }\n"
                  "fn f()->Bool = { let mut a=Vec[usize]()\n  let mut b=Vec[u8]()\n  _ }\n", "true", "false", "grow(mut a)", "f()")

    def test_a_live_view(self):
        source = ("fn f()->usize = {\n  let mut rows=Vec[usize]()\n  let first=rows.view()\n  add(mut _)\n  first.len\n}\n"
                  "fn add(mut rows:Vec[usize])->Unit = rows.push(1)\n")
        row = self.fits(source)
        self.assertIn({"text": "rows", "message": "cannot mutate an owner with a live view", "related": [
            {"message": "view 'first' borrows 'rows' here", "file": str(self.work / "main.slop"), "line": 3, "column": 3, "start": 48},
            {"message": "view 'first' is used again here", "file": str(self.work / "main.slop"), "line": 5, "column": 3,
             "start": 85}]}, row["blocked"])
        # Without the view it fits.
        self.fits(source.replace("  let first=rows.view()\n", "").replace("first.len", "1"), "rows")
        # It also fits after the last read of the view.
        self.fits(source.replace("  add(mut _)\n  first.len\n", "  let n=first.len\n  add(mut _)\n  n\n"), "rows")

    def test_an_owner_has_to_move(self):
        self.fits("fn f(n:usize)->Vec[usize] = {\n  let mut v=Vec[usize]()\n  v.push(n)\n  _\n}\n", "move(v)", "Vec[usize]()", "f(_)")

    def test_effects(self):
        source = ("fn quiet()->usize !{} = 1\nfn loud()->usize = { print_line(\"hi\")\n  2 }\nfn grows()->usize = { let mut v=Vec[usize]()\n"
                  "  v.push(1)\n  v.len }\n")
        for effects, texts in (("!{}", ["quiet()", "f()"]), ("!{alloc,state}", ["quiet()", "grows()", "f()"]),
                               ("", ["quiet()", "loud()", "grows()", "f()"])):
            with self.subTest(effects=effects):
                row = self.fits(source + f"fn f()->usize {effects} = _\n", *texts)
                self.assertEqual(row["effects"], re.findall(r"\w+", effects) if effects else None)
        # A callback has the effects of its own type.
        row, = self.find("type Op = fn(usize)->usize !{}\nfn ap(o:Op)->usize = o(1)\nfn f()->usize !{io} = ap(|x| _)\n")
        self.assertEqual(row["effects"], [])

    def test_generic_functions(self):
        # Nothing calls these, and the compiler checks only what something calls.
        self.fits("fn f[T](in xs:[T],i:usize,d:T)->T = if i<xs.len then _ else d\n", "d", "xs[_]", "f(xs,_,_)")
        source = "use std.option.{Option}\nfn f[T:Copy](x:T,o:Option[T])->Option[T] = _\n"
        self.fits(source, "o", "None", "Some(_)", "f(_,_)")
        self.assertEqual(self.find(source + "fn main()->Unit = { let y=f(1,Some(2))\n  () }\n")[0]["type"], "Option[T]")
        # This only compiles for the types that callers use.
        self.types("fn f[T:Copy](x:T)->usize = x.ms+_\ntype R = {ms:usize}\nfn main()->Unit = print_num(f(R(1)))\n", "usize")

    def test_several_holes_do_not_depend_on_each_other(self):
        rows = self.find("fn f(a:Bytes,n:usize)->usize = {\n  let x=_\n  let y=_\n  if x==y then _ else x+n\n}\n")
        self.assertEqual([row["type"] for row in rows], ["usize"] * 3)
        self.assertEqual([[item["text"] for item in row["fits"]] for row in rows],
                         [["n", "a.len", "f(_,_)"], ["x", "n", "a.len", "f(_,_)"], ["y", "x", "n", "a.len", "f(_,_)"]])

    def test_slices_have_the_names_that_the_compiler_gives_them(self):
        row = self.fits("fn f(in a:[u8],in b:[usize],in c:Vec[u8])->Bytes = _\n", "a", "f(a,b,c)")
        self.assertEqual([item["type"] for item in row["names"]], ["Bytes", "Vec[usize]", "Vec[u8]"])

    def test_holes_that_share_a_type(self):
        self.types("fn f(s:Bytes)->Bool = {\n  let a=_\n  let b=_\n  let c=_\n  a==b && b==c && c==s\n}\n", *["Bytes"] * 3)
        self.types("fn f(n:u8)->Bool = _<_\n", "number", "number")
        self.types("fn f(n:u8)->Bool = _<_&_\n", *["integer"] * 3)
        # Any two values of one type can be equal.
        self.types("fn f(n:u8)->Bool = _==_\n", None, None)
        self.types("fn f(n:u8)->Unit = { let unused=_ }\n", None)

    def test_a_place_that_needs_a_name(self):
        row = self.fits("fn f()->Vec[usize] = {\n  let mut v=Vec[usize]()\n  let mut w=Vec[u8]()\n  move(_)\n}\n", "v")
        self.assertEqual(row["type"], "Vec[usize]")
        source = ("use std.stream.{try_fold}\nuse std.arithmetic.{Overflow}\nfn f(in v:[u32],in w:[Bytes])->Result[u32,Overflow] =\n"
                  "  _ |> filter(|x| x%2==0) |> try_fold(0,|sum x| sum +? x)\n")
        self.fits(source, "v")

    def test_a_local_used_as_a_type_parameter(self):
        self.assertEqual(self.fits("fn last[T:Copy](in xs:[T])->T = {\n  let x=_\n  x\n}\n", "xs[_]", "last(xs)")["type"], "T")
        self.assertEqual(self.fits("use std.option.{Option}\nfn f[T](x:T)->Option[T] = Some(_)\n", "x")["type"], "T")
        self.types("fn grow[T](mut xs:Vec[T],x:T)->Unit = {\n  let y=_\n  xs.push(y)\n}\n", "T")
        self.types("use std.option.{Option}\nfn f()->Unit = {\n  let a=Some(_)\n  let b=_\n  if a==b { print_line(\"same\") }\n}\n",
                   None, "Option[_]")

    def test_a_generic_function_that_nothing_calls(self):
        # These need more from T than any type can do, so they are tried with a number.
        self.fits("fn sum[T:Copy](in xs:[T],from:usize)->T = {\n  let mut total=xs[0]\n  for i in _..xs.len { total=total+xs[i] }\n"
                  "  total\n}\n", "from", "xs.len")
        self.assertEqual(self.fits("fn largest[T:Copy](in xs:[T],from:T)->T = {\n  let mut best=from\n  for i in 0..xs.len {\n"
                                   "    if xs[i]>best { best=_ }\n  }\n  best\n}\n", "best", "from", "xs[_]", "largest(xs,_)")["type"], "T")
        reason = "nothing calls f with a known type yet, and it does not work with every type: "
        self.refuse("fn f[T](x:T,n:usize)->usize = {\n  let k:usize=_\n  x\n}\n", reason + "type mismatch, expected usize but found T", 3)
        self.refuse("fn f[T](x:T)->usize = x.size+_\n", reason + "expected a record", 1)

    def test_advice_about_a_call_never_quotes_a_stand_in(self):
        start = "fix this first: overlapping access to a mutable argument. v is already lent"
        put = "fn put(mut xs:Vec[u8],i:usize,x:u8)->Unit = xs.set(i,x)\n"
        self.refuse(put + "fn f(mut v:Vec[u8])->Unit = {\n  put(mut v,0,v[_])\n}\n", start, 3)
        self.refuse(put + "fn f(mut v:Vec[u8])->Unit = put(mut v,0,v[_])\n", start, 2)
        self.refuse(put + "fn f(mut v:Vec[u8])->Unit = {\n  put(mut v,_,v[0])\n}\n",
                    start + ". Bind the arguments with let from left to right, then make the call", 3)
        self.refuse("fn f(mut v:Vec[u8])->Unit = {\n  v.push(v.pop())\n  print_num(_)\n}\n",
                    start + ". Write let x=v.pop() first, then v.push(x)", 2)

    def test_an_owner_inside_a_result(self):
        self.fits("fn f()->Result[Vec[Bytes],Bytes] = {\n  let mut v=Vec[Bytes]()\n  v.push(\"a\")\n  Ok(_)\n}\n",
                  "move(v)", "Vec[Bytes]()")
        self.fits("fn f(n:usize)->Result[Unit,Bytes] = {\n  if n>2 { return Err(\"big\") }\n  _\n}\n", "Ok()", "Err(_)", "f(_)")

    def test_what_a_later_line_says(self):
        for source, type, line, texts in (
            ("fn show(in xs:Vec[u32])->Unit = print_num(xs.len)\nfn main()->Unit = {\n  let mut xs=_\n  xs.push(2)\n  show(xs)\n}\n",
             "Vec[u32]", 5, ["Vec[u32]()"]),
            ("fn f(n:usize)->Vec[usize] = {\n  let v=_\n  move(v)\n}\n", "Vec[usize]", 3, ["Vec[usize]()", "f(_)"]),
            ("fn g()->Result[usize,Bytes] = Ok(1)\nfn f(t:usize)->Result[usize,Bytes] = {\n  let r=_\n  let n=r?\n  Ok(n+t)\n}\n",
             "Result[usize,Bytes]", 5, ["g()", "f(_)"]),
            ("fn g(b:Bytes)->Unit = ()\nfn f(n:usize)->Unit = {\n  let c=_\n  if c.len==0 { return () }\n  g(c)\n}\n", "Bytes", 5, []),
            ("fn f()->Vec[usize] = {\n  let mut a=_\n  a.push(1)\n  move(a)\n}\n", "Vec[usize]", 4, ["Vec[usize]()", "f()"]),
        ):
            with self.subTest(source=source):
                row = self.fits(source, *texts)
                self.assertEqual((row["type"], row["use"] and row["use"]["line"]), (type, line))
        source = ("type Op = static fn(usize)->usize !{}\ntype Command = {name:Bytes,run:Op}\nfn f(c:Command,a:usize)->usize = {\n"
                  "  let w=_\n  w(a)\n}\n")
        self.assertIn("c.run", [item["text"] for item in self.find(source)[0]["fits"]])

    def test_numbers(self):
        """The type is only certain if nothing else compiles."""
        fields = "type P = {a:i32,b:u8,c:f64,d:usize,e:Bytes}\n"
        for body, type, texts in (
            ("fn f(p:P)->Bool = _ == -3\n", "integer", ["p.a"]),
            ("fn f(p:P)->Bool = {\n  let x=_\n  x > -1\n}\n", "integer", ["p.a"]),
            ("fn f(p:P)->Bool = _<_\n", "number", ["p.a", "p.b", "p.c", "p.d"]),
            ("fn f(p:P)->Bool = _<3\n", "integer", ["p.a", "p.b", "p.d"]),
            ("fn f(p:P)->Bool = _>300\n", "integer", ["p.a", "p.d"]),
            ("fn f(p:P,n:u8)->u8 = n<<_\n", "integer", ["n", "p.a", "p.b", "p.d", "f(_,_)"]),
            ("fn f(p:P,n:u8)->i32 = _>>n\n", "i32", ["p.a", "f(_,_)"]),
            ("fn f(p:P,n:u8)->Unit = print_num(_>>n)\n", "integer", ["n", "p.a", "p.b", "p.d"]),
            ("fn f(p:P,t:usize)->usize = {\n  let mut x=_\n  while x>0 decreases x { x=x-1 }\n  t\n}\n", "usize", ["t", "p.d", "f(_,_)"]),
        ):
            with self.subTest(body=body):
                row = self.find(fields + body)[0]
                found = [item["text"] for item in row["fits"] if not item["text"].endswith("e.len")]
                self.assertEqual((row["type"], found), (type, texts))

    def test_a_literal_next_to_a_hole(self):
        """The compiler gives a literal a type by default. The hole can still have another one."""
        first = "use std.option.{Option,unwrap_or}\nfn first[T:Copy](in xs:[T])->Option[T] = if xs.len==0 then None else Some(xs[0])\n"
        pick = "fn pick[T:Copy](a b:T)->T = a\n"
        for source, type, *texts in (
            (first + "fn f(in xs:[u32])->Unit = print_num(unwrap_or(_,0))\n", "Option[integer]", "None", "Some(_)", "first(xs)", "unwrap_or(_,_)"),
            (first + "fn f(in xs:[u32])->usize = unwrap_or(_,0)\n", "Option[usize]", "None", "Some(_)", "unwrap_or(_,_)"),
            (first + "fn f(in xs:[u32],n:u32)->u32 = unwrap_or(_,n)\n", "Option[u32]", "None", "Some(_)", "first(xs)", "unwrap_or(_,_)"),
            (pick + "fn f(k:u32)->Unit = print_num(pick(_,0))\n", "integer", "k", "pick(_,_)"),
            (pick + "fn f(k:u32)->Unit = print_num(pick(-1,_))\n", "integer", "pick(_,_)"),
            (pick + "fn f(k:u32)->Unit = print_num(pick(k,_))\n", "u32", "k", "pick(_,_)"),
        ):
            with self.subTest(source=source):
                self.assertEqual(self.fits(source, *texts)["type"], type)

    def test_a_guess_says_so(self):
        row, = self.find("use std.result.{map_ok}\nfn f(r:Result[u8,Bytes])->Result[usize,Bytes] = map_ok(_,|x| 1)\n")
        self.assertTrue(row["assumed"] or "_" in row["type"], row)
        rows = self.find("fn f(a:i32,b:u8)->Bool = {\n  let x=_\n  let y=_\n  x<y\n}\n")
        self.assertEqual([row["type"] for row in rows], ["number", "number"])
        self.assertEqual([[item["text"] for item in row["fits"]] for row in rows], [["b", "a"], ["x", "b", "a"]])

    def test_generic_constructors_and_calls(self):
        source = "use std.pair.{Pair}\nfn g(p:Pair[usize,Bytes])->usize = p.first\nfn f(n:usize)->usize = {\n  let o=_\n  g(o)\n}\n"
        self.fits(source, "Pair(_,_)")
        source = "fn count[T](in xs:Vec[T])->usize = xs.len\nfn f(in v:Vec[u8],n:usize)->usize = _\n"
        self.fits(source, "n", "v.len", "count(v)", "f(v,_)")
        self.assertIn("map(_,_)", [item["text"] for item in self.find("use std.option.{Option,map}\nfn f()->Option[u8] = _\n")[0]["fits"]])
        self.fits("fn add[T:Copy](a b:T)->Bool = a+b>a\nfn f()->Bool = _\n", "true", "false", "add(_,_)", "f()")
        self.fits("fn g(in s:[u8])->usize = s.len\nfn f(n:u8)->usize = _\n", "g(_)", "f(_)")
        self.fits("fn bump(mut n:usize)->Unit = { n=n+1 }\nfn f(p q:usize)->usize = {\n  let mut total=0\n  let a=p+q\n  let b=p*q\n"
                  "  let c=a+b\n  _\n  total+c\n}\n", "bump(mut total)")
        self.fits("type Op = static fn(usize)->usize !{}\nfn pick(n:usize)->Op = |x| x\nfn f(n:usize)->Op = _\n", "|y| _", "pick(_)", "f(_)")

    def test_a_built_in_call_that_changes_a_local(self):
        row = self.fits("fn f(s:Bytes)->Unit = {\n  let mut b=byte_vec()\n  vec_extend(mut _,s)\n}\n", "b")
        self.assertEqual(row["type"], "ByteVec")

    def test_a_line_in_another_file(self):
        row = self.fits({"lib/big.slop": "// A comment\n\n\n\n\npub fn big[T:Copy](x:T)->Bool = x>10\n",
                         "main.slop": "use lib.big.{big}\nfn f(a:u8)->Bool = {\n  let n=_\n  big(n)\n}\n"}, "a")
        self.assertEqual((row["type"], os.path.basename(row["use"]["file"]), row["use"]["line"]), ("integer", "big.slop", 6))

    def test_why_an_owner_cannot_move(self):
        start = "fn f()->Vec[usize] = {\n  let mut rows=Vec[usize]()\n  let first=rows.view()\n"
        row, = self.find(start + "  let all=_\n  print_num(first.len)\n  move(all)\n}\n")
        self.assertEqual([(item["text"], item["message"], len(item["related"])) for item in row["blocked"]],
                         [("first", "first is only lent, so it cannot have a second name. Write first[0..first.len] for a view of it", 0), ("rows", "cannot move an owner with a live view", 2)])
        # It can move after the last read of the view, or if nothing reads the view.
        for read in ("  print_num(first.len)\n", ""):
            with self.subTest(read=read):
                row = self.fits(start + read + "  _\n}\n", "move(rows)", "Vec[usize]()", "f()")
                self.assertEqual([item["text"] for item in row["blocked"]], ["first"])
        # A different order of type parameters is another type.
        row, = self.find("type Pair[A,B] = {first:A,second:B}\nfn swap[A,B](p:Pair[A,B])->Pair[B,A] = _\n")
        self.assertEqual(row["blocked"], [])

    def test_a_callback_has_the_effects_of_its_function(self):
        source = "type Op = fn(usize)->usize !{io,alloc}\nfn ap(o:Op,n:usize)->usize = o(n)\n"
        for effects, allowed in (("!{}", []), ("!{io}", ["io"]), ("", ["io", "alloc"])):
            self.assertEqual(self.find(source + f"fn f(t:usize)->usize {effects} = ap(|x| _,t)\n")[0]["effects"], allowed)
        source = ("use std.stream.{collect}\nfn f(in xs:[u32])->Vec[u32] !{alloc,state} = xs |> filter(|x| _) |> collect\n")
        self.assertEqual(self.find(source)[0]["effects"], ["alloc", "state"])

    def test_locals_that_depend_on_another_hole(self):
        rows = self.find("fn g(d:u32)->u32 = {\n  let x=_\n  print_num(x)\n  _\n}\n")
        self.assertEqual([item["text"] for item in rows[1]["fits"]], ["x", "d", "g(_)"])

    def test_a_callback_by_name(self):
        self.types("use std.option.{Option,map}\nfn twice(n:usize)->usize !{} = n+n\nfn f()->Option[usize] = map(Some(_),twice)\n", "usize")
        self.types("type Visit[S] = fn(S,usize)->Bool !{}\ntype Row = {ms:usize}\nfn scan[S](s:S,n:usize,go:Visit[S])->Bool = go(s,n)\n"
                   "fn visit(r:Row,n:usize)->Bool !{} = r.ms==n\nfn run()->Bool = scan(_,1,visit)\n", "Row")
        clock = "type Clock = fn()->usize !{}\nfn at(c:Clock,n:usize)->usize = c()+n\nfn seven()->usize !{} = 7\n"
        self.fits(clock + "fn f()->usize = at(_,1)\n", "|| _", "seven", "f")
        self.fits(clock + "fn f(n:usize)->usize = at(|| 3,_)\n", "n", "at(_,_)", "seven()", "f(_)")
        letters = " ".join("abcdefghijklmnopqrstuvwxyz")
        self.fits(f"type Step = fn(usize)->usize !{{}}\nfn run(s:Step)->usize = s(1)\nfn a({letters}:usize)->usize = 1\nfn f()->usize = run(_)\n",
                  "|x1| _")

    def test_the_standard_library(self):
        for name, old, type in (("option", "None => false", "Bool"), ("vec", "then Some(xs[i])", "Option[T]")):
            files = {f"std/{path.name}": path.read_text() for path in (ROOT / "std").glob("*.slop")}
            source = files[f"std/{name}.slop"]
            files[f"std/{name}.slop"] = source.replace(old, old.split()[0] + (" => _" if "=>" in old else " _"), 1)
            with self.subTest(name=name):
                self.assertEqual(self.find(files, f"std/{name}.slop", std_root=str(self.work / "std"))[0]["type"], type)

    def test_a_result_that_holds_an_owner(self):
        load = "fn load(b:Bytes)->Result[Vec[usize],Bytes] = "
        self.assertEqual(self.fits(load + "_\n", "Ok(_)", "Err(_)", "load(_)")["type"], "Result[Vec[usize],Bytes]")
        self.fits(load + "{\n  if b.len>2 { return _ }\n  Err(b)\n}\n", "Ok(_)", "Err(_)", "load(_)")
        self.fits(load + "Err(b)\nfn f(b:Bytes)->Result[usize,Bytes] = {\n  let found=_?\n  Ok(found.len)\n}\n", "load(_)")
        self.fits(load + "Err(b)\nfn f(b:Bytes)->usize = match _ { Ok(v) => v.len, Err(e) => 1 }\n", "load(_)")
        self.fits("fn f()->Result[Vec[Bytes],Bytes] = Ok(_)\n", "Vec[Bytes]()")
        row = self.fits("fn f(s:Bytes)->Result[ByteVec,Bytes] = {\n  let mut b=byte_vec()\n  vec_extend(mut b,s)\n  Ok(_)\n}\n",
                        "move(b)", "byte_vec()")
        self.assertEqual((row["type"], row["assumed"]), ("ByteVec", False))

    def test_an_owner_made_in_a_loop(self):
        self.fits("fn f(n:usize)->Vec[Vec[usize]] = {\n  let mut res=Vec[Vec[usize]]()\n  for i in 0..n {\n    let mut row=Vec[usize]()\n"
                  "    row.push(i)\n    res.push(_)\n  }\n  move(res)\n}\n", "move(row)", "Vec[usize]()")
        self.fits("type Box = {v:Vec[usize]}\nfn f(n:usize)->Vec[Box] = {\n  let mut res=Vec[Box]()\n  if n>1 {\n"
                  "    let mut v=Vec[usize]()\n    v.push(n)\n    res.push(Box(_))\n  }\n  move(res)\n}\n", "move(v)", "Vec[usize]()")

    def test_the_other_arm_decides(self):
        start = "use std.option.{Option,unwrap_or}\nfn f(o:Option[usize],b:Bool,n:usize)->usize = {\n  let r="
        for body in ("if b then _ else None", "match b { true => _, false => None }"):
            if "match" in body:
                body = "match o { Some(v) => _, None => None }"
            row, = self.find(start + body + "\n  unwrap_or(r,n)\n}\n")
            self.assertEqual((row["type"], [item["text"] for item in row["fits"]][:3]), ("Option[usize]", ["o", "None[usize]()", "Some(_)"]))

    def test_numbers_that_depend_on_each_other(self):
        fields = "type P = {a:u8,b:i32,c:u16,d:usize}\n"
        for body, *types in (
            # A condition does not share the type of the value.
            ("fn f(p:P)->u16 = {\n  let x=_\n  let y=if x>2 then 1 else _\n  y+p.c\n}\n", "integer", "u16"),
            ("fn f(p:P)->u16 = {\n  let x=_\n  let y=if x>_ then x else _\n  y+1\n}\n", "u16", "u16", "u16"),
            ("fn f(p:P)->Bool = {\n  let x=_\n  let y=_\n  x>1 && y>2 && x<y\n}\n", "integer", "integer"),
            ("fn show[T:Copy](x:T)->usize = 1\nfn f(p:P)->Bool = show(_+1)==_\n", "integer", "usize"),
            ("fn f(p:P)->Bool = _>5000000000\n", "integer"),
        ):
            with self.subTest(body=body):
                self.types(fields + body, *types)
        rows = self.find(fields + "fn f(p:P)->Bool = {\n  let x=_\n  let y=_\n  x>1 && y>2 && x<y\n}\n")
        self.assertEqual([[item["text"] for item in row["fits"]] for row in rows],
                         [["p.a", "p.b", "p.c", "p.d"], ["x", "p.a", "p.b", "p.c", "p.d"]])
        source = ("use std.pair.{Pair}\nfn h(p:Pair[u8,usize])->Unit = ()\nfn f(n:usize,q:Pair[u8,usize])->Unit = {\n  let o=_\n"
                  "  if o==Pair(1,n) { return () }\n  h(o)\n}\n")
        self.assertEqual(self.fits(source, "q", "Pair(_,_)")["type"], "Pair[u8,usize]")

    def test_nested_matches(self):
        rows = self.find("type T = Num(usize) | Str(Bytes) | End\ntype N = Leaf(T) | Two(usize)\nfn f(t:T,n:N)->usize = match _ {\n"
                         "  Leaf(x) => match _ { Num(k) => k, Str(s) => _, End => 0 },\n  Two(k) => 1\n}\n")
        self.assertEqual([row["type"] for row in rows], ["N", "T", "usize"])
        self.assertEqual([rows[1]["fits"][0]["text"], rows[2]["fits"][0]["text"]], ["x", "s.len"])

    def test_byte_vectors(self):
        start = "fn g(b:Bytes)->ByteVec = {\n  let mut d=byte_vec()\n  vec_extend(mut d,b)\n  let v=vec_view(d)\n"
        row, = self.find(start + "  let all=_\n  print_view(v)\n  move(all)\n}\n")
        self.assertIn(("d", "cannot move an owner with a live view", 2),
                      [(item["text"], item["message"], len(item["related"])) for item in row["blocked"]])
        for read in ("  print_view(v)\n", ""):
            with self.subTest(read=read):
                self.assertIn("move(d)", [item["text"] for item in self.find(start + read + "  _\n}\n")[0]["fits"]])
        self.fits("fn size(in b:ByteVec)->usize = vec_len(b)\nfn g()->usize = {\n  let mut d=byte_vec()\n  _\n}\n", "d.len", "size(d)", "g()")

    def test_an_empty_vector_of_numbers(self):
        self.fits("fn f()->usize = {\n  let mut xs=_\n  xs.push(1)\n  xs.len\n}\n", "Vec[usize]()")
        rows = self.find("fn item(s:Bytes,mut at:usize)->usize = { at=at+1\n  at+s.len }\nfn f(s:Bytes)->usize = {\n"
                         "  let mut at=_\n  at=at+1\n  _\n}\n")
        self.assertIn("item(_,mut at)", [item["text"] for item in rows[1]["fits"]])

    def test_a_lambda_has_to_return_what_its_call_returns(self):
        row = self.find("use std.option.{Option,map}\nfn w(b:u8)->usize = widen(b)\nfn v(b:u8)->Bool = b>3\n"
                        "fn f(o:Option[u8],n:usize)->Option[usize] = map(o,_)\n")[0]
        self.assertEqual((row["type"], [item["text"] for item in row["fits"]]), ("Transform[u8,usize]", ["|x| _", "w"]))

    def test_a_case_that_has_to_say_its_type(self):
        start = "use std.option.{Option,unwrap_or}\nfn f(n:usize)->usize = {\n"
        self.fits(start + "  let o=_\n  unwrap_or(o,n)\n}\n", "None[usize]()", "Some(_)", "unwrap_or(_,_)")
        self.fits(start + "  unwrap_or(_,n)\n}\n", "None", "Some(_)", "unwrap_or(_,_)")

    def test_a_parameter_that_can_be_called(self):
        self.fits("fn size(path:Bytes,load:Reader)->usize = _\ntype Reader = fn(Bytes)->usize !{io}\n", "path.len", "load(_)", "size(_,_)")

    def test_a_function_that_has_to_be_named(self):
        row = self.fits("fn count(needle:u8,part:Bytes,base:usize)->usize !{} = part.len\nfn other(n:usize)->usize = n\n"
                        "fn lines(in src:[u8],jobs:usize)->usize = sum_chunks(src,10,jobs,10,_)\n", "count")
        self.assertEqual((row["type"], row["assumed"]), ("fn(u8,Bytes,usize)->usize", True))

    def test_a_local_of_a_type_that_is_only_partly_known(self):
        self.fits("type Box[T] = {value:T}\nfn show(r:Box[usize])->Unit = print_num(r.value)\nfn f(b:Bytes)->Unit = {\n"
                  "  let text=Box(number_text(b.len))\n  show(_)\n}\n", "Box(_)")

    def test_two_places_that_change_a_local_in_one_expression(self):
        rows = self.find("fn bump(mut at:usize,n:usize)->usize = {\n  at=at+n\n  at\n}\n"
                         "fn two(mut at:usize)->usize = bump(mut _,1)+bump(mut _,1)\n")
        self.assertEqual([[item["text"] for item in row["fits"]] for row in rows], [["at"], ["at"]])

    def test_a_mistake_after_a_guess(self):
        """The first error only shows that a type is missing. The real one comes after it."""
        self.refuse("type P = {a:usize}\nfn g(a b:usize)->usize = a\nfn f(p:P)->usize = {\n  let r=_\n  print_num(r.a)\n  let z:Bool=p.a\n"
                    "  r.a\n}\n", "fix this first: type mismatch, expected Bool but found usize", 6)
        self.refuse("fn f(n:usize)->Vec[Vec[usize]] = {\n  let mut rows=Vec[Vec[usize]]()\n  let mut row=Vec[usize]()\n  row.push(n)\n"
                    "  rows.push(_)\n  print_num(m)\n  move(rows)\n}\n", "fix this first: unknown local", 6)
        self.refuse("fn f(n:usize)->usize = {\n  let r=_\n  print_num(r.len)\n  n\n}\nfn g(n:usize)->Bytes = n\n",
                    "fix this first: type mismatch, expected Bytes but found usize", 6)
        self.refuse("fn f(n:usize)->usize = {\n  let mut xs=_\n  for i in 0..n { xs.push(i) }\n  xs.len\n}\n"
                    "fn main()->Unit = {\n  print_num(f(3,4))\n}\n", "fix this first: wrong number of arguments", 7)

    def test_a_suggestion_can_be_pasted(self):
        """A call says its types where nothing around it does, and never with a name that only the tool uses."""
        self.fits("use std.map.{Map,empty,lookup,put}\nuse std.option.{Option,unwrap_or}\nfn tally(in words:Vec[Bytes])->Map[Bytes,usize] = {\n"
                  "  let mut counts=_\n  for i in 0..words.len {\n    let n=unwrap_or(lookup(counts,words[i]),0)\n"
                  "    put(mut counts,words[i],n+1)\n  }\n  move(counts)\n}\n", "Map(_,_,_)", "empty[Bytes,usize]()", "tally(words)")
        self.fits("use std.map.{Map,empty}\nfn f()->Map[Bytes,usize] = _\n", "Map(_,_,_)", "empty()", "f()")
        row = self.fits("type Option[T] = None | Some(T)\nfn f(n:usize)->usize = match _ { None => 0, Some(v) => n }\n", "None[_]()", "Some(_)")
        self.assertEqual(row["type"], "Option[_]")
        either = "type Either[A,B] = Left(A) | Right(B)\nfn g(e:Either[usize,Bytes])->usize = 1\n"
        self.fits(either + "fn f()->usize = {\n  let e=_\n  g(e)\n}\n", "Left[usize,Bytes](_)", "Right[usize,Bytes](_)")
        self.fits(either + "fn f()->usize = g(_)\n", "Left(_)", "Right(_)")

    def test_a_pipe_decides_like_a_call(self):
        start = "use std.iter.{collect,try_fold}\nuse std.option.{Option}\nuse std.arithmetic.{Overflow}\nfn dur(n:u8)->Option[usize] = None\n"
        self.types(start + "fn f(in r:Vec[u8])->Result[usize,Overflow] = r |> try_fold(dur,0,_)\n", "Fold[usize,usize,Overflow]")
        self.types(start + "fn f(in r:Vec[u8])->Vec[usize] = r |> collect(_)\n", "Select[u8,usize]")
        self.types("use std.stream.{try_fold}\nuse std.arithmetic.{Overflow}\nfn f(in r:[u32])->Result[u32,Overflow] =\n"
                   "  r |> filter(|x| x>1) |> try_fold(_,_)\n", "u32", "Step[u32,u32,Overflow]")

    def test_a_field_that_a_call_can_borrow(self):
        self.fits("type Stack = {items:Vec[usize],top:usize}\nfn total(in xs:Vec[usize])->usize = xs.len\nfn f(in s:Stack)->usize = _\n",
                  "s.top", "s.items.len", "s.items[_]", "total(s.items)", "f(s)")

    def test_a_type_written_next_to_the_hole_is_certain(self):
        rows = self.find("use std.vec.{copy}\nfn f(in xs:Vec[usize],s:Bytes)->usize = {\n  let a=copy(_)\n  let n:usize=_\n  n\n}\n")
        self.assertEqual((rows[1]["type"], rows[1]["assumed"]), ("usize", False))

    def test_the_field_decides_the_type_of_its_new_value(self):
        self.types("type S = {items:Vec[usize],top:usize}\nfn push(mut s:S,n:usize)->Unit = {\n  s.items.push(n)\n  s.top=_\n}\n",
                   "usize")

    def test_errors_that_no_hole_can_cause(self):
        self.refuse("fn go(n:usize)->usize = {\n  let xs=Vec[usize]()\n  xs.push(_)\n  xs.len\n}\n",
                    "fix this first: cannot borrow an immutable place", 3)
        self.refuse("fn f(n:usize)->usize = {\n  let n=_\n  n\n}\n", "fix this first: duplicate local or parameter", 2)
        self.refuse("fn f(n:usize)->usize = {\n  let x=_\n  x=n\n  x\n}\n", "fix this first: cannot assign to immutable binding", 3)
        start = "fn g(b:Bytes,n:usize)->usize = n\n"
        self.refuse(start + "fn f(n:usize)->usize = {\n  let x=_\n  g(x,nope)\n}\n", "fix this first: unknown local", 4)
        self.refuse(start + "fn f(n:usize)->usize !{} = {\n  let x=_\n  print_num(x)\n  x\n}\n",
                    "fix this first: missing effect io. Write !{io} after the result type of f instead of !{}", 4)
        self.refuse(start + "fn f[T](x:T)->usize = {\n  let a=_\n  g(a,nope)\n}\n", "fix this first: unknown local", 4)
        self.refuse(start + "fn f()->usize = nofn(_)\n", "fix this first: unknown function nofn", 2)
        self.refuse(start + "fn f()->usize = g(_,1,2)\n", "fix this first: wrong number of arguments", 2)

    def test_a_generic_function_in_the_same_file(self):
        self.fits("type R = {w:usize,h:usize}\nfn area[T](x:T)->usize = x.w*x.h\nfn f(r:R)->usize = area(_)\n", "r", "R(_,_)")

    def test_a_type_that_follows_from_a_guess(self):
        rows = self.find("type P = {x:usize}\ntype Q = {x:usize}\nfn f(q:Q)->Bool = {\n  let a=_\n  let b=_\n  print_num(a.x)\n  a==b\n}\n")
        self.assertEqual([row["assumed"] for row in rows], [True, True])

    def test_a_copy_of_a_local(self):
        rows = self.find("fn f(c:u8)->Unit = {\n  let x=_\n  let y=x\n  print_num(y)\n  let z:u8=_\n}\n")
        self.assertEqual([item["text"] for item in rows[1]["fits"]], ["y", "x", "c"])
        rows = self.find("fn f()->Unit = {\n  let x=_\n  let y=x\n  let z:Bool=_\n}\n")
        self.assertEqual([item["type"] for item in rows[1]["names"]], [None, None])

    def test_a_call_with_a_type_that_is_not_imported(self):
        self.fits({"lib/s.slop": "pub type Shape = {n:usize}\npub fn all_of()->Vec[Shape] = Vec[Shape]()\npub fn count[T](in xs:Vec[T])->usize = xs.len\n",
                   "main.slop": "use lib.s.{all_of,count}\nfn f()->usize = {\n  let s=all_of()\n  _\n}\n"},
                  "s.len", "s[_].n", "count(s)", "f()")

    @unittest.skipIf(sys.platform == "darwin", "requires non-UTF-8 filenames")
    def test_a_file_name_that_is_not_text(self):
        name = os.fsdecode(b"caf\xe9.slop")
        self.fits("fn f(n:usize)->usize = _\n", "n", "f(_)", first=name)

    def test_a_type_whose_names_are_taken(self):
        files = {"lib/u1.slop": "pub type ReadError = Missing | Denied\n",
                 "lib/u2.slop": "pub type WriteError = Full | Denied\npub fn mk()->WriteError = Full\npub fn parse(in s:Vec[u8])->WriteError = Full\npub fn eat(e:WriteError)->Unit = ()\n",
                 "main.slop": "use lib.u1.{ReadError}\nuse lib.u2.{mk,eat}\nfn f(r:ReadError)->Unit = {\n  let w=mk()\n  eat(_)\n}\n"}
        row = self.fits(files, "w", "mk()")
        self.assertEqual((row["type"], row["imports"]), ("WriteError", []))
        self.fits({**files, "main.slop": "use lib.u1.{ReadError}\nuse lib.u2.{parse,eat}\nfn f(in v:Vec[u8],r:ReadError)->Unit = {\n"
                                         "  let w=_\n  eat(w)\n}\n"}, "parse(v)")
        # Two modules can use one name.
        row, = self.find({"lib/a.slop": "pub type Row = {n:usize}\npub fn mk()->Row = Row(1)\n",
                          "lib/b.slop": "pub type Row = {m:usize}\npub fn eat(r:Row)->Unit = ()\n",
                          "main.slop": "use lib.a.{mk}\nuse lib.b.{eat}\nfn f()->Unit = {\n  let r=mk()\n  eat(_)\n}\n"})
        self.assertEqual((row["fits"], row["blocked"], row["imports"]), ([], [], [{"name": "Row", "from": "lib.b"}]))

    def test_locals_with_types_that_only_the_compiler_knows(self):
        row, = self.find("fn f(o:usize)->usize = {\n  let c=stdin_chunk(3)\n  let k=0\n  let u=_\n  c.len+k\n}\n")
        self.assertEqual([item["type"] for item in row["names"]], ["usize", "Bytes", "usize"])

    def test_a_type_that_is_not_imported(self):
        row = self.fits({"lib/shapes.slop": "pub type Shape = {n:usize}\npub fn draw(s:Shape)->Unit = ()\npub fn unit()->Shape = Shape(1)\n",
                         "main.slop": "use lib.shapes.{draw,unit}\nfn main()->Unit = draw(_)\n"}, "unit()")
        self.assertEqual((row["type"], row["imports"]), ("Shape", [{"name": "Shape", "from": "lib.shapes"}]))
        row = self.fits({"main.slop": "use lib.shapes.{draw}\nfn main()->Unit = {\n  let s=_\n  draw(s)\n}\n"})
        self.assertEqual((row["type"], row["imports"], row["blocked"]), ("Shape", [{"name": "Shape", "from": "lib.shapes"}], []))
        row = self.find({"main.slop": "use lib.shapes.{Shape,draw,unit}\nfn main()->Unit = draw(_)\n"})[0]
        self.assertEqual(([item["text"] for item in row["fits"]], row["imports"]), (["Shape(_)", "unit()"], []))

    def test_a_file_that_belongs_to_a_program_above_it(self):
        files = {"app/util.slop": "pub type U = {n:usize}\n", "app/part/work.slop": "use app.util.{U}\npub fn f(u:U)->usize = _\n",
                 "main.slop": "use app.part.work.{f}\nfn main()->Unit = ()\n"}
        self.fits(files, "u.n", "f(_)", first="app/part/work.slop")
        self.fits(files, "u.n", "f(_)", first="app/part/work.slop", root=str(self.work))

    def test_no_more_calls_than_asked_for(self):
        source = "".join(f"fn g{index}()->usize = {index}\n" for index in range(9)) + "fn f()->usize = g7()+_\n"
        with patch.object(holes, "CALLS", 3):
            row = self.fits(source, "g7()", "g0()", "g1()")
            self.assertEqual(row["unchecked"], 7)
            self.assertEqual(self.fits(source, "g7()", *(f"g{index}()" for index in range(9) if index != 7), "f()", all=True)["unchecked"], 0)

    def test_programs_that_do_not_compile(self):
        self.refuse("fn f()->usize = {\n  let n=missing\n  _\n}\n", "fix this first: unknown local", 2)
        self.refuse("fn f()->usize = _\nfn g()->usize = true\n", "fix this first: type mismatch, expected usize but found Bool", 2)
        self.refuse("fn f()->usize !{} = {\n  print_line(\"a\")\n  _\n}\n",
                    "fix this first: missing effect io. Write !{io} after the result type of f instead of !{}", 2)
        problem = self.refuse({"main.slop": "use lib.{g}\nfn f()->usize = g()+_\n", "lib.slop": "pub fn g()->usize = _\n"},
                              "fix this first: unknown local", 1)
        self.assertEqual(problem.module.path, str(self.work / "lib.slop"))
        # An error on another line is not about a hole that the line does not use.
        self.refuse("fn f()->usize = {\n  let k=_\n  1\n}\nfn bad()->usize = missing(3)\n", "fix this first: unknown function missing", 5)
        self.refuse("fn f()->usize = {\n  let n=_\n  n(1)\n}\n", "cannot tell what fits here because of line 3: unknown function n", 2)
        self.refuse("fn f()->usize = _ +\n", "expected an expression here, found the end of the file", 2)

    def test_places_that_cannot_be_a_hole(self):
        whole, contract = "put _ in place of the whole expression", "a hole in a contract cannot be checked"
        for source in ("fn f(n:usize)->usize = n |> _\n", "fn f()->usize = _(3)\n", "fn f()->usize = { let x:_=3\n  x }\n",
                       "type R = {n:usize}\nfn f(r:R)->usize = r._\n", "fn f(r:usize)->_ = r\n", "fn f(mut v:Vec[usize])->Unit = _.push(3)\n",
                       "type S = A | B\nfn f(s:S)->usize = match s { A => 1, _ => 2 }\n"):
            with self.subTest(source=source):
                self.refuse(source, whole, code="unsupported")
        for source, message in (("fn f()->usize = _.len\n", whole), ("fn f()->usize = _[0]\n", whole),
                                ("fn f(n:usize)->usize requires n>_ = n\n", contract),
                                ("fn f(n:usize)->usize = { assert(true,\"\")\n  prove n==_\n  n }\n", contract)):
            with self.subTest(source=source):
                self.refuse(source, message, code="unsupported")

    def test_a_parameter_called_like_a_hole(self):
        self.assertEqual(self.find("fn f(_:usize)->usize = _\n"), [])

    def test_every_suggestion_compiles_where_it_is_shown(self):
        """Put each one in the file, with a value of any type for the blanks in it."""
        source = (
            "type Kind = Small(u8) | Large(usize) | Gone\n"
            "type Row = {kind:Kind,name:Bytes}\nfn any[T]()->T = any[T]()\n"
            "fn pick(in rows:[Row],i:usize)->Kind = if i<rows.len then _ else _\n"
            "fn name(row:Row)->Bytes = match row.kind { Small(n) => _, Large(n) => row.name, Gone => _ }\n"
            "fn rows(n:usize)->Vec[Row] = {\n  let mut found=Vec[Row]()\n  found.push(_)\n  let size:usize=_\n  _\n}\n")
        rows = self.find(source)
        self.assertEqual([row["type"] for row in rows], ["Kind", "Kind", "Bytes", "Bytes", "Row", "usize", "Vec[Row]"])
        rest = [f"any[{row['type']}]()" for row in rows]
        for index, row in enumerate(rows):
            self.assertTrue(row["fits"])
            for item in row["fits"]:
                texts = iter([*rest[:index], item["text"].replace("[_]", "[0]").replace("_", "any()"), *rest[index + 1:]])
                result = subprocess.run([COMPILER], input=re.sub(r"\b_\b", lambda _: next(texts), source) + "fn main()->Unit = ()\n",
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, (item, result.stderr))

    def test_locals_come_back_in_every_example(self):
        self.check_examples(0)

    def test_locals_come_back_in_every_other_example(self):
        self.check_examples(1)

    def check_examples(self, part):
        """Take one local out of each function and expect it among the suggestions."""
        checked = 0
        trees = {}
        for path in sorted(ROOT.glob("examples/**/*.slop"))[part::2]:
            program = Program(COMPILER, str(ROOT), str(ROOT / "std"))
            program.trees = trees
            module = program.find(str(path))
            program.resolve()
            if module.holes or not program.accepts(module):
                continue
            taken = []
            for owner, _ in module.declarations():
                if owner.kind != "function":
                    continue
                claims = [(node.start, node.end) for node in walk(owner) if node.kind in CLAUSES or node.kind == "ghost"]
                for node in walk(owner.kids[-1]):
                    item = module.table[node.kids[0].index] if node.kind == "variable" else None
                    if isinstance(item, Binding) and item.kind in ("local", "parameter") and item.type and item.type[0] not in ("Unit",) \
                            and not any(start <= node.start < end for start, end in claims):
                        taken.append(node)
                        break
            source, last = b"", 0
            for node in sorted(taken, key=lambda node: node.start):
                source += module.source[last:node.start] + b"_"
                last = node.end
            again = Program(COMPILER, str(ROOT), str(ROOT / "std"))
            again.trees, again.overlay = trees, {str(path): source + module.source[last:]}
            copy = again.find(str(path))
            again.resolve()
            finder = holes.Finder(again, copy)
            with self.subTest(path=path.relative_to(ROOT)):
                finder.solve()
                for index, node in enumerate(sorted(taken, key=lambda node: node.start)):
                    checked += 1
                    row = finder.describe(index)
                    self.assertIn(node.kids[0].text, [item["text"] for item in row["fits"]], (module.position(node.start), row["type"], row["blocked"]))
        self.assertGreater(checked, 50)


class CommandTests(unittest.TestCase):
    SOURCE = ("type Row = {name:Bytes,ms:usize}\n\nfn slowest(in rows:[Row])->usize !{} = {\n  let mut most=0\n"
              "  for i in 0..rows.len {\n    if rows[i].ms>most then { most=_ } else ()\n  }\n  most\n}\n")

    def setUp(self):
        # The commands run in another folder, where a relative path to the compiler means nothing.
        self.enterContext(patch.dict(os.environ, SLOPC=str(COMPILER)))
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="slop holes "))).resolve()
        (self.work / "main.slop").write_text(self.SOURCE)

    def run_holes(self, *args, status=0, env=(), **options):
        result = subprocess.run([ROOT / "slop", "holes", *args], cwd=self.work, capture_output=True, text=True, timeout=60,
                                env={**os.environ, "PYTHON": sys.executable, **dict(env)}, **options)
        self.assertEqual(result.returncode, status, result.stderr)
        return result

    def test_report(self):
        self.assertEqual(self.run_holes("main.slop").stdout, """\
main.slop:6:36: usize in slowest
  i                 loop variable
  most              local
  rows.len          length
  rows[_].ms        field
  rows[_].name.len  length
  slowest(rows)     function  slowest(in rows:[Row])->usize
  Effects allowed: none
""")
        self.assertEqual((self.work / "main.slop").read_text(), self.SOURCE)
        self.assertEqual([path.name for path in self.work.iterdir()], ["main.slop"])
        (self.work / "main.slop").write_text(self.SOURCE.replace("=_", "=1"))
        self.assertEqual(self.run_holes("main.slop").stdout, "main.slop: there is no _ to fill\n")

    def test_the_rest_of_the_report(self):
        (self.work / "lib.slop").write_text("pub type Box = {n:usize}\npub fn open(b:Box)->Unit = ()\n")
        (self.work / "main.slop").write_text(
            "use lib.{open}\nfn f()->Unit = {\n  let b=_\n  open(b)\n  let mut v=Vec[u8]()\n  let w=v.view()\n  grow(mut _)\n  print_num(w.len)\n}\n"
            "fn grow(mut v:Vec[u8])->Unit = v.push(1)\nfn number()->usize = _\n" + "".join(f"fn n{index}()->usize = 1\n" for index in range(70)))
        lines = self.run_holes("main.slop").stdout.splitlines()
        self.assertEqual(lines[:4], ["main.slop:3:9: Box in f, because of line 4", "  no name here fits", "  To write this type, import lib.{Box}",
                                     "main.slop:7:12: Vec[u8] in f"])
        self.assertIn("  not v: cannot mutate an owner with a live view", lines)
        self.assertIn("    line 6: view 'w' borrows 'v' here", lines)
        self.assertEqual(lines[-2:], ["  40 more with --json", "  11 other places and calls have this type and were not tried. Add --all to try them"])
        self.assertEqual(self.run_holes("main.slop", "--all").stdout.splitlines()[-1], "  51 more with --json")

    def test_json(self):
        (self.work / "main.slop").write_text("// é\nfn f(ok:Bool)->Bool = { print_line(\"é\") _ }\n".replace(") _", ")\n  _"))
        result = json.loads(self.run_holes("main.slop", "--json").stdout)
        path = str(self.work / "main.slop")
        self.assertEqual(result, {"version": 1, "file": path, "holes": [{
            "file": path, "line": 3, "column": 3, "start": 49, "end": 50, "function": "f", "type": "Bool", "assumed": False, "use": None,
            "effects": None, "fits": [{"text": "ok", "kind": "parameter"}, {"text": "true", "kind": "value"}, {"text": "false", "kind": "value"},
                                      {"text": "f(_)", "kind": "function", "signature": "f(ok:Bool)->Bool"}],
            "blocked": [], "unchecked": 0, "imports": [], "names": [{"name": "ok", "kind": "parameter", "type": "Bool"}]}]})
        self.assertEqual((self.work / "main.slop").read_bytes()[49:50], b"_")

    def test_errors(self):
        (self.work / "main.slop").write_text(self.SOURCE + "fn g()->usize = true\n")
        self.assertEqual(self.run_holes("main.slop", status=1).stderr,
                         "main.slop:10:17: fix this first: type mismatch, expected usize but found Bool\n")
        row = json.loads(self.run_holes("main.slop", "--json", status=1).stderr)
        self.assertEqual((row["category"], row["code"], row["line"], row["column"]), ("holes", "does_not_compile", 10, 17))
        for args in ((), ("missing.slop",), (".",), ("main.slop", "--root", "nowhere"), ("main.slop", "--std-root", "")):
            with self.subTest(args=args):
                result = self.run_holes(*args, status=2)
                self.assertEqual(result.stdout, "")
        self.assertRegex(self.run_holes("missing.slop", status=2).stderr, "^slop holes: ")
        self.assertIn("Run make check", self.run_holes("main.slop", status=2, env={"SLOPC": "/missing"}).stderr)

    def test_output_that_cannot_be_written(self):
        command = [ROOT / "slop", "holes", "main.slop"]
        env = {**os.environ, "PYTHON": sys.executable}
        read, broken = os.pipe()
        os.close(read)
        self.assertEqual(subprocess.run(command, cwd=self.work, env=env, stdout=broken, timeout=60).returncode, 141)
        os.close(broken)
        for option in ([], ["--json"]):
            result = subprocess.run(["sh", "-c", 'exec "$@" >&-', "sh", *command, *option], cwd=self.work, env=env, stderr=subprocess.PIPE,
                                    text=True, timeout=60)
            self.assertEqual(result.returncode, 2)
            self.assertIn("standard output must be open", result.stderr)
        (self.work / "tool").write_text("not a program")
        (self.work / "tool").chmod(0o755)
        self.assertEqual(self.run_holes("main.slop", status=2, env={"SLOPC": str(self.work / "tool")}).stdout, "")
        if os.path.exists("/dev/full"):
            with open("/dev/full", "w") as full:
                result = subprocess.run(command, cwd=self.work, env=env, stdout=full, stderr=subprocess.PIPE, text=True, timeout=60)
            self.assertEqual((result.returncode, result.stderr),
                             (2, "slop holes: the report could not be written: No space left on device\n"))


if __name__ == "__main__":
    unittest.main()
