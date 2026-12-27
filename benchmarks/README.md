# Slop and Python token counts

For the separate comparison of five command-line tools, see [Blood coverage and speed](blood/README.md). [Slop and Bend](bend/README.md) compares proofs, speed and blind trials with another language that proves programs, and [Lessons from Bend](../design/bend-lessons.md) says what we'd take from it. For compiler edit latency and reuse, see [native rechecks](../bootstrap/README.md#compiler-edit-sessions).

The [independent Python compiler](python/slopc.py) is frozen at `f9d9ee0` for the shared subset. The native compiler has since added `Vec[T]` and moved its [compiler tables](../compiler/host_state.slop) into Slop. [The convergence test](test_baseline.py) uses Python to compile the compatible sources, then checks that this intermediate Slop compiler emits the same C for the full source as the native build. Whole-source counts exclude the [generated C snapshot](../bootstrap/snapshot/) and the historical v4 bridge.

## What to run

- For your checkout, follow [How to reproduce](#how-to-reproduce). `make benchmark` measures the source you have. `python3 -m benchmarks.tokens --against REV` compares it with a commit in your local Git history.
- For a historical measurement, use the revision named in that section. [Saved repair prompts](#native-focus) include exact source text, so even an unrelated change to the compiler can invalidate a replay.
- We measure [whole files](#compilers-and-runtime), [syntax changes](#what-the-language-changes-saved) and [editing costs](#editing) separately. Prompt size tells us how much text a model sees. To check whether a fix works, use [behavioral tests](#repair-scoring-and-behavioral-checks).

## From M6 to M33

These measurements use the same checkout on Linux. The starting revision is `2d025da`. Use `.venv/bin/python -m benchmarks.tokens --against 2d025da` for [whole files](tokens.py), `.venv/bin/python -m benchmarks.matching` for [equivalent Slop programs](matching.py) and `.venv/bin/python -m benchmarks.guided` for [scripted edits](#complete-proof-repairs).

| Whole source | M6, o200k | M33, o200k | M6, cl100k | M33, cl100k |
| --- | ---: | ---: | ---: | ---: |
| Slop compiler | 100,886 | 115,076 | 100,454 | 114,585 |
| Native C support | 65,247 | 73,373 | 64,996 | 73,133 |

**Language only.** The [adjustment example](../examples/adjust.slop) uses 155 tokens with a helper, 145 with a local match and 138 with an inline match on both encodings. A constant fallback also works with `unwrap_or` in 133 tokens. When the fallback prints a message, the inline match takes 147 tokens and prints only for a missing value. All counts cover the complete example in each version.

**Editing cost.** Running the three scripted repairs at M33 took 3,026 tokens with separate commands, 2,326 in Focus sessions with detailed replies and 1,637 in Focus sessions with short replies on `o200k_base`. On `cl100k_base`, the counts were 3,065, 2,342 and 1,642. Paths and revisions can change the exact totals. These runs measure the cost of a fixed exchange. The [blind trials](trials/README.md) measure what models do on unseen tasks.

## Blind trials of models that write Slop

In the [blind trials](trials/README.md), four Claude models wrote new programs and verified functions in Slop from a short card. Within five attempts they solved fewer verified functions in Slop than in Verus and Dafny. They got fewer programs right at the first attempt than in Rust, Go and Python, and in all but one case they used more output tokens.

## Small kernels in four languages

The [kernel suite](kernels/README.md) compares twenty small programs in Slop, Rust, C++ and Go. All four versions of a program use the same algorithm and must give the same answers. The page keeps whole-source counts, language-only counts, editing costs and blind trials with two models separate. The trials come in an easy and a harder set, and a third set tries out a shorter reference card for Slop. In two more sets, agents change [small projects](kernels/README.md#whole-projects) in all four languages and [two large Slop programs](kernels/README.md#large-slop-programs), with and without Slop's own tools. One more set makes [Focus the normal way to read](kernels/README.md#reading-with-focus). Another lets agents [run tests](kernels/README.md#tests-and-tools-next-to-plain-reading), with and without more of Slop's tools. Another repeats the reading trials with a [Focus that doesn't repeat itself](kernels/README.md#reading-with-the-new-focus). The last one shows whether agents [use `slop mcp`](kernels/README.md#slop-mcp-by-choice) when they don't have to. It also compares instruction counts, code size and allocator calls against Rust and C++ builds with the same runtime checks. A separate table shows how much work it takes to [check and build](kernels/README.md#checking-and-building) the programs. Another shows [how big the finished programs are, what startup costs and how much memory they need](kernels/README.md#binary-size-startup-and-memory).

## Command-line tools next to other programs

The [tool comparison](apps/README.md) counts what nine Slop tools and programs like `rg`, `fd`, `jq` and `gawk` need for the same 127 commands. It keeps the commands the tools were tuned on separate from new ones. Separate tables show size, startup cost, and what it takes to check and build each tool.

## Copying binary files

Run `.venv/bin/python -m benchmarks.copy_file` on Linux, then repeat with `CC=clang`. The [runner](copy_file.py) builds the [copy example](../examples/copy_file.slop) at `-O2` and runs it under a 16 MiB address-space limit. It compares every output with the original file byte for byte. Each 64 KiB block includes its position.

| Input | GCC 16.2.1 peak RSS | Clang 23.1.7 peak RSS |
| --- | ---: | ---: |
| 1 MiB | 2,100 KiB | 2,108 KiB |
| 16 MiB | 2,112 KiB | 2,096 KiB |
| 128 MiB | 2,112 KiB | 2,104 KiB |

These are the highest process resident set sizes across three fresh runs per size and compiler on Linux x86-64. All 18 outputs matched. The address-space limit and RSS measure different things. The [loop](../std/fs.slop) bounds the amount of live input by releasing each chunk before the next read. A staging file still needs room on disk for the whole copy.

## Sharing batches with workers

The [worker comparison](workers/README.md) runs a direct loop, a reusable vector, long-lived Slop workers and fresh commands. It checks ordered sums and reports how batch size changes throughput and queue storage.

## Keeping old versions

The [history benchmark](history/README.md) compares copying, sharing pages and replaying edits on the same data. It checks every row in a separate run and reports peak memory, memory after release and timings for each step.

## One-pass report

The [pipeline benchmark](iteration/README.md) compares the Slop report with handwritten loops in Slop, C++ and Rust. Its [token measurements](iteration/README.md#three-token-measurements) separate the compiler's size, the three pipe expressions and the cost of six editing requests.

The [scoped callback comparison](iteration/README.md#capturing-a-threshold) derives a captured cutoff from each batch and checks the first overflow against a loop. A separate control counts the cost of repeating the same callback.

[The arithmetic comparison](iteration/README.md#choosing-an-overflow-policy) counts two complete programs with either manual overflow checks or fallible addition. One preserves the original row index.

[The stream comparison](iteration/README.md#filtering-without-an-intermediate-vector) times three ways to report an overflow in the same loop. A separate control compares token counts for a filter, a direct call and an option selector.

[Borrowing overlapping windows](iteration/README.md#borrowing-overlapping-windows) compares slices and explicit copies of the same ranges. It checks their sums and vector lifetimes before reporting times.

## Complete proof repairs

[The runner](guided.py) tries the same edits with separate commands and with a [proof session](../tools/focus.md#try-several-edits-against-one-revision). It uses a fixed prompt, one rejected proposal and one successful proposal for each of three refactors. All three start from working programs.

- [Report](../examples/contracts/report.slop) drops a boundary check, then imports a helper and uses it to select only statuses from 500 through 599.
- [First](../examples/contracts/first.slop) reads index zero unconditionally, then inlines the lookup with a check for empty input.
- [Charge](../examples/contracts/charge.slop) saturates the product, then inlines the addition and propagates overflow.

For each case, the runner counts the prompt, commands or request lines, opening view, both proposals, diagnostic and successful proof reply. Each message counts separately, including its final newline. Both session modes reuse one revision and send JSON without extra spaces. The detailed session preserves every field in the standalone proof and diagnostic. The shorter reply summarizes successful functions and keeps all warnings, effects and edits.

| Editing tokens on `o200k_base` | Separate commands | Session with `--details` | Short session |
| --- | ---: | ---: | ---: |
| Report | 1,030 | 783 | 491 |
| First | 980 | 751 | 547 |
| Charge | 1,034 | 804 | 603 |
| **Total** | **3,044** | **2,338** | **1,641** |

At M20, detailed sessions saved 23.2% on `o200k_base` and 23.6% on `cl100k_base`. Short sessions saved 46.1% and 46.5%. Across [all eight encodings](encodings.py), the ranges were 12.5–25.8% and 38.0–48.7%. Absolute file paths and revisions affect the exact counts.

Every run compares the opening view, error and successful patch across modes. The runner applies the edits in a temporary directory and repeats the proof from disk. This independent check, process setup, model reasoning and chat transport are outside the count. The proposals are scripted. How often models would find the repair is still open.

```sh
.venv/bin/python -m benchmarks.guided
.venv/bin/python -m benchmarks.guided --case report --transcript
.venv/bin/python -m benchmarks.guided --extended --unigram --json
```

The last command uses the [optional tokenizers](#how-to-reproduce) and includes costs per phase. Keep these editing costs separate from compiler size and source spelling.

## Native Focus

These measurements come from [`08c2c91`](https://github.com/callmemorgan/sloplang/commit/08c2c911437ac7259ee0b9b93616a5ce0f799fbd), when Focus first ran inside Slop.

**Compiler size.** Moving [Focus](../tools/focus.md) into the compiler and adding more typed IDs grew the compiler source from 65,614 to 82,655 tokens on `o200k_base` since [`10ca631`](https://github.com/callmemorgan/sloplang/commit/10ca6311f9a7b249204a98690086dc2895c81cf2). The nine new Focus and revision files account for 15,211 of the 17,041 additional tokens. The earlier total excluded the separate Python editor. Shared runtime counts stayed the same. At that revision the [compiler core](../bootstrap/README.md#measuring-the-compiler-core) had 7,078 Slop lines and 155 compiler-specific C lines. The shared runtime is counted separately.

**Syntax only.** Expanding braced guards, grouped match arms and direct comparisons against known constructors in the same compiler source raised the count from 82,613 to 85,944 tokens. This check counts the joined source as one input. The per-file total above can differ.

**Editing costs.** Across 595 independent requests returning the original function body unchanged, `o200k_base` counted 1,307,544 tokens for whole-file input plus replies, 305,207 with Focus and 222,264 with compact Focus. Across six BPE and two Unigram tokenizers, compact mode used 24.1–29.6% fewer tokens than regular Focus and 82.7–83.4% fewer than the whole-file baseline. This control leaves out prompt instructions, diagnostics, retries and model calls. It cannot tell us which fixes work.

**Verification.** `make check-focus` compared five views across 595 compiler functions and 52 functions in the five app entry files. All 3,235 views matched Python Focus byte for byte. For each function, one valid edit and one invalid edit agreed with clean compiler runs on C output or the original diagnostic fields. A separate [incremental session check](../bootstrap/README.md#compiler-edit-sessions) matched fresh builds across the same 647 edits and reused 594 of 595 functions on each compiler edit. Matching C output confirms consistency while leaving compiler correctness unproved.

**Saved repairs.** To replay the six broken compilers from the [pilot](#shorter-syntax-and-compact-focus), run these commands in a checkout of `08c2c91` with the [development dependencies](../docs/development.md#development-setup) active.

```sh
make check
python3 -m benchmarks.repair_pilot --native-focus
```

The tool checks each view against the saved prompt and replays each replacement against the native revision. If it reports that the prompt changed, check your source revision. All 12 contexts matched, and both versions of Focus generated identical C for each repair. Add `--behavior` only for trusted answers because it runs edited code without a sandbox. We reproduced all six original defects. Both distinct repaired builds passed all 15 behavior checks, including two answers that differed from the reference on overlapping mutable fields.

For the other measurements, [install the optional tokenizers](#how-to-reproduce) and run these commands at `08c2c91` with `10ca631` in your local history.

```sh
make check-focus
python3 -m benchmarks.tokens --against 10ca631 --extended --unigram
python3 -m benchmarks.features --compiler-syntax --check --extended --unigram
python3 -m benchmarks.edits --check --extended --unigram
```

## Shorter syntax and compact Focus

**Six bugs, twelve first attempts.** An independent author chose six compiler bugs without seeing token counts. We checked that each broken compiler built and failed its own tests. Twelve fresh Codex agents each saw one repair prompt and returned a single text replacement. Each bug got one attempt with full Focus and one with compact Focus. Only three prompts changed size.

All twelve repairs passed the same 15 behavior checks. Ten reproduced the original C exactly. The other two fixed the same field overlap bug with equivalent behavior on the tested inputs. Counting just the actual task prompts and replies, the total fell from 3,860 to 2,971 tokens on `o200k_base`, a **23% reduction**. Savings ranged from 20.6% to 26.7% across eight tokenizers. This small pilot leaves out agent setup, tools, reasoning, transport and billing. It cannot predict general model accuracy.

At [`10ca631`](https://github.com/callmemorgan/sloplang/commit/10ca6311f9a7b249204a98690086dc2895c81cf2), the [pilot replay](repair_pilot.py) reconstructs each prompt and checks its hash before applying the [saved answer](repair_pilot.json). Run it from the same source revision. No model calls are needed. With `--behavior`, the replay also rebuilds all six faulty compilers, checks each one against its recorded failures and other tests, and verifies each distinct repaired compiler once. Only use this flag on trusted inputs, since it builds and runs native code locally without a security sandbox.

```sh
python3 -m benchmarks.repair_pilot --behavior --extended --unigram
```

**Source size, language features and editing costs are separate comparisons.** The following counts use `o200k_base`. The final column shows the reduction across six BPE tokenizers and two Unigram controls.

| Measure | Before | After | Reduction |
| --- | ---: | ---: | ---: |
| Whole Slop compiler, [`a5b7ab2`](https://github.com/callmemorgan/sloplang/commit/a5b7ab2d397eb6dfd39bdf402ac180b00188bddf) to [`10ca631`](https://github.com/callmemorgan/sloplang/commit/10ca6311f9a7b249204a98690086dc2895c81cf2) | 67,908 | 65,614 | 3.4–4.5% |
| All five apps, same revisions | 166,376 | 160,311 | 2.8–4.1% |
| Braced guards, six standalone programs | 1,369 | 1,323 | 2.6–3.9% |
| Three syntax changes, one compiler unit | 68,291 | 65,580 | 4.0–5.2% |
| Full to compact Focus, 496 compiler functions | 245,576 | 169,784 | 27.6–33.5% |
| Full to compact Focus, 52 app entry functions | 37,612 | 36,521 | 2.6–3.3% |

- **Whole source.** We count each Slop file separately, as written. The totals include refactoring, such as grouping built-in signatures with their effects. App counts cover every `.slop` file under `apps/` once. Neither row includes the standard library, generated code or native C. The separate native support count went from 50,142 to 50,201 tokens. The frozen Python compiler remains shorter at 24,145 tokens and supports an earlier subset.
- **Syntax.** Another author wrote the [six original programs](workloads/guards/) before seeing the proposed changes. We changed only guard delimiters and checked 70 inputs each way. Separately, the [bootstrap adapter](../bootstrap/legacy/lower.slop) expands braced guards, grouped arms and direct comparisons against known constructors in the same compiler source. Both versions built compilers that emitted identical C for the live source. This comparison counts the combined unit as one input, so its totals differ slightly from the sum of individual files.
- **Editing.** Each request starts cold and returns the original body unchanged. Only the input context changes. `--compact` abbreviates eligible large types, marks omissions and preserves the function, direct signatures and full compiler checks. The compiler uses a few large unions heavily. The app entry points see a much smaller benefit. These rows exclude instructions, model calls and retries.

After [installing the optional tokenizers](#how-to-reproduce), run the following commands. Use `--json` for the detailed counts.

```sh
python3 -m benchmarks.tokens --against a5b7ab2 --extended --unigram
python3 -m benchmarks.features --guards --check --extended --unigram
python3 -m benchmarks.features --compiler-syntax --check --extended --unigram
python3 -m benchmarks.edits --check --extended --unigram
python3 -m benchmarks.edits --files apps/*.slop --root . --check --extended --unigram
```

## After the compiler adopted typed syntax and types

**At `a5b7ab2`, whole-source size still favored Python.** In the closer comparison at `f9d9ee0`, Slop used 1.55–1.65 times as many source tokens as Python across six BPE encodings. Python has stayed frozen since then. The live Slop compiler also handles owned fields, integer widths, local annotations and recursion guards.

| Source · `o200k_base` | `f9d9ee0` | `5ceb5c2` | Typed compiler |
| --- | ---: | ---: | ---: |
| Slop compiler | 37,537 | 54,426 | 67,908 |
| Frozen Python compiler | 24,145 | 24,145 | 24,145 |
| Handwritten native C support | 63,077 | 48,532 | 50,142 |
| [Built-in Slop library](../std/core.slop) | — | — | 677 |

The portable library replaces seven routines previously counted in C. Count its Slop source once and exclude the generated header. The native support row includes shared runtime headers and program services. Its size does not tell us how much code any one executable uses.

**Language-only comparisons.** On `o200k_base`, using `for` and `self` together took [eight loop-heavy programs](features.py) from 982 to 880 tokens. [Generics](generics.py) took a four-type helper from 302 to 164. These controls isolate specific features.

**Editing costs.** [Focus](../tools/focus.py) saved 77.4–78.6% across six tokenizers when each of 488 compiler functions returned its original body unchanged. On `o200k_base`, the combined input and output totaled 248,665 focused tokens and 1,103,755 whole-file tokens. These measurements exclude prompts, model calls, reasoning and retries. A separate [edit check](../tools/recheck.py) compared inert changes to each of the 488 compiler functions and 52 app entry functions against clean builds. Every generated C file matched. Each compiler edit rechecked one function and reused 487. These are tooling controls. Source lengths alone cannot tell us how well a model performs.

After [installing the optional tokenizers](#how-to-reproduce), run these commands from the repository root.

```sh
python3 -m benchmarks.tokens --extended --against f9d9ee0
python3 -m benchmarks.tokens --extended --against 5ceb5c2
python3 -m benchmarks.edits --extended --check
python3 -m tools.recheck --benchmark
```

## At the 95% compiler milestone

- **Whole source.** Since `35d22dd`, the Slop compiler grew from 39,704 to 54,426 tokens on `o200k_base`, while native C support including the shared runtime dropped from 64,383 to 48,532. Combined source fell from 104,087 to 102,958 tokens and shrank on five of six BPE encodings. StarCoder went up 9 tokens to 123,278. The counts exclude generated C, the archived host and tests.
- **Editing costs.** Across 406 unchanged body replacements on `o200k_base`, Focus used 132,135 tokens compared with 834,741 for whole-file edits. It saved 84.2–84.4% across six encodings. This measurement leaves out model calls, reasoning, prompt instructions and retries.
- **Language-only comparison.** The [eight programs](features.py) went from 982 to 880 tokens on `o200k_base` with `for` and `self`. The new compiler-specific syntax is outside that test.

After [installing the optional tokenizers](#how-to-reproduce), run these commands from the repository root.

```sh
python3 -m benchmarks.tokens --extended --against 35d22dd
python3 -m benchmarks.edits --extended --check
python3 -m benchmarks.features --extended --check
```

## Reusing a generic helper

Run `python3 -m benchmarks.generics --check --extended --json` to compare [one generic optional-value type and helper](generics.py) against separate concrete definitions for one through four payloads (`usize`, `Bytes`, `u8` and `Bool`). Omit `--extended` to use the two default tokenizers. We count complete programs, definitions included, with matching formatting and call logic. Each extra concrete definition gets a one-letter suffix to keep names unique. Both compilers build all eight variants and check four inputs on every one.

| Types in use | Separate definitions | Generic definition |
| --- | ---: | ---: |
| `usize` | 74 | 77 |
| Add `Bytes` | 144 | 101 |
| Add `u8` | 220 | 129 |
| Add `Bool` | 302 | 164 |

These are source tokens on `o200k_base`. Across six BPE tokenizers, generics cost 3–7 extra tokens with one type. By two types, the generic version is shorter in all six. With four types, savings range from 42.9% to 45.7%. At the original generics checkpoint, all 16 stripped executables measured 14,536 bytes with `cc -O2 -s` on one Linux x86-64 setup. On the typed build, all eight Slop-built variants measured 14,544 bytes on this machine. The Python-built variants measured 14,544 bytes for one through three types and 18,640 bytes for four. Equal file sizes for these tiny programs do not imply identical machine code, zero cost for all generics or a speedup.

## With generics in the compiler

- **Whole source.** On `o200k_base`, the Slop compiler grew from 31,127 tokens at `cac732a` to 37,537. The Python comparison grew from 19,095 to 24,145, and native C support grew from 59,784 to 63,077. Run `python3 -m benchmarks.tokens --against cac732a` to repeat the comparison.
- **Editing with Focus.** Across 235 compiler functions, sending the file and returning the original body cost 559,138 tokens on `o200k_base`. Sending a focused context and returning the same body cost 88,295. Savings ranged from 84.1% to 84.3% across six encodings. This control leaves out prompt instructions, reasoning, retries and transport.

## With the command-line runtime at `cac732a`

We measure tokens across six BPE tokenizers. Smaller counts are better. Whole-source sizes, editing costs and language-only syntax savings are separate measures.

- **Source size.** On `o200k_base` the Slop compiler grew from 11,037 tokens at `aee24da` to 31,127 with the new features. The Python comparison is 19,095 tokens and shared native C took 59,784. These counts exclude the apps written in Slop. The [source counter](tokens.py) includes all native headers and the compiler driver.
- **Editing cost.** Across 205 unchanged compiler function bodies, Focus reduced combined input and output from 458,977 to 72,556 tokens on `o200k_base`. Savings ranged from 84.1% to 84.3% across six tokenizers.
- **Language syntax.** On eight programs, `for` and `self` saved 8.1–10.4% across the six tokenizers.

These figures exclude prompts, reasoning and retries. Neither compiler is verified. Run `make benchmark` to measure your checkout.

## Dropping proved overflow checks

`python3 -m benchmarks.proven_arithmetic --cc gcc --cc clang` times [four verified functions](proven_arithmetic.slop) with and without `--keep-checks`. Both builds use the same proof, and the [runner](proven_arithmetic.py) checks that their answers match. It stays on one core, hides the arguments from the optimizer and tries each build at eight code addresses. Times are medians across those addresses, per call at `-O2 -ftree-vectorize -fstack-clash-protection`, as in `slop build`, on 64 KiB of data in memory.

| Function | GCC 16.2.1, kept | Removed | Clang 23.1.7, kept | Removed |
| --- | ---: | ---: | ---: | ---: |
| Sum of `u8` | 11.9 µs | 4.3 µs | 11.9 µs | 5.9 µs |
| Sum of `i16` as `i64` | 152.3 µs | 11.9 µs | 40.2 µs | 7.9 µs |
| Binary search | 32.0 ns | 31.2 ns | 30.9 ns | 29.0 ns |
| Branch-free search | 11.3 ns | 11.3 ns | 30.8 ns | 29.4 ns |

The sums speed up because the C compiler can now use SIMD. The searches barely change. These loops don't predict whole-program speed.

We measured these times before Slop had [versions for AVX2](../design/verification.md#versions-for-newer-processors) and before programs could [read the processor's overflow flag](../bootstrap/README.md#runtime-checks). With AVX2, the `u8` sum runs half as many instructions with GCC and 3.5 times fewer with Clang. The `i16` sum runs 6 times fewer with Clang. GCC doesn't use SIMD for that one, with or without AVX2. With the overflow flag, the checked `i16` sum takes as long as the checked `u8` sum. That's about 12 times faster than before with GCC and 3 times faster with Clang. GCC's version no longer gains anything when the checks are gone.

An earlier version of this table showed binary search about 10% slower with GCC once the checks were gone. That was an accident of where the code landed in memory. Moving the same instructions to other addresses gave anything from 2% faster to 9% slower than the checked build.

### What limits a binary search

On random keys, an ordinary binary search spends most of its time recovering from wrong branch guesses. In this test the CPU guesses wrong about four times per search. When every key is the same, it guesses right and a search takes 8.2 ns instead of 31.2.

`halving_bound` meets the same contract as [`lower_bound`](../examples/contracts/lower_bound.slop), but its number of steps depends only on the length. GCC compiles its choice without a branch, so there is nothing to guess. Whether that helps depends on how you search:

| GCC, time per search | `lower_bound` | `halving_bound` |
| --- | ---: | ---: |
| 64 KiB, random keys known up front | 31.2 ns | 11.3 ns |
| 64 KiB, each key waits for the last answer | 30.9 ns | 24.8 ns |
| 64 KiB, same key every time | 8.2 ns | 9.8 ns |
| 16 MiB, random keys known up front | 59.4 ns | 62.6 ns |
| 16 MiB, each key waits for the last answer | 62.7 ns | 111.3 ns |

`halving_bound` gains the most when the CPU can overlap separate searches. It loses when the branch is easy to guess. It also loses on large data, where a guess lets the CPU start its next read early. Clang turns the choice back into a branch, so with Clang both functions take 29 to 31 ns on random keys in 64 KiB.

The runner also times a build without index and loop measure checks. Slop never ships that build. With GCC, those checks take about 19% of the branch-free search time when the keys are known up front. They cost nothing we can measure when each search waits for the last.

## Dropping checks in part of a program

`python3 -m benchmarks.compare_files --cc gcc --cc clang` builds [a program that compares two files](../examples/compare_files.slop) with and without `--keep-checks`. Only [the library that counts](../examples/contracts/differences.slop) is proved. The [runner](compare_files.py) also swaps in [a simpler library](one_counter.slop) with one `usize` counter, [the same library without its contract](no_contract.slop) and [one that requires inputs of the same length](equal_lengths.slop). It checks every answer. The build that keeps the checks even runs them on [counters that can't overflow](../design/verification.md#counters-in-for-loops), which no other build does. Another build leaves out [the versions for AVX2](../design/verification.md#versions-for-newer-processors), as if the processor were older. It needs Linux and permission to read the processor's counters.

The table shows how many instructions (in millions) the program runs on two 16 MiB files. Nearly equal files differ in 1,024 bytes. Different files hold unrelated random bytes. The counts leave out work done by the kernel and barely change between runs, even on a busy computer.

| Library | Files | GCC 16.2.1, kept | Removed | With AVX2 | Clang 23.1.7, kept | Removed | With AVX2 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A `u8` per block | Nearly equal | 105.1 | 13.7 | 10.7 | 105.1 | 11.1 | 7.5 |
| A `u8` per block | Different | 155.2 | 13.7 | 10.7 | 171.9 | 11.1 | 7.5 |
| Equal lengths | Nearly equal | 105.1 | 14.3 | 12.3 | 105.2 | 11.1 | 7.5 |
| Equal lengths | Different | 155.2 | 14.3 | 12.3 | 172.0 | 11.1 | 7.5 |
| One `usize` | Nearly equal | 102.7 | 60.8 | 22.0 | 102.7 | 106.9 | 34.6 |
| One `usize` | Different | 152.9 | 60.8 | 22.0 | 169.6 | 106.9 | 34.6 |
| One `usize`, no contract | Nearly equal | 102.7 | 60.8 | 22.0 | 102.8 | 106.9 | 34.6 |
| One `usize`, no contract | Different | 152.9 | 60.8 | 22.0 | 169.6 | 106.9 | 34.6 |

With a check after each addition, both compilers handle one byte at a time. Without it, they can use SIMD. The size of the counter then decides how much that helps. A 128-bit register holds 16 `u8` counters but only two `usize` counters. With the simple library, GCC still gains, but Clang compares just four bytes at a time. Its build without the checks is about 10% slower on nearly equal files and no faster on different ones. AVX2 helps this library the most. Compared to the build without it, the program takes about 1.5 times fewer cycles with GCC and 2.5 times fewer with Clang. The library is just as fast without its contract, because the compiler can tell that the counter never overflows. With `--no-verify` instead of `--partial`, it runs as many instructions as the build without AVX2.

The example avoids that by using a `u8` counter for each 192-byte block. A block could hold up to 255 bytes, but 192 is a multiple of 64, so the SIMD loop handles every byte of a full block. Without the checks, the program takes 3 to 5 times fewer cycles, depending on how busy the computer is. Once the files are in memory, the whole command runs about 1.5 to 2 times as fast. With Clang on different files, it can take 5 to 10 times fewer cycles. AVX2 saves some instructions here but no cycles, because the program mostly waits for memory on files this large. The exact gain depends on where the loop with checks lands in memory, how much cache the core has and what else runs on it.

The library with equal lengths also uses a `u8` per block. Nothing proves that the two files have the same length, so the program tests that when the call starts and again for each block. That adds 0.6 million instructions with GCC, or 1.6 million with AVX2. With Clang, it adds none.

With checks enabled, the simple library is usually faster than the example. Even against that version, the finished example runs about 1.5 times as fast.

Two other details matter with GCC:

- The loops read two slices of the same length, so they need no index checks. Otherwise, a loop that reads `a[i]` and `b[i]` keeps those checks and GCC gains almost nothing from dropping the overflow checks. A tested `requires a.len==b.len` also removes the index checks.
- At `-O2`, GCC 14 and older rarely use SIMD, so the launcher also passes `-ftree-vectorize`. With it, all eight versions from GCC 9 to 16 run the example with 7 to 12 times fewer instructions. Without it, GCC 9 to 14 gain little or nothing. The flag also affects programs without proofs. One that finds the largest byte in its input takes 11 to 14 times fewer cycles with GCC 9 to 14 and GCC 16. With GCC 11, an `sjq` built this way takes about 15% more cycles to sort or group a large JSON file.

## Earlier measurements

The tables and edit counts below record the `7c5a798` snapshot before tagged unions.

Between `fff9174` and `7c5a798`, Slop's full compiler source shrank by **28.2–28.9%** across six encodings. Refactoring, layout, type spelling, `self` and `for` all played a part. The Python comparison grew to support both new features too.

## What the language changes saved

Two agents wrote [eight programs](workloads/) in the old syntax without seeing token counts. The [comparison](features.py) keeps their style and changes only the relevant code to test `self` alone, `for` alone and both together. Both compilers build each variant and we check the output. On `o200k_base`, the original 982 tokens drop to 969 with `self`, 893 with `for` and 880 with both.

| Encoding | Slop at `fff9174` | Slop at `7c5a798` | Python at `7c5a798` | Eight originals | With both features |
| --- | ---: | ---: | ---: | ---: | ---: |
| o200k_base | 12,638 | 9,028 | 5,447 | 982 | 880 |
| cl100k_base | 12,569 | 9,026 | 5,422 | 984 | 882 |
| Mistral-7B-v0.1 | 16,311 | 11,602 | 6,913 | 1,231 | 1,119 |
| Qwen2.5-Coder-7B | 12,612 | 9,060 | 5,440 | 1,028 | 926 |
| deepseek-coder-1.3b-base | 16,343 | 11,723 | 6,913 | 1,204 | 1,106 |
| starcoder2-3b | 14,747 | 10,560 | 5,980 | 1,130 | 1,028 |

Together the two features save **8.1–10.4%** on these programs. Five have a loop that can use `for`. This sample is small and loop-heavy, and all six tokenizers use byte-pair encoding. The results measure source size and cannot tell us how well a model understands Slop.

## How to reproduce

Run `make benchmark` with the [lab dependencies](../lab/requirements.txt), GNU Make and `cc` to run the tests and standard measurements. For [per-file details](tokens.py), run `python3 -m benchmarks.tokens --against fff9174 --json` in a checkout with that commit.

```sh
python3 -m pip install tokenizers==0.22.2
python3 -m benchmarks.tokens --extended --against fff9174
python3 -m benchmarks.features --extended --check
```

The optional `--extended` flag adds four BPE tokenizers. The independent `--unigram` flag adds [mT5-small](https://huggingface.co/google/mt5-small/tree/73fb5dbe4756edadc8fbe8c769b0a109493acf7a/onnx) and [XLM-RoBERTa-base](https://huggingface.co/FacebookAI/xlm-roberta-base/tree/e73636d4f797dec63c3081bb6ed5c7b0bb3f2089). These two controls normalize whitespace and can collapse unfamiliar symbols. Treat their counts as a check on the direction of the change.

Both flags work with `tokens`, `features`, `generics`, `edits`, `repairs` and `repair_pilot`. The counter downloads only the selected [pinned tokenizer files](encodings.py), verifies their hashes and caches them under `build/tokenizers`. Your source stays local. The default encodings use `tiktoken` 0.14.0 and `encode_ordinary`. The optional tokenizers add no special tokens.

## Compilers and runtime

This table and the [editing counts](#editing) below describe [`7c5a798`](https://github.com/callmemorgan/sloplang/commit/7c5a798b1fb3ffb0a0188e969cdc644653f8745f), before Slop supported tagged unions.

| Source | o200k_base | cl100k_base |
| --- | ---: | ---: |
| [Slop compiler](../compiler/) | 9,028 | 9,026 |
| [Python compiler](python/slopc.py) | 5,447 | 5,422 |
| Native C support | 4,217 | 4,202 |
| [Slop scalar programs](../examples/) with contracts | 180 | 185 |
| [Python scalar programs](verified_python/) with contracts | 214 | 214 |

The independent Python implementation uses the standard library, including regular expressions. It runs on CPython. The Slop compiler uses a C runtime for input, storage and bounds checks. The table counts that runtime separately because both backends target it when compiling the Slop compiler. The [module loader](../compiler/host_load.slop) now counts toward Slop. The native C total includes the handwritten top-level runtime headers and the driver. The source of `bootstrap/core.h` is counted separately as Slop. The [compiler core line count](../bootstrap/README.md#measuring-the-compiler-core) reports the shared runtime separately. Source counts cover the live compiler and exclude the [archived host](../bootstrap/legacy/), [pinned bridge](../bootstrap/bridge/), first-build Python seed, tests, generated C, build scripts and third-party tools.

Neither compiler is formally verified. Slop's parser accepts extra draft syntax that its backend rejects. The Python version targets its frozen subset. Both pass [shared program tests](../bootstrap/test_compiler.py), including invalid inputs. The [cross-check](test_baseline.py) uses Python to build an intermediate Slop compiler from [compatible sources](../bootstrap/snapshot/README.md#reproducing-the-transition-from-the-previous-compiler). That compiler and the native one then translate the full Slop compiler to byte-identical C. That result covers this input and does not prove general equivalence.

## Verified functions

The four programs are `advance`, `gap`, `mid` and `transfer`. The Python contracts live in docstrings. A [restricted Python checker](verified_python/verify.py) reads both the contracts and the actual return expressions from Python's syntax tree. Z3 checks that the two specifications admit the same inputs and agree for arbitrary results on that domain. Both implementations are checked against their contracts, including every reached arithmetic operation fitting in `u32`.

The proof assumes plain integer inputs in the unsigned 32-bit range. Python's `transfer` returns the two final balances as a tuple. The corresponding Slop function updates two disjoint places. The comparison concerns the values. It does not establish alias safety or validate Python types at runtime. The shared proof machinery is excluded from both per-program counts.

## Editing

`python3 -m benchmarks.edits --check` counts one independent request per compiler function, comparing the whole file against just the definition and its direct signatures. Each request returns the existing body to hold output fixed. In the earlier 73-function run, all 73 passed the native compiler. On `o200k_base`, median input falls from 1,685 to 154 tokens, and total input plus output falls from 145,605 to 20,592. This [control](edits.py) leaves out prompt instructions, retries, transport metadata and model runs.

## Repair scoring and behavioral checks

Run `make test-repairs` to check the scorer against known good, broken and equivalent edits. By default, `python3 -m benchmarks.repairs` compares generated C exactly and executes no candidate code. The [replay tool](repairs.py) keeps `--suite v1` as the default with the original 15 tasks and filenames. Prompt text follows the current compiler source. Use the same revision when replaying saved answers. `--suite v2` appends a sixth bug in `check_match` across all three formats, for 18 prompts total.

```sh
python3 -m benchmarks.repairs --behavior --suite v2
python3 -m benchmarks.repairs --suite v2 --prompts build/repair-v2
```

The first command runs [behavioral checks](behavior.py) on the reference answers. The second writes prompts into a new directory. Add `--answers DIR` to either scoring mode to evaluate saved `N-MODE.answer` files. For `v2`, `N` runs from `0` to `5`. The `file` and `focus` answers contain a replacement body. A `patch` answer is a JSON `[old,new]` pair. Token counts include only task text and answers.

**Only use `--behavior` with reviewed, trusted answers.** It compiles and runs native code on your machine. Each distinct generated compiler is evaluated once per run in a temporary directory. On POSIX, the [runner](process.py) limits each probe command to five seconds (30 seconds for `cc`) and each output stream to 1 MiB. These limits provide no security sandbox.

Add `--compact` to generate or score both focused formats with shorter type declarations. The full-file format stays unchanged.

The probes check progress through built-ins, scanner token boundaries, pipeline precedence, receiver checks and escaped C strings. The `v2` suite also runs the [reply example](../examples/reply.slop) and checks that incomplete and duplicate matches fail with the expected diagnostics and no C output.

Each compiler must pass the entire selected suite. Evaluation stops at its first failure. Exact C agreement is reported independently. For example, `j=1+next` passes the behavior checks even though it differs from the reference `j=next+1`. The stalled loop `j=next` fails. The probes cover specific regressions and cannot establish general equivalence or compiler correctness.
