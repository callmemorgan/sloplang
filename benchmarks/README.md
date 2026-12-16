# Slop and Python token counts

For the separate comparison of five command-line tools, see [Blood coverage and speed](blood/README.md). For compiler edit latency and reuse, see [native rechecks](../bootstrap/README.md#compiler-edit-sessions).

The [independent Python compiler](python/slopc.py) is frozen at `f9d9ee0` for the shared subset. The native compiler has since added `Vec[T]` and moved its [compiler tables](../compiler/host_state.slop) into Slop. [The convergence test](test_baseline.py) uses Python to compile the compatible sources, then checks that this intermediate Slop compiler emits the same C for the full source as the native build. Whole-source counts exclude the [generated C snapshot](../bootstrap/snapshot/) and the historical v4 bridge.

## After the compiler adopted typed syntax and types

**Whole-source size still favors Python.** In the closer comparison at `f9d9ee0`, Slop used 1.55–1.65 times as many source tokens as Python across six BPE encodings. Python has stayed frozen since then. The live Slop compiler also handles owned fields, integer widths, local annotations and recursion guards.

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

The optional `--extended` flag on `tokens`, `features`, `edits` or `repairs` downloads four [pinned tokenizer files](encodings.py), verifies their hashes and caches them under `build/tokenizers`. Your source stays local. Each file is counted separately as written, including comments, whitespace and contracts. The default encodings use `tiktoken` 0.14.0 and `encode_ordinary`. The other four add no special tokens.

## Compilers and runtime

| Source | o200k_base | cl100k_base |
| --- | ---: | ---: |
| [Slop compiler](../compiler/) | 9,028 | 9,026 |
| [Python compiler](python/slopc.py) | 5,447 | 5,422 |
| Native C support | 4,217 | 4,202 |
| [Slop scalar programs](../examples/) with contracts | 180 | 185 |
| [Python scalar programs](verified_python/) with contracts | 214 | 214 |

The independent Python implementation uses the standard library, including regular expressions. It runs on CPython. The Slop compiler uses a C runtime for input, storage and bounds checks. The table counts that runtime separately because both backends target it when compiling the Slop compiler. The [module loader](../compiler/host_load.slop) now counts toward Slop. The native C total includes the handwritten top-level runtime headers and the driver. The source of `bootstrap/core.h` is counted separately as Slop. The [compiler core line count](../bootstrap/README.md#measuring-the-compiler-core) reports the shared runtime separately. Source counts cover the live compiler and exclude the [archived host](../bootstrap/legacy/), [pinned bridge](../bootstrap/bridge/), first-build Python seed, tests, generated C, build scripts and third-party tools.

Neither compiler is formally verified. Slop's parser accepts extra draft syntax that its backend rejects. The Python version targets its frozen subset. Both pass [the same program tests](../bootstrap/test_compiler.py), including invalid inputs. The [cross-check](test_baseline.py) compiles Slop with the Python implementation and runs the resulting compiler on the same sources. Its generated C matches the native Slop compiler's output byte for byte. That result covers this input and does not prove general equivalence.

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

The probes check progress through built-ins, scanner token boundaries, pipeline precedence, receiver checks and escaped C strings. The `v2` suite also runs the [reply example](../examples/reply.slop) and checks that incomplete and duplicate matches fail with the expected diagnostics and no C output.

Each compiler must pass the entire selected suite. Evaluation stops at its first failure. Exact C agreement is reported independently. For example, `j=1+next` passes the behavior checks even though it differs from the reference `j=next+1`. The stalled loop `j=next` fails. The probes cover specific regressions and cannot establish general equivalence or compiler correctness.
