"""Writable slices: which loans compile, what they change and which calls the checker refuses."""

import itertools
import json
import os
from pathlib import Path
import random
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest

from bootstrap.sources import compiler_path
from bootstrap.test_file_input import ROOT


ZIG = os.environ.get("ZIG", "zig")
SANITIZERS = ("-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-g")
HELPERS = """fn swap[T:Copy](mut xs:[T],i j:usize)->Unit !{state} = {
 let a=xs[i]
 let b=xs[j]
 xs.set(i,b)
 xs.set(j,a)
}
fn reverse[T:Copy](mut xs:[T])->Unit = {
 if xs.len>1 {
  let last=xs.len-1
  swap(mut xs,0,last)
  reverse(mut xs[1..last])
 }
}
fn rotate[T:Copy](mut xs:[T],k:usize)->Unit = {
 reverse(mut xs[0..k])
 reverse(mut xs[k..xs.len])
 reverse(mut xs)
}
fn fill[T:Copy](mut xs:[T],x:T)->Unit = { for i in 0..xs.len { xs.set(i,x) } }
fn copy_to[T:Copy](in src:[T],mut dst:[T])->usize = {
 for i in 0..src.len { dst.set(i,src[i]) }
 src.len
}
"""
MODEL = """SHAPE
fn make(n:usize)->T = MAKE
fn rank(x:T)->usize = RANK
fn sort(mut xs:[T])->Unit = {
 if xs.len<2 { return () }
 let mut top=0
 for i in 1..xs.len {
  if rank(xs[i])<rank(xs[0]) {
   top=top+1
   swap(mut xs,i,top)
  }
 }
 swap(mut xs,0,top)
 sort(mut xs[0..top])
 sort(mut xs[top+1..xs.len])
}
fn show(in xs:Vec[T])->Unit = {
 for i in 0..xs.len {
  write_num(rank(xs[i]))
  write_byte(32)
 }
 write_byte(10)
}
fn main()->Unit = {
 let mut v=OWNER
 let mut at=0
 while at+5<=argc() decreases argc()-at {
  let op=arg(at)
  let lo=parse_num(arg(at+1))
  let hi=parse_num(arg(at+2))
  let a=parse_num(arg(at+3))
  let b=parse_num(arg(at+4))
  if op=="fill" { fill(mut v[lo..hi],make(a)) }
  if op=="swap" { swap(mut v[lo..hi],a,b) }
  if op=="reverse" { reverse(mut v[lo..hi]) }
  if op=="rotate" { rotate(mut v[lo..hi],a) }
  if op=="sort" { sort(mut v[lo..hi]) }
  if op=="whole" { sort(mut v) }
  if op=="copy" {
   let mut w=Vec[T]()
   for i in lo..hi { w.push(make(i)) }
   write_num(copy_to(w,mut v[a..b]))
   write_byte(58)
  }
  if op=="push" { for i in lo..hi { PUSH } }
  let mut now=Vec[T]()
  let view=VIEW
  for i in 0..view.len { now.push(view[i]) }
  show(now)
  at=at+5
 }
}
"""
VECTOR = {"OWNER": "Vec[T]()", "PUSH": "v.push(make(i))", "VIEW": "v.view()"}
# An element of each size, one that holds a pointer and both owners of bytes.
KINDS = {
    "u8": ("", "narrow(n)", "widen(x)", VECTOR),
    "u16": ("", "u16(n)", "usize(x)", VECTOR),
    "u64": ("", "u64(n)", "usize(x)", VECTOR),
    "Row": ("type Row = {tag:u8,n:u32,name:Bytes}", 'Row(narrow(n),u32(n),"row")', "usize(x.n)+x.name.len-3", VECTOR),
    "bytes": ("", "narrow(n)", "widen(x)",
              {"OWNER": "byte_vec()", "PUSH": "vec_push(mut v,make(i))", "VIEW": "vec_view(v)"}),
}
LOANS = """use std.option.{Option}
use std.vec.{extend}
use std.stream.{try_fold}
use std.arithmetic.{Overflow}
type Store = {ids:Vec[u16],bytes:ByteVec,n:usize}
type Row = {id:u16,name:Bytes}
fn note(n:usize)->usize = {
 write_num(n)
 n
}
fn size(in self:[u16])->usize = self.len
fn bump(mut self:[u16],i:usize)->Bool = {
 let ok=i<size()
 if ok {
  let n=self[i]
  self.set(note(i),n+1)
 }
 ok
}
fn last(n:usize)->Result[usize,usize] = if n==0 then Err(99) else Ok(n-1)
fn mark(mut xs:[u16],mut count:usize,mut extra:Vec[u16])->Result[u16,usize] = {
 let n=xs.len
 count=count+n
 extend(mut extra,xs)
 xs.set(last(n)?,3)
 if n>2 { return Err(n) }
 let window=xs[0..n]
 Ok(window[0]+xs[n-1])
}
fn total(mut xs:[u16])->Result[u16,Overflow] = {
 xs.set(0,9)
 xs |> filter(|x| x>1) |> try_fold(0,|a x| a +? x)
}
fn zero(mut xs:[u8])->Unit = { for i in 0..xs.len { xs.set(i,0) } }
fn rename(mut rows:[Row])->usize = {
 let first=rows[0]
 rows.set(1,Row(first.id+1,"new"))
 rows[1].name.len+usize(rows[1].id)
}
fn show(r:Result[u16,usize])->Unit = match r { Ok(v) => print_num(v), Err(e) => print_num(e) }
fn visit(mut s:Store,mut more:Vec[u16])->Unit = {
 vec_push(mut s.bytes,1)
 vec_push(mut s.bytes,2)
 zero(mut s.bytes[note(0)..note(1)])
 if bump(mut s.ids[1..3],1) && !bump(mut s.ids,8) { s.ids.push(7) }
 show(mark(mut s.ids[0..2],mut s.n,mut more)) // visit
}
fn main()->Unit = {
 let mut s=Store(Vec[u16](),byte_vec(),0)
 for i in 0..3 { s.ids.push(u16(i)) }
 let mut more=Vec[u16]()
 visit(mut s,mut more)
 for i in 0..2 { print_num(s.bytes[i]) }
 print_num(s.n)
 for i in 0..s.ids.len { print_num(s.ids[i]) }
 more.clear()
 show(mark(mut s.ids,mut s.n,mut more))
 show(mark(mut s.ids[4..4],mut s.n,mut more))
 print_num(more.len)
 print_num(s.n)
 match total(mut s.ids) { Ok(v) => print_num(v), Err(e) => print_line("overflow") }
 let mut rows=Vec[Row]()
 for i in 0..2 { rows.push(Row(4,"a")) }
 print_num(rename(mut rows))
}
"""
READS = """fn count(in xs:[u8],x:u8)->usize = {
 let mut n=0
 for i in 0..xs.len { if xs[i]==x { n=n+1 } }
 n
}
fn show(in xs:[u8])->Unit = print_line(xs)
fn both(in xs:[u8],mut to:[u8])->Unit = { for i in 0..to.len { to.set(i,xs[i]) } }
fn total[T:Copy](in xs:[u8],x:T,ys:Bytes)->usize = xs.len+ys.len
fn put(mut d:[u8],x:u8)->usize = {
 d.set(0,x)
 widen(x)
}
fn work(mut d other:[u8],mut seen:ByteVec)->Unit = {
 d.set(1,98)
 show(d)
 print_num(count(d,98)*100+put(mut d,98)+count(d,98))
 print_num(count(d[1..d.len],98)*10+count(d[1..d.len][1..2],98))
 both(d,mut other)
 show(other)
 vec_extend(mut seen,d[0..3])
 d.set(0,50)
 print_num(find_byte(d,0,98)*10+total(d,3,"xy"))
 show(d[0..0])
 print_line(d)
}
fn main()->Unit = {
 let mut a=Vec[u8]()
 let mut b=byte_vec()
 let mut seen=byte_vec()
 for i in 0..5 { a.push(97) }
 for i in 0..3 { vec_push(mut b,120) }
 work(mut a,mut b,mut seen)
 print_view(vec_view(seen))
 let mut none=Vec[u8]()
 show_all(mut none)
}
fn show_all(mut d:[u8])->Unit = {
 show(d)
 print_num(count(d,3))
}
"""
SIGNATURES = """type Pair = {left:Vec[u32],right:Vec[u32]}
type Spot = {x:usize,y:usize}
fn take(mut xs:[u32])->Unit = ()
fn two(mut xs ys:[u32])->Unit = ()
fn after(mut xs:[u32],in ys:[u32])->Unit = ()
fn before(in ys:[u32],mut xs:[u32])->Unit = ()
fn put(mut xs:[u32],x:u32)->u32 = {
 xs.set(0,x)
 x
}
fn grow(mut xs:Vec[u32])->u32 = {
 xs.push(1)
 7
}
fn see(in xs:[u32])->u32 = xs[0]
fn text(in xs:[u8])->Bytes = xs
fn any[T:Copy](mut xs:[T])->Unit = ()
"""
MAIN = "\nfn main()->Unit = ()\n"


def expect(items, op, lo, hi, a, b):
    """Return the new list and the output, or None when the program has to stop."""
    items = list(items)
    if op == "push":
        return items + list(range(lo, hi)), ""
    first, last = (a, b) if op == "copy" else (0, len(items)) if op == "whole" else (lo, hi)
    if not first <= last <= len(items):
        return None
    part, note = items[first:last], ""
    if op == "fill":
        part = [a] * len(part)
    elif op == "swap":
        if not (a < len(part) and b < len(part)):
            return None
        part[a], part[b] = part[b], part[a]
    elif op == "reverse":
        part.reverse()
    elif op == "rotate":
        if a > len(part):
            return None
        part = part[a:] + part[:a]
    elif op in ("sort", "whole"):
        part.sort()
    elif op == "copy":
        source = list(range(lo, hi))
        if len(source) > len(part):
            return None
        part[:len(source)] = source
        note = f"{len(source)}:"
    return items[:first] + part + items[last:], note


class WritableSlices(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def translate(self, source, *flags):
        entry = self.work / "main.slop"
        entry.write_text(source)
        return subprocess.run([compiler_path(), "--json", "--file", entry, *flags], capture_output=True, timeout=15)

    def compile(self, source, *flags):
        result = self.translate(source, *flags)
        self.assertEqual((result.returncode, result.stderr), (0, b""), source)
        return result.stdout

    def reject(self, source, message, code=None):
        result = self.translate(source)
        self.assertEqual((result.returncode, result.stdout), (1, b""), source)
        issue = json.loads(result.stderr)
        self.assertIn(message, issue["message"], source)
        if code:
            self.assertEqual(issue["code"], code, source)
        return issue

    def build(self, source, *flags):
        exe = self.work / "program"
        cc = shlex.split(os.environ.get("CC", "cc"))
        subprocess.run([*cc, "-std=c11", "-O1", "-Wall", "-Wextra", "-Werror", "-pedantic", *flags,
                        "-I", ROOT / "bootstrap", "-pthread", "-x", "c", "-", "-lm", "-o", exe],
                       input=self.compile(source), check=True, timeout=120)
        return exe

    def outputs(self, source, *args):
        run = subprocess.run([self.build(source, *SANITIZERS), *args], capture_output=True, timeout=30)
        self.assertEqual((run.returncode, run.stderr), (0, b""))
        return run.stdout.decode().splitlines()

    def test_random_programs_match_a_list_and_stop_at_the_same_call(self):
        rng = random.Random(35)
        stopped = 0
        for name, (shape, make, rank, owner) in KINDS.items():
            element = "u8" if name == "bytes" else name
            words = {"SHAPE": shape, "MAKE": make, "RANK": rank, "T": element, **owner}
            source = re.sub(r"\b[A-Z]+\b", lambda m: words.get(m[0], m[0]), MODEL)
            exe = self.build(re.sub(r"\bT\b", element, source) + HELPERS, *SANITIZERS)
            for _ in range(60):
                items, script, output, status = [], [], "", 0
                for _ in range(rng.randrange(1, 9)):
                    op = rng.choice(("push", "push", "fill", "swap", "reverse", "rotate", "sort", "whole", "copy"))
                    size = len(items)
                    lo = rng.randrange(size + 1)
                    hi = rng.randrange(lo, size + 1)
                    a, b = rng.randrange(max(1, hi-lo)), rng.randrange(max(1, hi-lo))
                    if op == "push":
                        lo = rng.randrange(200)
                        hi = lo + rng.randrange(20)
                    elif op == "copy":
                        a, b = lo, hi
                        lo = rng.randrange(200)
                        hi = lo + rng.randrange(b-a+1)
                    if rng.randrange(12) == 0:
                        hi += 1
                    row = (op, lo, hi, a, b)
                    script += map(str, row)
                    step = expect(items, *row)
                    if step is None:
                        status, stopped = 2, stopped + 1
                        break
                    items = step[0]
                    output += step[1] + "".join(f"{n} " for n in items) + "\n"
                run = subprocess.run([exe, *script], capture_output=True, timeout=20)
                with self.subTest(kind=name, script=" ".join(script)):
                    self.assertEqual((run.returncode, run.stdout.decode()), (status, output), run.stderr[-800:])
                    if status:
                        self.assertRegex(run.stderr, rb"\ASlop runtime error: vector (index|slice) out of range\n\Z")
        self.assertGreater(stopped, 40)

    def test_first_line_and_every_byte_outside_the_loan(self):
        source = (ROOT / "examples/columns.slop").read_text().split("fn main(")[0] + """
fn main()->Unit = {
 let line=arg(0)
 let lo=parse_num(arg(1))
 let mut row=Vec[u8]()
 for i in 0..16 { row.push(46) }
 let n=first_line(line,mut row[lo..row.len])
 print_num(n)
 for i in 0..row.len { write_byte(row[i]) }
}
"""
        exe = self.build(source, *SANITIZERS)
        for line in (b"", b"one", b"one\ntwo", b"\r\n", b"a\rb\n", b"0123456789", b"0123456789abcdef\n"):
            for lo in (0, 3, 6, 16):
                size = min(len(re.split(rb"[\r\n]", line)[0]), 16 - lo)
                run = subprocess.run([exe, line, str(lo)], capture_output=True, timeout=10)
                with self.subTest(line=line, lo=lo):
                    out = bytearray(b"." * 16)
                    out[lo:lo+size] = line[:size]
                    self.assertEqual((run.returncode, run.stdout), (0, b"%d\n%s" % (size, out)), run.stderr)

    def test_loans_from_fields_ranges_receivers_and_early_returns(self):
        # The third pair of lines is the state after an early Err(4) and an
        # error from ?. The slot for n and each element keep earlier writes.
        self.assertEqual(self.outputs(LOANS), ["0113", "0", "2", "2", "0", "3", "3", "7",
                                               "4", "99", "4", "6", "18", "8"])
        # Lending a range of a field and the same field again is a conflict.
        self.reject(LOANS.replace("mut s.n,mut more)) // visit", "mut s.n,mut s.ids))"), "overlapping access", "loan_conflict")

    def test_a_loan_is_a_pointer_and_every_element_stays_checked(self):
        code = self.compile("""fn put[T:Copy](mut xs:[T],i:usize,x:T)->T = {
 xs.set(i,x)
 xs[i]
}
fn main()->Unit = {
 let mut v=Vec[u32]()
 let mut b=byte_vec()
 print_num(put(mut v[0..v.len],0,4))
 print_num(put(mut b,0,4))
}
""").decode()
        self.assertIn("(SlopSlice slot_xs, size_t v_i, uint32_t v_x)", code)
        self.assertIn("SL_SLICE_SET(uint32_t, slot_xs, (v_i), (v_x))", code)
        self.assertIn("SL_VEC_AT(uint32_t, v_xs, (v_i))", code)
        self.assertIn("slop_slice_range(slop_vec_loan(v_v), ((size_t){UINT64_C(0)}), v_v.len, sizeof(uint32_t))", code)
        self.assertIn("(slop_byte_loan(v_b), ", code)
        # A slice shares its elements, so the callee has nothing to copy back.
        self.assertNotIn("*slot_", code)
        self.assertNotIn("slop_result", code)

    def test_checked_access_stops_before_a_write(self):
        source = """fn put(mut xs:[u16],i:usize)->Unit = xs.set(i,9)
fn main()->Unit = {
 let mut v=Vec[u16]()
 v.push(1)
 v.push(2)
 let i=parse_num(arg(0))
 if i==0 { put(mut v,2) }
 if i==1 { put(mut v[1..2],1) }
 if i==2 { put(mut v[2..2],0) }
 if i==3 { put(mut v[1..0],0) }
 if i==4 { put(mut v[0..3],0) }
 if i==5 { put(mut v[2..usize_max()],0) }
 if i==6 { put(mut v[0..1],usize_max()) }
}
"""
        exe = self.build(source, *SANITIZERS)
        for case in range(7):
            with self.subTest(case=case):
                run = subprocess.run([exe, str(case)], capture_output=True, timeout=10)
                self.assertEqual((run.returncode, run.stdout), (2, b""), run.stderr[:300])
                self.assertIn(b"vector slice" if case in (3, 4, 5) else b"vector index", run.stderr)

    @unittest.skipUnless(shutil.which(ZIG) and shutil.which("node"), "requires Zig and Node for WASI execution")
    def test_the_same_program_on_wasm32(self):
        source = (ROOT / "examples/columns.slop").read_text().replace("fn main(", HELPERS.split("fn fill")[0] + "fn main(")
        source = source.replace(" print_num(name+count)", """ rotate(mut row[1..7],2)
  for i in 0..row.len { write_byte(row[i]) }
  print_num(name+count)""")
        native = self.outputs(source)
        self.assertEqual(native, ["bolts.......42  |", "bts..ol.....42  7"])
        wasm = self.work / "columns.wasm"
        subprocess.run([ZIG, "cc", "-target", "wasm32-wasi", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
                        "-I", ROOT / "bootstrap", "-x", "c", "-", "-o", wasm],
                       input=self.compile(source, "--target", "wasm32-wasi"), check=True, timeout=120)
        run = subprocess.run(["node", "--no-warnings", "-e", """
const { WASI } = require("node:wasi")
const wasi = new WASI({version:"preview1", returnOnExit:true})
const mod = new WebAssembly.Module(require("node:fs").readFileSync(process.argv[1]))
process.exitCode = wasi.start(new WebAssembly.Instance(mod, {wasi_snapshot_preview1:wasi.wasiImport}))
""", wasm], capture_output=True, timeout=30)
        self.assertEqual((run.returncode, run.stdout.decode().splitlines()), (0, native), run.stderr)

    def test_overlapping_loans(self):
        for body in (
                "mut v:Vec[u32])->Unit = two(mut v,mut v)", "mut v:Vec[u32])->Unit = two(mut v[0..1],mut v[1..2])",
                "mut v:[u32])->Unit = two(mut v,mut v)", "mut v:[u32])->Unit = two(mut v[0..1],mut v[1..2])",
                "mut v:Vec[u32])->Unit = after(mut v,v)", "mut v:Vec[u32])->Unit = before(v,mut v)",
                "mut v:[u32])->Unit = after(mut v[0..1],v[1..2])", "mut v:[u32])->Unit = before(v,mut v)",
                "mut v:Vec[u32])->Unit = before(v[0..1],mut v[1..2])",
                "mut v:Vec[u32])->Unit = before(v.view(),mut v)", "mut p:Pair)->Unit = two(mut p.left,mut p.left[0..1])",
                "mut v:Vec[u32])->u32 = put(mut v,v[0])", "mut v:Vec[u32])->u32 = put(mut v,grow(mut v))",
                "mut v:Vec[u32])->u32 = put(mut v[0..1],grow(mut v))", "mut v:[u32])->Unit = v.set(0,put(mut v,3))",
                "mut v:[u32])->u32 = v[usize(put(mut v,3))]", "mut v:[u32])->u32 = v[usize(put(mut v,3))..2][0]",
                "mut v:Vec[usize])->Unit = any(mut v[v.pop()..1])", "mut v:Vec[usize])->Unit = any(mut v[0..v.pop()])"):
            self.reject(SIGNATURES + f"fn f({body}{MAIN}", "overlapping access to a mutable argument", "loan_conflict")
        # The other loan can also be the whole record or the vector itself.
        for params, call in (
                ("mut xs:[u32],in q:Pair", "mut p.left[0..1],p"), ("in q:Pair,mut xs:[u32]", "p,mut p.left"),
                ("mut q:Pair,mut xs:[u32]", "mut p,mut p.left"), ("mut xs:[u32],mut q:Pair", "mut p.left[0..1],mut p"),
                ("in q:Vec[u32],mut xs:[u32]", "p.left,mut p.left"), ("mut xs:[u32],in q:Vec[u32]", "mut p.left,p.left")):
            self.reject(SIGNATURES + f"fn g({params})->Unit = ()\nfn f(mut p:Pair)->Unit = g({call}){MAIN}",
                        "overlapping access", "loan_conflict")
        for loan in ("mut self.left", "mut self.left[0..1]"):
            self.reject(SIGNATURES + "fn g(in self:Pair,mut xs:[u32])->Unit = ()\n"
                        f"fn f(mut self:Pair)->Unit = g({loan})" + MAIN, "overlapping access", "loan_conflict")
        # An implicit self is a loan as well when the callee takes a view of it.
        for loan in ("mut self", "mut self[0..1]"):
            self.reject("fn g(in self:[u32],mut xs:[u32])->Unit = ()\n"
                        f"fn f(mut self:[u32])->Unit = g({loan})" + MAIN, "overlapping access", "loan_conflict")
        self.compile("fn g(in self:[u32],n:usize,mut xs:[u32])->Unit = ()\n"
                     "fn f(mut self xs:[u32])->Unit = g(self.len,mut xs)" + MAIN)
        self.reject(SIGNATURES + "fn g(in self:[u32],n:u32)->u32 = self[0]\n"
                    "fn f(mut self:[u32])->u32 = g(put(mut self,1))" + MAIN, "overlapping access", "loan_conflict")
        self.compile(SIGNATURES + "fn f(mut p:Pair)->Unit = two(mut p.left,mut p.right[0..p.right.len])" + MAIN)

    def test_no_two_arguments_reach_the_same_storage(self):
        # Proofs rely on this, also for calls from files that nobody verified.
        # Each way to pass an owner meets each other way in both orders.
        ways = [(f"{mode}{kind}", f"{loan}{owner}{part}", owner)
                for mode, loan in (("mut ", "mut "), ("in ", "")) for owner in ("v", "s", "p.left", "p.right", "p")
                for kind, part in ((("Pair", ""),) if owner == "p" else
                                   (("[u32]", ""), ("[u32]", "[0..2]")) + ((("Vec[u32]", ""),) if owner != "s" else ()))]
        accepted = 0
        for (one, first, a), (two, second, b) in itertools.product(ways, repeat=2):
            if "mut [u32]" not in (one, two):
                continue
            (m, t), (n, u) = one.split(), two.split()
            source = f"{SIGNATURES}fn g({m} x:{t},{n} y:{u})->Unit = ()\n" \
                     f"fn f(mut v:Vec[u32],mut s:[u32],mut p:Pair)->Unit = g({first},{second}){MAIN}"
            if a.startswith(b) or b.startswith(a):
                self.reject(source, "overlapping access", "loan_conflict")
            else:
                self.compile(source)
                accepted += 1
        self.assertGreater(accepted, 100)

    def test_a_named_view_blocks_every_write_before_its_last_read(self):
        for mode in ("[u32]", "Vec[u32]"):
            for write in ("v.set(0,1)", "take(mut v)", "take(mut v[1..2])", "let n=put(mut v,1)"):
                for view in ("v[0..1]", "v[0..1][0..1]"):
                    head = SIGNATURES + f"fn f(mut v:{mode})->Unit = {{\n let w={view}\n"
                    source = head + f" {write}\n let m=w.len\n}}" + MAIN
                    issue = self.reject(source, "cannot mutate an owner with a live view", "live_view")
                    self.assertEqual((issue["owner"], issue["view"]), ("v", "w"))
                    self.compile(head + f" let m=w.len\n {write}\n}}" + MAIN)
                    self.compile(head.replace(f"let w={view}\n", f"{{ let w={view} }}\n") + f" {write}\n}}" + MAIN)

    def test_a_function_that_keeps_nothing_can_read_the_bytes(self):
        self.assertEqual(self.outputs(READS), ["abaaa", "200", "10", "bba", "17", "", "2baaa", "bba", "0"])
        kept = "this function could keep bytes that change after the call"
        for callee, call in (
                ("->Bytes = xs", "print_line(g(d))"), ("->Result[Unit,Bytes] = Err(xs)", "let r=g(d)"),
                ("->Box = Box(xs)", "let r=g(d)"), ("->Box = Box(xs)", "let r=Box(d)"),
                (",mut to:Bytes)->Unit = { to=xs }", "g(d,mut b)"), (",mut to:[Bytes])->Unit = to.set(0,xs)", "g(d,mut row)"),
                (",mut to:Vec[Bytes])->Unit = to.push(xs)", "g(d,mut row)"),
                (",mut to:Box)->Unit = { to=Box(xs) }", "g(d,mut box)"),
                (",m:WordMap)->Unit = map_put(m,xs,1)", "g(d,word_map())"), (")->usize = 0", "map_put(word_map(),d,1)"),
                (",size:Size)->usize = size(xs)", "let n=g(d,|x| x.len)"), (")->usize = 0", "let r=join_bytes(d,d)")):
            source = f"""type Box = {{b:Bytes}}
type Size = fn(Bytes)->usize !{{}}
fn g(in xs:[u8]{callee if callee[0] in ",)" else ")" + callee}
fn f(mut d:[u8])->Unit = {{
 let mut b="x"
 let mut box=Box("x")
 let mut row=Vec[Bytes]()
 {call}
}}"""
            self.reject(source + MAIN, kept, "byte_loan")
            # The same call is fine with bytes that never change.
            self.compile(source.replace("mut d:[u8]", "in d:[u8]") + MAIN)
        read = "fn g(in xs:[u8],n:usize)->usize = xs.len\nfn put(mut xs:[u8])->usize = 0\n"
        conflict = "overlapping access to a mutable argument"
        for body, reason in (
                ("mut d:[u8])->usize = g(d,put(mut d))", conflict), ("mut d:[u8])->usize = g(d[put(mut d)..1],2)", conflict),
                ("mut d:[u8])->usize = g(mut d,1)", "Leave out mut and write d"),
                ("mut d:[u16])->usize = g(d,1)", "d is [u16], but this place needs Bytes"),
                ("mut d:[u8])->usize = { let w=d[0..1]\n g(w,1) }", "not Bytes. Copy it"),
                ("mut d:Vec[u8])->usize = g(d,1)", "not Bytes. Copy it"),
                ("mut d:[u8],h:Size)->usize = h(d)", "not Bytes. Copy it")):
            self.reject(f"type Size = fn(Bytes)->usize !{{}}\n{read}fn f({body}{MAIN}", reason)

    def test_a_writable_slice_has_no_other_use(self):
        fixed = "a writable slice has a fixed length"
        kept = "this function could keep bytes that change after the call"
        scratch = "scratch value cannot escape through an outer binding"
        kind = "unsupported parameter type or mode"
        for body, reason in (
                ("mut v:[u32])->Unit = v.push(1)", fixed), ("mut v:[u32])->Unit = v.clear()", fixed),
                ("mut v:[u32])->u32 = v.pop()", fixed),
                ("mut v:[u32])->Unit = { let w=v.view() }", "pass a writable slice by name or take a range"),
                ("mut v:[u32])->Unit = { let w=v }", "v is only lent, so it cannot have a second name"),
                ("mut v:[u32])->Unit = { let mut w=v[0..1] }", "a view must be immutable"),
                ("mut v w:[u32])->Unit = { v=w }", "v always covers the same elements"),
                ("mut v:[u32])->Unit = { v[0]=1 }", "write an element with v.set(0,1)"),
                ("mut v:[u32])->Vec[u32] = v", "v is only lent to this function"),
                ("mut v:[u32])->Vec[u32] = move(v)", "cannot move a borrowed owner"),
                ("in v:[u32])->Unit = v.set(0,1)", "a read-only slice cannot change"),
                ("in v:[u32])->Unit = take(mut v)", "cannot borrow an immutable place"),
                ("in v:Vec[u32])->Unit = take(mut v)", "cannot borrow an immutable place"),
                ("mut v:[u32])->Unit = take(v)", "expected an explicit mut argument"),
                ("mut v:Vec[u32])->Unit = take(v[0..1])", "expected an explicit mut argument"),
                ("mut v:Vec[u32])->u32 = see(mut v)", "a read-only slice cannot take mut"),
                ("mut v:Vec[u32])->u32 = see(mut v[0..1])", "a mut range needs a writable slice parameter"),
                ("mut v:Vec[u32])->u32 = grow(mut v[0..1])", "a mut range needs a writable slice parameter"),
                ("mut v:ByteVec)->Unit = vec_push(mut v[0..1],1)", "a mut range needs a writable slice parameter"),
                ("mut v:[u32])->u32 = grow(mut v)", "writable argument type mismatch"),
                ("mut v:[u8])->Unit = vec_push(mut v,1)", "writable argument type mismatch"),
                ("mut v:Vec[u16])->Unit = take(mut v)", "type mismatch"), ("mut v:ByteVec)->Unit = take(mut v)", "type mismatch"),
                ("mut v:[u16])->Unit = take(mut v[0..1])", "type mismatch"),
                ("mut v:Vec[Vec[u32]])->Unit = any(mut v)", "a slice needs copyable elements"),
                ("mut p:Spot)->Unit = any(mut p.x)", "expected a vector or a writable slice"),
                ("mut v:[Vec[u32]])->Unit = ()", "a slice cannot hold owners"), ("mut v:[Buffer])->Unit = ()", kind),
                ("mut v:[Unit])->Unit = ()", "Unit has no value to pass"),
                ("mut v:[u32])->u32 !{} = 1", "missing effect"),
                ("mut v:[u8])->Bytes = text(v)", kept), ("mut v:[u8])->Bytes = text(v[0..1])", kept),
                ("mut v:[u8])->Bytes = v", "not Bytes. Copy it"),
                ("mut v:[u8])->Bytes = v[0..1]", "not Bytes. Copy it"),
                ("mut v:[Bytes])->Unit = { scratch { v.set(0,number_text(3)) } }", scratch),
                ("mut v:[Bytes])->Unit = { scratch { any(mut v[0..1]) } }", scratch),
                ("mut v:[u32])->Result[Unit,usize] = Ok(take(mut v))", "mutable call requires a statement")):
            self.reject(SIGNATURES + f"fn f({body}{MAIN}", reason)
        self.compile(SIGNATURES + "fn f(mut v:[u32])->Unit = { scratch { any(mut v[0..1])\nv.set(0,1) } }" + MAIN)
        self.reject("type R = {h:Buffer}\nfn f(mut v:[R])->Unit = ()" + MAIN, "cannot contain a resource handle")
        self.reject("fn main(mut src:[u8])->Unit = ()", "expected main(in src:[u8])")
        self.reject("fn g(mut self:[u32])->Unit = ()\nfn f(mut self:[u32])->Unit = g()" + MAIN, "write mut self explicitly")
        self.reject("fn f[T:Copy](mut v:[T])->Unit !{} = v.set(0,v[1])" + MAIN, "missing effect state")

    def test_a_writable_slice_cannot_reach_a_callback_or_a_worker(self):
        self.reject("""use std.option.{Option,map}
fn f(mut v:[usize])->Unit = { let r=map(Some(1),|x| x+v.len) }""" + MAIN, "capture an immutable plain local value",
                    "lambda_capture")
        self.reject("type F = static fn(usize)->Unit !{state}\nfn g(run:F)->Unit = ()\n"
                    "fn f(mut v:[u32])->Unit = ()\nfn h()->Unit = g(f)" + MAIN, "without writable arguments")
        self.reject("fn v(mut xs:[u8],data:Bytes,i:usize)->usize = 0\n"
                    'fn f()->usize = sum_chunks("abc",10,1,1,v)' + MAIN, "expected visitor(T,Bytes,usize)->usize")
        self.reject("fn v(in xs:[u32],data:Bytes,i:usize)->usize = 0\n"
                    'fn f(mut xs:[u32])->usize = sum_chunks("abc",10,1,xs,v)' + MAIN, "mutable resource in visitor context")
        self.reject('fn v(mut xs:[u8],i:usize)->Bytes = ""\n'
                    "fn f(mut xs:[u8])->Bool = run_copies(1,buffer(),words(0),xs,v)" + MAIN, "expected visitor(T,usize)->Bytes")

    def test_the_verifier_receives_the_mode(self):
        source = """fn put(mut xs:[u8],i:usize,x:u8)->Unit !{state} requires i<xs.len ensures xs[i]==x = xs.set(i,x)
fn size(in xs:[u8])->usize ensures out==xs.len = xs.len
fn peek(mut xs:[u8])->usize ensures out==xs.len = size(xs)
fn main()->Unit = {
 let mut v=Vec[u8]()
 v.push(1)
 put(mut v[0..1],0,7)
 print_num(peek(mut v))
}
"""
        entry = self.work / "main.slop"
        entry.write_text(source)
        command = [compiler_path(), "--project", ROOT, "--focus", "put", "--json", "--file", entry, "--proof-input"]
        run = subprocess.run(command, capture_output=True, check=True, timeout=15)
        put, _, peek, main = (item["node"] for item in json.loads(run.stdout)["definitions"])
        group = put[6][5]
        self.assertEqual([group[0], group[5][4], group[6][4]], ["exclusive_slice", "xs", "u8"])
        method = put[-1]
        self.assertEqual([method[0], method[5][0], method[5][3], method[6][4]], ["method", "borrow_mut", "0Vu8", "set"])
        loan = main[-1][-2][6]
        self.assertEqual([loan[0], loan[3], loan[5][0], loan[5][3]], ["slice", "0Vu8", "borrow_mut", "0Vu8"])
        # A read as Bytes keeps the slice type. Nothing marks the conversion.
        self.assertEqual([peek[-1][0], *peek[-1][6][:1], peek[-1][6][3]], ["call", "variable", "0Vu8"])


if __name__ == "__main__":
    unittest.main()
