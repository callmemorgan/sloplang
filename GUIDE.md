# Slop language and tools guide

Start with a small program that counts digits in piped input, then explore [tagged unions](#handle-every-possible-reply), [vectors](#growable-vectors), [modules](#share-types-between-files), and the [standard library](#standard-library). These examples use the native compiler on `main` unless noted otherwise.

[Examples](examples/README.md) · [Syntax card](design/card.md#native-compiler) · [Agent one-pager](design/short-guide.md) · [Verification](docs/verification.md) · [Libraries & Wasm](docs/libraries.md) · [Testing & simulation](docs/simulation.md) · [Development](docs/development.md)

[Tools:](tools/focus.md) [Focus](tools/focus.md) · [Formatter](tools/fmt.md) · [Refs](tools/refs.md) · [Rename](tools/rename.md) · [Holes](tools/holes.md) · [Coverage](tools/cover.md) · [Receipts](tools/receipt.md) · [Changes](tools/changes.md) · [MCP](tools/mcp.md) · [LSP](tools/lsp.md) · [Test runner](tools/testing.md)

## Build and run

On Linux, you'll need GNU Make, a C11 compiler named `cc`, standard shell tools, and either `sha256sum` or `shasum`. Run all commands in this guide from the repository root. The compiler itself builds offline, though **Slop verifies programs by default**, so [install the solver](docs/verification.md#verify-a-program-before-you-run-it) for verified builds. The examples below pass `--no-verify` whenever they use features outside the proof rules.

```sh
make check
python3 -m venv .venv
.venv/bin/python -m pip install -r lab/verification-requirements.txt
./slop run examples/contracts/hello.slop
```

`make check` builds the compiler, compares two successive generations of C, and runs the [example suite](examples/tests.tsv) along with the outline and Focus checks. The final command verifies [the greeting](examples/contracts/README.md#prove-what-a-program-prints) and prints `Hello from Slop!`. To explore further, run `./slop --help` for the available commands or `./slop guide` for [the language in one document](design/short-guide.md).

To start your own project, run `./slop init my-project` to create `main.slop`, `tests.tsv`, and `.gitignore` in that directory. Run `./slop doctor` to check your tools and spot anything that might stop Slop from reusing passing tests. Use `./slop cache status` to see how much space the [shared cache](design/shared-cache.md#where-the-records-live) uses.

Run `slop COMMAND --help` for a single command, or `slop --help --all` for every option. For tab completion, run `source <(slop completions bash)` in Bash, `source <(slop completions zsh)` after `compinit` in Zsh, or `slop completions fish | source` in Fish.

If you checked out a release tag, follow the guide that came with it. The [changelog](CHANGELOG.md) tracks what shipped in each release and what came after `v0.5.4`.

### Apple Silicon

On an Apple Silicon Mac, install the Xcode Command Line Tools and run `make check` from the repository root. You can build the compiler and run all 40 examples without Python, though verification requires Python 3.12 or later with the virtual environment above.

To also check the seed, the eight [command-line tools](apps/README.md), and the TypeScript front end, run:

```sh
make bootstrap verify-seed check check-apps
make build/sts
```

Here, `make build/sts` uses Python to replay the saved proofs for UTF-8 decoding and source positions, while the rest of the TypeScript front end builds with `--no-verify`.

See the [macOS test notes](bootstrap/README.md#testing-on-apple-silicon) for optional dependencies and Linux-only checks. On Apple Silicon, Slop checks source and WebAssembly proofs, along with the linked ARM64 instructions in [closed commands](docs/libraries.md#check-a-native-executable) and [scalar libraries](docs/libraries.md#build-a-verified-native-library).

### 64-bit RISC-V

The commands above work the same on 64-bit RISC-V Linux. Z3 and Zig both publish ready-made Python packages for it. Slop also checks the RISC-V instructions in [closed commands](docs/libraries.md#check-a-native-executable) and [native libraries](docs/libraries.md#build-a-verified-native-library). The first `make check` can take several minutes on a small board. See the [RISC-V test notes](bootstrap/README.md#testing-on-64-bit-risc-v) for build times and vector code.

### Windows

On 64-bit Windows, unpack `slop-VERSION-windows-x86_64.zip` from a [release](https://github.com/callmemorgan/sloplang/releases) that includes it, keeping `bin` and `lib` together. The executables aren't signed, so Windows may ask before running them. From the unpacked folder in PowerShell, try:

```powershell
.\bin\slop.exe --version
'{"name":"Slop"}' | .\bin\slop.exe jq -r .name
```

Neither command needs Python. To prove, build, and run programs, install [Python](https://www.python.org/downloads/windows/) 3.12 or later, install Z3 and Zig in a virtual environment, and point `PYTHON` and `ZIG` at them:

```powershell
python -m venv slop-python
.\slop-python\Scripts\python.exe -m pip install z3-solver==5.5.0.0 ziglang==0.16.0
$env:PYTHON = "$PWD\slop-python\Scripts\python.exe"
$env:ZIG = "$PWD\slop-python\Lib\site-packages\ziglang\zig.exe"
.\bin\slop.exe init my-project
.\bin\slop.exe check my-project\main.slop
.\bin\slop.exe run --no-verify my-project\main.slop
```

`slop check` verifies the source. Slop can't verify Windows PE/COFF machine code yet, so `slop run` and `slop build` need `--no-verify`.

To build Slop from source, install [PowerShell](https://learn.microsoft.com/powershell/scripting/install/installing-powershell-on-windows) 7.4 or later and run these commands from the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r lab/verification-requirements.txt -r lab/wasm-requirements.txt
.\tools\windows.ps1
.\build\slop.exe check examples\contracts\increment.slop
```

Elsewhere in this guide, use `build\slop.exe` instead of `./slop`. The `make` commands require Linux or macOS. See the [Windows notes](bootstrap/README.md#testing-on-windows) for details on file and command behavior and [what isn't available yet](bootstrap/README.md#not-available-on-windows).

## Read a Slop function

To try out a small program, save the following code as `build/digits.slop`. Because `build/` is a temporary directory, keep any work you want to save elsewhere.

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

The program prints `3`—counting the two digits in `42` and the one in `3`. Here is how each piece works:

- `fn count_digits(src:Bytes)->usize` takes a byte sequence and returns an unsigned integer. The `=` introduces the function body, even when that body is a block.
- `let` creates a binding, and `mut` lets you reassign it. The last expression in the block (`count`) is the function's result.
- `0..src.len` visits every byte index once, starting at zero and stopping before the length. For empty input, the loop runs zero times.
- `contains` searches for a single byte in a byte sequence. This example recognizes ASCII digits; keep in mind that a UTF-8 character can span several bytes.
- `main` is the entry point, where `in src:[u8]` grants read-only access to stdin. `print_num` prints a number followed by a newline, and `Unit` means there is no value to return.

`./slop check` checks your source without linking or running it, while `./slop run` compiles, links, and executes it in one step. If you want to keep the compiled executable, use `build`:

```sh
./slop build --no-verify build/digits.slop -o build/digits
printf 'no digits' | ./build/digits
```

This time the output is `0`. You can run the repository's [example suite](examples/tests.tsv) with `./slop test --no-verify --jobs 4`, or [write a suite](tools/testing.md#write-a-suite) for your own program. To see what your tests miss, run `./slop cover --suite tests.tsv --root .`, which lists the [branches that no test runs](tools/cover.md).

A few runtime details about `./slop run`: it passes each Ctrl-C to your program once, cleans up its temporary build directory on exit, and reserves file descriptors 3, 8, and 9 for itself (so your program can't inherit them). For background jobs, the launcher can restore interrupt and quit signals using GNU `env` or the system Perl on macOS; when neither is available, shells that leave those signals ignored may need to stop the job with `SIGTERM`.

## Pipe data into Slop

This one-line program copies raw input to standard output without adding a newline.

```slop
fn main(in src:[u8])->Unit = print_bytes(src)
```

A [`main(in src:[u8])` program](bootstrap/README.md#standard-input) reads up to 16 MiB by default. To raise the limit to 32 MiB, pass `--stdin-limit 33554432` to `slop build` or `slop run`. For larger streams, use `stdin_chunk` in a zero-argument `main`. Either form can return `Unit` or a `usize` exit status.

```sh
printf 'one two\nthree' | ./slop run --no-verify examples/wc.slop
./slop outline < examples/reply.slop
```

[wc](examples/wc.slop) prints `lines 1`, `words 3`, and `bytes 13` on separate lines, counting newline bytes and treating ASCII whitespace as word separators.

The [outline tool](tools/outline.slop) lists each top-level function name, a tab, and the zero-based byte offset of its `fn`. Because it shares the compiler's tokenizer, it skips strings and comments and rejects invalid UTF-8 or lexical errors before printing, while leaving syntax validation to the parser. After `make check`, the standalone `build/slop-outline` executable runs without a compiler or Python.

Slop also includes several everyday source-editing tools:

- **Format a file:** Run `./slop fmt FILE` for consistent spacing and indentation, or add `--diff` to preview the changes first. The [formatter](tools/fmt.md) keeps every token, comment, and line break intact.
- **Rename a symbol:** Run `./slop rename OLD NEW --file FILE` (with `--preview` to check changes first) to rename a function, type, field, or local everywhere it's used. The [rename tool](tools/rename.md) follows scopes, types, and imports, so unrelated symbols with the same name stay untouched.
- **Find references:** Run `./slop refs FILE --symbol NAME` to see where a name is used without changing anything, or add `--callers` for a list of functions that use it. See [more about finding uses](tools/refs.md).
- **Fill in a hole:** If you aren't sure what to write next, put `_` in place and run `./slop holes FILE` to see [which type the place needs and what fits](tools/holes.md).

For larger piped inputs, try scanning log lines in parallel:

```sh
printf 'INFO\nERROR disk\nWARN ERROR\nERROR' | ./slop run --no-verify examples/log_offsets.slop
```

[The log example](examples/log_offsets.slop) prints `5`, `27`, and `errors 2` on separate lines—the first two numbers are byte offsets for rows that start with `ERROR` as a whole word. Under the hood, it uses [`sum_chunks`](bootstrap/README.md#streams-files-and-workers) to process large inputs in parallel while keeping output in source order.

## Pass an inline callback

```sh
./slop run --no-verify examples/threshold.slop
./slop focus slow --file examples/threshold.slop --at 8 --json
```

The [example](examples/threshold.slop) prints `8`, `5`, and `0`, running the same checked fold with three minimum durations. Focus shows that both callbacks are pure and that only the selector captures `minimum`. See the [language card](design/card.md#scoped-lambdas) for when to reach for an inline callback.

## Filter while reading a vector

```sh
./slop run --no-verify examples/stream.slop
./slop focus sum_even --file examples/stream.slop --at 7 --json
```

[This program](examples/stream.slop) calls `filter` twice: the first pass sums even numbers on the fly without building a list, while the second asks `collect` to return a new vector. [The consumer](design/card.md#filter-and-fold-a-vector) determines how long the input stays borrowed.

## Handle overflow

```sh
./slop run --no-verify examples/sum_even.slop
./slop focus sum_even --file examples/sum_even.slop --at 93 --json
```

The [example](examples/sum_even.slop) prints `6` and then `overflow at row 3`. Focus shows that `sum +? x` adds two `u32` values and returns a result that can fail with an `Overflow` error; the callback then uses `map_error` to replace `Overflow` with the original input position.

For a simple sum, `fn plus(a b:u32)->Result[u32,Overflow] = a +? b` replaces a manual guard like `if b>4294967295-a then Err(Overflow) else Ok(a+b)` (both versions import `use std.arithmetic.{Overflow}`). See [the operator table](design/card.md#choose-an-overflow-policy) and [a token comparison](benchmarks/iteration/README.md#choosing-an-overflow-policy).

## Read numbers and lines

[`std.parse`](std/parse.slop) reads integers from text, and [`std.lines`](std/lines.slop) splits text one line at a time. [This example](examples/line_totals.slop) combines them to add up the integers on each line:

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

It prints `6` and `0`, writes `not an integer at byte 13` to stderr, and exits with status 1. Because offsets count from the start of the text you pass in and `next_line` advances `rest`, the example saves the line's starting position before calling `next_line` and adds it to `bad.at`.

| Call | Result |
| --- | --- |
| `parse_nums[u32](text)` | A `Vec[u32]` with every integer in the text. A bad word stops the program with status 2 and a message like `not an integer at byte 4`. |
| `try_parse_nums[u32](text)` | The same vector in a `Result`. The error is a `NumError` with a `reason` and the offset `at` where the first bad word starts. |
| `try_parse_num[u32](word)` | A `Result` with one integer, such as an argument. Spaces around it are an error. The error is just the reason, so you can print it with `err_line(reason)`. |
| `next_line(mut rest)` | The next line without its LF or CRLF. `rest` holds what comes after it. |

These helpers work with any integer type, separating words on spaces, tabs, and line breaks. An integer is an optional minus sign followed by decimal digits, so `+5`, `1,000`, `1.5`, and `0x10` all report `not an integer` (for decimals, see [`parse_real`](design/card.md#native-compiler)). A number that doesn't fit the type gives `integer out of range`, and unsigned types reject any minus sign—even in `-0`.

A final line break doesn't add an empty line. Always pass the whole text (such as `src` or a file from `read`), because a chunk from `stdin_chunk` can end in the middle of a number or a line. Inside a `sum_chunks` visitor, use `try_parse_nums` because Slop can't compile `parse_nums` there yet.

To propagate both kinds of error with `?`, turn a reason into a `NumError` with `map_error(try_parse_num[u32](word),|reason| NumError(0,reason))?`. The built-in `parse_num(word)` needs no import, though it only reads a `usize` and stops the program on anything else.

Slop can [prove](docs/verification.md#verify-a-program-before-you-run-it) what `next_line` returns, so verified programs can use it directly. The number readers don't have contracts yet, so any program importing `std.parse` needs `--no-verify` or [`--partial`](docs/verification.md#speed-up-one-part-of-a-program).

## Read files and handle errors

[`read_sizes.slop`](examples/read_sizes.slop) reports the byte size of each file you name, importing `read` from `std.io` in the bundled standard library. Arguments after `--` are passed straight to the program:

```sh
./slop run --no-verify examples/read_sizes.slop -- examples/line.txt examples/count.txt
```

The example prints `8` and `2` on separate lines. Its `size` helper takes a named callback (`load`) so the caller can supply the file reader:

```slop
fn size(path:Bytes,load:Reader)->Result[usize,FileError] = {
  let data = load(path)?
  Ok(data.len)
}
```

Here, `?` unwraps the bytes from `Ok` or returns the original `Err` from `size`, leaving the caller to handle the result with `match`. Try adding a path that doesn't exist:

```sh
./slop run --no-verify examples/read_sizes.slop -- examples/line.txt missing examples/count.txt
```

When `missing` is absent, the program reports the error on stderr, still prints both valid sizes on stdout, and exits with status 1.

### Inspect a file or link on Linux

Use [`std.inspect`](std/inspect.slop) when a path must lead to a regular file without going through a symlink. Run the [example](examples/inspect_file.slop) with `file` to print a file's bytes in chunks, or with `link` to print a symlink's stored target even when it points to a missing file.

```sh
./slop run --no-verify examples/inspect_file.slop -- file examples/count.txt
d=$(mktemp -d build/inspect.XXXXXXXX)
ln -s ../missing "$d/link"
./slop run --no-verify examples/inspect_file.slop -- link "$d/link"
```

The last command prints `../missing` without a trailing newline. On Linux and macOS 13 or later, running `file` on that same path reports the wrong entry kind. Neither operation follows a symlink in a parent directory, which is why the example creates its temporary directory under `build/`.

For a small file, you can read up to a byte limit so that you check and use the exact same bytes. This program checks that the input fits and contains valid UTF-8, then prints `one two`:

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

The [regular file reader](bootstrap/README.md#inspect-files-and-links) uses `procfs` on Linux and checks the pinned file’s identity on macOS 13 and later. Renaming the path cannot redirect an open cursor, though another process can still change the file's contents.

### Validate UTF-8 once

`Bytes` can hold arbitrary data. When a function needs valid UTF-8, check the bytes once with [`from_utf8`](std/text.slop) and pass a read-only `Text` view instead. If a sequence is invalid, `InvalidUtf8.offset` gives the zero-based byte offset where it starts.

```sh
printf 'Aé🎯' | ./slop run --no-verify examples/text.slop
printf 'Aé🎯' | ./slop run --no-verify examples/text.slop -- 1 3
printf 'Aé🎯' | ./slop run --no-verify examples/text.slop -- 1 2
```

The first command reports 7 bytes and 3 Unicode scalar values. The second prints `é`, which occupies bytes 1 and 2. The last command exits with status 1 and reports `split code point at byte 2`.

[The example](examples/text.slop) validates the input once. From there, `text_slice(value,lo,hi)` checks that both byte offsets fall on code point boundaries and returns a view of `[lo,hi)` without copying or re-validating the bytes. Keep the underlying bytes immutable—especially when using mapped files. See [text operations](design/card.md#validated-utf-8) and [the verification checks](design/verification.md#utf-8-and-text-slices).

### Validate UTF-8 in chunks

Use [`std.utf8`](std/utf8.slop) when you need to check a stream without keeping all its bytes. [The example](examples/check_utf8.slop) keeps one small record across reads and releases each chunk in a `scratch` block.

```sh
printf 'Aé🎯' | ./slop run --no-verify examples/check_utf8.slop
printf 'abc\360\220' | ./slop run --no-verify examples/check_utf8.slop
```

The first command reports 7 bytes and 3 scalar values. The second stops partway through a four-byte sequence and reports `invalid UTF-8 at byte 3`. A partial sequence at the end of a chunk is fine as long as the next chunk completes it; just call `finish_utf8` when the stream ends.

If you need to keep or slice the validated bytes, use [`std.text`](std/text.slop) instead—the streaming checker tracks only counts, offsets, and the bounds for the next byte.

### Copy a binary file on Linux

Despite the heading, this example also works on macOS. Choose a fresh destination in a trusted local directory; the program accepts binary data on stdin as well.

```sh
d=$(mktemp -d)
./slop run --no-verify examples/copy_file.slop -- examples/count.txt "$d/copied"
cmp examples/count.txt "$d/copied"
printf 'a\000b\377c' | ./slop run --no-verify examples/copy_file.slop -- - "$d/binary"
```

The [program](examples/copy_file.slop) uses [`copy_new`](std/fs.slop) to copy at most 64 KiB per read without overwriting an existing destination. If another writer claims that path before the copy finishes, the final rename fails. When you intend to replace a small record and need to sync it to disk, use [`replace_durable`](bootstrap/README.md#durable-file-replacement) instead.

For custom output, you can [open a new file and write chunks](bootstrap/README.md#create-a-file-without-replacing-one). This API requires a local filesystem on Linux or macOS that supports no-replace renames.

## Handle every possible reply

A tagged union lets a value take exactly one of several forms. Here, a successful reply carries a number, a failure carries a message, and a pending reply carries no data:

```slop
type Reply = Ok(usize) | Failed(Bytes) | Pending

fn show(reply:Reply)->Unit = match reply {
  Ok(n) => print_num(n),
  Failed(message) => print_line(message),
  Pending => print_line("waiting")
}
```

Run `./slop run --no-verify examples/reply.slop` to see `42`, `offline`, and `waiting`. If you remove the `Pending` arm, the compiler rejects the incomplete match, and the [type checker](compiler/sums.slop) also prevents using `n` outside the `Ok` arm.

You can preview adding a fourth reply—along with a call that exercises it—without editing the file (the [Focus exercise](tools/focus.md#add-a-reply-case) also shows how to choose different arms when several files match on the same type):

```sh
./slop focus Reply --file examples/reply.slop --add-case Cancelled \
  --arm 'print_line("cancelled")' --append-main 'show(Cancelled)'
```

The [compiler itself](compiler/check.slop) relies on this same feature. It defines `type CallForm = FullArgs | InsertSelf | BadArity` to distinguish calls that have all their arguments, might need an implicit `self`, or have the wrong argument count. After checking signatures, types, and access modes, it records the call form so the C generator follows that decision.

It uses the same pattern for [`NodeKind`](compiler/node_kinds.slop) (syntax) and [`Type` and `NodeFact`](compiler/types.slop) (checked types and annotations), so adding a new case without updating every exhaustive match makes the compiler reject its own source.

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

The first call prints nothing, while the second prints `reconnect` because the port changed. Both `Offline` and `TimedOut` share one arm that prints `connect`, and if the union grows later, the compiler still flags any missing case.

See the [rules for guards, shared arms and equality](design/language.md#native-guards-shared-arms-and-equality) for how comparisons work on other types.

### Bind a match result

```slop
let value = match reading { None => 0, Some(n) => n }
value +? bias
```

Run `./slop run --no-verify examples/adjust.slop` to see it in action. The [example](examples/adjust.slop) uses zero when a reading is missing and then adds a signed adjustment, returning either the exact value or an overflow error. A missing reading gives `-7` in the first call, and the next three calls print `25`, `overflow`, and `overflow`.

For a constant fallback, [`unwrap_or(reading,0)`](std/option.slop) is shorter; reach for `match` when you want to do extra work only if the reading is missing, such as printing a warning. You can [compare the two cases](benchmarks/iteration/README.md#binding-a-match-result).

With the [proof tools](docs/development.md#development-setup) installed, you can verify [the same body](examples/contracts/adjust.slop) and test changing the default in memory:

```sh
./slop focus adjust --file examples/contracts/adjust.slop --prove
./slop focus adjust --file examples/contracts/adjust.slop --prove --replace 'None => 0' 'None => 1'
```

The first command succeeds, while the second shows how a missing reading can produce the wrong answer. Neither changes the file.

### Use a match in an expression

You can pass a `match` directly to a call or use it as an operand—just put parentheses around it when combining it with an operator:

```slop
print_num(match reading { None => 0, Some(n) => n })
```

Using this form, you can remove the local from [the adjustment example](examples/adjust.slop) and keep the same contract. Preview the new body in Focus:

```sh
./slop focus adjust --file examples/contracts/adjust.slop --prove \
  --body '(match reading { None => 0, Some(n) => n }) +? bias'
```

The check still covers both cases, including signed overflow. An earlier argument keeps its value even if a later arm changes a local, and the compiler rejects any overlapping access while a mutable loan is active.

## Reuse a definition with generics

Write a type or function once and reuse it with different concrete types. Slop can infer the type from a call like `identity(42)`, or you can pass it explicitly:

```slop
fn identity[T](x:T)->T = x

fn main()->Unit = {
  print_num(identity(42))
  print_line(identity[Bytes]("hello"))
}
```

When a helper copies a value, you can state that requirement explicitly. For example, the [pipeline](examples/pipeline.slop) defines `fn first[T:Copy](in xs:[T])->Option[T]`, which borrows the slice and returns either `None` or a copy of the first element. A `u32` works, whereas a record with a `Buffer` field fails the [`Copy` check](design/card.md#generics).

The compiler uses generics internally as well: its [function lookup](compiler/locations.slop) returns `Option[NodeId]`, so every `match` must handle both `Some(node)` for a hit and `None` for a missing function.

To see generics in action, try reading a setting with the [generics example](examples/generics.slop):

```sh
printf 'host=local\nport=8080\n' | ./slop run --no-verify examples/generics.slop -- port 80
```

Using `Option[Pair[Bytes,Bytes]]`, `map`, and `unwrap_or`, it prints `8080`, falls back to `80` when the port is missing, and preserves an explicitly empty value. See the [generic syntax](design/card.md#generics) and [specialization limits](bootstrap/README.md#generics) for more details.

## Growable vectors

A `Vec[T]` grows as you append values. This example creates a vector of node IDs, appends one value, removes it with `pop()`, and prints `7`:

```slop
type NodeId = {raw:usize}

fn main()->Unit = {
  let mut ids = Vec[NodeId]()
  ids.push(NodeId(7))
  let last = ids.pop()
  print_num(last.raw)
}
```

Next, try the [line offsets example](examples/line_offsets.slop) with piped input. Because it imports `ByteOffset` from `compiler.positions`, pass `--root .` to start at the project root:

```sh
printf 'ab\n\ncd\n' | ./slop run --no-verify --root . examples/line_offsets.slop
```

It prints `4`, `3`, and `0` on separate lines—the byte offsets where each line starts, in reverse order, including the blank line (the final newline ends the last line). For a missing index, [`get(xs,i)`](std/vec.slop) returns `None`. See [vector operations and borrowing](design/card.md#growable-vectors).

Notice that the example reads the vector without copying it, so you can't grow the vector until after the last use of the view. [Try a write inside the loop](tools/focus.md#find-the-view-blocking-a-write) to see exactly where the borrow starts and ends.

## Borrow part of a vector

```sh
./slop run --no-verify examples/pipeline.slop
./slop focus main --file examples/pipeline.slop --at 121 --json
```

The [pipeline](examples/pipeline.slop) passes `xs[1..xs.len]` to a helper taking `in xs:[u32]`, letting it read every element after the first without allocating another vector. Because nothing uses [the slice](design/card.md#typed-slices) afterward, the caller is free to append another element.

To keep the original error along with its position, use [`at_row`](std/stream.slop) inside `try_fold_at`. Run [the example](examples/README.md#find-the-first-overflow-and-keep-its-row) to see how the row number changes when you pass a slice.

A helper can also write into part of a vector. In [this example](examples/columns.slop), `first_line` takes `mut dst:[u8]` and copies one line of text into it; the caller lends eight bytes of a row with `mut row[0..8]`, so the rest of the row can't change:

```sh
./slop run --no-verify examples/columns.slop
```

It prints `bolts.......42  |` followed by `7` (the number of bytes copied). See [writable slices](design/card.md#writable-slices) for the rules, or run a [similar program with contracts](examples/contracts/columns.slop) that also proves what every column holds:

```sh
./slop run examples/contracts/columns.slop
```

## Count items by name

An [ordered map](std/map.slop) pairs each key with one value. In `Map[Bytes,usize]`, the key is an item name and the value is its count—so a count of zero means someone counted the item, while a missing key means nobody has entered it yet:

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

This prints `0`; change just the lookup to `lookup(counts,"bolts")` and it prints `missing`. A second `put` for the same key replaces the value, so to add quantities you read the previous value before calling `put` with `mut counts`, as the [inventory report](examples/README.md#count-inventory) does.

See [ordered maps](design/card.md#ordered-maps) for numeric and record keys, effect requirements, and reading entries in order.

## Work with signed integers and owned data

Try the [byte differences example](examples/deltas.slop).

```sh
printf BAC | ./slop run --no-verify examples/deltas.slop
```

It prints `byte deltas`, `-1`, and `2`—the byte value drops by one from B to A, then rises by two from A to C. Here is the part that does the work:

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

Because an unsigned byte cannot hold a negative difference, converting both bytes to `i16` before subtracting covers the full range from −255 to 255. The returned value owns the vector; the caller reads it through `series.values.view()`, and Slop frees the storage when its owner leaves scope.

Ordinary programs support [ten integer types](design/card.md#native-compiler) with checked arithmetic and conversions: a failed check prints a Slop runtime error and exits with status 2. A [recursion guard](bootstrap/README.md#runtime-checks) also catches deep recursion on supported targets.

For nested vectors, try [the transpose example](examples/transpose.slop):

```sh
printf 'dog\ncat\n' | ./slop run --no-verify examples/transpose.slop
```

It prints `dc`, `oa`, and `gt` on separate lines. Here the outer vector owns a byte vector for each row, reading `rows[r][column]` and printing a space when a row is too short.

## Share types between files

Even though a file ID and a byte offset can both hold the number 7, Slop treats them as distinct types. The compiler and [first_line](examples/first_line.slop) share these [record definitions](compiler/positions.slop):

```slop
pub type FileId = {raw:usize}
pub type ByteOffset = {raw:usize}
pub type Span = {file:FileId,start:ByteOffset,end:ByteOffset}
```

The example imports them with `use compiler.positions.{FileId,ByteOffset,Span}`, finds the first line, and prints the bytes from `line.start.raw` up to `line.end.raw`:

```sh
printf 'one two\nthree' | ./slop run --no-verify --root . examples/first_line.slop
```

This prints `one two`. Setting the project root to `.` lets [local imports](bootstrap/README.md#local-modules) reach the compiler directory; without it, project imports start in the entry file's directory.

To import code from a sibling directory or a copy inside your project, list the [local package](docs/packages.md) in `slop.packages` at the project root. Slop checks the package's digest on every build, even with `--no-verify`.

## Standard library

Your project and the standard library have separate [import roots](bootstrap/README.md#standard-library-root), so you can place an application anywhere without copying Slop's library into it. To use a different library, point `--std-root` at a trusted directory containing files such as `io.slop` and `process.slop`.

Import only the names you use, and put `use` lines before any definitions—as in `use std.option.{Option,unwrap_or}`. Importing a union type brings its cases along, so this import also gives you `Some` and `None`.

| Task | Module | Useful names |
| --- | --- | --- |
| Check whether a range fits without overflowing | [`std.bounds`](std/bounds.slop) | `fits_range` |
| Work with optional copyable values | [`std.option`](std/option.slop) | `Option`, `map`, `unwrap_or` |
| Carry two values together | [`std.pair`](std/pair.slop) | `Pair`, `swap` |
| Transform a success or error | [`std.result`](std/result.slop) | `map_ok`, `map_error`, `and_then` |
| Read or extend a vector of copyable values | [`std.vec`](std/vec.slop) | `get`, `first`, `last`, `extend`, `copy` |
| Look up a value or read entries in key order | [`std.map`](std/map.slop) | `Map`, `empty`, `lookup`, `put`, `remove`, `entry_at`, `size`, `clear` |
| Pass work through a [bounded queue](design/card.md#bounded-queues) | [`std.queue`](std/queue.slop) | `bounded`, `queued`, `try_send`, `try_receive`, `close`, `stop` |
| [Read integers from text](#read-numbers-and-lines) | [`std.parse`](std/parse.slop) | `parse_nums`, `try_parse_nums`, `try_parse_num`, `NumError` |
| [Read text line by line](#read-numbers-and-lines) | [`std.lines`](std/lines.slop) | `next_line` |
| Read files and report errors | [`std.io`](std/io.slop) | `read`, `mapped`, `FileError` |
| Save a small record on Linux or macOS | [`std.fs`](std/fs.slop) | `replace_durable`, `ReplaceError` |
| [Replace files in a test](docs/simulation.md#replace-a-service-in-a-test) | [`std.files`](std/files.slop) | `Disk`, `load`, `save`, `memory`, `load_memory`, `save_memory`, `refuse_save` |
| [Crash a program in a test](docs/simulation.md#crash-a-program-in-a-test) | [`std.sim`](std/sim.slop) | `sim`, `load_sim`, `save_sim`, `work`, `now`, `crash_after`, `restart`, `cut_power`, `trace` |
| [Connect simulated computers in a test](docs/simulation.md#test-programs-that-talk-to-each-other) | [`std.sim_net`](std/sim_net.slop) | `hunt`, `next_event`, `Node`, `load_net`, `save_net`, `send_net`, `now_net`, `show`, `replay` |
| [Check what several clients were told](docs/simulation.md#check-what-several-clients-were-told) | [`std.linearize`](std/linearize.slop) | `begin`, `finish`, `linearize`, `explain`, `register`, `key_values` |
| Walk directories | [`std.tree`](std/tree.slop) | `TreeOptions`, `enable`, `snapshot`, `snapshot_once` |
| Apply ignore files | [`std.ignore`](std/ignore.slop) | `IgnoreOption`, `enable_ignore`, `IgnorePolicy`, `filtered_snapshot` |
| Decode text | [`std.encoding`](std/encoding.slop) | `encoding`, `decode` |
| Compile regular expressions | [`std.regex`](std/regex.slop) and [`std.pcre`](std/pcre.slop) | `pattern`, `perl_pattern`, `byte_pattern` |
| Run trusted commands | [`std.process`](std/process.slop) | `capture_for`, `capture_in`, `batch`, `enqueue`, `enqueue_in`, `run_batch` |
| [Refill worker slots](bootstrap/README.md#refill-a-process-pool) as jobs finish | [`std.process`](std/process.slop) | `open_pool`, `submit`, `wait_event`, `poll_event`, `cancel_job`, `close_pool` |
| [Send bounded row batches to Slop workers](examples/README.md#run-the-report-on-supervised-workers) | [`std.workers`](std/workers.slop) | `start`, `start_filter`, `reserve`, `push`, `send`, `wait`, `receive`, `cancel`, `stop` |
| Decide whether to retry | [`std.supervisor`](std/supervisor.slop) | `Recovery`, `recovery` |

[`std/core.slop`](std/core.slop) supplies built-in operations such as `parse_num` and `number_text` that you can call without an import. Run `./slop focus number_text --file std/core.slop` to inspect the formatter.

Try [checking two workspaces](examples/README.md#check-two-workspaces) to see how a program runs the same command in different directories and saves the results. For file lifetimes, optional PCRE2 support, and worker restrictions, see [streams, files and workers](bootstrap/README.md#streams-files-and-workers); for process limits and retries, see the [test runner](tools/testing.md).

### Ignore files

By default, a plain directory walk includes files matched by `.gitignore`. To apply ignore rules, opt into them explicitly:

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

The root starts at depth 0, so `enable(mut options,MaxDepth(1))` stops at its immediate children. `MaxDepth` caps larger values at 65,534 (which you can check with `tree_depth_limit()`), or you can leave out `MaxDepth` for an unlimited walk.

`SkipHidden` hides dotfiles unless an ignore rule like `!.github` includes them. A directory that can't be opened gets the kind `EntryError`, while `mode_kind(tree_mode(tree,i))` still returns `Directory`.

`UseIgnore` reads both `.ignore` and repository rules; add `enable_ignore(mut options,SkipVcs)` to keep `.ignore` while skipping Git rules. The same module also supplies `UseFdIgnore`, `UseRgIgnore`, `InheritIgnore`, and `IgnoreDirsOnly`. For older code, change `enable(mut options,UseIgnore)` to `enable_ignore(mut options,UseIgnore)` and import `IgnoreOption` and `enable_ignore` from `std.ignore`.

## Verify, fuzz, and simulate

Slop verifies programs by default in `check`, `build`, `run`, `wasm`, and `test`. When your code uses features outside the proof rules, use `--partial` to verify the functions it can or `--no-verify` to skip proofs for that command while keeping type, ownership, and effect checks.

- **[Verification guide](docs/verification.md):** default setup, `prove` and `assert`, dropping overflow checks, `--partial`, `--no-z3`, saving and replaying proof certificates, checking contract strength (`--outcomes`, `--baseline`, `--expect`), and `--module-proofs`.
- **[Worked contract examples](examples/contracts/README.md):** step-by-step proofs for arithmetic, flags, cursors, slices, lemmas, loops, recursion, vectors, output, parallelism, and linked code.
- **[Libraries & WebAssembly](docs/libraries.md):** checking native executables, shared libraries, WebAssembly modules, caller buffers, and self-verifying `--certified` libraries.
- **[Testing, fuzzing, and simulation](docs/simulation.md):** fuzzing contracts on generated inputs (`slop fuzz`), swapping in fake files and clocks (`std.files`), simulating crashes and power loss (`std.sim`), hunting network faults (`std.sim_net`), and checking linearizability (`std.linearize`).

## Work on one function

After `make check`, ordinary [Focus](tools/focus.md) requests run entirely inside the Slop compiler. By default, Focus inspects the compiler itself unless you select a program with `--file`—or [leave out `--file`](tools/focus.md#look-up-names-in-a-project) to look up several names from your own project at once. The optional [`--prove` check](tools/focus.md#prove-an-edit) requires Python and Z3.

```sh
./slop focus show --file examples/reply.slop --with-callers
./slop focus Reply --file examples/reply.slop --matches
./slop focus count --file examples/overlap.slop --at 47
./slop focus run_batch --file tools/test.slop --root . --callers --transitive
```

The first two commands show how `main` uses `show` and where the program matches on `Reply`. The third inspects byte 47 of the function body, where Slop reports that `starts_with(i,pattern)` returns `Bool` and receives an implicit `self` argument. The last command traces callers through imported files all the way back to the test runner's `main`.

You can also try a change that mixes up two types in Slop's own compiler:

```sh
./slop focus check_call --replace 'ChildIndex(i+1)' 'ByteOffset(i+1)' --json
```

Expect this command to fail: argument 2 of `child_at` expects a `ChildIndex` but got a `ByteOffset`. Because Focus checks changes in memory, the files on disk stay untouched. See [how to check an edit](tools/focus.md#check-a-proposed-edit) for replacements, revisions, and patches.

## Reuse a build

Verified builds use the [proof cache](tools/focus.md#reuse-proofs-after-an-edit) when you pass `--cache-dir`. With `--no-verify`, native `check`, `build`, and `run` can also save generated C between commands. Try running the following command twice with a fresh private directory:

```sh
./slop check --no-verify --cache-dir build/local-cache --cache-stats --root . examples/first_line.slop
```

The first run checks both functions and reports `"cache":"miss"`, while the second reports `"cache":"hit"`. Editing a function body in the entry file or an imported module can produce a partial hit, whereas changing a signature or redirecting an import still triggers a full check.

Caching is optional and can actually slow down small programs. Always use a trusted private directory, since entries contain both source and generated C. See [how the cache works](bootstrap/README.md#persistent-native-cache) for what Slop can reuse; the optional [Focus proof cache](tools/focus.md#reuse-proofs-after-an-edit) uses the same flags and stores separate entries.

## Where to go next

- **Development & experiments:** [docs/development.md](docs/development.md) covers Python/Z3/Zig setup, the full `make` command table, translated Go map checks, compiler verification experiments, and the scalar lab repair walkthrough.
- **Command-line tools:** [apps/README.md](apps/README.md) documents `grep`, `fd`, `du`, `jq`, `awk`, `csv`, `diff`, `parallel`, and `xargs`, and [apps/ts/README.md](apps/ts/README.md) covers the TypeScript front end.
- **Compiler internals:** [bootstrap/README.md](bootstrap/README.md) explains self-hosting, the C snapshot, runtime checks, storage, and compiler core measurements. [design/building-slop.md](design/building-slop.md) explains how the compiler and editing tools are tested.
- **Design & roadmap:** Browse [design/roadmap.md](design/roadmap.md) and [design/language.md](design/language.md) for shipped milestones and open proposals.
