# Measuring the report

The [report](../../examples/report.slop) reads decoded rows with an unsigned status and a duration in milliseconds. It accepts 500 through 599. You can ask for the sum, an owned vector of durations, or both. The sum stops at the first overflow and returns the original zero-based row index.

## Reproduce the comparison

On 64-bit Linux with GCC, G++, Rust, GNU binutils and [the development environment](../../docs/development.md#development-setup), run these from the repository root.

```sh
make check
.venv/bin/python -m benchmarks.pipeline --trials 9
CC=clang CXX=clang++ .venv/bin/python -m benchmarks.pipeline --trials 9
.venv/bin/python -m benchmarks.pipeline --repeat-input --trials 3
```

The [driver](driver.c) reuses one 1 MiB batch of 65,536 records. It generates fresh data before each timed call. About one in seven rows matches. The [Slop functions](reduce.slop), [C++ loop](reduce.cpp) and [Rust loop](reduce.rs) all receive the same rows and starting total. Each must return the expected running total after every batch. For the overflow test the starting total is one above the largest safe value, so the last selected record must be the first failure. The driver checks that row too.

Each process warms up once. Timing covers the calls that consume the batches. It excludes data generation, startup and printing. The [runner](../pipeline.py) rotates the order of implementations across trials. `--repeat-input` repeats the same status sequence as a control. That can change the timings substantially, even on the same machine.

## Local results

These are medians in milliseconds from nine trials on a Ryzen 9 9900X3D, pinned to logical CPU 4. The first build used GCC and G++ 16.2.1. The second used Clang and Clang++ 23.1.7. Both used `-O3` for C and C++ and Rust 1.97.1 with `-O` for the Rust function.

| Build | Rows supplied | Outcome | Slop pipeline | Slop loop | C++ | Rust |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| GCC | 1,048,576 | Sum | 1.079 | 1.081 | 1.154 | 1.262 |
| GCC | 16,777,216 | Sum | 16.620 | 17.115 | 18.542 | 19.512 |
| GCC | 16,777,216 | Overflow | 16.551 | 17.169 | 18.538 | 19.542 |
| Clang | 1,048,576 | Sum | 1.082 | 1.094 | 1.082 | 1.089 |
| Clang | 16,777,216 | Sum | 16.755 | 17.284 | 17.119 | 17.031 |
| Clang | 16,777,216 | Overflow | 16.663 | 17.306 | 17.115 | 17.072 |

For the larger input all four returned 1,192,505,072 on success and row 16,777,212 on failure. Peak RSS across these sum runs ranged from about 3,000 to 3,200 KiB, including the input batch and driver. With GCC, the pipeline executable's `.text` section was 2,556 bytes, against 2,124 for the Slop loop, 2,017 for C++ and 2,031 for Rust. These sizes include the driver. The compiler used for this measurement included an [indirect call guard](../../bootstrap/README.md#runtime-checks) in the pipeline. The workload fits a particular memory and branch pattern, so these rankings may differ on other data or hardware.

## Allocation checks

During timed sums the linker wrappers observed zero calls to `malloc`, `calloc`, `realloc` and `free` from the executables. This excludes calls within shared libraries. The inputs were already allocated. A separate check compares every output value with its input in order, including when the consumer requests the sum too.

For the first 65,536 rows, 9,208 matched. The collection and combined report each allocated one vector, resized it ten times and freed it once. Its largest storage request was 131,072 bytes. Across resizes, 130,944 live bytes were subject to relocation. The allocator may grow a block in place, so that figure cannot tell us how many bytes were physically copied. Forcing the last selected duration to `usize_max()` released the prefix of 9,207 values on the error path. [Tests](../../bootstrap/test_iter.py) also check the order of callbacks and stop both callbacks at the first failure.

## Three token measurements

```sh
.venv/bin/python -m benchmarks.tokens --against 2d025da
.venv/bin/python -m benchmarks.pipeline --tokens
.venv/bin/python -m benchmarks.edits --files examples/report.slop --root . --check
```

These measurements use `o200k_base` at M9.

- **Whole source.** The compiler grew from 100,886 tokens after M6 to 104,111 at M9. The handwritten C support stayed at 65,247. The [counting rules](../README.md#compilers-and-runtime) exclude generated C.
- **Syntax only.** Changing just the three pipes in the report to direct calls kept the source at 331 tokens and produced identical C. Both spellings also used 334 tokens on `cl100k_base`.
- **Editing.** Six cold requests, each returning one unchanged body, used 2,161 tokens with whole-file context or 1,166 with Focus. This adds the source view and returned body for each request. It excludes commands, metadata, prompts and retries. The [model evaluation](../../design/lab.md#tests-that-could-change-the-design) still needs actual repairs and reading checks.

## Capturing a threshold

[The threshold example](../../examples/threshold.slop) changes the minimum duration on each call. Its selector reads the captured number. Its fold step receives the running total, duration and original row index.

```sh
.venv/bin/python -m benchmarks.lambdas --trials 12
CC=clang .venv/bin/python -m benchmarks.lambdas --trials 12
```

The [runner](../lambdas.py) adds a starting total to the example so the sum can continue across 256 batches of 65,536 rows each. It reuses the [driver](driver.c) above. The minimum for each batch is half of the first duration, rounded down. The [direct Slop loop](threshold.slop) uses the same test and overflow guard.

Each build selected 1,786,570 of the 16,777,216 rows. The sum was 1,092,862,823. With a starting total one above the largest safe value, both programs reported row 16,777,212 as the first overflow. The wrappers observed no direct allocator calls during reduction.

| Build | Sum with lambda, ms | Sum with loop, ms | Overflow with lambda, ms | Overflow with loop, ms | Executable `.text` bytes, lambda / loop |
| --- | ---: | ---: | ---: | ---: | ---: |
| GCC 16.2.1 | 19.451 | 19.319 | 19.381 | 19.346 | 2,908 / 2,188 |
| Clang 23.1.7 | 37.187 | 37.674 | 37.272 | 37.548 | 2,789 / 2,360 |

These are medians over 12 trials on the same model of processor, pinned to logical CPU 4, using `-O3`. Code size includes the driver. The callback version in this measurement also included the indirect call guard. The close timings within each build are specific to this workload. The two compilers produced substantially different timings on the same input.

### Three token measures at M13

```sh
.venv/bin/python -m benchmarks.tokens --against 6c98e3c
.venv/bin/python -m benchmarks.lambdas --tokens
.venv/bin/python -m benchmarks.edits --files examples/threshold.slop --root . --check
```

**Whole source.** On `o200k_base` the compiler grew from 104,928 tokens at M12 to 108,620 at M13. Handwritten C support stayed at 69,789 tokens. The [counting rules](../README.md#compilers-and-runtime) exclude the generated snapshot.

**Callback spelling.** The runner builds and executes complete programs using `std.option.map`. One spells the increment as `|x| x+1` at each use. The other defines `fn inc(x:usize)->usize = x+1` once and passes `inc`. The inputs, imports, output operations and whitespace outside the change are identical. Both `o200k_base` and `cl100k_base` gave these counts.

| Uses | Inline | Named |
| ---: | ---: | ---: |
| 1 | 37 | 44 |
| 2 | 57 | 59 |
| 4 | 97 | 89 |
| 8 | 177 | 149 |

**Editing.** Reading and returning the four unchanged bodies of the threshold example used 1,244 tokens with whole-file context and 709 with Focus on `o200k_base`. On `cl100k_base` the counts were 1,252 and 717. Each request starts cold. The counts exclude prompts, commands, metadata and retries. This control checks context size and compiler acceptance. The [model evaluation](../../design/lab.md#tests-that-could-change-the-design) still needs independent reading and repair tasks.

## Choosing an overflow policy

```sh
.venv/bin/python -m benchmarks.tokens --against c8353a2
.venv/bin/python -m benchmarks.arithmetic
.venv/bin/python -m benchmarks.edits --files examples/sum_even.slop --root . --check
```

**Whole source.** From M13 to M14 the Slop compiler grew from 108,620 to 109,683 tokens on `o200k_base`. The handwritten C support grew from 69,789 to 70,425. These counts cover all nine new operators and exclude the generated snapshot.

**Language comparison.** The [runner](../arithmetic.py) builds and runs both versions of each program. It checks the expected output before counting tokens in each complete source file. The scalar example imports the same error marker in both versions. It tests a small sum, the largest `u32` and an overflow. The [indexed example](../../examples/sum_even.slop) reports the first failing row. The manual guard can construct `At(i)` directly. The fallible version imports `Overflow` and `map_error`, then converts the error.

| Task | Guard, o200k | `+?`, o200k | Guard, cl100k | `+?`, cl100k |
| --- | ---: | ---: | ---: | ---: |
| Add two integers | 106 | 93 | 108 | 95 |
| Add even values and keep the row | 199 | 206 | 198 | 206 |

**Editing.** Three independent requests to read and return the unchanged bodies of the indexed example cost 753 tokens with whole-file context and 566 with Focus on both encodings. The counts omit prompts, metadata, commands and retries. They measure context size. They say nothing about the probability of a correct repair.

## Filtering without an intermediate vector

```sh
.venv/bin/python -m benchmarks.lambdas --stream --trials 12
CC=clang .venv/bin/python -m benchmarks.lambdas --stream --trials 12
```

The [stream benchmark](stream.slop) borrows the same request batches as the [threshold example](#capturing-a-threshold). It uses one `filter` and one `try_fold_at`. The step receives the accumulator, the whole selected row and its original index. Three step bodies produce the same result.

- `map_error` attaches the row number to the error from `+?` with a second callback.
- `match` handles the two outcomes of `+?` directly.
- The guard compares the duration with the remaining space before adding.

The fourth program uses the [direct loop](threshold.slop). The [driver](driver.c) checks each result and counts allocator calls. The runner rotates the order so each implementation goes first three times in 12 trials.

All four implementations selected 1,786,570 of 16,777,216 rows. They returned 1,092,862,823 and reported the same first overflow at row 16,777,212 with a large starting total. The wrapper counters were zero during reduction. They exclude input setup and calls inside shared libraries.

| Build and path | `+?` with `map_error` | `+?` with `match` | Guard | Direct loop |
| --- | ---: | ---: | ---: | ---: |
| GCC 16.2.1 sum, ms | 23.836 | 19.877 | 19.497 | 19.581 |
| GCC overflow, ms | 23.819 | 19.838 | 19.475 | 19.604 |
| GCC `.text` bytes | 3,036 | 2,828 | 2,908 | 2,188 |
| Clang 23.1.7 sum, ms | 39.770 | 37.712 | 37.569 | 37.720 |
| Clang overflow, ms | 39.822 | 37.783 | 37.510 | 37.514 |
| Clang `.text` bytes | 2,869 | 2,692 | 2,789 | 2,360 |

These are medians over 12 trials at `-O3`, pinned to logical CPU 4 on the same host. Code sizes include the driver. The `match` and guard versions ran close to the loop on this data. The `map_error` version took longer with both compilers. In this measurement, the generated C entered a [stack guard](../../bootstrap/README.md#runtime-checks) for `map_error` on each selected row, even when the addition succeeded. The error callback itself runs only on failure. The measurements include other code generation differences too.

### Three token measures at M15

```sh
.venv/bin/python -m benchmarks.tokens --against beb30a2
.venv/bin/python -m benchmarks.lambdas --stream --tokens
.venv/bin/python -m benchmarks.edits --files examples/stream.slop --root . --check
```

**Whole source.** The compiler grew from 109,683 to 110,575 tokens on `o200k_base`. Handwritten C support stayed at 70,425 tokens. These totals exclude the generated snapshot and the separate stream module.

**Language comparison.** The [runner](../lambdas.py) builds three versions of [the same program](../../examples/stream.slop). It checks the sum, collected values and overflow output. The direct form passes the predicate as an ordinary argument. The staged version spells out `filter`. The third version uses a selector that returns `Some` or `None` in `std.iter`. The counts include the imports for each version.

| Complete source | o200k_base | cl100k_base |
| --- | ---: | ---: |
| Direct calls | 206 | 205 |
| Filter stages | 213 | 212 |
| Option selectors | 227 | 226 |

In a separate check on this machine, the staged and direct versions produced identical executable `.text` sections within each compiler at `-O3`. This observation concerns the small runnable example. Different workloads and targets can generate different code.

**Editing.** Four cold requests each returned one unchanged body in `stream.slop`. Whole-file context and replies used 991 tokens on `o200k_base` and 986 on `cl100k_base`. Focus and replies used 616 and 611 respectively. Prompts, metadata, commands and retries are excluded.

## Keeping the error and its row

```sh
taskset -c 4 .venv/bin/python -m benchmarks.lambdas --row-errors --trials 20
CC=clang taskset -c 4 .venv/bin/python -m benchmarks.lambdas --row-errors --trials 20
.venv/bin/python -m benchmarks.lambdas --row-errors --tokens
```

The [four kernels](row_error.slop) all return `Result[usize,RowError[Overflow]]`. This keeps the payload and layout the same, including in the direct loop. The [driver](driver.c) checks the total on success and the position of the first error on overflow. The [runner](../lambdas.py) rotates the order and rejects any allocator call during the reduction.

These medians cover 20 trials of 16,777,216 input rows on a Ryzen 9 9900X3D, pinned to logical CPU 4 at `-O3`. The total was 1,092,862,823. The overflow runs stopped at row 16,777,212. Both cases selected 1,786,570 rows. Code sizes include the driver.

| Build and path | `at_row` | `map_error` | `match` | Direct loop |
| --- | ---: | ---: | ---: | ---: |
| GCC 16.2.1 sum, ms | 19.818 | 21.895 | 19.792 | 19.621 |
| GCC overflow, ms | 19.732 | 21.763 | 19.694 | 19.396 |
| GCC `.text` bytes | 2,812 | 3,036 | 2,828 | 2,188 |
| Clang 23.1.7 sum, ms | 37.544 | 38.663 | 37.506 | 37.351 |
| Clang overflow, ms | 37.496 | 38.643 | 37.542 | 37.410 |
| Clang `.text` bytes | 2,644 | 2,853 | 2,644 | 2,360 |

The compiler used for these measurements checked the stack budget on entry to the fold and again on each call to `map_error`. The current compiler can rule out recursion in all three versions, so it skips both checks. The [one-entry test](../../bootstrap/test_row_error.py) checks all three versions with the recursion limit set to one. The error callback runs only on failure. The [library helper](../../std/stream.slop) evaluates both arguments in order and constructs the wrapper only on error. Timing differences also depend on the compiler and the input.

**Whole source.** The Slop compiler and handwritten C stayed unchanged. The separate stream module grew from 321 to 405 tokens on `o200k_base` and from 322 to 408 on `cl100k_base`.

**Language comparison.** The [runnable example](../../examples/row_error.slop) used 190 tokens with `at_row` and 201 with `map_error` on both encodings, including imports. An inline `match` used 201 on `o200k_base` and 202 on `cl100k_base`. All versions printed the same total and the same two row numbers.

**Editing.** Three independent [body replacements](../edits.py) cost 702 tokens with file context and 589 with Focus on each encoding. This control excludes the prompt, protocol and retries. See the [complete repair comparison](../README.md#complete-proof-repairs) for those costs.

## Borrowing overlapping windows

```sh
.venv/bin/python -m benchmarks.slices --trials 12
CC=clang .venv/bin/python -m benchmarks.slices --trials 12
```

The [runner](../slices.py) fills a vector with the integers 0 through 65,535. It sums 512 windows of 32,768 elements each, moving the lower bound forward by 64 on every step. One program passes each range directly to the read-only helper. The other explicitly calls [`copy`](../../std/vec.slop) first. Both return 549,210,554,368.

A separate build with `SLOP_VEC_TRACE` checks the vector lifetimes. The borrowing version allocates and frees the input vector once. The copying version also creates and releases 512 temporary vectors. These counts exclude capacity increases and allocations outside the vector helpers. They count owners over the run. They do not measure peak memory.

| Build | Borrow, ms | Copy, ms |
| --- | ---: | ---: |
| GCC 16.2.1 | 4.495 | 7.815 |
| Clang 23.1.7 | 4.498 | 8.099 |

Each entry is a median over 12 trials after one warmup, compiled at `-O3` and pinned to logical CPU 4 on the same host. The programs alternate order. These end-to-end times include startup, filling the input, computing the sum and printing it. Tracing is off. Overlapping windows favor reuse. If the result must outlive its source, a copy can be appropriate.

### Three token measures at M17

```sh
.venv/bin/python -m benchmarks.tokens --against 9dc27bd
.venv/bin/python -m benchmarks.edits --files examples/pipeline.slop --root . --check
```

**Whole source.** From M16 to M17 the compiler grew from 110,584 to 112,095 tokens on `o200k_base`. Handwritten C support grew from 70,425 to 70,539 tokens. These counts exclude the generated C snapshot.

**Language comparison.** The window runner also compiles and executes [the stream example](../../examples/stream.slop) twice. Changing only its three read-only parameters from `in xs:Vec[u32]` to `in xs:[u32]` takes the full program from 213 to 210 tokens on `o200k_base` and from 212 to 209 on `cl100k_base`.

**Editing.** Four independent requests returning unchanged bodies in [the pipeline](../../examples/pipeline.slop) cost 1,123 tokens with whole-file context on both encodings. With Focus the counts were 677 on `o200k_base` and 678 on `cl100k_base`. These counts exclude prompts, metadata, commands and retries.

## Binding a match result

```sh
.venv/bin/python -m benchmarks.matching
.venv/bin/python -m benchmarks.tokens --against bc35470
.venv/bin/python -m benchmarks.tokens --against 807eb47
.venv/bin/python -m benchmarks.edits --files examples/adjust.slop --root . --check
```

**Language comparison.** The [runner](../matching.py) compiles and runs each complete program before counting its tokens. All seven programs handle a missing reading, a present reading and both directions of signed overflow. The counts below agree on `o200k_base` and `cl100k_base`.

| When a reading is missing | Separate helper | Local match | Inline match | Library `unwrap_or` |
| --- | ---: | ---: | ---: | ---: |
| Use zero | 155 | 145 | 138 | 133 |
| Print a message and use zero | 166 | 154 | 147 | — |

For a constant fallback, `unwrap_or` is the shortest, even including the import. Function arguments are eager, so a call that logs while computing the fallback would also log for present readings. All three match versions print the message only once.

**Whole source.** From M25 to M26 the Slop compiler grew from 113,343 to 114,149 tokens on `o200k_base`. M27 added match expressions and reached 114,554. Handwritten C support stayed at 70,539. These counts exclude the generated snapshot.

**Editing.** For three cold reads and unchanged body submissions in [adjust.slop](../../examples/adjust.slop), whole-file context used 525 tokens and Focus used 400 on `o200k_base`. On `cl100k_base` they used 525 and 403 respectively. This control excludes prompts, commands, metadata and retries.

For the [single edit](../../GUIDE.md#use-a-match-in-an-expression) in M27, start from the original file and replace the body of `adjust` with the inline version. The runner checks the revision and compares the emitted C with a clean compilation. The file and replacement body cost 162 tokens on either encoding. The function context and replacement cost 113 on `o200k_base` and 114 on `cl100k_base`. This run uses the entry's default module root and the same exclusions.
