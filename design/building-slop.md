# Building Slop with Slop

These are the first engineering tasks on the [roadmap](roadmap.md). The experiments used temporary files and in-memory edits on the [tagged-union compiler](../compiler/sums.slop) published in `99f6f40`. The sections below distinguish implemented checks from proposed changes.

## 1. Check the behavior of a repair

**Implemented.** Run `make test-repairs` for the [trusted fixtures](../benchmarks/test_repairs.py). The [repair benchmark](../benchmarks/README.md#repair-scoring-and-behavioral-checks) keeps the original 15 prompts and answer filenames as `v1`. Its opt-in `--behavior` mode tests native compilers. Suite `v2` adds the match case.

Use the input `fn main()->Unit = ()`. Compile three versions of the compiler with different updates to the inner loop in `provide`. Ask each version to translate the input. The broken version must report a stalled loop and emit no C. For the other two, compile the resulting C and require exit status zero and empty output.

| Update | Translation of the compiler | Identical C to reference | Required behavior |
| --- | --- | --- | --- |
| `j=next+1` | Pass | Yes | Empty program runs successfully |
| `j=next` | Pass | No | Detect a stalled loop during compilation of the empty program |
| `j=1+next` | Pass | No | Empty program runs successfully |

The last row passed all five behavior probes, all 83 tests and all four examples in a fresh scratch build. Exactly one line of generated C differed from the reference, so the current benchmark rejected the repair. Keep byte-for-byte comparison between successive builds of the same source. Score different solutions by behavior.

I rebuilt all five deliberately broken compiler bodies in isolation. All five passed the translation check. Each failed a small test.

| Changed function | Give the rebuilt compiler | Observe |
| --- | --- | --- |
| `symbol` | A contract containing `x==0 ==> out==0` | `--tree` recognizes one implication operator. No proof required. |
| `power` | A complete line followed by a leading `\|>` | The parser continues the pipeline instead of ending the declaration. |
| `check_call` | The compiler sources, plus the existing [negative receiver tests](../bootstrap/test_compiler.py) | Reading through a writable receiver succeeds. Writing through a shared receiver fails. |
| `quoted_text` | A program that prints `"??="` | The C11 executable prints the three characters unchanged. The faulty version printed `#` here. |
| `provide` | A minimal `fn main()->Unit = ()` | Registering built-ins advances beyond commas and finishes without a loop-measure failure. |

- The sixth case from [`sums.slop`](../compiler/sums.slop) weakens the coverage check so a missing `Pending` compiles. Both versions still run the complete example. Check both cases.
- The runner builds trusted fixtures in a temporary directory with a timeout and bounded output. Checking an edit with Focus never executes it. Native scoring requires explicit opt-in and provides no sandbox for untrusted inputs.
- The regression suite requires all broken versions to fail their designated test, all reference fixes to pass and the alternate addition order to pass too. A timeout, compiler crash or unrelated syntax error cannot count as a correct rejection.

## 2. Give the model one actionable error

Try these from the repository root after `make check`. Both commands deliberately fail without writing files.

```sh
python3 -m tools.focus letter --body 'contains("abc",c' --json
python3 -m tools.focus letter --body 'contains("abc",true)' --json
```

The first error points at the next function. The second says `type mismatch`. For an edit, I'd want the expected token at the end of my replacement or the fact that argument two of `contains` expects `u8` and got `Bool`.

In a scratch test, removing the final closing delimiter from each eligible compiler body produced 75 errors at the following `fn` and one at the end of the combined file. Parsing the isolated definition again located the boundary in all 76 cases. It named the right closer in 75. The remaining case was a broken `()` that needed an expression, so the tool should avoid inserting a guessed token.

**Proposed diagnostic** for the second command, using zero-based half-open UTF-8 byte offsets within the proposed body.

```json
{"code":"argument_type","function":"letter","body":[15,19],"callee":"contains","argument":2,"expected":"u8","actual":"Bool"}
```

- Always check the complete source. Use an isolated parse only to improve a boundary diagnostic. Keep the original file location available and preserve errors from other declarations.
- The boundary repair can start in [Focus](../tools/focus.py). Expected and actual types need a structured channel from [the checker](../compiler/check.slop) through [the diagnostic writer](../bootstrap/parser_runtime.h). Keep the existing text mode. Never guess types from source text.
- For an incomplete match, report the missing case name. For a borrow failure, include the resolved receiver and the access mode it expects. Report one primary problem with optional detail.
- Keep the revision key out of the model prompt. When target text appears more than once, offer an exact byte range tied to that revision. Later, preview the checked diff and verify the revision right before writing.
- **Done when** the delimiter cases, UTF-8, CRLF, ambiguous text, changed sibling signatures and stale revisions have tests. A proposed edit cannot rewrite another definition or weaken a contract.

### Choose the smallest complete view

Try adding `Cancelled` to [`Reply`](../examples/reply.slop), handling it in `show` and exercising it in `main`. The new case alone fails coverage. Updating `show` makes the program compile, but it still prints only the old three lines. Require a fourth line, `cancelled`. A fresh agent completed this from the whole example on its first attempt. One trial establishes feasibility only.

| Task | Whole file | Separate Focus inputs | Preferred view |
| --- | ---: | ---: | --- |
| Edit `word` in the tokenizer | 970 | 96 | One function |
| Extend `Reply` in the example | 78 | 65 for `show` and 48 for `main` | Whole file |

These are `o200k_base` input tokens, excluding instructions and replies. The preference held across all six [encodings](../benchmarks/encodings.py). Two requests repeat context. They also cannot authorize a type change through a body-only interface.

First add a caller query and a view that shows each changed definition once. Compare its size to the file before choosing. Keep a separate interface edit that can update a type and its users together, recheck every affected caller and reject a stale version of any changed file.

## 3. Let the compiler use its own unions

[`check_call`](../compiler/check.slop) checks when a call can omit its first argument. [`sequence`](../compiler/emit.slop) works it out again while writing C. This is an ideal first use of a real compiler-internal type.

```slop
type CallForm = FullArgs | InsertSelf | BadArity

fn call_form(expected given:usize)->CallForm =
  if given == expected then FullArgs
  else if expected > 0 && given == expected-1 then InsertSelf
  else BadArity
```

The guarded subtraction avoids overflowing on the largest possible argument count. Both compilers ran this as ordinary Slop for 1,092 input pairs. Try every pair from 0 through 32, then test `(max,max)`, `(max,max-1)` and `(0,max)` with `max = 4294967295`. Here `InsertSelf` is only a candidate. The checker must still validate both signatures, the type and the access mode. Ultimately store its decision on the checked call so code generation cannot reinterpret it. A rejected call must never reach the emitter.

**Bootstrap in two steps.** The current [seed grammar](../bootstrap/seed.lark) accepts a single leading `Token` declaration and functions. In `--compiler` mode, C reads the kind and end offset of this special type. The running compiler rejects a second union declaration.

1. In today's compiler language, teach [registration](../compiler/compile.slop), [type lookup](../compiler/sums.slop) and [emission](../compiler/emit.slop) to support additional ordinary unions after `Token`. Preserve the scanner layout. Update the independent [Python comparison](../benchmarks/python/slopc.py) and let Focus show these declarations in compiler mode.
2. Keep the last compiler source that the small Python seed can read as a versioned bootstrap input. Use that compiler to build the first source that uses `CallForm`. Keep a reproducible source revision, digest, build recipe and matching runtime interface. Refresh them before incompatible changes. Keep normal edits on the native path.

A temporary prototype with this classifier passed all 83 existing tests and four examples. A fresh build using the preserved Slop source and a native upgrade produced identical final C. This tested a shared classifier. Recording a single checked decision is a follow-up.

To upgrade from the current native compiler, first build the intermediate compiler from the preserved source. Use that intermediate compiler to read the new `CallForm` declaration. Test this path with Python unavailable.

**Done when** a clean seed build and an upgrade from the previous supported compiler emit identical final C on the same inputs, with no Python on the native path. Update [`test_rebuild_is_stable`](../bootstrap/test_compiler.py) to compare stages 2 and 3 once the new emitter is active, matching the [Makefile](../Makefile). The preserved seed can legitimately emit different C. Changing the live emitter must change the next generation's output.

**Compatibility rule for every new primitive.** Check the C implementation and all signature tables for agreement. Teach a compiler generation the new primitive, rebuild, then use it. The running binary still knows the previous prelude. Keep the [lexer](../bootstrap/lex.py) and [parser](../bootstrap/parse.py) reference tests working before using new syntax in those front-end files.

**When the preserved source gets too old**, avoid a growing chain of intermediate compilers. Evaluate releasing generated C11 source with the exact runtime files it includes. A scratch package rebuilt the same compiler and ran the examples without Python. Adopting this path would also require a documented way to regenerate and compare that C from a trusted earlier version. No generated seed is part of this proposal's first change.

## 4. Ship the first standalone source tool

Build **`slop outline`** as an ordinary Slop program. Feed it valid UTF-8 Slop source on stdin. It should list each top-level function's name and the byte offset of its `fn`, in source order. Comments, strings and multibyte text must not confuse it.

A scratch version reused [the scanner](../compiler/tokenizer.slop), renamed its reserved `Token` type to `Lexeme` and supplied stdin with a small C wrapper. Both compiler implementations produced the same names and offsets as the parser for 134 declarations in 21 inputs, including all 83 functions of the compiler. This was a feasibility check on valid inputs, leaving general parsing for later.

- First expose a bounded input buffer whose owner survives the entry call. A proposed `fn main(in src:[u8])->Unit` can use the existing byte operations. Define input failures and size limits. Keep zero-argument programs working.
- Separate the public token type from the private scanner representation. Reuse the real scanner from a local source dependency. Keep file identity and byte spans when combining inputs. No package registry is needed.
- **Done when** the same source builds through both compilers with no wrapper edits or `--compiler` privileges. Compare valid files with the parser. Cover comments containing `fn`, CRLF and non-ASCII strings. Empty input lists no functions. Report invalid UTF-8 and lexical errors. A scanner can list a name in `fn f()->usize =` even though the body is missing. Leave full syntax validation to the parser.

## 5. Replace fragile compiler representations

In the tagged-union draft, 65 of 83 compiler functions directly call at least one operation reserved for `Parser` or `Compiler`. Some of those operations belong at the runtime boundary. Start with the ones that let a mistake slip through the type checker.

- **One vocabulary for syntax.** [Parsing](../compiler/parser.slop), [checking](../compiler/check.slop) and [emission](../compiler/emit.slop) communicate using strings such as `"range_loop"`. A misspelling can compile. Start with a consistency test for the tags and child shapes. Migrate one family such as calls to checked records and exhaustive cases.
- **Distinct identities.** Give `NodeId`, `ChildIndex`, `ByteOffset` and `FileId` distinct types even if each lowers to a machine word. A `Span` groups a file and two offsets. Swapping a child index and a node ID must fail. Keep comments and the original byte ranges for editor changes.
- **One description of runtime operations, starting with the first new primitive.** Compare the Slop [prelude](../compiler/compile.slop), [seed signatures](../bootstrap/sources.py), native headers and independent Python declarations. Make drift a failing test. Keep the comparison's checking logic independent.
- **Resolve receiver evaluation.** In `check(child(id,1),"usize")` the outer call writes through `self` while an argument reads it. A syntax-tree scan found 54 such calls in 19 compiler functions. The draft's immediate exclusive loan conflicts with this pattern. First try hoisting the read to a local. If we later allow delayed activation, forbid competing writes, escaping reads and suspension during argument evaluation. Test observable order and rejection of aliases.

## Prove a real compiler loop

Use [`end_of`](../compiler/compile.slop) with an entry condition `start <= s.len`. Maintain `start <= i <= s.len`. The guard allows the read at `i`. Advancing by one preserves the range and decreases `s.len-i`.

1. **Safety.** Prove termination, bounds and that the result is either the length or points to a delimiter. At the caller, `end+1` and `len+1` also need room to fit. The current built-in strings are small constants. General inputs require an explicit bound or a different loop.
2. **Meaning.** For any delimiter position `k` with `start <= k < s.len`, maintain `i <= k`. A step can only happen when `i` is not a delimiter, so `i < k` on that path. A body that always returns the length must fail on `"a,b"` with start zero and delimiter `","`. Test adjacent delimiters, the empty suffix and a missing delimiter.
3. **Integration.** Check the actual typed body and pin the target width, helper contracts and assumptions. Report unproved claims. Keep runtime checks during migration. Run proofs in a separate job so an ordinary native rebuild never needs a solver.

A hand-written Z3 sketch treated the delimiter test as a fixed predicate and checked the range and progress steps at 32 and 64 bits. It also found the caller overflow boundary and showed why the first contract alone is too weak. This is evidence about the proposed obligations. Slop has not verified the loop.

Next prove safe decimal scanning in [`fits`](../compiler/check.slop) and [`decimal`](../compiler/emit.slop), then tokenizer progress against [`scan_one`](../bootstrap/input.h). Token classification needs its own tests and claims.
