# Testing Slop programs

After `make check`, run `./slop test` to execute the 12 examples in [examples/tests.tsv](../examples/tests.tsv). Use `./slop test --list` to view the test names, or pass names like `./slop test reply unhex --timing` to build those programs, run them in suite order and print each run's elapsed milliseconds without build time. No Python is needed.

To test your own project, run `/path/to/slop test --suite tests.tsv --root .` from your project directory. Each line uses tab-separated fields for the test name, Slop source, input, expected stdout, expected stderr, exit code (0–255) and optional literal arguments. Empty fields are significant. Use `\n`, `\r`, `\t`, `\\` or `\xHH` for bytes. The runner skips blank lines and lines starting with `#`.

```tsv
hello	examples/hello.slop		Hello from Slop!\n		0
port	examples/generics.slop	port=8080\n	8080\n		0	port	80
```

Names must be unique and use letters, digits, underscores, dots and hyphens. A leading hyphen and the names `.` and `..` are reserved. Source paths and program arguments are relative to the current directory. The root sets the boundary for imports. `make check` calls the same runner with `--built build/examples`, which skips compilation and runs an existing executable named after each test in that directory.

Before launching anything, the [runner](test.slop) checks all rows and test names. It compares bytes exactly and reports the first differing offset starting at 0. It exits 0 on success, 1 for failed tests and 2 for suite, build, launch or capture errors. The [process library](../std/process.slop) passes arguments directly to a native executable. It accepts up to 1 MiB of captured data per stream.

Run trusted code only. There is no sandbox.
