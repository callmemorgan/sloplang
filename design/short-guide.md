# Slop in one document

Slop looks like Rust but has far fewer forms. Use only those you find here or in the program you're changing. A function can carry a contract, and `slop check` proves that its body keeps it for every input. The second half is about [proofs](#contracts).

| Command | What it does |
| --- | --- |
| `slop check app.slop` | Proves every function in a program. Nothing runs |
| `slop check --library area shapes.slop` | The same for a file without `main`. Name one of its `pub` functions |
| `slop run --no-verify app.slop -- ARG...` | Runs a program without proofs. Types, ownership and effects are still checked |
| `slop wasm grid.slop --library clear --export step` | Proves and builds a [WebAssembly library](#webassembly-libraries) |
| `slop build app.slop -o app` | Proves and builds a program. `--no-verify` works here, too |
| `slop fuzz shapes.slop area --runs 100` | Tests contracts on generated inputs, even where proofs don't reach |
| `slop holes app.slop` | Shows the type and the names that fit where you wrote `_` for an unfinished expression |
| `slop focus area next_line` | Prints functions or types from your files or the standard library, with the types, signatures and contracts that they use |
| `slop fmt app.slop` | Formats a file |
| `slop changes HEAD --strict` | Compares your work with a commit. Refuses a weaker promise or a new effect |

## Habits that fail

| Habit | Slop |
| --- | --- |
| `let x = if c { 1 } else { 2 };` | `let x=if c then 1 else 2` |
| `xs[i] = v`, `p.x = v` | `xs.set(i,v)`, `p=P(v,p.y)` |
| `xs[i].x = v` | `let p=xs[i]`, next line `xs.set(i,P(v,p.y))` |
| `xs.set(i,xs[i]+1)`, `xs.set(xs.len-1,v)` on a vector, `f(mut xs,xs.len)` | Read first with `let v=xs[i]`, then call `xs.set(i,v+1)`. Only a writable slice can read its own length in `set`, as in `xs.set(xs.len-1,v)`. |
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
- No comma after the last field, argument, import or match arm.
- To continue a line, end it with the operator, as in `a &&`. Only `then`, `else` and a `|` between variants may start a line. Inside `( )` lines break freely.
- Put `use` lines first, then types and functions in any order. `use geo.shapes.{Size,area}` imports `pub` names from `geo/shapes.slop` in the program's folder or `--root DIR`. A union brings its variants. A library in a subfolder needs `--root .` to import other files.

## Functions

`fn area(w h:u32)->u64 = u64(w)*u64(h)`

Always write the result type (`->Unit` for none) and `=`, even before `{`. Parameters that share a type are separated by spaces.

| Parameter | Use for | Call |
| --- | --- | --- |
| `x:T` | Plain values: numbers, `Bool`, `Bytes`, unions, records without a `Vec`. Copied, read-only | `f(x)` |
| `in xs:[T]` | Reading all or part of a `Vec` of plain elements | `f(xs)`, `f(xs[lo..hi])` |
| `in g:Vec[Vec[T]]`, `in r:R`, `in b:Vec[u8]` | Reading a nested `Vec`, a record with a `Vec` field or a `Vec[u8]` | `f(g)` |
| `mut n:T`, `mut xs:Vec[T]` | Changing the caller's `let mut` variable, `mut` parameter or a field of one | `f(mut n)`, `f(mut p.x)` |
| `mut xs:[T]` | Replacing entries in all or part of a `Vec` of plain elements with `xs.set(i,v)`. The length stays | `f(mut xs)`, `f(mut xs[lo..hi])` |

`xs:Vec[T]` and `in n:usize` are errors. Name a new `Vec` before lending it: `let v=make()`, then `f(v)`, never `f(make())`.

A row such as `!{alloc,state}` after the result type names a function's effects, including those of the functions that it calls. Creating or growing a `Vec` or building text has `alloc` and `state`. Changing a `Vec` or a `mut` parameter has `state`, printing has `io` and a `main` with `src` has `alloc`. `!{}` means none. After `missing effect`, delete the row there and in every caller that has one. New functions can leave it out. A row that names too much can fail the check.

More than 512 active recursive calls stop the program, so visit a sequence in a loop.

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

- `if c then a else b` gives a value. Each side is one expression without braces. Chain with `else if d then`. Parenthesize it next to any operator, including `==` and `&&`.
- `if c { }` with optional `else { }` is a statement, never a value. A function with a result must end in a value, even after an `if` or loop whose paths all return.
- `return`, `break`, `continue` and assignments always need braces around them. Write `return ()`, never `return` alone.
- `for i in lo..hi { }` takes `usize` bounds, computed once. `hi` is excluded and `lo>=hi` runs nothing. There is no step.
- `while c decreases m { }` needs a `usize` measure `m` that is smaller after every pass, including the last one. Only `break` and `return` skip the check. If a cursor can jump past the end, write `while at<s.len decreases s.len-|at {`.
- When nothing shrinks in every pass, as with a work list or input in chunks, write `for pass in 0..usize_max() {` and `break` when you're done.
- A function with a `mut` parameter can also return a value: `let c=next(s,mut at)?`. Call it in the loop body, because progress in the condition doesn't count.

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

- Every field has its own type. Build a record by position with every field: `Size(2,3)`, `Box(Size(2,3))`.
- A variant holds nothing or one plain value, so use a record for two. No type can contain itself, not even in a `Vec`.
- Write `Circle(3)`, never `Shape::Circle(3)`. No other variant, type or function may share its name, imported ones included, so `type Shape = Size(Size)` fails.
- `match` takes a union, `Option` or `Result`. Use `if` for numbers, `Bool` and `Bytes`.
- Patterns are `Dot` or `Circle(r)`. Slop rejects literals, guards and nested patterns like `Some(Dot)`. Give the payload a fresh name and match on it again inside the arm.
- Cover each variant once. Only variants without a payload can share an arm. A payload is read-only.
- Commas separate arms, even after `}`. An arm that assigns, returns or breaks needs braces: `Dot => { n=n+1 },`. An empty arm is `Line => ()`. All arms have the same type.
- `let n=match f(x) { Some(v) => v, None => { return 0 } }` works. Next to an operator, put the match in parentheses.
- `==` and `!=` compare unions, `Bytes` and records without a `Vec`: `s==Dot`, `f(x)!=None`.

## Integers

Integer types are named as in Rust, up to 64 bits. A bare literal takes its type from context, otherwise `usize`, or `i64` if negative. So write `let mut sum:u32=0` before adding `u32` values. Types never mix, not even `u64` with `usize`: `sum+u32(s[i]-48)`. A conversion that does not fit stops the program.

- `+ - *` stop the program on overflow. So does unsigned `0-1`: test `i+1<n`, not `i<n-1`.
- `+? -? *?` return `Result[T,Overflow]`. `+% -% *%` wrap. `+| -| *|` clamp to the limit.
- `/` and `%` round toward zero and stop the program on 0.
- `& | ^ ~ << >>` bind tighter than comparisons. A shift by the width or more stops the program. `!` is for `Bool` only.
- A body has no `a<b<c` and no `u32.max`: write `4294967295`.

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

fn half(n:u32)->Option[u32] = if n%2==0 then Some(n/2) else None
```

- `Result` is built in. Declare `Option` once, as above, and import it in your other files. `+?` needs `Overflow` imported.
- `f(x)?` works only on a `Result`, in a function that returns a `Result` with the same error type, so never in `main`. Otherwise use `match`, as `cost` does.
- `Result[Unit,E]` succeeds with `Ok()`, matches as `Ok => ...` or `Ok() => ...` and is called as the bare statement `f(x)?`.
- Annotate a `let` that starts from a bare case: `let mut best:Option[u32]=None`.

## Vec

`let mut xs=Vec[u32]()`, `xs.push(v)`, `let last=xs.pop()`, `xs.set(i,v)`, `xs.clear()`, `xs.len`, `xs[i]`. That is all: no literal, `insert`, `sort` or `is_empty`. A bad index or an empty `pop` stops the program.

```slop
// This promises only the length, not the order or the values.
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

- Ranges need both ends: `xs[1..xs.len]`. `let part=xs[0..2]` blocks writes to `xs` until the last use of `part`. A loop that uses a `part` from outside can't write to `xs` at all. A slice cannot be returned or stored.
- A `Vec`, or a record with one, has one owner. Hand it over with `move`: `move(xs)` as the result, `Ok(move(xs))`, `rows.push(move(row))`, `Bag(move(xs),0)`. A new one needs no `move`: `rows.push(Vec[u32]())`. Except to return it, move it in the block that declared it. `if c then move(xs) else ...` fails: write `if c { return move(xs) }`.
- You cannot assign to an owner, so `xs=ys` and `bag=Bag(...)` fail. Use `xs.clear()` or declare it inside the loop. Change a plain field through a function: `fn add(mut n:usize,by:usize)->Unit = { n=n+by }`, then `add(mut bag.n,1)`.
- Unpack a result with `let mut xs=read(s)?` or `match read(s) { Ok(xs) => ..., Err(e) => ... }`, where `xs` is read-only. `let xs=match ...` cannot produce an owner.
- Nested: `g[r][c]`, `g[r].push(v)`, `g[r].set(c,v)`, `g[r].len`. No `let row=g[r]` or `f(mut g[r])`. Field: `bag.items.push(v)`.

## Bytes and output

`Bytes` is read-only text: `"a\n"` with the escapes `\n \t \r \" \\`. `s.len`, `s[i]` (a `u8`) and `s[lo..hi]` (`Bytes`, free to store and return). Compare bytes with ASCII numbers: `c==10` is a newline, `c>=48 && c<=57` a digit. To index `Bytes` from a field, element or call, name it first: `let s=p.name`, then `s[0]`.

| Built in | Meaning |
| --- | --- |
| `print_num(n)`, `write_num(n)` | Any integer, with or without a newline |
| `print_line(s)`, `print_bytes(s)` | `Bytes`, with or without a newline. `err_line(s)` and `err_bytes(s)` write to stderr |
| `write_byte(c)` | One `u8` |
| `parse_num(s)` | `usize`. Stops the program unless `s` is one or more digits |
| `find_byte(s,from,c)`, `find_bytes(s,from,word)`, `find_non_ascii(s,from)` | First index from `from` on, or `s.len` if absent. Much faster than a loop. Stops the program if `from>s.len` |
| `contains(s,c)`, `starts_with(s,at,prefix)` | `Bool`: byte `c` is in `s`, `prefix` is at `s[at]` |
| `compare_bytes(a,b)` | 0 less, 1 equal, 2 greater. `<` does not work on `Bytes` |

A `Vec[u8]` is not `Bytes`: write it out byte by byte. To build text, start with `let mut t=byte_vec()`, add `vec_extend(mut t,s)` or `vec_push(mut t,c)` and end with `vec_bytes(t)`. This `ByteVec` also has `vec_len(t)` and `vec_clear(mut t)`. A contract or invariant reads `t.len` and `t[i]`. `number_text(n)` turns a `usize` into `Bytes`.

```slop
use std.lines.{next_line}

// Print the length of each line without its \n or \r\n.
fn main(in src:[u8])->Unit
  ensures src.len>0 ==> stdout.len>1
= {
  let mut rest=src
  while rest.len>0
    invariant rest==src || stdout.len>1
    decreases rest.len {
    print_num(next_line(mut rest).len)
  }
}
```

- `main(in src:[u8])` reads all of standard input as `Bytes`, up to 16 MiB. For more, write `fn main()->Unit` and call `stdin_chunk(65536)` in a `for` loop until it returns empty `Bytes`. A `main` that returns `usize` sets the exit status.
- `argc()` counts the arguments, and `arg(0)` is the first one.
- After `use std.parse.{parse_nums}`, `parse_nums[u64](s)` returns the numbers in a text as a `Vec` and stops the program at a bad word. `try_parse_nums` returns a `Result`, and so does `try_parse_num[i32](arg(0))` for one number.

## Names already taken

- Other keywords are `use where move in then prove ghost requires ensures invariant decreases`.
- Reserved types and parallel functions include `Bytes Unit Vec ByteVec ByteView sum_files walk_files probe_files run_copies`. A message such as `Bytes is a built-in type` suggests another name.
- You can reuse the names of other built-ins, such as `contains`. Your definition applies across the whole file.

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

`requires` states what a caller has to make true, `ensures` what the function promises. The clauses go before `=`, one per line, and both can repeat. `slop check` proves each body for every permitted input and each call against the callee's `requires`. The running program doesn't check contracts, so a caller without a proof has to check a `requires` itself.

- Numbers in a contract are mathematical integers. `a+b` never overflows there, and `u32` mixes with `usize`. Operators such as `+%` and `-|` work only in a body, so write `(a+b)%256` for a `u8` that wraps. In a body, Slop proves that no `+ - *`, conversion, index, division or `pop` can stop the program and that every loop's measure falls.
- In `ensures`, `out` is the result, with `out.len`, `out[i]` or `out.field` for its parts. `old(x)` reads a parameter's value before the call. Use `old(xs[i])` instead of `old(xs)[i]`, and `old(a)+old(b)` instead of `old(a+b)`. Inside `old`, locals can appear only in the index, with their current value. For a loop index, write `prove xs[i]==old(xs[i])`.
- A caller knows only what `ensures` says. A private helper can leave it out, but then its callers learn nothing except the result's type.
- `main` and every `pub` function have to promise something about the result and each `mut` parameter. A promise that every result would keep is refused there. In a private function it passes with the note `Safety only`. `main` can't have a `requires`, so test the input in its body. A type in a `pub` signature has to be `pub` as well.
- A clause has to be defined for every result and every new value of a `mut` parameter, even one that the body never produces. So check a length first, in the same clause: `ensures out<xs.len && xs[out]==key`. An earlier `requires` can guard a later one.

### What a contract can say

These forms also work in an invariant and after `prove`.

- Comparisons can chain, as in `lo<=out<hi`. Besides `&&`, `||` and `!` there is `p ==> q`: `q` holds whenever `p` does.
- `out==(if n>5 then 1 else 0)` works as in a body, parentheses included.
- `all(lo,hi,|i| xs[i]!=0)` is true if the condition holds for every `i` with `lo<=i<hi`, so it's true for an empty range.
- `!all(lo,hi,|i| xs[i]!=0)` says that some entry is 0. `all(0,old(xs.len),|i| !all(0,xs.len,|j| xs[j]!=old(xs[i])))` says that every old value is still in `xs`.
- `u32.max` and `i16.min` are the limits of a type.
- `a/b` rounds down, `a%b` is never negative and `b` has to be positive. `trunc_div(a,b)` and `trunc_rem(a,b)` round toward zero, as a body does.
- A `match` has one condition per case, as in `charge` below.
- `out==Some(n)` and `s=="ok"` compare by content, as in a body. A `Result` needs a `match`, a `Vec` or slice its length and an `all`.
- `count_byte(s,10)` is the number of bytes in `s:Bytes` that are 10. It doesn't work in a `requires` or a proved body. Equal texts or `!contains(s,10)` tell the checker nothing about counts, so count in a loop with `n==count_byte(s[0..i],10)`. `contains(s,c)` and `starts_with(s,at,p)` work as in a body, `find_byte` doesn't.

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

The checker looks at one pass of a loop, from any state that the invariants allow.

- Put `invariant condition` between the loop's head and `{`, before `decreases`. Repeat it for independent facts. A later one can rely on those above it.
- Each invariant has to hold before the first pass, even for the empty range `1..0`, where `i` is 1. Each pass has to restore it, even when it ends in `continue`.
- Inside the loop and after it, the checker only knows what the invariants say about changed variables. Variables that the loop doesn't change keep all their facts. After the loop it also knows that the condition is false, or what held at a `break`.
- In `for i in 0..n`, `all(0,i,|j| ...)` is about the visited positions. The checker knows that `i` stays in the range and equals `n` at the end.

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

// Neighbors in order put every pair in order. A binary search needs the pairs.
fn order(in xs:[u32])->Unit !{}
  requires all(1,xs.len,|k| xs[k-1]<=xs[k])
  ensures all(0,xs.len,|i| all(i,xs.len,|j| xs[i]<=xs[j]))
= {
  for n in 0..xs.len
    invariant all(0,n,|i| all(i,n,|j| xs[i]<=xs[j])) {
    prove n>0 ==> xs[n-1]<=xs[n]
  }
}

fn spread(in xs:[u32])->u32 !{}
  requires xs.len>0 && all(1,xs.len,|k| xs[k-1]<=xs[k])
  ensures out==xs[xs.len-1]-xs[0]
= {
  prove order(xs)
  xs[xs.len-1]-xs[0]
}
```

- `prove condition` checks a fact at that point, and later steps on the same path can use it.
- `ghost total=a+b` remembers a value under a new name for later `prove` statements and invariants. Code that runs can't read it.
- A **lemma** is a pure function that isn't generic, returns `Unit` and has an `ensures`. `prove order(xs)` checks its `requires` and then adds what it promises for these arguments. If the checker sees the fact without help, `()` is enough as the body. A lemma can take integers, `Bool`, `Bytes` and slices such as `in xs:[u32]`.
- A contract, an invariant or a `prove` can also call your own function. It has to be pure and not generic, return an integer or a `Bool` and define the result in a clause of its own, `ensures out==...`. It takes the same kinds of parameters as a lemma.
- A lemma can't `prove` itself, and a function can't appear in its own contract. For a step-by-step argument, write a loop with an invariant in the lemma's body.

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

- The checker follows `push`, `set`, `pop` and `clear` exactly. A helper with a `mut` parameter has to promise all of that itself, as `append` does.
- `the vector may exceed the target allocation limit` means that the checker sees no limit on its length before a `push`. A `requires`, a small type like `u16` or the length of a slice whose entries are at least as large can give one. The sum of two such lengths rarely can, and the length of `Bytes` or `[u8]` can't, so test it first: `if src.len>16777216 { return () }`.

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

Write `decreases n` as the last line before `=`. The measure must never be negative, and every recursive call has to make it smaller. Then the proof can use the promise of the inner call. A measure that can reach 512 is refused.

## Bits, rules and output in proofs

```slop
fn clear(flags mask:u32)->u32 !{}
  ensures out==flags&~mask
  ensures out&mask==0
= flags&~mask

fn has(flags:u32,bit:u8)->Bool !{}
  requires bit<32
  ensures out==(flags & 1<<bit != 0)
= flags & 1<<bit != 0
```

`& | ^ ~ << >>` also work in contracts, on words of one type. A literal takes its type from the other side, otherwise it is a `usize`. Write `~u8(0)` to choose one. Slop has to see that a shift count is below the width. In a program that also prints or reads text or slices, a formula on two words wider than `u8`, even `clear`, often stays undecided. `--no-z3` decides many of them up to `u32`, but not `h<<5 | h>>27` or `h ^ h>>6`. Write a rotate or packed bytes with arithmetic, as in `h *% 32 + h/134217728`, or leave out the `ensures`. Another file doesn't help, because a program proves its imports again.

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

- A `private` record can only be built in the file that declares it. Its `where` clause is a rule about the fields that can't call your functions. Every place that builds one has to meet the rule, and every function that receives one can rely on it. It holds plain fields only. To change one, assign a whole new record.
- A function that prints has to promise something about `stdout` or `stderr`, the bytes that this call has written. `concat` joins bytes, `byte(c)` is a single one and `decimal(n)` has the digits of a number. A loop that prints needs an invariant such as `stdout==src[0..i]`. Without one, the checker forgets all earlier output.

## What proofs don't cover

- Slices and vectors of anything but integers (use one vector per field, as in `out.ids.len==out.ages.len`), `Result[Unit,E]` (return `Option[E]` or `Result[Bool,E]`), `f64`, lambdas and callbacks.
- `arg`, `argc`, `stdin_chunk`, `parse_num`, `number_text`, `compare_bytes` and most of the standard library. `std.arithmetic` and `std.lines` work.
- A generic function is proved for each type that the file uses it with, so it needs at least one use, and always an `ensures`.

An unsupported form fails with `this effect has no proof model` or `cannot prove ... in this profile`, even in code that never runs. So keep the functions to prove in a file without one, prove that file with `--library` and run the program with `--no-verify`. `--partial` isn't a workaround: it skips every function with effects or recursion and succeeds even if a proof fails. Both need a `main`. To check only the types in a library, import it in a file with `fn main()->Unit = ()`.

## WebAssembly libraries

`slop wasm` exports memory and named `pub` functions in a module without imports. They take integers, `Bool`, `Bytes`, `in xs:[u8]` or `mut xs:[u8]`, returning an integer, `Bool` or `Unit` (with a `mut` slice). The host passes slices as memory address and length. `usize` is 32 bits. Slices outside memory trap, as do `mut` slices overlapping another.

`ensures` must settle the result and every `mut` slice byte, like `all(0,xs.len,|i| xs[i]==0)`. `--no-verify` builds an unproved draft that may use the first 64 KiB of memory. `--certified` embeds sources and proof for `slop verify`. Needs Zig.

## Read a failure

The check stops at the first claim that it can't prove and often shows an input.

```
app.slop:6:21 count — operation can leave the usize range
count(xs=[0, 0])
  → value=18446744073709551616
Loop at byte 75 admits {"n": 18446744073709551615, "i": 1}
The invariant allows this state. An actual run might never reach it.
```

Here the loop counts in `n` without an invariant, so `n` could be anything. `invariant n<=i` rules that out.

- `expected { here, found the keyword invariant`: the syntax is wrong. Often a second sentence says what to write instead.
- `the result can violate the postcondition`: the body is wrong for the input shown, or the invariants say too little about the state after the loop.
- `an iteration may break the loop invariant`: the body is wrong, or another invariant is missing.
- `operation can leave the u32 range`: convert to a wider type before calculating, reorder the steps or prove a bound first.
- `contract is undefined because ...`: a clause, invariant or `prove` reads past the end for some value. Guard it in the same condition. For `/` and `%` the message is `the divisor can be zero`.
- `This failure disappears with the proved helper bodies`: a helper does the right thing, but its `ensures` promises too little.
- `solver could not decide this obligation`: the claim is false, which `slop fuzz` can often show for an `ensures`, or the search ran out of steps. Try reordering the `invariant` lines or the `ensures` of called functions. Or let it know less: drop an `all` or move a part into a helper that promises only what you need. `--no-z3` searches in another way and can fail with `cannot certify question 7 in f`. At `fn`, the claim is that some input meets every `requires`.
