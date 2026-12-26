# Slop language and tools guide

Start with a program that counts digits in piped input. Then try [tagged unions](#handle-every-possible-reply), [vectors](#growable-vectors) and [modules](#share-types-between-files). The examples here use the native compiler on `main` unless marked as experiments.

[Example index](examples/README.md) · [Syntax reference](design/card.md#native-compiler) · [Standard library](#standard-library) · [Focus](tools/focus.md) · [Formatter](tools/fmt.md) · [Find uses](tools/refs.md) · [Rename](tools/rename.md) · [Holes](tools/holes.md) · [Coverage](tools/cover.md) · [Receipts](tools/receipt.md) · [Changes](tools/changes.md) · [MCP server](tools/mcp.md) · [Editors](tools/lsp.md) · [Testing](tools/testing.md)

## Build and run

On Linux, install GNU Make, a C11 compiler named `cc`, standard shell tools and either `sha256sum` or `shasum`. Run the commands in this guide from the repository root. The compiler itself builds offline. **Slop verifies programs by default.** [Install the solver](#verify-a-program-before-you-run-it) for verified builds. The examples below use `--no-verify` when they need features outside the proof rules.

```sh
make check
python3 -m venv .venv
.venv/bin/python -m pip install -r lab/verification-requirements.txt
./slop run examples/contracts/hello.slop
```

`make check` builds the compiler, compares two successive generations of C and runs the [example suite](examples/tests.tsv) plus the outline and Focus checks. The final command checks [the greeting](#prove-what-a-program-prints) and prints `Hello from Slop!`. Run `./slop --help` for the available commands or `./slop guide` for [the language in one document](design/short-guide.md).

If you checked out a release tag, use the guide that came with it. The [changelog](CHANGELOG.md) explains which commands and features came after `v0.1.0`.

### Apple Silicon

On an Apple Silicon Mac, install the Xcode Command Line Tools and run `make check` from the repository root. You can build the compiler and run all 40 examples without Python. For verification, use Python 3.11 or later with the virtual environment above.

To check the seed, the eight [command-line tools](apps/README.md) and the TypeScript front end, run these commands.

```sh
make bootstrap verify-seed check check-apps
make build/sts
```

`make build/sts` uses Python to replay the saved proofs for UTF-8 decoding and source positions. The rest of the TypeScript front end builds with `--no-verify`.

The [macOS test notes](bootstrap/README.md#testing-on-apple-silicon) cover optional dependencies and Linux-only checks. Source verification and WebAssembly proofs work on Apple Silicon. Checking the instructions in a native executable or shared library still requires Linux x86-64.

## Read a Slop function

Save this program as `build/digits.slop` for the exercise. The `build/` directory is temporary, so keep work you want to save elsewhere.

```slop
fn count_digits(src:Bytes)->usize = {
  let mut count = 0
  for i in 0..src.len {
    if contains("0123456789",src[i]) {
      count = count+1
    }
  }
  count
}

fn main(in src:[u8])->Unit = print_num(count_digits(src))
```

```sh
./slop check --no-verify build/digits.slop
printf 'room 42, level 3\n' | ./slop run --no-verify build/digits.slop
```

The program prints `3`. It counts the two digits in `42` and the one in `3`.

- `fn count_digits(src:Bytes)->usize` takes a byte sequence and returns an unsigned integer. The `=` introduces the function body, even when the body is a block.
- `let` creates a binding. `mut` lets you change its value. The last expression in the block, `count`, is the result.
- `0..src.len` visits every byte index once, starting at zero and stopping before the length. For empty input, the loop runs zero times.
- `contains` looks for one byte in a byte sequence. This example recognizes ASCII digits. A UTF-8 character can take several bytes.
- `main` is the entry point. `in src:[u8]` gives it read-only access to stdin. `print_num` prints a number and a newline. `Unit` means there is no value to return.

`./slop check` checks the source without linking or running it. `./slop run` also compiles, links and runs your program. To keep an executable, use `build`.

```sh
./slop build --no-verify build/digits.slop -o build/digits
printf 'no digits' | ./build/digits
```

This time the answer is `0`. Use `./slop test --no-verify --jobs 4` to run the repository's [example suite](examples/tests.tsv), or [write a suite](tools/testing.md#write-a-suite) for your own program. To find out what your tests miss, run `./slop cover --suite tests.tsv --root .`. It lists the [branches that no test runs](tools/cover.md).

`./slop run` passes each Ctrl-C to your program once and cleans up the temporary build directory when it exits. It keeps file descriptors 3, 8 and 9 for itself, so your program can't inherit those. For background jobs, the launcher can restore interrupt and quit signals with GNU `env`, or with the system Perl on macOS. When that support is unavailable, shells that leave those signals ignored may need to stop the job with `SIGTERM`.

## Pipe data into Slop

This one-line program copies raw input to standard output without adding a newline.

```slop
fn main(in src:[u8])->Unit = print_bytes(src)
```

When `main` takes `in src:[u8]`, the [driver](bootstrap/README.md#standard-input) reads through EOF with a default limit of 16 MiB. A zero-argument `main` reads only when you ask, for example with `stdin_chunk(65536)`. Either form can return `Unit` or a `usize` exit status.

```sh
printf 'one two\nthree' | ./slop run --no-verify examples/wc.slop
./slop outline < examples/reply.slop
```

[wc](examples/wc.slop) prints `lines 1`, `words 3` and `bytes 13` on separate lines. It counts newline bytes and treats ASCII whitespace as word separators.

The [outline tool](tools/outline.slop) lists each top-level function name, a tab and the zero-based byte offset of its `fn`. It shares the compiler's tokenizer, skips strings and comments and rejects invalid UTF-8 or lexical errors before printing. It leaves syntax validation to the parser. After `make check`, the executable `build/slop-outline` runs on its own without a compiler or Python.

Run `./slop fmt FILE` to give a file consistent spacing and indentation, or add `--diff` to see the changes first. The [formatter](tools/fmt.md) keeps every token, comment and line break.

To rename a function, type, field or local everywhere it's used, run `./slop rename OLD NEW --file FILE`. Add `--preview` to see the changes first. The [rename tool](tools/rename.md) follows scopes, types and imports, so other things with the same name stay as they are.

To see where a name is used without changing anything, run `./slop refs FILE --symbol NAME`. Add `--callers` for a list of the functions that use it. [More about finding uses](tools/refs.md).

If you don't know what to write next, put `_` there and run `./slop holes FILE`. It shows [which type the place needs and what fits](tools/holes.md).

```sh
printf 'INFO\nERROR disk\nWARN ERROR\nERROR' | ./slop run --no-verify examples/log_offsets.slop
```

[The log example](examples/log_offsets.slop) prints `5`, `27` and `errors 2` on separate lines. The first two numbers are byte offsets for rows that start with `ERROR` as a word. It uses [`sum_chunks`](bootstrap/README.md#streams-files-and-workers), which can process large inputs in parallel while keeping output in source order.

## Pass an inline callback

```sh
./slop run --no-verify examples/threshold.slop
./slop focus slow --file examples/threshold.slop --at 8 --json
```

The [example](examples/threshold.slop) prints `8`, `5` and `0`. It runs the same checked fold with three minimum durations. Focus shows that only the selector captures `minimum`. Both callbacks are pure. The [language card](design/card.md#scoped-lambdas) explains when to use an inline callback.

## Filter while reading a vector

```sh
./slop run --no-verify examples/stream.slop
./slop focus sum_even --file examples/stream.slop --at 7 --json
```

[This program](examples/stream.slop) uses `filter` twice. The first call adds even numbers without building a list. The second asks `collect` to return a new vector. [The consumer](design/card.md#filter-and-fold-a-vector) determines how long the input stays borrowed.

## Handle overflow

```sh
./slop run --no-verify examples/sum_even.slop
./slop focus sum_even --file examples/sum_even.slop --at 93 --json
```

The [example](examples/sum_even.slop) prints `6` and then `overflow at row 3`. Focus shows that `sum +? x` adds two `u32` values and returns a result with an `Overflow` error. The callback uses `map_error` to replace `Overflow` with the original input position.

For a simple sum, `fn plus(a b:u32)->Result[u32,Overflow] = a +? b` replaces a guard like `if b>4294967295-a then Err(Overflow) else Ok(a+b)`. Both versions import `use std.arithmetic.{Overflow}`. See [the operator table](design/card.md#choose-an-overflow-policy) and [a token comparison](benchmarks/iteration/README.md#choosing-an-overflow-policy).

## Read numbers and lines

[`std.parse`](std/parse.slop) reads integers from text and [`std.lines`](std/lines.slop) splits it one line at a time. [This example](examples/line_totals.slop) adds up the integers on each line.

```slop
let mut rest=src
while rest.len>0 decreases rest.len {
  let start=src.len-rest.len
  match try_parse_nums[i64](next_line(mut rest)) {
    Ok(nums) => {
      let mut total:i64=0
      for i in 0..nums.len { total=total+nums[i] }
      print_num(total)
    },
    Err(bad) => {
      report_error(bad.reason,start+bad.at)
      return 1
    }
  }
}
```

```sh
printf '1 2 3\n-5 5\n4 x\n' | ./slop run --no-verify examples/line_totals.slop
```

It prints `6` and `0`, writes `not an integer at byte 13` to stderr and exits with status 1. Offsets count from the start of the text you pass in. `next_line` advances `rest`, so the example saves the start of the line before the call and adds it to the offset.

| Call | Result |
| --- | --- |
| `parse_nums[u32](text)` | A `Vec[u32]` with every integer in the text. A bad word stops the program with status 2 and a message like `not an integer at byte 4`. |
| `try_parse_nums[u32](text)` | The same vector in a `Result`. The error is a `NumError` with a `reason` and the offset `at` where the first bad word starts. |
| `try_parse_num[u32](word)` | A `Result` with one integer, such as an argument. Spaces around it are an error. The error is just the reason, so you can print it with `err_line(reason)`. |
| `next_line(mut rest)` | The next line without its LF or CRLF. `rest` holds what comes after it. |

You can use any integer type. Spaces, tabs and line breaks separate words. An integer is an optional minus sign followed by decimal digits, so `+5`, `1,000`, `1.5` and `0x10` are all `not an integer`. For decimals, see [`parse_real`](design/card.md#native-compiler). A number that doesn't fit the type gives `integer out of range`. Unsigned types don't allow a minus sign, not even in `-0`.

A final line break doesn't add an empty line. Always pass the whole text, such as `src` or a file from `read`, because a chunk from `stdin_chunk` can end in the middle of a number or a line. In a `sum_chunks` visitor, use `try_parse_nums` because Slop can't compile `parse_nums` there yet.

To pass on both kinds of error with `?`, turn a reason into a `NumError` with `map_error(try_parse_num[u32](word),|reason| NumError(0,reason))?`. The built-in `parse_num(word)` needs no import, but it only reads a `usize` and stops the program on anything else.

Slop can [prove](#verify-a-program-before-you-run-it) what `next_line` returns, so a verified program can use it. The number readers don't have contracts yet, so a program that imports `std.parse` needs `--no-verify` or [`--partial`](#speed-up-one-part-of-a-program).

## Read files and handle errors

[`read_sizes.slop`](examples/read_sizes.slop) reports the sizes of the files you name. It imports `read` from `std.io` in the bundled standard library. Arguments after `--` go to the program.

```sh
./slop run --no-verify examples/read_sizes.slop -- examples/line.txt examples/count.txt
```

The example prints `8` and `2` on separate lines. Its `size` helper uses a named callback, `load`, so the caller can supply the file reader.

```slop
fn size(path:Bytes,load:Reader)->Result[usize,FileError] = {
  let data = load(path)?
  Ok(data.len)
}
```

The `?` takes the bytes out of `Ok` or returns the original `Err` from `size`. The caller uses `match` to decide what to do next. Try adding a path that doesn't exist.

```sh
./slop run --no-verify examples/read_sizes.slop -- examples/line.txt missing examples/count.txt
```

If `missing` is absent, the program reports the error on stderr, still prints both sizes on stdout and exits with status 1.

### Inspect a file or link on Linux

Use [`std.inspect`](std/inspect.slop) when a path must lead to a regular file without going through a symlink. Run the [example](examples/inspect_file.slop) with `file` to print a file's bytes in chunks, or with `link` to print a symlink's stored target even when it points to a missing file.

```sh
./slop run --no-verify examples/inspect_file.slop -- file examples/count.txt
d=$(mktemp -d build/inspect.XXXXXXXX)
ln -s ../missing "$d/link"
./slop run --no-verify examples/inspect_file.slop -- link "$d/link"
```

The last command prints `../missing` without adding a newline. On Linux, running `file` on that same path reports the wrong entry kind. The `link` command also works on macOS 13 and later. Neither operation follows a symlink in a parent directory, so the example creates its temporary directory under `build/`.

For a small file, read up to a byte limit so you check and use the exact same bytes. This program prints `one two` after checking that the input fits and contains valid UTF-8.

```slop
use std.inspect.{read_regular,ReadError}

fn main()->usize = match read_regular("examples/line.txt",4096) {
  Ok(bytes) => {
    if utf8_error(bytes)!=bytes.len { return 1 }
    print_bytes(bytes)
    0
  },
  Err(e) => match e {
    TooLarge(path) => 2,
    ReadFailed(reason) => 1
  }
}
```

The [regular file reader](bootstrap/README.md#inspect-files-and-links) requires Linux procfs. Renaming the path cannot redirect an open cursor. Another process can still change the contents of the file.

### Validate UTF-8 once

`Bytes` can hold arbitrary data. Use [`from_utf8`](std/text.slop) to check those bytes and pass a read-only `Text` view to functions that need valid UTF-8. If a sequence is invalid, `InvalidUtf8.offset` gives the zero-based byte offset where it starts.

```sh
printf 'Aé🎯' | ./slop run --no-verify examples/text.slop
printf 'Aé🎯' | ./slop run --no-verify examples/text.slop -- 1 3
printf 'Aé🎯' | ./slop run --no-verify examples/text.slop -- 1 2
```

The first command reports 7 bytes and 3 Unicode scalar values. The second prints `é`, which occupies bytes 1 and 2. The last command exits with status 1 and reports `split code point at byte 2`.

[The example](examples/text.slop) checks the input once. `text_slice(value,lo,hi)` checks that both byte offsets fall on code point boundaries and returns a view of `[lo,hi)` without copying or validating the bytes again. Keep the underlying bytes immutable, especially when using mapped files. See [text operations](design/card.md#validated-utf-8) and [the verification checks](design/verification.md#utf-8-and-text-slices).

### Validate UTF-8 in chunks

Use [`std.utf8`](std/utf8.slop) when you need to check a stream without keeping all its bytes. [The example](examples/check_utf8.slop) keeps one small record across reads and releases each chunk in a `scratch` block.

```sh
printf 'Aé🎯' | ./slop run --no-verify examples/check_utf8.slop
printf 'abc\360\220' | ./slop run --no-verify examples/check_utf8.slop
```

The first command reports 7 bytes and 3 scalar values. The second stops during a four-byte sequence and reports `invalid UTF-8 at byte 3`. A partial sequence at the end of a chunk is fine if the next chunk completes it. Call `finish_utf8` when the stream ends.

Use [`std.text`](std/text.slop) when you need to keep or slice the validated bytes. The streaming checker keeps only counts, offsets and the bounds for the next byte.

### Copy a binary file on Linux

This example also works on macOS. Choose a fresh destination in a trusted local directory. The example accepts binary data on stdin.

```sh
d=$(mktemp -d)
./slop run --no-verify examples/copy_file.slop -- examples/count.txt "$d/copied"
cmp examples/count.txt "$d/copied"
printf 'a\000b\377c' | ./slop run --no-verify examples/copy_file.slop -- - "$d/binary"
```

The [program](examples/copy_file.slop) uses [`copy_new`](std/fs.slop) to copy at most 64 KiB per read. It leaves an existing destination alone. If another writer has claimed that path by the time the copy finishes, the final rename fails. Use [`replace_durable`](bootstrap/README.md#durable-file-replacement) when you intend to replace a small record and need to sync it to disk.

For custom output, [open a new file and write chunks](bootstrap/README.md#create-a-file-without-replacing-one). This API needs a local filesystem on Linux or macOS that supports no-replace renames.

## Handle every possible reply

A tagged union lets a value take exactly one of several forms. Here a successful reply carries a number, a failure carries a message and a pending reply carries no data.

```slop
type Reply = Ok(usize) | Failed(Bytes) | Pending

fn show(reply:Reply)->Unit = match reply {
  Ok(n) => print_num(n),
  Failed(message) => print_line(message),
  Pending => print_line("waiting")
}
```

Run `./slop run --no-verify examples/reply.slop` to see `42`, `offline` and `waiting`. Remove the `Pending` arm and the compiler rejects the incomplete match. The [type checker](compiler/sums.slop) also prevents using `n` outside the `Ok` arm.

Preview a fourth reply and the call that exercises it. The [Focus exercise](tools/focus.md#add-a-reply-case) also shows how to choose different arms when several files match on the same type.

```sh
./slop focus Reply --file examples/reply.slop --add-case Cancelled \
  --arm 'print_line("cancelled")' --append-main 'show(Cancelled)'
```

The [compiler itself](compiler/check.slop) uses this same feature. It defines `type CallForm = FullArgs | InsertSelf | BadArity` to distinguish calls that have all their arguments, might need an implicit `self`, or have the wrong argument count. After checking the signatures, types and access modes, it marks the call so the C generator follows that decision.

The compiler also uses [`NodeKind`](compiler/node_kinds.slop) for syntax and [`Type` and `NodeFact`](compiler/types.slop) for checked types and annotations. Adding a new case without updating an exhaustive match makes the compiler reject its own source.

## Compare values and share a match arm

Give a connection a target server, and Slop can compare the current address against it in one expression.

```slop
type Server = {host:Bytes,port:usize}
type Link = Ready(Server) | Offline | TimedOut

fn connect(link:Link,target:Server)->Unit = match link {
  Ready(current) => {
    if current!=target { print_line("reconnect") }
  },
  Offline | TimedOut => print_line("connect")
}

fn main()->Unit = {
  let target=Server("local",8080)
  connect(Ready(target),target)
  connect(Ready(Server("local",80)),target)
  connect(Offline,target)
}
```

The first call prints nothing. The second prints `reconnect` because the port changed. Both `Offline` and `TimedOut` use the same arm and print `connect`. If the union grows, the compiler still reports a missing case.

See the [rules for guards, shared arms and equality](design/language.md#native-guards-shared-arms-and-equality) for comparisons on other types.

### Bind a match result

```slop
let value = match reading { None => 0, Some(n) => n }
value +? bias
```

Run `./slop run --no-verify examples/adjust.slop`. The [example](examples/adjust.slop) uses zero when the reading is missing, then adds a signed adjustment. The caller sees either the exact value or an overflow error. A missing reading gives `-7` in the first call. The next three calls print `25`, `overflow` and `overflow`.

For a constant fallback, [`unwrap_or(reading,0)`](std/option.slop) is shorter. A match lets you do work only if the reading is missing, such as printing a warning. [Compare the two cases](benchmarks/iteration/README.md#binding-a-match-result).

With the [proof tools](#development-setup) installed, verify [the same body](examples/contracts/adjust.slop) and try changing the default in memory.

```sh
./slop focus adjust --file examples/contracts/adjust.slop --prove
./slop focus adjust --file examples/contracts/adjust.slop --prove --replace 'None => 0' 'None => 1'
```

The first command succeeds. The second shows how a missing reading can produce the wrong answer. Neither changes the file.

### Use a match in an expression

Pass a match directly to a call or use it as an operand. Put parentheses around it when combining it with an operator.

```slop
print_num(match reading { None => 0, Some(n) => n })
```

You can remove the local from [the adjustment example](examples/adjust.slop) and keep the same contract. Preview the new body in Focus.

```sh
./slop focus adjust --file examples/contracts/adjust.slop --prove \
  --body '(match reading { None => 0, Some(n) => n }) +? bias'
```

The check covers both cases, including signed overflow. An earlier argument keeps its value if a later arm changes a local. If a mutable loan is still active, the compiler rejects an overlapping access.

## Reuse a definition with generics

Write a type or function once and reuse it with different concrete types. Slop can infer the type from a call like `identity(42)`, or you can give it explicitly.

```slop
fn identity[T](x:T)->T = x

fn main()->Unit = {
  print_num(identity(42))
  print_line(identity[Bytes]("hello"))
}
```

If a helper copies a value, you can make that requirement explicit. The [pipeline](examples/pipeline.slop) defines `fn first[T:Copy](in xs:[T])->Option[T]`. It borrows the slice and returns either `None` or a copy of the first element. A `u32` works. A record with a `Buffer` field fails the [`Copy` check](design/card.md#generics).

The compiler uses generics itself. Its [function lookup](compiler/locations.slop) returns `Option[NodeId]`, so a `match` must cover both `Some(node)` for a hit and `None` for a missing function.

Try reading a setting with the [generics example](examples/generics.slop).

```sh
printf 'host=local\nport=8080\n' | ./slop run --no-verify examples/generics.slop -- port 80
```

The example uses `Option[Pair[Bytes,Bytes]]`, `map` and `unwrap_or`. It prints `8080`, falls back to `80` when the port is missing and preserves an explicitly empty value. See the [generic syntax](design/card.md#generics) and [specialization limits](bootstrap/README.md#generics).

## Growable vectors

A `Vec[T]` grows as you append values. This example creates a vector of node IDs, appends one value and removes it with `pop()`. It prints `7`.

```slop
type NodeId = {raw:usize}

fn main()->Unit = {
  let mut ids = Vec[NodeId]()
  ids.push(NodeId(7))
  let last = ids.pop()
  print_num(last.raw)
}
```

Try the [line offsets example](examples/line_offsets.slop) with piped input. It imports `ByteOffset` from `compiler.positions`, so pass `--root .` to start at the project root.

```sh
printf 'ab\n\ncd\n' | ./slop run --no-verify --root . examples/line_offsets.slop
```

It prints `4`, `3` and `0` on separate lines. These are the byte offsets of the line starts in reverse order, including the blank line. The final newline ends the last line. For a missing index, [`get(xs,i)`](std/vec.slop) returns `None`. See [vector operations and borrowing](design/card.md#growable-vectors).

The example reads the vector without copying it. You can't grow the vector until after the last use of the view. [Try a write inside the loop](tools/focus.md#find-the-view-blocking-a-write) to see exactly where the borrow starts and ends.

## Borrow part of a vector

```sh
./slop run --no-verify examples/pipeline.slop
./slop focus main --file examples/pipeline.slop --at 121 --json
```

The [pipeline](examples/pipeline.slop) passes `xs[1..xs.len]` to a helper taking `in xs:[u32]`. The helper reads every element after the first without allocating another vector. Nothing uses [the slice](design/card.md#typed-slices) after that, so the caller can append another element.

To keep the original error along with its position, use [`at_row`](std/stream.slop) inside `try_fold_at`. Run [the example](examples/README.md#keep-the-error-and-its-row) to see how the row number changes when you pass a slice.

A helper can also write into part of a vector. In [this example](examples/columns.slop), `first_line` takes `mut dst:[u8]` and copies one line of text into it. The caller lends eight bytes of a row with `mut row[0..8]`, so the rest of the row can't change.

```sh
./slop run --no-verify examples/columns.slop
```

It prints `bolts.......42  |` and then `7`, the number of bytes copied. See [writable slices](design/card.md#writable-slices) for the rules. A [similar program with contracts](examples/contracts/columns.slop) also proves what every column holds.

```sh
./slop run examples/contracts/columns.slop
```

## Count items by name

An [ordered map](std/map.slop) pairs each key with one value. In `Map[Bytes,usize]`, the key is an item name and the value is its count. A count of zero means someone counted the item. A missing key means nobody has entered it yet.

```slop
use std.map.{empty,lookup,put}
use std.option.{Option}

fn main()->Unit = {
  let mut counts = empty[Bytes,usize]()
  put(mut counts,"gaskets",0)
  match lookup(counts,"gaskets") {
    Some(n) => print_num(n),
    None => print_line("missing")
  }
}
```

This prints `0`. Change just the lookup to `lookup(counts,"bolts")` and it prints `missing`. A second `put` for the same key replaces the value. To add quantities, read the previous value before calling `put` with `mut counts`, as the [inventory report](examples/README.md#count-inventory) does.

See [ordered maps](design/card.md#ordered-maps) for numeric and record keys, the effect requirements and how to read entries in order.

## Work with signed integers and owned data

Try the [byte differences example](examples/deltas.slop).

```sh
printf BAC | ./slop run --no-verify examples/deltas.slop
```

It prints `byte deltas`, `-1` and `2`. The byte value drops by one from B to A, then rises by two from A to C. This is the part that does the work.

```slop
type Series[T] = {label:Bytes,values:Vec[T]}

fn changes(src:Bytes)->Series[i16] = {
  let mut series = Series[i16]("byte deltas",Vec[i16]())
  for i in 1..src.len {
    let delta:i16 = i16(src[i])-i16(src[i-1])
    series.values.push(delta)
  }
  move(series)
}
```

An unsigned byte cannot hold a negative difference. Converting both bytes to `i16` before subtracting covers the full range from −255 to 255. The result owns the vector. The caller reads it through `series.values.view()` and Slop frees the storage when its owner leaves scope.

Ordinary programs support [ten integer types](design/card.md#native-compiler) and check arithmetic and conversions. A failed check prints a Slop runtime error and exits with status 2. A [recursion guard](bootstrap/README.md#runtime-checks) also catches deep recursion on the supported targets.

For nested vectors, try [the transpose example](examples/transpose.slop).

```sh
printf 'dog\ncat\n' | ./slop run --no-verify examples/transpose.slop
```

It prints `dc`, `oa` and `gt` on separate lines. The outer vector owns a byte vector for each row. The program reads `rows[r][column]` and prints a space when a row is too short.

## Share types between files

A file ID and a byte offset can both hold the number 7. Slop treats them as distinct types. The compiler and [first_line](examples/first_line.slop) share these [record definitions](compiler/positions.slop).

```slop
pub type FileId = {raw:usize}
pub type ByteOffset = {raw:usize}
pub type Span = {file:FileId,start:ByteOffset,end:ByteOffset}
```

The example imports them with `use compiler.positions.{FileId,ByteOffset,Span}`. It finds the first line and prints the bytes from `line.start.raw` up to `line.end.raw`.

```sh
printf 'one two\nthree' | ./slop run --no-verify --root . examples/first_line.slop
```

This prints `one two`. The project root `.` lets [local imports](bootstrap/README.md#local-modules) reach the compiler directory. Without it, project imports start in the entry file's directory.

## Standard library

Your project and the standard library have separate [import roots](bootstrap/README.md#standard-library-root). You can put an application anywhere without copying Slop's library into it. To use a different library, point `--std-root` at a trusted directory containing files such as `io.slop` and `process.slop`.

Import only the names you use. Put `use` lines before any definitions, as in `use std.option.{Option,unwrap_or}`. An imported union type brings its cases, so this import also gives you `Some` and `None`.

| Task | Module | Useful names |
| --- | --- | --- |
| Check whether a range fits without overflowing | [`std.bounds`](std/bounds.slop) | `fits_range` |
| Work with optional copyable values | [`std.option`](std/option.slop) | `Option`, `map`, `unwrap_or` |
| Carry two values together | [`std.pair`](std/pair.slop) | `Pair`, `swap` |
| Transform a success or error | [`std.result`](std/result.slop) | `map_ok`, `map_error`, `and_then` |
| Read or extend a vector of copyable values | [`std.vec`](std/vec.slop) | `get`, `first`, `last`, `extend`, `copy` |
| Look up a value or read entries in key order | [`std.map`](std/map.slop) | `Map`, `empty`, `lookup`, `put`, `entry_at`, `size`, `clear` |
| Pass work through a [bounded queue](design/card.md#bounded-queues) | [`std.queue`](std/queue.slop) | `bounded`, `queued`, `try_send`, `try_receive`, `close`, `stop` |
| [Read integers from text](#read-numbers-and-lines) | [`std.parse`](std/parse.slop) | `parse_nums`, `try_parse_nums`, `try_parse_num`, `NumError` |
| [Read text line by line](#read-numbers-and-lines) | [`std.lines`](std/lines.slop) | `next_line` |
| Read files and report errors | [`std.io`](std/io.slop) | `read`, `mapped`, `FileError` |
| Save a small record on Linux or macOS | [`std.fs`](std/fs.slop) | `replace_durable`, `ReplaceError` |
| [Replace files in a test](#replace-a-service-in-a-test) | [`std.files`](std/files.slop) | `Disk`, `load`, `save`, `memory`, `load_memory`, `save_memory`, `refuse_save` |
| [Crash a program in a test](#crash-a-program-in-a-test) | [`std.sim`](std/sim.slop) | `sim`, `load_sim`, `save_sim`, `work`, `now`, `crash_after`, `restart`, `cut_power`, `trace` |
| [Connect simulated computers in a test](#test-programs-that-talk-to-each-other) | [`std.sim_net`](std/sim_net.slop) | `hunt`, `next_event`, `Node`, `load_net`, `save_net`, `send_net`, `now_net`, `show`, `replay` |
| [Check what several clients were told](#check-what-several-clients-were-told) | [`std.linearize`](std/linearize.slop) | `begin`, `finish`, `linearize`, `explain`, `register`, `key_values` |
| Walk directories | [`std.tree`](std/tree.slop) | `TreeOptions`, `enable`, `snapshot`, `snapshot_once` |
| Apply ignore files | [`std.ignore`](std/ignore.slop) | `IgnoreOption`, `enable_ignore`, `IgnorePolicy`, `filtered_snapshot` |
| Decode text | [`std.encoding`](std/encoding.slop) | `encoding`, `decode` |
| Compile regular expressions | [`std.regex`](std/regex.slop) and [`std.pcre`](std/pcre.slop) | `pattern`, `perl_pattern`, `byte_pattern` |
| Run trusted commands | [`std.process`](std/process.slop) | `capture_for`, `capture_in`, `batch`, `enqueue`, `enqueue_in`, `run_batch` |
| [Refill worker slots](bootstrap/README.md#refill-a-process-pool) as jobs finish | [`std.process`](std/process.slop) | `open_pool`, `submit`, `wait_event`, `poll_event`, `cancel_job`, `close_pool` |
| [Send bounded row batches to Slop workers](examples/README.md#run-the-report-on-supervised-workers) | [`std.workers`](std/workers.slop) | `start`, `start_filter`, `reserve`, `push`, `send`, `wait`, `receive`, `cancel`, `stop` |
| Decide whether to retry | [`std.supervisor`](std/supervisor.slop) | `Recovery`, `recovery` |

[`std/core.slop`](std/core.slop) supplies built-in operations such as `parse_num` and `number_text`. You can call these without an import. Run `./slop focus number_text --file std/core.slop` to inspect the formatter.

Try [checking two workspaces](examples/README.md#check-two-workspaces) to see how a program runs the same command in different directories and saves the results. For file lifetimes, optional PCRE2 support and worker restrictions, see [streams, files and workers](bootstrap/README.md#streams-files-and-workers). For process limits and retries, see the [test runner](tools/testing.md).

### Ignore files

A plain directory walk includes files matched by `.gitignore`. To apply ignore rules, choose them explicitly.

```slop
use std.tree.{TreeOption,tree_options,enable,snapshot}
use std.ignore.{IgnoreOption,enable_ignore}

fn main()->Unit = {
  let mut options=tree_options()
  enable(mut options,SkipHidden)
  enable_ignore(mut options,UseIgnore)
  let tree=snapshot(".",options,1)
  for i in 1..tree_len(tree) { print_line(tree_path(tree,i)) }
}
```

The root starts at depth 0, and `enable(mut options,MaxDepth(1))` stops at its immediate children. `MaxDepth` caps larger values at 65,534, and you can check that limit with `tree_depth_limit()`. Leave out `MaxDepth` when you want an unlimited walk.

`SkipHidden` hides dotfiles unless an ignore rule like `!.github` includes them. A directory that can't be opened gets the kind `EntryError`, but `mode_kind(tree_mode(tree,i))` still returns `Directory`.

`UseIgnore` reads `.ignore` and repository rules. Add `enable_ignore(mut options,SkipVcs)` to keep `.ignore` and skip Git rules. The same module supplies `UseFdIgnore`, `UseRgIgnore`, `InheritIgnore` and `IgnoreDirsOnly`. For older code, change `enable(mut options,UseIgnore)` to `enable_ignore(mut options,UseIgnore)` and import `IgnoreOption` and `enable_ignore` from `std.ignore`.

## Verify a program before you run it

`check`, `build`, `run`, `wasm` and test builds require a proof by default. You can also pass `--verify` explicitly. When a proof fails, the command stops and never retries without verification. Pass `--no-verify` to skip the proof for one command. Native compiler checks still run in this mode. Contract clauses such as `requires` and `ensures` are ignored, so code that breaks its promises can still run.

[This program](examples/contracts/increment.slop) adds one to a byte. At 255 the result would overflow, so every caller must establish `n < 255`. The proof checks the body for every permitted input, even though `main` only calls it with 41.

```slop
fn add_one(n:u8)->u8 !{}
  requires n < 255
  ensures out == n+1
= n+1

fn main()->usize !{}
  ensures out == 0
= if add_one(41)==42 then 0 else 1
```

For this example you can [build without Z3](#build-without-z3-or-a-saved-proof) or [prove a proposed edit](tools/focus.md#prove-edits-without-z3) before saving it. For the default verifier, run `make check` and install the solver once with Python 3.11 or later. You can skip this step if you've already done the [development setup](#development-setup).

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r lab/verification-requirements.txt
./slop check examples/contracts/increment.slop
./slop run examples/contracts/increment.slop
./slop build --json examples/contracts/service.slop -o build/service
./build/service
```

Slop uses the Python in its own `.venv` when one exists and falls back to `python3` otherwise. To use a different interpreter, set `PYTHON`. Z3 can come from a virtual environment, your system or `pip install --user`. Slop [ignores Python's own search settings](design/verification.md#checking-a-project-you-dont-trust), including `PYTHONPATH`.

The first check proves four obligations. Both programs exit successfully without printing anything. The [service](examples/contracts/service.slop) checks the boundaries of a server error across three files. The JSON report lists the files, functions, solver, native word size and hashes of the generated C and executable. `run` keeps the program's output and exit status.

Try changing `add_one(41)` to `add_one(255)` in a copy. The caller fails the precondition. In a fresh copy, change the body of `add_one` to `n` and the function fails its own postcondition. By default, neither broken build can overwrite a working executable.

A verified program needs a contract on `main` and public functions if they return a value or write to a parameter. It must [cover each output](design/verification.md#cover-each-output). A private helper that writes no stream can skip the postcondition. Its callers can then rely only on the output types. Look for `safety_only` in the report. [See the supported language and trusted components](design/verification.md#verified-builds). Use [Focus](tools/focus.md#prove-an-edit) for a library without a `main` or for trying an edit in memory.

## Test a contract on generated inputs

The verifier doesn't support every feature yet. For example, `./slop check` rejects [this program](examples/cheapest.slop) because it can't handle a vector of records. You can still test the contract of its `cheapest` function, which finds the cheapest item in a list.

```sh
./slop fuzz examples/cheapest.slop
```

```text
cheapest: no failure in 1,000 different inputs. This is a test, not a proof.
```

Slop generates inputs that meet the `requires` clause, calls the compiled function on each one and checks the `ensures` clauses on the result. Now copy the file and make the loop skip an item.

```sh
sed 's/in 1\.\./in 2../' examples/cheapest.slop > build/cheapest.slop
./slop fuzz build/cheapest.slop
```

```text
cheapest: FAILED after 2 inputs
  this ensures clause is false
    ensures out<items.len && items[out].price<=budget
    build/cheapest.slop:8:3
  items  = [Item("", 1), Item("", 0)]
  budget = 0
  out    = 0
  Run this input again:
    ./slop fuzz build/cheapest.slop cheapest --input '{"items":[{"name":"","price":1},{"name":"","price":0}],"budget":0}'
```

The first input that fails is often long, so Slop looks for a simpler one that breaks the same clause and still meets `requires`. The last line runs only that input. Use it to check your fix.

By default, `fuzz` tests every function in the file that has a contract. Name one or more to test only those, such as `cheapest` or, for a generic function, `first[u8]`. Try `--runs 10000` for a longer search or `--seed 2` for different inputs. If a function has at most 4,096 possible inputs, Slop tries all of them.

A function also fails if it stops with a runtime error, such as an overflow, or if a clause has no meaning for an input, such as `xs[0]` for an empty list. An input that takes more than a second or uses too much memory counts as neither a pass nor a failure. The report shows one of these inputs. Change the time limit with `--timeout MS`.

Random inputs should never reach your files. If a function can use files, other programs, the clock, environment variables or the program's arguments, Slop refuses to run it. It prints `NOT TESTED` for these and for types it can't generate. The exit status is 0 if nothing failed, 1 after a failure and 2 if a function couldn't be tested. `--json` prints a report with `"proof": false`. See [how the tests work](tools/testing.md#test-contracts-on-generated-inputs).

To see proofs, tests and generated inputs in one report, run `./slop receipt FILE --suite tests.tsv`. The [receipt](tools/receipt.md) also lists what wasn't checked.

Before you commit or merge an edit, run `./slop changes`. It [compares your files with the last commit](tools/changes.md) and shows every function that can do more than before, every contract that got weaker (with an example) or changed, and every proof that no longer works. In CI, `./slop changes origin/main...HEAD --strict` fails if it finds a regression. `--strict` always needs a base revision so an agent can't slip a weaker promise past it by committing first.

To see mistakes, types and effects while you type, [connect your editor](tools/lsp.md) with `./slop lsp`.

If you work with a coding agent, [add the MCP server](tools/mcp.md) to it. The agent can then use these tools directly and check an edit before saving it.

## Replace a service in a test

A function that reads the clock or saves a file is hard to test. The result changes with the time, and you can't fill up a disk just to see what happens. Let the function take these services as parameters instead. [This one](examples/logbook/sign.slop) adds a line to a logbook.

```slop
pub fn sign[F](files:F,path name:Bytes,now:Clock,fetch:Load[F],store:Save[F])->Result[Unit,SignError] = {
```

[The program](examples/logbook.slop) passes the real clock and the disk.

```slop
sign(Disk(""),arg(0),arg(1),|| unix_seconds(),load,save)
```

[The test](examples/logbook_test.slop) passes a fixed time and files in memory. Before the third entry, `refuse_save(files,0,28)` makes the next save fail with system error 28, a full disk.

```sh
./slop run --no-verify --root . examples/logbook_test.slop
```

```text
signed
signed
not signed
1700000000 Ada
1700000060 Grace
```

The third save fails, and the first two lines survive. [`std.files`](std/files.slop) provides both disk and in-memory files.

| Name | Purpose |
| --- | --- |
| `Load[F]`, `Save[F]` | The types of the two operations. `F` is `Disk`, `Memory` or the [simulated computer](#crash-a-program-in-a-test) `Sim`. |
| `Now[F]` | The type of a clock that takes the files as its argument. A simulated computer needs this. For the real clock, pass `\|disk\| unix_seconds()`. |
| `Disk`, `load`, `save` | Files in a folder on disk. `Disk("")` uses each path as it is. `save` calls [`replace_durable`](bootstrap/README.md#durable-file-replacement), which works on Linux and macOS. |
| `memory`, `load_memory`, `save_memory` | Files in memory. There are no folders, so a path is just a name. Any non-empty name works, even one a disk would refuse. |
| `refuse_save(files,after,code)` | After `after` more saves, the next one fails and leaves the old contents unchanged. A new call replaces the previous plan. |
| `doubt_save(files,after,code)` | The same, but the new contents are already visible. The caller gets `DurabilityUnknown`, as it can on disk. |

If you leave out the effect list on a function like this, each call only counts the effects of the functions you pass. With these replacements, the test can't reach the clock or the disk, so [`./slop test`](tools/testing.md#skip-unchanged-tests) can skip it until something changes.

## Crash a program in a test

A program that saves its progress can stop at any moment, and so can the power. Will it lose work or do something twice when it starts again? [`std.sim`](std/sim.slop) lets a test find out. It simulates a computer in memory, with files, a clock and crashes.

[This function](examples/jobs/run.slop) runs a list of jobs. It keeps a record of each start and end, so it can carry on after a crash. A job marked unsafe, such as sending mail, must not start twice. [The program](examples/jobs.slop) runs shell commands and keeps the record on disk. A test can pass a simulated computer instead. Here the list has the safe job `build` and the unsafe job `send mail`.

```slop
fn perform(s:Sim,name:Bytes)->Bool = work(s,name)

let s=sim(0)
crash_after(s,12)
let first=run_jobs(s,"record",list,now,perform,load_sim,save_sim)
restart(s)
let second=run_jobs(s,"record",list,now,perform,load_sim,save_sim)
print_num(times(s,"send mail"))
print_bytes(trace(s))
```

This prints `1`, because the mail was sent once, and then a line for each operation. These lines show the crash:

```text
8 build
9 create .slop-1.tmp
10 write .slop-1.tmp
11 write .slop-1.tmp
12 sync .slop-1.tmp
13 crash before rename to record
13 restart
14 read record
```

Each step of a save counts as one operation, and so does each job. The function can't tell that it crashed and runs to the end, but every operation after the crash fails and changes nothing. `restart` then starts the computer with the files that survived. They don't say that the build finished, so it runs again. That's fine for a safe job. For an unsafe one, the function writes `unsure` in the record and doesn't try again. The program then exits with status 1, so someone can check.

To crash everywhere, run the function once without trouble and read `steps(s)`. Then crash a new computer at each smaller number. [The test](examples/jobs_test.slop) also crashes during recovery and adds power failures, disk errors and clock jumps. Its 5,201 runs take about a second.

```sh
./slop run --no-verify --root . examples/jobs_test.slop
```

It prints `no job was silently lost and no unsafe job ran twice`. Would it notice a bug? `save_sim` takes the same steps as the real [`replace_durable`](bootstrap/README.md#durable-file-replacement). `overwrite_sim` writes over the old file, as many programs do. Use that in a copy and let [`slop fuzz`](#test-a-contract-on-generated-inputs) look for trouble.

```sh
mkdir -p build/unsafe
cp -R examples build/unsafe
sed 's/load_sim,save_sim/load_sim,overwrite_sim/' examples/jobs_test.slop > build/unsafe/examples/jobs_test.slop
./slop fuzz build/unsafe/examples/jobs_test.slop --root build/unsafe
```

```text
survives: FAILED after 1 input
  this ensures clause is false
    ensures out==Fine
    build/unsafe/examples/jobs_test.slop:121:3
  seed     = 0
  troubles = [Error(10)]
  out      = Repeated("send mail")
```

The report ends with a command that runs this input again and prints the whole trace. This part explains the failure:

```text
    10 write record
    11 write record
    12 send mail
    13 empty record: error 5
    13 restart after a power failure
    13 - lost the last change to record
```

Operations 10 and 11 wrote that the mail job started, but nothing synced the file. The power failure erased the record, so the program sent the mail again. The same seed and calls always produce the same result, so the bug can't hide next time.

| Name | Purpose |
| --- | --- |
| `sim(seed)` | A new computer. With seed 0, nothing goes wrong unless you ask for it, which gives the shortest failures. Other seeds add disk errors, clock jumps and power failures. |
| `load_sim`, `save_sim`, `overwrite_sim` | Its files. Pass these where the program uses `load` and `save`. |
| `move_sim`, `remove_sim` | Rename or remove a file. Returns zero or a system error. A power failure can undo either until you save a file in the same folder. |
| `now`, `wait`, `set_clock` | Its clock, in seconds. To test a long break, call `wait` after `restart`. |
| `work(s,name)`, `times(s,name)` | Do some other work, such as sending mail, and count how often it really happened. `work` returns false after a crash. |
| `crash_after(s,n)`, `will_crash(s)` | Let `n` more operations finish, then crash. `will_crash` tells you whether that crash is still to come. |
| `fail_after(s,n,code)` | Let `n` more file operations finish, then fail the next one with a system error. |
| `fill_after(s,n)` | Let `n` more file operations finish, then keep the disk full until the next restart. |
| `restart`, `cut_power`, `lose_power` | Start again after a crash. `cut_power` first discards everything that isn't synced, and `lose_power` a random part of it. |
| `calm` | Stop all trouble, so you can check that the program finishes its work. |
| `steps`, `crashed`, `trace` | The number of operations so far, whether the program has crashed and the text of the trace. Print the trace when a check fails. |
| `place`, `peek`, `files` | Put a file on the disk, look at one or list them all. |
| `peek_safe` | Look at what `cut_power` would leave of a file. |
| `pick(s,n)` | A number below `n` chosen from the seed. |

Write your function to take the computer as its first argument and pass it to every service, including the clock. A callback can't capture it. Give every retry a limit, because nothing works again until a restart. [See what the simulated disk can do](tools/testing.md#simulate-crashes). A run without a failure is a test, not a proof.

## Test programs that talk to each other

Suppose three computers keep the same data so that one of them can fail. The bugs that lose data need several things to go wrong at the right moment. A message arrives late, a node crashes in the middle of a save and another is cut off. [`std.sim_net`](std/sim_net.slop) lets a test create moments like these. It simulates up to seven computers in memory. Each has its own clock and [a disk that can crash](#crash-a-program-in-a-test), and the network between them can lose, delay, duplicate and reorder messages.

[This node](examples/replicated_log/node.slop) belongs to a group that keeps the same log. It follows [Raft](https://raft.github.io/raft.pdf) and works as long as more than half of the nodes do. Its functions take their services as parameters, like the job runner above. In a test, these are the simulated disk and network.

```slop
receive(Node(net,i),log,"log",mail.from,mail.data,save_net,send_net)
```

Slop has no sockets yet. [The real program](examples/replicated_log.slop) uses `save` from `std.files`, reads its messages from standard input and prints its answers, so another program has to carry the messages from node to node.

A test plays one run and returns `""` or what went wrong. It takes events one after another and hands each to the program on the right node.

```slop
use std.sim_net.{Event,Net,Node,next_event}

fn play(net:Net)->Bytes !{alloc,state} = {
  for step in 0..usize_max() {
    match next_event(net) {
      Start(i) => { ... },      // the program of node i starts without any memory
      Tick(i) => { ... },       // its clock reaches the next multiple of 20 ms
      Message(mail) => { ... }, // mail.to gets mail.data from mail.from
      Over => { break }
    }
    // Compare the nodes here and return a text if something is wrong.
  }
  ""
}
```

The test also has to hold each program's state. You can't lend out an element of a vector as `mut`, so give each program a slot of its own and take its state out for the call.

```slop
let mut programs=Vec[Vec[State]]()
for i in 0..3 { programs.push(Vec[State]()) }
```

```slop
Start(i) => {
  programs[i].clear()
  programs[i].push(new_state(i))
},
Tick(i) => {
  let mut state=programs[i].pop()
  if !tick(Node(net,i),mut state,save_net,send_net) { stop_net(net,i) }
  programs[i].push(move(state))
},
```

Messages and files are plain bytes. Put a short message together with `join_bytes("have ",number_text(n))`. For a longer text, such as a whole file, append the pieces to a `buffer()` with `buf_append` and take the result with `buf_bytes`. Joining piece by piece copies everything each time, and a hunt plays thousands of runs.

The compiler checks the promise `!{alloc,state}`. A run only uses memory, so it can't depend on the time of day, a file or another program, and the same seed always gives the same run. If the node read the real clock, the program would still work, but the test wouldn't compile:

```text
missing effect clock (examples/replicated_log_test.slop.handle -> examples/replicated_log/node.slop.tick[std/sim_net.slop.Node] -> monotonic_ms)
```

`hunt` plays many runs with random faults and stops at the first failure.

```slop
let found=hunt(Setup(3,1,3000,1500),1,1500,play)
if found.wrong!="" { show(found,play) }
```

This plays seeds 1 to 1500 with three servers and one client. Each run has 3,000 ms of trouble and then 1,500 ms without faults, all in simulated time. Keep the clients busy until the trouble ends. The faults come at any time, and one that hits an idle group tests nothing.

[The whole test](examples/replicated_log_test.slop) uses groups of one to five servers. It checks that a term never has two leaders, that no committed entry changes or gets lost, that no request counts twice, that no answer is out of date and that everything finishes after the trouble. If there is no trouble at all, every answer has to arrive within 150 ms, except for the first four, which wait until there is a leader.

```sh
./slop run --no-verify --root . examples/replicated_log_test.slop
```

Slop can't prove programs that use `std.sim_net` yet, so your own tests need `--no-verify` too. This one plays 2,200 runs in a second or two. All but the 100 runs without trouble have about 20 faults and 1,600 events each. It prints `no entry was lost, changed or read too late`. Would it catch a bug? When a node starts, it reads its file and saves the same text again. That looks like a waste, so take it out of a copy and run the test again.

```sh
mkdir -p build/unsafe
cp -R examples build/unsafe
sed 's/^  save_log(world,log,path,store)$/  Ok()/' examples/replicated_log/node.slop > build/unsafe/examples/replicated_log/node.slop
./slop run --no-verify --root build/unsafe build/unsafe/examples/replicated_log_test.slop
```

```text
a node forgets: node 0 would lose something without power
first seen with seed 3

let mut faults=Vec[Fault]()
faults.push(Fault(DiskError,1,0,0,0,5)) // at 1 ms, node 0 will have a disk error after 5 more file operations
let found=replay(Setup(3,1,3000,1500),0,faults,play)
```

Seed 3 had 22 faults. `hunt` dropped the ones that weren't needed and shrank the numbers in the rest as far as it could, checking each step with a real run. One disk error remains. The report continues with the trace, which ends like this:

```text
  120  node 0 may not have saved log: error 5
  120  node 0 stops
  ...
  170  node 0 starts
  170  a node forgets: node 0 would lose something without power
```

Node 0 voted for itself, but the last step of its save failed. The new file was there, yet a power failure could still have brought back the old one. After the restart, the node read the new file and relied on it. If that file had held a new entry, the node could have told the leader it had the entry and then lost it. Saving the text again makes it safe first.

To keep this run as a test, import `Fault`, `What` and `replay`, paste the three lines of code and check that `found.wrong` is empty. The report always calls your function `play`, so change that if yours has another name.

To see one run, pass the number of servers and a seed. If the run fails, you get its simplest form.

```sh
./slop run --no-verify --root . examples/replicated_log_test.slop -- 3 5
```

| Name | Purpose |
| --- | --- |
| `Setup(servers,clients,trouble,calm)` | The nodes and how long a run takes. Servers come first and can have any fault. Clients only have trouble with their messages. |
| `next_event(net)` | Advance time until the next event: a program starting, a tick, a message or the end of the run. |
| `Node(net,i)` | One computer. Pass it to your program with `load_net`, `save_net`, `send_net` and `now_net`, its clock in milliseconds. |
| `stop_net(net,i)` | The program exited on its own, for example because it couldn't save. It starts again after 50 ms. After a crash this does nothing, so you can call it whenever a save fails. |
| `running(net,i)`, `time_net(net)`, `disk(net,i)` | Whether the program is running, the time since the start and a node's files. Compare what a node knows with `peek_safe(disk(net,i),path)`, which a power failure can't wipe. |
| `trouble_ms(net)` | When the faults end, in milliseconds from the start. A run with no time for faults returns 0. |
| `hunt(setup,first,seeds,play)` | Find the first seed that fails and simplify its faults as far as it can. |
| `hunt_with(setup,first,seeds,keep,play)` | The same, but only using faults where `keep(fault)` is true, even in the simplified run. To test a lease, which needs clocks that run evenly, return false for `Drift`, `Forward` and `Back`. |
| `random_faults(setup,seed)`, `shrink(setup,seed,faults,play)` | The two steps of `hunt` for one seed. |
| `shrink_more(found,seeds,keep,play)` | Try other seeds while removing faults. Pass the same `keep` as for `hunt_with`, or `\|f\| true` for `hunt`. This can take much longer, but it helps when timing matters. |
| `replay(setup,seed,faults,play)` | One run with these faults. |
| `show(found,play)`, `report(found)` | Print the report, or get its text. After a runtime error, `show` runs the test again to show the message. |
| `remark(net,text)`, `watching(net)` | Add one or more lines to the trace, such as `node 1 leads`, and check whether a trace is being recorded. |

[See all the faults and what the simulation can't show](tools/testing.md#simulate-a-network). A run without a failure is a test, not a proof.

## Check what several clients were told

Client 1 stores `old` under the key `x`. Once that write finishes, client 2 starts writing `new`. Client 3 reads `new` before client 2 hears back. Can a read that starts now still return `old`? With no other writes, that would mean the value went backwards.

[`std.linearize`](std/linearize.slop) checks for contradictions like this. Call `begin` just before a client sends a request and `finish` when it gets the answer. The history is *linearizable* if each call can take effect at a single moment between its start and its answer, in an order that explains all the answers.

```slop
use std.linearize.{Outcome,begin,explain,finish,linearize,new_history,register}

fn main()->Unit = {
  let h=new_history()
  let a=begin(h,1,"x","put\told")
  finish(h,a,"ok")
  let b=begin(h,2,"x","put\tnew")
  let c=begin(h,3,"x","get")
  finish(h,c,"new")
  let d=begin(h,1,"x","get")
  finish(h,d,"old")
  finish(h,b,"ok")
  match linearize(h,register,"",100000) {
    Linearizable => print_line("every answer makes sense"),
    Violation(n) => print_bytes(explain(h,register,"",100000,n)),
    Unknown(n) => print_line("this is too hard to check")
  }
}
```

The program prints the following diagram.

```text
client 1 called get on x and got old, but x could only be new.

client 1  put old  |--|              ok
client 3  get            |--|        new
client 1  get                  |--|  old

1 other call on x doesn't explain this answer, no matter when it took effect.
```

Time runs from left to right. Client 3 saw `new` before client 1 started reading. No matter when client 2's write took effect, it cannot explain both reads.

If a client times out, leave out `finish`. The call may take effect at any time after it starts, or never.

`linearize` spends up to `budget` steps per key. It can make a few more searches of that size to locate the first conflicting answer. With a tight budget, it can find a conflict while missing an earlier one. If it can neither find a conflict nor confirm that the answers make sense, it returns `Unknown(n)` at call `n`. Treat that as a failed test. Try 100,000 steps for a few clients making a few dozen calls per key.

`register` describes a service with `get`, `put` and `cas` (compare and swap), with tabs between the parts. For another service, write a function that takes its state, a call and the answer and returns the next state, or `None` if the answer is wrong. This one adds numbers and answers with the new total.

```slop
use std.option.{Option}

fn counter(total call:Bytes,reply:Option[Bytes])->Option[Bytes] !{alloc,state} = {
  let next=number_text(parse_num(total)+parse_num(call[4..call.len]))
  match reply {
    Some(answer) => if answer==next then Some(next) else None,
    None => Some(next)
  }
}
```

Then `linearize(h,counter,"0",100000)` checks calls such as `begin(h,1,"","add 5")`. The reply is `None` if the client got no answer. The state must not depend on the answer in any other way, so this can't describe a service that picks something itself, such as a random number.

### Read two keys at once

Suppose a single write changes `x` and `y` from `(10, 20)` to `(13, 17)`. A read overlaps the write and gets `(10, 17)`. Checked separately, each value looks fine. The read of `x` could have come first and the read of `y` last. But that pair never existed. This is a *torn read*.

Use `key_values` to check the whole map. Give every call the same history key, such as `"map"`, and put the actual keys inside the call text, even when a call touches only one key. Record one `begin` and one `finish` for the pair.

```slop
use std.linearize.{Outcome,begin,explain,finish,key_values,linearize,new_history}

fn main()->Unit = {
  let h=new_history()
  let first=begin(h,1,"map","put2\tx\t10\ty\t20")
  finish(h,first,"ok")
  let write=begin(h,1,"map","put2\tx\t13\ty\t17")
  let read=begin(h,2,"map","get2\tx\ty")
  finish(h,write,"ok")
  finish(h,read,"10\t17")
  match linearize(h,key_values,"",100000) {
    Linearizable => print_line("every answer makes sense"),
    Violation(n) => print_bytes(explain(h,key_values,"",100000,n)),
    Unknown(n) => print_line("this is too hard to check")
  }
}
```

The first line of the report shows both possible states.

```text
client 2 called get2 x y on map and got 10 17, but map could only be x 10 y 20 or x 13 y 17.
```

Separate fields with tabs. Keys must be nonempty, and the two keys in a pair must be different. A missing key reads as `""`, and writing `""` removes it.

| Call | Answer |
| --- | --- |
| `get KEY` | The value of `KEY` |
| `put KEY VALUE` | `ok` |
| `cas KEY OLD NEW` | `yes` if the value was `OLD` and is now `NEW`, otherwise `no` |
| `get2 K L` | Both values from the same moment, in the order requested, separated by a tab |
| `put2 K A L B` | `ok` after setting `K` to `A` and `L` to `B` together |

Start with `""` for an empty map. For a nonempty starting map, list each key once in byte order, followed by its nonempty value, with tabs between all fields. If calls on different keys are independent, stick with `register` and give each key its own history key so the checker can search them separately.

### Compare and swap

Two clients read `red` and each tries to replace it. One sends `cas x red blue`, the other `cas x red green`. With no other writes, only one can get `yes`. The store records each comparison and its proposed change together in one log entry. Every node compares the value when it applies that entry, after all earlier entries. The loser gets `no`. If a client misses the reply, it can retry with the same client name and request number. As long as this is still that client's latest write, it gets the original answer even if the value is `red` again.

### Find a stale read

[This key-value store](examples/replicated_kv/node.slop) keeps its data on several computers. Like the log above, it uses Raft and needs a majority of nodes that can exchange messages promptly. A `get` or `get2` needs no log entry. A `put2` stores both changes in one entry. Snapshots replace old entries. Each node remembers the request number and answer for each client's last write, so a retry cannot apply the same change twice. A repeated read may see a newer value. Clients use the first answer and ignore later copies.

In [its test](examples/replicated_kv_test.slop), two callers continuously get, put and swap texts. Two more only read, and each of them shares a computer with a server. If no answer comes, they ask another server, and sometimes they give up. The test plays 1,000 runs. In the 100 runs with five servers, clients mix `cas` with `get2` and `put2`, and the test checks the whole map. The other runs check each key separately. At the end of each run, the test passes the calls to `linearize`.

```sh
./slop run --no-verify --root . examples/replicated_kv_test.slop
```

The test prints `every answer made sense`. For `get` and `get2`, the store uses **ReadIndex**. When a read arrives, the leader records its current term and commit index and starts a fresh round of messages. Before replying, it must still lead in that term, hear back from a majority (including itself), and apply every entry through the recorded index. A new leader also waits for its first entry in the current term to commit and take effect. Neither `get` nor `get2` adds a log entry or relies on a clock.

What if the leader skips the majority check? Remove it from a copy to see what happens.

```sh
mkdir -p build/unsafe
cp -R examples build/unsafe
sed 's/ && is_confirmed(raft,read.round)//' examples/replicated_kv/raft.slop > build/unsafe/examples/replicated_kv/raft.slop
./slop run --no-verify --root build/unsafe build/unsafe/examples/replicated_kv_test.slop
```

Here are the key lines from the report.

```text
a wrong answer: client 3 called get on x and got ""
first seen with seed 45

let mut faults=Vec[Fault]()
faults.push(Fault(Alone,125,0,0,159,0)) // at 125 ms, node 0 is cut off for 159 ms
let found=replay(Setup(3,2,1500,1500),0,faults,play)

    ...
  286  client 3 called get on x and got "", but x could only be t0.2, t1.1 or t1.2.
  286
  286  client 0  put t0.2  |--|        ok
  286  client 3  get             |--|  ""
```

Node 0 led the group until it was cut off. The other two waited for a while, chose a new leader and stored `t0.2`. Client 3 shares a computer with node 0, so it could still reach it. Node 0 thought it was still the leader and answered with its old data.

Clocks could make reads faster. If the others promise to wait before they choose a new leader, the old one can answer alone for a while. This is called a lease. But a computer that pauses or has a slow clock can break the promise. [Another test](tools/test_replicated_kv.py) gives this store a lease and finds old answers after a pause. So this store checks with the group each time instead of relying on clocks.

| Name | Purpose |
| --- | --- |
| `new_history()`, `count_calls(h)` | An empty history, and the number of calls in one. |
| `begin(h,client,key,call)` | Record that a client is about to send a call and return its number. Each key has its own state, so calls on different keys must not affect one another. |
| `finish(h,n,reply)` | Call `n` got this answer. |
| `linearize(h,model,start,budget)` | Check the history. `start` is the state of every key before its first call. |
| `Linearizable`, `Violation(n)`, `Unknown(n)` | The answers fit, the answers through call `n` conflict, or the budget ran out at that answer. |
| `explain(h,model,start,budget,n)` | Show the conflict through the answer to call `n`. The diagram shows up to 30 calls. |
| `describe(h,n)` | One line about a call. |
| `register` | Model for a key holding a text value. |
| `key_values` | Model for a whole map, including [two-key operations](#read-two-keys-at-once). |

In a test with `std.sim_net`, return `describe(h,n)` as the failure. Finding the few calls that matter takes longer, so only do it if `watching(net)` is true and add the text to the trace with `remark(net,explain(h,register,"",100000,n))`.

### Replace one voter

The [key-value store](examples/replicated_kv.slop) can start with one spare. Give every process the same odd number of machines, from 3 to 99, and pass `--spare` on every start. Keep each machine's number and files for its whole life. With five machines, nodes 0 through 3 vote, while node 4 follows the log without voting.

To replace node 2, send the leader `7\treplace\t2` followed by a newline. Here 7 is a client number and each `\t` stands for one tab. A reply of `7\treplaced\t2` means the change has committed. Node 4 now votes in place of node 2. The old node can still follow the log. If the leader itself was replaced, it steps down. If you don't get a reply, retry. This example allows only one replacement per group, and even competing requests learn which node was actually replaced.

The change takes a single log entry. Each node uses the latest configuration in its log for elections, writes and ReadIndex, though an uncommitted proposal can still be overwritten. To finish the change, a majority of the new voters must be able to communicate. With four voters, that takes three machines. Any two groups of three out of the same five share a machine, even if they disagree on who votes. That overlap makes the single step safe. With three voters and one spare, two majorities of two might not overlap at all, so the program rejects that setup.

## Prove a fact inside a function

How do you find the midpoint of two `u32` indices when their sum might overflow? The [midpoint example](examples/contracts/midpoint.slop) halves the distance between them first.

```slop
pub fn midpoint(lo hi:u32)->u32 !{}
  requires lo <= hi
  ensures lo <= out <= hi
  ensures 2*out <= lo+hi < 2*out+2
= {
  let half = (hi-lo)/2
  prove half <= hi-lo
  prove lo+half <= hi
  lo+half
}
```

The first `prove` checks that half the distance fits in the gap. The second checks that adding it to `lo` stays within the upper bound. The contract can use `lo+hi` because it works with mathematical integers. The executable never adds the two indices.

```sh
./slop check examples/contracts/midpoint.slop
./slop focus midpoint --file examples/contracts/midpoint.slop --prove \
  --replace 'prove lo+half <= hi' 'prove lo+half < hi'
```

The second command should fail. When both indices are 1, the distance is zero and the midpoint equals the upper bound. Focus points to the failed claim and leaves the file untouched.

Use [`prove`](design/verification.md#local-proof-statements) for a fact you need inside a function. Use `ensures` for a promise callers can rely on. A `prove` statement generates no runtime check, even with `--no-verify`.

## Keep a check at runtime

Use `assert(condition,message)` for a check that should still run with `--no-verify`. In a verified build, Slop proves that the condition is true whenever the call runs.

The [reservation example](examples/contracts/reserve.slop) has four slots left. Its caller asks for exactly four.

```slop
pub fn reserve(at count limit:usize)->usize !{}
  requires at<=limit && count<=limit-at
  ensures out==at+count && out<=limit
= {
  assert(at<=limit && count<=limit-at,"request exceeds capacity")
  at+count
}

fn main()->usize !{}
  ensures out==0
= if reserve(60,4,64)==64 then 0 else 1
```

Check the example without Z3 or run it with the [saved proof for a 64-bit native build](examples/contracts/reserve-native.proof).

```sh
./slop check examples/contracts/reserve.slop --no-z3
./slop run examples/contracts/reserve.slop --proof examples/contracts/reserve-native.proof
```

To see both checks fail, make a copy that asks for five slots.

```sh
sed 's/reserve(60,4,64)/reserve(60,5,64)/' examples/contracts/reserve.slop >build/over-capacity.slop
./slop check build/over-capacity.slop --no-z3
./slop run build/over-capacity.slop --no-verify
```

The first Slop command reports the call that violates the precondition. The second runs the program, which prints `Slop runtime error: request exceeds capacity` and exits with status 2.

If you have Zig installed, you can check the linked WebAssembly instructions with the [32-bit proof](examples/contracts/reserve-wasm.proof).

```sh
./slop wasm examples/contracts/reserve.slop --proof examples/contracts/reserve-wasm.proof --require-code-proof -o build/reserve.wasm
```

An [assertion](design/verification.md#runtime-assertions) takes a `Bool` and a `Bytes` message. Slop evaluates both arguments even when the condition is true. Use a [`prove` statement](#prove-a-fact-inside-a-function) when the check belongs only in the proof.

## Drop overflow checks a proof makes redundant

[This program](examples/contracts/byte_total.slop) adds up to 16 MiB of bytes. The loop invariant shows the sum always fits, so checking each addition at runtime only slows it down.

```sh
./slop build examples/contracts/byte_total.slop -o build/byte_total
printf 'abc' | ./build/byte_total
```

The build reports `1 overflow check removed`. The program exits with status 43, the total modulo 251. In a copy, remove the `requires` line from `total`. The proof fails and Slop builds nothing.

When every function in a native program is verified, Slop drops all of its overflow checks on `+`, `-` and `*`. Otherwise it can drop them in [the part you prove](#speed-up-one-part-of-a-program). Slop also drops [loop progress checks](design/verification.md#progress-in-while-loops) that it can prove. Index, division, conversion and allocation checks stay. To keep the overflow and progress checks too, pass `--keep-checks` to `check`, `build` or `run`. See [what happens if a proof is wrong](design/verification.md#dropping-overflow-checks).

## Speed up one part of a program

You don't have to prove a whole program to speed up part of it. [This one](examples/compare_files.slop) prints how many bytes differ between two files. Slop can't prove the part that reads files yet, but it can prove [the library that counts](examples/contracts/differences.slop). Build it with `--partial`. You need Python 3.11 or later and [Z3](#verify-a-program-before-you-run-it), or add `--no-z3`.

```sh
./slop build --partial examples/compare_files.slop --root . -o build/compare_files
./build/compare_files examples/line.txt examples/count.txt
```

Slop tries to prove each function on its own. The build reports `2 of 6 functions proved · 9 of 9 overflow checks removed` and names the two functions, both in the library. The other four have no contract and no arithmetic to check. The program prints `8` and exits with status 1 because the files differ.

The library compares blocks of 192 bytes and counts each block in a `u8`, which holds up to 255. The proof shows that a block's count never goes past 192. With no check after each addition, the C compiler can compare 16 or more bytes at a time. On two 16 MiB files, that takes [7.7 to 15.5 times fewer instructions](benchmarks/README.md#dropping-checks-in-part-of-a-program). Once the files are in memory, the whole command runs about 1.5 to 2 times as fast. Not every loop gains this much. With one `usize` counter for the whole file, GCC gains less and Clang's build can get slower.

On an x86-64 processor with AVX2, both libraries need even fewer instructions, and the one with a `usize` counter improves with Clang too. AVX2 works on 32 bytes at a time, but not every processor has it. So Slop writes [two versions](design/verification.md#versions-for-newer-processors) of simple loops without overflow checks, and the program picks one while it runs. The program still works on any x86-64 processor, and you don't have to turn anything on.

Some counters don't even need a proof. If a `usize` starts at 0 just before a `for` loop and that loop adds 1 to it in only one place, it can never be larger than the number of passes. The compiler knows this and leaves out the check in every build. Without its contract, [the library with one counter](benchmarks/no_contract.slop) is just as fast in a `--partial` build. A counter that could go up twice in one pass keeps its check. Here is [the exact rule](design/verification.md#counters-in-for-loops).

If an edit breaks a proof, the program still builds and the checks come back. Change each `192` to `300` in a copy and build that.

```sh
mkdir -p build/longer
cp -R examples build/longer
sed 's/192/300/g' examples/contracts/differences.slop > build/longer/examples/contracts/differences.slop
./slop build --partial build/longer/examples/compare_files.slop --root build/longer -o build/longer/compare_files
```

This time the build reports `0 of 9 overflow checks removed`. It shows where the first proof failed, with `operation can leave the u8 range`, because a block could now hold more than 255 differences. The program still counts `8` for the two files above. Given two files with 300 different bytes in a row, it stops with `addition overflow`. Counting with `n+|1`, which stops at 255, doesn't help either. The contract says that if no bytes match, the library must count all of them. It also says when the count is zero and when it is just the difference in length. It doesn't specify the counts in between, so a [test](lab/test_module_proofs.py) checks them against a sum in Python.

Some functions only work for certain inputs. [This version of the library](benchmarks/equal_lengths.slop) needs two inputs of the same length, and its `requires` clause says so.

```slop
pub fn differences(in a b:[u8])->usize !{}
  requires a.len==b.len
```

The function that calls it has no proof, so nothing shows that the lengths match. The program tests this at the start of each call. If they match, the function runs without overflow checks and [about as fast as the first version](benchmarks/README.md#dropping-checks-in-part-of-a-program). If they don't, it runs with every check and does what it would do without a proof. The report says `differences runs 4 overflow checks only if a call breaks a requires clause`. To see it, put this version into the copy from above and build again.

```sh
cp benchmarks/equal_lengths.slop build/longer/examples/contracts/differences.slop
./slop build --partial build/longer/examples/compare_files.slop --root build/longer -o build/longer/compare_files
```

The two example files have different lengths, so this program stops with `slice out of range`. It does the same without any proof.

Such a test has to be quick. It can compare numbers, `Bool` values, lengths and fields, and use `+`, `-` and `*`. It can also use `/` and `%` if no number can be negative and the divisor can't be zero. Slop doesn't test a clause that calls a function or looks at every item with `all`. It also doesn't test functions without a loop. In those cases, only calls covered by a proof skip the checks. For any other call, the checks stay and the report names one caller. For example, it can say `step keeps 1 overflow check because main calls it without a proof of its requires clause`. With only a few items, a test can cost slightly more than it saves.

If a private record has a `where` rule, every function that builds one needs a proof. If that function has a `requires` clause, all of its callers need a proof too. Otherwise, no proof can use the rule and the report says which function could break it.

Slop can't prove a function on its own yet if it has effects, calls itself or stores or calls other functions as values. If a function without a proof has a contract or a `prove` statement, the report shows what went wrong. `./slop check --partial` prints the same report without building anything. Add `--json` to get a row with a reason for every function, or `--keep-checks` to leave every check in for comparison. If Slop can verify your whole program, leave out `--partial`. That proof also covers effects, recursion and stored functions.

To make a build stop when a proof breaks, [list the libraries with their saved proofs](#check-selected-libraries-in-a-larger-program) instead. For this example on a 64-bit computer, use `--no-verify --module-proofs examples/compare_files.modules.json` in place of `--partial`. That gives the same program without Z3, because the build only replays the saved proofs.

If a proof is wrong, a function can return a wrong number, but it still can't read outside a slice. A proof also assumes that the input doesn't change while the program uses it. This program uses `read`, which makes a copy. With [`mapped`](std/io.slop), another program could still change the file after you open it, and the count could be wrong. See [how a partly verified build works](design/verification.md#in-a-partly-verified-program).

## Check a range before adding

The [cursor example](examples/contracts/advance.slop) advances only if the whole request fits. It keeps the old position when there is too little room. The same rule works when the sum would overflow.

```slop
use std.bounds.{fits_range}

pub fn advance(at count limit:usize)->usize !{}
  ensures out==(if at+count<=limit then at+count else at)
= if fits_range(at,count,limit) then at+count else at
```

The contract uses mathematical integers. At runtime, the addition runs only when [`fits_range`](std/bounds.slop) confirms that the sum is at most `limit`. Try an exact fit, a request one word too large and a request to add one to `usize_max()`.

```sh
./slop run examples/contracts/advance.slop --no-z3
```

On Linux x86-64 you can also check the [linked function](#build-a-verified-native-library) for every input.

```sh
./slop lib examples/contracts/advance.slop --export advance --no-z3 -o build/advance.so
```

## Convert element positions to byte offsets

Suppose each element takes four bytes. The elements starting at index 2 and ending before index 5 occupy bytes 8 through 19. The [byte window](examples/contracts/byte_window.slop) example returns the starting byte and the first byte past the end.

```slop
pub fn byte_window(first last count width:usize)->Window !{}
  requires first<=last<=count && count*width<=usize.max
  ensures out.start==first*width && out.end==last*width
  ensures out.start<=out.end && out.end<=count*width
= Window(first*width,last*width)
```

Slop knows `first<=count` from the two comparisons. Since `width` is unsigned, multiplying both sides by it [preserves their order](design/verification.md#product-certificates). Both offsets fit in `usize` whenever the whole allocation does.

```sh
./slop run examples/contracts/byte_window.slop --no-z3
sed '/requires/s/last<=count/last/' examples/contracts/byte_window.slop >build/bad-window.slop
./slop check build/bad-window.slop --no-z3
```

The first command succeeds silently. The final command reports an overflow in `first*width` because the edit removed the bound tying the requested range to the allocation.

What if the caller can supply any numbers? The same file defines `offset_or(first,last,count,width,fallback)`. It returns the first byte offset for a valid range. If the range is invalid or the whole allocation is too large for `usize`, it returns `fallback`. The [fallible multiplication](#prove-a-product-and-a-division) `count *? width` catches overflow before the call to `byte_window`.

Slop can check the linked instructions for `offset_or` on every input. Run the first command on Linux x86-64, or run the second if you have Zig installed.

```sh
./slop lib examples/contracts/byte_window.slop --no-z3 --export offset_or -o build/offset.so
./slop wasm examples/contracts/byte_window.slop --proof examples/contracts/byte_window-wasm.proof --export offset_or --require-code-proof -o build/offset.wasm
```

## Read a fixed-width row

In `"id:ABCD"`, the header takes three bytes. Each row takes two. Row 1 starts with `C` at byte 5. [This program](examples/contracts/row_byte.slop) proves the same calculation for every input its contract allows.

```slop
use std.offsets.{element_at}

// Read the first byte of a fixed-width row after a header.
pub fn first_byte(in data:[u8],header width:usize,count index:isize)->u8 !{}
  requires width>0 && 0<=index<count && header+count*width<=data.len
  ensures out==data[header+index*width]
= match element_at(header,index,count,width) {
  Ok(at) => data[at],
  Err(e) => 0
}
```

The caller proves that every row fits in `data` and that the selected row exists. [`element_at`](std/offsets.slop) checks the entire extent before returning an offset. The verifier uses its contract to prove that the read is safe and returns the promised byte. The error arm is unreachable under these preconditions.

```sh
./slop run examples/contracts/row_byte.slop --no-z3
sed 's/data\[at\]/data[at+width]/' examples/contracts/row_byte.slop >build/bad-read.slop
./slop check build/bad-read.slop --no-z3
```

The edit reads the next row. Slop finds a failing case with one byte, one row and index 0.

`first_byte` relies on its caller to check the table. Because an outside caller can [break that promise](#rely-on-a-promise-from-the-caller), the same file also includes `first_byte_or`, which checks the table itself and accepts any arguments. If the width is zero, the row does not exist or the table does not fit in `data`, it returns a fallback. Slop can check its linked WebAssembly for every slice, header, width, count and index. You need [Zig](#development-setup) to build it. See how to [call a library that reads your bytes](#search-your-bytes-with-a-verified-library).

```sh
./slop wasm examples/contracts/row_byte.slop --library first_byte_or --no-z3 -o build/row.wasm
```

## Remember a value for a proof

In the [two-transfer example](examples/contracts/balance.slop), both balances fit in a `u32`. Their sum might need 33 bits. Use a [`ghost` binding](design/verification.md#proof-snapshots) to name the exact total and to remember how much was left after the first transfer.

```slop
pub fn pay_twice(mut src dst:u32,first second:u32)->Unit !{state}
  requires first+second <= src && dst+first+second <= u32.max
  ensures src == old(src)-first-second && dst == old(dst)+first+second
= {
  ghost total = src+dst
  transfer(mut src,mut dst,first)
  ghost remaining = src
  transfer(mut src,mut dst,second)
  prove remaining-src == second
  prove src+dst == total
}
```

`old(src)` always means the balance at function entry. `remaining` means the balance after the first call, even after the second call changes it. Both `ghost` bindings disappear when Slop generates code.

```sh
./slop check examples/contracts/balance.slop
./slop focus pay_twice --file examples/contracts/balance.slop --prove \
  --replace 'src+dst == total' 'total <= u32.max'
```

The second command should fail. Balances of 2 and 4,294,967,294 add up to 4,294,967,296, which is one more than `u32.max`. The original program proves that the sum stays constant. The source proof covers both balances. You can also [check the exit instructions](#check-a-native-executable) of this command or [check a transfer for every input](#check-a-transfer-in-linked-code).

## Reuse a verified helper

How many 4,096-byte pages does a file need? An empty file needs none. Otherwise, find the page containing its last byte and add one because pages start at zero.

The [page counter](examples/contracts/pages.slop) uses two [helpers](examples/contracts/offsets.slop) in its contract.

```slop
use offsets.{last_byte,page_of}

pub fn pages(length:usize)->usize !{}
  ensures out==(if length==0 then 0 else page_of(last_byte(length))+1)
= if length==0 then 0 else (length-1)/4096+1
```

`last_byte` requires a positive length. The verifier checks that condition on the branch that uses it. It also proves that `last_byte(length)` equals `length-1` and `page_of(offset)` equals `offset/4096`. The contract can use both results without calling either helper at runtime. Subtracting one first avoids overflow near `usize.max`.

```sh
./slop focus pages --file examples/contracts/pages.slop
./slop check examples/contracts/pages.slop
./slop focus pages --file examples/contracts/pages.slop --prove \
  --replace 'length-1' 'length'
```

The first command [shows both helper contracts](tools/focus.md#see-the-helpers-in-a-proof), and the second verifies the program. The edit should fail. At exactly 4,096 bytes the last byte is at offset 4,095. The edited function would count two pages. See [which helpers a proof can use](design/verification.md#proof-calls).

## Read a slice in a proof

[`peek`](examples/contracts/peek.slop) returns the byte at offset `i`, or zero if the input ends before that byte. Its contract uses `at` to describe the answer. The implementation takes a slice starting at `i` and reads its first byte.

```slop
pub fn peek(src:Bytes,i:usize)->usize !{}
  ensures out==at(src,i)
= {
  if i>=src.len { return 0 }
  prove suffix(src,i)
  widen(head(src[i..src.len]))
}
```

The [lemma](#prove-a-lemma-once) `suffix` says that the first byte of `src[i..src.len]` is `src[i]`. Its precondition requires `i<src.len`. Try letting the end position through.

```sh
./slop run examples/contracts/peek.slop
./slop focus peek --file examples/contracts/peek.slop --prove \
  --replace 'i>=src.len' 'i>src.len'
```

Expect `precondition`. An empty input with `i=0` reaches the lemma with no first byte to read. You can also [replay the saved proof](examples/contracts/peek-wasm.proof) of the original program without installing Z3.

```sh
./slop certify examples/contracts/peek.slop --target wasm32-wasi \
  --recheck examples/contracts/peek-wasm.proof
```

## Prove a stored call

[This example](examples/contracts/steps.slop) moves a byte up one step. At 255 it goes down to 254. The two functions accept different inputs. `up` requires `n<255`, and `down` requires `n>0`.

```slop
pub type Step = static fn(u8)->u8 !{}

pub fn apply(step:Step,n:u8)->u8 !{}
  requires (if step==up then n<255 else n>0)
  ensures out==step(n)
= step(n)
```

In the contract, `step==up` asks whether `step` holds the named function `up`. The `ensures` clause uses the selected function's proved equation. The executable calls the function once.

```sh
./slop check examples/contracts/steps.slop --json
./slop focus bounce --file examples/contracts/steps.slop --prove \
  --replace 'choose(n<255)' 'choose(true)'
```

The first command lists the possible targets under `static_functions`. The second makes `bounce` choose `up` every time. Expect `precondition` with `n=255` and `step` set to `up`. The file stays unchanged.

Use these saved proofs to run on a 64-bit host or build WebAssembly without Z3.

```sh
./slop run examples/contracts/steps.slop --proof examples/contracts/steps-native.proof
./slop wasm examples/contracts/steps.slop --proof examples/contracts/steps-wasm.proof \
  -o build/steps.wasm
```

Each command replays 27 source questions. [Calls through stored functions](design/verification.md#stored-functions) use the runtime stack guard. The linked instruction checker does not cover these calls.

## Replace one stored function

[This table](examples/contracts/routes.slop) holds functions that move a byte up or down. Calling `replace` returns the previous function so the caller can still use it.

```slop
pub fn replace(mut table:Vec[Action],i:usize,next:Action)->Action !{state}
  requires i<table.len
  ensures out==old(table[i])
  ensures table.len==old(table.len) &&
          all(0,table.len,|j| table[j]==(if i==j then next else old(table[j])))
= {
  let previous=table[i]
  table.set(i,next)
  previous
}
```

The second promise covers every entry. Slot `i` gets `next`, and every other slot keeps its old function. Try writing to slot 0 every time.

```sh
./slop run examples/contracts/routes.slop --no-z3
./slop focus replace --file examples/contracts/routes.slop --prove --no-z3 \
  --replace 'table.set(i,next)' 'table.set(0,next)'
```

Expect `postcondition`. In a two-entry table, writing to slot 0 leaves slot 1 unchanged when the caller asked to update slot 1. The counterexample shows the function names. Read the [vector proof rules](design/verification.md#vectors-of-functions) for the allocation assumptions.

## Prove a lemma once

A **lemma** is a fact you prove once and use in other proofs. For example, splitting a nonempty range at its midpoint gives two useful facts. The midpoint is inside the range, and the right half gets the extra element when the length is odd.

The [shared lemma](examples/contracts/halves.slop) states these facts about a length `n`. It returns `Unit` because the promises describe its input.

```slop
pub fn split_fits(n:usize)->Unit !{}
  requires n>0
  ensures n/2<n
  ensures 0<n-n/2<=n
  ensures n-n/2==(n+1)/2
= {
  prove n==2*(n/2)+n%2
}
```

In the [binary search](examples/contracts/lower_bound.slop), the remaining range starts at `lo` and ends just before `hi`. Inside the loop, `lo<hi` establishes the precondition. The next two lines let the verifier use all three promises and check the midpoint calculation.

```slop
prove split_fits(hi-lo)
let mid=lo+(hi-lo)/2
```

For any sorted byte slice, the search returns the first position with a byte at least as large as the key. It returns the length if the key is larger than every byte. The contract covers duplicates and empty slices. Slop checks that the input is sorted at each call, every read is in bounds and every iteration shortens the range.

```sh
./slop check examples/contracts/lower_bound.slop
./slop focus lower_bound --file examples/contracts/lower_bound.slop --prove \
  --replace 'hi=mid' 'hi=mid+1'
```

The edit should fail. With one byte left, `mid` equals `lo`, so `mid+1` can leave `hi` unchanged.

[Round up a half](examples/contracts/upper_half.slop) uses the same lemma to compute `(n+1)/2` as `n-n/2`. That works even when `n` is `usize.max`. Slop can replay the proof for this example and the [binary search](#build-a-byte-search-without-z3). See the [lemma rules](design/verification.md#lemmas) for what Slop checks at each use.

## Say what a loop adds up

A van can carry a certain load. How many parcels fit if you take them in order? To promise that, a contract needs the weight of the first few parcels, and `all` can't add anything up. Write a small function that calls itself and use it in the contract.

```slop
fn total(in weights:[u32])->u64
  requires weights.len<=1000000
  decreases weights.len
= if weights.len==0 then 0 else total(weights[0..weights.len-1])+u64(weights[weights.len-1])

pub fn fitting(in weights:[u32],limit:u32)->usize
  requires weights.len<=1000000
  ensures out<=weights.len && total(weights[0..out])<=limit
  ensures out<weights.len ==> total(weights[0..out+1])>limit
= {
  let mut load=u32(0)
  for i in 0..weights.len
    invariant load==total(weights[0..i]) && load<=limit {
    if weights[i]>limit-load { return i }
    load=load+weights[i]
  }
  weights.len
}
```

An empty list weighs zero. For a non-empty list, `total` adds the last parcel's weight to the total for all the earlier parcels. The contract then says that the first `out` parcels fit, and that one more would be too heavy.

The loop computes the same number from the front, so its invariant compares `load` with the total of the parcels so far. Slop follows the definition for one more parcel in each round. It also knows that a total never shrinks, which it needs for the early return. Only the proof calls `total`, so the program pays no runtime cost for it.

```sh
./slop check examples/contracts/parcels.slop
./slop focus fitting --file examples/contracts/parcels.slop --prove \
  --replace 'weights[i]>limit-load' 'weights[i]>=limit-load'
```

The edit should fail. It leaves out a parcel that fits exactly.

Without the limit in `requires`, the check fails inside `total` with `operation can leave the u64 range` and tells you what limit you need. Leave out `decreases` and it asks for one. Remove the last element at each step so the definition matches a loop that reads from the front. See [what a definition can look like](design/verification.md#recursive-functions-in-contracts).

### When the solver gives up

If Slop runs out of steps, the claim may still be true. For example, Slop can’t prove the postcondition here.

```slop
pub fn add_sizes(a b block:u32)->u64 !{}
  requires 0<block && a%block==0 && b%block==0
  ensures out==a+b && out%block==0
= u64(a)+u64(b)
```

Each size is a whole number of blocks, so their sum must be one too. Slop just needs help with the last step. Give it a lemma saying a multiple of the block size leaves no remainder, then apply it to the total number of blocks.

```slop
fn whole(k block:u64)->Unit !{}
  requires 0<block
  ensures (k*block)%block==0
= ()

pub fn add_sizes(a b block:u32)->u64 !{}
  requires 0<block && a%block==0 && b%block==0
  ensures out==a+b && out%block==0
= {
  let k=u64(a/block)+u64(b/block)
  prove a+b==k*block
  prove whole(k,u64(block))
  u64(a)+u64(b)
}
```

The message points to the open claim and suggests what to try. In a loop, check whether an invariant tells Slop enough about earlier iterations. If a vector might grow too large, use `requires` to limit the input length when callers can meet that limit. If you suspect a mistake, [test the contract on generated inputs](#test-a-contract-on-generated-inputs). Slop [tries several ways to prove a claim](design/verification.md#when-the-solver-gives-up) before it gives up.

## Save and replay a proof

The [status filter](examples/contracts/service.slop) comes with a [saved proof](examples/contracts/service.proof). Try it from a fresh checkout with the usual bootstrap tools and Python 3.11 or later.

```sh
make check-certificate
```

This builds the compiler if needed, then runs the checker with Python’s third-party packages disabled. It creates native proofs for the [TypeScript reader](#prove-the-typescript-reader-from-source) and for the filter with both imports, along with a WebAssembly proof for binary search. It checks all three new proofs, then replays every saved proof in the repository, including [byte offsets](#convert-element-positions-to-byte-offsets) and [a fixed-width row read](#read-a-fixed-width-row). You do not need Zig or Z3 to run this command. For the filter, expect 11 witnesses, 7 refutations and `0 solver queries`.

To replay only the saved proofs, run `python3 tools/replay_proofs.py`. After you change a file, this shows which saved proofs no longer match it. A native proof needs a compiler with the same word size, so a 64-bit build skips the one saved proof for 32-bit computers and says so.

To make a new proof for your native target, [set up verification](#verify-a-program-before-you-run-it) and run both commands from the repository root.

```sh
./slop certify examples/contracts/service.slop -o build/service.proof
./slop certify examples/contracts/service.slop --recheck build/service.proof
```

The first command uses Z3 to check the source. Before it saves the evidence, Slop replays the whole proof with the independent checker. The second rebuilds the questions from the current source and checks the evidence using only the Slop compiler and Python’s standard library.

The source files and proof can move together. Change a file, even a comment in an import, and Slop asks for a new proof. The proof covers the source. To check the linked instructions, [recheck the executable](#check-a-native-executable) separately.

For a module without a `main` function, name a contracted function with `--library`. For a WebAssembly program, use `--target wasm32-wasi` on both commands. Neither example needs a linker.

```sh
./slop certify examples/contracts/validated.slop --library selected -o build/filter.proof
./slop certify examples/contracts/batches.slop --target wasm32-wasi -o build/boxes.proof
```

[The certificate checker](design/verification.md#source-proof-certificates) handles linear integer arithmetic, [multiplication and division](#prove-a-product-and-a-division), Booleans, reads from typed integer slices, [byte strings](#build-a-byte-search-without-z3), [claims about every index in a range](#find-the-first-maximum), [sequential output](#prove-what-a-program-prints), [owned vectors](#prove-what-an-append-preserves), [byte counts](#prove-recursion-across-files) and [parallel folds](#prove-a-parallel-byte-count). It can check loops, recursion, records and variants that use those operations. It stops if it cannot build or check the proof. Other verified programs can still use `./slop check`.

## Check the proof kernel itself

A small checker decides whether the evidence in a saved proof settles its questions. The [rules of that checker](design/proof-kernel.md) have a [proof in Lean](proofs/kernel/README.md). On Linux with an x86-64 processor, two commands check it. You need `curl`, `zstd` and a C compiler.

```sh
make fetch-lean
make check-kernel-proof
```

The first one downloads Lean 4.37.1, compares it with a pinned hash and unpacks it into `build/lean`. Together that takes about 4 GB while it runs. `make clean` deletes it along with the rest of `build`. The second one builds the proof and lists its axioms, the statements that it assumes. They must be Lean's own. It then replays every saved proof in the repository and has the proved checker decide each question again. That takes about a minute. The last line before the tests counts the questions.

The proof covers the rules of the checker. It doesn't cover the Python code that `./slop check` and `./slop verify` run, or the code that writes the questions. The [verification page](design/verification.md#a-proof-of-the-kernels-rules) lists what you still have to trust.

On a 64-bit computer, the one saved proof for 32-bit computers is skipped. To include it, install a 32-bit C library and run `make build/slopc32` first. On another system, [install Lean](https://lean-lang.org/install/) yourself and run only the second command. It stops if the version is wrong.

## Check the contract suite without Z3

From the repository root, run the [contract suite](examples/contracts/tests.tsv) with the native compiler and Python 3.11 or later.

```sh
make check-no-z3
```

Expect `51/51 passed`. The suite covers 43 programs, and some run on more than one input. For example, the [supervised counter](#handle-a-missing-worker-reply) runs on both empty input and several lines of text.

Slop generates a fresh proof, checks it against the source and builds the program from the checked tree. The test runner compares stdout, stderr and the exit status with the expected results. Python runs with third-party packages disabled. [Checking the linked instructions](design/verification.md#linked-integer-checks) is a separate step available for some programs.

## Build without Z3 or a saved proof

You can prove and run the [increment example](examples/contracts/increment.slop) with the native compiler, the usual C toolchain and Python 3.11 or later. Run these commands from the repository root.

```sh
make ready
./slop check examples/contracts/increment.slop --no-z3
./slop run examples/contracts/increment.slop --no-z3
```

`check` should report two functions and four obligations. `run` repeats the proof, builds the program and exits with status zero. Neither command needs a proof file.

With `--no-z3`, Slop [constructs a proof](design/verification.md#local-proof-search) in memory, reads the source again and replays the proof before letting the build proceed. If the sources change, the proof is incomplete or the program needs a rule the local checker lacks, the command stops. To keep a copy of the proof, use [`certify --no-z3`](#make-a-proof-without-z3).

On Linux x86-64 you can also require Slop to check the exit instructions and then recheck the executable without running it.

```sh
./slop build examples/contracts/increment.slop --no-z3 --require-code-proof -o build/direct
./slop check examples/contracts/increment.slop --no-z3 --recheck build/direct
```

The [test runner](tools/testing.md), [native libraries](#build-a-verified-native-library) and [WebAssembly builds](#prove-the-linked-webassembly) also accept `--no-z3`. Each uses the same source proof rules. You cannot combine `--no-z3` with `--proof FILE`, `--cache-dir` or `--no-verify`.

## Read a counterexample without Z3

Try passing 255 to a function that adds one to a byte. Make the change in a copy so the example stays intact.

```sh
sed 's/add_one(41)/add_one(255)/' examples/contracts/increment.slop > build/bad-call.slop
./slop check build/bad-call.slop --no-z3
```

The check should fail. Slop points to the call in `main` and shows the precondition beside the argument that breaks it.

```text
requires n < 255
add_one(n=255)
```

For a machine-readable report, add `--json` and look for `"code": "precondition"` and `"arguments": {"n": 255}`. The report quotes the clause exactly as written, while the text above leaves out any comments inside it. Other counterexamples can describe a loop state the invariant allows but the program never reaches, or a result a helper’s contract allows but its body never returns. The [witness and replay fields](design/verification.md#counterexamples-from-local-proofs) tell you which case you’re looking at.

## Make a proof without Z3

The [increment example](examples/contracts/increment.slop) adds one to a byte. Its precondition rules out 255. Slop can find the proof, check it and save it with just the native compiler and Python 3.11 or later. Start in the repository root.

```sh
make ready
./slop certify examples/contracts/increment.slop --no-z3 -o build/fresh.proof
./slop certify examples/contracts/increment.slop --recheck build/fresh.proof
```

Expect four witnesses, four refutations and `0 solver queries`. For example, zero is an allowed input. An overflow would need an input of at least 255, contradicting the precondition. Slop checks each answer before using it and then replays the entire proof before saving the file.

On Linux x86-64 you can use that new proof to check a real executable, still without Z3.

```sh
./slop build examples/contracts/increment.slop --proof build/fresh.proof --require-code-proof -o build/fresh
./slop check examples/contracts/increment.slop --proof build/fresh.proof --recheck build/fresh
./build/fresh
```

The executable exits with status zero. Slop checks the exit instructions separately from the source proof.

`--no-z3` changes how Slop searches for a proof. Verification stays on. Try it with linear integer arithmetic, [multiplication and division](#prove-a-product-and-a-division), Booleans, [read-only integer slices](#replay-a-proof-about-a-slice), [bounded ranges](#find-the-first-maximum), [byte strings](#build-a-byte-search-without-z3), [owned vectors](#prove-what-an-append-preserves), [byte counts](#prove-recursion-across-files) and [parallel folds](#prove-a-parallel-byte-count). The [local search](design/verification.md#local-proof-search) has a work limit. If it cannot finish a proof, the command fails and leaves any previous proof in place. Ordinary `certify` uses Z3 and can find proofs that local search misses.

## Prove the TypeScript reader from source

The [TypeScript reader](apps/ts/README.md#what-the-reader-proves) includes the UTF-8 decoder, line searches and the code that skips comments. To make and check a fresh proof with the native compiler and Python’s standard library, run these commands from the repository root.

```sh
make ready
./slop certify apps/ts/utf8.slop --library char_at --no-z3 -o build/reader.proof
./slop certify apps/ts/utf8.slop --library char_at --recheck build/reader.proof
```

The first `./slop certify` command reads the source and creates a new proof without consulting either saved reader proof. The second checks that new file against the source. Both runs should report `40 witnesses`, `336 refutations` and `0 solver queries`. The proof covers all 20 functions in the module, including the rule that malformed input consumes exactly one byte.

This is a source proof. See [what the TypeScript build checks](apps/ts/README.md#what-the-build-checks) for the other modules and the parts of the toolchain you still trust.

## Replay a proof about a slice

In a [window of a slice](examples/contracts/window.slop), index 0 is the first element of that window. For example, in `[10,20,30,40]` the window from 1 up to 3 contains `[20,30]`. Looking up index 1 should return `Ok(30)`. Index 2 should return `Err(2)` because the window holds only two elements.

```slop
pub fn window_at(in xs:[u32],lo hi i:usize)->Result[u32,usize] !{}
  requires lo<=hi && hi<=xs.len
  ensures match out {
    Ok(value) => i<hi-lo && value==xs[lo+i],
    Err(index) => i>=hi-lo && index==i
  }
= {
  let window=xs[lo..hi]
  get(window,i)
}
```

The [lookup helper](examples/contracts/lookup.slop) reads `window[i]`. The contract refers to `xs[lo+i]`. Slop checks the bounds and proves that both expressions read the same cell. To replay the [saved proof](examples/contracts/window-wasm.proof) without Z3 or Zig, run the following command.

```sh
./slop certify examples/contracts/window.slop --library window_at \
  --target wasm32-wasi --recheck examples/contracts/window-wasm.proof
```

The module has no `main`. Here `--library` selects the function and `--target` fixes the word size. Expect four witnesses, six refutations and zero solver queries. This checks the [source proof](design/verification.md#slice-certificates). The linked-code checkers accept [byte slices](#search-your-bytes-with-a-verified-library) but not slices of wider integers.

## Find the first maximum

Which index should win a tie? [This scan](examples/contracts/max_index.slop) returns 1 for `[2,8,4,8]`. The contract tells you why.

```slop
  requires xs.len>0
  ensures (out<xs.len && all(0,xs.len,|i| xs[i]<=xs[out])
           && all(0,out,|i| xs[i]<xs[out]))
```

The first `all` says that no reading is larger than the chosen one. The second says that every earlier reading is strictly smaller. The loop maintains both facts for the part of the slice it has already visited.

Replay the [saved proof](examples/contracts/max_index-wasm.proof) without Z3. Slop checks two witnesses and 18 refutations, including the step from one loop iteration to the next.

```sh
./slop certify examples/contracts/max_index.slop --library max_index \
  --target wasm32-wasi --recheck examples/contracts/max_index-wasm.proof
```

With Z3 installed, try a change that picks the last maximum. This leaves the file alone.

```sh
./slop focus max_index --file examples/contracts/max_index.slop --prove \
  --replace 'xs[i]>xs[best]' 'xs[i]>=xs[best]'
```

Expect `invariant_step`. For example, with `[0,0]` the second reading replaces the first. The earlier reading now equals the chosen one, breaking the rule that earlier readings must be strictly smaller.

## See what a contract leaves open

A proof shows that the code keeps its contract. It can't show that the contract asks for enough. Suppose we forgot the second `all` in [the search above](#find-the-first-maximum). These commands remove it and ask whether any input has two allowed results.

```sh
sed 's/&& all(0,out.*/)/' examples/contracts/max_index.slop >build/any-max.slop
./slop check build/any-max.slop --library max_index --outcomes
```

```text
verified source · 1 function · 16 obligations · 1 loop
max_index allows more than one result for the same input
  max_index(xs=[2, 2])
  → out=1
  → out=0 (what your code does)
```

The code still returns the first maximum, so its proof passes. The contract no longer says which one to return, and a rewrite that picked the last would pass too. Run the check on the original file and Slop proves that every input has one result.

Some contracts leave a choice on purpose. A retry policy might promise only the longest delay. `--outcomes` reports the choice and never fails a check because of it. If the search ends without an answer, Slop says so. One result for each input means the contract is precise. It can still ask for the wrong thing.

You can ask before you write the code. Give the function a placeholder body such as `0` and add `--outcomes` to `focus --prove`. [Focus answers](tools/focus.md#see-what-a-contract-leaves-open) even when the body fails its proof. It also tells you if no result could meet the contract for the input that failed.

## Check a program against your own promises

Suppose `app/main.slop` imports `app/bank.slop`. Keep your contracts outside the author's checkout, in a folder only you can change. Mirror the module paths under that folder. To check what the bank pays, write `promises/bank.slop` like this.

```slop
pub fn payout(n:u32)->u32 !{}
  ensures out<=500
  ensures n<=500 ==> out==n
= 0
```

The `0` is a placeholder. Slop checks that the author's code meets its own contracts, then proves those contracts imply yours. If the author's contract allows a payout of 1,000, Slop can show a request for which that payout is legal, even if today's code never pays that much.

You can also keep laws about several calls in `promises/laws.slop`. Here, applying the limit again must leave the first payout unchanged.

```slop
use bank.{payout}

pub fn twice(n:u32)->Bool !{}
  ensures out
= {
  let paid=payout(n)
  payout(paid)==paid
}
```

```sh
./slop check --expect promises app/main.slop
```

Slop proves the body of each law from **your** contracts. Make each law a pure Boolean function with `ensures out` that calls the public functions you specified directly. Keep all the modules your contracts and laws import in your folder, including any standard library modules. Slop refuses symbolic links, hard links, empty lists and contracts that allow every result. Use concrete functions and keep the default Z3 check. To check a library, add `--library NAME`.

Include only the public functions and `main` that you care about. Give each a contract and a body that type-checks. If the program stops importing a module you named, Slop checks it separately and tells you. Checking a module alone can't prove that the program uses it. Give `main` its own promise about the output if that matters to you.

## Keep the promises of an older version

A proof checks the code against the contract it has now. If the same edit also relaxed the contract, the proof still passes. Compare with an older version to catch that. This command compares the weakened search from the last section with the original:

```sh
./slop check build/any-max.slop --library max_index --baseline examples/contracts/max_index.slop
```

It should fail with this message, except that yours shows the full path of the file:

```text
examples/contracts/max_index.slop:4:3 max_index now allows a result the baseline ruled out
ensures (out<xs.len && all(0,xs.len,|i| xs[i]<=xs[out])
           && all(0,out,|i| xs[i]<xs[out]))
max_index(xs=[0, 0])
  → out=1
Your code gives out=0 here. The baseline allows that, but the new contract does not promise it.
```

Swap the two files and the check passes, because a new version may promise more. It may also accept more inputs. It can't ask its callers for more, remove a function, change a signature or gain an effect. If the old contract left a choice on purpose, the new one can keep that choice but can't widen it.

Slop reads the contracts and types of the old version. The old code still has to compile, but Slop never proves it. Get an old file with a command such as `git show v1.2:search.slop >build/old.slop`. If the old file imports others, check out the whole old version and pass its folder with `--baseline-root`. The [design notes](design/verification.md#comparing-two-versions) list what the comparison covers.

## Build with a saved proof

On Linux x86-64 you can build [the increment example](examples/contracts/increment.slop) using [its native 64-bit certificate](examples/contracts/increment.proof). You need the usual bootstrap tools and Python 3.11 or later. You can run these commands without installing Z3.

```sh
make ready
./slop build examples/contracts/increment.slop --proof examples/contracts/increment.proof --require-code-proof -o build/increment
./slop check examples/contracts/increment.slop --proof examples/contracts/increment.proof --recheck build/increment
./slop run examples/contracts/increment.slop --proof examples/contracts/increment.proof
```

The `build` command replays eight source questions before compiling the program and checks that the executable exits with status zero. The `check` command verifies the saved executable without running it. The `run` command builds and runs a fresh copy and prints nothing on success.

For your own program, [save a native proof](#save-and-replay-a-proof) and pass it to `check`, `build` or `run` with `--proof FILE`. The target, word width and source files must match. For example, the [WebAssembly sample](examples/contracts/service.proof) belongs to a different target. A missing or invalid proof stops the command. You cannot combine `--proof` with `--no-verify` or `--cache-dir`.

The same [native code checks](#check-a-native-executable) apply. Use `--require-code-proof` if the build needs to check the linked instructions. A program with a loop can replay its source proof and use the usual C runtime.

## Check selected libraries in a larger program

If a program uses features the verifier cannot handle yet, you can still check the libraries it imports. This is an explicit opt-out for the rest of the program. Ordinary builds still require proof for the whole program.

Try it on a 64-bit host with the [status filter](examples/contracts/validated.slop). This small example also supports [full verification](#verify-a-program-before-you-run-it), so you can see what changes when you narrow the check.

```sh
./slop check examples/contracts/service.slop --no-verify --module-proofs examples/contracts/service.modules.json
./slop build examples/contracts/service.slop --no-verify --module-proofs examples/contracts/service.modules.json -o build/partial-service
./build/partial-service
```

The [list](examples/contracts/service.modules.json) names the library, a public function and its saved proof. Paths are relative to the directory containing the list.

```json
[
  {"source": "validated.slop", "entry": "selected", "proof": "validated.proof"}
]
```

Slop replays six obligations for four functions in `validated.slop` and `status.slop` without Z3. It [compares their generated C](design/verification.md#check-selected-libraries) with the code inside the service. The report lists `service.slop` under **Verification disabled for**. The executable exits with status zero. This partial check says nothing about the caller's exit status. The build stops if a saved proof no longer matches. To have Slop look for proofs itself and build either way, use [`--partial`](#speed-up-one-part-of-a-program). If the proved files do arithmetic, the build also [drops their overflow checks](#speed-up-one-part-of-a-program).

Use `--json` with `check` or `build` for a report with `"verification":"partial"`. Each file in `modules` has its own verdict. You can pass the same options to `run`, which keeps the program's output separate from diagnostics.

To save a proof for your own library, run `./slop certify FILE --library NAME -o PROOF` with Z3 installed or [try `--no-z3`](#make-a-proof-without-z3). Choose a pure library with no callbacks, recursion or `main`. Every public function in the library and its dependencies must accept every well-typed input. Private helpers can still use `requires`.

For a larger example, [check the reader and position calculations in the TypeScript front end](apps/ts/README.md#what-the-build-checks). Its build requires both proofs every time.

## Build a byte search without Z3

In `"abbc"`, both positions 1 and 2 hold `b`. The [binary search](examples/contracts/lower_bound.slop) must return 1 for that key. More generally, it finds the first position where the byte is at least as large as the key. If no byte qualifies, it returns the length.

The [native proof](examples/contracts/lower_bound-native.proof) covers every sorted byte slice on a 64-bit target. After `make ready`, try it with Python 3.11 or later.

```sh
file=examples/contracts/lower_bound
./slop build "$file.slop" --proof "$file-native.proof" -o build/lower-bound
build/lower-bound
```

You can also create a fresh proof from the [source](examples/contracts/lower_bound.slop) without Z3. This works on both 32-bit and 64-bit hosts.

```sh
./slop certify examples/contracts/lower_bound.slop --no-z3 -o build/search.proof
./slop run examples/contracts/lower_bound.slop --proof build/search.proof
```

Slop finds 5 witnesses and 29 refutations. It proves that every byte before the result is smaller than the key, even when the input is too large to try every index individually.

The build checks 34 questions across the search, its caller and the [halving lemma](examples/contracts/halves.slop). The program exits with status 0 after checking duplicate keys, empty input and a key past the end. For a 32-bit WebAssembly build, use the [WebAssembly proof](examples/contracts/lower_bound-wasm.proof) with Zig.

```sh
./slop wasm "$file.slop" --proof "$file-wasm.proof" -o build/lower-bound.wasm
```

These builds check the [source](design/verification.md#byte-certificates). They still rely on the compiler and runtime for the loop and the borrowed memory. Adding `--require-code-proof` stops the build because the linked checker cannot verify those operations yet.

The [newline search](examples/contracts/newline.slop) takes arbitrary bytes from stdin. With its [64-bit proof](examples/contracts/newline-native.proof), this command exits with status 0 even with a zero byte before the newline.

```sh
printf 'a\000b\n' | ./slop run examples/contracts/newline.slop --proof examples/contracts/newline-native.proof
```

The program exits with status 1 when there is no newline. Its guarantee assumes a successful read.

## Check every input without Z3

Try the status filter as a Linux x86-64 library or a WebAssembly module. The [native certificate](examples/contracts/validated.proof) covers the library and its import. The [WebAssembly certificate](examples/contracts/service.proof) also covers the command that calls the filter.

After `make ready`, build the native library with your C compiler.

```sh
./slop lib examples/contracts/validated.slop --proof examples/contracts/validated.proof --export selected -o build/filter.so
./slop lib examples/contracts/validated.slop --proof examples/contracts/validated.proof --export selected --recheck build/filter.so
```

With Zig installed, you can also build the WebAssembly version.

```sh
./slop wasm examples/contracts/service.slop --proof examples/contracts/service.proof --export selected -o build/filter.wasm
./slop wasm examples/contracts/service.slop --proof examples/contracts/service.proof --export selected --recheck build/filter.wasm
```

Each command replays the source proof and runs a fresh check on the linked instructions for all 4,294,967,296 possible `u32` inputs. Both rechecks work without a linker and never run the supplied file. Add `--json` to see the source evidence under `certificate` and the [linked-code check](design/verification.md#linked-integer-checks) under `executable_proof`.

For your own library, run `./slop certify FILE --library NAME -o PROOF`, using the first function you plan to export for `NAME`. For WebAssembly, use `./slop certify FILE --target wasm32-wasi -o PROOF`. For programs within the [supported proof rules](design/verification.md#source-proof-certificates), you can also [try `--no-z3`](#make-a-proof-without-z3).

## Check every pair of indices

The [midpoint example](examples/contracts/midpoint.slop) has two functions for the same calculation. `midpoint` requires ordered indices. A caller from another language could pass them in either order, so the library exports `average`, which checks the order itself.

```slop
pub fn average(x y:u32)->u32 !{}
  ensures 2*out <= x+y < 2*out+2
= if x<=y then midpoint(x,y) else midpoint(y,x)
```

This promises the average rounded down. The contract uses mathematical integers, so it holds even when the sum would overflow a `u32`. Slop also proves that each call to `midpoint` meets its precondition.

After `make ready`, try the [native proof](examples/contracts/midpoint-native.proof) on Linux x86-64 or the [WebAssembly proof](examples/contracts/midpoint-wasm.proof) with Zig. Both commands need Python 3.11 or later. Neither needs Z3.

```sh
./slop lib examples/contracts/midpoint.slop --proof examples/contracts/midpoint-native.proof --export average -o build/average.so
./slop wasm examples/contracts/midpoint.slop --proof examples/contracts/midpoint-wasm.proof --export average -o build/average.wasm
```

Each build replays 18 source questions. Then Slop [checks the linked instructions](design/verification.md#checking-every-input-word) for all 2⁶⁴ pairs of `u32` values. It uses symbolic inputs, so it can cover the full range without running the function once per pair. Replace `-o` with `--recheck` to check an existing file.

## Count complete pairs

Suppose a reader takes two bytes at a time. With five bytes left, it can read two complete pairs. How do you prove it will stop at the right place? The [pair counter](examples/contracts/pairs.slop) gives two guarantees.

```slop
pub fn complete_pairs(n:usize)->usize !{}
  ensures all(0,out,|i| 2*i+1<n)
  ensures 2*out+1>=n
= n/2
```

Pair `i` uses positions `2*i` and `2*i+1`. The first clause says the second byte of every counted pair fits. The second clause says the next pair would need a byte past the end. The contract uses mathematical integers, even at `usize.max`.

Try the [native proof](examples/contracts/pairs-native.proof) on Linux x86-64 or the [WebAssembly proof](examples/contracts/pairs-wasm.proof) with Zig. Both commands work without Z3 after `make ready`.

```sh
file=examples/contracts/pairs
./slop lib "$file.slop" --export complete_pairs --proof "$file-native.proof" -o build/pairs.so
./slop wasm "$file.slop" --export complete_pairs --proof "$file-wasm.proof" -o build/pairs.wasm
```

Slop replays eight questions about the source. Then it [checks the linked instructions](design/verification.md#ranges-in-linked-code) for every possible `n`. The native function takes a 64-bit word. WebAssembly uses a 32-bit word. Replace `-o` with `--recheck` to check a file without running it. If the instructions round up, a single byte is enough to show the mistake.

## Prove a change to flags

Suppose you want to remove write access from a file. Clearing the write bits should leave every other permission alone. [This example](examples/contracts/flags.slop) checks that promise for every pair of 32-bit words.

```slop
pub fn clear(flags mask:u32)->u32 !{}
  ensures out==flags & ~mask
  ensures out & mask == 0
  ensures out | (flags & mask) == flags
= flags & ~mask
```

The second clause says that none of the selected bits remain set. The third says that putting back the selected bits from the original value restores the whole word.

Try replacing the operation with XOR. This edits the body in memory and leaves the file alone.

```sh
./slop focus clear --file examples/contracts/flags.slop --prove \
  --replace 'flags & ~mask' 'flags ^ mask'
```

Expect `postcondition`. For example, when `flags=0` and `mask=1`, XOR turns a bit on.

The helper `has` reads a single flag with `flags & 1<<bit != 0`. Its precondition `bit<32` makes the shift safe. The next edit fails with `precondition` because the caller passes 32.

```sh
./slop focus main --file examples/contracts/flags.slop --prove \
  --replace 'has(changed,7)' 'has(changed,32)'
```

You can check the [native proof](examples/contracts/flags-native.proof) on Linux x86-64 without Z3. Slop replays 28 source questions and checks the command's exit status in the linked instructions.

```sh
./slop build examples/contracts/flags.slop --proof examples/contracts/flags-native.proof \
  --require-code-proof -o build/flags
build/flags
```

Use the [WebAssembly proof](examples/contracts/flags-wasm.proof) with `./slop wasm`. The source proof covers every input to the helpers. The instruction check here covers the command's exit status. See the [bitwise proof rules](design/verification.md#bitwise-operations) for the types and shift counts allowed in a contract.

## Prove a cursor update

[This helper](examples/contracts/cursor.slop) reserves a span and returns its starting position. The contract describes both the returned value and the position after the call.

```slop
pub fn reserve(mut at:usize,size:usize)->usize !{state}
  requires at<=usize.max-size
  ensures out==old(at) && at==old(at)+size
= {
  let start=at
  at=at+size
  start
}
```

Starting at 2, what does `at*100 + reserve(mut at,1)*10 + reserve(mut at,1)` produce? Slop reads 2, reserves position 2, then reserves position 3. The result is **223** and the cursor ends at **4**.

Try moving the first call ahead of the plain read. Focus checks this change in memory.

```sh
./slop focus digits --file examples/contracts/cursor.slop --prove \
  --body 'reserve(mut at,1)*100+at*10+reserve(mut at,1)'
```

Expect `postcondition`. Starting at 2, the cursor still ends at 4, and the middle digit becomes 3. The expression returns 233.

You can also update a cursor in a loop test. [This reader](examples/contracts/accept.slop) counts the matching bytes at the start of a string. Its proof covers an empty string, a complete match and a mismatch at any position. Try making it consume the first different byte.

```sh
./slop run examples/contracts/accept.slop
./slop focus accept --file examples/contracts/accept.slop --prove \
  --replace 'if found' 'if at<src.len'
```

The second command fails because the cursor moves even when the function returns `false`. Read the [loop rules](design/verification.md#induction-and-termination) for how Slop checks progress when the test itself can write.

The cursor example also exports `label`, which uses a local cursor and returns zero for any starting position above 8. These commands replay 25 source questions without Z3 and check the linked instructions for every input to `label`. Use Linux x86-64 for the first and Zig for the second.

```sh
./slop lib examples/contracts/cursor.slop --export label \
  --proof examples/contracts/cursor-native.proof -o build/cursor.so
./slop wasm examples/contracts/cursor.slop --export label \
  --proof examples/contracts/cursor-wasm.proof -o build/cursor.wasm
```

## Prove both sides of a swap

[The swap example](examples/contracts/swap.slop) promises where both values end up. `old(right)` means the value of `right` when the function started.

```slop
pub fn swap(mut left right:u32)->Unit !{state}
  ensures left==old(right)
  ensures right==old(left)
= {
  let saved=left
  left=right
  right=saved
}
```

Run `./slop check examples/contracts/swap.slop`. In a copy, remove the second `ensures` and check again. Slop reports that the contract leaves `right` unconstrained. Restore both promises and change `right=saved` to `right=left`. This time the promises are clear, and Slop finds an input where the swap breaks one.

## Check a native executable

On Linux x86-64, try the same service with a check on the final machine instructions.

```sh
./slop build examples/contracts/service.slop --require-code-proof -o build/service
./slop check examples/contracts/service.slop --recheck build/service
```

Both commands should report a verified exit status of zero. The second command verifies the current source again and checks the saved executable without running it. Add `--json` and look for `executable_proof` to see what the checker established.

Slop automatically checks the executable for [eligible commands](design/verification.md#native-command-proofs). They can update local variables. Each eligible command takes no input, has no external effects and finishes with a single proved exit status. The linked instructions must fit a small set the checker can read. Use `--require-code-proof` on `build` or `run` to reject a program that would get only a source proof.

If you need the C runtime, for example to run a sanitizer, choose `--hosted` on `build` or `run`. Slop still verifies the source. Only `--no-verify` skips that proof.

## Check the exit status when a contract allows a choice

The contract `ensures out<3` allows 0, 1 or 2. For a [closed command](design/verification.md#native-command-proofs), Slop can still prove which status your program returns. It works out that value from the Slop body before reading the executable.

On Linux x86-64, build a command that returns 1. Then change its answer to 2 and recheck the old executable.

```sh
mkdir -p build
printf '%s\n' 'fn main()->usize ensures out<3 = 1' > build/choice.slop
./slop build build/choice.slop --no-z3 -o build/choice
printf '%s\n' 'fn main()->usize ensures out<3 = 2' > build/choice-new.slop
./slop check build/choice-new.slop --no-z3
./slop check build/choice-new.slop --no-z3 --recheck build/choice
```

The new source passes. The last command fails because the executable still exits with 1. With Zig installed, try the same two files on WebAssembly.

```sh
./slop wasm build/choice.slop --no-z3 -o build/choice.wasm
./slop wasm build/choice-new.slop --no-z3 --recheck build/choice.wasm
```

Add `--json` to either build and look for `"exit_check": "body"` under `executable_proof`. The check covers the low byte of the return value. A return of 257 and a return of 1 give the same exit status. Use a [library export](#build-a-verified-native-library) to check the full integer.

## Build a verified native library

You can use a Slop function from C or Python without writing a `main`. On Linux x86-64, build the [status filter](examples/contracts/validated.slop) and check the saved library.

```sh
./slop lib examples/contracts/validated.slop --export selected -o build/filter.so
./slop lib examples/contracts/validated.slop --export selected --recheck build/filter.so
```

Both commands prove the Slop source and verify that the linked function meets its contract and returns the same value as the source for every `u32` input. The second command reads the file without loading it or calling a C compiler. To use the library you just built, call `slop_export_selected` with the [documented C types](design/verification.md#native-library-proofs).

```python
from ctypes import CDLL, c_uint32

selected = CDLL("./build/filter.so").slop_export_selected
selected.argtypes = [c_uint32]
selected.restype = c_uint32
print([selected(n) for n in (499, 500, 599, 600)])
```

This prints `[0, 1, 1, 0]`. Repeat `--export NAME` to include other public functions from the same file. Supply the same names when you recheck the library. The command requires both proofs and stops if the checker encounters an instruction it cannot handle.

## Catch a stale binary even when the contract still holds

The [retry policy](examples/contracts/retries.slop) allows at most two retries and promises two for status 503. The code chooses two retries for every status from 500 through 599. The contract leaves the answer for status 500 open.

On Linux x86-64, build a library with the [saved proof](examples/contracts/retries-native.proof). Then make a copy of the source that starts retrying at 501.

```sh
./slop lib examples/contracts/retries.slop --export retries --proof examples/contracts/retries-native.proof -o build/retries.so
sed 's/>=500/>=501/' examples/contracts/retries.slop > build/retries-501.slop
./slop check build/retries-501.slop --no-z3
./slop lib build/retries-501.slop --export retries --no-z3 --recheck build/retries.so
```

The edited source passes. Rechecking the old library fails.

```text
retries returns a different value from the checked Slop source
retries(code=500)
  → out=2, source=0
```

Here `out` is the value the linked instructions would return. The checker reads the file without executing it. Two different instruction sequences can pass if they return the [same result for every input](design/verification.md#exact-export-results).

With Zig installed, try the same change on WebAssembly. Use the edited copy from above and the [WebAssembly proof](examples/contracts/retries-wasm.proof) for the original file.

```sh
./slop wasm examples/contracts/retries.slop --export retries --proof examples/contracts/retries-wasm.proof -o build/retries.wasm
./slop wasm build/retries-501.slop --export retries --no-z3 --recheck build/retries.wasm
```

## Check a retry delay through two helpers

The [retry delay](examples/contracts/wait_seconds.slop) uses [a status parser](examples/contracts/status.slop) that returns either a validated status record or the invalid number. For a 429 or a server error, a second helper accepts a suggested delay from 1 through 60 seconds. A zero or a value above 60 gives a one-second wait. The function returns zero for every other status.

On Linux x86-64, build the original policy using its [saved proof](examples/contracts/wait_seconds-native.proof). Then lower the helper's limit to 59 in both its contract and its body. Leave the public contract alone.

```sh
./slop lib examples/contracts/wait_seconds.slop --export wait_seconds --proof examples/contracts/wait_seconds-native.proof -o build/wait.so
mkdir -p build/wait-59
cp examples/contracts/status.slop build/wait-59/
sed 's/<=60 then/<=59 then/' examples/contracts/wait_seconds.slop > build/wait-59/wait_seconds.slop
./slop check build/wait-59/wait_seconds.slop --no-z3
./slop lib build/wait-59/wait_seconds.slop --export wait_seconds --no-z3 --recheck build/wait.so
```

The source passes. Rechecking the library fails at `seconds=60`. The old code waits 60 seconds. The new helper returns `None`, so the function waits one second. The checker can show status 429 or any status from 500 through 599.

With Zig installed, you can [check the same policy](design/verification.md#exact-export-results) in WebAssembly. Use the edited copy from above.

```sh
./slop wasm examples/contracts/wait_seconds.slop --export wait_seconds --proof examples/contracts/wait_seconds-wasm.proof -o build/wait.wasm
./slop wasm build/wait-59/wait_seconds.slop --export wait_seconds --no-z3 --recheck build/wait.wasm
```

## Check a transfer in linked code

The [transfer example](examples/contracts/after_transfer.slop) takes two balances, an amount and a Boolean. It returns the debit balance when the Boolean is false and the credit balance when it’s true. A transfer of 4 from 10 to 3 leaves 6 and 7. If the debit account has too little or the credit would overflow, both balances stay the same.

The function updates local copies by calling [`transfer`](examples/contracts/accounts.slop) with two `mut` arguments. The caller passes only values. Slop checks the helper’s preconditions and both updates in the source. Then it checks the linked function's return value for every input, including both choices of balance.

Try the [native proof](examples/contracts/after_transfer-native.proof) on Linux x86-64 or the [WebAssembly proof](examples/contracts/after_transfer-wasm.proof) with Zig. Both work without Z3.

```sh
file=examples/contracts/after_transfer
./slop lib "$file.slop" --export after_transfer --proof "$file-native.proof" -o build/after.so
./slop wasm "$file.slop" --export after_transfer --proof "$file-wasm.proof" -o build/after.wasm
```

Each build replays 15 source questions and checks the new binary. To check an existing file, replace `-o` with `--recheck`. The interface takes four 32-bit words. Any nonzero final word selects the credit balance. See [what local state allows](design/verification.md#local-state-in-linked-code).

## Prove the linked WebAssembly

The [service](examples/contracts/service.slop) calls [`selected`](examples/contracts/validated.slop) at four boundaries. Its contract says that only codes from 500 through 599 count as server errors. You can ask Slop to check that promise on the linked instructions for every `u32` input.

```sh
./slop wasm examples/contracts/service.slop --export selected -o build/service.wasm
./slop wasm examples/contracts/service.slop --export selected --recheck build/service.wasm
```

The first command needs Zig. The second reads the module, proves the source again and checks the instructions against those contracts. It works without Zig or a previous report. Both commands should report a verified exit status of zero and a proof for all inputs to `selected`.

The launcher checks the linked code by default for [eligible commands](design/verification.md#webassembly-code-proofs). Add `--require-code-proof` to stop the build if only a source proof is available. Each `--export NAME` exposes a public function and requires a code proof. Repeat the same names when rechecking. Use `--json` to see the exact scope in `executable_proof`. A failed check leaves your existing module alone.

## Build a verified WebAssembly library

You can call a Slop function without writing a `main` or setting up a WASI host. This example exports [`fits_range`](std/bounds.slop). It checks whether a range fits without overflowing. Building needs [Zig](#development-setup). Rechecking the finished module needs only the Slop compiler and Python.

```sh
./slop wasm std/bounds.slop --library fits_range --no-z3 -o build/bounds.wasm
./slop wasm std/bounds.slop --library fits_range --no-z3 --recheck build/bounds.wasm
```

Both commands prove the source and check the [linked instructions](design/verification.md#webassembly-code-proofs) for every input. Try it in Node with an exact fit and a range one word too large.

```sh
node - <<'JS'
const fs = require("node:fs")
const mod = new WebAssembly.Module(fs.readFileSync("build/bounds.wasm"))
const {fits_range} = new WebAssembly.Instance(mod, {}).exports
console.log(fits_range(192,64,256), fits_range(192,65,256))
JS
```

This prints `1 0`. Each `usize` is 32 bits on this target. The library imports nothing and exports only the requested functions and memory. These functions take only numbers, so they cannot access that memory.

Use `--library NAME` to choose the first export. Add `--export NAME` for each additional public function in the entry file. Repeat the same first name and full list when rechecking. For example, you can export [both parts of a signed week calculation](examples/contracts/weeks.slop).

```sh
./slop wasm examples/contracts/weeks.slop --library weeks --export extra_days --no-z3 -o build/weeks.wasm
```

### Try a library before its proof works

You can call a library from its host before you finish the contracts and loop invariants.

```sh
./slop wasm --no-verify std/bounds.slop --library fits_range -o build/draft.wasm
```

This prints `verification disabled (--no-verify)`. Slop still checks types, ownership and effects. The module has the same exports as a verified one and keeps its runtime checks, so an index outside a slice or a sum that doesn't fit still traps. Nothing holds the functions to their contracts. `--no-verify` can't be combined with `--certified`, `--recheck` or `--require-code-proof`, and `./slop verify` refuses the file.

One thing differs from a verified library. An unproved module may use the first 64 KiB of its memory as a stack, so grow the memory and put your bytes after that. Slop rejects proved code that does this.

### Save the source proof

To save a source proof, pass the same target and `--library` name. The second command replays that proof and checks the module again without Z3 or Zig.

```sh
./slop certify std/bounds.slop --target wasm32-wasi --library fits_range --no-z3 -o build/bounds.proof
./slop wasm std/bounds.slop --library fits_range --proof build/bounds.proof --recheck build/bounds.wasm
```

## Search your bytes with a verified library

A library can also read bytes that belong to its caller. This [search](examples/contracts/newline.slop) returns the position of the first matching byte, or the length if there is none.

```slop
pub fn locate(in src:[u8],needle:u8)->usize !{}
  ensures (out<=src.len && (out==src.len || src[out]==needle)
           && all(0,out,|j| src[j]!=needle))
```

Build it, then check the finished module again without Zig.

```sh
./slop wasm examples/contracts/newline.slop --library locate --no-z3 -o build/search.wasm
./slop wasm examples/contracts/newline.slop --library locate --no-z3 --recheck build/search.wasm
```

WebAssembly passes a slice as two numbers: the address of its first byte and its length. Copy your bytes into the exported memory and pass both.

```sh
node - <<'JS'
const fs = require("node:fs")
const mod = new WebAssembly.Module(fs.readFileSync("build/search.wasm"))
const {memory,locate} = new WebAssembly.Instance(mod, {}).exports
const text = new TextEncoder().encode("id,name\n42,Ada\n")
new Uint8Array(memory.buffer).set(text)
console.log(locate(0,text.length,10), locate(0,text.length,33))
JS
```

This prints `7 15`. The first line ends at position 7. The text has no exclamation mark, so the second call returns its length.

Slop proves these facts about the finished module for any memory contents, any address and any length:

- It returns the position that the contract describes.
- It reads only the bytes in your slice. A read counts even if the code ignores the result.
- It never writes to memory, so you can put your bytes anywhere.
- It finishes, however long the slice is. The proof doesn't say how soon.
- If the slice reaches past the end of memory, the call stops with a trap before reading anything.

Slices can be `[u8]` or `Bytes`. A function can take several, and slices that it only reads can overlap. A library can also [write into a slice](#write-into-your-callers-buffer). Its contract has to settle on one result for each input. [`--outcomes`](#see-what-a-contract-leaves-open) can show you a choice you left open. It assumes 64-bit sizes and searches in a different way, so the library build has the final say. The contract can’t use `count_byte` or a recursive definition, even through a helper.

You can compare slices with `==` and use [built-in searches and tests](design/verification.md#built-in-searches-in-linked-code) such as `contains`, `starts_with`, `find_byte` and `is_ascii`. For example, the body of `locate` can be just `find_byte(src,0,needle)`. The library uses plain loops that Slop can check in the finished module.

Slop can also [follow a loop inside a loop](design/verification.md#loops-in-linked-code), even when the inner loop is in a helper. Searching for a word is one example. These proofs can take longer, especially with `--no-z3`. The compiler can turn short literals into instructions. A long literal may need a data section, which a checked library can’t have.

## Rely on a promise from the caller

A binary search needs sorted bytes. Checking the order first would take longer than the search, so [`lower_bound`](examples/contracts/lower_bound.slop) asks for it in a `requires` clause. In Slop, every caller has to prove that it keeps that promise. Nothing can hold a program in another language to it.

```sh
./slop wasm examples/contracts/lower_bound.slop --library lower_bound --no-z3 -o build/lower.wasm
node - <<'JS'
const fs = require("node:fs")
const mod = new WebAssembly.Module(fs.readFileSync("build/lower.wasm"))
const {memory,lower_bound} = new WebAssembly.Instance(mod, {}).exports
const find = text => {
  const bytes = new TextEncoder().encode(text)
  new Uint8Array(memory.buffer).set(bytes)
  return lower_bound(0,bytes.length,98)
}
console.log(find("aabbc"), find("caa"))
JS
```

This prints `2 3`. Both calls look for the first byte that is at least `b`. The bytes in `caa` are out of order, so the second answer is wrong.

Slop proves the result only for callers that keep the promise. A caller that breaks it can get a wrong result or a trap, but nothing worse. The call still finishes and only reads from its own slice. The checks Slop leaves in the compiled code usually handle both. If the finished code still needs the `requires` clause for either one, Slop refuses to build the library.

## Write into your caller's buffer

A library can fill a buffer that belongs to its caller. Mark the slice `mut` and say in the contract what every byte holds after the call. This [function](examples/contracts/byte_search.slop) copies the first line of a text and returns the length of that line.

```slop
pub fn first_line(in src:[u8],mut dst:[u8])->usize !{state}
  ensures (out<=src.len && (out==src.len || src[out]==13 || src[out]==10)
           && all(0,out,|i| src[i]!=13 && src[i]!=10)
           && all(0,dst.len,|i| dst[i]==(if i<out then src[i] else old(dst[i]))))
```

In an `ensures` clause, `dst[i]` is the byte after the call and `old(dst[i])` is the byte before it. If the line is longer than the buffer, the buffer gets the start of the line. Compare the result with the size of your buffer to find out.

The body writes one byte at a time with `dst.set(i,c)`:

```slop
  for i in 0..src.len
    invariant all(0,i,|j| src[j]!=13 && src[j]!=10)
    invariant all(0,dst.len,|j| dst[j]==(if j<i then src[j] else old(dst[j]))) {
    let c=src[i]
    if c==13 || c==10 { return i }
    if i<dst.len { dst.set(i,c) }
  }
  src.len
```

The second invariant covers every byte of `dst`, even the ones the loop hasn't reached yet. Most loops that write need an invariant like this. To change a byte in place, write `dst.set(i,dst[i]+1)`. The read finishes before the write. The [language card](design/card.md#writable-slices) lists the rules for `set` and for lending a slice. The [verification notes](design/verification.md#writable-slices) say more about these proofs.

```sh
./slop wasm examples/contracts/byte_search.slop --library first_line --no-z3 -o build/line.wasm
node - <<'JS'
const fs = require("node:fs")
const mod = new WebAssembly.Module(fs.readFileSync("build/line.wasm"))
const {memory,first_line} = new WebAssembly.Instance(mod, {}).exports
const bytes = new Uint8Array(memory.buffer)
const text = new TextEncoder().encode("id,name\n42,Ada\n")
bytes.set(text)
const buffer = bytes.subarray(100,112).fill(46)
const length = first_line(0,text.length,100,buffer.length)
console.log(length, new TextDecoder().decode(buffer))
try { first_line(0,text.length,8,4) } catch (error) { console.log(error.message) }
JS
```

This prints `7 id,name.....`. The last call asks for a buffer in the middle of the text. It stops with a trap, and Node prints `unreachable`.

Slop proves these facts about the finished module for any memory contents, any addresses and any lengths:

- After the call, every byte of `dst` holds what the contract says.
- Every other byte of memory stays the same.
- If a slice reaches past the end of memory or `dst` shares a byte with another slice, the call stops with a trap before it reads or writes anything. Slices that only touch are fine.
- Nothing else in the module stops the call, and it finishes, so it never leaves a buffer half written. Your engine can still end a call early, for example at a time limit.

[More functions](examples/contracts/buffers.slop) copy, fill, reverse or exchange buffers. `copy` has a `requires` clause. A caller that breaks it can get a trap or wrong bytes in `dst`, but nothing outside `dst` changes.

The library build needs a contract that leaves no byte open. Say what `dst[i]` holds for every `i`, as in the last line of the contract above. A clause about `dst[2*i]` can be proved in the source, but it doesn't settle the bytes for the library build. If the build says some bytes are open, [`--outcomes`](#see-what-a-contract-leaves-open) can show you two buffers that the contract allows. Only slices of bytes can be `mut` in a library. Vectors and slices of larger numbers work inside a program.

Slop refuses some correct functions because their proof gets too big. Bit operations on the bytes of a slice are a common reason. If `c>>4` and `c&15` fail, try `c/16` and `c%16`. One loop that writes is also much easier to check than two, so put an `if` inside a single loop where you can. A built-in search such as `find_byte` can add a loop of its own.

Contracts can call helper functions, so they stay readable even when each byte depends on many others. [`life_step`](examples/contracts/life_step.slop) computes one step of Conway's Game of Life on a grid of `w` by `h` cells whose edges wrap around. Its contract describes each cell in terms of its eight neighbours:

```sh
./slop wasm examples/contracts/life_step.slop --library life_step --certified -o build/life.wasm
./slop verify build/life.wasm
```

The build takes a minute or two because `--certified` checks the linked code without Z3. Leave the flag out while you are still working on a function.

## Ship a library with its proof

Rechecking a module needs its source files. Add `--certified` and the module carries its own sources and their proof, so anyone with Slop can check the file by itself. This [example library](examples/contracts/byte_search.slop) reads a byte, finds a byte, reads the start of a row, searches sorted bytes and copies a line. Only the first command needs [Zig](#development-setup).

```sh
./slop wasm examples/contracts/byte_search.slop --library locate --export peek --export row_start --export lower_bound --export first_line --no-z3 --certified -o build/bytes.wasm
./slop verify build/bytes.wasm
```

`verify` works offline, without Z3, Zig or the original files. Your own copy of Slop checks the carried sources, replays their proof and compares the instructions with what the source returns. It never runs the module. The report quotes each contract, along with the functions and types it refers to from the file. Built-in names such as `contains` and `Option` keep their usual meaning, so the report leaves them out. It does explain operators that work differently in a contract than in code, such as `/`, which rounds down. It also says how to call each function, how far memory can grow and what you still have to trust. WebAssembly engines skip the evidence and load the file like any other module.

This shows that the library keeps its own contracts. You may need different ones. Write down what you expect, with any body that compiles, such as `0`, and hold the library to it. This contract asks for the last match:

```sh
cat >build/wanted.slop <<'EOF'
pub fn locate(in text:[u8],byte:u8)->usize !{}
  ensures (out<=text.len && (out==text.len || text[out]==byte)
           && all(0,text.len,|i| i>out ==> text[i]!=byte))
= 0
EOF
./slop verify build/bytes.wasm --expect build/wanted.slop
```

The library returns the first match, so the check should fail and show an input where the two differ:

```text
build/wanted.slop:2:3 locate allows a result that your contract rules out
ensures (out<=text.len && (out==text.len || text[out]==byte) && all(0,text.len,|i| i>out ==> text[i]!=byte))
locate(text=[0, 0], byte=0)
  → out=0
This library gives out=0 here. Your contract rules that out too.
```

Change the last line of the contract to `&& all(0,out,|i| text[i]!=byte))` and the check passes. Only the contract counts. Slop never proves or runs the body. Your parameter names can differ, and you can write `text:Bytes` for `in text:[u8]`. A slice that the library writes to has to be `mut` in your file too, and your contract has to say something about its bytes. A contract that allows every result fails the check because it asks for nothing. A helper also fails the check if its `ensures` clauses contradict each other or promise a value that doesn't fit its result type.

Checking takes work, and a small file can ask for a lot of it. `verify` gives up if Slop or its compiler needs more than 300 seconds of processor time or 1,024 MiB of memory. It also gives up after an hour on the clock, which is 12 times the limit on processor time. The library above takes about 9 seconds and 38 MiB. If you want to give a file more, raise the limits:

```sh
./slop verify build/bytes.wasm --max-seconds 900 --max-memory 4096
```

This also moves the limit on the clock to 12 times 900 seconds, which is three hours.

Scripts should look at the exit status:

| Status | Meaning |
| --- | --- |
| 0 | Slop accepted the file. Read the warnings and the contracts. |
| 1 | Slop refused the file, or your contracts for `--expect` contain a mistake. Read the message. |
| 2 | Slop could not check the file. It may be missing, an option may be wrong or the checker may have crashed. |
| 3 | Slop gave up at a limit. It neither accepted nor refused the file. |

If you interrupt a check, the status is 128 plus the number of the signal, such as 130 after Ctrl-C.

With `--json`, giving up has the code `verify_limit`. `limit` says whether `memory`, `seconds` or `clock` ran out. `allowed` is that limit in MiB or seconds, so for `clock` it is 12 times `--max-seconds`. `flag` names the option that raises it. It is `null` if a stricter limit comes from outside Slop, for example from `ulimit`. If your own library needs more than half of a default, `--certified` prints a warning so you can tell its readers. Don't rely on the memory limit on macOS.

A certified library contains the full source of every module it uses, including private functions and comments, so make sure you want to share them. Nothing in the file says who built it. A different version of Slop can refuse a good file, because it may ask different proof questions. Rebuild the file with the version its readers use. [See how the check works](design/verification.md#libraries-with-their-own-evidence).

## Prove a product and a division

[Area](examples/contracts/area.slop) multiplies two `u32` dimensions and returns the exact answer as a `u64`. Both dimensions have to be widened before multiplying.

```slop
pub fn area(w h:u32)->u64 !{}
  ensures out==w*h
= u64(w)*u64(h)
```

```sh
./slop check examples/contracts/area.slop --no-z3
./slop focus area --file examples/contracts/area.slop --prove --no-z3 --body 'u64(w*h)'
```

The second command fails. For example, 65,536 squared is 4,294,967,296, one more than the largest `u32`. Converting after the multiplication would be too late.

You can also check the compiled `area` function without Z3. On Linux x86-64, build a library with the [saved source proof](examples/contracts/area-native.proof). Then prove the source again and check the instructions in that library.

```sh
./slop lib examples/contracts/area.slop --export area --proof examples/contracts/area-native.proof -o build/area.so
./slop lib examples/contracts/area.slop --export area --no-z3 --recheck build/area.so
```

With Zig installed, try the [WebAssembly proof](examples/contracts/area-wasm.proof).

```sh
./slop wasm examples/contracts/area.slop --export area --proof examples/contracts/area-wasm.proof -o build/area.wasm
./slop wasm examples/contracts/area.slop --export area --no-z3 --recheck build/area.wasm
```

The [product proof](design/verification.md#product-certificates) covers every pair of `u32` inputs. You can recheck a finished file without a linker or permission to run it.

[Signed division](examples/contracts/split.slop) handles two failures. A zero divisor returns `Err(ZeroDivisor)`. Dividing the smallest `i32` by `-1` returns `Err(TooLarge)`. Otherwise the quotient and remainder must reconstruct the dividend. For `split(-17,5)` the quotient is `-3` and the remainder is `-2`, since `-3*5 + (-2) == -17`.

```sh
./slop check examples/contracts/split.slop --no-z3
./slop certify examples/contracts/split.slop --target wasm32-wasi --recheck examples/contracts/split-wasm.proof
./slop focus split --file examples/contracts/split.slop --prove --no-z3 --replace 'if d==0' 'if d==1'
```

The first command proves the source. The second replays the [saved proof](examples/contracts/split-wasm.proof). The last command tries an edit that lets zero reach the division. Slop reports `split(n=0, d=0)` and leaves the file alone.

In a contract, use `trunc_div(n,d)` and `trunc_rem(n,d)` for [machine rounding](design/verification.md#signed-arithmetic). Use `/` and `%` for mathematical division with a positive divisor.

## Check a division in the linked code

[The `divide_or` example](examples/contracts/divide_or.slop) takes a numerator, a divisor and a fallback. It returns the fallback when the divisor is zero or the quotient would overflow. For example, `divide_or(-17,5,7)` returns `-3` and `divide_or(42,0,7)` returns `7`.

On Linux x86-64, build a [native library](#build-a-verified-native-library) with the [saved source proof](examples/contracts/divide_or-native.proof). Then ask Slop to prove the source again and check the same library without Z3.

```sh
./slop lib examples/contracts/divide_or.slop --export divide_or --proof examples/contracts/divide_or-native.proof -o build/divide.so
./slop lib examples/contracts/divide_or.slop --export divide_or --no-z3 --recheck build/divide.so
```

With Zig installed, you can do the same for [WebAssembly](#prove-the-linked-webassembly).

```sh
./slop wasm examples/contracts/divide_or.slop --export divide_or --proof examples/contracts/divide_or-wasm.proof -o build/divide.wasm
./slop wasm examples/contracts/divide_or.slop --export divide_or --no-z3 --recheck build/divide.wasm
```

For both targets, Slop [checks the linked instructions](design/verification.md#guarded-division-in-linked-code) for every combination of the three `i32` inputs. Slop must prove that both unsafe cases skip the division and that every path returns the right result.

## Check multiplication at the 64-bit limit

The [scale example](examples/contracts/scale.slop) asks whether `n*rate` fits in a `u64`. The contract can use the mathematical product. The function body has to answer without overflowing, so it checks for zero before dividing.

```slop
pub fn fits(n rate:u64)->Bool !{}
  ensures out==(n*rate<=u64.max)
= rate==0 || n<=18446744073709551615/rate
```

The ordinary multiplication in `exact` requires the caller to prove `fits(n,rate)`. For example, `4294967295 * 4294967297` fits exactly. Increasing the first factor by one and decreasing the second by one gives `2^64`, one more than the maximum.

| Call | Result for that overflowing product |
| --- | --- |
| `capped(4294967296,4294967296)` | Saturates at `18446744073709551615` |
| `scale_or(4294967296,4294967296,7)` | Returns the fallback `7` |
| `low(4294967296,4294967296)` | Wraps to `0` |

Try replacing saturation with wrapping. Slop checks the proposed change in memory and reports an input where the contract fails.

```sh
./slop check examples/contracts/scale.slop --no-z3
./slop focus capped --file examples/contracts/scale.slop --prove --no-z3 --body 'n *% rate'
```

With Zig installed, build a WebAssembly module using the [saved proof](examples/contracts/scale-wasm.proof). Then generate fresh source proofs and recheck the same file.

```sh
./slop wasm examples/contracts/scale.slop --export capped --export scale_or --export low --export fits --proof examples/contracts/scale-wasm.proof -o build/scale.wasm
./slop wasm examples/contracts/scale.slop --export capped --export scale_or --export low --export fits --no-z3 --recheck build/scale.wasm
```

On Linux x86-64, check the same four functions in a native library with the [saved proof](examples/contracts/scale-native.proof).

```sh
./slop lib examples/contracts/scale.slop --export capped --export scale_or --export low --export fits --proof examples/contracts/scale-native.proof -o build/scale.so
./slop lib examples/contracts/scale.slop --export capped --export scale_or --export low --export fits --no-z3 --recheck build/scale.so
```

On both targets, Slop checks the [linked instructions](design/verification.md#unsigned-64-bit-multiplication) for every input, including every possible fallback value.

## Split a signed day count

Eight days before a deadline is one week and one day before it. In the [weeks example](examples/contracts/weeks.slop), `weeks(-8)` and `extra_days(-8)` both return `-1`. The contract for `extra_days` uses the proved result of `weeks` to check that the two answers add up to the original offset.

```slop
ensures 7*weeks(days)+out==days
```

The [native proof](examples/contracts/weeks-native.proof) and [WebAssembly proof](examples/contracts/weeks-wasm.proof) let you check the example without Z3. After `make ready`, try the first command on Linux x86-64 or the second with Zig installed.

```sh
./slop lib examples/contracts/weeks.slop --proof examples/contracts/weeks-native.proof \
  --export weeks --export extra_days -o build/weeks.so
./slop wasm examples/contracts/weeks.slop --proof examples/contracts/weeks-wasm.proof \
  --export weeks --export extra_days -o build/weeks.wasm
```

Both checks cover all 65,536 signed 16-bit values. Because the argument arrives in a 32-bit word, the linked code also has to work for every value of the upper 16 bits.

With Z3 installed, try shortening the week in just one function.

```sh
./slop focus extra_days --file examples/contracts/weeks.slop --prove --body 'days%6'
```

The edit fails. For `-8`, `extra_days` now returns `-2` days. Adding `-1` week gives `-9`, which breaks the contract.

## Prove a loop and a recursive call

Imagine packing three items per box. How do you know the loop never loses an item? In [batches.slop](examples/contracts/batches.slop), `full` counts boxes and `left` counts loose items. Their combined value must always equal the original count `n`.

```slop
while left>=3
  invariant full*3 + left == n
  decreases left {
  left = left-3
  full = full+1
}
```

Slop checks this equation before the loop and after every iteration. It checks that subtracting three is safe, that `full+1` fits, and that each iteration leaves fewer items. Once the loop stops, fewer than three items remain. The same program uses `for i in 0..full invariant count == i*3` to count the packed items.

```sh
./slop check examples/contracts/batches.slop
./slop run examples/contracts/batches.slop
./slop focus split --file examples/contracts/batches.slop --prove --replace 'left-3' 'left-2'
```

The last command should fail. Starting with three items, the proposed loop packs a box and still has one item left. Focus checks the change in memory. A diagnostic can show any state the invariant allows. If that state is impossible in your program, consider what your invariant leaves out.

[Parity](examples/contracts/parity.slop) uses two functions that call each other. Both declare `decreases n`. Try keeping the argument unchanged in one direction.

```sh
./slop check examples/contracts/parity.slop
./slop focus odd --file examples/contracts/parity.slop --prove --replace 'even(n-1)' 'even(n)'
```

At `n = 1`, the call goes from 1 to 1. Slop rejects the edit before assuming anything about the answer. [Executable builds](design/verification.md#induction-and-termination) also check a bound on recursion depth for the chosen target.

## Prove recursion across files

A tree is either `x` or two trees inside parentheses, separated by a comma. [This reader](examples/contracts/trees.slop) returns the number of leaves as its exit status. Zero means the input was invalid or longer than 63 bytes. Use `printf` so the input ends at the closing parenthesis.

```sh
./slop check examples/contracts/trees.slop --no-z3
./slop build examples/contracts/trees.slop --no-z3 -o build/trees
printf '%s' '(x,(x,x))' | build/trees
echo "$?"
```

The last line prints `3`. [One file](examples/contracts/tree_reader.slop) reads a leaf or an opening parenthesis. [The other](examples/contracts/pair_reader.slop) reads both children and the closing parenthesis. If either reader fails, it leaves the caller's cursor where it started.

On success, each reader proves that its answer equals the number of `x` bytes it consumed. A whole tree with `n` leaves has `n-1` opening parentheses, `n-1` closing parentheses and `n-1` commas. That adds up to exactly `4*n-3` bytes. The [tests](lab/test_module_contracts.py) check syntax separately by reducing each innermost `(x,x)` to `x`. The contracts alone don't prove which strings the reader accepts.

To [check the saved proof](examples/contracts/trees-wasm.proof) for a 32-bit target, run this command. You need the compiler and Python 3.11 or later. The command does not run WebAssembly.

```sh
./slop certify examples/contracts/trees.slop --target wasm32-wasi \
  --recheck examples/contracts/trees-wasm.proof
```

Expect 10 witnesses, 50 refutations and `0 solver queries`. When Slop needs an example to show that a contract rules out a result, it [checks the counts against the actual bytes](design/verification.md#byte-count-certificates).

Try updating the cursor even when the second reader fails.

```sh
./slop focus tree --file examples/contracts/tree_reader.slop --prove --no-z3 \
  --replace 'if leaves>0' 'if leaves>=0'
```

Expect `postcondition`. A single opening parenthesis is enough to show the problem. The changed reader reports zero leaves and moves to position 1. The contract says `out==0 ==> at==old(at)`, so it should stay at position 0.

The two files import each other. To see why the calls terminate, let `r` be the number of unread bytes.

- `tree` starts at `2*r`. It reads the opening parenthesis before calling `pair`, so the next measure is `2*(r-1)+1`.
- `pair` starts at `2*r+1`. It can call `tree` at the same position because `2*r` is already smaller.

Try leaving the opening parenthesis unread.

```sh
./slop focus tree --file examples/contracts/tree_reader.slop --prove --no-z3 \
  --replace 'next=at+1' 'next=at'
```

Expect `recursive_decrease`. The message names the call in `tree_reader.slop` and the measure in `pair_reader.slop`. With a 63-byte limit, even the larger starting measure is at most 127. This fits the WebAssembly allowance of 128 guarded calls, including the last call at zero.

## Prove a search over binary input

[The newline program](examples/contracts/newline.slop) exits with status 0 if stdin contains a newline and 1 otherwise. Its helper has a stronger contract. It returns the **first** occurrence of any byte, or the input length if the byte is absent.

```slop
pub fn locate(in src:[u8],needle:u8)->usize !{}
  ensures (out<=src.len && (out==src.len || src[out]==needle)
           && all(0,out,|j| src[j]!=needle))
= {
  for i in 0..src.len
    invariant all(0,i,|j| src[j]!=needle) {
    if src[i]==needle { return i }
  }
  src.len
}
```

`all(0,i,|j| src[j]!=needle)` says that no position before `i` holds the byte. At the start, there are no earlier positions. Every time the loop continues it adds one more known mismatch. On a match, the invariant rules out any earlier match. On a miss, it covers the whole input.

```sh
./slop check examples/contracts/newline.slop
printf 'first\nsecond' | ./slop run examples/contracts/newline.slop
./slop focus locate --file examples/contracts/newline.slop --prove --replace 'return i' 'return src.len'
```

The last command should fail. A one-byte input containing the search byte already disproves that edit. Another [example](examples/contracts/header.slop) removes an optional `S:` prefix and proves exactly which byte strings are accepted.

The proof starts with the bytes supplied to `main` after a successful read. They can include zeroes and invalid UTF-8. Slop still relies on the [input driver and runtime](design/verification.md#byte-strings-and-bounded-quantifiers) to load and preserve them.

## Prove a generic counter at two widths

In [this program](examples/contracts/readings.slop), a reading can be `Pending`, `Dropped` or `Sample(n)`. The function `step` leaves the first two cases alone. It adds one to a sample and wraps to zero at the largest value of its type.

```sh
./slop check examples/contracts/readings.slop --json
./slop run examples/contracts/readings.slop
```

Both calls in `main` start at 255. The 8-bit counter wraps to zero and the 16-bit counter reaches 256. The proof covers every input of each concrete type, including both cases without a sample. The JSON report lists the types under `data_types` and the two versions of `step` under `functions`.

[Try wrapping both counters at 255](tools/focus.md#prove-a-generic-variant) to see which contract breaks.

## Prove what an append preserves

Run the [countdown](examples/contracts/countdown.slop) example. It builds a vector from `n` down to 1, moves the result to its caller, reads the first value through a view and pops the last one.

```sh
./slop check examples/contracts/countdown.slop --no-z3 --json
./slop run examples/contracts/countdown.slop --no-z3
```

The contract on `append` promises three things. The vector grows by one, the new slot holds `n` and every earlier slot keeps its value.

```slop
ensures xs.len==old(xs.len)+1 && xs[old(xs.len)]==n &&
        all(0,old(xs.len),|j| xs[j]==old(xs[j]))
```

Here `old(xs[j])` reads slot `j` at function entry. Only the proof uses that earlier state. The executable never copies the vector for this clause. [Try an append that overwrites a previous value](tools/focus.md#prove-an-append).

The view in `main` isn't used after the call to `pop`. Slop checks that the requested storage fits on the target and assumes allocation succeeds. You can also [replay the saved proof](examples/contracts/countdown-wasm.proof) for a 32-bit target without installing Z3 or Zig.

```sh
./slop certify examples/contracts/countdown.slop --target wasm32-wasi \
  --recheck examples/contracts/countdown-wasm.proof
```

Expect 31 witnesses, 44 refutations and `0 solver queries`. Of the 75 questions, 25 come from the Slop code and 50 check the [runtime’s storage arithmetic](design/verification.md#vector-certificates).

## Prove what a program prints

The [greeting](examples/contracts/hello.slop) is the default program for `make run`. Its contract includes the final newline.

```slop
fn main()->Unit !{io}
  ensures stdout=="Hello from Slop!\n"
= print_line("Hello from Slop!")
```

`io` says that the function can perform I/O. `stdout` describes the bytes it writes during one call. Use `stderr` for error output. A helper's writes become part of its caller's output in call order.

```sh
printf 'one\r\ntwo' | ./slop run examples/contracts/first_line.slop --no-z3
printf 'a\000b' | ./slop run examples/contracts/echo.slop --no-z3 | od -An -tx1
```

The [first program](examples/contracts/first_line.slop) prints `one` followed by a newline. The [echo loop](examples/contracts/echo.slop) proves that it writes exactly the input, even if a byte is zero. The second command displays `61 00 62`.

Both commands generate fresh proofs without Z3. To check the [saved first-line proof](examples/contracts/first_line-wasm.proof) for WebAssembly without Zig or Z3, use this command.

```sh
./slop certify examples/contracts/first_line.slop --target wasm32-wasi --recheck examples/contracts/first_line-wasm.proof
```

Expect 5 witnesses and 23 refutations. [Try an edit that drops a newline](tools/focus.md#prove-an-output-contract). The proof assumes that reads, writes and flushing succeed. [See the exact rules](design/verification.md#output-contracts) for errors and helper calls.

## Prove a parallel byte count

```sh
printf 'one\ntwo\nlast' | ./slop run examples/contracts/parallel_count.slop --no-z3
printf 'one\ntwo\nlast' | ./slop run examples/contracts/parallel_echo.slop --no-z3
```

The [counter](examples/contracts/parallel_count.slop) prints `2`. It counts newline bytes, so the last word adds nothing to the count. The [echo](examples/contracts/parallel_echo.slop) writes every byte in input order.

```slop
fn lines(in src:[u8],jobs:usize)->usize !{alloc,parallel}
  ensures out==count_byte(src,10)
= sum_chunks(src,10,jobs,10,count)
```

The first `10` tells the runtime where it can split the input. The second tells the worker which byte to count. [Change just the second one](tools/focus.md#check-a-parallel-worker) and the proof fails.

Each worker gets a read-only chunk and its starting offset. The worker's loop proves the count for that chunk. Because the chunks cover the input exactly once, the sum is the count for the whole input. No partial sum can exceed the input length.

If a check fails in a `sum_chunks` visitor, you still get the output a loop would have printed up to that check. [The runtime](bootstrap/README.md#streams-files-and-workers) limits how long it waits after a failure, so a slow earlier visitor or a stalled reader can cut the output short.

Short inputs can run entirely on the calling thread. The [proof](design/verification.md#parallel-chunk-proofs) works for every allowed worker count. These examples need a native target.

## Handle a missing worker reply

```sh
printf 'one\ntwo\nlast' | ./slop run examples/contracts/supervised_count.slop --no-z3
```

The [supervised counter](examples/contracts/supervised_count.slop) prints `2` if every worker confirms its count. If a worker disappears before confirming a result, the program writes `incomplete` to stderr, leaves stdout empty and exits with status 1.

```slop
fn checked(in src:[u8],jobs:usize)->Result[usize,usize] !{io,alloc,clock,state,parallel,process}
  ensures match out {
    Ok(n) => n==count_byte(src,10),
    Err(at) => at<src.len && (at==0 || src[at-1]==10)
  }
= try_sum_chunks(src,10,jobs,10,count)
```

The [native supervisor](design/verification.md#supervised-chunk-results) returns `Ok(total)` only for a complete count. `Err(at)` gives the byte offset where the first unconfirmed chunk starts. That can be zero, including when the workers fail to start. Empty input always returns `Ok(0)`. The worker must be pure. [Try returning a made-up count after a lost reply](tools/focus.md#check-a-parallel-worker) to see why both cases matter.

On a 64-bit native target, replay the [saved proof](examples/contracts/supervised_count-native.proof) without starting any workers.

```sh
./slop certify examples/contracts/supervised_count.slop --recheck examples/contracts/supervised_count-native.proof
```

Slop checks 30 questions about the source and 94 about the [runtime model](design/verification.md#parallel-certificates). The proof assumes that synchronization, allocation and I/O succeed. A worker may still fail to reply.

## Work on one function

After `make check`, ordinary [Focus](tools/focus.md) requests run entirely inside the Slop compiler. It looks at the compiler itself unless you select a program with `--file`. The optional [`--prove` check](tools/focus.md#prove-an-edit) needs Python and Z3. To see several names from your own project at once, [leave out `--file`](tools/focus.md#look-up-names-in-a-project).

```sh
./slop focus show --file examples/reply.slop --with-callers
./slop focus Reply --file examples/reply.slop --matches
./slop focus count --file examples/overlap.slop --at 47
./slop focus run_batch --file tools/test.slop --root . --callers --transitive
```

The first two commands show how `main` uses `show` and where the program matches on `Reply`. The third inspects byte 47 of the function body. Slop reports that `starts_with(i,pattern)` returns `Bool` and received an implicit `self` argument. The last command traces callers through imported files back to the test runner's `main`.

Try a change that mixes up two types in Slop's own compiler.

```sh
./slop focus check_call --replace 'ChildIndex(i+1)' 'ByteOffset(i+1)' --json
```

Expect this command to fail. Argument 2 of `child_at` needs a `ChildIndex` and got a `ByteOffset`. Focus checks changes in memory and leaves the files alone. See [how to check an edit](tools/focus.md#check-a-proposed-edit) for replacements, revisions and patches.

## Reuse a build

Verified builds use the [proof cache](tools/focus.md#reuse-proofs-after-an-edit) when you pass `--cache-dir`. With `--no-verify`, native `check`, `build` and `run` can save generated C between commands. Try the following command twice with a fresh private directory.

```sh
./slop check --no-verify --cache-dir build/local-cache --cache-stats --root . examples/first_line.slop
```

The first run checks both functions and reports `"cache":"miss"`. The next reports `"cache":"hit"`. Editing a function body in the entry file or an imported module can produce a partial hit. Changing a signature or redirecting an import still triggers a full check.

Caching is optional and can slow small programs. Use a trusted private directory because entries contain source and generated C. See [how the cache works](bootstrap/README.md#persistent-native-cache) for what Slop can reuse. The optional [Focus proof cache](tools/focus.md#reuse-proofs-after-an-edit) uses the same flags and stores separate entries.

## Development setup

Install Python 3.11 or later and the development dependencies for the lab, reference compilers and benchmarks. This includes the solver for normal builds.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r lab/requirements.txt
```

Tests that link WebAssembly are skipped unless you have Zig. To include them, install Zig 0.16 in the same environment. The Makefile finds it there. For `./slop wasm`, set `ZIG` as the second line does.

```sh
.venv/bin/python -m pip install -r lab/wasm-requirements.txt
export ZIG=$(realpath .venv/lib/python3*/site-packages/ziglang/zig)
```

The Makefile uses `.venv/bin/python` when it is available. Set `SLOPC` to choose a compiler for checks like `make check-focus` and `make prove-scan`. A bare name like `slopc` searches `PATH`, and `./slopc` points to an executable in the current directory.

Choose a check by what you changed.

| Command | What it checks |
| --- | --- |
| `make test` | The compiler, lab, benchmarks and developer tools |
| `make check-tests` | The same without most of the lab, in the six groups that CI uses. Use `make -j2 check-tests` to run two groups at a time. |
| `make check-focus` | Focus views against the Python reference, plus edits and errors against clean compiles |
| `make check-ts-positions` | [Check the machine code](design/verification.md#checking-division-by-five) for the parser’s position helpers in a separate Linux x86-64 library. No Z3 required. |
| `make check-ts-utf8` | Compare the TypeScript reader with Go on every nonempty input of one to four bytes. This optional check needs Go and cgo. |
| `make check-no-z3` | [Generate and replay proofs for the entire contract suite](#check-the-contract-suite-without-z3) and run the programs without third-party Python packages. |
| `make check-verified` | Both proof paths, verified builds, Focus previews, cached proofs, induction, recursion limits and failures that must stop compilation. It checks 10,000 small integer functions against all their permitted inputs and runs the [proofs about Slop's own compiler and C runtime](#verification-experiments). Use `make -j2 check-verified` to run two groups at a time. Without Zig, it skips the tests that link WebAssembly and says how many. |
| `make check-ts` | Check the [UTF-8 reader](apps/ts/README.md#what-the-reader-proves) and compare the TypeScript front end with recorded trees and graphs. With Go 1.27, also run [translated Go programs](tools/ts/translate/README.md#check-it). The full front end needs a 64-bit target. |
| `make check-proofs` | Everything in `check-verified` and the scripted edits from the [guided repair benchmark](benchmarks/README.md#complete-proof-repairs) |
| `make check-cache` | Edits in entry files and imported modules, errors and repeat builds against clean compiler processes |
| `make test-repairs` | [Behavior of edited native compilers](benchmarks/README.md#repair-scoring-and-behavioral-checks). Use trusted inputs only. There is no sandbox. |
| `make benchmark` | The test suite and separate measures of [source size, language features and editing costs](benchmarks/README.md) |

To build a WebAssembly command, install Zig as well as Python. Run `./slop wasm --no-verify tools/outline.slop --root . -o build/outline.wasm`. The [WASI subset](bootstrap/README.md#webassembly) supports fewer services than a native program.

## Check maps in a translated program

On a 64-bit build with Z3 installed, run `make prove-ts-maps`. This checks [selected Slop functions](design/verification.md#map-writes-in-the-translated-runtime) from the runtime that the Go translator includes in its output. The checks cover [heap and stack limits](design/verification.md#heap-and-stack-limits), [packed bytes](design/verification.md#packed-bytes-in-translated-programs), [whole-word slices](design/verification.md#whole-word-slices-in-translated-programs), [lookup and deletion](design/verification.md#map-lookup-and-deletion), table writes, [growth and memory reuse](design/verification.md#map-growth-and-memory-reuse) and [iteration after cleanup](design/verification.md#map-iteration-after-cleanup). The report lists the functions, the properties the checker proved and the assumptions about the heap. You can run this check without Go or a TypeScript checkout.

To match the proof to a generated file, keep the Slop source during translation. This example uses Go 1.27 and a small [test program](tools/ts/translate/testdata/basics).

```sh
.venv/bin/python tools/ts/translate.py tools/ts/translate ./testdata/basics --keep --cflags=-O0 -o build/translated-example
./slop check build/translated-example.slop --no-verify --module-proofs tools/ts/translate/modules.json
.venv/bin/python -m lab.prove_ts_maps --translated build/translated-example.slop
```

The translator replays the [saved proof](tools/ts/translate/bounds-64.proof) for `std.bounds.fits_range` without Z3. The second command repeats this check and lists the files outside the proof. The last command uses Z3 to check the runtime helpers and compares the runtime source with the start of the translated file. The generated callers and the linked binary remain unchecked.

## Verification experiments

These optional jobs use Z3. The first group checks selected rules and loops in the compiler's own source under [explicit assumptions](design/building-slop.md#prove-a-real-compiler-loop), at both 32-bit and 64-bit `usize` widths.

| Command | Question it checks |
| --- | --- |
| `make prove-scan` | Does [`end_of`](compiler/compile.slop) find the first delimiter or the end without reading past the input? |
| `make prove-decimal` | Do [`fits`](compiler/check.slop) and [`decimal`](compiler/emit.slop) handle leading zeros correctly when comparing and emitting numbers such as `008`? |
| `make prove-tokenizer` | Does [`next_token`](compiler/tokenizer.slop) advance or report the end safely? Token classification is outside this check. |
| `make prove-bounds` and `make prove-successor` | When can the compiler [omit an index or increment check](bootstrap/README.md#runtime-checks)? |

A second group checks handwritten models of [byte scanning](lab/prove_range.py), [vector storage](lab/prove_vector.py), [integer guards](lab/prove_integers.py) and [decimal formatting](lab/prove_format.py). Run `make prove-range`, `make prove-vector`, `make prove-integers` or `make prove-format`. Source digests tie the models to the reviewed code. These checks leave generated machine code, general memory safety and overall compiler correctness unproved.

Use `make prove-workers` to check the [worker protocol model](design/verification.md#ordered-worker-receipts), including the difference between publication and acknowledgement. The [process tests](bootstrap/test_workers.py) interrupt real children at this boundary. Run `make prove-receipts` to check how `try_sum_chunks` uses those replies.

Run `./slop run --no-verify examples/history.slop` to compare an original report with two later versions. See the [history API](design/card.md#immutable-versions), [memory measurements](benchmarks/history/README.md) and [arithmetic checks](design/verification.md#history-search-and-reference-counts) from `make prove-history`.

Use `make prove-report` for a [worked cleanup proof](design/verification.md#report-storage-and-cleanup). It checks the current compiler's output for the report, including an overflow after a partial collection. See [the tests](lab/test_prove_report.py) for failures that the proof must catch.

Run `make prove-text` to check [the UTF-8 reader, scalar count and slice boundaries](design/verification.md#utf-8-and-text-slices).

Run `make prove-copy` to check [when a copy can become visible](design/verification.md#publishing-a-new-file). The proof covers short writes, early exits and repeated calls through a second handle.

Run `make prove-stream` to check [both versions of `sum_even`](design/verification.md#checked-folds-over-borrowed-slices) on borrowed input of any valid length, including which row the indexed version reports on overflow.

### Check more than one repair

Use a [proof session](tools/focus.md#try-several-edits-against-one-revision) to send several proposed bodies against one revision. Each proposal starts from the original file. Focus can show a failing input for one attempt and the exact checked patch for the next.

### Prove a classifier and its caller

Run `./slop focus alert --file examples/contracts/reading.slop --prove`. The [two functions](examples/contracts/reading.slop) use custom variants for both the input and the result of classification. [Move the threshold](tools/focus.md#prove-a-custom-variant) to see the first misclassified reading.

### Prove both outcomes of a charge

```sh
./slop focus pair_cost --file examples/contracts/charge.slop --prove
```

[The multiplication](examples/contracts/charge.slop) returns a result. If it fails, `?` skips the call to [the addition helper](examples/contracts/checked.slop). Focus verifies that the program returns the exact charge when it fits in `u32` and reports overflow otherwise. [Change one operator](tools/focus.md#prove-an-overflow-policy) to see a counterexample.

### Prove a read from a slice

```sh
./slop focus first --file examples/contracts/first.slop --prove
```

[The query](examples/contracts/first.slop) returns the first `u32` or the failed index on empty input. Try [two edits](tools/focus.md#prove-a-slice-read) to see a bounds failure and an in-bounds read that returns the wrong value.

If you only need to know whether the element exists, use [the `Option` version](examples/contracts/optional.slop). [Check its caller](tools/focus.md#prove-a-first-element-or-a-fallback) to verify exactly when it uses the fallback.

### Prove a generic query

```sh
./slop focus first --file examples/contracts/generic_first.slop --prove
```

The [generic example](examples/contracts/generic_first.slop) has callers for `u16` and `u32`. Focus checks the body and its contract separately at each type. See [what happens when an edit works for only one of them](tools/focus.md#prove-a-generic-function).

For a signed example, run `./slop focus distance --file examples/contracts/distance.slop --prove`. Then [try negating the smallest `i16`](tools/focus.md#prove-a-signed-distance).

### The scalar lab

Both [Focus proofs](tools/focus.md#prove-an-edit) and the original [scalar lab](design/lab.md) can check [the midpoint example](examples/mid.slop).

```slop
fn mid(lo hi:u32)->u32
  requires lo <= hi
  ensures out == (lo+hi)/2
= lo+(hi-lo)/2
```

The contract uses mathematical integers, so `lo+hi` always fits. The body uses `u32`, where the same sum can overflow. Computing the difference first gives the rounded-down midpoint for every ordered pair of `u32` inputs.

## Try a repair

Read the midpoint contract, then try three replacement expressions.

```sh
./slop focus mid --file examples/mid.slop
./slop focus mid --file examples/mid.slop --prove --body '(lo+hi)/2'
./slop focus mid --file examples/mid.slop --prove --body 'lo'
./slop focus mid --file examples/mid.slop --prove --body 'lo+(hi-lo)/2'
```

The first candidate can overflow. The second returns the wrong midpoint. Each exits with an error and a counterexample. The last candidate proves four obligations, including the exact result. No command changes the file.

Next, try [checking both sides of a call](tools/focus.md#check-a-payment) or [pinning an edit to a revision](tools/focus.md#preview-an-import-and-a-body). Focus proofs never emit C. The [original lab](design/lab.md) can also emit an isolated C kernel with assumptions about its caller.

## Explore the implementation

- [Build Slop from its own source](bootstrap/README.md#self-hosting) or [verify the C snapshot](bootstrap/snapshot/README.md). The [source count](bootstrap/README.md#measuring-the-compiler-core) separates Slop, compiler-specific C and shared runtime code.
- [Inspect the tokenizer and parser](bootstrap/README.md#inspect-individual-passes) or [see how the checker handles a change](design/building-slop.md).
- [Build and test the command-line tools](apps/README.md). [Saved measurements](benchmarks/blood/README.md) compare selected workflows with Blood.
- Read the [roadmap](design/roadmap.md) and [language design](design/language.md) for proposals, including [a contract for the first element](design/language.md#reading-a-definition).
