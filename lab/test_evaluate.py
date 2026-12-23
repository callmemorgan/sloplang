"""Check the evaluator against compiled programs, the verifier and wrong answers."""

import copy
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
import time
import unittest

import z3

from bootstrap.sources import compiler_path
from lab import byte_logic, contracts, evaluate, static_calls
from lab.data_types import Product
from lab.focus_proof import native
from lab.induction import preorder
from lab.verified import command_for


ROOT = Path(__file__).resolve().parents[1]
COMPILER = compiler_path()
CONTRACTS = sorted((ROOT / "examples/contracts").glob("*.slop"))
# The other examples use features that the compiler does not export for proofs.
ORDINARY = ("hello factorial overlap reply wc first_line unhex log_offsets line_offsets deltas status permissions "
            "calculator nested commands").split()
WIDTHS = {"8": 8, "16": 16, "32": 32, "64": 64, "size": 64}
LIMITS = {**{"u"+name: (0, 2**bits-1) for name, bits in WIDTHS.items()},
          **{"i"+name: (-2**(bits-1), 2**(bits-1)-1) for name, bits in WIDTHS.items()}}
STOPPED = b"Slop runtime error: "

# The first input byte selects a case. The rest of the input is its text.
FEATURES = r"""use std.arithmetic.{Overflow}
type Option[T] = None | Some(T)
type Pair[A,B] = {first:A,second:B}
type Shape = Blank | Dot | Box(Pair[u8,u16]) | Line(i8)
type Point = {x:usize,y:usize}
type Path = {from:Point,to:Point}
type Tape = {cells:Vec[u16],at:usize}
type Step = static fn(u8)->u8 !{}

fn show(p:Path)->Unit = {
  write_num(p.from.x)
  write_byte(32)
  print_num(p.to.x*100+p.to.y)
}
fn shift(mut p:Point,n:usize)->usize = {
  let before=p.x
  p=Point(p.x+n,p.y)
  if n==9 { return 0 }
  before
}
fn records()->Unit = {
  let mut p=Path(Point(1,2),Point(3,4))
  let q=p
  let n=shift(mut p.to,10)+p.to.x*shift(mut p.from,9)+shift(mut p.from,1)*p.from.x
  show(p)
  show(q)
  print_num(n)
  print_num(if p!=q && q==Path(Point(1,2),Point(3,4)) then 1 else 0)
}
fn scaled(n:i8)->Result[i8,Overflow] = {
  if n==0 { return Ok(100) }
  let more=(n *? 2)?
  Ok(more/3)
}
fn size(s:Shape)->u8 = match s {
  Blank | Dot => 1,
  Box(p) => p.first,
  Line(n) => {
    if n<0 { return 9 }
    u8(n)
  }
}
fn unions()->Unit = {
  print_num(size(Blank)+size(Box(Pair(2,300)))*10+size(Line(-1))*20)
  for i in 0..4 {
    let n=match scaled(i8(i)*40-7) {
      Ok(v) => v,
      Err(e) => {
        print_line("overflow")
        continue
      }
    }
    print_num(n)
  }
  print_num(if Some(Box(Pair(1,2)))==Some(Box(Pair(1,3))) then 1 else 0)
}
fn loops()->Unit = {
  let mut i=0
  let mut total=0
  while true decreases 100-i {
    i=i+1
    if i%2==0 { continue }
    if i>9 { break }
    for j in i..usize_max() {
      if j==i+3 { break }
      total=total+j
    }
  }
  print_num(i*1000+total)
}
fn even(n:usize)->Bool = n==0 || odd(n-1)
fn odd(n:usize)->Bool = n>0 && even(n-1)
fn twice[T:Copy](x:T)->Pair[T,T] ensures out.first==x = Pair(x,x)
fn up(n:u8)->u8 = n+%1
fn calls()->Unit = {
  print_num(if even(300) && !even(301) then twice(u16(7)).second else 0)
  let mut steps=Vec[Step]()
  steps.push(up)
  steps.push(|n| n*%3)
  let triple=steps[1]
  steps.set(0,triple)
  steps.push(up)
  let mut n=u8(200)
  for i in 0..steps.len {
    let f=steps[i]
    n=f(n)
    print_num(n)
  }
}
fn find(in xs:[u16],want:u16)->Option[usize] = {
  for i in 0..xs.len {
    if xs[i]==want { return Some(i) }
  }
  None
}
fn bump(mut n:usize)->Unit = { n=n+1 }
fn add(mut t:Tape,n:u16)->Unit = {
  t.cells.push(n)
  bump(mut t.at)
}
fn vectors()->Unit = {
  let mut t=Tape(Vec[u16](),0)
  for i in 0..5 { add(mut t,u16(i*i)) }
  t.cells.set(1,40)
  let last=t.cells.pop()
  print_num(usize(last)+t.at*100+t.cells.len*1000)
  {
    let part=t.cells[1..3]
    match find(part,4) { Some(i) => print_num(i), None => print_line("none") }
    match find(part,9) { Some(i) => print_num(i), None => print_line("none") }
  }
  let mut rows=Vec[Vec[u8]]()
  rows.push(Vec[u8]())
  rows.push(Vec[u8]())
  rows[1].push(5)
  rows[1].push(6)
  let row=rows.pop()
  rows[0].push(row[1])
  print_num(usize(rows[0][0])*10+row.len)
  let mut data=byte_vec()
  vec_push(mut data,65)
  vec_extend(mut data,"bc")
  let saved=vec_bytes(data)
  vec_clear(mut data)
  vec_extend(mut data,"xyz")
  print_line(saved)
  let view=vec_view(data)
  print_view(view)
  print_num(view.len+vec_len(data))
}
fn searches(s:Bytes)->Unit = {
  for at in 0..s.len+1 {
    print_num(find_byte(s,at,98))
    print_num(rfind_byte(s,at,98))
    print_num(find_bytes(s,at,"b,"))
    print_num(find_bytes(s,at,""))
    print_num(find_any(s,at,",;"))
    print_num(skip_any(s,at,"ab"))
    print_num(skip_range(s,at,97,98))
    print_num(find_control(s,at,44,200))
    print_num(find_non_ascii(s,at))
    if starts_with(s,at,"b,") { print_line("here") }
  }
  if starts_with(s,s.len,"") { print_line("end") }
  if starts_with(s,s.len+1,"") { print_line("past the end") }
  if contains(s,44) { print_line("comma") }
  if is_ascii(s) { print_line("ascii") }
  if s.len>1 && ascii_eq(s[0..2],"aB") { print_line("ab") }
}
fn output()->Unit = {
  err_bytes("a")
  err_line("b")
  report_error("bad",12)
  print_bytes("c\t\"d\"\n")
  let low:i64=-9223372036854775808
  print_num(low)
  write_num(18446744073709551615)
}
fn visit(context:u8,part:Bytes,at:usize)->usize = {
  print_num(at)
  print_num(part.len)
  part.len+usize(context)
}
fn depth(n:usize)->usize = if n==0 then 0 else 1+depth(n-1)
fn stops(k:u8)->Unit = {
  let mut xs=Vec[usize]()
  let s="abc"
  let at=usize(k)
  if k==0 { assert(1>2,"custom message") }
  if k==1 { let x=xs.pop() }
  if k==2 { xs.set(0,1) }
  if k==3 { print_num(xs[at]) }
  if k==4 { print_num(s[at]) }
  if k==5 { print_line(s[2..at]) }
  if k==6 { print_num(find_byte(s,at,1)) }
  if k==7 { print_num(rfind_byte(s,at,1)) }
  if k==8 {
    let mut i=0
    while i<9 decreases i { i=i+1 }
  }
  if k==9 {
    let mut i=3
    while true decreases i { i=i-1 }
  }
  if k==10 { print_num(narrow(at+250)) }
  if k==11 { print_num(xs[at..at].len) }
}
fn main(in src:[u8])->usize = {
  let k=if src.len==0 then 0 else src[0]
  if k==0 { records() }
  if k==1 { unions() }
  if k==2 { loops() }
  if k==3 { calls() }
  if k==4 { vectors() }
  if k==5 { searches(src[1..src.len]) }
  if k==6 { output() }
  if k==7 { print_num(sum_chunks(src,10,3,1,visit)) }
  if k==8 { print_num(depth(src.len)) }
  if k>=100 { stops(k-100) }
  usize(k)+300
}
"""

# Each clause leaves exactly one outcome for an input.
EXACT = """type Pair = {first:u8,second:u16}
type Shape = Blank | Line(i8) | Box(Pair)
type Even = private {half:u8,whole:u8} where whole==half+half
type Step = static fn(u8)->u8 !{}

fn shape(n:u8)->Shape
  ensures match out { Blank => n==0, Line(x) => 0<n && n<10 && x==-1, Box(p) => n>=10 && p==Pair(n,300) }
= if n==0 then Blank else if n<10 then Line(-1) else Box(Pair(n,300))
fn fill(mut xs:Vec[u16],n:u16)->usize
  requires xs.len<isize.max/2
  ensures xs.len==old(xs.len)+1 && all(0,old(xs.len),|i| xs[i]==old(xs[i])) && xs[old(xs.len)]==n
  ensures out==old(xs.len)
= {
  let before=xs.len
  xs.push(n)
  before
}
fn say(n:u8)->Unit
  ensures stdout==concat(decimal(n),"\\n") && stderr==""
= print_num(n)
fn double(n:u8)->Even
  requires n<128
  ensures out.half==n
= Even(n,n+n)
fn up(n:u8)->u8 = n+%1
fn down(n:u8)->u8 = n-%1
fn choose(b:Bool)->Step
  ensures out==(if b then up else down)
= if b then up else down
fn divide(a b:i8)->i8
  requires b!=0 && !(a==i8.min && b==-1)
  ensures out==trunc_div(a,b)
= a/b
fn first(in xs:[u8])->u8
  requires xs.len>0
  ensures out==xs[0]
= xs[0]
fn main()->Unit = ()
"""

# The values of n for which each clause holds, fails and has no meaning. The
# four bytes of xs are 97, 66, 127 and 128.
EDGES = {
    # Byte functions.
    'starts_with(xs,n,"")': ([0, 4], [-1, 5], []),
    'starts_with(xs,n,"B")': ([1], [-1, 0, 2, 4], []),
    'ascii_eq(xs[0..n],"Ab")': ([2], [1, 3], [-1, 5]),
    "is_ascii(xs[0..n])": ([0, 3], [4], [-1, 5]),
    "is_ascii(xs[n..4])": ([4], [0, 3], [-1, 5]),
    "contains(xs,n)": ([97, 127, 128], [-1, 65, 129, 384], []),
    "widen(xs[n])>=127": ([2, 3], [0, 1], [-1, 4]),
    "count_byte(xs,n)==1": ([97, 128], [0, 255], [-1, 256]),
    "byte(n)==xs[0..1]": ([97], [0, 255], [-1, 256]),
    'concat(byte(n),"B",xs[2..3])==xs[0..3]': ([97], [0, 255], [-1, 256]),
    'decimal(n)=="-9223372036854775808"': ([-2**63], [0, 2**63-1], []),
    'decimal(n*2+1)=="18446744073709551615"': ([2**63-1], [0, -2**62], [-2**63, -2**62-1]),
    'decimal(n*2+2)=="2"': ([0], [-2**62-1], [-2**62-2, 2**63-1]),
    # Division.
    "n/3==trunc_div(n,3)": ([-3, 0, 4], [-4, -1], []),
    "n%3==trunc_rem(n,3)": ([-3, 0, 4], [-4, -1], []),
    "10/n==3": ([3], [2, 4], [-3, 0]),
    "10%n==1": ([3, 9], [2, 4], [-3, 0]),
    "trunc_div(-7,n)==-3": ([2], [-2, 7], [0]),
    "trunc_rem(-7,n)==-1": ([-3, -2, 2, 3], [-7, 4, 7], [0]),
    "trunc_div(n,-1)==-n": ([-2**63, 0, 5], [], []),
    # Words.
    "i64(1)<<n>0": ([0, 62], [63], [-1, 64]),
    "i64(-1)>>n==-1": ([0, 63], [], [-1, 64]),
    "n<<1==-2": ([-1, 2**63-1], [0, 1], []),
    "n>>1==-1": ([-2, -1], [-3, 0], []),
    "~n==-n-1": ([-2**63, -1, 0, 2**63-1], [], []),
    "n&-2==n": ([-2, 0, 2], [-1, 1], []),
    "n|1==n": ([-1, 1], [-2, 0], []),
    "n^-1==~n": ([-2**63, 0, 5], [], []),
    "(n+n)&1==0": ([-2**62, 0, 2**62-1], [], [-2**62-1, 2**62]),
    "u8(n)<255": ([0, 254], [255], [-1, 256]),
    "i8(n)!=3": ([-128, 127], [3], [-129, 128]),
    # Unbounded integers and types.
    "n+1>n && n-1<n && n*4!=4": ([-2**63, 0, 2**63-1], [1], []),
    "n==i64.min || n==i64.max": ([-2**63, 2**63-1], [0], []),
    # Connectives.
    "0<=n<4": ([0, 3], [-1, 4], []),
    "0<n!=3<=n+1": ([2, 4], [0, 1, 3], []),
    "n>0 ==> 10/n>=5": ([-1, 0, 2], [3], []),
    "n<=0 || 10/n>=5": ([-1, 0, 2], [3], []),
    "n>0 && 10/n>=5": ([1, 2], [-1, 0, 3], []),
    "!(n>0)": ([-1, 0], [1], []),
    "10/n>=5 && n>0": ([1, 2], [3], [-1, 0]),
    "(if n>0 then 10/n else n)>=0": ([0, 1, 11], [-1], []),
    "all(0,n,|i| widen(xs[i])<200)": ([-1, 0, 4], [], [5]),
    "all(n,4,|i| widen(xs[i])<128)": ([4, 5], [3, 0], [-1]),
    "all(0,3,|i| all(i,n,|j| j<2 ==> i<=j))": ([-1, 0, 5], [], []),
    # Definitions.
    "same(n)==n": ([1, 255], [], [0, 256]),
    "half(n)==4": ([8, 9], [7, 10], [-1]),
    "old(n)==n && old(xs[n])==xs[n]": ([0, 3], [], [-1, 4]),
    "all(0,n,|i| old(xs[i])==xs[i])": ([0, 4], [], [5]),
    "match Wide(n*n) { Wide(a) => a==9 }": ([-3, 3], [9], []),
}
# Each clause above goes with one function of these parameters.
CLAUSES = """type Big = Wide(usize)
fn main()->Unit = ()
fn same(n:u8)->u8 requires n>0 ensures out==n = n
fn half(n:i64)->i64 requires n>=0 ensures out==n/2 = n/2
""" + "".join(f"fn f{i}(in xs:[u8],n:i64)->Unit ensures {clause} = ()\n" for i, clause in enumerate(EDGES))

# The compiler does not check types in a contract, so a tree can hold any of these.
ILL_TYPED = """contains(xs,xs)
contains(xs)
starts_with(xs,0,n)
is_ascii(ys)
ascii_eq(xs,ys)
widen(xs)==1
byte(b)==xs
concat(xs,n)==xs
concat(xs)==xs
concat(ys,ys)==xs
trunc_div(b,1)==1
u8(xs)==1
u8(n,n)==1
xs==n
ys==ys
n==b
b<b
xs<xs
Pair(1,2)==Wide(1)
n+b==1
-b==1
~b==1
n&b==1
n&m==1
n<<b==1
n && b
b && n
!b || n
n ==> b
b ==> n
!n
n
if n then b else b
all(0,b,|i| b)
all(0,n,|i| i)
xs[b]==1
xs[0..b]==xs
n[0]==1
n.len==1
xs.size==1
same(b)==1
same()==1
total(ys)==1
bare(n)==1
Wide(b)==Wide(1)
Wide==Wide(1)
Pair(1)==Pair(1,2)
Pair(1,b)==Pair(1,2)
Some(1)==None
match n { Wide(a) => b }
match Wide(n) { Wide(a) => a }
match Wide(n) { Wide => b }
match Wide(n) { Other(a) => b }
out==1
missing==1
missing(n)==1
old(old(n))==n
usize_max()==n
n+%1==2""".splitlines()
TYPES = """type Big = Wide(usize)
type Pair = {first:u8,second:u16}
fn main()->Unit = ()
fn same(n:u8)->u8 requires n>0 ensures out==n = n
fn total(in xs:[u8])->usize ensures out==xs.len = xs.len
fn bare(n:i64)->i64 ensures out>=n = n
""" + "".join(f"fn f{i}(in xs:[u8],in ys:[u16],n:i64,m:u8,b:Bool)->Unit ensures {clause} = ()\n"
              for i, clause in enumerate(ILL_TYPED))

# The tests below give each of these more work than the default budget allows.
ENDLESS = """type Option[T] = None | Some(T)
type Named = {name:Bytes}
type Node = {left:usize,right:usize}
type Big = Wide(usize)
fn spin(n:usize)->Unit = {
  let mut left=n
  while true decreases left { left=left-1 }
}
fn count(n:usize)->Unit = {
  for i in 0..n { () }
}
fn forever(n:usize)->usize = 1+forever(n)
fn pair(n:usize)->Node = Node(pair(n).left,1+(2+(3+pair(n).right)))
fn grow(n:usize)->usize = {
  let mut data=byte_vec()
  for i in 0..n { vec_extend(mut data,"0123456789012345678901234567890123456789") }
  vec_len(data)
}
fn say(n:usize)->Unit = {
  for i in 0..n { print_line("0123456789012345678901234567890123456789") }
}
fn compare(s:Bytes,n:usize)->Unit = {
  for i in 0..n { let same=s==s }
}
fn boxes(s:Bytes,n:usize)->Unit = {
  let box=Some(Named(s))
  for i in 0..n { let same=box==box }
}
fn search(s:Bytes,n:usize)->Unit = {
  for i in 0..n { let at=find_byte(s,0,7) }
}
fn scan(s w:Bytes)->usize = find_any(s,0,w)
fn circular(n:usize)->usize ensures out==circular(n) = n
fn tower(n:usize)->usize
  ensures out==(if n==0 then 3 else match Wide(tower(n-1)) { Wide(a) => a*a })
= 3
fn square(n:usize)->Bool ensures out==all(0,n,|i| all(0,n,|j| i*j>=0)) = true
fn size(in xs:[u16])->usize ensures out==xs.len = xs.len
fn down(n:usize)->usize = if n==0 then usize_max() else down(n-1)
fn main()->Unit = ()
"""


def octets(data):
    return {"len": len(data), "default": 0, "items": [[i, byte] for i, byte in enumerate(data) if byte]}


def cells(value):
    result = [value["default"]] * value["len"]
    for i, item in value["items"]:
        result[i] = item
    return result


def load(path, root=None, target=None):
    """Read the checked tree of a program, or of a library through its first function."""
    source = path.read_text()
    main = re.search(r"^fn main\(", source, re.M)
    name = "main" if main else re.search(r"^(?:pub )?fn (\w+)", source, re.M)[1]
    command = command_for(COMPILER, ROOT, path, root, target=target, subject=name)
    return contracts.Program(native([*map(str, command), "--proof-unit" if main else "--proof-library"]))


def named(program):
    return {fn.name: fn for fn in program.functions.values()}


class Sampler:
    """Draw small values, type limits and the numbers and bytes that a program mentions."""

    def __init__(self, program, seed):
        self.program = program
        self.random = random.Random(seed)
        self.tiny = False
        literals = [(node.kind, node.args[0].text) for fn in program.functions.values()
                    for node in preorder(fn.node) if node.kind in ("number", "string")]
        self.numbers = sorted({0}.union(*({int(text)-1, int(text), int(text)+1}
                                          for kind, text in literals if kind == "number")))
        self.bytes = sorted({0}.union(*(byte_logic.decode_literal(text)
                                        for kind, text in literals if kind == "string")))

    def inputs(self, fn):
        # A precondition that relates several numbers seldom holds unless
        # all of them are small at once.
        self.tiny = self.random.random() < .5
        return {name: self.value(ty) for name, ty in evaluate.parameters(fn).items()}

    def value(self, ty):
        program, draw = self.program, self.random
        if ty in program.bounds:
            lo, hi = program.bounds[ty]
            number = draw.choice((draw.choice(self.numbers), -draw.choice(self.numbers), draw.randint(-4, 12),
                                  draw.choice((lo, lo+1, hi-1, hi)), draw.randint(lo, hi)))
            return max(lo, min(draw.randint(-1, 4) if self.tiny else number, hi))
        if ty == "Bool":
            return draw.random() < .5
        if kind := evaluate.element(ty):
            size, default = draw.randint(0, 8 if self.tiny else 4), self.value(kind)
            known = kind == "u8" and draw.random() < .6
            items = [[i, draw.choice(self.bytes) if known else self.value(kind)] for i in range(size)]
            # Leave some cells to the default and spell others out.
            return {"len": size, "default": default, "items": [item for item in items if draw.random() < .9]}
        if ty in program.static.types:
            name, file = draw.choice(program.static.labels[ty])
            return {"function": name, "file": file}
        if ty in program.records:
            return {key: self.value(part) for key, part in program.records[ty].items()}
        label, payload = draw.choice([*evaluate.cases(program, ty).items()])
        return label if payload is None else {label: self.value(payload)}

    def near(self, types, outcome):
        """Change one output of a correct outcome, and only one cell of a slice."""
        wrong = copy.deepcopy(outcome)
        name = self.random.choice([*wrong])
        if isinstance(wrong[name], dict) and wrong[name].get("len") and self.random.random() < .8:
            i = self.random.randrange(wrong[name]["len"])
            wrong[name]["items"] = [item for item in wrong[name]["items"] if item[0] != i]
            wrong[name]["items"].append([i, self.value(evaluate.element(types[name]))])
        elif type(wrong[name]) is int and self.random.random() < .8:
            lo, hi = self.program.bounds[types[name]]
            wrong[name] = max(lo, min(wrong[name]+self.random.choice((-1, 1)), hi))
        else:
            wrong[name] = self.value(types[name])
        return wrong


def slots(program, fn):
    return fn.output_slots | dict.fromkeys(program.output.used[fn.symbol], "Bytes")


def symbolic(check, ty, value):
    """Write a concrete value in the form that the verifier uses."""
    program, ops, site = check.program, check.ops, check.fn.node
    if ty == "Bool" or ty in program.bounds:
        return ops.BoolVal(value) if ty == "Bool" else ops.IntVal(value)
    if ty in program.markers:
        return contracts.Marker(ty)
    if ty in program.static.types:
        labels = program.static.labels[ty]
        return static_calls.Reference(ty, ops.IntVal(labels.index((value["function"], value["file"]))), labels)
    if ty in program.records:
        return Product(ty, {key: symbolic(check, part, value[key]) for key, part in program.records[ty].items()})
    if kind := evaluate.element(ty):
        if kind == "u8":
            return check.literal(bytes(cells(value)))
        labels = check.element_labels(kind, site)
        data = ops.K(ops.IntSort(), ops.IntVal(0))
        for i, cell in enumerate(cells(value)):
            data = ops.Store(data, i, labels.index((cell["function"], cell["file"])) if labels else cell)
        return contracts.Slice(kind, data, ops.IntVal(0), ops.IntVal(value["len"]), [], labels=labels)
    # Only the active case has a known payload. The others stay arbitrary.
    (label, payload), = value.items() if isinstance(value, dict) else [(value, None)]
    parts = {}
    for key, part in evaluate.cases(program, ty).items():
        arbitrary = part and key != label
        parts[key] = check.fresh(part, site) if arbitrary else symbolic(check, part, payload) if part else None
    if ty in program.options:
        return contracts.Option(ty, ops.BoolVal(label == "Some"), parts["Some"])
    if ty in program.results:
        return contracts.Outcome(ops.BoolVal(label == "Ok"), parts["Ok"], parts["Err"])
    return contracts.Union(ty, ops.IntVal([*parts].index(label)), parts)


def reading(program, fn, inputs, outcome):
    """Ask the verifier whether an outcome meets the postcondition."""
    check = contracts.Check(program, fn)
    before = {name: symbolic(check, ty, inputs[name]) for name, ty in evaluate.parameters(fn).items()}
    after = before | {name: symbolic(check, ty, outcome[name]) for name, ty in slots(program, fn).items()}
    claim = z3.And(*[check.predicate(clause, after, before, check_reads=True) for clause in fn.post])
    for goal, answer in ((z3.Not(claim), True), (claim, False)):
        solver = z3.Solver()
        solver.add(goal)
        if solver.check() == z3.unsat:
            return answer
    raise AssertionError("the solver could not decide a concrete claim")


def expressions(ty):
    """Map each expression over a and b to its type."""
    table = {f"a{op}b": ty for op in "+ - * / % +% -% *% +| -| *| & | ^ << >>".split()}
    table.update({f"a{op}?b": f"Result[{ty},Overflow]" for op in "+-*"})
    table.update({f"a{op}b": "Bool" for op in ("<", ">=", "==")})
    table.update({f"{to}(a)": to for to in LIMITS})
    table["~a"] = ty
    if ty[0] == "i":
        table["-a"] = ty
    if ty == "usize":
        table["narrow(a)"] = "u8"
    return table


def edges(ty):
    """The limits of a type, its width as a shift count and a few small numbers."""
    lo, hi = LIMITS[ty]
    width = (hi-lo).bit_length()
    return sorted(n for n in {lo, lo+1, -7, -1, 0, 1, 2, 7, width-1, width, hi//2+1, hi-1, hi} if lo <= n <= hi)


def arithmetic():
    """A function for each expression, and a main that prints any of them at two edges."""
    lines, chosen = ["use std.arithmetic.{Overflow}"], []
    for t, ty in enumerate(LIMITS):
        shown = []
        for k, (term, result) in enumerate(expressions(ty).items()):
            lines.append(f"fn {ty}_{k}(a b:{ty})->{result} = {term}")
            call = f"{ty}_{k}(a,b)"
            if result == "Bool":
                call = f"(if {call} then 1 else 0)"
            text = f"print_num({call})"
            if result.startswith("Result"):
                text = f'match {call} {{ Ok(n) => print_num(n), Err(e) => print_line("overflow") }}'
            shown.append(f"  if k=={k} {{ {text} }}")
        lines += [f"fn show_{ty}(k:u8,a b:{ty})->Unit = {{", *shown, "}"]
        *some, last = edges(ty)
        chain = "".join(f"if i=={i} then {n} else " for i, n in enumerate(some))
        lines.append(f"fn edge_{ty}(i:u8)->{ty} = {chain}{last}")
        chosen.append(f"    if src[at]=={t} {{ show_{ty}(src[at+1],edge_{ty}(src[at+2]),edge_{ty}(src[at+3])) }}")
    return "\n".join([*lines, "fn main(in src:[u8])->Unit = {", "  let mut at=0",
                      "  while at<src.len decreases src.len-at {", *chosen, "    at=at+4", "  }", "}", ""])


class Programs(unittest.TestCase):
    def program(self, source, target=None):
        work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="slop evaluate ")))
        path = work / "main.slop"
        path.write_text(source)
        return load(path, target=target)

    def build(self, source):
        program = self.program(source)
        path = Path(program.paths[0])
        env = dict(os.environ, SLOPC=str(COMPILER), PYTHON=sys.executable, TMPDIR=str(path.parent), CC="cc")
        result = subprocess.run([ROOT / "slop", "build", "--no-verify", path, "-o", path.with_suffix("")],
                                capture_output=True, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return program, path.with_suffix("")

    def refused(self, reason, action, *args, **options):
        with self.assertRaisesRegex(evaluate.Unsupported, reason):
            self.fail(action(*args, **options))


class Bodies(Programs):
    """A body must do what the compiled program does."""

    def agree(self, program, text, status, stdout, stderr, steps=evaluate.STEPS):
        main = program.functions["main"]
        inputs = {name: octets(text) for name, _, _ in main.params}
        try:
            result = evaluate.call(program, main, inputs, steps=steps)
        except evaluate.Stopped as exc:
            self.assertEqual((status, stderr), (2, STOPPED+str(exc).encode()+b"\n"), text[:80])
            return
        written = [bytes(cells(result.get(name, octets(b"")))) for name in ("stdout", "stderr")]
        self.assertEqual((result.get("out", 0) % 256, *written), (status, stdout, stderr), text[:80])
        # A contract that leaves out a stream does not allow writing to it.
        said = all(name in evaluate.writable(main) for name, text in zip(("stdout", "stderr"), written) if text)
        self.assertIs(evaluate.permits(program, main, inputs, result, steps=steps), said)

    def test_recorded_runs(self):
        for table, root, count in (("examples/contracts/tests.tsv", None, 49), ("examples/tests.tsv", ROOT, 15)):
            rows = [row.split("\t") for row in (ROOT / table).read_text().splitlines()[1:]]
            rows = [row for row in rows if not root or row[0] in ORDINARY]
            self.assertEqual(len(rows), count)
            for name, path, *streams, status in (row[:6] for row in rows):
                with self.subTest(name):
                    program = load(ROOT / path, root)
                    text, stdout, stderr = (s.encode().decode("unicode_escape").encode("latin-1") for s in streams)
                    if name == "supervised_count":
                        # A lost worker changes this result, so it does not follow from the input.
                        self.refused("lose a worker", self.agree, program, text, 0, stdout, stderr)
                    else:
                        self.agree(program, text, int(status), stdout, stderr)

    def test_language_features(self):
        program, binary = self.build(FEATURES)
        texts = [bytes([k]) for k in (0, 1, 2, 3, 4, 6, *range(100, 113))]
        texts += [b"\5"+text for text in (b"", b"ab,b,;ab", b"AB\0,\xc8b\xff", b"aB", b"\x7f", b"\x80", b" \x1f")]
        # The first chunk ends after the first newline past its smallest
        # size. The second has no newline to end at.
        texts += [b"\7" + b"x"*300_000 + b"\n" + b"y"*270_000, b"\7" + b"\n"*(1 << 18) + b"z", b"\7", b"\b"*510]
        stopped = 0
        for text in texts:
            result = subprocess.run([binary], input=text, capture_output=True)
            stopped += result.returncode == 2
            self.agree(program, text, result.returncode, result.stdout, result.stderr, steps=5_000_000)
        self.assertEqual(stopped, 12)
        # The binary counts only the calls of recursive functions. Every run
        # that it stops for having too many is refused here.
        deep = subprocess.run([binary], input=b"\b"*512, capture_output=True)
        self.assertEqual((deep.returncode, deep.stderr), (2, STOPPED+b"recursion limit exceeded in depth\n"))
        self.refused("too many active calls", self.agree, program, b"\b"*512, 2, b"", deep.stderr)

    def test_arithmetic_at_the_limits_of_every_type(self):
        program, binary = self.build(arithmetic())
        functions = named(program)
        batch, printed, stops, results = bytearray(), [], {}, {}
        for t, ty in enumerate(LIMITS):
            for k, term in enumerate(expressions(ty)):
                for i, a in enumerate(edges(ty)):
                    for j, b in enumerate(edges(ty) if "b" in term else [0]):
                        case = bytes([t, k, i, j])
                        try:
                            out = evaluate.call(program, functions[f"{ty}_{k}"], {"a": a, "b": b})["out"]
                        except evaluate.Stopped as exc:
                            stops.setdefault((ty, term, str(exc)), []).append(case)
                            continue
                        results[ty, term, a, b] = out
                        batch += case
                        printed.append("overflow" if out == {"Err": "Overflow"} else
                                       str(int(out["Ok"] if isinstance(out, dict) else out)))
        native_run = subprocess.run([binary], input=batch, capture_output=True)
        self.assertEqual((native_run.returncode, native_run.stderr), (0, b""))
        self.assertEqual(native_run.stdout.decode().split(), printed)
        self.assertGreater(len(printed), 20_000)
        # A stop ends the process, so run a few of each kind on their own.
        self.assertGreater(len(stops), 140)
        for (ty, term, message), rows in stops.items():
            for case in rows[::len(rows)//4 or 1]:
                run = subprocess.run([binary], input=case, capture_output=True)
                self.assertEqual((run.returncode, run.stdout, run.stderr),
                                 (2, b"", STOPPED+message.encode()+b"\n"), (ty, term, case))
        # The fallible forms printed above say which of the others stop.
        for (ty, term, a, b), out in results.items():
            if "?" in term:
                self.assertEqual("Err" in out, (ty, term.replace("?", ""), a, b) not in results, (ty, term, a, b))

    def test_results_that_do_not_follow_from_the_input(self):
        program = self.program('fn moment(n:usize)->usize = monotonic_ms()\nfn main()->Unit = ()\n'
                               'fn stored(n:usize)->Bytes = read_file("/dev/null")\n'
                               "fn fraction(n:usize)->Bool = 1.5<2.0\n")
        for name in ("moment", "stored", "fraction"):
            self.refused("no concrete rule", evaluate.call, program, named(program)[name], {"n": 1})


class Meaning(Programs):
    """A contract must mean what the verifier proves about it."""

    def samples(self, program, fn, sampler, wanted):
        """Yield accepted inputs with the outcome of the body, or with None if that takes too long."""
        for _ in range(10*wanted):
            inputs = sampler.inputs(fn)
            if self.decide(evaluate.admits, program, fn, inputs) is not False:
                yield inputs, self.decide(evaluate.call, program, fn, inputs)
                wanted -= 1
                if not wanted:
                    break

    def decide(self, action, *args):
        try:
            return action(*args, steps=20_000)
        except evaluate.Unsupported as exc:
            # Nothing else may be missing, and no contract may be undefined.
            self.assertRegex(str(exc), "too long|lose a worker", args[1:])
            return None

    def test_verified_bodies_meet_their_contracts(self):
        refused, checked = set(), 0
        for path in CONTRACTS:
            program = load(path)
            for fn in program.functions.values():
                if not fn.post:
                    continue
                kept, sampler = 0, Sampler(program, f"{path.stem} {fn.symbol}")
                for inputs, outcome in self.samples(program, fn, sampler, 200):
                    allowed = None
                    if outcome is not None:
                        allowed = self.decide(evaluate.permits, program, fn, inputs, outcome)
                    if allowed is None:
                        refused.add(f"{path.stem}.{fn.name}")
                        continue
                    self.assertTrue(allowed, (path.name, fn.name, inputs, outcome))
                    kept += 1
                self.assertGreater(kept, 20, (path.name, fn.name))
                checked += kept
        # Four functions loop as often as their argument says. The others
        # with no answer start worker processes.
        self.assertEqual(refused, {"batches.split", "batches.packed", "countdown.countdown",
                                   "pairs.complete_pairs", "supervised_count.checked", "supervised_count.main"})
        self.assertGreater(checked, 20_000)

    def test_the_verifier_reads_each_outcome_the_same_way(self):
        answers = {True: 0, False: 0}
        for path in CONTRACTS:
            program = load(path)
            # Proof calls need the equations and lambda bodies of a checked program.
            program.equations.plan(program, program.runtime_calls)
            program.equations.checked.update(program.functions)
            for name in program.static.expressions:
                contracts.Check(program, program.functions[name]).verify()
            for fn in program.functions.values():
                varied = fn.output_slots | dict.fromkeys(program.output.writes[fn.symbol], "Bytes")
                # The verifier only bounds a count inside a complete proof.
                if not fn.post or not varied or "count_byte" in program.called_names:
                    continue
                sampler = Sampler(program, f"near {path.stem} {fn.symbol}")
                for inputs, outcome in self.samples(program, fn, sampler, 8):
                    if outcome is None:
                        continue
                    for candidate in (outcome, sampler.near(varied, outcome), sampler.near(varied, outcome)):
                        allowed = self.decide(evaluate.permits, program, fn, inputs, candidate)
                        if allowed is None:
                            continue
                        try:
                            evaluate.Run(program).slots(slots(program, fn), candidate)
                        except evaluate.Invalid:
                            # The verifier never considers a record that breaks its invariant.
                            self.assertFalse(allowed)
                            continue
                        self.assertEqual(allowed, reading(program, fn, inputs, candidate),
                                         (path.name, fn.name, inputs, candidate))
                        answers[allowed] += 1
        self.assertGreater(min(answers.values()), 500, answers)

    def test_contracts_at_the_edge_of_their_meaning(self):
        program = self.program(CLAUSES)
        program.equations.plan(program, program.runtime_calls)
        program.equations.checked.update(program.functions)
        functions = named(program)
        for i, (clause, (holds, fails, undefined)) in enumerate(EDGES.items()):
            fn = functions[f"f{i}"]
            with self.subTest(clause):
                for n in holds+fails+undefined:
                    inputs = {"xs": octets(b"aB\x7f\x80"), "n": n}
                    if n in undefined:
                        self.refused("undefined", evaluate.permits, program, fn, inputs, {})
                        continue
                    self.assertIs(evaluate.permits(program, fn, inputs, {}), n in holds, n)
                    self.assertIs(reading(program, fn, inputs, {}), n in holds, n)
                # The verifier first proves that a clause always has a meaning.
                try:
                    contracts.Check(program, fn).verify()
                    self.assertEqual(fails+undefined, [])
                except contracts.Rejected as failure:
                    self.assertEqual(failure.diagnostic["code"] == "postcondition", not undefined)

    def test_contracts_with_wrong_types_have_no_answer(self):
        program = self.program(TYPES)
        functions = named(program)
        inputs = {"xs": octets(b"ab"), "ys": octets(b"ab"), "n": 1, "m": 1, "b": True}
        for i, clause in enumerate(ILL_TYPED):
            with self.subTest(clause):
                # The message must not blame these values.
                self.refused("^(?!.*undefined)", evaluate.permits, program, functions[f"f{i}"], inputs, {})
                with self.assertRaises(contracts.Rejected) as failure:
                    contracts.Check(program, functions[f"f{i}"]).verify()
                self.assertNotEqual(failure.exception.diagnostic["code"], "postcondition")

    def test_counterexamples_fail_here_too(self):
        option, step = "type Option[T] = None | Some(T)\n", "type Step = static fn(u8)->u8 !{}\n"
        for code, message, source in (
                ("postcondition", None, option + "fn f(n:u8)->Option[u8] ensures out==Some(n)"
                                                 " = if n==3 then None else Some(n)"),
                ("postcondition", None, "fn f(mut xs:Vec[u16])->Unit ensures xs.len==old(xs.len) && "
                                        "all(0,xs.len,|i| xs[i]==0) = { if xs.len>0 { xs.set(0,0) } }"),
                ("postcondition", None, "fn f(n:u8)->Unit ensures stdout==decimal(n) = print_num(n)"),
                ("postcondition", None, step + "fn up(n:u8)->u8 = n+%1\nfn down(n:u8)->u8 = n-%1\n"
                                               "fn f(b:Bool)->Step ensures out==(if b then up else down)"
                                               " = if b then down else up"),
                ("record_invariant", None, "type Even = private {n:u8} where n%2==0\n"
                                           "fn f(n:u8)->Even ensures out.n==n = Even(n)"),
                ("out_of_range", "subtraction underflow", "fn f(n:u8)->u8 ensures out<n = n-1"),
                ("out_of_range", "negation overflow", "fn f(n:i8)->i8 ensures out==-n = -n"),
                ("out_of_range", "integer conversion", "fn f(n:i8)->u8 ensures out==n = u8(n)"),
                ("zero_divisor", "division by zero", "fn f(a b:u8)->u8 ensures out<=a = a/b"),
                ("shift_count", "shift count", "fn f(n:u8)->u8 ensures out>0 = 1<<n"),
                ("out_of_bounds", "vector index",
                 "fn f(in xs:[u16],i:usize)->Bool ensures out==(i<xs.len) = xs[i]>=0"),
                ("assertion", "too big", 'fn f(n:u8)->u8 ensures out==n = { assert(n<9,"too big")\n n }')):
            with self.subTest(source):
                program = self.program(source + "\nfn main()->Unit = ()\n")
                with self.assertRaises(contracts.Rejected) as failure:
                    program.verify(executable=True)
                issue, fn = failure.exception.diagnostic, named(program)["f"]
                self.assertEqual((issue["code"], issue["witness"]), (code, "input"))
                self.assertTrue(evaluate.admits(program, fn, issue["inputs"]))
                if message:
                    with self.assertRaisesRegex(evaluate.Stopped, message):
                        evaluate.call(program, fn, issue["inputs"])
                    continue
                outcome = evaluate.call(program, fn, issue["inputs"])
                self.assertFalse(evaluate.permits(program, fn, issue["inputs"], outcome))
                if code == "postcondition":
                    self.assertEqual(outcome.keys(), issue["outcome"].keys())
                    for name, ty in slots(program, fn).items():
                        self.assertTrue(evaluate.same(program, ty, outcome[name], issue["outcome"][name]), name)


class Outcomes(Programs):
    """Only values that the contract allows may pass."""

    def test_wrong_outcomes(self):
        program = self.program(EXACT)
        program.verify(executable=True)
        file, functions = program.paths[0], named(program)

        def words(*items):
            return {"len": len(items), "default": 0, "items": [[i, item] for i, item in enumerate(items)]}

        def box(first, second):
            return {"Box": {"first": first, "second": second}}

        big, small, new = {"n": 12}, {"n": 4}, {"xs": words(5, 6, 7), "n": 9}
        for name, inputs, right, wrong in (
                ("shape", big, {"out": box(12, 300)}, [{"out": out} for out in (
                    box(12, 301), box(11, 300), box(True, 300), box(12, 65836), {"Box": {"first": 12}},
                    {"Box": 12}, "Box", "Blank", {"Blank": 12}, {"Line": -1}, {"Line": 12}, {"Other": 12},
                    "Other", 12, None)]),
                ("shape", small, {"out": {"Line": -1}}, [{"out": out} for out in (
                    {"Line": -2}, {"Line": 255}, "Line", box(4, 300), "Blank", {"Line": -1, "Blank": None})]),
                ("shape", {"n": 0}, {"out": "Blank"}, [{"out": out} for out in (
                    {"Blank": None}, {"Blank": 0}, {"Line": -1}, box(0, 300))]),
                ("fill", new, {"xs": words(5, 6, 7, 9), "out": 3},
                 [{"xs": words(*items), "out": 3} for items in (
                     (5, 0, 7, 9), (5, 6, 8, 9), (5, 6, 7, 8), (5, 6, 7), (5, 6, 7, 9, 0), (65541, 6, 7, 9))]
                 + [{"xs": words(5, 6, 7, 9), "out": 4}, {"xs": 3, "out": 3}]),
                ("say", {"n": 205}, {"stdout": octets(b"205\n"), "stderr": octets(b"")},
                 [{"stdout": octets(out), "stderr": octets(err)} for out, err in (
                     (b"204\n", b""), (b"205", b""), (b"205\n\n", b""), (b"", b""), (b"205\n", b"x"))]),
                ("double", small, {"out": {"half": 4, "whole": 8}},
                 [{"out": {"half": half, "whole": whole}} for half, whole in ((4, 9), (5, 10), (4, 264))]),
                ("choose", {"b": True}, {"out": {"function": "up", "file": file}},
                 [{"out": {"function": "down", "file": file}}, {"out": {"function": "up", "file": "other"}},
                  {"out": "up"}]),
                ("divide", {"a": -7, "b": 2}, {"out": -3}, [{"out": -4}, {"out": 3}, {"out": False}])):
            fn = functions[name]
            outcome = evaluate.call(program, fn, inputs)
            self.assertEqual(outcome.keys(), right.keys())
            for key, ty in slots(program, fn).items():
                self.assertTrue(evaluate.same(program, ty, outcome[key], right[key]), (name, outcome))
            self.assertIs(evaluate.permits(program, fn, inputs, right), True)
            for other in wrong:
                self.assertIs(evaluate.permits(program, fn, inputs, other), False, (name, inputs, other))
        # A default can stand for a wrong cell as well as a listed one can.
        self.assertFalse(evaluate.permits(program, functions["fill"], new, {
            "xs": {"len": 4, "default": 6, "items": [[0, 5], [3, 9]]}, "out": 3}))

    def test_inputs_outside_the_precondition(self):
        program = self.program(EXACT)
        functions = named(program)
        for name, inputs, outcome in (
                ("double", {"n": 128}, {"half": 128, "whole": 256}), ("first", {"xs": octets(b"")}, 0),
                ("divide", {"a": 1, "b": 0}, 0), ("divide", {"a": 1, "b": 200}, 0),
                ("shape", {"n": -1}, "Blank")):
            self.assertIs(evaluate.admits(program, functions[name], inputs), False)
            self.assertIs(evaluate.permits(program, functions[name], inputs, {"out": outcome}), False)
        # A caller that names the wrong values made a mistake. That is not an answer.
        text = octets(b"a")
        for inputs, outcome in (({}, {"out": 1}), ({"xs": text}, {}), ({"xs": text, "y": 1}, {"out": 97}),
                                ({"xs": {"len": 2, "symbolic": True}}, {"out": 97})):
            self.refused("expected a value|does not list",
                         evaluate.permits, program, functions["first"], inputs, outcome)

    def test_two_spellings_of_one_value(self):
        program = self.program(EXACT)

        def words(size, default, *items):
            return {"len": size, "default": default, "items": [*items]}

        huge = 2**63
        for ty, left, right, equal in (
                ("Bytes", octets(b"a\0"), words(2, 97, [1, 0]), True),
                ("Bytes", octets(b"a"), octets(b"a\0"), False),
                ("0Vu16", words(huge, 4), words(huge, 4, [9, 4]), True),
                ("0Vu16", words(huge, 4), words(huge, 4, [9, 5]), False),
                ("0Vu16", words(huge, 4), words(huge, 5), False),
                ("0Vu16", words(1, 4, [0, 7]), words(1, 5, [0, 7]), True),
                ("0Vu16", words(0, 4), words(0, 5), True),
                ("0_Shape", {"Box": {"first": 1, "second": 2}}, {"Box": {"second": 2, "first": 1}}, True),
                ("0_Shape", {"Box": {"first": 1, "second": 2}}, {"Box": {"first": 1, "second": 3}}, False),
                ("0_Shape", "Blank", {"Line": 0}, False), ("u8", 1, 2, False), ("Bool", True, True, True)):
            self.assertIs(evaluate.same(program, ty, left, right), equal, (ty, left, right))
            self.assertIs(evaluate.same(program, ty, right, left), equal, (ty, left, right))
        for ty, value in (("u8", 256), ("u8", True), ("Bool", 1), ("0_Shape", "Box"), ("Bytes", b"a"),
                          ("Bytes", words(1, 0, [1, 1])), ("Bytes", words(1, 0, [-1, 1])), ("Bytes", words(-1, 0)),
                          ("Bytes", words(True, 0)), ("Bytes", {"len": 0, "default": 0}),
                          ("0_Even", {"half": 1, "whole": 3})):
            self.refused("is not a", evaluate.same, program, ty, value, value)


class Limits(Programs):
    """Work that is too large must be refused quickly and never decided."""

    def test_endless_and_huge_runs(self):
        program = self.program(ENDLESS)
        functions, depth = named(program), sys.getrecursionlimit()

        def fill(size, byte):
            return {"len": size, "default": byte, "items": []}

        # Without its limit, almost every one of these would still finish. A
        # broken limit then fails the test and does not hang it.
        long, vast = {"s": fill(300_000, 0), "n": 1000}, {"xs": fill(2**62, 0)}
        for name, inputs, *outcome in (
                ("spin", {"n": 10**6}), ("count", {"n": 10**6}), ("grow", {"n": 10**5}), ("say", {"n": 10**5}),
                ("compare", long), ("boxes", long), ("search", {"s": fill(300_000, 0), "n": 50}),
                ("scan", {"s": fill(50_000, 0), "w": fill(50_000, 1)}),
                ("size", vast), ("size", vast, {"out": 2**62}), ("forever", {"n": 1}), ("pair", {"n": 1}),
                ("circular", {"n": 1}, {"out": 1}), ("tower", {"n": 24}, {"out": 3}),
                ("square", {"n": 1000}, {"out": True})):
            with self.subTest(name, outcome=outcome):
                began = time.monotonic()
                self.refused("too (long|many|deeply|large)", evaluate.permits if outcome else evaluate.call,
                             program, functions[name], inputs, *outcome)
                # Each takes under a second. Allow for a busy computer.
                self.assertLess(time.monotonic()-began, 20)
        self.assertEqual(sys.getrecursionlimit(), depth)

    def test_active_calls_and_words_depend_on_the_target(self):
        for target, bits, most in ((None, 64, 512), ("wasm32-wasi", 32, 128)):
            program = self.program(ENDLESS, target)
            down = named(program)["down"]
            self.assertEqual(evaluate.call(program, down, {"n": most-1}), {"out": 2**bits-1})
            self.refused("too many active calls", evaluate.call, program, down, {"n": most})

    def test_the_caller_sets_the_budget(self):
        program = self.program(ENDLESS)
        count = named(program)["count"]
        self.assertEqual(evaluate.call(program, count, {"n": 100}, steps=1000), {})
        self.refused("too long", evaluate.call, program, count, {"n": 1000}, steps=1000)
        square = named(program)["square"]
        self.assertTrue(evaluate.permits(program, square, {"n": 3}, {"out": True}, steps=1000))
        self.refused("too long", evaluate.permits, program, square, {"n": 30}, {"out": True}, steps=1000)


if __name__ == "__main__":
    unittest.main()
