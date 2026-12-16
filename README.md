<img src="assets/icon.svg" width="64" height="64" alt="">

# Sloplang

**Slop compiles itself and ships with [five text and file tools](apps/README.md).** The [tokenizer](compiler/tokenizer.slop), [parser](compiler/parser.slop), [signature pass](compiler/compile.slop), [type checker](compiler/check.slop), [C generator](compiler/emit.slop) and the application logic are written in Slop. A shared C11 runtime handles memory, OS I/O, file traversal, byte and regex operations and worker threads. The system C compiler optimizes and links the result.

**Slop now implements 97.3% of its compiler core by source lines.** Run `make compiler-share` after `make check` to see the split. Slop now handles the [syntax tree](compiler/host_tree.slop), [symbol tables](compiler/host_symbols.slop), [module loader](compiler/host_load.slop), [diagnostics](compiler/host_diagnostic.slop) and [edit decisions](compiler/host_recheck.slop). The [source count](bootstrap/README.md#measuring-the-compiler-core) reports shared runtime headers and the generated library header separately.

## Build and run

Build Slop on Linux from a clean checkout with GNU Make, a C11 `cc`, standard shell tools and either `sha256sum` or `shasum`. The native build and app checks need no Python, Git or downloads.

```sh
make check
make check-apps
printf '53 6c 6f 70 20 f0 9f a6 95 0a\n' | ./slop run --root . examples/unhex.slop
./slop grep -n 'fn ' examples/reply.slop
```

`make check` builds the first compiler if needed, rebuilds it natively and compares the last two generations of C byte for byte. It runs the outline tool and twelve examples. `make check-apps` builds and tests all five tools without downloading Blood. The [hex decoder](examples/unhex.slop) above prints `Slop 🦕`. Run `./slop --help` for the launcher.

In the latest [blind test](benchmarks/blood/README.md#blind-confirmation-with-every-timed-output-checked), Slop matched 28 of 30 new workflows and ran at least 70% as fast as Blood on 25 of 30 across all three input groups. See the [comparison](benchmarks/blood/README.md#current-results-on-known-workloads) for retests, earlier misses and limits. Run `make blood-summary` with Python 3.11+ to see the saved results without installing Blood. The [language checks](benchmarks/blood/README.md#what-slop-can-do-as-a-language) cover a separate set of capabilities.

Check a program through C generation, compile an executable and run it on three paths.

```sh
./slop check --root . --json examples/read_sizes.slop
./slop build --root . examples/read_sizes.slop -o build/sizes
build/sizes examples/hello.slop missing examples/unhex.slop
```

With no file named `missing`, [read_sizes](examples/read_sizes.slop) reports the path error, prints both valid sizes and exits with status 1. To pass arguments through `./slop run`, put `--` before them.

A fresh build verifies a [snapshot of the compiler in generated C](bootstrap/snapshot/) and its runtime files, then uses it to build the live Slop sources. `make verify-seed` checks that the seed regenerates both the compiler and the [standard library header](bootstrap/core.h). `make selfhost` uses your installed compiler when possible. To start from a specific compatible binary, run `make check SLOPC=/absolute/path/to/slopc`.

**Upgrading from `a5b7ab2` or an earlier supported compiler?** Run `make check`. A small test program detects whether the installed compiler needs the checked C snapshot. If your compiler predates `for` or `self`, run `make bootstrap` first. See [how the bootstrap works](bootstrap/README.md#self-hosting).

Compile a program directly with

```sh
build/slopc < examples/hello.slop > build/hello.c
cc -std=c11 -O2 -Ibootstrap -pthread build/hello.c -lm -o build/hello
./build/hello
```

Python 3.11+ remains a development tool for `make test`, Focus, proofs, benchmarks and the optional WASI wrapper. For the development dependencies, run the following commands.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r lab/requirements.txt
```

With Python and the optional Zig toolchain, try `./slop wasm tools/outline.slop --root . -o build/outline.wasm` for the [WASI subset](bootstrap/README.md#webassembly).

See the [native generation card](design/card.md#native-compiler) for the executable subset. `make test` runs the standard suite and replay compatibility tests. `make benchmark` also measures [source size, language features and editing costs](benchmarks/README.md). For the Python tools below, activate the virtual environment or use `.venv/bin/python` in place of `python3`.

## Pipe data into Slop

An ordinary program can read raw bytes from standard input. This one copies them to standard output.

```slop
fn main(in src:[u8])->Unit = print_bytes(src)
```

Either form of `main` can return `Unit` or `usize`. With the input parameter, the [driver](bootstrap/README.md#standard-input) reads through EOF with a default limit of 16 MiB. A zero-argument `main` reads only on request, for example with `stdin_chunk(65536)`.

```sh
printf 'one two\nthree' | make run FILE=examples/wc.slop
./slop outline < examples/reply.slop
```

[wc](examples/wc.slop) prints `lines 1`, `words 3` and `bytes 13` on separate lines. It counts newline bytes and treats ASCII whitespace as word separators.

The [outline tool](tools/outline.slop) lists each top-level function name, a tab and the zero-based byte offset of its `fn`. It shares the compiler's tokenizer, skips strings and comments and rejects invalid UTF-8 or lexical errors before printing. It leaves syntax validation to the parser. After `make check`, the executable `build/slop-outline` runs on its own without a compiler or Python.

```sh
printf 'INFO\nERROR disk\nWARN ERROR\nERROR' | ./slop run examples/log_offsets.slop
```

[The log example](examples/log_offsets.slop) prints `5`, `27` and `errors 2` on separate lines. The first two numbers are byte offsets for rows that start with `ERROR` as a word. It uses [`sum_chunks`](bootstrap/README.md#streams-files-and-workers), which can process large inputs in parallel while keeping output in source order.

## Work with signed integers and owned data

Try the [byte differences example](examples/deltas.slop).

```sh
printf BAC | ./slop run examples/deltas.slop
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

Ordinary programs support [ten integer types](design/card.md#native-compiler) and check arithmetic and conversions. A failed check now prints a Slop runtime error and exits with status 2. A [recursion guard](bootstrap/README.md#runtime-checks) also catches deep recursion on the supported targets.

## Share types between files

A file ID and a byte offset can both hold the number 7. Slop treats them as distinct types. The compiler and [first_line](examples/first_line.slop) share these [record definitions](compiler/positions.slop).

```slop
pub type FileId = {raw:usize}
pub type ByteOffset = {raw:usize}
pub type Span = {file:FileId,start:ByteOffset,end:ByteOffset}
```

The example imports them with `use compiler.positions.{FileId,ByteOffset,Span}`. It finds the first line and prints the bytes from `line.start.raw` up to `line.end.raw`.

```sh
printf 'one two\nthree' | make run FILE=examples/first_line.slop ROOT=.
```

This prints `one two`. The project root `.` lets [local imports](bootstrap/README.md#local-modules) reach the compiler directory. Without it, imports start in the entry file's directory.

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

Run `make run FILE=examples/reply.slop` to see `42`, `offline` and `waiting`. Remove the `Pending` arm and the compiler rejects the incomplete match. The [type checker](compiler/sums.slop) also prevents using `n` outside the `Ok` arm.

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

The [native language guide](design/card.md#native-compiler) covers the rules for guards, shared arms and value equality. The [token comparisons](benchmarks/README.md#shorter-syntax-and-compact-focus) separate language changes from compiler refactors and the cost of an edit.

## Reuse a definition with generics

Write a type or function once and reuse it with different concrete types. Slop can infer the type from a call like `identity(42)`, or you can give it explicitly.

```slop
fn identity[T](x:T)->T = x

fn main()->Unit = {
  print_num(identity(42))
  print_line(identity[Bytes]("hello"))
}
```

The compiler uses generics itself. Its [function lookup](compiler/locations.slop) returns `Option[NodeId]`, so a `match` must cover both `Some(node)` for a hit and `None` for a missing function.

Try reading a setting with the [generics example](examples/generics.slop).

```sh
printf 'host=local\nport=8080\n' | ./slop run --root . examples/generics.slop -- port 80
```

The example uses `Option[Pair[Bytes,Bytes]]`, `map` and `unwrap_or`. It prints `8080`, falls back to `80` when the port is missing and preserves an explicitly empty value. See the [generation card](design/card.md#generics) for syntax and [how specialization works](bootstrap/README.md#generics) for the current limits.

## Standard library

[`std/core.slop`](std/core.slop) implements seven built-in byte and number operations. Run `python3 -m tools.focus number_text --file std/core.slop` to inspect the decimal formatter. [`std/tree.slop`](std/tree.slop) gives `grep`, `fd` and `du` named traversal options and file kinds. The C runtime still handles the filesystem and low-level memory operations.

## Growable vectors

The compiler now collects generic declarations in a [`Vec[NodeId]`](compiler/templates.slop). The type checker catches a misplaced byte offset even though both IDs and offsets hold integers.

```slop
type NodeId = {raw:usize}

fn main()->Unit = {
  let mut ids = Vec[NodeId]()
  ids.push(NodeId(7))
  let last = ids.pop()
  print_num(last.raw)
}
```

Try the [line offsets example](examples/line_offsets.slop) with piped input.

```sh
printf 'ab\n\ncd\n' | ./slop run --root . examples/line_offsets.slop
```

It prints `4`, `3` and `0` on separate lines. These are the byte offsets of the line starts in reverse order, including the blank line. The final newline ends the last line. For a missing index, [`get(xs,i)`](std/vec.slop) returns `None`. See [vector operations and borrowing](design/card.md#growable-vectors).

## Work on one function

With a current `build/slopc`, the first command prints `count` and the signature of `starts_with`. The second checks a change in memory without modifying the file. Leave out `--file` to inspect the compiler itself.

```sh
python3 -m tools.focus count --file examples/overlap.slop
python3 -m tools.focus count --file examples/overlap.slop --replace 'hits+1' '1+hits'
python3 -m tools.focus check_call
python3 -m tools.focus check_op --compact
python3 -m tools.focus first_line --file examples/first_line.slop --root .
python3 -m tools.focus show --file examples/reply.slop --callers
python3 -m tools.focus show --file examples/reply.slop --with-callers
```

The `check_op --compact` command shows the full function, direct signatures and the relevant cases or fields of eligible large types. Focus lists how many it omitted. Matches, explicit type lookups and ownership-sensitive record layouts keep their full detail. Drop `--compact` to expand everything. Editing still uses the complete source and the original revision checks.

`--callers` lists `main` for `show`. With `--with-callers`, Focus prints both definitions together and includes shared dependencies once. The `first_line` command shows the public record types the function needs, along with their source file. Caller lookup stays local to the selected file. For an edit, Focus reads imports from disk and checks the whole program with the new body in memory.

Try swapping two kinds of number in the compiler's own call checker. This deliberately fails in memory. The diagnostic says argument 2 of `child_at` expects `ChildIndex` and got `ByteOffset`.

```sh
python3 -m tools.focus check_call --replace 'ChildIndex(i+1)' 'ByteOffset(i+1)' --json
```

Use `--body` for a full expression or `--body -` to read one from stdin. `--patch` reads a JSON `[old,new]` pair from stdin. For repeated text, `--json` offers matching byte ranges. Use `--range START END TEXT --against REVISION` to check one range in the original body. The [editing guide](design/building-slop.md#2-give-the-model-one-actionable-error) explains how to reject stale edits. The native compiler rechecks the entire program through C generation. You still need tests to check its behavior.

Try `python3 -m tools.focus letter --body 'contains("abc",true)' --json`. The diagnostic reports that argument 2 expects `u8` and got `Bool` at body bytes `[15,19)`. The native compiler also accepts `build/slopc --json` for structured diagnostics on stderr.

[Native editing sessions](bootstrap/README.md#compiler-edit-sessions) can reuse unchanged functions in both Slop's compiler source and ordinary programs with imports.

```sh
python3 -m tools.recheck --benchmark
python3 -m tools.recheck --benchmark --file apps/sgrep.slop --root .
```

Both commands make a separate inert edit to each function and compare the generated C byte for byte against a clean compile. The first covers all compiler functions. The second edits functions in the entry file and reads its imports from disk. These timings omit session startup.

Run `make test-repairs` to exercise [behavioral repair scoring](benchmarks/README.md#repair-scoring-and-behavioral-checks) with deliberately broken, reference and equivalent compiler changes. This opt-in target builds and executes edited native compilers in temporary directories. Use it only with trusted inputs.

## Verification experiments

Separate Z3 jobs check the actual Slop source at both 32-bit and 64-bit `usize` widths under [explicit assumptions](design/building-slop.md#prove-a-real-compiler-loop).

- `make prove-scan` checks that [`end_of`](compiler/compile.slop) stays in bounds, terminates and finds the first delimiter or the end.
- `make prove-decimal` checks how [`fits`](compiler/check.slop) compares digits with a limit and how [`decimal`](compiler/emit.slop) strips leading zeros. For example, Slop emits the digits `8` for `008` so C won't read them as octal.
- `make prove-tokenizer` checks that each [`next_token`](compiler/tokenizer.slop) step advances safely or reports the end of input. Token classification and exact token boundaries remain outside the proof.
- `make prove-bounds` and `make prove-successor` check [two optimization rules](bootstrap/README.md#runtime-checks) for indexing and counted loops. Compile generated C with `-DSLOP_KEEP_CHECKS` to retain the checks.

Separately, `make prove-range` runs Z3 on [a hand translation](lab/prove_range.py) of the scalar and AVX2 implementations of `skip_range`. Its 23 goals cover byte comparison, first mismatch selection, safe indexing and progress with 32-bit and 64-bit sizes. A digest ties the proof to the reviewed helper source. It assumes valid immutable bytes, an in-range start and the modeled SIMD and integer operations. Callers and machine code remain unproved. [A Slop test](bootstrap/test_system.py) exercises all 16,777,216 combinations of interval endpoints and starting byte on sorted input.

`make prove-vector` checks [25 claims about vector storage arithmetic](lab/prove_vector.py). The handwritten model covers allocation sizes, byte offsets, growth, indexing, replacement and popping. [Tests](lab/test_prove_vector.py) confirm that deliberately broken rules yield counterexamples. The [proof conditions](bootstrap/README.md#runtime-checks) leave ownership and cleanup outside its scope. All vector runtime checks stay in place.

`make prove-integers` checks [signed and unsigned overflow guards](lab/prove_integers.py). `make prove-format` checks [the arithmetic](lab/prove_format.py) behind the decimal formatter in [`std/core.slop`](std/core.slop). Both use handwritten Z3 models tied to the reviewed sources by digests. The generated machine code remains outside these proofs.

The broader 0.1 design aims to make it cheap for a model to replace one expression against a fixed contract. The native compiler uses runtime checks and rejects contracts it cannot enforce. The separate scalar lab proves four examples using Z3.

```slop
fn mid(lo hi:u32)->u32
  requires lo <= hi
  ensures out == (lo+hi)/2
= lo+(hi-lo)/2
```

The specification adds mathematical integers. The body adds machine integers. Returning `(lo+hi)/2` can overflow. Returning `lo` is safe but wrong. The expression above proves both safety and the exact rounded result for every ordered pair of `u32` inputs.

The compiler itself has no formal correctness proof. Slop checks ownership of `Vec[T]`, `ByteVec`, records that own them and their views. General ownership, Rust-level safety and broad performance claims remain open.

## Try a repair

With the virtual environment active, try three candidate expressions.

```sh
python3 lab/slop.py examples/mid.slop --context
python3 lab/slop.py examples/mid.slop --body '(lo+hi)/2'
python3 lab/slop.py examples/mid.slop --body 'lo'
python3 lab/slop.py examples/mid.slop --body 'lo+(hi-lo)/2'
```

The first two candidates deliberately exit with an error and an input that exposes the bug. The third discharges four obligations. No command changes the file.

```sh
python3 lab/slop.py examples/transfer.slop --emit-c
python3 -m unittest discover -s lab -v
python3 lab/tokens.py
python3 lab/native.py   # optional, requires GCC, G++ and GNU objcopy
```

Generated C is an **internal kernel**. Its caller must meet the input contract and provide valid, disjoint mutable arguments. See the [lab boundary](design/lab.md) before using it.

## Tokenize Slop with Slop

The [tokenizer](compiler/tokenizer.slop) is written in Slop. It runs natively and can read its own source.

With the lab dependencies installed and a C11 compiler available as `cc`, run

```sh
python3 -m bootstrap.lex --check
python3 -m bootstrap.lex examples/mid.slop
python3 -m unittest discover -s bootstrap -v
```

The [self-check](bootstrap/README.md) compares Slop's tokens with the initial lexer, then rebuilds the tokenizer from the Slop tokens. The two versions of the generated C must match byte for byte.

## Parse Slop with Slop

The [parser](compiler/parser.slop) uses the Slop tokenizer to build syntax trees. It parses its own source, the tokenizer and the design examples, including contracts, generic types, pipelines, lambdas and simple match arms.

```sh
python3 -m bootstrap.parse --check
python3 -m bootstrap.parse examples/mid.slop
```

The [parser check](bootstrap/README.md#parser-bootstrap) compares Slop's trees and the C generated from them with the original bootstrap build. That diagnostic tool uses the Python seed as a reference. The native compiler runs these passes in Slop. The parser accepts more syntax than the code generator can compile.

## Proposed syntax for pipelines

The native compiler accepts `u32`. The closures, pipeline and fallible addition below remain design proposals.

```slop
fn sum_even(in xs:[u32])->Result[u32,Overflow]
= xs |> filter(|x| x%2 == 0)
     |> try_fold(0,|acc x| acc +? x)
```

In this design, `in` borrows the slice for the call. A statically dispatched pipeline visits each even element and stops on the first overflow without creating an intermediate collection. The lab accepts the [midpoint](examples/mid.slop), [distance](examples/gap.slop), [bounded increment](examples/advance.slop) and [transfer](examples/transfer.slop).

| Start here | What you get |
| --- | --- |
| [Model card](design/card.md) | A short generation prompt with examples and repair rules |
| [CLI tools](apps/README.md) | Examples and limitations for grep, fd, du, jq and awk |
| [Blood comparison](benchmarks/blood/README.md) | Workloads, timings, results and reproduction steps |
| [Model quotas](tools/quotas.md) | Check six providers with `./quota.sh` |
| [Roadmap](design/roadmap.md) | Priorities and what each milestone should make possible |
| [Building Slop with Slop](design/building-slop.md) | First compiler changes, experiments and acceptance tests |
| [Feature map](design/feature-map.md) | Longer-term language, standard library and developer tools |
| [Language design](design/language.md) | Syntax, ownership, functional abstractions, effects and cost model |
| [Verification and edits](design/verification.md) | Proof rules, trusted boundary, incremental checks and counterexamples |
| [Lab and evaluation](design/lab.md) | Exact subset, reproducible measurements and tests that could change the design |
