# Scalar experiment and evaluation

## What runs today

The original scalar lab uses Python and Z3 to verify small functions. To check a call across modules, try [Focus proofs](../tools/focus.md#prove-an-edit). The two tools have different front ends and revision keys. To use the single-function lab below, install the [development dependencies](../docs/development.md#development-setup), then run the following from the repository root.

```sh
.venv/bin/python lab/slop.py examples/mid.slop
```

Expect `{"proved": "mid", "obligations": 4}`. [Try two broken solutions](../docs/development.md#try-a-repair) to see how a counterexample helps with a repair. The remaining `python3` commands on this page assume an active virtual environment. You can also use `.venv/bin/python` explicitly.

The [parser](../lab/scalar.lark) and [checker](../lab/slop.py) handle **one function per file**. The [four contract examples](../examples/README.md#verify-a-contract) and the [negative tests](../lab/test_slop.py) are the conformance set. A working C11 `cc` enables the native test. Without it, that test is skipped. The token-counting experiment may download its encoding tables on first run.

| Supported | Boundaries |
| --- | --- |
| Grouped `u32` parameters, `in`, `mut`, `u32` or `Unit` result | Each argument is a distinct symbolic input. Mutable destinations are assumed disjoint. There are no call sites to check. |
| Optional `requires`, one mandatory `ensures`, `old(name)`, `out` for value results | Contracts lift values into unbounded integers. Literals are decimal `u32` and `u32.max`. No quantifiers or external assumptions. |
| `+`, `-`, multiplication and division by a right-hand decimal literal | Division requires a positive literal. It floors in the logic. In the body all evaluated operands must fit `u32`, so this also matches unsigned machine division. |
| Comparisons, chains, `&&`, `if … then … else …` | Only reached operations must fit. All branches must be well formed. |
| A single result expression or a straight-line block assigning `mut` parameters | A block returns `Unit`. The lab treats whitespace as insignificant, including between assignments. The source formatter convention is one per line. |

The lab has no heap, aggregate types, calls, loops, import system, closure conversion, lifetime checker or proof cache. It cannot check [the pipeline](../examples/pipeline.slop) or [the meter](../examples/meter.slop). These examples describe the proposed language.

### Reproduce a repair against a pinned source

```sh
revision=$(python3 lab/slop.py examples/mid.slop --context | python3 -c 'import json,sys; print(json.load(sys.stdin)["revision"])')
python3 lab/slop.py examples/mid.slop --against "$revision" --body 'lo+(hi-lo)/2'
```

`--context` parses a complete file and prints its goal and source revision. This is a projection for a whole-function edit. It does not validate the body. The digest covers a lab version tag and the source text read with normalized line endings. `--against` rejects a mismatch. The lab never applies an edit, so comparing revisions is optional. A model integration should keep the revision in editor metadata. For the current midpoint file the hexadecimal digest alone costs 33 tokens in each tested encoding, more than the goal itself. No dependency closure or atomic filesystem transaction is simulated.

An error goes to stderr as JSON with nonzero exit. Syntax errors include `where` so you can see whether the line and column point to the original `file` or the replacement `body` from `--body`. Arithmetic sites in a replacement are relative to the candidate. Postcondition errors point to the original contract. Witnesses can differ across solver builds. The checker uses Z3's linear integer solver, seed 0 and a 100,000 resource limit per check. First query the feasibility of the input domain. Then refute violations of each range constraint and the postcondition. Unknown is a failure. `obligations` counts the latter queries, excluding feasibility.

`python3 lab/slop.py examples/transfer.slop --emit-c` runs the proof before writing C11. Inputs and output use `uint32_t`. Range proofs justify using `uint32_t` operands and `UINT32_C` literals without widening every operation. The emitter uses C conditionals for guarded branches. A pure operand of a comparison chain may be re-evaluated. `mut` becomes a writable `restrict` pointer. The foreign caller must supply live, aligned, initialized, exclusively accessible, disjoint storage and must establish `requires`. No runtime checks are inserted. The tests compile with `-O3` and execute edge cases including zero and `u32.max`. They do not prove the emitter correct or measure native performance.

### Inspect the native output

Run `python3 lab/native.py` with GCC, G++ and GNU objcopy. The [experiment](../lab/native.py) compares each generated kernel with the same arithmetic or updates handwritten in C++20. It extracts the nonempty `.text` section from one object per function. On x86-64 with GCC/G++ 15.2.0 and `-O3`, all four pairs had identical instruction bytes. This narrow result checks for code-generation overhead in small leaf functions. It excludes relocation metadata, callers, contract enforcement and any larger workload. Different bytes on another toolchain do not imply a slowdown.

## Source measurements

`python3 lab/tokens.py` encodes each of the four files separately, including the final newline, then sums the counts. It changes one spelling at a time in memory. The abbreviation experiment changes only whole `requires` and `ensures` keywords in code. Longer identifiers, strings and line comments stay untouched. The combined variant applies all four changes. The alternatives are experimental spellings. The parser still uses the original syntax. Counts below use tiktoken 0.14.0.

| Variant | o200k_base | cl100k_base |
| --- | ---: | ---: |
| As written | 180 | 185 |
| Repeat each parameter's type and mode | 192 | 201 |
| Abbreviate `requires` and `ensures` | 180 | 185 |
| Use braces instead of `then` and `else` delimiters | 188 | 193 |
| Space arithmetic operators | 197 | 202 |
| All changes together | 217 | 226 |

This tiny sample favors grouped parameters, compact arithmetic and `then`. The contract keywords tie. Keep the full words for readability. Both tokenizers come from the same family. These numbers say nothing yet about other model families, understanding, repair cost, performance or superiority over another language.

## Tests that could change the design

These are proposed acceptance targets. The [source comparisons and small edit experiments](../benchmarks/README.md) cover only part of this evaluation.

1. **Generation and reading.** Freeze 150 unseen tasks in equal groups of synthesis, local repair and comprehension. Include ownership, parsing, errors, iterator code, arithmetic and state updates. Give at least three model families the same semantics, hidden tests and immutable contracts, matching tools and a language card of at most 2,000 tokens. Compare Rust with Verus and, on matched pure kernels, Dafny. Include syntax-only controls to isolate familiarity. Test whether a model correctly distinguishes a move from a read when both call sites say `f(x)`. Record first-pass parse/type/proof success, comprehension accuracy, repair turns, wall time and all prompt, diagnostic and completion tokens in each model's native tokenizer. Use a common total budget and five attempts. Charge failures the full budget. Target at least 25% lower median tokens on verified generation/repair tasks with no lower solve rate or reading accuracy. Report paired uncertainty and per-family results. If the advantage disappears, revisit the syntax and context protocol. A [first trial](../benchmarks/trials/README.md) with one model family and 94 tasks missed the target. On verified functions all four models solved fewer tasks within five attempts in Slop than in Verus and Dafny, and three of them used more tokens than in either one.
2. **Proof and memory safety.** Mutate contracts, moves, overlapping places, drops, stale summaries, row labels, unproved laws and bounds. Require zero unsound admissions on at least 10,000 adversarial edits and exact agreement with clean builds. Replay proof results in a pinned environment. Compare compiled execution against an interpreter. Before claiming Rust-like guarantees, formalize preservation, progress, exclusivity, initialization, provenance and race freedom for the safe core, and audit the trusted library and foreign boundary.
3. **Native costs.** Compare at least 20 equivalent kernels against optimized Rust and C++ on the same target with matched data, checks, arithmetic semantics, allocation strategy and optimization options. Include positive and failure paths, hot and cold caches, randomized order and repeated trials. Check results first. Report latency distributions, throughput, allocations, peak memory, binary size and build time. Target a runtime geometric mean within 5% of the faster baseline per kernel, flag regressions above 15%, and require zero heap allocations in allocation-free kernels. A throughput target is not a per-program guarantee.

## Build order

This proposed order covers the verifier. See the [project roadmap](roadmap.md) for the separate compiler and tooling milestones. A feature can run in the native subset before the verifier understands it.

The separate [compiler loop proof](building-slop.md#prove-a-real-compiler-loop) checks `end_of`. [Focus](verification.md#what-focus-proves-today) checks calls, disjoint writes and arithmetic for a restricted set of functions. Its optional [proof cache](../tools/focus.md#reuse-proofs-after-an-edit) can reuse a caller's proof when a helper's contract stays the same and its new body passes.

Focus now supports [value payloads and matches on `Result`](verification.md#private-record-invariants), [optional results](verification.md#optional-results), [custom variants](verification.md#user-defined-tagged-unions), [queries on read-only slices](verification.md#read-only-slice-contracts) and [owned integer vectors](verification.md#owned-vectors). A [separate report proof](verification.md#report-storage-and-cleanup) covers three specific vector loops, including cleanup on overflow.

The [checked fold](verification.md#checked-folds-over-borrowed-slices) lowers `sum_even` to one loop, stops at the first error and allocates no intermediate vector.

1. Build on [generic record and variant proofs](verification.md#generic-records-and-variants) to cover more slice element types and monomorphized closures. Extend the [two checked instances](../examples/contracts/generic_first.slop) of `first` to a proof independent of the element type.
2. Extend ownership proofs to nested collections, generated cleanup and individual execution steps. Exercise early returns and aliasing before extending verification to concurrency or raw foreign storage.
3. Run the comparative evaluations before stabilizing surface syntax or adding more abstractions.
