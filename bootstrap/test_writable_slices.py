"""Writable slices: which loans compile, what they change and which calls the checker refuses."""

import itertools
import json
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from bootstrap.program_test import ROOT, STRICT, build_c
from bootstrap.sources import compiler_path


ZIG = os.environ.get("ZIG", "zig")
SANITIZERS = ("-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-g")


def seed_values():
    """Replay an explicit list, or count consecutive seeds from the first one."""
    if "SLOP_FUZZ_SEEDS" in os.environ:
        values = os.environ["SLOP_FUZZ_SEEDS"].replace(",", " ").split()
        if not values:
            raise ValueError("SLOP_FUZZ_SEEDS needs at least one seed")
        return tuple(map(int, values))
    first = int(os.environ.get("SLOP_FUZZ_SEED", "472019"))
    count = int(os.environ.get("SLOP_FUZZ_COUNT", "1"))
    if count < 1:
        raise ValueError("SLOP_FUZZ_COUNT must be positive")
    return range(first, first + count)


def build_variants(work, code, *extra):
    """Build the same translation three ways for the encoder and ownership tests."""
    builds = []
    for name, flags in (("debug", ("-O0",)), ("optimized", ("-O2",)),
                        ("sanitized", ("-O1", "-fno-omit-frame-pointer", *SANITIZERS))):
        exe = work / name
        build_c(exe, code, *extra, *flags, timeout=120)
        builds.append(exe)
    return builds


def run_variant(exe, data):
    asan = "halt_on_error=1:abort_on_error=1"
    if sys.platform == "linux":
        asan += ":detect_leaks=1"
    return subprocess.run([exe], cwd=exe.parent, input=data, capture_output=True, timeout=30,
                          env=dict(os.environ, ASAN_OPTIONS=asan, UBSAN_OPTIONS="print_stacktrace=1:halt_on_error=1"))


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
fn store[T:Copy](mut xs:[T],i:usize,x:T)->Unit = xs.set(i,x)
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

# Both ownership tests keep one live state through a long stream of edits.
# For a shorter prefix, also reconstruct each edit from its on-disk image
# and cut the power before every step, including the final acknowledgement.
SIM = """use std.sim.{Sim,sim,place,peek,steps,crash_after,crashed,cut_power,save_sim,work}
"""
RESTARTS = """
fn commit(s:Sim,op:Bytes)->Unit = {
  let mut state=restore(peek(s,"state"))
  let reply=change(s,mut state,op)
  if crashed(s) { return () }
  match save_sim(s,"state",image(state)) {
    Ok(_)=>{ let acknowledged=work(s,"ack") },
    Err(_)=>assert(crashed(s),"unexpected save error")
  }
}
fn recover(before after op:Bytes)->Unit = {
  let clean=sim(0)
  place(clean,"state",before)
  commit(clean,op)
  let count=steps(clean)
  assert(count>1 && peek(clean,"state")==after,"replayed edit")
  for cut in 0..count {
    let s=sim(0)
    place(s,"state",before)
    crash_after(s,cut)
    commit(s,op)
    assert(crashed(s) && steps(s)==cut+1,"missed crash")
    cut_power(s)
    // Only the last crash comes after the directory sync.
    let committed=cut+1==count
    assert(peek(s,"state")==(if committed then after else before),"torn checkpoint")
    if !committed { commit(s,op) }
    cut_power(s)
    let fresh=restore(peek(s,"state"))
    assert(image(fresh)==after,"recovery changed the edit")
  }
}
fn main(in data:[u8])->Unit = {
  let start=1+widen(data[0])
  let mut state=restore(data[1..start])
  let s=sim(0)
  for i in 0..(data.len-start)/3 {
    let at=start+i*3
    let op=data[at..at+3]
    let before=if i<20 then image(state) else ""
    write_byte(change(s,mut state,op))
    let after=image(state)
    print_line(after)
    if i<20 { recover(before,after,op) }
  }
}
"""


def check_restarts(test, work, code, generate):
    builds = build_variants(work, code, *STRICT)
    for seed in seed_values():
        with test.subTest(seed=seed):
            data, expected = generate(random.Random(seed))
            for exe in builds:
                with test.subTest(build=exe.name):
                    ran = run_variant(exe, data)
                    test.assertEqual((ran.returncode, ran.stderr), (0, b""))
                    test.assertEqual(ran.stdout, expected)


def slice_edits(rng):
    width = rng.randrange(9, 24)
    n = 4*width
    grid = bytearray(rng.randbytes(n))
    data, expected = bytearray([n]) + grid, bytearray()
    # Guarantee empty halves, a merge across several runs, and both row orders.
    ops = [(0, 0, 3), (0, n, 5), (0, n//2, 7), (1, 0, 3), (1, 2, 1), (2, 1, n-1), (2, n, n)]
    for _ in range(500):
        op = rng.randrange(3)
        if op == 0:
            ops.append((op, rng.randrange(n+1), rng.randrange(256)))
        elif op == 1:
            ops.append((op, *rng.sample(range(4), 2)))
        else:
            ops.append((op, *sorted(rng.choices(range(n+1), k=2))))
    for op, i, j in ops:
        data.extend((op, i, j))
        if op == 0:
            grid[:i] = bytes((x+j) % 256 for x in grid[:i])
            grid[i:] = bytes(x ^ j for x in grid[i:])
        elif op == 1:
            for k in range(width):
                grid[j*width+k] = (grid[j*width+k] + grid[i*width+k]) % 256
        else:
            grid[i:j] = sorted(grid[i:j])
        expected.extend(b"\0" + grid + b"\n")
    return data, expected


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
        build_c(exe, self.compile(source), "-O1", *STRICT, *flags, timeout=120)
        return exe

    def outputs(self, source, *args):
        run = subprocess.run([self.build(source, *SANITIZERS), *args], capture_output=True, timeout=30)
        self.assertEqual((run.returncode, run.stderr), (0, b""))
        return run.stdout.decode().splitlines()

    def test_disjoint_edits_survive_each_crash_and_restart(self):
        source = """
use std.sort.{sort_by}
use std.map.{by_usize}
type State = {cells:Vec[usize]}
fn restore(data:Bytes)->State = {
  let mut v=Vec[usize]()
  for i in 0..data.len { v.push(widen(data[i])) }
  State(move(v))
}
fn image(in state:State)->Bytes = {
  let b=buffer()
  for i in 0..state.cells.len { buf_push(b,u8(state.cells[i])) }
  buf_bytes(b)
}
fn split(s:Sim,mut a b:[usize],delta:usize)->Unit = {
  for i in 0..a.len { a.set(i,(a[i]+delta)%256) }
  if !work(s,"second half") { return () }
  for i in 0..b.len { b.set(i,b[i]^delta) }
}
fn add(s:Sim,in a:[usize],mut b:[usize])->Unit = {
  for k in 0..a.len {
    if k==a.len/2 && !work(s,"second row half") { return () }
    b.set(k,(b[k]+a[k])%256)
  }
}
fn change(s:Sim,mut state:State,op:Bytes)->u8 = {
  let i=widen(op[1])
  let j=widen(op[2])
  let n=state.cells.len
  let w=n/4
  if op[0]==0 {
    split(s,mut state.cells[0..i],mut state.cells[i..n],j)
  } else if op[0]==1 {
    if i<j || j<i { add(s,state.cells[i*w..(i+1)*w],mut state.cells[j*w..(j+1)*w]) }
  } else {
    sort_by(mut state.cells[i..j],by_usize)
  }
  0
}
"""
        code = self.compile(SIM + source + RESTARTS, "--std-root", ROOT / "std")
        check_restarts(self, self.work, code, slice_edits)

    def test_indexed_loans_and_wide_values_match_snapshots_under_growth(self):
        source = """type Big = {a:usize,b:usize,c:usize,d:usize,e:usize}
fn change(mut r:Big,x:usize)->usize = {
 r.a=x
 x
}
fn grow(mut xs:Vec[Big],x:usize)->usize = {
 xs.push(Big(x,1,2,3,4))
 x
}
fn observe(r:Big,x:usize)->usize = r.a*1000+x
fn add[T](mut xs:Vec[T],x:T)->Unit = xs.push(x)
fn main()->Unit = {
 let mut r=Big(3,1,2,3,4)
 let mut xs=Vec[Big]()
 let mut rows=Vec[Vec[usize]]()
 let mut logs=Vec[ByteVec]()
 for i in 0..8 {
  rows.push(Vec[usize]())
  logs.push(byte_vec())
  xs.push(r)
 }
 for k in 0..argc() {
  let x=parse_num(arg(k))
  let i=x%8
  print_num(observe(r,change(mut r,x)))
  print_num(observe(xs[i],grow(mut xs,x)))
  print_num(observe(xs[i],change(mut xs[i],x)))
  add(mut rows[i],x)
  vec_extend(mut logs[i],arg(k))
  xs[i].b=rows[i].len
  print_num(xs[i].b)
 }
 for i in 0..8 {
  print_line(vec_bytes(logs[i]))
  for j in 0..rows[i].len { print_num(rows[i][j]) }
 }
}
"""
        rng = random.Random(9401)
        args = [str(rng.randrange(1000)) for _ in range(512)]
        expected, rows, slots, value = [], [[] for _ in range(8)], [3]*8, 3
        for arg in args:
            x = int(arg)
            i = x % 8
            rows[i].append(arg)
            expected.extend(map(str, (1000*value+x, 1000*slots[i]+x, 1000*slots[i]+x, len(rows[i]))))
            slots[i] = value = x
        for row in rows:
            expected.extend(["".join(row), *row])
        self.assertEqual(self.outputs(source, *args), expected)

    def test_indexed_loans_protect_the_entire_vector(self):
        prefix = """fn both(mut x y:ByteVec)->Unit = ()
fn read(in x:ByteVec,mut y:ByteVec)->Unit = ()
fn write(mut x:ByteVec,in rows:Vec[ByteVec])->Unit = ()
fn change(mut xs:Vec[ByteVec])->usize = {
 xs.clear()
 0
}
fn main()->Unit = {
 let mut rows=Vec[ByteVec]()
 rows.push(byte_vec())
 rows.push(byte_vec())
"""
        for bad in ("both(mut rows[0],mut rows[1])", "read(rows[0],mut rows[1])",
                    "write(mut rows[0],rows)", "vec_extend(mut rows[0],rows[1])",
                    "vec_extend(mut rows[0],number_text(change(mut rows)))",
                    "vec_clear(mut rows[change(mut rows)])", "vec_push(mut rows[0],narrow(rows.len))"):
            with self.subTest(bad=bad):
                self.reject(prefix+bad+"\n}", "", "loan_conflict")
        self.reject(prefix+"let v=vec_view(rows[1])\nvec_clear(mut rows[0])\nprint_view(v)\n}", "", "live_view")
        self.reject(prefix+"let x=move(rows)\nvec_clear(mut rows[0])\n}", "", "use_after_move")
        self.reject(prefix+"vec_clear(mut rows[false])\n}", "type mismatch")
        self.reject(prefix+"let n=vec_len(mut rows[0])\n}", "writable parameter")
        self.reject(prefix+"let x=move(rows)\nvec_clear(mut x[0])\n}", "", "borrow_mode")
        self.reject("""type Row = {s:Bytes}
fn save(mut r:Row)->Unit = { r.s=number_text(1) }
fn main()->Unit = {
 let mut rows=Vec[Row]()
 rows.push(Row("a"))
 scratch { save(mut rows[0]) }
}
""", "scratch value cannot escape")

    def test_fallible_index_and_value_do_not_replay_or_commit_a_write(self):
        source = """type Data = {rows:Vec[Vec[usize]],other:Vec[Vec[usize]]}
type P = {n:usize}
fn step(n:usize,fail:usize)->Result[usize,Bytes] = {
 print_num(n)
 if n==fail then Err("stop") else Ok(0)
}
fn set(mut xs:[usize],n:usize)->Unit = xs.set(0,n)
fn update(mut d:Data,mut ps:Vec[P],fail:usize)->Result[Unit,Bytes] = {
 set(mut d.rows[step(1,fail)?],d.other[0][step(2,fail)?])
 ps[step(3,fail)?].n=step(4,fail)?
 Ok()
}
fn main()->Unit = {
 for fail in 1..6 {
  let mut d=Data(Vec[Vec[usize]](),Vec[Vec[usize]]())
  d.rows.push(Vec[usize]())
  d.rows[0].push(10)
  d.other.push(Vec[usize]())
  d.other[0].push(20)
  let mut ps=Vec[P]()
  ps.push(P(7))
  match update(mut d,mut ps,fail) { Ok => (), Err(e) => print_line(e) }
  print_num(d.rows[0][0]+ps[0].n)
 }
}
"""
        self.assertEqual(self.outputs(source), [
            "1", "stop", "17", "1", "2", "stop", "17", "1", "2", "3", "stop", "27",
            "1", "2", "3", "4", "stop", "27", "1", "2", "3", "4", "20"])

    def test_indexed_loan_bounds_and_evaluation_order(self):
        source = """fn index(i:usize)->usize = {
 print_num(i)
 i
}
fn text()->Bytes = {
 print_line("value")
 "ok"
}
fn main()->Unit = {
 let mut rows=Vec[Vec[u8]]()
 rows.push(Vec[u8]())
 vec_extend(mut rows[index(parse_num(arg(0)))],text())
 print_line(vec_bytes(rows[0]))
}
"""
        exe = self.build(source, *SANITIZERS)
        for i in (0, 1, 1000):
            run = subprocess.run([exe, str(i)], capture_output=True, timeout=10)
            self.assertEqual(run.returncode, 2 if i else 0, run.stderr)
            self.assertEqual(run.stdout, f"{i}\n".encode() if i else b"0\nvalue\nok\n")
            if i:
                self.assertIn(b"index", run.stderr)

    def test_reads_before_replacement_and_growth_match_a_list(self):
        # Repeated growth moves the array under ASan. Every push must have
        # copied its argument by the time the allocator sees the old array.
        source = """fn step(mut v:[usize],i j:usize)->Unit = v.set(i,v[j]+1)
fn main()->Unit = {
 let mut v=Vec[usize]()
 v.push(1)
 for k in 0..argc()/3 {
  let op=parse_num(arg(k*3))
  let i=parse_num(arg(k*3+1))
  let j=parse_num(arg(k*3+2))
  if op==0 then v.push(v[i]) else if op==1 then v.set(i,v[i]+1)
  else if op==2 then step(mut v,i,j) else v.set(v.len-1,v[j])
  print_num(v[i])
 }
 for i in 0..v.len { print_num(v[i]) }
}
"""
        rng = random.Random(603)
        args, expected, items = [], [], [1]
        for _ in range(1600):
            op, i, j = rng.randrange(4), rng.randrange(len(items)), rng.randrange(len(items))
            args.extend(map(str, (op, i, j)))
            if op == 0:
                items.append(items[i])
            elif op == 1:
                items[i] += 1
            elif op == 2:
                items[i] = items[j]+1
            else:
                items[-1] = items[j]
            expected.append(items[i])
        self.assertEqual(list(map(int, self.outputs(source, *args))), expected + items)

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

    def test_disjoint_ranges_share_storage_through_one_call(self):
        source = """
type Page = {bytes:ByteVec}
fn paint[T:Copy](mut a b:[T],x y:T)->Unit = {
  for i in 0..a.len { a.set(i,x) }
  for i in 0..b.len { b.set(i,y) }
}
fn split(mut v:[u8],i:usize)->Unit = paint(mut v[0..i],mut v[i..v.len],65,66)
fn guarded(mut v:[u8],a b c d:usize)->Unit = {
  if b<=c || d<=a || a==b || c==d {
    paint(mut v[a..b],mut v[c..d],67,68)
  }
}
fn main()->Unit = {
  let mut p=Page(byte_vec())
  paint(mut p.bytes[0..0],mut p.bytes[0..0],65,66)
  vec_extend(mut p.bytes,"abcdef")
  split(mut p.bytes,3)
  print_line(p.bytes)
  guarded(mut p.bytes,4,6,1,3)
  print_line(p.bytes)
  guarded(mut p.bytes,3,3,2,5)
  print_line(p.bytes)
  paint(mut p.bytes[0..p.bytes.len/2],mut p.bytes[p.bytes.len/2..p.bytes.len],69,70)
  print_line(p.bytes)
  let mut v=Vec[usize]()
  for i in 0..5 { v.push(i) }
  paint(mut v[03..5],mut v[0..2],11,22)
  paint(mut v[v.len..v.len],mut v[2..3],44,33)
  for i in 0..v.len { print_num(v[i]) }
}
"""
        self.assertEqual(self.outputs(source), ["AAABBB", "ADDBCC", "ADDDDC", "EEEFFF",
                                                "22", "22", "33", "11", "11"])

    def test_a_read_and_a_write_can_share_storage(self):
        source = """
type Grid = {cells:Vec[usize],text:ByteVec}
fn add(in a:[usize],mut b:[usize])->Unit = { for i in 0..a.len { b.set(i,b[i]+a[i]) } }
fn onto(mut b:[usize],in a:[usize])->Unit = add(a,mut b)
fn around(in a:[usize],mut b:[usize],in c:[usize])->Unit = { b.set(0,a.len*10+c.len) }
fn bytes(src:Bytes,mut dst:[u8])->Unit = { for i in 0..src.len { dst.set(i,src[i]) } }
fn below(mut g:Grid,w h:usize)->Unit = {
  for i in 0..h { for j in i+1..h { add(g.cells[i*w..(i+1)*w],mut g.cells[j*w..(j+1)*w]) } }
}
fn pair(mut v:[usize],w i j:usize)->Unit = {
  if i<j { onto(mut v[w*j..w*j+w],v[i*w..i*w+w]) }
}
fn show(in v:[usize])->Unit = {
  for i in 0..v.len { print_bytes(join_bytes(number_text(v[i])," ")) }
  print_line("")
}
fn main()->Unit = {
  let mut g=Grid(Vec[usize](),byte_vec())
  for i in 0..6 { g.cells.push(i+1) }
  add(g.cells[0..3],mut g.cells[3..6])
  show(g.cells)
  onto(mut g.cells[0..2],g.cells[4..g.cells.len])
  show(g.cells)
  around(g.cells[0..2],mut g.cells[2..5],g.cells[5..6])
  show(g.cells)
  below(mut g,2,3)
  show(g.cells)
  pair(mut g.cells,2,0,2)
  pair(mut g.cells,2,2,0)
  show(g.cells)
  vec_extend(mut g.text,"abcdef")
  bytes(g.text[0..g.text.len/2],mut g.text[g.text.len/2..g.text.len])
  print_line(g.text)
}
"""
        # Follow the same steps on lists.
        self.assertEqual(self.outputs(source), ["1 2 3 5 7 9 ", "8 11 3 5 7 9 ", "8 11 21 5 7 9 ",
                                                "8 11 29 16 44 36 ", "8 11 29 16 52 47 ", "abcabc"])

    def test_row_bounds_need_a_proof_that_they_are_apart(self):
        head = SIGNATURES + """
fn add(in a:[u32],mut b:[u32])->Unit = ()
fn tick(mut i:usize)->usize = { i=0
 i }
fn f(mut v:Vec[u32],w h i j:usize)->Unit = {
"""
        for body in (
                "two(mut v[i*w..(i+1)*w],mut v[(i+1)*w..(i+2)*w])", "two(mut v[i*w..i*w+w],mut v[w*(1+i)..v.len])",
                "add(v[0..i],mut v[i..v.len])", "add(v[(i+1)*w*2..v.len],mut v[i*w*2..w*2*i+2*w])",
                "if i<j { add(v[i*w..(i+1)*w],mut v[j*w..(j+1)*w]) }",
                "if h>0 && j>=i+1 { add(v[j*w..(j+1)*w],mut v[i*w..(i+1)*w]) }",
                "if i<j || j<i { add(v[i*w..(i+1)*w],mut v[j*w..(j+1)*w]) }",
                "for k in i+1..h { add(v[i*w..(i+1)*w],mut v[k*w..(k+1)*w]) }",
                "for k in 0..i { add(v[i*w..(i+1)*w],mut v[k*w..(k+1)*w]) }"):
            with self.subTest(body=body):
                self.compile(head + body + "\n}" + MAIN, "--no-verify")
        for body in (
                "add(v[0..i+1],mut v[i..v.len])", "add(v,mut v[0..1])", "add(v[0..1],mut v)",
                "add(v[i*w..(i+1)*w],mut v[j*w..(j+1)*w])", "two(mut v[i*w..(i+1)*w],mut v[j*w..(j+1)*w])",
                "if i<=j { add(v[i*w..(i+1)*w],mut v[j*w..(j+1)*w]) }",
                "if i<j { add(v[i*w..(i+2)*w],mut v[j*w..(j+1)*w]) }",
                "if i<j { add(v[i*w..(i+1)*w],mut v[j*h..(j+1)*h]) }",
                "if i<j || h>0 { add(v[i*w..(i+1)*w],mut v[j*w..(j+1)*w]) }",
                "if i<j { () } else { add(v[i*w..(i+1)*w],mut v[j*w..(j+1)*w]) }",
                "for k in i..h { add(v[i*w..(i+1)*w],mut v[k*w..(k+1)*w]) }",
                "let mut k=i\n for m in k+1..h { k=k+1\n add(v[k*w..(k+1)*w],mut v[m*w..(m+1)*w]) }",
                "let mut k=i\n if k<j { k=j\n add(v[k*w..(k+1)*w],mut v[j*w..(j+1)*w]) }",
                "let mut k=i\n add(v[0..tick(mut k)],mut v[k..v.len])",
                "add(v[0..i*%w],mut v[i*w..v.len])", "add(v[0..i/2*2+1],mut v[i..v.len])",
                "add(v[0..i*1048576],mut v[i*1048575..v.len])", "add(v[0..j][0..i],mut v[j..v.len])"):
            with self.subTest(body=body):
                result = self.translate(head + body + "\n}" + MAIN, "--no-verify")
                self.assertEqual((result.returncode, result.stdout), (1, b""))
                self.assertEqual(json.loads(result.stderr)["code"], "loan_conflict")

    def test_literal_splits_agree_with_sets_of_writable_indices(self):
        ranges = list(itertools.combinations_with_replacement(range(4), 2))
        for (a, b), (c, d) in itertools.product(ranges, repeat=2):
            args = f"mut v[{a}..{b}],mut v[{c}..{d}]"
            with self.subTest(args=args):
                source = SIGNATURES + f"fn f(mut v:[u32])->Unit = two({args})" + MAIN
                if set(range(a, b)).isdisjoint(range(c, d)):
                    self.compile(source, "--no-verify")
                else:
                    self.reject(source, "cannot prove these ranges are disjoint", "loan_conflict")

    def test_split_requires_stable_bounds_and_every_pair_must_be_disjoint(self):
        head = SIGNATURES + """
fn three(mut a b c:[u32])->Unit = ()
fn tick(mut i:usize)->usize = { i=0
 i }
fn between(mut a:[u32],n:usize,mut b:[u32])->Unit = ()
fn f(mut v:Vec[u32],mut i:usize,j:usize)->Unit = {
"""
        for body in (
                "two(mut v[0..i],mut v[j..v.len])",
                "two(mut v[0..10],mut v[02..12])",
                "two(mut v[0..i+1],mut v[i..v.len])",
                "two(mut v[0..i],mut v[tick(mut i)..v.len])",
                "between(mut v[0..i],tick(mut i),mut v[i..v.len])",
                "if i<=j || j==3 { two(mut v[0..i],mut v[j..v.len]) }",
                "if i<=j { i=j+1\n two(mut v[0..i],mut v[j..v.len]) }",
                "if i<=j then () else two(mut v[0..i],mut v[j..v.len])",
                "three(mut v[0..2],mut v[2..4],mut v[1..2])"):
            with self.subTest(body=body):
                source = head + body + "\n}" + MAIN
                self.reject(source, "cannot prove these ranges are disjoint", "loan_conflict")
                result = self.translate(source, "--no-verify")
                self.assertEqual((result.returncode, result.stdout), (1, b""))
                self.assertEqual(json.loads(result.stderr)["code"], "loan_conflict")

    def test_overlapping_loans(self):
        for body in (
                "mut v:Vec[u32])->Unit = two(mut v,mut v)", "mut v:Vec[u32])->Unit = two(mut v[0..2],mut v[1..2])",
                "mut v:[u32])->Unit = two(mut v,mut v)", "mut v:[u32])->Unit = two(mut v[0..2],mut v[1..2])",
                "mut v:Vec[u32])->Unit = after(mut v,v)", "mut v:Vec[u32])->Unit = before(v,mut v)",
                "mut v:[u32])->Unit = after(mut v[0..2],v[1..2])", "mut v:[u32])->Unit = before(v,mut v)",
                "mut v:Vec[u32])->Unit = before(v[0..2],mut v[1..2])",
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

    def test_set_can_read_the_length_of_its_own_slice(self):
        # Slop reads the length, then runs both arguments from left to right.
        source = """fn next(mut n:usize)->usize = {
 n=n+1
 n
}
fn mix(mut xs:[u32],mut n:usize)->Unit = xs.set(xs.len-next(mut n),u32(next(mut n)*100+xs.len))
fn close(mut self:[u32])->Unit = self.set(self.len-1,u32(self.len))
fn main()->Unit = {
 let mut v=Vec[u32]()
 for i in 0..5 { v.push(1) }
 let mut n=parse_num(arg(0))
 mix(mut v[1..5],mut n)
 close(mut v[0..2])
 for i in 0..v.len { print_num(v[i]) }
 close(mut v[n..n])
}
"""
        code = self.compile(source).decode()
        # The index is stored before the value runs, so the arguments keep their order.
        self.assertRegex(code, r"\((t_\d+) = sub\(v_self\.len, \(\(size_t\)1\)\), SL_SLICE_SET\(uint32_t, slot_self, \(\1\), ")
        self.assertRegex(code, r"\((t_\d+) = sub\(v_xs\.len, sl_0_next\(&v_n\)\), SL_SLICE_SET\(uint32_t, slot_xs, \(\1\), ")
        exe = self.build(source, *SANITIZERS)
        for n, row in ((0, [1, 2, 1, 1, 204]), (1, [1, 2, 1, 304, 1]), (2, [1, 2, 404, 1, 1])):
            run = subprocess.run([exe, str(n)], capture_output=True, timeout=10)
            # An empty slice has no last element, so the final call stops.
            self.assertEqual((run.returncode, run.stdout.split()), (2, [b"%d" % x for x in row]))
            self.assertIn(b"subtraction underflow", run.stderr)
        # Plain arguments can read the receiver before the method writes.
        for body in ("mut v:Vec[u32])->Unit = v.set(v.len-1,0)", "mut p:Pair)->Unit = p.left.set(p.left.len-1,0)",
                     "mut v:Vec[u32])->Unit = v.set(0,u32(v.len))", "mut v:Vec[Vec[u32]])->Unit = v[0].set(v[0].len-1,0)",
                     "mut b:Raw)->Unit = b.data.set(b.data.len-1,0)", "mut v:[u32])->Unit = v.set(v.len-1,v[0])",
                     "mut v:Vec[Spot])->Unit = v.set(0,Spot(v[0].x,1))", "mut p:Pair)->Unit = p.left.push(p.left[0])"):
            self.compile("type Raw = {data:ByteVec}\n" + SIGNATURES + f"fn f({body}{MAIN}")
        for body in ("mut v:[u32])->u32 = put(mut v,u32(v.len))", "mut v:[u32])->Unit = v.set(0,put(mut v,u32(v.len)))",
                     "mut p:Pair)->Unit = p.left.push(grow(mut p.left))",
                     "mut v:Vec[u32])->Unit = v.set(usize(grow(mut v)),v[0])",
                     "mut v:Vec[u32])->Unit = v.push(if false then v.pop() else v[0])"):
            self.reject("type Raw = {data:ByteVec}\n" + SIGNATURES + f"fn f({body}{MAIN}", "overlapping access", "loan_conflict")

    def test_a_conflict_shows_the_line_to_write_first(self):
        start = "overlapping access to a mutable argument. "
        for params, call, owner, advice in (
                ("mut v:[u32],k:u32", "store(mut v,1,v[0]+%k)", "v", "let x=v[0]+%k first, then store(mut v,1,x)"),
                ("mut v:Vec[u32]", "store(mut v,v.len-1,1)", "v", "let x=v.len-1 first, then store(mut v,x,1)"),
                ("mut p:Pair", "p.left.push(p.left.pop())", "p.left", "let x=p.left.pop() first, then p.left.push(x)"),
                ("mut v:Vec[u32]", "v.push(v.pop())", "v", "let x=v.pop() first, then v.push(x)"),
                # The new name must be free in the whole function, even if the call doesn't use it.
                ("mut v:[u32],x:u32", "store(mut v,0,v[1]+x)", "v", "let y=v[1]+x first, then store(mut v,0,y)"),
                ("mut v:[u32],x:usize", "store(mut v,1,v[0])", "v", "let y=v[0] first, then store(mut v,1,y)"),
                ("mut v:[u32],x y value:u32", "store(mut v,0,v[1])", "v", "let value2=v[1] first, then store(mut v,0,value2)"),
                # A literal takes its type from the call.
                ("mut v:[u32]", "store(mut v,0,if v[1]==0 then 1 else 2)", "v",
                 "let x:u32=if v[1]==0 then 1 else 2 first, then store(mut v,0,x)"),
                ("mut v:[usize]", "store(mut v,0,if v[1]==0 then 1 else 2)", "v", "let x=if v[1]==0 then 1 else 2 first, then store(mut v,0,x)"),
                ("mut v:[u32]", "store(mut v,0,if v[1]==0 then v[2] else 2)", "v",
                 "let x=if v[1]==0 then v[2] else 2 first, then store(mut v,0,x)")):
            with self.subTest(call=call):
                source = SIGNATURES + f"fn f({params})->Unit = {{\n CALL\n}}{MAIN}"
                issue = self.reject(source.replace("CALL", call), "", "loan_conflict")
                self.assertEqual(issue["message"], f"{start}{owner} is already lent. Write {advice}")
                first, then = advice.split(" first, then ")
                self.compile(source.replace("CALL", f"{first}\n {'let n=' * call.startswith('let')}{then}"))
        for params, call, owner, advice in (
                ("mut v:[u32]", "two(mut v,mut v)", "v", ""), ("mut v:[u32]", "after(mut v,v)", "v", ""),
                ("mut p:Pair", "two(mut p.left,mut p.left)", "p.left", ""),
                ("mut v:Vec[Spot]", "store(mut v,0,Spot(v[0].x,1))", "v", ". Bind this argument with let before the call"),
                ("mut v:[u32]", "store(mut v,0,\n  v[1])", "v", ". Bind this argument with let before the call")):
            with self.subTest(call=call):
                source = SIGNATURES + f"fn f({params})->Unit = CALL{MAIN}"
                issue = self.reject(source.replace("CALL", f"{{\n {call}\n}}"), "", "loan_conflict")
                self.assertEqual(issue["message"], f"{start}{owner} is already lent{advice}")
                # A function without braces has no place for a let yet.
                issue = self.reject(source.replace("CALL", call), "", "loan_conflict")
                self.assertEqual(issue["message"], f"{start}{owner} is already lent{'. Use a block here' * bool(advice)}{advice}")

        # Checking the range can fail before the read. Do not reverse them.
        source = SIGNATURES + "fn f(mut v:[u32])->u32 = put(mut v[0..2],v[3])" + MAIN
        self.assertEqual(self.reject(source, "", "loan_conflict")["message"], start + "v is already lent")

    def test_the_advice_takes_a_name_that_is_free(self):
        source = SIGNATURES + "fn f(mut v:[u32])->Unit = {\n store(mut v,0,v[1])\n store(mut v,1,v[2])\n if v[0]>1 { let value=3\n }\n store(mut v,2,v[0])\n}" + MAIN
        for name, line, then in (("x", "v[1]", "store(mut v,0,x)"), ("y", "v[2]", "store(mut v,1,y)"), ("value2", "v[0]", "store(mut v,2,value2)")):
            message = self.reject(source, "", "loan_conflict")["message"]
            self.assertTrue(message.endswith(f". Write let {name}={line} first, then {then}"), message)
            source = source.replace(then.replace(name, line), f"let {name}={line}\n {then}")
        self.compile(source)
        # A lambda can't reuse a name of the function around it either.
        source = """type Go = fn(usize)->usize !{alloc,state}
fn run(go:Go)->Unit = ()
fn f(x:usize)->Unit = run(|i| {
 let mut q=Vec[usize]()
 q.push(q.pop())
 i
})
""" + MAIN
        self.reject(source, ". Write let y=q.pop() first, then q.push(y)", "loan_conflict")
        self.compile(source.replace("q.push(q.pop())", "let y=q.pop()\n q.push(y)"))

        # The lambda may also follow the conflicting call.
        source = """type Step = fn(usize)->usize !{}
fn apply(x:usize,f:Step)->usize = f(x)
fn main()->usize = {
 let mut v=Vec[usize]()
 v.push(v.pop())
 apply(0,|x| x)
}
"""
        self.reject(source, ". Write let y=v.pop() first, then v.push(y)", "loan_conflict")
        self.compile(source.replace("v.push(v.pop())", "let y=v.pop()\n v.push(y)"))

    def test_the_advice_never_changes_what_a_program_does(self):
        """Follow the advice word for word and compare the output with arguments that run from left to right."""
        prefix = """type Maybe = Some(usize) | None
fn bump(mut n:usize)->usize = {
 n=n+1
 n
}
fn show(n:usize)->usize = {
 print_num(n)
 n
}
fn next(n:usize)->usize !{} = n+1
fn later(n:usize)->usize = n+1
fn pick(n:usize)->Maybe = if n>1 then None else Some(n)
fn put(mut v:[usize],i x:usize)->usize = {
 v.set(i,x)
 x
}
fn step(mut v:[usize],x:usize)->Bool = {
 v.set(0,v.len+x)
 v.set(1,x+1)
 true
}
fn join(x:usize,mut v:[usize],y:usize)->usize = {
 v.set(0,x*10+y)
 x
}
fn mix(mut v:[usize],n x:usize)->usize = {
 v.set(n,x)
 n
}
"""
        order = ". Bind the arguments with let from left to right, then make the call"
        here = ". Use a block here"
        # The rows start with v=[1,2,3] and n=0. Each gives the line, the advice, the corrected line and the output.
        rows = (
            # An earlier argument changes or prints something, or could do that.
            ("n=put(mut v,bump(mut n),v[n])", order, "let a=bump(mut n)\n let b=v[n]\n n=put(mut v,a,b)", "1 2 3 2"),
            ("n=bump(mut n) |> join(mut v,v[n])", order, "let a=bump(mut n)\n let b=v[n]\n n=a |> join(mut v,b)", "12 2 3 1"),
            # An argument that changes n can't move ahead of one that reads it.
            ("n=mix(mut v,n,v[bump(mut n)])", order, "let a=n\n let b=v[bump(mut n)]\n n=mix(mut v,a,b)", "2 2 3 0"),
            ("n=mix(mut v[n..3],0,v[bump(mut n)])", "", None, None),
            ("rows[bump(mut n)].push(rows[n].pop())", "", None, None),
            ("n=bump(mut n)+put(mut v,2,v[n])", "", None, None),
            ("n=join(bump(mut n),mut w,put(mut v,2,v[n]))", "", None, None),
            # Nothing here can notice the let.
            ("n=n+put(mut v,2,v[n])", ". Write let x=v[n] first, then put(mut v,2,x)", None, "1 2 1 1"),
            ("n=n |> join(mut v,v[1])", ". Write let x=v[1] first, then n |> join(mut v,x)", None, "2 2 3 0"),
            # A let would run too early, too often or too rarely.
            ("while k>0 && step(mut v,v[1]) decreases k { k=k-1 }", "", None, None),
            ("while step(mut v,v[1]) && k>0 decreases k { k=k-1 }", "", None, None),
            ("for i in 0..put(mut v,0,v[1]) { n=n+1 }", "", None, None),
            ("if n<v.len && step(mut v,v[n]) { n=9 }", "", None, None),
            ("if n>v.len || step(mut v,v[n]) { n=9 }", "", None, None),
            ("if bump(mut n)>5 { n=9 } else if step(mut v,v[n]) { n=8 }", "", None, None),
            ("n=if bump(mut n)>5 then 0 else put(mut v,0,v[n])", "", None, None),
            ("if step(mut v,v[1]) && n==0 { n=9 }", ". Write let x=v[1] first, then step(mut v,x)", None, "5 3 3 9"),
            # The arms of a match need braces before a let can go there.
            ("n=match pick(bump(mut n)) { Some(i) => put(mut v,i,v[n+i]), None => 7 }",
             here + ". Write let x=v[n+i] first, then put(mut v,i,x)",
             "n=match pick(bump(mut n)) { Some(i) => {\n let x=v[n+i]\n put(mut v,i,x)\n }, None => 7 }", "1 3 3 3"),
        )
        frame = "fn f{}(mut v w:[usize],mut rows:Vec[Vec[usize]],mut n:usize)->Unit = {{\n let mut k=3\n {}\n}}\n"
        fixed, expected = [], []
        # Methods take plain arguments before the write. They keep the same
        # left-to-right order without an explicit let, even inside a branch.
        for line, output in (
                ("v.set(bump(mut n),v[n])", "1 2 3 1"),
                ("v.set(show(n),v[show(1)])", "0 1 2 2 3 0"),
                ("v.set(later(n),v[n])", "1 1 3 0"),
                ("v.set(next(n),v[n])", "1 1 3 0"),
                ("v.set(v.len-1,v[0])", "1 2 1 0"),
                ("v.set(2,v[bump(mut n)])", "1 2 2 1"),
                ("while k>0 decreases k {\n k=k-1\n v.set(k,v[n])\n }", "1 1 1 0"),
                ("if bump(mut n)>5 then v.set(0,v[n+3]) else v.set(0,v[n+1])", "3 2 3 1")):
            fixed.append(frame.format(len(fixed), line))
            expected += [*output.split(), "-"]
        for line, advice, right, output in rows:
            with self.subTest(line=line):
                message = self.reject(prefix + frame.format(0, line) + MAIN, "", "loan_conflict")["message"]
                self.assertEqual(message.partition(" is already lent")[2], advice)
                if output is None:
                    continue
                if right is None:
                    value, then = re.fullmatch(r"\. Write let x=(.*) first, then (.*)", advice).groups()
                    call = re.sub(r"\bx\b", lambda _: value, then)
                    start = line[:line.index(call)].rfind("\n")+1
                    right = f"{line[:start]}let x={value}\n {line[start:].replace(call, then)}"
                fixed.append(frame.format(len(fixed), right))
                expected += [*output.split(), "-"]
        calls = "".join(f""" {{
  let mut v=Vec[usize]()
  let mut w=Vec[usize]()
  let mut rows=Vec[Vec[usize]]()
  for i in 1..4 {{ v.push(i) }}
  for i in 1..4 {{ w.push(i) }}
  let mut n=0
  f{k}(mut v,mut w,mut rows,mut n)
  for i in 0..3 {{ print_num(v[i]) }}
  print_num(n)
  print_line("-")
 }}
""" for k in range(len(fixed)))
        self.assertEqual(self.outputs(prefix + "".join(fixed) + f"fn main()->Unit = {{\n{calls}}}\n"), expected)

    def test_bytes_and_byte_vectors_say_how_to_write_and_measure_them(self):
        for params in ("in d:[u8]", "mut d:Bytes", "d:Bytes"):
            issue = self.reject(f"fn f({params})->Unit = d.set(0,1){MAIN}", "")
            self.assertEqual(issue["message"], "the bytes of d are read-only. A parameter mut d:[u8] can change them")
        self.compile("fn f(mut d:[u8])->Unit = d.set(0,1)" + MAIN)
        # No parameter can help a local, the input of main or a lambda.
        for source in ('fn main()->Unit = {\n let d="abc"\n d.set(0,1)\n}', "fn main(in d:[u8])->Unit = d.set(0,1)",
                       "fn f(s:Bytes)->Unit = {\n let d=s[0..2]\n d.set(0,1)\n}" + MAIN,
                       "type Go = fn(Bytes)->usize !{}\nfn run(go:Go)->Unit = ()\nfn f()->Unit = run(|d| {\n d.set(0,1)\n 1\n})" + MAIN):
            self.assertEqual(self.reject(source, "")["message"], "the bytes of d are read-only. Copy them into a Vec[u8] to change them")
        self.compile("fn main(in d:[u8])->Unit = {\n let mut c=Vec[u8]()\n for i in 0..d.len { c.push(d[i]) }\n c.set(0,1)\n}")
        for use in ("fill(mut b[1..b.len],1)", "print_num(b.len)"):
            source = HELPERS + f"fn f(mut b:ByteVec)->Unit = {use}{MAIN}"
            self.compile(source)
            self.compile(source.replace("b.len", "vec_len(b)"))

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
            for write in ("v.set(0,1)", "v.set(0,v[0]+1)", "take(mut v)", "take(mut v[1..2])", "let n=put(mut v,1)"):
                for view in ("v[0..1]", "v[0..1][0..1]"):
                    head = SIGNATURES + f"fn f(mut v:{mode})->Unit = {{\n let w={view}\n"
                    source = head + f" {write}\n let m=w.len\n}}" + MAIN
                    issue = self.reject(source, "cannot mutate an owner with a live view", "live_view")
                    self.assertEqual((issue["owner"], issue["view"]), ("v", "w"))
                    self.compile(head + f" let m=w.len\n {write}\n}}" + MAIN)
                    self.compile(head.replace(f"let w={view}\n", f"{{ let w={view} }}\n") + f" {write}\n}}" + MAIN)

    def test_byte_owners_lend_without_a_copy_and_snapshots_outlive_growth(self):
        source = """fn show(in s:[u8])->Unit !{io} = print_bytes(s)
fn save(s:Bytes)->Bytes = s
fn main(in src:[u8])->Unit = {
 let mut left=Vec[u8]()
 let mut right=byte_vec()
 show(left)
 show(right)
 vec_extend(mut left,src)
 vec_extend(mut right,left)
 let snap=save(vec_bytes(left))
 for i in 0..src.len {
  if i%2==0 then vec_push(mut left,src[i]) else vec_push(mut right,src[i])
 }
 show(left)
 print_bytes(right)
 let tail=right[src.len..vec_len(right)]
 vec_extend(mut left,tail)
 let w=vec_view(left)
 show(w)
 vec_extend(mut right,w)
 show(vec_view(right))
 show(left[1..vec_len(w)])
 vec_clear(mut left)
 vec_clear(mut right)
 print_bytes(snap)
}
"""
        code = self.compile(source)
        self.assertIn(b"sl_0_show(slop_view_bytes(slop_vec_view(", code)
        self.assertIn(b"sl_0_show(sl_vec_view(", code)
        self.assertEqual(code.count(b"sl_view_bytes("), 1)
        self.assertNotIn(b"sl_vec_bytes(", code)
        exe = self.build(source, *SANITIZERS)
        rng = random.Random(303)
        for size in [1, 2, 3, 254, 255, 256, 4097, *[rng.randrange(1, 2048) for _ in range(24)]]:
            data = rng.randbytes(size)
            left, right = data + data[::2], data + data[1::2]
            joined = left + data[1::2]
            run = subprocess.run([exe], input=data, capture_output=True, timeout=10)
            self.assertEqual((run.returncode, run.stderr), (0, b""))
            self.assertEqual(run.stdout, left + right + joined + right + joined + joined[1:] + data)

    def test_byte_loans_protect_the_owner_in_both_orders(self):
        helpers = """fn first(in a:[u8],mut b:[u8])->Unit = ()
fn last(mut b:[u8],a:Bytes)->Unit = ()
fn id(in a:[u8])->Bytes = a
fn touch(mut a:[u8])->usize = 0
"""
        for kind in ("Vec[u8]", "ByteVec"):
            for read in ("v", "v[0..1]", "v[0..1][0..0]", "vec_view(v)", "v.view()" if kind == "Vec[u8]" else "v[1..1]"):
                prefix = helpers + f"fn f(mut v w:{kind})->Unit = {{\n"
                for pattern in ("first(READ,mut v)", "last(mut v,READ)", "vec_extend(mut v,READ)"):
                    with self.subTest(kind=kind, read=read, pattern=pattern):
                        self.compile(prefix + pattern.replace("mut v", "mut w").replace("READ", read) + "\n}" + MAIN)
                        self.reject(prefix + pattern.replace("READ", read) + "\n}" + MAIN, "overlapping access", "loan_conflict")
                self.reject(prefix + f"print_bytes(id({read}))\n}}" + MAIN, "Pass vec_bytes(", "byte_loan")
                self.compile(prefix + f"print_bytes(id(vec_bytes({read})))\n}}" + MAIN)
            self.reject(prefix + "print_bytes(v[touch(mut v)..1])\n}" + MAIN, "overlapping access", "loan_conflict")
            self.reject(prefix + "let part=v[0..1]\n vec_clear(mut v)\n print_bytes(part)\n}" + MAIN, "live view", "live_view")
            self.reject(prefix + "let part=vec_view(v)\n vec_clear(mut v)\n print_bytes(part)\n}" + MAIN, "live view", "live_view")
        self.reject("fn f(mut v:Vec[u16])->Unit = vec_extend(mut v,\"x\")" + MAIN, "type mismatch")
        self.reject("fn g(mut b:ByteVec)->Unit = ()\nfn f(mut v:Vec[u8])->Unit = g(mut v)" + MAIN, "type mismatch")
        self.reject("fn f()->Unit = print_bytes(Vec[u8]())" + MAIN, "owner")
        self.reject("fn f(mut v:Vec[u8])->Unit = { let mut s=\"\"\n scratch { s=vec_bytes(v) }\n}" + MAIN,
                    "scratch value cannot escape")

    def test_a_function_that_keeps_nothing_can_read_the_bytes(self):
        self.assertEqual(self.outputs(READS), ["abaaa", "200", "10", "bba", "17", "", "2baaa", "bba", "0"])
        kept = "this function could keep bytes that change after the call. Pass vec_bytes(d) to make a copy"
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
            for kind in ("mut d:[u8]", "mut d:Vec[u8]", "mut d:ByteVec"):
                self.reject(source.replace("mut d:[u8]", kind) + MAIN, kept, "byte_loan")
            # The same call is fine with bytes that never change.
            self.compile(source.replace("mut d:[u8]", "in d:[u8]") + MAIN)
        read = "fn g(in xs:[u8],n:usize)->usize = xs.len\nfn put(mut xs:[u8])->usize = 0\n"
        conflict = "overlapping access to a mutable argument"
        for body, reason in (
                ("mut d:[u8])->usize = g(d,put(mut d))", conflict), ("mut d:[u8])->usize = g(d[put(mut d)..1],2)", conflict),
                ("mut d:[u8])->usize = g(mut d,1)", "Leave out mut and write d"),
                ("mut d:[u16])->usize = g(d,1)", "d is [u16], but this place needs Bytes"),
                ("mut d:Vec[u8])->usize = g(d,put(mut d))", conflict),
                ("mut d:ByteVec)->usize = g(d,put(mut d))", conflict),
                ("mut d:[u8],h:Size)->usize = h(d)", "To keep a copy, write vec_bytes(")):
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
                ("mut v:[u8])->Bytes = v", "To keep a copy, write vec_bytes("),
                ("mut v:[u8])->Bytes = v[0..1]", "To keep a copy, write vec_bytes("),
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
