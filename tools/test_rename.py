"""A rename changes one declaration and its true references, or nothing at all."""

import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from names import Problem, Program  # noqa: E402
import rename  # noqa: E402
from tools.test_pkg import FILES, project  # noqa: E402

COMPILER = Path(shutil.which(os.environ.get("SLOPC", str(ROOT / "build/slopc")))).resolve()


def plain(text):
    return text.replace("@", "")


class RenameTests(unittest.TestCase):
    """In a case, @ marks each place that has to change. Its first one says which name is meant."""

    maxDiff = None

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="slop rename "))).resolve()
        (self.work / ".git").mkdir()

    def write(self, files):
        if isinstance(files, str):
            files = {"main.slop": files}
        for name, text in files.items():
            path = self.work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(plain(text))
        return files

    def rename(self, files, new, name=None, preview=False, **options):
        """Run one rename in this process, at the first mark or for the given name."""
        files = self.write(files)
        first = options.pop("first", None) or next((path for path, text in files.items() if "@" in text), next(iter(files)))
        at = None
        if name is None:
            before = files[first][:files[first].index("@")]
            at = f"{before.count(chr(10)) + 1}:{len(before.rpartition(chr(10))[2].encode()) + 1}"
            name = re.match(r"\w+", files[first][len(before) + 1:])[0]
        args = SimpleNamespace(**{"name": name, "new": new, "file": str(self.work / first), "at": at, "root": None,
                                  "std_root": None, "preview": preview, "against": None, **options})
        with tempfile.TemporaryDirectory() as folder:
            return rename.rename(args, folder)[2]

    def check(self, files, new, name=None, **options):
        result = self.rename(files, new, name, **options)
        for path, text in ({"main.slop": files} if isinstance(files, str) else files).items():
            self.assertEqual((self.work / path).read_text(), re.sub(r"@\w+", new, text), path)
        return result

    def refuse(self, files, new, code, message="", name=None, **options):
        with self.assertRaises(Problem) as caught:
            self.rename(files, new, name, **options)
        self.assertEqual(caught.exception.code, code, str(caught.exception))
        self.assertIn(message, str(caught.exception))
        for path, text in ({"main.slop": files} if isinstance(files, str) else files).items():
            self.assertEqual((self.work / path).read_text(), plain(text), path)
        return caught.exception

    def test_locked_packages_never_change(self):
        """A project can rename its own names. Those of a package would break a lock, wherever in the repository that is."""
        project(self.work)
        before = {path: path.read_bytes() for path in self.work.rglob("*") if path.is_file()}
        main = "use math.calc.{answer,wrapped}\nfn @mine()->usize = wrapped(answer()).n\nfn main()->Unit = print_num(@mine())\n"
        for root in (None, str(self.work / "proj")):
            self.check({"proj/main.slop": main}, "ours", root=root)
        for name, new in (("answer", "reply"), ("wrapped", "bits_of")):
            self.assertIn("package math", str(self.refuse({"proj/main.slop": main.replace("@", "")}, new, "not_editable", "slop pkg lock", name)))
        for file, name in (("pkg/calc.slop", "origin"), ("pkg/local.slop", "twice"), ("util/bits.slop", "Bits")):
            self.refuse({file: FILES[file]}, "other", "not_editable", "/slop.packages", name)
        # A copy inside of the project is locked too, also if nothing there uses the name.
        (self.work / "pkg").rename(self.work / "proj/vendor")
        (self.work / "util").rename(self.work / "proj/util_1")
        nested = self.work / "proj/vendor/slop.packages"
        nested.write_text(nested.read_text().replace("../util", "../util_1"))
        lock = self.work / "proj/slop.packages"
        lock.write_text(lock.read_text().replace("../pkg", "vendor"))
        self.check({"proj/main.slop": main}, "ours")
        self.refuse({"proj/vendor/calc.slop": FILES["pkg/calc.slop"]}, "other", "not_editable", "package math", "origin")
        # Without a lock it's an ordinary file.
        lock.unlink()
        (self.work / "proj/main.slop").unlink()
        self.rename({"proj/vendor/local.slop": FILES["pkg/local.slop"]}, "double", "twice")
        self.assertIn("double", (self.work / "proj/vendor/calc.slop").read_text())
        self.assertEqual(before[self.work / "util/bits.slop"], (self.work / "proj/util_1/bits.slop").read_bytes())

    def test_a_package_that_changes_during_a_rename(self):
        project(self.work)
        main = "use math.calc.{answer}\nfn mine()->usize = answer()\nfn main()->Unit = print_num(mine())\n"
        preview = self.rename({"proj/main.slop": main}, "ours", "mine", preview=True)
        lock = self.work / "proj/slop.packages"
        lock.write_text(lock.read_text() + "# note\n")
        self.refuse({"proj/main.slop": main}, "ours", "stale_context", "", "mine", against=preview["revision"])
        verify = rename.verify

        def changed(*args):
            verify(*args)
            lock.write_text("")
        with patch("rename.verify", changed):
            self.refuse({"proj/main.slop": main}, "ours", "stale_context", "locked package", "mine")

    def test_a_dependency_that_changes_during_a_rename(self):
        files = {"main.slop": "use mid.{get}\nfn @foo()->usize = get()\nfn main()->Unit = print_num(@foo())\n",
                 "mid.slop": "use dep.{value}\npub fn get()->usize = value()\n",
                 "one.slop": "pub fn value()->usize = 1\n", "two.slop": "pub fn value()->usize = 2\n"}
        link = self.work / "dep.slop"
        for operation in ("compare", "write"):
            with self.subTest(operation=operation):
                link.unlink(missing_ok=True)
                link.symlink_to("one.slop")
                original = getattr(rename, operation)

                def changed(*args):
                    link.unlink()
                    link.symlink_to("two.slop")
                    return original(*args)
                with patch.object(rename, operation, changed):
                    self.refuse(files, "bar", "stale_context", "dep.slop changed")

    def test_a_new_name_must_replace_every_occurrence_in_the_generated_c(self):
        source = "fn f(@count:usize)->usize = @count\nfn main()->Unit = print_num(f(5))\n"
        calls = []

        def run(checker, version, entry):
            name = version[2] or "count"
            calls.append(name)
            right = "count" if name == "partialCount" else name
            return f"size_t f(size_t v_{name}) {{ return v_{right}; }}".encode(), None
        with patch.object(rename.Checker, "run", run):
            self.check(source, "newCount")
            self.assertEqual(calls, ["count", "newCount"])
            self.refuse(source, "partialCount", "unsupported", "differently")

    def test_locals_in_every_binding_form(self):
        for source in (
            "fn f(a @x b:usize)->usize = @x*a+b*@x\nfn g(x:usize)->usize = x\n",
            "fn f(n:usize)->usize = {\n  let @x=n\n  let y=@x+1\n  @x+y\n}\nfn g()->usize = { let x=1\n  x }\n",
            "fn f(n:usize)->usize = {\n  let mut @x=n\n  while @x>9 decreases @x { @x=@x/2 }\n  @x\n}\n",
            "fn f(n:usize)->usize = {\n  let mut t=0\n  for @x in 0..n { t=t+@x }\n  for x in 0..n { t=t+x }\n  t\n}\n",
            "fn f(n:usize)->u8 = { let @x:u8=7\n  let mut y:u8=@x\n  y=y+%@x\n  y }\n",
            "fn f(mut @x:Vec[usize])->usize = {\n  @x.push(1)\n  let n=@x[0]+@x.len\n  @x.set(0,n)\n  let v=@x.view()\n  v[0]+g(@x[0..1])\n}\n"
            "fn g(in x:[usize])->usize = x.len\n",
        ):
            with self.subTest(source=source):
                self.check(source, "renamed")

    def test_names_that_a_contract_also_uses(self):
        body = "fn f(mut x:usize)->usize requires x<9 ensures out==old(x) = {\n  let @y=x\n  prove @y==old(x)\n  @y\n}\n"
        for name in ("out", "old"):
            self.check(body, name)
            self.check("fn f(@n:usize)->usize requires @n<9 = @n\n", name)
            self.check(f"fn f(@{name} n:usize)->usize requires @{name}<9 = @{name}+n\n", "x")
        # The result keeps its name when a local that has the same name changes.
        self.check("fn f(x:usize)->usize ensures out==x = {\n  let @out=x\n  @out\n}\n", "y")
        self.refuse("fn f(@n:usize)->usize ensures out==1 = 1\n", "out", "name_conflict", "out")
        self.refuse("fn @g()->usize = 1\nfn f()->usize ensures out==1 = 1\n", "out", "name_conflict", "out")
        self.refuse("fn @g(n:usize)->usize = n\nfn f(n:usize)->usize ensures out==old(n) = n\n", "old", "invalid_name", "in a contract")

    def test_sibling_scopes_are_separate(self):
        source = """fn f(p:Bool,n:usize)->usize = {
  if p { let x=1
    print_num(x) } else { let @x=2
    print_num(@x+n) }
  for x in 0..n { print_num(x) }
  let x=5
  x
}
"""
        self.check(source, "y")
        self.check(source.replace("@", "").replace("for x in 0..n { print_num(x) }", "for @x in 0..n { print_num(@x) }"), "y")
        self.check(source.replace("@", "").replace("let x=5\n  x", "let @x=5\n  @x"), "y")
        # An initializer and the bounds of a loop come before the name exists.
        self.check("fn f(n:usize)->usize = {\n  let r=ap(|r| r+1,n)\n  let @i=r\n  let mut t=0\n"
                   "  for j in 0..@i { t=t+j }\n  t+@i\n}\n"
                   "type Op = fn(usize)->usize !{}\nfn ap(o:Op,n:usize)->usize = o(n)\n", "k")

    def test_nested_matches(self):
        source = """type Tree = Leaf(usize) | Pair(Twig) | Gone
type Twig = One(usize) | Two(usize) | Bare
fn f(t:Tree,n:usize)->usize = match t {
  Leaf(n1) => n1,
  Pair(@x) => match @x {
    One(y) => match t { Leaf(x1) => x1, Pair(z) => y, Gone => n },
    Two(y) => y+g(@x),
    Bare => g(@x)
  },
  Gone => { let x=n
    x }
}
fn g(x:Twig)->usize = match x { One(x1) => x1, Two(x2) => x2, Bare => 0 }
"""
        self.check(source, "twig")
        self.refuse(source, "n", "name_conflict", "n already means the parameter at")
        self.refuse(source, "y", "name_conflict", "y already means the payload at")
        inner = plain(source).replace("One(y) => match", "One(@y) => match").replace("Pair(z) => y", "Pair(z) => @y")
        self.check(inner, "n1")
        self.refuse(inner, "z", "name_conflict", "z already means the payload at")

    def test_a_payload_never_takes_the_name_of_a_case(self):
        source = "type K = @stop | Go(usize)\nfn f(k:K)->usize = match k { @stop => 0, Go(n) => n }\n"
        self.check(source, "halt")
        self.refuse(source, "n", "name_conflict", "n already means the payload at")
        source = plain(source).replace("Go(n) => n", "Go(@n) => @n")
        self.check(source, "m")
        self.refuse(source, "stop", "name_conflict", "stop already means the variant at")
        for new in ("Rde", "Ok"):
            self.refuse(source, new, "invalid_name", f"{new} cannot name a payload: Ok({new}) would accept any payload")

    def test_lambdas_and_captures(self):
        source = """type Op = fn(usize)->usize !{}
fn ap(o:Op,n:usize)->usize = o(n)
fn f(@k:usize,j:usize)->usize = ap(|x| x+@k+ap(|y| y*@k+x,@k),j)+ap(|k1| k1,@k)
fn g(x:usize)->usize = ap(|k| k+x,x)
"""
        self.check(source, "z")
        self.refuse(source, "x", "name_conflict")
        self.refuse(source, "j", "name_conflict", "j already means the parameter at")
        self.check(plain(source).replace("ap(|k| k+x", "ap(|@k| @k+x"), "y")
        self.refuse(plain(source).replace("ap(|k| k+x", "ap(|@k| @k+x"), "x", "name_conflict")
        # The compiler accepts this shadowed name because the lambda never reads the outer one.
        inner = source.split("\n", 2)
        self.refuse("\n".join(inner[:2]) + "\nfn f(k:usize)->usize = ap(|x| { let @m=x*2\n  @m },k)\n", "k", "name_conflict")

    def test_calls_look_past_ordinary_locals(self):
        source = "fn @add(a b:usize)->usize = a+b\nfn main()->Unit = {\n  let add=5\n  print_num(@add(add,1))\n  print_num(add |> @add(2))\n}\n"
        self.check(source, "plus")
        self.check(plain(source).replace("let add=5", "let @add=5").replace("add(add,1)", "add(@add,1)").replace("add |>", "@add |>"), "five")
        # A stored function is called through its local.
        self.check("type Op = static fn(usize)->usize !{}\nfn dbl(n:usize)->usize !{} = n*2\nfn pick()->Op !{} = dbl\n"
                   "fn f(n:usize)->usize = { let @g=pick()\n  @g(n)+(n |> @g) }\n", "h")
        self.refuse("type Op = static fn(usize)->usize !{}\nfn dbl(n:usize)->usize !{} = n*2\n"
                    "fn f(n:usize)->usize = { let @g:Op=dbl\n  @g(n) }\n", "dbl", "name_conflict", "dbl already means the function")

    def test_functions_as_values_and_workers(self):
        self.check("""type Op = fn(usize)->usize !{}
type Kept = static fn(usize)->usize !{}
type Held = {run:Kept,up:usize}
fn @up(n:usize)->usize !{} = n+1
fn ap(o:Op,n:usize)->usize = o(n)
fn f(n:usize)->usize = {
  let h=Held(@up,1)
  let g:Kept=@up
  ap(@up,n)+g(h.up)+@up(1)
}
fn unused[T](x:T,up:Op)->usize = up(1)
""", "next")
        self.check("fn @visit(level part:Bytes,base:usize)->usize !{} = part.len+base+level.len\nfn main(in src:[u8])->Unit = print_num(sum_chunks(src,10,0,\"\",@visit))\n", "count")

    def test_a_missing_self_argument(self):
        source = "fn @inc(self:usize,by:usize)->usize = self+by\nfn two(self:usize)->usize = @inc(1)+@inc(self,2)+(1 |> @inc)\n"
        self.check(source, "add")
        self.refuse("fn inc(@self:usize,by:usize)->usize = @self+by\nfn two(self:usize)->usize = inc(1)\n", "me", "invalid_name", "self")
        self.refuse("fn inc(@me:usize,by:usize)->usize = @me+by\n", "self", "invalid_name", "self")

    def test_types_and_constructors(self):
        source = """use std.option.{Option}
type @Pair = {Pair:usize,other:usize}
type Two = {a:@Pair,b:Option[@Pair]}
type Make = fn(@Pair)->@Pair !{}
type Either = Left(@Pair) | Right
fn f(p:@Pair,in ps:[@Pair],mut out1:Vec[@Pair],m:Make)->Result[@Pair,usize] = {
  let q:@Pair=@Pair(1,2)
  let v=Vec[@Pair]()
  let r=m(p).Pair+q.Pair+v.len+ps.len
  let Pair=3
  out1.push(@Pair(Pair,r))
  match Left(q) { Left(x) => Ok(x), Right => Ok(@Pair(0,0)) }
}
"""
        self.check(source, "Both")
        for new, message in (("Two", "record"), ("Left", "variant"), ("f", "function"), ("Option", "union")):
            with self.subTest(new=new):
                self.refuse(source, new, "name_conflict", f"{new} already means the {message} at")
        self.refuse(source, "Vec", "invalid_name", "Vec is a built-in type")

    def test_variants(self):
        source = """type Color = @Red | Tint(usize) | Blue
fn f(c:Color,Tint:usize)->usize = match c { @Red | Blue => 0, Tint(n) => n+Tint }
fn g(n:usize)->Color = if n==0 then @Red else if n==1 then @Red() else Tint(n)
fn h(Red:usize)->Color = if Red==0 then Blue else @Red()
fn k(c:Color)->Bool = c==@Red
"""
        self.check(source, "Crimson")
        self.check(source, "Color")
        self.refuse(source, "Blue", "name_conflict", "Blue already means the variant at")
        # A bare variant with the name of a local would compare the local with itself.
        self.refuse(source, "c", "name_conflict", "c would mean the parameter at")
        self.refuse(plain(source).replace("fn k(c:Color)->Bool = c==Red", "fn k(@c:Color)->Bool = @c==Red"), "Red", "name_conflict",
                    "this Red would mean the renamed parameter")

    def test_a_union_and_its_own_variant(self):
        source = "type Over = Over | Under\nfn f(x:Over)->Over = match x { Over => Under, Under => Over }\n"
        self.assertEqual(len(self.refuse(source, "Up", "ambiguous_symbol", name="Over").details["choices"]), 2)
        self.check("type @Over = Over | Under\nfn f(x:@Over)->@Over = match x { Over => Under, Under => Over }\n", "Side")
        self.check("type Over = @Over | Under\nfn f(x:Over)->Over = match x { @Over => Under, Under => @Over }\n", "Up")
        self.check("type Over = @Over | Under\nfn f(x:Over)->Over = match x { @Over => Under, Under => @Over }\n", "Up", "Over.Over")

    def test_ok_and_err_also_build_results(self):
        source = "type Reply = @Good(usize) | Bad\nfn f(n:usize)->Reply = @Good(n)\nfn g(n:usize)->Result[usize,usize] = Ok(n)\n"
        self.check(source, "Fine")
        self.refuse(source, "Ok", "invalid_name", "Ok also builds a Result")
        self.refuse("type Reply = @Ok(usize) | Bad\nfn f(n:usize)->Reply = @Ok(n)\n", "Good", "invalid_name", "Ok also builds a Result")

    def test_type_parameters(self):
        source = """type Item = {n:usize}
type Box[T] = {value:T,item:Item}
fn wrap[@T:Copy,U](x:@T,u:U)->Box[@T] = { let y:@T=x
  let v=Vec[@T]()
  Box[@T](y,Item(v.len)) }
fn keep[T](x:T)->T = x
fn both[T](T:T)->T = T
"""
        self.check(source, "V")
        self.check(plain(source).replace("both[T](T:T)->T = T", "both[@T](T:@T)->@T = T"), "V")
        self.check(plain(source).replace("both[T](T:T)->T = T", "both[T](@T:T)->T = @T"), "value")
        self.refuse(source, "U", "name_conflict", "U already means the type parameter at")
        # Item would then name the parameter inside this function.
        unused = "type Item = {n:usize}\nfn size[@T](x:@T,y:Item)->usize = Vec[@T]().len+y.n\n"
        self.refuse(unused, "Item", "name_conflict")
        self.refuse("type @Item = {n:usize}\nfn size[T](x:T,y:@Item)->usize = y.n\n", "T", "name_conflict", "T would mean the type parameter at")
        self.refuse(unused, "usize", "invalid_name", "usize is a built-in type")

    def test_fields_follow_the_type_of_the_receiver(self):
        source = """type Pair = {@left:usize,right:usize}
type Other = {left:usize,pair:Pair}
type Box[T] = {left:T,value:T}
type Kind = Full(Pair) | Empty
type Op = fn(Pair)->usize !{}
fn left(left:Pair)->usize = left.@left
fn ap(o:Op,p:Pair)->usize = o(p)
fn id[T](x:T)->T = x
fn made(n:usize)->Result[Pair,usize] = Ok(Pair(n,n))
fn f(o:Other,in ps:[Pair],mut p:Pair,b:Box[Pair],k:Kind)->usize = {
  let a=o.left+o.pair.@left+ps[0].@left+b.left.@left+b.value . // here
    @left
  bump(mut p.@left)
  bump(mut p.right)
  let mut v=Vec[Pair]()
  v.push(id(p))
  let w=v.view()
  let c=match k { Full(left) => left.@left, Empty => id(p).@left+w[0].@left }
  a+c+ap(|q| q.@left+q.right,p)+left(p)+(if a==0 then p else v[0]).@left
}
fn g(n:usize)->Result[usize,usize] = Ok(made(n)?.@left)
fn bump(mut n:usize)->Unit = { n=n+1 }
"""
        self.check(source, "first")
        self.check(source, "pair", "Pair.left")
        self.refuse(source, "right", "name_conflict", "right already means the field at")
        self.refuse(source, "len", "invalid_name", ".len")
        self.assertEqual(len(self.refuse(source, "x", "ambiguous_symbol", name="left").details["choices"]), 6)

    def test_fields_of_generic_records_and_streams(self):
        self.check("""use std.option.{Option,map,unwrap_or}
use std.stream.{try_fold,collect}
type Row = {@ms:usize,ok:Bool}
type Wrap[T] = {inner:T,ms:usize}
fn f(in rows:Vec[Row],w:Wrap[Row],o:Option[Row])->Result[usize,usize] = {
  let kept=rows |> filter(|r| r.@ms>3) |> collect
  let n=unwrap_or(map(o,|r| r.@ms),0)+w.ms+w.inner.@ms
  rows |> filter(|r| r.ok && r.@ms<9) |> try_fold(n+kept[0].@ms,|sum r| if r.@ms==0 then Err(sum) else Ok(sum+r.@ms))
}
fn slow[T](w:Wrap[T],r:Row)->usize = w.ms+r.@ms
""", "millis")

    def test_a_generic_function_that_reads_a_field(self):
        lib = "pub fn any[T](x:T)->usize = x.@tag\n"
        main = "use lib.{any}\nuse model.{Named}\nfn main()->Unit = print_num(any(Named(1)))\n"
        model = "pub type Named = {@tag:usize}\n"
        # The only record that reaches it is this one, and only main.slop shows that.
        self.check({"model.slop": model, "lib.slop": lib, "main.slop": main}, "label")
        other = "use lib.{any}\nuse model.{Named}\ntype Other = {tag:usize}\nfn main()->Unit = print_num(any(Named(1))+any(Other(2)))\n"
        self.refuse({"model.slop": model, "lib.slop": plain(lib), "main.slop": other}, "label", "unsupported",
                    "also reads tag from another type")
        only = other.replace("any(Named(1))+", "Named(1).@tag+")
        self.check({"model.slop": model, "lib.slop": plain(lib), "main.slop": only}, "label")
        # A program that never mentions the record can share the generic function.
        apart = "use lib.{any}\ntype B = {tag:usize,label:usize}\nfn main()->Unit = print_num(any(B(2,7)))\n"
        self.refuse({"model.slop": model, "lib.slop": plain(lib), "main.slop": main, "apart.slop": apart}, "label", "unsupported",
                    "also reads tag from another type")
        (self.work / "apart.slop").unlink()
        # So can one that nobody has finished, or a generic function that nobody calls.
        broken = main.replace("any(Named(1))", "any(Named(1))+nope")
        self.refuse({"model.slop": model, "lib.slop": plain(lib), "main.slop": main, "draft.slop": broken}, "label",
                    "does_not_compile", "fix this first: unknown local")
        (self.work / "draft.slop").unlink()
        later = main + "type B = {tag:usize,label:usize}\nfn later[U](u:U,b:B)->usize = any(b)\n"
        self.refuse({"model.slop": model, "lib.slop": plain(lib), "main.slop": later}, "label", "unsupported", "nothing calls later")
        self.check({"model.slop": model, "lib.slop": lib, "main.slop": later.replace("fn later[U](u:U,b:B)->usize = any(b)", "fn later(b:B)->usize = b.tag")}, "label")
        # A main is added to a library to compile it. Its last declaration is still not called.
        shapes = "pub type A = {tag:usize}\npub type B = {tag:usize,mark:usize}\nfn read[T](x:T)->usize = x.tag\n" \
                 "pub fn show(a:A)->usize = read(a)\npub fn later[T](x:T,b:B)->usize = read(b)\n"
        for file in list(self.work.glob("*.slop")):
            file.unlink()
        self.refuse(shapes, "mark", "unsupported", "nothing calls later", name="A.tag")
        self.refuse("pub type A = {tag:usize}\npub fn show(a:A)->usize = a.tag\npub fn read[T](x:T)->usize = x.tag\n", "mark", "unsupported",
                    "nothing calls read", name="A.tag")
        self.check("pub type A = {@tag:usize}\npub fn read[T](x:T)->usize = x.@tag\npub fn show(a:A)->usize = read(a)\n", "mark")
        unused = main.replace("any(Named(1))", "1")
        self.refuse({"model.slop": model, "lib.slop": plain(lib), "main.slop": unused}, "label", "unsupported", "nothing calls any")

    def test_contracts(self):
        source = """fn f(@n:usize,mut xs:Vec[usize])->usize
 requires @n<100 && all(0,xs.len,|i| xs[i]<@n)
 ensures out==@n+1 && xs.len==old(xs.len) && old(@n)==@n
 = {
  let mut i=0
  ghost start=@n
  while i<@n
   invariant i<=@n && start==@n
   decreases @n-i { i=i+1 }
  prove i==@n
  @n+1
}
fn g(n:usize)->usize requires n<3 ensures out==n = n
"""
        self.check(source, "count")
        self.refuse(source, "i", "name_conflict", "already means")
        self.refuse(source, "start", "name_conflict", "already means")
        self.refuse(source, "stdout", "invalid_name", "already has a meaning in a contract")
        for text in ("fn @half(n:usize)->usize ensures out==n/2 = n/2\nfn f(n:usize)->usize ensures out==@half(@half(n)) && (n |> @half)>=out = { prove @half(n)<=n\n @half(@half(n)) }\n",
                     "type C = @Red | Blue(usize)\nfn f(c:C)->C requires c!=@Red ensures match out { @Red => c==@Red, Blue(n) => n<9 } = @Red\n",
                     "type @P = {x:usize}\nfn f(P:usize)->@P ensures out==g(P) = @P(P)\nfn g(n:usize)->@P ensures out==@P(n) = @P(n)\n"):
            with self.subTest(source=text):
                self.check(text, "Renamed")

    def test_fields_in_contracts(self):
        source = """type Code = private {@low:u32,high:u32} where 1<=@low && @low<high && high<u32.max
type Pair = {@low:usize,max:usize}
fn f(b:Pair,c:Code)->Pair requires b.@low==1 && c.low>1 ensures out.@low==old(b.@low) && old(b).@low==1 && out.max<u32.max = b
"""
        first = source.replace("type Pair = {@low", "type Pair = {low").replace("b.@low", "b.low").replace("out.@low", "out.low") \
            .replace("old(b).@low", "old(b).low").replace("c.low", "c.@low")
        self.check(first, "least")
        self.refuse(first, "u32", "name_conflict")
        self.check(source.replace("{@low:u32", "{low:u32").replace("<=@low && @low<high", "<=low && low<high"), "least")
        self.refuse("type Code = private {@low:u32} where all(0,3,|i| @low<9)\nfn f(c:Code)->u32 = c.@low\n", "i", "name_conflict")
        self.refuse("fn f[T](x:T)->usize requires x.@low==1 = 1\ntype A = {low:usize}\n", "z", "unsupported", "cannot tell which record")
        self.refuse("type Span = {@lo:usize,hi:usize}\ntype Box = {len:Span,n:usize}\nfn g[T](x:T)->usize requires x.len.lo<3 = 3\n"
                    "fn h(b:Box)->usize requires b.len.lo<2 = g(b)\n", "low", "unsupported", "in this contract")
        self.refuse("type P = {@tag:usize}\ntype Q = {tag:usize}\ntype Status = Ok(Q) | Bad\n"
                    "fn g[T](x:T)->usize requires match x { Ok(v) => v.tag<5, Err(e) => e<5 } = 1\n"
                    "fn h(r:Result[P,usize])->usize requires match r { Ok(v) => v.tag<4, Err(e) => e<4 } = g(r)\n",
                    "mark", "unsupported", "in this contract")

    def test_contract_operators(self):
        source = "fn @every(n:usize)->usize = n\nfn f(n:usize)->usize requires all(0,3,|i| i<n) = @every(n)\n"
        self.check(source, "each")
        for new in ("all", "byte", "concat", "decimal", "trunc_div", "trunc_rem"):
            self.refuse(source, new, "invalid_name", "already has a meaning in a contract")
        self.check("fn f(@n:usize)->usize = @n\n", "all")
        # An existing function called byte is not what a contract calls.
        self.check("fn @byte(n:usize)->usize = n\nfn f(n:usize)->usize requires byte(n)==\"a\" = @byte(n)\n", "octet")

    def test_output_streams_in_contracts(self):
        self.check("type Sink = @stdout | file\nfn pick(n:usize)->Sink !{} = if n==0 then @stdout else file\n"
                   "fn main()->Unit !{io}\n  ensures stdout==\"hi\\n\"\n= print_line(\"hi\")\n", "Console")
        source = "type Sink = @Console | File\nfn pick(s:Sink)->Sink ensures out==@Console = @Console\n"
        self.refuse(source, "stderr", "invalid_name", "already has a meaning in a contract")

    def test_stored_functions_behind_a_type_parameter(self):
        # Another branch reuses the name, so the compiler would not notice a missed call until something uses twice.
        lib = "pub type Kept = static fn(usize)->usize !{}\npub fn twice[F:Copy](step:F,first:Bool,n:usize)->Unit = {\n" \
              "  if first {\n    let @f=step\n    print_num(@f(@f(n)))\n  } else {\n    let f=n\n    print_num(f)\n  }\n}\n"
        self.check(lib, "run")
        pick = "type Kept = static fn(usize)->usize !{}\nfn half(n:usize)->usize !{} = n/2\nfn pick[T:Copy](p:Bool,@a b:T)->T = if p then @a else b\n"
        self.refuse(pick, "half", "name_conflict", "half already means the function at")
        self.refuse(pick, "rem", "invalid_name", "rem is built in")
        self.refuse(pick.replace("@", "").replace("fn half", "fn @half"), "a", "name_conflict")
        op = "type Op = static fn(usize)->usize !{}\n"
        self.refuse(op + "type R = {run:Op}\nfn later[T](x:T)->usize = {\n  let @g=x.run\n  @g(3)\n}\n", "widen", "invalid_name",
                    "cannot name a local that can hold a function")
        for new in ("Ok", "Err", "main"):
            self.refuse(op + "fn run[T](x:T,@h:Op)->usize = @h(1)\n", new, "invalid_name")
        self.refuse(op + "fn same(n:usize)->usize !{} = n\nfn f(n:usize)->usize ensures all(0,n,|i| i<n) = {\n  let @g:Op=same\n  @g(n) }\n",
                    "all", "invalid_name", "already has a meaning in a contract")
        self.refuse(op + "type Other = static fn(usize)->usize !{}\nfn same(n:usize)->usize !{} = n\nfn f(p:Bool)->usize = {\n"
                    "  if p { let g:Op=same\n    return g(3) }\n  let @h:Other=same\n  @h(3)\n}\n", "g", "name_conflict", "a proof might not tell them apart")

        # The type of a field of a T is unknown until something calls the function.
        run = op + "type R = {run:Op}\n"
        self.refuse(run + "fn half(n:usize)->usize !{} = n/2\nfn apply(o:Op,n:usize)->usize = o(n)\n"
                    "pub fn later[T](x:T)->usize = {\n  let @g=x.run\n  apply(@g,3)\n}\n", "half", "name_conflict", "half already means")
        self.refuse(run + "fn go[T:Copy](s:T,n:usize)->usize requires n<9 && all(0,n,|i| i<9) = {\n  let @g=s.run\n  @g(3)\n}\n",
                    "all", "invalid_name", "already has a meaning in a contract")
        self.refuse(run + "type Other = static fn(usize)->usize !{}\nfn same(n:usize)->usize !{} = n\nfn go[T:Copy](p:Bool,s:T)->usize = {\n"
                    "  if p { let h:Other=same\n    return h(3) }\n  let @g=s.run\n  @g(3)\n}\n", "h", "name_conflict",
                    "a proof might not tell them apart")
        self.check(run + "fn helper(n:usize)->usize = n\nfn go[T](s:T)->usize = {\n  let mut @i=0\n  @i=@i+helper(1)\n  @i\n}\n", "helper")

    def test_a_type_parameter_in_a_project_without_stored_functions(self):
        source = "fn helper(n:usize)->usize = n+1\npub fn first[T](@value other:T)->T = @value\nfn main()->Unit = print_num(first(helper(1),2))\n"
        self.check(source, "words")
        self.check(plain(source).replace("helper", "@helper"), "value")
        # The result of a built-in call is no function either, and a comment declares nothing.
        call = "fn size(s:Bytes)->usize = s.len\nfn first[T:Copy](x:T,s:Bytes)->T = {\n  let @c=widen(s[0])\n  print_num(@c+size(s))\n  x\n}\n"
        self.write({"other.slop": "// A static fn\nfn main()->Unit = ()\n"})
        self.check(call, "size")
        self.write({"other.slop": "type Op = static fn(usize)->usize !{}\nfn main()->Unit = ()\n"})
        self.check(call, "size")
        self.check(call, "all")
        self.refuse(call.replace("widen(s[0])", "x").replace("+size(s)", ""), "size", "name_conflict", "size already means the function")
        # Another program can pass one to this function.
        self.refuse({"main.slop": source, "other.slop": "type Op = static fn(usize)->usize !{}\nfn main()->Unit = ()\n"}, "words", "invalid_name",
                    "cannot name a parameter that can hold a function")

    def test_constructors_that_share_a_name_with_a_contract_operator(self):
        for name in ("byte", "concat", "decimal", "all"):
            with self.subTest(name=name):
                self.check(f"type Part = @{name}(usize) | rest\nfn f(n:usize)->Part ensures out==@{name}(n) = @{name}(n)\nfn main()->Unit = ()\n", "octet")
        self.check("type @byte = {n:usize}\nfn f(n:usize)->@byte ensures out==@byte(n) = @byte(n)\nfn main()->Unit = ()\n", "Octet")

    def test_locals_that_share_a_name_with_a_built_in_call(self):
        self.check("fn f(s:Bytes)->Result[usize,usize] = {\n  let @n=count_byte(s,65)\n  Ok(@n) }\n", "Ok")
        self.check("use std.stream.{collect}\nfn big(n:usize)->Bool = n>1\nfn f(in v:Vec[usize],s:Bytes)->usize = {\n"
                   "  let @filter=count_byte(s,65)\n  let w=v |> filter(big) |> collect\n  w.len+@filter }\n", "keep")

    def test_a_second_clash_behind_a_legal_one(self):
        self.refuse("type Op = fn(usize)->usize !{}\nfn ap(o:Op,n:usize)->usize !{} = o(n)\n"
                    "fn run[T](x:T,k:usize,m:usize)->usize = ap(|y| { let z=k\n  let @m=y*2\n  y+z },m)\n", "k", "name_conflict",
                    "k already means the parameter at")

    def test_programs_with_their_own_root(self):
        """Each file finds its imports from the nearest folder that works."""
        lib = "pub fn @total(n:usize)->usize = n\n"
        main = "use lib.{@total}\nfn main()->Unit = print_num(@total(1))\n"
        self.check({"app/lib.slop": lib, "app/main.slop": main, "all.slop": main.replace("lib.", "app.lib."),
                    "deep/er/tool.slop": main.replace("lib.", "app.lib.")}, "sum")
        # The same text in another folder means another module.
        result = self.check({"lib.slop": lib, "main.slop": main, "sub/lib.slop": plain(lib), "sub/main.slop": plain(main)}, "sum")
        self.assertEqual([(Path(row["file"]).parent.name, row["message"].endswith("they find another lib.slop")) for row in result["skipped"]],
                         [("sub", True)])
        # A type with other fields is no obstacle either.
        self.check({"lib.slop": "pub type Row = {@a:usize}\n", "main.slop": "use lib.{Row}\nfn main()->Unit = print_num(Row(1).@a)\n",
                    "sub/lib.slop": "pub type Row = {b:usize}\n", "sub/main.slop": "use lib.{Row}\nfn main()->Unit = print_num(Row(1).b)\n"}, "c")

    def test_a_chosen_root_comes_first(self):
        lib, main = "pub fn @total(n:usize)->usize = n\n", "use lib.{@total}\nfn main()->Unit = print_num(@total(1))\n"
        files = {"lib.slop": lib, "pkg/lib.slop": plain(lib), "pkg/one.slop": main, "pkg/two.slop": main}
        self.check(files, "sum", first="pkg/one.slop", name="total", root=str(self.work))
        files = {name: plain(text) for name, text in files.items()}
        self.check({**files, "pkg/lib.slop": lib}, "sum", root=str(self.work))
        self.check({**files, "pkg/lib.slop": lib, "pkg/one.slop": main, "pkg/two.slop": main}, "sum")

    def test_a_library_with_two_meanings(self):
        lib = "pub fn total(n:usize)->usize = n\n"
        files = {"lib.slop": lib, "sub/lib.slop": lib, "sub/mid.slop": "use lib.{total}\npub fn mid()->usize = total(1)\n",
                 "sub/main.slop": "use mid.{mid}\nfn main()->Unit = print_num(mid())\n",
                 "all.slop": "use sub.mid.{mid}\nfn main()->Unit = print_num(mid())\n"}
        for name in ("lib.slop", "sub/lib.slop"):
            for comment in ("", "// total\n"):
                with self.subTest(name=name, comment=comment):
                    error = self.refuse({**files, "all.slop": files["all.slop"] + comment}, "sum", "unsupported", first=name, name="total",
                                        message="one program and ")
                    self.assertEqual(error.module.label, "sub/mid.slop")
        # A field arrives the same way.
        row = {"lib.slop": "pub type Row = {n:usize}\n", "sub/mid.slop": "use lib.{Row}\npub fn mid()->usize = Row(1).n\n"}
        self.refuse({**files, **row, "sub/lib.slop": row["lib.slop"]}, "size", "unsupported", first="lib.slop", name="Row.n")
        # With one program, there is one meaning.
        (self.work / "all.slop").unlink()
        del files["all.slop"]
        files = {name: text.replace("total", "@total") if name in ("sub/lib.slop", "sub/mid.slop") else text for name, text in files.items()}
        self.check(files, "sum")

    def test_a_program_decides_where_the_imports_of_a_library_start(self):
        half = "pub fn half(n:usize)->usize = n/2\n"
        files = {"util.slop": half, "app/util.slop": half, "app/lib.slop": "use util.{half}\n// total\npub fn x()->usize = half(4)\n",
                 "lib2.slop": "pub fn @total(n:usize)->usize = n\n",
                 "tools/all.slop": "use lib2.{@total}\nuse app.lib.{x}\nfn main()->Unit = print_num(@total(x()))\n"}
        for options in ({}, {"root": str(self.work)}, {"first": "tools/all.slop", "name": "total"}):
            with self.subTest(options=options):
                self.check(files, "sum", **options)

        # That also holds when the rename starts from the library.
        lib = {"util.slop": "pub fn @half(n:usize)->usize = n/2\n", "app/util.slop": half,
               "app/lib.slop": "use util.{@half}\npub fn x()->usize = @half(4)\n",
               "tools/all.slop": "use app.lib.{x}\nfn main()->Unit = print_num(x())\n"}
        for first in ("app/lib.slop", "util.slop"):
            with self.subTest(first=first):
                self.check({**lib, "lib2.slop": ""}, "third", first=first, name="half")

    def test_types_can_show_where_imports_start(self):
        """The nearest file has the right name, but the program only compiles with the other one."""
        for lib, near, main, name in (
            ("pub fn @total(n:usize)->usize = n\n", "pub fn total(s:Bytes)->usize = s.len\n",
             "use lib.{@total}\nfn main()->Unit = print_num(@total(1))\n", "total"),
            ("pub type Row = {@a:usize}\n", "pub type Row = {b:usize}\n", "use lib.{Row}\nfn main()->Unit = print_num(Row(1).@a)\n", "Row.a"),
        ):
            files = {"lib.slop": lib, "sub/lib.slop": near, "sub/main.slop": main}
            for first in ("lib.slop", "sub/main.slop"):
                with self.subTest(name=name, first=first):
                    self.assertEqual(self.check(files, "sum", first=first, name=name)["skipped"], [])
        # A library that both kinds of program import has two meanings only if both compile.
        half = "pub fn half(n:usize)->usize = n/2\n"
        self.check({"lib.slop": "", "sub/lib.slop": "", "sub/main.slop": "", "util.slop": half, "app/util.slop": "pub fn half(s:Bytes)->usize = s.len\n",
                    "app/lib.slop": "use util.{half}\npub fn @x()->usize = half(4)\n",
                    "tools/all.slop": "use app.lib.{@x}\nfn main()->Unit = print_num(@x())\n"}, "y")

    def test_a_link_into_a_hidden_folder(self):
        self.write({".deps/vendor/mid.slop": "", ".deps/vendor/.old/mid.slop": "use lib.{go}\n"})
        (self.work / "vendor").symlink_to(".deps/vendor")
        (self.work / "loop").symlink_to(".")
        self.check({"lib.slop": "pub fn @go()->usize = 1\n", ".deps/vendor/mid.slop": "use lib.{@go}\npub fn mid()->usize = @go()\n",
                    "main.slop": "use vendor.mid.{mid}\nfn main()->Unit = print_num(mid())\n"}, "run")
        self.assertEqual((self.work / ".deps/vendor/.old/mid.slop").read_text(), "use lib.{go}\n")

    def test_imports_that_the_compiler_would_refuse(self):
        """They cannot be what a program means, so its imports start further up."""
        use = "use lib.{@total}\nfn main()->Unit = print_num(@total(1))\n"
        lib = "pub fn @total(n:usize)->usize = n\n"
        for near in ("pub fn total(n:usize)->usize = n*2\nfn main()->Unit = print_num(total(1))\n",
                     "fn total(n:usize)->usize = n*2\npub fn other()->usize = total(1)\n", "pub fn other()->usize = 1\n"):
            for first in ("lib.slop", "sub/tool.slop"):
                with self.subTest(near=near, first=first):
                    self.check({"lib.slop": lib, "sub/lib.slop": near, "sub/tool.slop": use}, "sum", first=first, name="total")
        # A link out of the folder is one more.
        (self.work / "sub/lib.slop").unlink()
        (self.work / "sub/lib.slop").symlink_to("../lib.slop")
        self.check({"lib.slop": lib, "sub/tool.slop": use}, "sum")
        # A file that is there but not finished could be the one.
        (self.work / "sub/lib.slop").unlink()
        broken = {"lib.slop": lib, "main.slop": use, "sub/lib.slop": "pub fn total(n:usize)->usize = n*\n", "sub/tool.slop": plain(use)}
        result = self.check(broken, "sum")
        self.assertEqual({Path(row["file"]).parent.name for row in result["skipped"]}, {"sub"})
        self.refuse(broken, "sum", "does_not_compile", "expected an expression here", first="sub/tool.slop", name="total")
        self.refuse({"lib.slop": plain(lib).replace("pub ", ""), "main.slop": plain(use), "sub/tool.slop": "", "sub/lib.slop": ""}, "sum",
                    "does_not_compile", "total is private in lib.slop", first="main.slop", name="main")

    def test_a_link_that_only_one_program_uses(self):
        self.write({"app/util.slop": ""})
        (self.work / "util.slop").symlink_to("app/util.slop")
        files = {"app/util.slop": "pub fn half(n:usize)->usize = n/2\n", "app/mid.slop": "use util.{half}\npub fn @total(n:usize)->usize = half(n)\n",
                 "app/main.slop": "use mid.{@total}\nfn main()->Unit = print_num(@total(1))\n",
                 "all.slop": "use app.mid.{@total}\nfn main()->Unit = print_num(@total(1))\n"}
        for first in ("app/main.slop", "app/mid.slop", "all.slop"):
            with self.subTest(first=first):
                self.check(files, "sum", first=first, name="total")

    def test_files_that_cannot_use_the_name(self):
        lib, main = "pub fn @go()->usize = 1\n", "use lib.{@go}\nfn main()->Unit = print_num(@go())\n"
        outside = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (outside / "user.slop").write_text(plain(main))
        (self.work / "user.slop").symlink_to(outside / "user.slop")
        os.mkfifo(self.work / "pipe.slop")
        result = self.check({"lib.slop": lib, "main.slop": main}, "run")
        self.assertEqual([Path(row["file"]).name for row in result["skipped"]], ["user.slop"])
        self.assertEqual((outside / "user.slop").read_text(), plain(main))

    def test_a_hidden_folder_that_holds_the_file(self):
        lib, main = "pub fn @go()->usize = 1\n", "use lib.{@go}\nfn main()->Unit = print_num(@go())\n"
        self.check({".scratch/lib.slop": lib, ".scratch/main.slop": main, ".other/main.slop": plain(main)}, "run")

    def test_drafts_and_the_file_they_mean(self):
        lib, main = "pub fn @go()->usize = 1\n", "use lib.{@go}\nfn main()->Unit = print_num(@go())\n"
        for name, text in (("draft.slop", "// use lib.{go}\nfn main()->Unit = print_line(\"use lib.{go}\"\n"),
                           ("sub/draft.slop", "use lib.{go}\nfn main()->Unit = print_num(go(\n")):
            with self.subTest(text=text):
                result = self.check({"lib.slop": lib, "main.slop": main, "sub/lib.slop": plain(lib), name: text}, "run")
                self.assertEqual([Path(row["file"]).name for row in result["skipped"]], ["draft.slop"])
                (self.work / name).unlink()
        self.refuse({"lib.slop": lib, "main.slop": main, "draft.slop": "use lib.{go\nfn main()->Unit = { print_num(go()) }\n"}, "run",
                    "does_not_compile", "fix this first")
        # Nothing else imports the file that the field comes through, and it need not be finished either.
        row = {"lib.slop": "pub type Row = {n:usize}\npub fn mk()->Row = Row(1)\n", "draft.slop": "use mid.{row}\nfn main()->Unit = print_num(row().n\n"}
        for mid in ("use lib.{Row,mk}\npub fn row()->Row = mk()\n", "use lib.{Row,mk}\npub fn row()->Row = mk(\n"):
            with self.subTest(mid=mid):
                self.refuse({**row, "mid.slop": mid, "main.slop": "fn main()->Unit = ()\n", "sub/draft.slop": ""}, "size", "does_not_compile",
                            "fix this first", first="lib.slop", name="Row.n")

    def test_a_field_through_another_file(self):
        files = {"lib.slop": "pub type Row = {@n:usize}\npub fn mk()->Row = Row(1)\n", "mid.slop": "use lib.{Row,mk}\npub fn row()->Row = mk()\n",
                 "main.slop": "use mid.{row}\nfn main()->Unit = print_num(row().@n)\n", "sub/mid.slop": "pub type Pow = {n:usize}\npub fn row()->Pow = Pow(1)\n",
                 "sub/main.slop": "use mid.{row}\nfn main()->Unit = print_num(row().n)\n"}
        result = self.check(files, "size")
        self.assertEqual([row["message"].rsplit(" ", 1)[1] for row in result["skipped"]], ["mid.slop"])
        # The record can be named without being imported.
        self.check(files, "size", first="main.slop", name="Row.n")

    def test_an_importer_that_is_not_finished(self):
        lib, main = "pub fn @go()->usize = 1\n", "use lib.{@go}\nfn main()->Unit = print_num(@go())\n"
        for name, text, message in (
            ("draft.slop", "use lib.{go}\nfn main()->Unit = print_num(go(\n", "fix this first: expected an expression here"),
            ("draft.slop", "use lib.{go}\nuse later.{half}\nfn main()->Unit = print_num(go()+half())\n", "fix this first: cannot find later"),
            ("draft.slop", "use lib.{go}\nuse lib.{gone}\nfn main()->Unit = print_num(go())\n", "gone is not declared in lib.slop"),
            ("draft.slop", "use lib.{go}\nfn main()->Unit = print_num(go()+nope)\n", "fix this first: unknown local"),
        ):
            with self.subTest(text=text):
                self.refuse({"lib.slop": lib, "main.slop": main, name: text}, "run", "does_not_compile" if "later" not in text
                            else "module_not_found", message)
        self.write({"real/lib.slop": ""})
        (self.work / "short.slop").symlink_to("real/lib.slop")
        self.refuse({"real/lib.slop": lib, "draft.slop": "use short.{go}\nfn main()->Unit = print_num(go(\n"}, "run", "does_not_compile")

    def test_drafts_that_only_parse(self):
        for draft in ("fn later(tag:Result)->usize = tag?\n", "fn g[T](v:Vec)->usize = 1\nfn u(tag:usize)->usize = g(\"a\")\n",
                      "fn later[T:Copy[tag]](x:T)->usize = 1\n"):
            with self.subTest(draft=draft):
                self.check({"main.slop": "type A = {@tag:usize}\nfn main()->Unit = print_num(A(1).@tag)\n", "draft.slop": draft}, "mark")

    def test_modules(self):
        files = {
            "main.slop": """use lib.shapes.{Shape,@area,
  // area comes from shapes
  unit}
use other.{helper}
fn area1(s:Shape)->usize = @area(s)+helper(1)
fn main()->Unit = print_num(area1(unit(2))+(unit(3) |> @area))
""",
            "lib/shapes.slop": "use lib.math.{square}\npub type Shape = {side:usize}\npub fn unit(n:usize)->Shape = Shape(n)\n"
                               "pub fn @area(s:Shape)->usize = square(s.side)\nfn helper()->usize = 1\n",
            "lib/math.slop": "use lib.shapes.{@area,Shape}\npub fn square(n:usize)->usize = n*n\npub fn twice(s:Shape)->usize = 2*@area(s)\n",
            "other.slop": "pub fn helper(n:usize)->usize = area(n)\nfn area(n:usize)->usize = n\n",
            "tools/report.slop": "use lib.shapes.{@area,unit}\nfn main()->Unit = print_num(@area(unit(1)))\n",
            "unrelated.slop": "fn area()->usize = 1\nfn main()->Unit = print_num(area())\n",
        }
        result = self.check(files, "extent")
        self.assertEqual({Path(row["file"]).name for row in result["edits"]}, {"main.slop", "shapes.slop", "math.slop", "report.slop"})
        self.assertEqual([(row["line"], row["column"]) for row in result["mentions"]], [(2, 6)])

    def test_collisions_in_an_importing_module(self):
        lib = "pub fn @go(n:usize)->usize = n\npub type Kind = Red | Blue\n"
        cases = {
            "fn stop()->Unit = ()": "stop already means the function at",
            "type stop = {x:usize}": "stop already means the record at",
            "type K = stop | Other": "stop already means the variant at",
        }
        for line, message in cases.items():
            with self.subTest(line=line):
                self.refuse({"lib.slop": lib, "main.slop": f"use lib.{{@go}}\n{line}\nfn main()->Unit = print_num(@go(1))\n"},
                            "stop", "name_conflict", message)
        # A local of that name is only a problem where the function is a value.
        self.check({"lib.slop": lib, "main.slop": "use lib.{@go}\nfn main()->Unit = { let stop=1\n  print_num(@go(stop)) }\n"}, "stop")
        op = "type Op = fn(usize)->usize !{io}\nfn ap(o:Op,n:usize)->usize = o(n)\n"
        self.refuse({"lib.slop": lib, "main.slop": f"use lib.{{@go}}\n{op}fn main()->Unit = {{ let stop=1\n  print_num(ap(@go,stop)) }}\n"},
                    "stop", "name_conflict", "stop would mean the local at")
        # Importing a union brings in its variants.
        self.refuse({"lib.slop": "pub type Kind = @Red | Blue\n", "main.slop": "use lib.{Kind}\nfn Green()->Unit = ()\nfn main()->Unit = ()\n"},
                    "Green", "name_conflict", "Kind brings in Green")

    def test_a_variant_or_field_reaches_files_that_never_name_it(self):
        self.check({"lib.slop": "pub type Kind = @Red | Blue\npub type Row = {kind:Kind,n:usize}\npub fn row()->Row = Row(@Red,1)\n",
                    "main.slop": "use lib.{Kind,row}\nfn main()->Unit = match row().kind { @Red => (), Blue => print_num(row().n) }\n"}, "Crimson")
        self.check({"lib.slop": "pub type Row = {@n:usize}\npub fn row()->Row = Row(1)\n",
                    "main.slop": "use lib.{row}\nfn main()->Unit = { let n=2\n  print_num(row().@n+n) }\n"}, "size")

    def test_files_reached_through_a_link(self):
        self.write({"real/lib.slop": ""})
        (self.work / "short.slop").symlink_to("real/lib.slop")
        self.check({"real/lib.slop": "pub fn @go()->usize = 1\n",
                    "main.slop": "use short.{@go}\nfn main()->Unit = print_num(@go())\n",
                    "second.slop": "use real.lib.{@go}\nfn main()->Unit = print_num(@go())\n"}, "run")
        self.assertTrue((self.work / "short.slop").is_symlink())

    def test_names_that_are_refused(self):
        source = "fn @helper(n:usize)->usize = n\nfn main()->Unit = print_num(@helper(1))\n"
        for new, message in (("1x", "not a Slop name"), ("a-b", "not a Slop name"), ("", "not a Slop name"), ("é", "not a Slop name"),
                             ("x\n", "not a Slop name"), ("helper", "already called helper"), ("match", "reserved keyword"),
                             ("contains", "contains is built in"), ("sum_files", "built-in parallel operation"), ("u8", "u8 is a built-in type"),
                             ("Buffer", "Buffer is built in"),
                             ("main", "a program starts at main")):
            with self.subTest(new=new):
                self.refuse(source, new, "invalid_name", message)
        self.check(source, "probe")
        self.refuse("fn @main()->Unit = ()\n", "start", "invalid_name", "a program starts at main")
        self.refuse("fn f(@n:usize)->usize = @n\n", "while", "invalid_name", "reserved keyword")
        self.check("fn f(@n:usize)->usize = @n\n", "usize")
        self.refuse("use std.option.{@unwrap_or}\nfn main()->Unit = ()\n", "x", "not_editable", "standard library")
        self.refuse(source, "x", "unknown_name", "is built in", name="print_num")
        self.refuse(source, "x", "unknown_name", "cannot find missing", name="missing")
        self.refuse(source, "x", "unknown_name", "there is no helper at", name="helper", at="1:1")
        self.refuse("fn @f(x:usize)->usize = x\nfn g(x:usize)->usize = x\n", "y", "unknown_name", "this x does not belong to f", name="f.x", at="2:6")
        self.refuse({"main.slop": "use lib.{f}\nfn main()->Unit = f()\n", "lib.slop": "pub fn f()->Unit = ()\n"}, "x", "unknown_name",
                    "part of a file's name", name="lib")
        self.refuse("fn main()->Unit = print_num(other(1))\n", "x", "unknown_name", "nothing in this program declares other", name="other")
        built = "use std.option.{unwrap_or}\nfn f(n:usize)->Result[usize,usize] !{} = if n<usize.max then Ok(n) else Err(1)\n" \
                "fn g(mut v:Vec[usize],n:usize)->Unit !{memory} = v.push(n)\nfn main()->Unit = { let s=arg(0)\n  print_num(s.len) }\n"
        built += "fn first[T:Copy](x:T,in v:Vec[usize])->T = { let w=v |> filter(|n| n>1) |> collect\n  x }\n"
        built = "use std.stream.{collect}\n" + built
        for name in ("Ok", "Err", "Result", "len", "push", "max", "memory", "Copy", "filter"):
            with self.subTest(name=name):
                self.refuse(built, "x", "unknown_name", f"{name} is built in", name=name)

    def test_names_with_hidden_readers(self):
        marker = "is special to +?"
        self.refuse("type @Overflow = Overflow\nfn f(a:usize)->Result[usize,@Overflow] = a +? 1\n", "Over", "unsupported", marker)
        self.refuse("type Overflow = @Overflow\nfn f(a:usize)->Overflow = @Overflow\n", "Over", "unsupported", marker)
        # Half a marker is an ordinary type, until a rename completes it.
        half = "type @Fault = Overflow\nfn f(n:usize)->@Fault ensures out==Overflow = Overflow\n"
        self.check(half, "Late")
        self.refuse(half, "Overflow", "unsupported", marker)
        self.refuse("type Overflow = @Late\nfn f(n:usize)->Overflow ensures out==@Late = @Late\n", "Overflow", "unsupported", marker)
        self.check("type Overflow = @Late | Never\nfn f(n:usize)->Overflow ensures out==@Late = @Late\n", "Overflow")
        self.check("type @Overflow = {n:usize}\nfn f(o:@Overflow)->usize = o.n\n", "Over")
        self.refuse("use std.stream.{collect}\nfn @keep(n:usize)->Bool = n>1\nfn f(in v:Vec[usize])->usize = {\n"
                    "  let w=v |> filter(@keep) |> collect\n  w.len }\n", "filter", "name_conflict", "this filter would mean")

    def test_strings_and_comments_stay(self):
        source = '// size one\nfn @size(n:usize)->usize = n // size\n// size two\nfn main()->Unit = {\n  print_line("size // size")\n  print_num(@size(1))\n}\n'
        result = self.check(source, "count")
        self.assertEqual([row["line"] for row in result["mentions"]], [1, 2, 3, 5, 5])
        # An escape in a string is not a name, and a name can follow one.
        result = self.check('fn @n()->Unit = print_bytes("\\n\\nn: \\\\n \\"n")\nfn main()->Unit = @n()\n', "count")
        self.assertEqual([row["column"] for row in result["mentions"]], [33, 38, 42])
        # A comment about another function's local is not worth a mention.
        result = self.check("// n is one\nfn g(n:usize)->usize = n\n// n is two\nfn f(@n:usize)->usize = @n // n\n", "m")
        self.assertEqual([row["line"] for row in result["mentions"]], [3])
        # Neither is a keyword that is only one in some places.
        result = self.check("fn f(@scratch:usize)->usize = {\n  let mut t=0\n  scratch { t=1 }\n  t+@scratch\n}\n", "hidden")
        self.assertEqual(result["mentions"], [])

    def test_programs_that_do_not_compile(self):
        error = self.refuse("fn @f()->usize = 1\nfn main()->Unit = print_num(missing(1))\n", "g", "does_not_compile", "fix this first")
        self.assertEqual(error.module.position(error.start), (2, 29))
        self.refuse("fn @f()->usize = (\n", "g", "does_not_compile", "expected")
        self.refuse({"main.slop": "use lib.{f}\nfn @g()->Unit = ()\n"}, "h", "module_not_found", "cannot find lib")
        # The place is the compiler's own, even where no name starts.
        error = self.refuse("fn @f(b:Bool)->usize = 1\nfn main()->Unit = {\n  print_num(f(1+2))\n}\n", "g", "does_not_compile", "type mismatch")
        self.assertEqual(error.module.position(error.start), (3, 15))
        # An error can be in the standard library.
        error = self.refuse("use std.iter.{collect}\nuse std.option.{Option}\nfn @k(in x:Vec[Vec[usize]])->usize = collect(x,|r| Some(1)).len\n"
                            "fn main()->Unit = ()\n", "zed", "does_not_compile", "fix this first")
        self.assertEqual(Path(error.module.path).name, "iter.slop")
        self.refuse("fn f(@total:usize)->usize = " + "+".join(["@total"] * 1000) + "\nfn main()->Unit = print_num(f(1))\n", "sum",
                    "does_not_compile", "nested too deeply")
        # A broken file that merely shares the word does not get in the way.
        result = self.check({"main.slop": "use lib.{@go}\nfn main()->Unit = print_num(@go())\n", "lib.slop": "pub fn @go()->usize = 1\n",
                             "draft.slop": "fn go( lib\n"}, "run")
        self.assertEqual([Path(row["file"]).name for row in result["skipped"]], ["draft.slop"])

    def test_every_name_in_the_repository_resolves(self):
        """The resolver visits each name once and never sees two meanings where the compiler sees one."""
        trees, seen = {}, set()
        for folder, inner, names in os.walk(ROOT):
            inner[:] = sorted(name for name in inner if not name.startswith(".") and name != "build")
            for path in (os.path.join(folder, name) for name in sorted(names) if name.endswith(".slop")):
                for root in (ROOT, folder):
                    program = Program(COMPILER, os.path.realpath(ROOT), str(COMPILER.parents[1] / "std"), trees=trees)
                    try:
                        program.load(os.path.realpath(path), os.path.realpath(root))
                    except Problem:
                        continue
                    break
                else:
                    continue
                if program.modules.keys() <= seen:
                    continue
                program.resolve()
                for module in program.modules.values():
                    if module.path not in seen:
                        seen.add(module.path)
                        self.assertNotIn(None, module.table, module.label)
                        self.assertEqual(module.clashes, {}, module.label)
        self.assertGreater(len(seen), 300)


class CommandTests(unittest.TestCase):
    MAIN = "use lib.{total}\n// total\nfn main()->Unit = print_num(total(1))\n"
    LIB = "pub fn total(n:usize)->usize = n\n"

    def setUp(self):
        # The commands run in another folder, where a relative path to the compiler means nothing.
        self.enterContext(patch.dict(os.environ, SLOPC=str(COMPILER)))
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="slop rename "))).resolve()
        (self.work / "main.slop").write_text(self.MAIN)
        (self.work / "lib.slop").write_text(self.LIB)

    def run_rename(self, *args, status=0, **options):
        result = subprocess.run([ROOT / "slop", "rename", *args], cwd=self.work, capture_output=True, text=True, timeout=60,
                                env={**os.environ, "PYTHON": sys.executable, **options.pop("env", {})}, **options)
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        return result

    def files(self):
        return {path.name: path.read_text() for path in self.work.iterdir()}

    def test_write_preview_and_json(self):
        before = self.files()
        result = self.run_rename("total", "sum", "--file", "main.slop", "--preview")
        self.assertEqual(self.files(), before)
        self.assertIn("-use lib.{total}\n+use lib.{sum}\n", result.stdout)
        self.assertIn("+pub fn sum(n:usize)->usize = n\n", result.stdout)
        self.assertEqual(result.stderr, "main.slop:2:4: left total in a comment or string\n")
        view = json.loads(self.run_rename("total", "sum", "--file", "main.slop", "--preview", "--json").stdout)
        self.assertEqual((view["version"], view["symbol"], view["kind"], view["to"], view["applied"]),
                         (1, "lib.slop.total", "function", "sum", False))
        self.assertEqual(self.files(), before)
        edited = {Path(name): text.encode() for name, text in before.items()}
        for row in reversed(view["edits"]):
            name = Path(Path(row["file"]).name)
            self.assertEqual(edited[name][row["start"]:row["end"]], b"total")
            edited[name] = edited[name][:row["start"]] + row["text"].encode() + edited[name][row["end"]:]
        result = self.run_rename("total", "sum", "--file", "main.slop", "--against", view["revision"])
        self.assertEqual(result.stdout, "Renamed function lib.slop.total to sum\nmain.slop: 2 places\nlib.slop: 1 place\n")
        self.assertEqual({Path(name): text.encode() for name, text in self.files().items()}, edited)

    def test_revisions(self):
        def preview():
            return json.loads(self.run_rename("total", "sum", "--file", "main.slop", "--preview", "--json").stdout)["revision"]
        first = preview()
        self.assertEqual(first, preview())
        for name, text in (("lib.slop", self.LIB + "// more\n"), ("main.slop", self.MAIN + "\n"),
                           ("late.slop", "use lib.{total}\nfn main()->Unit = print_num(total(2))\n")):
            with self.subTest(name=name):
                old = (self.work / name).read_text() if (self.work / name).exists() else None
                (self.work / name).write_text(text)
                before = self.files()
                result = self.run_rename("total", "sum", "--file", "main.slop", "--against", first, "--json", status=1)
                self.assertEqual((result.stdout, json.loads(result.stderr)["code"]), ("", "stale_context"))
                self.assertEqual(self.files(), before)
                (self.work / name).unlink() if old is None else (self.work / name).write_text(old)
        # It does not depend on the folder that the command runs in.
        (self.work / "draft.slop").write_text("fn total( oops\n")
        second = preview()
        os.mkdir(self.work / "below")
        result = subprocess.run([ROOT / "slop", "rename", "total", "sum", "--file", "../main.slop", "--preview", "--json"], cwd=self.work / "below",
                                env={**os.environ, "PYTHON": sys.executable}, capture_output=True, timeout=60)
        self.assertEqual(json.loads(result.stdout)["revision"], second)
        os.rmdir(self.work / "below")
        (self.work / "draft.slop").unlink()
        # The revision belongs to one name and one replacement.
        self.run_rename("total", "add", "--file", "main.slop", "--against", first, status=1)
        self.run_rename("total", "sum", "--file", "main.slop", "--against", first)

    def test_errors(self):
        self.assertRegex(self.run_rename("main", "x", "--file", "main.slop", status=1).stderr, "^slop rename: cannot rename main")
        result = self.run_rename("total", "main", "--file", "main.slop", "--json", status=1)
        self.assertEqual((json.loads(result.stderr)["category"], json.loads(result.stderr)["code"]), ("rename", "invalid_name"))
        (self.work / "main.slop").write_text(self.MAIN + "fn sum()->Unit = ()\n")
        result = self.run_rename("total", "sum", "--file", "main.slop", status=1)
        self.assertEqual(result.stderr, "main.slop:1:10: sum already means the function at main.slop:4:4\n")
        row = json.loads(self.run_rename("total", "sum", "--file", "main.slop", "--json", status=1).stderr)
        self.assertEqual((row["line"], row["column"], row["start"], row["end"]), (1, 10, 9, 14))
        for args in ((), ("total",), ("total", "sum"), ("total", "sum", "--file", "missing.slop"),
                     ("total", "sum", "--file", "main.slop", "--at", "nowhere"), ("a.b.c", "sum", "--file", "main.slop")):
            with self.subTest(args=args):
                self.assertEqual(self.run_rename(*args, status=2).stdout, "")
        for option in ("--root", "--std-root"):
            for path in ("lib.slop", "missing", ""):
                result = self.run_rename("total", "sum", "--file", "main.slop", option, path, status=2)
                self.assertIn(f"{option} needs a folder", result.stderr)
        self.assertIn(". is not a file", self.run_rename("total", "sum", "--file", ".", status=2).stderr)
        (self.work / "main.slop").write_text("use std.nope.{x}\nfn main()->Unit = x()\n")
        self.assertIn("cannot find std.nope. Check --std-root", self.run_rename("x", "y", "--file", "main.slop", status=1).stderr)
        self.assertIn("Run make check", self.run_rename("a", "b", "--file", "main.slop", status=2, env={"SLOPC": "/missing"}).stderr)

    def test_choices(self):
        (self.work / "main.slop").write_text("fn f(x:usize)->usize = x\nfn main()->Unit = { let x=1\n print_num(f(x)) }\n")
        result = self.run_rename("x", "y", "--file", "main.slop", status=1)
        self.assertEqual(result.stderr, "slop rename: x has 2 meanings here. Choose one\n"
                         "  --at 1:6\tparameter main.slop.f.x\n  --at 2:25\tlocal main.slop.main.x\n")
        self.run_rename("x", "y", "--file", "main.slop", "--at", "3:14")
        self.assertEqual((self.work / "main.slop").read_text(), "fn f(x:usize)->usize = x\nfn main()->Unit = { let y=1\n print_num(f(y)) }\n")
        self.run_rename("f.x", "z", "--file", "main.slop")
        self.assertIn("fn f(z:usize)->usize = z\n", (self.work / "main.slop").read_text())

    def test_a_choice_in_another_file(self):
        (self.work / "lib.slop").write_text("pub fn total(n:usize)->usize = {\n  if n==0 { let x=1\n    print_num(x) }\n  let x=2\n  x\n}\n")
        result = self.run_rename("total.x", "y", "--file", "main.slop", status=1)
        self.assertIn("  --at 2:17 --file lib.slop\tlocal lib.slop.total.x\n", result.stderr)
        self.run_rename("total.x", "y", "--file", "lib.slop", "--at", "2:17")
        self.assertIn("{ let y=1\n    print_num(y) }\n  let x=2\n  x\n", (self.work / "lib.slop").read_text())

        # A path can hold a space.
        (self.work / "a b").mkdir()
        (self.work / "lib.slop").rename(self.work / "a b/lib.slop")
        (self.work / "a b/lib.slop").write_text("use deep.{one}\npub fn total(n:usize)->usize = {\n  if n==0 { let x=1\n    print_num(x) }\n"
                                                "  let x=one()\n  x\n}\n")
        (self.work / "a b/deep.slop").write_text("pub fn one()->usize = 1\n")
        (self.work / "a b/main.slop").write_text(self.MAIN)
        result = self.run_rename("total.x", "y", "--file", "a b/main.slop", status=1)
        self.assertIn("  --at 3:17 --file 'a b/lib.slop'\tlocal lib.slop.total.x\n", result.stderr)

    def test_a_choice_outside_a_repository_prints_the_folder(self):
        (self.work / "lib").mkdir()
        (self.work / "lib/a.slop").write_text("pub fn total(n:usize)->usize = {\n  if n==0 { let x=1\n    print_num(x) }\n  let x=2\n  x\n}\n")
        (self.work / "main.slop").write_text(self.MAIN.replace("lib.", "lib.a."))
        result = self.run_rename("total.x", "y", "--file", "main.slop", status=1)
        self.assertIn("  --at 2:17 --file lib/a.slop --root .\tlocal lib/a.slop.total.x\n", result.stderr)
        row = json.loads(self.run_rename("total.x", "y", "--file", "main.slop", "--json", status=1).stderr)
        self.assertEqual((row["root"], len(row["choices"])), (str(self.work), 2))
        self.run_rename("total.x", "y", "--file", "lib/a.slop", "--at", "2:17", "--root", ".")

    def test_the_repository_is_searched_by_default(self):
        (self.work / "apps").mkdir()
        (self.work / "lib.slop").rename(self.work / "apps/lib.slop")
        (self.work / "main.slop").write_text(self.MAIN.replace("lib.", "apps.lib."))
        # Outside a repository the search stops at the file's own folder.
        self.assertNotIn("main.slop", self.run_rename("total", "sum", "--file", "apps/lib.slop", "--preview").stdout)
        (self.work / ".git").mkdir()
        self.run_rename("total", "sum", "--file", "apps/lib.slop")
        self.assertIn("use apps.lib.{sum}\n", (self.work / "main.slop").read_text())

    def test_temporary_copies_are_not_part_of_the_project(self):
        (self.work / "tmp").mkdir()
        self.run_rename("total", "sum", "--file", "main.slop", env={"TMPDIR": str(self.work / "tmp")})
        self.assertEqual(list((self.work / "tmp").iterdir()), [])

    def test_a_syntax_error_in_an_import(self):
        (self.work / "lib.slop").write_text("pub fn total(n:usize)->usize = 1 +\n")
        below = self.work / "below"
        below.mkdir()
        args = ("total", "sum", "--file", str(self.work / "main.slop"))
        self.assertEqual(self.run_rename(*args, status=1).stderr, "lib.slop:2:1: expected an expression here, found the end of the file\n")
        row = json.loads(self.run_rename(*args, "--json", status=1).stderr)
        self.assertEqual(row, {"category": "rename", "code": "does_not_compile", "message": "expected an expression here, found the end of the file",
                               "file": str(self.work / "lib.slop"), "line": 2, "column": 1, "start": 35, "end": 35})

    def test_against_covers_files_that_are_left_out(self):
        first = json.loads(self.run_rename("total", "sum", "--file", "main.slop", "--preview", "--json").stdout)["revision"]
        (self.work / "draft.slop").write_text("fn total( oops\n")
        self.run_rename("total", "sum", "--file", "main.slop", "--against", first, status=1)
        for wrong in ("", "nonsense"):
            self.assertIn("Preview the rename again", self.run_rename("total", "sum", "--file", "main.slop", "--against", wrong, status=1).stderr)

    def test_the_standard_library_of_another_checkout(self):
        result = self.run_rename("unwrap_or", "value_or", "--file", str(ROOT / "std/option.slop"), "--preview", status=1)
        self.assertIn("belongs to the standard library", result.stderr)
        for folder in ("std", "compiler"):
            (self.work / folder).mkdir()
        shutil.copy(ROOT / "std/core.slop", self.work / "std")
        for folder, reason in (("std", "belongs to the standard library"), ("compiler", "is built into one unit")):
            (self.work / folder / "part.slop").write_text(self.LIB)
            self.assertIn(reason, self.run_rename("total", "sum", "--file", f"{folder}/part.slop", status=1).stderr)

    def test_output_that_cannot_be_written(self):
        command = [ROOT / "slop", "rename", "total", "sum", "--file", "main.slop"]
        env = {**os.environ, "PYTHON": sys.executable}
        before = self.files()
        result = subprocess.run(["sh", "-c", 'exec "$@" >&-', "sh", *command], cwd=self.work, env=env, stderr=subprocess.PIPE, timeout=60)
        self.assertEqual((result.returncode, self.files()), (2, before))
        if not os.path.exists("/dev/full"):
            return
        # Without standard error, the exit status still tells.
        result = subprocess.run(["sh", "-c", 'exec "$@" 2>&- >/dev/full', "sh", *command, "--preview"], cwd=self.work, env=env, timeout=60)
        self.assertEqual((result.returncode, self.files()), (2, before))
        with open("/dev/full", "w") as full:
            result = subprocess.run(command, cwd=self.work, env=env, stdout=full, stderr=subprocess.PIPE, text=True, timeout=60)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stderr, "slop rename: the files were renamed, but the report could not be written: No space left on device\n")
        self.assertIn("pub fn sum(", self.files()["lib.slop"])
        (self.work / "lib.slop").write_text(self.LIB)
        (self.work / "main.slop").write_text(self.MAIN)
        with open("/dev/full", "w") as full:
            result = subprocess.run(command, cwd=self.work, env=env, stdout=subprocess.PIPE, stderr=full, text=True, timeout=60)
            self.assertEqual((result.returncode, result.stdout[:7]), (2, "Renamed"))
            self.assertEqual(subprocess.run(command, cwd=self.work, env=env, stderr=full, timeout=60).returncode, 1)
        # A reader that has gone away gives the same status on either stream.
        for stream in ("stdout", "stderr"):
            (self.work / "lib.slop").write_text(self.LIB)
            (self.work / "main.slop").write_text(self.MAIN)
            read, broken = os.pipe()
            os.close(read)
            result = subprocess.run(command, cwd=self.work, env=env, **{"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, stream: broken},
                                    timeout=60)
            os.close(broken)
            self.assertEqual(result.returncode, 141)

    @unittest.skipIf(sys.platform == "darwin", "requires non-UTF-8 filenames")
    def test_a_name_that_is_not_text(self):
        name = os.fsencode(self.work) + b"/caf\xe9.slop"
        Path(os.fsdecode(name)).write_text("fn total()->usize = 1\n")
        self.run_rename("total", "sum", "--file", os.fsdecode(name), errors="surrogateescape")
        self.assertEqual(Path(os.fsdecode(name)).read_text(), "fn sum()->usize = 1\n")

    @unittest.skipIf(os.geteuid() == 0, "root can read any file")
    def test_files_that_cannot_be_read(self):
        (self.work / "shut").mkdir()
        (self.work / "other.slop").write_text("use lib.{total}\n")
        os.chmod(self.work / "other.slop", 0)
        os.chmod(self.work / "shut", 0)
        try:
            result = self.run_rename("total", "sum", "--file", "main.slop")
        finally:
            os.chmod(self.work / "shut", 0o700)
        self.assertIn("other.slop: skipped. Permission denied\n", result.stderr)
        self.assertIn("shut: skipped. Permission denied\n", result.stderr)

    def test_a_stopped_run_changes_every_file_or_none(self):
        names = [f"part{index}" for index in range(30)]
        copies = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            with self.subTest(number=number):
                (self.work / "lib.slop").write_text(self.LIB)
                (self.work / "main.slop").write_text("".join(f"use {name}.{{{name}}}\n" for name in names) + self.MAIN)
                for name in names:
                    (self.work / f"{name}.slop").write_text(f"use lib.{{total}}\npub fn {name}()->usize = total(1)\n")
                process = subprocess.Popen([sys.executable, ROOT / "tools/rename.py", "total", "sum", "--file", "main.slop"], cwd=self.work,
                                           env={**os.environ, "TMPDIR": str(copies)}, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                while "{total}" in (self.work / "main.slop").read_text() and process.poll() is None:
                    pass
                process.send_signal(number)
                process.communicate(timeout=60)
                changed = ["sum" in text for text in self.files().values()]
                self.assertEqual(len(changed), 32)
                self.assertEqual(set(changed), {True})
                self.assertEqual(list(copies.iterdir()), [])

    def test_a_request_to_stop_before_the_swap(self):
        """It waits until every staged file is gone again."""
        real, before = rename.mentions, self.files()

        def stop(*args):
            os.kill(os.getpid(), signal.SIGINT)
            return real(*args)
        args = SimpleNamespace(name="total", new="sum", file=str(self.work / "main.slop"), at=None, root=None, std_root=None, preview=False,
                               against=None)
        write = rename.write

        def late(*args):
            with patch("rename.mentions", stop):
                write(*args)
        with patch("rename.write", late), self.assertRaises(KeyboardInterrupt), rename.workspace() as folder:
            rename.rename(args, folder)
        self.assertEqual(self.files(), before)
        self.assertFalse(os.path.exists(folder))
        # The same request while the folder for the copies is being made.
        made, make = [], tempfile.mkdtemp

        def interrupted(**options):
            made.append(make(**options))
            os.kill(os.getpid(), signal.SIGINT)
            return made[0]
        with patch("tempfile.mkdtemp", interrupted), self.assertRaises(KeyboardInterrupt), rename.workspace():
            self.fail("the request came first")
        self.assertFalse(os.path.exists(made[0]))
        # One that is ignored changes nothing.
        old = signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            with patch("rename.write", late), rename.workspace() as folder:
                rename.rename(args, folder)
        finally:
            signal.signal(signal.SIGINT, old)
        self.assertEqual(self.files()["lib.slop"], "pub fn sum(n:usize)->usize = n\n")

    def test_a_failed_swap_is_undone(self):
        paths = [str(self.work / name) for name in ("main.slop", "lib.slop", "more.slop")]
        real = os.replace
        for broken, message in (({3}, "cannot replace"), ({3, 4}, "Could not put back the old text of")):
            with self.subTest(broken=broken):
                for path in paths:
                    Path(path).write_text("old")
                staged, kept = ({path: rename.stage(path, text, ".slop-rename-") for path in paths} for text in (b"new", b"old"))
                calls = []

                def fail(source, target):
                    calls.append(target)
                    if len(calls) in broken:
                        raise OSError(5, "Input/output error")
                    real(source, target)
                with patch("os.replace", fail), self.assertRaises(Problem) as caught:
                    rename.swap(staged, kept, dict.fromkeys(paths, b"old"), dict.fromkeys(paths, b"new"))
                self.assertIn(message, str(caught.exception))
                left = [Path(path).read_text() for path in paths]
                self.assertEqual(left, ["old"] * 3 if len(broken) == 1 else ["new", "old", "old"])

    def test_a_change_right_before_the_swap(self):
        paths = [str(self.work / name) for name in ("main.slop", "lib.slop")]
        for path in paths:
            Path(path).write_text("old")
        staged, kept = ({path: rename.stage(path, text, ".slop-rename-") for path in paths} for text in (b"new", b"old"))
        Path(paths[1]).write_text("theirs")
        with self.assertRaises(Problem) as caught:
            rename.swap(staged, kept, dict.fromkeys(paths, b"old"), dict.fromkeys(paths, b"new"))
        self.assertEqual((caught.exception.code, [Path(path).read_text() for path in paths]), ("stale_context", ["old", "theirs"]))
        self.assertIn("it has just changed", str(caught.exception))

    def test_a_change_during_rollback(self):
        paths = [str(self.work / name) for name in ("main.slop", "lib.slop")]
        for path in paths:
            Path(path).write_text("old")
        staged, kept = ({path: rename.stage(path, text, ".slop-rename-") for path in paths} for text in (b"new", b"old"))

        def fail(source, target, real=os.replace):
            if target == paths[1]:
                Path(paths[0]).write_text("theirs")
                raise OSError(5, "Input/output error")
            real(source, target)
        with patch("os.replace", fail), self.assertRaises(Problem) as caught:
            rename.swap(staged, kept, dict.fromkeys(paths, b"old"), dict.fromkeys(paths, b"new"))
        self.assertIn("Could not put back the old text", str(caught.exception))
        self.assertEqual([Path(path).read_text() for path in paths], ["theirs", "old"])

    def test_files_keep_their_mode_and_nothing_is_left_behind(self):
        os.chmod(self.work / "lib.slop", 0o640)
        self.run_rename("total", "sum", "--file", "main.slop")
        self.assertEqual(stat.S_IMODE((self.work / "lib.slop").stat().st_mode), 0o640)
        self.assertEqual(sorted(self.files()), ["lib.slop", "main.slop"])

    @unittest.skipIf(os.geteuid() == 0, "root can write to any file")
    def test_all_files_or_none(self):
        os.chmod(self.work / "lib.slop", 0o440)
        before = self.files()
        result = self.run_rename("total", "sum", "--file", "main.slop", status=1)
        self.assertEqual(result.stderr, "slop rename: lib.slop: the file is read-only\n")
        self.assertEqual(self.files(), before)
        os.chmod(self.work / "lib.slop", 0o640)
        os.chmod(self.work, 0o500)
        try:
            result = self.run_rename("total", "sum", "--file", "main.slop", status=1)
        finally:
            os.chmod(self.work, 0o700)
        self.assertEqual(result.stderr, "slop rename: cannot write a file beside main.slop: Permission denied\n")
        self.assertEqual(self.files(), before)


if __name__ == "__main__":
    unittest.main()
