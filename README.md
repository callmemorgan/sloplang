<img src="assets/icon.svg" width="64" height="64" alt="">

# Sloplang

Slop is an experimental systems programming language built for both people and coding agents. Its self-hosted compiler can trace a function's callers and check or prove a proposed edit in memory without changing your files.

[Language guide](GUIDE.md) · [Verification](docs/verification.md) · [Libraries & Wasm](docs/libraries.md) · [Examples](examples/README.md) · [CLI tools](apps/README.md) · [Roadmap](design/roadmap.md) · [Changelog](CHANGELOG.md)

## Build and run

On Linux, you'll need GNU Make, a C11 compiler named `cc`, standard shell tools, and either `sha256sum` or `shasum`. On [Apple Silicon](GUIDE.md#apple-silicon), install the Xcode Command Line Tools. The compiler bootstraps offline with no Python required.

The default verifier uses Python 3.12 or later and Z3. Run these commands from the repository root:

```sh
make check
python3 -m venv .venv
.venv/bin/python -m pip install -r lab/verification-requirements.txt
./slop check examples/contracts/increment.slop
./slop run examples/contracts/hello.slop
```

`make check` builds the compiler and runs the example, outline, and Focus checks. The last command verifies [hello.slop](examples/contracts/hello.slop) — including its trailing newline — and prints `Hello from Slop!`.

**Verification is on by default.** The [proof rules](design/verification.md#what-focus-proves-today) only cover part of the language today. When a program goes outside them, pass `--partial` to [prove the functions it can](docs/verification.md#speed-up-one-part-of-a-program), or `--no-verify` to skip proofs while keeping the compiler's type, ownership, and effect checks.

> These docs follow `main`. The latest release is [v0.5.2](https://github.com/callmemorgan/sloplang/releases/tag/v0.5.2) (`slop 0.5.2`). See [what changed](CHANGELOG.md) or read the [tagged guide](https://github.com/callmemorgan/sloplang/blob/v0.5.2/GUIDE.md).

To use Slop outside this checkout, [install it](docs/development.md#install-slop-outside-a-checkout) with `make install PREFIX="$HOME/.local"` or [build release archives](docs/development.md#build-release-archives) with `make dist`. If you're upgrading from v0.4.0, [run `slop migrate`](UPGRADE.md) to find code to review.

## Prove and run the same file

Contracts live right next to the code. In [increment.slop](examples/contracts/increment.slop), callers must keep `n < 255`, and Slop proves the result fits in a byte for every allowed input:

```slop
fn add_one(n:u8)->u8 !{}
  requires n < 255
  ensures out == n+1
= n+1
```

Change the call to `add_one(255)`, and verification fails before the C compiler even runs.

- **Try without Z3:** `./slop run examples/contracts/increment.slop --no-z3` builds and checks a proof in memory using only the native compiler and Python's standard library.
- **Check the contract suite without Z3:** `make check-no-z3` proves all 43 contract programs and runs all 51 test cases with third-party Python packages disabled.
- **Replay saved proofs:** `make check-certificate` creates fresh proofs for the status filter, binary search, and the [TypeScript UTF-8 reader](apps/ts/README.md#what-the-reader-proves), then replays every saved `.proof` file in the repository.
- **Try the [native Slop verifier](docs/verification.md#replay-saved-proofs-with-the-native-slop-kernel).** `make build/slop-verify && ./slop check examples/contracts/increment.slop --proof examples/contracts/increment.proof` rebuilds the questions and checks the certificate without Python or Z3. `./slop verify build/bytes.wasm` checks certified WebAssembly libraries without Python, Z3, or Zig. `make check-native-kernel` runs `tools/replay_proofs.py --strict-native-encode` across the saved proofs (51 on 64-bit, or all 52 proofs and 2,079 questions with `build/slopc32`) with no Python fallback.
- **Ship verified libraries.** Build [native shared libraries or WebAssembly modules](docs/libraries.md) whose exported functions are checked against their contracts and source for every allowed input. Add `--certified` to a Wasm library so anyone can check it offline without Python, Z3, or Zig using `./slop verify`, or [combine certified libraries](examples/contracts/README.md#combine-two-certified-libraries).
- **Inspect contract strength:** Use `--outcomes` to [see what a contract leaves open](docs/verification.md#see-what-a-contract-leaves-open), `--baseline` to [catch weaker promises](docs/verification.md#keep-the-promises-of-an-older-version), or `--expect` to [hold a program to your own contracts](docs/verification.md#check-a-program-against-your-own-promises).

See the [verification guide](docs/verification.md) for how proofs work and the [worked contract examples](examples/contracts/README.md) for loops, slices, recursion, flags, output, parallelism, and linked-code checks.

## Try Focus

How many times does `ana` appear in `banana`? In [overlap.slop](examples/overlap.slop), inspect `count` and its caller, then try a buggy edit in memory:

```sh
./slop focus count --file examples/overlap.slop --with-callers
./slop focus count --file examples/overlap.slop --replace 'hits+1' 'hits+2'
./slop run --no-verify examples/overlap.slop
```

Focus accepts the replacement because it still type-checks, even though it double-counts every hit. The program still prints `2` because Focus never edits your files.

When you have a contract, [ask Focus to prove the edit](tools/focus.md#prove-an-edit). Replacing a `500..599` status check with `status>=500` fails immediately because `600` slips through:

```sh
./slop focus selected --file examples/contracts/report.slop --prove --body 'status>=500'
```

Add `--no-z3` to [check supported edits without Z3](tools/focus.md#prove-edits-without-z3). See [tools/focus.md](tools/focus.md) for cross-file callers, adding union cases, and diagnosing borrow errors.

## Run tests

```sh
./slop test --suite examples/contracts/tests.tsv --root examples/contracts
./slop test --no-verify --jobs 4
```

The first command builds and runs the [verified contract suite](examples/contracts/tests.tsv). The second runs the [full example suite](examples/tests.tsv) in parallel using the [native test runner](tools/testing.md). Pass a test name to run just one, like `./slop test --no-verify inventory`. Only run trusted suites: each test gets its own process group with no security sandbox.

## Where to go next

| Goal | Start here |
| --- | --- |
| Install, package or upgrade Slop | [`make install`](docs/development.md#install-slop-outside-a-checkout) · [`make dist`](docs/development.md#build-release-archives) · [Upgrade guide](UPGRADE.md) · [`slop migrate`](docs/development.md#upgrade-a-slop-project) |
| Learn the language and stdlib | [Language guide](GUIDE.md) · [Syntax card](design/card.md#native-compiler) · [Agent one-pager](design/short-guide.md) (`./slop guide`) |
| Import code from another project | [Local packages and `slop.packages` locks](docs/packages.md) |
| Manage ownership | [Borrow or move a tagged union’s payload](design/card.md#tagged-unions-and-records) · [Finish, cancel or transfer a staged file](UPGRADE.md#give-each-staged-file-one-owner) |
| Write and replay proofs | [Verification guide](docs/verification.md) · [Worked contract examples](examples/contracts/README.md) · [Proof kernel](design/proof-kernel.md) · [`build/slop-verify`](docs/verification.md#replay-saved-proofs-with-the-native-slop-kernel) |
| Build native or Wasm libraries | [Libraries & WebAssembly](docs/libraries.md) |
| Fuzz, fake files, simulate crashes & Raft | [Testing & simulation](docs/simulation.md) · [Test runner](tools/testing.md) |
| Use the CLI tools | [`grep`, `fd`, `du`, `jq`, `awk`, `csv`, `diff`, `parallel`, `xargs`](apps/README.md) (`make check-apps`) · [TypeScript front end](apps/ts/README.md) |
| Use editor & agent tools | [Focus](tools/focus.md) · [Formatter](tools/fmt.md) · [Refs](tools/refs.md) · [Rename](tools/rename.md) · [Holes](tools/holes.md) · [Coverage](tools/cover.md) · [Receipts](tools/receipt.md) · [Changes](tools/changes.md) · [LSP](tools/lsp.md) · [MCP](tools/mcp.md) |
| Explore internals & design | [Compiler bootstrap](bootstrap/README.md) · [Verification design](design/verification.md) · [Development setup](docs/development.md) · [Roadmap](design/roadmap.md) |

## Get involved

AI coding agents helped design, implement, test, and document Slop. Small programs, surprising compiler errors, and cases where Focus fell short are especially welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) to send a change, or [SECURITY.md](SECURITY.md) to report a security issue privately.

Slop is released under the [MIT license](LICENSE). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
