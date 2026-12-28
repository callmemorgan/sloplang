# Native Focus

Focus shows a function with its dependencies, finds callers and checks proposed edits in memory. It can also preview a new union case across files. Focus leaves your files untouched unless you pass `--save`. To change a name everywhere it's used, try [`slop rename`](rename.md). To see what fits in an unfinished expression, try [`slop holes`](holes.md).

After [`make check`](../README.md#build-and-run), Focus runs inside the Slop compiler without Python or a C toolchain. The optional [`--prove` step](#prove-an-edit), [project view](#look-up-names-in-a-project), `--signature`, and `--save` call Python. Proofs also need Z3. Pass `--file PATH` for a program or leave it off to inspect the compiler itself. Project imports start in the entry file's directory unless you pass `--root DIR`. Use [`--std-root DIR`](../bootstrap/README.md#standard-library-root) to select the same library as your build.

[Look up names](#look-up-names-in-a-project) · [Find callers](#follow-callers-across-files) · [Check an edit](#check-a-proposed-edit) · [Preview an import](#preview-an-import-and-a-body) · [Prove an edit](#prove-an-edit) · [Try a type change](#add-a-reply-case) · [Fix a blocked write](#find-the-view-blocking-a-write) · [Use JSON revisions](#positions-and-revisions)

## Look up names in a project

Run this in your project to see several functions or types at once, without knowing which files they're in:

```sh
slop focus pushed Bound
slop focus eval.slop.pushed --callers
```

You get each one in full, then the types and signatures they use, the imports they need and what's declared nearby. [`slop mcp`](mcp.md#what-the-agent-gets) gives a coding agent almost the same view, but shows only the names of nearby code instead of its signatures.

- Put the end of a file path before a name to pick between matches: `eval.slop.split`, `awk.eval.split` and `apps/awk/eval.slop:split` all work. For a variant, write `Reply.Ok`.
- `--callers` adds what uses each one. `--suite FILE` runs the [tests](testing.md) that use them and lists the branches no test reaches.
- `--seen FILE` doesn't repeat signatures, types and imports already shown by earlier commands with the same file. It only names or counts them, unless they changed. This saves a coding agent from reading the same types again and again. `--include-seen` repeats everything once.
- `--no-context` leaves out everything but the names you asked for, and `--json` prints an object.
- `--root DIR` chooses a project other than the current folder, and `--file FILE` only looks in one file. If that file is somewhere else, its Git repository is the project.

Each agent session needs its own `--seen` file, because a new agent hasn't read what an earlier one has. To use one for every command in this view, start the session with:

```sh
export SLOP_FOCUS_SEEN=$(mktemp)
```

Slop can't tell if you cut off the output with a command like `head`, so read it in full.

This view needs Python. With one name and `--file`, or with any option below, Focus runs in the compiler as described in the rest of this page. One name alone means the compiler's own code if you're inside Slop's checkout, if the current folder has no Slop files, or if it's far too large for one project. Add `--root .` to search the current folder anyway.

## Read a function in context

```sh
./slop focus check_op --compact
./slop focus first_line --file examples/first_line.slop --root .
./slop focus show --file examples/reply.slop --with-callers
```

A plain view needs valid syntax and module structure. It can still show unresolved calls marked with `?`. The [module loader](../compiler/host_load.slop) rejects invalid import order, a module importing itself and paths outside the root. Only the entry unit's definitions and explicitly imported public names are visible. For compiler queries, the files in `compiler/` form one unit.

- `--callers` lists direct references in the entry unit in declaration order. A constructor in a pattern is separate from a call that creates a value.
- `--with-callers` includes the callers' definitions and shares their dependencies.
- `--compact` labels omitted fields and cases. Wide records can shrink even when several fields share the same nested record type. Those fields stay visible. Recursive and unresolved layouts, match contexts, and explicit type lookups stay complete. Checking always uses the full source.

An imported [opaque record](../design/language.md#records-and-local-modules) appears as a header such as `pub type History[T] = opaque {...}`. Run `./slop focus total --file examples/history.slop --compact` to see it. When the defining module is the entry file, Focus can show the layout.

### See the helpers in a proof

The [page counter](../examples/contracts/pages.slop) uses two imported functions in its contract. Focus can show the contract alongside both equations.

```sh
./slop focus pages --file examples/contracts/pages.slop
```

Focus shows the `use` line and both signatures, including the condition that `last_byte` needs a positive length. It traces references in visible contracts back to the modules where they are defined. Private helpers stay in their own files. If a contract uses a [function that calls itself](../design/verification.md#recursive-functions-in-contracts), Focus shows its whole body, because the body says what the contract means. A helper used only in a body appears when Focus shows that body in full.

The executable never calls either helper. Running `./slop focus last_byte --file examples/contracts/pages.slop --callers` returns an empty list. The [symbol index](#export-declarations) uses the same rule.

Reading a view needs no solver. Use [`--prove`](#prove-an-edit) to check a contract or an edit. A [proof session](#try-several-edits-against-one-revision) opens with the same context.

## Export declarations

```sh
build/slopc --symbols --checked --file examples/reply.slop
```

The compiler writes a single JSON object for [Slop Diff](../apps/README.md#compare-slop-programs). Version 1 includes the source length in bytes, the entry file's declarations in source order and their direct callers. The byte offsets `start`, `header_end` and `end` start at zero. Both end offsets are exclusive. For a type, the header covers the whole declaration.

Without `--checked`, `effects` is `null`. With it, the compiler combines the inferred effects of all checked instances of each entry function. Unused generic functions have no entry in `effects`. Use `--overlay-stdin` with `--file` to supply a draft while keeping the file's import paths.

Pass `--no-verify` alongside `--checked` and `--file` when the program or an import has contracts. The compiler skips contracts while still checking types, ownership, and effects.

## Ask the checker

```sh
./slop focus count --file examples/overlap.slop --checked --json
./slop focus count --file examples/overlap.slop --at 47
./slop focus Reply --file examples/reply.slop --matches
```

The first command runs through C generation. For each concrete function instance, it reports the result type, effects, local bindings and calls, including implicit `self` where recorded. Compiler mode reports `null` effects. Unused generic functions have no checked instances.

`--at BYTE` finds the innermost expression with a recorded type at a byte offset in the body. In [the overlap example](../examples/overlap.slop), the call `starts_with(i,pattern)` occupies bytes `[47,69)`. It returns `Bool`, and the compiler supplied `self`.

`--matches` lists every checked match on a tagged union, including the built-in `Result`. Focus prefers the name visible in the entry file. If two modules import the same type and the entry file does not, you can still ask for the public type by name. To choose between two public definitions, use a root-relative name such as `model.slop.Reply`. A generic function can contribute several instances at one source location. If you add `Cancelled` to `Reply`, this query points to `show` at line 3, column 30 and names the missing case.

This diagnostic query collects missing arms for the selected type, exits with status 1 if any are missing and never emits C. Other errors may stop the search early. A clean result leaves runtime behavior for tests to cover.

For a pipe, the call includes the input on the left. Try `./slop focus sum --file examples/report.slop --at 8 --json`. The call has `piped` set to true, and its span covers `rows |> try_fold(duration,0,add)`. At byte 0, Focus returns the type of `rows`.

If a file imports a verified module but the whole application is outside the proof profile, you can still check its types, effects and loans. For example, inspect the entry point of the [TypeScript front end](../apps/ts/README.md#what-the-reader-proves).

```sh
./slop focus main --file apps/sts.slop --root . --checked --no-verify --json
```

For a checked file view or a body edit, `--no-verify` skips the proofs and the JSON result reports `"verification":"disabled"`. You cannot combine it with `--prove`. The setting only applies to this command.

## Inspect callback effects

```sh
./slop focus sum --file examples/accumulate.slop --at 0
./slop focus collect --file examples/accumulate.slop --at 0 --json
```

Both calls use [the same helper](../examples/accumulate.slop). The first passes `add` and needs no effects. The second passes `append` and needs `alloc` and `state`.

For a call that accepts callbacks, `--checked --json` and `--at BYTE --json` include `callee_effects`. This list excludes the cost of evaluating arguments, which still counts toward the enclosing function's effects. Each entry in `callback_arguments` gives the parameter, provider, allowed `bound` and provider's `effects`. If `forwarded` is true, the provider is a parameter and its bound still applies. If `invoked` is true, the helper might call that callback, even if only on one branch.

Run `./slop focus slow --file examples/threshold.slop --at 8 --json` to inspect two [scoped lambdas](../design/card.md#scoped-lambdas). An inline provider has `provider` set to `lambda` and a `captures` list with each name and type. The selector captures `minimum` of type `usize`. The step captures nothing. Querying a call inside the lambda still uses offsets in the original function body.

Run `./slop focus sum_even --file examples/sum_even.slop --at 93 --json` to inspect [a fallible addition](../examples/sum_even.slop). Focus reports `operator` as `+?` and `operand_type` as `u32`. The expression type is `Result[u32,std/arithmetic.slop.Overflow]`. The enclosing function returns `Result[u32,sum_even.slop.At]` after mapping the error.

[The stream example](../examples/stream.slop) has two useful query points. Running `./slop focus sum_even --file examples/stream.slop --at 7 --json` reports kind `filter`, type `scoped Producer[u32]` and consumer `try_fold`. This type describes a stage in the expression. You cannot bind it to a local. Change the offset to `35` to see both callbacks and their effects on the consuming call.

In the [slice example](../examples/pipeline.slop), run `./slop focus main --file examples/pipeline.slop --at 121 --json`. The selected range is `xs[1..xs.len]`. The `source` field names the borrowed place. The `element_type` is `u32`. The `lower` and `upper` arrays give the byte spans of both bound expressions within the body.

## Follow callers across files

Run `./slop focus run_batch --file tools/test.slop --root . --callers --all-files` to see both `tools/test.slop.compile_window` and `tools/test.slop.execute_window`. To follow `std/process.slop.run_batch` all the way to `main`, try the first command below. The second searches Slop's own compiler.

```sh
./slop focus run_batch --file tools/test.slop --root . --with-callers --transitive --compact
./slop focus check_call --callers --transitive
```

- By default, `--callers` searches the entry unit. For compiler queries the combined compiler sources form one unit.
- If you name one function and only add `--file` and `--callers`, Focus only searches that file. If other files mention the name, a note says so. To search the whole project, leave out `--file` or run [`slop refs`](refs.md) with `--callers`.
- `--all-files` includes direct callers in the program's reachable imports. It skips unrelated files on disk.
- `--transitive` also searches across files and follows callers back through their callers, nearest first. Each function appears once, even if there is a cycle.
- Names visible at the entry point take precedence. If multiple helpers share a private name, pass the exact name Focus prints, such as `std/process.slop.run_batch`. A path starting with `std/` belongs to the selected library, and Focus adds `./` to a project path like `./std/same.slop` to keep the two files distinct.
- `--with-callers` includes the selected definitions with their source locations. Add `--compact` to trim definitions down to signatures in cross-file mode.
- `--json` includes a qualified `symbol`, `callers` and `sites`. Each site records a caller, callee, file, byte range, line, column and depth. Depth 1 is a reference to the requested symbol. A caller can have several sites, including multiple paths to the same symbol.

Focus counts named callbacks and constructor uses, including references inside unused templates, and ignores match patterns. This is a source-level search. A reference can appear even if it never runs. Use `--checked` to validate the whole program through C generation. For an edit that spans imports, see [how to add a union case](#add-a-reply-case).

## Check a proposed edit

With Python 3.12 or later, use `--signature 'fn name(parameters)->Type'` to preview a new signature. Slop keeps the body, contracts, and visibility, then checks the selected program in memory with the new signature. Pass `--no-verify` for a program with contracts—a signature preview does not prove them.

Use `--save` instead of `--preview` to write a checked signature, body edit, or new union case. For a body edit, add `--prove` to require a proof before saving. Pass the revision from `--json` with `--against` to reject a stale edit. Slop rechecks the revision right before replacing the files.

```sh
./slop focus count --file examples/overlap.slop --replace 'hits+1' '1+hits'
printf '%s\n' '["hits+1","1+hits"]' | ./slop focus count --file examples/overlap.slop --patch
./slop focus letter --body 'contains("abc",true)' --json
```

The first two commands check the same change. The third deliberately fails. Argument 2 needs `u8` and got `Bool` at body bytes `[15,19)`.

A body edit targets a function declared in the entry unit. The compiler checks that the replacement stays inside that body. A normal edit rechecks the program through C generation. Adding an import requires a separate `--import` argument. The body itself cannot change a contract, add a declaration or introduce an import.

- `--body EXPR` replaces the whole body. `--body -` reads an expression from stdin.
- `--replace OLD NEW` requires exactly one occurrence of `OLD` in the body. `--patch` reads a JSON `[old,new]` pair from stdin.
- `--range START END TEXT --against REVISION` targets a byte range and rejects a split inside a UTF-8 character. For repeated text, both the terminal and `--json` show the revision and up to eight candidate ranges, including overlaps. Use the revision from the same tool that will check the range.
- `--emit-c` writes the generated C to stdout on success. With `--json`, errors still go to stderr.
- A successful JSON edit reports `body_checked` as `false` if the template had no concrete uses. Only the syntax and signature of that function were checked.

## Preview an import and a body

Suppose you want to change [hello](../examples/hello.slop) to use a library function. Try a preview first. This example needs only the native compiler.

```sh
./slop focus main --file examples/hello.slop --import 'std.option.{Option,unwrap_or}' --json
./slop focus main --file examples/hello.slop --import 'std.option.{Option,unwrap_or}' --body 'print_num(unwrap_or(Some(42),0))' --preview
```

The first command shows the imported interfaces and returns a revision for the proposed import and the original body. Include the same `--import` when you pass that revision to `--against`. Changing the dependency or using a revision from a view without the import makes the edit stale.

The second command prints the full proposed entry file. Focus adds one `use` line at the top and changes only the selected function body. You can import multiple names from the same module. Normal visibility and name conflict checks still apply.

Use `--preview --json` to get the exact `edits` and checked `instances`, including effects. Each edit has `start`, `end` and `text`. To build the preview in memory, replace those byte ranges in the original file from last to first. The view's `declaration` and `body` ranges still refer to the original file, while diagnostics and line numbers refer to the proposed source, including the added line. A JSON body edit with `--import` includes these fields automatically.

## Prove an edit

For the default proof search, run [the development setup](../docs/development.md#development-setup) first. You can also [prove edits without Z3](#prove-edits-without-z3). The launcher uses `PYTHON` if set, then `.venv/bin/python` in the checkout, then `python3`. Proof checks never emit C or run the edited program.

The [report](../examples/contracts/report.slop) should count only statuses from 500 through 599. See what happens if you forget the upper bound.

```sh
./slop focus selected --file examples/contracts/report.slop --prove --body 'status>=500'
```

The command exits with status 1. For example, `selected(status=600)` gives `out=true`, which violates the fixed `ensures` clause. The solver may choose a different failing input.

Now try a repair with a [library helper](../examples/contracts/http.slop). The following shell example pins the proposed import before submitting the edit.

```sh
file=examples/contracts/report.slop
add='http.{is_server_error}'
revision=$(./slop focus selected --file "$file" --import "$add" --json | .venv/bin/python -c 'import json,sys; print(json.load(sys.stdin)["revision"])')
./slop focus selected --file "$file" --import "$add" --against "$revision" --body 'is_server_error(status)' --prove --json
```

Focus checks all four functions, including `count_one` and `duration`. It proves the helper's contract before using it at the call. A proof request accepts `--body`, `--replace`, `--patch` or `--range` and can also check the existing program. Use `--preview` on a repair to print the proposed source only if the proof succeeds.

### Prove edits without Z3

For programs within the [local proof rules](../design/verification.md#local-proof-search), add `--no-z3` to `--prove`. You need the native compiler and Python 3.12 or later. This works with a single edit, a preview or a session. Try two changes to the [TypeScript UTF-8 reader](../apps/ts/README.md#what-the-reader-proves).

```sh
./slop focus char_at --file apps/ts/utf8.slop --prove --no-z3 --session <<'END'
{"replace":["c<160","c<=160"]}
{"replace":["c<160","c<=159"]}
END
```

The opening view reports the starting revision. The first edit rejects a valid second byte. On `E0 A0 80` (U+0800), the edited reader would return U+FFFD and consume just one byte. Look for a `postcondition` error and its [counterexample](../docs/verification.md#read-a-counterexample-without-z3).

Each edit starts from the original source. The second edit allows exactly the same byte values as the original, so expect 20 checked functions and 336 obligations. The session can exit successfully even when a proposal fails, so check every reply.

Focus builds a fresh proof in memory and replays it against the same proposed source. The report sets `certificate.scope` to `focus` and `certificate.solver_queries` to zero. You cannot combine `--no-z3` with the proof cache. A draft may still have warnings about weak contracts. A [verified build](../docs/verification.md#build-without-z3-or-a-saved-proof) checks the saved source again and enforces the rules for public functions and entry points.

### Try several edits against one revision

Use `--prove --session` to try one body after another without repeating the file, import and revision. The session uses JSON Lines. This example sends a failed proposal and then a repair.

```sh
./slop focus selected --file examples/contracts/report.slop \
  --import 'http.{is_server_error}' --prove --session <<'END'
{"body":"status>=500"}
{"body":"is_server_error(status)"}
END
```

1. Read the opening view. It includes the original `revision`, byte ranges, context and staged import. `checked:false` means this view can describe a draft with a type error. To reopen a known revision, pass `--against REVISION` on the command line.
2. Send one UTF-8 JSON object per line. Use `{"body":"expression"}` or `{"replace":["old","new"]}`. Each proposal starts from the opening source and inherits the staged import. A replacement must match exactly once in the original body. Represent line breaks inside a string with `\n`. A request may take up to 64 KiB including its newline.
3. Read one reply per request. The first proposal above returns an `error` with a counterexample. The second returns `proved`, the exact `edits`, the number of checked functions, effects, solver settings or certificate details and any `safety_only` rows. Apply the byte ranges to the opening revision in reverse order to preview a patch. Proof sessions never write to the source file or run a proposal.

Use `--details` for the full per-function report and revision on each success. With `--cache-dir DIR --cache-stats`, successful replies include `cache_stats`. If you change a source file or update Slop while a session is open, the next proposal ends the session with `stale_context` and exit status 1. An oversized request ends it with status 2. Normal end of input returns 0 even if some proposals failed. Always inspect the reply to each proposal.

See the [scripted comparison](../benchmarks/README.md#complete-proof-repairs) for the cost of an exchange, including failed attempts.

### Prove a status filter

```sh
./slop run --no-verify examples/status.slop
./slop focus selected --file examples/contracts/validated.slop --prove
./slop focus selected --file examples/contracts/validated.slop --prove --body 'code>=500'
```

The first command prints 500 and 599. The second proves six obligations across four functions. The last one should fail with a counterexample at 600.

The [status module](../examples/contracts/status.slop) keeps construction private. Its `where` clause requires a code from 100 through 599. The helper taking a `Status` can safely use `status.code>=500`. The [public filter](../examples/contracts/validated.slop) accepts any `u32`. It checks the `Result` from `parse_status` and returns false for every invalid code.

Try the same approach on the original report. This also checks the count and duration functions against their existing contracts.

```sh
./slop focus selected --file examples/contracts/report.slop --prove --import 'status.{parse_status,is_server_error}' --body 'match parse_status(status) { Ok(s) => is_server_error(s), Err(raw) => false }'
```

The [proof rules](../design/verification.md#private-record-invariants) explain what the verifier assumes about a private record. Use `--json` to see `invariants` with their files and conditions. A failed construction reports `record_invariant`. A caller that bypasses a required check can fail with `precondition`. Trying to construct `Status` outside the module is a native `private_constructor` error.

### Prove a slice read

For byte input, [check a complete search loop](../examples/contracts/README.md#prove-a-search-over-binary-input). Its `all` invariant proves that none of the earlier bytes matched.

The [first-element query](../examples/contracts/first.slop) calls [`get`](../examples/contracts/lookup.slop) with index zero. It must return `Ok(xs[0])` for any nonempty input and `Err(0)` for an empty one.

```sh
./slop focus first --file examples/contracts/first.slop --prove
./slop focus first --file examples/contracts/first.slop --prove --body 'Ok(xs[0])'
./slop focus first --file examples/contracts/first.slop --prove --body 'if xs.len == 0 then Err(0) else get(xs,xs.len-1)'
```

The first command proves five obligations across two functions. The second fails on `[]` because there is no element at index zero. The third stays in bounds and returns the last element. On `[0, 1]` it returns 1, and the contract requires 0. Focus [replays the helper](#when-a-helper-promises-too-little) to check that the same input fails with its actual body.

The solver may choose a different example. With `--json`, the input `[0, 1]` appears as `{"len":2,"default":0,"items":[[1,1]]}`. Each pair gives an index and its value. All other positions hold the default. This [sparse format](../design/verification.md#read-only-slice-contracts) also works for very long inputs.

### Prove a first element or a fallback

[The optional query](../examples/contracts/optional.slop) returns `None` on empty input or `Some(xs[0])` otherwise. [The caller](../examples/contracts/first_or.slop) returns a fallback only on `None`.

```sh
./slop focus first_or --file examples/contracts/first_or.slop --prove
./slop focus first --file examples/contracts/optional.slop --prove --body 'None'
./slop focus first --file examples/contracts/optional.slop --prove --body 'if xs.len == 0 then None else Some(xs[xs.len-1])'
```

The first command proves both functions. The second tries a body that always returns the wrong case on nonempty input. The third tries a body that can pick the right case with the wrong payload. For example, on `[1, 0]` it returns `Some(0)` when the contract requires `Some(1)`. The solver can choose other inputs.

With `--json`, a missing value appears as `"None"` and a present zero as `{"Some":0}`. The [proof profile](../design/verification.md#optional-results) covers this concrete `u32` query.

### Check a parallel worker

```sh
./slop focus lines --file examples/contracts/parallel_count.slop --prove --no-z3
./slop focus lines --file examples/contracts/parallel_count.slop --prove --no-z3 \
  --replace 'jobs,10,count' 'jobs,11,count'
```

The second command changes the byte the worker counts while keeping LF as the chunk delimiter. The postcondition still requires an LF count. A single vertical tab (byte 11) makes the two results differ. The diagnostic may show a different example. With `--no-z3`, Slop checks the counts against a complete input. With the ordinary verifier, a `count` witness can describe a possible prefix count that still needs checking against concrete bytes.

In [parallel echo](../examples/contracts/parallel_echo.slop), try strengthening the worker's requirement from `part.len>0` to `part.len>=2`. The caller cannot establish that requirement for a one-byte input. A `chunk` witness shows the interval and the worker arguments.

The [supervised counter](../examples/contracts/supervised_count.slop) also handles workers that disappear. Try making it report a successful count of zero after a lost reply.

```sh
./slop focus checked --file examples/contracts/supervised_count.slop --prove --no-z3 \
  --body 'match try_sum_chunks(src,10,jobs,10,count) { Ok(n)=>Ok(n), Err(at)=>Ok(0) }'
```

One LF byte is enough to break that promise. A `supervision` witness tells you which worker can lose confirmation and where the unconfirmed range begins.

### Prove an output contract

```sh
./slop focus main --file examples/contracts/hello.slop --prove --no-z3
./slop focus main --file examples/contracts/hello.slop --prove --no-z3 \
  --replace print_line print_bytes
```

The first command proves the [greeting](../examples/contracts/hello.slop). The second checks a version that prints the same text without the final newline. Focus shows the expected output in the contract and the actual bytes as `stdout="Hello from Slop!"`. The edit stays in memory. Use `--json` to see the length and bytes in `outcome.stdout`.

The [echo program](../examples/contracts/echo.slop) calls a helper once per byte. At the start of each iteration, its invariant says that the output so far matches the input prefix. Replace `emit(src[i])` with `emit(42)` to see which [induction step](../design/verification.md#induction-and-termination) can fail.

### Prove an append

```sh
./slop focus append --file examples/contracts/countdown.slop --prove --no-z3
./slop focus append --file examples/contracts/countdown.slop --prove --no-z3 \
  --body '{ xs.push(n)
  xs.set(0,n) }' --json
```

The first command checks 25 questions about the source and 50 about the [storage model](../design/verification.md#vector-certificates) without Z3. The edit always writes the right value at the end. It also overwrites the first slot. For a nonempty vector whose first value differs from `n`, that breaks [the promise to preserve earlier elements](../examples/contracts/README.md#prove-what-an-append-preserves). Compare `inputs.xs` with `outcome.xs` in the failure report.

Try replacing `first=view[0]` with `first=xs.pop()+view[0]` in `main`. The compiler reports [the live view](#find-the-view-blocking-a-write) before any solver query.

### Prove a custom variant

```sh
./slop focus alert --file examples/contracts/reading.slop --prove
./slop focus classify --file examples/contracts/reading.slop --prove \
  --replace 'n >= 100' 'n > 100'
```

The [classifier](../examples/contracts/reading.slop) groups `Missing` and `Offline` in one arm. It reads a signed value only in the `Sample(n)` arm. A separate function calls the classifier and raises an alert for the `High` band.

The second command changes just the implementation. Focus reports `Sample(100)`. The new body returns `Normal` where the contract requires `High`. [Read the proof rules](../design/verification.md#user-defined-tagged-unions) for grouped labels and imported types.

### Prove a generic variant

```sh
./slop focus step --file examples/contracts/readings.slop --prove
./slop focus step --file examples/contracts/readings.slop --prove \
  --replace 'n +% 1' 'if n==255 then 0 else n +% 1' --json
```

The first command proves `step[u8]` and `step[u16]`. The edit forces the counter back to zero at 255. The proof still holds for `u8`. Focus reports a `postcondition` failure in `step[u16]` with input `Sample(255)` and result `Sample(0)`. The contract requires `Sample(256)`.

Focus checks the edit in memory. Run the first command again to see both widths pass. [The tests](../lab/test_data_contracts.py) also check that a cached proof gives the same counterexample after another type is added.

### Prove a generic function

```sh
./slop focus first --file examples/contracts/generic_first.slop --prove
./slop focus next --file examples/contracts/successor.slop --prove --json
./slop focus next --file examples/contracts/successor.slop --prove --body 'if x==65535 then 0 else x +% 1'
```

[The first example](../examples/contracts/generic_first.slop) uses the definition in the [language design](../design/language.md#reading-a-definition). Focus reports `first[u16]` and `first[u32]` because those are the two types its callers use. The proof covers exactly those specializations.

[The successor](../examples/contracts/successor.slop) wraps at `T.max`. The last command tries to wrap at 65,535 regardless of the type. It works for `u16`. Focus points to `next[u32]` with input 65,535, where the proposed body returns 0 and the contract requires 65,536.

A JSON reply lists the selected function's `instances`. If a body fails native type checking before the solver runs, the `instance` field names the specialization being checked. The full report includes `type_arguments` and effects for each generic function instance. The top-level effects combine the effects of the selected instances. For an edit, `effect_changes` uses `null` on the missing side of a new or retired instance. An [unused generic function](../design/verification.md#generic-function-proofs) needs a concrete caller before the proof can succeed.

### Prove an overflow policy

[The charge example](../examples/contracts/charge.slop) doubles a price and adds a fee. The contract uses mathematical integers. An `Ok` must carry the exact total. An `Err` is allowed only when the total exceeds `u32.max`.

```sh
./slop focus pair_cost --file examples/contracts/charge.slop --prove
./slop focus pair_cost --file examples/contracts/charge.slop --prove --body 'plus(price *| 2,fee)'
```

The first command checks the multiplication and [the addition helper](../examples/contracts/checked.slop). If `price *? 2` overflows, postfix `?` returns the error and skips `plus`.

The second command switches to saturating multiplication. For example, at a price of 2,147,483,648 and a fee of 0, the mathematical total is 4,294,967,296. Saturation drops one unit and the helper returns `Ok(4294967295)`. Focus exits with status 1 and can choose any failing input. When the replay says `reproduced`, the checked helper bodies fail on that same input. [An execution test](../lab/test_integer_contracts.py) separately runs both versions without the logical clauses.

### Prove a signed distance

```sh
./slop focus distance --file examples/contracts/distance.slop --prove
./slop focus magnitude --file examples/contracts/distance.slop --prove \
  --body 'if x < 0 then Ok(-x) else Ok(x)'
./slop focus magnitude --file examples/contracts/distance.slop --prove \
  --body 'if x < 0 then Ok(0 -| x) else Ok(x)'
```

The [original](../examples/contracts/distance.slop) checks subtraction before taking the magnitude. Both edits fail for `x = -32768`. Direct negation would produce 32768, which exceeds `i16.max`. Saturation returns `Ok(32767)` where the contract requires `Err(Overflow)`.

For division, run `./slop focus split --file examples/contracts/division.slop --prove`. The [contract](../examples/contracts/division.slop) uses `trunc_div` and `trunc_rem` to [match machine rounding](../design/verification.md#signed-arithmetic) on negative inputs.

### Check a payment

The [payment example](../examples/contracts/payment.slop) moves 4 between two balances, starting at 10 and 3. Its [transfer helper](../examples/contracts/accounts.slop) needs enough funds and room for the deposit.

```sh
./slop focus example --file examples/contracts/payment.slop --prove
./slop focus example --file examples/contracts/payment.slop --prove --replace 'money,4' 'money,11'
./slop focus pay --file examples/contracts/payment.slop --prove --body 'transfer(mut balances.debit,mut balances.debit,0)'
```

The first request proves that the final balances are 6 and 7. The other two fail. A payment of 11 fails the caller's requirement at `pay`. The native checker rejects a second loan of the same field even for a payment of zero.

### Reuse proofs after an edit

On Linux and macOS, Focus uses the [shared cache](../design/shared-cache.md#where-the-records-live) by default. Pass `--cache-dir DIR` to choose a trusted private directory outside any checkout. Try this Linux example on a temporary copy of the payment program—both versions of `transfer` add the same amount to the destination.

```sh
work=$(mktemp -d)
cp examples/contracts/payment.slop examples/contracts/accounts.slop "$work/"
./slop focus example --file "$work/payment.slop" --prove --cache-dir "$work/cache" --cache-stats
sed -i 's/dst = dst+n/dst = n+dst/' "$work/accounts.slop"
./slop focus example --file "$work/payment.slop" --prove --cache-dir "$work/cache" --cache-stats
```

The first request proves `transfer`, `pay` and `example`. The second proves the changed `transfer` and reuses both callers' proofs. The eight obligations in the report cover the whole program. In proof JSON, `calls` gives the number of calls to Slop functions in the source. If a loop proof checks a test twice, the report includes the extra obligations and counts that call once. On success, `--cache-stats` writes a separate JSON line to stderr with `checked` and `reused` function counts and a decision for each function. A third unchanged request can reuse all three.

Now try changing the helper's requirement from `n <= src` to `n < src`. The caller still allows a transfer of the entire balance, so Focus should report a precondition failure in `pay`. A broken helper also blocks the proof even when its contract stays the same. A failed edit leaves the last successful cache entry intact.

Focus still checks the current sources and rejects a stale `--against` revision, even on a cache hit. Set `SLOP_CACHE_MAX_GB=0` to turn off the shared cache and run every proof from scratch. The [proof cache](../design/verification.md#when-a-proof-can-be-reused) and [native build cache](../bootstrap/README.md#persistent-native-cache) can share a private directory because they store separate files. Cache overhead can outweigh the savings on small inputs.

### Read a proof result

- Success reports the function count, the call count and the number of proof obligations. With `--json`, each function lists its effects and reports `contract`, [`lemma`](../design/verification.md#lemmas) or `safety_only`. A condition such as `out >= 0` on a `u32` result allows every value and gets a warning.
- For a body edit, `effects_before` and `effect_changes` compare the old and new bodies with the same proposed imports. If the original program fails to type-check, those fields are `null`. An empty list means no change.
- On failure, `--json` writes a diagnostic to stderr. A witness can include `inputs`, the `arguments` at a call or an `outcome`. An `input` witness comes directly from the checked expression. A `contract` witness uses a result that the callee's contract allows, even if its actual body never returns that value. Check whether the callee needs a tighter promise.
- Focus rechecks the revision before reporting the proof result. A stale input, unsupported construct, unknown solver result or impossible precondition cannot produce a successful proof.

Start with signed or unsigned integers, Booleans, records and named calls. Slop also checks [loop invariants and recursive calls](../examples/contracts/README.md#prove-a-loop-and-a-recursive-call). Every function in every loaded file must fit the [proof rules](../design/verification.md#what-focus-proves-today). The selected function needs an `ensures` clause. With a `main` function, you can [check, build or run the same file](../docs/verification.md#verify-a-program-before-you-run-it) directly, since verification is on by default. A successful proof covers the source model and leaves generated C, the runtime and the compiler itself unproved.

### When a helper promises too little

The [two helpers in this example](../examples/contracts/witness.slop) both promise `out <= x`. The caller needs `out == x`. Both commands below fail the same proof.

```sh
./slop focus copy --file examples/contracts/witness.slop --prove --body 'bounded(x)'
./slop focus copy --file examples/contracts/witness.slop --prove --body 'zero(x)'
```

- `bounded` returns `x`. Its contract would allow it to return 0 for an input of 1. Focus checks the same input against the helper's proved equations and sees that the failure disappears. The helper could promise equality.
- `zero` always returns 0. The failure still happens when Focus uses the helper's equations. Tightening the promise alone would leave a broken helper.

With `--json`, look for `replay.status` equal to `not_reproduced`, `reproduced` or `unknown`. A `difference` names the first direct helper whose allowed result differs from its computed value. Replay only explains one input, and the proof failure stays final.

### See what a contract leaves open

Add `--outcomes` to see whether a contract allows two results for the same input. You can do this before the body is right. This draft always returns 0.

```sh
cat >build/draft.slop <<'END'
// Return the index of the largest reading.
pub fn max_index(in xs:[i32])->usize !{}
  requires xs.len>0
  ensures out<xs.len && all(0,xs.len,|i| xs[i]<=xs[out])
= 0
END
./slop focus max_index --file build/draft.slop --prove --outcomes
```

Focus rejects the draft and shows two indices that the contract accepts for the same readings. Which one should win a tie? Settle that in the contract and ask again. Once every input has one result, write the body.

A contract can also ask for the impossible. If it allows no result for the input that failed, Focus says so. Fix the contract first, because no body can meet it.

With `--json`, look for `outcomes` in the report or error (session replies include it too). If you combine `--outcomes` with `--preview` or `--save`, pass `--json` as well. See [what each status means](../design/verification.md#what-a-contract-leaves-open).

## Add a reply case

Suppose a worker can now be cancelled. Ask Focus what would break if you added `Cancelled` to [`Reply`](../examples/reply.slop).

```sh
./slop focus Reply --file examples/reply.slop --add-case Cancelled
```

Expect exit status 1. The match in `show` at line 3, column 30 needs an arm for `Cancelled`. Supply the expression for that arm and a call in `main` to exercise it.

```sh
./slop focus Reply --file examples/reply.slop --add-case Cancelled \
  --arm 'print_line("cancelled")' --append-main 'show(Cancelled)'
```

You get the proposed source back. The original file still has three cases. To run this single-file preview, save it to a temporary directory yourself.

```sh
work=$(mktemp -d)
./slop focus Reply --file examples/reply.slop --add-case Cancelled \
  --arm 'print_line("cancelled")' --append-main 'show(Cancelled)' > "$work/reply.slop" &&
  ./slop run --no-verify "$work/reply.slop"
```

The copy prints `42`, `offline`, `waiting` and `cancelled` on separate lines. For a case that carries a value, give it a type and name the payload in the new arm.

```sh
./slop focus Reply --file examples/reply.slop --add-case 'Timeout(usize)' \
  --bind ms --arm 'print_num(ms)' --append-main 'show(Timeout(35))'
```

### Choose different arms for different matches

Use `--matches --json` before the edit. Each row has a `site` number. Two instances of the same generic match share one number because they share source code. In this example there is one site. The shell commands below use Slop's `jq` from `make apps` to read the revision.

```sh
revision=$(./slop focus Reply --file examples/reply.slop --matches --json | ./slop jq -r .revision)
./slop focus Reply --file examples/reply.slop --add-case Cancelled \
  --against "$revision" --arm-at 1 'print_line("cancelled")' --json
```

- `--arm EXPR` supplies a default for all checked matches on this type. Use `--arm -` to read it from stdin. Repeat `--arm-at SITE EXPR` for individual overrides. Each site can have one override, and `--arm-at` requires `--against`. Omit the default to find any sites you missed.
- `--append-main CALL` adds one direct call to a `Unit` entry point. Focus wraps a single expression in a block when needed. Only a run can tell you whether the call actually reaches the new arm.
- A case change starts with a working file-based program. Focus adds one variant to a project union. It leaves built-in `Result`, the standard library and unrelated types alone. Only reachable files and instantiated generic bodies contribute checked matches. Unused templates can still need changes when first instantiated.
- Focus reparses the proposal, verifies the original import links and checks the whole program through C generation. A missing arm gives exit status 1 and a list of matches with the missing cases at each one. An independent error can stop checking sooner. No failed request prints a partial preview or C.
- `--add-case` implies a preview. In a multi-file program, plain output labels each changed file. Use `--json` for exact `edits`. Apply them in reverse order per `file` using the original `start` and `end` offsets and replacement `text`. Match locations describe the proposed source, while `site` numbers stay tied to the original revision. A newly introduced match has no original number. Pass `--emit-c` to get just the checked C.

## Find the view blocking a write

The [line offsets example](../examples/line_offsets.slop) walks a vector through a read-only view. Try appending to that vector inside the loop.

```sh
./slop focus main --file examples/line_offsets.slop --root . \
  --replace 'print_num(offset.raw)' 'starts.push(offset)'
```

Slop rejects the write on line 19. The view created on line 14 still points into `starts`, and growing that vector could move its storage. Line 18 uses the view again on the next iteration of the loop.

Move the write below the last use of the view. For example, this compiles without copying the vector.

```slop
fn main()->Unit = {
  let mut xs = Vec[usize]()
  let items = xs.view()
  print_num(items.len)
  xs.push(7)
}
```

Slop goes by statement order, so a `return` or `break` after the write makes no difference. A loop that uses the view counts as a whole, and so does an expression such as `xs.push(view[0])`. Write after the loop, or store the value in a local first.

Add `--json` to the failing command to see `code` set to `live_view`. The primary range marks the write, the `mut` argument or the move. The `owner` field identifies the protected place and `view` names the binding. The `related` entries mark `view_created` and `view_used`. A view of `pair.left` still allows a write to `pair.right`. A view of one indexed row borrows the whole containing vector.

## Positions and revisions

`--json` returns a version 1 view with the name, revision, file and byte ranges where available. Offsets start at zero, count UTF-8 bytes and exclude the end. Line numbers and byte columns start at one. `declaration`, `body` in a source view and `file_span` in diagnostics refer to the file. `--at`, `--range`, expression spans and `body` in an edit diagnostic are relative to the body. A missing final delimiter can point to its end, with the original compiler diagnostic preserved in `original`.

Get the `revision` from a JSON view and pass it back with `--against` on any edit to reject a stale request. Both `--range` and `--arm-at` require it. A preview leaves the files alone. Recheck the key before applying any edits outside Focus. A revision covers the compiler binary, mode, target, name, source paths, full texts and resolved dependencies. Switching to a different standard library directory invalidates an edit even if the selected files have identical contents. Full and compact views of the same function share the key. The [Slop implementation](../compiler/host_digest.slop) uses [BLAKE2s](https://www.rfc-editor.org/rfc/rfc7693.html) for change detection. These keys provide no authentication.

## Testing and compatibility

The [case tests](test_focus_case.py) apply the returned ranges in a temporary tree and compare generated C with a clean build. The [view tests](test_view_diagnostics.py) compare terminal and JSON locations and exercise fixes with vector allocation tracing.

Run `make check-focus` with the [development dependencies](../docs/development.md#development-setup) to compare the native views with [Python Focus](focus.py) and check both accepted edits and rejections against fresh compiles. The [comparison](check_focus.py) checks spans, effects and instance counts against the original files and a separate compiler index. For the [contract examples](../examples/contracts), it compares five views per function. Run `make check-proofs` to check the proofs themselves. The [native tests](test_native_focus.py) also exercise imports, scope, typed queries, stale revisions and Unicode edits with no tools on the child's `PATH`.

Python Focus gives each compiler request up to 60 seconds through its [diagnostic helper](diagnostics.py). You can change that limit by setting `SLOP_COMPILER_TIMEOUT` to a positive number of seconds. A timeout reports a compiler failure without a source span. For edit sessions, `tools.recheck --timeout` sets a separate deadline for each frame.

To replay earlier agent answers without running the repaired compilers, follow the [saved repair instructions](../benchmarks/README.md#native-focus) at `08c2c91`. The replay checks the original prompts byte for byte and stops if the source has changed.

The Python tool still generates separate revision keys for `tools.recheck` and the benchmarks, and native and Python keys are not interchangeable. Each `./slop focus` run reads the sources again. Only `--prove` accepts a [proof cache](#reuse-proofs-after-an-edit). To reuse checked functions within one process, use [edit sessions](../bootstrap/README.md#compiler-edit-sessions).
