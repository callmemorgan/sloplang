# Sloplang 0.1 · generation card

Emit ASCII. If asked for a body, return just the expression after `=`. Never change the signature or contract in a body repair. Ask for a missing callee contract before guessing what it does.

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
