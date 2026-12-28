# Find branches no test runs

`slop cover` runs the tests in a [suite](testing.md#write-a-suite) and shows which branches of your programs they never reach. It can also show which tests run each branch, so you know what to rerun after a change.

```text
$ ./slop cover unhex
examples/unhex.slop: 13 of 17 branches ran
  7:8    if n>=97 && n<=102      never false
  17:13  digit_value(src[i],i)?  never failed
  26:3   if high!=16             never true
  36:5   Err(at)                 never matched
1/1 tests passed. They ran 13 of 17 branches and 3 of 3 functions.
```

No test gives `unhex` a character that isn't a hexadecimal digit, or an odd number of digits.

`slop cover` needs Python and a C compiler. Without `--suite`, it looks for `tests.tsv` in the current directory first, then falls back to [the example suite](../examples/tests.tsv). Test your own project with `--suite` and `--root`, as you would with [`slop test`](testing.md#write-a-suite):

```sh
/path/to/slop cover --suite tests.tsv --root .
```

## What counts as a branch

| Source | Branches |
| --- | --- |
| `if` | The condition is true, and it is false. An `if` without `else` has both. |
| `match` | One for each arm. An arm like `Lost \| Late` counts once. |
| `for` and `while` | The body runs at least once. |
| `?` | The result is `Ok`, and it is `Err`. |

The sides of `&&` and `||` don't count on their own. Functions are counted separately. If no test calls a function, the report has one line for it and leaves out the branches inside.

Contracts don't run, so their conditions don't count. Neither do functions that only contracts use. The number after `decreases` on a `while` loop does run, so a condition in it counts. The standard library is left out unless you add `--std`.

## Choose what to show

A report with more than 50 missed branches and uncalled functions is hard to read. If you haven't chosen anything to show, you get a summary for each file instead. It shows missed branch counts for the functions with the most misses:

```text
apps/json/ordering.slop: 40 of 95 branches ran
  missed most: predicate 27, compare_names 5, rank 3, compare 3, compare_nodes 2
  never called: includes
```

Choose what to list:

- `--function NAME` shows one function.
- `--file FILE` shows one file.
- `--variant NAME` shows every arm that handles a variant, such as `Failed` or `Reply.Failed`. Use it after you [add a case](focus.md#add-a-reply-case) to see which of the new arms are tested.
- `--since REVISION` shows branches with lines that changed since a Git revision, including changes you haven't committed.
- `--all` lists every branch, including those that ran, with the tests that ran them.

You can repeat `--function` and `--file`, and combine all of these. If nothing in your programs matches, such as after a typo in a name, you get an error. Only `--since` can leave you with an empty report. Pass test names to run only those:

```text
$ ./slop cover --variant Reply.Failed --all reply
examples/reply.slop: 1 of 1 branches ran
  5:3  Failed(message)  matched: reply
1/1 tests passed. They ran 1 of 1 branches and 0 of 0 functions.
```

## Use it in a script

Add `--check` to exit with 1 if a branch or function in the report never ran or can't be measured. For example, `./slop cover --since origin/main --check` fails if a change isn't tested. Without `--check`, the exit code is 0 if every test passed and 1 if one failed. It's 2 if a program doesn't build or an option is wrong.

With `--json`, you get one object:

- `tests` has the `name`, `program` and `status` of each test, and the `message` from the test runner. The status is `passed`, `failed`, `crashed`, `timed out`, `output limit` or `error`.
- `branches` has one row for each branch and function in the report, whether or not it ran. `tests` lists the names of the tests that ran it. `covered` is `true` or `false`, or `null` if it can't be measured.
- Each row also has `file`, `line`, `column`, `function` and `text`, and the byte offsets `start` and `end`. The `kind` is `function`, `if`, `match`, `for`, `while` or `try`. The `branch` is `call`, `then`, `else`, `arm`, `body`, `ok` or `error`.
- `summary` counts `branches` and `functions`. `total` is how many could be measured, `covered` is how many of those ran, and `unmeasured` counts the rest.

## How it works

Slop builds each program from a copy in a temporary folder. In that copy, every branch first calls a small function that records it. The compiler checks this copy like any other program, and your files never change. For a `?`, Slop adds the call to the C the compiler generates. The tests run with [the same runner](testing.md) as `slop test --no-verify`, which compares the output, errors and exit code as usual. A test that crashes or times out still counts for the branches it reached.

Recording makes a program slower, so a test close to its time limit may need a longer `--timeout`. Tests always run, even if `slop test` would skip them as unchanged.

The report says a branch can't be measured if the compiler doesn't accept the recording call there, or if Slop can't tell which part of the C belongs to a `?`. We haven't run into either in this repository.

A branch that ran isn't necessarily correct. The report only shows what your tests reach, not whether they would notice a mistake there. To check a function against its contract, [verify it](../docs/verification.md#verify-a-program-before-you-run-it) or [test it on generated inputs](testing.md#test-contracts-on-generated-inputs).
