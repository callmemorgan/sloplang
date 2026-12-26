# Slop command-line tools

Each command-line tool is an ordinary Slop program. Run `./slop TOOL --help` for its options. The [Blood benchmarks](../benchmarks/blood/README.md) cover selected workflows for the original five tools.

## Build and run

These tools run on Linux and [macOS on Apple Silicon](../GUIDE.md#apple-silicon). The initial build needs GNU Make, a C11 `cc`, standard shell tools and either `sha256sum` or `shasum`. The native build works without Python. Run the checks and build the apps from the repository root.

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

The [reader](csv/records.slop) marks delimiters, quotes and line ends in blocks of up to 64 bytes. Inside a quoted field it can jump straight to the next quote. [One function](csv/window.slop) then works out which marks end a field. Its contract matches a reader that checks one byte at a time, and `make verified-data` proves it for every input. Tests cover the rest of the reader, including quoted fields that span two reads. The proof covers only that function and its helpers. `make apps` doesn't run proofs. If you build scsv with `./slop build`, pass `--partial` or `--no-verify`.

The reader keeps an unfinished record across reads. If quotes are malformed or field counts differ, scsv prints the record number and exits with status 2. Earlier rows may already be on stdout. Memory use depends on the largest record. Frequency tables also hold distinct values, and joins keep an index of the right input.

## diff

[`sdiff`](sdiff.slop) compares two files and prints a unified patch. Pass `-` to read one input from stdin. It exits with 0 when the files match, 1 when they differ and 2 on error. Both comparisons below return 1.

```sh
printf 'red\nblue\n' > build/before
printf 'red\ngreen\n' > build/after
./slop diff -U1 build/before build/after
./slop diff --json build/before build/after
```

Use `-U N` to set the context size and pass `-L NAME` twice to label the old and new files. A tab ends the file name in a label, and any date or revision after it is printed as is. Use `-q` for a brief report, `-s` to report identical files or `--stat` to count added and removed lines. In patch mode, a NUL byte triggers a binary file notice unless you pass `-a`.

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
- `--checked` doesn't prove contracts. It skips them, including contracts in imported modules, and checks types, ownership, and effects instead. The JSON report includes `"verification":"disabled"`. Use `./slop check` to prove a program. A changed contract in either compared file counts as a changed declaration, and as a public interface change if the function is public. Changes to contracts in imported modules are not reported.

Each file uses its own directory for project imports. A revision piped through `-` uses the other file's path. Use `--root DIR` or `--std-root DIR` to override the roots for both revisions. Slop analysis uses the compiler next to `sdiff` or the path in `SLOPC`. Each compiler run has a 60-second deadline and a 1 MiB limit per output stream.

## parallel and xargs

[`sparallel`](sparallel.slop) starts a job for each input line or each item after `:::`. By default, up to four jobs run at once, and the runner prints each job's output together when it finishes. Use `-j N` to set the worker count and `-k` to print results in input order.

Try counting the records in two CSV files at once. The first count should be 2 and the second should be 1. Diff stays silent when the counts match.

```sh
printf 'id,name\n1,Ada\n2,Lin\n' > build/east.csv
printf 'id,name\n3,"Kai, Lee"\n' > 'build/west side.csv'
./slop parallel -kj2 ./slop csv count '{}' ::: build/east.csv 'build/west side.csv' > build/counts
printf '2\n1\n' > build/expected
./slop diff build/expected build/counts
```

For a stream of filenames, pass `-0` to keep spaces and newlines inside each name. The [same runner](parallel/dispatch.slop) accepts `./slop xargs` or `build/sparallel --xargs`. In this mode, `-P` sets the worker count and `-n` limits the items per command.

```sh
printf '%s\0' build/east.csv 'build/west side.csv' |
  ./slop xargs -0 -P2 -k -n1 ./slop csv count
printf 'alpha\nbeta\n' | ./slop parallel --pipe -k tr a-z A-Z
./slop parallel --dry-run printf '%s\n' '{#} {}' ::: 'two words' 'a;b'
```

### Choose how to pass the input

- Use an executable path or a command on `PATH`. Put runner options before the command. The runner passes literal arguments and never evaluates a shell command string. Only run commands you trust. The children have the same access to files as the caller.
- With `parallel`, `{}` stands for the item and `{#}` for the job number, starting at 1. Use `-I STRING` to choose a different item marker. If a template argument contains the marker, the runner repeats that argument for each item in the group. Without an item marker, it appends the items. Empty input runs no jobs. A blank item still gets a job. Pass `-r` to `parallel` to skip empty or whitespace-only items, as GNU parallel does. With `--pipe`, `-r` drops blank records. `parallel` supports one `:::` list, and stdin can pass `:::` as an item.
- Other GNU parallel markers, such as `{.}`, `{/}`, `{%}`, `{1.}`, `{= =}`, an argument starting with `{1}`, and `::::`, stop the run with an error before any job starts. A numbered marker later in an argument, such as `out/{1}.txt`, is passed as plain text. If you need to pass a marker as plain text, use `xargs -I{}` with the items on stdin.
- `xargs` uses one worker by default and runs `/bin/echo` if you leave out the command. It packs as many items as it can into each command, stopping at 4,096 arguments or 131,072 bytes, whichever comes first. The command itself and any fixed arguments count toward both limits. Use `-n 256` to restore the old grouping. `-I` and `--pipe` still default to one item per job.
- In `xargs` mode, spaces, tabs and newlines separate words. Quotes and backslashes protect characters. Use `-I STRING` to replace a marker with a literal line. Without the marker, the command runs once per line and ignores the text. Blank lines don't start a job unless you also pass `-d` or `-0`. Empty input runs the command once unless you pass `-r`, `-I` or `--pipe`.
- `-0` and `-d CHAR` read literal items with a single-byte delimiter. In both modes, `--pipe` sends whole records to the child's stdin, including the original delimiters. It defaults to one record per job. Without `--pipe`, a child reads `/dev/null`.
- `-n N` groups up to N items. A command can have up to 4,096 arguments and 131,072 bytes, including the program name and each terminating NUL. Use `-s N` for a smaller byte limit. Oversized template expansions fail. A pipe job accepts up to 1 MiB of input.

### Inspect results and stop on failure

`--dry-run` prints JSON argument lists without starting children. Use `-t` to trace the same lists on stderr during a run. `--json` writes one JSON object per job with its ID, arguments, status, code, elapsed milliseconds and both output streams. An argument or stream with invalid UTF-8 appears as an object with a `hex` field. With `--json --dry-run`, each preview includes how many bytes would go to stdin.

The [process pool](../bootstrap/README.md#refill-a-process-pool) supports 1 to 32 workers. Both `-j` and `-P` accept 0 for 32. Each job can write up to 1 MiB on each stream. With `-k`, the runner keeps at most twice the worker count in running jobs and results waiting to print. It pauses submission if the next result is slow.

Use `--timeout 500` for a 500 ms deadline per job, or `--timeout 2s` for two seconds. By default, there is no deadline. `--halt` stops new submissions after a failure and lets active jobs finish. `--halt=now` cancels active jobs too. A cancelled or timed-out job may already have changed a file. The runner never retries jobs.

If a job exits by itself, processes it left in the background keep running. The runner doesn't wait for them, and their exit statuses don't count. It also stops reading the job's output at that point, so a background process that prints something later gets `SIGPIPE` and may stop. Redirect its output to a file or `/dev/null`. A timeout, too much output, `--halt=now` or a signal to the runner stops a running job along with everything in its process group. `Ctrl-C` doesn't reach processes left behind by a job that already finished.

`parallel` returns 0 on success, 1 if any job fails and 2 for runner or input errors. In `xargs` mode, ordinary child failures return 123. A child exit of 255 stops new submissions and returns 124. A signal, timeout or capture failure returns 125. Launch failures return 126, or 127 if the executable is missing.

## grep

[Search](sgrep.slop) files or standard input with case options, globs, context lines and capture replacement.

```sh
./slop grep -n 'fn ' examples/reply.slop
printf 'item-12\n' | ./slop grep -o '[0-9]+'
```

- `-C` sets both context lengths. You can override either side with `-A` or `-B` in any order, including zero. Passing `--passthru` clears those settings.
- `-g` and `--iglob` support nested and repeated brace groups, and rule order still matters. Without PCRE2, `-w` can pick a shorter match at the same starting point, so `-w -o '[0-9]+\.?'` matches `12` in `12.x`.
- Uses PCRE2 (`libpcre2-8.so.0` on Linux or `libpcre2-8.0.dylib` on macOS) for Unicode, `-P` and richer matching. Without it, the fallback uses POSIX regexes and may reject unsupported expressions.
- Supports `-z` for compressed inputs through zlib (gzip) and libzstd (Zstandard), with a default decoded limit of 256 MiB per input.
- If a parallel search hits a read error, `grep` keeps the matches it found, reports one failing path per affected root, and exits with status 2. An ignore file that can't be read counts as a read error in every mode, including `--files`, `--stats` and `-q`. So does one `grep` can't reach, such as when you can list its folder but not enter it. A `.git` folder that's closed to you isn't an error, since nobody can tell whether it has any rules. With `-q`, a match still exits with status 0 unless you also pass `--stats` or `--json`. Passing `--no-messages` hides that search diagnostic. A missing `-f` pattern file still reports an option error.
- Some generated files, such as `/proc/self/pagemap`, report no size and are practically endless. `grep` stops reading a file without a reported size at 64 MiB and reports `File too large`.
- Searching a folder skips the file that receives the output, so `./slop grep foo . >> log.txt` doesn't find its own earlier results. Name the file to search it. Another hard link to it, or a link followed with `-L`, is still searched.
- Pass `--no-mmap` when searching files that may change.
- `--json` prints events and `--stats` reports search totals. You can style matches and filter with ignore files and file types. With `--color=always`, `--hyperlink-format default` links each path to its absolute `file://` address. Editor formats such as `vscode` aren't supported.
- `--line-buffered` can print matching lines right away on an open stdin pipe. `-m`, `-q`, `-l` and `--files-without-match` stop reading as soon as the answer is known. Complex searches such as context lines, JSON reports and multiline queries still read the whole input first, and so does `-m` when combined with `-o`, `-c`, `--column`, `-r` or `--heading`.
- Exits with status 2 if you don't name a path and the filters leave no files to search. It prints a message unless you pass `--no-messages`.
- A `-g` glob with a slash starts from the working directory, even when you search an absolute path. A glob that matches everything, such as `-g '*'`, also includes hidden and ignored directories like `.git`. Any other glob that matches a hidden or ignored directory won't open it unless you add `--hidden` or `--no-ignore`.
- `\p{Han}` and other script names match only that script. Use `\p{scx=Han}` to include shared punctuation, or `-P` for PCRE2's default behavior.
- With `--null-data`, `$` and `-x` match only at the very end of a record, even if that record ends with a newline. Add `-U` to match at each line inside a record. A pattern that can cross a NUL byte, such as `A.B`, can then match across records. `-P` keeps PCRE2's own rule.
- In a Unicode search, `-w` needs a complete character on each side of a match unless the match reaches the start or end of the record. A malformed byte right next to the match blocks that word boundary. `--no-unicode` checks bytes, and `-P` keeps PCRE2's own rules.
- `-S` ignores case only if the pattern has a literal character and none of its literals is uppercase. Class names such as `\p{Lu}` don't count. With `-P`, any uppercase letter that isn't right after a backslash counts.
- With `-L`, a link that leads nowhere is reported unless `-g`, `-t` or `-T` excludes it. With `-U`, `-m` finishes the last selected line and shows every match that ends on it.
- `--json`, `--stats`, `--sortr` and `--max-depth` search a folder one file at a time. When the files aren't cached, `grep` reads the rest of the folder ahead in parallel. It can't do that with `-j1`, `--ignore-file` or a glob such as `-g 'src/*.slop'`, so those searches can be slower.
- Slop understands UTF-16 marks along with explicit UTF-8, UTF-16 and Windows-1252 encodings. When a UTF-8 mark comes before valid UTF-8 text, a Latin-1 or Windows-1252 request keeps that text intact. Unicode and regular expression support is incomplete.
- For filename-only searches, [`probe_files`](../bootstrap/README.md#streams-files-and-workers) can stop after a complete matching record. A partial final record cannot establish a match. UTF-16 input and complex cases keep the full-read path.

## fd

[Find files](sfd.slop) with pattern, size, time, symlink and depth filters.

```sh
./slop fd -e slop '' examples
```

- If a relative result would start with `-`, `fd` keeps a leading `./` even with `--strip-cwd-prefix` enabled. This also applies to paths inside a directory like `-folder` and to `--tracked` results.
- `--tracked` reads Git index versions 2–4 with SHA-1 or SHA-256 layouts and works in linked worktrees. It follows symlinks to `.git` and the index, and the index must resolve to a regular file. With `--show-errors`, it also reports files that a size, time or type filter couldn't inspect. Those filters leave out deleted files without a message.
- Smart case checks both the main pattern and every `--and` pattern for literal uppercase ASCII letters. Regex escapes like `\S`, capture names, flags, and `(?x)` comments don't count. A letter written as `\x41` still counts. A capital outside ASCII doesn't count, so with PCRE2 both `É` and `^É` also find `é` unless you add `-s`. An inline flag like `(?i)` still applies to its own pattern.
- Escapes like `\w`, `\t`, and `\x41` also work inside brackets. Lazy repeats, classes like `\p{L}` and inline flags like `(?x)` need PCRE2, except for `(?i)` at the start. Lookaround, backreferences, nested classes, and class operators like `&&` give an error.
- `-g` and `-E` accept patterns like `*.{c,h}.{in,out}`. Both `fd` and `grep` reject overly large brace expansions before walking the directory.
- `fd` can discard impossible basename globs before checking file size metadata. In a regex, a dot, `\D` or a negated set like `[^a]` matches a whole character. Ignoring the case of a letter outside ASCII, or using one in a set like `[é日]`, needs PCRE2. Without it, `fd` matches the bytes of that letter. Unicode behavior still differs on some patterns. For example, `\d` usually finds only ASCII digits.
- Enforces a 256 MiB limit each for the raw index and expanded names. It checks index length but does not authenticate the checksum.
- Does not support split or sparse indexes.
- Clamps pre-1970 timestamps to zero and evaluates relative time cutoffs in seconds.
- `-t x` selects files with any execute bit set, even if you can't run them.
- Does not read Git's global excludes file or the global `fd` ignore file.
- Does not run external commands or provide an `ls` alias.

## du

[Inspect disk usage](sdu.slop) in read-only mode with support for sparse files, hard links and exclusions. You can read JSON and ncdu v1 archives from files or stdin, and export them to stdout.

```sh
./slop du -b -s examples
./slop du -o - examples | ./slop du -f - -b -s
```

- If a root fails, `du` keeps scanning the other roots and exits with status 2. A JSON report records the error in that root's place, and only successful roots count toward the combined total. A root fails when it can't be measured at all, such as a missing path. A directory that can be measured but not opened keeps its own row and size, and `du` exits with status 1.
- The last of `-h`, `--si`, `-b`, `-k` and `-m` controls how sizes are printed. `-b` always counts file lengths instead of disk blocks.
- Use `-f` to read a saved scan without opening the paths it lists. `-E`, `-x`, and `-l` work from the saved names, device IDs, and hard-link metadata. Re-exporting with `-o -` keeps the saved tree intact and rejects those three flags. Path operands, `-j`, `-L`, and `--exclude-caches` need a live scan.
- `-E` compares bytes, as `fd` does, so `?` or a set like `[!a]` matches only one byte of a letter such as `é`. Use `*` there instead.
- With `-L`, `du` lists each directory once, under its first name in path order, even when links give it more than one name. `-E`, `--exclude-caches`, and `-l` still follow every path, so the work can double with each directory that links to the others. In our test of 18 packages where each linked to all earlier ones, any of those options took over 3 seconds and 250 MB. `-L` alone took about 10 ms.
- With `--exclude-caches`, a cache whose `CACHEDIR.TAG` can't be read stays in the total. `du` names the file and exits with status 1.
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

- Supports comments and nonrecursive `def` functions with filter and value parameters.
- The left side of an assignment can use fields, indexes, `.[]`, `select` and a final slice, but not a comma, `//` or `if`. The right side can give at most one value. Inside a `reduce` step, an object member or an operand, `.[]` and `select` can't appear directly on the left of an assignment, so use `map` there.
- The second command prints `false`, `true` and `false`. `isempty(filter)` stops after the first result, even when that value is `false` or `null`. Errors before any result still matter.
- You can put options after the filter or `-f FILE`. Add `--` before any filename or positional argument that starts with a dash.
- Use `*` to merge objects recursively. When both objects share a key, the right value wins unless both values are objects. Assignment binds more tightly than `//`, so write `.a = (.b // 1)` to assign the fallback.
- A single-valued object member can use a pipe, as in `{n: .items | length}`. In an update like `.items[]?.count += 1`, `?` skips values you can't iterate over. Errors in later steps still stop the filter.
- In `test`, `n` ignores empty matches, and `p` lets a dot match a newline just like `m`. The `l` flag picks the longest match in jq, so it makes no difference to this yes-or-no check.
- With PCRE2, named character classes follow jq 1.8.2 with Oniguruma 6.9.10 (Unicode 16). The `i` flag and inline settings like `(?-i:...)` apply inside brackets, so `test("^[[:upper:]]$"; "i")` matches both `"ss"` and `"ß"`. Outside brackets, `\p{Lu}`, `\p{Ll}` and `\p{Lt}` still check the original case even when `i` is set. Literal text, other Unicode properties and other versions of the regex libraries can still give different results. Large patterns can also hit PCRE2's size limit or Slop's 1 MiB limit on the expanded pattern.
- When a pattern can match in many ways, both engines can hit their matching limits. For example, with `i`, `^[[:alpha:]]{200}$` can group 220 copies of `s` into single letters or pairs. In that case jq 1.8.2 exits with status 5, while Slop reports a regex runtime error and exits with status 2.
- Without PCRE2, `test` exits with status 5 for patterns that the system engine would get wrong, and the first line of the error says why. These include the `x` flag, lookaround, possessive repeats such as `a++`, and repeated groups that contain `^`, `$` or `\b`. For text that isn't ASCII, they also include `\w`, `\b`, back references and some uses of the `i` flag.
- A filter that is too long or nested too deeply exits with status 3 before reading any input. The limits are about 108 `.[]` stages or 54 nested `map` calls.
- A lone low surrogate escape turns into U+FFFD. A high surrogate still needs a matching low surrogate.
- Each `reduce` accumulator can hold up to 64 MiB of JSON. This limit applies separately to the initial value and to the result of each step.
- A `reduce` that adds a new key or appends to an array at every step gets slower as the result grows, because each step copies it. For many distinct keys, `group_by` or `from_entries` is faster. With three or more large variables from different documents, the smallest one is copied for each row that binds another variable.
- Handles ordinary JSON and raw `-R` input on stdin in batches. `--unbuffered` flushes each result as it finishes.
- Operators can take multiple values on the left, as in `[.[] * 10]`, but only one on the right. Both sides of `//` take one value.
- `as` binds everything on its left. In `.a, .b as $x | $x + 1`, both values go into `$x`, while jq binds only `.b`. Use parentheses to get the same result in both.
- `tonumber` ignores spaces, tabs and line breaks around the number, as jq did before 1.8.
- Overflowing results become ±1.7976931348623157e+308 and `nan` becomes `null` right away, so later steps see those ordinary values. Comparisons use exact decimal digits.
- Memory use depends on the largest incomplete document or line, and slurp mode can hold the whole input in memory. Count-only filters like `length` or `map(.id) | length` only need the current document and cap an incomplete one at 64 MiB. When a comma joins counts that could fail, as in `length, (map(.id) | length)`, slurp mode reads the whole input first so it can print earlier results.
- Stops on the first filter error after printing any results that came before it.

## awk

[Process structured text](sawk.slop) with rules, keyed counts, regular expressions, substitution, branches and loops. Numeric fields use binary64.

```sh
printf 'east,3\nwest,7\n' | ./slop awk -F, '{total += $2} END {print total}'
printf 'east,3\nwest,7\n' | ./slop awk -F, 'function report(x) { if (x > 5) print x } { total += $2 } END { report(total) }'
```

With a one-byte separator like `-F,`, short programs [find columns](awk/columns.slop) by comparing 64 bytes at once. That covers single rules that sum a column, count matching lines, or print one or two columns. Other programs can search one separator at a time. When fields are separated by spaces or tabs, `sawk` can also find field boundaries in 64-byte blocks. For one-byte separators, `make verified-data` proves that the column search finds the same fields as a search from one separator to the next, for every input. Tests cover the rest of `sawk`.

- Both commands print `10`. Functions support statements, loops, returns, and updates to global variables. They also handle scalar and array parameters, forward calls, and recursion up to 4,096 nested calls.
- Keep a pattern and its opening `{` on the same line, or end the line with a backslash to continue it. A pattern on its own prints each matching record. In `report(total)`, put `(` right after the function name. For scalar variables, `x (y)` concatenates their values.
- When reading from stdin, `sawk` flushes completed output before reading the next chunk. If a later statement or input file fails, earlier output is preserved.
- `OFMT` sets how `print` formats fractional numbers, and `CONVFMT` sets how numbers turn into strings, including array keys and `%s`. Both default to `%.6g` and accept one bounded floating-point conversion, like `%.2f`.
- `a[i,j]` joins its parts with `SUBSEP` (ASCII 28 by default). Use `(i,j) in a` to check membership. A `for (k in a)` loop reads each key as a string.
- `NR`, `FNR`, `NF`, and `FILENAME` are read-only in this subset, including through `-v` and assignments between input files.
- A function can use `exit` even when called inside an expression. `sawk` rejects `next` inside a function and supports read-only `getline` on the current input.
- Limits reads to specified input files and stdin. Shell commands, output redirection, `ARGV`, `ARGC`, `ENVIRON`, `RS` and GNU awk extensions such as `IGNORECASE`, `FPAT`, `FIELDWIDTHS` and `BEGINFILE` aren't supported.
