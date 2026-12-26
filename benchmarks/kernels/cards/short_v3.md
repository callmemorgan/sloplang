# Slop on one card

Slop looks like Rust but has far fewer forms. Use only forms from this card or the given program. No others exist.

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

`fn area(w h:u32,scale:usize)->usize = usize(w*h)*scale`

Always write the result type (`->Unit` for none) and `=`, even before `{`. Parameters that share a type are separated by spaces.

| Parameter | Use for | Call |
| --- | --- | --- |
| `x:T` | Plain values: numbers, `Bool`, `Bytes`, unions, records without a `Vec`. Copied, read-only | `f(x)` |
| `in xs:[T]` | Reading all or part of a `Vec` of plain elements | `f(xs)`, `f(xs[lo..hi])` |
| `in g:Vec[Vec[T]]`, `in r:R`, `in b:Vec[u8]` | Reading a nested `Vec`, a record with a `Vec` field or a `Vec[u8]` | `f(g)` |
| `mut n:T`, `mut xs:Vec[T]` | Changing the caller's `let mut` variable, `mut` parameter or a field of one | `f(mut n)`, `f(mut p.x)` |
| `mut xs:[T]` | Only `xs.set(i,v)` on all or part of a `Vec` of plain elements | `f(mut xs)`, `f(mut xs[lo..hi])` |

`xs:Vec[T]` and `in n:usize` are errors. Name a new `Vec` before lending it: `let v=make()`, then `f(v)`, never `f(make())`.

`!{}` after a result type forbids printing, creating or changing a `Vec`, building text, `mut` parameters and calls to functions that do any of these. If your edit needs one, delete `!{}` there and in every caller that has it. New functions can leave it out.

More than 512 active recursive calls stop the program.

## Conditions and loops

```slop
fn grade(n:u32)->u32 = {
  let mut bonus:u32=0
  if n>90 { return 9 }
  else if n>80 {
    print_line("good")
    bonus=2
  }
  bonus+(if n%2==0 then 1 else 0)
}
```

- `if c then a else b` gives a value. Each side is one expression without braces. Chain with `else if d then`. Parenthesize it inside arithmetic.
- `if c { }` with optional `else { }` is a statement, never a value. A function with a result must end in a value, even after an `if` or loop whose paths all return.
- `return`, `break`, `continue` and assignments always need braces around them. `return` alone is an error: write `return ()`.
- `for i in lo..hi { }` takes `usize` bounds, computed once. `hi` is excluded and `lo>=hi` runs nothing. There is no step.
- `while c decreases m { }` needs a `usize` measure `m` that is smaller after every pass, including the last one and any pass that ends in `continue`. Only `break` and `return` skip the check. A failed check stops the program, and so does a measure that would go below 0. If a cursor can jump past the end, as in `at=find_byte(s,at,10)+1`, write `while at<s.len decreases s.len-|at {`. `-|` stops at 0.
- When nothing clearly shrinks, as with a work list, count passes. Put `let mut fuel=usize_max()` before `while work.len>0 decreases fuel {` and make `fuel=fuel-1` the first line of the body.
- A function with a `mut` parameter can also return a value: `let c=next(s,mut at)?`. Call it in the loop body. Progress made in the `while` condition does not count.

## Records, unions, match

```slop
type Size = {w:u32,h:u32}
type Shape = Dot | Line | Circle(u32) | Box(Size)

fn weight(s:Shape)->u32 = match s {
  Dot | Line => 1,
  Circle(r) => r*r*3,
  Box(b) => {
    let half=b.w/2
    half*b.h
  }
}
```

- Every field has its own type. Build a record by position with every field: `Size(2,3)`, `Box(Size(2,3))`. After adding a field or variant, update every such call or `match`.
- A variant holds nothing or one plain value. For two values use a record. No `Vec`, no recursion.
- Write `Circle(3)`, never `Shape::Circle(3)`. No other variant or record may share its name, imported ones included, so `type Shape = Size(Size)` fails.
- `match` takes a union, `Option` or `Result`. Use `if` for numbers, `Bool` and `Bytes`.
- Patterns are `Name`, `Name()` or `Name(x)`. No literals, guards or nested patterns: `Some(Dot)` would just bind a new name `Dot`. Match again inside the arm.
- Cover each variant once. Only variants without a payload can share an arm. A payload is read-only.
- Commas separate arms, also after `}`. An arm that assigns, returns or breaks needs braces: `Dot => { n=n+1 },`. An empty arm is `Dot => ()`. All arms have the same type.
- `let n=match f(x) { Some(v) => v, None => { return 0 } }` works. Inside arithmetic, put the match in parentheses.
- `==` and `!=` compare unions, `Bytes` and records without a `Vec`: `s==Dot`, `f(x)!=None`.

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
use std.option.{Option}
use std.result.{map_error}

type Bad = TooBig(usize) | NoItems

fn cost(count price:u32,row:usize)->Result[u32,Bad] = {
  if count==0 { return Err(NoItems) }
  let total=map_error(count *? price,|e| TooBig(row))?
  map_error(total +? 5,|e| TooBig(row))
}
fn half(n:u32)->Option[u32] = if n%2==0 then Some(n/2) else None
```

- `Result` is built in. `Option` needs its import, even just to match `Some`. `+?` needs `Overflow` imported.
- `f(x)?` works only on a `Result`, in a function that returns a `Result` with the same error type. Convert with `map_error` first. That needs a plain success value. For `Unit` or a `Vec`, use `match`: `match f(x) { Ok => (), Err(e) => { return Err(Wrapped(e)) } }`.
- `Result[Unit,E]` succeeds with `Ok()`, matches as `Ok => ...` or `Ok() => ...` and is called as the bare statement `f(x)?`.
- Annotate a `let` that starts from a bare case: `let mut best:Option[u32]=None`.
- Lambdas are only arguments, with one expression as the body: `|x| x+1`, `|a b| a+b` with no comma. They can read a plain `let` or parameter, but no `Vec`, slice or record with a `Vec`, and nothing declared `mut`. Copy what you need first: `let at=row`, `let n=xs.len`. Write `|e| Wrapped(e)`, not just `Wrapped`.

## Vec

`let mut xs=Vec[u32]()`, `xs.push(v)`, `let last=xs.pop()`, `xs.set(i,v)`, `xs.clear()`, `xs.len`, `xs[i]`. That is all: no literal, `insert`, `sort` or `is_empty`. A bad index or an empty `pop` stops the program.

```slop
fn sort(mut xs:Vec[u32])->Unit = {
  for i in 1..xs.len {
    let x=xs[i]
    let mut j=i
    while j>0 && xs[j-1]>x decreases j {
      let y=xs[j-1]
      xs.set(j,y)
      j=j-1
    }
    xs.set(j,x)
  }
}
```

- Ranges need both ends: `xs[1..xs.len]`. `let part=xs[0..2]` blocks writes to `xs` until the last use of `part`. If a loop uses a `part` from outside it, the whole loop can't write to `xs`. A slice cannot be returned or stored.
- A `Vec`, or a record with one, has one owner. Hand it over with `move`: `move(xs)` as the result, `Ok(move(xs))`, `rows.push(move(row))`, `Bag(move(xs),0)`. A new one needs no `move`: `rows.push(Vec[u32]())`. Except to return it, move it in the block that declared it. `if c then move(xs) else ...` fails: write `if c { return move(xs) }`.
- You cannot assign to an owner, so `xs=ys` and `bag=Bag(...)` fail. Use `xs.clear()` or declare it inside the loop. Change a plain field through a function: `fn add(mut n:usize,by:usize)->Unit = { n=n+by }`, then `add(mut bag.n,1)`.
- Unpack a result with `let mut xs=read(s)?` or `match read(s) { Ok(xs) => ..., Err(e) => ... }`, where `xs` is read-only. `let xs=match ...` cannot produce an owner.
- Nested: `g[r][c]`, `g[r].push(v)`, `g[r].set(c,v)`, `g[r].len`. No `let row=g[r]` or `f(mut g[r])`. Field: `bag.items.push(v)`.

## Bytes and output

`Bytes` is read-only text: `"a\n"` with the escapes `\n \t \r \" \\`. `s.len`, `s[i]` (a `u8`) and `s[lo..hi]` (`Bytes`, free to store and return). Compare bytes with ASCII numbers: `c==10` is a newline, `c>=48 && c<=57` a digit. To index `Bytes` from a field, element or call, name them first: `let s=p.name`, then `s[0]`.

`fn main(in src:[u8])->usize` gets all of stdin as `Bytes` and returns the exit status. A stopped program exits with 2.

| Built in | Meaning |
| --- | --- |
| `print_num(n)`, `write_num(n)` | Any integer, with or without a newline |
| `print_line(s)`, `print_bytes(s)` | `Bytes`, with or without a newline |
| `write_byte(c)` | One `u8` |
| `parse_num(s)` | `usize`. Stops the program unless `s` is one or more digits |
| `find_byte(s,from,c)` | Index of `c`, or `s.len` if absent. Stops the program if `from>s.len` |
| `contains(s,c)`, `starts_with(s,at,prefix)` | `Bool`: byte `c` is in `s`, `prefix` is at `s[at]` |
| `compare_bytes(a,b)` | 0 less, 1 equal, 2 greater. `<` does not work on `Bytes` |

A `Vec[u8]` is not `Bytes`: write it out byte by byte. To build `Bytes`, start with `let mut text=byte_vec()`. Add with `vec_extend(mut text,"no. ")`, `vec_push(mut text,33)` for one byte and `vec_extend(mut text,number_text(n))` for a `usize`. Then read `vec_bytes(text)`. A helper takes it as `mut text:ByteVec`.

`x |> f(y)` means `f(x,y)`. With `use std.vec.{get,last,copy}`, `get(xs,i)` and `last(xs)` return an `Option` and `copy(xs)` a new `Vec`. With `use std.option.{unwrap_or}`, write `unwrap_or(o,0)`.

## Names already taken

- Keywords include `use where move in then prove ghost requires ensures invariant decreases`.
- Built-in types and parallel functions keep their names, including `Bytes Unit Vec ByteVec ByteView sum_files walk_files probe_files run_copies`.
- You can reuse names like `old` and `out` in ordinary code and define your own functions with names like `contains`. Your definition then applies to the whole file.
