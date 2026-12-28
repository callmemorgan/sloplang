"""Keep the document that `slop guide` prints short, and check every piece of code in it."""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SLOP = ROOT / "slop"
COMPILER = Path(shutil.which(os.environ.get("SLOPC", str(ROOT / "build/slopc")))).resolve()
# The launcher needs an executable path for Python, even when the shell has a builtin of the same name.
FALSE = shutil.which("false")
# A Git setup on this computer must not change what the tests see.
GIT = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
GUIDE = (ROOT / "design/short-guide.md").read_text()
EXAMPLES = re.findall(r"^```slop\n(.*?)^```", GUIDE, re.M | re.S)
LIMIT = 8_000
MAIN = "fn main()->Unit = ()\n"
# A library needs a public function that promises something.
ANSWER = "\npub fn answer()->usize !{}\n  ensures out==0\n= 0\n"
try:
    import tiktoken
except ImportError:
    tiktoken = None

# The files that the guide names in its commands and imports, and some of the "other files" that it mentions.
FILES = {
    "promises/shapes.slop": "pub fn area(w h:u32)->u64 !{} ensures out==w*h = 0\n",
    "app.slop": "use shapes.{area,weight}\n\nfn main()->Unit\n  ensures stdout.len>0\n= print_num(area(2,3)+weight(4))\n",
    "shapes.slop": "pub fn area(w h:u32)->u64 !{}\n  ensures out==w*h\n= u64(w)*u64(h)\n\npub fn weight(n:u32)->u64 !{}\n  ensures out==n\n= u64(n)\n",
    "geo/shapes.slop": "pub type Size = {w:u32,h:u32}\npub fn area(w h:u32)->u64 = u64(w)*u64(h)\n",
    "geo/walls.slop": "use option.{Option}\n\npub fn wall(n:u32)->Option[u32] !{}\n  ensures out==Some(n)\n= Some(n)\n",
    "grid.slop": "pub fn clear(mut xs:[u8])->Unit !{state}\n  ensures all(0,xs.len,|i| xs[i]==0)\n= {\n  for i in 0..xs.len\n"
                 "    invariant all(0,i,|j| xs[j]==0) { xs.set(i,0) }\n}\n\npub fn step(in xs:[u8],i:usize)->u8 !{}\n"
                 "  ensures out==(if i<xs.len then xs[i] else 0)\n= if i<xs.len then xs[i] else 0\n",
    "option.slop": "pub type Option[T] = None | Some(T)\n",
}

# Every piece of code that a sentence or a table of the guide quotes is somewhere in RIGHT, PROVED or WRONG.
# RIGHT has to compile.
RIGHT = r"""use geo.shapes.{Size,area}
use option.{Option}
use std.arithmetic.{Overflow}
use std.parse.{parse_nums}
use std.parse.{try_parse_num,try_parse_nums}

type P = {x:u32,y:u32}
type R = {name:Bytes,rows:Vec[Bytes]}
type Bag = {items:Vec[u32],n:usize}
type E = Bad
type Shape = Dot | Line | Circle(u32) | Box(Size)

fn limit()->usize = 64
fn sign(x:i64)->i64 = if x<0 then -x else x
fn pick(a b c:Bool)->Bool = if c then a else b
fn both(a b:Bool)->Bool = a &&
  b
fn less(a b:Bytes)->Bool = compare_bytes(a,b)==0
fn low(x:u64)->u32 = u32(x)
fn nothing(lo hi:usize)->Unit = {
  for i in lo..hi { }
}
fn plain[T](x:T)->Option[T] = Some(x)
fn slice[T](in xs:[T])->usize = xs.len
fn length[T](in xs:Vec[T])->usize = xs.len
fn nested[T](in g:Vec[Vec[T]])->usize = g.len
fn record(in r:R)->usize = r.rows.len
fn bytes(in b:Vec[u8])->usize = b.len
fn change[T](mut n:T)->Unit = { n=n }
fn empty[T](mut xs:Vec[T])->Unit = xs.clear()
fn entries[T](mut xs:[T])->Unit = ()
fn add(mut n:usize,by:usize)->Unit = { n=n+by }
fn make()->Vec[u32] = Vec[u32]()
fn checked(x:Bytes)->Result[Unit,E] = Ok()
fn next(s:Bytes,mut at:usize)->Result[u8,E] = {
  Ok(s[at-1])
}
fn read(s:Bytes)->Result[Vec[u32],E] = {
  let mut xs=make()
  Ok(move(xs))
}
fn modes[T](a b:T)->Result[T,Overflow] = {
  let wrapped=(a+%b)-%(a*%b)
  let clamped=(a+|b)-|(a*|b)
  let bits=a&b|a^b<<1>>1
  Ok((a+?b)?+(a-?b)?+(a*?b)?)
}
fn numbers(a b:u32,c d:Bool,s:Bytes,lo hi:usize)->u32 = {
  let mut n=limit()
  let mut m=n
  while c decreases m { }
  while true decreases m { break }
  for pass in 0..usize_max() { break }
  for k in 0..n+1 { let i=n-1-k }
  let mut sum:u32=0
  let most:u32=4294967295
  for i in lo..hi {
    if i+1<n || i<n-1 { continue }
    sum=sum+u32(s[i]-48)
  }
  let x=if c then 1 else 2
  let before=x
  let least=if a<b then a else b
  if c { } else { }
  if lo>=hi { return 97 }
  if c then 65 else if d then 0-1 else 1000
}
fn typed()->u32 = {
  let n:u32=1
  n
}
fn results(s x:Bytes)->Result[Unit,E] = {
  match read(s) { Ok(xs) => (), Err(e) => () }
  let mut xs=read(s)?
  let mut at=0
  while at<s.len decreases s.len-|at {
    let c=next(s,mut at)?
    if c==10 || c>=48 && c<=57 { xs.push(1) }
  }
  checked(x)?
  match checked(s) { Ok() => (), Err(e) => () }
  match checked(s) { Ok => (), Err(e) => () }
  Ok()
}
fn unions(s:Shape,o:Option[u32],x:u32)->u32 = {
  let mut best:Option[u32]=None
  let mut n=match plain(x) { Some(v) => v, None => { return 0 } }
  match s {
    Dot => { n=n+1 },
    Line => (),
    Circle(r) => { best=Some(r) },
    Box(b) => print_num(area(b.w,b.h))
  }
  if s==Dot || plain(x)!=None || s==Circle(3) || s==Box(Size(2,3)) { return 1000 }
  n
}
fn shown(o:Option[u32])->Unit = match o { Some(x) => print_num(x), None => () }
fn known(x:u32)->u32 = {
  let n=match plain(x) { Some(v) => v, None => { return 0 } }
  n
}
fn points(mut xs:Vec[P],mut p:P,i:usize,v:u32)->Unit = {
  p=P(v,p.y)
  p.x=v
  xs[i].x=v
  change(mut p.x)
  let q=plain(p)
  xs.set(i,P(v,p.y))
}
fn vectors(mut bag:Bag,mut n:usize,i lo hi:usize)->Bag = {
  let v=make()
  let mut xs=Vec[u32]()
  let sizes=slice(v)+slice(xs)+slice(xs[lo..hi])+slice(xs[1..xs.len])
  let part=xs[0..2]
  let p=xs[i]
  change(mut n)
  entries(mut xs)
  entries(mut xs[lo..hi])
  add(mut bag.n,1)
  Bag(move(xs),0)
}
fn truncate(mut xs:Vec[u32],n:usize)->Unit = if n==0 { xs.clear() }
fn write_last(mut xs:[u32],v:u32)->Unit = xs.set(xs.len-1,v)
fn items(mut bag:Bag,i:usize,c:Bool)->Vec[u32] = {
  let mut xs=make()
  let v=xs[i]
  xs.set(i,v+1)
  let n=xs.len
  truncate(mut xs,n)
  xs.push(v)
  bag.items.push(v)
  let last=xs.pop()
  let ignored=xs.pop()
  xs.set(i,v)
  if c { return move(xs) }
  let mut rows=Vec[Vec[u32]]()
  let mut row=make()
  rows.push(move(row))
  rows.push(Vec[u32]())
  move(xs)
}
fn grid(mut g:Vec[Vec[u32]],r c:usize,v:u32)->Unit = {
  entries(mut g[r])
  g[r].push(v)
  g[r].set(c,v)
  print_num(nested(g)+g[r].len+usize(g[r][c]))
}
fn text(in p:R,at n from:usize,c:u8)->Bytes = {
  let prefix="a\n"
  let word=prefix
  let s=p.name
  if from>s.len || s=="\n\t\r\"\\" { return s[at..from] }
  print_line(s)
  print_bytes(s)
  err_line(s)
  err_bytes(s)
  print_num(parse_num(s)+find_byte(s,from,c)+find_bytes(s,from,word)+find_non_ascii(s,from))
  if contains(s,c) || starts_with(s,at,prefix) || compare_bytes(s,prefix)==0 || s[0]==s[at] { print_num(argc()) }
  let mut text=byte_vec()
  let mut t=byte_vec()
  vec_extend(mut t,s)
  vec_push(mut t,c)
  vec_extend(mut t,number_text(n))
  vec_bytes(t)
}
fn bytes_copy(s:Bytes)->Bytes = {
  let mut t=Vec[u8]()
  vec_extend(mut t,s)
  print_bytes(t)
  scratch { print_bytes(vec_bytes(t)) }
  vec_bytes(t)
}
fn restart(mut t:ByteVec)->usize = {
  vec_clear(mut t)
  vec_len(t)
}
fn main()->Unit = {
  let s=stdin_chunk(65536)
  let nums=parse_nums[u64](s)
  match try_parse_num[i32](arg(0)) { Ok(n) => print_num(n), Err(e) => () }
}
"""
# PROVED has to pass a full check.
PROVED = r"""type Option[T] = None | Some(T)
type E = Bad
type Record = {field:u32,ids:Vec[u32],ages:Vec[u32]}

fn divide(a b:i32)->Result[Bool,E] !{}
  requires b>0 && a>i16.min
  ensures match out { Ok(more) => more==(trunc_div(a,b)>trunc_rem(a,b)), Err(e) => false }
= Ok(a/b>a%b)
fn wrap(a b:u8)->u8 !{}
  ensures out==(a+b)%256
= a+%b
fn flip(a:u8)->u8 !{}
  ensures out==a ^ ~u8(0)
= ~a
fn largest[T](n:T)->T !{}
  ensures out==n && out<=T.max
= n
fn small(n:usize,s:Bytes)->Option[usize] !{}
  ensures n<=5 ==> out==Some(n)
  ensures n>5 && s=="ok" ==> out==None
= if n>5 then None else Some(n)
fn fail(n:u32)->Option[E] !{}
= if n>5 then Some(Bad) else None
fn step(p q:Bool,n:u32,lo hi:usize)->usize !{}
  requires lo<hi && n>5 && (p ==> q)
  ensures lo<=out<hi
= lo
fn over(n:u32)->u32 !{}
  ensures out==(if n>5 then 1 else 0)
= if n>5 then 1 else 0
fn first(in xs:[u32],key:u32)->usize !{}
  requires xs.len>0 && xs[0]==key
  ensures out<xs.len && xs[out]==key
= 0
fn nonzero(in xs:[u32],lo hi:usize)->Bool !{}
  requires lo<=hi<=xs.len
  ensures !out ==> !all(lo,hi,|i| xs[i]!=0)
= {
  for i in lo..hi
    invariant lo<=i<hi+1 && all(lo,i,|j| xs[j]!=0) {
    if xs[i]==0 { return false }
  }
  true
}
fn every(in xs:[u32])->Bool !{}
  requires all(0,xs.len,|i| xs[i]!=0)
= true
fn swap(mut a b x:u32)->Unit !{state}
  ensures a+b==old(a)+old(b) && x==old(x)
= {
  ghost total=a+b
  let saved=a
  a=b
  b=saved
  prove a+b==total
}
fn increment(mut xs:[u8],i:usize)->Unit !{state}
  requires i<xs.len && xs[i]<255
  ensures xs[i]==old(xs[i])+1
= xs.set(i,xs[i]+1)
fn duplicate(mut xs:Vec[u8])->Unit !{alloc,state}
  requires xs.len>0 && xs.len<1024
  ensures xs.len==old(xs.len)+1 && xs[old(xs.len)]==old(xs[0])
= xs.push(xs[0])
fn keep(condition:Bool,n:usize,mut xs:Vec[u32])->Unit !{state}
  requires condition && n<=xs.len
  ensures xs.len==old(xs.len) && all(0,xs.len,|i| xs[i]==old(xs[i]))
= {
  prove condition
  for i in 0..n
    invariant condition { prove xs[i]==old(xs[i]) }
}
fn exchange(mut xs:Vec[u32],a b:usize)->Unit !{state}
  requires a<xs.len && b<xs.len
  ensures xs.len==old(xs.len)
  ensures all(0,old(xs.len),|i| !all(0,xs.len,|j| xs[j]!=old(xs[i])))
= {
  let x=xs[a]
  let y=xs[b]
  xs.set(a,y)
  xs.set(b,x)
}
fn never()->usize !{}
  ensures out==0
= {
  for i in 1..0
    invariant i==1 { }
  0
}
fn rotate(h:u32)->u32 !{}
  ensures out==h*32%4294967296+h/134217728
= h *% 32 + h/134217728
fn turn(h:u32)->u32 !{} = h<<5 | h>>27
fn mix(h:u32)->u32 !{} = h ^ h>>6
fn copy(s:Bytes)->Bytes !{alloc,state}
  requires s.len<1000
  ensures out==s
= {
  let mut t=byte_vec()
  for i in 0..s.len
    invariant t.len==i && all(0,i,|j| t[j]==s[j]) { vec_push(mut t,s[i]) }
  prove t.len==0 || t[0]==s[0]
  vec_bytes(t)
}
fn lines(s:Bytes)->usize !{}
  ensures out==count_byte(s,10)
= {
  let mut n=0
  for i in 0..s.len
    invariant n<=i && n==count_byte(s[0..i],10) {
    if s[i]==10 { n=n+1 }
  }
  n
}
fn known(s p:Bytes,at:usize,c:u8)->Bool !{}
  requires contains(s,c) && starts_with(s,at,p)
= true
fn echo(src:Bytes)->Unit !{io}
  ensures stdout==src
= {
  for i in 0..src.len
    invariant stdout==src[0..i] {
    write_byte(src[i])
  }
}
fn row(c:u8,n:u32)->Unit !{io}
  ensures stdout==concat(byte(c),decimal(n))
= {
  write_byte(c)
  write_num(n)
}
fn warn(s:Bytes)->Unit !{io}
  ensures stderr==concat(s,"\n")
= err_line(s)
fn nobody()->Record !{alloc}
  ensures out.ids.len==out.ages.len && out.field==0
= Record(0,Vec[u32](),Vec[u32]())
fn zeros(n:u16)->Vec[u8] !{alloc,state}
  ensures out.len==n && all(0,out.len,|i| out[i]==0)
= {
  let mut xs=Vec[u8]()
  for i in 0..usize(n)
    invariant xs.len==i && all(0,i,|j| xs[j]==0) { xs.push(0) }
  move(xs)
}
fn main(in src:[u8])->Unit !{alloc,io}
  ensures src.len<=16777216 ==> stdout.len>0
= {
  if src.len>16777216 { return () }
  print_num(largest(u32(src.len)))
}
"""
# Each line here has code that the guide warns about and a pattern for Slop's answer.
# Statements go into a function that has all the names in NAMES. A line with a contract is checked with proofs.
DECLARED = """type P = {x:u32,y:u32}
type Bag = {items:Vec[u32],n:usize}
type E = Bad
type Option[T] = None | Some(T)
type Shape = Dot | Circle(u32)
fn f(x:i64)->i64 = x
fn put(mut xs:Vec[u32],n:usize)->usize = n
fn clear(mut xs:Vec[u32])->Unit = xs.clear()
fn size(in xs:[u32])->usize = xs.len
fn make()->Vec[u32] = Vec[u32]()
fn read(s:Bytes)->Result[Vec[u32],E] = Ok(Vec[u32]())
"""
NAMES = ("c:Bool,i:usize,r:usize,a:u32,b:u32,v:u32,x:i64,s:Bytes,o:Option[u32],mut n:usize,mut p:P,mut xs:Vec[u32],mut ys:Vec[u32],"
         "mut g:Vec[Vec[u32]],mut bag:Bag").split(",")
WRONG = r"""
let x = if c { 1 } else { 2 };           unexpected character ;
let x=if c { 1 } else { 2 }              Write if c then 1 else 2
xs[i] = v                                write an element with xs.set
xs.push(xs.pop())                        overlapping access
let y=put(mut xs,xs.len)                 overlapping access
n += 1                                   Write n=n\+1
let y=x as u32                           as in u32\(x\)$
let y=xs.len()                           write xs.len without parentheses$
let y=xs.is_empty()                      write xs.len==0$
xs.insert(0,v)                           only a Vec has methods
let y=size(&xs)                          Pass x itself, or mut x
let y=put(&mut xs,1)                     Pass x itself, or mut x
let y='a'                                Write a byte as a number
let y=0x41                               Write a number in decimal digits
let y=1_000                              Write a number in decimal digits
let y=1u32                               as in let n:u32=1$
for x in xs { }                          as in for i in 0..xs.len {$
for y in 0..=n { }                       write 0..n\+1 to include n$
for y in 0..n.rev() { }                  only a Vec has methods
while c { n=n-1 }                        as in while i<n decreases n-i {$
loop { n=n-1 }                           Write while true decreases m {$
let y=match o { Some(z) => 1, _ => 0 }   Name every case$
let y=match o { Some(z) => 1, None => 0 }+n  here, found \+$
if let Some(x)=o { }                     Use match and name every case
f(x);                                    unexpected character ;
f(v)                                     type mismatch
xs.pop();                                unexpected character ;
xs.pop()                                 Write let _=xs.pop
let y=1\nlet y=2                         duplicate local
let _=1\nlet _=2                         duplicate local
let y=min(a,b)                           unknown function
let y=x.abs()                            only a Vec has methods
let y=size(make())                       expected a named owner
if c { return }                          such as return \(\)$
let y=Shape::Circle(3)                   as in Circle\(3\)$
match o { Some(Dot) => (), None => () }  would accept any payload
let y=a<b<c                              chained comparisons
let y=u32.max                            unknown local
let y=if c then move(xs) else move(ys)   move hands over an owner
xs=ys                                    cannot take over another vector
bag=Bag(move(xs),1)                      cannot be replaced
let xs=match read(s) { Ok(y) => y, Err(e) => { return () } }  scoped storage
let row=g[r]                             scoped storage
type Shape = Size(Size)                  duplicate declaration
fn f(in n:usize)->Unit = ()              Write n:usize
fn f[T](xs:Vec[T])->Unit = ()            Write in xs:Vec\[T\] to read it
pub fn f(n:f64)->Unit\n  ensures n==n\n= ()  type f64 in this profile
pub fn f(in xs:[Bool])->usize\n  ensures out==xs.len\n= xs.len  element Bool in this profile
pub fn f(mut a b:u32)->Unit\n  ensures a==old(a+b)\n= ()  expected a variable
pub fn f(mut xs:Vec[u32],i:usize)->Unit\n  ensures old(xs)[i]==1\n= ()  :3:18 expected = here, found \[$
pub fn f(mut xs:Vec[u32])->Unit\n  ensures xs.len==old(xs.len)\n= {\n  for i in 0..xs.len { prove old(i)==i }\n}  i did not exist when the function began$
pub fn f(s:Bytes)->usize\n  requires count_byte(s,10)==0\n  ensures out==0\n= 0  count_byte in a precondition
pub fn f(s:Bytes)->usize\n  ensures out==count_byte(s,10)\n= count_byte(s,10)  call to count_byte
pub fn f(a b:Bytes)->Unit\n  requires a==b\n  ensures count_byte(a,10)==count_byte(b,10)\n= ()  violate the postcondition$
pub fn f(s:Bytes)->Unit\n  requires !contains(s,10)\n  ensures count_byte(s,10)==0\n= ()  violate the postcondition$
pub fn f(n:u8)->u8\n  ensures out==n\n= {\n  for i in 1..0\n    invariant i<1 { }\n  n\n}  may fail on entry$
pub fn f(n:u8)->Unit\n  ensures stdout!=""\n= {\n  print_num(n)\n  for i in 0..9 { print_num(n) }\n}  violate the postcondition$
pub fn f(n:u8)->Unit\n  ensures n==n\n= print_num(n)  written to stdout with an ensures
pub fn f(n:u16)->Bool\n  ensures out\n  decreases n\n= n==0 || f(n)  must decrease
fn same[T](in xs:[T])->Unit !{}\n  ensures xs.len>=0\n= ()\npub fn f(in xs:[u8])->Unit\n  ensures xs.len>=0\n= { prove same(xs) }  needs a concrete call
type Day = private {n:u8} where ok(n)\nfn ok(n:u8)->Bool\n  ensures out==(n<9)\n= n<9\npub fn f(n:u8)->u8\n  ensures out==n\n= n  calls inside a contract
"""
# Proofs stop at these calls.
UNPROVED = "arg(0).len argc() stdin_chunk(9).len parse_num(s) number_text(n).len compare_bytes(s,s)".split()

# These are the messages that the guide quotes, each with a program that causes it.
BYTE = "pub fn f(n:u8)->u8 !{}\n"
SLICE = "pub fn f(in xs:[u32])->u32 !{}\n"
CUBES = "pub fn f(a b c:u32)->Unit !{}\n  requires a>0 && b>0\n  ensures a*a*a+b*b*b!=c*c*c\n= ()\n"
MESSAGES = {
    "missing effect": "pub fn f(n:u8)->Vec[u8] !{}\n  ensures out.len==0\n= Vec[u8]()\n",
    "this effect has no proof model": "pub fn f(n:u8)->u8 !{io}\n  ensures out==n\n= n\n",
    "cannot prove ... in this profile": "pub fn f(s:Bytes)->usize\n  ensures out==0\n= parse_num(s)\n",
    "expected { here, found the keyword invariant": BYTE + "  ensures out==0\n= {\n  let mut left=n\n  while left>0\n    decreases left\n    invariant left<9 { }\n  0\n}\n",
    "the result can violate the postcondition": BYTE + "  ensures out==n+1\n= n\n",
    "an iteration may break the loop invariant": BYTE + "  ensures out==0\n= {\n  for i in 0..9\n    invariant i<1 { }\n  0\n}\n",
    "operation can leave the u32 range": "pub fn f(n:u32)->u32 !{}\n  ensures out==n+1\n= n+1\n",
    "the vector may exceed the target allocation limit": "pub fn f(mut xs:Vec[u32])->Unit\n  ensures xs.len==old(xs.len)+1\n= xs.push(1)\n",
    "contract is undefined because ...": SLICE + "  ensures xs[out]==0\n= 0\n",
    "the divisor can be zero": BYTE + "  ensures n/out==n\n= 1\n",
    "Safety only": "fn f(n:u8)->u8 !{}\n  ensures out==out\n= n\n",
    "This failure disappears with the proved helper bodies": "fn same(n:u8)->u8 !{} = n\n" + BYTE + "  ensures out==n\n= same(n)\n",
    "solver could not decide this obligation": CUBES,
    "cannot certify question 7 in f": CUBES,
}
# The long failure in the guide comes from this one.
COUNT = "pub fn f(in xs:[u32])->usize !{}\n  ensures out<=xs.len\n= {\n  let mut n=0\n  for i in 0..xs.len {\n    if xs[i]==0 { n=n+1 }\n  }\n  n\n}\n"


def run(*arguments, folder=ROOT, data="", **environment):
    done = subprocess.run([SLOP, *arguments], cwd=folder, input=data, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120,
                          env={**os.environ, **GIT, "SLOPC": str(COMPILER), "PYTHON": sys.executable, **environment})
    return done.returncode, done.stdout


def ways(usage):
    """Every way to fill in a usage line."""
    group = re.search(r"\[([^][()]*)\]|\(([^][()]*)\)", usage)
    if not group:
        return {usage}
    choices = [*(group[1] or group[2]).split("|"), *[""] * bool(group[1])]
    return {way for choice in choices for way in ways(usage[:group.start()] + choice + usage[group.end():])}


def quoted_programs():
    """Options for slop check, a program and what Slop says to it."""
    yield ["--no-verify", "--root", ".."], RIGHT, ""
    yield [], PROVED, ""
    for line in WRONG.strip().splitlines():
        code, message = re.split(r" {2,}(?=\S+(?: \S+)*$)", line.replace("\\n", "\n"))
        if code.startswith(("type", "fn", "pub")):
            yield ["--library", "f"] if "ensures" in code else ["--no-verify"], f"type Size = {{w:u32}}\n{code}\n{MAIN}", message
        else:
            names = ",".join(name for name in NAMES if not re.search(rf"let (mut )?{name.partition(':')[0].split()[-1]}\b", code))
            yield ["--no-verify"], f"{DECLARED}fn test({names})->Unit = {{\n{code}\nprint_num(1)\n}}\n{MAIN}", message
    for call in UNPROVED:
        yield ["--library", "f"], f"pub fn f(n:usize,s:Bytes)->usize\n  ensures out==n\n= {{\n  let x={call}\n  n\n}}\n", "no proof model$|in this profile$"


def values(text):
    """Leave out what a solver is free to choose."""
    return re.sub(r"\[[^]]*\]|\d+", "0", text)


class GuideTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="slop guide "))).resolve()
        for name, text in FILES.items():
            (self.work / name).parent.mkdir(exist_ok=True)
            (self.work / name).write_text(text)

    def at_once(self, function, items):
        with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
            return list(pool.map(function, items))

    def answers(self, cases):
        """Check each program as app.slop in a folder of its own."""
        def answer(pair):
            number, (options, program) = pair
            folder = self.work / str(number)
            folder.mkdir()
            (folder / "app.slop").write_text(program)
            status, text = run("check", *options, "app.slop", folder=folder)
            return status, text.replace(f"{folder}/", "")
        return self.at_once(answer, enumerate(cases))

    def test_the_command_prints_the_document(self):
        self.assertEqual(run("guide", folder=self.work), (0, GUIDE))

    def test_the_help_names_it_first(self):
        status, text = run("--help")
        self.assertEqual(status, 0)
        self.assertIn("slop guide", text.splitlines()[0])
        self.assertEqual(run("help"), (0, text))

    def test_a_mistake_shows_only_the_command_at_hand(self):
        usage = re.findall(r"^(?:usage:|      ) slop (.+\n(?: {20,}.+\n)*)", run("--help", "--all")[1], re.M)
        last = "Run slop COMMAND --help for options, or slop guide for the language.\n"
        unknown = "slop: unknown option --no-such-option\n"
        cases = {"build --no-such-option": unknown, "check --no-such-option": unknown, "run --no-such-option": unknown,
                 "focus area --no-such-option": unknown, "focus area weight --file x --body --json --no-such-option": unknown,
                 # Focus has these options, but the first one needs --prove, the second one a single name and the third one a value.
                 "focus area --no-z3": "", "focus area weight --checked": "", "focus area --file": "",
                 "outline --no-such-option": "", "guide --no-such-option": "", "--version --no-such-option": ""}
        for command, named in cases.items():
            with self.subTest(command):
                own = "       slop ".join(line for line in usage if line.split()[0] == command.split()[0])
                self.assertEqual(run(*command.split()), (2, f"{named}usage: slop {own}{last}"))
        status, text = run("chekc")
        self.assertEqual(status, 2)
        self.assertTrue(text.endswith(last))
        self.assertLess(len(text), 500)
        # These are the names that the launcher looks for.
        for name in "|".join(re.findall(r"^    ([a-z|]+)\)", SLOP.read_text(), re.M)).split("|"):
            self.assertRegex(text, rf"\b{name}\b")

    def test_usage_lines_show_only_what_works(self):
        """Nothing is checked or built here, because `false` stands in for the compiler and for Python. The launcher refuses a command with status 2."""
        lines = re.findall(r"^(?:usage:|      ) slop ((?:build|check|run) .+)", run("--help", "--all")[1], re.M)
        # These options go with all others.
        commands = sorted(set().union(*(ways(re.sub(r"\[(--root DIR|--std-root DIR|--json)\] ", "", line.replace("BYTES", "4096"))) for line in lines)))
        self.assertGreater(len(commands), 200)
        found = self.at_once(lambda command: run(*command.split(), folder=self.work, SLOPC=FALSE, PYTHON=FALSE)[0], commands)
        self.assertEqual([command for command, status in zip(commands, found) if status != 1], [])

    def test_focus_knows_the_options_in_its_usage(self):
        text = run("--help", "--all")[1]
        help_text = run("focus", "--help")
        self.assertEqual(run("focus", "area", "--help"), help_text)
        self.assertNotIn("slop build", help_text[1])
        options = sorted(set(re.findall(r"--[a-z0-9-]+", "".join(re.findall(r"^       slop focus .+\n(?: {20,}.+\n)*", text, re.M)))))
        self.assertGreater(len(options), 30)
        found = self.at_once(lambda option: run("focus", "area", option, folder=self.work, SLOPC=FALSE, PYTHON=FALSE)[1], options)
        self.assertEqual([option for option, text in zip(options, found) if "unknown" in text], [])

    @unittest.skipUnless(tiktoken, "needs tiktoken")
    def test_it_stays_short(self):
        encoding = tiktoken.get_encoding("o200k_base")
        self.assertLessEqual(len(encoding.encode(GUIDE)), LIMIT)
        self.assertLessEqual(len(encoding.encode(run("--help")[1])), 320)

    def test_every_example_is_proved(self):
        self.assertGreater(len(EXAMPLES), 10)
        self.assertEqual(GUIDE.count("```"), 2 * len(EXAMPLES) + 2, "Only the failure message is no program.")
        cases = [([], block) if "fn main(" in block else (["--library", "answer"], block + ANSWER) for block in EXAMPLES]
        for (_, program), (status, text) in zip(cases, self.answers(cases)):
            with self.subTest(program.splitlines()[0]):
                self.assertEqual(status, 0, f"{program}\n{text}")
        program, = (block for block in EXAMPLES if "fn main(" in block)
        (self.work / "lines.slop").write_text(program)
        self.assertEqual(run("run", "--no-verify", "lines.slop", folder=self.work, data="ab\n\nabc\n"), (0, "2\n0\n3\n"))

    def test_every_example_has_the_layout_of_slop_fmt(self):
        folder = self.work / "examples"
        folder.mkdir()
        for number, block in enumerate(EXAMPLES):
            (folder / f"{number}.slop").write_text(block)
        self.assertEqual(run("fmt", "--diff", ".", folder=folder), (0, ""))

    def test_every_command_in_the_table_works(self):
        for command in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "x"]):
            subprocess.run(["git", *command], cwd=self.work, env={**os.environ, **GIT}, check=True)
        commands = re.findall(r"^\| `slop (.+?)` \|", GUIDE, re.M)
        self.assertGreater(len(commands), 8)
        for command in commands:
            with self.subTest(command):
                status, text = run(*command.replace("ARG...", "x").split(), folder=self.work)
                self.assertEqual(status, 0, text)
                self.assertNotIn("nothing in this project", text)

    def test_a_library_in_a_subfolder_needs_the_root_for_its_imports(self):
        for options, wanted in ([], (1, "module not found")), (["--root", "."], (0, "verified source")):
            status, text = run("check", *options, "--library", "wall", "geo/walls.slop", folder=self.work)
            self.assertEqual((status, wanted[1] in text), (wanted[0], True), text)

    def test_quoted_code_does_what_the_guide_says(self):
        cases = list(quoted_programs())
        for (_, program, message), (status, text) in zip(cases, self.answers([case[:2] for case in cases])):
            with self.subTest(program if message else program.split("\n", 2)[1]):
                self.assertEqual(status, 1 if message else 0, text)
                self.assertRegex(text, re.compile(message, re.M))

    def test_these_programs_have_all_quoted_code(self):
        usage = run("--help", "--all")[1]
        commands = "|".join(re.findall(r"^(?:usage:|      ) slop (\S+)", usage, re.M)).split("|")
        right, wrong = (re.sub(r"[^\S\n]", "", "\n".join(programs)) for programs in (
            [*EXAMPLES, *FILES, *FILES.values(), RIGHT, PROVED, MAIN], [program for _, program, message in quoted_programs() if message]))
        prose = re.sub(r"^```.*?^```\n|^## Names already taken\n.*?(?=^## )", "", GUIDE, flags=re.M | re.S).replace(r"\|", "|")
        before, habits, after = re.split(r"^(?=## Habits that fail|## Layout)", prose, flags=re.M)
        # Slop has to refuse the habits in the first column and take what the second one says.
        rows = re.findall(r"^\| (.+) \| (.+) \|$", habits, re.M)
        self.assertGreater(len(rows), 15)

        def known(form, programs):
            if form.startswith("--"):
                return re.search(rf"{form.split()[0]}(?![\w-])", usage)
            if form.startswith("slop "):
                return form.split()[1] in commands
            # A form without letters, such as + - *, is a list. In the others, ... can be anything and f any function.
            parts = [form] if re.search(r"\w", form) else form.split()
            patterns = (re.escape(re.sub(r"\s", "", part)).replace(r"\.\.\.", ".*").replace(r"f\(", r"\w+\(") for part in parts)
            return form in MESSAGES or all(re.search(pattern, programs) for pattern in patterns)
        for text, programs in (before + after, right + wrong), *((habit, wrong) for habit, _ in rows), *((slop, right) for _, slop in rows):
            quoted = dict.fromkeys(a or b for a, b in re.findall(r"`` ?(.+?) ?``|`([^`\n]+)`", text))
            self.assertEqual([form for form in quoted if not known(form, programs)], [], "Add lines with these to one of the programs above.")

    def test_failures_read_as_quoted(self):
        failure = re.search(r"\n\n```\n(.*?)\n```", GUIDE, re.S)[1].replace("count", "f")
        repaired = COUNT.replace("xs.len {", "xs.len\n    invariant n<=i {")
        for message in (*MESSAGES, "invariant n<=i"):
            self.assertIn(f"`{message}`", GUIDE)
        cases = [*MESSAGES.items(), (failure, COUNT), ("verified", repaired)]
        found = self.answers([(["--library", "f", *["--no-z3"] * message.startswith("cannot certify")], program) for message, program in cases])
        for (message, _), (status, text) in zip(cases, found):
            with self.subTest(message):
                self.assertEqual(status, 0 if message in ("Safety only", "verified") else 1, text)
                self.assertRegex(values(text), ".+".join(map(re.escape, values(message).split("..."))))

    def test_reserved_names(self):
        words, kept, free = re.search(r"^- Other keywords are `(.+)`\.\n- Reserved types and parallel functions include `(.+?)`\. .*\n- .* such as `(\w+)`\..*$", GUIDE, re.M).groups()
        builtins = re.findall(r"`(\w+)\(", GUIDE.partition("| Built in | ")[2].partition("\n\n")[0])
        self.assertIn(free, builtins)
        cases = [*((f"fn f(n:u8)->Unit = {{\n  let {name}=n\n}}\n", f"keyword {name}") for name in words.split()),
                 *((f"type {name} = {{x:u8}}\n" if name[0].isupper() else f"fn {name}(n:u8)->Unit = ()\n", f"{name} is a built-in") for name in kept.split()),
                 *((f"fn {name}(n:u8)->Unit = ()\n", "verification disabled") for name in builtins)]
        self.assertGreater(len(cases), 30)
        for (program, message), (status, text) in zip(cases, self.answers([(["--no-verify"], program + MAIN) for program, _ in cases])):
            with self.subTest(program):
                self.assertIn(message, text)

    def test_a_change_to_the_guide_alone_starts_ci(self):
        """In a list of paths, GitHub goes by the last pattern that fits."""
        patterns = re.search(r"\n    paths:\n((?: {6}.+\n)+)", (ROOT / ".github/workflows/ci.yml").read_text())[1]
        started = {}
        for pattern in (line.strip("- '") for line in patterns.splitlines() if "#" not in line):
            wanted = re.escape(pattern.lstrip("!")).replace(r"\*\*/", "(.*/)?").replace(r"\*\*", ".*").replace(r"\*", "[^/]*")
            for path in ("design/short-guide.md", "slop", ".github/workflows/ci.yml", "README.md", "design/card.md", "assets/icon.svg", "LICENSE"):
                if re.fullmatch(wanted, path):
                    started[path] = not pattern.startswith("!")
        self.assertEqual([path for path, yes in started.items() if yes], ["design/short-guide.md", "slop", ".github/workflows/ci.yml"])


if __name__ == "__main__":
    unittest.main()
