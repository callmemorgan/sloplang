# Slop

Slop looks like Rust but has far fewer forms. A function can carry a contract, and `slop check` proves that its body keeps the contract for every input. The first half of this guide describes the language, the second half its [proofs](#contracts). Use only forms from this guide or the given program. No others exist.

## Habits that fail

| Habit | Slop |
| --- | --- |
| `let x = if c { 1 } else { 2 };` | `let x=if c then 1 else 2` |
| `xs[i] = v`, `p.x = v` | `xs.set(i,v)`, `p=P(v,p.y)` |
| `xs[i].x = v` | `let p=xs[i]`, next line `xs.set(i,P(v,p.y))` |
| `xs.set(i,xs[i]+1)`, `xs.set(xs.len-1,v)`, `f(mut xs,xs.len)` | A call that writes `xs` cannot read `xs` in its arguments. Read first: `let v=xs[i]`, next line `xs.set(i,v+1)` |
| `n += 1`, `x as u32` | `n=n+1`, `u32(x)` |
| `xs.len()`, `&xs`, `&mut xs` | `xs.len`, `xs`, `mut xs` |
| `'a'`, `0x41`, `1_000`, `1u32` | `97`, `65`, `1000`, `let n:u32=1` |
| `for x in xs`, `0..=n`, `.rev()` | `for i in 0..xs.len`, `0..n+1`, `let i=n-1-k` |
| `while c {`, `loop {` | `while c decreases m {`, `while true decreases m {` |
| `_ => 0` | Name every variant |
| `if let Some(x)=o {` | `match o { Some(x) => ..., None => () }` |
| `f(x);`, `xs.pop();` when a value comes back | `let ignored=xs.pop()` |
| a second `let x` | A new name. No name may repeat one that is still visible, not even `_`, a payload in a nested `match` or a lambda parameter |
| tuples, constants, methods, overloads, nested functions | Records, `fn limit()->usize = 64`, `f(p)`, one top-level function per name |
| `min(a,b)`, `x.abs()` | `if a<b then a else b`, `if x<0 then -x else x` |

## Layout

- One statement per line, no semicolons. The last expression of a function body or match arm is its value.
- No comma after the last item of any list, field, argument or match arm.
- To continue a line, end it with the operator, as in `a &&`. Only `|>`, `then`, `else` and a `|` between variants may start a line. Inside `( )` lines break freely.
- Put `use` lines first, then types and functions in any order.

## Functions

`fn area(w h:u32)->u64 = u64(w)*u64(h)`

Always write the result type (`->Unit` for none) and `=`, even before `{`. Parameters that share a type are separated by spaces.

| Parameter | Use for | Call |
| --- | --- | --- |
| `x:T` | Plain values: numbers, `Bool`, `Bytes`, unions, records without a `Vec`. Copied, read-only | `f(x)` |
| `in xs:[T]` | Reading all or part of a `Vec` of plain elements | `f(xs)`, `f(xs[lo..hi])` |
| `in g:Vec[Vec[T]]`, `in r:R`, `in b:Vec[u8]` | Reading a nested `Vec`, a record with a `Vec` field or a `Vec[u8]` | `f(g)` |
| `mut n:T`, `mut xs:Vec[T]` | Changing the caller's `let mut` variable, `mut` parameter or a field of one | `f(mut n)`, `f(mut p.x)` |

`xs:Vec[T]`, `mut xs:[T]` and `in n:usize` are errors. Name a new `Vec` before lending it: `let v=make()`, then `f(v)`, never `f(make())`.

`!{}` after a result type forbids printing, creating or changing a `Vec`, building text, `mut` parameters and calls to functions that do any of these. If your edit needs one, delete `!{}` there and in every caller that has it. New functions can leave it out.

More than 512 active recursive calls stop the program.

## Conditions and loops

```slop
fn grade(n:u32)->u32 = {
  let mut bonus:u32=0
  if n>90 { return 9 }
  else if n>80 {
    bonus=2
  }
  bonus+(if n%2==0 then 1 else 0)
}
```

- `if c then a else b` gives a value. Each side is one expression without braces. Chain with `else if d then`. Parenthesize it inside arithmetic.
- `if c { }` with optional `else { }` is a statement, never a value. A function with a result must end in a value, even after an `if` or loop whose paths all return.
- `return`, `break`, `continue` and assignments always need braces around them. A bare `return` is `return ()`.
- `for i in lo..hi { }` takes `usize` bounds, computed once. `hi` is excluded and `lo>=hi` runs nothing. There is no step.
- `while c decreases m { }` needs a `usize` measure `m` that is smaller after every pass, including the last one and any pass that ends in `continue`. Only `break` and `return` skip the check. If a cursor can jump past the end, write `while at<s.len decreases s.len-|at {`. `-|` stops at 0.
- A function with a `mut` parameter can also return a value: `let c=next(s,mut at)?`. Call it in the loop body. Progress made in the `while` condition does not count.

## Records, unions, match

```slop
type Size = {w:u32,h:u32}
type Shape = Dot | Line | Circle(u32) | Box(Size)

fn weight(s:Shape)->u64 = match s {
  Dot | Line => 1,
  Circle(r) => u64(r)*3,
  Box(b) => {
    let half=u64(b.w/2)
    half*u64(b.h)
  }
}
```

- Every field has its own type. Build a record by position with every field: `Size(2,3)`, `Box(Size(2,3))`. After adding a field or variant, update every such call or `match`.
- A variant holds nothing or one plain value. For two values use a record. No `Vec`, no recursion.
- Write `Circle(3)`, never `Shape::Circle(3)`. No other variant or record may share its name, imported ones included, so `type Shape = Size(Size)` fails.
- `match` takes a union, `Option` or `Result`. Use `if` for numbers, `Bool` and `Bytes`.
- Patterns are `Name` or `Name(x)`. No literals, guards or nested patterns: `Some(Dot)` would just bind a new name `Dot`. Match again inside the arm.
- Cover each variant once. Only variants without a payload can share an arm. A payload is read-only.
- Commas separate arms, also after `}`. An arm that assigns, returns or breaks needs braces: `Dot => { n=n+1 },`. An empty arm is `Dot => ()`. All arms have the same type.
- `let n=match f(x) { Some(v) => v, None => { return 0 } }` works. Inside arithmetic, put the match in parentheses.
- `==` and `!=` compare unions, records and `Bytes`: `s==Dot`, `f(x)!=None`.

## Integers

Integer types are named as in Rust, up to 64 bits. A bare literal takes its type from context, otherwise `usize`, or `i64` if negative. So write `let mut sum:u32=0` before adding `u32` values. Types never mix, not even `u64` with `usize`: `sum+u32(s[i]-48)`. A conversion that does not fit stops the program.

- `+ - *` stop the program on overflow. So does unsigned `0-1`: test `i+1<n`, not `i<n-1`.
- `+? -? *?` return `Result[T,Overflow]`. `+% -% *%` wrap. `+| -| *|` clamp to the limit.
- `/` and `%` round toward zero and stop the program on 0.
- `& | ^ ~ << >>` bind tighter than comparisons. A shift by the width or more stops the program. `!` is for `Bool` only.
- No `a<b<c` and no `u32.max`: write `4294967295`.

## Result and Option

```slop
use std.arithmetic.{Overflow}

type Option[T] = None | Some(T)
type Bad = TooBig(usize) | NoItems

fn cost(count price:u32,row:usize)->Result[u32,Bad] = {
  if count==0 { return Err(NoItems) }
  let total=match count *? price { Ok(n) => n, Err(e) => { return Err(TooBig(row)) } }
  match total +? 5 { Ok(n) => Ok(n), Err(e) => Err(TooBig(row)) }
}

fn twice(count price:u32)->Result[u32,Overflow] = {
  let once=(count *? price)?
  once +? once
}

fn half(n:u32)->Option[u32] = if n%2==0 then Some(n/2) else None
```

- `Result` is built in. Declare `Option` in your own file, as above. `+?` needs `Overflow` imported.
- `f(x)?` works only on a `Result`, in a function that returns a `Result` with the same error type. Otherwise use `match`, as `cost` does.
- `Result[Unit,E]` succeeds with `Ok()`, matches as `Ok => ...` and is called as the bare statement `f(x)?`.
- Annotate a `let` that starts from a bare case: `let mut best:Option[u32]=None`.
- A lambda such as `|i| xs[i]!=0` has one expression as its body. You need them for `all(...)` in proofs.

## Vec

`let mut xs=Vec[u32]()`, `xs.push(v)`, `let last=xs.pop()`, `xs.set(i,v)`, `xs.clear()`, `xs.len`, `xs[i]`. That is all: no literal, `insert`, `sort` or `is_empty`. A bad index or an empty `pop` stops the program.

```slop
// This promises only the length. A full contract would also say that xs is in order.
fn sort(mut xs:Vec[u32])->Unit !{state}
  ensures xs.len==old(xs.len)
= {
  for i in 1..xs.len
    invariant xs.len==old(xs.len) {
    let x=xs[i]
    let mut j=i
    while j>0 && xs[j-1]>x
      invariant j<=i && xs.len==old(xs.len)
      decreases j {
      let y=xs[j-1]
      xs.set(j,y)
      j=j-1
    }
    xs.set(j,x)
  }
}
```

- Ranges need both ends: `xs[1..xs.len]`. `let part=xs[0..2]` blocks writes to `xs` until the block ends. A slice cannot be returned or stored.
- A `Vec`, or a record with one, has one owner. Hand it over with `move`: `move(xs)` as the result, `Ok(move(xs))`, `rows.push(move(row))`, `Bag(move(xs),0)`. A new one needs no `move`: `rows.push(Vec[u32]())`. Except to return it, move it in the block that declared it.
- You cannot assign to an owner, so `xs=ys` and `bag=Bag(...)` fail. Use `xs.clear()` or declare it inside the loop. Change a plain field through a function: `fn add(mut n:usize,by:usize)->Unit = { n=n+by }`, then `add(mut bag.n,1)`.
- Unpack a result with `let mut xs=read(s)?` or `match read(s) { Ok(xs) => ..., Err(e) => ... }`, where `xs` is read-only. `let xs=match ...` cannot produce an owner.
- Nested: `g[r][c]`, `g[r].push(v)`, `g[r].set(c,v)`, `g[r].len`. No `let row=g[r]` or `f(mut g[r])`. Field: `bag.items.push(v)`.

## Bytes and output

`Bytes` is read-only text: `"a\n"` with the escapes `\n \t \r \" \\`. `s.len`, `s[i]` (a `u8`) and `s[lo..hi]` (`Bytes`, free to store and return). Compare bytes with ASCII numbers: `c==10` is a newline, `c>=48 && c<=57` a digit. To index `Bytes` from a field, element or call, name them first: `let s=p.name`, then `s[0]`.

| Built in | Meaning |
| --- | --- |
| `print_num(n)`, `write_num(n)` | Any integer, with or without a newline |
| `print_line(s)`, `print_bytes(s)` | `Bytes`, with or without a newline |
| `write_byte(c)` | One `u8` |
| `parse_num(s)` | `usize`. Stops the program unless `s` is one or more digits |
| `find_byte(s,from,c)` | Index of `c`, or `s.len` if absent. Stops the program if `from>s.len` |
| `contains(s,c)`, `starts_with(s,at,prefix)` | `Bool`: byte `c` is in `s`, `prefix` is at `s[at]` |
| `compare_bytes(a,b)` | 0 less, 1 equal, 2 greater. `<` does not work on `Bytes` |

A `Vec[u8]` is not `Bytes`: write it out byte by byte.

`x |> f(y)` means `f(x,y)`.

## Names already taken

- Never usable: `out old use where move in then prove ghost requires ensures invariant decreases`.
- Not for your functions: imported names, the built-ins above, `mul div rem words strings buffer unpack arg real is_ascii count_byte`.
- Not for types or variants: `Input Buffer Words Strings Pattern Mark Parser`.

## Contracts

```slop
fn add_one(n:u8)->u8 !{}
  requires n<255
  ensures out==n+1
= n+1

// Return the position of the first entry above limit, or the length.
pub fn first_above(in xs:[u32],limit:u32)->usize !{}
  ensures out<=xs.len && all(0,out,|j| xs[j]<=limit)
  ensures out==xs.len || (out<xs.len && xs[out]>limit)
= {
  for i in 0..xs.len
    invariant all(0,i,|j| xs[j]<=limit) {
    if xs[i]>limit { return i }
  }
  xs.len
}
```

`requires` states what a caller has to make true. `ensures` states what the function promises. The clauses stand between the signature and `=`, one per line, and both can repeat. `slop check` proves each body for every permitted input and every call against the callee's `requires`. It runs nothing. A claim without a proof is an error, never a warning.

- In a contract, numbers are mathematical integers. `a+b` never overflows there, and `u32` mixes with `usize`. The body still uses machine integers. Slop proves that each `+ - *`, conversion, index, division and `pop` in it is safe, so none of them can stop a checked program.
- `out` is the result. Write `out.len`, `out[i]` or `out.field` for its parts. `old(x)` is the value of a `mut` parameter before the call.
- A caller knows only what `ensures` says. A private helper can leave it out, but then its callers learn nothing except the result's type.
- A `pub` function has to promise something about its result and about each `mut` parameter. A promise that every result would keep is refused. A type in its signature has to be `pub` as well.
- A clause has to be defined for every result of the right type, even one that the body never returns. So check a length first and in the same clause: `ensures out<xs.len && xs[out]==key`. An earlier `requires` can guard a later one.
- A function's contract can mention its parameters and `out`, but no locals.

### What a contract can say

These forms also work in an invariant and after `prove`.

- Comparisons can chain, as in `lo<=out<hi`. Join conditions with `&&`, `||` and `!`. `p ==> q` means that `q` holds whenever `p` does.
- `if c then a else b` works as in a body. Both sides can be conditions.
- `all(lo,hi,|i| xs[i]!=0)` is true if the condition holds for every `i` with `lo<=i<hi`, so also for an empty range. `i` needs a new name. An `all` can contain another one.
- `!all(lo,hi,|i| xs[i]!=0)` says that some `i` in the range has `xs[i]==0`.
- `u32.max`, `i16.min` and `usize.max` are the limits of a type. `T.max` works for a type parameter.
- `a/b` rounds down, `a%b` is never negative and `b` has to be positive. A body rounds signed numbers toward zero instead. `trunc_div(a,b)` and `trunc_rem(a,b)` describe that.
- `match out { Ok(n) => n==a+b, Err(e) => a+b>u32.max }` has one condition per case and covers each case once.
- `out==Some(n)`, `out==None` and `s=="ok"` compare unions, records and `Bytes` by content.
- `count_byte(s,10)` is the number of bytes in `s:Bytes` that are 10. `contains(s,c)` and `starts_with(s,at,p)` work as in a body.

```slop
use std.arithmetic.{Overflow}

fn charge(price count fee:u32)->Result[u32,Overflow] !{}
  ensures match out {
    Ok(n) => n==price*count+fee,
    Err(e) => price*count+fee>u32.max
  }
= (price *? count)? +? fee

fn accept(src:Bytes,mut at:usize,c:u8)->Bool !{state}
  requires at<=src.len
  ensures out==(old(at)<src.len && src[old(at)]==c)
  ensures at==old(at)+(if out then 1 else 0)
= {
  let found=at<src.len && src[at]==c
  if found { at=at+1 }
  found
}
```

## Loops

```slop
type Batches = {full:usize,spare:usize}

// Pack three items per box.
fn split(n:usize)->Batches !{}
  ensures out.full*3+out.spare==n && out.spare<3
= {
  let mut full=0
  let mut left=n
  while left>=3
    invariant full*3+left==n
    decreases left {
    left=left-3
    full=full+1
  }
  Batches(full,left)
}
```

The checker never unrolls a loop. It looks at one pass that starts in any state that the invariants allow.

- Put `invariant condition` between the loop's head and `{`, before `decreases`. Repeat it for independent facts. A later one can rely on those above it.
- Each invariant has to hold before the first pass, and each pass has to restore it, also where it ends in `continue`.
- Inside the loop and after it, the checker knows about changed variables only what the invariants say. Variables that the loop doesn't change keep all their facts. After the loop it also knows that the condition is false, or what held at a `break`.
- In `for i in 0..n`, `i` is the position that comes next. `all(0,i,|j| ...)` speaks about the positions already visited. The checker knows by itself that `i` stays in the range and equals `n` at the end.
- A `while` measure is proved, too. It has to stay at 0 or above and fall in every pass.
- An invariant can use locals and parameters. `old(n)` is a parameter's value on entry.

## Facts along the way

```slop
fn midpoint(lo hi:u32)->u32 !{}
  requires lo<=hi
  ensures 2*out<=lo+hi<2*out+2
= {
  let half=(hi-lo)/2
  prove lo+half<=hi
  lo+half
}

fn swap(mut a b:u32)->Unit !{state}
  ensures a==old(b) && b==old(a)
= {
  ghost total=a+b
  let saved=a
  a=b
  b=saved
  prove a+b==total
}

// Neighbors in order put any two entries in order.
fn apart(in xs:[u32],i j:usize)->Unit !{}
  requires i<=j && j<xs.len
  requires all(1,xs.len,|k| xs[k-1]<=xs[k])
  ensures xs[i]<=xs[j]
= {
  for k in i..j
    invariant xs[i]<=xs[k] {
    prove xs[k]<=xs[k+1]
  }
}

fn spread(in xs:[u32])->u32 !{}
  requires xs.len>0 && all(1,xs.len,|k| xs[k-1]<=xs[k])
  ensures out==xs[xs.len-1]-xs[0]
= {
  prove apart(xs,0,xs.len-1)
  xs[xs.len-1]-xs[0]
}
```

None of these forms leaves anything in the running program.

- `prove condition` checks a fact at that point. Later steps on the same path can use it. It is no assumption: a claim that can be false stops the check there.
- `ghost total=a+b` remembers a value for later `prove` statements and invariants, even after `a` changes. Its name must be new. Code that runs can't read it.
- A **lemma** is a pure function that returns `Unit` and has an `ensures`. `prove apart(xs,0,n)` checks its `requires` and then adds what it promises for these arguments. If the checker sees the fact without help, `()` is enough as the body. A lemma can take integers, `Bool`, `Bytes` and slices such as `in xs:[u32]`.
- A contract, an invariant or a `prove` can also call your own function if it is pure, isn't generic, returns an integer or a `Bool` and has an `ensures out==...` that defines the result. It takes the same kinds of parameters as a lemma. The checker replaces the call with that equation.
- No proof may rest on itself. A lemma can't `prove` itself, and a function can't appear in its own contract. For an argument step by step, write a loop with an invariant in the lemma's body.

## Slices and vectors in proofs

```slop
fn append(mut xs:Vec[u16],n:u16)->Unit !{alloc,state}
  requires xs.len<100000
  ensures (xs.len==old(xs.len)+1 && xs[old(xs.len)]==n &&
    all(0,old(xs.len),|j| xs[j]==old(xs[j])))
= xs.push(n)

fn countdown(n:u16)->Vec[u16] !{alloc,state}
  ensures out.len==n && all(0,out.len,|j| out[j]==n-j)
= {
  let mut xs=Vec[u16]()
  let mut left=n
  while left>0
    invariant xs.len+left==n && all(0,xs.len,|j| xs[j]==n-j)
    decreases usize(left) {
    append(mut xs,left)
    left=left-1
  }
  move(xs)
}
```

- A parameter `in xs:[u32]` stands for every sequence of any length, including the empty one.
- The checker follows `push`, `set`, `pop` and `clear` exactly. After `xs.push(v)` it knows the new length, the new last entry and that the others are the same. A helper with a `mut` parameter has to promise all of that itself, as `append` does.
- Creating or growing a `Vec` has the effects `alloc` and `state`, and changing one has `state`. List them as in `!{alloc,state}` or leave the row out.
- A vector has to fit in memory, so the checker needs to see a limit on its length before a `push`. The length of an input slice, a small type like `u16` or a `requires` can give one.
- A record can own vectors. A contract reads them as in `out.names.len==out.ages.len`.

## Recursion in proofs

```slop
fn even(n:u8)->Bool !{}
  ensures out==(n%2==0)
  decreases n
= if n==0 then true else odd(n-1)

fn odd(n:u8)->Bool !{}
  ensures out==(n%2==1)
  decreases n
= if n==0 then false else even(n-1)
```

Write `decreases n` as the last line before `=`. The measure must never be negative, and every recursive call has to make it smaller. Then the proof can use the promise of the inner call. At most 512 calls can be active, so a measure that can reach 512 is refused. Use a loop to visit a sequence.

## Bits, rules and output in proofs

```slop
fn clear(flags mask:u32)->u32 !{}
  ensures out==flags & ~mask
  ensures out & mask==0
= flags & ~mask

fn has(flags:u32,bit:u8)->Bool !{}
  requires bit<32
  ensures out==(flags & 1<<bit!=0)
= flags & 1<<bit!=0
```

`& | ^ ~ << >>` also work in contracts, on words of one type. A literal takes its type from the other side, otherwise it is a `usize`. Write `~u8(0)` to choose one. Slop has to see that a shift count is below the width.

```slop
type Status = private {code:u32} where 100<=code<600

fn parse(code:u32)->Result[Status,u32] !{}
  ensures match out {
    Ok(s) => s.code==code,
    Err(raw) => raw==code && (code<100 || code>=600)
  }
= if code>=100 && code<600 then Ok(Status(code)) else Err(code)

fn greet(name:Bytes)->Unit !{io}
  ensures stdout==concat("Hello, ",name,"\n")
= {
  print_bytes("Hello, ")
  print_line(name)
}
```

- A `private` record can only be built in the file that declares it. Its `where` clause is a rule about the fields. Every place that builds one has to show the rule, and every function that receives one can rely on it.
- `stdout` and `stderr` are the bytes that this call has written. A function that prints has to promise something about them. `concat` joins bytes, `byte(c)` is a single one and `decimal(n)` has the digits of a number. In a loop, an invariant such as `stdout==src[0..i]` says what has been printed so far.

## What proofs don't cover

- Slices and vectors of anything but integers, `f64`, lambdas, callbacks and recursive types.
- Most of the standard library. `use std.arithmetic.{Overflow}` works, so `+?` and `?` do as well. Write helpers such as one that copies a vector yourself.
- A generic function is proved for each type that the file uses it with, so it needs at least one use.

An unsupported form is an error even in code that never runs.

## Read a failure

The check stops at the first claim that it can't prove. It names the line, the function and the claim, and often shows an input.

```
count.slop:6:21 count — operation can leave the usize range
count(xs=[0, 0])
  → value=18446744073709551616
Loop at byte 75 admits {"n": 18446744073709551615, "i": 1}
The invariant allows this state. An actual run might never reach it.
```

Here the loop counts in `n` without an invariant about it. So `n` could be anything, and `n+1` could overflow. `invariant n<=i` rules that out.

- `the result can violate the postcondition`: the body is wrong for the input shown, or the invariants say too little about the state after the loop.
- `loop invariant may fail on entry`: it is false before the first pass.
- `an iteration may break the loop invariant`: one pass from a state that all invariants allow ends in a state that this one forbids. The body is wrong, or another invariant is missing.
- `operation can leave the u32 range`: convert to a wider type before calculating, reorder the steps or prove a bound first.
- `index may be outside the slice`: nothing known at this point keeps the index below the length.
- `call may violate append's precondition`: the caller can't show a `requires` of the function that it calls.
- `contract is undefined because ...`: a clause reads past the end or divides by zero for some result. Guard it in the same clause.
- `this contract permits every well-typed output`: the promise says nothing.
- `This failure disappears with the proved helper bodies`: a helper does the right thing, but its `ensures` promises too little.
- `solver could not decide this obligation`: the claim may be true, but the search used up its fixed budget. A narrower precondition or a more explicit case split can help.
