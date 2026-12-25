# See what a change means

`slop changes` compares two versions of a project. Git shows which lines are different. This shows what the difference means: which functions can do more than before, which contracts lost or changed a clause, which proofs no longer work and which signatures changed.

Suppose you simplify a helper in [`differences.slop`](../examples/contracts/differences.slop) and drop a clause that looks unimportant:

```text
$ ./slop changes
57532b029044 to the working tree: 1 Slop file changed, 3 regressions

Contracts
! examples/contracts/differences.slop:5 in_block no longer has ensures (out==hi-lo)==all(lo,hi,|i| a[i]!=b[i])

Proofs
! examples/contracts/differences.slop:24 differences adds an assumption: differences calls in_block, but doesn't prove its requires clause
! examples/contracts/differences.slop:24 differences was proved and is now not proved: an iteration may break the loop invariant

Tests and coverage weren't compared. Add --suite FILE to include them.
```

Nobody touched `differences`, but its proof needed that clause. Each line that starts with `!` is a regression.

## Choose what to compare

| Command | Compares |
| --- | --- |
| `slop changes` | the last commit with the files in your folder, including new files that Git doesn't ignore |
| `slop changes main` | the commit at `main` with the files in your folder |
| `slop changes v1..v2` or `slop changes v1 v2` | two commits |
| `slop changes main...topic` | the commit where `topic` split off from `main` with `topic`, like a pull request |

Slop reads the old files from Git into a temporary folder. It never changes your files, your branch or the index.

## What counts as a regression

| Section | Regression | Shown, but not a regression |
| --- | --- | --- |
| Effects | An existing function can use an effect it couldn't use before, even if only something it calls has changed. A function type allows a new effect. | An effect is gone. A new function has effects. |
| Contracts | A clause is gone or different. A function has a new `requires` clause. A clause is the same, but a function or type it names has changed. A function with a contract was removed. | A new `ensures` or `decreases` clause. |
| Proofs | A function or whole program is no longer proved. A function is known to fail. An existing proof [assumes something new](receipt.md#what-a-receipt-assumes). | A proof is new, or a new function isn't proved. Another caller doesn't prove a `requires` clause that other callers already left unproved. |
| Types and signatures | | New, removed, renamed and moved functions and types. Changed parameters, modes such as `mut`, results, fields and variants. |
| Tests | A test passed before and doesn't now. A test that passed was removed. A new test fails. | A test that failed before still fails. A test changed its program, input or expected result. |
| Coverage | | A branch on a changed line that no test runs. A changed file that no tested program uses. |

Slop doesn't judge whether a different clause says as much as the old one, so it reports every difference. To find out if a new contract still keeps the old promises, use [`check --baseline`](../design/verification.md#comparing-two-versions).

Comments, layout and new names for parameters don't matter. Neither does a new name for a function or type, as long as it's the only change. If you rename or move a function, Slop compares it with the old one. It matches the old function by its text, its name or similar code. If it can't find a match, you see one function removed and another added.

## What wasn't checked

A report without regressions only means something if Slop could check everything. If it couldn't, the report ends with a list under Not checked. For example, a file may not compile, or an import may be missing. If you change a generic function that no program uses, nothing checks its effects or its proof. A function you changed is also listed if its contract couldn't be proved before and still can't be. So is a file that can't be read but seems to use a changed file. If a function uses a function type that allows `io`, the compiler always counts `io` as one of its effects. Because of that, Slop can't tell when the function starts printing something itself. It lists the function under Not checked if you add a call that could do that. Files in a Git submodule are never compared. If a file changes while Slop is comparing the versions, you get an error instead of a report about a mix of both.

Slop checks every program that a changed file is part of. It checks a file without a `main` as a library. If imports could start in more than one folder, it picks the one the compiler accepts. Both versions are checked with the compiler you have now, so a new compiler version never shows up as a change.

Tests and coverage need a [suite](testing.md#write-a-suite). With `--suite FILE`, Slop runs each version's suite and [records branches](cover.md) for the new one.

## Use it in CI

Add `--strict` to exit with 1 if there's a regression or if part of the change couldn't be checked:

```sh
./slop changes origin/main...HEAD --strict --suite tests.tsv
```

A regression can be what you want. The report is there so you decide on purpose instead of missing it.

`--markdown` prints the report as a comment for a pull request. `--json` prints one object:

- `base` and `head` are the commits. `head` is `null` for the files in your folder. `files` lists the changed files.
- `changes` has a row for each line of the report. `kind` is `effects`, `contract`, `proof`, `api`, `tests` or `coverage`, and `regression` is `true` or `false`. Each row also has `file`, `line`, `name` and `message`. Many have `before` and `after`.
- `unchecked` has a row for everything under Not checked, with `file`, `version` and `message`. `blocks` is `true` if it makes `--strict` fail.
- `regressions` counts the regressions. `tested` says whether there was a suite. `passed` is `false` if `--strict` would exit with 1.

Without `--strict`, the exit code is 0 whenever there's a report. It's 2 if there's none, for example because a revision doesn't exist.

## Options

- `--entry FILE` only checks this program. You can pass it more than once. Changed files and programs that it leaves out are listed under Not checked.
- `--root DIR` is the folder where imports start, and Slop only looks at files inside it. Without this option, Slop looks at the current folder. A program's imports can also start in its own folder or one above it, as in [`slop rename`](rename.md).
- `--std-root DIR` sets the standard library. If that folder is inside the root, each version uses its own.
- `--jobs N` runs up to `N` tests at once, and `--timeout MS` stops a test after that many milliseconds.

You need Git and Python. Tests also need a C compiler. If Z3 isn't installed, Slop uses its [own prover](../GUIDE.md#build-without-z3-or-a-saved-proof), which can prove less.
