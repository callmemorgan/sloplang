# Sloplang 0.1 · generation card

Emit ASCII. If asked for a body, return just the expression after `=`. Never change the signature or contract in a body repair. Ask for a missing callee contract before guessing what it does.

## Native compiler

Give named functions signatures, such as `fn add(x y:usize)->usize = x+y`. Put `=` before every body, including a block. Blocks use braces, one statement per line, no semicolons, and a final expression for the result. Bind and update variables with `let n = 0`, `let mut n = 0` and `n = n+1`.

The built-in types are `Bool`, `usize`, `u8`, `Bytes` and `Unit`. Quoted UTF-8 is `Bytes`. `s.len` counts bytes and `s[i]` yields `u8`. Use `contains(Bytes,u8)->Bool` for membership, `starts_with(Bytes,usize,Bytes)->Bool` for a prefix at a byte offset and `widen(u8)->usize`. Unsigned `usize` arithmetic (`+ - * / %`) is checked at runtime.

Use `fn main()->Unit` to leave stdin alone or `fn main(in src:[u8])->Unit = print_bytes(src)` to read through EOF and echo the raw bytes. Either form may return `usize` for an exit status. The default input limit is 16 MiB. `print_bytes` adds no newline. `print_line` and `print_num` each add one. `utf8_error(src)` returns the first invalid byte offset or `src.len` on success. `report_error("bad input",offset)` writes to stderr and leaves the exit status to the program.

Write `if p then a else b`, or `if p then { ... } else ()` for a conditional statement. Both `&&` and `||` short-circuit. A `for i in lo..hi { ... }` loop excludes `hi` and skips reversed bounds. If both functions declare `self` first, a call one argument short inserts it first. `contains` and `starts_with` opt in.

```slop
fn square(n:usize)->usize = {
  n*n
}
fn main()->Unit = print_num(square(7))
```

Declare a tagged union with `type Reply = Ok(usize) | Failed(Bytes) | Pending`. Each variant holds one `usize`, `u8`, `Bool` or `Bytes` value, or no payload. Construct an empty case with `Pending` or `Pending()`.

```slop
fn score(r:Reply)->usize = match r {
  Ok(n) => n,
  Failed(message) => message.len,
  Pending => 0
}
```

Use `match` as a statement or as the final result of a function or arm. Cover each variant exactly once. Payload names are immutable and scoped to their arm.

This subset has no `return` keyword or proof contracts.

## Scalar lab and full design

```slop
fn mid(lo hi:u32)->u32
  requires lo <= hi
  ensures out == (lo+hi)/2
= lo+(hi-lo)/2

fn transfer(mut src dst:u32,n:u32)->Unit
  requires n <= src && dst+n <= u32.max
  ensures src == old(src)-n && dst == old(dst)+n
= {
  src = src-n
  dst = dst+n
}
```

- Give every named function a full signature. Group adjacent names of the same mode and type. A plain parameter takes ownership. `in` reads, `mut` writes exclusively. Call as `transfer(mut a,mut b,5)`. Never return or store a loan.
- Contracts use mathematical integers. `out` denotes the result. `old(x)` denotes entry state. Prove all intermediate results fit and every index is in bounds. Start from the failing input, then fix the whole domain.
- Use `if p then a else b`. Only the taken arm executes. A block returns its final expression, or `()` after a statement. Use one statement per line.
- In the full design, prefer `Option[T]`, `Result[T,E]`, exhaustive `match` and `?` for early errors. `a +? b` returns a result. `+%` wraps and `+|` saturates. Effects such as `!{io,alloc}` must be declared. An empty row is omitted.

```slop
fn sum_even(in xs:[u32])->Result[u32,Overflow]
= xs |> filter(|x| x%2 == 0)
     |> try_fold(0,|acc x| acc +? x)
```

A borrowed pipeline must finish in the same expression. Never bind the result of `filter` to a local. If a direct operation cannot be proved safe, compilation fails. Use a fallible operation and handle its result.

The scalar lab accepts the first two examples only. Check the supplied target profile before using other features.
