# Testing Slop programs

After [`make check`](../README.md#build-and-run), the [test runner](test.slop) calls `./slop build` for each selected program that needs to run. Test builds verify by default. Run `./slop test --suite examples/contracts/tests.tsv --root examples/contracts` after [installing the solver](../docs/verification.md#verify-a-program-before-you-run-it). The broader [example suite](../examples/tests.tsv) uses features outside the proof rules. Pass `--no-verify` to run it with the C toolchain alone. Only run suites you trust. There is no security sandbox.

```sh
./slop test --list
./slop test --no-verify --all --timing reply unhex
./slop test --no-verify --jobs 4
```

The first command lists test names. The second runs two tests and reports elapsed milliseconds for each program, excluding build time. The third runs the full suite with up to four workers.

For cases within the [local proof rules](../docs/verification.md#build-without-z3-or-a-saved-proof), you can build each program with a fresh proof and no Z3 installation. This command should report `2/2 passed`.

```sh
./slop test --suite examples/contracts/tests.tsv --root examples/contracts --no-z3 increment lower_bound
```

## Write a suite

To start a new project, run `slop init my-project` and `cd my-project`, then run `slop check main.slop`, `slop test`, and `slop receipt main.slop --suite tests.tsv` to check the starter program. Without `--suite`, `slop test` and `slop cover` look for `tests.tsv` in the current directory first, then fall back to `examples/tests.tsv`.

Each line uses tab-separated fields for the test name, Slop source, input, expected stdout, expected stderr, exit code (0–255) and optional literal arguments. Empty fields matter. Use `\n`, `\r`, `\t`, `\\` or `\xHH` for bytes. The runner skips blank lines and lines starting with `#`.

```tsv
hello	examples/hello.slop		Hello from Slop!\n		0
port	examples/generics.slop	port=8080\n	8080\n		0	port	80
```

To try this example, save the two rows as `build/tests.tsv`, keeping the tabs and the empty fields. Run `./slop test --no-verify --suite build/tests.tsv --root .` from the repository root. Expect `2/2 passed`.

Running prebuilt executables requires `--no-verify` because the test runner has no source proof for them. Pass `--suite`, `--root`, `--std-root`, and `--built` at most once each. Running `./slop test --help` prints usage details to stdout. Option errors and their usage hint go to stderr.

Names must be unique and use letters, digits, underscores, dots and hyphens. A leading hyphen and the names `.` and `..` are reserved. Source paths and program arguments are relative to the current directory. The project root sets the boundary for local imports. To select a trusted standard library for every build in a suite, add [`--std-root DIR`](../bootstrap/README.md#standard-library-root). `make check` calls the same runner with `--no-verify --built build/examples`, which skips compilation and runs an existing executable named after each test in that directory.

Before launching anything, the [runner](test.slop) checks all rows and test names. It compares bytes exactly. It exits 0 on success, 1 for failed tests and 2 for suite, build, launch or capture errors. The [process library](../std/process.slop) passes arguments directly to a native executable.

To see which branches your tests run, use [`slop cover`](cover.md).

## Skip unchanged tests

Slop can reuse a passing test across worktrees when its checked effect row is empty and its inputs are deterministic. For example, run this command twice in a row on Linux with Python and Z3 installed. On the second run, `increment` can reuse its earlier pass. `echo` reads and writes bytes, so it runs every time.

```text
$ ./slop test --suite examples/contracts/tests.tsv --root examples/contracts increment echo
PASS increment  unchanged
PASS echo
2/2 passed, 1 unchanged
```

Each lookup asks the compiler to resolve imports and check effects again. To be safe, the runner checks every function in the unit, including unused helpers. If any function has an effect such as `io`, `state`, `alloc`, `args` or `parallel`, the test runs. PCRE2 and `unpack` can load system libraries, so programs that use them run every time too.

[The cache key](../design/shared-cache.md) includes the checked definitions and their contracts, the generated C, target, tools, proof mode, test name, arguments, stdin, expected outputs, exit status, and timeout. Editing a helper can change the result even if its contract stays the same. Comments and line shifts usually leave the key unchanged, and reverting an edit can bring back an earlier pass. If the project uses [local packages](../docs/packages.md), the key includes each package's digest as well. The compiler checks those locks against the files on disk before every lookup, so a broken lock never reuses an earlier pass.

Pass `--all` to force a fresh run. Before the build starts, a forced run replaces any earlier pass for the same key with a pending record. Only a test that passes on its first try can save a new pass. The runner checks files, links and tools around the build and drops the result if anything changed. A newer run can take over a pending record, so an older pass can't hide a newer failure. Prebuilt programs (`--built`) always run.

On Linux and macOS, the runner can reuse passing tests when Python 3.12 or later is available (you can still run unverified tests without Python). Run `slop doctor` to check your toolchain and see anything blocking reuse. Slop re-runs a test if it can’t identify the tools, if the compiler’s description is too large to capture, or if the store is unavailable.

The [shared store](../design/shared-cache.md#where-the-records-live) holds keys and small status records. Source snapshots stay in memory. The runner ignores old records in `build/tests`. Keep the store in a private directory outside any checkout, and share it only with worktrees and tools you trust. Set `SLOP_CACHE_MAX_GB=0` to turn the store off.

Run `slop cache status` to see how much space the shared cache uses, `slop cache prune` to drop the oldest entries until it fits its size limit, or `slop cache clear` to remove all cached proofs, solver records, and test results. Each command accepts `--json`.

## Isolated workers

Each test runs in its own process group with private input, stdout and stderr. By default, each test has a ten-second deadline. Set a two-second limit with `./slop test --no-verify --timeout 2000 reply`. Values from 1 through 3,600,000 milliseconds are accepted. Builds have a separate 60-second limit.

If the output is different, you see where the first difference is and what's on that line:

```text
FAIL total  stdout byte 11 expected 50, got 49: line 3 expected "sum: 2\n", got "sum: 1\n"
```

Bytes count from 0 and lines from 1. The text uses the same format as the suite, so a tab shows up as `\t`. A long line is cut to 40 bytes on each side of the difference, with `...` for the rest.

`FAIL` means a mismatched result, `TIMEOUT` means a missed deadline, `CRASH` means a fatal signal and `OUTPUT LIMIT` means more than 1 MiB on either output stream. Exit code 124 still counts as a normal exit. The runner stops the rest of that process group before moving on.

Programs can still change files, access the network or detach from the group.

## Supervision and retries

When a test is interrupted, the supervisor reports the test and attempt and continues the suite. Because an interruption can happen after a program changes a file, retries are off by default. If you know a test is safe to repeat, run `./slop test --no-verify --retry-safe reply reply`. The first `reply` allows one retry after a timeout or signal, and the second selects that test.

Repeat `--retry-safe NAME` for each selected test that you can safely repeat. Use `--retries 0` through `--retries 3` with that flag to set the retry budget per test. Output mismatches, normal exits, output limits and runner errors never trigger retries. Every attempt stays in the report, and only the final attempt counts. The policy lives in [std/supervisor.slop](../std/supervisor.slop).

## Parallel runs

Use `./slop test --no-verify --jobs 4` to build and run independent tests in parallel. The default is 1 and the maximum is 32. The runner builds a group of up to that many programs, runs them at the same time and retries only eligible interruptions. It prints that group's results in suite order before starting the next one. A slow worker can delay the next group.

For deterministic tests, output stays stable unless you pass `--timing`, though completion order and external effects can still vary. Avoid shared writable files. On Linux, [the tests](test_runner.py) check that two workers overlap, killing one leaves its sibling running and a retry never repeats a healthy sibling.

Ordinary Slop programs can also call `batch`, `enqueue` and `run_batch` from [std.process](../std/process.slop). A batch can hold more than 32 commands. Slop runs them in groups of up to 32, waiting for each group to finish before starting the next. Each timeout starts when its command launches. Each argument list starts with an executable path. The batch takes an input snapshot per command and returns a vector of reports in submission order. It requires the `parallel` and `process` services along with `clock`, `io`, `alloc` and `state`.

## Choose a working directory

Use `capture_in(dir,argv,input,ms)` for one command or `enqueue_in(mut jobs,dir,argv,input)` to queue it. Pass an absolute executable path in `argv[0]`. Slop passes the other arguments literally, without a shell. A relative `dir` is resolved from the caller's directory at launch. Only the child changes directories and gets the resolved `PWD`, while the parent stays unchanged. Run trusted commands only, as a working directory is no sandbox and the child can still access files outside it.

This function runs the same executable in two directories so each child reads its own copy of `value.txt`.

```slop
use std.process.{Report,batch,enqueue_in,run_batch}

fn check_both(exe left right:Bytes)->Vec[Report] = {
  let mut cmd=Vec[Bytes]()
  cmd.push(exe)
  cmd.push("value.txt")
  let mut jobs=batch()
  enqueue_in(mut jobs,left,cmd,"")
  enqueue_in(mut jobs,right,cmd,"")
  run_batch(jobs,5000)
}
```

The first report belongs to `left`, even if `right` finishes first. A missing directory produces `LaunchError(code)` for that command alone. Each job gets five seconds here, with a 1 MiB limit on each output stream. In the library, a timeout of zero disables the deadline. The [two-workspace example](../examples/README.md#check-two-workspaces) also shows how to save the results.

`capture`, `capture_for` and `enqueue` still inherit the caller's directory, and you can mix `enqueue` and `enqueue_in` in one batch. If you build a `Command` directly, import `std.option.{Option}` and pass `None` or `Some(dir)` as its third argument (`None` inherits, `Some(dir)` chooses a directory).

## Test contracts on generated inputs

[`./slop fuzz FILE`](../docs/simulation.md#test-a-contract-on-generated-inputs) calls the functions in a file on random inputs and checks their contracts. It works for many functions that the verifier can't handle. It needs Python 3.12 or later, but not Z3.

A run that finds nothing is not a proof, and no other command treats it as one. The verifier never reads these results.

[The harness](fuzzing/harness.py) is ordinary Slop code added to a copy of your file in memory. It can call private functions, and the compiler still checks its types and effects. The generated code may only use memory, plus stdout, stderr or worker threads if the function does. The compiler itself rejects a function that reaches anything else. Your file never changes.

On macOS, each batch starts in a fresh process with CPU and file size limits. The harness samples resident memory while it waits for a reply. A short memory spike can fall between samples.

[The evaluator](fuzzing/contracts.py) reads a contract the way the verifier does. Integers have no limits, `/` rounds down and a call to a helper stands for the equation in the helper's contract. If the helper has no such equation, Slop runs it. Bit operations use the [same types](fuzzing/words.py) as [in a proof](../design/verification.md#bitwise-operations). The [tests](test_fuzz.py) compare the evaluator with [the verifier's own](../lab/evaluate.py) on random inputs and results.

[The generator](fuzzing/inputs.py) favors numbers and strings that appear in your source, small numbers and values near the limits of a type. It often repeats a value with a small change, such as a word with one capital letter. It also reads the conditions in the function and its contract, and tries to make each one true for some inputs and false for others. The same steps can turn an input that breaks a `requires` clause into one that meets it. If Slop finds no valid input, it reports `NOT TESTED`.

The same `--seed` generates the same inputs, unless one of them hits the time limit. When that happens, Slop avoids large numbers. The search ends early if eight inputs hit a limit, if the contract takes too long to work out or if it stops finding new inputs.

A search trims what the function printed. When you rerun a single input with `--input`, the report shows all of it.

Slop can't test a function in a few cases:

- A parameter is a function, a map or another type that has no written form.
- A type hides its fields and comes from another module. Test it in the file that defines it.
- A type in the signature isn't imported into the file. Import it first.
- A number in a bit operation could have two types. Write the one you mean, as in `u64(3)<<31`.
- The contract calls a helper whose own contract doesn't say what it returns, and that helper isn't imported.

## Simulate crashes

[`std.sim`](../std/sim.slop) simulates a computer for [tests that crash a program](../docs/simulation.md#crash-a-program-in-a-test). It keeps the simulated disk in memory, and you can run it with `./slop fuzz`. Tests that use state or allocation [always run](#skip-unchanged-tests).

[The tests](test_sim.py) compare it with a real disk. They stop the real `replace_durable` before each of its steps or make that step fail, then check that the reply and the files left behind are the same. They also stop [the real job runner](../examples/jobs.slop) at each of the 36 steps of its saves and start it again. The commands run the same number of times as in the simulation and the record matches. We can't cut the power in a test, so the rules for power failures come from how journaling file systems such as ext4 and XFS work.

- A synced file keeps its contents. Until then, a power failure can bring back the old contents or keep any prefix of the new ones. It never fills a file with zeros, which some real disks do.
- A new name is safe once its folder is synced. Until then, a power failure can undo the latest changes to names. Syncing one folder doesn't help another. But if syncing a folder makes a rename safe, it also keeps all earlier changes to the same names, even in other folders. So a file moved away first is never lost, and no file ends up with two names.
- A program crash alone loses no files, but a later power failure can still undo what wasn't synced. A program that reads a file after a crash can't rely on it until it saves it again.
- An error during a rename can mean the rename happened anyway, so the reply is `DurabilityUnknown`.
- With some seeds, an error persists until the next restart. On a full disk, you can still read, empty and remove files, but you can't create, move or save one.
- A sync always tells the truth, and synced data never goes bad.
- Work from `work` happens completely or not at all, and a power failure doesn't undo it. Files a real command writes may not be synced when it finishes.
- Only one program runs at a time. Any non-empty path works, even if a real disk would reject it.

## Simulate a network

[`std.sim_net`](../std/sim_net.slop) connects up to seven simulated computers for [tests of programs that talk to each other](../docs/simulation.md#test-programs-that-talk-to-each-other). Everything in a run follows from its seed and its list of faults. `Fault(what,at,node,to,span,more)` begins at time `at`. All times are in milliseconds.

| Fault | What happens |
| --- | --- |
| `Crash` | After `more` operations, the program stops before the next one and starts again after `span`. A load or a send is one operation and a save up to six. |
| `PowerCut` | The same, but the computer can lose what wasn't synced. |
| `DiskError`, `DiskFull` | After `more` file operations, one fails or the disk is full until the program starts again. |
| `Pause` | Nothing happens on the node during `span`. Messages to a running program wait, but they are lost if it stops before reading them. |
| `Drift`, `Forward`, `Back` | The clock runs at `more` percent of normal speed during `span`, or jumps by `more`. |
| `Alone` | Messages the node sends or receives during `span` are lost. |
| `Cut` | Of the messages that `node` sends to `to` during `span`, only `more` percent arrive. |
| `Late` | These messages take longer, by up to `more`. |
| `Twice` | A second copy of these messages arrives up to `more` later. |

For the last three, `to` can be `node` itself. Then they apply to its messages to all other nodes. `Crash`, `DiskError` and `DiskFull` need a program to hit, so if none is running they wait for the next start. In that case, a `PowerCut` happens at once and keeps the node down for at least `span`. `random_faults` gives servers any fault, but clients only have trouble with their messages.

With seed 0, every message takes 1 ms. With other seeds, it takes up to 10 ms, so messages can overtake each other, and the clocks differ by up to a minute.

[The tests](test_sim_net.py) check each fault and compare what `hunt` finds with a search through every run. [Other tests](test_replicated_log.py) hand the messages of simulated runs to real processes, which give the same answers and save the same files. They also connect three real processes with a script that loses, delays and doubles messages and kills the processes, even in the middle of a save. They plant 15 bugs in the replicated log as well, and its normal test finds each one.

- A program handles an event without interruption and in zero time. A pause or a new message never arrives in the middle of one.
- Messages arrive whole or not at all. No node lies, and no disk loses synced data or goes away.
- A node's clock keeps running during a power failure. A real monotonic clock starts over.
- A test must not keep anything from one run to the next. `hunt` tells you if a failure doesn't happen again when it plays the same seed alone. The compiler can't catch two things that break this. The revision numbers of [`std.history`](../std/history.slop) keep counting from run to run, and the PCRE2 functions need a library that can be missing.
- `hunt` plays the runs in copies of the test program, so it also finds runtime errors. This needs Linux or macOS. All runtime errors count as the same failure.
- A run stops with a runtime error if a program calls `load_net`, `save_net`, `send_net` and `now_net` 100,000 times in one event, or if 100,000 messages are on their way at once. A test that never asks for the next event makes `hunt` wait forever.
- The faults come at any time during the trouble. If the clients finish early, most faults hit an idle group and test nothing.
- `shrink` looks for simpler faults step by step, so a shorter list can still exist. `shrink_more` also tries other seeds. A fault list that fails for one seed can pass for most others if it depends on exact timing.

## Check the answers of a service

[`std.linearize`](../std/linearize.slop) decides whether [the answers that several clients got](../docs/simulation.md#check-what-several-clients-were-told) can all be right. It tries every order of calls that could matter, so a history with many overlapping calls can take a long time. With 100,000 steps per key, it usually handles a thousand calls from ten clients on one key when every call gets an answer. An unanswered call costs more because it can take effect at any point afterward or never. If one call in ten goes unanswered, a thousand calls from four clients may still fit in that budget while ten clients can exhaust it.

`explain` tries to leave out calls one by one or in groups. It only sets a call aside if the remaining answers still conflict even when that call can take effect at any time or never. If the search runs out of steps, the diagram may include extra calls. It shows at most 30 calls and says when more may matter.

- A violation means the service, the model or the recorded history is wrong. If a test calls `begin` after sending a request or `finish` before the answer arrives, it can report violations that don't exist.
- The checker looks for the first answer that conflicts with earlier ones. With a tight budget it can prove a conflict and still miss an earlier one. A proven violation on one key takes precedence over `Unknown` on another.
- A service can make mistakes this doesn't catch, for example if it breaks something no client looks at.
- Many overlapping calls are hard to check. If 16 clients store different texts at once and someone then reads a value nobody stored, even a million steps may not be enough to prove the answer is wrong.

[The tests](test_linearize.py) compare the results against a simpler search in Python that tries every order, across about 35,000 random histories of a register, a whole map, a queue and a counter. They also check which calls each diagram needs and which states agree with the other answers.

[The replicated key-value store](../examples/replicated_kv_test.slop) uses this to judge its answers. [Its other tests](test_replicated_kv.py) run three real processes, kill them at any moment, lose and repeat their messages and check several clients' answers in the same way. They also plant bugs that real stores have hit, such as reads from an old leader, a lease that trusts the clock, requests applied twice and a log trimmed before its snapshot is safe.

To see a [two-key read](../docs/simulation.md#read-two-keys-at-once) overlap a write in the five-server simulation, run `./slop run --no-verify --root . examples/replicated_kv_test.slop -- 5 5`. The test records both values as one answer. The store reads both after the same majority check. In [a regression test with real nodes](test_replicated_kv.py), a planted bug reads the first value before that check and the second afterward. A write commits in between. Both per-key checks pass, but `key_values` rejects the mixed pair. A separate test crashes a node during snapshot saves and checks both values after recovery, before replaying the messages.

In the [ReadIndex test](test_replicated_kv.py), two clients race to replace the same value with `cas`. After the servers compact the log, restart and elect a new leader, both clients retry their requests and get the same answers. The test checks that 40 reads leave every node's log and snapshot untouched. Another test runs the [stale leader's simplified failure](../docs/simulation.md#find-a-stale-read) against both versions of the store. The faulty leader answers from its old state. The fixed one waits for a majority.

The five-machine runs also [replace a voter](../docs/simulation.md#replace-one-voter). Two clients try to replace different nodes while the store processes `cas`, `put2` and `get2`. Both must learn which replacement won, and every server must agree once the faults end. The test checks the map history with `key_values`. The [process tests](test_replicated_kv.py) partition the old leader, promote a spare that needs a snapshot, and stop a server at each step of saving the change. They also check that the spare can't complete a majority before the change, and the retired node can't complete one afterward.
