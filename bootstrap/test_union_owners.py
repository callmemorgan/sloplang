"""Checked moves, loans and tag-dispatched cleanup for ordinary union payloads."""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from bootstrap.program_test import STRICT, build_c
from bootstrap.sources import compiler_path
from bootstrap.test_ownership import ALLOC, FREE


TYPES = """type Packet = Missing | Raw(ByteVec) | Rows(Vec[usize]) | More(Table) | Count(usize)
type Table = {items:Vec[usize],title:ByteVec}
type Box[T] = Empty | Full(T)
fn row(n:usize)->Vec[usize] = {
 let mut xs=Vec[usize]()
 xs.push(n)
 move(xs)
}
fn bytes()->ByteVec = {
 let mut bs=byte_vec()
 vec_extend(mut bs,"test")
 move(bs)
}
fn make(n:usize)->Packet = {
 if n%5==0 { return Missing }
 if n%5==1 { return Raw(bytes()) }
 if n%5==2 { return Rows(row(n)) }
 if n%5==3 { return More(Table(row(n),bytes())) }
 Count(n)
}
fn read(in p:Packet)->usize = match p {
 Missing=>0, Raw(b)=>vec_len(b), Rows(xs)=>xs[0],
 More(t)=>t.items[0]+vec_len(t.title), Count(n)=>n
}
"""

STRESS = TYPES + """
type Bag = {front:Packet,rest:Vec[Box[Packet]]}
fn take(n:usize)->Packet = {
 let x=Full(make(n))
 match move(x) { Full(p)=>move(p), Empty=>Missing }
}
fn stress(n:usize)->usize = {
 let mut sum=0
 for i in 0..n {
  let mut items=Vec[Box[Packet]]()
  items.push(Full(take(i)))
  items.push(Full(make(i+1)))
  items.set(1,Full(make(i+2)))
  let mut bag=Bag(make(i+3),move(items))
  match bag.rest[0] { Empty=>(), Full(p)=>{ sum=sum+read(p) } }
  let count=match bag.rest.pop() { Empty=>0, Full(p)=>read(p) }
  sum=sum+count+read(bag.front)
  if i%3==1 { bag.rest.clear() }
  if i%7==0 { continue }
  let b=move(bag)
  scratch {
   let unused=Full(make(i))
   if i%11==0 { continue }
  }
 }
 sum
}
fn main()->Unit = print_num(stress(parse_num(arg(0))))
"""


def expected(n):
    def score(i):
        return (0, 4, i, i+4, i)[i % 5]
    return f"{sum(score(i)+score(i+2)+score(i+3) for i in range(n))}\n".encode()


class UnionOwners(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def translate(self, source, *flags, error=False):
        run = subprocess.run([compiler_path(), "--json", *flags], input=source.encode(), cwd=self.work,
                             capture_output=True, timeout=10)
        self.assertEqual(run.returncode, int(error), (source[-380:], run.stderr[:500]))
        if error:
            self.assertFalse(run.stdout)
            return json.loads(run.stderr)
        self.assertFalse(run.stderr)
        return run.stdout

    def run_program(self, source, output, *args, allocations=None, flags=()):
        code = self.translate(source, *flags)
        exe = self.work / "run"
        build_c(exe, code, *STRICT, "-DSLOP_VEC_TRACE", timeout=45)
        ran = subprocess.run([exe, *args], capture_output=True, timeout=15)
        self.assertEqual((ran.returncode, ran.stdout), (0, output), ran.stderr[-500:])
        allocs = ran.stderr.count(ALLOC)
        self.assertEqual(allocs, ran.stderr.count(FREE))
        if allocations is not None:
            self.assertEqual(allocs, allocations)
        self.assertEqual(ran.stderr.replace(ALLOC, b"").replace(FREE, b""), b"")
        return code

    def test_nested_owners_clear_replace_pop_move_and_loop_exits(self):
        code = self.run_program(STRESS, expected(321), "321")
        self.assertIn(b"switch (v->tag)", code)
        self.assertIn(b"drop_Table(&v->data.p_More)", code)
        self.assertIn(b"slop_vec_drop(&v->data.p_Rows)", code)
        self.assertIn(b"slop_drop_vec(&v->data.p_Raw)", code)

    def test_repeated_borrows_then_transfer_selected_payload(self):
        self.run_program(TYPES + """
fn main()->Unit = {
 let p=make(12)
 print_num(read(p))
 print_num(read(p))
 let row=match move(p) {
   Missing=>Vec[usize](), Count(n)=>Vec[usize](), Raw(b)=>Vec[usize](),
   More(t)=>Vec[usize](), Rows(xs)=>move(xs)
 }
 print_num(row[0])
 match make(3) {
  More(t)=>{ let v=move(t)
    print_num(v.items[0]) },
  Count(n)=>(), Missing=>(), Rows(xs)=>(), Raw(bs)=>()
 }
}
""", b"12\n12\n12\n3\n", allocations=3)

    def test_question_mark_break_and_return_clean_up_exactly_once(self):
        self.run_program(TYPES + """
type Pair = {first:Packet,second:Packet}
fn load(ok:Bool)->Result[Packet,usize] = {
 if ok { return Ok(make(3)) }
 Err(7)
}
fn read_pair(ok:Bool)->Result[usize,usize] = {
 let p=Pair(make(2),load(ok)?)
 Ok(read(p.first)+read(p.second))
}
fn empty_first()->Result[Pair,usize] = Ok(Pair(Missing,load(false)?))
fn run()->usize = {
 for i in 0..4 {
  match make(3) { Missing=>(), Raw(b)=>(), Rows(xs)=>(), Count(n)=>(), More(t)=>{ break } }
 }
 match make(2) { Rows(xs)=>{ return xs[0] }, Missing=>0, Raw(b)=>1, More(t)=>2, Count(n)=>n }
}
fn main()->Unit = {
 match read_pair(false) { Ok(x)=>(), Err(e)=>print_num(e) }
 match read_pair(true) { Ok(x)=>print_num(x), Err(e)=>() }
 match empty_first() { Ok(p)=>(), Err(e)=>print_num(e) }
 print_num(run())
}
""", b"7\n9\n7\n2\n", allocations=7)

    def test_a_record_pattern_moves_or_drops_every_field(self):
        self.run_program(TYPES + """
type Two[A,B] = {left:A,right:B}
fn table(n:usize)->Table = Table(row(n),bytes())
fn rows(n:usize)->Vec[usize] = {
 let t=table(n)
 match move(t) { Table(xs,_) => move(xs) }
}
fn pick[A,B](x:A,y:B)->A = {
 let two=Two(move(x),move(y))
 match move(two) { Two(a,b) => move(a) }
}
fn load(n:usize)->Result[usize,usize] = match table(n) { Table(xs,title) => {
 if n==1 { return Err(vec_len(title)) }
 let kept=move(xs)
 Ok(kept[0])
} }
fn main()->Unit = {
 let t=table(4)
 match move(t) { Table(xs,title) => {
  let mut more=move(xs)
  more.push(5)
  print_num(more[0]+more[1]+vec_len(title))
 } }
 let xs=rows(6)
 print_num(xs[0])
 let seven=row(7)
 let word=bytes()
 let kept=pick[Vec[usize],ByteVec](move(seven),move(word))
 print_num(kept[0])
 let other=bytes()
 print_num(pick[usize,ByteVec](8,move(other)))
 print_num(pick(9,1))
 for i in 0..3 {
  match table(i) { Table(a,b) => {
   if i==0 { continue }
   if i==2 { break }
   let c=match table(a[0]) { Table(_,title) => move(title) }
   print_num(c.len+b.len)
  } }
 }
 match load(1) { Ok(n)=>print_num(n), Err(e)=>print_num(100+e) }
 match load(2) { Ok(n)=>print_num(n), Err(e)=>print_num(100+e) }
 let mut all=Vec[Table]()
 all.push(table(3))
 all.push(table(2))
 match all.pop() { Table(a,b) => print_num(a[0]) }
 let last=match all.swap_remove(0) { Table(a,_) => a[0] }
 print_num(last)
 let place=match Two(3,"abc") { Two(n,s) => n+s.len }
 print_num(place)
 match More(table(1)) {
  More(u)=>match move(u) { Table(a,b)=>print_num(a[0]) },
  Rows(r)=>(), Raw(b)=>(), Count(n)=>(), Missing=>()
 }
}
""", b"13\n6\n7\n8\n9\n8\n104\n2\n2\n3\n6\n1\n", allocations=26)

    def test_a_record_pattern_needs_the_whole_owner(self):
        whole = "a pattern takes the whole record"
        for body, text, code in [
                ("match t { Table(a,b)=>() }", whole, None),
                ("match move(t) { Table(a,b)=>() }\nprint_num(t.items.len)", "", "use_after_move"),
                ("match move(t) { Table(a,b)=>print_num(t.items.len) }", "", "use_after_move"),
                ("match move(t) { Table(a,b)=>{ let c=move(a)\nprint_num(a.len) } }", "", "use_after_move"),
                ("match move(t) { Table(a,b)=>{ for i in 0..2 { let c=move(a) } } }", "", None),
                ("for i in 0..2 { match move(t) { Table(a,b)=>() } }", "", None),
                ("let v=t.items.view()\nmatch move(t) { Table(a,b)=>print_num(v.len) }", "", "live_view"),
                ("match move(t) { Table(a,b)=>a.push(1) }", "immutable", None),
                ("match move(t) { Table(a)=>() }", "name every field", None),
                ("match move(t) { Table(a,b,c)=>() }", "name every field", None),
                ("match move(t) { Table=>() }", "name every field", None),
                ("match move(t) { Table(a,a)=>() }", "duplicate", None),
                ("match move(t) { Table(a,b)=>(), Table(c,d)=>() }", "only one pattern", None),
                ("match Missing { Table(a,b)=>() }", "different type", None),
                ("let mut v=Vec[Table]()\nv.push(move(t))\nmatch v[0] { Table(a,b)=>() }", whole, None),
                ("let n=match move(t) { Table(a,b)=>a }", "", None),
                ("let f=Full(1)\nmatch f { Table(a,b)=>(), Empty=>() }", "different type", None)]:
            with self.subTest(body=body):
                source = TYPES + "fn main()->Unit = {\n let mut t=Table(row(1),bytes())\n " + body + "\n}"
                issue = self.translate(source, error=True)
                self.assertIn(text, issue["message"])
                if code:
                    self.assertEqual(issue["code"], code, issue)
        for mode, value in (("in", "t"), ("mut", "t"), ("in", "move(t)"), ("mut", "move(t)")):
            source = TYPES + f"fn f({mode} t:Table)->Unit = match {value} {{ Table(a,b)=>() }}\nfn main()->Unit = ()"
            issue = self.translate(source, error=True)
            self.assertIn("only lent" if value == "t" else "cannot move a borrowed owner", issue["message"])

    def test_a_record_pattern_respects_the_module_of_an_opaque_record(self):
        (self.work / "box.slop").write_text("""pub type Hidden = opaque {items:Vec[usize],n:usize}
pub type Shown = {items:Vec[usize],n:usize}
pub fn hide()->Hidden = Hidden(Vec[usize](),2)
pub fn show()->Shown = Shown(Vec[usize](),3)
pub fn open(n:usize)->usize = match hide() { Hidden(xs,k) => k+n }
""")
        entry = self.work / "main.slop"
        entry.write_text("""use box.{Hidden,Shown,hide,show,open}
fn main()->Unit = {
 match show() { Shown(xs,n)=>print_num(n+xs.len) }
 print_num(open(5))
}
""")
        self.run_program("", b"3\n7\n", flags=("--file", entry), allocations=0)
        entry.write_text("use box.{Hidden,hide}\nfn main()->Unit = match hide() { Hidden(xs,n)=>() }\n")
        self.assertEqual(self.translate("", "--file", entry, error=True)["code"], "opaque_field")

    def test_forward_generic_layouts_and_modules(self):
        module = self.work / "packet.slop"
        module.write_text("""pub type Outer = {p:Box[Payload]}
pub type Box[T] = Full(T) | Empty
pub type Payload = Data(Vec[usize]) | Blank
pub fn make()->Outer = Outer(Full(Data(Vec[usize]())))
""")
        entry = self.work / "main.slop"
        entry.write_text("""use packet.{Box,Payload,Outer,make}
fn count(in o:Outer)->usize = match o.p {
 Empty=>0, Full(x)=>match x { Blank=>0, Data(xs)=>xs.len }
}
fn main()->Unit = {
 let x=make()
 let y=Full(3)
 let z=y
 print_num(count(x))
 match z { Full(n)=>print_num(n), Empty=>() }
}
""")
        self.run_program("", b"0\n3\n", flags=("--file", entry))

    def test_consumed_sources_live_loans_and_scratch_escapes(self):
        arms = "{ Rows(xs)=>(), Raw(b)=>(), More(t)=>(), Count(n)=>(), Missing=>() }"
        for body, code in [
                ("let x=p", None), ("let x=Full(p)", None),
                ("let x=Full(move(p))\nprint_num(read(p))", "use_after_move"),
                ("match move(p) " + arms + "\nprint_num(read(p))", "use_after_move"),
                ("match move(p) " + arms.replace("Rows(xs)=>()", "Rows(xs)=>print_num(read(p))"), "use_after_move"),
                ("match p " + arms.replace("Rows(xs)=>()", "Rows(xs)=>{ let x=move(xs) }"), None),
                ("match p " + arms.replace("Rows(xs)=>()", "Rows(xs)=>{ let x=move(p) }"), "loan_conflict"),
                ("for i in 0..1 { match move(p) " + arms + " }", None),
                ("match p { Missing=>() }", "missing_case"),
                ("let mut v=Vec[Packet]()\nv.push(move(p))\nmatch v[0] " +
                 arms.replace("Rows(xs)=>()", "Rows(xs)=>v.clear()"), "loan_conflict"),
                ("let mut v=Vec[Packet]()\nscratch { v.push(make(2)) }", None),
                ("let mut v=Vec[usize]()\nv.push(1)\nlet view=v.view()\nlet x=Rows(move(v))\nprint_num(view.len)", "live_view"),
                ("let yes=p==p", None)]:
            with self.subTest(body=body):
                source = TYPES + "fn main()->Unit = {\n let mut p=make(2)\n " + body + "\n}"
                issue = self.translate(source, error=True)
                self.assertGreaterEqual(issue["start"], source.index(body))
                if code:
                    self.assertEqual(issue["code"], code, issue)

    def test_let_binds_results_and_options_of_owning_unions(self):
        source = TYPES + """
type Option[T] = None | Some(T)
fn parse(ok:Bool)->Result[Packet,usize] = {
 if ok { return Ok(make(1)) }
 Err(9)
}
fn pick()->Option[Packet] = Some(make(3))
fn main()->Unit = {
 let parsed=parse(true)
 match parsed { Ok(p)=>print_num(read(p)),Err(e)=>() }
 match move(parsed) {
  Ok(p)=>match move(p) {
   Raw(b)=>print_num(b.len+vec_len(b)), Rows(r)=>(), More(t)=>(), Count(n)=>(), Missing=>()
  },
  Err(e)=>()
 }
 let opt=pick()
 match opt { Some(p)=>print_num(read(p)),None=>() }
 let again=move(opt)
 match move(again) { Some(p)=>{ let q=move(p)
  print_num(read(q)) },None=>() }
 let unused:Result[Packet,usize]=parse(true)
 let failed=parse(false)
 match failed { Err(e)=>print_num(e), Ok(p)=>() }
}
"""
        self.run_program(source, b"4\n8\n7\n7\n9\n", allocations=4)
        before = source.split(" match parsed")[0]
        for body, error in [
            ("let copy=parsed", "direct call"),
            ("match parsed { Ok(p)=>{ let q=move(p) }, Err(e)=>() }", "cannot move a borrowed owner"),
            ("let saved=move(parsed)\n match parsed { Ok(p)=>(),Err(e)=>() }", "use after move"),
            ("let saved=move(parsed)\n let twice=move(parsed)", "use after move"),
        ]:
            with self.subTest(body=body):
                issue = self.translate(before + body + "\n}", error=True)
                self.assertIn(error, issue["message"])

    def test_layout_and_copy_constraints(self):
        for decl in ("type Tree = Leaf | Children(Vec[Tree])", "type Bad = BadView(ByteView)",
                     "type WithHandle = Sink(WordMap) | Owned(ByteVec)\nfn f(in xs:Vec[WithHandle])->Unit = ()",
                     "fn bad(x:Packet)->Unit = ()", "type Handler = fn(Packet)->usize !{}",
                     "fn copy[T:Copy](x:T)->T = x\nfn bad(in x:Packet)->Unit = { let y=copy(x) }",
                     "fn bad()->Packet = { scratch { return make(1) } Missing }"):
            with self.subTest(decl=decl):
                self.translate(TYPES + decl + "\nfn main()->Unit = ()", error=True)
