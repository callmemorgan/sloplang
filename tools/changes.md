# See what a change means

`slop changes` compares two versions of a project. Git shows which lines are different. This shows what the difference means: which functions can do more than before, which contracts lost or changed a clause, which proofs no longer work and which signatures changed.

Suppose you simplify a helper in [`differences.slop`](../examples/contracts/differences.slop) and drop a clause that looks unimportant:

```text
$ ./slop changes
57532b029044 to the working tree: 1 Slop file changed, 3 regressions

Contracts
! examples/contracts/differences.slop:5 in_block no longer has ensures (out==hi-lo)==all(lo,hi,|i| a[i]!=b[i]). Its contract now allows more: in_block(a=[], b=[], lo=0, hi=0) can give out=1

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

Run `slop changes --affected` to see which programs need a fresh check and which tests depend on changed files, without running tests or checking proofs. The report follows imports in both versions and picks up changes to suite rows, checking `tests.tsv`, then `examples/tests.tsv`, or the file you pass with `--suite`. With `--json`, `stale_checks` and `affected_tests` list the changed files behind each entry. The list shows which files need a fresh check.

## What counts as a regression

| Section | Regression | Shown, but not a regression |
| --- | --- | --- |
| Effects | An existing function can use an effect it couldn't use before, even if only something it calls has changed. A function type allows a new effect. | An effect is gone. A new function has effects. |
| Contracts | A changed contract gets weaker (with a confirmed example), or Slop can't tell whether it keeps every old promise. A law's body or a helper it calls changed. A function with a contract was removed. | A changed contract keeps every old promise (and says if it promises more). A new `ensures` or `decreases` clause. A proved function that a program no longer calls. |
| Proofs | A function or whole program is no longer proved. A function is known to fail. An existing proof [assumes something new](receipt.md#what-a-receipt-assumes). | A proof is new, or a new function isn't proved. Another caller doesn't prove a `requires` clause that other callers already left unproved. |
| Types and signatures | | New, removed, renamed and moved functions and types. Changed parameters, modes such as `mut`, results, fields and variants. |
| Tests | A test passed before and doesn't now. A test that passed was removed. A new test fails. | A test that failed before still fails. A test changed its program, input or expected result. |
| Coverage | | A branch on a changed line that no test runs. A changed file that no tested program uses. |

When a contract changes, whether in its own clauses or through a helper or type it names, Slop compares the old and new versions across the project. That covers private functions, imported modules, renamed or moved declarations, generic instances, `mut` arguments, `stdout` and `stderr`, and `where` clauses on records. If the new contract keeps every old promise and is proved, the edit isn't a regression, and the line says whether it promises more or says the same thing in other words. If the new contract is weaker, the line stays a regression and shows a confirmed input (and outcome) that separates the two versions. Whenever anything is in doubt, the line stays a regression and says why. That happens for an unproved function or helper, a changed signature, a solver that can't decide or an old `ensures` clause that only talks about inputs.

A `Bool` or small tag function whose `ensures` only pins down `out` to one value (such as `ensures out` or `ensures out==true`) counts as a law, so editing its body or a helper it calls is a regression. If a program stops calling a proved function that still exists, Slop notes it so you can see that its contract no longer covers that program. To compare two standalone files without Git, use [`check --baseline`](../design/verification.md#comparing-two-versions).

Apart from `// slop allow-choice`, comments, layout and new names for parameters don't matter. Neither does a new name for a function or type, as long as it's the only change. If you rename or move a function, Slop compares it with the old one. It matches the old function by its text, its name or similar code. If it can't find a match, you see one function removed and another added.

## Allowed results

For each new or changed contract, Slop asks whether one input can have two results. If it finds a choice, you see the input and both results. A choice can be useful. For example, a search might be allowed to return any matching position. Put `// slop allow-choice` on its own line immediately above the function to mark that choice as intentional. The example stays visible. Adding the mark counts as a regression under `--strict`, even if the contract stays the same.

## What wasn't checked

A report without regressions only means something if Slop could check everything. If it couldn't, the report ends with a list under Not checked. For example, a file may not compile, or an import may be missing. If you change a generic function that no program uses, nothing checks its effects or its proof. A function you changed is also listed if its contract couldn't be proved before and still can't be. So is a file that can't be read but seems to use a changed file. If a function uses a function type that allows `io`, the compiler always counts `io` as one of its effects. Because of that, Slop can't tell when the function starts printing something itself. It lists the function under Not checked if you add a call that could do that. Files in a Git submodule are never compared. If a file changes while Slop is comparing the versions, you get an error instead of a report about a mix of both.

Slop checks every program that a changed file is part of. It checks a file without a `main` as a library. If imports could start in more than one folder, it picks the one the compiler accepts. Both versions are checked with the compiler you have now, so a new compiler version never shows up as a change.

Tests and coverage need a [suite](testing.md#write-a-suite). With `--suite FILE`, Slop runs each version's suite and [records branches](cover.md) for the new one.

## Use it in CI

Add `--strict` to exit with 1 if there's a regression or if part of the change couldn't be checked. `--strict` requires a `BASE` revision (such as `HEAD` or `origin/main...HEAD`), so an agent can't slip a weaker promise past it by committing first. Without a base, `--strict` exits with 2 and asks for one:

```sh
./slop changes origin/main...HEAD --strict --suite tests.tsv
```

A regression can be what you want. The report is there so you decide on purpose instead of missing it.

`--markdown` prints the report as a comment for a pull request. `--json` prints one object:

- `base` and `head` are the commits. `head` is `null` for the files in your folder. `files` lists the changed files.
- `outcomes` lists the [allowed results](../design/verification.md#what-a-contract-leaves-open) and whether the author marked a choice as `intended`.
- `changes` has a row for each change. `kind` is `effects`, `contract`, `proof`, `api`, `tests` or `coverage`, and `regression` is `true` or `false`. Each row also has `file`, `line`, `name` and `message`. Many have `before` and `after`. Compared contract rows also carry `answer` (`"kept"`, `"weaker"` or `"unknown"`), along with `more` (`true`, `false` or `null`), `example` or `reason`.
- `unchecked` has a row for everything under Not checked, with `file`, `version` and `message`. `blocks` is `true` if it makes `--strict` fail.
- `regressions` counts the regressions. `tested` says whether there was a suite. `passed` is `false` if `--strict` would exit with 1.

Without `--strict`, the exit code is 0 whenever there's a report. It's 2 if there's none, for example because a revision doesn't exist.

## Options

- `--entry FILE` only checks this program. You can pass it more than once. Changed files and programs that it leaves out are listed under Not checked.
- `--root DIR` is the folder where imports start, and Slop only looks at files inside it. Without this option, Slop looks at the current folder. A program's imports can also start in its own folder or one above it, as in [`slop rename`](rename.md).
- `--std-root DIR` sets the standard library. If that folder is inside the root, each version uses its own.
- `--jobs N` runs up to `N` tests at once, and `--timeout MS` stops a test after that many milliseconds.

You need Git and Python. Tests also need a C compiler. If Z3 isn't installed, Slop uses its [own prover](../docs/verification.md#build-without-z3-or-a-saved-proof), which can prove less.
