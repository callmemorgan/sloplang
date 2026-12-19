# Slop and Blood on five command-line tools

These tests compare [five Slop tools](../../apps/README.md) with [Blood's published programs](https://blood-lang.org/) on the same Linux x86-64 machine. The pinned [Blood repository at `5a34411`](https://github.com/anomalyco/blood/tree/5a34411bb54248d821159028fedd37de91f726ec) has no compiler source. The scores cover selected workflows. They cannot tell us what fraction of either language or compiler the other implements.

Slop apps include a shared C runtime and libraries. Host file I/O, directory traversal, parallelism, byte primitives and regex engines all contribute to performance. Published timings from other hardware stay outside this baseline.

Run **`make blood-summary`** from the repository root with Python 3.11+ to see how many workflows were correct, how many ran at least 70% as fast as Blood and how often Slop was faster. A workflow only counts in a column if it meets that condition on every seed. Failed cases stay in the denominator for speed.

The [reader](saved.py) works without installing Blood. It uses median times, failure records, per-option response digests and memory samples. Offline arithmetic checks cannot authenticate a run or replay raw timings.

**Higher speed ratios are better for Slop.** At 1× the tools tie. If Blood finishes a job in 132 ms and Slop finishes the same job in 100 ms, Slop reaches 1.32× throughput and takes about 24% less time. The speed goal is 0.70×. The geometric mean includes only matching results, while the share of tasks meeting the speed goal counts failures as misses. Higher coverage means more correct cases. For raw milliseconds, memory use and token counts, smaller is better.

Use `python3 -m benchmarks.blood.saved --list` to list workflow names. Run `python3 -m benchmarks.blood.saved --case grep/watchlist-files` to see a real example. On this file search for seed group `710063` after fixes, Blood took 10.812 ms and Slop took 13.734 ms. Slop reached 0.787× the throughput, meeting the 0.70× goal even though Blood was still faster.

## Saved results on known workloads

The Slop build measured at [`cac732a`](https://github.com/callmemorgan/sloplang/commit/cac732ac3d138f4b3ccafbcc6c6d3553994899ef) met both coverage and speed goals across all seven suites on every seed. Slop matched all **285 case entries**. All **260 timed entries** reached at least 70% of Blood's throughput on every seed, and **193 of 260** were faster than Blood every time.

Two commands appear twice across these suites. We timed the built executables directly and checked the output on all 20,880 warm-up and measured runs. The [first five suites](results/current.json) use five seed groups each. [Validation](results/validation-current.json) and [Confirmation](results/confirmation-current.json) use three each.

| Suite | Matched | At least 0.70× | Faster than Blood | Geometric mean |
| --- | ---: | ---: | ---: | ---: |
| Primary | 50/50 | 25/25 | 18/25 | 1.225× |
| Extra | 50/50 | 50/50 | 40/50 | 1.379× |
| Field | 50/50 | 50/50 | 35/50 | 1.241× |
| Variants | 30/30 | 30/30 | 22/30 | 1.306× |
| Port | 35/35 | 35/35 | 28/35 | 1.435× |
| Validation | 40/40 | 40/40 | 27/40 | 1.206× |
| Confirmation | 30/30 | 30/30 | 23/30 | 1.393× |

[Before the standard-input changes](results/pre-input.json), Slop already matched all 285 known test entries. Across every seed, 259 of 260 timed entries cleared 70% of Blood's throughput and 193 were faster. The `grep/word-boundaries` search came in at 0.544× on seed group `246881` and 0.873× to 0.949× on the other four. An [extra 21-pair diagnostic](results/word-boundaries.json) on the same binaries and data reached 0.894×. We kept the original miss. Because the standard-input changes altered the five executable hashes, we reran all tests on the new build and kept those results separate.

## Blind confirmation with every timed output checked

We locked the Slop applications before looking at [30 new workflows](confirmation.py), six per tool. The author created [new data](confirmation_fixtures.py) and commands. A second reviewer checked those commands against the reference alone. Both worked without seeing Slop.

Across seed groups `710063`, `810433` and `910921`, [the first run](results/confirmation-first.json) matched **28/30** every time, with 25, 26 and 26 reaching target speed. The same **25 workflows** met the speed goal on every seed. Geometric mean throughput across the 84 matching observations was **1.325×**. Slop rejected two programs, a JSON filter using `isempty` and an AWK script with statements in a function.

After fixes, [all 30 workflows](results/confirmation-current.json) matched and met the speed goal. On every seed, Slop ran faster than Blood for 23 of those workflows, up from 18 on the first blind run. Retests use known commands.

## Independent validation

Another independent author created [40 new workflows](validation.py), eight for each tool, along with a [new dataset](validation_fixtures.py) without access to Slop. Before looking at the tests, we locked the first build and seed groups `205641`, `834551` and `947321`. The author checked Blood's output on every case.

On the [first blind run](results/validation-first.json), Slop matched Blood on 37/40 workflows across every seed and hit at least 70% of Blood's speed on 33/40 workflows across every seed. Across the 111 matching runs, the geometric mean throughput ratio was 1.075×. The three mismatches involved an empty disk listing, a `jq` script using a function and AWK array keys.

Later updates fixed those three issues and sped up search and AWK. A [retest](results/validation-retest.json) matched all 40 workflows for both checks on every seed, with a 1.222× geometric mean across all 120 runs. Because we knew the test cases by then, the retest measures regression performance. Both of these runs used the [earlier timing method](#timing-and-memory).

## Option coverage

The [option audit](options.py) compares 189 rows from the help screens of the five pinned Blood tools, leaving out help, version and update commands. Aliases on one line count once. Independent reviewers wrote a probe with the option and a control for each observable switch. Slop only gets credit when Blood behaves differently between the two cases and Slop matches both.

Slop matched [142/189 rows at first](results/options-first.json) and [165/189 (87.3%) on the retest](results/options-current.json). The counts by tool are [grep](options_grep.py) (89/98), [fd](options_fd.py) (32/38), [du](options_du.py) (24/30), [jq](options_jq.py) (16/18) and [awk](options_awk.py) (4/5).

On the 166th testable switch, `du --export-json`, the difference is the exporter's own version field. The other 23 switches stay in the 189-row total with no credit because a stable change in output could not be shown safely. That includes buffering options and external commands. One check per row cannot prove full option compatibility.

## Reproduce the comparison

Use the [build dependencies](../../README.md#build-and-run), Linux with an x86-64-v3 CPU, `/usr/bin/python3` 3.11+, working `bwrap` user namespaces, PCRE2-8, Zstandard and GNU `/usr/bin/time` for memory checks.

The [pinned releases](releases.py) are [bgrep](https://blood-lang.org/bgrep) 0.1.7, [bfd](https://blood-lang.org/bfd) 0.1.2, [bdu](https://blood-lang.org/bdu) 0.1.1, [bjq](https://blood-lang.org/bjq) 0.1.1 and [bawk](https://blood-lang.org/bawk) 0.1.1. Timed Make targets set `APPFLAGS=-O3 -march=x86-64-v3`.

```sh
make check
make blood-fetch
make blood-check
make blood-benchmark
make blood-series-full
make blood-validation
make blood-confirmation
make blood-options
make blood-memory
```

Only `make blood-fetch` contacts the release site. It checks the archive and executable SHA-256 hashes. The runner never retries outside the sandbox.

- `make blood-check` checks all 50 primary cases on two small inputs without timing.
- `make blood-benchmark` runs one seed group and writes `build/blood/results.json`.
- `make blood-series` covers the first two sets of commands. `make blood-series-full` covers all five. Each [series](series.py) writes to a new `build/blood/series-*` directory. It checks that source and executable hashes stay fixed throughout.
- `make blood-validation` repeats the 40 independent cases separately from the five earlier sets.
- `make blood-confirmation` runs 30 more independent cases with full output checks.
- `make blood-options` compares the listed options and their controls.
- `make blood-memory` measures memory separately.

Use the matching revision to [validate](campaign.py) a complete series again. Replace `DIR` with the folder printed by the runner. This recomputes the scores and [compact per-seed timings](report.py) from the raw observations without needing any binaries.

```sh
python3 -m benchmarks.blood.report --extended DIR > summary.json
```

Use `--validation` or `--confirmation` for the corresponding independent runs. Omit `--extended` for the two-suite version. Each timed command's `median_ns` entries hold the Blood and Slop median elapsed times in nanoseconds, in seed order. A command that fails after timing gets no valid timing, even when its output length matched. Hashes identify inputs without authenticating the results.

## What counts as a pass

The [primary suite](cases.py) has 50 cases, ten per tool with five timed each. On each seed the run must meet three thresholds.

- At least **35 of 50** cases match the expected behavior.
- At least **18 of 25** timed cases reach **70%** of Blood's throughput.
- The geometric mean across correct timed cases reaches **0.70×**.

Four secondary suites use the same percentage thresholds. They are scored separately and leave the primary verdict unchanged.

| Set | Cases | What changes |
| --- | ---: | --- |
| [Extra](extra.py) | 50 | A second author chose commands independently. |
| [Field](field.py) | 50 | Another reviewer chose commands without inspecting the Slop apps. |
| [Variants](variants.py) | 30 | Reviewers varied familiar commands, including known slow paths. |
| [Port](independent.py) | 35 | An independent author created both the commands and a [new shipping terminal dataset](independent_fixtures.py) without seeing Slop. |

Commands can overlap across sets. The series runner requires every selected set and seed to pass. The five seed groups start at `24017`, `55787`, `246881`, `529919` and `874381`. Each uses two small inputs and one larger timed input. Changing the seed varies the data while keeping the same commands. The `holdout` field in the raw reports is the second small input.

### First attempts

On their first untimed runs, Extra scored 28/50 correct and Field scored 48/50 correct. The first Port run, before inspecting its cases, matched 30/35 on seed `921083`. Only 22/35 reached the target speed, **missing the speed threshold**, even with a 0.918× geometric mean over the 30 correct cases.

The [first-run records](results/first-runs.json) preserve these outcomes and the hashes of those earlier builds and test scripts. Later runs on the same commands measure regression performance after fixes.

## Timing and memory

The [runner](run.py) disables networking and mounts the corpus and programs read-only. Correctness checks compare stdout and stderr hashes along with expected exit codes. Success requires nonempty stdout. The two expected negative cases are a grep search with no matches and a jq query on malformed input. Error comparison ignores only the emitting program's leading name and separator. Declared unordered lines or NUL records are sorted without losing duplicates. For grep, lines in one file retain their order.

For each warmup and timed process, the runner collects stdout through a pipe into a private anonymous memory file. The timer covers startup, program execution, output transfer, process exit and pipe EOF. Sorting unordered records and computing hashes happen after the timer stops. Each trial compares status, byte counts and normalized stdout and stderr hashes against the large precheck. [Campaign replay](campaign.py) verifies every recorded warmup and sample, including partial pairs before a failure.

Each timed case runs two warm-up pairs followed by seven alternating measured pairs with warm files. Builds stay outside the clock. Blood median elapsed time divided by Slop median elapsed time gives the throughput ratio. Failures count as zero for the speed threshold and are omitted only from the matched geometric mean.

The earlier timing method used a pipe to `/dev/null`. It checked full output before and after the series of timed repetitions, while checking only status, errors and output length during each repetition. That could miss a temporary error of the same size. Capture changes overhead, so keep ratios from the two methods separate and use the matching runner version to replay raw records.

[Peak resident memory](memory.py) is measured separately using the median of three GNU `time` runs per input. Output must match an independently calculated value. [Saved measurements](results/memory.json) include an earlier Slop build for comparison. Short commands include startup and scheduling noise. These results cannot predict performance on different data or hardware.

On the larger standard-input samples, Slop's median peak resident memory was 2.68 MiB for case-insensitive grep, 3.14 MiB for AWK field rewriting and 2.60 MiB for `jq -s length`. An earlier build used 33.87 MiB, 63.74 MiB and 203.75 MiB on the same data. These numbers only cover fixed records and selected operations. Other inputs can still use memory that grows with the input size.

## What Slop can do as a language

The percentages above cover the saved command-line tests. This table describes language features on `main`, including changes since the benchmark run.

| Area | What works today | Current limits |
| --- | --- | --- |
| [Effects](../../bootstrap/test_effects.py) | Follows calls through recursion and [named callbacks](../../bootstrap/test_callbacks.py) to catch an undeclared service. Rows are inferred by default. | General handlers and effect variables are future work. |
| [Typed errors](../../bootstrap/test_result.py) | `Result[T,E]` and `?` preserve an original error span through three functions. [A file reader](../../examples/read_sizes.slop) can report an error and continue. | The error type must match across `?`. [User-defined unions](../../design/card.md#generics) still require copyable payloads. |
| [Ownership](../../bootstrap/test_ownership.py) | `ByteVec` and [nested vectors and records](../../bootstrap/test_nested_vectors.py) have checked owners and views. [Disjoint fields](../../bootstrap/test_mut.py) can be changed together. | Shared collections still exist. Rust-level memory safety remains a goal. |
| [Checks](../../bootstrap/README.md#runtime-checks) | Two narrow compiler optimizations can omit bounds and increment checks. Z3 jobs check models with explicit assumptions. | The rest of the compiler and generated C remain unproved. |
| [Editing](../../bootstrap/test_file_recheck.py) | Sessions and the optional [disk cache](../../bootstrap/README.md#persistent-native-cache) reuse unchanged functions across imports. Tests compare the results with clean builds. | The compiler still parses every source file after an edit. Changing the import graph or an interface triggers a full check. |
| [WebAssembly](../../tools/test_wasm.py) | Outline and selected examples run on `wasm32-wasi` with Zig and a WASI runtime. | Host file traversal, the process environment, child processes and PCRE2 stay native. |
