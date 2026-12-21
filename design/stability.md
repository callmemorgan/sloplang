# M.Stable review notes

We checked 50 reports from the review of [M4](https://github.com/callmemorgan/sloplang/commit/3a8408df7c841afd76e4c819bd4d39aa58d567fb) against [M5](https://github.com/callmemorgan/sloplang/commit/fe4674fe151893a4c9fb5e78640c44d8f0d96ffe). The numbers let reviewers trace each decision. Several reports described possible future mistakes or old bootstrap code. This page separates those from changes you can see today.

## Programs and libraries

| Reports | What changed | How to check |
| --- | --- | --- |
| 1, 17, 18, 19, 30 | Repeated searches can avoid copying or validating the whole input each time. Long, repetitive byte searches have a linear fallback. Error messages keep NUL bytes and text after byte 255 when the runtime can allocate the full line. | [Byte search and regex tests](../bootstrap/test_search_runtime.py) compare offsets, captures, work and error output. See the limits below. |
| 2, 50 | Ignore patterns you supply accept empty alternatives and multiple flat groups in a component, as in `build{,-cache}` and `*.{a,b}.{in,out}`. `MaxDepth` caps at 65,534. | [Ignore rules](../bootstrap/test_tree_rules.py) cover escapes, bracket classes and 24 groups in one component. [Tree options](../tools/test_tree_library.py) cover the largest depth. |
| 3, 5, 49 | Command capture keeps ignored cancellation signals and collects child status even when the parent started with automatic reaping. A 70-command batch runs in groups of 32, 32 and 6, returning reports in order. | [Signal and batch tests](../bootstrap/test_capture_signals.py) cover cancellation, timeouts, an outside reaper and errors while waiting. |
| 4 | We kept support for changing the child's directory. The [musl 1.1.24 release notes](https://www.openwall.com/lists/musl/2019/10/13/5) list the spawn extension, and the [1.2.4 source](https://musl.libc.org/releases/musl-1.2.4.tar.gz) includes the requested function. | A static Zig/musl build ran `/bin/pwd` in the selected directory. [The fallback test](../bootstrap/test_command_dirs.py) verifies a launch error when the operation is unavailable. |
| 6, 21 | Output printed before the fold survives a worker failure. Storing an empty string beyond the end of a string table skips allocation. Command batches still preserve trailing empty arguments. | [Runtime tests](../bootstrap/test_effects.py) check both worker types and an empty write at `usize_max()`. |
| 31, 35, 36, 37 | Recursive calls reserve space based on observed stack use. A cursor read no longer needs a 64 KiB stack buffer. `stdin_chunk` waits on a temporarily empty pipe. `read_prefix` returns empty if a path contains a NUL byte. | [Stream boundary tests](../bootstrap/test_stream_runtime.py) exercise large repeated frames on a 2 MiB stack and a delayed writer. [Cursor](../bootstrap/test_stream.py) and [buffer](../bootstrap/test_file_input.py) callers can still handle `EAGAIN`. |
| 48 | A UTF-8 mark keeps valid UTF-8 text intact even when a single-byte encoding was requested. If the bytes after the mark are invalid UTF-8, Slop still uses the requested single-byte fallback. | [Decoder tests](../tools/test_encoding.py) and [grep tests](../tools/test_sgrep.py) check files, mappings and pipes. |

## Compiler and editing

| Reports | Decision | How to check |
| --- | --- | --- |
| 8, 39, 43, 45 | Make, native Focus and Python skip hidden compiler sources. Help lists the project and proof options. An ambiguous edit shows the revision to use. An import on an empty file reports the missing editable function. | [Native Focus](../tools/test_native_focus.py) and [Focus options](../tools/test_focus_options.py) check the source list and replay the printed revision. |
| 9, 42 | We reproduced the proposed edits and found the existing safeguards working. A match can bring an imported union into view even without a type annotation. An entry without `main` fails before a case preview can append a call. | [Focus options](../tools/test_focus_options.py) covers both cases. |
| 40, 41, 44 | Focus checks how many site overrides it parsed, guards against two edits to the same parent and keeps JSON separators out of text output. | [Case previews](../tools/test_focus_case.py) exercise duplicate sites, nested edits and stale revisions. |
| 10, 13, 14, 46 | These were internal consistency risks. The compiler distinguishes unresolved jumps from misplaced jumps, guards unnamed projections, blocks vector stores into table rows and uses a shared starting point for declaration lookup. | [Checker tests](../bootstrap/test_checker_stable.py) and [compiler state tests](../bootstrap/test_host.py) cover the relevant rules. |
| 11, 12, 16, 47 | Error messages tell a read-only parameter apart from a writable one, name the right traversal predicate and say when `main` is missing. A callback's argument span excludes the closing parenthesis. | [Diagnostics](../bootstrap/test_diagnostics.py) compare terminal output with JSON. |
| 20, 38 | Interrupted writes no longer block a later cache writer with the same process ID. The compiler records why reuse stopped and recognizes malformed cache records. | [Cache tests](../bootstrap/test_disk_cache.py) compare every generated result with a clean process. |
| 25 | The live compiler could skip a level of nesting while inferring a constructor. Inferred and explicit types now share the same 64-level limit. | [Generic tests](../bootstrap/test_generics.py) check both sides of the cutoff with the same nested type. |

## Independent bootstrap

The [seed tools](../bootstrap/test_seed_tools.py) now accept literal control bytes allowed by the grammar, honor `CC`, find bare `SLOPC` names on `PATH` and report parser and unsupported-expression errors directly. The tokenizer and parser helper has a distinct name, the bridge module no longer re-exports the live source helper and the grammar comment names the bridge. These cover reports 7, 22, 27–29 and 32–34.

We left the [pinned bridge](../bootstrap/bridge/) and [historical C files](../bootstrap/legacy/) unchanged. The bridge only needs one concrete use of a generic union (15). The live session reader already distinguishes I/O failures from EOF (23), and the old index writer predates the process effect (24). The Slop adapter now explains why numeric facts are read separately (26). Reports 16 and 25 led to changes in the live compiler.

## Remaining limits

A first oversized stack frame can still exceed the available stack. A terminated worker can lose its own unfinished output. If an outside handler reaps a process first, the runtime avoids signaling a possibly reused process ID. Its descendants can survive. Read the [runtime guide](../bootstrap/README.md) before relying on these behaviors.

POSIX regex support depends on the host. When `REG_STARTEND` is available, a normal build can search directly in the original slice. Sanitizer wrappers that need a terminated string get a [private copy](../bootstrap/README.md) of a window or the remaining input. Use `-DSLOP_REGEXEC_COPY` for other wrappers with that requirement. Without `REG_STARTEND`, a NUL byte in the searched suffix still raises an error, and word assertions at the starting offset cannot see the byte before it. The [WASI check](../tools/test_wasm.py) exercises a NUL before the offset and one in the search itself. PCRE2 performance and behavior on malformed UTF-8 can depend on the installed version.

Flat brace choices do not support nested brace expansion. The compiler cache requires a trusted private directory. A killed writer may leave a disposable temporary file behind.
