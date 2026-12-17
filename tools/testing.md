# Testing Slop programs

After [`make check`](../README.md#build-and-run), `./slop test` builds and runs the 12 examples listed in [examples/tests.tsv](../examples/tests.tsv). It needs a C toolchain to build programs and runs without Python. Only run suites you trust. There is no security sandbox.

```sh
./slop test --list
./slop test reply unhex --timing
./slop test --jobs 4
```

The first command lists test names. The second runs two tests and reports elapsed milliseconds for each program, excluding build time. The third runs the full suite with up to four workers.

## Write a suite

To test your own project, run `/path/to/slop test --suite tests.tsv --root .` from your project directory. Each line uses tab-separated fields for the test name, Slop source, input, expected stdout, expected stderr, exit code (0–255) and optional literal arguments. Empty fields matter. Use `\n`, `\r`, `\t`, `\\` or `\xHH` for bytes. The runner skips blank lines and lines starting with `#`.

```tsv
hello	examples/hello.slop		Hello from Slop!\n		0
port	examples/generics.slop	port=8080\n	8080\n		0	port	80
```

To try this example, save the two rows as `build/tests.tsv`, keeping the tabs and the empty fields. Run `./slop test --suite build/tests.tsv --root .` from the repository root. Expect `2/2 passed`.

Names must be unique and use letters, digits, underscores, dots and hyphens. A leading hyphen and the names `.` and `..` are reserved. Source paths and program arguments are relative to the current directory. The root sets the boundary for imports. `make check` calls the same runner with `--built build/examples`, which skips compilation and runs an existing executable named after each test in that directory.

Before launching anything, the [runner](test.slop) checks all rows and test names. It compares bytes exactly and reports the first differing offset starting at 0. It exits 0 on success, 1 for failed tests and 2 for suite, build, launch or capture errors. The [process library](../std/process.slop) passes arguments directly to a native executable.

## Isolated workers

Each test runs in its own process group with private input, stdout and stderr. By default, each test has a ten-second deadline. Set a two-second limit with `./slop test --timeout 2000 reply`. Values from 1 through 3,600,000 milliseconds are accepted. Builds have a separate 60-second limit.

`FAIL` means a mismatched result, `TIMEOUT` means a missed deadline, `CRASH` means a fatal signal and `OUTPUT LIMIT` means more than 1 MiB on either output stream. Exit code 124 still counts as a normal exit. The runner stops the rest of that process group before moving on.

Programs can still change files, access the network or detach from the group.

## Supervision and retries

When a test is interrupted, the supervisor reports the test and attempt and continues the suite. Because an interruption can happen after a program changes a file, retries are off by default. If you know a test is safe to repeat, run `./slop test --retry-safe reply reply`. The first `reply` allows one retry after a timeout or signal, and the second selects that test.

Repeat `--retry-safe NAME` for each selected test that you can safely repeat. Use `--retries 0` through `--retries 3` with that flag to set the retry budget per test. Output mismatches, normal exits, output limits and runner errors never trigger retries. Every attempt stays in the report, and only the final attempt counts. The policy lives in [std/supervisor.slop](../std/supervisor.slop).

## Parallel runs

Use `./slop test --jobs 4` to build and run independent tests in parallel. The default is 1 and the maximum is 32. The runner builds a group of up to that many programs, runs them at the same time and retries only eligible interruptions. It prints that group's results in suite order before starting the next one. A slow worker can delay the next group.

For deterministic tests, output stays stable unless you pass `--timing`, though completion order and external effects can still vary. Avoid shared writable files. On Linux, [the tests](test_runner.py) check that two workers overlap, killing one leaves its sibling running and a retry never repeats a healthy sibling.

Ordinary Slop programs can also call `batch`, `enqueue` and `run_batch` from [std.process](../std/process.slop) with up to 32 commands. Each argument list starts with an executable path. The batch takes an input snapshot per command and returns a vector of reports in submission order. It requires the `parallel` and `process` services along with `clock`, `io`, `alloc` and `state`.
