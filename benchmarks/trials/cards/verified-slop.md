# Slop card: verified functions

## Answer and build
The task gives a file with a function, its contract and two gaps. Reply with one fenced code block that fills them. After the line `=== helpers` come your own `use std...` lines, types, functions and lemmas with new names, or nothing. After the line `=== body` come the statements between the braces of the function, without its signature. The file is checked with `slop check --library NAME`, then compiled and tested. The contract can't be changed or weakened. There is no way to assume a fact.

## Input and output
A function gets its input as parameters and returns its result. It prints and reads nothing. The effect list after the result type says what it may do. `!{}` allows no effects, `alloc,state` is needed for vectors and `state` for changing a `mut` parameter. Copy it to helpers that need the same.

## Types and arithmetic
- Integers are `u8 u16 u32 u64 usize i8 i16 i32 i64 isize`. A literal is `usize` unless the context sets a type, so write `let mut t:i64=0`. Both operands need the same type. `i64(n)` converts.
- Every `+ - *`, conversion, division and index in code must be proved safe. Widen first, as in `i64(a)+i64(b)`, or test first. `+% -% *%` wrap, `+| -| *|` clamp and `+? -? *?` give a `Result[T,Overflow]` (`use std.arithmetic.{Overflow}`).
- In code `/` truncates toward zero and `%` takes the sign of the left side. In a contract `/` rounds down, `%` is never negative and numbers have no size limit. `trunc_div(a,b)` and `trunc_rem(a,b)` are the contract forms of the code operators. `i32.max` and `i32.min` exist only in contracts.
- `& | ^ ~ << >>` work on integers and bind tighter than comparisons. `Bool` has `&& || !`.
- `Bytes` is an immutable string with `s.len`, `s[i]` (a `u8`) and `s[lo..hi]`. A character is its number, 97 for `a`.

```slop
type Size = {wide:u32,high:u32}
type Lamp = Off | Broken | Level(u8)

fn area(s:Size)->u64 !{}
  ensures out==s.wide*s.high
= u64(s.wide)*u64(s.high)
fn next(l:Lamp)->Lamp !{}
  ensures match l { Off | Broken => out==l, Level(n) => out==Level(if n<9 then n+1 else n) }
= match l {
  Off | Broken => l,
  Level(n) => Level(if n<9 then n+1 else n)
}
```

A record is built with `Size(3,4)` and replaced as a whole. A union case holds one value or none.

## Control flow
- A block has one statement per line and no semicolons. Its last expression is the result.
- `let x=1` is fixed. `let mut x=1` allows `x=x+1`. A name can't be declared again while it is in scope.
- `if p then a else b` is a value with one expression on each side. `if p { ... } else { ... }` is a statement without a value.
- `for i in lo..hi` counts `usize` values and stops before `hi`. `while p invariant q decreases m` needs a `usize` measure that shrinks on every pass. Clauses go in this order before `{`. `break` and `continue` work. After a loop its invariant holds, and either the condition is false or the facts at a `break` do.
- `match` lists every case, with commas only between arms and no `_`. `Ok(x)` and `Err(e)` build a `Result[T,E]`. A `?` after an expression unwraps `Ok` or returns the `Err`.
- `return x` leaves early. Use `return ()` when the result is `Unit`.
- A recursive function needs `decreases n` before its `=`, and a proof that `n` starts below 512. Prefer loops.

## Collections
`Vec[T]()` is an empty vector with `v.push(x)`, `v.pop()`, `v.set(i,x)`, `v[i]` and `v.len`. Its elements must be integers, not `Bool`, records or vectors. Lend it as `in xs:[T]` or `mut xs:Vec[T]`, called as `f(mut v)`. Return it with `move(v)`. Build `Bytes` with `let mut b=byte_vec()`, `vec_push(mut b,65)` and `vec_bytes(b)`.

## Contracts and proofs
- `out` is the result, `old(xs[j])` a value at function entry. Such a `j` can come from an `all`, not from a local. `all(lo,hi,|i| p)` holds for every `i` with `lo<=i<hi`. For "some" write `!all(lo,hi,|i| !p)`. `==>` means implies. Contracts allow chains such as `0<=i<n`. Code doesn't.
- A caller knows only the contract of a helper. Give each helper an `ensures`.
- A loop forgets every variable that it changes, except for what its `invariant` clauses say. State the length and the contents of a vector that grows, and what stays the same in one that is changed. The bounds of a `for` index are known.
- A contract must make sense for every value. Put `xs.len==old(xs.len) &&` before a read of `xs[j]` in the same `ensures`.
- `prove p` checks a fact and keeps it for the lines below. `ghost g=x` remembers a value for proofs.
- A lemma is a `Unit` function whose body proves its `ensures`. Apply it with `prove name(args)`. Its body can use a loop, or call itself as a statement for induction.
- A helper can appear in a contract, invariant or `prove` if it has `ensures out==...` and isn't recursive.

```slop
fn order(a b c:u32)->Unit !{}
  requires a<=b
  ensures a*c<=b*c
= ()
fn cool(mut xs:Vec[i32],n:usize)->Unit !{state}
  requires n<=xs.len && all(0,n,|j| xs[j]>0)
  ensures xs.len==old(xs.len) && all(0,xs.len,|j| xs[j]==(if j<n then old(xs[j])-1 else old(xs[j])))
= {
  for i in 0..n
    invariant xs.len==old(xs.len)
    invariant all(0,xs.len,|j| xs[j]==(if j<i then old(xs[j])-1 else old(xs[j]))) {
    let x=xs[i]
    xs.set(i,x-1)
  }
}
fn fits(a b c:u32)->Bool !{}
  requires a<=b && b*c<=1000
  ensures out
= {
  prove order(a,b,c)
  a*c<=1000
}
```

## Common mistakes
- `an iteration may break the loop invariant`: the invariant is wrong or too weak. The report shows a state that it allows.
- `operation can leave the i32 range`: add a bound to the invariant, or widen.
- `the vector may exceed the target allocation limit`: the invariant lacks the length, such as `v.len==i`.
- `contract is undefined because the index may be outside the slice`: guard the read with `&&` in the same clause.
- `type mismatch`: integer types are mixed. A measure needs `usize(k)`.
- `fields and slices are read-only`: write `v.set(i,x)`.
- `overlapping access to a mutable argument`: bind `v[i]` to a name before `v.set(i,x)`.
- `solver could not decide this obligation`: split the claim with `prove` steps or a lemma.
- `out`, `old`, `in`, `use`, `where` and `type` can't be names. A line can't start with `+` or `&&`. There is no `+=`.

## Complete example
```slop
pub fn dim(in lamps:[i32],top:i32)->Vec[i32] !{alloc,state}
  ensures out.len==lamps.len && all(0,out.len,|i| out[i]==(if lamps[i]>top then top else lamps[i]))
```

The answer:

```
=== helpers
fn capped(n top:i32)->i32 !{}
  ensures out==(if n>top then top else n)
= if n>top then top else n
=== body
let mut v=Vec[i32]()
for i in 0..lamps.len
  invariant v.len==i
  invariant all(0,i,|j| v[j]==capped(lamps[j],top)) {
  v.push(capped(lamps[i],top))
}
move(v)
```
