# What Slop should grow into

The [roadmap](roadmap.md) sets priorities. This describes where Slop is headed, while the [native card](card.md#native-compiler) lists the working syntax the compiler accepts today. For semantics, see the [language design](language.md).

## What I want while writing Slop

Suppose we add `Cancelled` to [`Reply`](../examples/reply.slop). An editor should be able to walk me through the change without handing me an entire repository.

| My question | What the tools should return |
| --- | --- |
| What can I use here? | The expected type, visible bindings, valid constructors, available methods, ownership state and permitted effects. One tested example from this compiler version. |
| What did I break? | All affected matches, public signatures and tests, including other files. Separate a missing match case from a branch that tests have yet to cover. |
| Why did this fail? | A stable error code, file and byte range, expected and actual types, and the smallest useful witness or related declaration. For a moved value, point to the move. |
| What can I change safely? | A revision-bound body or expression, direct signatures and relevant contracts. Let me expand one dependency at a time. Changing the public union is an explicit interface edit. |
| How do I know I'm done? | A reviewable diff with separate results for translation, selected tests, clean rebuild and proofs. Show skipped checks, remaining assumptions and untested paths. |

A thin command-line tool and an editor should ask the **same compiler** these questions. Keep the machine-readable response versioned. Render a short human explanation or a compact model prompt from the same facts. When a fact is unavailable, say so explicitly. A tool can diagnose unfinished code while still rejecting incomplete expressions in a runnable program.

### How to get there

1. **Start with existing tools.** Focus now lists direct and transitive callers across imported files and shows relevant public types and signatures. Add a way to list the syntax supported by the installed compiler and small runnable examples tied to real tests. A model should be able to find out whether a construct can run, only parses or belongs to the proof lab.
2. **Make ordinary edits predictable.** Preserve comments and file positions. A formatter should produce the same output on a second pass. Renaming a local must leave unrelated names and strings untouched. Offer a diff before writing.
3. **Share a checked representation.** Resolve names, types, implicit arguments and effects once. Give each use a source location. Let the emitter, proof exporter and editor consume that decision. A syntax-only view should label unresolved references.
4. **Keep [native Focus](../tools/focus.md) in step with the compiler.** `make check-focus` compares read-only views against the [Python tool](../tools/focus.py) on every compiler function. It also compares valid and invalid edits with clean compiles. The [native tests](../tools/test_native_focus.py) cover stale revisions, repeated text, changed dependencies and edits that escape the requested scope.

## Core language and standard library

| Area | Build toward | First useful exercise |
| --- | --- | --- |
| Data | Named records, tuples, distinct IDs, nested sums, immutable field reads and updates. Allow `match` wherever a result is expected. | A diagnostic includes a file, a byte span, a reason and an optional related location. |
| Types | Local inference with explicit function boundaries. Generic records, sums and functions. [Equality for plain values](language.md#native-guards-shared-arms-and-equality). Coherent traits remain a goal. | Share one `Result[T,E]` between tokenizer, parser and checker. An index and a byte offset remain distinct after specialization. |
| Errors | `Option[T]`, `Result[T,E]`, exhaustive matches and `?` with a visible error type. | A parser helper propagates a failure with its original span. An early return releases every initialized owner once. |
| Access and storage | Move by default, explicit copies, scoped `in` and exclusive `mut`, checked slices, deterministic cleanup and disjoint field access. | Grow a diagnostic buffer. Reject reading an old view after growth, use after move and overlapping writes. |
| Collections | [`Vec[T]`](card.md#growable-vectors) and owned byte buffers work today. Extend them with fixed arrays, maps, sets and arenas with typed handles. Keep raw bytes distinct from validated UTF-8. | [Generic declaration IDs](../compiler/templates.slop) now use `Vec[NodeId]`. The [compiler tables](../compiler/host_state.slop) now use typed vectors. Measure allocations and copies as they grow. |
| Modules | Explicit imports and visibility, stable symbol identities, reproducible local builds and dependency locks. Add publishing once local packages work. | Reuse one tokenizer in two programs without concatenating source by hand. |
| Functional programming | Strict evaluation, scoped lambdas, pipes, folds, composition, explicit captures and opt-in lazy streams. | Compile [`sum_even`](../examples/pipeline.slop) to a single loop. Check short-circuiting and zero intermediate allocations. |
| Read-only shapes | Narrow tagged values on stable paths. Accept a record with extra fields through a compatible read-only view. | Read a `span` from both a token and a diagnostic. Reject mutation through that view. Show any copying or allocation. |
| Effects | Declare I/O, allocation, synchronization, suspension, foreign calls and possible divergence. Track writes separately. Include callbacks and cleanup. | Prove that a tokenizer call cannot write a file or allocate, including work delegated to helpers. |
| Arithmetic and proofs | Fixed widths, explicit overflow policies, mathematical contracts, loop invariants, termination and counterexamples. | Reject a bad byte range on the actual target width and explain the input that fails. |
| Systems programming | Predictable layouts at explicit C boundaries, static dispatch, specialization, explicit allocation and a cost report. | Export a checked byte-scanning kernel. Report copies, indirect calls, runtime checks and unknown costs. |
| Everyday programs | Standard streams, arguments, files, paths, deterministic formatting, clocks and a small set of codecs. | Run a cross-file source query that emits stable JSON. Handle a read error without losing the path. |

### Decisions to make before these features meet

- **What does a short name mean?** [Local modules](../bootstrap/README.md#local-modules) bring constructors into scope with their type and reject import conflicts. Before introducing a prelude `Ok`, decide how to qualify competing constructors so an existing `Ok` in `Reply` cannot silently change meaning. Preserve explicit full-arity calls and require both sides to opt into `self`.
- **What keeps bytes alive?** Today's runtime keeps source storage alive for the whole compilation. A [byte view](../bootstrap/README.md#storage-and-borrowing) protects its owner until the end of the block. Extend this rule to general containers. Keep borrowed values out of stored records and out of suspended tasks.
- **What does a record promise?** Use nominal types for identities and checked invariants. Introduce structural compatibility only for read-only requirements. Field order in a larger record must not imply a compatible C layout.
- **When can the optimizer trust a claim?** The native subset checks arithmetic at runtime with [specific proved exceptions](../bootstrap/README.md#runtime-checks). The [proof target](verification.md) rejects unproved direct operations. Keep the distinction visible during migration. Only a proved claim with valid dependencies can justify removing a runtime check.
- **How much machinery runs by default?** A byte scanner should link without a scheduler, garbage collector, package service or solver. Work requiring those services must be visible in the build or the program.

### Three projects that test the design

**A symbol table in Slop.** The [local bindings](../compiler/host_symbols.slop) now use a vector of names, types and mutability flags. The [syntax tree](../compiler/host_state.slop) also uses typed IDs, child-list offsets and file spans. Native Focus reads these tables directly.

**A safe transfer.** Make [`transfer`](../examples/transfer.slop) callable from an ordinary program. Reject two writes to the same balance. For disjoint balances, show the total is preserved on success and an insufficient balance cannot silently wrap. Keep a clear boundary between proving a precondition at the call and checking untrusted inputs at runtime.

**A small inventory report.** Read item names and quantities from stdin. Group duplicate names, report malformed lines by number, handle overflow and print results in a stable order. This tests parsing, storage, errors, iteration and output without favoring compiler code. Compare with a straightforward Python implementation using the same inputs and failure cases.

## From a command to a resilient tool

The [test runner](../tools/testing.md) now implements these four stages with native subprocesses on Linux. General typed mailboxes remain a design goal. Keep process scheduling, mailboxes and supervision in an optional library. The type system supplies ownership transfer, isolation rules and checked message types. An ordinary error reply, a timeout and a worker dying before it replies need different outcomes.

1. **Serial.** Run named tests on pinned inputs. Capture output, failures and timing. A failed test and a crashed runner have separate outcomes.
2. **Isolated.** Give each worker owned input or an immutable snapshot. Send typed replies. Reject scoped loans crossing the boundary. Limit queued work and define cancellation, timeouts and backpressure.
3. **Supervised.** Stop one worker after it starts a task. Its sibling must finish. Bound restarts, identify abandoned requests and report whether a result was lost. Retry only work explicitly known to be safe to repeat.
4. **Parallel.** Compare serial and parallel diagnostics after deterministic ordering. Measure throughput and peak memory. Keep the simpler execution path available.

Distribution, live upgrades and transparent remote calls need their own failure model. A local worker restart does not provide exactly-once delivery.

## What can wait

- **After ordinary generics and closures.** Higher-kinded abstractions, indexed types, generalized computation builders, active patterns, units of measure and guaranteed tail calls. First demonstrate an application that simpler code handles poorly.
- **After measuring real programs.** Reuse after edits to imported modules beyond the current [persistent cache](../bootstrap/README.md#persistent-native-cache), a persistent language server, an alternate native backend, vector intrinsics and automatic specialization heuristics. Start with the C11 backend and check cache results against clean builds.
- **After local tooling works.** A package registry, distributed runtime and a cross-language edition of Focus. Each is useful on its own, and none should hold up reliable local editing.

## Where the ideas came from

Rust and Hylo inform ownership and borrowing. C++ and Carbon inform performance and visible costs. Haskell, F# and the ML family inform functions, types and inference. TypeScript inspires narrowing and read-only shapes. Erlang inspires isolation and recovery.

The Python compiler is a frozen comparison for the features shared at `f9d9ee0`. Dafny and Verus are verification references. C11 remains the compilation target.
