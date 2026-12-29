# Slop language card

For a runnable program on `main`, use the [native compiler](#native-compiler) section. The [scalar lab](#scalar-lab) and the [design proposal](#proposed-syntax) use different rules. See the [example index](../examples/README.md) for complete files.

For a body-only edit, use ASCII and return just the expression after `=`. Keep the signature and any contract fixed. Use [Focus](../tools/focus.md) to check the result in memory.

## Native compiler

[Loops](#control-flow-and-calls) · [Names](#names-that-are-taken) · [Overflow](#choose-an-overflow-policy) · [Generics](#generics) · [Vectors](#growable-vectors) · [Slices](#typed-slices) · [Writable slices](#writable-slices) · [Owned fields](#records-with-owned-fields) · [Effects](#effects-and-storage)

Slop looks like Rust but has far fewer forms. Use only those on this card or in the program you edit.

### Habits that fail

| Habit | Slop |
| --- | --- |
| `let x = if c { 1 } else { 2 };` | `let x=if c then 1 else 2` |
| `xs[i] = v` | `xs.set(i,v)` |
| `f(mut xs,xs.len)` | Save `let n=xs.len`, then call `f(mut xs,n)` |
| `n += 1`, `x as u32` | `n=n+1`, `u32(x)` |
| `xs.len()`, `&xs`, `&mut xs` | `xs.len`, `xs`, `mut xs` |
| `'a'`, `0x41`, `1_000`, `1u32` | `97`, `65`, `1000`, `let n:u32=1` |
| `for x in xs`, `0..=n`, `xs[1..]` | `for i in 0..xs.len`, `0..n+1`, `xs[1..xs.len]` |
| `while c {`, `loop {` | `while c decreases m {`, `while true decreases m {` |
| `_ => 0`, `if let Some(x)=o {` | Name every variant in a `match` |
| A case with two values, `Box(u32,u32)` | One payload, such as a record in `Box(Size)` |
| `xs.pop();` when a value comes back | `let ignored=xs.pop()` |
| A second `let x` | A new name. No name may repeat one that is still visible, not even in a nested arm or a lambda |
| Tuples, constants, methods, nested functions | Records, `fn limit()->usize = 64`, `f(p)`, top-level functions |
| `min(a,b)`, `x.abs()` | `if a<b then a else b`, `if x<0 then -x else x` |

### Layout and signatures

- Write one statement per line, without semicolons. Bind with `let n=0`, or `let mut n=0` to change it later. The last expression of a function body or match arm is its value.
- Leave out the comma after the last item of a list, record, call or `match`.
- To continue a line, end it with the operator, as in `a &&`. A line can also start with `=`, `|>`, `then`, `else` or a `|` between variants. Inside `( )` lines break freely.
- Give every function a result type (`->Unit` for none) and put `=` before the body, even before `{`. Parameters that share a type are separated by spaces, as in `fn add(x y:usize)->usize = x+y`.

| Parameter | Use for | Call |
| --- | --- | --- |
| `x:T` | A plain value, such as a number, `Bool`, `Bytes`, a record or union without owned storage | `f(x)` |
| `in xs:[T]` | Reading all or part of a `Vec` of plain elements | `f(xs)`, `f(xs[lo..hi])` |
| `in v:Vec[T]`, `in r:R` | Reading a `Vec[u8]`, a nested `Vec` or a record that owns a `Vec` | `f(v)` |
| `mut n:T`, `mut xs:Vec[T]` | Changing the caller's `let mut` variable, `mut` parameter or a field of one | `f(mut n)`, `f(mut p.x)` |

Name a new `Vec` before you lend it, as in `let v=make()` and then `f(v)`.

### Types and entry points

Start with `Bool`, `usize`, `u8`, `Bytes` and `Unit`. Quoted UTF-8 is `Bytes`. `s.len` counts bytes, `s[i]` yields `u8` and `s[lo..hi]` is `Bytes` again. Put a field or call's `Bytes` in a variable before indexing it. Use `contains(s,c)` for membership, `starts_with(s,at,prefix)` for a prefix at a byte offset, `find_byte(s,from,c)` for the next `c` or `s.len` and `widen(c)` to turn a `u8` into `usize`. `==` compares two `Bytes`, while `compare_bytes(a,b)` orders them and returns 0, 1 or 2 for less, equal or greater.

Integer types are `u8` to `u64`, `i8` to `i64`, `usize` and `isize`. The last two use the native compiler width or 32 bits on WASI. An integer literal defaults to `usize` and a negative one to `i64`. Context can set the type, as in `let x:i8 = -128` or `let v:Option[Bytes] = None`. Types never mix, so convert with `i32(x)`. Native indexing, arithmetic and conversions stop the program with status 2 on an error, except in [selected ranges and guards](../bootstrap/README.md#runtime-checks). [Proved functions](verification.md#dropping-overflow-checks) drop the checks on `+`, `-` and `*`. [Recursion limits](../bootstrap/README.md#runtime-checks) apply to active calls in cycles and to functions that invoke callbacks.

Decimal literals like `1.25` and `5e-3` have type `f64`. Write `real(1)+0.5`. Use `parse_real("12.5ms")` to read a prefix and `real_end` to find where it ended. Check `real_fits` before `real_uint`.

Use `fn main()->Unit` to read only on request or `fn main(in src:[u8])->Unit = print_bytes(src)` to read through EOF and echo the raw bytes. Either form may return `usize` for an exit status. The automatic input limit is 16 MiB by default. To read [numbers and lines](../GUIDE.md#read-numbers-and-lines), import `parse_nums` from `std.parse` or `next_line` from `std.lines`. `print_line(s)` and `print_num(n)` add a newline. `print_bytes(s)`, `write_num(n)` and `write_byte(c)` add none. `parse_num(s)` reads digits as `usize` and `number_text(n)` writes them as `Bytes`. `utf8_error(src)` returns the first invalid byte offset or `src.len` on success. `report_error("bad input",offset)` writes to stderr and leaves the exit status to the program.

`argc()` counts user arguments, `arg(0)` returns the first one, and `stdin_chunk(65536)` reads up to 64 KiB, returning empty at EOF. For files see [std.io](../std/io.slop) and [stream cursors](../bootstrap/README.md#streams-files-and-workers).

### Control flow and calls

```slop
fn grade(n:u32)->u32 = {
  let mut bonus:u32=0
  if n>90 { return 9 }
  else if n>80 { bonus=2 }
  bonus+(if n%2==0 then 1 else 0)
}
```

- `if c then a else b` is a value. Put it in parentheses inside arithmetic. `if c { ... }` with an optional `else` is a statement and never a value. `return x`, `break`, `continue` and assignments need braces around them. Leave a `Unit` function early with `return ()`.
- `for i in lo..hi { ... }` stops before `hi` and skips reversed bounds. The bounds are `usize`.
- In `while c decreases m { ... }`, Slop reads the `usize` measure `m` each time `c` is true. Each reading must be smaller than the previous one. `continue` tests `c` again. A false test exits without reading `m`.
- To pad a vector to a multiple of eight, write `while bits.len%8!=0 decreases 8-bits.len%8 { bits.push(0) }`. At that point `8-bits.len%8` would be 8 again, but the false test skips it.
- If nothing clearly shrinks, count passes. Put `let mut fuel=usize_max()` before `while work.len>0 decreases fuel {` and start the body with `fuel=fuel-1`.
- `&&` and `||` short-circuit. Only the first parameter can be called `self`. If both caller and callee declare `self` first, a call without it inserts it. `contains` and `starts_with` opt in too.

Use [`prove condition`](verification.md#local-proof-statements) inside a block to check a fact on every path that reaches it. It costs nothing at run time. Use [`assert(ok,message)`](verification.md#runtime-assertions) to keep a check in executable code even with `--no-verify`. Both arguments are evaluated even when the check passes. Use `ensures` for facts callers need.

Write [`ghost saved = x`](verification.md#proof-snapshots) to remember the value of `x` at that line. Later proof statements and loop invariants can use `saved` until the block ends. `old(x)` always refers to function entry.

Write `while p invariant rule decreases n { ... }` or `for i in lo..hi invariant rule { ... }`. You can repeat `invariant` for independent facts, always before `decreases`. In a recursive function, add `decreases n` before `=`. See [how Slop checks termination](verification.md#induction-and-termination).

Write `x |> f(y)` for `f(x,y)` or `x |> f` for `f(x)`. Each input runs once, before the other arguments. Use parentheses in `(x |> f)==0`. Use `x |> parse()?` to propagate a failed result.

### Names that are taken

- Reserved keywords are `fn type let mut in if then else match while for true false return break continue use pub move where requires ensures invariant decreases prove ghost`.
- A file can reuse built-in names such as `contains` or `Buffer`. Your definition applies across that file. The names that stay reserved are number types, `Bool`, `Bytes`, `Unit`, `Vec`, `ByteVec`, `ByteView`, a generic `Result`, `sum_chunks`, `try_sum_chunks`, `sum_files`, `sum_files_limited`, `sum_files_joined`, `walk_files`, `probe_files`, `scan_tree_if` and `run_copies`. A case can be called `Bool`, `Bytes` or `Unit`.
- In `ensures`, `out` is the result. In a postcondition, invariant or proof statement, `old(x)` is the value at entry. You can use `out` and `old` as ordinary names elsewhere. Slop refuses a clause that could mean your own `out` or `old` and tells you what to rename.

### Choose an overflow policy

These operators use the same precedence and operand types as ordinary addition, subtraction and multiplication. A suffix changes only that operation. For example, in `a +? b*c` the multiplication still stops the program if it overflows.

| Operators | What happens on overflow or underflow | Adding 1 to 255 at `u8` |
| --- | --- | --- |
| `+`, `-`, `*` | Stop with a runtime error | Exit 2 |
| `+?`, `-?`, `*?` | Return a `Result` | `Err(Overflow)` |
| `+%`, `-%`, `*%` | Wrap to the width of the type | `0` |
| `+\|`, `-\|`, `*\|` | Clamp to the nearest limit | `255` |

```slop
use std.arithmetic.{Overflow}
fn charge(price count fee:u32)->Result[u32,Overflow] !{} =
  (price *? count)? +? fee
```

A fallible operator returns `Ok(value)` when the answer fits. Postfix `?` propagates the first error. In `charge`, an overflowing multiplication skips the addition. Use [the standard marker](../std/arithmetic.slop) to share the same error type across files. A standalone program may declare `type Overflow = Overflow`.

To replace the error with a row number, [map the error](../examples/sum_even.slop) with `map_error(sum +? x,|e| At(i))`. Each operand runs once, left to right. They also work on signed integers, so `i8(127)+%1` gives `-128`. Division, remainder, unary minus and conversions keep their usual checks.

### Work with bits

These operators work on the bits of any integer type. Signed values use two's complement.

| Operators | Result |
| --- | --- |
| `a & b`, `a \| b`, `a ^ b` | The bits set in both, in either or in just one operand |
| `~a` | Every bit flipped |
| `a << n` | Bits moved up by `n`. Bits past the top are dropped |
| `a >> n` | Bits moved down by `n`. A signed value keeps its sign |

```slop
fn has(flags:u32,bit:usize)->Bool !{} = flags & 1<<bit != 0
fn clear(flags mask:u32)->u32 !{} = flags & ~mask
```

The operands of `&`, `|` and `^` must have the same integer type. A shift count can be any integer type, and the result keeps the type of `a`. The program stops with a runtime error if the count is negative or is at least the width of the type.

From tightest to loosest, the order is `~`, then `*`, `+`, the shifts, `&`, `^`, `|` and comparisons. Python and Rust use the same order. In `flags & mask == 0`, the mask applies before the comparison. Go and C group some of these differently, so add parentheses when you copy code from them.

See [the permissions example](../examples/permissions.slop) and [how to prove a change to flags](../examples/contracts/README.md#prove-a-change-to-flags).

### Tagged unions and records

Each variant holds one value, which may own storage, or no payload. Write a case without a payload as `Pending` or `Pending()`, both to build it and in a pattern. For `Result[Unit,E]`, `Ok(_)` also works in a pattern.

```slop
type Reply = Ok(usize) | Failed(Bytes) | Pending

fn score(r:Reply)->usize = match r {
  Ok(n) => n,
  Failed(message) => message.len,
  Pending => 0
}
```

Use `match` as a statement, as the final result of a function or arm, to set a local or [inside an expression](../GUIDE.md#use-a-match-in-an-expression). Cover each variant exactly once. Cases without payloads can [share a body](../GUIDE.md#compare-values-and-share-a-match-arm), as in `Offline | TimedOut => 0`. A payload name is immutable and stays in scope until the end of its arm. Start it with a lowercase letter or an underscore. A pattern cannot test the payload itself, so `Just(Red)` is an error. To test the value inside, match on it again within the arm, as in `Just(c) => match c { Red => 1, Blue => 0 }`.

In an [ordinary program](../examples/adjust.slop), write `let value = match reading { None => 0, Some(n) => n }`. The arms must agree on a type. Write it out, as in `let value:i16 = …`, when inference needs help. A local match on a plain value cannot produce an owner. On an owning union, `match p` borrows the payload, while `match move(p)` lets an arm move it out. Views and scoped callbacks cannot escape. Put it in parentheses to use it as an operand.

If `parse(line)` returns `Result[Packet,E]` or `Option[Packet]` and `Packet` owns storage, you can write `let parsed=parse(line)`. Use `match parsed` to read the packet or `match move(parsed)` to take it.

Declare a record with `type Size = {w:u32,h:u32}`, giving every field its own type. Build it with every field in order, as in `Size(2,3)`, and read `s.w`. Each declaration creates a distinct type. On a mutable record, write `p.x=v` to update a copyable field. On a `Vec` of plain records, use `xs[i].x=v`. A record or union cannot contain itself.

Use `==` and `!=` for plain values of the same concrete type. Records compare field by field, tagged unions by case and active payload, and bytes by content. Plain generic instances and `Result` work too. Owners, views, callbacks and shared resource handles rule out comparison.

Writable parameters require `mut` and the `state` effect. `transfer(mut p.left,mut p.right,3)` is valid for distinct fields. Once a writable argument starts, later arguments cannot access overlapping places.

### Return a value from a `mut` function

A function with a writable parameter can also return a value. This reader returns whether the next byte matched and moves past it.

```slop
fn accept(src:Bytes,mut at:usize,c:u8)->Bool = {
  let found=at<src.len && src[at]==c
  if found { at=at+1 }
  found
}
```

```slop
fn signs(src:Bytes,mut at:usize)->usize = {
  let mut n=0
  while at<src.len decreases src.len-at {
    if !accept(src,mut at,43) { return n }
    n=n+1
  }
  n
}
```

You can also write `while accept(src,mut at,43) decreases src.len-at { n=n+1 }`. Each match advances `at` before Slop reads the measure. Operands run from left to right. In `at + number(src,mut at)`, the first `at` keeps its value from before the call.

Every exit from the function updates the caller's variable, including an early `return` and an error passed on by `?`. If you don't need the result, bind it with `let ignored = accept(src,mut at,43)`.

An index or slice bound cannot write to the value being read, so `s[take(mut s)]` is an error. See the [calculator](../examples/calculator.slop) for a longer example. To [prove the reader](../examples/contracts/README.md#prove-a-cursor-update), describe the returned value with `out` and the starting position with `old(at)`.

### Modules and errors

For local modules, put `use` before declarations. Export with `pub fn` or `pub type`. Importing a type includes its public constructors. Only the entry file declares `main`. The [first line example](../examples/first_line.slop) shares these span types with the compiler. Use `--root .` to resolve project imports from the repository root. [`std.*` imports](../bootstrap/README.md#standard-library-root) use the bundled library unless you select a trusted one with `--std-root DIR`.

Modules can import each other, as in [the nested list example](../examples/nested.slop), but not themselves. [The tree reader](../examples/contracts/README.md#prove-recursion-across-files) shows how to prove that calls between two modules terminate.

```slop
use compiler.positions.{FileId,ByteOffset,Span}
fn main()->Unit = {
  let line = Span(FileId(0),ByteOffset(2),ByteOffset(5))
  print_num(line.end.raw-line.start.raw)
}
```

Use `pub type Status = private {code:u32}` to keep construction in one module. Callers can read `s.code` and replace a whole value. Fields are read-only everywhere, even inside the module. Use plain values for these fields. See [the status example](../examples/status.slop).

Import `FileError` with `use std.io.{FileError}`. Use `Result[usize,FileError]` with `Ok(n)` or `Err(e)`. A postfix `?` unwraps a success value or returns the error from a function with the same error type. Convert others first with `map_error` from `std.result`. `Result[Unit,E]` succeeds with `Ok()`. `Result` is built in, but `Option` always needs `use std.option.{Option}`.

### Validated UTF-8

Use `std.text` to [validate a byte string](../GUIDE.md#validate-utf-8-once). Only [this module](../std/text.slop) can construct a `Text`. All operations are pure. The backing bytes must stay immutable.

| Call | Result |
| --- | --- |
| `from_utf8(data)` | `Result[Text,InvalidUtf8]`. On error, `offset` locates the first invalid sequence. |
| `text_bytes(t)` | Original bytes, including any NUL or byte order mark. |
| `byte_len(t)` | Byte length in constant time. |
| `scalar_count(t)` | Number of Unicode scalar values, counted in one pass. One displayed character can contain several scalars. |
| `is_boundary(t,i)` | True at the start of a scalar or at the end of the text. |
| `text_slice(t,lo,hi)` | `Result[Text,TextRangeError]` for the half-open byte range `[lo,hi)`. |

A slice checks for `ReversedRange`, `PastEnd(hi)` and `SplitCodePoint(i)` in that order. It checks the start before the end. Even an empty range must start on a boundary. The result shares storage.

### Streaming UTF-8

In [std.utf8](../std/utf8.slop), start with `let mut s=utf8_check()`, call `feed_utf8(mut s,chunk)` for each chunk and match `finish_utf8(s)` at EOF. Success carries `Utf8Count` with `bytes` and `scalars`. Errors are `BadSequence(offset)` and `OffsetOverflow`.

`utf8_failed(s)` stays true after an invalid sequence or counter overflow. A partial scalar alone leaves it false. `finish_utf8(s)` reports a partial scalar as an error at its original byte offset. Calling `finish_utf8(s)` leaves the checker unchanged.

### Inspect a path on Linux

Import `open_regular`, `read_link` and `InspectError` from [std.inspect](../std/inspect.slop). A file cursor and a link's raw target are separate requests. Neither follows symlinks. Use `read_regular(path,limit)` with `ReadError` to check and keep a file's bytes within a limit. Regular reads work on Linux with procfs and on macOS 13 or later. See [the guide](../GUIDE.md#inspect-a-file-or-link-on-linux) and [error cases](../bootstrap/README.md#inspect-files-and-links).

### Write a new file on Linux

Import `copy_new`, `CopyError` and `CreateError` from [std.fs](../std/fs.slop). `copy_new(source,destination)` returns `Result[Unit,CopyError]` and uses `!{io,fs,alloc,state}`. Use `"-"` as the source for stdin. The destination must be a new path in a trusted local directory.

Use `create_new(path)` for custom output. Write to the returned `NewFile` with `write_chunk(file,data)`, then call `finish_new(file)` or `cancel_new(file)`. A parameter written `in file:NewFile` borrows the file. A parameter written `file:NewFile` takes responsibility for closing it. After a transfer or close, the old name is no longer usable. On `CreationUnknown`, inspect the destination before deciding whether to retry. See [the failure rules](../bootstrap/README.md#create-a-file-without-replacing-one) and [the copy example](../examples/copy_file.slop).

### Generics

Give a function, record, tagged union or callback one or more comma-separated type parameters.

```slop
type Option[T] = None | Some(T)
type Pair[A,B] = {first:A,second:B}
type Transform[A,B] = fn(A)->B !{}
fn identity[T](x:T)->T = x
```

Slop infers most type arguments. If a type is unclear, write it out with `None[usize]()` or `Pair[u8,Bytes](65,"A")`. A callback argument can be a concrete named function, a forwarded callback or a [scoped lambda](#scoped-lambdas) with compatible effects.

Import the [standard helpers](../examples/generics.slop) with `use std.option.{Option,map,unwrap_or}`, `use std.pair.{Pair,swap}` or `use std.result.{map_ok,map_error,and_then}`. The compiler checks each concrete specialization. An unused generic function body can still have type errors.

Records, tagged unions and functions can specialize on owned types. For `type Box[T] = {value:T}`, a `Box[usize]` stays copyable while a `Box[Vec[usize]]` owns its vector. A function can borrow an owned value with `in` or `mut`, or return a fresh or moved one. A plain parameter `x:T` can take ownership when `T` specializes to an owner. Pass a fresh value or `move(v)`. Inside the function, `move(x)` forwards an owner and copies a plain value. Callbacks still require copyable payloads. Views, scoped callbacks and `Unit` cannot fill a user-defined type parameter. Built-in `Result` also permits `Unit`, `ByteVec`, `Vec[T]` and owning records or unions as its success type. Recursive layouts are unsupported.

Use `T:Copy` to require a plain value. Numbers, `Bool`, immutable `Bytes` and aggregates built from them qualify. The compiler checks every field and variant, including private ones. An owning vector, borrowed view, callback or resource handle fails the check. [`first`](../examples/pipeline.slop) borrows the slice and returns a copy of one element. `Copy` is the only supported bound.

### Scoped lambdas

Pass a lambda directly to a callback parameter. Write `|x| x+1`, `|a b| a+b` or `|| 42`. The last form takes no arguments. A Boolean OR still goes between two expressions. The [threshold example](../examples/threshold.slop) uses a selector and a three-argument fold step.

```slop
use std.option.{Option,map,unwrap_or}
fn main()->Unit = {
  let offset=5
  let result=map(Some(3),|x| x+offset)
  print_num(unwrap_or(result,0))
}
```

The callback type supplies the parameter types. A simple expression can help infer a missing result type. For a block, match, nested lambda or `?`, give the call a result context when needed. You can spell out the types as `map[usize,usize](Some(3),|x| x+offset)`. An early `return` or `?` exits the lambda itself.

A lambda can copy immutable plain locals, including `Bytes` and records without handles. It cannot capture a mutable binding, owner, view, resource handle, callback or implicit `self`. Bind the plain value you need before the call. You can forward a callback to another helper. You cannot store or return it. The [cost comparison](../benchmarks/iteration/README.md#capturing-a-threshold) shows when a named helper uses fewer tokens.

### Stored functions

Add `static` to a function type when its values need to live in data.

```slop
type Action = static fn(usize,usize)->usize !{}
type Command = {name:Bytes,run:Action}

fn add(a b:usize)->usize = a+b
fn apply(c:Command,a b:usize)->usize = {
  let action=c.run
  action(a,b)
}
```

A static function captures nothing. You can store one in a record, union, vector or local, pass it to a function, or return it. Use the name of a declared function, such as `Command("add",add)`, or a lambda without captures, such as `Command("scale",|a b| a*b)`. A local needs its type written out, as in `let f:Action=add`.

Bind a stored function to a local before you call it. Each call counts every effect listed in the type, because Slop cannot tell which function is inside. Storing a function has no effects. Two function types with the same signature are still different types. Executable code cannot compare functions with `==`.

Without `static`, a callback can [capture local values](#scoped-lambdas) but only lasts for the call that receives it. [Prove a stored call](../examples/contracts/README.md#prove-a-stored-call) by describing the input each function accepts. In a contract, `step==up` tests which declaration `step` refers to. You can also [prove a change to a vector of functions](../examples/contracts/README.md#replace-one-stored-function). [The commands example](../examples/commands.slop) uses a vector of records outside the current proof rules, so run that example with `--no-verify`.

### Growable vectors

Create an owned vector with `let mut ids = Vec[NodeId]()`. The table has all its methods. There is no literal or `insert`. To sort, use [`sort_by`](#sort-a-vector).

| Operation | Meaning | Required effects |
| --- | --- | --- |
| `Vec[T]()` | Start empty | `alloc` |
| `ids.push(NodeId(7))` | Append an element | `alloc,state` |
| `ids.len` and `ids[i]` | Read the length or an element. Indexing copies a plain value and borrows an owner. | None |
| `ids.set(i, NodeId(9))` | Replace an existing element | `state` |
| `ids.pop()` | Remove and return the last element | `state` |
| `ids.swap_remove(i)` | Return the element at `i` and fill its slot with the last element | `state` |
| `ids.clear()` | Empty the vector and keep its capacity | `state` |
| `let w = ids.view()` | Borrow the contents for `w.len` and `w[i]` | None |

A vector, or a record or union that holds one, has one owner. Hand it over with `move` in the block that declared it, as in `let saved = move(ids)` or `rows.push(move(row))`. Return it with `move(ids)` or `Ok(move(ids))`. A freshly created value needs no `move`. You cannot reassign an owner, so reuse it with `ids.clear()` or declare it inside the loop. Take a returned owner with `let mut ids=read(s)?` or in a `match` arm.

A view blocks writes and moves until its last use. Using a view derived from it counts, as does mentioning it in a contract or `prove`. A loop that uses a view created outside the loop cannot write to the owner. For a [`live_view` diagnostic](../tools/focus.md#find-the-view-blocking-a-write), move the write below the last use or read the value you need into a local first.

```slop
fn append[T](mut xs:Vec[T],x:T)->Unit !{alloc,state} = xs.push(x)
fn head[T](in xs:Vec[T])->T !{} = xs[0]
```

A vector can hold plain values, other vectors, `ByteVec` buffers and records that own their fields. For a `Vec[Vec[u8]]`, read `rows[i][j]`, write with `rows[i].push(65)` or `rows[i].set(j,65)` and take a row with `let last=rows.pop()`. To lend one element, call `vec_extend(mut rows[i],text)`. Slop checks `i` once before evaluating later arguments. The whole vector stays borrowed until the call returns. A view of one row keeps the whole outer vector borrowed until the view's last use. Try [the transpose example](../examples/transpose.slop).

Shared resource handles, views, scoped callbacks and `Unit` cannot be elements. [Stored functions](#stored-functions) can. Out-of-bounds access and popping from an empty vector stop the program. See [the storage rules](../bootstrap/README.md#storage-and-borrowing) and [line offsets](../examples/line_offsets.slop).

For copyable element types, import the [vector helpers](../std/vec.slop) with `use std.vec.{get,first,last,extend,copy}` and `use std.option.{Option,unwrap_or}`. The read-only queries `get(xs,i)`, `first(xs)` and `last(xs)` return `Option[T]` and produce `None` for missing items. Provide a default with `unwrap_or(get(xs,i),fallback)`.

`let mut saved = copy(xs)` allocates a separate array. `extend(mut saved,xs)` appends every item of another vector in order. Both require `alloc` and `state`.

### Sort a vector

[`std.sort`](../std/sort.slop) sorts plain values in place using a comparison function like the ones for [ordered maps](#ordered-maps).

```slop
use std.sort.{sort_by}
use std.map.{Order,by_usize}

type Score = {points:usize,name:Bytes}
fn lowest_first(a b:Score)->Order !{} = by_usize(a.points,b.points)
fn rank(mut scores:[Score])->Unit !{alloc,state} = sort_by(mut scores,lowest_first)
```

Items that compare equal keep their original order. To sort just part of a vector, slice it: `sort_by(mut scores[0..n],lowest_first)`. Elements must be copyable, so you can't sort a vector of owners this way. Sorting takes `n log n` time and may allocate room for a copy of the items.

### Typed slices

Use `in xs:[u32]` to accept a whole `Vec[u32]`, a named view or a range such as `ids[lo..hi]`. The upper bound is exclusive. Both bounds are checked and must satisfy `0 <= lo <= hi <= ids.len`. An empty range, including one starting at the end, is valid. Index 0 in the slice is index `lo` in the input.

```slop
use std.arithmetic.{Overflow}
use std.stream.{try_fold}

fn sum_even(in xs:[u32])->Result[u32,Overflow]
= xs |> filter(|x| x%2 == 0)
     |> try_fold(0,|acc x| acc +? x)
```

The [runnable pipeline](../examples/pipeline.slop) passes both the full input and smaller windows. A temporary slice lasts through the call. A named slice like `let window=xs[1..xs.len]` keeps the owner borrowed until its last use. You can index or reslice it. You cannot mutate, store, return or capture it. To keep independent storage, use [`copy(window)`](../std/vec.slop).

A byte reader such as `fn size(in src:[u8])->usize = src.len` accepts `Bytes`, `ByteVec`, `Vec[u8]` and byte ranges. Write `size(v)` or `size(v[lo..hi])`. The same works for `src:Bytes`, including `print_bytes(v)`. Lending passes the address and length without copying. A generic `in xs:[T]` still takes a typed view, including when `T` is `u8`.

A function that could keep the bytes, such as `fn id(s:Bytes)->Bytes = s`, needs an independent copy. Write `id(vec_bytes(v))`. Slop checks the signature even if the function body never saves the bytes. The [loan rules](#writable-slices) apply to both byte vectors and writable slices.

### Writable slices

Use `mut xs:[T]` to write into storage that the caller already has. The function can read `xs.len` and `xs[i]` and replace an element with `xs.set(i,x)`. Writing needs the `state` effect.

```slop
fn first_line(in src:[u8],mut dst:[u8])->usize !{state} = {
  let mut n=0
  while n<src.len && n<dst.len && src[n]!=10 && src[n]!=13 decreases src.len-n {
    dst.set(n,src[n])
    n=n+1
  }
  n
}
```

Lend a whole vector with `first_line(line,mut row)` or a range with `first_line(line,mut row[4..12])`. The callee can change nothing outside the range, and index 0 is the first element it received. A `mut xs:[T]` parameter takes a `Vec[T]`, a vector in a record field or another writable slice. A `ByteVec` works as a `mut dst:[u8]`. Elements need the `Copy` property. Try [the runnable example](../examples/columns.slop).

Each write goes straight to the caller's storage, so nothing is copied back and an early return keeps the writes that came before it. The loan lasts until the call returns. A writable slice can't grow or shrink. You can't store, return, move or capture one, or give it to a worker.

One call can lend two ranges of the same vector or slice when at least one is writable, as in `paint(mut xs[0..mid],mut xs[mid..xs.len])` or `add(xs[0..mid],mut xs[mid..xs.len])`. Slop checks that one range ends at or before the other starts, or that either range is empty. Use literal bounds, a shared split point, or a guard like `if hi<=lo`. Bounds can also use multiplication, so grid rows work too:

```slop
fn add(in from:[f64],mut to:[f64])->Unit = {
  for i in 0..to.len { to.set(i,to[i]+from[i]) }
}
fn below(mut cells:[f64],w h:usize)->Unit = {
  for i in 0..h {
    for j in i+1..h { add(cells[i*w..(i+1)*w],mut cells[j*w..(j+1)*w]) }
  }
}
```

Here, the inner loop establishes that `i<j`; an `if i<j` around the call works the same way. Slop does not look through a `let` binding, so write the products directly in the range. If an argument could change a bound, the compiler rejects the call even with `--no-verify`.

On vectors and writable slices, `xs.set(i,xs[i]+1)` reads the old value before writing. You can also write `xs.set(xs.len-1,xs[0])` or append a copy with `xs.push(xs[0])` on a nonempty vector. Plain arguments may read the receiver but cannot change or move it. For example, `xs.push(xs.pop())` is an error.

You can pass a writable slice to `in xs:[T]` or lend a range of it. A `mut dst:[u8]` can also go to `Bytes` or `in src:[u8]`, as in `print_line(dst)`. When lending bytes, the result may be `Unit`, a number, a `Bool` or a vector of these. Other parameters can use those types, read-only bytes or slices of plain numbers. A `mut s:Bytes` parameter would let the function keep a pointer, so the call needs an explicit copy.

In `ensures`, `dst[i]` is the element after the call, and `old(dst[i])` is the element before it. The index can refer to a name introduced later, such as a loop variable or `out`, and that name takes its current value. A parameter in the index keeps its value from before the call. [Verification](verification.md#writable-slices) covers slices of integers, and a WebAssembly library can [fill its caller's buffer](../docs/libraries.md#write-into-your-callers-buffer). For other element types, use `--no-verify`.

### Filter and fold a vector

```slop
use std.arithmetic.{Overflow}
use std.stream.{try_fold,collect}

fn sum_even(in xs:Vec[u32])->Result[u32,Overflow] !{} =
  xs |> filter(|x| x%2==0)
     |> try_fold(0,|acc x| acc +? x)
```

In [this example](../examples/stream.slop), `filter` supplies the vector and predicate to [`std.stream`](../std/stream.slop). Import the consumer. Use one filter per consumer. A filter cannot be saved, returned or passed to another function.

- `xs |> filter(keep) |> try_fold(seed,step)` calls `step(total,x)` on each hit.
- `xs |> filter(keep) |> try_fold_at(seed,step)` also passes the zero-based position in the supplied vector or slice as the third argument. Import `try_fold_at` to use it.
- `xs |> filter(keep) |> collect` returns a fresh vector in input order.

The first form also works as `try_fold(filter(xs,keep),seed,step)` or `try_fold(xs,keep,seed,step)`. The input stays borrowed while the seed runs. An error in the seed skips every callback. An error in a step stops the loop. If you need type arguments, put them on the consumer, as in `try_fold[u32,u32,Overflow]`.

To keep the error and its row, add `use std.stream.{try_fold_at,RowError,at_row}`. In [the step](../examples/row_error.slop), `at_row(sum +? x,i)` leaves `Ok(n)` alone and turns `Err(e)` into `Err(RowError(i,e))`. Both payload types must satisfy `Copy`. The index argument is evaluated even on success. Only the error path builds the record. Use [`map_error`](../std/result.slop) for a custom conversion.

Run `make prove-stream` to check [both even sums](verification.md#checked-folds-over-borrowed-slices), including the first failing index in a slice.

#### Select and transform

[The report](../examples/report.slop) uses `std.iter` with a named selector that returns `None` to skip an item or `Some(value)` to keep it. Each consumer borrows the input vector for one pass.

- `rows |> collect(duration)` returns the selected durations in a fresh vector.
- `rows |> try_fold(duration,0,add)` returns a checked sum. The step receives the total, the selected value and its zero-based index in the original vector.
- `rows |> try_collect(duration,0,add)` returns a `Collected` record with `values` and `total` on success.

The two reductions return the first `Err` without visiting later rows. The selector and step can use `io`, `alloc` and `state`. [Your choice of callbacks](#effects-and-storage) determines which of these effects a call needs. Building an output vector also requires `alloc` and `state`.

### Bounded queues

Use [`std.queue`](../std/queue.slop) to pass work through a single dispatcher. `bounded[ByteVec](2)` makes a FIFO queue that can hold two owned buffers. The [dispatch example](../examples/README.md#hand-off-three-buffers) hands the work to two child processes.

```slop
use std.queue.{Transfer,bounded,try_send,try_receive}
fn main()->Unit = {
  let mut q=bounded[ByteVec](2)
  let mut pending=Vec[ByteVec]()
  let mut data=byte_vec()
  vec_extend(mut data,"hello")
  pending.push(move(data))
  let mut status=Empty
  try_send(mut q,mut pending,mut status)
  let mut received=Vec[ByteVec]()
  try_receive(mut q,mut received,mut status)
  if status==Received { print_line(vec_bytes(received[0])) }
}
```

Neither call blocks. `try_send` moves the last pending item into the queue and sets `status` to `Sent`. On `Full` or `Closed`, the sender keeps the item. `try_receive` appends the oldest item to the destination and reports `Received`. With nothing to move, both report `Empty` while the queue is open. A drained queue reports `Closed` after it closes.

`queued(q)` counts the waiting items. `close(mut q)` stops new sends and lets the receiver drain the queue. `stop(mut q)` also drops the waiting items. Only the dispatcher touches the queue, and only through these helpers. [Child processes](../bootstrap/README.md#refill-a-process-pool) get their own input snapshots.

### Supervised workers

Use [`std.workers`](../std/workers.slop) on native Linux to run a pure handler over batches of rows in long-lived child processes. In [the report](../examples/workers.slop), each `Row` holds a status and a duration. Get a `Team` from `start(workers,rows,handler)`, fill a batch from `reserve(team)` with `push`, hand it over with `send` and read each receipt with `wait(team)`. See [every call and event](../bootstrap/README.md#supervised-slop-workers).

### Ordered maps

[`std.map`](../std/map.slop) implements `Map[K,V]` in Slop using two owned vectors. Keys must be copyable. Values may own storage, including a `Vec`, `ByteVec`, record, or tagged union. Start with [the short example](../GUIDE.md#count-items-by-name) or [count inventory from stdin](../examples/README.md#count-inventory).

Looking up, inserting, removing, and reading by rank take logarithmic time. Growing the storage may copy it. [Measure the costs](building-slop.md#measure-a-map-on-compiler-bindings) with `make check-map`.

| Operation | Meaning | Required effects |
| --- | --- | --- |
| `empty[Bytes,usize]()` | Create an empty map with byte keys and machine-word counts | `alloc` |
| `put(mut m,key,value)` | Insert or replace a byte key and its value | `alloc,state` |
| `lookup(m,key)` | Return `Some(value)` or `None` for a missing byte key | None |
| `contains(m,key)` | Return whether a byte key is present | None |
| `find(m,key)` | Return `Some(slot)` or `None` for a missing byte key | None |
| `slot_at(m,i)` | Return `Some(slot)` at zero-based rank `i` in key order, or `None` out of range | None |
| `remove(mut m,key)` | Return `Some(value)` and transfer ownership to the caller, or `None` if the key is missing | `state` |
| `size(m)` | Count distinct keys | None |
| `entry_at(m,i)` | Return `Some(Entry(key,value))` at zero-based rank `i` in key order, or `None` out of range | None |
| `clear(mut m)` | Remove all entries and keep both vectors' capacity | `state` |

Pass a fresh value or write `put(mut m,key,move(v))` to give the map an owner. Replacing a key drops the old value. `clear` and scope exit drop only the values still in the map. Because `lookup`, `lookup_by`, and `entry_at` copy their results, they require `V:Copy`. For other key types, use `remove_by(mut m,key,cmp)` with the same comparison function you used for `put_by`.

To read or update a value that owns storage, find its slot and access `m.entries[slot].value`:

```slop
use std.map.{Map,put,contains,find}
use std.option.{Option}

fn add(mut index:Map[Bytes,Vec[usize]],word:Bytes,line:usize)->Unit = {
  if !contains(index,word) { put(mut index,word,Vec[usize]()) }
  match find(index,word) {
    Some(at) => index.entries[at].value.push(line),
    None => ()
  }
}
```

Use a slot right away. Removing a key or clearing the map can move a different entry into that slot, and Slop does not check for that. Never modify `m.entries[slot].key`, or the map will lose track of the entry. For other key types, use `find_by(m,key,cmp)` and `contains_by(m,key,cmp)`.

The byte helpers use unsigned lexicographic order. For a different key type, pass a named pure comparison function to `put_by` and `lookup_by`. These have the same effects as `put` and `lookup`. For example, `std.map` supplies `by_usize` for numbers and `by_bytes` for names.

```slop
use std.map.{empty,put_by,lookup_by,by_usize}
use std.option.{unwrap_or}

fn main()->Unit = {
  let mut labels = empty[usize,Bytes]()
  put_by(mut labels,7,"bolts",by_usize)
  print_line(unwrap_or(lookup_by(labels,7,by_usize),"missing"))
}
```

For your own key type, import `Order` and write a `fn(K,K)->Order !{}` that returns `Less`, `Equal` or `Greater`. Use the same consistent ordering for every operation on one map. Keys that compare equal share one slot, and the latest write supplies both the key and the value.

Read through `in m:Map[K,V]`, write through `mut m:Map[K,V]` and transfer the owner with `move(m)`. Change the map only with the helpers, since editing its fields can invalidate the index. A `Bytes` value keeps its original backing storage, so [scratch lifetime checks](../bootstrap/README.md#storage-and-borrowing) apply.

### Immutable versions

Use [`std.history`](../std/history.slop) to keep several versions of a sorted map with `usize` keys and plain values. In [the example](../examples/history.slop), two versions branch from the same baseline. `publish` copies sorted entries into a first version. `revise` and `refilter` each make a new version and leave the old one intact. Read with `lookup(h,v,key)` and free a version with `release(mut h,v)`. See [every call and event](../bootstrap/README.md#versions-of-a-sorted-map).

### Records with owned fields

A [record](../examples/deltas.slop) can own its storage. For example, `type Rows[T] = {ids:Vec[T],data:ByteVec}` takes an ordinary element type and owns two buffers. Use `Rows[i16](Vec[i16](),byte_vec())` to create one. A mutable binding can call `rows.ids.push(-7)`. A view such as `let ids = rows.ids.view()` keeps that field borrowed until the view's last use, and a disjoint field such as `rows.data` can still change.

Pass `in rows:Rows[i16]` for reading or `mut rows:Rows[i16]` for exclusive updates. To transfer ownership, return a fresh record or use `move(rows)`. You cannot store a view or move a single field out. To take the whole record apart, match on it and name every field in order:

```slop
type Page = {lines:Vec[usize],text:ByteVec}
fn load()->Page = Page(Vec[usize](),byte_vec())
fn lines()->Vec[usize] = match load() { Page(lines,_) => move(lines) }
```

For a named owner, write `match move(page) { Page(lines,text) => ... }`. Writing `_` drops that field right away. You can't take apart a record that is only lent. [Storage and borrowing](../bootstrap/README.md#storage-and-borrowing) covers cleanup, nested records and scratch storage.

### Effects and storage

Slop has nine services, written as `!{io,fs,alloc,args,clock,state,parallel,env,process}`. A missing effect list infers effects, while `!{}` allows none. Calls count transitively. If an edit prints, changes a `Vec` or builds text, update or remove the effect list there and in every caller that has one. Declare `type Sink = fn(u8)->Unit !{io}` to accept a named function or scoped lambda whose signature and effects fit.

The callback type sets a ceiling. When a helper infers its effects, each call counts the effects of the functions the helper might invoke. A function's explicit list always counts in full. See [one helper that sums or collects](../examples/accumulate.slop).

[Capturing a native command](../tools/testing.md#choose-a-working-directory) requires the `process` effect. To set the child's directory, use `capture_in(dir,argv,input,ms)` with an absolute executable path. [Saving a record](../bootstrap/README.md#durable-file-replacement) with `replace_durable(path,data)` requires `io`, `fs` and `alloc`. Both operations are unavailable on WASI and inside parallel file visitors.

`env_value("NAME")` needs `env` and `alloc` and returns raw bytes. Use `input_chunk` for short reads from a pipe and `flush_stdout()` to make buffered output available before EOF.

`skip_range(src,i,lo,hi)` skips bytes from `lo` through `hi` and returns the index of the first other one, or `src.len`.

`mark_byte(src,i,c)` and `mark_any(src,i,set)` compare 64 bytes at once and return a `u64`. Bit `k` is on if `src[i+k]` is the byte `c` or one of the bytes in `set`. Bits past the end stay off. An offset past the end stops the program. `trailing_zeros(m)` takes a `u64` and gives the position of its lowest bit that is on, or 64 if none are on. `m&(m-%1)` turns that bit off, so a loop can visit one mark after another.

[`sum_chunks(data,10,0,level,locate)`](../examples/log_offsets.slop) sums a named visitor's `usize` results. It passes immutable context, a chunk ending at a record boundary and the starting byte offset. Callback output keeps its input order. Allow `alloc`, `parallel` and the [visitor's effects](../bootstrap/README.md#streams-files-and-workers).

[`try_sum_chunks(src,10,jobs,10,count)`](../examples/contracts/supervised_count.slop) runs a pure visitor in worker processes. Match `Ok(total)` for a complete sum and `Err(at)` for the first unconfirmed byte offset. Allow `io`, `alloc`, `clock`, `state`, `parallel` and `process`. Both chunk operations require a native target.

`run_copies(n,replies,ends,ctx,work)` calls `fn work(ctx:T,i:usize)->Bytes` for each `i<n` in its own copy of the program. The caller gets the replies in order. On failure, the call returns `false` and leaves both output buffers unchanged. Other changes stay in each copy unless you use [`heap_share`](../bootstrap/README.md#build-one-result-together). Allow `alloc`, `parallel`, `process` and the visitor's effects. It needs a native target and `--no-verify`. See [what a copy can do](../bootstrap/README.md#copies-of-a-program).

Start with `let mut data=byte_vec()` or `let mut data=Vec[u8]()`. Both support `vec_push(mut data,65)`, `vec_extend(mut data,"BC")`, `data.len`, `vec_len(data)`, `vec_clear(mut data)` and `vec_view(data)`. Both also provide `push`, `pop`, `set`, `clear`, and `view` methods, as in `data.push(65)`. Extend from another byte vector or a range of it with `vec_extend(mut data,other[lo..hi])`. A view prevents mutation and moves until its last use.

`vec_bytes(data)` copies the bytes into the current `scratch` block or, outside one, into storage that lasts for the whole program. For repeated reads, lend the vector directly. The two owner types remain distinct for `move`, returns and writable parameters. A `Buffer` is a separate, shared handle. Both vector types release their storage on normal scope exits, loop jumps, early returns and `?`. Fatal traps terminate the process.

Use `in data:ByteVec` for a read-only loan or `mut data:ByteVec` for exclusive access. Shared `Buffer`, `Words`, `WordMap` and `Strings` last for the current [`scratch { ... }` block](../bootstrap/README.md#storage-and-borrowing) or the process lifetime. Keep temporary bytes inside that block. A flat record whose fields are all integers, `f64` or `Bool` can cross the boundary. See [the streaming example](../examples/check_utf8.slop).

See [unhex](../examples/unhex.slop) and [read_sizes](../examples/read_sizes.slop).

## Contracts over byte sequences

A verified `main(in src:[u8])` can read arbitrary bytes. In a specification or invariant, `all(0,n,|i| src[i]!=10)` means there is no newline before `n`. Prove `n<=src.len` before using that condition. See [the full search proof](../examples/contracts/README.md#prove-a-search-over-binary-input) and [modeled byte operations](verification.md#byte-strings-and-bounded-quantifiers).

## Proof calls

Use a [pure helper](verification.md#proof-calls) in a contract or proof statement if its `ensures` defines `out` by equality. The helper must be non-generic and return an integer or Boolean. It can take integers, Booleans, `Bytes` and [read-only integer slices](../examples/contracts/README.md#read-a-slice-in-a-proof). The verifier checks its preconditions wherever the equation applies. Try the [page counter](../examples/contracts/README.md#reuse-a-verified-helper).

For a count, a sum or anything else that builds up, use a [function that calls itself](verification.md#recursive-functions-in-contracts). Its body is its meaning, so it needs no `ensures`. Give it a `decreases` measure and drop the last element at each step, as in `yes(votes[0..votes.len-1])`. The [parcel walkthrough](../examples/contracts/README.md#say-what-a-loop-adds-up) has another example.

```slop
fn yes(in votes:[u8])->usize
  decreases votes.len
= if votes.len==0 then 0 else yes(votes[0..votes.len-1])+(if votes[votes.len-1]==1 then 1 else 0)

pub fn quorum(in votes:[u8],need:u32)->Bool
  ensures out==(yes(votes)>=need)
= {
  let mut n=0
  for i in 0..votes.len
    invariant n==yes(votes[0..i]) {
    if votes[i]==1 { n=n+1 }
  }
  n>=usize(need)
}
```

Write [`prove split_fits(n)`](verification.md#lemmas) to apply a verified lemma. A lemma is a pure, non-generic `Unit` function with an `ensures` clause. It accepts the same inputs as a proof helper. The [binary search](../examples/contracts/README.md#prove-a-lemma-once) uses one to show that its midpoint stays inside a nonempty range.

## Focus proofs

Use `./slop focus NAME --file FILE --prove` with [Python and Z3](../docs/development.md#development-setup). The selected function needs an `ensures` clause. Keep `requires` and `ensures` fixed during a repair. Use `old(place)` for entry values and `out` for a result. Join conditions with `&&`, since `x>=1 & x<=9` is an error. The verifier checks signed and unsigned integers, Booleans, plain records and calls across modules, including [recursion](verification.md#induction-and-termination). See the [supported operations](verification.md#what-focus-proves-today) and [payment example](../examples/contracts/payment.slop). This command emits no C.

Focus can check the [explicit overflow policies](#choose-an-overflow-policy) on signed and unsigned integers. [Both factors can vary](verification.md#variable-operands). Write the contract in mathematical integers, and use `match out` to specify both outcomes. The [charge example](../examples/contracts/charge.slop) propagates an error with `?` before adding a fee.

For [signed arithmetic](verification.md#signed-arithmetic), use `i16.min`, `i16.max` or the bounds of another integer type. In a contract, `/` rounds down. Use `trunc_div(x,10)` and `trunc_rem(x,10)` for the quotient and remainder a body computes with `x/10` and `x%10`.

Use exhaustive matches in contracts for [custom tagged unions](verification.md#user-defined-tagged-unions). For example, `Missing | Offline => out == Unknown` can cover both cases without a payload. [Classify a reading](../tools/focus.md#prove-a-custom-variant) to try it.

## Scalar lab

The [lab](lab.md) checks **one function per file**. Keep [`mid.slop`](../examples/mid.slop) and [`transfer.slop`](../examples/transfer.slop) separate. For a native program with contracts, use [`slop check`](verification.md#verified-builds).

```slop
fn mid(lo hi:u32)->u32
  requires lo <= hi
  ensures out == (lo+hi)/2
= lo+(hi-lo)/2
```

```slop
fn transfer(mut src dst:u32,n:u32)->Unit
  requires n <= src && dst+n <= u32.max
  ensures src == old(src)-n && dst == old(dst)+n
= {
  src = src-n
  dst = dst+n
}
```

- The lab checks `u32` inputs and a `u32` or `Unit` result. It assumes distinct mutable inputs. Calls, loops and collections are outside this experiment.
- Contracts use mathematical integers. `out` denotes the result and `old(x)` denotes entry state. Every intermediate in the executed body must fit `u32`.
- Use `if p then a else b` for a value. A block of assignments to `mut` parameters returns `Unit`. Try [repairing the midpoint](../docs/development.md#try-a-repair).

## Proposed syntax

The [working `first`](../examples/pipeline.slop) uses `T:Copy` to read from a typed slice. The [proof example](../examples/contracts/generic_first.slop) adds the `ensures` clause from the [language design](language.md#reading-a-definition). Focus checks both concrete callers.

[Verified builds](verification.md#verified-builds) require a proof for direct arithmetic in the supported subset. Native programs [drop the overflow checks that a proof rules out](verification.md#dropping-overflow-checks) and keep their other [runtime checks](../bootstrap/README.md#runtime-checks). If Slop can't prove the whole program, `--partial` does this for the [functions it can prove on their own](verification.md#proving-one-function-at-a-time).
