# Building Slop with Slop

How do we tell whether a compiler change worked? These engineering notes explain the tests behind Slop's compiler and editing tools. The original repair and context experiments used [`99f6f40`](https://github.com/callmemorgan/sloplang/commit/99f6f405b7ba9abf17ad5c52802a3459ed101cd8). The command examples below use `main`.

[Repair tests](#1-check-the-behavior-of-a-repair) · [Diagnostics](#2-give-the-model-one-actionable-error) · [Compiler data](#5-replace-fragile-compiler-representations) · [Focus](#6-run-focus-in-slop) · [Cached builds](#check-a-build-against-a-clean-process) · [Proofs](#prove-a-real-compiler-loop)

Start with [`make check`](../README.md#build-and-run). For the Python checks, install the [development dependencies](../GUIDE.md#development-setup). See the [roadmap](roadmap.md) for open work.

## 1. Check the behavior of a repair

Run `make test-repairs` for the [trusted fixtures](../benchmarks/test_repairs.py). The [repair benchmark](../benchmarks/README.md#repair-scoring-and-behavioral-checks) keeps the original 15 tasks and answer filenames as `v1`. Prompt text follows the current compiler source. Its opt-in `--behavior` mode tests native compilers. Suite `v2` adds the match case.

Use the input `fn main()->Unit = ()`. Compile three versions of the compiler with different updates to the inner loop in `provide`. Ask each version to translate the input. The broken version must report a stalled loop and emit no C. For the other two, compile the resulting C and require exit status zero and empty output.

| Update | Translation of the compiler | Identical C to reference | Required behavior |
| --- | --- | --- | --- |
| `j=next+1` | Pass | Yes | Empty program runs successfully |
| `j=next` | Pass | No | Detect a stalled loop during compilation of the empty program |
| `j=1+next` | Pass | No | Empty program runs successfully |

In the original experiment, the last row passed all five behavior probes, all 83 tests and all four examples. One line of generated C differed, so exact comparison rejected a working repair. That is why we compare successive builds of the same source byte for byte and use behavioral tests to judge alternative repairs.

All five original broken compiler bodies passed translation. The first five tests below caught them. Suite `v2` adds a sixth test for incomplete matches.

| Changed function | Give the rebuilt compiler | Observe |
| --- | --- | --- |
| `symbol` | A contract containing `x==0 ==> out==0` | `--tree` recognizes one implication operator. No proof required. |
| `power` | A complete line followed by a leading `\|>` | The parser continues the pipeline instead of ending the declaration. |
| `check_call` | The compiler sources, plus the existing [negative receiver tests](../bootstrap/test_compiler.py) | Reading through a writable receiver succeeds. Writing through a shared receiver fails. |
| `quoted_text` | A program that prints `"??="` | The C11 executable prints the three characters unchanged. The faulty version printed `#` here. |
| `provide` | A minimal `fn main()->Unit = ()` | Registering built-ins advances beyond commas and finishes without a loop-measure failure. |
| `check_match` (v2) | [A reply program](../examples/reply.slop) with and without a `Pending` arm | The complete match runs. The incomplete one fails with the missing case and no C output. |

- The runner builds trusted fixtures in a temporary directory with a timeout and bounded output. Checking an edit with Focus never executes it. Native scoring requires explicit opt-in and provides no sandbox for untrusted inputs.
- The regression suite requires all broken versions to fail their designated test, all reference fixes to pass and the alternate addition order to pass too. A timeout, compiler crash or unrelated syntax error cannot count as a correct rejection.

## 2. Give the model one actionable error

Try these from the repository root after `make check`. Both commands deliberately fail without writing files.

```sh
./slop focus letter --body 'contains("abc",c' --json
./slop focus letter --body 'contains("abc",true)' --json
```

The first error points to byte 16 at the end of the replacement and asks for `)`. The second reports a wrong argument type. These are the key fields, with a zero-based, half-open UTF-8 byte range in the proposed body.

```json
{"code":"argument_type","function":"letter","body":[15,19],"callee":"contains","argument":2,"expected":"u8","actual":"Bool"}
```

[The checker](../compiler/check.slop) supplies the types, missing case or receiver mode. [The diagnostic writer](../compiler/host_diagnostic.slop) preserves plain text by default and emits a JSON object with `--json`. Focus also reports the file, half-open `file_span`, one-based line and byte column. Native `start` and `end` refer to the full candidate source.

For a [blocked write](../tools/focus.md#find-the-view-blocking-a-write), the ownership pass carries the binding and enclosing scope down to the conflicting operation. The [repair tests](../tools/test_view_diagnostics.py) use those locations to shorten the borrow in twelve small programs by inserting braces and line breaks. They compare each repair with a clean compile, run the result and count vector allocations and releases. These examples all have a final read before the write. We still need to measure how often people or models can repair unfamiliar programs without copying.

The complete unit decides whether an edit passes. If the parser lands past the replacement, [Focus](../compiler/host_focus_driver.slop) can parse the isolated definition again. Only a syntax error exactly at its end can move the reported location. The `original` field retains the first diagnostic. A broken `()` may need an expression, so Focus never inserts a guessed token.

Use `--against REVISION` with the key from `--json` to reject stale edits. If text occurs more than once, `--replace` and `--patch` can report up to eight matching byte ranges, including overlaps. Pass `--range START END TEXT --against REVISION` to check one range in the original body. The [native tests](../tools/test_native_focus.py) cover UTF-8 boundaries, CRLF, adjacent declarations and changes to sibling signatures. All edits stay in memory.

### Choose the smallest complete view

Try adding `Cancelled` to [`Reply`](../examples/reply.slop), handling it in `show` and exercising it in `main`. The new case alone fails coverage. Updating `show` makes the program compile, but it still prints only the old three lines. Require a fourth line, `cancelled`. A fresh agent completed this from the whole example on its first attempt. One trial establishes feasibility only.

| Task | Whole file | Separate Focus inputs | Preferred view |
| --- | ---: | ---: | --- |
| Edit `word` in the tokenizer | 970 | 96 | One function |
| Extend `Reply` in the example | 78 | 65 for `show` and 48 for `main` | Whole file |

These are `o200k_base` input tokens, excluding instructions and replies. The preference held across all six [encodings](../benchmarks/encodings.py). Two requests repeat context. They also cannot authorize a type change through a body-only interface.

`./slop focus show --file examples/reply.slop --callers` lists direct callers in source order. It uses the syntax tree, including calls with implicit `self` and unshadowed constructors. A pattern that takes a value apart is not a constructor call. Use `--with-callers` to show the target and callers together with shared dependencies once.

In the original experiment, the grouped view cost 91 tokens on both default encodings, including runtime signatures. That saves space over the two separate requests (113 tokens), while the original file remains the smallest view (78 tokens). These counts exclude instructions, replies and revision metadata. The newer [case preview](../tools/focus.md#add-a-reply-case) can check all three changes together. It was outside the original measurement.

## 3. Let the compiler use its own unions

The [checker](../compiler/check.slop) and [C generator](../compiler/emit.slop) used to decide separately about implicit `self`. Now the checker uses Slop's own tagged unions and exhaustive `match`.

```slop
type CallForm = FullArgs | InsertSelf | BadArity

fn call_form(expected given:usize)->CallForm =
 if given==expected then FullArgs
 else if expected>0 && given==expected-1 then InsertSelf
 else BadArity
```

Guarding the subtraction avoids unsigned overflow. `FullArgs` uses the arguments as written. `BadArity` fails immediately. `InsertSelf` is a candidate until the checker validates both signatures, modes, argument types and receiver type. It records one decision on the call node for the emitter to read. Adding a case to `CallForm` without handling it makes the compiler reject its own source.

Run `./slop focus check_call` to see the type, the function and its direct dependencies. Both compilers run the actual classifier on [1,092 pairs of argument counts](../bootstrap/test_compiler.py). The tests cover every pair from 0 through 32, then `(max,max)`, `(max,max-1)` and `(0,max)` with `max = 4294967295`.

**Bootstrap.** A clean build starts from [generated C and checked runtime files](../bootstrap/snapshot/). A current compiler goes straight to the live sources. The [Makefile](../Makefile) and [tests](../bootstrap/test_compiler.py) compare stages 2 and 3 because an earlier compiler may emit different C. `make verify-seed` separately checks the snapshot against the current compiler source.

**Compatibility.** Teach a compiler generation a new runtime primitive, rebuild, then use it. The [tests](../bootstrap/test_compiler.py) cross-check Slop's prelude in the bridge and current compiler, the [seed signatures](../bootstrap/sources.py) and C function types. The [Python comparison](../benchmarks/test_baseline.py) checks its own declarations against the same signatures. Keep the [lexer](../bootstrap/lex.py) and [parser](../bootstrap/parse.py) reference tests working before introducing new syntax in those front-end files.

**A typed compiler table.** [`collect_templates`](../compiler/templates.slop) collects `NodeId` values in reverse declaration order so the checker can detach templates without invalidating the remaining positions. The [Slop driver](../compiler/host_driver.slop) keeps that `Vec[NodeId]` with the syntax tree for the lifetime of each compilation. Try `./slop focus collect_templates --replace 'ids.push(NodeId(d))' 'ids.push(ChildIndex(d))' --json`. The checker rejects mixing a node ID and a child index, even though each wraps a `usize`.

**Independent rebuild.** The [v4 bridge](../bootstrap/bridge/) and [Python comparison](../benchmarks/test_baseline.py) can each compile the earlier syntax. Each first builds a [Slop adapter](../bootstrap/legacy/lower.slop) that expands the new syntax. The resulting intermediate compiler uses the [archived C host](../bootstrap/legacy/) and scans declarations in source order. That compiler then reads the complete Slop source. See [the reproduction procedure](../bootstrap/snapshot/README.md#reproducing-the-transition-from-the-previous-compiler).

## 4. Ship the first standalone source tool

After `make check`, run `./slop outline < examples/reply.slop`. The [Slop program](../tools/outline.slop) reads stdin and prints a function name, a tab and the byte offset of its top-level `fn` on each line. Run the same tool on `build/compiler.slop` to list the compiler itself.

The outline program imports [the tokenizer](../compiler/tokenizer.slop) with `use compiler.tokenizer.{Token,next_token}`. Here `Token` is an ordinary tagged union. The compiler still builds from a single combined source and has a private scanner representation in `--compiler` mode. See [local modules](../bootstrap/README.md#local-modules) for the file build.

The [tests](../tools/test_outline.py) build the tool through both compilers and compare names and offsets against the parser. Input validation runs before any output, so a late lexical error cannot leave a partial list. Empty input lists no functions. A scanner can list a name in `fn f()->usize =` even though the body is missing. Leave full syntax validation to the parser.

## 5. Replace fragile compiler representations

The [checker](../compiler/check.slop) groups a call's syntax node, callee and written argument count in `CallSite`. [`NodeId` and `ChildIndex`](../compiler/locations.slop) distinguish the parent from the position of a child. A [`Span`](../compiler/positions.slop) groups a `FileId` and two `ByteOffset` values. The [compiler tables](../compiler/host_state.slop) also distinguish an absolute `ChildOffset` from a relative `ChildIndex` and an `OutputOffset` in the C buffer. Some operations still use `usize`.

Try the following in-memory edit. Before records, both values were machine integers. Now the checker rejects the edit because argument 2 of `child_at` needs a `ChildIndex`.

```sh
./slop focus check_call --replace 'ChildIndex(i+1)' 'ByteOffset(i+1)' --json
./slop focus first_line --file examples/first_line.slop --root .
```

The second command shows [an ordinary program](../examples/first_line.slop) using the compiler's public span types. Focus includes relevant imported signatures and type definitions with their source files. Caller lookup defaults to the selected file. [Cross-file queries](../tools/focus.md#follow-callers-across-files) follow the program’s imports. With `--against`, revisions cover the compiler, the entry file and its transitive imports, including an explicit [proposed import](../tools/focus.md#preview-an-import-and-a-body). The [native edit check](../compiler/host_focus_edit.slop) keeps that graph fixed while parsing a replacement body. Errors in dependencies keep their own locations.

- **One vocabulary for syntax.** The [syntax tree](../compiler/host_tree.slop) converts the parser's 75 event names to [`NodeKind`](../compiler/node_kinds.slop). The expression checker and emitter use exhaustive matches. [`Type`](../compiler/types.slop) represents integer widths, ordinary declarations, concrete generic instances and access modes. `NodeFact` keeps numeric annotations, expression types and constructor roles separate. Stable keys for module-qualified names and specializations remain in place.
- **One description of runtime operations.** The [prelude](../compiler/compile.slop) groups built-in signatures with their effects and native-only limits. Tests cross-check them against the runtime and the frozen Python comparison.
- **Resolve receiver evaluation.** In `check(child(id,1),TUsize)` the outer call writes through `self` while an argument reads it. An earlier syntax-tree scan found 54 such calls in 19 compiler functions. The draft's immediate exclusive loan conflicts with this pattern. First try hoisting the read to a local. If we later allow delayed activation, forbid competing writes, escaping reads and suspension during argument evaluation. Test observable order and rejection of aliases.

### Measure a map on compiler bindings

Run `make check-map` after `make check`. The [tests](../bootstrap/test_map.py) try all 40,320 insertion orders of eight keys and compare the [inventory report](../examples/inventory.slop) with a Python dictionary, including bad rows and overflow. Then the command tries the same [Slop map](../std/map.slop) on [compiler bindings](../compiler/host_symbols.slop).

The [measurement script](../benchmarks/maps.py) builds a temporary compiler that logs each local binding, lookup and scope exit during a self-build. It requires byte-identical generated C. A separate [Slop program](../benchmarks/map_bindings.slop) replays the names with a reverse vector scan and with a map plus a stack to restore shadowed names. Both must reproduce every slot, including zero for an unbound name.

On one Linux x86-64 run, 4,035 bindings and 5,441 scope rewinds produced 54,488 lookups. At most 39 names were live at once. Scanning backward took 223,028 name comparisons, about four per lookup. The vector was faster, so it stays in the compiler. The inventory report benefits from reading the map in sorted order.

| Workload | First allocations | Growth calls | Vector slot writes | Bytes written to slots | Median per replay |
| --- | ---: | ---: | ---: | ---: | ---: |
| Local names in a vector | 1 | 2 | 4,035 | 64,560 | 2.07 ms |
| Local names in a map with an undo stack | 3 | 6 | 23,678 | 679,208 | 4.46 ms |
| Inventory with 4,096 names entered twice in reverse order | 2 | 16 | 65,512 | 2,030,848 | Untimed |

The timing covers only the name operations and checks, with the trace already decoded. Each figure is the median of seven batches of 100 replays, alternating which implementation ran first. The replay leaves out the type and mutability fields of a full compiler binding. These timings cannot predict whole-build speed.

A separate build counts vector pushes and replacements, including tree links. Every vector allocation had a matching release. No workload copied key contents through the runtime snapshot helper. The totals exclude compiler temporaries, input buffers and any copying inside `realloc`. Because an allocation can grow in place, the script sums the live bytes at each growth and reports them as `growth_live_bytes`.

## 6. Run Focus in Slop

`./slop focus count --file examples/overlap.slop --at 47` reports the type of `starts_with(i,pattern)` and the implicit `self` supplied by the checker. `./slop focus Reply --file examples/reply.slop --matches` lists resolved match sites, including those in dependencies. Each missing arm on the selected union is reported, and any omission fails the query. Other errors can stop the search early.

For `--add-case`, the [preview tests](../tools/test_focus_case.py) apply the edits to a separate tree. The proposed C must match a clean compile there. The fixtures cover two importers, a private type with the same name, a nested match, several generic instances at one site and a dependency that changes while Focus is reading an arm.

Run `make check-focus` to compare five views of each function in the compiler, app entry files and [contract examples](../examples/contracts) with [Python Focus](../tools/focus.py). For the compiler and apps, the [comparison](../tools/check_focus.py) checks the generated C after an inert body change and the first diagnostic after an invalid edit against fresh compiles. Neither case runs edited code. See the [guide](../tools/focus.md) for revisions and the limits of the checks.

## Check a build against a clean process

Slop can reuse generated C in two ways. An [edit session](../bootstrap/README.md#compiler-edit-sessions) keeps a baseline in memory. The [disk cache](../bootstrap/README.md#persistent-native-cache) keeps the last accepted translation between commands.

Run `make check-cache` to compare the disk cache with independent compiler processes. [The check](../tools/check_cache.py) covers each function in the compiler and the app entry files. It also changes each imported function in temporary copies of the apps, outline and the test runner. Each edit starts from the same accepted build for that program.

1. Add a branch that leaves behavior unchanged. Compare the generated C with a clean translation.
2. Try an invalid call or a non-Boolean condition. Compare the full diagnostic with a clean rejection.
3. Repeat the valid edit and check that it hits the cache and emits the same C. A rejected change must leave the last good entry intact.

Try changing how the [outline tool](../tools/outline.slop) recognizes letters. These commands move the underscore inside the character list in [`letter`](../compiler/tokenizer.slop), so the tokenizer still accepts the same names.

```sh
work=$(mktemp -d)
mkdir "$work/compiler"
cp tools/outline.slop "$work/"
cp compiler/tokenizer.slop "$work/compiler/"
./slop check --no-verify "$work/outline.slop" --cache-dir "$work/cache" --cache-stats
sed -i 's/_abc/abc_/' "$work/compiler/tokenizer.slop"
./slop check --no-verify "$work/outline.slop" --cache-dir "$work/cache" --cache-stats
```

The second run rechecks `letter` and reuses the other 17 functions, including `number`. The [cache tests](../bootstrap/test_disk_cache.py) also redirect an import through a symlink without changing any source bytes. The new target changes which function a call resolves to, so the old result must be discarded.

## Prove a real compiler loop

Run `make prove-scan` with the [lab dependencies](../lab/requirements.txt). The [proof checker](../lab/prove_scan.py) runs the native compiler on the full source, then translates the actual [`end_of`](../compiler/compile.slop) syntax tree from the same bytes into a small Z3 model. It checks 32-bit and 64-bit `usize` separately. The report identifies the compiler, source and trusted helpers by digest, records the solver settings and lists the assumptions and unproved work.

1. **Safety.** For valid immutable byte slices and `start <= s.len`, the loop maintains `start <= i <= s.len`. Short-circuit evaluation guards the read at `i`. Advancing by one preserves the range and decreases `s.len-i`.
2. **Meaning.** For any delimiter position `k` at or after `start`, the invariant keeps `i <= k`. The loop stops at the first delimiter or the end of the slice. Always returning the length would satisfy a weaker range check but fails on `"a,b"` with start zero and delimiter `","`.
3. **Callers.** The two loops in `provide` use `end+1` and `len+1`. Their input lengths must be strictly below the target maximum. The checker validates the caller shapes and literal arguments in the prelude and demonstrates the overflow boundary at the maximum length.

The [regressions](../lab/test_prove_scan.py) reject unsafe or incorrect edits, unrecognized operations, changed helpers and inconclusive solver answers. The proof trusts the native front end, the translation, Z3 and the specified semantics of operations such as `contains`. It leaves runtime checks enabled. It does not prove C generation, the C runtime or the rest of the compiler. Native rebuilds do not need the solver.

### Compare and emit decimal digits

Run `make prove-decimal`. The [proof](../lab/prove_decimal.py) checks the actual Slop source for safe indexing, arithmetic and termination on valid, immutable, nonempty ASCII digit slices. The bound must have no leading zeros unless it is `0`. Both helpers strip leading zeros and keep one zero for zero. [`fits`](../compiler/check.slop) compares length and then digits. [`decimal`](../compiler/emit.slop) emits `((size_t)D)` for the normalized digits `D`, assuming writes succeed and preserve the input. For example, `008` becomes `8` so C won't read it as octal.

The [tests](../lab/test_prove_decimal.py) include long runs of zeros and incorrect edits that still stay in bounds. The proof leaves caller preconditions, output allocation, C semantics and the rest of the compiler open.

### Check tokenizer progress

Run `make prove-tokenizer` to check [the Slop tokenizer](../compiler/tokenizer.slop) against [`scan_one`'s progress rule](../compiler/host_parser.slop) for 32-bit and 64-bit `usize`. Given valid, immutable `Bytes` and `0 <= i <= src.len`, `next_token` terminates and keeps reads and arithmetic in bounds. At EOF it returns `Eof(src.len)`. Everywhere else it returns a non-EOF token with `i < end <= src.len`, even on bad escapes or unterminated strings.

The [checker](../lab/prove_tokenizer.py) allows any outcome for character tests and assumes a successful prefix test means enough bytes are available. [Regression tests](../lab/test_prove_tokenizer.py) cover stalled loops, unsafe lookahead and incorrect handling of EOF. Token classification, exact token boundaries, callers and generated C remain outside the proof.
