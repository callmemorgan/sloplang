# The Sloplang roadmap

**Make the next repair easier.** The [behavioral tests](../benchmarks/README.md#repair-scoring-and-behavioral-checks) cover six compiler bugs, and the compiler uses its own tagged unions. Next, improve the errors that guide a repair and build a standalone source outline tool.

Take one small edit to the [worker example](../examples/reply.slop). Add `Cancelled` to `Reply`. Good tooling should flag every `match` missing a case, show the related definitions together and check that the program prints `cancelled`. We want that same workflow for changing the compiler itself.

[First engineering tasks](building-slop.md) · [Eventual feature set](feature-map.md) · [What compiles today](card.md#native-compiler)

## Where we are today

Slop can build itself with a C11 toolchain. Python and Lark can supply the first build through the [v1 bridge](../bootstrap/bridge/). Both ordinary programs and the compiler support tagged unions and exhaustive `match`. The [checker](../compiler/check.slop) now records when to insert `self` so the C generator follows its decision.

[Focus](../tools/focus.py) can check a replacement without changing a file. [The scalar lab](lab.md) proves four small programs. The native compiler still relies on runtime checks. Compiler correctness, general memory safety and matching Rust or C++ speed remain open goals.

## Proposed priorities

| Order | Deliverable | What makes it worth shipping |
| --- | --- | --- |
| 1 | [Reliable repair tests](building-slop.md#1-check-the-behavior-of-a-repair) and [useful errors](building-slop.md#2-give-the-model-one-actionable-error) | Catch broken fixes while accepting different valid solutions. Show the exact location and the missing case or type. |
| 2 | [Use unions inside the compiler](building-slop.md#3-let-the-compiler-use-its-own-unions) | **Implemented.** A fresh build and a Python-free upgrade from `d2a9950` emit identical final C. |
| 3 | [A source outline tool](building-slop.md#4-ship-the-first-standalone-source-tool) | A regular Slop program reads stdin and lists functions using the compiler's tokenizer, with no special privileges or custom C wrapper. |
| 4 | [Typed compiler data](building-slop.md#5-replace-fragile-compiler-representations) and local modules | Swapping a node ID and a byte offset fails to compile. Diagnostics name the original file in multi-file programs. |
| 5 | [Ownership, generics and typed errors](feature-map.md#core-language-and-standard-library) | Move one growing compiler table from C into Slop. Reject stale views and conflicting writes. Clean up on early returns. |
| 6 | [Focus written in Slop](feature-map.md#what-i-want-while-writing-slop) | Share one checked program for editing, type queries and code generation. Match a clean rebuild after each accepted edit. |
| 7 | [A supervised test runner](feature-map.md#from-a-command-to-a-resilient-tool) | A failed worker leaves its sibling running. The caller learns which job was interrupted without blindly repeating side effects. |

**What can move in parallel?** The outline tool needs the tokenizer and input, so it can start ahead of a full module system. Caller lookup can land in today's Focus tool before the Slop port. Begin [the first proof](building-slop.md#prove-a-real-compiler-loop) on one compiler loop while the larger type system grows.

## How we choose features

- **Model efficiency.** Count file reads, generated code, diagnostics and retries on working fixes. Charge failures to the budget. Match tool quality across languages. A shorter file alone says little about task success.
- **Safety.** Keep tests for code that must fail. Record which facts are proved, checked at runtime, assumed or open. A reproducible compiler can reproduce the same bug.
- **Cost.** Report allocations, copies and hidden work. Test a real compiler workload and an unrelated program on each supported target. Keep small commands independent of the solver and scheduler.
- **Scope.** Pick a library or tool when a new language rule adds no safety or expressiveness. Run the [evaluation plan](lab.md#tests-that-could-change-the-design) before making broad claims.

The [feature map](feature-map.md) links our functional language goals, TypeScript-style narrowing and read-only records, and Erlang-style fault isolation to the programs that will use them.
