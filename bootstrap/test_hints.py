"""Check what the compiler says about habits from other languages, and that its way out compiles."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from bootstrap.sources import compiler_path
from bootstrap.test_compiler import build_native


ROOT = Path(__file__).resolve().parent.parent
SLOPC = compiler_path()
D = "fn digits(n:usize)->usize = n+1\n"
R = 'fn digits(n:usize)->Result[usize,Bytes] = if n>3 then Err("big") else Ok(n)\n'
MAIN = "\nfn main()->Unit = ()\n"

# Each row has a program with the mistake between « and », the message, the
# code that the message quotes and the same program with that code.
HINTS = {
    "a result that nobody uses": [
        (D + "fn main()->Unit = {\n «digits(3)»\n}",
         "digits returns usize, and nothing uses it here. Write let _=digits(3) to ignore it",
         ["let _=digits(3)"], D + "fn main()->Unit = {\n let _=digits(3)\n}"),
        # A second one needs another name.
        (D + "fn main()->Unit = {\n let _=digits(1)\n «digits(3)»\n}",
         "digits returns usize, and nothing uses it here. Write let _2=digits(3) to ignore it",
         ["let _2=digits(3)"], D + "fn main()->Unit = {\n let _=digits(1)\n let _2=digits(3)\n}"),
        # One expression needs braces to become a statement.
        (D + "fn main()->Unit = «digits(3)»",
         "digits returns usize, and nothing uses it here. Write { let _=digits(3) } to ignore it",
         ["{ let _=digits(3) }"], D + "fn main()->Unit = { let _=digits(3) }"),
        (D + "fn main()->Unit = if true then «digits(3)» else ()",
         "digits returns usize, and nothing uses it here. Write { let _=digits(3) } to ignore it",
         ["{ let _=digits(3) }"], D + "fn main()->Unit = if true then { let _=digits(3) } else ()"),
        ("fn main()->Unit = {\n let mut xs=Vec[usize]()\n xs.push(1)\n «xs.pop()»\n}",
         "xs.pop returns usize, and nothing uses it here. Write let _=xs.pop() to ignore it",
         ["let _=xs.pop()"], "fn main()->Unit = {\n let mut xs=Vec[usize]()\n xs.push(1)\n let _=xs.pop()\n}"),
        ("fn same[T](x:T)->T = x\nfn main()->Unit = {\n «same(3)»\n}",
         "same returns a value, and nothing uses it here. Write let _=same(3) to ignore it",
         ["let _=same(3)"], "fn same[T](x:T)->T = x\nfn main()->Unit = {\n let _=same(3)\n}"),
        ("fn make()->Vec[u8] = Vec[u8]()\nfn main()->Unit = {\n «make()»\n}",
         "make returns Vec[u8], and nothing uses it here. Write let _=make() to ignore it",
         ["let _=make()"], "fn make()->Vec[u8] = Vec[u8]()\nfn main()->Unit = {\n let _=make()\n}"),
        (R + "fn main()->Unit = {\n «digits(3)»\n}",
         "digits returns Result[usize,Bytes], so an error would be lost here. "
         "Write match digits(3) { Ok(n) => ..., Err(e) => ... } to handle it",
         [], R + "fn main()->Unit = {\n match digits(3) { Ok(n) => print_num(n), Err(e) => print_line(e) }\n}"),
        (R + "fn run()->Result[Unit,Bytes] = {\n «digits(3)»\n Ok()\n}" + MAIN,
         "digits returns Result[usize,Bytes], so an error would be lost here. Write let _=digits(3)? to pass it on",
         ["let _=digits(3)?"], R + "fn run()->Result[Unit,Bytes] = {\n let _=digits(3)?\n Ok()\n}" + MAIN),
        (R + "fn run()->Result[Unit,Bytes] = {\n «digits(3)?»\n Ok()\n}" + MAIN,
         "digits(3)? returns usize, and nothing uses it here. Write let _=digits(3)? to ignore it",
         ["let _=digits(3)?"], R + "fn run()->Result[Unit,Bytes] = {\n let _=digits(3)?\n Ok()\n}" + MAIN),
        ("fn save()->Result[Unit,Bytes] = Ok()\nfn run()->Result[Unit,Bytes] = {\n «save()»\n Ok()\n}" + MAIN,
         "save returns Result[Unit,Bytes], so an error would be lost here. Write save()? to pass it on",
         ["save()?"], "fn save()->Result[Unit,Bytes] = Ok()\nfn run()->Result[Unit,Bytes] = {\n save()?\n Ok()\n}" + MAIN),
        # Another error type rules out ? here.
        ("fn save()->Result[Unit,Bytes] = Ok()\nfn run()->Result[Unit,usize] = {\n «save()»\n Ok()\n}" + MAIN,
         "save returns Result[Unit,Bytes], so an error would be lost here. "
         "Write match save() { Ok => ..., Err(e) => ... } to handle it",
         [], "fn save()->Result[Unit,Bytes] = Ok()\nfn run()->Result[Unit,usize] = {\n"
         " match save() { Ok => (), Err(e) => { return Err(e.len) } }\n Ok()\n}" + MAIN),
        (D + "fn run()->Result[Unit,Bytes] = Ok(«digits(3)»)" + MAIN,
         "digits returns usize, but Ok holds no value here. Use the value before returning Ok()",
         ["Ok()"], D + "fn run()->Result[Unit,Bytes] = {\n let _=digits(3)\n Ok()\n}" + MAIN),
        ("fn save()->Result[Unit,Bytes] = Ok()\nfn run()->Result[Unit,Bytes] = Ok(«save()»)" + MAIN,
         "save returns Result[Unit,Bytes], but Ok holds no value here. Write Ok(save()?) to pass on the error",
         ["Ok(save()?)"], "fn save()->Result[Unit,Bytes] = Ok()\nfn run()->Result[Unit,Bytes] = Ok(save()?)" + MAIN),
        ("fn wrap[T](x:T)->Result[T,Bytes] = Ok(x)\nfn take(x:Result[Unit,Bytes])->Unit = ()\n"
         "fn f()->Unit = take(«wrap(3)»)" + MAIN, "expected a value or owned type", [], None),
    ],
    "an owner that cannot be replaced": [
        ("fn f()->Unit = {\n let mut v=Vec[u8]()\n let b=v[0..v.len]\n «v»=b\n}" + MAIN,
         "v owns its storage and cannot take over another vector. Copy the view into a separate vector before changing its owner",
         [], "fn f()->Unit = {\n let mut v=Vec[u8]()\n let b=v[0..v.len]\n let mut copy=Vec[u8]()\n"
         " for i in 0..b.len { copy.push(b[i]) }\n v.clear()\n for i in 0..copy.len { v.push(copy[i]) }\n}" + MAIN),
        ("fn f()->Unit = {\n let v=Vec[u8]()\n let n:usize=«v»\n}" + MAIN,
         "v is Vec[u8], but this place needs usize", [], "fn f()->Unit = {\n let v=Vec[u8]()\n let n:usize=v.len\n}" + MAIN),
        ("fn main()->Unit = {\n let mut a=Vec[usize]()\n a.push(1)\n «a»=Vec[usize]()\n}",
         "a owns its storage and cannot be replaced. Write a.clear() to empty it",
         ["a.clear()"], "fn main()->Unit = {\n let mut a=Vec[usize]()\n a.push(1)\n a.clear()\n}"),
        ("fn main()->Unit = {\n let mut a=Vec[usize]()\n let mut b=Vec[usize]()\n b.push(1)\n «a»=move(b)\n}",
         "a owns its storage and cannot take over another vector. "
         "Write a.clear() and then for i in 0..b.len { a.push(b[i]) }",
         ["a.clear()", "for i in 0..b.len { a.push(b[i]) }"],
         "fn main()->Unit = {\n let mut a=Vec[usize]()\n let mut b=Vec[usize]()\n b.push(1)\n"
         " a.clear()\n for i in 0..b.len { a.push(b[i]) }\n}"),
        ("fn next(in a:Vec[usize],n:usize)->Vec[usize] = {\n let mut v=Vec[usize]()\n v.push(a.len+n)\n move(v)\n}\n"
         "fn main()->Unit = {\n let mut a=Vec[usize]()\n for i in 0..3 {\n  «a»=next(a,i)\n }\n}",
         "a owns its storage and cannot take over another vector. "
         "Write let next2=next(a,i), then a.clear() and for i2 in 0..next2.len { a.push(next2[i2]) }",
         ["let next2=next(a,i)", "a.clear()", "for i2 in 0..next2.len { a.push(next2[i2]) }"],
         "fn next(in a:Vec[usize],n:usize)->Vec[usize] = {\n let mut v=Vec[usize]()\n v.push(a.len+n)\n move(v)\n}\n"
         "fn main()->Unit = {\n let mut a=Vec[usize]()\n for i in 0..3 {\n  let next2=next(a,i)\n  a.clear()\n"
         "  for i2 in 0..next2.len { a.push(next2[i2]) }\n }\n}"),
        ("fn reset(mut a:Vec[u32],in b:[u32])->Unit = {\n «a»=b\n}" + MAIN,
         "a owns its storage and cannot take over another vector. "
         "Write a.clear() and then for i in 0..b.len { a.push(b[i]) }",
         ["a.clear()", "for i in 0..b.len { a.push(b[i]) }"],
         "fn reset(mut a:Vec[u32],in b:[u32])->Unit = {\n a.clear()\n for i in 0..b.len { a.push(b[i]) }\n}" + MAIN),
        ("type S = {v:Vec[usize],n:usize}\nfn main()->Unit = {\n let mut s=S(Vec[usize](),0)\n «s»=S(Vec[usize](),1)\n}",
         "s owns its storage and cannot be replaced. Change one field at a time, as in s.v.clear()",
         ["s.v.clear()"],
         "type S = {v:Vec[usize],n:usize}\nfn main()->Unit = {\n let mut s=S(Vec[usize](),0)\n s.v.clear()\n}"),
        ("fn main()->Unit = {\n let mut b=byte_vec()\n «b»=byte_vec()\n}",
         "b owns its storage and cannot be replaced. Write vec_clear(mut b) to empty it",
         ["vec_clear(mut b)"], "fn main()->Unit = {\n let mut b=byte_vec()\n vec_clear(mut b)\n}"),
        ("fn skip(mut xs:[u32])->Unit = {\n «xs»=xs[1..xs.len]\n}" + MAIN,
         "xs always covers the same elements. Keep the first index in its own variable and change that",
         [], "fn skip(mut xs:[u32])->Unit = {\n let mut from=0\n from=1\n xs.set(from,1)\n}" + MAIN),
    ],
    "a case with two values": [
        ("type E = Fine | «Mismatch(usize,Bytes)»" + MAIN,
         "a case holds one value. Group these with type MismatchInfo = {a:usize,b:Bytes} and write Mismatch(MismatchInfo)",
         ["type MismatchInfo = {a:usize,b:Bytes}", "Mismatch(MismatchInfo)"],
         "type MismatchInfo = {a:usize,b:Bytes}\ntype E = Fine | Mismatch(MismatchInfo)" + MAIN),
        ("type BothInfo = {n:usize}\npub type E[A,B] = Fine(A) | «Both(B,B)»" + MAIN,
         "a case holds one value. Group these with pub type BothInfo2[B] = {a:B,b:B} and write Both(BothInfo2[B])",
         ["pub type BothInfo2[B] = {a:B,b:B}", "Both(BothInfo2[B])"],
         "type BothInfo = {n:usize}\npub type BothInfo2[B] = {a:B,b:B}\npub type E[A,B] = Fine(A) | Both(BothInfo2[B])" + MAIN),
        ("type Expr = Num(usize) | «Add(Expr,Expr)»" + MAIN,
         "a case holds one value, and a type cannot contain itself. Keep every Expr in one Vec and hold indexes, "
         "with type AddInfo = {a:usize,b:usize} and Add(AddInfo)",
         ["type AddInfo = {a:usize,b:usize}", "Add(AddInfo)"],
         "type AddInfo = {a:usize,b:usize}\ntype Expr = Num(usize) | Add(AddInfo)" + MAIN),
        # Storage cannot go into a case, not even inside a record.
        ("type E = Fine | «Data(Vec[u8],usize)»" + MAIN,
         "a case holds one value. Keep any owned storage separate and put its index in the case",
         [], "type DataInfo = {index:usize,n:usize}\ntype E = Fine | Data(DataInfo)" + MAIN),
    ],
    "a block where a value belongs": [
        ("fn main()->Unit = {\n let n=if true «{ 1 }» else { 2 }\n}",
         "a value comes from then and else, not from braces. Write if true then 1 else 2",
         ["if true then 1 else 2"], "fn main()->Unit = {\n let n=if true then 1 else 2\n}"),
        ("fn size(n:usize)->usize = if n>9 «{ 1 }» else if n>5 { 2 } else { 3 }" + MAIN,
         "a value comes from then and else, not from braces. Write if n>9 then 1 else if n>5 then 2 else 3",
         ["if n>9 then 1 else if n>5 then 2 else 3"],
         "fn size(n:usize)->usize = if n>9 then 1 else if n>5 then 2 else 3" + MAIN),
        ("fn main()->Unit = {\n let n=if true «{\n  print_num(1)\n  2\n }» else { 3 }\n}",
         "a block gives no value here. Put let mut n=0 above the if and end this block with n=2",
         ["let mut n=0", "n=2"],
         "fn main()->Unit = {\n let mut n=0\n if true {\n  print_num(1)\n  n=2\n } else { n=3 }\n}"),
        ("fn main()->Unit = {\n let mut s=\"\"\n s=if true «{\n  print_num(1)\n  \"a\"\n }» else { \"b\" }\n}",
         "a block gives no value here. Write the assignment inside, so this one ends with s=\"a\"",
         ['s="a"'], "fn main()->Unit = {\n let mut s=\"\"\n if true {\n  print_num(1)\n  s=\"a\"\n } else { s=\"b\" }\n}"),
        ("fn pick(n:usize)->usize = {\n if n>1 «{\n  print_num(n)\n  n\n }» else { 3 }\n}" + MAIN,
         "a block gives no value here. End this one with return n and write the other case below the if, without else",
         ["return n"], "fn pick(n:usize)->usize = {\n if n>1 {\n  print_num(n)\n  return n\n }\n 3\n}" + MAIN),
        ("fn pick(n:usize)->usize = if n>1 «{\n  print_num(n)\n  n\n }» else { 3 }" + MAIN,
         "a block gives no value here. Put the whole body in braces, end this one with return n "
         "and write the other case below the if, without else",
         ["return n"], "fn pick(n:usize)->usize = {\n if n>1 {\n  print_num(n)\n  return n\n }\n 3\n}" + MAIN),
        # A return at the end is the value itself.
        ("fn pick(n:usize)->usize = {\n if n>1 «{ return n }» else { return 3 }\n}" + MAIN,
         "a value comes from then and else, not from braces. Write if n>1 then n else 3",
         ["if n>1 then n else 3"], "fn pick(n:usize)->usize = {\n if n>1 then n else 3\n}" + MAIN),
        ("fn pick(n:usize)->usize = {\n if n>1 «{\n  print_num(n)\n  return n\n }» else { return 3 }\n}" + MAIN,
         "a block gives no value here. It returns already, so write the other case below the if, without else",
         [], "fn pick(n:usize)->usize = {\n if n>1 {\n  print_num(n)\n  return n\n }\n return 3\n}" + MAIN),
        ("fn pick(n:usize)->usize = {\n «if n>1 { return 2 }»\n}" + MAIN,
         "an if without else gives no value. Write if c then a else b, or put a value on the line below it",
         [], "fn pick(n:usize)->usize = {\n if n>1 { return 2 }\n 3\n}" + MAIN),
        ("fn pick(n:usize)->usize = {\n let mut m=n\n «m=2»\n}" + MAIN,
         "a value has to come last here, and this is a statement. Put the value on the line below it",
         [], "fn pick(n:usize)->usize = {\n let mut m=n\n m=2\n m\n}" + MAIN),
    ],
    "a parameter without its mode": [
        ("fn total(«xs:Vec[usize]»)->usize = xs.len" + MAIN,
         "Vec[usize] owns its storage, so say how the function uses it. "
         "Write in xs:Vec[usize] to read it or mut xs:Vec[usize] to change it",
         ["in xs:Vec[usize]"], "fn total(in xs:Vec[usize])->usize = xs.len" + MAIN),
        ("fn total[T](xs:«Vec[T]»,n:T)->usize = xs.len" + MAIN,
         "Vec[T] owns its storage, so say how the function uses it. "
         "Write in xs:Vec[T] to read it or mut xs:Vec[T] to change it",
         ["mut xs:Vec[T]"], "fn total[T](mut xs:Vec[T],n:T)->usize = xs.len" + MAIN),
        ("type S = {v:Vec[u8]}\nfn total(n:usize,«a b:S»)->usize = n" + MAIN,
         "S owns its storage, so say how the function uses it. Write in a b:S to read it or mut a b:S to change it",
         ["in a b:S"], "type S = {v:Vec[u8]}\nfn total(n:usize,in a b:S)->usize = n" + MAIN),
        ("fn size(«in s:Bytes»)->usize = s.len" + MAIN,
         "Bytes needs no in. Write s:Bytes or in s:[u8]",
         ["s:Bytes"], "fn size(s:Bytes)->usize = s.len" + MAIN),
        ("fn size[T](«in s:Bytes»,x:T)->usize = s.len" + MAIN,
         "Bytes needs no in. Write s:Bytes or in s:[u8]",
         ["in s:[u8]"], "fn size[T](in s:[u8],x:T)->usize = s.len" + MAIN),
        ("fn size(«in v:[Vec[u8]]»)->usize = v.len" + MAIN,
         "a slice cannot hold owners. Write in v:Vec[Vec[u8]]",
         ["in v:Vec[Vec[u8]]"], "fn size(in v:Vec[Vec[u8]])->usize = v.len" + MAIN),
    ],
    "a write to an element or field": [
        ("fn main()->Unit = {\n let mut a=Vec[usize]()\n a.push(1)\n «a[0]=2»\n}",
         "write an element with a.set(0,2)",
         ["a.set(0,2)"], "fn main()->Unit = {\n let mut a=Vec[usize]()\n a.push(1)\n a.set(0,2)\n}"),
        ("fn main()->Unit = {\n let mut a=Vec[usize]()\n a.push(1)\n «a[0]=a[0]+1»\n}",
         "write let v=a[0]+1 and then a.set(0,v)",
         ["let v=a[0]+1", "a.set(0,v)"],
         "fn main()->Unit = {\n let mut a=Vec[usize]()\n a.push(1)\n let v=a[0]+1\n a.set(0,v)\n}"),
        ("fn main()->Unit = {\n let mut a=Vec[usize]()\n a.push(1)\n «a[a.len-1]=a[0]»\n}",
         "write let i=a.len-1, let v=a[0] and then a.set(i,v)",
         ["let i=a.len-1", "let v=a[0]", "a.set(i,v)"],
         "fn main()->Unit = {\n let mut a=Vec[usize]()\n a.push(1)\n let i=a.len-1\n let v=a[0]\n a.set(i,v)\n}"),
        ("fn put(in xs:[usize])->Unit = {\n «xs[0]=2»\n}" + MAIN,
         "xs is read-only here. Take it as mut xs:[usize] and write an element with xs.set(0,2)",
         ["mut xs:[usize]", "xs.set(0,2)"], "fn put(mut xs:[usize])->Unit = {\n xs.set(0,2)\n}" + MAIN),
        ("fn main()->Unit = {\n let a=Vec[usize]()\n «a[0]=2»\n}",
         "a is read-only here. Declare it with let mut a and write an element with a.set(0,2)",
         ["let mut a", "a.set(0,2)"], "fn main()->Unit = {\n let mut a=Vec[usize]()\n a.set(0,2)\n}"),
        ('fn main()->Unit = {\n let mut s="abc"\n «s[0]=65»\n}',
         "s is Bytes, which never changes. Build the new bytes with byte_vec() and vec_push",
         ["byte_vec()", "vec_push"], "fn main()->Unit = {\n let mut s=byte_vec()\n vec_push(mut s,65)\n}"),
        ("fn main()->Unit = {\n let mut n=1\n «n[0]=2»\n}", "n is usize, which has no elements", [], None),
        ("fn main()->Unit = {\n «n[0]=2»\n}", "unknown local n", [], None),
        ("type P = {x:usize,y:usize}\nfn main()->Unit = {\n let mut p=P(1,2)\n «p.x=3»\n}",
         "fields and slices are read-only. Write p=P(3,p.y)",
         ["p=P(3,p.y)"], "type P = {x:usize,y:usize}\nfn main()->Unit = {\n let mut p=P(1,2)\n p=P(3,p.y)\n}"),
        ("type P = {x:usize,y:usize}\ntype Q = {p:P,n:usize}\nfn main()->Unit = {\n let mut q=Q(P(1,2),4)\n «q.p.x=3»\n}",
         "fields and slices are read-only. Write q=Q(P(3,q.p.y),q.n)",
         ["q=Q(P(3,q.p.y),q.n)"],
         "type P = {x:usize,y:usize}\ntype Q = {p:P,n:usize}\nfn main()->Unit = {\n let mut q=Q(P(1,2),4)\n q=Q(P(3,q.p.y),q.n)\n}"),
        ("type P = {x:usize,y:usize}\nfn move_up(p:P)->P = {\n «p.x=3»\n p\n}" + MAIN,
         "fields and slices are read-only. Build a new record instead, as in P(3,p.y)",
         ["P(3,p.y)"], "type P = {x:usize,y:usize}\nfn move_up(p:P)->P = P(3,p.y)" + MAIN),
        ("type P = {x:usize,y:usize}\nfn main()->Unit = {\n let mut ps=Vec[P]()\n ps.push(P(1,2))\n «ps[0].x=3»\n}",
         "fields and slices are read-only. Write let p=ps[0] and then ps.set(0,P(3,p.y))",
         ["let p=ps[0]", "ps.set(0,P(3,p.y))"],
         "type P = {x:usize,y:usize}\nfn main()->Unit = {\n let mut ps=Vec[P]()\n ps.push(P(1,2))\n let p=ps[0]\n ps.set(0,P(3,p.y))\n}"),
        ("type S = {v:Vec[usize],n:usize}\nfn main()->Unit = {\n let mut s=S(Vec[usize](),2)\n «s.n=3»\n}",
         "fields and slices are read-only. Pass mut s.n to a function that changes it",
         ["mut s.n"], "type S = {v:Vec[usize],n:usize}\nfn put(mut n:usize,x:usize)->Unit = { n=x }\n"
         "fn main()->Unit = {\n let mut s=S(Vec[usize](),2)\n put(mut s.n,3)\n}"),
    ],
    "an effect that the function does not list": [
        ("fn make(n:usize)->Vec[usize] !{} = {\n let mut a=«Vec[usize]»()\n a.push(n)\n move(a)\n}" + MAIN,
         "missing effect alloc. Write !{alloc,state} after the result type of make instead of !{}",
         ["!{alloc,state}"], "fn make(n:usize)->Vec[usize] !{alloc,state} = {\n let mut a=Vec[usize]()\n a.push(n)\n move(a)\n}" + MAIN),
        ("fn show(n:usize)->Bytes !{alloc} = {\n «print_num»(n)\n number_text(n)\n}" + MAIN,
         "missing effect io. Write !{alloc,io} after the result type of show instead of !{alloc}",
         ["!{alloc,io}"], "fn show(n:usize)->Bytes !{alloc,io} = {\n print_num(n)\n number_text(n)\n}" + MAIN),
        ("fn put[T](«mut xs:Vec[T]»,x:T)->Unit !{alloc} = xs.push(x)" + MAIN,
         "missing effect state. Write !{alloc,state} after the result type of put instead of !{alloc}",
         ["!{alloc,state}"], "fn put[T](mut xs:Vec[T],x:T)->Unit !{alloc,state} = xs.push(x)" + MAIN),
    ],
    "a vector of u8 as Bytes": [
        ("fn main()->Unit = {\n let mut v=Vec[u8]()\n v.push(65)\n print_line(«v»)\n}",
         "v is a vector of u8, not Bytes. Copy it with let mut b=byte_vec() and for i in 0..v.len { vec_push(mut b,v[i]) }, "
         "then use vec_bytes(b)",
         ["let mut b=byte_vec()", "for i in 0..v.len { vec_push(mut b,v[i]) }", "vec_bytes(b)"],
         "fn main()->Unit = {\n let mut v=Vec[u8]()\n v.push(65)\n let mut b=byte_vec()\n"
         " for i in 0..v.len { vec_push(mut b,v[i]) }\n print_line(vec_bytes(b))\n}"),
        ("fn cut(in v:Vec[u8],n:usize)->Bytes = «v[1..n]»" + MAIN,
         "v is a vector of u8, not Bytes. Copy it with let mut b=byte_vec() and for i in 1..n { vec_push(mut b,v[i]) }, "
         "then use vec_bytes(b)",
         ["let mut b=byte_vec()", "for i in 1..n { vec_push(mut b,v[i]) }", "vec_bytes(b)"],
         "fn cut(in v:Vec[u8],n:usize)->Bytes = {\n let mut b=byte_vec()\n for i in 1..n { vec_push(mut b,v[i]) }\n vec_bytes(b)\n}" + MAIN),
        ("fn main()->Unit = {\n let b=byte_vec()\n print_line(«b»)\n}",
         "b is a ByteVec, not Bytes. Write vec_bytes(b)",
         ["vec_bytes(b)"], "fn main()->Unit = {\n let b=byte_vec()\n print_line(vec_bytes(b))\n}"),
    ],
    "a ByteVec argument missing mut": [
        ("fn main()->Unit = {\n let mut out=byte_vec()\n vec_push(«out»,65)\n}",
         "vec_push needs a writable ByteVec. Pass mut out",
         ["mut out"], "fn main()->Unit = {\n let mut out=byte_vec()\n vec_push(mut out,65)\n}"),
        ('fn add(mut b:ByteVec)->Unit = vec_extend(«b»,"b")' + MAIN,
         "vec_extend needs a writable ByteVec. Pass mut b",
         ["mut b"], 'fn add(mut b:ByteVec)->Unit = vec_extend(mut b,"b")' + MAIN),
        ("type Log = {data:ByteVec}\nfn clear(mut log:Log)->Unit = vec_clear(«log.data»)" + MAIN,
         "vec_clear needs a writable ByteVec. Pass mut log.data",
         ["mut log.data"], "type Log = {data:ByteVec}\nfn clear(mut log:Log)->Unit = vec_clear(mut log.data)" + MAIN),
        ("fn clear(in b:ByteVec)->Unit = vec_clear(«b»)" + MAIN,
         "vec_clear needs a writable ByteVec, but b is read-only here",
         [], "fn clear(mut b:ByteVec)->Unit = vec_clear(mut b)" + MAIN),
        ("fn main()->Unit = {\n let b=byte_vec()\n vec_push(«b»,65)\n}",
         "vec_push needs a writable ByteVec, but b is read-only here",
         [], "fn main()->Unit = {\n let mut b=byte_vec()\n vec_push(mut b,65)\n}"),
        ("fn main()->Unit = vec_push(«byte_vec()»,65)",
         "vec_push needs a writable ByteVec. Give it a name with let mut first, then pass it with mut",
         ["let mut"], "fn main()->Unit = {\n let mut b=byte_vec()\n vec_push(mut b,65)\n}"),
        ("fn main()->Unit = {\n let mut b=byte_vec()\n vec_push(«b»,narrow(vec_len(b)))\n}",
         "vec_push needs a writable ByteVec. Read b before the call, then pass mut b",
         ["mut b"], "fn main()->Unit = {\n let mut b=byte_vec()\n let n=narrow(vec_len(b))\n vec_push(mut b,n)\n}"),
        ("type Log = {data:ByteVec}\nfn add(mut log:Log)->Unit = vec_push(«log.data»,narrow(vec_len(log.data)))" + MAIN,
         "vec_push needs a writable ByteVec. Read log.data before the call, then pass mut log.data",
         ["mut log.data"], "type Log = {data:ByteVec}\nfn add(mut log:Log)->Unit = {\n"
         " let n=narrow(vec_len(log.data))\n vec_push(mut log.data,n)\n}" + MAIN),
        ("type Log = {data:ByteVec,other:ByteVec}\nfn add(mut log:Log)->Unit = vec_push(«log.data»,narrow(vec_len(log.other)))" + MAIN,
         "vec_push needs a writable ByteVec. Pass mut log.data",
         ["mut log.data"], "type Log = {data:ByteVec,other:ByteVec}\nfn add(mut log:Log)->Unit = "
         "vec_push(mut log.data,narrow(vec_len(log.other)))" + MAIN),
        ("fn main()->Unit = {\n let mut logs=Vec[ByteVec]()\n logs.push(byte_vec())\n vec_clear(«logs[0]»)\n}",
         "vec_clear needs a writable ByteVec. Pass a name or field with mut", [], None),
        ("fn main()->Unit = {\n let mut v=Vec[u8]()\n vec_clear(«v»)\n}",
         "v is Vec[u8], but this place needs mut ByteVec", [], None),
    ],
    "a function that does not exist here": [
        ('fn main()->Unit = «println»("a")', "unknown function println. Write print_line(...) for text or print_num(...) for a number",
         ["print_line("], 'fn main()->Unit = print_line("a")'),
        ("fn size(s:Bytes)->usize = «len»(s)" + MAIN, "unknown function len. Write s.len for text or a vector", ["s.len"],
         "fn size(s:Bytes)->usize = s.len" + MAIN),
        ("fn text(n:usize)->Bytes = «str»(n)" + MAIN, "unknown function str. Write number_text(n) to spell a number",
         ["number_text(n)"], "fn text(n:usize)->Bytes = number_text(n)" + MAIN),
        ("fn read(s:Bytes)->usize = «int»(s)" + MAIN, "unknown function int. Write parse_num(s) to read digits or usize(s) to convert a number",
         ["parse_num(s)"], "fn read(s:Bytes)->usize = parse_num(s)" + MAIN),
        ("fn main()->Unit = {\n let v=«Vec»(1,2)\n}",
         "unknown function Vec. Write let mut v=Vec[usize]() and then push each element",
         ["let mut v=Vec[usize]()"], "fn main()->Unit = {\n let mut v=Vec[usize]()\n v.push(1)\n v.push(2)\n}"),
        ("fn main()->Unit = {\n let x=«Some»(3)\n}",
         "unknown function Some. Add use std.option.{Option} at the top of the file",
         ["use std.option.{Option}"], "use std.option.{Option}\nfn main()->Unit = {\n let x=Some(3)\n}"),
        (D + "fn main()->Unit = print_num(«digit»(3))", "unknown function digit. Write digits",
         ["digits"], D + "fn main()->Unit = print_num(digits(3))"),
        ("fn main()->Unit = «launch»(3)", "unknown function launch", [], None),
    ],
    "an owner that is not handed over": [
        ("fn make()->Vec[usize] = {\n let mut v=Vec[usize]()\n v.push(1)\n «v»\n}" + MAIN,
         "v owns its storage. Write move(v) to hand it over",
         ["move(v)"], "fn make()->Vec[usize] = {\n let mut v=Vec[usize]()\n v.push(1)\n move(v)\n}" + MAIN),
        ("fn make()->Result[Vec[usize],Bytes] = {\n let v=Vec[usize]()\n return Ok(«v»)\n}" + MAIN,
         "v owns its storage. Write move(v) to hand it over",
         ["move(v)"], "fn make()->Result[Vec[usize],Bytes] = {\n let v=Vec[usize]()\n return Ok(move(v))\n}" + MAIN),
        ("fn main()->Unit = {\n let mut rows=Vec[Vec[usize]]()\n let row=Vec[usize]()\n rows.push(«row»)\n}",
         "row owns its storage. Write move(row) to hand it over",
         ["move(row)"], "fn main()->Unit = {\n let mut rows=Vec[Vec[usize]]()\n let row=Vec[usize]()\n rows.push(move(row))\n}"),
        ("fn main()->Unit = {\n let a=Vec[usize]()\n let b=«a»\n}",
         "a owns its storage. Write move(a) to hand it over",
         ["move(a)"], "fn main()->Unit = {\n let a=Vec[usize]()\n let b=move(a)\n}"),
        ("fn main()->Unit = {\n let mut rows=Vec[Vec[usize]]()\n let row=Vec[usize]()\n for i in 0..3 { rows.push(«row») }\n}",
         "row owns its storage, and only the block that declares it can hand it over. "
         "Declare it in this block or copy its elements",
         [], "fn main()->Unit = {\n let mut rows=Vec[Vec[usize]]()\n for i in 0..3 {\n  let row=Vec[usize]()\n  rows.push(move(row))\n }\n}"),
        ("fn main()->Unit = {\n let mut rows=Vec[Vec[usize]]()\n let mut row=Vec[usize]()\n rows.push(«row»)\n row.clear()\n}",
         "row owns its storage, and a later line still needs it. Copy its elements into a new owner instead", [], None),
        ("fn same(in v:Vec[usize])->Vec[usize] = {\n «v»\n}" + MAIN,
         "v is only lent to this function, so it cannot be handed over. "
         "Write let mut copy=Vec[usize]() and for i in 0..v.len { copy.push(v[i]) }",
         ["let mut copy=Vec[usize]()", "for i in 0..v.len { copy.push(v[i]) }"],
         "fn same(in v:Vec[usize])->Vec[usize] = {\n let mut copy=Vec[usize]()\n for i in 0..v.len { copy.push(v[i]) }\n move(copy)\n}" + MAIN),
        ("fn make()->Vec[usize] = Vec[usize]()\nfn size(in v:Vec[usize])->usize = v.len\nfn main()->Unit = print_num(size(«make()»))",
         "make returns a new owner that needs a name. Write let v=make() on a line above and then use v",
         ["let v=make()"], "fn make()->Vec[usize] = Vec[usize]()\nfn size(in v:Vec[usize])->usize = v.len\n"
         "fn main()->Unit = {\n let v=make()\n print_num(size(v))\n}"),
        ("fn size(in v:[u32])->usize = {\n let w=«v»\n w.len\n}" + MAIN,
         "v is only lent, so it cannot have a second name. Write v[0..v.len] for a view of it",
         ["v[0..v.len]"], "fn size(in v:[u32])->usize = {\n let w=v[0..v.len]\n w.len\n}" + MAIN),
        ("fn total(in xs:Vec[usize])->usize = xs.len\nfn main()->Unit = {\n let a=Vec[usize]()\n print_num(total(«move»(a)))\n}",
         "move hands over an owner, and this place only borrows one. Write a without move",
         [], "fn total(in xs:Vec[usize])->usize = xs.len\nfn main()->Unit = {\n let a=Vec[usize]()\n print_num(total(a))\n}"),
        ("fn main()->Unit = {\n let a=Vec[usize]()\n «move»(a)\n}", "move hands over an owner, and nothing takes it here", [], None),
        ("fn total(in xs:Vec[usize])->usize = xs.len\nfn main()->Unit = {\n let mut a=Vec[usize]()\n print_num(total(«mut a»))\n}",
         "this place only reads a. Leave out mut and write a",
         [], "fn total(in xs:Vec[usize])->usize = xs.len\nfn main()->Unit = {\n let mut a=Vec[usize]()\n print_num(total(a))\n}"),
    ],
}

# Unknown names that people bring along, marked with « and ». The rest of the message follows, then what
# replaces the name. A pair replaces another part of the program instead.
TYPES = [
    ("fn f(n:usize)->«bool» = n>3" + MAIN, ". Write Bool", "Bool"),
    ("fn f(b:«boolean»)->usize = 1" + MAIN, ". Write Bool", "Bool"),
    ("type E = Bad(«string») | Fine" + MAIN, ". Write Bytes", "Bytes"),
    ("type P = {name:«String»,n:usize}" + MAIN, ". Write Bytes", "Bytes"),
    ("fn f(s:«str»)->usize = s.len" + MAIN, ". Write Bytes", "Bytes"),
    ("fn main()->Unit = {\n let n:«int»=3\n}", ". Write usize for a count or an index, or i64 if it can be negative", "usize"),
    ("fn f(n:«uint»)->usize = n" + MAIN, ". Write usize", "usize"),
    ("fn f(n:«int32»)->i32 = n" + MAIN, ". Write i32", "i32"),
    ("fn f(in xs:[«byte»])->usize = xs.len" + MAIN, ". Write u8", "u8"),
    ("fn f(c:«char»)->u8 = c" + MAIN, ". Write u8", "u8"),
    ("fn f(x:«float»)->f64 = x" + MAIN, ". Write f64", "f64"),
    ("fn f(n:usize)->«void» = ()" + MAIN, ". Write Unit", "Unit"),
    ("fn f(n:usize)->Result[«unit»,Bytes] = Ok()" + MAIN, ". Write Unit", "Unit"),
    ("type F = fn(usize)->«void» !{}" + MAIN, ". Write Unit", "Unit"),
    ("fn same[T](x:T)->T = x\nfn main()->Unit = print_num(same[«uint»](3))", ". Write usize", "usize"),
    ("fn f()->«List»[string] = Vec[Bytes]()" + MAIN, ". Write Vec[Bytes]", ("List[string]", "Vec[Bytes]")),
    ("fn f(xs:«List»[bool])->usize = xs.len" + MAIN, ". Write in xs:Vec[Bool] to read it or mut xs:Vec[Bool] to change it",
     ("xs:List[bool]", "in xs:Vec[Bool]")),
    ("fn f(n:usize,in s:«string»)->usize = s.len" + MAIN, ". Write s:Bytes", ("in s:string", "s:Bytes")),
    ("type P = {xs:«list»}" + MAIN, ". Write Vec[usize], with your own types in the brackets", "Vec[usize]"),
    ("fn f()->«Option»[usize] = None" + MAIN, ". Add use std.option.{Option} at the top of the file",
     ("fn f()", "use std.option.{Option}\nfn f()")),
    ("fn f(in m:«HashMap»[Bytes,int])->usize = m.root" + MAIN,
     ". Write Map[Bytes,usize] after use std.map.{Map} at the top of the file",
     ("fn f(in m:HashMap[Bytes,int]", "use std.map.{Map}\nfn f(in m:Map[Bytes,usize]")),
    ("fn f(x:«Option»)->usize = 1" + MAIN, ". Write Option[usize] after use std.option.{Option} at the top of the file, "
     "with your own types in the brackets", ("fn f(x:Option)", "use std.option.{Option}\nfn f(x:Option[usize])")),
    ("fn f(in m:«Map»[Bytes,usize])->usize = 1" + MAIN, ". Add use std.map.{Map} at the top of the file",
     ("fn f(", "use std.map.{Map}\nfn f(")),
    ("fn main()->«int» = 3", ". Write Unit, or usize for an exit status", "usize"),
    *[(f"fn f(x:«{name}»)->usize = 1" + MAIN, f". Add use std.{module}.{{{name}}} at the top of the file",
       ("fn f(", f"use std.{module}.{{{name}}}\nfn f("))
      for name, module in (("NumError", "parse"), ("FileError", "io"), ("Overflow", "arithmetic"))],
    # A name in scope with one slip in it
    ("type Point = {x:usize}\nfn f(p:«Pont»)->usize = p.x" + MAIN, ". Write Point", "Point"),
    ("type Point = {x:usize}\nfn f(p:«point»)->usize = p.x" + MAIN, ". Write Point", "Point"),
    ("type Store = {v:Vec[u8]}\nfn f(s:«Stroe»)->usize = 1" + MAIN,
     ". Write in s:Store to read it or mut s:Store to change it", ("s:Stroe", "in s:Store")),
    ("fn f(n:«uszie»)->usize = n" + MAIN, ". Write usize", "usize"),
    ("fn f[Item](x:«Itme»)->Item = x" + MAIN, ". Write Item", "Item"),
    ("fn f(x:«T»)->T = x" + MAIN, ". Declare it after the name, as in f[T]", ("f(x", "f[T](x")),
    ("fn f[A](x:«B»,y:A)->B = x" + MAIN, ". Declare it after the name, as in f[A,B]", ("f[A]", "f[A,B]")),
    # Nothing that fits here
    ("fn f(x:usize)->«string»[usize] = x" + MAIN, "", None),
    ("fn f(x:«void»)->usize = 1" + MAIN, "", None),
    ("type E = Many(«List»[usize]) | Fine" + MAIN, "", None),
    ("fn f(x:«Colour»)->usize = 1" + MAIN, "", None),
    # Two names are equally close.
    ("type Cart = {n:usize}\ntype Care = {n:usize}\nfn f(x:«Carx»)->usize = 1" + MAIN, "", None),
]


def split(marked):
    before, rest = marked.split("«")
    part, after = rest.split("»")
    return before + part + after, len(before.encode()), part


class HintTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.path = self.work / "main.slop"

    def run_file(self, source, *flags):
        self.path.write_text(source)
        return subprocess.run([SLOPC, "--file", self.path, *flags], capture_output=True, text=True, timeout=10)

    def compiles(self, source):
        result = self.run_file(source)
        self.assertEqual((result.returncode, result.stderr), (0, ""), source)

    def refuses(self, marked, message):
        """Compare both forms of a message at an exact place."""
        source, start, part = split(marked)
        end = start + len(part.encode())
        info = json.loads(self.run_file(source, "--json").stderr)
        self.assertEqual((info["message"], info["start"], info["end"]), (message, start, end), source)
        before = source.encode()[:start]
        line, column = before.count(b"\n") + 1, start - before.rfind(b"\n")
        path = f" ({' -> '.join(info['via'])})" if "via" in info else ""
        self.assertEqual(self.run_file(source).stderr,
                         f"{self.path}:{line}:{column}: compile {start} {end} {message}{path}\n")
        return info

    def test_way_out_compiles(self):
        for topic, rows in HINTS.items():
            for marked, message, quoted, fixed in rows:
                with self.subTest(topic=topic, marked=marked):
                    self.refuses(marked, message)
                    for code in quoted:
                        self.assertIn(code, message)
                        self.assertIn(code, fixed)
                    if fixed is not None:
                        self.compiles(fixed)

    def test_unknown_types(self):
        for marked, rest, change in TYPES:
            with self.subTest(marked=marked):
                source, start, name = split(marked)
                self.refuses(marked, f"unknown type {name}{rest}")
                if isinstance(change, tuple):
                    self.assertEqual(source.count(change[0]), 1)
                    self.compiles(source.replace(*change))
                elif change:
                    self.compiles(source[:start] + change + source[start+len(name):])

    def test_nested_places(self):
        # The parser stops at the = here and has not read the value yet.
        head = "type S = {items:Vec[usize]}\nfn main()->Unit = {\n let mut a=Vec[Vec[usize]]()\n let mut s=S(Vec[usize]())\n "
        for statement, message, fixed in (
                ("a[0][1]=3", "write an element with a[0].set(1,3)", "a[0].set(1,3)"),
                ("s.items[0]=3", "write an element with s.items.set(0,3)", "s.items.set(0,3)"),
                ("a[0][1]=a[0][0]+1", "write let v=a[0][0]+1 and then a[0].set(1,v)", "let v=a[0][0]+1\n a[0].set(1,v)"),
                ("if true { s.items[0]=3 } else { a.clear() }", "write an element with s.items.set(0,3)",
                 "if true { s.items.set(0,3) } else { a.clear() }"),
                ("a[0][1]=max(1,\n  2)", "write an element with a[0].set(1,x)", None),
                ("a[0][1]=", "write an element with a[0].set(1,x)", None)):
            with self.subTest(statement=statement):
                source = head + statement + "\n}"
                info = json.loads(self.run_file(source, "--json").stderr)
                start = source.index("=", len(head))
                self.assertEqual((info["category"], info["message"], info["start"], info["end"]),
                                 ("syntax", message, start, start + 1))
                if fixed:
                    self.compiles(head + fixed + "\n}")

    def test_read_modify_write_evaluates_index_once(self):
        head = ("type P = {x:usize,y:usize}\nfn next(mut i:usize)->usize = {\n let n=i\n i=i+1\n n\n}\n"
                "fn main()->Unit = {\n let mut ps=Vec[P]()\n ps.push(P(1,2))\n let mut i=0\n ")
        self.refuses(head + "«ps[next(mut i)].x=3»\n}",
                     "fields and slices are read-only. Save the index once, read the record and write the new record with set")
        fixed = head + "let k=next(mut i)\n let p=ps[k]\n ps.set(k,P(3,p.y))\n print_num(i+ps[0].x+ps[0].y)\n}"
        exe = self.work / "updated"
        build_native(self.run_file(fixed).stdout.encode(), exe)
        self.assertEqual(subprocess.check_output([exe], timeout=5).strip(), b"6")

    def test_owned_result_on_stdin(self):
        source = "fn f(v:Result[Vec[usize],Bytes])->Unit = ()" + MAIN
        result = subprocess.run([SLOPC, "--json"], input=source, capture_output=True, text=True, timeout=10)
        self.assertEqual(json.loads(result.stderr)["message"],
                         "a Result that owns its storage cannot be a parameter. Match it first and pass what Ok holds")

    def test_codes_and_fields_stay(self):
        for marked, expected in (
                (D + "fn main()->Unit = {\n «digits(3)»\n}", {"code": "type_mismatch", "expected": "Unit", "actual": "usize"}),
                ("fn f()->Bytes = {\n let mut v=Vec[u8]()\n «v»\n}" + MAIN,
                 {"code": "byte_loan", "expected": "Bytes", "actual": "Vec[u8]"}),
                ("fn f()->usize !{} = {\n let v=«Vec[usize]»()\n v.len\n}" + MAIN,
                 {"code": "missing_effect", "expected": "alloc"}),
                ("fn f(x:«int»)->usize = 1" + MAIN, {"code": "compile"})):
            with self.subTest(marked=marked):
                info = json.loads(self.run_file(split(marked)[0], "--json").stderr)
                self.assertEqual({key: info[key] for key in expected}, expected)
                self.assertEqual(info["category"], "compile")

    def test_messages_stay_on_one_line(self):
        """A comment in the quoted code could otherwise reach the terminal."""
        for source in ("fn f(mut rows:Vec[Vec[u8]])->Unit = {\n rows[0 // \x1b[2J\n ][1]=3\n}" + MAIN,
                       "fn f(xs:Vec[ // \x1b[2J\n usize])->usize = 1" + MAIN,
                       "fn f()->usize !{ // \x1b[2J\n state} = {\n let v=Vec[usize]()\n 1\n}" + MAIN,
                       D + "fn main()->Unit = {\n digits( // \x1b[2J\n  3)\n}",
                       "fn main()->Unit = {\n let mut a=Vec[usize]()\n a[0 // \x1b[2J\n ]=2\n}"):
            with self.subTest(source=source):
                result = self.run_file(source)
                self.assertEqual((result.returncode, result.stderr.count("\n")), (1, 1), result.stderr)
                self.assertNotIn("\x1b", result.stderr)

    def test_plain_text_names_the_types(self):
        source = "fn main()->Unit = print_line(3+f())\nfn f()->usize = 1"
        self.assertIn("type mismatch (expected Bytes, got usize)", self.run_file(source).stderr)
        self.assertEqual(json.loads(self.run_file(source, "--json").stderr)["message"], "type mismatch")
        source = "type E = A | B\nfn f(e:E)->usize = match e { A => 1 }" + MAIN
        self.assertRegex(self.run_file(source).stderr, r"\(missing \S*B\)$")

    def test_imported_files(self):
        """The words come from the file with the mistake, as that file writes them."""
        lib = self.work / "lib.slop"
        head = "pub type Point = {x:usize}\npub type Store = {v:Vec[u8]}\npub fn half(n:usize)->usize = n/2\n"
        for marked, message in (
                ("pub fn f(n:usize)->usize = {\n «half(n)»\n n\n}",
                 "half returns usize, and nothing uses it here. Write let _=half(n) to ignore it"),
                ("pub fn f(«s:Store»)->usize = 1",
                 "Store owns its storage, so say how the function uses it. Write in s:Store to read it or mut s:Store to change it"),
                ("pub fn f(p:«Pont»)->usize = p.x", "unknown type Pont. Write Point"),
                ("pub fn f(n:usize)->usize = {\n let mut a=Vec[Point]()\n «a[0]=Point(n)»\n n\n}",
                 "write an element with a.set(0,Point(n))"),
                ("pub fn f(n:usize)->usize !{} = {\n let a=«Vec[Point]»()\n n\n}",
                 "missing effect alloc. Write !{alloc} after the result type of f instead of !{}")):
            with self.subTest(marked=marked):
                source, start, part = split(head + marked)
                lib.write_text(source)
                info = json.loads(self.run_file("use lib.{f}\nfn main()->Unit = ()", "--json").stderr)
                self.assertEqual((info["file"], info["message"], info["start"], info["end"]),
                                 (str(lib), message, start, start + len(part)))
        # Types of the other file keep the name that this one uses for them.
        lib.write_text(head)
        source = "use lib.{Point,Store}\nfn f(«s:Store»)->usize = 1" + MAIN
        self.refuses(source, "Store owns its storage, so say how the function uses it. "
                     "Write in s:Store to read it or mut s:Store to change it")
        self.refuses("use lib.{Point}\nfn f(n:usize)->Point = Point(n)\nfn main()->Unit = {\n «f(1)»\n}",
                     "f returns Point, and nothing uses it here. Write let _=f(1) to ignore it")

    def test_copies_that_can_be_proved(self):
        """A loop that slop check refuses would be no way out for a verified program."""
        for element in ("usize", "u8"):
            start = f"fn same(in v:Vec[{element}])->Vec[{element}] = {{\n "
            info = json.loads(self.run_file(start + "v\n}" + MAIN, "--no-verify", "--json").stderr)
            loop = "for i in 0..v.len invariant copy.len==i { copy.push(v[i]) }"
            self.assertEqual(info["message"], "v is only lent to this function, so it cannot be handed over. "
                             f"Write let mut copy=Vec[{element}]() and {loop}")
            self.path.write_text(start + f"let mut copy=Vec[{element}]()\n {loop}\n move(copy)\n}}" + MAIN)
            result = self.slop("check", "--no-z3", self.path)
            self.assertEqual(result.returncode, 0, result.stderr)

    def slop(self, *args):
        return subprocess.run([ROOT / "slop", *args], capture_output=True, text=True, timeout=60,
                              env={**os.environ, "SLOPC": str(SLOPC)})

    def test_check_and_focus(self):
        advice = "digits returns usize, and nothing uses it here. Write let _=digits(3) to ignore it"
        self.path.write_text(D + "fn main()->Unit = {\n digits(3)\n}")
        for flags in ([], ["--no-verify"]):
            with self.subTest(flags=flags):
                result = self.slop("check", *flags, self.path)
                self.assertEqual(result.returncode, 1)
                self.assertIn(advice, result.stderr)
                self.assertNotIn("(", result.stderr.split(advice)[1])
        self.path.write_text("fn main()->Unit = print_line(3)")
        self.assertIn("type mismatch (argument 1 of print_line, expected Bytes, got", self.slop("check", self.path).stderr)
        self.path.write_text(D + "fn main()->Unit = ()")
        for body, message in (("{\n digits(3)\n}", advice), ("{ let mut a=Vec[usize]()\n a[0]=2 }", "write an element with a.set(0,2)")):
            with self.subTest(body=body):
                result = self.slop("focus", "main", "--file", self.path, "--body", body, "--no-verify")
                self.assertEqual(result.returncode, 1)
                self.assertIn(message, result.stderr)
