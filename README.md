<img src="assets/icon.svg" width="64" height="64" alt="">

# Sloplang

Slop is an experimental systems programming language for people and coding agents. It compiles itself and ships with [five command-line tools](apps/README.md). With [Focus](tools/focus.md), you can ask the compiler to show a function and its callers, find missing cases in a `match` or check a proposed edit without changing a file.

**[v0.1.0](https://github.com/callmemorgan/sloplang/releases/tag/v0.1.0) is our first open-source release.** Syntax, APIs and generated code can change.

[Language guide](GUIDE.md) · [Examples](examples/) · [Roadmap](design/roadmap.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)

## Build and run

On Linux you need GNU Make, a C11 compiler available as `cc`, standard shell tools and either `sha256sum` or `shasum`. Once you have the source, the native build works offline without Python or a model account.

```sh
make check
./slop --version
./slop run examples/hello.slop
```

The last two commands print `slop 0.1.0` and `Hello from Slop!`. The [hello program](examples/hello.slop) is one line.

```slop
fn main()->Unit = print_line("Hello from Slop!")
```

Run `make check-apps` to build and test `grep`, `fd`, `du`, `jq` and `awk`. See the [apps guide](apps/README.md) for examples, optional libraries and limitations.

## Reuse a build

Native `check`, `build` and `run` can save and reuse generated C across separate commands. After `make check`, run this command twice from the repository root with a new private cache directory.

```sh
./slop check --cache-dir build/local-cache --cache-stats --root . examples/first_line.slop
```

The first run checks both functions. The second reports a cache hit. [Caching](bootstrap/README.md#persistent-native-cache) is opt-in and can make small programs take longer. Only use a directory you trust.

## Run tests

After `make check`, run `./slop test` to execute the 12 examples in [the suite](examples/tests.tsv) without Python. Use `./slop test --list` to view test names, or `./slop test reply unhex --timing` to build and run selected programs. See [the test guide](tools/testing.md) to test your own project.

## Try Focus

What happens when a worker can send a new kind of reply? Copy the [example](examples/reply.slop) and inspect `show` along with its callers.

```sh
cp examples/reply.slop build/reply.slop
./slop focus show --file build/reply.slop --with-callers
```

Edit the first line of `build/reply.slop` to add a new variant.

```slop
type Reply = Ok(usize) | Failed(Bytes) | Pending | Cancelled
```

Check every `match` on `Reply`.

```sh
./slop focus Reply --file build/reply.slop --matches
```

This command should fail. It points to `show` at line 3, column 30 and names the missing case, `Cancelled`. Change the last arm in `show` to these two lines.

```slop
  Pending => print_line("waiting"),
  Cancelled => print_line("cancelled")
```

Add `show(Cancelled)` after `show(Pending)` in `main`. Then run both checks.

```sh
./slop focus Reply --file build/reply.slop --matches
./slop run build/reply.slop
```

The program should print `42`, `offline`, `waiting` and `cancelled` on separate lines. The first check tells you whether `show` handles every case. Running the program tells you whether `main` actually exercises the new one.

To trace a helper across files, try `./slop focus run_batch --file tools/test.slop --root . --callers --transitive`. [Cross-file Focus](tools/focus.md#follow-callers-across-files) lists callers from the closest function up to `main`.

## How it works

A [checked-in C snapshot](bootstrap/snapshot/) builds the first compiler. Slop then recompiles its own sources and compares two successive generations of C byte for byte. A shared C runtime handles memory, I/O and worker threads. The system C compiler optimizes and links the result.

The [native language card](design/card.md#native-compiler) covers what runs today. [Verification experiments](GUIDE.md#verification-experiments) cover selected programs and compiler operations. Compiler correctness and general memory safety remain open goals.

## Get involved

AI coding agents helped design, implement, test and document Slop. Small programs, surprising compiler errors and examples of what Focus left out are especially welcome. See [how to contribute](CONTRIBUTING.md) or [report a security issue privately](SECURITY.md).

Slop is available under the [MIT license](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md).
