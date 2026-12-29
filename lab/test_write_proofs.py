"""A function that writes into its caller's slice, proved with Z3 and without it."""

import copy
import json
import os
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lab import baseline, evaluate, exact_result, outcomes, test_focus_proof as focus, test_verified as builds, verified
from lab.certificates import Evidence
from lab.contracts import Program, Rejected, Slice


FILL = """pub fn fill(mut dst:[u8],x:u8)->Unit !{state}
 ensures all(0,dst.len,|i| dst[i]==x)
= {
 for i in 0..dst.len
  invariant all(0,i,|k| dst[k]==x)
 { dst.set(i,x) }
}
"""
TAIL = " ensures all(out,dst.len,|i| dst[i]==old(dst[i]))\n"
LINE = """pub fn first_line(in src:[u8],mut dst:[u8])->usize !{state}
 requires dst.len>=src.len
 ensures out<=src.len && all(0,out,|i| src[i]!=10 && src[i]!=13 && dst[i]==src[i])
 ensures out<src.len ==> src[out]==10 || src[out]==13
"""+TAIL+"""= {
 let mut n=0
 while n<src.len && src[n]!=10 && src[n]!=13
  invariant n<=src.len
  invariant all(0,n,|i| src[i]!=10 && src[i]!=13)
  invariant all(0,n,|i| dst[i]==src[i])
  invariant all(n,dst.len,|i| dst[i]==old(dst[i]))
  decreases src.len-n
 {
  dst.set(n,src[n])
  n=n+1
 }
 n
}
"""
MIDDLE = FILL+"""pub fn middle(mut dst:[u8],a:usize,b:usize)->Unit !{state}
 requires a<b && b<=dst.len
 ensures all(0,a,|i| dst[i]==old(dst[i]))
 ensures all(a,b,|i| dst[i]==7)
 ensures all(b,dst.len,|i| dst[i]==old(dst[i]))
= fill(mut dst[a..b],7)
"""
SPLIT = FILL+"""pub fn split(mut dst:[u8],at:usize)->Unit !{state}
 requires at<=dst.len
 ensures all(0,dst.len,|i| dst[i]==(if i<at then 1 else 2))
= {
 fill(mut dst[0..at],1)
 fill(mut dst[at..dst.len],2)
}
"""
EXCHANGE = """pub fn exchange(mut a b:[u16])->Unit !{state}
 requires a.len==b.len
 ensures all(0,a.len,|i| a[i]==old(b[i]))
 ensures all(0,b.len,|i| b[i]==old(a[i]))
= {
 for i in 0..a.len
  invariant all(0,i,|k| a[k]==old(b[k]) && b[k]==old(a[k]))
  invariant all(i,a.len,|k| a[k]==old(a[k]) && b[k]==old(b[k]))
 {
  let x=a[i]
  a.set(i,b[i])
  b.set(i,x)
 }
}
"""
RECURSE = """pub fn paint(mut dst:[i16],x:i16)->Unit !{state}
 requires dst.len<100
 ensures all(0,dst.len,|i| dst[i]==x)
 decreases dst.len
= {
 if dst.len>0 {
  dst.set(0,x)
  paint(mut dst[1..dst.len],x)
 }
}
"""
UNTIL = """pub fn until_zero(in src:[u8],mut dst:[u8])->usize !{state}
 requires dst.len==src.len
 ensures out<=src.len && all(0,out,|i| src[i]!=0 && dst[i]==src[i])
 ensures out<src.len ==> src[out]==0
"""+TAIL+"""= {
 for i in 0..src.len
  invariant all(0,i,|k| src[k]!=0 && dst[k]==src[k])
  invariant all(i,dst.len,|k| dst[k]==old(dst[k]))
 {
  if src[i]==0 { return i }
  dst.set(i,src[i])
 }
 src.len
}
"""
MARK = """fn mark(mut dst:[u8],at:usize)->Result[usize,usize] !{state}
 ensures match out {Ok(k)=>at<dst.len && k==at && dst[at]==1 && all(0,dst.len,|i| i!=at ==> dst[i]==old(dst[i])),
  Err(k)=>at>=dst.len && k==at && all(0,dst.len,|i| dst[i]==old(dst[i]))}
= {
 if at>=dst.len { return Err(at) }
 dst.set(at,1)
 Ok(at)
}
pub fn both(mut dst:[u8],a:usize,b:usize)->Result[usize,usize] !{state}
 requires a<dst.len && a!=b
 ensures dst[a]==1
 ensures match out {Ok(k)=>k==b && b<dst.len && dst[b]==1, Err(k)=>k==b && b>=dst.len}
 ensures all(0,dst.len,|i| i!=a && i!=b ==> dst[i]==old(dst[i]))
= {
 let x=mark(mut dst,a)?
 let y=mark(mut dst,b)?
 Ok(y)
}
"""
STEP = """fn step(mut dst:[u8],mut at:usize)->Bool !{state}
 requires at<=dst.len
 ensures out==(old(at)<dst.len) && at==old(at)+(if out then 1 else 0)
 ensures old(at)<dst.len ==> dst[old(at)]==3
 ensures all(0,dst.len,|i| (!out || i!=old(at)) ==> dst[i]==old(dst[i]))
= {
 if at==dst.len { return false }
 dst.set(at,3)
 at=at+1
 true
}
pub fn threes(mut dst:[u8])->Unit !{state}
 ensures all(0,dst.len,|i| dst[i]==3)
= {
 let mut at=0
 let mut left=dst.len
 while step(mut dst,mut at)
  invariant at<=dst.len && left==dst.len-at
  invariant all(0,at,|i| dst[i]==3)
  decreases left
 { left=left-1 }
}
"""
READ = """fn head(in xs:[u16])->u16 requires xs.len>0 ensures out==xs[0] = xs[0]
pub fn shift(mut dst:[u16])->u16 !{state}
 requires dst.len>=2
 ensures dst[0]==old(dst[1]) && out==dst[0]
 ensures all(1,dst.len,|i| dst[i]==old(dst[i]))
= {
 ghost before=dst
 let x=head(dst[1..dst.len])
 dst.set(0,x)
 prove dst[0]==before[1]
 head(dst)
}
"""
VECTOR = FILL+"""pub type Page = {items:Vec[u8],spare:Vec[u8]}
pub fn wipe(mut page:Page,n:usize)->Unit !{state}
 requires n>0
 ensures page.items.len==old(page.items.len) && all(0,page.items.len,|i| page.items[i]==0)
 ensures page.spare.len==old(page.spare.len) && all(0,page.spare.len,|i| page.spare[i]==old(page.spare[i]))
= {
 for i in 0..n
  invariant i>0 ==> all(0,page.items.len,|k| page.items[k]==0)
 { fill(mut page.items,0) }
}
"""
BYTES = """fn count(in s:[u8],x:u8)->usize ensures out==(if s.len>0 && s[0]==x then 1 else 0)
= if s.len>0 && s[0]==x then 1 else 0
pub fn show(mut dst:[u8])->usize !{state,io}
 requires dst.len>2
 ensures dst[1]==7 && out==1 && stdout==concat(old(dst),"\\n")
 ensures all(0,dst.len,|i| i!=1 ==> dst[i]==old(dst[i]))
= {
 print_line(dst)
 dst.set(1,7)
 let first=find_byte(dst[1..dst.len],0,7)
 prove first==0
 count(dst[1..dst.len],7)
}
"""
# A view ends at its last use, so the writes after it are fine. They must not change what it showed.
EARLY = """pub fn early(mut dst:[u8])->u8 !{state} requires dst.len>1
 ensures out==old(dst[0]) && dst[0]==old(dst[1])
 ensures all(1,dst.len,|i| dst[i]==old(dst[i]))
= {
 let pair=dst[0..2]
 let first=pair[0..1]
 let kept=first[0]
 let next=pair[1]
 dst.set(0,next)
 let new=dst[0..1]
 prove new[0]==old(dst[1])
 dst.set(0,next)
 kept
}
"""
# The claim about each place in a holds another one, about b. Both buffers change.
INNER = """pub fn inner(mut a:[u8],mut b:[u8])->Unit !{state}
 requires a.len==2 && b.len==2 && b[1]==0
 ensures all(1,2,|i| a[i]==old(a[i]) && all(0,1,|j| b[i]==0))
= {
 a.set(0,0)
 b.set(1,0)
}
"""

CLOSE = """pub fn close(mut dst:[u8])->Unit !{state}
 requires dst.len>0
 ensures all(0,dst.len,|i| dst[i]==(if i==dst.len-1 then 0 else old(dst[i])))
= dst.set(dst.len-1,0)
"""
# In old(dst[i]) a loop index, a match variable and out have their current value.
FIND = """fn seek(mut dst:[u8],x:u8)->Result[usize,usize] !{state}
 ensures match out {
  Ok(k)=>k<dst.len && old(dst[k])==x && dst[k]==0 && all(0,dst.len,|i| i!=k ==> dst[i]==old(dst[i])),
  Err(k)=>k==dst.len && all(0,k,|i| dst[i]==old(dst[i]) && dst[i]!=x)}
= {
 for i in 0..dst.len
  invariant all(0,dst.len,|k| dst[k]==old(dst[k])) && all(0,i,|k| dst[k]!=x)
 {
  let b=dst[i]
  prove b==old(dst[i])
  if b==x {
   dst.set(i,0)
   prove old(dst[i])==x && dst[i]==0
   return Ok(i)
  }
 }
 Err(dst.len)
}
pub fn find(mut dst:[u8],x:u8)->usize !{state}
 ensures out<=dst.len && (out<dst.len ==> old(dst[out])==x && dst[out]==0)
 ensures all(0,dst.len,|i| i!=out ==> dst[i]==old(dst[i]))
= match seek(mut dst,x) { Ok(k) => k, Err(k) => k }
"""
# A parameter in the index keeps its value from before the call.
TAKE = """pub fn take(mut dst:[u8],mut at:usize)->u8 !{state}
 requires at<dst.len
 ensures at==old(at)+1 && out==old(dst[at]) && dst[old(at)]==0
 ensures all(0,dst.len,|i| i!=old(at) ==> dst[i]==old(dst[i]))
= {
 let b=dst[at]
 dst.set(at,0)
 at=at+1
 prove b==old(dst[at])
 b
}
"""

RIGHT = (INNER, BYTES, LINE, MIDDLE, SPLIT, EXCHANGE, RECURSE, UNTIL, MARK, STEP, READ, VECTOR, EARLY, CLOSE, FIND, TAKE)
# The source, one edit and the error that the edit has to cause.
WRONG = (
    (INNER, "b.set(1,0)", "b.set(1,1)", "postcondition"),
    (FILL, "0..dst.len\n", "0..dst.len+1\n", "out_of_range"),
    (FILL, "  invariant all(0,i,|k| dst[k]==x)\n", "", "postcondition"),
    (FILL, "all(0,dst.len,|i| dst[i]==x)", "dst.len==old(dst.len)", "vacuous_postcondition"),
    (FILL, " ensures all(0,dst.len,|i| dst[i]==x)\n", "", "missing_contract"),
    (LINE, " requires dst.len>=src.len\n", "", "contract_bounds"),
    (LINE, " n\n}", " if n<dst.len { dst.set(n,10) }\n n\n}", "postcondition"),
    (LINE, " && src[n]!=13\n", "\n", "invariant_step"),
    (LINE, "dst.set(n,src[n])", "dst.set(n,src[0])", "invariant_step"),
    (LINE, "  invariant all(n,dst.len,|i| dst[i]==old(dst[i]))\n", "", "postcondition"),
    (LINE, "invariant all(n,dst.len", "invariant all(0,dst.len", "invariant_step"),
    (LINE, "  n=n+1\n", "", "invariant_step"),
    (LINE, "dst.set(n,src[n])\n  n=n+1", "n=n", "loop_decrease"),
    (MIDDLE, "all(0,a,|i|", "all(0,a+1,|i|", "postcondition"),
    (EARLY, "out==old(dst[0])", "out==dst[0]", "postcondition"),
    (EARLY, "new[0]==old(dst[1])", "new[0]==old(dst[0])", "assertion"),
    (MIDDLE, "all(a,b,|i| dst[i]==7)", "all(a,dst.len,|i| dst[i]==7)", "postcondition"),
    (MIDDLE, "all(b,dst.len", "all(a,dst.len", "postcondition"),
    (MIDDLE, "dst[a..b],7", "dst[0..b-a],7", "postcondition"),
    (MIDDLE, "dst[a..b],7", "dst[b..a],7", "out_of_bounds"),
    (SPLIT, "dst[at..dst.len],2", "dst[at..at],2", "postcondition"),
    (SPLIT, "at<=dst.len", "true", "out_of_bounds"),
    (EXCHANGE, "  b.set(i,x)", "  a.set(i,x)", "invariant_step"),
    (RECURSE, "dst[1..dst.len]", "dst[0..dst.len]", "recursive_decrease"),
    (UNTIL, "return i ", "return src.len ", "postcondition"),
    (UNTIL, "  if src[i]==0 { return i }\n  dst.set(i,src[i])", "  dst.set(i,src[i])\n  if src[i]==0 { return i }",
     "postcondition"),
    (MARK, "i!=a && i!=b ==>", "i!=a ==>", "postcondition"),
    (MARK, " ensures dst[a]==1\n", " ensures dst[a]==old(dst[a])\n", "postcondition"),
    (STEP, " ensures all(0,dst.len,|i| (!out || i!=old(at)) ==> dst[i]==old(dst[i]))\n", "", "invariant_step"),
    (READ, "prove dst[0]==before[1]", "prove dst[0]==before[0]", "assertion"),
    (READ, "out==dst[0]\n", "out==old(dst[0])\n", "postcondition"),
    (VECTOR, "fill(mut page.items,0)", "fill(mut page.spare,0)", "invariant_step"),
    (VECTOR, "requires n>0", "requires true", "postcondition"),
    (BYTES, "concat(old(dst)", "concat(dst", "postcondition"),
    (CLOSE, "dst.set(dst.len-1", "dst.set(dst.len", "out_of_bounds"),
    (CLOSE, " requires dst.len>0\n", "", "out_of_range"),
    (CLOSE, "i==dst.len-1 then", "i==dst.len-2 then", "postcondition"),
    (FIND, "prove old(dst[i])==x", "prove old(dst[i])==0", "assertion"),
    (FIND, "prove old(dst[i])==x", "prove dst[i]==old(dst[i])", "assertion"),
    (FIND, "Ok(k)=>k<dst.len && old(dst[k])==x", "Ok(k)=>k<dst.len && old(dst[k])==0", "postcondition"),
    (FIND, "(out<dst.len ==> old(dst[out])==x && dst[out]==0)", "old(dst[out])==x", "contract_bounds"),
    (FIND, "old(dst[out])==x", "old(dst[out])==dst[out]", "postcondition"),
    (TAKE, "prove b==old(dst[at])", "let k=at\n prove b==old(dst[k])", "contract_bounds"),
    (TAKE, "prove b==old(dst[at])", "prove b==old(dst[at-1])", "contract_bounds"),
)
HELPERS = """fn copy(in src:[u16],mut dst:[u16])->Unit !{state} requires src.len==dst.len
 ensures all(0,dst.len,|i| dst[i]==src[i])
= { for i in 0..dst.len invariant all(0,i,|k| dst[k]==src[k]) { dst.set(i,src[i]) } }
fn two(mut a b:[u16])->Unit !{state} requires a.len>0 && b.len>0 ensures a[0]==1 && b[0]==2
= { a.set(0,1)
 b.set(0,2) }
fn grow(mut v:Vec[u16])->Unit !{alloc,state} requires v.len<9 ensures v.len==old(v.len)+1 = v.push(1)
pub fn f(in x:[u16],mut y z:[u16],mut v:Vec[u16])->u16 !{alloc,state}
 requires x.len==y.len && x.len>4 && z.len>4 && v.len<9 ensures y[0]==0 && z[0]==0 && v.len<10 && out==0
= {
 BODY
 y.set(0,0)
 z.set(0,0)
 0
}
"""


def rename(node, old, new):
    kind, start, end, ty, text, *children = node
    return [kind, start, end, ty, new if (kind, text) == ("NAME", old) else text,
            *(rename(child, old, new) for child in children)]


class WritableSlices(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp

    def unit(self, source, **options):
        self.entry.write_text(source)
        name = source.split("pub fn ")[1].split("(")[0]
        return verified.command_for(focus.SLOPC, focus.ROOT, self.entry, subject=name, **options)

    def load(self, source, evidence=None):
        data = focus.focus_proof.native([*self.unit(source), "--proof-library"])
        return Program(data, evidence=evidence), data

    def verify(self, source, code=None, *, target=None):
        issues = []
        for no_z3 in (False, True):
            command = self.unit(source, target=target)
            if code is None:
                _, report, _ = verified.build_unit(command, library=True, no_z3=no_z3)
                self.assertEqual(report["functions"][-1]["guarantee"], "contract")
                if no_z3:
                    self.assertEqual(report["certificate"]["solver_queries"], 0)
                continue
            with self.assertRaises(verified.Failure) as caught:
                verified.build_unit(command, library=True, no_z3=no_z3)
            issues.append(caught.exception.fields)
            self.assertEqual(issues[-1]["code"], code, issues[-1])
        return issues

    def test_one_call_updates_both_ranges_and_preserves_the_gap(self):
        source = """fn paint(mut a b:[u8])->Unit !{state}
 requires a.len>0 && b.len>0
 ensures a[0]==1 && b[0]==2
= {
 a.set(0,1)
 b.set(0,2)
}
pub fn split(mut x:[u8],i:usize)->Unit !{state}
 requires 0<i && i<x.len
 ensures x[0]==1 && x[i]==2
= paint(mut x[0..i],mut x[i..x.len])
"""
        self.verify(source)
        for claim in ("x[0]==2", "x[i]==1"):
            self.verify(source.replace("x[0]==1 && x[i]==2", claim), "postcondition")
        self.verify(source.replace("0<i && i<x.len", "x.len>=4")
                    .replace("x[0]==1 && x[i]==2", "x[3]==1 && x[0]==2 && x[2]==old(x[2])")
                    .replace("x[0..i],mut x[i..x.len]", "x[3..4],mut x[0..2]"))

    def test_guard_proves_the_gap_in_both_modes(self):
        self.verify("""fn pair(mut a b:[u16])->Unit !{state}
 requires a.len>0 && b.len>0
 ensures a[0]==10 && b[0]==20
= {
 a.set(0,10)
 b.set(0,20)
}
pub fn split(mut x:[u16],i j:usize)->Unit !{state}
 requires i>0 && j<x.len
 ensures i<=j ==> x[0]==10 && x[j]==20
= {
 if i<=j { pair(mut x[0..i],mut x[j..x.len]) }
}
""")

    def test_a_call_can_read_one_range_and_write_the_next(self):
        source = """fn add(in a:[usize],mut b:[usize])->Unit !{state}
 requires a.len>0 && b.len>0
 ensures b[0]==old(a[0])
= b.set(0,a[0])
pub fn split(mut x:[usize],i:usize)->Unit !{state}
 requires 0<i && i<x.len
 ensures x[i]==old(x[0]) && x[0]==old(x[0])
= add(x[0..i],mut x[i..x.len])
"""
        self.verify(source)
        for before, after in (("x[i]==old(x[0]) &&", "x[i]==old(x[i]) &&"), ("x[0]==old(x[0])", "x[0]==old(x[i])")):
            self.verify(source.replace(before, after), "postcondition")
        rows = """pub fn row(mut x:[usize],w i j:usize)->Unit !{state}
 requires 0<w && w<100 && j<100 && x.len==w*100
 ensures i<j ==> x[j*w]==old(x[i*w])
= {
 if i<j { add(x[i*w..(i+1)*w],mut x[j*w..(j+1)*w]) }
}
"""
        self.verify(source.split("pub fn")[0] + rows)

    def test_a_record_pattern_names_every_field(self):
        source = """pub type Pair = {a:u32,b:u32}
type Bag = {items:Vec[usize],n:usize,rest:Vec[usize]}
pub fn sub(p:Pair)->u32 !{}
 requires p.a>=p.b
 ensures out==p.a-p.b
= match p { Pair(x,y)=>x-y }
fn last(p:Pair)->u32 !{} ensures out==p.b = match p { Pair(_,y)=>y }
pub fn own(n:usize)->usize !{alloc,state}
 requires n<10
 ensures out==n+1
= {
 let mut v=Vec[usize]()
 v.push(n)
 let bag=Bag(move(v),1,Vec[usize]())
 match move(bag) { Bag(items,k,_)=>{
  prove items.len==1
  items[0]+k
 } }
}
"""
        # verify proves the first public function and everything it calls.
        pair, own = source.split("pub fn own")[0], source.replace("pub fn sub", "fn sub")
        self.verify(pair)
        self.verify(own)
        self.verify(pair.replace("Pair(x,y)", "Pair(y,x)"), "out_of_range")
        self.verify(own.replace("items[0]+k", "items[0]"), "postcondition")
        self.verify(own.replace("prove items.len==1", "prove items.len==2"), "assertion")

    def test_the_evaluator_reads_the_new_patterns(self):
        program, _ = self.load("""pub type Pair = {a:u32,b:u32}
type Problem = Zero
fn check(n:u32)->Result[Unit,Problem] = if n==0 then Err(Zero) else Ok(())
pub fn f(n:u32)->u32
 requires n<100
 ensures out==out
= {
 let p=Pair(n,n+1)
 let seen:u32=match check(n) { Ok(_)=>1, Err(_)=>2 }
 match p { Pair(_,y)=>y*10+seen }
}
""")
        fn, = [f for f in program.functions.values() if f.name == "f"]
        self.assertEqual([evaluate.call(program, fn, {"n": n})["out"] for n in (0, 3)], [12, 41])

    def test_an_underscore_reads_as_a_unit_success(self):
        source = (focus.ROOT / "examples/contracts/effects/staged.slop").read_text()
        for before, after in (("Ok=>0", "Ok(_)=>0"), ("{ Ok=>1, Err(c)=>1 }", "{ Ok(_)=>1, Err(_)=>1 }")):
            self.assertIn(before, source)
            source = source.replace(before, after)
        self.entry.write_text(source)
        for issue, text in ((None, source), ("postcondition", source.replace("Ok(_)=>0", "Ok(_)=>1"))):
            self.entry.write_text(text)
            run = subprocess.run([focus.LAUNCHER, "check", self.entry, "--json"], cwd=self.root,
                                 env=dict(self.env, PATH=os.environ["PATH"]), capture_output=True, timeout=60)
            self.assertEqual(run.returncode, int(bool(issue)), run.stderr[:500])
            if issue:
                self.assertEqual(json.loads(run.stderr)["code"], issue)

    def test_both_routes_accept_every_right_program(self):
        for source in RIGHT:
            with self.subTest(source.split("pub fn ")[-1][:12]):
                self.verify(source)
        self.verify(LINE, target="wasm32-wasi")

    def test_both_routes_refuse_every_wrong_program(self):
        for source, before, after, code in WRONG:
            with self.subTest(after, code=code):
                self.assertIn(before, source)
                for issue in self.verify(source.replace(before, after, 1), code):
                    if code == "postcondition" and issue["witness"] == "input":
                        # Real contents before and after, which the body really gives.
                        program, _ = self.load(source.replace(before, after, 1))
                        fn, = [f for f in program.functions.values() if f.name == issue["function"]]
                        after_call = evaluate.call(program, fn, issue["inputs"])
                        self.assertFalse(evaluate.permits(program, fn, issue["inputs"], after_call))

    def test_old_reads_a_cell_at_a_later_name(self):
        # The index of an all reaches the same cell.
        self.verify(FIND.replace("prove b==old(dst[i])", "prove all(i,i+1,|k| old(dst[k])==old(dst[i])) && old(dst[i])==b"))
        for claim, name in (("old(i)==i", "i"), ("old(b)==b", "b"), ("old(w[0])==b", "w"), ("old(w.len)==1", "w")):
            source = FIND.replace("prove b==old(dst[i])", f"if b==x {{\n   let w=dst[i..i+1]\n   prove {claim}\n  }}")
            for issue in self.verify(source, "unknown_name"):
                self.assertEqual(issue["message"], f"{name} did not exist when the function began")
        for issue in self.verify(FIND.replace("prove b==old(dst[i])", "prove b==old(dst[j])"), "unknown_name"):
            self.assertEqual(issue["message"], "unknown name j")

    def test_the_evaluator_gives_later_names_the_same_value(self):
        def cells(items):
            return {"len": len(items), "default": 0, "items": [[i, x] for i, x in enumerate(items) if x]}

        program, _ = self.load(FIND)
        fn, take = program.functions["0_find"], self.load(TAKE)[0]
        for items in ([], [3], [1, 2], [2, 3, 3]):
            inputs = {"dst": cells(items), "x": 3}
            found = evaluate.call(program, fn, inputs)
            at = items.index(3) if 3 in items else len(items)
            self.assertEqual(found["out"], at)
            for other in range(len(items)+1):
                self.assertEqual(evaluate.permits(program, fn, inputs, dict(found, out=other)), other == at, (items, other))
        for at in range(3):
            # The final value of at is one more. The index still means the first one.
            inputs = {"dst": cells([5, 6, 7]), "at": at}
            found = evaluate.call(take, take.functions["0_take"], inputs)
            self.assertEqual((found["out"], found["at"]), (5+at, at+1))
            self.assertTrue(evaluate.permits(take, take.functions["0_take"], inputs, found))
            self.assertFalse(evaluate.permits(take, take.functions["0_take"], inputs, dict(found, out=6+at)))

    def test_an_open_question_points_at_its_line(self):
        self.entry.write_text(LINE)
        command, error = self.unit(LINE), None
        for work in (300_000, 100_000, 30_000):
            with patch("lab.certificates.MAX_WORK", work), self.assertRaises(verified.Failure) as caught:
                verified.build_unit(command, library=True, no_z3=True)
            error = caught.exception
            if "question" in str(error):
                break
        self.assertRegex(str(error), r"\Acannot certify question \d+ in first_line\. .*exceeds the work limit\Z")
        self.assertEqual((error.fields["code"], error.fields["function"], error.fields["file"]),
                         ("certificate_open", "first_line", str(self.entry)))
        text = LINE.encode()[error.fields["start"]:error.fields["end"]].decode()
        self.assertIn(text, LINE)
        self.assertEqual(LINE.encode()[:error.fields["start"]].count(b"\n")+1, error.fields["line"])
        self.assertTrue(focus.focus_proof.explain(error.fields).startswith(
            f"{self.entry}:{error.fields['line']}:{error.fields['column']} first_line — cannot certify question "))

    def test_a_failed_write_proof_does_not_suggest_skipping_it(self):
        wrong = CLOSE.replace("dst.len-1,0", "dst.len,0")
        program = ("fn add(a b:u8)->usize !{} ensures out==usize(a)+usize(b) = usize(a)+usize(b)\n" + wrong.replace("pub fn", "fn") +
                   "fn main()->Unit !{state,io,alloc} ensures stdout==old(stdout) = {\n let mut v=Vec[u8]()\n v.push(1)\n v.push(2)\n"
                   " close(mut v[0..add(1,0)])\n}\n")
        self.entry.write_text(program)

        def slop(*args, status=1):
            run = subprocess.run([builds.SLOP, *args, self.entry], capture_output=True, timeout=180, cwd=self.entry.parent,
                                 env={**os.environ, "SLOPC": str(focus.SLOPC)})
            self.assertEqual(run.returncode, status, run.stderr)
            return (run.stdout + run.stderr).decode()

        cache = str(self.entry.parent / "proof-cache")
        for args in [("check",), ("wasm",), ("check", "--library", "close"), ("check", "--outcomes"),
                     ("run", "--hosted"), ("check", "--cache-dir", cache, "--keep-checks"),
                     ("check", "--cache-dir", cache), ("check", "--keep-checks")]:
            with self.subTest(args=args):
                self.assertNotRegex(slop(*args), "--partial|--no-verify")
        self.assertIn("1 of 3 functions proved", slop("check", "--partial", status=0))
        self.assertIn("vector index out of range", slop("run", "--partial", status=2))

    def test_old_never_reads_an_owner_that_moved_away(self):
        source = """pub fn f(mut dst:[u8])->Unit !{state,alloc}
 requires dst.len==5
 ensures all(0,dst.len,|i| dst[i]==old(dst[i]))
= {
 let mut v=Vec[usize]()
 v.push(3)
 let mut w=move(v)
 prove old(dst[w[0]])==dst[3] && w.len==1
 w.set(0,4)
 prove old(dst[w[0]])==dst[4]
}
"""
        self.verify(source)
        self.verify(source.replace("==dst[4]", "==dst[3]"), "assertion")
        for claim in ("old(dst[v[0]])==dst[3]", "old(dst[v.len])==dst[1]", "old(dst[usize(old(dst[v[0]]))])==dst[3]",
                      "all(0,1,|i| old(dst[v[i]])==dst[3])"):
            for place in ("old(dst[w[0]])==dst[3] && w.len==1", "old(dst[w[0]])==dst[4]"):
                with self.subTest(claim=claim, place=place):
                    self.verify(source.replace(place, claim), "use_after_move")

    def test_an_error_shows_the_buffer_before_and_after(self):
        for issue in self.verify(MIDDLE.replace("all(b,dst.len", "all(a,dst.len"), "postcondition"):
            before, after = issue["inputs"]["dst"], issue["outcome"]["dst"]
            self.assertEqual(before["len"], after["len"])
            self.assertNotEqual(before, after)
            self.assertIn("  → dst=[7]", focus.focus_proof.explain(issue).splitlines())

    def test_the_range_of_an_element_is_only_a_fact_where_the_index_is_valid(self):
        # Without a quantifier or a slice that changes, a read adds that fact
        # for every index. Here it could contradict a write on another path.
        for body, expected in (("mut d:[u32])->Unit !{state} requires d.len>0 ensures d[0]==1 = d.set(0,1)", True),
                               ("in d:[u32])->u32 requires d.len>0 ensures out==d[0] = d[0]", False)):
            program, _ = self.load(f"pub fn f({body}\n")
            self.assertEqual(bool(program.quantified), expected)

    def test_trees_that_the_compiler_never_makes(self):
        # Each body is right on its own. Renaming one argument breaks a rule
        # that the native checker enforces and that the proof relies on.
        for body, old, new, code in (("two(mut y,mut z)", "z", "y", "loan_conflict"),
                                     ("two(mut y[0..3],mut z[2..4])", "z", "y", "loan_conflict"),
                                     ("copy(x,mut y)", "x", "y", "loan_conflict"),
                                     ("copy(x[0..x.len],mut y)", "x", "y", "loan_conflict"),
                                     ("let w=x[0..2]\n y.set(0,1)\n prove w[0]==x[0]", "x", "y", "live_view"),
                                     # old reads entry storage, but a local index still needs a live view.
                                     ("let w=x[0..2]\n y.set(0,1)\n prove old(z[w.len])==z[2]", "x", "y", "live_view"),
                                     ("let w=x[0..2]\n for i in 0..2 {\n prove old(z[w.len])==z[2]\n y.set(i,1)\n }",
                                      "x", "y", "live_view"),
                                     # A view of a view borrows from the first owner.
                                     ("let w=x[0..2]\n let u=w[0..1]\n y.set(0,1)\n prove u[0]==x[0]", "x", "y", "live_view"),
                                     ("let w=x[0..x.len]\n let u=w[0..w.len]\n copy(u,mut y)", "x", "y", "loan_conflict"),
                                     ("let w=x[0..2]\n for i in 0..2 {\n y.set(i,1)\n prove w[0]==x[0]\n }", "x", "y", "live_view"),
                                     ("for i in 0..2 {\n let w=x[i..i+1]\n y.set(i,w[0])\n }", "x", "y", "live_view"),
                                     ("v.push(1)", "v", "y", "unsupported_proof"),
                                     ("v.clear()", "v", "y", "unsupported_proof"),
                                     ("grow(mut v)", "v", "y", "unsupported_proof")):
            with self.subTest(body):
                _, data = self.load(HELPERS.replace("BODY", body))
                Program(copy.deepcopy(data)).verify(library=True)
                item = next(d for d in data["definitions"] if d["node"][5][4] == "0_f")
                item["node"][-1] = rename(item["node"][-1], old, new)
                for evidence in (None, Evidence(no_z3=True)):
                    with self.assertRaises(Rejected) as caught:
                        Program(copy.deepcopy(data), evidence=evidence).verify(library=True)
                    self.assertEqual(caught.exception.diagnostic["code"], code)

    def test_a_callee_cannot_keep_a_writable_slice_as_bytes(self):
        source = """fn id(s:Bytes)->Bytes ensures out==s = s
fn keep(mut slot:Bytes,s:Bytes)->Unit !{state} ensures slot==s = { slot=s }
fn copy(s:Bytes,mut d:[u8])->Unit !{state} requires s.len==d.len ensures all(0,d.len,|i| d[i]==s[i])
= { for i in 0..d.len invariant all(0,i,|k| d[k]==s[k]) { d.set(i,s[i]) } }
pub fn f(in src:[u8],mut dst:[u8])->u8 !{state} requires src.len>1 && dst.len==src.len
 ensures dst[0]==5 && out==src[0]
= {
 BODY
}
"""
        for body, code in (("let b=id(src)\n dst.set(0,5)\n b[0]", "byte_loan"),
                           ("let b=id(src[0..1])\n dst.set(0,5)\n b[0]", "byte_loan"),
                           ('let mut b=""\n keep(mut b,src)\n dst.set(0,5)\n if b.len>0 then b[0] else src[0]', "byte_loan"),
                           ("copy(src,mut dst)\n dst.set(0,5)\n src[0]", "loan_conflict")):
            with self.subTest(body):
                _, data = self.load(source.replace("BODY", body))
                Program(copy.deepcopy(data)).verify(library=True)
                item = next(d for d in data["definitions"] if d["node"][5][4] == "0_f")
                item["node"][-1] = rename(item["node"][-1], "src", "dst")
                with self.assertRaises(Rejected) as caught:
                    Program(data).verify(library=True)
                self.assertEqual(caught.exception.diagnostic["code"], code)

    def test_outcomes_show_two_final_contents(self):
        for source, status in ((LINE, "unique"), (SPLIT, "unique"), (LINE.replace(TAIL, ""), "open"),
                               (LINE.replace(" && dst[i]==src[i]", "", 1), "open")):
            for evidence in (None, Evidence(no_z3=True)):
                program, _ = self.load(source, evidence)
                program.verify(library=True)
                program.evidence = None
                row = outcomes.review(program, program.targets)[-1]
                self.assertEqual(row["status"], status, row)
                if status == "open":
                    first, second = row["allowed"]
                    self.assertTrue(row["confirmed"])
                    self.assertIn("dst", row["differs"])
                    self.assertEqual(first["dst"]["len"], second["dst"]["len"])
                    self.assertEqual(row["inputs"]["dst"]["len"], first["dst"]["len"])

    def test_linked_code_needs_one_result_and_one_final_content(self):
        for source, expected in ((LINE, True), (LINE.replace(TAIL, ""), False), (EXCHANGE, True),
                                 (EXCHANGE.replace(" ensures all(0,b.len,|i| b[i]==old(a[i]))\n", " ensures b.len==0 || b[0]==old(a[0])\n"),
                                  False), (SPLIT, True)):
            for evidence in (None, Evidence(no_z3=True)):
                program, _ = self.load(source, evidence)
                program.verify(library=True)
                program.evidence = None
                ops, fn = program.ops, program.functions["0_"+source.split("pub fn ")[-1].split("(")[0]]
                words, inputs = [], {}
                for name, ty, mode in fn.params:
                    word = inputs[name] = ops.Int("word_"+name)
                    words.append(ops.And(0 <= word, word < 2**32))
                    if mode != "values":
                        inputs[name] = Slice(ty, ops.Array("memory", ops.IntSort(), ops.IntSort()), ops.IntVal(0), word, [])
                proof = SimpleNamespace(spec=SimpleNamespace(program=program), ops=ops, arguments=words, inputs=inputs)
                self.assertEqual(exact_result.unique(proof, fn), expected)

    def test_a_new_version_keeps_its_promises_about_the_buffer(self):
        for new, old, code in ((LINE, LINE.replace(TAIL, ""), None), (LINE.replace(TAIL, ""), LINE, "weaker_postcondition"),
                               (LINE.replace("dst.len>=src.len", "dst.len>src.len"), LINE, "stronger_precondition"),
                               (LINE, LINE.replace("mut dst:[u8]", "in dst:[u8]").split("ensures")[0]+"ensures out==0\n= 0\n",
                                "changed_signature")):
            for kernel in (False, True):
                programs = []
                for source in (new, old):
                    program, _ = self.load(source, Evidence(no_z3=True) if kernel else None)
                    programs.append(program)
                programs[0].verify(library=True)
                evidence = Evidence(no_z3=True) if kernel else None
                if code is None:
                    baseline.compare(*programs, evidence=evidence)
                    continue
                with self.assertRaises((Rejected, verified.Failure)) as caught:
                    baseline.compare(*programs, evidence=evidence)
                exc = caught.exception
                fields = exc.diagnostic if isinstance(exc, Rejected) else exc.fields
                self.assertEqual(fields["code"], code)
                if code == "weaker_postcondition":
                    self.assertNotEqual(fields["inputs"]["dst"], fields["outcome"]["dst"])

    def test_the_evaluator_writes_through_ranges_and_never_changes_a_length(self):
        def cells(*items):
            return {"len": len(items), "default": 0, "items": [[i, x] for i, x in enumerate(items) if x]}

        program, _ = self.load(MIDDLE)
        fn = program.functions["0_middle"]
        inputs = {"dst": cells(1, 2, 3, 4), "a": 1, "b": 3}
        found = evaluate.call(program, fn, inputs)
        self.assertTrue(evaluate.same(program, "0Vu8", found["dst"], cells(1, 7, 7, 4)))
        self.assertEqual(json.dumps(inputs["dst"]), json.dumps(cells(1, 2, 3, 4)))
        self.assertTrue(evaluate.permits(program, fn, inputs, found))
        for other in (cells(1, 7, 7, 5), cells(1, 7, 7), cells(1, 7, 7, 4, 0)):
            self.assertFalse(evaluate.permits(program, fn, inputs, {"dst": other}))
        with self.assertRaisesRegex(evaluate.Stopped, "slice out of range"):
            evaluate.call(program, fn, dict(inputs, b=9))


if __name__ == "__main__":
    unittest.main()
