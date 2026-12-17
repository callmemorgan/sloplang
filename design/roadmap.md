# The Sloplang roadmap

**Slop now uses its own unions for [syntax](../compiler/node_kinds.slop) and [types](../compiler/types.slop).** The [compiler core](../bootstrap/README.md#measuring-the-compiler-core) passed the 95% Slop milestone. Ordinary programs have checked integers, [records that own their data](../examples/deltas.slop) and named [file traversal options](../std/tree.slop). The compiler now runs [Focus](../tools/focus.md) itself. [The native runner](../tools/testing.md) isolates test processes and distinguishes failures, deadlines and crashes. Supervised parallel testing is now in place. Vectors can own [nested rows](../examples/transpose.slop) and generic records. [Focus follows callers across imports](../tools/focus.md#follow-callers-across-files). Native builds can now [reuse checked functions across processes](../bootstrap/README.md#persistent-native-cache).

Take one small edit to the [worker example](../examples/reply.slop). Add `Cancelled` to `Reply`. Run `./slop focus Reply --file examples/reply.slop --matches` to find the missing case in `show`. Use `--with-callers` on `show` to see how `main` uses it. A test still needs to check that the program prints `cancelled`.

[First engineering tasks](building-slop.md) · [Eventual feature set](feature-map.md) · [What compiles today](card.md#native-compiler)

## Where we are today

Slop can build itself from a [checked C snapshot](../bootstrap/snapshot/) without Python. Both ordinary programs and the compiler support generic records, tagged unions, functions and exhaustive `match`. [Function lookup](../compiler/locations.slop) returns `Option[NodeId]` so the compiler has to handle a missing declaration. The [checker](../compiler/check.slop) records when to insert `self` so the C generator follows its decision.

[Focus](../tools/focus.md) can list callers, explain an expression's type, find affected matches and check a replacement in memory across a program's imports. [Compact mode](../benchmarks/README.md#shorter-syntax-and-compact-focus) shortens large type declarations for the reader while the compiler still checks the complete source. [Native editing sessions](../bootstrap/README.md#compiler-edit-sessions) can reuse unchanged functions in both Slop's compiler source and ordinary programs with imports. [Five tools](../apps/README.md) exercise file traversal, streaming, text processing and JSON. A [WASI target](../bootstrap/README.md#webassembly) supports a smaller set of services.

[The scalar lab](lab.md) proves four small programs. Separate [compiler proofs](building-slop.md#prove-a-real-compiler-loop) cover the first delimiter scan, decimal handling, tokenizer progress and [two optimization rules](../bootstrap/README.md#runtime-checks) at two target widths. The native compiler still relies on runtime checks. Compiler correctness, general memory safety and broad performance claims remain open goals.

## Proposed priorities

| Order | Deliverable | What makes it worth shipping |
| --- | --- | --- |
| 1 | [Reliable repair tests](building-slop.md#1-check-the-behavior-of-a-repair) and [useful errors](building-slop.md#2-give-the-model-one-actionable-error) | **Implemented.** Six seeded bugs have behavioral checks. Diagnostics locate type errors and name missing cases. |
| 2 | [Use unions inside the compiler](building-slop.md#3-let-the-compiler-use-its-own-unions) | **Implemented.** A fresh build and a Python-free upgrade from `d2a9950` emit identical final C. |
| 3 | [A source outline tool](building-slop.md#4-ship-the-first-standalone-source-tool) | **Implemented.** A regular Slop program reads stdin and lists functions using the compiler's tokenizer, with no special privileges or custom C wrapper. |
| 4 | [Typed compiler data](building-slop.md#5-replace-fragile-compiler-representations) and [local modules](../bootstrap/README.md#local-modules) | **Implemented.** The call checker rejects a byte offset in place of a node ID or child index. Programs share the tokenizer and span types. Diagnostics name the original file. |
| 5 | [Ownership, generics and typed errors](feature-map.md#core-language-and-standard-library) | **Implemented for finite ownership trees.** Built-in `Result`, `?`, `ByteVec` owners, owner parameters, disjoint writes, callbacks and effects work in ordinary programs. [User-defined generics](../bootstrap/README.md#generics) support ordinary values and owners in records and functions. The compiler uses [typed vectors](../compiler/host_state.slop) for syntax nodes, symbols, bindings and generic declarations. Records can own vectors, byte buffers and other owning records. Vectors can own those same types. Ordinary union payloads still require copyable values. |
| 6 | [Focus written in Slop](feature-map.md#what-i-want-while-writing-slop) | **Implemented.** The native compiler runs [Focus](../tools/focus.md). Edit checks, type queries and C generation share the same checker. `make check-focus` compares edits with clean builds. |
| 7 | [A supervised test runner](feature-map.md#three-projects-that-test-the-design) | **Implemented.** [Run independent tests in parallel](../tools/testing.md#parallel-runs). A failed worker leaves its sibling running. Retries require an explicit opt-in for each test. |

**What can move in parallel?** Extend the proof jobs and explore how to reuse functions safely after changes in imported modules. Today a changed dependency triggers a full check. Use `make check-cache` to compare edits with clean builds. Keep ordinary builds independent of the proof tools.

## How we choose features

- **Model efficiency.** Count file reads, generated code, diagnostics and retries on working fixes. Charge failures to the budget. Match tool quality across languages. A shorter file alone says little about task success.
- **Safety.** Keep tests for code that must fail. Record which facts are proved, checked at runtime, assumed or open. A reproducible compiler can reproduce the same bug.
- **Cost.** Report allocations, copies and hidden work. Test a real compiler workload and an unrelated program on each supported target. Keep small commands independent of the solver and scheduler.
- **Scope.** Pick a library or tool when a new language rule adds no safety or expressiveness. Run the [evaluation plan](lab.md#tests-that-could-change-the-design) before making broad claims.

The [feature map](feature-map.md) links our functional language goals, TypeScript-style narrowing and read-only records, and Erlang-style fault isolation to the programs that will use them.
