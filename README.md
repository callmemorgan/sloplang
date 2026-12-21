<img src="assets/icon.svg" width="64" height="64" alt="">

# Sloplang

Slop is an experimental systems programming language for people and coding agents. Its compiler can build itself, trace a function's callers and check a proposed edit without changing any files.

[Language guide](GUIDE.md) · [Examples](examples/README.md) · [Roadmap](design/roadmap.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md)

## Build and run

On Linux, you need GNU Make, a C11 compiler named `cc`, standard shell tools and either `sha256sum` or `shasum`. The native build works offline without Python. Run these commands from the repository root.

```sh
make check
./slop run examples/hello.slop
```

`make check` builds the compiler and checks the examples, the outline tool and Focus. The [hello program](examples/hello.slop) prints `Hello from Slop!`.

```slop
fn main()->Unit = print_line("Hello from Slop!")
```

These docs follow `main`. The [first release](https://github.com/callmemorgan/sloplang/releases/tag/v0.1.0) and `main` both report `slop 0.1.0`. See [what changed since the release](CHANGELOG.md#unreleased-on-main) or [read the tagged guide](https://github.com/callmemorgan/sloplang/blob/v0.1.0/GUIDE.md).

## Prove and run the same file

With [Python and Z3 installed](GUIDE.md#verify-a-program-before-you-run-it), try a program whose caller has to prove that adding one cannot overflow a byte.

```sh
./slop check --verify examples/contracts/increment.slop
./slop run --verify examples/contracts/increment.slop
```

Change the call to `add_one(255)` and the proof fails before the C compiler runs. The [proof covers the Slop source](design/verification.md#verified-builds) within a restricted part of the language. The native backend and runtime are still trusted.

## Try Focus

How many times does `ana` appear in `banana`? The [overlap example](examples/overlap.slop) finds both starting positions. Ask Focus for the counting function and its caller, then try changing what happens on each hit.

```sh
./slop focus count --file examples/overlap.slop --with-callers
./slop focus count --file examples/overlap.slop --replace 'hits+1' 'hits+2'
./slop run examples/overlap.slop
```

Focus prints `checked count` because the replacement passes the compiler's checks, even though it would count each hit twice. The program still prints `2` because Focus checked the change in memory and left the file alone.

When you can state the rule precisely, [ask Focus to prove it](tools/focus.md#prove-an-edit). With the [optional Python and Z3 setup](GUIDE.md#development-setup), try replacing a check for status codes 500 through 599 with just its lower bound.

```sh
./slop focus selected --file examples/contracts/report.slop --prove --body 'status>=500'
```

This command should fail. A status of `600` would slip through. The proof checks the original contract, including both limits, and leaves your file alone.

You can also [preview a new case and its match arms across files](tools/focus.md#add-a-reply-case), [find the view blocking a write](tools/focus.md#find-the-view-blocking-a-write) or [follow callers across files](tools/focus.md#follow-callers-across-files).

## Run tests

```sh
./slop test --jobs 4
```

The [native runner](tools/testing.md) builds and runs the programs in [the suite](examples/tests.tsv) with up to four workers. It compares output and exit status, then reports results in suite order. Try `./slop test inventory` to check just the [inventory report](examples/README.md#count-inventory). Only run trusted suites. Each test gets its own process group with no security sandbox.

## Where to go next

- **Write a program.** [Read a first function](GUIDE.md#read-a-slop-function), [look up syntax](design/card.md#native-compiler) or [find a library helper](GUIDE.md#standard-library).
- **Use the command-line tools.** Run `make check-apps` to build and test [`grep`, `fd`, `du`, `jq`, `awk`, `csv`, `diff` and `parallel`](apps/README.md). Try [counting two CSV files in parallel](apps/README.md#parallel-and-xargs).
- **Follow the roadmap.** Browse [the milestones](design/roadmap.md) from the first report through streaming UTF-8, or see [how we judge progress](design/roadmap.md#how-we-judge-progress).
- **Explore the compiler.** A [checked-in C snapshot](bootstrap/snapshot/) builds the first compiler. The [native build](bootstrap/README.md#self-hosting) then compiles Slop with itself and compares successive generations of C. A shared C runtime handles memory, I/O and worker threads. The system C compiler optimizes and links the result.
- **Explore verification.** [Separate proof jobs](GUIDE.md#verification-experiments) cover selected programs and compiler operations. General memory safety and compiler correctness remain open goals.

## Get involved

AI coding agents helped design, implement, test and document Slop. Small programs, surprising compiler errors and examples of what Focus left out are especially welcome. See [how to contribute](CONTRIBUTING.md) or [report a security issue privately](SECURITY.md).

Slop is available under the [MIT license](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md).
