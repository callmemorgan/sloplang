# Proofs and model edits

This document proposes how verification could work across functions. Today [the scalar lab](lab.md) checks one function per file. [Focus](../tools/focus.md) checks edits through C generation, and [separate proof jobs](../GUIDE.md#verification-experiments) cover specific compiler operations. The native compiler rejects source contracts.

## What a contract means

The scalar lab can prove the body of [`transfer.slop`](../examples/transfer.slop) today. Checking its callers is [proposed work](roadmap.md#check-a-contract-where-a-function-is-called).

For a terminating function, every well-typed input satisfying the precondition must reach a result that satisfies the postcondition. This includes early `Err` returns. The proposed verifier would also check access rights, cleanup, type invariants, bounds and each machine operation. A result can be safe and still fail its contract.

```slop
fn transfer(mut src dst:u32,n:u32)->Unit
  requires n <= src && dst+n <= u32.max
  ensures src == old(src)-n && dst == old(dst)+n
= {
  src = src-n
  dst = dst+n
}
```

Reason about a call as a pure state transformation. At entry call the values `s0,d0,n`. Prove the two destinations denote disjoint initialized storage, then prove `n <= s0` and `d0+n <= 4294967295`. In the body, `s1 = s0-n` and `d1 = d0+n` are mathematical equations with separate range obligations. At exit substitute `s1,d1` for `src,dst` and the entry values for `old`. No other caller-owned storage can change in this fragment. The implementation can still write two registers or memory locations in place. Calling with the same cell twice would invalidate that proof.

- Omitted `requires` means true. Multiple clauses conjoin. Omitted `ensures` establishes only type, invariant and frame guarantees. Record this as **safety only**. A satisfiable precondition does not prove a useful specification. Warn on tautologies, try simple mutations and report surviving alternatives. Strengthening a precondition requires checking all callers.
- Specifications are total, side-effect-free and erased after verification. Integers lift to mathematical integers. In this profile logical `/` and `%` require a positive literal divisor. Logical division rounds down and `x%d` equals `x-d*(x/d)`, so the logical remainder is nonnegative. Use an explicit truncation function to describe signed machine division when inputs may be negative. `old(place)` is an entry snapshot in postconditions. `out` is the returned value. Implication and Boolean connectives guard partial accesses, so well-definedness is proved only on the paths evaluating them.
- A record's `where` clause is a construction and visibility invariant. Open it only under exclusive access. Re-establish it before exposing the record, borrowing the whole record, invoking an observer or leaving via any exit. An error result does not roll back earlier writes. The [meter example](../examples/meter.slop) computes its fallible value before the first write and explicitly promises unchanged state on error.
- The total proof profile accepts deterministic code with a finite value model, exclusive state, local computation and verified callees. In that profile there is no ambient I/O, allocation, synchronization, suspension, unproved foreign dependency or divergence. The wider language still requires static type, ownership and machine-safety checks. Resource exhaustion and hardware faults are outside the functional theorem.

## Small proof core

The following rules describe the proposed verifier. The native [disk cache](../bootstrap/README.md#persistent-native-cache) stores generated C and information for rechecking functions. It stores no proofs.

Elaborate pipes, operator resolution, `?`, pattern matches, closures and trait calls **before** generating obligations. Use a typed control-flow graph with explicit values, branch conditions, call contracts, initialization state, loans, assignments, drops and returns. Keep a mapping to source spans. No solver search for missing program types.

For path facts `P`, entry and type facts `D`, and goal `G`, first require satisfiability of the entry domain. A proof query asks whether `D && P && !G` is satisfiable. Unsatisfiable discharges that goal. A model supplies a witness. Unknown, unsupported logic or resource exhaustion leaves an open obligation. An open range, bounds, divisor, conversion or disjointness obligation rejects the program in every profile. No implicit trap or runtime fallback exists. Choose explicit fallible arithmetic, `get` or a checked conversion and handle its result. For overlapping places, restructure the call or prove separation first. A call may assume a postcondition only after proving the precondition. Check both branches for static errors even when a branch is unreachable.

| Construct | Verification condition or transfer |
| --- | --- |
| `if b then t else f` | Prove the test is defined. Check arms under `P && b` and `P && !b`. Join initialized places by intersection and keep only compatible loan states. |
| `a+b:T` | Prove `T.min <= a+b <= T.max` before using the exact sum. A later subtraction cannot excuse overflow. |
| `xs[i]` | Establish access rights and `0 <= i < xs.len` on the evaluating path. |
| `x = e` | Require an exclusive writable place and a well-typed value. Use a fresh version of `x`. Preserve disjoint places. |
| `r = f(args)` | Resolve the exact instance and row. Prove modes, separation, invariants and preconditions. Introduce fresh versions of result and write set only. Assume its admitted postcondition with entry snapshots. |
| Loop or recursive call | Establish and preserve the invariant. For total code, prove a nonnegative measure strictly decreases on each back edge or recursive edge in the component. At exit assume the invariant and negated guard. |
| Return, including `?` | Check result, restored mutable inputs, invariants, cleanup and all postconditions on that path. |

For example, this proposed loop exposes both the inductive fact and the decreasing measure.

```slop
fn count(n:u32)->u32
  ensures out == n
= {
  let mut i = 0
  while i < n
    invariant i <= n
    decreases n-i
  {
    i = i+1
  }
  i
}
```

The guard and invariant make `i+1` safe. At exit, `i <= n` and the negated guard give `i == n`.

Start automatic proofs with quantifier-free linear integer arithmetic. Allow multiplication by constants and division by positive constants. Split finite constructors by tag. Add fixed-width bitvectors for wrapping operations, and array select/store for slices, as separate supported theories with explicit conversions and budgets. Do not pretend unrestricted nonlinear arithmetic, induction or higher-order equality is automatic. Explicit erased lemmas need their own total proofs. An opaque call has only the guarantees on its interface. Check recursive groups together with descent obligations, never by a cycle of unproved summaries.

The checker's deterministic policy should pin solver build, target, seed, assertion order and a resource budget per query. Cache keys include all of them. An operational wall-clock interruption returns unknown. Never cache an interrupted or unknown result. Replay results on clean builds to detect solver drift. Record dependencies transitively.

| Status | Permitted use |
| --- | --- |
| Proved | All relevant obligations discharged under the stated input domain and proved dependencies. May support callers and check elimination. |
| Checked | A decidable predicate is really tested at a boundary. Only its success path gets the fact. A typed failure path is required. |
| Assumed | An explicit trusted external contract. Any dependent conclusion is conditional and excluded from a proved-only build. |
| Open | Missing proof, timeout or unsupported obligation. Cannot be consumed as a theorem. |

The trusted base includes the front end, ownership and effect rules, obligation generator and solver. Correct execution also requires correct lowering, backend, target and boundary implementations. A small independent certificate checker is a possible later reduction of this base. The lab currently trusts Z3 and its own encoding. It proves neither the compiler nor general memory safety.

## A model edits one body

An editor can hide most of the program. The checker must still know all of it.

The [native Focus tool](../tools/focus.md) implements part of this design for the native subset. It displays a function and its direct signatures, checks optional revision keys against the sources, resolved imports, target, function and compiler binary, then rechecks the complete source through C emission. It neither writes the file nor proves the replacement. The steps below describe the full target.

1. **Request.** Identify a declaration and a typed hole. Freeze the source revision, hole span, expected type, in-scope names, live loans and moves, path facts, permitted effects, write set, postconditions and termination budget. Include callable signatures and proof status. The whole-body hole in the lab is the expression after `=`.
2. **Render.** Return a budgeted projection with a revision key. The editor retains the full digest as transport metadata, binds it to the pending edit and sends only the goal and relevant facts to the model. A short edit handle suffices when multiple edits are pending. Prefer locals and direct dependencies. Use stable qualified IDs for omitted details and a one-hop `expand(id)` request. Bound the number and total bytes of expansions per edit. If the goal itself cannot fit, return `context_too_small` with the required size. Never truncate a predicate into a different predicate.
3. **Replace.** Parse exactly one expression or block. A separate interface-edit operation is required for imports, types, effects, contracts, assumptions or proof settings. Reject a stale base. Re-resolve names and dependencies introduced by the candidate. Recompute the enclosing function's types, loan states, effects and verification conditions from compiler-owned data.
4. **Validate.** Hash the complete transitive interface closure, including layouts, imported facts, trait instances, proof provenance, compiler and target settings. Recheck invalidated callers and recursive groups. Reuse unrelated proofs only when their keys match. Require the same answer as a clean rebuild. Validate the current revision again when committing an edit atomically.
5. **Respond.** Return the first actionable diagnostic with a source span, reason and a small witness. Page additional diagnostics on request. Mark symbolic callee outputs as contract witnesses until replay confirms reachability. If an abstract output permits an impossible result, show the responsible callee and missing fact. After repeated identical failures, request a local annotation or flag the upstream contract for separate review.

For [mid](../examples/mid.slop), the editor can send only `(lo+hi)/2`. One possible response, in candidate-relative coordinates, is

```json
{"error":"out_of_range","line":1,"column":4,"inputs":{"lo":1,"hi":4294967295}}
```

Sending `lo` fails the postcondition for `lo=0, hi=2`. It would pass the weaker `lo <= out <= hi`, demonstrating why the model cannot change the goal during repair. Sending `lo+(hi-lo)/2` proves the subtraction, division, addition and exact result. The [lab](lab.md) demonstrates this interaction for a single function with no dependencies.
