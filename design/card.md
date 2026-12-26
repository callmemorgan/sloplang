# Slop language card

For a runnable program on `main`, use the [native compiler](#native-compiler) section. The [scalar lab](#scalar-lab) and the [design proposal](#proposed-syntax) use different rules. See the [example index](../examples/README.md) for complete files.

For a body-only edit, use ASCII and return just the expression after `=`. Keep the signature and any contract fixed. Use [Focus](../tools/focus.md) to check the result in memory.

## Native compiler

[Overflow](#choose-an-overflow-policy) · [Generics](#generics) · [Vectors](#growable-vectors) · [Slices](#typed-slices) · [Writable slices](#writable-slices) · [Owned fields](#records-with-owned-fields) · [Effects](#effects-and-storage)

Give every named function a signature, such as `fn add(x y:usize)->usize = x+y`. Put `=` before every body, including a block. Blocks use braces, one statement per line, no semicolons, and a final expression for the result. Bind and update variables with `let n = 0`, `let mut n = 0` and `n = n+1`.

Start with `Bool`, `usize`, `u8`, `Bytes` and `Unit`. Quoted UTF-8 is `Bytes`. `s.len` counts bytes and `s[i]` yields `u8`. Use `contains(Bytes,u8)->Bool` for membership, `starts_with(Bytes,usize,Bytes)->Bool` for a prefix at a byte offset and `widen(u8)->usize`. Native indexing and unsigned arithmetic keep runtime checks except in [selected ranges and guards](../bootstrap/README.md#runtime-checks). In a native program, [proved functions](verification.md#dropping-overflow-checks) drop theirs on `+`, `-` and `*`.

Use `i8`, `i16`, `i32`, `i64`, `isize` and their unsigned counterparts. `usize` and `isize` use the native compiler width or 32 bits on WASI. An integer literal defaults to `usize` and a negative one defaults to `i64`. Context can set the type. For example, write `let x:i8 = -128` or `let mut n:u16 = 256`. With `use std.option.{Option}`, you can write `let v:Option[Bytes] = None`.

Ordinary integer arithmetic and conversions are checked. Convert explicitly with `i32(x)`. Use `print_num` for an integer followed by a newline or `write_num` for the digits alone. Runtime errors exit with status 2. [Recursion limits](../bootstrap/README.md#runtime-checks) apply to active calls in cycles and to functions that invoke callbacks.

Decimal literals like `1.25` and `5e-3` have type `f64`. Slop never mixes them implicitly, so write `real(1)+0.5`. Use `parse_real("12.5ms")` to read a prefix and `real_end` to find where it ended. Check `real_fits` before `real_uint`.

Use `fn main()->Unit` to read only on request or `fn main(in src:[u8])->Unit = print_bytes(src)` to read through EOF and echo the raw bytes. Either form may return `usize` for an exit status. The automatic input limit is 16 MiB by default. To read [numbers and lines](../GUIDE.md#read-numbers-and-lines) from the whole input, import `parse_nums` from `std.parse` or `next_line` from `std.lines`. `print_bytes` adds no newline. `print_line` and `print_num` each add one. `utf8_error(src)` returns the first invalid byte offset or `src.len` on success. `report_error("bad input",offset)` writes to stderr and leaves the exit status to the program.

`argc()` counts user arguments, `arg(0)` returns the first one, and `stdin_chunk(65536)` reads up to 64 KiB, returning empty at EOF. For files see [std.io](../std/io.slop) and [stream cursors](../bootstrap/README.md#streams-files-and-workers).

### Control flow and calls

Write `if p then a else b` for a value. For a conditional statement use `if p { ... }`, optionally followed by `else { ... }` or `else if ...`. The condition runs once and names stay inside the block. Both `&&` and `||` short-circuit. A `for i in lo..hi { ... }` loop excludes `hi` and skips reversed bounds. If both caller and callee declare `self` first, omitting `self` at the call site inserts it first. `contains` and `starts_with` opt in too.

```slop
fn square(n:usize)->usize = {
  n*n
}
fn main()->Unit = print_num(square(7))
```

Use `while p decreases n { ... }` with a measure that falls on each completed iteration. Both `for` and `while` support `break` and `continue`. Exit a function early with `return value` or `return ()`. Use braces around a conditional return, as in `if done { return 0 }`. A local name cannot shadow an active binding.

Use [`prove condition`](verification.md#local-proof-statements) inside a block to check a fact at that point. Slop checks every path that reaches it and emits no runtime instructions for the statement. Use [`assert(ok,message)`](verification.md#runtime-assertions) to keep a check in executable code even with `--no-verify`. Both arguments are evaluated even when the check passes. Use `ensures` for facts callers need.

Write [`ghost saved = x`](verification.md#proof-snapshots) to remember the value of `x` at that line. Later proof statements and loop invariants can use `saved` until the block ends. `old(x)` always refers to function entry.

Write `while p invariant rule decreases n { ... }` or `for i in lo..hi invariant rule { ... }`. You can repeat `invariant` for independent facts. In a recursive function, add `decreases n` before `=`. See [how Slop checks termination](verification.md#induction-and-termination).

Write `x |> f(y)` for `f(x,y)` or `x |> f` for `f(x)`. Each input runs once, before the other arguments. A chain can continue on a new line starting with `|>`. Use parentheses in `(x |> f)==0`. Use `x |> parse()?` to propagate a failed result.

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

A fallible operator returns `Ok(value)` when the answer fits. Postfix `?` propagates the first error. In `charge`, an overflowing multiplication skips the addition. Use [the standard marker](../std/arithmetic.slop) to share the same error type across files. A standalone program may declare `type Overflow = Overflow`. Like other sum types, `Overflow` types declared in separate files are distinct.

To replace the error with a row number, [map the error](../examples/sum_even.slop) with `map_error(sum +? x,|e| At(i))`. Each operand runs once, left to right. The operators also work on signed integers. For example, `i8(127)+%1` gives `-128`. Division, remainder, unary minus and conversions keep their usual checks.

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

[The permissions example](../examples/permissions.slop) tests and clears the bits in a file mode. [Prove a change to flags](../GUIDE.md#prove-a-change-to-flags) shows how to check the bit pattern and prove that a shift count is in range.

### Tagged unions and records

Each variant holds one copyable value, such as a record or another finite union, or no payload. Construct an empty case with `Pending` or `Pending()`.

```slop
type Reply = Ok(usize) | Failed(Bytes) | Pending

fn score(r:Reply)->usize = match r {
  Ok(n) => n,
  Failed(message) => message.len,
  Pending => 0
}
```

Use `match` as a statement, as the final result of a function or arm, to set a local or [inside an expression](../GUIDE.md#use-a-match-in-an-expression). Cover each variant exactly once. Cases without payloads can [share a body](../GUIDE.md#compare-values-and-share-a-match-arm), as in `Offline | TimedOut => 0`. A payload name is immutable and stays in scope until the end of its arm. Start it with a lowercase letter or an underscore. A pattern cannot test the payload itself, so `Just(Red)` is an error. To test the value inside, match on it again within the arm, as in `Just(c) => match c { Red => 1, Blue => 0 }`.

In an [ordinary program](../examples/adjust.slop), write `let value = match reading { None => 0, Some(n) => n }`. The subject runs once. One arm supplies the value. All arms that produce a value must agree on its type. Add an annotation such as `let value:i16 = …` when inference needs help. A match inside an expression or binding cannot produce an owner, view or callback. Write `(match reading { None => 0, Some(n) => n }) +? bias` to use it as an operand.

Declare a record with `type ByteOffset = {raw:usize}` and construct a value with `ByteOffset(7)`. Each declaration creates a distinct type. Pass fields in declaration order and read them with dot access such as `line.end.raw`. You can reassign a whole mutable copyable binding or pass a field to a writable parameter. Recursive layouts are unsupported.

Use `==` and `!=` for plain values of the same concrete type. Records compare field by field, tagged unions by case and active payload, and bytes by content. Plain generic instances and `Result` work too. Owners, views, callbacks and shared resource handles rule out comparison.

Writable Slop parameters require the `state` effect and an explicit writable local or field. `transfer(mut p.left,mut p.right,3)` is valid for distinct fields. Once a writable argument starts, later arguments cannot access overlapping places.

### Return a value from a `mut` function

A function with a writable parameter can also return a value. This reader returns whether the next byte matched and moves past it.

```slop
fn accept(src:Bytes,mut at:usize,c:u8)->Bool = {
  let found=at<src.len && src[at]==c
  if found { at=at+1 }
  found
}
```

You can call it anywhere an expression fits, such as `while accept(src,mut at,43) decreases src.len-at { … }`. Operands run from left to right. In `at + number(src,mut at)`, the first `at` keeps its value from before the call.

Every exit from the function updates the caller's variable, including an early `return` and an error passed on by `?`. If you don't need the result, bind it with `let ignored = accept(src,mut at,43)`.

An index or slice bound cannot write to the value being read, so `s[take(mut s)]` is an error. See the [calculator](../examples/calculator.slop) for a longer example. To [prove the reader](../GUIDE.md#prove-a-cursor-update), describe the returned value with `out` and the starting position with `old(at)`.

### Modules and errors

For local modules, put `use` before declarations. Export with `pub fn` or `pub type`. Importing a type includes its public constructors. Only the entry file declares `main`. The [first line example](../examples/first_line.slop) shares these span types with the compiler. Use `--root .` to resolve project imports from the repository root. [`std.*` imports](../bootstrap/README.md#standard-library-root) use the bundled library unless you select a trusted one with `--std-root DIR`.

Modules can import each other, directly or through other files. In [the nested list example](../examples/nested.slop), [items](../examples/nested/item.slop) can be lists and [lists](../examples/nested/list.slop) hold items. [The tree reader](../GUIDE.md#prove-recursion-across-files) shows how to prove that calls between two modules terminate. A module cannot import itself. Types can refer to each other across files, but two records still cannot contain each other.

```slop
use compiler.positions.{FileId,ByteOffset,Span}
fn main()->Unit = {
  let line = Span(FileId(0),ByteOffset(2),ByteOffset(5))
  print_num(line.end.raw-line.start.raw)
}
```

Use `pub type Status = private {code:u32}` to keep construction in one module. Callers can read `s.code` and replace a whole value. Fields are read-only everywhere, even inside the module. Use plain values for these fields. See [the status example](../examples/status.slop).

Import `FileError` with `use std.io.{FileError}`. Use `Result[usize,FileError]` with `Ok(n)` or `Err(e)`. A postfix `?` unwraps a success value or returns the same error payload. `Result[Unit,E]` accepts `Ok()` and matches `Ok` without a binding. Proof contracts remain outside the native backend.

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

Import `open_regular`, `read_link` and `InspectError` from [std.inspect](../std/inspect.slop). A file cursor and a link's raw target are separate requests. Neither follows symlinks. Use `read_regular(path,limit)` with `ReadError` to check and keep a file's bytes within a limit. Regular reads need Linux procfs. See [the guide](../GUIDE.md#inspect-a-file-or-link-on-linux) and [error cases](../bootstrap/README.md#inspect-files-and-links).

### Write a new file on Linux

Import `copy_new`, `CopyError` and `CreateError` from [std.fs](../std/fs.slop). `copy_new(source,destination)` returns `Result[Unit,CopyError]` and uses `!{io,fs,alloc,state}`. Use `"-"` as the source for stdin. The destination must be a new path in a trusted local directory.

Use `create_new(path)` for custom output. Write to the returned `NewFile` with `write_chunk(file,data)`, then call `finish_new(file)` or `cancel_new(file)`. Copies of the handle share one file. On `CreationUnknown`, inspect the destination before deciding whether to retry. See [the failure rules](../bootstrap/README.md#create-a-file-without-replacing-one) and [the copy example](../examples/copy_file.slop).

### Generics

Give a function, record, tagged union or callback one or more comma-separated type parameters.

```slop
type Option[T] = None | Some(T)
type Pair[A,B] = {first:A,second:B}
type Transform[A,B] = fn(A)->B !{}
fn identity[T](x:T)->T = x
```

Slop infers type arguments from the expected result, other arguments and named callback signatures. If the type is unclear, write it out with `None[usize]()` or `Pair[u8,Bytes](65,"A")`. A callback argument can be a concrete named function, a forwarded callback or a [scoped lambda](#scoped-lambdas) with compatible effects.

Import the [standard helpers](../examples/generics.slop) with `use std.option.{Option,map,unwrap_or}`, `use std.pair.{Pair,swap}` or `use std.result.{map_ok,map_error,and_then}`. The compiler checks each concrete specialization. An unused generic function body can still have type errors.

Records and functions can specialize on owned types. For `type Box[T] = {value:T}`, a `Box[usize]` stays copyable while a `Box[Vec[usize]]` owns its vector. A function can borrow an owned value with `in` or `mut`, or return a fresh or moved one. Ordinary union payloads and callbacks still require copyable values. Views, scoped callbacks and `Unit` cannot fill a user-defined type parameter. Built-in `Result` also permits `Unit`, `ByteVec`, `Vec[T]` and owning records as its success type. Recursive layouts are unsupported.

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

Without `static`, a callback can [capture local values](#scoped-lambdas) but only lasts for the call that receives it. [Prove a stored call](../GUIDE.md#prove-a-stored-call) by describing the input each function accepts. In a contract, `step==up` tests which declaration `step` refers to. You can also [prove a change to a vector of functions](../GUIDE.md#replace-one-stored-function). [The commands example](../examples/commands.slop) uses a vector of records outside the current proof rules, so run that example with `--no-verify`.

### Growable vectors

Create an owned vector with `let mut ids = Vec[NodeId]()`. Call methods on a named vector. [The compiler](../compiler/templates.slop) uses this to track generic declarations.

| Operation | Meaning | Required effects |
| --- | --- | --- |
| `Vec[T]()` | Start empty | `alloc` |
| `ids.push(NodeId(7))` | Append an element | `alloc,state` |
| `ids.len` and `ids[i]` | Read the length or an element. Indexing copies a plain value and borrows an owner. | None |
| `ids.set(i, NodeId(9))` | Replace an existing element | `state` |
| `ids.pop()` | Remove and return the last element | `state` |
| `ids.clear()` | Empty the vector and keep its capacity | `state` |
| `let w = ids.view()` | Borrow the contents for `w.len` and `w[i]` | None |

A view prevents writes and moves until its last use. Reading a view of that view counts as a use, and so does a contract or `prove` that mentions it. If a loop uses a view created outside it, nothing in the loop can write to the owner. A `return` or `break` after the write makes no difference. Move ownership between bindings in the same block with `let saved = move(ids)`. A function can return `move(ids)` or `Ok(move(ids))` inside `Result[Vec[T],E]`. Pass a named owner for reading with `in xs:Vec[T]`. A helper can take `mut xs:Vec[T]`, and its caller writes `mut` explicitly.

For a [`live_view` diagnostic](../tools/focus.md#find-the-view-blocking-a-write), look for the blocked operation, the view binding and the place that uses the view again. Move the write below that place, or read what you need into a local first.

These helpers take copyable elements. `head` requires at least one element. Use [`first` from `std.vec`](../std/vec.slop) to handle an empty vector.

```slop
fn append[T](mut xs:Vec[T],x:T)->Unit !{alloc,state} = xs.push(x)
fn head[T](in xs:Vec[T])->T !{} = xs[0]
```

A vector can hold plain values, other vectors, `ByteVec` buffers and records that own their fields. For a `Vec[Vec[u8]]`, transfer a row with `rows.push(move(row))` or start an empty one with `rows.push(Vec[u8]())`. Read `rows[i][j]`, write with `rows[i].push(65)` or take ownership with `let last=rows.pop()`. Indexing an owner borrows it, and each index runs once before the method arguments. Taking a view of a row keeps the whole outer vector borrowed until the last use of the view because slot indices alone never prove disjointness. Try [the transpose example](../examples/transpose.slop).

Shared resource handles, views, scoped callbacks and `Unit` cannot be elements. [Stored functions](#stored-functions) can. Out-of-bounds access and popping from an empty vector stop the program. See [the storage rules](../bootstrap/README.md#storage-and-borrowing) and [line offsets](../examples/line_offsets.slop).

For copyable element types, import the [vector helpers](../std/vec.slop) with `use std.vec.{get,first,last,extend,copy}` and `use std.option.{Option,unwrap_or}`. The read-only queries `get(xs,i)`, `first(xs)` and `last(xs)` return `Option[T]` and produce `None` for missing items. Provide a default with `unwrap_or(get(xs,i),fallback)`.

`let mut saved = copy(xs)` allocates a separate array. `extend(mut saved,xs)` appends every item in order. The two owners must be distinct. Both operations require `alloc` and `state`. They copy values, so a `Bytes` value still points to the same immutable bytes. All five helpers are ordinary Slop functions.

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

Use `in xs:[T]` in a generic helper for copyable vector elements, including `u8`. The literal spelling `in src:[u8]` keeps its original meaning of immutable `Bytes`. A range of a growable `Vec[u8]` cannot become `Bytes`. Use a generic slice helper to read it.

### Writable slices

Use `mut xs:[T]` to write into storage that the caller already has. The function can read `xs.len` and `xs[i]` and replace an element with `xs.set(i,x)`. Every index is checked. Writing needs the `state` effect.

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

Lend a whole vector with `first_line(line,mut row)` or a range with `first_line(line,mut row[4..12])`. The bounds follow the same rules as a read. The callee can't change anything outside the range, and index 0 is the first element it receives. A `mut xs:[T]` parameter takes a `Vec[T]`, a vector in a record field or another writable slice. A `ByteVec` works as a `mut dst:[u8]`. Elements need the `Copy` property. Try [the runnable example](../examples/columns.slop).

Each write goes straight to the caller's storage, so nothing is copied back. An early return keeps any writes that came before it. The loan lasts until the call returns. A writable slice can't grow or shrink. You can't store, return, move or capture one, or give it to a worker.

- Two loans from the same owner in one call are an error, even if their ranges don't overlap. A call like `swap(mut xs,i,j)` with two indices is the usual way around this.
- Read a value first if a later argument needs it. Write `let x=xs[j]` and then `xs.set(i,x)`.
- A view such as `let w=xs[0..4]` blocks writes until its last use.

You can pass a writable slice to `in xs:[T]`, or lend a range of it. You can also pass a `mut dst:[u8]` to a `Bytes` or `in src:[u8]` parameter, as in `print_line(dst)`. The bytes may change after the call, so Slop allows this only if the callee has no way to keep them. Its result has to be `Unit`, a number, a `Bool` or a vector of these. Its other parameters can have the same types or be `Bytes`, but a `mut` parameter can't be `Bytes`.

A contract can say what every element holds after the call. In `ensures`, `dst[i]` is the final element and `old(dst[i])` is the one before the call. [Verification](verification.md#writable-slices) covers slices of integers, and a WebAssembly library can [fill its caller's buffer](../GUIDE.md#write-into-your-callers-buffer). For other elements, use `--no-verify`.

### Filter and fold a vector

```slop
use std.arithmetic.{Overflow}
use std.stream.{try_fold,collect}

fn sum_even(in xs:Vec[u32])->Result[u32,Overflow] !{} =
  xs |> filter(|x| x%2==0)
     |> try_fold(0,|acc x| acc +? x)
```

In [this example](../examples/stream.slop), `filter` supplies the vector and predicate to [`std.stream`](../std/stream.slop). Import the consumer. The compiler recognizes `filter` at the call site unless your own function or callback supplies that name. Use one filter per consumer. A filter cannot be saved, returned or passed to an arbitrary function.

- `xs |> filter(keep) |> try_fold(seed,step)` calls `step(total,x)` on each hit.
- `xs |> filter(keep) |> try_fold_at(seed,step)` also passes the zero-based position in the supplied vector or slice as the third argument. Import `try_fold_at` to use it.
- `xs |> filter(keep) |> collect` returns a fresh vector in input order.

The first form also works as `try_fold(filter(xs,keep),seed,step)` or `try_fold(xs,keep,seed,step)`. The input stays borrowed while the seed runs. An error in the seed skips every callback. An error in a step stops the loop. Neither fold needs an intermediate vector. If you need type arguments, put them on the consumer, as in `try_fold[u32,u32,Overflow]`.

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

`try_send` moves the last pending item into the queue and sets `status` to `Sent`. If the queue is `Full` or `Closed`, the sender keeps the item. With an open queue and no pending item, `try_send` reports `Empty`. A capacity of zero always leaves a pending item with its sender.

`try_receive` appends the oldest item to the destination and reports `Received`. If there is nothing to receive, it reports `Empty` while the queue is open and `Closed` after it closes. Neither call blocks. Use `queued(q)` to count the waiting items. `close(mut q)` stops new sends and lets the receiver drain the queue. `stop(mut q)` closes the queue and drops any waiting items.

The queue uses two vectors. Each item moves between the vectors at most once, and moving a `ByteVec` leaves its bytes in place. Use the helpers to preserve the queue's capacity and order. Only the dispatcher touches the queue. [Child processes](../bootstrap/README.md#refill-a-process-pool) get their own input snapshots.

### Supervised workers

Use [`std.workers`](../std/workers.slop) on native Linux. A `Row` carries a `u32` tag and a `usize` value. In [the report](../examples/workers.slop) they stand for status and duration. Each child can have one batch in flight. One dispatcher handles submissions and replies.

- `start(workers,rows,handler)` returns `Result[Team,usize]`. Choose 1 through 32 processes and a positive row limit per slot. A pure `fn(Job)->Answer !{}` receives `number(job)` and can read `item(job,i)` for `i<size(job)`. Return `Value(n)` or `Failed(n)`. A handler error is still an answer.
- `reserve(team)` returns an owned `Batch` or a reason such as `Full`. Each reservation takes one slot. Use `room(b)` and `push(mut b,Row(503,137),mut ok)`. If the row does not fit, `ok` is false. Dropping an unsent batch returns its slot.
- `send(mut b,mut status)` sets `Sent(id)` and seals the batch on admission. IDs start at zero. `Empty` leaves the ticket available for filling. `Expired` means the ticket is no longer usable. `SequenceFull` means the team ran out of IDs.
- `wait(team)` returns the oldest pending receipt as `Next(r)`, or `Idle` when nothing is pending. `wait_for(team,ms)` can also return `Waiting`. Passing `0` for `ms` waits without a deadline. A timeout leaves the job pending.
- `Confirmed(answer)` means the worker published and acknowledged its answer. `Uncertain(Some(answer))` preserves a publication with a missing acknowledgement. `Uncertain(None)` means no publication reached the dispatcher. The library never resubmits a job.
- For [ordered selection](../examples/worker_filter.slop), call `start_filter(workers,rows,keep)` with a pure `fn(Row)->Bool !{}`. Use `receive(team,ms,mut hits,mut event)` to append confirmed matches to a `Vec[Hit]`. Each hit contains the batch-local `index` and `row`. A confirmed `Value(n)` gives the number of matches. Sum-only handlers need no selection bitmap.
- `cancel(team,id)` stops that worker. Drain its receipt because it might already have replied. Surviving workers can take new work. `stop(mut team)` or dropping the owner reaps all children and discards pending replies. Stopped teams return `Stopped` from waits. See [runtime limits](../bootstrap/README.md#supervised-slop-workers).

### Ordered maps

[`std.map`](../std/map.slop) implements `Map[K,V]` in Slop using two owned vectors. Use copyable keys and values. Start with [the short example](../GUIDE.md#count-items-by-name) or [count inventory from stdin](../examples/README.md#count-inventory).

One vector holds entries. The other holds a balanced search tree with a count for each subtree. Looking up a key or inserting it takes a logarithmic number of comparisons. Reading by rank also takes logarithmic time. As with other vectors, growing the storage may copy the entire array. [Measure the costs](building-slop.md#measure-a-map-on-compiler-bindings) with `make check-map`.

| Operation | Meaning | Required effects |
| --- | --- | --- |
| `empty[Bytes,usize]()` | Create an empty map with byte keys and machine-word counts | `alloc` |
| `put(mut m,key,value)` | Insert or replace a byte key and its value | `alloc,state` |
| `lookup(m,key)` | Return `Some(value)` or `None` for a missing byte key | None |
| `size(m)` | Count distinct keys | None |
| `entry_at(m,i)` | Return `Some(Entry(key,value))` at zero-based rank `i` in key order, or `None` out of range | None |
| `clear(mut m)` | Remove all entries and keep both vectors' capacity | `state` |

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

For your own key type, import `Order` and write a function with signature `fn(K,K)->Order !{}` that returns `Less`, `Equal` or `Greater`. Use the same ordering for every operation on one map. Slop checks the signature and effects. The caller must ensure the order is consistent. Keys that compare equal share one slot, and the latest write supplies both the key and the value.

Read through `in m:Map[K,V]`, write through `mut m:Map[K,V]` and transfer the owner with `move(m)`. Use the helpers to maintain the tree. Its record fields are visible and editing them directly can invalidate the index. A new key can change the rank of an existing entry. A `Bytes` value keeps its original backing storage, so [scratch lifetime checks](../bootstrap/README.md#storage-and-borrowing) apply.

### Immutable versions

Use [`std.history`](../std/history.slop) to keep several versions of a sorted map with `usize` keys and plain values. The [example](../examples/history.slop) branches twice from the same baseline. One `History[T]` owns the pages and directories. Its `opaque` declaration lets only the module see its fields and call its constructor.

- Start with `let mut h=history[Sample]()` and `let mut result=StaleVersion`. Call `publish(mut h,entries,mut result)` to copy a sorted `Vec[Entry[usize,Sample]]`. For new input, `stage(mut b,row)` into a `batch[Sample]()` and use `publish_staged(mut h,mut b,mut result)` to move the pages. A rejected batch keeps its rows. Use `staged(b)` to count them or `discard(mut b)` to start over.
- Match `Saved(v)` to get a version. `OutOfOrder(i)` gives the first duplicate or descending key's zero-based position. `HistoryFull` means the program has used every nonzero version number available at its word width.
- `revise(mut h,v,key,value,mut result)` changes an existing key or reports `MissingKey`. `refilter(mut h,v,keep,mut result)` calls a pure `keep(key,value)` once per entry. Each success creates a new version and leaves `v` intact. Both reject a stale or foreign handle with `StaleVersion`.
- `lookup(h,v,key)`, `entry_at(h,v,index)`, `size(h,v)` and `fold(h,v,seed,step)` return an `Option`. A fold visits keys in order and calls `step(total,key,value)`. Check `active(h,v)` to distinguish a retired version from a missing entry.
- `release(mut h,v)` retires the version, including copies of its handle. Calling it again does nothing. Dropping the history frees everything still live. Use `live_versions(h)` and `live_pages(h)` for counts. See the [memory comparison](../benchmarks/history/README.md) for storage that stays allocated after release.

### Records with owned fields

A [record](../examples/deltas.slop) can own its storage. For example, `type Rows[T] = {ids:Vec[T],data:ByteVec}` takes an ordinary element type and owns two buffers. Use `Rows[i16](Vec[i16](),byte_vec())` to create one. A mutable binding can call `rows.ids.push(-7)`. A view such as `let ids = rows.ids.view()` keeps that field borrowed until its last use, and a disjoint field such as `rows.data` can still change.

Pass `in rows:Rows[i16]` for reading or `mut rows:Rows[i16]` for exclusive updates. To transfer ownership, return a fresh record or use `move(rows)`. You cannot move a single field out or store a view. [Storage and borrowing](../bootstrap/README.md#storage-and-borrowing) covers cleanup, nested records and scratch storage.

### Effects and storage

Slop has nine services, written as `!{io,fs,alloc,args,clock,state,parallel,env,process}`. A missing effect list infers effects, while `!{}` allows none. Calls count transitively. Declare `type Sink = fn(u8)->Unit !{io}` to accept a named function or scoped lambda whose signature and effects fit.

The callback type sets a ceiling. When a helper infers its effects, each call counts the effects of the functions the helper might invoke, including through another helper. A function's explicit list always counts in full. An unused callback must still fit its type. See [one helper that sums or collects](../examples/accumulate.slop).

[Capturing a native command](../tools/testing.md#choose-a-working-directory) requires the `process` effect. To set the child's directory, use `capture_in(dir,argv,input,ms)` with an absolute executable path. [Saving a record](../bootstrap/README.md#durable-file-replacement) with `replace_durable(path,data)` requires `io`, `fs` and `alloc`. Both operations are unavailable on WASI and inside parallel file visitors.

`env_value("NAME")` needs `env` and `alloc` and returns raw bytes. Use `input_chunk` for short reads from a pipe and `flush_stdout()` to make buffered output available before EOF.

`skip_range(src,i,lo,hi)` skips contiguous bytes within an inclusive unsigned byte interval and returns the first outside index, or `src.len` if it reaches the end. A reversed interval consumes nothing.

`mark_byte(src,i,c)` and `mark_any(src,i,set)` compare 64 bytes at once and return a `u64`. Bit `k` is on if `src[i+k]` is the byte `c` or one of the bytes in `set`. Bits past the end stay off. An offset past the end stops the program. `trailing_zeros(m)` takes a `u64` and gives the position of its lowest bit that is on, or 64 if none are on. `m&(m-%1)` turns that bit off, so a loop can visit one mark after another.

[`sum_chunks(data,10,0,level,locate)`](../examples/log_offsets.slop) sums a named visitor's `usize` results. It passes immutable context, a chunk ending at a record boundary and the starting byte offset. Callback output keeps its input order. Allow `alloc`, `parallel` and the [visitor's effects](../bootstrap/README.md#streams-files-and-workers).

[`try_sum_chunks(src,10,jobs,10,count)`](../examples/contracts/supervised_count.slop) runs a pure visitor in worker processes. Match `Ok(total)` for a complete sum and `Err(at)` for the first unconfirmed byte offset. Allow `io`, `alloc`, `clock`, `state`, `parallel` and `process`. Both chunk operations require a native target.

`run_copies(n,replies,ends,ctx,work)` calls `fn work(ctx:T,i:usize)->Bytes` for each `i<n` in its own copy of the program. A copy starts with everything in memory, including maps and buffers, and its changes never reach the caller unless [`heap_share`](../bootstrap/README.md#build-one-result-together) is in effect. On `true`, the replies are appended to the buffer `replies` in order and each reply's end position is pushed to the `Words` value `ends`. On `false`, neither changes. Allow `alloc`, `parallel`, `process` and the visitor's effects. It needs a native target and `--no-verify`. See [what a copy can do](../bootstrap/README.md#copies-of-a-program).

`let mut data = byte_vec()` gives one owner. Append with `vec_push(mut data,65)`. Read without copying with `let view = vec_view(data)` and `print_view(view)`. A view prevents mutation and moves until its last use. `move(data)` hands off ownership at the same block level or returns it, including `Ok(move(data))` in `Result[ByteVec,E]`. Use `vec_bytes(data)` for a lasting snapshot. A `Buffer` is a separate, shared handle. `ByteVec` cleanup runs on normal scope exits, loop jumps, early returns and `?`. Fatal traps terminate the process.

Use `in data:ByteVec` for a read-only loan or `mut data:ByteVec` for exclusive access. Shared `Buffer`, `Words`, `WordMap` and `Strings` last for the current [`scratch { ... }` block](../bootstrap/README.md#storage-and-borrowing) or the process lifetime. Keep temporary bytes inside that block. A flat record whose fields are all integers, `f64` or `Bool` can cross the boundary. See [the streaming example](../examples/check_utf8.slop).

See [unhex](../examples/unhex.slop) and [read_sizes](../examples/read_sizes.slop). From the repository root, `printf '41 0a' | ./slop run --no-verify --root . examples/unhex.slop` prints `A`.

## Contracts over byte sequences

A verified `main(in src:[u8])` can read arbitrary bytes. In a specification or invariant, `all(0,n,|i| src[i]!=10)` means there is no newline before `n`. Prove `n<=src.len` before using that condition. See [the full search proof](../GUIDE.md#prove-a-search-over-binary-input) and [modeled byte operations](verification.md#byte-strings-and-bounded-quantifiers).

## Proof calls

Use a [pure helper](verification.md#proof-calls) in a contract or proof statement if its `ensures` defines `out` by equality. The helper must be non-generic and return an integer or Boolean. It can take integers, Booleans, `Bytes` and [read-only integer slices](../GUIDE.md#read-a-slice-in-a-proof). The verifier checks its preconditions wherever the equation applies. Try the [page counter](../GUIDE.md#reuse-a-verified-helper).

Write [`prove split_fits(n)`](verification.md#lemmas) to apply a verified lemma. A lemma is a pure, non-generic `Unit` function with an `ensures` clause. It accepts the same inputs as a proof helper. The [binary search](../GUIDE.md#prove-a-lemma-once) uses one to show that its midpoint stays inside a nonempty range.

## Focus proofs

Use `./slop focus NAME --file FILE --prove` with [Python and Z3](../GUIDE.md#development-setup). The selected function needs an `ensures` clause. Keep `requires` and `ensures` fixed during a repair. Use `old(place)` for entry values and `out` for a result. Join conditions with `&&`, since `x>=1 & x<=9` is an error. The verifier checks signed and unsigned integers, Booleans, plain records and calls across modules, including [recursion](verification.md#induction-and-termination). See the [supported operations](verification.md#what-focus-proves-today) and [payment example](../examples/contracts/payment.slop). This command emits no C.

Focus can check the [explicit overflow policies](#choose-an-overflow-policy) on signed and unsigned integers. [Both factors can vary](verification.md#variable-operands). Write the contract in mathematical integers, and use `match out` to specify both outcomes. The [charge example](../examples/contracts/charge.slop) propagates an error with `?` before adding a fee.

For [signed arithmetic](verification.md#signed-arithmetic), use `i16.min`, `i16.max` or the bounds of another integer type. In a contract, `/` rounds down. Use `trunc_div(x,10)` and `trunc_rem(x,10)` for the quotient and remainder a body computes with `x/10` and `x%10`.

Use exhaustive matches in contracts for [custom tagged unions](verification.md#user-defined-tagged-unions). For example, `Missing | Offline => out == Unknown` can cover both cases without a payload. [Classify a reading](../tools/focus.md#prove-a-custom-variant) to try it.

## Scalar lab

The [lab](lab.md) checks **one function per file**. Keep [`mid.slop`](../examples/mid.slop) and [`transfer.slop`](../examples/transfer.slop) separate. The ordinary compiler rejects `requires` and `ensures`.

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
- Use `if p then a else b` for a value. A block of assignments to `mut` parameters returns `Unit`. Try [repairing the midpoint](../GUIDE.md#try-a-repair).

## Proposed syntax

The [working `first`](../examples/pipeline.slop) uses `T:Copy` to read from a typed slice. The [proof example](../examples/contracts/generic_first.slop) adds the `ensures` clause from the [language design](language.md#reading-a-definition). Focus checks both concrete callers.

[Verified builds](verification.md#verified-builds) require a proof for direct arithmetic in the supported subset. Native programs [drop the overflow checks that a proof rules out](verification.md#dropping-overflow-checks) and keep their other [runtime checks](../bootstrap/README.md#runtime-checks). If Slop can't prove the whole program, `--partial` does this for the [functions it can prove on their own](verification.md#proving-one-function-at-a-time).
