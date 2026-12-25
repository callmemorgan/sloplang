# Slop card: reading

## Input and output
- `fn main()->Unit = ...` reads nothing. `fn main(in src:[u8])->Unit = ...` gets all of stdin in `src`. With `usize` instead of `Unit` the result is the exit status.
- `argc()` counts the arguments without the program name. `arg(0)` is the first one.
- `print_line(s)` writes a string and a newline, `print_num(n)` any integer and a newline. `print_bytes(s)` and `write_num(n)` add no newline. `write_byte(32)` writes one byte. `err_line(s)` writes to stderr.

## Types and arithmetic
- Integers are `u8 u16 u32 u64 usize i8 i16 i32 i64 isize`. A literal is `usize` unless the context sets a type, so write `let mut total:i64=0`. Both operands need the same type. `i64(n)` converts and stops the program if the value doesn't fit.
- `+ - *` stop the program with status 2 on overflow, also when a `usize` drops below zero. So does an index out of range. `+% -% *%` wrap, `+| -| *|` clamp and `+? -? *?` give a `Result[T,Overflow]` (`use std.arithmetic.{Overflow}`). `/` truncates toward zero and `%` takes the sign of the left side.
- `& | ^ ~ << >>` bind tighter than comparisons. `Bool` has `&& || !`.
- `f64` has literals like `1.5`. `real(n)` converts a `usize`. `real_text(x)` and `real_format(x,"f",2)` give strings.
- `Bytes` is an immutable byte string with `s.len`, `s[i]` (a `u8`) and `s[lo..hi]`. Escapes are `\n \t \r \" \\`. A character is its number, 97 for `a`.
- `==` compares numbers, `Bytes`, records and unions by value. `<` is for numbers only.

```slop
type Size = {wide:i64,high:i64}
type Lamp = Off | Broken | Level(u8)
fn grow(s:Size)->Size = Size(s.wide+1,s.high)
fn glow(l:Lamp)->u8 = match l {
  Off | Broken => 0,
  Level(n) => n
}
```

A union case holds one value or none. A type can't contain itself.

## Control flow
- Each function has parameters such as `a b:usize`, a result type and `=` before the body. An effect list such as `!{io}` after the result type is optional. A block has one statement per line, no semicolons, and its last expression is the result.
- `let x=1` is fixed. `let mut x=1` allows `x=x+1`. Declaring a visible name again is an error.
- `if p then a else b` is a value with one expression on each side. `if p { ... } else if q { ... } else { ... }` is a statement without a value.
- `for i in lo..hi { ... }` counts `usize` values and stops before `hi`. `while p decreases m { ... }` needs a `usize` measure, and the program stops unless it shrinks on every pass. Both allow `break` and `continue`. Leave a `Unit` function early with `return ()`.
- `match` lists every case. Commas stand only between arms. There is no `_`. An arm with statements needs braces.
- `Ok(x)` and `Err(e)` build a `Result[T,E]`. A `?` after a result unwraps `Ok` or returns the `Err`.
- A function can change a caller's variable through a parameter `mut n:usize`, called as `f(mut n)`.
- Recursion stops the program beyond 511 nested calls.

## Collections
- `Vec[T]()` is an empty vector with `v.push(x)`, `v.pop()`, `v.set(i,x)`, `v[i]` and `v.len`. Lend it as `in xs:[T]` or `mut xs:Vec[T]`, return it with `move(v)`. Nested ones use `g[r][c]`, `g[r].set(c,x)` and `g.push(move(row))`. There is no sort function.
- `find_byte(s,from,c)`, `find_bytes(s,from,t)` and `skip_range(s,from,48,57)`, which skips digits, return a position or `s.len`. `starts_with(s,at,t)` tests a prefix. `compare_bytes(a,b)` returns 0, 1 or 2 for less, equal or greater. `parse_num(s)` reads digits and stops the program on anything else.
- A `Map` keeps its keys sorted and has no removal. For `usize` keys import `put_by`, `lookup_by` and `by_usize`, and pass `by_usize` as the last argument.

```slop
use std.map.{Map,empty,put,lookup,size,entry_at}
use std.option.{Option,unwrap_or}

fn odds(n:usize)->Vec[i64] = {
  let mut v=Vec[i64]()
  for i in 0..n { v.push(i64(2*i+1)) }
  move(v)
}
fn total(in xs:[i64])->i64 = {
  let mut t:i64=0
  for i in 0..xs.len { t=t+xs[i] }
  t
}
fn label(n:usize)->Bytes = {
  let mut b=byte_vec()
  vec_extend(mut b,"no. ")
  vec_extend(mut b,number_text(n))
  vec_bytes(b)
}
fn show(in m:Map[Bytes,usize])->Unit = {
  for i in 0..size(m) {
    match entry_at(m,i) {
      Some(e) => print_num(e.value),
      None => ()
    }
  }
}
fn main()->Unit = {
  let v=odds(4)
  print_num(total(v[1..v.len]))
  let mut m=empty[Bytes,usize]()
  let n=unwrap_or(lookup(m,"oak"),0)
  put(mut m,"oak",n+1)
  show(m)
}
```
