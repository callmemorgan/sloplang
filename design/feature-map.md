# Slop language and tooling ideas

The [roadmap](roadmap.md) proposes what to tackle next. This page collects longer-term proposals alongside the programs that would make them useful. For working syntax today, use the [language card](card.md#native-compiler).

## What I want while writing Slop

Suppose a worker can send a new reply, `Cancelled`. [Try the change](../tools/focus.md#add-a-reply-case) in a copy of the example. Focus can find an incomplete match today. A useful editor would also show what to change, which tests exercise it and what remains unchecked.

| Question | Available now | What would help next |
| --- | --- | --- |
| What can I use here? | [`--at` and `--checked`](../tools/focus.md#ask-the-checker) show recorded expression types, bindings and calls. | Show the expected type at an unfinished expression, valid constructors, live borrows and allowed effects. |
| What did I break? | [`--matches`](../tools/focus.md#ask-the-checker) reports missing cases. [`--transitive`](../tools/focus.md#follow-callers-across-files) follows callers across imports. | Connect each affected site to a test. Flag branches that no test has exercised. |
| Why did this fail? | [Diagnostics](building-slop.md#2-give-the-model-one-actionable-error) can name a file, a byte range, and the expected and actual types. | For a rejected write, show where the conflicting borrow starts and ends. |
| Can I review this before saving? | [Focus](../tools/focus.md#check-a-proposed-edit) checks a replacement in one function body and can reject a stale revision. | Preview coordinated edits to a type and its users. Preserve comments and verify the revision again before writing. |
| How do I know I'm done? | Native checks, [tests](../tools/testing.md) and [proof jobs](../GUIDE.md#verification-experiments) answer different questions. | Show which checks ran, what they established, what they assumed and which were skipped. |

The compiler should supply the same facts to a person, an editor and a coding agent. Let each choose how much to display and ask for more detail when needed. If an answer depends on missing information, say so. A useful diagnostic for unfinished code should never make that code runnable.

Two smaller tools would help here. A formatter should leave already formatted code unchanged. A rename tool should touch only the intended binding and its uses, preserving strings and unrelated names.

## Core language and standard library

| Area | Starting point | Open question |
| --- | --- | --- |
| Data and types | Named records, distinct IDs, tagged unions and [generic functions](card.md#generics) | Can we allow `match` in more expressions and support reusable operations through coherent traits? |
| Errors | [`Result[T,E]` and `?`](../examples/unhex.slop) preserve error types. A successful result can carry an owner. | How can an ordinary union hold an owned value and still clean it up exactly once on every path? |
| Collections | [Nested vectors](../examples/transpose.slop) own rows. Existing `WordMap` handles map bytes to machine words. | What would typed maps, sets, fixed arrays and arenas with checked handles cost in copies and allocations? |
| Modules | [Explicit imports](../bootstrap/README.md#local-modules) resolve local files from a root. | How can local packages preserve stable identities and reproducible builds across machines? |
| Files and text | [Input cursors](../bootstrap/README.md#streams-files-and-workers) read chunks. `Bytes` can contain any bytes. | Can a program copy a binary file in bounded memory, report a failed write and close the file reliably? How should validated UTF-8 differ from raw bytes? |
| Functional code | Named callbacks and generic helpers like [`map`](../std/option.slop) | Can [`sum_even`](../examples/pipeline.slop) use scoped lambdas, pipes and a fold that stops on overflow without allocating an intermediate list? |
| Read-only views | Records have distinct types. A `match` exposes the payload of one variant. | Can a token and a diagnostic share a read-only `span` interface while keeping their layouts and identities? When can a condition narrow a value's type? |
| Effects and costs | [Native effects](card.md#effects-and-storage) follow ordinary calls and callbacks. | How should cleanup, suspension and indirect calls contribute to effects? Can the compiler report copies, allocations and remaining runtime checks? |
| Arithmetic and proofs | Native arithmetic checks for overflow. The [scalar lab](lab.md) checks small contracts. | When should the programmer choose a fallible, wrapping or saturating operation? Which checks can a proof remove? |

### Two library needs from Yard

[Yard](https://github.com/callmemorgan/slopyard/blob/dfe9e203282f7fe4ce503273d7a69ab8653ef371/README.md) is a version store written in Slop. Today its [build](https://github.com/callmemorgan/slopyard/blob/dfe9e203282f7fe4ce503273d7a69ab8653ef371/Makefile) copies both Yard's sources and Slop's standard library into a single temporary directory. Its [file helper](https://github.com/callmemorgan/slopyard/blob/dfe9e203282f7fe4ce503273d7a69ab8653ef371/native/io.c) relies on Linux operations that ordinary Slop programs cannot request directly. Both steps give us a way to test proposed changes to Slop.

1. **Give the standard library its own root.** Allow Yard to build directly from `src/` with a trusted `std/` directory supplied separately. A local `std/tree.slop` should never silently override the chosen library. Check that the build and [Focus](../tools/focus.md) resolve the same files and that a library change invalidates stale edits and cached results.
2. **Read files without following symlinks.** Support reading regular files in chunks, telling a missing file apart from the wrong kind of entry and returning a symlink's target as raw bytes when requested. Yard should be able to verify the bytes it hands to a caller without reopening the path.

Keep the [snapshot ID](https://github.com/callmemorgan/slopyard/blob/dfe9e203282f7fe4ce503273d7a69ab8653ef371/slop.snapshot) separate from the [Focus revision](../tools/focus.md#positions-and-revisions). Restore the same snapshot into two directories. Saving each copy should reproduce the same tree ID. Focus should report the same calls and types once paths are accounted for, and reject an edit carrying the other directory's revision.

### Decisions to make before these features meet

- **Names.** Importing a type brings its constructors into scope. A new standard helper must preserve the meaning of an existing `Ok` in [`Reply`](../examples/reply.slop). Keep full-arity calls explicit and require both sides to opt into `self`.
- **Lifetimes.** A [view](../bootstrap/README.md#storage-and-borrowing) protects its owner until the block ends. Growing a collection must never leave a stale view. Keep borrowed data out of stored records and suspended tasks.
- **Layout.** A shared field name does not guarantee a compatible C layout. Keep structural access read-only and make any copying visible.
- **Proofs.** Only a proved claim with valid dependencies can justify removing a check. Keep [native runtime behavior](../bootstrap/README.md#runtime-checks) distinct from the [proposed proof rules](verification.md).
- **Build costs.** A byte scanner should work without a scheduler, package service, garbage collector or solver. Make any required services visible.

### Three projects that test the design

**A symbol table in Slop.** [Local bindings](../compiler/host_symbols.slop) already live in a vector. Measure the cost of lookup and growth in a compiler build, including allocations and copies. Use that workload to judge a typed map.

**A safe transfer.** Extend [`transfer`](../examples/transfer.slop) from the scalar lab to a checked call. Preserve the total on success, reject overlapping writes and report an insufficient balance before either account changes.

**An inventory report.** Read item names and quantities from stdin. Merge duplicates in a typed map, report malformed lines by number, handle overflow and print results in a stable order. Compare with a straightforward Python implementation on the same inputs and failure cases.

## From a command to a resilient tool

The [native runner](../tools/testing.md) already supervises subprocesses. Each process gets its own input and output. A test failure, a missed deadline and a fatal signal have separate outcomes. Retries require explicit permission for each test.

### Check two workspaces at once

When Yard restores two candidates, each verifier needs to read its own copy of `value.txt`. Today, [`capture_for` and `run_batch`](../std/process.slop) inherit the runner's working directory. `working_dir()` reports that directory, and [`--root`](../bootstrap/README.md#local-modules) controls imports.

The proposed `capture_in(dir,argv,input,ms)` and `enqueue_in(mut jobs,dir,argv,input)` helpers would set the working directory and `PWD` for that child alone, leaving existing calls unchanged. Pass an absolute verifier path and literal arguments without a shell. A working directory provides no sandbox.

**First test.** Give the two files different contents and include spaces in both directory names. Have each command signal that it has started, then wait until both are ready before reading `value.txt`. Confirm that each reads its own file, the caller's directory never changes and reports arrive in submission order. A missing directory should produce `LaunchError` for that command alone. Keep timeouts, process group cleanup and the 1 MiB limit on each output stream.

### Save a small attempt record

A separate [file operation](../std/io.slop) would let a runner replace one small record safely. The [compiler cache](../bootstrap/cache.h) is disposable, so its rename alone cannot confirm that a record will survive a crash.

On Linux, write and sync a temporary file in the same directory, [replace the record atomically](https://man7.org/linux/man-pages/man2/rename.2.html), then [sync the directory](https://man7.org/linux/man-pages/man2/fsync.2.html) before reporting success. Test failures on both sides of the rename. A failed write must leave the old record intact. If the final sync fails, the new record may already be visible and its durability is uncertain. The runner still owns retry decisions.

### Exchange owned data between workers

For longer-lived workers, explore an optional library for typed messages and supervision. A first exercise could send owned byte buffers through a queue with a fixed capacity.

1. Transfer ownership to the receiving worker. Reject a borrowed view that might outlive its owner.
2. Specify what happens when the queue fills up or the receiver stops. Release queued data on cancellation.
3. Stop one worker after it starts a task. Its sibling should finish. Identify the interrupted request and distinguish a lost reply from an ordinary error.
4. Compare serial and parallel results in a stable order. Measure throughput and peak memory.

A worker can fail after changing a file and before reporting success. Restarting it cannot guarantee that an operation happened exactly once.

## What can wait

- Try ordinary closures and scoped iteration before higher-kinded abstractions, active patterns, units of measure or opt-in lazy streams.
- Measure real builds before choosing a persistent language server, another native backend or automatic specialization heuristics.
- Make local packages and worker recovery reliable before a package registry, distribution or live upgrades.

## Where the ideas came from

Rust and Hylo inform ownership and borrowing. C++ and Carbon inform performance and visible costs. Haskell, F# and the ML family inform functions, types and inference. TypeScript inspires narrowing and read-only shapes. Erlang inspires isolation and recovery.

The [Python compiler](../benchmarks/python/slopc.py) is a frozen comparison for the features shared at `f9d9ee0`. Dafny and Verus are verification references. C11 remains the compilation target.
