<img src="assets/icon.svg" width="64" height="64" alt="">

# Sloplang

**Slop can compile itself.** The [tokenizer](compiler/tokenizer.slop), [parser](compiler/parser.slop), [signature pass](compiler/compile.slop), [type checker](compiler/check.slop) and [C generator](compiler/emit.slop) are all written in Slop. A C11 runtime handles storage, I/O and bounds checks. The system C compiler optimizes and links the result.

## Build and run

On a fresh checkout, use GNU Make, a C11 compiler named `cc`, Python 3.11+ and Lark. The following commands install the extra dependencies for the tests and benchmarks too.

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r lab/requirements.txt
make check
make run FILE=examples/factorial.slop
```

`make check` builds the first compiler if needed, rebuilds it natively and compares the generated C byte for byte. It runs the standalone outline tool and five examples including [factorial](examples/factorial.slop), [overlap](examples/overlap.slop) and [wc](examples/wc.slop).

**Upgrading from `de60cbf` or `d2a9950`?** Run `make check`. It verifies and builds a [one-time bridge](bootstrap/bridge/) automatically without Python, using `sha256sum` or `shasum`. If your compiler predates `for` or `self`, run `make bootstrap` first.

Once you have `build/slopc`, run **`make selfhost`** without Python. A fresh checkout can also use an existing compatible binary with `make check SLOPC=/absolute/path/to/slopc`. See [how the bootstrap works](bootstrap/README.md#self-hosting) for the full sequence.

Compile a program directly with

```sh
build/slopc < examples/hello.slop > build/hello.c
cc -std=c11 -O2 -Ibootstrap build/hello.c -o build/hello
./build/hello
```

See the [native generation card](design/card.md#native-compiler) for the executable subset. `make test` runs the standard suite and replay compatibility tests. `make benchmark` also measures [source size, language features and editing costs](benchmarks/README.md).

## Pipe data into Slop

An ordinary program can read raw bytes from standard input. This one copies them to standard output.

```slop
fn main(in src:[u8])->Unit = print_bytes(src)
```

Either form of `main` can return `Unit` or `usize`. A zero-argument `main` leaves stdin untouched. The [input driver](bootstrap/README.md#standard-input) reads through EOF with a default limit of 16 MiB.

```sh
printf 'one two\nthree' | make run FILE=examples/wc.slop
./slop outline < examples/reply.slop
```

[wc](examples/wc.slop) prints `lines 1`, `words 3` and `bytes 13` on separate lines. It counts newline bytes and treats ASCII whitespace as word separators.

The [outline tool](tools/outline.slop) lists each top-level function name, a tab and the zero-based byte offset of its `fn`. It shares the compiler's tokenizer, skips strings and comments and rejects invalid UTF-8 or lexical errors before printing. It leaves syntax validation to the parser. After `make check`, the executable `build/slop-outline` runs on its own without a compiler or Python.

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

## Work on one function

With a current `build/slopc`, the first command prints `count` and the signature of `starts_with`. The second checks a change in memory without modifying the file. Leave out `--file` to inspect the compiler itself.

```sh
python3 -m tools.focus count --file examples/overlap.slop
python3 -m tools.focus count --file examples/overlap.slop --replace 'hits+1' '1+hits'
python3 -m tools.focus check_call
python3 -m tools.focus show --file examples/reply.slop --callers
python3 -m tools.focus show --file examples/reply.slop --with-callers
```

`--callers` lists `main` for `show`. With `--with-callers`, Focus prints both definitions together and includes shared dependencies once.

Use `--body` for a full expression or `--body -` to read one from stdin. `--patch` reads a JSON `[old,new]` pair from stdin. For repeated text, `--json` offers matching byte ranges. Use `--range START END TEXT --against REVISION` to check one range in the original body. The [editing guide](design/building-slop.md#2-give-the-model-one-actionable-error) explains how to reject stale edits. The native compiler rechecks the entire program through C generation. You still need tests to check its behavior.

Try `python3 -m tools.focus letter --body 'contains("abc",true)' --json`. The diagnostic reports that argument 2 expects `u8` and got `Bool` at body bytes `[15,19)`. The native compiler also accepts `build/slopc --json` for structured diagnostics on stderr.

Run `make test-repairs` to exercise [behavioral repair scoring](benchmarks/README.md#repair-scoring-and-behavioral-checks) with deliberately broken, reference and equivalent compiler changes. This opt-in target builds and executes edited native compilers in temporary directories. Use it only with trusted inputs.

## Verification experiments

`make prove-scan` checks the actual [`end_of` compiler loop](compiler/compile.slop) with Z3 at both 32-bit and 64-bit `usize` widths. It proves safe indexing, termination and the first delimiter position under [explicit assumptions](design/building-slop.md#prove-a-real-compiler-loop). Generated C and the rest of the compiler remain unproved.

The broader 0.1 design aims to make it cheap for a model to replace one expression against a fixed contract. The native compiler uses runtime checks and rejects contracts it cannot enforce. The separate scalar lab proves four examples using Z3.

```slop
fn mid(lo hi:u32)->u32
  requires lo <= hi
  ensures out == (lo+hi)/2
= lo+(hi-lo)/2
```

The specification adds mathematical integers. The body adds machine integers. Returning `(lo+hi)/2` can overflow. Returning `lo` is safe but wrong. The expression above proves both safety and the exact rounded result for every ordered pair of `u32` inputs.

The compiler itself has no formal correctness proof. The general ownership checker and functional abstractions remain proposals. Rust-level safety and native performance are goals to test.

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

## What the full language looks like

```slop
fn sum_even(in xs:[u32])->Result[u32,Overflow]
= xs |> filter(|x| x%2 == 0)
     |> try_fold(0,|acc x| acc +? x)
```

Here `in` borrows a slice for the call. A statically dispatched pipeline visits each even element, stops at the first overflow and needs no intermediate collection. This is a design example. The lab accepts the [midpoint](examples/mid.slop), [distance](examples/gap.slop), [bounded increment](examples/advance.slop) and [transfer](examples/transfer.slop).

| Start here | What you get |
| --- | --- |
| [Model card](design/card.md) | A short generation prompt with examples and repair rules |
| [Roadmap](design/roadmap.md) | Priorities and what each milestone should make possible |
| [Building Slop with Slop](design/building-slop.md) | First compiler changes, experiments and acceptance tests |
| [Feature map](design/feature-map.md) | Longer-term language, standard library and developer tools |
| [Language design](design/language.md) | Syntax, ownership, functional abstractions, effects and cost model |
| [Verification and edits](design/verification.md) | Proof rules, trusted boundary, incremental checks and counterexamples |
| [Lab and evaluation](design/lab.md) | Exact subset, reproducible measurements and tests that could change the design |
