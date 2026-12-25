# Rust with Verus card: verified functions

## Answer and build
The task gives a file with a function, its contract and two gaps, all inside `verus! { ... }`. Reply with one fenced code block that fills them. After the line `=== helpers` come your own `use vstd::...` lines, types, functions and lemmas with new names, or nothing. After the line `=== body` come the statements between the braces of the function, without its signature. The file is checked with `verus --crate-type=lib`, a release from December 2026, then compiled and tested. The contract can't be changed or weakened. `assume`, `admit`, `external_body`, `assume_specification`, `unsafe` and other ways around a proof are refused.

## Input and output
A function gets its input as parameters and returns its result. It prints and reads nothing. A changed argument has the type `&mut Vec<T>`.

## Types and arithmetic
- Code uses the Rust integer types. Contracts, `assert` and other specifications work with `int` and `nat`, which have no size limit, and `+ - *` there give an `int`. Convert with `x as int`. A cast to a small type in a specification, as in `(n + 1) as u8`, says nothing useful if the value doesn't fit.
- Every `+ - *` and index in code must be proved safe. Widen first, as in `a as i64 + b as i64`, or use `checked_add`, `wrapping_add` or `saturating_sub`.
- In code `/` truncates toward zero and `%` takes the sign of the left side. In a specification `/` rounds down and `%` is never negative.
- `v@` is the `Seq` of a vector or slice, with `len()`, `s[i]`, `push`, `update`, `take`, `skip`, `subrange`, `last`, `drop_last` and `+`. An index in a specification is an `int`, so write `v[i as int]` for a `usize` variable.

```rust
struct Size { wide: u32, high: u32 }
enum Lamp { Off, Broken, Level(u8) }

fn area(s: &Size) -> (r: u64)
    ensures r == s.wide * s.high,
{
    assert(s.wide * s.high <= u32::MAX * u32::MAX) by (nonlinear_arith)
        requires s.wide <= u32::MAX, s.high <= u32::MAX;
    s.wide as u64 * s.high as u64
}
fn next(l: Lamp) -> (r: Lamp)
    ensures match l {
        Lamp::Level(n) => r == Lamp::Level(if n < 9 { (n + 1) as u8 } else { n }),
        _ => r == l,
    },
{
    match l {
        Lamp::Level(n) => Lamp::Level(if n < 9 { n + 1 } else { n }),
        _ => l,
    }
}
```

## Control flow
- `if`, `match`, `return`, `break`, `?` and blocks work as in Rust.
- `for i in 0..n` takes `invariant` clauses before its `{` and knows that `0 <= i <= n`. `while` also needs `decreases`. Clauses are separated by commas.
- After a `break` only the plain invariants are known, not the loop condition. Add `ensures` to the loop for what holds after it, or use `invariant_except_break`.
- A recursive function needs `decreases n` after its `ensures`.

## Collections
`Vec` supports `Vec::new()`, `push`, `pop`, `len`, `clone`, `swap`, `v[i]` and `v[i] = x`. Many other library functions have no specification and give the error `is not supported`, for example `to_vec`, `rem_euclid` and `unsigned_abs`. Plain loops over an index are the safest choice.

## Contracts and proofs
- `old(xs)` is a `&mut` argument at entry and `final(xs)` is its value at the end. An `ensures` must use one of them.
- `forall|i: int| 0 <= i < n ==> p(i)` and `exists|i: int| 0 <= i < n && p(i)` need a trigger, a term such as `s[i]` that tells the solver where to use the fact. Mark one with `#[trigger]` if the choice fails. Notes about automatically chosen triggers are not errors. To use an `exists`, take `let k = choose|i: int| ...`.
- A caller knows only the contract of a function, but the whole body of a `spec fn`.
- A loop knows only its own invariants. Repeat the parts of `requires` that the loop needs, and state lengths, contents and what stays the same. `#[verifier::loop_isolation(false)]` on the function lifts this for variables that don't change.
- `spec fn` is for specifications, `proof fn` is a lemma. Call lemmas inside `proof { ... }`. `let ghost g = xs@;` remembers a value.
- `assert(p)` proves a fact and keeps it. `assert(a * c <= b * c) by (nonlinear_arith) requires a <= b, 0 <= c;` is for products and `by (bit_vector)` for bit operations. Neither sees facts from outside, so list them.
- `s =~= t` compares sequences element by element. Assert it when `==` on sequences fails.
- `assert forall|i: int| p(i) implies q(i) by { ... }` proves a claim for all `i`.

```rust
spec fn twice(n: nat) -> nat
    decreases n,
{
    if n == 0 { 1 } else { 2 * twice((n - 1) as nat) }
}
proof fn grows(n: nat)
    ensures twice(n) > n,
    decreases n,
{
    if n > 0 { grows((n - 1) as nat); }
}
fn cool(xs: &mut Vec<i32>, n: usize)
    requires
        n <= old(xs).len(),
        forall|j: int| 0 <= j < n ==> old(xs)[j] > 0,
    ensures
        final(xs).len() == old(xs).len(),
        forall|j: int| 0 <= j < old(xs).len() ==>
            #[trigger] final(xs)[j] == old(xs)[j] - (if j < n { 1int } else { 0 }),
{
    let ghost start = xs@;
    for i in 0..n
        invariant
            n <= start.len(),
            xs.len() == start.len(),
            forall|j: int| 0 <= j < n ==> start[j] > 0,
            forall|j: int| 0 <= j < start.len() ==>
                #[trigger] xs[j] == start[j] - (if j < i { 1int } else { 0 }),
    {
        let x = xs[i];
        xs[i] = x - 1;
    }
}
```

## Common mistakes
- `possible arithmetic underflow/overflow`: add a bound to the invariant, or widen.
- `invariant not satisfied at end of loop body`: the invariant is wrong or too weak, or a fact from `requires` is missing.
- `postcondition not satisfied`: assert the parts one by one before the end to find the missing one.
- ``loop must have a `decreases` clause``: every `while` and `loop` needs one.
- ``expected `int`, found `usize` ``: add `as int`.
- ``expected `,` ``: write `(a as int) < b`, because `<` after a type opens its arguments.
- Code can't call a `spec fn`. Write the calculation again in code.

## Complete example
```rust
pub fn dim(lamps: &[i32], top: i32) -> (out: Vec<i32>)
    ensures
        out.len() == lamps.len(),
        forall|i: int| 0 <= i < out.len() ==>
            #[trigger] out[i] == (if lamps[i] > top { top } else { lamps[i] }),
```

The answer:

```
=== helpers
spec fn capped(n: i32, top: i32) -> i32 {
    if n > top { top } else { n }
}
=== body
let mut v: Vec<i32> = Vec::new();
for i in 0..lamps.len()
    invariant
        v.len() == i,
        forall|j: int| 0 <= j < i ==> #[trigger] v[j] == capped(lamps[j], top),
{
    let x = lamps[i];
    v.push(if x > top { top } else { x });
}
v
```
