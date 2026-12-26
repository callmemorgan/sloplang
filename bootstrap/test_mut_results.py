"""Check functions that both change an argument and return a value."""

import random
import unittest

from bootstrap.test_integers import IntegerPrograms, MAIN


BUMP = """fn bump(mut n:u32,by:u32)->u32 = {
  n=n*%3+%by
  n^by
}
"""
HELPERS = BUMP + """type Pair = {x:u32,y:u32}
type Either = Left(u32) | Right(u32)
fn mix(a b c:u32)->u32 = a*%31+%b*%17+%c
fn swap(mut p:Pair,k:u32)->u32 = {
  p=Pair(p.y,p.x+%k)
  p.x
}
fn choose(n:u32)->Either = if n&1==0 then Left(n) else Right(n)
"""


class Expressions:
    """Write a random expression and evaluate it left to right."""

    def __init__(self, seed):
        self.r = random.Random(seed)
        self.env = {name: self.r.randrange(2**32) for name in ("a", "b", "p.x", "p.y")}
        self.start = dict(self.env)
        self.serial = 0

    def make(self, depth):
        r = self.r
        kind = r.choice(("name", "bump")) if depth == 0 else r.choice(
            ("name", "bump", "bump", "swap", "op", "op", "op", "mix", "branch", "and", "match"))
        if kind == "name":
            name = r.choice(list(self.env))
            return name, lambda env: env[name]
        if kind == "bump":
            name, k = r.choice(list(self.env)), r.randrange(1000)

            def bump(env):
                env[name] = (env[name] * 3 + k) % 2**32
                return env[name] ^ k
            return f"bump(mut {name},{k})", bump
        if kind == "swap":
            k = r.randrange(1000)

            def swap(env):
                env["p.x"], env["p.y"] = env["p.y"], (env["p.x"] + k) % 2**32
                return env["p.x"]
            return f"swap(mut p,{k})", swap
        if kind == "op":
            op = r.choice(("+%", "-%", "*%", "&", "|", "^"))
            (a, f), (b, g) = self.make(depth - 1), self.make(depth - 1)
            act = {"+%": int.__add__, "-%": int.__sub__, "*%": int.__mul__,
                   "&": int.__and__, "|": int.__or__, "^": int.__xor__}[op]

            def binary(env):
                left = f(env)
                return act(left, g(env)) % 2**32
            return f"({a} {op} {b})", binary
        if kind == "mix":
            parts = [self.make(depth - 1) for _ in range(3)]

            def mix(env):
                x, y, z = [f(env) for _, f in parts]
                return (x * 31 + y * 17 + z) % 2**32
            return "mix(" + ",".join(text for text, _ in parts) + ")", mix
        (a, f), (b, g), (c, h) = (self.make(depth - 1) for _ in range(3))
        if kind == "branch":
            def branch(env):
                left = f(env)
                return h(env) if left < (g(env) + 1) % 2**32 else f(env)
            return f"(if {a}<({b} +% 1) then {c} else {a})", branch
        if kind == "and":
            def both(env):
                return h(env) if f(env) % 2 and g(env) % 2 else 7
            return f"(if {a}&1!=0 && {b}&1!=0 then {c} else 7)", both
        self.serial += 1
        v = f"v{self.serial}"

        def match(env):
            n = f(env)
            return (n + g(env)) % 2**32 if n % 2 == 0 else h(env) ^ n
        return f"(match choose({a}) {{ Left({v})=>{v} +% {b}, Right({v}r)=>({c}) ^ {v}r }})", match


class MutResults(IntegerPrograms, unittest.TestCase):
    def test_random_expressions_run_left_to_right(self):
        source, expected = HELPERS, []
        for seed in range(400):
            work = Expressions(seed)
            text, evaluate = work.make(2 + seed % 3)
            start, env = work.start, dict(work.start)
            value = evaluate(env)
            expected.append(" ".join(str(n) for n in (value, *env.values())))
            source += f"""fn case{seed}()->Unit = {{
  let mut a=u32({start["a"]})
  let mut b=u32({start["b"]})
  let mut p=Pair({start["p.x"]},{start["p.y"]})
  let value={text}
  write_num(value)
  write_byte(32)
  write_num(a)
  write_byte(32)
  write_num(b)
  write_byte(32)
  write_num(p.x)
  write_byte(32)
  print_num(p.y)
}}
"""
        source += "fn main()->Unit = {\n" + "".join(f"case{n}()\n" for n in range(400)) + "}\n"
        output = self.run_program(source).decode().splitlines()
        self.assertEqual(len(output), len(expected))
        for seed, (actual, wanted) in enumerate(zip(output, expected)):
            self.assertEqual(actual, wanted, Expressions(seed).make(2 + seed % 3)[0])

    def test_every_exit_writes_back(self):
        self.assertEqual(self.run_program("""type Overflow = Overflow
type Step = Stop | Add(u8) | Raise(u8)
fn advance(mut n:u8,mut seen:usize,step:Step)->Result[u8,Overflow] = {
  seen=seen+1
  let mut held=Vec[u8]()
  held.push(1)
  for i in 0..3 {
    let mut inner=Vec[u8]()
    inner.push(2)
    if i==1 && step==Stop { return Ok(n) }
  }
  match step {
    Stop=>Ok(0),
    Add(by)=>{
      n=n+%1
      let sum=(n+?by)?
      n=sum
      Ok(n+%held[0])
    },
    Raise(by)=>{
      n=by
      return if by==0 then Err(Overflow) else Ok(by)
    }
  }
}
fn main()->Unit = {
  let mut n=u8(250)
  let mut seen=0
  let mut steps=Vec[Step]()
  steps.push(Stop)
  steps.push(Add(4))
  steps.push(Add(1))
  steps.push(Raise(250))
  steps.push(Add(9))
  steps.push(Raise(0))
  for i in 0..steps.len {
    match advance(mut n,mut seen,steps[i]) {
      Ok(x)=>write_num(x), Err(e)=>write_byte(69)
    }
    write_byte(32)
    write_num(n)
    write_byte(32)
    print_num(seen)
  }
}
"""), b"250 250 1\n0 255 2\n2 1 3\n250 250 4\nE 251 5\nE 0 6\n")

    def test_loop_free_vector_loans_and_copied_slots_share_early_exits(self):
        source = """type Overflow = Overflow
fn record(mut xs spare:Vec[u8],mut log:ByteVec,mut seen:usize,x:u8)->Result[u8,Overflow] = {
  xs.push(x)
  seen=seen+1
  vec_push(mut log,x)
  if x==0 { return Ok(0) }
  let y=(x+?1)?
  let last=xs.len-1
  xs.set(last,y)
  Ok(y)
}
fn batch(mut xs:Vec[u8],n:usize)->Unit = {
  if n>0 { for i in 0..n { xs.push(8) } }
}
fn drain(mut xs:Vec[u8])->Unit = {
  while xs.len>0 decreases xs.len { let x=xs.pop() }
}
fn main()->Unit = {
  let mut xs=Vec[u8]()
  let mut spare=Vec[u8]()
  let mut log=byte_vec()
  let mut seen=0
  for i in 0..256 {
    match record(mut xs,mut spare,mut log,mut seen,u8(i)) {
      Ok(y)=>print_num(y),
      Err(e)=>print_line("overflow")
    }
  }
  print_num(xs[0])
  print_num(xs[254])
  print_num(xs[255])
  print_num(seen)
  print_num(vec_len(log))
  batch(mut xs,2)
  print_num(xs.len)
  drain(mut xs)
  print_num(xs.len)
}
"""
        code = self.generated(source)
        for name in (b"xs", b"spare", b"log"):
            self.assertEqual(code.count(b"#define v_" + name + b" (*slot_" + name + b")\n"), 1)
            self.assertEqual(code.count(b"#undef v_" + name + b"\n"), 1)
        self.assertIn(b"*slot_seen = v_seen;", code)
        self.assertEqual(code.count(b"SlopVec v_xs = *slot_xs;"), 2)
        self.assertEqual(code.count(b"*slot_xs = v_xs;"), 2)
        expected = b"0\n" + b"".join(f"{i}\n".encode() for i in range(2, 256))
        self.assertEqual(self.run_program(source), expected + b"overflow\n0\n255\n255\n256\n256\n258\n0\n")

    def test_owned_arguments_and_results(self):
        source = """type Queue = {items:Vec[usize],limit:usize}
fn queue()->Queue = {
  let items=Vec[usize]()
  Queue(move(items),5)
}
fn add[T:Copy](mut xs:Vec[T],x:T)->usize = {
  xs.push(x)
  xs.len-1
}
fn take(mut q:Queue)->usize = {
  let last=q.items.pop()
  last+q.limit
}
fn split(mut xs:Vec[usize],keep:usize)->Vec[usize] = {
  let mut rest=Vec[usize]()
  while xs.len>keep decreases xs.len { rest.push(xs.pop()) }
  move(rest)
}
fn main()->Unit = {
  let mut xs=Vec[usize]()
  print_num(add(mut xs,7)*10+add(mut xs,8))
  print_num(add(mut xs,9)+xs.len+xs[xs.len-1])
  let ys=split(mut xs,1)
  print_num(xs.len*10+ys.len)
  print_num(ys[0]*10+ys[1])
  let mut q=queue()
  q.items.push(3)
  q.items.push(4)
  print_num(take(mut q)*10+take(mut q))
  print_num(q.items.len)
}
"""
        self.assertEqual(self.run_program(source), b"1\n14\n12\n98\n98\n0\n")

    def test_recursion_methods_and_loops(self):
        self.assertEqual(self.run_program("""type Reader = {data:Bytes,at:usize}
fn peek(self:Reader)->u8 = {
  let data=self.data
  if self.at<data.len then data[self.at] else 0
}
fn digit(mut self:Reader)->Option[usize] = {
  let c=widen(peek())
  if c<48 || c>57 { return None }
  self=Reader(self.data,self.at+1)
  Some(c-48)
}
type Option[T] = None | Some(T)
fn number(mut self:Reader,total:usize)->usize = match digit(mut self) {
  None=>total,
  Some(n)=>number(mut self,total*10+n)
}
fn skip(mut self:Reader,c:u8)->Bool = {
  let found=peek()==c
  if found { self=Reader(self.data,self.at+1) }
  found
}
fn sum(mut self:Reader)->usize = {
  let mut total=number(mut self,0)
  while skip(mut self,43) decreases self.data.len-self.at { total=total+number(mut self,0) }
  total
}
fn main()->Unit = {
  let mut r=Reader("12+30+400!",0)
  print_num(sum(mut r))
  print_num(r.at)
}
"""), b"442\n9\n")

    def test_overlap_is_rejected(self):
        prefix = HELPERS + """fn two(mut n:u32,m:u32)->u32 = { n=m
 n }
fn at(mut s:Bytes)->usize = { s=""
 0 }
fn grow(mut xs:Vec[u32])->usize = { xs.push(1)
 0 }
fn read(xs:Vec[u32],n:usize)->u32 = 1
""".replace("fn read(xs", "fn read(in xs")
        body = """fn f()->u32 = {
  let mut a=u32(1)
  let mut p=Pair(1,2)
  let mut s="abc"
  let mut xs=Vec[u32]()
  xs.push(1)
  EXPR
}
"""
        for expr, advice in (
                ("two(mut a,a)", ". a is already lent. Write let x=a first, then two(mut a,x)"),
                ("two(mut a,bump(mut a,1))", ". a is already lent. Write let x=bump(mut a,1) first, then two(mut a,x)"),
                ("two(mut p.x,swap(mut p,1))", ". p.x is already lent. Write let y=swap(mut p,1) first, then two(mut p.x,y)"),
                ("swap(mut p,p.x)", ". p is already lent. Write let y=p.x first, then swap(mut p,y)"),
                ("u32(s[at(mut s)])", ""), ("u32(s[at(mut s)..2].len)", ""), ("xs[grow(mut xs)]", ""),
                ("read(xs,grow(mut xs))", ""), ("{ xs.push(u32(grow(mut xs)))\n 1 }", None)):
            with self.subTest(expr=expr):
                self.reject(prefix + body.replace("EXPR", expr) + MAIN,
                            message=None if advice is None else "overlapping access to a mutable argument" + advice)
        for expr in ("two(mut a,bump(mut p.x,1))", "two(mut p.x,bump(mut p.y,1))", "mix(bump(mut a,1),a,swap(mut p,a))"):
            with self.subTest(expr=expr):
                self.generated(prefix + body.replace("EXPR", expr) + MAIN)
        self.reject(BUMP + """fn bad(mut self:u32)->u32 = use_self(bump(mut self,1))
fn use_self(self n:u32)->u32 = self+n
""" + MAIN, message="overlapping access to a mutable argument")
        self.reject(BUMP + "fn main()->Unit = { let mut n=u32(1)\n bump(mut n,1) }",
                    message="bump returns u32, and nothing uses it here. Write let _=bump(mut n,1) to ignore it")
        self.reject(BUMP + "fn main()->Unit = { let n=u32(1)\n let x=bump(mut n,1) }")


if __name__ == "__main__":
    unittest.main()
