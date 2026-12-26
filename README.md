<img src="assets/icon.svg" width="64" height="64" alt="">

# Sloplang

Slop is an experimental systems programming language for people and coding agents. Its compiler can build itself, trace a function's callers and check a proposed edit without changing any files.

[Language guide](GUIDE.md) · [Examples](examples/README.md) · [Roadmap](design/roadmap.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md)

## Build and run

On Linux, you need GNU Make, a C11 compiler named `cc`, standard shell tools and either `sha256sum` or `shasum`. On [Apple Silicon](GUIDE.md#apple-silicon), install the Xcode Command Line Tools. The compiler bootstraps offline. The default verifier needs Python 3.11 or later and Z3. Run these commands from the repository root.

```sh
make check
python3 -m venv .venv
.venv/bin/python -m pip install -r lab/verification-requirements.txt
./slop check examples/contracts/increment.slop
./slop run examples/contracts/hello.slop
```

`make check` builds the compiler and checks the examples, the outline tool and Focus. The next example proves that adding one fits in a byte for all permitted inputs. The final command checks the [greeting](examples/contracts/hello.slop), including its newline, and prints `Hello from Slop!`.

**Slop verifies programs by default.** The [supported subset](design/verification.md#what-focus-proves-today) is still small. When a program uses features outside it, `--partial` still [proves the functions it can](GUIDE.md#speed-up-one-part-of-a-program). You can also choose `--no-verify` for that command. This skips proof and keeps the native compiler's type, ownership and effect checks. [Try dropping the newline](tools/focus.md#prove-an-output-contract) to see a failed proof.

These docs follow `main`. The [first release](https://github.com/callmemorgan/sloplang/releases/tag/v0.1.0) and `main` both report `slop 0.1.0`. See [what changed since the release](CHANGELOG.md#unreleased-on-main) or [read the tagged guide](https://github.com/callmemorgan/sloplang/blob/v0.1.0/GUIDE.md).

## Prove and run the same file

The [example](examples/contracts/increment.slop) states the caller's obligation and the result in the same file as the code.

```slop
fn add_one(n:u8)->u8 !{}
  requires n < 255
  ensures out == n+1
= n+1
```

Change the call to `add_one(255)` and the proof fails before the C compiler runs. See [how to build and inspect the report](GUIDE.md#verify-a-program-before-you-run-it). The [proof covers the Slop source](design/verification.md#verified-builds) within a restricted part of the language. On x86-64 Linux, Slop can also [check the exit instructions in the linked executable](GUIDE.md#check-a-native-executable) for a small set of commands. Other native programs still rely on the backend and runtime.

Try `./slop run examples/contracts/increment.slop --no-z3` to [prove and run the example](GUIDE.md#build-without-z3-or-a-saved-proof) without installing Z3. Slop builds a proof in memory and checks it against the source. On Linux x86-64 it also checks the executable’s exit instructions.

To [check the entire contract suite](GUIDE.md#check-the-contract-suite-without-z3), run `make check-no-z3`. It proves 41 programs from source and runs 49 test cases with Python’s third-party packages disabled. They cover [parallel output](GUIDE.md#prove-a-parallel-byte-count) and [handling a missing worker reply](GUIDE.md#handle-a-missing-worker-reply).

Try `make check-certificate` to create and check fresh proofs for a status filter, a binary search and the [TypeScript reader](GUIDE.md#prove-the-typescript-reader-from-source), then replay every saved proof in the repository, including [a byte read](GUIDE.md#read-a-fixed-width-row), [byte offsets](GUIDE.md#convert-element-positions-to-byte-offsets), [a retry delay](GUIDE.md#check-a-retry-delay-through-two-helpers), [a division with a fallback](GUIDE.md#check-a-division-in-the-linked-code), [an exact product](GUIDE.md#prove-a-product-and-a-division), [a recursive tree reader](GUIDE.md#prove-recursion-across-files), [what a vector append preserves](GUIDE.md#prove-what-an-append-preserves), [what a program prints](GUIDE.md#prove-what-a-program-prints), a [slice read](GUIDE.md#read-a-slice-in-a-proof), a [stored call](GUIDE.md#prove-a-stored-call), a [cursor update](GUIDE.md#prove-a-cursor-update), a [scan that breaks ties](GUIDE.md#find-the-first-maximum) and a [binary search over sorted bytes](GUIDE.md#build-a-byte-search-without-z3). It uses the Slop compiler and Python 3.11 or later with no third-party packages. You can also save a proof for your own program if it fits the [supported proof rules](design/verification.md#source-proof-certificates).

The [TypeScript scanner](apps/ts/README.md#what-the-reader-proves) uses a verified UTF-8 reader. Try a one-digit edit that makes the reader accept two different encodings of `A` and see how Slop catches it.

[Prove a fact inside a function](GUIDE.md#prove-a-fact-inside-a-function) with `prove lo+half <= hi`. See how to take a midpoint without overflowing, even when the two indices add up to more than `u32.max`.

[Try a loop proof](GUIDE.md#prove-a-loop-and-a-recursive-call) to catch a packing error or a recursive call that makes no progress. [Prove a byte search](GUIDE.md#prove-a-search-over-binary-input) to check that the result is the first match.

You can build a [native library](GUIDE.md#build-a-verified-native-library) or a [WebAssembly library](GUIDE.md#build-a-verified-webassembly-library) and prove its exported functions for every allowed input. Slop can also [check the linked WebAssembly instructions](GUIDE.md#prove-the-linked-webassembly) for a small set of programs. The included proofs let you [check both versions of the status filter](GUIDE.md#check-every-input-without-z3) for every `u32` input without Z3. You can recheck an existing library or module without running it.

For supported exports, Slop checks that the linked function returns the same value as its source for every allowed input. [Change a retry policy](GUIDE.md#catch-a-stale-binary-even-when-the-contract-still-holds) and see why an older library fails the check even though it still meets the written contract.

A WebAssembly library can also [carry its own proof](GUIDE.md#ship-a-library-with-its-proof). Build it with `--certified`, and anyone with Slop can check the file using `./slop verify`. They don't need your source files, Z3 or a network connection, and they can hold the library to their own contract. A library like this can also [write into its caller's buffer](GUIDE.md#write-into-your-callers-buffer). Slop then proves what every byte of the buffer holds and that all other memory stays the same.

A proof only shows that code keeps its contract, so the contract has to say enough. Pass `--outcomes` to see [an input for which a contract allows two results](GUIDE.md#see-what-a-contract-leaves-open), or `--baseline` to check whether a new version [promises less than an old one](GUIDE.md#keep-the-promises-of-an-older-version).

## Try Focus

How many times does `ana` appear in `banana`? The [overlap example](examples/overlap.slop) finds both starting positions. Ask Focus for the counting function and its caller, then try changing what happens on each hit.

```sh
./slop focus count --file examples/overlap.slop --with-callers
./slop focus count --file examples/overlap.slop --replace 'hits+1' 'hits+2'
./slop run --no-verify examples/overlap.slop
```

Focus prints `checked count` because the replacement passes the compiler's checks, even though it would count each hit twice. The program still prints `2` because Focus checked the change in memory and left the file alone.

When you can state the rule precisely, [ask Focus to prove it](tools/focus.md#prove-an-edit). Try replacing a check for status codes 500 through 599 with just its lower bound.

```sh
./slop focus selected --file examples/contracts/report.slop --prove --body 'status>=500'
```

This command should fail. A status of `600` would slip through. The proof checks the original contract, including both limits, and leaves your file alone. Add `--no-z3` to [check the edit with only Python and the native compiler](tools/focus.md#prove-edits-without-z3).

You can also [preview a new case and its match arms across files](tools/focus.md#add-a-reply-case), [find the view blocking a write](tools/focus.md#find-the-view-blocking-a-write) or [follow callers across files](tools/focus.md#follow-callers-across-files).

## Run tests

```sh
./slop test --suite examples/contracts/tests.tsv --root examples/contracts
./slop test --no-verify --jobs 4
```

The first command builds and runs the [verified examples](examples/contracts/tests.tsv). The second uses the [native runner](tools/testing.md) for the [full example suite](examples/tests.tsv) with up to four workers. It compares output and exit status, then reports results in suite order. Try `./slop test --no-verify inventory` to check just the [inventory report](examples/README.md#count-inventory). Only run trusted suites. Each test gets its own process group with no security sandbox.

## Where to go next

- **Write a program.** [Read a first function](GUIDE.md#read-a-slop-function), [look up syntax](design/card.md#native-compiler) or [find a library helper](GUIDE.md#standard-library). `./slop guide` prints [the language in one document](design/short-guide.md) for a coding agent.
- **Use the command-line tools.** Run `make check-apps` to build and test [`grep`, `fd`, `du`, `jq`, `awk`, `csv`, `diff` and `parallel`](apps/README.md). Try [counting two CSV files in parallel](apps/README.md#parallel-and-xargs).
- **Follow the roadmap.** Browse [the milestones](design/roadmap.md) from the first report through streaming UTF-8, or see [how we judge progress](design/roadmap.md#how-we-judge-progress).
- **Explore the compiler.** A [checked-in C snapshot](bootstrap/snapshot/) builds the first compiler. The [native build](bootstrap/README.md#self-hosting) then compiles Slop with itself and compares successive generations of C. A shared C runtime handles memory, I/O and worker threads. The system C compiler optimizes and links the result.
- **Explore verification.** [Separate proof jobs](GUIDE.md#verification-experiments) cover selected programs and compiler operations. General memory safety and compiler correctness remain open goals.

## Get involved

AI coding agents helped design, implement, test and document Slop. Small programs, surprising compiler errors and examples of what Focus left out are especially welcome. See [how to contribute](CONTRIBUTING.md) or [report a security issue privately](SECURITY.md).

Slop is available under the [MIT license](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md).
