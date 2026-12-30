# Use Slop in your editor

`slop lsp` brings everything the compiler knows into your editor. As you type, it flags mistakes, shows signatures and effects, completes names, fields, methods, imports, and `_` holes, offers quick fixes, and displays inline type and effect hints. It can also find every use of a name, rename it across files, and format your code. It works with any editor that speaks the [Language Server Protocol](https://microsoft.github.io/language-server-protocol/) (LSP).

Build Slop with `make check` first. The server needs Python 3.12 or newer. Then tell your editor how to start it.

In Neovim 0.11 or newer, add this to `init.lua`:

```lua
vim.filetype.add({ extension = { slop = "slop" } })
vim.lsp.config("slop", {
  cmd = { "/path/to/sloplang/slop", "lsp" },
  filetypes = { "slop" },
  root_markers = { ".git" },
})
vim.lsp.enable("slop")
```

In Helix, add this to `languages.toml`:

```toml
[language-server.slop]
command = "/path/to/sloplang/slop"
args = ["lsp"]

[[language]]
name = "slop"
scope = "source.slop"
file-types = ["slop"]
roots = [".git"]
comment-token = "//"
language-servers = ["slop"]
```

Other editors need the same command, `/path/to/sloplang/slop lsp`, for files that end in `.slop`. VS Code can only start a language server through an extension, and there isn't one for Slop yet.

## What you get

| In the editor | What it shows |
| --- | --- |
| Mistakes | What the compiler says about your unsaved code, in every file that uses it. |
| Hover | The comment, signature, contract and effects of a function, the declaration of a type, or the type of a local. |
| Go to definition | Where a name is declared, including in the standard library. On the path in a `use` line, it opens that file. |
| Find references | Every use in the project, like [`slop refs`](refs.md). |
| Rename | The edits for every file, checked the same way as [`slop rename`](rename.md). |
| Format | The same layout as [`slop fmt`](fmt.md). It only replaces the lines that change. |
| Completion | Compiler-checked suggestions on `_` (like [`slop holes`](holes.md)), plus local, module, built-in, and standard library prefixes (adding missing `use` lines), record fields and `Vec`/`ByteVec`/slice methods after `.`, and module paths and exported symbols in `use` lines. |
| Code actions | Quick fixes from compiler diagnostics: insert missing `match` arms, add or update `!{...}` effect annotations, and import missing public symbols from project modules or `std`. |
| Inlay hints | Inferred types on untyped `let` bindings, inferred `!{...}` effect summaries on functions without declared effects, and proof status when `--contracts` is enabled. |
| Outline | The functions, types, fields and cases in a file. |

The server never writes to your files. Your editor makes the edits, so you can undo them. Some editors change files that aren't open without saving them, so save all files after a rename.

### Unsaved code

Everything works on the text in your editor, saved or not. If you change a signature in one file, the calls in other files show the mistake right away, even in files that aren't open.

A syntax error doesn't stop the rest. Until you fix it, hover, definitions, references and the outline use the last version of that file that could be read, and point at the right place in your new text. Rename and format wait, because they change the text that's there now.

Slop waits 0.1 seconds after a single edit. If you make another change while a check is waiting or running, Slop cancels that check and waits 0.2 seconds after your last change. Other requests don't wait for a check to finish.

### Completion, quick fixes and inlay hints

Completion works on unsaved buffers in four places:

- On a standalone `_`, Slop runs [`slop holes`](holes.md) and lists expressions the compiler accepts there.
- Inside a `use` line, Slop completes project and `std` module paths (leaving out `std.core` and files with `main`) and exported `pub` names inside `{...}`, skipping names already imported.
- After `.`, Slop completes record fields (respecting `opaque` records across modules), `Vec`, `ByteVec`, and slice methods that match the receiver's mutability, `.len` on `Bytes` and views, and `.min`/`.max` on numeric types.
- On an identifier prefix, Slop completes locals in scope, same-file and imported names, built-ins, and unimported `pub` symbols from project modules or `std` (automatically inserting or merging the needed `use` line).

Code actions (`quickfix`) turn compiler diagnostics into exact edits:

- Non-exhaustive `match`: inserts the missing arms, using `Variant(_)` when a variant carries a payload.
- Missing effect: adds or updates the function's `!{...}` effect row.
- Unknown symbol: imports a matching `pub` declaration from another project module or `std`, merging into an existing `use` line when one is already present.

Inlay hints show inferred `: Type` labels on untyped `let` and `let mut` bindings and inferred `!{...}` effect rows on functions without explicit effect annotations. With `--contracts`, functions with contracts also show `[proved]`, `[unproved]`, or `[refuted]` once the saved file has been checked.

### Contracts

By default, the server doesn't prove contracts, because a proof can take a while. To prove the contracts in a file each time you save it, start the server with `--contracts`:

```lua
cmd = { "/path/to/sloplang/slop", "lsp", "--contracts" },
```

An editor can also ask for this with the initialization option `{"contracts": true}`. Take this function, which doubles its argument but promises to return it unchanged:

```slop
pub fn double(x:usize)->usize
  requires x<100
  ensures out==x
= x+x
```

After you save it, the `ensures` line gets an error with an input that breaks it:

```text
the result can violate the postcondition. It fails for x=1
```

If Slop can't prove or disprove a contract, it shows a warning. Both go away with the next edit in the project, because they only count for the text that was checked. If the project doesn't compile when you save, the proof starts as soon as it does. Some proofs need [Z3](../docs/development.md#verification-experiments).

A proof covers the file you save and everything in your project that it uses. A generic function can only be proved for the types it's called with, so save a file that calls it.

## Which files count

A project is a folder that you open in the editor, or the one after `--root DIR`. If you open a single file instead, it's the Git repository around it. If the imports in your files start at a folder above the one you opened, the server tells you which folder to open instead.

Every `.slop` file below that folder counts, except in folders whose name starts with a dot. A Git repository or worktree in such a folder is a project of its own. So is a folder inside your project that you open too: each file belongs to the innermost project.

The server also follows the locks in `slop.packages` to [local packages](../docs/packages.md) next to the project. You can complete their names in a `use` line, view their signatures, and jump to their files. If a lock doesn't match, the error appears on its line in `slop.packages`, or in the program if that manifest lives outside the project. Renaming a symbol inside a locked package is refused.

For a file outside any project, or a new file without a name, the server only checks the syntax and builds the outline.

`--std-root DIR` chooses another standard library.

## What it doesn't do

- The compiler stops at the first mistake in each program. Once you fix it, the next one shows up.
- The compiler only checks a generic function for the types it's called with. If nothing calls it, the server marks its name with a hint.
- The server skips files over 4 MiB and links that lead out of the project. It doesn't treat a folder with more than 20,000 subfolders, such as a home folder, as a project unless it's in a Git repository.
- In Slop's own repository, the server only checks the syntax of files in `compiler/`, because they are built into one unit without importing each other.
- The server runs on Linux and macOS.

If the server can't check your code, for example because you're rebuilding the compiler, it says so in the file and tries again on its own a few times. An edit makes it try again too.

The server keeps a copy of the project's `.slop` files in a temporary folder and removes it at the end. It writes how long each answer took to its error output, which most editors keep in a log.

## How fast it is

We changed a number in the body of `lookup` in [`apps/json/eval.slop`](../apps/json/eval.slop) 32 times, sometimes swapping in a Boolean to trigger a type error. We ran both servers on the same busy machine and alternated which one went first. Both versions reported the same mistakes for every edit.

| 27 files, 9,675 lines | Before | Now |
| --- | ---: | ---: |
| Median time from an edit to the answer, including the pause | 444 ms | 338 ms |
| Server memory after 32 edits, before going idle | 316 MiB | 98 MiB |

The compiler still checks the programs that use the file. Slop reuses what it already knows about declarations whose text hasn't changed, even if they moved to a different line. It also releases the two copies used for each comparison as soon as the check finishes.

In a separate session on the same project, we added a comment before each round of editor requests. The first check took 0.50 seconds. The table below shows the median times across 25 rounds, with a rename in the first eight. The slowest request took 0.56 seconds.

| Request | Time |
| --- | ---: |
| Mistakes after an edit, including the pause | 282 ms |
| Hover | 111 ms |
| Go to definition | 5 ms |
| Find references | 56 ms |
| Outline | 5 ms |
| Format | 10 ms |
| Rename | 467 ms |
