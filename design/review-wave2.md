# Second review of M.Stable

This page tracks all 98 reports against [M.Stable](https://github.com/callmemorgan/sloplang/commit/6723a3101a8424137a2fffeb94b4bf1222f642fc). The numbering starts over after the [first review](stability.md). We addressed 21 important findings, 56 smaller ones and 7 gaps that could affect future changes. Another 13 reports needed no change. We couldn’t reproduce the one remaining report about Z3, so we made its load order explicit as a precaution.

## Programs and libraries

| Reports | What changed | Checks |
| --- | --- | --- |
| 1, 5 | The long-needle test now counts comparisons in the manual loop. A mismatch at the final candidate stops the search before the two-way fallback. Disabling the fallback breaks the work limit in the test. | [Byte searches](../bootstrap/test_search_runtime.py) |
| 6, 12 | Unicode patterns with lookahead, conditionals or `\K` use the PCRE2 interpreter. We couldn’t reproduce the reported disagreement on this machine, so the test also checks which engine runs. Some POSIX regex wrappers need a terminated copy. With `REG_STARTEND` in a single-byte locale, patterns with a known length bound can use growing windows. When the runtime can’t establish that bound, repeated searches can still cause quadratic copying. | [Regex tests](../bootstrap/test_search_runtime.py) and [runtime limits](../bootstrap/README.md) |
| 4, 7, 8 | Capture keeps custom `SIGCHLD` notifications while pausing automatic reaping so Slop can collect the exit status itself. Slop gets the signal count from the list. The cancellation test cleans up the worker's separate process group even after an assertion fails. | [Signals](../bootstrap/test_capture_signals.py) and [runner](../tools/test_runner.py) |
| 9, 92 | When publishing an entry, the compiler and proof caches can remove their own unlocked private temporary files that are at least a day old. Older `.slop-` names stay untouched because durable writes share them. | [Compiler cache](../bootstrap/test_disk_cache.py) and [proof cache](../lab/test_proof_cache.py) |
| 11, 34, 55 | `std.tree` keeps the 65,534 cap for `MaxDepth`. Leave it unset for unlimited depth. `sgrep` and `sfd` reject larger explicit limits. Oversized numeric options now produce usage errors in the search and disk tools. | [Tree options](../tools/test_tree_library.py) and [app flags](../apps/README.md) |

## Command-line tools

We checked the reported cases against jq 1.8.2, ripgrep 16.0.0, GNU Awk 5.4.2 and fd 10.5.2 where applicable. Each Slop tool implements a [documented subset](../apps/README.md).

| Reports | What changed | Checks |
| --- | --- | --- |
| 13, 14, 16, 19 | `sjq` accepts options after a filter or `-f FILE` until `--`. Each `reduce` accumulator has its own 64 MiB limit. Assignment binds more tightly than `//`. Multiplying objects merges nested objects recursively. | [JSON tests](../tools/test_sjq.py) |
| 20, 21, 22, 23 | Reversing `null` returns `[]`. In `from_entries`, a missing, null or false key falls through in the order `key`, `Key`, `name`, `Name`. An explicit `value` of null or false survives. Neither `sjq` nor `jq` accepts `k` and `v` as aliases. Reductions keep number formatting consistent. A lone low surrogate becomes U+FFFD. A lone high surrogate still fails. | [JSON tests](../tools/test_sjq.py) |
| 24, 25, 26 | Single-valued object members accept pipes. `test` accepts `n`, `p` and `l`. Optional path steps in updates skip values they don’t apply to and still report errors from later steps. | [Filter tests](../tools/test_sjq.py) |
| 27, 57 | `sgrep` and `sfd` share a bounded expander for nested and repeated brace groups. Ignore files keep their separate flat-group rules. | [Globs](../apps/common/glob.slop) and [ignore tests](../bootstrap/test_tree_rules.py) |
| 29, 30, 32, 35 | Without PCRE2, grep handles escaped punctuation, optional escaped literals and POSIX classes. It rejects class escapes it cannot express safely. A shorter match at the same position can satisfy `-w`. | [Forced POSIX build](../tools/test_sgrep_dialect.py) |
| 31, 33, 38 | File folds keep a partial total along with one failing path and its error number. Parallel grep reports one failure per affected root. The path can vary when several files fail. Pattern file errors name the tool. Explicit `-A` and `-B` override `-C` in either order. | [Grep tests](../tools/test_sgrep.py) and [last_file_walk](../std/fs.slop) |
| 39, 44, 47, 51 | `sawk` preserves completed output on failure and flushes before reading the next stdin chunk. Truncated scripts get one syntax error. Runtime errors omit the stale parse offset. | [AWK pipe and error tests](../tools/test_sawk.py) |
| 40, 41, 42, 43, 53 | The AWK parser respects line breaks, continuations, spacing before a call and slashes inside bracket expressions. Missing fields compare consistently after a record edit. | [AWK parser tests](../tools/test_sawk.py) |
| 46, 48, 49, 50 | `sawk` handles literal percent signs, `SUBSEP` and string keys in `for (k in a)`. `OFMT` and `CONVFMT` accept one bounded floating-point conversion. Read-only record variables reject `-v` assignments. The compact `-vname=value` form still works. | [AWK formatting tests](../tools/test_sawk.py) |
| 54, 61, 65, 66 | `sfd` protects dash-prefixed paths with `./`, validates `-C` even without explicit roots and checks `--and` patterns for path separators. Like fd, smart case considers literals across all patterns. Inline flags still apply locally. | [Finder tests](../tools/test_sfd.py) |
| 62, 63 | Tracked searches follow symlinks to Git metadata and require a regular index file. When neither index layout fits, the diagnostic uses the longest validated prefix or explains both errors on a tie. | [Index reader](../apps/finder/index.slop) and [tests](../tools/test_sfd.py) |
| 56, 58, 59, 68 | `sdu` sorts siblings by the requested key and escapes backslashes in terminal labels. It reports unreadable directories across roots. Unresolved child links in a multi-root `-L` report still count silently. A failed root leaves the other results intact and returns status 2. | [Disk reports](../tools/test_sdu.py) |
| 60 | Saved scans honor `-E`, `-x` and `-l` using recorded metadata. Live-only options and extra paths now fail. Re-exporting a saved scan rejects filters that would change the report. | [Archive tests](../tools/test_sdu.py) |

## Builds, Focus and proofs

| Reports | What changed | Checks |
| --- | --- | --- |
| 2, 3, 10, 69, 74, 87, 89 | Source lists skip hidden files. Benchmark builds split `CC` into arguments. Python tools resolve bare `SLOPC` names on `PATH` before changing directories. Use `./slopc` for a local binary. An empty environment setting selects the Python default. App tests honor the chosen compiler and allow more time for a build. | [Source selection](../bootstrap/test_seed_tools.py) and [app builds](../tools/app_test.py) |
| 70, 71, 78 | Each push to `main` has its own CI group. A direct example target can bootstrap. `make run` uses `ROOT` only when passed on the command line. `FILE` already defaulted to `examples/hello.slop`. | [Workflow](../.github/workflows/ci.yml) and [cold builds](../bootstrap/test_c_bootstrap.py) |
| 73, 75, 77 | Test usage errors go to stderr, help goes to stdout and repeated path options fail. The help now shows `slop outline < FILE`. The launcher lets programs handle Ctrl-C. Shells that cannot reset background signals without GNU `env` may need the `SIGTERM` fallback. | [Launcher](../tools/test_cli.py) and [runner](../tools/test_runner.py) |
| 72, 79 | Python Focus limits compiler calls to 60 seconds by default. Set `SLOP_COMPILER_TIMEOUT` to change it. Native and Python Focus distinguish shared record layouts from cycles when shortening context. | [Timeouts](../tools/test_focus.py) and [record layouts](../tools/test_focus_compact.py) |
| 86, 90, 91 | Proof checks supply the compiler path on systems without `/proc/self/exe`. The cache asks Z3 for its version before looking for its loaded image. It checks a fresh mapping if device numbers differ. Metadata changes can still force a fresh proof. | [Proof cache tests](../lab/test_proof_cache.py) |
| 81, 82, 95, 97, 98 | The bounds checker reports unexpected tree shapes in JSON and rejects unreviewed node-table writes. A zero `pure` mask combines with other disjoint bits. The source checks reject duplicate runtime definitions and require the complete reviewed `sl_token_end` line. | [Bounds](../lab/test_prove_bounds.py), [scan](../lab/test_prove_scan.py) and [tokenizer](../lab/test_prove_tokenizer.py) |
| 84, 85, 88, 96 | Scalar syntax errors identify the file or replacement body. The spelling experiment skips strings, comments and longer names. Focus retains the first native error line and can print successful proofs on ASCII terminals. | [Scalar lab](lab.md) and [Focus proofs](../lab/test_focus_proof.py) |
| 93, 94 | The solver reports why reachability was unknown. Vector and formatting proofs run both as scripts and as modules. | [Range](../lab/test_prove_range.py), [vectors](../lab/test_prove_vector.py) and [formatting](../lab/test_prove_format.py) |

## Reports that needed no change

- **15, 17, 18.** jq also reports the left-hand error in `//`, rejects non-string trim inputs and uses `&apos;` in `@html`.
- **28, 36, 37.** ripgrep matched the reported behavior for empty brace alternatives in type filters, byte positions for empty matches and single-letter long options.
- **45, 52.** GNU Awk agreed on `substr` and the last record after `getline`, including odd and even input lengths.
- **64, 67.** fd also rejects explicit paths with `--strip-cwd-prefix=auto` or `=never`. By default, no match returns 0. Different usage errors can return 1 or 2.
- **76.** The program saw the original `TMPDIR` after compilation under Bash, Dash and BusyBox ash.
- **80, 83.** Replay rebuilds missing callee bodies from the current program. The cache stores no body shapes. The compiler rejects chained comparisons in executable code and accepts them in contracts.

## Recheck the changes

With the [development dependencies](../docs/development.md#development-setup) installed, run these commands from the repository root.

```sh
make verify-seed check check-apps test
make check-focus check-cache check-proofs check-map
make prove-scan prove-tokenizer prove-decimal prove-bounds prove-successor
make prove-range prove-vector prove-integers prove-format
```
