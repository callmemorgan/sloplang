# Rename a name

`slop rename` renames one declaration and everything that refers to it, across every file that uses it. Strings, comments and other things with the same name stay as they are. If it can't make the whole change safely, it changes nothing and tells you why.

Run [`make check`](../README.md#build-and-run) first. Renaming also needs Python 3.11 or later.

```sh
./slop rename Failed Refused --file examples/reply.slop --preview # show the changes
./slop rename Failed Refused --file examples/reply.slop           # make them
```

`--file` can be any file that declares or uses the name. By default, `slop rename` searches the file's Git repository for other uses, or just the file's own folder outside a repository. Pass `--root DIR` to choose another folder. Hidden files and folders are left out unless `--file` is inside one. To see the uses without renaming anything, run [`slop refs`](refs.md).

One repository can hold programs with different [import roots](../bootstrap/README.md#local-modules). For each file, `slop rename` looks for imports in the file's own folder first, then in the ones above it. It picks the first folder the compiler would accept. If you pass `--root DIR`, it tries that folder first for every file.

## Say which name you mean

| Write | To rename |
| --- | --- |
| `total` | A function, type, variant or anything else with that name, if there's only one in the file |
| `Reply.Failed` | A variant |
| `Request.status` | A field |
| `show.reply` | A parameter or local of the function `show` |
| `Box.T` | A type parameter |

If a name still has several meanings, `slop rename` lists them. Rerun with the `--at` option it prints. You can point at the declaration or any use.

```console
$ ./slop rename n parsed --file examples/calculator.slop
slop rename: n has 3 meanings here. Choose one
  --at 9:11	local examples/calculator.slop.number.n
  --at 18:11	local examples/calculator.slop.product.n
  --at 24:11	local examples/calculator.slop.sum.n
```

## What it follows

- **Imports.** Renaming a public function or type also changes each `use` line that lists it. Renaming a variant or field also updates files that never mention its type.
- **Scopes.** Two branches, loops or functions can each have their own `x`. Only the one you chose changes.
- **Fields by type.** `row.ms` changes if `row` is the record you meant. In `rows |> filter(|r| r.ms>9)`, the type of `r` comes from `rows`.
- **Contracts.** Names in `requires`, `ensures`, `where`, `invariant`, `prove` and `old(x)` change too.
- **Generic functions**, including ones that nothing calls yet.

It prints a note for each comment or string in the changed files that still mentions the old name. For a local or parameter, it only looks in its function and just above it.

## What it refuses

- A new name that's a keyword, a built-in or already taken. In any file that imports what you rename, the name has to be free there too.
- A new name that would change what some code means. For example, in `if c==Red`, renaming `c` to `Red` would still compile, but compare `Red` with itself.
- `main`, a local called `self`, a field called `len`, and variants or functions called `Ok` or `Err`. The language gives these names special meaning.
- Either name in `type Overflow = Overflow`. This type is special to `+?`, `-?` and `*?`.
- Some fields of a type parameter. In `fn tag[T](x:T)->usize = x.tag`, the field belongs to whatever callers pass. It changes only if every caller passes the record you meant. It can't change in a contract, or if a generic function on the way is never called.
- Names from the standard library, and names in Slop's own `compiler/` and `bootstrap/`.
- A program that doesn't compile yet, or an unfinished file that imports what you rename.
- A file shared by several programs, if its imports lead to different files in each one. You can pass `--root DIR` to say which ones you mean.

A file that can't be read or parsed is skipped with a note if it only happens to contain the name. So is one whose imports lead to another file with the same name.

## How it checks its work

The [resolver](names.py) finds what every name refers to. After making the change in memory, it rechecks the edited modules and everything that imports them. That includes contracts and generic functions that nothing calls, which the compiler doesn't check. For independent modules, it reuses earlier answers only while their files and imports stay the same.

Then Slop compares the C generated before and after the rename. If the original C contains the old name and the new name doesn't appear anywhere in the original sources or C, Slop tries replacing one name with the other in both directions. When both results match exactly, those two builds are enough. Otherwise it also compiles with a separate name that doesn't appear in the sources and checks both versions against that build. It always uses this extra check when it needs the compiler to identify a field. For a library without `main`, it adds an empty one to a temporary copy.

A rename doesn't run proofs. A saved certificate is tied to its source, so [make a new one](../docs/verification.md#make-a-proof-without-z3) afterwards.

## Use it from an editor or agent

`--preview --json` returns the exact edits and a `revision`.

```sh
./slop rename Failed Refused --file examples/reply.slop --preview --json
```

```json
{"version":1,"symbol":"examples/reply.slop.Reply.Failed","kind":"variant","to":"Refused","revision":"0b2d…","applied":false,
 "edits":[{"file":"/…/examples/reply.slop","line":1,"column":26,"start":25,"end":31,"text":"Refused"}, …],
 "mentions":[],"skipped":[]}
```

`start` and `end` are byte offsets in the original file. They start at zero, and `end` is exclusive. Lines and byte columns start at one, as in [Focus](focus.md#positions-and-revisions). `mentions` lists the comments and strings that were left alone, and `skipped` lists the files that were left out, each with a `message`.

To apply the exact change you previewed, run the command again with `--against REVISION` instead of `--preview`. It stops with `stale_context` if the compiler, the request or any file it reads has changed since, or if another file has started using the name. These revisions are separate from the ones Focus prints.

Before writing, `slop rename` stages every changed file, checks the originals once more, and swaps the new files in. If a swap fails, it puts the earlier files back. Ctrl-C or an ordinary stop request leaves you with either all of the changes or none. A crash or power cut between two swaps can leave some files changed along with leftover `.slop-rename-` files that you can delete. If a file has other hard links, they keep the old contents.

| Status | Meaning |
| --- | --- |
| 0 | The files were changed, or the preview is on stdout |
| 1 | Nothing was changed. The reason is on stderr |
| 2 | The command was wrong, the compiler is missing or the output couldn't be written. If files were changed, stderr says so |
| 129, 130, 141 or 143 | It was stopped, or nothing was reading its output. Either all files were changed, or none were |

With `--json`, a refusal is a single JSON object on stderr with `category`, `code` and `message`, plus `file`, `line`, `column`, `start` and `end` when there's a specific location. `ambiguous_symbol` also includes `choices`, each with a `file`, `line` and `column` to pass as `--file` and `--at`. Its `root` is the folder that was searched. Outside a Git repository, pass that as `--root` too if the choice is in another file.

[The tests](test_rename.py) mark every true reference in small programs and check that nothing else changes. If you add a scope or a kind of name to the language, teach it to [the resolver](names.py) too.
