"""Exercise std.map through ordinary imports, including the inventory program."""

from itertools import permutations
import json
from pathlib import Path
import random
import re
import subprocess
import tempfile
import unittest

from bootstrap.program_test import ROOT, STRICT, build_c
from bootstrap.sources import compiler_path
from bootstrap.test_ownership import ALLOC, FREE
from bootstrap.test_writable_slices import RESTARTS, SIM, check_restarts, run_variant


COMPILER = compiler_path()
INVENTORY = ROOT / "examples/inventory.slop"
IMPORTS = """use std.map.{Map,Order,Entry,empty,put,lookup,size,clear,remove,remove_by,entry_at,put_by,lookup_by,by_usize}
use std.option.{Option,unwrap_or,is_none}
"""


def compile_map(source=None, *flags):
    args = [COMPILER, "--json", "--file", INVENTORY, "--std-root", ROOT / "std", *flags]
    if source is not None:
        args.append("--overlay-stdin")
    return subprocess.run(args, input=source, capture_output=True, timeout=15)


def build(exe, source=None, *, trace=False):
    result = compile_map(source)
    if result.returncode or result.stderr:
        raise AssertionError(result.stderr)
    flags = ["-DSLOP_VEC_TRACE"] if trace else []
    build_c(exe, result.stdout, *STRICT, *flags, timeout=90)


def map_edits(rng):
    # Put, remove, find, rank and clear. Include hits, misses, replacement
    # and slot reuse in the prefix that runs through every crash point.
    ops = [(0, 3), (0, 2), (0, 4), (0, 3), (1, 3), (1, 3), (2, 4), (2, 3),
           (3, 0), (3, 2), (0, 3), (4, 0), (4, 0), (0, 5)]
    ops.extend((0, k) for k in rng.sample(range(96), 96))
    for _ in range(1000):
        op = rng.choices(range(5), weights=(40, 22, 20, 17, 1))[0]
        ops.append((op, rng.randrange(96)))
    live = {}
    data, expected = bytearray(b"\x02M:"), bytearray()
    for op, key in ops:
        value = rng.randrange(1, 256)
        data.extend((op, key, value))
        reply = 0
        if op == 0:
            live[key] = value
        elif op == 1:
            reply = live.pop(key, 0)
        elif op == 2:
            reply = live.get(key, 0)
        elif op == 3:
            if key < len(live):
                reply = live[sorted(live)[key]]
        else:
            live.clear()
        expected.append(reply)
        expected.extend(b"M:")
        for item in sorted(live.items()):
            expected.extend(item)
        expected.append(10)
    return data, expected


class MapTests(unittest.TestCase):
    def check(self, source, expected, allocations, data=b""):
        exe = Path(self.enterContext(tempfile.TemporaryDirectory())) / "program"
        build(exe, (IMPORTS + source).encode(), trace=True)
        result = subprocess.run([exe], input=data, capture_output=True, timeout=15)
        self.assertEqual((result.returncode, result.stdout), (0, expected), result.stderr[:512])
        self.assertEqual(result.stderr, ALLOC * allocations + FREE * allocations)

    def test_owned_values_can_be_read_and_changed_in_place(self):
        source = """
use std.map.{find,find_by,slot_at,contains,contains_by}
fn add(mut m:Map[Bytes,Vec[usize]],key:Bytes,n:usize)->Unit = {
  if !contains(m,key) { put(mut m,key,Vec[usize]()) }
  match find(m,key) { Some(at) => m.entries[at].value.push(n), None => () }
}
fn sum(in xs:Vec[usize])->usize !{} = {
  let mut n = 0
  for i in 0..xs.len { n = n+xs[i] }
  n
}
fn main()->Unit = {
  let mut m = empty[Bytes,Vec[usize]]()
  add(mut m,"pear",1)
  add(mut m,"fig",2)
  add(mut m,"pear",3)
  add(mut m,"kiwi",4)
  for i in 0..size(m)+1 {
    match slot_at(m,i) {
      Some(at) => {
        print_line(m.entries[at].key)
        print_num(sum(m.entries[at].value))
      },
      None => print_line("end")
    }
  }
  let gone = remove(mut m,"fig")
  match find(m,"fig") { Some(at) => (), None => print_line("gone") }
  match find(m,"kiwi") { Some(at) => print_num(m.entries[at].value[0]), None => () }
  let mut names = empty[usize,ByteVec]()
  put_by(mut names,7,byte_vec(),by_usize)
  match find_by(names,7,by_usize) { Some(at) => names.entries[at].value.push(65), None => () }
  print_line(names.entries[0].value)
  if contains_by(names,7,by_usize) && !contains_by(names,8,by_usize) { print_line("yes") }
}
"""
        self.check(source, b"fig\n2\nkiwi\n4\npear\n4\nend\ngone\n4\nA\nyes\n", 8)

    def test_owned_maps_survive_each_crash_and_restart(self):
        source = """
use std.map.{find,slot_at}
type State = {bytes:Map[Bytes,ByteVec],words:Map[Bytes,Vec[usize]]}
fn store(s:Sim,mut state:State,key:Bytes,x:u8)->Unit = {
  let mut b=byte_vec()
  b.push(x)
  put(mut state.bytes,key,move(b))
  if !work(s,"second owner") { return () }
  let mut v=Vec[usize]()
  v.push(256+widen(x))
  put(mut state.words,key,move(v))
}
fn restore(data:Bytes)->State = {
  assert(data[0..2]=="M:" && data.len%2==0,"invalid record")
  let mut state=State(empty[Bytes,ByteVec](),empty[Bytes,Vec[usize]]())
  let s=sim(0)
  for i in 1..data.len/2 { store(s,mut state,data[2*i..2*i+1],data[2*i+1]) }
  move(state)
}
fn image(in state:State)->Bytes = {
  let b=buffer()
  buf_append(b,"M:")
  let n=size(state.bytes)
  assert(n==size(state.words),"size")
  for i in 0..n {
    let at=unwrap_or(slot_at(state.bytes,i),n)
    let other=unwrap_or(slot_at(state.words,i),n)
    let key=state.bytes.entries[at].key
    let x=state.bytes.entries[at].value[0]
    assert(state.words.entries[other].key==key,"rank")
    assert(state.words.entries[other].value[0]==256+widen(x),"value")
    buf_append(b,key)
    buf_push(b,x)
  }
  buf_bytes(b)
}
fn change(s:Sim,mut state:State,op:Bytes)->u8 = {
  let key=op[1..2]
  if op[0]==0 {
    store(s,mut state,key,op[2])
  } else if op[0]==1 {
    let taken=remove(mut state.bytes,key)
    if !work(s,"second removal") { return 0 }
    let other=remove(mut state.words,key)
    let x:u8=match move(taken) {
      Some(b)=>{
        let view=b.view()
        view[0]
      },
      None=>0
    }
    let y=match move(other) { Some(v)=>v[0]-256, None=>0 }
    assert(widen(x)==y,"removed value")
    return x
  } else if op[0]==2 {
    return match find(state.bytes,key) { Some(i)=>state.bytes.entries[i].value[0], None=>0 }
  } else if op[0]==3 {
    return match slot_at(state.bytes,widen(op[1])) { Some(i)=>state.bytes.entries[i].value[0], None=>0 }
  } else {
    clear(mut state.bytes)
    if !work(s,"second clear") { return 0 }
    clear(mut state.words)
  }
  0
}
"""
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        result = compile_map((IMPORTS + SIM + source + RESTARTS).encode())
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        check_restarts(self, work, result.stdout, map_edits)

    def test_find_agrees_with_lookup_and_rank_for_every_key(self):
        keys = random.Random(5).sample(range(400), 160)
        self.check("""
use std.map.{find_by,slot_at,contains_by}
fn main()->Unit = {
  let mut m = empty[usize,usize]()
""" + "".join(f"  put_by(mut m,{k},{k*3},by_usize)\n" for k in keys) + """
  let mut hits = 0
  for k in 0..400 {
    let old = lookup_by(m,k,by_usize)
    match find_by(m,k,by_usize) {
      Some(at) => {
        assert(m.entries[at].key==k && old==Some(m.entries[at].value) && contains_by(m,k,by_usize),"hit")
        hits = hits+1
      },
      None => assert(is_none(old) && !contains_by(m,k,by_usize),"miss")
    }
  }
  let mut last = 0
  for i in 0..size(m) {
    match slot_at(m,i) {
      Some(at) => {
        assert(i==0 || last<m.entries[at].key,"order")
        assert(entry_at(m,i)==Some(m.entries[at]),"entry")
        last = m.entries[at].key
      },
      None => assert(false,"rank")
    }
  }
  print_num(hits)
}
""", b"160\n", 2)

    def test_sort_is_stable_and_stays_inside_its_range(self):
        exe = Path(self.enterContext(tempfile.TemporaryDirectory())) / "program"
        source = """
use std.sort.{sort_by}
use std.map.{Order,by_usize}
type Row = {key:usize,at:usize}
fn by_key(a b:Row)->Order !{} = by_usize(a.key,b.key)
fn main(in src:[u8])->Unit = {
  let mut lo = 0
  while lo<src.len decreases src.len-lo {
    let end = find_byte(src,lo,10)
    let mut rows = Vec[Row]()
    for i in lo..end { rows.push(Row(widen(src[i]),i-lo)) }
    let n = rows.len
    sort_by(mut rows[n/5..n-n/7],by_key)
    for i in 0..n { print_num(rows[i].at) }
    lo = end+1
  }
}
"""
        build(exe, source.encode())
        rng = random.Random(11)
        lines = [bytes(rng.choices(range(65, 65+rng.choice((1, 2, 5, 26))), k=n))
                 for n in (*range(40), 63, 64, 65, 127, 128, 129, 500, 1000)]
        lines += [bytes(sorted(line, reverse=down)) for line in lines[-4:] for down in (False, True)]
        want = []
        for line in lines:
            a, b, order = len(line)//5, len(line)-len(line)//7, list(range(len(line)))
            want += order[:a] + sorted(order[a:b], key=line.__getitem__) + order[b:]
        ran = subprocess.run([exe], input=b"".join(line + b"\n" for line in lines), capture_output=True, timeout=30)
        self.assertEqual((ran.returncode, ran.stderr), (0, b""))
        self.assertEqual([*map(int, ran.stdout.split())], want)

    def test_a_careless_order_still_keeps_every_item(self):
        exe = Path(self.enterContext(tempfile.TemporaryDirectory())) / "program"
        build(exe, (IMPORTS + """
use std.sort.{sort_by}
fn always(a b:usize)->Order !{} = Greater
fn never(a b:usize)->Order !{} = Less
fn main()->Unit = {
  for n in 0..70 {
    let mut xs = Vec[usize]()
    for i in 0..n { xs.push(i) }
    sort_by(mut xs,always)
    sort_by(mut xs,never)
    sort_by(mut xs,by_usize)
    for i in 0..n { assert(xs[i]==i,"lost an item") }
  }
  print_line("kept")
}
""").encode(), trace=True)
        ran = subprocess.run([exe], capture_output=True, timeout=15)
        self.assertEqual((ran.returncode, ran.stdout), (0, b"kept\n"), ran.stderr[:512])
        self.assertEqual(ran.stderr.count(ALLOC), ran.stderr.count(FREE))
        self.assertEqual(ran.stderr.replace(ALLOC, b"").replace(FREE, b""), b"")

    def test_missing_zero_overwrite_and_pure_queries(self):
        self.check("""
fn read(in xs:Map[Bytes,usize],key:Bytes)->usize !{} = unwrap_or(lookup(xs,key),77)
fn main()->Unit = {
  let mut xs = empty[Bytes,usize]()
  print_num(read(xs,""))
  put(mut xs,"",0)
  put(mut xs,"a",42)
  put(mut xs,"a",9)
  print_num(read(xs,""))
  print_num(read(xs,"a"))
  print_num(size(xs))
  let mut flags = empty[Bytes,Option[Bool]]()
  put(mut flags,"unknown",None[Bool]())
  if lookup(flags,"unknown")==Some(None[Bool]()) { print_line("present") }
  if is_none(lookup(flags,"other")) { print_line("missing") }
}
""", b"77\n0\n9\n2\npresent\nmissing\n", 4)

    def test_nominal_keys_and_values_follow_the_chosen_order(self):
        self.check("""
type Bin = {id:usize,label:Bytes}
type Stock = Uncounted | Counted(usize)
fn newest(a b:Bin)->Order !{} = by_usize(b.id,a.id)
fn main()->Unit = {
  let mut bins = empty[Bin,Stock]()
  put_by(mut bins,Bin(1,"one"),Counted(1),newest)
  put_by(mut bins,Bin(9,"nine"),Uncounted,newest)
  put_by(mut bins,Bin(1,"first"),Counted(5),newest)
  if lookup_by(bins,Bin(1,""),newest)==Some(Counted(5)) { print_num(size(bins)) }
  for i in 0..size(bins) {
    match entry_at(bins,i) {
      Some(pair) => print_line(pair.key.label),
      None => print_line("missing")
    }
  }
}
""", b"2\nnine\nfirst\n", 2)

    def test_sorted_ranks_and_tree_invariants_after_growth_and_reuse(self):
        self.check("""
fn valid(in m:Map[usize,usize],n:usize)->Bool !{} = {
  if size(m)!=n || m.links.len!=n || m.links[m.root-1].count!=n { return false }
  for i in 0..n {
    let link = m.links[i]
    let l = link.left
    let r = link.right
    let left = if l==0 then 0 else m.links[l-1].level
    let right = if r==0 then 0 else m.links[r-1].level
    let count = 1+(if l==0 then 0 else m.links[l-1].count)+(if r==0 then 0 else m.links[r-1].count)
    if left+1!=link.level || right<left || right>link.level || count!=link.count { return false }
    if r!=0 {
      let last = m.links[r-1].right
      if last!=0 && m.links[last-1].level>=link.level { return false }
    }
    if lookup_by(m,i,by_usize)!=Some(n-i) { return false }
    match entry_at(m,i) {
      None => { return false },
      Some(e) => if e.key!=i || e.value!=n-i { return false }
    }
  }
  is_none(entry_at(m,n)) && is_none(entry_at(m,usize_max())) && is_none(lookup_by(m,n,by_usize))
}

fn main()->Unit = {
  let mut xs = empty[usize,usize]()
  let n = 8192
  for pass in 0..3 {
    for i in 0..n {
      let k = if pass==0 then i else if pass==1 then n-1-i else i*4051%n
      put_by(mut xs,k,i,by_usize)
    }
    for i in 0..n { put_by(mut xs,i,n-i,by_usize) }
    if valid(xs,n) { print_num(size(xs)) }
    clear(mut xs)
    if size(xs)!=0 || !is_none(entry_at(xs,0)) || !is_none(lookup_by(xs,0,by_usize)) { return () }
  }
  print_line("cleared")
}
""", b"8192\n8192\n8192\ncleared\n", 2)

    def test_every_insertion_order_of_eight_keys_and_each_prefix(self):
        # The input itself is the oracle for presence, value and sorted rank.
        orders = b"".join(bytes(order) for order in permutations(range(8)))
        self.check("""
fn check(in m:Map[usize,usize],prefix:Bytes)->Bool = {
  if size(m)!=prefix.len { return false }
  let mut rank = 0
  for key in 0..8 {
    let pos = find_byte(prefix,0,narrow(key))
    let found = lookup_by(m,key,by_usize)
    if pos==prefix.len then {
      if !is_none(found) { return false }
    } else {
      if found!=Some(pos) || entry_at(m,rank)!=Some(Entry(key,pos)) { return false }
      rank = rank+1
    }
  }
  is_none(entry_at(m,rank))
}
fn main(in src:[u8])->usize = {
  let mut m = empty[usize,usize]()
  for i in 0..src.len/8 {
    let keys = src[i*8..i*8+8]
    clear(mut m)
    for j in 0..8 {
      put_by(mut m,widen(keys[j]),j+1,by_usize)
      put_by(mut m,widen(keys[j]),j,by_usize)
      if !check(m,keys[0..j+1]) { return 1 }
    }
  }
  print_num(src.len/8)
  0
}
""", b"40320\n", 2, orders)

    def test_removal_preserves_the_tree_and_sorted_order(self):
        rng = random.Random(770)
        # Grow through several reallocations, then alternate operations on
        # a small key set. Compare every removed value and rank.
        ops = [(1, i) for i in range(128)]
        ops += [(rng.randrange(2), rng.randrange(128)) for _ in range(1800)]
        ops += [(0, i) for i in reversed(range(128))]
        live, expected = {}, []
        for n, (put, key) in enumerate(ops):
            if put:
                live[key] = n
            else:
                expected.append(live.pop(key, 9999))
            expected.extend(live[key] for key in sorted(live))
        self.check("""
fn main(in data:[u8])->usize = {
  let mut m = empty[usize,usize]()
  for n in 0..data.len/2 {
    let key = widen(data[2*n+1])
    if data[2*n]==1 then put_by(mut m,key,n,by_usize)
    else print_num(unwrap_or(remove_by(mut m,key,by_usize),9999))
    if size(m)!=m.links.len || (size(m)==0)!=(m.root==0) { return 1 }
    for i in 0..size(m) {
      let x = m.links[i]
      let left = if x.left==0 then 0 else m.links[x.left-1].level
      let right = if x.right==0 then 0 else m.links[x.right-1].level
      let count = 1+(if x.left==0 then 0 else m.links[x.left-1].count)+(if x.right==0 then 0 else m.links[x.right-1].count)
      if left+1!=x.level || right<left || right>x.level || x.count!=count { return 2 }
      if x.right!=0 {
        let last = m.links[x.right-1].right
        if last!=0 && m.links[last-1].level>=x.level { return 3 }
      }
      match entry_at(m,i) {
        None => { return 4 },
        Some(pair) => print_num(pair.value)
      }
    }
  }
  size(m)
}
""", b"".join(b"%d\n" % n for n in expected), 2, bytes(v for op in ops for v in op))

    def test_replacement_drops_immediately_and_removal_only_transfers(self):
        source = IMPORTS + """
fn item(n:u8)->ByteVec = {
  let mut v=byte_vec()
  vec_push(mut v,n)
  move(v)
}
fn main()->Unit = {
  let mut m=empty[Bytes,ByteVec]()
  put(mut m,"a",item(1))
  err_line("replace")
  put(mut m,"a",item(2))
  err_line("remove")
  let taken=remove(mut m,"a")
  err_line("removed")
  put(mut m,"b",item(3))
  clear(mut m)
  err_line("cleared")
  match move(taken) { Some(v)=>err_line("taken"), None=>() }
  err_line("done")
}
"""
        exe = Path(self.enterContext(tempfile.TemporaryDirectory())) / "program"
        build(exe, source.encode(), trace=True)
        result = subprocess.run([exe], capture_output=True, timeout=15)
        self.assertEqual((result.returncode, result.stdout), (0, b""))
        self.assertEqual(result.stderr,
                         ALLOC*3 + b"replace\n" + ALLOC + FREE + b"remove\nremoved\n" +
                         ALLOC + FREE + b"cleared\ntaken\n" + FREE + b"done\n" + FREE*2)

    def test_owned_values_replace_remove_and_drop_on_every_exit(self):
        source = IMPORTS + """
type Row = {data:ByteVec,ids:Vec[Vec[usize]]}
type Packet = Blank | Raw(ByteVec) | Saved(Row)
fn bytes(n:usize)->ByteVec = {
  let mut b = byte_vec()
  vec_extend(mut b,number_text(n))
  move(b)
}
fn packet(n:usize)->Packet = {
  let mut v = Vec[usize]()
  v.push(n)
  let mut rows = Vec[Vec[usize]]()
  rows.push(move(v))
  Saved(Row(bytes(n),move(rows)))
}
fn fail()->Result[usize,Bytes] = Err("stop")
fn drop_args[T](x:T,n:usize)->Unit = { if n==0 { return () } }
fn late_error()->Result[usize,Bytes] = {
  let x = packet(9)
  drop_args[Packet](move(x),fail()?)
  Ok(1)
}
fn run(n:usize)->Result[usize,Bytes] = {
  let mut m = empty[usize,Packet]()
  for i in 0..1024 { put_by(mut m,i,packet(i),by_usize) }
  for i in 0..512 {
    let item = Raw(bytes(i))
    put_by(mut m,i,move(item),by_usize)
  }
  for i in 0..256 { put_by(mut m,i,Blank,by_usize) }
  let mut sum = 0
  for i in 0..512 {
    let k = 2*i
    let got = remove_by(mut m,k,by_usize)
    match got { Some(p) => (), None => { return Err("missing") } }
    match move(got) {
      Some(p) => match move(p) {
        Blank => (),
        Raw(b) => { sum=sum+parse_num(vec_bytes(b)) },
        Saved(row) => { sum=sum+row.ids[0][0] }
      },
      None => { return Err("missing") }
    }
    match remove_by(mut m,k,by_usize) { Some(p) => { return Err("twice") }, None => () }
  }
  if n==0 { return Ok(sum) }
  if n==1 { let unused = fail()? }
  clear(mut m)
  clear(mut m)
  put_by(mut m,1,packet(1),by_usize)
  Ok(size(m))
}
fn main()->Unit = {
  drop_args[Packet](packet(1),0)
  drop_args[Packet](packet(1),1)
  match late_error() { Ok(n) => print_num(n), Err(e) => () }
  for i in 0..3 { match run(i) { Ok(n) => print_num(n), Err(e) => print_line(e) } }
  let mut names = empty[Bytes,ByteVec]()
  let mut ids = empty[Bytes,Vec[usize]]()
  let mut rows = empty[Bytes,Row]()
  match remove(mut names,"x") { None => (), Some(b) => print_line("unexpected") }
  let b = bytes(7)
  put(mut names,"x",move(b))
  put(mut names,"x",bytes(42))
  let mut v = Vec[usize]()
  v.push(17)
  put(mut ids,"x",move(v))
  put(mut rows,"x",Row(bytes(5),Vec[Vec[usize]]()))
  let saved = remove(mut names,"x")
  put(mut names,"x",bytes(55))
  clear(mut names)
  match saved { None => (), Some(x) => print_line(vec_bytes(x)) }
  match remove(mut ids,"x") { Some(vs) => print_num(vs[0]), None => () }
  match remove(mut rows,"x") { Some(row) => print_num(row.data.len), None => () }
  put(mut rows,"k",Row(bytes(6),Vec[Vec[usize]]()))
  let mut nested = empty[Bytes,Map[Bytes,Row]]()
  put(mut nested,"rows",move(rows))
  match remove(mut nested,"rows") { Some(left) => print_num(size(left)), None => () }
}
"""
        exe = Path(self.enterContext(tempfile.TemporaryDirectory())) / "program"
        code = compile_map(source.encode())
        self.assertEqual(code.returncode, 0, code.stderr)
        build_c(exe, code.stdout, *STRICT, "-O1", "-DSLOP_VEC_TRACE", "-fsanitize=address,undefined",
                "-fno-sanitize-recover=all", timeout=90)
        run = run_variant(exe, b"")
        self.assertEqual((run.returncode, run.stdout), (0, b"%d\nstop\n1\n42\n17\n1\n1\n" % sum(range(256, 1024, 2))),
                         run.stderr[-1000:])
        self.assertGreater(run.stderr.count(ALLOC), 10000)
        self.assertEqual(run.stderr.count(ALLOC), run.stderr.count(FREE))
        self.assertEqual(run.stderr.replace(ALLOC, b"").replace(FREE, b""), b"")

    def test_moved_values_and_live_loans_cannot_cross_map_mutations(self):
        head = IMPORTS + """
type Two = {a:ByteVec,b:ByteVec}
fn consume(in b:ByteVec,mut m:Map[Bytes,ByteVec])->Unit = clear(mut m)
fn main()->Unit = {
  let mut m = empty[Bytes,ByteVec]()
  let b = byte_vec()
  put(mut m,"x",move(b))
"""
        for body, code in [
            ('put(mut m,"y",move(b))', "use_after_move"),
            ('print_num(b.len)', "use_after_move"),
            ('let x=remove(mut m,"x")\nlet y=move(x)\nlet z=move(x)', "use_after_move"),
            ('let w=m.entries[0].value.view()\nlet x=remove(mut m,"x")\nprint_num(w.len)', "live_view"),
            ('let w=m.entries[0].value.view()\nput(mut m,"x",byte_vec())\nprint_num(w.len)', "live_view"),
            ('consume(m.entries[0].value,mut m)', "loan_conflict"),
            ('let more=byte_vec()\n put(mut m,"y",more)', "compile"),
            ('let x=byte_vec()\nif true { put(mut m,"a",move(x)) }\nprint_num(x.len)', "use_after_move"),
            ('let x=byte_vec()\nfor i in 0..2 { put(mut m,"a",move(x)) }', "compile"),
            ('let x=byte_vec()\nlet w=vec_view(x)\nput(mut m,"a",move(x))\nprint_view(w)', "live_view"),
            ('let mut y=Vec[Two]()\nlet r=Some[ByteVec](y.swap_remove(0).a)', "compile"),
            ('let x=remove(mut m,"a")\nmatch x {Some(v)=>put(mut m,"b",move(v)),None=>()}', "compile"),
            ('if true { let moved=byte_vec()\n put(mut m,"k",move(moved))\n print_num(moved.len) }', "use_after_move"),
            ('let copy=lookup(m,"x")', "copy_bound"),
            ('let copy=entry_at(m,0)', "copy_bound"),
            ('let bad=empty[ByteVec,usize]()', "copy_bound"),
        ]:
            with self.subTest(body=body):
                result = compile_map((head + body + "\n}").encode())
                self.assertEqual((result.returncode, result.stdout), (1, b""), result.stderr)
                self.assertEqual(json.loads(result.stderr)["code"], code, result.stderr)

    def test_snapshot_survives_owner_release_and_map_transfer(self):
        self.check("""
fn names()->Map[Bytes,Bytes] = {
  let mut data = byte_vec()
  vec_extend(mut data,"first")
  let mut xs = empty[Bytes,Bytes]()
  put(mut xs,vec_bytes(data),"saved")
  vec_clear(mut data)
  vec_extend(mut data,"other")
  put(mut xs,"second",vec_bytes(data))
  move(xs)
}
fn main()->Unit = {
  let original = names()
  let xs = move(original)
  print_line(unwrap_or(lookup(xs,"first"),"?"))
  print_line(unwrap_or(lookup(xs,"second"),"?"))
  print_line(unwrap_or(lookup(xs,"other"),"absent"))
}
""", b"saved\nother\nabsent\n", 3)

    def test_error_propagation_releases_both_arrays(self):
        self.check("""
fn quantity()->Result[usize,Bytes] = Err("missing")
fn load()->Result[Map[Bytes,usize],Bytes] = {
  let mut xs = empty[Bytes,usize]()
  put(mut xs,"bolts",2)
  let n = quantity()?
  put(mut xs,"nuts",n)
  Ok(move(xs))
}
fn main()->Unit = match load() {
  Ok(counts) => print_num(size(counts)),
  Err(e) => print_line(e)
}
""", b"missing\n", 2)

    def test_scratch_return_and_missing_effects(self):
        for source, code, reason in [
            ("""fn leak()->Map[Bytes,usize] = {
  scratch {
    let mut xs = empty[Bytes,usize]()
    put(mut xs,number_text(8),1)
    return move(xs)
  }
  empty[Bytes,usize]()
}
fn main()->Unit = ()""", "compile", "scratch value cannot escape through return"),
            ("""fn main()->Unit !{alloc} = {
  let mut xs = empty[Bytes,usize]()
  put(mut xs,"x",1)
}""", "missing_effect", "state"),
            ("""fn main()->Unit !{state} = {
  let mut xs = empty[Bytes,usize]()
  clear(mut xs)
}""", "missing_effect", "alloc"),
        ]:
            with self.subTest(reason=reason):
                result = compile_map((IMPORTS + source).encode())
                self.assertEqual((result.returncode, result.stdout), (1, b""), result.stderr)
                issue = json.loads(result.stderr)
                self.assertEqual(issue["code"], code)
                self.assertEqual(issue.get("expected", issue["message"]), reason)

    def test_reject_wrong_types_loans_temporary_storage_and_effectful_order(self):
        prefix = IMPORTS + """
fn noisy(a b:usize)->Order = {
  print_num(a)
  by_usize(a,b)
}
fn main()->Unit = {
  let mut xs = empty[Bytes,usize]()
  let mut ys = empty[usize,Bytes]()
"""
        for body, code, span in [
            ("let result = lookup(xs,7)", "argument_type", "7"),
            ('put(mut xs,"x",false)', "argument_type", "false"),
            ('let result = lookup_by(ys,"x",by_usize)', "argument_type", '"x"'),
            ('put_by(mut ys,4,"x",noisy)', "callback_effect", "noisy"),
            ('let later = move(xs)\n put(mut xs,"x",9)', "use_after_move", "mut xs"),
            ('let w = xs.entries.view()\n put(mut xs,"x",1)\n print_num(w.len)', "live_view", "mut xs"),
            ('put(mut xs,"x",size(xs))', "loan_conflict", "xs"),
            ('let v = byte_vec()\n let w = vec_view(v)\n put(mut xs,w,3)', "byte_loan", "w"),
            ('let w = Vec[u8]()\n put(mut xs,w,3)', "byte_loan", "w"),
            ('scratch { put(mut xs,number_text(8),4) }', "compile", "mut xs"),
            ('scratch { put_by(mut ys,7,number_text(8),by_usize) }', "compile", "mut ys"),
        ]:
            with self.subTest(body=body):
                source = (prefix + body + "\n}\n").encode()
                result = compile_map(source)
                self.assertEqual((result.returncode, result.stdout), (1, b""), result.stderr)
                issue = json.loads(result.stderr)
                self.assertEqual(issue["code"], code, issue)
                self.assertEqual(issue["file"], str(INVENTORY))
                self.assertEqual(issue["start"], source.rindex(span.encode()))
                self.assertEqual(source[issue["start"]:issue["end"]], span.encode())
                if code == "byte_loan":
                    self.assertIn("vec_bytes(w)", issue["message"])
                    fixed = compile_map(source.replace(b"mut xs,w,3", b"mut xs,vec_bytes(w),3"))
                    self.assertEqual((fixed.returncode, fixed.stderr), (0, b""))
                if body.startswith("scratch"):
                    self.assertIn("scratch value cannot escape", issue["message"])
        # The write is fine after the last read of the view.
        body = 'let w = xs.entries.view()\n print_num(w.len)\n put(mut xs,"x",1)'
        result = compile_map((prefix + body + "\n}\n").encode())
        self.assertEqual((result.returncode, result.stderr), (0, b""))

    def test_focus_reports_the_wrong_key_in_the_callers_body(self):
        result = compile_map(None, "--focus", "updated", "--replace",
                             "lookup(counts,item.name)", "lookup(counts,item.count)")
        self.assertEqual((result.returncode, result.stdout), (1, b""))
        issue = json.loads(result.stderr)
        self.assertEqual((issue["code"], issue["function"], issue["argument"],
                          issue["expected"], issue["actual"]),
                         ("argument_type", "updated", 2, "Bytes", "usize"))
        self.assertIn("body", issue)


def inventory(data, limit):
    """Independent reference using exact integers and a dictionary sorted at output."""
    rows = data.split(b"\n")
    if not rows[-1]:
        rows.pop()
    totals, errors = {}, []
    for number, row in enumerate(rows, 1):
        fields = re.findall(rb"[^ \t\r]+", row)
        if not fields:
            message = "missing item"
        elif len(fields) == 1:
            message = "missing quantity"
        elif len(fields) > 2:
            message = "unexpected field"
        elif not fields[1].isdigit():
            message = "invalid quantity"
        else:
            name, digits = fields
            # Skip Python's limit on conversion of very long decimal strings.
            digits = digits.lstrip(b"0") or b"0"
            amount = int(digits) if len(digits) <= len(str(limit)) else limit + 1
            total = totals.get(name, 0) + amount
            if amount > limit:
                message = "quantity overflow"
            elif total > limit:
                message = "total overflow"
            else:
                totals[name] = total
                continue
        errors.append(f"line {number}: {message}\n".encode())
    report = b"".join(name + b" %d\n" % totals[name] for name in sorted(totals))
    return int(bool(errors)), report, b"".join(errors)


class InventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.exe = work / "inventory"
        build(cls.exe)
        build(work / "limit", b"fn main()->Unit = print_num(usize_max())")
        cls.limit = int(subprocess.check_output([work / "limit"], timeout=5))

    def compare(self, data):
        expected = inventory(data, self.limit)
        result = subprocess.run([self.exe], input=data, capture_output=True, timeout=15)
        self.assertEqual((result.returncode, result.stdout, result.stderr), expected)

    def test_invalid_rows_keep_valid_counts_and_original_line_numbers(self):
        limit = self.limit
        for data in (b"", b"\n", b"\t  \r\nbolt 0\nbolt\t\nbolt 004\n",
                     b"washers 4\nbolts 2\nnuts ?\nbolts 3\ngaskets 0\n",
                     b"  a 2 \r\nb -1\nc 1x\nx 0 0\nb +1\nb 1.0\nb\n\t a\t3",
                     b"\xff 8\na\0x 0\nz 1\na 3\n\0 9\na\0 2\na\0x 11\n",
                     b"x %d\nx 1\ny %d\ny 2\nx 0\nz 7\nz %d\nz 2" % (limit, limit+1, limit),
                     b"all " + b"9"*5000 + b"\nall 0000\nall 1",
                     b"a " + b"9"*5000 + b"x\nb " + b"0"*5000 + b"1"):
            with self.subTest(data=data):
                self.compare(data)

    def test_same_totals_in_every_order_with_duplicates_and_shared_prefixes(self):
        rows = [b"part-%05d %d\n" % (i, i % 17) for i in range(8193)]
        rows.extend(b"part-%05d 7\n" % i for i in range(0, 8193, 3))
        rows.sort()
        self.compare(b"".join(rows))
        self.compare(b"".join(reversed(rows)))
        random.Random(5405).shuffle(rows)
        self.compare(b"".join(rows))
