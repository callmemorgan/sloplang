"""Names of a program's own that also mean something to the compiler."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent.parent
SLOPC = os.environ.get("SLOPC", ROOT / "build/slopc")
MAIN = "\nfn main()->Unit = ()\n"


class ProgramTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def compile(self, source, status=0, **files):
        for name, text in {"main": source, **files}.items():
            (self.root / f"{name}.slop").write_text(text)
        result = subprocess.run([SLOPC, "--no-verify", "--json", "--std-root", ROOT / "std", "--file",
                                 self.root / "main.slop"], capture_output=True, timeout=30)
        self.assertEqual(result.returncode, status, result.stderr)
        return result.stdout if status == 0 else json.loads(result.stderr)

    def refuse(self, marked, message, code="unclear_name", **files):
        """The marks « and » surround the place that the message points to."""
        before, site, after = (part for piece in marked.split("«") for part in piece.split("»"))
        issue = self.compile(before + site + after, 1, **files)
        self.assertEqual((issue["code"], issue["start"], issue["end"]),
                         (code, len(before.encode()), len((before + site).encode())), issue)
        self.assertIn(message, issue["message"])

    def run_program(self, source, **files):
        code = self.compile(source, **files)
        binary = self.root / "program"
        subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-I", ROOT / "bootstrap", "-pthread", "-x", "c", "-",
                        "-lm", "-o", binary], input=code, check=True, timeout=60)
        return subprocess.run([binary], capture_output=True, check=True, timeout=10).stdout.decode()


class BuiltInNameTests(ProgramTests):
    """A file can reuse the names of built-in handles and functions."""

    def test_types_functions_and_cases(self):
        self.assertEqual(self.run_program("""use kinds.{Buffer,Mark,unpack}
type Parser = {src:Bytes,at:usize}
type Compiler = {p:Parser}
type Words = One(Bytes) | Many(usize)
type Input[T] = {value:T}
type Pattern = fn(usize)->Bool !{}
type Value = Bool(Bool) | Bytes(Bytes) | Unit | WordMap(Buffer)
type Strings = static fn(Bytes,u8)->Bool !{}
fn next(mut p:Parser)->u8 = {
  p=Parser(p.src,p.at+1)
  let src=p.src
  src[p.at-1]
}
fn contains(s:Bytes,c:u8)->Bool !{} = s.len==1 && s[0]==c
fn is_ascii[T:Copy](x:T)->T = x
fn both(p:Pattern,n:usize)->Bool = p(n) && p(n+1)
fn show(v:Value)->usize = match v { Bool(b) => if b then 1 else 2, Bytes(b) => b.len, Unit => 7, WordMap(b) => b.size }
fn count(w:Words)->usize = match w { One(s) => 1, Many(n) => n }
fn main()->Unit = {
  let mut c=Compiler(Parser("abc",0))
  let ignored=next(mut c.p)
  let run:Strings=contains
  print_num(widen(next(mut c.p)))
  print_num(count(One("a"))+count(Many(4)))
  print_num(Input(3).value+Input[usize](4).value)
  print_num(show(Bool(true))+show(Bytes("four"))+show(Unit)+show(WordMap(Buffer(9))))
  print_num(if contains("ab",97) || !run("a",97) || !both(|n| n>1,2) then 0 else is_ascii(8))
  print_num(unpack("abc")+Mark(5).at)
  let text=buffer()
  buf_append(text,"done")
  print_line(buf_bytes(text))
}
""", kinds="""pub type Buffer = {size:usize}
pub type Mark = {at:usize}
// This file keeps the built-in contains.
pub fn unpack(s:Bytes)->usize = if contains(s,97) then s.len else 0
"""), "98\n5\n7\n21\n8\n8\ndone\n")

    def test_names_that_stay_taken(self):
        for source, name, what in (
                ("type «u8» = {n:usize}", "u8", "type"), ("type «Bytes» = {n:usize}", "Bytes", "type"),
                ("type «Unit» = A | B", "Unit", "type"), ("type «ByteVec» = {n:usize}", "ByteVec", "type"),
                ("type «Vec»[T] = {x:T}", "Vec", "type"), ("type A = «u8»(Bytes) | B", "u8", "type"),
                ("type A = B | «Vec»(u8)", "Vec", "type"), ("fn «usize»(n:u8)->u8 = n", "usize", "type"),
                ("fn «sum_files»()->Unit = ()", "sum_files", "parallel operation"),
                ("type «f64» = fn(u8)->u8 !{}", "f64", "type")):
            with self.subTest(source=source):
                own = ("My" if name[0] < "a" else "my_") + name
                self.refuse(source + MAIN, f"{name} is a built-in {what}. Choose another name, for example {own}", "compile")
        self.refuse("«type Result[T,E] = Good(T) | Bad(E)»" + MAIN, "Result is a built-in name", "compile")
        self.refuse("fn f[«Buffer»](x:Buffer)->Unit = ()" + MAIN, "Buffer is a built-in type. Choose another name for this type parameter",
                    "compile")

    def test_an_own_type_is_not_the_built_in_one(self):
        issue = self.compile("type Buffer = {n:usize}\nfn f(b:Buffer)->usize = b.n\nfn main()->Unit = print_num(f(buffer()))\n", 1)
        self.assertEqual((issue["code"], issue["expected"], issue["actual"]), ("argument_type", "main.slop.Buffer", "Buffer"))
        self.refuse("use lib.{f}\nfn main()->Unit = f(«Mark»(1))", "unknown function", "compile",
                    lib="type Mark = {n:usize}\npub fn f(n:usize)->Unit = ()\n")

    def test_a_program_on_standard_input(self):
        def run(source):
            return subprocess.run([SLOPC], input=source.encode(), capture_output=True, timeout=30)

        good = run("type Parser = {at:usize}\ntype Mark = Here | There\n"
                   "fn f(p:Parser,m:Mark)->usize = match m { Here => p.at, There => 0 }" + MAIN)
        self.assertEqual((good.returncode, good.stderr), (0, b""))
        for source, message in (("type Buffer = {n:usize}", b"Buffer is a built-in type. Choose another name, for example MyBuffer"),
                                ("type Words = A | B", b"Words is a built-in name"),
                                ("fn contains()->Unit = ()", b"duplicate function or built-in name contains. Choose another name")):
            with self.subTest(source=source):
                bad = run(source + MAIN)
                self.assertEqual((bad.returncode, bad.stdout), (1, b""))
                self.assertIn(message, bad.stderr)


class ContractWordTests(ProgramTests):
    """Outside contracts, out and old are names like any other."""

    def test_every_kind_of_declaration(self):
        self.assertEqual(self.run_program("""use old.{out}
type old = Out(usize) | Old
type Pair[old] = {old:old,out:usize}
fn grow(mut out:usize,old:usize)->usize = {
  out=out+old
  out
}
fn pick(o:old)->usize = match o { Out(old) => old, Old => 0 }
fn main()->Unit = {
  let old=Pair(3,4)
  let mut n=old.old
  let ignored=grow(mut n,old.out)
  for out in 0..1 { n=n+out }
  print_num(n*100+pick(Out(out(1))))
}
""", old="pub fn out(out:usize)->usize = {\n  let old=out\n  old+1\n}\n"), "702\n")
        self.assertEqual(self.run_program("""type F = fn(usize)->usize !{}
fn old(x:usize)->usize = x+1
fn call(out:F,x:usize)->usize = out(x)
fn main()->Unit = {
  let mut out=Vec[usize]()
  out.push(old(old(1)))
  print_num(out[0]*10+call(|old| old+2,5))
}
"""), "37\n")

    def test_a_local_is_neither_the_result_nor_an_entry_value(self):
        self.assertEqual(self.run_program("""fn twice(mut x:usize)->usize
  requires x<9
  ensures out==2*old(x) && x==old(x)+1
= {
  let old=x
  let mut out=0
  for i in 0..2 invariant out==i*old && old==old(x) { out=out+old }
  x=old+1
  prove out==2*old
  out
}
fn main()->Unit = {
  let mut n=4
  let double=twice(mut n)
  print_num(double*10+n)
}
"""), "85\n")

    def test_a_name_that_could_be_the_result(self):
        for source in ("fn f(«out»:usize)->usize ensures out==1 = 1",
                       "fn f(mut «out»:usize)->Unit ensures out==old(out)+1 = { out=out+1 }",
                       "fn f(n:usize,mut «out»:Vec[usize])->Unit ensures n==0 ensures out.len>n = out.push(n)",
                       "fn f[«out»:Copy](x:out)->usize ensures out==1 = 1",
                       "fn f(n:usize)->usize ensures all(0,n,|«out»| out<n) = n",
                       "type T = Some(usize) | None\n"
                       "fn f(t:T)->usize ensures match t { Some(«out») => out>0, None => true } = 0"):
            with self.subTest(source=source):
                self.refuse(source + MAIN, "out is the result in ensures. Rename this out")
        # The parameter is fine if no ensures clause mentions out.
        self.compile("fn f(mut out:usize,n:usize)->Unit requires out+n<9 ensures n<9 = { out=out+n }" + MAIN)
        self.compile("type R = {out:usize}\nfn f(out:R)->usize requires out.out<9 = out.out" + MAIN)
        self.compile("type R = {out:usize} \nfn f(r:R)->usize ensures out==r.out = r.out" + MAIN)

    def test_a_function_or_type_that_could_be_meant(self):
        same = "fn f(mut x:usize)->Unit ensures x==«old»(x) = ()\n"
        for own in ("fn old(x:usize)->usize = x", "type old = {x:usize}", "type T = old(usize) | Other"):
            with self.subTest(own=own):
                self.refuse(same + own + MAIN, "old(...) is the value at entry in a contract. Rename your own")
        self.refuse("fn out()->usize = 1\nfn f()->usize ensures «out»==1 = 1" + MAIN,
                    "out is the result in ensures. Rename your own")
        # An import counts. The name of something else in another file does not.
        lib = "pub fn old(x:usize)->usize = x\npub fn other()->Unit = ()\n"
        self.refuse("use lib.{old}\n" + same + MAIN, "Rename your own", lib=lib)
        self.compile("use lib.{other}\n" + same.replace("«", "").replace("»", "") + MAIN, lib=lib)

    def test_every_claim_counts(self):
        for claim in ("requires «old»(n)==n = ()", "decreases «old»(n) = ()", "= { prove «old»(n)==n }",
                      "= { ghost was=«old»(n) }", "= { for i in 0..2 invariant «old»(n)==n { () } }"):
            with self.subTest(claim=claim):
                source = f"fn f(n:usize)->Unit {claim}" + MAIN
                self.compile(source.replace("«", "").replace("»", ""))
                self.refuse(source + "fn old(x:usize)->usize = x\n", "old(...) is the value at entry")

    def test_a_stored_function_is_never_called_old(self):
        header = ("type F = static fn(usize)->usize !{}\ntype G = fn(usize)->usize !{}\ntype R = {f:F}\n"
                  "fn inc(x:usize)->usize = x+1\n")
        for source in ("fn go(«old»:F)->usize = old(1)", "fn go(«old»:G)->usize = old(1)",
                       "fn go(r:R)->usize = { let «old»=r.f\n old(1) }", "fn go()->usize = { let «old»:F=inc\n old(1) }"):
            with self.subTest(source=source):
                self.refuse(header + source + MAIN, "a function value cannot be called old", "compile")


if __name__ == "__main__":
    unittest.main()
