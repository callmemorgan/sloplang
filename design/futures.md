# Seven possible futures for Slop

**What should make a model reach for Slop first?** This thought experiment gives each goal a release to itself. The [roadmap](roadmap.md#milestones-after-m6) pursues all seven. The choices below help us decide what to build first and which costs a program should opt into.

[Compare the paths](#what-each-path-buys) · [See the evidence](#what-the-evidence-can-tell-us) · [Choose a first experiment](#which-way-to-go-first)

## The original brief

**Models are the primary readers and writers.** Slop should keep token costs low for reading and writing while staying easy enough for a person to audit. Programs should be easy to verify formally. The aim is Rust’s memory guarantees, competitive native performance in the C++ and Carbon tradition, and the expressive power of Haskell and F#.

A small language, a rich library and strong editing tools are one way to pursue that brief, yet each piece has a catch. Cheap edits can hide expensive first drafts. A proof can establish the wrong property. A self-hosting compiler can carry its own bugs forward.

Today, the [native compiler](card.md#native-compiler) checks selected ownership rules and uses a [trusted C runtime](../bootstrap/README.md#compiler-boundary). [Verified builds](verification.md#verified-builds) now check calls across files by default in a small subset. General memory safety, verification of arbitrary programs and C++-class speed remain goals.

## One change, seven designs

Take the [sample log](../Makefile) from `make check-apps`. Our earlier experiment kept every request with a status of at least 400. Now change the rule to **only statuses 500 through 599**. The report receives already-decoded records with unsigned status codes, including out-of-range values, and returns the matching durations in order along with their checked sum. A consumer asking only for the sum should be able to skip building the list.

| Input as status / milliseconds | Correct list | Total |
| --- | --- | ---: |
| 503 / 137, 200 / 200, 404 / 53 | [137] | 137 |
| 499 / 2, 500 / 3, 599 / 5, 600 / 7 | [3, 5] | 8 |

In a small Slop program, three plausible edits passed the first row. The second row exposed a missing upper bound.

| Predicate | Tokens¹ | Second total | Scalar proof |
| --- | ---: | ---: | --- |
| `r.status>=500` | 4 | 15 | Counterexample at 600 |
| `r.status/100==5` | 6 | 8 | Pass |
| `r.status>=500 && r.status<600` | 9 | 8 | Pass |

¹ Isolated expressions, exact spelling, `o200k_base`. Unsigned integer division drops the remainder, so exactly the values from 500 through 599 give 5. The division form used fewer tokens than the explicit range on [all eight encodings](../benchmarks/encodings.py).

**Both correct versions compiled to identical machine code.** On x86-64 Linux with GCC and G++ 15.2.0 at `-O3`, the [scalar lab’s C output](../lab/native.py) for both versions and a handwritten C++ range check all produced the same 19 bytes of `.text`. That leaves a real choice between the shorter expression and the one that spells out both limits. Which one do models read more reliably?

The proof covers the equivalent scalar predicate over `u32`. It leaves the native loop, sum, memory use and generated C unproved. One kernel cannot establish general speed or safety.

<details>
<summary>Reproduce the proof and machine code comparison</summary>

After [installing the lab dependencies](../docs/development.md#development-setup), save this function in `build/selected.slop`. The function returns a number because the lab works on scalar integers, and the input can be any `u32`.

```slop
fn selected(status:u32)->u32
  ensures out == (if 500 <= status < 600 then 1 else 0)
= if status>=500 && status<600 then 1 else 0
```

Try the three versions against the same contract. The last command should fail and give 600 as a counterexample.

```sh
.venv/bin/python lab/slop.py build/selected.slop
.venv/bin/python lab/slop.py build/selected.slop --body 'if status/100 == 5 then 1 else 0'
.venv/bin/python lab/slop.py build/selected.slop --body 'if status >= 500 then 1 else 0'
```

To compare the two passing expressions, use GCC, G++ and GNU objcopy. The byte counts and equality can vary with the toolchain and target.

```sh
PYTHONPATH=lab .venv/bin/python - <<'PY'
from pathlib import Path
from native import machine_code
from slop import Check, emit_c

source = Path("build/selected.slop").read_text()
cpp = '''#include <stdint.h>
extern "C" uint32_t selected(uint32_t s) { return s>=500 && s<600; }'''
reference = machine_code("g++", "c++", "c++20", cpp)
for body in (None, "if status/100 == 5 then 1 else 0"):
    job = Check(source, replacement=body)
    job.verify()
    code = machine_code("gcc", "c", "c11", emit_c(job))
    print(len(code), "bytes, matches C++", code == reference)
PY
```

For a separate experiment, insert `requires 100 <= status < 600` just before `ensures` and retry the four-token rule. The proof now assumes validation has already happened. Changing the precondition during the repair would violate the original requirement to handle every unsigned input. The lab cannot yet check callers.

</details>

## What each path buys

| If Slop wins by… | The next big investment | What would wait |
| --- | --- | --- |
| [1. Writing whole programs cheaply](#1-standalone-source) | A compact, predictable source language and small library interfaces | A more capable editing service |
| [2. Making changes cheaply](#2-compiler-guided-editing) | Focus as the main way models work on existing software | New syntax for shorter first drafts |
| [3. Proving what programs do](#3-verified-components) | Module boundaries that carry checked contracts | Broad support for unverified libraries |
| [4. Running close to the machine](#4-native-systems) | Explicit ownership, layout and cleanup | Implicit sharing and automatic history |
| [5. Composing reusable operations](#5-functional-pipelines) | Typed pipelines with precise effects | General-purpose method syntax |
| [6. Keeping old values available](#6-persistent-values) | Immutable collections with shared storage | Optimizing every collection for a single writer |
| [7. Surviving failures](#7-supervised-workers) | Owned messages, bounded queues and supervision | A broader set of pure collection operations |

### 1. Standalone source

A model with a short language card and an ordinary compiler should write the report on the first try. Borrow [Carbon’s emphasis on local meaning](https://docs.carbon-lang.dev/docs/project/principles/low_context_sensitivity.html) and Python’s small, familiar library calls. A helper like `is_server_error(r.status)` saves the model from inventing a predicate, as long as its name is easy to discover and a person can still see what happens at 600.

Compact source can help both writing and reading, yet every fact left out of the code has to come from somewhere else. Too much inference turns a small expression into a search through imports for reviewers and proof tools. Keep safety checks and arithmetic semantics fixed, and try [TypeScript-style narrowing](https://www.typescriptlang.org/docs/handbook/2/narrowing.html#discriminated-unions) before adding more operators.

**Decision test.** Give several model families unseen tasks without Focus. Count reading mistakes alongside tokens and first-attempt passes, and drop any shorthand that saves tokens while increasing retries or hiding an allocation.

### 2. Compiler-guided editing

Give Focus a request to replace the filter and add a library import, and have it return the relevant definitions, the exact proposed patch, any change in effects and the tests that exercise it. Borrow [Clojure’s editor feedback loop](https://clojure.org/guides/repl/enhancing_your_repl_workflow) and [Unison’s distinction between names and definitions](https://www.unison-lang.org/docs/language-reference/hashes/), while keeping ordinary files and strict [revision checks](../tools/focus.md#positions-and-revisions). Recognizing an unchanged definition must never authorize an edit to a different checkout, and running a candidate would still require an explicit action.

The model reads less and a person gets a small diff to review, yet a missing caller, borrow or contract can make that narrow view misleading. Full checks still need the whole program. Better tools can explain a generic call or a conflicting borrow, though they add little to standalone generation or runtime speed. Today Focus can [preview one import and one body together](../tools/focus.md#preview-an-import-and-a-body).

**Decision test.** Change an import and a body together, reject stale edits, and match clean builds and diagnostics. Compare completed repairs against equally good tools for other languages, charging for queries, failed attempts and retries.

**M20 result.** A [proof session](../tools/focus.md#try-several-edits-against-one-revision) can keep a proposed import in view across a failed attempt and its repair. [Three scripted exchanges](../benchmarks/README.md#complete-proof-repairs) cost fewer tokens on all eight encodings, even with full proof details. We still need live model trials.

### 3. Verified components

[M8](roadmap.md#m8-validate-a-status-at-the-module-boundary) uses [OCaml-style private construction](https://ocaml.org/manual/5.3/privatetypes.html) for a validated status type. Callers can read its fields and use [a checked function](../std/http.slop) to create values. Look to [Dafny](https://dafny.org/dafny/OnlineTutorial/guide) and [Verus](https://verus-lang.github.io/verus/guide/) for proving that a caller meets a function’s requirements.

With that range guarantee, the four-token predicate is correct **inside** a function accepting only validated statuses from 100 through 599. The public entry still has to handle 600. Count the cost of that validation and proof when judging the shorter expression.

Contracts spend tokens up front, yet they can replace whole function bodies when a model reasons about a call and give people a stable target to review. Even then, proving a predicate leaves ownership, resource limits and foreign code as separate obligations. Pure functions fit well, while closures, shared state and higher-order effects demand heavier proof machinery. Keep proof work outside ordinary execution.

**Decision test.** Freeze the contract before repair and reject any caller that skips validation. Catch both a bad boundary and a no-op [transfer](../examples/transfer.slop) that preserves the total while moving nothing, and record timeouts and assumptions alongside proofs.

**M16 result.** One unchanged [contract](../examples/contracts/charge.slop) distinguishes an exact charge from a saturated one. Focus finds [a failing input](../tools/focus.md#prove-an-overflow-policy) and replays the checked helper. A separate test runs both bodies on that input.

**M19 result.** The [first-element query](../examples/contracts/first.slop) proves both empty and nonempty cases. Focus finds [two different mistakes](../tools/focus.md#prove-a-slice-read) when the query skips the length check or stays in bounds and returns the wrong element.

**M22 result.** [An optional first element](../examples/contracts/optional.slop) and [a caller](../examples/contracts/first_or.slop) agree on when to use a fallback. Focus catches edits that choose the wrong case or return the wrong value inside `Some`.

**M23 result.** Focus checks [two calls to the same generic helper](../examples/contracts/generic_first.slop) at different widths. A [successor edit](../tools/focus.md#prove-a-generic-function) that works at one width fails at the other.

**M24 result.** The [distance contract](../examples/contracts/distance.slop) catches a [saturating edit](../tools/focus.md#prove-a-signed-distance) that loses the error at the smallest signed input.

**M28 result.** [The classifier and its caller](../examples/contracts/reading.slop) agree on a signed threshold. A [one-character edit](../tools/focus.md#prove-a-custom-variant) gives a witness with both the case and the failing value.

### 4. Native systems

Let one owner reuse a bounded input buffer, borrow each record only for the duration of a single step, stop on overflow and release storage on every normal exit. Draw on [Rust borrowing](https://doc.rust-lang.org/book/ch04-02-references-and-borrowing.html), [Hylo’s parameter modes](https://docs.hylo-lang.org/language-tour/functions-and-methods) and [C++ resource management](https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines#Rr-raii).

Explicit moves and lifetimes cost model tokens, yet they show reviewers where mutation happens and help a verifier rule out conflicting writes. Contiguous storage improves locality, though long-lived captures and shared pipelines get harder. Pushing the low-level work into C can make Slop source look simpler while enlarging the trusted implementation.

Hylo’s `set` offers a way to fill an empty output slot without inventing a dummy record. Before adding a new parameter mode, compare it with returning a record by value. If the compiler already eliminates the copy, the simpler return is worth keeping.

**Decision test.** Run the sum alone on growing streams, and compare peak memory, allocation count and throughput against equally checked Rust and C++ loops. Reject stale views and conflicting writes, and fail any fast result with different overflow behavior.

**M17 result.** The [pipeline](../examples/pipeline.slop) can read part of a vector without allocating another one. The [overlapping-window comparison](../benchmarks/iteration/README.md#borrowing-overlapping-windows) counts the extra storage requests when the caller asks for copies.

**M29 result.** [Binary copies](../examples/copy_file.slop) release each input chunk before the next read. [All 18 runs](../benchmarks/README.md#copying-binary-files) matched the original bytes, including copies of a 128 MiB file under a 16 MiB address-space limit.

**M30 result.** [The publication checks](verification.md#publishing-a-new-file) cover short writes, cleanup and the difference between a definite failure and a lost rename reply. They assume a trusted local Linux directory and a successful open.

**M31 result.** [File inspection](../GUIDE.md#inspect-a-file-or-link-on-linux) keeps an open file or link stable when another process replaces its name. A bounded read lets a program check and use the same bytes. Concurrent writes can still change the file during a read.

**M32 result.** [Text](card.md#validated-utf-8) checks UTF-8 once and shares the original bytes across slices. [The verification job](verification.md#utf-8-and-text-slices) checks that the boundaries preserve whole Unicode scalar values.

**M33 result.** [The streaming checker](../GUIDE.md#validate-utf-8-in-chunks) releases each chunk while preserving the original offset of an unfinished scalar. The compiler now lets flat records of numbers and booleans cross a scratch boundary.

### 5. Functional pipelines

Write the filter and projection once, then either collect the durations or add them. Combine [F# pipes](https://learn.microsoft.com/en-us/dotnet/fsharp/language-reference/functions/#pipelines), [Haskell constraints](https://www.haskell.org/tutorial/classes.html), [Clojure transducers](https://clojure.org/reference/transducers) and [Koka’s polymorphic effects](https://koka-lang.github.io/koka/doc/book.html#sec-polymorphic-effects). Pipes keep the steps readable, and a reusable transformation lets the caller choose where results go.

In a small Clojure and Slop experiment under the earlier rule, both versions agreed on the list and total across 100 batches of already-decoded records. Slop used a generic function with two named callbacks, and the compiler at the time charged both collection and summation for allocation and state. [M7](roadmap.md#m7-check-callback-effects-at-each-call) now lets a pure sum use the same helper without those permissions. [M9](../benchmarks/iteration/README.md#allocation-checks) measures allocation calls for the sum and the collection separately.

Repeated pipelines get shorter, while generic error messages can grow much longer. Pure steps make good proof units, yet combining loops must preserve effect order and early exits. Captures still have to respect loans, and specializing every combination may grow binaries.

For this report, passing the collector explicitly shows a model exactly which function will run. [Protocols](https://clojure.org/reference/protocols) could let new types supply their own collectors, and [multimethods](https://clojure.org/reference/multimethods) could pick one from the input values at runtime. Both add work for a reader tracing effects. Try the explicit function first.

**Decision test.** The same operation should accept both a pure sum and a stateful collector, with the sum needing neither allocation nor mutation permission for its callback. A printing callback in a pure context must fail. Compare allocations and speed against the handwritten loop.

**M13 result.** [An inline selector](../examples/threshold.slop) can capture an immutable cutoff. The [comparison](../benchmarks/iteration/README.md#capturing-a-threshold) checks the sum and overflow position against a loop. It also shows how repeating a callback can reverse a token saving.

**M14 result.** [Fallible addition](../examples/sum_even.slop) can return the original row of a failed sum through an explicit error conversion. The [scalar and indexed comparisons](../benchmarks/iteration/README.md#choosing-an-overflow-policy) show how imports and conversion affect the token cost.

**M15 result.** [A filter](../examples/stream.slop) can feed a fold or a collector directly. The [controls](../benchmarks/iteration/README.md#filtering-without-an-intermediate-vector) separate the cost of the filter from the extra call used to label an error.

**M18 result.** The [first-element query](../examples/pipeline.slop) now says `T:Copy`. A caller can see that the helper copies an element. The compiler [rejects](../bootstrap/test_copy.py) even an opaque record containing a handle.

**M21 result.** [`at_row`](../examples/row_error.slop) keeps the original error and its position. On the [same input](../benchmarks/iteration/README.md#keeping-the-error-and-its-row), the helper and a handwritten `match` took similar time. Both preserved the first failing row.

**M25 result.** The [checked folds](verification.md#checked-folds-over-borrowed-slices) have a proof for arbitrary valid input lengths. The first overflowing row keeps its index even when earlier rows failed the filter.

**M26 result.** A [local match](../examples/adjust.slop) can start from a default or a present reading. It can also [log a missing value](../benchmarks/iteration/README.md#binding-a-match-result) without running that code for present readings.

**M27 result.** The [same contract](../GUIDE.md#use-a-match-in-an-expression) passes when the checked sum uses a match directly as its left operand. The [comparison](../benchmarks/iteration/README.md#binding-a-match-result) includes the cost of that edit.

### 6. Persistent values

In [Clojure’s terms](https://clojure.org/about/state), the report has a stable identity, while the old 190 ms result and the new 137 ms result are two distinct values. Ordinary copies are enough to keep both around. [Persistent collections](https://clojure.org/reference/data_structures) could share unchanged parts, and [transients](https://clojure.org/reference/transients) could build a new value under exclusive access. The key design choice is whether every collection supports this or callers opt in through a library.

Models can describe changes as small updates, and reviewers can compare both versions side by side. Stable values make earlier state easier to reason about, yet shared nodes still need a lifetime policy. Retained memory, extra indirection and cleanup can dwarf the apparent cost of a one-line update, and a changed filter may invalidate every result anyway.

**Decision test.** Compare a shared map against copying and against replaying edits on a fixed baseline. Measure both one-record corrections and full refilters, including peak and retained memory after old versions are dropped. Keep unique ownership as the default if sharing only pays off on history-heavy workloads.

**M11 result.** [Shared pages](card.md#immutable-versions) save space over copies when many small edits coexist. [Replay](../benchmarks/history/README.md) used even less space for those edits. After a refilter, replay still had to keep the original data. Ordinary collections still have a single owner. Programs can opt into a history when they need it.

### 7. Supervised workers

Split a large report into bounded chunks, transfer each owned batch to a worker and combine the results in input order. Use [Erlang/OTP supervision](https://www.erlang.org/doc/system/sup_princ.html) to contain failure. A supervisor can replace a worker, yet repeating a completed batch could count the same 137 ms twice. The [test runner](../tools/testing.md#supervision-and-retries) already makes retries an explicit choice.

Small message handlers are easy to generate and test on their own, yet reading one handler cannot tell you what happened across retries. Protocols, cancellation and scheduling add to both the proof and runtime burden. Moving owned batches helps isolation, and passing a borrowed view to a longer-lived worker must fail.

One useful rule from [Clojure’s atoms](https://clojure.org/reference/atoms) is to keep any computation that might repeat free of side effects. A worker can safely sum a batch twice. Adding both results to the published total would double-count it.

**Decision test.** Stop one worker after it publishes a result and before it replies. Its sibling must still finish, and the system must report the uncertain outcome without blindly replaying the write. Check cleanup on cancellation, queue memory and throughput against the sequential implementation.

**M12 result.** [The dispatcher](../examples/workers.slop) keeps the sibling's answer and labels the missing acknowledgement as uncertain. A [separate list consumer](../examples/worker_filter.slop) commits only confirmed selections. The [benchmark](../benchmarks/workers/README.md) shows why the direct loop remains useful for small batches.

## What the evidence can tell us

These controls come from the version with [separate library roots](../bootstrap/README.md#standard-library-root), identified by the compiler source digest below. Every figure counts text including whitespace, and leaves out model reasoning, task instructions, retries and test outcomes.

| Question | What we measured on `o200k_base` | Limit |
| --- | --- | --- |
| Is the compiler getting smaller? | 90,044 tokens at [`ccbdbb0`](https://github.com/callmemorgan/sloplang/commit/ccbdbb0dfd79710c3922ae3d863a767bc9cbb3ee) to 91,313 in this build, counting each Slop source file separately | New features change the workload. The [Python comparison](../benchmarks/README.md) is frozen at an older feature set. |
| Does concise syntax help? | Expanding braced guards, grouped match arms and direct constructor comparisons took 94,868 tokens versus 91,268 as written | One joined input has different token boundaries. Both compilers generated identical C for the live compiler. |
| Does Focus reduce edit traffic? | Whole files plus replies took 1,465,739 tokens versus 246,985 for compact Focus across 644 compiler functions | Each request returned the original body. This says nothing about how many real repairs would succeed. |

The syntax difference was **3.8–4.8%** across eight tokenizers. The compact edit control saved **82.9–83.6%** on the compiler and **80.0–80.8%** on 52 app entry functions. The percentages use different baselines and cannot be added.

In the [blind Blood comparison](../benchmarks/blood/README.md#blind-confirmation-with-every-timed-output-checked), Slop matched 28 of 30 workflows and reached 70% of Blood’s speed on 25 across every input group. Because the five Slop applications share a C runtime, a CLI comparison cannot establish language-wide performance or Rust-level safety.

<details>
<summary>Reproduce the three token controls</summary>

Use the [benchmark dependencies and optional tokenizers](../benchmarks/README.md#how-to-reproduce). The joined Slop compiler source had SHA-256 `38d30548e3f470d77496620a5ca6468425a2cd33739ec966e8146a801f5591ad`. Expect different numbers after source changes.

```sh
.venv/bin/python -m benchmarks.tokens --against ccbdbb0 --extended --unigram
.venv/bin/python -m benchmarks.features --compiler-syntax --check --extended --unigram
.venv/bin/python -m benchmarks.edits --check --extended --unigram
.venv/bin/python -m benchmarks.edits --files apps/*.slop --root . --check --extended --unigram
```

</details>

## Which way to go first

**Start with a compiler-guided edit against a fixed contract.** [Try the report repair](../tools/focus.md#prove-an-edit) with a proposed import and body, inspect the resulting effects and ask for a counterexample when the verifier finds one. An edit must never quietly weaken its own contract.

Keep plain source usable without an editing service. Default to one owner and opt into shared versions only where keeping history pays off. Keep supervision in libraries so a single-threaded filter can run without a scheduler.

[M7 through M12](roadmap.md#milestones-after-m6) use the same report to test callback effects, module boundaries, pipelines, cleanup, shared history and supervision. The [seven goals](roadmap.md#how-we-judge-progress) give us a way to assess each result.

Ask a model to introduce a checked helper for the new status rule, import it and update both consumers. Judge the run against three separate questions.

1. **Can models write and read it unaided?** Start from a blank file with a language card. Separately ask models to predict the boundary results and name which inputs a function can mutate.
2. **Does Focus help on an existing program?** Compare ordinary editing tools against Focus on the same change. Count every token through the first correct solution, including diagnostics and retries, and charge failures the full budget. Have a person check the proposed patch to make sure the goal did not shift.
3. **Would a model choose Slop?** Offer comparable tools, examples and budgets for Slop and familiar alternatives, rotate the order, and let the model choose on unseen tasks. Track both its choice and whether its solution works. Because familiarity can sway preference, keep the assigned-language trials as a control.

- If Focus only beats whole-file prompts, improve the source language or prove a tooling advantage against a stronger baseline.
- If a shorter pipeline adds hidden allocations or changes which error happens first, keep the explicit loop.
- If the proof accepts the wrong behavior, tighten the specification before optimizing the repair.

Use the [evaluation plan](lab.md#tests-that-could-change-the-design) to judge the result. Its proposed model target is at least 25% fewer median tokens for verified generation and repair, with no drop in solve rate or reading accuracy. Track time, memory and proof failures separately, since a win in one category cannot make up for a safety failure in another.
