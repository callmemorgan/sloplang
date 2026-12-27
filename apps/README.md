# Slop command-line tools

Each tool is an ordinary Slop program. Run `./slop TOOL --help` for its options. The [Blood benchmarks](../benchmarks/blood/README.md) cover selected workflows for the original five tools, and [benchmarks/apps/README.md](../benchmarks/apps/README.md) compares all tools against standard implementations.

[Build and run](../GUIDE.md#build-and-run) · [csv](#csv) · [diff](#diff) · [parallel and xargs](#parallel-and-xargs) · [grep](#grep) · [fd](#fd) · [du](#du) · [jq](#jq) · [awk](#awk) · [TypeScript front end](ts/README.md)

## Build and run

These tools run on Linux and [macOS on Apple Silicon](../GUIDE.md#apple-silicon). To build them, you need GNU Make, a C11 `cc`, standard shell tools, and either `sha256sum` or `shasum` — no Python required.

```sh
make check
make apps
```

Once you have a compatible build, `./slop` runs the compiled binaries directly without recompiling. Run `make apps` again after editing an app.

### Quick pipeline example

In this example, `grep` matches 4xx and 5xx lines in this format, `jq` extracts each duration, and `awk` counts and sums them (printing `2 190`):

```sh
printf '%s\n' '{"status":503,"ms":137}' '{"status":200,"ms":200}' '{"status":404,"ms":53}' |
  ./slop grep '"status":[45]' |
  ./slop jq -r '.ms' |
  ./slop awk '{ sum += $1 } END { print NR, sum }'
```

Run `make check-apps` to run this pipeline alongside `fd` and `du` and test all eight tools offline.

### Runtime requirements

A shared C runtime handles memory, byte and regex operations, I/O, directory traversal, and worker threads. Do not modify memory-mapped files while a tool is reading them. Tools can read whole files or retain shared allocations, while [scratch scopes](../bootstrap/README.md#storage-and-borrowing) reclaim temporary strings and collections. Streaming limits vary by operation.

By default, `grep` and `fd` search to any depth. Both accept `--max-depth` from `0` through `65534`, and `fd --exact-depth` uses the same range.

## csv

[`scsv`](scsv.slop) queries and joins CSV files or stdin (omit the file or pass `-`). The first record supplies the column names unless you pass `-n`.

```sh
printf 'id,city\n1,"Portland, OR"\n2,London\n3,London\n' > build/cities.csv
./slop csv headers build/cities.csv
./slop csv count build/cities.csv
./slop csv select city,id build/cities.csv
./slop csv frequency -s city -l 1 build/cities.csv
printf 'id,team\n3,blue\n1,red\n' | ./slop csv join --left id build/cities.csv id -
```

- **Subcommands:**
  - `headers -j` prints only the column names, and `count` counts data records (3 in the example above, even with a comma inside quotes).
  - `select` accepts column names, 1-based numbers, inclusive ranges (`3-1`, `2-`), exclusions (`'!2,4'`), and quoted names (`'"last, first",id'`). Select duplicate names by position.
  - `frequency` outputs `field,value,count` for every column (or only `-s` columns), most common first (`-a` for least common first, `-l N` to cap rows per column, and `--no-nulls` to skip empty fields). Ties are broken in byte order.
  - `join KEY LEFT KEY RIGHT` indexes the right input and streams the left. Keys can list multiple columns. The output keeps both rows (including both keys) in left-input order and preserves right-input order on duplicate matches. Pass `--left` to keep unmatched left rows with empty right fields. Empty key fields do not match unless you pass `--nulls`, and only one input can be stdin.
- **Format & limits:** Accepts LF, CRLF, and CR line endings, skips blank lines, strips an initial UTF-8 BOM, and writes LF. Write a single empty field as `""`. Override input and output delimiters with `-d` and `-D` (one byte or `'\t'`). Unfinished records carry across reads. Malformed quotes or mismatched field counts print the record number and exit 2 (earlier rows may already have been written to stdout). Memory use grows with the largest record; `frequency` also holds distinct values, and `join` indexes the right input.
- **Proof scope:** [csv/records.slop](csv/records.slop) marks delimiters, quotes, and line ends up to 64 bytes at a time, jumping straight to the next quote inside quoted fields. `make verified-data` proves that [csv/window.slop](csv/window.slop) matches a byte-by-byte reader on every input; tests cover the rest. Because `make apps` skips proofs, pass `--partial` or `--no-verify` when building `scsv` with `./slop build`.

## diff

[`sdiff`](sdiff.slop) compares two files and prints a unified patch (`-` reads one input from stdin). It exits `0` when the files are identical, `1` when they differ, and `2` on error.

```sh
printf 'red\nblue\n' > build/before
printf 'red\ngreen\n' > build/after
./slop diff -U1 build/before build/after
./slop diff --json build/before build/after
```

- **Patch options:** `-U N` sets the context size, and two `-L NAME` flags label the old and new files (text after a tab is printed verbatim). `-q` prints a brief notice, `-s` reports identical files, and `--stat` counts added and removed lines. NUL bytes trigger a binary notice unless you pass `-a`.
- **JSON output:** `--json` reports line counts and ordered `edits` with 0-based `[start, end)` byte offsets (`text` for UTF-8, or `hex` for invalid UTF-8). Apply edits from last to first so earlier offsets stay valid.
- **Algorithm:** [diff/edit.slop](diff/edit.slop) holds both files in linear working space and can split very different inputs around a shared line. `--minimal` requests a shortest edit sequence (which can be much slower).

### Compare Slop programs

`--slop` lists changed declarations and their direct callers; `--checked` also type-checks both revisions and compares their inferred effects. Neither mode runs the programs.

```sh
printf '%s\n' 'fn emit()->Unit = ()' 'fn main()->Unit = emit()' > build/a.slop
printf '%s\n' 'fn emit()->Unit = print_num(1)' 'fn main()->Unit = emit()' > build/b.slop
./slop diff --slop build/a.slop build/b.slop
./slop diff --checked --json build/a.slop build/b.slop
```

In this example, `emit` gains the `io` effect, so `main` is marked `affected` even though its text did not change.

- Declarations are matched by name via [Focus](../tools/focus.md#export-declarations), so renames appear as a removal and an addition. Direct callers in the same file are listed as well, including callbacks and constructors.
- Each declaration is compared by its exact source bytes. Edits to a public function header (even spacing) or a public type count as public interface changes. Imports, comments between declarations, and reordering remain in the byte diff.
- `--json` adds `checked` and `symbols` (`before`/`after`, or `null` when absent; an empty effect list means the symbol was checked and has no effects, while `null` means there is no inferred result).
- `--checked` implies `--slop`, requires two complete programs, and exits 1 if an imported change affects an entry function even when `equal` is true. It does **not** prove contracts (`"verification":"disabled"`), though contract changes in either compared file still count as changed declarations (and as public interface changes when public). Contract changes in imported modules are not reported; use `./slop check` for proofs.
- For drafts, use `--slop` on its own (it requires valid syntax and imports, and accepts empty files). Each file uses its own directory for project imports (stdin `-` uses the other file's path), or you can override both with `--root DIR` or `--std-root DIR`. Slop analysis uses the adjacent compiler or `SLOPC`, with a 60-second deadline and a 1 MiB limit per output stream.

## parallel and xargs

[`sparallel`](sparallel.slop) starts one job per input line or per item after `:::`. Up to 4 jobs run at once by default, printing each job's output together once it finishes (`-j N` sets the worker count, and `-k` preserves input order).

```sh
printf 'id,name\n1,Ada\n2,Lin\n' > build/east.csv
printf 'id,name\n3,"Kai, Lee"\n' > 'build/west side.csv'
./slop parallel -kj2 ./slop csv count '{}' ::: build/east.csv 'build/west side.csv' > build/counts
printf '2\n1\n' > build/expected
./slop diff build/expected build/counts
```

Use `-0` to keep spaces and newlines inside item names. The [same runner](parallel/dispatch.slop) handles `./slop xargs` (`build/sparallel --xargs`), where `-P` sets the worker count and `-n` limits items per command:

```sh
printf '%s\0' build/east.csv 'build/west side.csv' |
  ./slop xargs -0 -P2 -k -n1 ./slop csv count
printf 'alpha\nbeta\n' | ./slop parallel --pipe -k tr a-z A-Z
./slop parallel --dry-run printf '%s\n' '{#} {}' ::: 'two words' 'a;b'
```

### Passing input

- **No shell:** Runner options go before the command. Arguments are passed literally to an executable path or a `PATH` command — never through a shell. Only run trusted commands, because child processes inherit your file access.
- **`parallel` markers:** `{}` is the current item and `{#}` is the 1-based job number (use `-I STRING` for a custom marker). Arguments containing the marker repeat once per item in a group; without a marker, items append at the end. Empty input runs no jobs, and `-r` skips empty or whitespace-only items (or blank records with `--pipe`). One `:::` list is supported (stdin can still pass `:::` as an item). Unsupported GNU parallel markers (`{.}`, `{/}`, `{%}`, `{1.}`, `{= =}`, arguments starting with `{1}`, and `::::`) fail before launching anything. Use `xargs -I{}` to pass literal marker text. A numbered marker later in an argument (like `out/{1}.txt`) stays literal.
- **`xargs` grouping:** Defaults to 1 worker and `/bin/echo`, packing up to 4,096 arguments or 131,072 bytes (command and fixed arguments included). Pass `-n 256` for the old grouping; `-I` and `--pipe` still default to one item per job. Words split on spaces, tabs, and newlines with quotes and backslashes; `-I STRING` substitutes a literal line (without it, the command runs once per line and ignores the text). Blank lines are skipped unless `-d` or `-0` is set, and empty input runs once unless `-r`, `-I`, or `--pipe` is set.
- **Delimiters, pipes & limits:** `-0` and `-d CHAR` read literal items with a single-byte delimiter. `--pipe` sends whole records (with their delimiters) to stdin, up to 1 MiB per job; otherwise stdin is `/dev/null`. `-n N` groups up to `N` items, and `-s N` sets a smaller byte limit (hard limits are 4,096 arguments and 131,072 bytes, including the program name and NULs). Oversized template expansions fail.

### Results, cancellation, and exit codes

- **Preview & JSON:** `--dry-run` prints JSON argument lists without launching anything, and `-t` traces them to stderr. `--json` emits one object per job (ID, args, status, code, elapsed ms, stdout, and stderr; invalid UTF-8 uses `{"hex": ...}`). With `--json --dry-run`, previews also include stdin byte counts.
- **Concurrency & deadlines:** The [process pool](../bootstrap/README.md#refill-a-process-pool) runs 1–32 workers (`-j 0` and `-P 0` both mean 32) and captures up to 1 MiB per stream per job. With `-k`, at most `2 × workers` jobs run or buffer while waiting to print. `--timeout 500` (500 ms) or `--timeout 2s` sets a per-job deadline (default: none). `--halt` stops new submissions on failure, and `--halt=now` also cancels active jobs. Cancelled or timed-out jobs may already have modified files, and jobs are never retried.
- **Background children:** Processes left behind after a job exits keep running, are not waited on, do not affect exit status, and receive `SIGPIPE` if they later write to closed pipes (redirect them to a file or `/dev/null`). Timeouts, oversized output, `--halt=now`, or signals sent to the runner kill the active job's whole process group — `Ctrl-C` does not reach processes left behind by jobs that have already exited.
- **Exit codes:** `parallel` returns `0` when all jobs succeed, `1` when a job fails, or `2` on a runner or input error. `xargs` returns `123` on a child failure, `124` when a child exits 255 (stopping new submissions), `125` on a signal, timeout, or capture failure, `126` on a launch failure, or `127` when the executable is missing.

## grep

[`sgrep`](sgrep.slop) searches files or stdin with case options, globs, context lines, and capture replacement.

```sh
./slop grep -n 'fn ' examples/reply.slop
printf 'item-12\n' | ./slop grep -o '[0-9]+'
```

- **Regex, Unicode & engines:**
  - Uses PCRE2 (`libpcre2-8.so.0` on Linux, `libpcre2-8.0.dylib` on macOS) for Unicode, `-P`, and richer patterns, falling back to POSIX regexes (which reject unsupported syntax and can pick shorter `-w` matches, such as `12` in `12.x` for `-w -o '[0-9]+\.?'`).
  - `\p{Han}` matches only that script; use `\p{scx=Han}` for shared punctuation, or `-P` for PCRE2 defaults.
  - With Unicode enabled, `-w` requires a complete character on each side (unless at record start or end), so malformed bytes block the boundary. `--no-unicode` checks bytes instead, and `-P` keeps PCRE2 rules.
  - `-S` ignores case only when the pattern has a literal character and none is uppercase (class names like `\p{Lu}` do not count; with `-P`, any unescaped uppercase letter counts).
  - With `--null-data`, `$` and `-x` match only at record end (even after a trailing newline). Add `-U` to match each line inside a record; patterns like `A.B` can then cross NUL bytes (`-P` keeps PCRE2 rules).
  - Supports UTF-16 BOMs as well as explicit UTF-8, UTF-16, and Windows-1252. When a UTF-8 BOM precedes valid UTF-8, Latin-1 and Windows-1252 keep that text intact. Unicode and regex support remain incomplete.
- **Context, globs & filtering:**
  - `-C` sets both context sizes, `-A` and `-B` override either side in any order (including `0`), and `--passthru` clears them.
  - `-g` and `--iglob` support nested and repeated brace groups in rule order. A glob with `/` starts at the working directory even when searching an absolute path. Only match-all globs like `-g '*'` enter hidden or ignored directories; others require `--hidden` or `--no-ignore`.
  - Searching a directory skips the file receiving stdout (`./slop grep foo . >> log.txt`), though naming it directly, another hard link, or passing `-L` still searches it. With `-L`, dangling links are reported unless excluded by `-g`, `-t`, or `-T`.
- **Output, streaming & performance:**
  - Supports `--json` events, `--stats`, styling, ignore files, and file types. `--color=always --hyperlink-format default` links paths via `file://` (editor schemes like `vscode` are not supported).
  - `--line-buffered` prints matches immediately on an open stdin pipe, and `-m`, `-q`, `-l`, and `--files-without-match` stop early when possible (context lines, JSON, multiline queries, and `-m` with `-o`, `-c`, `--column`, `-r`, or `--heading` still read the whole input first). With `-U`, `-m` finishes the last selected line and prints all matches ending on it.
  - Filename-only searches use [`probe_files`](../bootstrap/README.md#streams-files-and-workers) to stop after the first complete matching record (UTF-16 and complex cases read in full).
  - `--json`, `--stats`, `--sortr`, and `--max-depth` search directories one file at a time, reading ahead in parallel when uncached (disabled by `-j1`, `--ignore-file`, or globs like `-g 'src/*.slop'`).
  - Supports `-z` (gzip via zlib, Zstandard via libzstd) up to 256 MiB decoded per input. Pass `--no-mmap` for files that may change.
- **Errors & limits:**
  - Parallel read errors keep matches already found, report one failing path per root, and exit 2. Unreadable or unreachable ignore files count as read errors in every mode (including `--files`, `--stats`, and `-q`), while unreadable `.git` directories do not. With `-q`, a match still exits 0 unless `--stats` or `--json` is passed. `--no-messages` hides the diagnostic, though a missing `-f` pattern file still errors.
  - Files that report no size (like `/proc/self/pagemap`) stop at 64 MiB with `File too large`.
  - Exits 2 if no path is named and filters leave no files to search (printing a message unless `--no-messages` is set).

## fd

[`sfd`](sfd.slop) finds files by pattern, size, time, symlink, and depth filters.

```sh
./slop fd -e slop '' examples
```

- **Paths & `--tracked`:** Relative results starting with `-` keep a leading `./` even with `--strip-cwd-prefix` (including inside `-folder` and `--tracked`). `--tracked` reads Git index versions 2–4 (SHA-1 and SHA-256) in regular or linked worktrees, provided the index resolves to a regular file (split and sparse indexes are not supported). `--show-errors` reports entries that size, time, or type filters could not inspect, while deleted files are skipped silently. Both the raw index and expanded names are capped at 256 MiB each (checked by length, not checksum).
- **Patterns & smart case:** Smart case checks the main pattern and every `--and` pattern for literal uppercase ASCII letters (ignoring escapes like `\S`, capture names, flags, and `(?x)` comments, though `\x41` still counts). Non-ASCII capitals do not trigger case sensitivity, so with PCRE2 `É` and `^É` also match `é` unless you pass `-s`. Escapes (`\w`, `\t`, `\x41`) work inside brackets. Lazy repeats, `\p{L}`, non-ASCII case folding, non-ASCII bracket sets like `[é日]`, and inline flags other than a leading `(?i)` require PCRE2; lookaround, backreferences, nested classes, and class operators like `&&` produce an error. `\d` usually matches ASCII digits only.
- **Globs & filters:** `-g` and `-E` support brace patterns like `*.{c,h}.{in,out}` and reject oversized expansions before walking. Impossible basename globs are skipped before calling `stat`. Pre-1970 timestamps clamp to zero, and relative cutoffs are evaluated in seconds. `-t x` matches any file with an execute bit set, even if you cannot run it.
- **Not supported:** Global Git excludes, global `fd` ignore files, running external commands, and an `ls` alias are not supported.

## du

[`sdu`](sdu.slop) measures disk usage (read-only) with support for sparse files, hard links, exclusions, JSON, and ncdu v1 archives.

```sh
./slop du -b -s examples
./slop du -o - examples | ./slop du -f - -b -s
```

- **Units & sorting:** Whichever of `-h`, `--si`, `-b`, `-k`, or `-m` appears last sets the display units; `-b` always counts file lengths rather than disk blocks. With `--tree`, `--sort` orders siblings by size, name, or item count for both live scans and saved archives.
- **Saved archives (`-f` / `-o`):** `-f` reads a saved scan without touching the paths, and `-E`, `-x`, and `-l` filter on saved names, device IDs, and hard-link metadata. Re-exporting with `-o -` preserves the tree verbatim and rejects those three flags. Path operands, `-j`, `-L`, and `--exclude-caches` require a live scan.
- **Exclusions & symlinks:** `-E` compares raw bytes (so `?` and `[!a]` match one byte of `é`; use `*` instead). With `-L`, each directory is listed once under its first name in path order — however, `-E`, `--exclude-caches`, and `-l` still follow every path (which is exponential on DAGs: in an 18-package mutual-symlink test, those took >3 s and 250 MB vs ~10 ms for `-L` alone). With `--exclude-caches`, an unreadable `CACHEDIR.TAG` keeps the cache in the total, prints the filename, and exits 1.
- **Errors & limits:** A failing root (such as a missing path) skips only that root, records the error in JSON, excludes it from combined totals, and exits 2. An unreadable but measurable directory keeps its row and size and exits 1. Interactive deletion and `--exclude-kernfs` are not supported, tie order can differ, and results are subject to target `usize` and JSON depth limits.

## jq

[`sjq`](sjq.slop) filters and reshapes JSON with projections, arithmetic, sorting, grouping, updates, and reductions.

```sh
printf '%s\n' '{"status":503,"path":"/upload"}' | ./slop jq -c 'select(.status >= 400) | {path}'
printf '%s\n' '{"alerts":[false]}' '{"alerts":[]}' '{"alerts":[null]}' | ./slop jq -c 'isempty(.alerts[])'
```

- **Language & precedence:**
  - Supports comments and nonrecursive `def` functions with filter and value parameters.
  - Options may follow the filter or `-f FILE`; use `--` before dash-prefixed filenames or positional arguments.
  - `*` merges objects recursively (the right side wins unless both are objects). Assignment binds tighter than `//`, so write `.a = (.b // 1)`.
  - The left-hand side of an assignment supports fields, indexes, `.[]`, `select`, and a final slice (not commas, `//`, or `if`); the right-hand side yields at most one value. Inside `reduce`, object members, or operands, use `map` instead of `.[]` or `select` on the left-hand side.
  - Single-valued object members allow pipes (`{n: .items | length}`). In `.items[]?.count += 1`, `?` skips non-iterables, while later errors still stop the filter.
  - Operators allow multiple values on the left (`[.[] * 10]`) but only one on the right; `//` takes one value on each side.
  - `isempty(filter)` stops at the first result (even `false` or `null`), so the second example prints `false`, `true`, `false`. Earlier errors still propagate.
  - **Differences from jq:** `as` binds everything on its left (in `.a, .b as $x | $x + 1`, both values bind to `$x` — use parentheses to match jq). `tonumber` strips surrounding whitespace as in pre-1.8 jq. Overflowing numbers clamp to `±1.7976931348623157e+308`, and `nan` becomes `null` immediately (comparisons use exact decimal digits). Lone low surrogates become U+FFFD, while high surrogates still require a matching low surrogate.
- **Regex (`test`):**
  - `n` ignores empty matches, `p` lets `.` match newlines like `m`, and `l` has no effect on boolean `test`.
  - With PCRE2, named classes match jq 1.8.2 (Oniguruma 6.9.10, Unicode 16): `i` and `(?-i:...)` apply inside brackets (`test("^[[:upper:]]$"; "i")` matches `"ss"` and `"ß"`), while `\p{Lu}`, `\p{Ll}`, and `\p{Lt}` outside brackets keep their original case. Literal text, other properties, and library versions can still differ. Expanded patterns cap at 1 MiB (plus PCRE2 limits). Catastrophic backtracking like `^[[:alpha:]]{200}$` with `i` on 220 `s` characters exits 2 (jq 1.8.2 exits 5).
  - Without PCRE2, `test` exits 5 (with the reason on line 1) for patterns the system engine would mishandle: the `x` flag, lookaround, possessive repeats (`a++`), repeated groups with `^`/`$`/`\b`, and (for non-ASCII) `\w`, `\b`, backreferences, and some uses of `i`.
- **Streaming, memory & limits:**
  - Processes ordinary JSON and `-R` raw input in batches (`--unbuffered` flushes each result) and stops on the first filter error after printing earlier output.
  - Very long or deeply nested filters (~108 `.[]` stages or ~54 nested `map` calls) exit 3 before reading input.
  - Each `reduce` accumulator caps at 64 MiB (counted separately for the initial value and each step). Incremental key or array `reduce` copies on each step, so prefer `group_by` or `from_entries` for many keys. With 3 or more large variables from different documents, the smallest one copies for each row that binds another variable.
  - Memory tracks the largest incomplete document or line (slurp can hold all input). Count-only filters like `length` or `map(.id) | length` cap an incomplete document at 64 MiB; commas joining potentially failing counts (`length, (map(.id) | length)`) slurp the whole input first.

## awk

[`sawk`](sawk.slop) processes structured text with rules, keyed arrays, regexes, substitution, branches, loops, and binary64 numbers.

```sh
printf 'east,3\nwest,7\n' | ./slop awk -F, '{total += $2} END {print total}'
printf 'east,3\nwest,7\n' | ./slop awk -F, 'function report(x) { if (x > 5) print x } { total += $2 } END { report(total) }'
```

Both print `10`. For one-byte separators like `-F,`, short programs [scan columns](awk/columns.slop) 64 bytes at a time (covering single rules that sum a column, count matching lines, or print 1–2 columns); space and tab splitting also scans in 64-byte blocks. `make verified-data` proves that the one-byte column search matches separator-by-separator scanning on every input; tests cover the rest.

- **Syntax & functions:** Supports statements, loops, returns, global updates, scalar and array parameters, forward calls, and recursion up to 4,096 nested calls. `exit` works inside functions even when called in expressions, while `next` inside a function is rejected. Keep a pattern and `{` on the same line (or use a trailing `\`); a bare pattern prints matching records. Put `(` immediately after a function name (`report(total)` — `x (y)` concatenates scalars instead).
- **Formatting, arrays & builtins:** `OFMT` and `CONVFMT` default to `%.6g` and accept one bounded floating-point conversion like `%.2f`. `a[i,j]` joins keys with `SUBSEP` (ASCII 28), and `(i,j) in a` tests membership. `for (k in a)` reads keys as strings. Read-only `getline` is supported on the current input. `NR`, `FNR`, `NF`, and `FILENAME` are read-only (including via `-v` and between files).
- **Streaming:** Flushes completed output before reading the next stdin chunk and preserves earlier output if a later statement or file fails.
- **Not supported:** Shell commands, output redirection, `ARGV`, `ARGC`, `ENVIRON`, `RS`, and gawk extensions (`IGNORECASE`, `FPAT`, `FIELDWIDTHS`, `BEGINFILE`) are not supported.
