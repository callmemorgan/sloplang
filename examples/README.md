# Slop examples

Start at the repository root and run [`make check`](../README.md#build-and-run) once. Pick a program below to run, a [contract to verify](#verify-a-contract) or a [language proposal to inspect](#inspect-a-language-proposal).

## Run a program

For a verified program, try `./slop run examples/contracts/hello.slop` after [installing the solver](../GUIDE.md#verify-a-program-before-you-run-it). The wider examples below use `--no-verify` to exercise parts of Slop outside the proof rules.

Each program here has a `main` function. Replace `hello` in the command below with a program name from the table and supply its input. Use `--root .` for examples that import from `compiler/` or `examples/`. The toolchain finds [the standard library](../bootstrap/README.md#standard-library-root) separately.

```sh
./slop run --no-verify examples/hello.slop
```

Try one program that reads stdin, one that takes arguments and one that uses both.

```sh
printf 'dog\ncat\n' | ./slop run --no-verify examples/transpose.slop
./slop run --no-verify examples/read_sizes.slop -- examples/line.txt examples/count.txt
printf 'port=8080\n' | ./slop run --no-verify examples/generics.slop -- port 80
```

In the table, `\n` means a newline. Multiple outputs appear on separate lines.

| Program | What to look for | Input | Expected output |
| --- | --- | --- | --- |
| [hello](hello.slop) | A one-line program | None | `Hello from Slop!` |
| [factorial](factorial.slop) | A loop with a decreasing measure | None | `3628800` |
| [overlap](overlap.slop) | Find both copies of `ana` in `banana` | None | `2` |
| [adjust](adjust.slop) | Use the value of a match before checked addition | None | `-7`, `25`, `overflow`, `overflow` |
| [permissions](permissions.slop) | [Test and clear bits](../design/card.md#work-with-bits) in a file mode | None | `rwxr-xr-x`, `r-xr-xr-x`, `365` |
| [calculator](calculator.slop) | [Return a value and move the position](../design/card.md#return-a-value-from-a-mut-function) in one call | None | `114`, `11` |
| [nested](nested.slop) | Two [files that import each other](../design/card.md#modules-and-errors) add up a nested list | None | `325` |
| [commands](commands.slop) | [Store functions](../design/card.md#stored-functions) in a table and look one up by name | None | `13`, `7`, `42`, `unknown command` |
| [reply](reply.slop) | Handle each case of a tagged union | None | `42`, `offline`, `waiting` |
| [wc](wc.slop) | Count newline bytes, words and bytes | `one two\nthree` | `lines 1`, `words 3`, `bytes 13` |
| [first_line](first_line.slop) | Import the compiler's span types | `one two\nthree` | `one two` |
| [log_offsets](log_offsets.slop) | Process whole records in input order | `INFO\nERROR disk\nWARN ERROR\nERROR` | `5`, `27`, `errors 2` |
| [unhex](unhex.slop) | Decode bytes and return the offset of a bad digit | `53 6c 6f 70 0a` | `Slop` |
| [line_offsets](line_offsets.slop) | Read a vector in reverse, including blank lines | `ab\n\ncd\n` | `4`, `3`, `0` |
| [deltas](deltas.slop) | Store signed differences in an owned record | `BAC` | `byte deltas`, `-1`, `2` |
| [transpose](transpose.slop) | Store rows as nested vectors | `dog\ncat\n` | `dc`, `oa`, `gt` |
| [check_utf8](check_utf8.slop) | [Validate a stream](../GUIDE.md#validate-utf-8-in-chunks) without keeping earlier chunks | `Aé🎯` on stdin | `bytes 7`, `scalars 3` |
| [text](text.slop) | [Validate UTF-8 and slice at byte boundaries](../GUIDE.md#validate-utf-8-once) | `Aé🎯` on stdin, optional start and end | `bytes 7`, `scalars 3`, or `é` for `1 3` |
| [inspect_file](inspect_file.slop) | [Inspect a file or link](../GUIDE.md#inspect-a-file-or-link-on-linux) on Linux | `file` or `link`, then a path | File bytes or the raw link target without an added newline |
| [copy_file](copy_file.slop) | Copy binary data to a new path on Linux | Source path or `-`, then a new destination path | Silent on success, exit 1 on a copy error, 2 for usage |
| [read_sizes](read_sizes.slop) | Report a file error and continue | Two file arguments as above | `8`, `2` |
| [compare_files](compare_files.slop) | Count the bytes that differ. [Prove just the counting](../GUIDE.md#speed-up-one-part-of-a-program) to make it faster. | Two file arguments as above | `8`, exit 1 because the files differ |
| [generics](generics.slop) | Read a setting or use a default | `port=8080\n` with arguments `port 80` | `8080` |
| [line_totals](line_totals.slop) | Add up the integers on each line | `1 2 3\n-5 5\n` | `6`, `0` |
| [inventory](inventory.slop) | Combine duplicate keys in an ordered map | `washers 4\nbolts 2\nbolts 3\n` | `bolts 5`, `washers 4` |
| [cheapest](cheapest.slop) | [Test a contract](../GUIDE.md#test-a-contract-on-generated-inputs) that the verifier can't check yet | None | `chair` |
| [logbook](logbook.slop) | Add a line with the time to a file on Linux | A file and a name as arguments | Silent on success, exit 1 on a file error, 2 for usage |
| [logbook_test](logbook_test.slop) | [Test the logbook](../GUIDE.md#replace-a-service-in-a-test) with a fixed clock and files in memory | None | `signed`, `signed`, `not signed`, `1700000000 Ada`, `1700000060 Grace` |
| [jobs](jobs.slop) | Run each command of a list once, even after a crash, on Linux | A record file as argument, commands on stdin | The output of the commands, exit 1 if a job failed or may not have finished, 2 for usage |
| [jobs_test](jobs_test.slop) | [Crash the job runner](../GUIDE.md#crash-a-program-in-a-test) at every step on a simulated computer | None | `no job was silently lost and no unsafe job ran twice` |
| [replicated_log](replicated_log.slop) | Keep the same log on several computers with Raft, on Linux. Slop has no sockets yet, so another program has to carry the messages. | A state file, this node's number and the total number of nodes as arguments; ticks and messages on stdin | Messages to other nodes and clients. Exits with 1 if the node cannot read stdin, load its state or save it, or 2 for usage errors. |
| [replicated_log_test](replicated_log_test.slop) | [Crash the nodes and cut them off](../GUIDE.md#test-programs-that-talk-to-each-other) on a simulated network | None, or a number of servers and a seed to see one run | `no entry was lost, changed or read too late` |
| [replicated_kv](replicated_kv.slop) | Replicate a key-value store on Linux. [Read or write two keys at once](../GUIDE.md#read-two-keys-at-once) with `get2` or `put2` (upgrade all nodes first). Another program has to carry the messages here too. | A state file, this node's number, the total number of nodes and optionally the number of log entries between snapshots. Send ticks and messages on stdin | Messages to other nodes and clients. Exits with 1 if the node cannot read stdin, load its state or save it, or 2 for usage errors. |
| [replicated_kv_test](replicated_kv_test.slop) | [Check every answer clients get](../GUIDE.md#find-a-stale-read) while nodes crash and get cut off on a simulated network | No arguments for 1,000 runs, a positive number of runs, or a server count from 1 to 5 and a seed for one run. With five servers, the test uses two-key operations. | `every answer made sense` |
| [verify_pair](verify_pair.slop) | Check two workspaces in parallel and save both results | [Two copies of overlap](#check-two-workspaces) | `passed`, `passed` |
| [row_error](row_error.slop) | Keep an error and its position in a filtered slice | None | `6`, `overflow at row 3`, `overflow at row 2` |
| [pipeline](pipeline.slop) | Borrow a window without copying | None | `overflow`, `10`, `3`, `4`, `8`, `0` |
| [columns](columns.slop) | [Write into part of a vector](../design/card.md#writable-slices) | None | `bolts.......42  \|`, `7` |
| [stream](stream.slop) | Sum even values and collect a subset | None | `6`, `3`, `4`, `overflow` |
| [sum_even](sum_even.slop) | Return the first row that overflows a sum | None | `6`, `overflow at row 3` |
| [threshold](threshold.slop) | Capture a minimum duration in a callback | None | `8`, `5`, `0` |
| [workers](workers.slop) | Confirm two sums before combining them | None | `137`, `5`, `142` |
| [worker_filter](worker_filter.slop) | Collect selected durations in input order across batches | None | `3`, `5`, `137`, `145` |
| [history](history.slop) | Keep a baseline, a correction and a refiltered report | None | `190`, `183`, `137` |
| [report](report.slop) | Collect matching durations and add them in one pass | None | `3`, `5`, `8` |
| [status](status.slop) | Validate raw codes, then keep server errors | None | `500`, `599` |
| [accumulate](accumulate.slop) | Collect two durations in order and add them | None | `3`, `5`, `8` |
| [dispatch](dispatch.slop) | Pass owned buffers to a pair of child processes | None | `sender kept three`, `one`, `two`, `three` |

[Try a file copy](../GUIDE.md#copy-a-binary-file-on-linux) in a fresh directory. The default suite checks the usage message. The [file tests](../bootstrap/test_file_sink.py) run actual copies and check failure cases.

[`./slop test`](../tools/testing.md) checks the programs listed in [tests.tsv](tests.tsv) using that file's inputs. The [nested vector tests](../bootstrap/test_nested_vectors.py) cover `transpose`, the [launcher tests](../tools/test_cli.py) cover `verify_pair` and the [module proof tests](../lab/test_module_proofs.py) cover `compare_files`.

## Borrow a window

```sh
./slop run --no-verify examples/pipeline.slop
./slop focus main --file examples/pipeline.slop --at 121 --json
```

In [the pipeline](pipeline.slop) the sum over the whole vector overflows. The helper `first[T:Copy]` borrows a range and copies one element if present. The slice starting at index 1 contains 3, 4 and 6. Its even values sum to 10. The first element is 3, and the smaller range `window[1..2]` contains only 4. After the last use of the slice, the program can append 8. The last two calls read the new element and an empty range.

The [language card](../design/card.md#typed-slices) explains how long the owner stays borrowed. The [design](../design/language.md#reading-a-definition) keeps the proposed contract for `first`.

## Filter in one pass

```sh
./slop run --no-verify examples/stream.slop
./slop focus sum_even --file examples/stream.slop --at 7 --json
```

[The sum](stream.slop) reads 2, 3 and 4 and adds only the even values. It prints `6`. A separate call collects values of 3 or more and prints `3` and `4`. The final sum reports overflow. Focus shows that `try_fold` consumes the filter. See [the language card](../design/card.md#filter-and-fold-a-vector) for all three consumers.

## Find the first overflow

Run `./slop run --no-verify examples/sum_even.slop`. The [example](sum_even.slop) adds 2 and 4, skipping 3. The next even value would take the total past the largest `u32`. The [fallible addition](../design/card.md#choose-an-overflow-policy) returns `Err(Overflow)`. The step uses [`map_error`](../std/result.slop) to attach the original zero-based index, so the program prints `overflow at row 3` and skips the last element.

## Keep the error and its row

```sh
./slop run --no-verify examples/row_error.slop
./slop focus sum_even --file examples/row_error.slop --checked --json
```

[The example](row_error.slop) uses `at_row(sum +? x,i)` to return a [`RowError[Overflow]`](../std/stream.slop). The first sum succeeds with 6. After two more pushes, the same sum overflows at row 3. When the last call skips the first element, the same value is at row 2 in that slice. Filtering odd values does not renumber the rows. The [loop proof](../design/verification.md#checked-folds-over-borrowed-slices) checks this for every valid input length.

## Capture a report threshold

```sh
./slop run --no-verify examples/threshold.slop
./slop focus slow --file examples/threshold.slop --at 8 --json
```

[The example](threshold.slop) sums the durations of server errors that took at least `minimum` milliseconds. At 0 ms both matching rows contribute, for a total of 8. At 5 ms just the second one contributes. At 6 ms neither does. [The inline selector](../design/card.md#scoped-lambdas) captures the threshold. Its fold step needs only the total, duration and index supplied by the iterator.

## Run the report on supervised workers

On native Linux, run both examples from the repository root.

```sh
./slop run --no-verify examples/workers.slop
./slop run --no-verify examples/worker_filter.slop
```

[The sum example](workers.slop) gives each of two workers a pair of rows. It prints each confirmed sum in input order. Both workers must confirm before the dispatcher prints the total of 142. [The interrupted run](../bootstrap/test_workers.py) prints `uncertain 137`, then `5`, and exits with status 1.

[The filter example](worker_filter.slop) runs three batches through two slots. It receives the matching rows in order and uses their original positions to report any overflow. The final batch has just one row. The [language card](../design/card.md#supervised-workers) explains submission, cancellation and cleanup.

## Keep old reports available

```sh
./slop run --no-verify examples/history.slop
./slop focus total --file examples/history.slop --compact
```

[The original report](history.slop) contains a 503 that took 137 ms and a 404 that took 53 ms. Correcting the first duration to 130 gives a new total of 183. Filtering the original for server errors gives 137. The program releases the original before reading that last result.

[The language card](../design/card.md#immutable-versions) covers the operations and error cases. Focus shows the public `History` type without listing its private storage.

## Filter and sum a report

```sh
./slop run --no-verify examples/report.slop
./slop focus sum --file examples/report.slop --at 8
./slop focus duration --file examples/report.slop --callers
```

[The program](report.slop) sees statuses 499, 500, 599 and 600. Only the middle two match. It prints their durations, 3 and 5, followed by 8. The `sum` function can skip the list entirely. Focus shows that the pipe supplies the first argument and that this call needs no service effects.

The same `duration` selector works with [all three consumers](../design/card.md#filter-and-fold-a-vector). Either checked reduction can return `Overflow(row)` with the original row index. The [comparison with Rust and C++](../benchmarks/iteration/README.md) checks that they also stop at that row. With [lab dependencies](../GUIDE.md#development-setup), run `make prove-report` to [check ownership and cleanup](../design/verification.md#report-storage-and-cleanup) on both outcomes.

## Hand off three buffers

```sh
./slop run --no-verify examples/dispatch.slop
```

The [queue](../design/card.md#bounded-queues) holds two messages. When the third send returns `Full`, the sender can still read `three`. Once the dispatcher takes the first message, the queue has room for the third.

The dispatcher starts two copies of `/bin/cat`, each with its own input. As soon as either finishes, the dispatcher starts the last command. It saves replies by job ID so they print in input order. The [queue tests](../bootstrap/test_queue.py) also check that stopping a receiver releases its queued buffers and leaves unsent messages with their senders.

## Count inventory

Give [inventory](inventory.slop) an item name and an unsigned decimal quantity per line. Try a duplicate, a bad quantity and an item with a count of zero.

```sh
printf 'washers 4\nbolts 2\nnuts ?\nbolts 3\ngaskets 0\n' | ./slop run --no-verify examples/inventory.slop
```

The program writes `line 3: invalid quantity` to stderr and exits with status `1`. The valid totals still go to stdout in byte order.

```text
bolts 5
gaskets 0
washers 4
```

The program reads all of stdin with the [usual 16 MiB default limit](../bootstrap/README.md#standard-input). Each LF ends a row. The last row can end at EOF. Spaces, tabs and carriage returns separate fields, so CRLF input works too. Names are case-sensitive raw bytes. Blank rows, missing or extra fields, bad digits and quantities or totals that exceed `usize` all report a line number. A bad row leaves earlier counts intact. The program exits with status `0` when every row is valid.

Try looking up an item by quantity in [Focus](../tools/focus.md). It rejects the second argument because the map expects `Bytes` and the count is a `usize`. The file stays unchanged.

```sh
./slop focus updated --file examples/inventory.slop --replace 'lookup(counts,item.name)' 'lookup(counts,item.count)' --json
```

## Check two workspaces

On Linux, give [`verify_pair`](verify_pair.slop) two copies of [`overlap.slop`](overlap.slop). It runs them in their own [working directories](../tools/testing.md#choose-a-working-directory) and checks that each prints `2`. Use trusted programs only. The commands run with your permissions.

```sh
d=$(mktemp -d)
mkdir "$d/left" "$d/right"
cp examples/overlap.slop "$d/left/"
cp examples/overlap.slop "$d/right/"
./slop run --no-verify examples/verify_pair.slop -- "$PWD/slop" "$d/left" "$d/right" "$d/attempt"
cat "$d/attempt"
```

Both the program and the [saved record](../bootstrap/README.md#durable-file-replacement) show `passed` twice, in left-to-right order. Now change only the second copy so it counts each hit twice.

```sh
sed 's/hits+1/hits+2/' examples/overlap.slop > "$d/right/overlap.slop"
./slop check --no-verify "$d/right/overlap.slop"
./slop run --no-verify examples/verify_pair.slop -- "$PWD/slop" "$d/left" "$d/right" "$d/attempt"
```

The changed program still passes the compiler check. The verifier prints `passed` and `wrong output`, replaces the record with those results and exits with status 1. If it exits with status 3, inspect the record before retrying because the replacement may already be visible.

## Verify a contract

After [setting up Python](../GUIDE.md#development-setup), try [Focus proofs](../tools/focus.md#prove-an-edit). These edits stay in memory. For a [verified executable](../GUIDE.md#verify-a-program-before-you-run-it), try `./slop run examples/contracts/service.slop`.

```sh
./slop focus example --file examples/contracts/payment.slop --prove
./slop focus selected --file examples/contracts/report.slop --prove --import 'http.{is_server_error}' --body 'is_server_error(status)'
```

- [Add up to 16 MiB of bytes](contracts/byte_total.slop) proves the sum fits, so a [verified build](../GUIDE.md#drop-overflow-checks-a-proof-makes-redundant) skips the loop's overflow check.
- [Count differing bytes](contracts/differences.slop) in short blocks, so that a one-byte counter can't overflow. [Use it in a program](../GUIDE.md#speed-up-one-part-of-a-program) that Slop can't prove as a whole.
- [Search sorted bytes](contracts/lower_bound.slop) proves that each byte before the result is smaller than the key and each byte from there on is at least as large. You can [build it from a saved proof](../GUIDE.md#build-a-byte-search-without-z3). [Round up a half](contracts/upper_half.slop) uses the same [lemma](../GUIDE.md#prove-a-lemma-once) to avoid overflow.
- [Read and search bytes](contracts/byte_search.slop) in a WebAssembly library with five functions that read a byte, find a byte, read the start of a row, search sorted bytes and copy the first line into a buffer. [Ship it with its proof](../GUIDE.md#ship-a-library-with-its-proof) so others can check it.
- [Work on your caller's buffer](contracts/buffers.slop) with functions that copy, fill, reverse or exchange bytes in place. [Call one from JavaScript](../GUIDE.md#write-into-your-callers-buffer). [Fill two columns](contracts/columns.slop) of one row in a verified program.
- [Step the Game of Life](contracts/life_step.slop) on a grid that wraps around. One function computes each cell from its eight neighbours. [Build it with its proof](../GUIDE.md#write-into-your-callers-buffer).
- [Count pages](contracts/pages.slop) uses two [verified helpers](contracts/offsets.slop) to describe the result. [Try a one-byte error](../GUIDE.md#reuse-a-verified-helper) at a page boundary.
- [Select either balance](contracts/after_transfer.slop) after a transfer. [Check both results in linked code](../GUIDE.md#check-a-transfer-in-linked-code) for every input with the supplied proofs.
- [Track two transfers](contracts/balance.slop) uses [proof snapshots](../GUIDE.md#remember-a-value-for-a-proof) to remember both the original total and the balance after the first transfer.
- [Reserve two positions](contracts/cursor.slop) checks the value of each read and the final cursor. [Count matching bytes](contracts/accept.slop) moves the cursor inside the loop test. [Try changing the order of the reads](../GUIDE.md#prove-a-cursor-update).
- [Clear permission bits](contracts/flags.slop) preserves every unselected flag. [Try a bad mask and an invalid shift count](../GUIDE.md#prove-a-change-to-flags).
- [Count complete pairs](contracts/pairs.slop) proves that every pair fits and one more would run past the end. [Check the linked instructions](../GUIDE.md#count-complete-pairs) without Z3.
- [Split a signed day count](contracts/weeks.slop) into weeks and leftover days. [Check both exports](../GUIDE.md#split-a-signed-day-count) on Linux x86-64 and WebAssembly without Z3.
- [Average two indices](contracts/midpoint.slop) accepts either order and rounds down without overflowing. [Check every pair](../GUIDE.md#check-every-pair-of-indices) on Linux x86-64 or WebAssembly with a saved proof.
- [Search stdin](contracts/newline.slop) returns status 0 for a newline and 1 on a miss. [See how the proof establishes the first match](../GUIDE.md#prove-a-search-over-binary-input).
- [Remove a prefix](contracts/header.slop) accepts exactly `hi` and `S:hi`, with no trailing newline. Try `printf 'S:hi' | ./slop run examples/contracts/header.slop`.
- [Pack three items per box](contracts/batches.slop) proves that a `while` loop accounts for every item and a `for` loop counts the packed ones. [Try changing the subtraction](../GUIDE.md#prove-a-loop-and-a-recursive-call).
- [Read a byte](contracts/peek.slop) uses a [lemma about slices](../GUIDE.md#read-a-slice-in-a-proof) to show which byte a suffix starts with.
- [Replace a function](contracts/routes.slop) returns the previous function and preserves all other entries in a table. [Try writing to the wrong slot](../GUIDE.md#replace-one-stored-function).
- [Choose a direction](contracts/steps.slop) moves up one byte value or steps back at 255. [Change the selection](../GUIDE.md#prove-a-stored-call) and see which function would get a bad input.
- [Read a tree](contracts/trees.slop) checks a parser across two files. [Break the termination proof](../GUIDE.md#prove-recursion-across-files) by deleting a single increment.
- [Fill a van](contracts/parcels.slop) with as many parcels as it can carry. The contract adds up weights with a [function that calls itself](../GUIDE.md#say-what-a-loop-adds-up).
- [Check parity](contracts/parity.slop) proves that two functions calling each other return the correct answers and make progress on every call.
- [Handle a missing reply](contracts/supervised_count.slop) from a worker process. [Try the supervised counter](../GUIDE.md#handle-a-missing-worker-reply) and check both outcomes.
- [Count LF bytes](contracts/parallel_count.slop) across input chunks. [Parallel echo](contracts/parallel_echo.slop) checks ordered output. [Try both on a native target](../GUIDE.md#prove-a-parallel-byte-count).
- [Verify a greeting](contracts/hello.slop) checks every byte including the newline. [Try removing it](../tools/focus.md#prove-an-output-contract).
- [Echo stdin](contracts/echo.slop) proves the output equals the input byte for byte. [Print the first line](contracts/first_line.slop) finds the first CR or LF and adds one LF even for empty input.
- [Count down to one](contracts/countdown.slop) verifies the length and every value in a vector. [Prove that appending preserves the earlier values](../GUIDE.md#prove-what-an-append-preserves).
- [Advance two counters](contracts/readings.slop) proves the same generic variant at two widths. [Try a change that fails only at the wider type](../tools/focus.md#prove-a-generic-variant).
- [Classify a reading](contracts/reading.slop) checks a signed threshold and a caller that raises an alert. [Try an off-by-one change](../tools/focus.md#prove-a-custom-variant).
- [Adjust a reading](contracts/adjust.slop) checks a local `match` on `Option[i16]`. [Try a wrong default](../GUIDE.md#bind-a-match-result) and compare the failure with the original contract.
- [Multiply two dimensions](contracts/area.slop) and [divide two signed integers](contracts/split.slop). [Try edits](../GUIDE.md#prove-a-product-and-a-division) that overflow a temporary or let a zero divisor through.
- [Choose a retry delay](contracts/wait_seconds.slop). [Check a change to the delay policy](../GUIDE.md#check-a-retry-delay-through-two-helpers). The status parser returns a `Result` and the delay helper returns an `Option`.
- [Choose a retry count](contracts/retries.slop). [Catch an old binary](../GUIDE.md#catch-a-stale-binary-even-when-the-contract-still-holds) after a source edit that preserves the contract.
- [Scale a 64-bit value](contracts/scale.slop). [Check the overflow decision](../GUIDE.md#check-multiplication-at-the-64-bit-limit) and see when the result saturates, uses a fallback or wraps.
- [Swap two values](contracts/swap.slop) and [check both promises](../GUIDE.md#prove-both-sides-of-a-swap). Try leaving out the guarantee about the second argument.
- [Choose a fallback](contracts/divide_or.slop) for division by zero or signed overflow. [Prove the result](../GUIDE.md#check-a-division-in-the-linked-code) in the linked library or WebAssembly module.
- [Signed distance](contracts/distance.slop) checks both subtraction and magnitude. [Try two failing edits](../tools/focus.md#prove-a-signed-distance). [Division](contracts/division.slop) shows how to describe the quotient and remainder for negative inputs.
- [Generic first element](contracts/generic_first.slop) checks the same body on `u16` and `u32` slices. Run `./slop focus first --file examples/contracts/generic_first.slop --prove`. The [successor](contracts/successor.slop) shows how to [find a width-specific failure](../tools/focus.md#prove-a-generic-function).
- [Optional first element](contracts/optional.slop) returns `None` or `Some`. Run `./slop focus first_or --file examples/contracts/first_or.slop --prove` to check both this helper and [its caller](contracts/first_or.slop). [Try two incorrect answers](../tools/focus.md#prove-a-first-element-or-a-fallback).
- [Find the first maximum](contracts/max_index.slop) uses `all` to break ties. [Replay the proof](../GUIDE.md#find-the-first-maximum) or try a one-character change that picks the last maximum.
- [Look up a window](contracts/window.slop) checks an index inside a borrowed subrange. [Replay the proof](../GUIDE.md#replay-a-proof-about-a-slice) that two different index expressions read the same cell.
- [First element](contracts/first.slop) uses [an indexed read](contracts/lookup.slop) on a borrowed slice. Run `./slop focus first --file examples/contracts/first.slop --prove` or [try two incorrect edits](../tools/focus.md#prove-a-slice-read).
- [Pair cost](contracts/charge.slop) doubles a price and adds a fee using [a checked helper](contracts/checked.slop). Run `./slop focus pair_cost --file examples/contracts/charge.slop --prove` to verify both successful charges and overflows. [Try a change to the overflow policy](../tools/focus.md#prove-an-overflow-policy).
- [Validated status](contracts/validated.slop) uses [a private constructor](contracts/status.slop). Run `./slop focus selected --file examples/contracts/validated.slop --prove` to check the filter for every `u32`, including 600.
- [Payment](contracts/payment.slop) moves 4 between balances of 10 and 3. The checker follows the call into [accounts](contracts/accounts.slop) and verifies the final balances of 6 and 7.
- [Report](contracts/report.slop) counts requests and selects durations for status codes 500 through 599. Focus previews an import from [http](contracts/http.slop) and a call to its helper, then checks both consumers.

The four files below also work in the [original scalar lab](../design/lab.md), which checks one function per file.

```sh
.venv/bin/python lab/slop.py examples/mid.slop
```

| Function | What it proves |
| --- | --- |
| [mid](mid.slop) | Find the rounded-down midpoint without overflowing |
| [gap](gap.slop) | Subtract in the right order to get the absolute difference |
| [advance](advance.slop) | Advance by one without crossing the limit |
| [transfer](transfer.slop) | Update two distinct balances by the requested amount under the stated conditions |

To see what a failed proof looks like, [try a repair](../GUIDE.md#try-a-repair).

## Inspect a language proposal

[`meter.slop`](meter.slop) sketches a record that must keep its value within bounds. The parser displays its syntax tree. Neither the native compiler nor the scalar lab runs this proposal.

```sh
build/slopc --tree < examples/meter.slop
```

See the [language design](../design/language.md) for the proposed rules.
