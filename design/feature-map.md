# Slop language and tooling ideas

The [roadmap](roadmap.md#milestones-after-m6) orders the next milestones and [tracks seven goals](roadmap.md#how-we-judge-progress). This page collects longer-term proposals alongside the programs that would make them useful. For working syntax today, use the [language card](card.md#native-compiler).

## What I want while writing Slop

Suppose a worker can send a new reply, `Cancelled`. [Preview the change](../tools/focus.md#add-a-reply-case) to the type, its matches and a call in `main`. A useful next step would be to show which tests exercise each new arm and which paths remain unchecked.

| Question | Available now | What would help next |
| --- | --- | --- |
| What can I use here? | [`--at` and `--checked`](../tools/focus.md#ask-the-checker) show recorded expression types, bindings and calls. [`slop holes`](../tools/holes.md) shows the expected type at an unfinished expression, what fits there, which live view is in the way and the allowed effects. [`slop focus NAME ...`](../tools/focus.md#look-up-names-in-a-project) shows functions and types from anywhere in a project, along with the signatures they use and what's declared nearby. | Suggest operators and built-in calls. Say whether a suggestion satisfies the contracts. |
| What did I break? | [`--matches`](../tools/focus.md#ask-the-checker) reports missing cases. [`--transitive`](../tools/focus.md#follow-callers-across-files) follows callers across imports. [`slop refs`](../tools/refs.md) lists every reference to a name, and the functions that use it. [`slop cover`](../tools/cover.md) shows which tests run each branch, and which branches no test runs. [`slop changes`](../tools/changes.md) shows which effects, contracts, proofs and signatures an edit changed. | Follow callers from a change to the tests that reach them. Suggest an input for a branch that no test runs. |
| Why did this fail? | A [blocked write](../tools/focus.md#find-the-view-blocking-a-write) points to the live view and its last use. | Show which arguments overlap during a call and when each loan ends. |
| Can I review this before saving? | Focus previews [an import and a body](../tools/focus.md#preview-an-import-and-a-body) or [a new case across files](../tools/focus.md#add-a-reply-case). [`slop rename`](../tools/rename.md) previews a new name and checks its revision again before saving. [`slop mcp`](../tools/mcp.md#change-code) checks a coding agent's edits across files and keeps a draft if they break a working program. [`slop lsp`](../tools/lsp.md) marks mistakes in an editor while you type, including in other files. | Preview signature changes. Save a Focus preview the same way. |
| How do I know I'm done? | [`slop receipt`](../tools/receipt.md) shows which checks ran, what they found, what they assumed and which were skipped. Native checks, [tests](../tools/testing.md) and [proof jobs](../docs/development.md#verification-experiments) answer different questions. | Show which checks a change makes out of date. |

The compiler should supply the same facts to a person, an editor and a coding agent. Let each choose how much to display and ask for more detail when needed. If an answer depends on missing information, say so. A useful diagnostic for unfinished code should never make that code runnable.

Two smaller tools help too. [`slop fmt`](../tools/fmt.md) formats a file and leaves already formatted code unchanged. [`slop rename`](../tools/rename.md) renames one binding and its uses across every file, leaving strings and unrelated names alone. A coding agent can use all of these tools through [`slop mcp`](../tools/mcp.md), a server that keeps what it has parsed. An editor gets the same answers for unsaved code through [`slop lsp`](../tools/lsp.md).

## Core language and standard library

| Area | Starting point | Open question |
| --- | --- | --- |
| Data and types | Named records, distinct IDs, tagged unions, [match expressions](../GUIDE.md#use-a-match-in-an-expression) and [generics with a built-in `Copy` bound](card.md#generics) | [Focus checks generic records and variants](verification.md#generic-records-and-variants) at concrete types. How can one proof cover every valid type argument? |
| Errors | [`Result[T,E]` and `?`](../examples/unhex.slop) preserve error types. A successful result can carry an owner. For [tagged unions](card.md#tagged-unions-and-records), `match p` borrows the payload, while `match move(p)` lets an arm move it out. | How can the compiler show which arm took ownership when a later use fails? |
| Collections | [Nested vectors](../examples/transpose.slop) own rows. [Ordered maps](card.md#ordered-maps) pair copyable keys with values that can own storage. Replacing a value drops the old one, and removing a key returns its value. [Histories](card.md#immutable-versions) can share unchanged pages. | What would sets, fixed arrays and arenas with checked handles cost? |
| Buffers | A [writable slice](card.md#writable-slices) lets a function fill part of its caller's vector, and a contract can [say what every element holds](verification.md#writable-slices) afterward. A single call can borrow two writable ranges when the compiler proves they share no elements. | Which additional bounds can the compiler prove without an explicit guard? |
| Modules | [Explicit imports](../bootstrap/README.md#local-modules) resolve local files from a root. [Local packages](../docs/packages.md) use names and digests in `slop.packages` so projects can move without changing generated C or Focus revisions. | How can tools show which files changed before you update a package lock? |
| Files and text | [Input cursors](../bootstrap/README.md#streams-files-and-workers) read chunks. [New files](../bootstrap/README.md#create-a-file-without-replacing-one) support bounded copies and report write and close failures. [Inspection](../bootstrap/README.md#inspect-files-and-links) can reject symlinks. [Text](card.md#validated-utf-8) preserves UTF-8 boundaries. [A streaming checker](../GUIDE.md#validate-utf-8-in-chunks) preserves absolute byte offsets. | Which text operations should be part of the standard library, and which need separate Unicode data tables? |
| Functional code | Pipes, [scoped lambdas](card.md#scoped-lambdas), [two checked reductions](verification.md#checked-folds-over-borrowed-slices) and [a generic slice query proved at two widths](../examples/contracts/generic_first.slop) | Can the proof cover the [generic version](../examples/pipeline.slop) for every copyable element type? |
| Read-only views | Records have distinct types. A `match` exposes the payload of one variant. | Can a token and a diagnostic share a read-only `span` interface while keeping their layouts and identities? When can a condition narrow a value's type? |
| Effects and costs | [Native effects](card.md#effects-and-storage) follow ordinary calls and callbacks. | How should cleanup, suspension and indirect calls contribute to effects? Can the compiler report copies, allocations and remaining runtime checks? |
| Arithmetic and proofs | [Fallible, wrapping and saturating operations](card.md#choose-an-overflow-policy). [Focus](verification.md#explicit-arithmetic-and-propagation) can prove signed and unsigned contracts across modules. The rules that check a saved proof have [a proof of their own](verification.md#a-proof-of-the-kernels-rules). | Slop [drops overflow checks that a proof rules out](verification.md#dropping-overflow-checks) from native programs, even when only part of a program is verified, and reports how many it dropped. Can it figure out on its own which parts it can prove? How much of the code that asks the questions could be proved too? |

### Read files without following symlinks

[M31](roadmap.md#m31-inspect-files-and-links) distinguishes missing paths from entries of the wrong kind. [The example](../examples/inspect_file.slop) reads a regular file in chunks or returns a link's raw target. For small files, [a bounded read](../GUIDE.md#inspect-a-file-or-link-on-linux) lets the caller check and use the same bytes. A concurrent writer can still change the file during a read.

[Yard's file helper](https://github.com/callmemorgan/slopyard/blob/dfe9e203282f7fe4ce503273d7a69ab8653ef371/native/io.c) is a useful test case. Keep decisions about snapshot identity in the application. Slop already lets the program choose [separate import roots](../bootstrap/README.md#standard-library-root), and [Focus revisions](../tools/focus.md#positions-and-revisions) still belong to a particular checkout.

### Decisions to make before these features meet

- **Names.** Importing a type brings its public constructors into scope. A [`private` record](language.md#records-and-local-modules) keeps fields readable. An `opaque` record hides them from other modules. A new standard helper must preserve the meaning of an existing `Ok` in [`Reply`](../examples/reply.slop). Keep full-arity calls explicit and require both sides to opt into `self`.
- **Lifetimes.** A [view](../bootstrap/README.md#storage-and-borrowing) protects its owner until its last use. Growing a collection must never leave a stale view. Keep borrowed data out of stored records and suspended tasks.
- **Layout.** A shared field name does not guarantee a compatible C layout. Keep structural access read-only and make any copying visible.
- **Proofs.** Only a proved claim with valid dependencies can justify removing a check. Keep [native runtime behavior](../bootstrap/README.md#runtime-checks) distinct from the [proposed proof rules](verification.md).
- **Build costs.** A byte scanner should work without a scheduler, package service, garbage collector or solver. Make any required services visible.

### Three projects that test the design

**A symbol table in Slop.** The [local binding replay](building-slop.md#measure-a-map-on-compiler-bindings) favors the compiler's short vector. Would an index help with larger scopes or [module declarations](../compiler/host_symbols.slop)?

**A safe transfer.** Extend [`transfer`](../examples/transfer.slop) from the scalar lab to a checked call. Preserve the total on success, reject overlapping writes and report an insufficient balance before either account changes.

**An inventory report.** [Inventory](../examples/README.md#count-inventory) combines duplicate names and prints valid counts in order. [Tests](../bootstrap/test_map.py) compare both output streams and exit status with a Python dictionary. Can a streaming version keep just the distinct keys while releasing each input block?

## From a command to a resilient tool

The [native runner](../tools/testing.md) already supervises subprocesses. Each process gets its own input and output. A test failure, a missed deadline and a fatal signal have separate outcomes. Retries require explicit permission for each test.

The [two-workspace example](../examples/README.md#check-two-workspaces) runs a command in each directory and saves both results in one record. If a worker disappears after changing a file, how can the runner tell whether to retry? The [job runner](../examples/jobs.slop) keeps a record of each start and end. [Its tests](../tools/test_sim.py) stop it before every step of every save. When it starts again, it never repeats a job recorded as finished, and it marks an unsafe job as `unsure` if it may have started. A [replicated log](../examples/replicated_log.slop) goes one step further and keeps its record on several computers. [Its test](../examples/replicated_log_test.slop) runs them on a simulated network with crashes, power cuts and lost messages. A [replicated key-value store](../examples/replicated_kv.slop) builds on it, and [its test](../examples/replicated_kv_test.slop) checks whether a single order of calls can explain every answer clients received.

### Exchange owned data between workers

The [first implementation](roadmap.md#m6-send-owned-data-through-a-bounded-queue) uses a local queue and separate child processes. The dispatcher knows who owns each buffer and which jobs still need results. Each child receives an input snapshot.

[M12](roadmap.md#m12-run-the-report-on-supervised-workers) passes batches of `Row` values to long-lived Slop processes. Each worker has a bounded slot. The dispatcher writes directly into that slot and sends only a sequence number and count at handoff. The [measurements](../benchmarks/workers/README.md) cover ordering, queue storage, throughput and peak RSS. Can we generalize this to other pointer-free records without weakening isolation?

A worker can fail after changing a file and before reporting success. Restarting it cannot guarantee that an operation happened exactly once.

## What can wait

- Try consuming closures and scoped iteration before higher-kinded abstractions, active patterns, units of measure or opt-in lazy streams.
- Measure real builds before choosing a persistent language server, another native backend or automatic specialization heuristics.
- Make local packages and worker recovery reliable before a package registry, distribution or live upgrades.

## Where the ideas came from

Rust and Hylo inform ownership and borrowing. C++ and Carbon inform performance and visible costs. Haskell, F# and the ML family inform functions, types and inference. TypeScript inspires narrowing and read-only shapes. Erlang inspires isolation and recovery.

[Seven possible futures](futures.md) explores how those ideas pull against one another. OCaml shows how a module can expose a record while controlling who constructs it. Clojure separates a transformation from where its results go. Its editor workflow and Unison’s definition hashes suggest ways to work on one function at a time. Koka shows how to track which effects a chosen callback needs.

The [Python compiler](../benchmarks/python/slopc.py) is a frozen comparison for the features shared at `f9d9ee0`. Dafny and Verus are verification references. C11 remains the compilation target.
