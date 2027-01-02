# Development setup and verification experiments

Set up Python, Z3, and optional Zig dependencies to run the full test suites, benchmarks, and compiler verification experiments. If you just want to build and run Slop programs offline, all you need is the [basic setup in GUIDE.md](../GUIDE.md#build-and-run).

[Contributing](../CONTRIBUTING.md) · [Compiler bootstrap](../bootstrap/README.md) · [Verification guide](verification.md) · [Language guide](../GUIDE.md)

## Install Slop outside a checkout

With Python 3.12 or later, GNU Make, and a C11 compiler, run these commands from the source directory.

```sh
make install PREFIX="$HOME/.local"
export PATH="$HOME/.local/bin:$PATH"
```

The default prefix is `/usr/local`. To stage a package, use `make install DESTDIR="$PWD/build/stage" PREFIX=/usr`. Keep `bin/` and `lib/slop/` together when moving an install. Slop locates its own `std/` and runtime headers from there.

The install includes all eight command-line tools, the formatter, the test runner, and the proof checker. The host supplies Python, Z3, Zig, and the C toolchain. For [default verification](verification.md#verify-a-program-before-you-run-it), install `lab/verification-requirements.txt` in a virtual environment and set `PYTHON` to that interpreter’s absolute path. To try a supported proof without Z3, run `slop run --no-z3 examples/contracts/hello.slop`.

## Build release archives

Run `make dist` to write a source tarball, a prebuilt tarball for the current OS and CPU, and `SHA256SUMS` under `build/dist/`. Both archives skip benchmarks, caches, and local virtual environments.

The source tarball includes the checked C seed. Unpack it and run `make install`, or unpack the prebuilt archive and add its `bin/` directory to `PATH`. Run `make check-dist` to test both archives outside the checkout.

Archive timestamps default to zero. Set `SOURCE_DATE_EPOCH` to use a fixed timestamp. For byte-identical prebuilt archives, use the same toolchain, target, and flags.

On x86-64 Linux, install [Zig](#development-setup) and run `make check-dist-musl` to build and test both the regular archives and a static musl archive. All 13 native programs—including `slopc` and `slop-verify`—run without glibc. Keep in mind that the `slop` launcher still needs a shell, and some commands still need Python or a C compiler.

For 64-bit RISC-V, run `make check-dist-riscv64` on any Linux machine with Zig. It builds and tests the source archive and a static musl archive. On another processor, install `qemu-user-static` too, because the build runs the programs it compiles.

On 64-bit Windows, use PowerShell 7.4 or later with [Python and Zig](../GUIDE.md#windows) installed in `.venv`. These commands build the source archive and `slop-VERSION-windows-x86_64.zip`, then test the unpacked ZIP in a relocated folder:

```powershell
$env:ZIG = "$PWD\.venv\Lib\site-packages\ziglang\zig.exe"
.\.venv\Scripts\python.exe -I -S tools/distribute.py dist-windows
.\.venv\Scripts\python.exe -I -B -X utf8 tools/windows_archive_checks.py
```

The ZIP contains `bin/slop.exe` and a `lib/slop/` tree matching the other prebuilt archives, with 13 more executables in `lib/slop/build/`. It uses regular files only (no symlinks). The build unpacks the freshly built source archive into an empty folder and rejects any program that imports a DLL outside Windows system libraries. Because ZIP timestamps start in 1980, any earlier `SOURCE_DATE_EPOCH` is clamped to January 1, 1980.

To rehearse a release, trigger the **Release** workflow manually. Leave `tag` blank to use `slop --version`, or enter a matching candidate like `v0.5.0-rc1` for Slop 0.5.0. You can also set `previous` to choose a different `v*` tag for `api-diff.txt` (if there is no earlier release, the report lists the current API). Manual runs upload a downloadable artifact without touching GitHub Releases.

To create a draft release, push a signed annotated `v*` tag that GitHub can verify. The workflow runs the Linux, Apple Silicon, and Windows checks and confirms that all five runners produce the exact same source archive byte for byte. It also tests the unpacked toolchains on Linux x86-64, Linux ARM64, macOS ARM64, and Windows x86-64, plus 64-bit RISC-V under QEMU. Review all seven archives (one source archive and six prebuilt archives), `api-diff.txt`, and `SHA256SUMS` before clicking **Publish release**. Release candidates are marked as prereleases.

### Version numbers

- **`0.y.0` (minor):** Planned milestone waves (`0.4-M1` to `0.4-M10`, `0.5-M…`), new language, verifier, or standard-library features, proof-cache format bumps, and changes that need upgrade notes or migration rules.
- **`0.y.z` (patch):** Backwards-compatible fixes shipped after `v0.y.0` for soundness, safety, platform, or packaging regressions—no new language features, no breaking API changes, and no migration required. Cut from `main` if `0.(y+1)` work has not landed yet, or from a `release/0.y` branch once `main` has moved on.
- **`0.y.0-rc1` (prerelease):** Optional dry-run tag before `v0.y.0` to test the multi-platform archives and draft release pipeline end to end.

## Development setup

Install Python 3.12 or later and the development dependencies for the lab, reference compilers, and benchmarks. This also installs the solver used for normal builds.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r lab/requirements.txt
```

Tests that link WebAssembly are skipped unless Zig is installed. To include them, install Zig 0.16 in the same virtual environment. The Makefile picks it up automatically; for `./slop wasm`, set `ZIG` as shown on the second line.

```sh
.venv/bin/python -m pip install -r lab/wasm-requirements.txt
export ZIG=$(realpath .venv/lib/python3*/site-packages/ziglang/zig)
```

The Makefile uses `.venv/bin/python` when it exists. Set `SLOPC` to pick a specific compiler for checks like `make check-focus` and `make prove-scan`. A bare name like `slopc` searches `PATH`, while `./slopc` points to an executable in the current directory.

Before pushing, use `python3 tools/ci_run.py` (or `make ci-local`) to run the Linux CI jobs in parallel. On a fresh Ubuntu environment, run `python3 tools/ci_run.py --bootstrap` once to install the dependencies, then `python3 tools/ci_run.py --all --dist` to include the archive checks. The RISC-V archive check needs Linux 6.7 or newer so it can run the archive's programs under QEMU without registering an emulator for the whole machine. Pass `--only tests-tools,verified-replay` to rerun specific jobs, `--jobs 4` to limit parallelism, or `--json` for timings. The recipient check runs offline on the host and also tests ARM64 binaries under QEMU when the emulator and cross-compiler are available.

Pick the check that matches what you changed:

| Command | What it checks |
| --- | --- |
| `make test` | The compiler, lab, benchmarks, and developer tools. |
| `make check-tests` | The same suite without most of the lab, split into the six groups that CI runs. Use `make -j2 check-tests` to run two groups at a time. |
| `make check-focus` | Focus views compared against the Python reference, plus edits and errors checked against clean compiles. |
| `make check-unused` | Audit for unused imports and functions (`tools/check_unused.py`), using only Python's standard library. |
| `make check-arena` | Advisory audit for possible arena growth inside loops (`tools/check_arena.py`), using only Python's standard library. |
| `make check-certificate` | Builds fresh proofs for `service.slop`, `lower_bound.slop`, and the TypeScript reader without Z3, then replays every saved `.proof` file. |
| `make check-native-kernel` | Builds [`build/slop-verify`](verification.md#replay-saved-proofs-with-the-native-slop-kernel) and replays saved proofs for the current word size. It also checks the 32-bit TypeScript reader proof if `build/slopc32` is available. |
| `make check-kernel-proof` | Checks the [Lean proof of the proof kernel's rules](../proofs/kernel/README.md) and replays every saved proof through it (needs Lean via `make fetch-lean`). |
| `make check-ts-positions` | [Checks the machine code](../design/verification.md#checking-division-by-five) for the parser's position helpers in a separate library on 64-bit Linux. On ARM64, it needs GCC. No Z3 required. |
| `make check-ts-utf8` | Compares the TypeScript reader with Go on every nonempty input of one to four bytes. This optional check requires Go and cgo. |
| `make check-no-z3` | [Generates and replays proofs for the entire contract suite](verification.md#check-the-contract-suite-without-z3) and runs the programs without third-party Python packages. |
| `make check-verified` | Both proof paths, verified builds, Focus previews, cached proofs, induction, recursion limits, and failures that must stop compilation. It checks 10,000 small integer functions against all their permitted inputs and runs the [proofs about Slop's own compiler and C runtime](#verification-experiments). Use `make -j2 check-verified` to run two groups at a time. Without Zig, it skips the tests that link WebAssembly and reports how many. |
| `make check-ts` | Checks the [UTF-8 reader](../apps/ts/README.md#what-the-reader-proves) and compares the TypeScript front end with recorded trees and graphs. With Go 1.27, it also runs [translated Go programs](../tools/ts/translate/README.md#check-it). The full front end requires a 64-bit target. |
| `make check-proofs` | Everything in `check-verified`, plus the scripted edits from the [guided repair benchmark](../benchmarks/README.md#complete-proof-repairs). |
| `make check-cache` | Checks edits in entry files and imported modules, errors, and repeat builds against clean compiler processes. |
| `make test-repairs` | [Behavior of edited native compilers](../benchmarks/README.md#repair-scoring-and-behavioral-checks). Use trusted inputs only—there is no sandbox. |
| `make benchmark` | The test suite plus separate measurements of [source size, language features, and editing costs](../benchmarks/README.md). |

To build a WebAssembly command, you need both Zig and Python. Run `./slop wasm --no-verify tools/outline.slop --root . -o build/outline.wasm`. Note that the [WASI subset](../bootstrap/README.md#webassembly) supports fewer services than a native program.

## Upgrade a Slop project

Run `make ready` first, then preview an upgrade with `./slop migrate --from 0.2.0 --to 0.3.0 src` (omit the path to search the current directory). The [0.3.0 rules](../releases/migrations/to-0.3.0.json) flag functions with termination measures or contracts, along with uses of `std.fs.create_new` and `std.fs.write_chunk`. These rules only report review notes—even with `--apply`. See [UPGRADE.md](../UPGRADE.md) for how to borrow a `NewFile` for writes and close it or transfer ownership on every path.

When a migration proposes edits, review the diff and add `--apply` to write them. Commit or stash changes to tracked files first, or pass `--allow-dirty` to keep working with uncommitted edits in place. Re-run your checks after upgrading. Review notes can still appear after edits are applied.

In CI, `--check` exits with status 1 if there are any edits or notes. Use `--json` to get file names and byte ranges. Apply the edits in the order shown. Byte offsets start at zero. Each range excludes its end offset and refers to the file after the preceding edits have been applied.

### Write a migration rule

Pass `--rules` a single file or a directory of `to-VERSION.json` files such as [the 0.3.0 rules](../releases/migrations/to-0.3.0.json). The tool follows the chain from the starting version to the target version. Each file has `schema_version` 1, `from`, `to`, and a list of `rules`.

- `{"kind":"rename","from":"math.plus","to":"math.add"}` updates imports and references to the same declaration while leaving local names, comments, and strings untouched.
- `{"kind":"replace","from":"math.less","to":"math.greater","args":[1,0]}` swaps two simple arguments, with the numbers giving the new zero-based order. If a call could change evaluation order or a function is passed as a value, the tool leaves the change for you to review.
- A `note` has a `symbol`, a `message`, and an optional `hint`. Use a name like `math.plus`, or match a construct with `@match`, `@decreases`, or `@contract`.

### Compare two releases

Run `python3 -I -S tools/api_diff.py git-diff --from v0.2.0 --to HEAD -o api-diff.txt`. This reads both revisions with the current compiler and leaves your checkout untouched. The report lists additions, removals, and changes to public standard library signatures, contracts, and command-line options, though it can't tell whether a function's behavior changed.

To save a snapshot, run `python3 -I -S tools/api_diff.py snapshot --json -o api.json` (omit `--json` for text), then compare two snapshots with `python3 -I -S tools/api_diff.py diff old.json new.json`.

## Check maps in a translated program

On a 64-bit build with Z3 installed, run `make prove-ts-maps`. This checks [selected Slop functions](../design/verification.md#map-writes-in-the-translated-runtime) from the runtime that the Go translator bundles into its output. It covers [heap and stack limits](../design/verification.md#heap-and-stack-limits), [packed bytes](../design/verification.md#packed-bytes-in-translated-programs), [whole-word slices](../design/verification.md#whole-word-slices-in-translated-programs), [lookup and deletion](../design/verification.md#map-lookup-and-deletion), table writes, [growth and memory reuse](../design/verification.md#map-growth-and-memory-reuse), and [iteration after cleanup](../design/verification.md#map-iteration-after-cleanup). The report lists each checked function, the properties that were proved, and the assumptions about the heap. You don't need Go or a TypeScript checkout to run this check.

To tie the proof to a specific generated file, keep the Slop source during translation. This example uses Go 1.27 and a small [test program](../tools/ts/translate/testdata/basics):

```sh
.venv/bin/python tools/ts/translate.py tools/ts/translate ./testdata/basics --keep --cflags=-O0 -o build/translated-example
./slop check build/translated-example.slop --no-verify --module-proofs tools/ts/translate/modules.json
.venv/bin/python -m lab.prove_ts_maps --translated build/translated-example.slop
```

The translator replays the [saved proof](../tools/ts/translate/bounds-64.proof) for `std.bounds.fits_range` without Z3. The second command repeats that check and lists the files outside the proof. The last command uses Z3 to check the runtime helpers and verifies that the runtime source matches the start of the translated file. The generated callers and the linked binary remain unchecked.

## Verification experiments

These optional jobs use Z3. The first group checks selected rules and loops in the compiler's own source under [explicit assumptions](../design/building-slop.md#prove-a-real-compiler-loop), at both 32-bit and 64-bit `usize` widths.

| Command | Question it checks |
| --- | --- |
| `make prove-scan` | Does [`end_of`](../compiler/compile.slop) find the first delimiter or the end without reading past the input? |
| `make prove-decimal` | Do [`fits`](../compiler/check.slop) and [`decimal`](../compiler/emit.slop) handle leading zeros correctly when comparing and emitting numbers such as `008`? |
| `make prove-tokenizer` | Does [`next_token`](../compiler/tokenizer.slop) advance or report the end safely? Token classification is outside this check. |
| `make prove-bounds` and `make prove-successor` | When can the compiler [omit an index or increment check](../bootstrap/README.md#runtime-checks)? |

A second group checks handwritten models of [byte scanning](../lab/prove_range.py), [vector storage](../lab/prove_vector.py), [integer guards](../lab/prove_integers.py), and [decimal formatting](../lab/prove_format.py). Run `make prove-range`, `make prove-vector`, `make prove-integers`, or `make prove-format`. Source digests tie each model to the reviewed code. Keep in mind that these checks leave generated machine code, general memory safety, and overall compiler correctness unproved.

Use `make prove-workers` to check the [worker protocol model](../design/verification.md#ordered-worker-receipts), including the gap between publication and acknowledgement. The [process tests](../bootstrap/test_workers.py) interrupt real child processes at this boundary. Run `make prove-receipts` to check how `try_sum_chunks` handles those replies.

Run `./slop run --no-verify examples/history.slop` to compare an original report with two later versions. See the [history API](../design/card.md#immutable-versions), [memory measurements](../benchmarks/history/README.md), and [arithmetic checks](../design/verification.md#history-search-and-reference-counts) from `make prove-history`.

Use `make prove-report` for a [worked cleanup proof](../design/verification.md#report-storage-and-cleanup). It checks the current compiler's output for the report, including an overflow after a partial collection. See [the tests](../lab/test_prove_report.py) for the failures the proof is designed to catch.

Run `make prove-text` to check [the UTF-8 reader, scalar count, and slice boundaries](../design/verification.md#utf-8-and-text-slices).

Run `make prove-copy` to check [when a copy can become visible](../design/verification.md#publishing-a-new-file), covering short writes, early exits, and repeated calls through a second handle.

Run `make prove-stream` to check [both versions of `sum_even`](../design/verification.md#checked-folds-over-borrowed-slices) on borrowed input of any valid length, including which row the indexed version reports on overflow.

### Check more than one repair

Use a [proof session](../tools/focus.md#try-several-edits-against-one-revision) to test several proposed bodies against the same revision. Each proposal starts fresh from the original file, and Focus can show a failing input for one attempt alongside the exact checked patch for the next.

### Prove a classifier and its caller

Run `./slop focus alert --file examples/contracts/reading.slop --prove`. The [two functions](../examples/contracts/reading.slop) use custom variants for both the input and the classification result. [Move the threshold](../tools/focus.md#prove-a-custom-variant) to see the first misclassified reading.

### Prove both outcomes of a charge

```sh
./slop focus pair_cost --file examples/contracts/charge.slop --prove
```

[The multiplication](../examples/contracts/charge.slop) returns a result. If it fails, `?` skips the call to [the addition helper](../examples/contracts/checked.slop). Focus verifies that the program returns the exact charge when it fits in `u32` and reports overflow otherwise. [Change one operator](../tools/focus.md#prove-an-overflow-policy) to see a counterexample.

### Prove a read from a slice

```sh
./slop focus first --file examples/contracts/first.slop --prove
```

[The query](../examples/contracts/first.slop) returns the first `u32`, or the failed index on empty input. Try [two edits](../tools/focus.md#prove-a-slice-read) to see both a bounds failure and an in-bounds read that returns the wrong value.

If you only need to know whether an element exists, use [the `Option` version](../examples/contracts/optional.slop). [Check its caller](../tools/focus.md#prove-a-first-element-or-a-fallback) to verify exactly when it falls back.

### Prove a generic query

```sh
./slop focus first --file examples/contracts/generic_first.slop --prove
```

The [generic example](../examples/contracts/generic_first.slop) has callers for `u16` and `u32`. Focus checks the body and its contract separately for each type. See [what happens when an edit works for only one of them](../tools/focus.md#prove-a-generic-function).

For a signed example, run `./slop focus distance --file examples/contracts/distance.slop --prove`, then [try negating the smallest `i16`](../tools/focus.md#prove-a-signed-distance).

### The scalar lab

Both [Focus proofs](../tools/focus.md#prove-an-edit) and the original [scalar lab](../design/lab.md) can check [the midpoint example](../examples/mid.slop):

```slop
fn mid(lo hi:u32)->u32
  requires lo <= hi
  ensures out == (lo+hi)/2
= lo+(hi-lo)/2
```

The contract uses mathematical integers, so `lo+hi` never overflows. The body uses `u32`, where that sum can overflow. Taking the difference first gives the rounded-down midpoint for every ordered pair of `u32` inputs.

## Try a repair

Read the midpoint contract, then try three replacement expressions:

```sh
./slop focus mid --file examples/mid.slop
./slop focus mid --file examples/mid.slop --prove --body '(lo+hi)/2'
./slop focus mid --file examples/mid.slop --prove --body 'lo'
./slop focus mid --file examples/mid.slop --prove --body 'lo+(hi-lo)/2'
```

The first candidate can overflow, and the second returns the wrong midpoint—each exits with an error and a counterexample. The last candidate proves four obligations, including the exact result. None of these commands modify the file.

Next, try [checking both sides of a call](../tools/focus.md#check-a-payment) or [pinning an edit to a revision](../tools/focus.md#preview-an-import-and-a-body). Focus proofs never emit C; if you need that, the [original lab](../design/lab.md) can also emit an isolated C kernel with assumptions about its caller.
