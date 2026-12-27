# See what has been checked

`slop receipt` checks one program in every way Slop can. It proves its contracts, runs its tests and tries its functions on generated inputs. Then it shows what each check found, what wasn't checked and what the results rely on.

```text
$ ./slop receipt examples/cheapest.slop --suite examples/tests.tsv
examples/cheapest.slop: no check failed
  main can use io.
  Types   passed      Types, ownership and effects are valid.
  Proof   incomplete  0 of 2 contracts proved.
  Tests   passed      1 of 1 test passed. They ran 3 of 3 branches.
  Inputs  passed      No failure with 1,000 generated inputs for 1 function.

  Function  Contract    Tests            Generated inputs
  cheapest  not proved  3 of 3 branches  1,000 inputs
  main      not proved  called

Not checked
  examples/cheapest.slop:6 cheapest isn't proved: cannot prove vector element 0_Item in this profile.
  examples/cheapest.slop:18 main isn't proved: a function with effects needs a proof of the whole program.
```

Here, the proof couldn't handle a vector of records, so nothing is proved. The tests ran every branch, and 1,000 generated inputs found no failure. That is evidence, but it isn't a proof.

## What the checks mean

| Check | `passed` means | It says nothing about |
| --- | --- | --- |
| Types | The program compiles. Its types, ownership and effects are valid. | What the program computes. |
| Proof | Every contract holds for every input, as long as everything listed under Assumed is true. | Functions without a contract. |
| Tests | Every test in the suite that runs this program passed. | Other inputs, and branches that no test runs. |
| Inputs | No [generated input](testing.md#test-contracts-on-generated-inputs) broke a contract in this file. | Inputs it didn't try, and contracts in imported files. |

A check can also be `failed`, `skipped` or `incomplete`. A proof is incomplete if Slop couldn't prove some contracts, but didn't find an input where one of those functions fails. Tests are incomplete if a test passes in a normal build and then times out while Slop [records branches](cover.md#how-it-works). Recording makes a program slower. Generated inputs are incomplete if all they find is the recursion limit the proof already assumes.

The table has a row for each function. If no check has anything to report for a function, the receipt only counts it. A standard library function only gets a row if its contract can fail. Under Contract, you'll see one of these:

- `proved`: the contract holds for every input.
- `safety proved`: the function has no `ensures` clause, or one that is always true, but Slop proved that its arithmetic stays in range and that its slices are read inside their bounds.
- `can fail`: Slop found an input where the function breaks its contract, breaks a `requires` clause or a `prove`, or stops with an error. You can see it under Failed.
- `not proved`: the reason is under Not checked.
- `no contract`: there was nothing to prove. Slop may still know an input that stops the function or breaks another function's `requires` clause. When that happens, Not checked names the function, or counts it if there are many. `--json` includes every input. It doesn't count as a failed check.

Under Tests, you see how many branches of the function ran. Use [`slop cover`](cover.md) to list the ones that didn't. Under Generated inputs, you see how many inputs gave a result. If some took too long, Not checked says how many. A generic function only gets inputs of one type, and the receipt says which.

## Allowed results

A proved function can still have a weak contract. Suppose a sort promises only to keep the length of the vector. The receipt can show that for `xs=[1]` the contract allows both `xs=[0]` and `xs=[1]`. It never promised to sort the values, or even to keep them.

The proof check looks for choices in private functions and imported modules too. Look under Allowed results, or in each function's `outcomes` list with `--json`. A short search may leave a question open. For a longer search on one function, use `slop focus NAME --file FILE --prove --outcomes`. [How Slop checks for a choice](../design/verification.md#what-a-contract-leaves-open) explains the answers.

## What a receipt assumes

A proof can depend on something Slop didn't check. The receipt lists these cases under Assumed:

- A function needs its `requires` clause, but a caller without a proof doesn't promise to keep it. The receipt names both functions.
- A function with a proof calls one without a proof. That call could stop the program or never return, and the proof only covers calls that return.
- A program can run out of memory, or fail to read stdin or write its output. The proof covers runs where that doesn't happen.
- A recursive function can only nest a limited number of calls. The receipt gives the limit. A function that only contracts use never runs, so it has no limit.
- Every proof trusts a few tools, such as the compiler. The [verification guide](../design/verification.md#verified-builds) says more about them.

The tests run a normal build and a second one that records branches. A test has to pass both times. If a test passed before and nothing it depends on has changed, [Slop doesn't run the normal build again](testing.md#skip-unchanged-tests). The receipt says how many tests that applies to.

## Options

- `--suite FILE` runs the tests in a [suite](testing.md#write-a-suite) that use this program. Without it, no tests run.
- `--root DIR` and `--std-root DIR` set the folders for imports, as in other commands. Without `--root`, imports start in the program's folder.
- `--jobs N` runs up to `N` tests at once, and `--timeout MS` stops a test after that many milliseconds.
- `--skip proof`, `--skip tests` or `--skip inputs` leaves out a check. You can pass this option more than once.
- `--json` prints one object with the same facts and more details, such as the input for each failure. It also includes the hash of each source file, so you can tell which version the receipt is for. If a file changes during the checks, you get an error instead of a receipt.

You need Python and a C compiler. If Z3 isn't installed, Slop uses its [own prover](../docs/verification.md#build-without-z3-or-a-saved-proof), which can prove less.

The exit code is 0 if no check failed, even if a check was skipped or a proof is incomplete. Read the receipt before you rely on it. It's 1 if a check failed. It's 2 if there's no receipt, for example because the program doesn't compile or an option is wrong.

A receipt describes what happened on your computer. Someone else can't check it without running the checks again. To give people evidence they can check themselves, [ship a library with its proof](../docs/libraries.md#ship-a-library-with-its-proof).
