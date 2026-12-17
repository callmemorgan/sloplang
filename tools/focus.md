# Native Focus

After `make check`, `./slop focus` runs in the Slop compiler without Python or a C toolchain. It reads the live compiler sources by default. Pass `--file` for an ordinary program. The search root defaults to the entry file's directory, and `--root DIR` overrides it.

## Read a function in context

```sh
./slop focus check_op --compact
./slop focus first_line --file examples/first_line.slop --root .
./slop focus show --file examples/reply.slop --with-callers
```

A plain view needs valid syntax and module structure. It can still show unresolved calls marked with `?`. The [module loader](../compiler/host_load.slop) rejects illegal import order, cycles and paths outside the root. Only the entry unit's definitions and explicitly imported public names are visible. For compiler queries, the files in `compiler/` form one unit.

- `--callers` lists direct references in the entry unit in declaration order. A constructor in a pattern is separate from a call that creates a value.
- `--with-callers` includes the callers' definitions and shares their dependencies.
- `--compact` labels omitted fields and cases. Match contexts and explicit type lookups stay complete. Checking always uses the full source.

## Ask the checker

```sh
./slop focus count --file examples/overlap.slop --checked --json
./slop focus count --file examples/overlap.slop --at 47
./slop focus Reply --file examples/reply.slop --matches
```

The first command runs through C emission. For each concrete function instance it reports the result type, effects, local bindings and calls, including implicit `self` where recorded. Compiler mode reports `null` effects. Unused generic functions have no checked instances.

`--at BYTE` finds the innermost expression with a recorded type at a byte in the body. In [the overlap example](../examples/overlap.slop) the call `starts_with(i,pattern)` occupies bytes `[47,69)`. It returns `Bool` and the compiler supplied `self`.

`--matches` takes a visible tagged union name, including the built-in `Result`. It lists each resolved match on that type in the entry program and its imports. A generic function can contribute multiple instances at one source location. If you add `Cancelled` to `Reply`, this query points to `show` at line 3, column 30 and names the missing case.

This diagnostic query collects missing arms for the selected type, exits with status 1 if any are missing and never emits C. Other errors may stop the search early. A clean result leaves runtime behavior for tests to cover.

## Follow callers across files

Run `./slop focus run_batch --file tools/test.slop --root . --callers --all-files` to see both `tools/test.slop.compile_window` and `tools/test.slop.execute_window`. To follow a runtime operation through `std/process.slop.run_batch` all the way to `main`, try the first command below. The second searches Slop's own compiler.

```sh
./slop focus proc_batch --file tools/test.slop --root . --with-callers --transitive --compact
./slop focus check_call --callers --transitive
```

- `--all-files` searches the entry program and its reachable imports while skipping unrelated files on disk. Compiler queries cover the combined compiler sources. Without either flag, caller output stays local.
- `--transitive` includes direct callers and their callers, nearest first, and stops cleanly on cycles. Each function appears once in the caller list.
- Names visible at the entry point take precedence. If multiple helpers share a private name, pass the exact root-relative name such as `std/process.slop.run_batch`.
- `--with-callers` includes the selected definitions with their source locations. Add `--compact` to trim definitions down to signatures in cross-file mode.
- `--json` includes a qualified `symbol`, `callers` and `sites`. Each site records a caller, callee, file, byte range, line, column and depth. Depth 1 is a reference to the requested symbol. A caller can have several sites, including multiple paths to the same symbol.

Focus counts named callbacks and constructor uses, including references inside unused templates, and ignores match patterns. This is a source-level search. A reference can appear even if it never runs. Use `--checked` to validate the whole program through C generation. Edits stay limited to an entry function.

## Check a proposed edit

```sh
./slop focus count --file examples/overlap.slop --replace 'hits+1' '1+hits'
printf '%s\n' '["hits+1","1+hits"]' | ./slop focus count --file examples/overlap.slop --patch
./slop focus letter --body 'contains("abc",true)' --json
```

The first two commands check the same change. The third deliberately fails. Argument 2 needs `u8` and got `Bool` at body bytes `[15,19)`.

Only a function declared in the entry unit can be edited. The compiler checks that the replacement stayed inside that body and rechecks the program through C generation. It never follows new imports introduced by the replacement. It leaves files untouched and skips linking and execution.

- `--body EXPR` replaces the whole body. `--body -` reads an expression from stdin.
- `--replace OLD NEW` requires exactly one occurrence of `OLD` in the body. `--patch` reads a JSON `[old,new]` pair from stdin.
- `--range START END TEXT --against REVISION` targets a byte range and rejects a split inside a UTF-8 character. For repeated text, `--json` gives up to eight candidate ranges including overlaps.
- `--emit-c` writes the generated C to stdout on success. With `--json`, errors still go to stderr.
- A successful JSON edit reports `body_checked` as `false` if the template had no concrete uses. Only the syntax and signature of that function were checked.

## Positions and revisions

`--json` returns a version 1 view with the name, revision, file and byte ranges where available. Offsets start at zero, count UTF-8 bytes and exclude the end. Line numbers and byte columns start at one. `declaration`, `body` in a source view and `file_span` in diagnostics refer to the file. `--at`, `--range`, expression spans and `body` in an edit diagnostic are relative to the body. A missing final delimiter can point to its end, with the original compiler diagnostic preserved in `original`.

Get the `revision` from a JSON view and pass it back with `--against` on any edit to reject a stale request. Only `--range` requires it. A revision covers the compiler binary, mode, target, name, source paths, full texts and resolved dependencies. Full and compact views of the same function share the key. The [Slop implementation](../compiler/host_digest.slop) uses [BLAKE2s](https://www.rfc-editor.org/rfc/rfc7693.html) for change detection. These keys provide no authentication.

## Testing and compatibility

Run `make check-focus` with the [development dependencies](../GUIDE.md#build-and-run) to compare the native views with [Python Focus](focus.py) and check both accepted edits and rejections against fresh compiles. The [comparison](check_focus.py) also checks spans, effects and instance counts against the original files and a separate compiler index. To replay earlier agent answers without running their code, use `python3 -m benchmarks.repair_pilot --native-focus`. The [native tests](test_native_focus.py) also exercise imports, scope, typed queries, stale revisions and Unicode edits with no tools on the child's `PATH`.

The Python tool still supplies the separate revision keys for `tools.recheck` and the benchmarks. Native and Python keys are not interchangeable. Each `./slop focus` invocation starts fresh. See [compiler edit sessions](../bootstrap/README.md#compiler-edit-sessions) for reusing checked functions between edits.
