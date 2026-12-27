# Slop examples

Start at the repository root and run [`make check`](../README.md#build-and-run) once. From there, you can run any of the programs below, explore the [worked contract walkthroughs](contracts/README.md), or inspect a [language proposal](#inspect-a-language-proposal).

## Run a program

For a verified example, run `./slop run examples/contracts/hello.slop` after [installing Z3](../docs/verification.md#verify-a-program-before-you-run-it) (or try `--no-z3` on supported files). The wider examples below use `--no-verify` because they exercise features outside the current proof rules.

Each program has a `main` function. Pass `--root .` for examples that import from `compiler/` or `examples/`; the toolchain finds the [standard library](../bootstrap/README.md#standard-library-root) separately.

```sh
./slop run --no-verify examples/hello.slop
printf 'dog\ncat\n' | ./slop run --no-verify examples/transpose.slop
./slop run --no-verify examples/read_sizes.slop -- examples/line.txt examples/count.txt
printf 'port=8080\n' | ./slop run --no-verify examples/generics.slop -- port 80
```

In the tables below, `\n` represents a newline; multiple values print on separate lines.

### Language basics

| Program | What to look for | Input | Expected output |
| --- | --- | --- | --- |
| [hello](hello.slop) | A one-line program | None | `Hello from Slop!` |
| [factorial](factorial.slop) | A loop with a decreasing measure | None | `3628800` |
| [overlap](overlap.slop) | Find both copies of `ana` in `banana` | None | `2` |
| [adjust](adjust.slop) | Use a match value before checked addition | None | `-7`, `25`, `overflow`, `overflow` |
| [permissions](permissions.slop) | [Test and clear bits](../design/card.md#work-with-bits) in a file mode | None | `rwxr-xr-x`, `r-xr-xr-x`, `365` |
| [calculator](calculator.slop) | [Return a value and advance a cursor](../design/card.md#return-a-value-from-a-mut-function) in one call | None | `114`, `11` |
| [nested](nested.slop) | Two [files that import each other](../design/card.md#modules-and-errors) sum a nested list | None | `325` |
| [commands](commands.slop) | [Store functions](../design/card.md#stored-functions) in a table and look one up by name | None | `13`, `7`, `42`, `unknown command` |
| [reply](reply.slop) | Handle each case of a tagged union | None | `42`, `offline`, `waiting` |
| [generics](generics.slop) | Read a setting or fall back to a default | `port=8080\n` with args `port 80` | `8080` |
| [first_line](first_line.slop) | Import the compiler's span types (`--root .`) | `one two\nthree` | `one two` |

### Collections, callbacks, and pipelines

| Program | What to look for | Input | Expected output |
| --- | --- | --- | --- |
| [line_offsets](line_offsets.slop) | Read a vector in reverse, including blank lines (`--root .`) | `ab\n\ncd\n` | `4`, `3`, `0` |
| [deltas](deltas.slop) | Store signed differences in an owned record | `BAC` | `byte deltas`, `-1`, `2` |
| [transpose](transpose.slop) | Store rows as nested vectors | `dog\ncat\n` | `dc`, `oa`, `gt` |
| [inventory](inventory.slop) | Combine duplicate keys in an ordered map | `washers 4\nbolts 2\nbolts 3\n` | `bolts 5`, `washers 4` |
| [pipeline](pipeline.slop) | Borrow a window without copying | None | `overflow`, `10`, `3`, `4`, `8`, `0` |
| [columns](columns.slop) | [Write into part of a vector](../design/card.md#writable-slices) | None | `bolts.......42  \|`, `7` |
| [stream](stream.slop) | Sum even values and collect a subset | None | `6`, `3`, `4`, `overflow` |
| [sum_even](sum_even.slop) | Return the first row that overflows a sum | None | `6`, `overflow at row 3` |
| [row_error](row_error.slop) | Keep an error and its original position in a filtered slice | None | `6`, `overflow at row 3`, `overflow at row 2` |
| [threshold](threshold.slop) | Capture a minimum duration in a callback | None | `8`, `5`, `0` |
| [history](history.slop) | Keep a baseline, a correction, and a refiltered report | None | `190`, `183`, `137` |
| [report](report.slop) | Collect matching durations and sum them in one pass | None | `3`, `5`, `8` |
| [status](status.slop) | Validate raw codes, then keep server errors | None | `500`, `599` |
| [accumulate](accumulate.slop) | Collect two durations in order and sum them | None | `3`, `5`, `8` |

### Text, files, and I/O

| Program | What to look for | Input | Expected output |
| --- | --- | --- | --- |
| [wc](wc.slop) | Count newline bytes, words, and bytes | `one two\nthree` | `lines 1`, `words 3`, `bytes 13` |
| [log_offsets](log_offsets.slop) | Process whole records in input order | `INFO\nERROR disk\nWARN ERROR\nERROR` | `5`, `27`, `errors 2` |
| [unhex](unhex.slop) | Decode hex bytes and report the offset of a bad digit | `53 6c 6f 70 0a` | `Slop` |
| [line_totals](line_totals.slop) | Add up the integers on each line | `1 2 3\n-5 5\n` | `6`, `0` |
| [check_utf8](check_utf8.slop) | [Validate a stream](../GUIDE.md#validate-utf-8-in-chunks) without keeping earlier chunks | `Aé🎯` on stdin | `bytes 7`, `scalars 3` |
| [text](text.slop) | [Validate UTF-8 and slice at byte boundaries](../GUIDE.md#validate-utf-8-once) | `Aé🎯` on stdin, optional start/end | `bytes 7`, `scalars 3`, or `é` for `1 3` |
| [inspect_file](inspect_file.slop) | [Inspect a regular file or symlink](../GUIDE.md#inspect-a-file-or-link-on-linux) on Linux | `file` or `link`, then a path | File bytes or raw link target (no extra newline) |
| [copy_file](copy_file.slop) | Copy binary data to a new path | Source path or `-`, then a new destination | Silent on success; exit 1 on copy error, 2 on usage |
| [read_sizes](read_sizes.slop) | Report a file error and continue | Two file paths | `8`, `2` |
| [compare_files](compare_files.slop) | Count differing bytes; [prove just the counter](../docs/verification.md#speed-up-one-part-of-a-program) for speed | Two file paths | `8`, exit 1 because files differ |

### Workers, processes, and testing

| Program | What to look for | Input | Expected output |
| --- | --- | --- | --- |
| [workers](workers.slop) | Confirm two sums before combining them | None | `137`, `5`, `142` |
| [worker_filter](worker_filter.slop) | Collect selected durations in input order across batches | None | `3`, `5`, `137`, `145` |
| [dispatch](dispatch.slop) | Pass owned buffers to a pair of child processes | None | `sender kept three`, `one`, `two`, `three` |
| [verify_pair](verify_pair.slop) | Check two workspaces in parallel and save both results | [Two copies of overlap](#check-two-workspaces) | `passed`, `passed` |
| [cheapest](cheapest.slop) | [Fuzz a contract](../docs/simulation.md#test-a-contract-on-generated-inputs) outside the proof rules | None | `chair` |
| [logbook](logbook.slop) | Append a timestamped line to a file on Linux | File path and name | Silent on success; exit 1 on file error, 2 on usage |
| [logbook_test](logbook_test.slop) | [Test logbook](../docs/simulation.md#replace-a-service-in-a-test) with a fixed clock and in-memory files | None | `signed`, `signed`, `not signed`, `1700000000 Ada`, `1700000060 Grace` |
| [jobs](jobs.slop) | Run each command once even after a crash (Linux) | Record file arg, commands on stdin | Command output; exit 1 on failed/uncertain job, 2 on usage |
| [jobs_test](jobs_test.slop) | [Crash the job runner](../docs/simulation.md#crash-a-program-in-a-test) at every step on a simulated computer | None | `no job was silently lost and no unsafe job ran twice` |
| [replicated_log](replicated_log.slop) | Raft replicated log (Linux; an external relay carries messages) | State file, node ID, node count; ticks/messages on stdin | Messages to nodes/clients; exit 1 on I/O error, 2 on usage |
| [replicated_log_test](replicated_log_test.slop) | [Test Raft under crashes and partitions](../docs/simulation.md#test-programs-that-talk-to-each-other) | None, or server count and seed | `no entry was lost, changed or read too late` |
| [replicated_kv](replicated_kv.slop) | Raft key-value store with `get2`/`put2` (Linux; uses an external relay) | State file, node ID, count, optional snapshot interval; ticks/messages on stdin | Messages to nodes/clients; exit 1 on I/O error, 2 on usage |
| [replicated_kv_test](replicated_kv_test.slop) | [Check linearizability](../docs/simulation.md#find-a-stale-read) under crashes and partitions | None (1,000 runs), run count, or servers (1–5) and seed | `every answer made sense` |

To [try a file copy](../GUIDE.md#copy-a-binary-file-on-linux), run it in a fresh directory — the default suite checks only the usage message, while [bootstrap/test_file_sink.py](../bootstrap/test_file_sink.py) tests actual copies and failure cases.

[`./slop test`](../tools/testing.md) runs the suite in [tests.tsv](tests.tsv). Additional Python suites cover `transpose` ([bootstrap/test_nested_vectors.py](../bootstrap/test_nested_vectors.py)), `verify_pair` ([tools/test_cli.py](../tools/test_cli.py)), and `compare_files` ([lab/test_module_proofs.py](../lab/test_module_proofs.py)).

## Highlighted walkthroughs

### Borrow a window

```sh
./slop run --no-verify examples/pipeline.slop
./slop focus main --file examples/pipeline.slop --at 121 --json
```

In [pipeline.slop](pipeline.slop), summing the entire vector overflows. `first[T:Copy]` borrows a range and copies its first element if one is present. The slice starting at index 1 (`3, 4, 6`) sums its even values to `10`, has `3` as its first element, and narrows to `4` in `window[1..2]`. Once that slice is no longer used, the program appends `8`, then reads the new element and an empty range. See [typed slices](../design/card.md#typed-slices) and the [proposed contract](../design/language.md#reading-a-definition).

### Filter in one pass

```sh
./slop run --no-verify examples/stream.slop
./slop focus sum_even --file examples/stream.slop --at 7 --json
```

[stream.slop](stream.slop) sums the even values in `2, 3, 4` (`6`), collects values `>= 3` (`3`, `4`), and reports an overflow on the final sum. Focus shows `try_fold` consuming the filter directly. See [filter and fold](../design/card.md#filter-and-fold-a-vector) for all three consumers.

### Find the first overflow and keep its row

Run `./slop run --no-verify examples/sum_even.slop` to see [fallible addition](../design/card.md#choose-an-overflow-policy) with [`map_error`](../std/result.slop) stop at `overflow at row 3` instead of overflowing `u32`.

```sh
./slop run --no-verify examples/row_error.slop
./slop focus sum_even --file examples/row_error.slop --checked --json
```

[row_error.slop](row_error.slop) uses `at_row(sum +? x,i)` to return [`RowError[Overflow]`](../std/stream.slop). Filtering out odd values never renumbers the rows: the overflowing value stays at row 3 in the full vector and at row 2 in the slice that skips element 0. See the [loop proof](../design/verification.md#checked-folds-over-borrowed-slices).

### Capture a report threshold

```sh
./slop run --no-verify examples/threshold.slop
./slop focus slow --file examples/threshold.slop --at 8 --json
```

[threshold.slop](threshold.slop) sums server-error durations that are at least `minimum` ms (`8`, `5`, `0`). The [inline selector](../design/card.md#scoped-lambdas) captures `minimum`, while the fold step uses only the supplied total, duration, and index.

### Run the report on supervised workers

On native Linux:

```sh
./slop run --no-verify examples/workers.slop
./slop run --no-verify examples/worker_filter.slop
```

[workers.slop](workers.slop) hands two rows each to two workers and waits for both confirmations before printing `142`. If interrupted (see [bootstrap/test_workers.py](../bootstrap/test_workers.py)), it prints `uncertain 137`, then `5`, and exits with status 1. [worker_filter.slop](worker_filter.slop) runs three batches across two slots in input order while preserving the original row indices. See [supervised workers](../design/card.md#supervised-workers).

### Keep old reports available

```sh
./slop run --no-verify examples/history.slop
./slop focus total --file examples/history.slop --compact
```

[history.slop](history.slop) starts with a total of `190` (`503` for 137 ms + `404` for 53 ms), corrects the first duration (`183`), and refilters the original data for server errors (`137`). Focus shows the public `History` type while hiding its private storage. See [immutable versions](../design/card.md#immutable-versions).

### Filter and sum a report

```sh
./slop run --no-verify examples/report.slop
./slop focus sum --file examples/report.slop --at 8
./slop focus duration --file examples/report.slop --callers
```

[report.slop](report.slop) keeps statuses 500–599 (`3`, `5`, and total `8`) without allocating an intermediate list. Focus shows the piped argument and confirms there are zero service effects. You can compare it against Rust and C++ in [benchmarks/iteration/README.md](../benchmarks/iteration/README.md), or run `make prove-report` with [development dependencies](../docs/development.md#development-setup) to [check ownership and cleanup](../design/verification.md#report-storage-and-cleanup).

### Hand off three buffers

Run `./slop run --no-verify examples/dispatch.slop`. The [bounded queue](../design/card.md#bounded-queues) holds two messages, so when the third send returns `Full`, the sender still owns `three`. Once a slot opens up, the dispatcher sends the third `/bin/cat` job and prints the replies in input order. [bootstrap/test_queue.py](../bootstrap/test_queue.py) verifies cleanup when a receiver stops.

### Count inventory

```sh
printf 'washers 4\nbolts 2\nnuts ?\nbolts 3\ngaskets 0\n' | ./slop run --no-verify examples/inventory.slop
```

[inventory.slop](inventory.slop) writes `line 3: invalid quantity` to stderr, exits with status `1`, and still prints the valid totals in byte order (`bolts 5`, `gaskets 0`, `washers 4`). It reads stdin up to the [16 MiB default limit](../bootstrap/README.md#standard-input), accepts LF or CRLF rows, treats names as case-sensitive raw bytes, and reports bad quantities or `usize` overflows by line number without discarding earlier counts.

You can also try a wrong-type lookup in [Focus](../tools/focus.md) without touching the file:

```sh
./slop focus updated --file examples/inventory.slop --replace 'lookup(counts,item.name)' 'lookup(counts,item.count)' --json
```

### Check two workspaces

On Linux, [verify_pair.slop](verify_pair.slop) runs two copies of [overlap.slop](overlap.slop) in separate [working directories](../tools/testing.md#choose-a-working-directory) and expects each one to print `2` (use trusted programs only):

```sh
d=$(mktemp -d)
mkdir "$d/left" "$d/right"
cp examples/overlap.slop "$d/left/"
cp examples/overlap.slop "$d/right/"
./slop run --no-verify examples/verify_pair.slop -- "$PWD/slop" "$d/left" "$d/right" "$d/attempt"
cat "$d/attempt"
```

Both stdout and the [saved record](../bootstrap/README.md#durable-file-replacement) show `passed` twice. Now break just the right copy:

```sh
sed 's/hits+1/hits+2/' examples/overlap.slop > "$d/right/overlap.slop"
./slop check --no-verify "$d/right/overlap.slop"
./slop run --no-verify examples/verify_pair.slop -- "$PWD/slop" "$d/left" "$d/right" "$d/attempt"
```

The broken copy still type-checks, so `verify_pair` prints `passed` and `wrong output`, updates the record, and exits with status 1. (Exit status 3 means the replacement may already be visible, so inspect the record before retrying.)

## Verify a contract

After [installing Z3](../docs/verification.md#verify-a-program-before-you-run-it) (or using `--no-z3` on supported files), you can try [Focus proofs](../tools/focus.md#prove-an-edit) in memory or run `./slop run examples/contracts/service.slop`:

```sh
./slop focus example --file examples/contracts/payment.slop --prove
./slop focus selected --file examples/contracts/report.slop --prove --import 'http.{is_server_error}' --body 'is_server_error(status)'
```

For step-by-step walkthroughs, see [examples/contracts/README.md](contracts/README.md). Here is a quick index of the contract programs:

- **Arithmetic, ranges, and offsets:** [byte_total](contracts/byte_total.slop) (drop overflow checks), [differences](contracts/differences.slop) (`--partial` byte-diff counter), [area](contracts/area.slop) and [split](contracts/split.slop) (widened product and signed division), [divide_or](contracts/divide_or.slop) (guarded division), [scale](contracts/scale.slop) (64-bit multiplication), [weeks](contracts/weeks.slop) (signed day counts), [midpoint](contracts/midpoint.slop) (overflow-free average), [pairs](contracts/pairs.slop) (complete pairs), [distance](contracts/distance.slop) and [division](contracts/division.slop), [charge](contracts/charge.slop) and [checked](contracts/checked.slop), [pages](contracts/pages.slop) and [offsets](contracts/offsets.slop), [retries](contracts/retries.slop) (stale binary check), [wait_seconds](contracts/wait_seconds.slop) (retry delay through helpers).
- **Bits, state, cursors, and swaps:** [flags](contracts/flags.slop), [cursor](contracts/cursor.slop) and [accept](contracts/accept.slop), [swap](contracts/swap.slop), [after_transfer](contracts/after_transfer.slop), [balance](contracts/balance.slop) (`ghost` snapshots), [payment](contracts/payment.slop) and [accounts](contracts/accounts.slop).
- **Slices, search, buffers, and Wasm:** [lower_bound](contracts/lower_bound.slop), [upper_half](contracts/upper_half.slop), and [halves](contracts/halves.slop), [byte_search](contracts/byte_search.slop) (five-export certified Wasm library), [buffers](contracts/buffers.slop), [columns](contracts/columns.slop), and [life_step](contracts/life_step.slop) (writable caller buffers), [peek](contracts/peek.slop), [window](contracts/window.slop), [lookup](contracts/lookup.slop), [first](contracts/first.slop), [generic_first](contracts/generic_first.slop), [successor](contracts/successor.slop), [optional](contracts/optional.slop), [first_or](contracts/first_or.slop), [max_index](contracts/max_index.slop), [newline](contracts/newline.slop), [header](contracts/header.slop).
- **Stored functions, loops, and recursion:** [routes](contracts/routes.slop) and [steps](contracts/steps.slop), [batches](contracts/batches.slop), [parity](contracts/parity.slop), [parcels](contracts/parcels.slop) (recursive contract function), [trees](contracts/trees.slop) (cross-file recursion).
- **Generics, variants, vectors, output, and parallelism:** [readings](contracts/readings.slop), [reading](contracts/reading.slop), [adjust](contracts/adjust.slop), [validated](contracts/validated.slop) and [status](contracts/status.slop), [report](contracts/report.slop) and [http](contracts/http.slop), [countdown](contracts/countdown.slop), [hello](contracts/hello.slop), [echo](contracts/echo.slop), [first_line](contracts/first_line.slop), [parallel_count](contracts/parallel_count.slop), [parallel_echo](contracts/parallel_echo.slop), [supervised_count](contracts/supervised_count.slop).

### Scalar lab examples

These four files also work in the [original scalar lab](../design/lab.md), which checks one function per file (`.venv/bin/python lab/slop.py examples/mid.slop`):

| Function | What it proves |
| --- | --- |
| [mid](mid.slop) | Rounded-down midpoint without overflow |
| [gap](gap.slop) | Absolute difference without underflow |
| [advance](advance.slop) | Advance by one without crossing the limit |
| [transfer](transfer.slop) | Update two distinct balances under the stated conditions |

To see a failed proof and walk through repairing it step by step, see [docs/development.md](../docs/development.md#try-a-repair).

## Inspect a language proposal

[meter.slop](meter.slop) sketches a record constrained within bounds. The parser can print its syntax tree (`build/slopc --tree < examples/meter.slop`), though neither the native compiler nor the scalar lab executes this proposal. See [design/language.md](../design/language.md).
