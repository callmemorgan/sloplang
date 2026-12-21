# Sloplang changelog

This page lists what works on `main` today alongside tagged releases. See the [roadmap](design/roadmap.md) for proposed work.

## Unreleased on `main`

These features are on `main` after `v0.1.0`. If you already have a checkout, run `make check` after updating. The launcher still prints `slop 0.1.0`, so include your commit ID when reporting a problem.

- **M9. [Run a report in one pass](examples/README.md#filter-and-sum-a-report).** Use `rows |> try_fold(duration,0,add)` to sum the selected durations. [`std.iter`](std/iter.slop) can collect them in order or return the collection and total together. Both checked reductions stop at the first error.
- **M8. [Validate a status at the module boundary](tools/focus.md#prove-a-status-filter).** A record with a private constructor exposes read-only fields. `std.http.parse_status` returns a validated `Status` or the original invalid code. Focus can check record invariants and both arms of a `Result` in the [proof subset](design/verification.md#what-focus-proves-today).
- **M7. [Check callback effects at each call](tools/focus.md#inspect-callback-effects).** A pure sum can now use the same helper as a stateful collector. Focus shows which callbacks the helper might invoke and which effects each one needs.
- **[Run commands in parallel](apps/README.md#parallel-and-xargs).** `./slop parallel` and `./slop xargs` share one native runner. Preview the arguments with `--dry-run`, keep results in input order with `-k` or use `--json` to collect each job's output and status.
- **M6. [Hand off owned buffers](examples/README.md#hand-off-three-buffers).** `std.queue` adds a bounded FIFO queue that leaves unsent items with the sender when the queue is full or closed. With a [process pool](bootstrap/README.md#refill-a-process-pool), you can start another command as soon as a worker finishes.
- **[Compare files](apps/README.md#diff).** `./slop diff` writes unified patches. Use `--json` for byte edits that can reconstruct the new file, even for binary data. For Slop programs, `--slop` shows changed declarations and direct callers. Add `--checked` to see which functions gained or lost effects.
- **[Work with CSV](apps/README.md#csv).** Use `./slop csv` to inspect headers, count records, select columns, tally values or join two files. Quoted fields can span lines and input blocks.
- **Run tests in Slop.** [`./slop test`](tools/testing.md) runs named examples or your own test suite. Each test gets private input and output, a deadline and an output limit. Interrupted tests retry only when you mark them safe. Pass `--jobs 4` to build and run in parallel while keeping results in suite order. Run trusted code only, because workers have no security sandbox.
- **Store one collection inside another.** [Vectors](design/card.md#growable-vectors) can own vectors, byte buffers and records with owned fields. Generic records and functions can work with owned values. Try the [transpose example](examples/transpose.slop).
- **Find callers across imports.** [Focus](tools/focus.md#follow-callers-across-files) can follow direct and indirect callers from a helper in a library back to your program.
- **M1. [Reuse work across imports](design/building-slop.md#check-a-build-against-a-clean-process).** Native [cached builds](bootstrap/README.md#persistent-native-cache) and edit sessions can reuse unrelated functions after an edit to an imported function's body. With `--cache-dir DIR`, changing `letter` in the tokenizer rechecks just one of the [outline tool's](tools/outline.slop) 18 functions. Changing an import target or a signature still triggers a full check.
- **[Check two workspaces](examples/README.md#check-two-workspaces) at once.** `std.process.capture_in` and `enqueue_in` give each command its own working directory. Existing helper calls still work. If you build a `Command` directly, pass `None` or `Some(dir)` as the third argument.
- **[Save a small record](bootstrap/README.md#durable-file-replacement) on Linux.** `std.fs.replace_durable` replaces a file atomically and syncs its directory. If an error happens when the new record may already be visible, you get `DurabilityUnknown` so you can check before retrying.
- **[Choose a standard library](bootstrap/README.md#standard-library-root).** `std.*` imports now use the toolchain's library by default. Pass `--std-root DIR` to pick a trusted replacement, and keep `--root` for your own files.
- **Import the public helpers.** Direct calls to the five `proc_*` operations and `file_replace_sync` are now private to the standard library. Use [`std.process`](std/process.slop) and [`std.fs`](std/fs.slop) instead. If you used ignore options from `std.tree`, [move those imports to `std.ignore`](GUIDE.md#ignore-files).
- **[Preview an import and a function edit together](tools/focus.md#preview-an-import-and-a-body).** Focus can show the full proposed source or the two byte ranges to change. The revision includes the proposed import and its dependencies.
- **[Prove a repair](tools/focus.md#prove-an-edit).** The optional `--prove` check uses Python and Z3 with the native compiler's checked program. Try the [payment example](examples/contracts/payment.slop) to check a call across modules. Ordinary builds stay solver-free and still reject source contracts.
- **M2. [Reuse proofs after an edit](tools/focus.md#reuse-proofs-after-an-edit).** Pass `--cache-dir DIR` to `focus --prove` on Linux. After a helper changes, Focus proves the new body before reusing any caller's proof. A changed contract makes Focus check the direct callers again.
- **M3. [Preview a new case across files](tools/focus.md#add-a-reply-case).** Add `Cancelled` to [`Reply`](examples/reply.slop), supply an arm for each checked match and append a call in `main`. Focus checks the changes together and returns the proposed source or byte edits without writing files.
- **M4. [Find the view blocking a write](tools/focus.md#find-the-view-blocking-a-write).** Try growing the vector in [line offsets](examples/line_offsets.slop) while reading its view. Slop points to the write, the binding that created the view and the closing brace that ends the borrow. Focus JSON includes all three locations.
- **M5. [Count inventory with an ordered map](examples/README.md#count-inventory).** [`std.map`](std/map.slop) stores typed keys and values and returns `None` for a missing key. The [inventory example](examples/inventory.slop) adds duplicate rows, reports bad quantities and overflow by line number, and prints the valid totals in key order.
- **M.Stable. [Handle interrupted work and edge cases](design/stability.md).** Output printed before a fold survives if a worker fails. Batches with more than 32 commands run in groups. Focus prints the revision you need to narrow an ambiguous edit, and the compiler applies the same depth limit to inferred and explicit generic types.
- **[Second stability review](design/review-wave2.md).** Grep reports failed reads while keeping other matches, disk reports keep successful roots, and AWK preserves completed output on error. Focus can shorten records that share nested types, and the proof tools give more precise diagnostics.

[Compare `v0.1.0` with `main`](https://github.com/callmemorgan/sloplang/compare/v0.1.0...main)

## v0.1.0

The [first public release](https://github.com/callmemorgan/sloplang/releases/tag/v0.1.0) at tag `v0.1.0` includes the self-hosting compiler, a checked-in C snapshot for the first build, native Focus and five command-line tools. The language supports generic functions and types, owned vectors, tagged unions and exhaustive `match`.

[Read the guide at v0.1.0](https://github.com/callmemorgan/sloplang/blob/v0.1.0/GUIDE.md)
