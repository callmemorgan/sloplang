# Native Focus

Focus shows you a function with the definitions it uses, finds callers and checks proposed edits in memory. It never writes your files or runs the edited program.

After [`make check`](../README.md#build-and-run), Focus runs inside the Slop compiler without Python or a C toolchain. Pass `--file PATH` for a program or leave it off to inspect the compiler itself. Project imports start in the entry file's directory unless you pass `--root DIR`. Use [`--std-root DIR`](../bootstrap/README.md#standard-library-root) to select the same library as your build.

[Find callers](#follow-callers-across-files) · [Check an edit](#check-a-proposed-edit) · [Try a type change](#add-a-reply-case) · [Use JSON revisions](#positions-and-revisions)

## Read a function in context

```sh
./slop focus check_op --compact
./slop focus first_line --file examples/first_line.slop --root .
./slop focus show --file examples/reply.slop --with-callers
```

A plain view needs valid syntax and module structure. It can still show unresolved calls marked with `?`. The [module loader](../compiler/host_load.slop) rejects invalid import order, cycles and paths outside the root. Only the entry unit's definitions and explicitly imported public names are visible. For compiler queries, the files in `compiler/` form one unit.

- `--callers` lists direct references in the entry unit in declaration order. A constructor in a pattern is separate from a call that creates a value.
- `--with-callers` includes the callers' definitions and shares their dependencies.
- `--compact` labels omitted fields and cases. Match contexts and explicit type lookups stay complete. Checking always uses the full source.

## Ask the checker

```sh
./slop focus count --file examples/overlap.slop --checked --json
./slop focus count --file examples/overlap.slop --at 47
./slop focus Reply --file examples/reply.slop --matches
```

The first command runs through C generation. For each concrete function instance, it reports the result type, effects, local bindings and calls, including implicit `self` where recorded. Compiler mode reports `null` effects. Unused generic functions have no checked instances.

`--at BYTE` finds the innermost expression with a recorded type at a byte offset in the body. In [the overlap example](../examples/overlap.slop), the call `starts_with(i,pattern)` occupies bytes `[47,69)`. It returns `Bool`, and the compiler supplied `self`.

`--matches` takes a visible tagged union name, including the built-in `Result`. It lists each resolved match on that type in the entry program and its imports. A generic function can contribute multiple instances at one source location. If you add `Cancelled` to `Reply`, this query points to `show` at line 3, column 30 and names the missing case.

This diagnostic query collects missing arms for the selected type, exits with status 1 if any are missing and never emits C. Other errors may stop the search early. A clean result leaves runtime behavior for tests to cover.

## Follow callers across files

Run `./slop focus run_batch --file tools/test.slop --root . --callers --all-files` to see both `tools/test.slop.compile_window` and `tools/test.slop.execute_window`. To follow `std/process.slop.run_batch` all the way to `main`, try the first command below. The second searches Slop's own compiler.

```sh
./slop focus run_batch --file tools/test.slop --root . --with-callers --transitive --compact
./slop focus check_call --callers --transitive
```

- By default, `--callers` searches the entry unit. For compiler queries the combined compiler sources form one unit.
- `--all-files` includes direct callers in the program's reachable imports. It skips unrelated files on disk.
- `--transitive` also searches across files and follows callers back through their callers, nearest first. Each function appears once, even if there is a cycle.
- Names visible at the entry point take precedence. If multiple helpers share a private name, pass the exact name Focus prints, such as `std/process.slop.run_batch`. A path starting with `std/` belongs to the selected library, and Focus adds `./` to a project path like `./std/same.slop` to keep the two files distinct.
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

Only functions declared in the entry unit can be edited. The compiler checks that the replacement stays inside that body and rechecks the program through C generation. It never follows new imports introduced by the replacement, leaves files untouched and skips linking and execution.

- `--body EXPR` replaces the whole body. `--body -` reads an expression from stdin.
- `--replace OLD NEW` requires exactly one occurrence of `OLD` in the body. `--patch` reads a JSON `[old,new]` pair from stdin.
- `--range START END TEXT --against REVISION` targets a byte range and rejects a split inside a UTF-8 character. For repeated text, `--json` gives up to eight candidate ranges including overlaps.
- `--emit-c` writes the generated C to stdout on success. With `--json`, errors still go to stderr.
- A successful JSON edit reports `body_checked` as `false` if the template had no concrete uses. Only the syntax and signature of that function were checked.

## Add a reply case

Suppose a worker can now be cancelled. Use a copy of [the reply example](../examples/reply.slop) so you can change the type and see what breaks. Use a fresh filename if you already have work in `build/reply.slop`.

```sh
cp examples/reply.slop build/reply.slop
./slop focus show --file build/reply.slop --with-callers
```

`show` handles each possible reply. Its caller, `main`, sends one of each. In your editor, change the first line of the copy.

```slop
type Reply = Ok(usize) | Failed(Bytes) | Pending | Cancelled
```

Ask the compiler which matches need another branch.

```sh
./slop focus Reply --file build/reply.slop --matches
```

Expect exit status 1. Focus points to `show` at line 3, column 30 and names the missing case, `Cancelled`. Replace the last arm of `show` with these two lines.

```slop
  Pending => print_line("waiting"),
  Cancelled => print_line("cancelled")
```

```sh
./slop focus Reply --file build/reply.slop --matches
./slop run build/reply.slop
```

The match is complete, but the program still prints only `42`, `offline` and `waiting`. Add `show(Cancelled)` after `show(Pending)` in `main` and run the program again. Now you should see a fourth line, `cancelled`. The [regression test](test_cli.py) checks both the missing arm and the new output.

## Positions and revisions

`--json` returns a version 1 view with the name, revision, file and byte ranges where available. Offsets start at zero, count UTF-8 bytes and exclude the end. Line numbers and byte columns start at one. `declaration`, `body` in a source view and `file_span` in diagnostics refer to the file. `--at`, `--range`, expression spans and `body` in an edit diagnostic are relative to the body. A missing final delimiter can point to its end, with the original compiler diagnostic preserved in `original`.

Get the `revision` from a JSON view and pass it back with `--against` on any edit to reject a stale request. Only `--range` requires it. A revision covers the compiler binary, mode, target, name, source paths, full texts and resolved dependencies. Switching to a different standard library directory invalidates an edit even if the selected files have identical contents. Full and compact views of the same function share the key. The [Slop implementation](../compiler/host_digest.slop) uses [BLAKE2s](https://www.rfc-editor.org/rfc/rfc7693.html) for change detection. These keys provide no authentication.

## Testing and compatibility

Run `make check-focus` with the [development dependencies](../GUIDE.md#development-setup) to compare the native views with [Python Focus](focus.py) and check both accepted edits and rejections against fresh compiles. The [comparison](check_focus.py) also checks spans, effects and instance counts against the original files and a separate compiler index. The [native tests](test_native_focus.py) also exercise imports, scope, typed queries, stale revisions and Unicode edits with no tools on the child's `PATH`.

To replay earlier agent answers without running the repaired compilers, follow the [saved repair instructions](../benchmarks/README.md#native-focus) at `08c2c91`. The replay checks the original prompts byte for byte and stops if the source has changed.

The Python tool still generates separate revision keys for `tools.recheck` and the benchmarks, and native and Python keys are not interchangeable. Each `./slop focus` run starts fresh. To reuse checked functions within one process, use [edit sessions](../bootstrap/README.md#compiler-edit-sessions). The [disk cache](../bootstrap/README.md#persistent-native-cache) is a separate option for native builds.
