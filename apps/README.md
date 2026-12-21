# Slop command-line tools

Each command-line tool is an ordinary Slop program. Run `./slop TOOL --help` for its options. The [Blood benchmarks](../benchmarks/blood/README.md) cover selected workflows for the original five tools.

## Build and run

These tools target Linux. The initial build needs GNU Make, a C11 `cc`, standard shell tools and either `sha256sum` or `shasum`. The native build works without Python. Run the checks and build the apps from the repository root.

```sh
make check
make apps
```

After a compatible build, `./slop` runs the compiled binaries directly without Python or recompilation. Rebuild with `make apps` after changing an app.

### Add up failed requests

Try three tools together on a small log. Here, `grep` picks out lines with a 4xx or 5xx status in this exact format, `jq` extracts each duration and `awk` counts and sums the values.

```sh
printf '%s\n' '{"status":503,"ms":137}' '{"status":200,"ms":200}' '{"status":404,"ms":53}' |
  ./slop grep '"status":[45]' |
  ./slop jq -r '.ms' |
  ./slop awk '{ sum += $1 } END { print NR, sum }'
```

You should see `2 190`. The two failed requests took 190 ms in total. Run `make check-apps` to try this example with `fd` to find the log and `du` to measure its directory. The same command tests the other tools offline.

### Runtime requirements

A shared C runtime handles memory, byte and regex operations, I/O, file traversal and worker threads. Keep memory-mapped files unchanged while a tool is using them. Tools can read whole files or retain shared allocations, while [scratch scopes](../bootstrap/README.md#storage-and-borrowing) reclaim temporary strings and collections. Streaming limits vary by operation.

By default, `grep` and `fd` search all depths. Both accept `--max-depth` with values from 0 through 65534, and `fd --exact-depth` uses the same range.

## csv

Use [scsv](scsv.slop) to work with CSV files or a stream. Omit the file or use `-` for stdin. The first record supplies column names unless you pass `-n`.

```sh
printf 'id,city\n1,"Portland, OR"\n2,London\n3,London\n' > build/cities.csv
./slop csv headers build/cities.csv
./slop csv count build/cities.csv
./slop csv select city,id build/cities.csv
./slop csv frequency -s city -l 1 build/cities.csv
printf 'id,team\n3,blue\n1,red\n' | ./slop csv join --left id build/cities.csv id -
```

- `headers -j` prints just the names. `count` prints the number of data records. The example counts three records, even though one city contains a comma.
- `select` accepts names, one-based numbers and inclusive ranges like `3-1` or `2-`. Use `'!2,4'` to omit columns. Quote a name inside the selector, as in `'"last, first",id'`, to keep a comma or select a numeric name. Select duplicate names by position.
- `frequency` writes `field,value,count` for every column or the columns chosen by `-s`. Counts start with the most common value. Use `-a` for the least common first, `-l N` to limit each column and `--no-nulls` to skip empty fields. Ties use byte order.
- `join KEY LEFT KEY RIGHT` indexes the right input and streams the left. Both keys can list several columns. It prints both rows, including both keys, in left input order. Duplicate matches keep their order from the right input. Use `--left` to keep unmatched left rows with empty right fields. An empty key field prevents a match unless you pass `--nulls`. Only one input can be stdin.

The reader accepts LF, CRLF and CR, skips blank lines and removes an initial UTF-8 byte order mark. Write a single empty field as `""`. To change the input or output delimiter, pass `-d` or `-D` with one byte or `'\t'` for a tab. Both default to a comma. CSV output uses LF.

The [reader](csv/records.slop) keeps an unfinished record across reads. If quotes are malformed or field counts differ, scsv prints the record number and exits with status 2. Earlier rows may already be on stdout. Memory use depends on the largest record. Frequency tables also hold distinct values, and joins keep an index of the right input.

## diff

[`sdiff`](sdiff.slop) compares two files and prints a unified patch. Pass `-` to read one input from stdin. It exits with 0 when the files match, 1 when they differ and 2 on error. Both comparisons below return 1.

```sh
printf 'red\nblue\n' > build/before
printf 'red\ngreen\n' > build/after
./slop diff -U1 build/before build/after
./slop diff --json build/before build/after
```

Use `-U N` to set the context size and pass `-L NAME` twice to label the old and new files. Use `-q` for a brief report, `-s` to report identical files or `--stat` to count added and removed lines. In patch mode, a NUL byte triggers a binary file notice unless you pass `-a`.

`--json` returns line counts and an ordered list of `edits`. Each edit replaces the original bytes from `start` up to `end`, excluding `end`. Offsets start at zero. Encode `text` as UTF-8 or decode `hex` when a replacement contains invalid UTF-8. Apply edits from last to first so the offsets stay valid. In the example, replacing bytes 4 through 7 with `green` leaves the final newline in place.

The [line comparison](diff/edit.slop) holds both files and uses linear working space. For very different files it can split the search around a shared line. Pass `--minimal` to request a shortest sequence of line insertions and deletions. This can take much longer.

### Compare Slop programs

Use `--slop` to see which declarations changed and who calls them. Add `--checked` to check both programs and compare their inferred effects. Neither command runs the programs.

```sh
printf '%s\n' 'fn emit()->Unit = ()' 'fn main()->Unit = emit()' > build/a.slop
printf '%s\n' 'fn emit()->Unit = print_num(1)' 'fn main()->Unit = emit()' > build/b.slop
./slop diff --slop build/a.slop build/b.slop
./slop diff --checked --json build/a.slop build/b.slop
```

Here `emit` gained the `io` effect. The checked report also marks `main` as `affected` because it calls `emit`, even though its own text stayed the same.

- [Focus](../tools/focus.md#export-declarations) matches declarations by name in the two entry files. A rename appears as a removal and an addition. Each report lists direct callers in the same file, including functions that pass a callback or use a constructor.
- The comparison uses exact source bytes within each declaration. A change to a public function header or a public type counts as a public interface change, including edits to spacing inside the header. Imports, comments between declarations and reordering still appear in the byte diff.
- With `--json`, the report adds `checked` and `symbols` to the edits. Each changed symbol has a `before` and `after` entry, with `null` for an absent declaration. An empty effects list means the function was checked and has no effects. A `null` value means there is no inferred result.
- `--checked` implies `--slop` and needs two complete programs. It exits with 1 if an imported change affects a function in the entry file, even if `equal` is true for the file bytes. For drafts, use `--slop` alone. It needs valid syntax and imports and accepts an empty file for additions or removals.

Each file uses its own directory for project imports. A revision piped through `-` uses the other file's path. Use `--root DIR` or `--std-root DIR` to override the roots for both revisions. Slop analysis uses the compiler next to `sdiff` or the path in `SLOPC`. Each compiler run has a 60-second deadline and a 1 MiB limit per output stream.

## grep

[Search](sgrep.slop) files or standard input with case options, globs, context lines and capture replacement.

```sh
./slop grep -n 'fn ' examples/reply.slop
printf 'item-12\n' | ./slop grep -o '[0-9]+'
```

- `-C` sets both context lengths. You can override either side with `-A` or `-B` in any order, including zero. Passing `--passthru` clears those settings.
- `-g` and `--iglob` support nested and repeated brace groups, and rule order still matters. Without PCRE2, `-w` can pick a shorter match at the same starting point, so `-w -o '[0-9]+\.?'` matches `12` in `12.x`.
- Uses PCRE2 (`libpcre2-8.so.0`) for Unicode, `-P` and richer matching. Without it, the fallback uses POSIX regexes and may reject unsupported expressions.
- Supports `-z` for compressed inputs through `libz.so.1` (gzip) and `libzstd.so.1` (Zstandard), with a default decoded limit of 256 MiB per input.
- If a parallel search hits a read error, `grep` keeps the matches it found, reports one failing path per affected root, and exits with status 2. Passing `--no-messages` hides that search diagnostic. A missing `-f` pattern file still reports an option error.
- Pass `--no-mmap` when searching files that may change.
- `--json` prints events and `--stats` reports search totals. You can style matches and filter with ignore files and file types.
- `--line-buffered` can return matching lines right away on an open stdin pipe. Complex searches like context lines, JSON reports and multiline queries still read the whole input first.
- Slop understands UTF-16 marks along with explicit UTF-8, UTF-16 and Windows-1252 encodings. When a UTF-8 mark comes before valid UTF-8 text, a Latin-1 or Windows-1252 request keeps that text intact. Unicode and regular expression support is incomplete.
- For filename-only searches, [`probe_files`](../bootstrap/README.md#streams-files-and-workers) can stop after a complete matching record. A partial final record cannot establish a match. UTF-16 input and complex cases keep the full-read path.

## fd

[Find files](sfd.slop) with pattern, size, time, symlink and depth filters.

```sh
./slop fd -e slop '' examples
```

- If a relative result would start with `-`, `fd` keeps a leading `./` even with `--strip-cwd-prefix` enabled. This also applies to paths inside a directory like `-folder` and to `--tracked` results.
- `--tracked` reads Git index versions 2–4 with SHA-1 or SHA-256 layouts and works in linked worktrees. It follows symlinks to `.git` and the index, and the index must resolve to a regular file.
- Smart case checks the main pattern and every `--and` pattern for uppercase ASCII literals. Regex escapes like `\S` and capture names don't count, and an inline flag like `(?i)` still applies to its own pattern.
- `-g` and `-E` accept patterns like `*.{c,h}.{in,out}`. Both `fd` and `grep` reject overly large brace expansions before walking the directory.
- `fd` can discard impossible basename globs before checking file size metadata. It uses PCRE2 when available for case-insensitive non-ASCII literal text, falling back to byte matching without PCRE2. Unicode behavior still differs on some patterns.
- Enforces a 256 MiB limit each for the raw index and expanded names. It checks index length but does not authenticate the checksum.
- Does not support split or sparse indexes.
- Clamps pre-1970 timestamps to zero and evaluates relative time cutoffs in seconds.
- Does not run external commands or provide an `ls` alias.

## du

[Inspect disk usage](sdu.slop) in read-only mode with support for sparse files, hard links and exclusions. You can read JSON and ncdu v1 archives from files or stdin, and export them to stdout.

```sh
./slop du -b -s examples
./slop du -o - examples | ./slop du -f - -b -s
```

- If a root fails, `du` keeps scanning the other roots and exits with status 2. A JSON report records the error in that root's place, and only successful roots count toward the combined total.
- Use `-f` to read a saved scan without opening the paths it lists. `-E`, `-x`, and `-l` work from the saved names, device IDs, and hard-link metadata. Re-exporting with `-o -` keeps the saved tree intact and rejects those three flags. Path operands, `-j`, `-L`, and `--exclude-caches` need a live scan.
- In `--tree` output, `--sort` orders siblings by size, name, or item count. The same ordering applies to both live scans and saved archives.
- Does not support interactive deletion or `--exclude-kernfs`.
- Tie order can differ.
- Subject to the target's `usize` and JSON depth limits.

## jq

[Filter and reshape JSON](sjq.slop) with projections, arithmetic, sorting, grouping, updates and reductions.

```sh
printf '%s\n' '{"status":503,"path":"/upload"}' | ./slop jq -c 'select(.status >= 400) | {path}'
printf '%s\n' '{"alerts":[false]}' '{"alerts":[]}' '{"alerts":[null]}' | ./slop jq -c 'isempty(.alerts[])'
```

- Supports comments and nonrecursive `def` functions with filter and value parameters. Multi-result assignments are unsupported.
- The second command prints `false`, `true` and `false`. `isempty(filter)` stops after the first result, even when that value is `false` or `null`. Errors before any result still matter.
- You can put options after the filter or `-f FILE`. Add `--` before any filename or positional argument that starts with a dash.
- Use `*` to merge objects recursively. When both objects share a key, the right value wins unless both values are objects. Assignment binds more tightly than `//`, so write `.a = (.b // 1)` to assign the fallback.
- A single-valued object member can use a pipe, as in `{n: .items | length}`. In an update like `.items[]?.count += 1`, `?` skips values you can't iterate over. Errors in later steps still stop the filter.
- In `test`, `n` ignores empty matches, and `p` lets a dot match a newline just like `m`. The `l` flag picks the longest match in jq, so it has no effect on this yes-or-no check. Regex support depends on the installed engine.
- A lone low surrogate escape turns into U+FFFD. A high surrogate still needs a matching low surrogate.
- Each `reduce` accumulator can hold up to 64 MiB of JSON. This limit applies separately to the initial value and to the result of each step.
- Handles ordinary JSON and raw `-R` input on stdin in batches. `--unbuffered` flushes each result as it finishes.
- Memory use depends on the largest incomplete document or line. Slurp mode can hold a whole input in memory, while the count-only path caps incomplete inputs at 64 MiB.
- Stops at the first filter error.

## awk

[Process structured text](sawk.slop) with rules, keyed counts, regular expressions, substitution, branches and loops. Numeric fields use binary64.

```sh
printf 'east,3\nwest,7\n' | ./slop awk -F, '{total += $2} END {print total}'
printf 'east,3\nwest,7\n' | ./slop awk -F, 'function report(x) { if (x > 5) print x } { total += $2 } END { report(total) }'
```

- Both commands print `10`. Functions support statements, loops, returns and global updates. Declare each function before calling it, pass scalar parameters and avoid recursion.
- Keep a pattern and its opening `{` on the same line, or end the line with a backslash to continue it. A pattern on its own prints each matching record. In `report(total)`, put `(` right after the function name. For scalar variables, `x (y)` concatenates their values.
- When reading from stdin, `sawk` flushes completed output before reading the next chunk. If a later statement or input file fails, earlier output is preserved.
- `OFMT` sets how `print` formats fractional numbers, and `CONVFMT` sets how numbers turn into strings, including array keys and `%s`. Both default to `%.6g` and accept one bounded floating-point conversion, like `%.2f`.
- `a[i,j]` joins its parts with `SUBSEP` (ASCII 28 by default). Use `(i,j) in a` to check membership. A `for (k in a)` loop reads each key as a string.
- `NR`, `FNR`, `NF`, and `FILENAME` are read-only in this subset, including through `-v` and assignments between input files.
- Functions that call `exit` must be called in statement position. The tool rejects `next` inside a function and supports read-only `getline` on the current input.
- Limits reads to specified input files and stdin. Shell commands, output redirection and custom record separators are unsupported.
