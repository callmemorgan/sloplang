# Building the Slop compiler

[First build](#self-hosting) · [What runs in Slop](#what-runs-in-slop) · [Modules](#local-modules) · [Runtime checks](#runtime-checks) · [Storage](#storage-and-borrowing) · [WebAssembly](#webassembly) · [Edit sessions](#compiler-edit-sessions) · [Disk cache](#persistent-native-cache)

To write a program, start with the [language guide](../GUIDE.md). This page covers compiler builds, runtime behavior and the boundaries between Slop, C and the optional Python development tools.

## Self-hosting

The [compiler](../compiler/) runs the same passes for normal programs and for itself. Use `--compiler` for trusted compiler sources. It selects the compiler entry points and their private interface to the runtime. Ordinary programs start at `main`.

Run `make check` from the repository root on Linux or macOS to build the compiler, run the [example suite](../examples/tests.tsv) with the [native test runner](../tools/testing.md) and check the outline command and Focus. You need GNU Make, a C11 `cc`, standard shell tools and either `sha256sum` or `shasum`. The build works without Python, Git or downloads.

A fresh build checks [the generated C snapshot](snapshot/slopc.c), all runtime headers including [the generated core library](core.h), and [the compiler driver](compile_driver.c) against a [SHA-256 manifest](snapshot/manifest.sha256). It compiles the checked source into `build/seed`. A current compiler can rebuild directly. The build first tries a small fixed program that uses the new syntax. If the compiler rejects it, a control program in older syntax must compile before the checked seed takes over. This test is independent of byte offsets and exact diagnostic wording. Errors in the live Slop source fail the build and leave the installed compiler in place.

The native rebuild has three steps.

1. The installed compiler or the seed builds a candidate from `compiler/*.slop`. This lets the C generator itself change.
2. The candidate emits `build/stage2.c`. Once compiled, that version emits `build/stage3.c` from the same input.
3. The build compares those C files byte for byte, compiles the third stage and installs it as `build/slopc`. It also reports whether the native binaries match. Binary identity can depend on the toolchain.

Use `make selfhost` for the native rebuild alone or `make bootstrap` to start explicitly from the checked seed. See [snapshot verification and regeneration](snapshot/README.md) for `make verify-seed` and the independent route from `f9d9ee0`.

The [cold build tests](test_c_bootstrap.py) exercise a minimal checkout with Python and Git off the search path. The [compiler tests](test_compiler.py) also cover changes to the tokenizer and C generator, invalid input, runtime signatures, older compiler upgrades and a damaged seed. Python and Lark remain optional development tools. Their [historical v4 bridge](bridge/README.md) and the [frozen Python comparison](../benchmarks/python/slopc.py) independently build an intermediate compiler with the earlier syntax. That Slop compiler can then read the full current source.

### Testing on Apple Silicon

Start with the [Mac build instructions](../GUIDE.md#apple-silicon). For a quick check using the tools Apple ships, run `make bootstrap verify-seed check check-apps CFLAGS=-O1 APPFLAGS=-O0`. The command confirms that the compiler reproduces the seed, runs the examples and exercises all eight command-line tools.

The [`macos-15` CI workflow](../.github/workflows/macos.yml) runs this check on Apple Silicon weekly, on `v*` release tags, and on manual dispatch. It then tests fragmented worker messages, out-of-order replies, symlink targets, and bounded regex searches.

For the Python suites, install [the test dependencies](../lab/requirements.txt) and [Zig](../lab/wasm-requirements.txt) in `.venv`. Some tests also use Node, Go, Rust, GNU Patch, GNU Findutils, PCRE2 and Zstandard. Put the GNU versions of `patch` and `find` first on `PATH`. Use a private `TMPDIR` on a case-sensitive volume for fixtures whose names differ only in case. APFS rejects filenames with invalid UTF-8, even on a case-sensitive volume.

The native Mac run covered all six `tests-*` and twelve `verified-*` groups, plus `make check-ts`. Some checks use Linux features such as procfs, mount namespaces and `perf_event_open`. Others need fixed-address heap snapshots or enforced address-space limits. The Go translator's process metadata and timestamp tests also need Linux procfs and GNU `touch`. The [TypeScript parser](../apps/sts.slop) does not need the Go translator.

All eight tools also cross-linked for Linux x86-64 with glibc 2.17. That check covers compilation and linking. Before glibc 2.25, [temporary files](staging.h) get their random names from `/dev/urandom`. Apple and BSD systems use `arc4random_buf`. The optional shared heap needs a `memfd_create` wrapper, available in glibc 2.27 and later.

### Testing on 64-bit RISC-V

Use the same commands as on other Linux systems. `make bootstrap verify-seed check check-apps` passes on a SpacemiT K3 board with Ubuntu 26.10, GCC 15.3 and Python 3.14. The optimized compiler takes a while to build there because GCC needs over a minute and a half for each stage at `-O2`. Use `CFLAGS=-O1` for a faster build.

Neither GCC nor Clang accepts `-march=native` for RISC-V, so the default app builds leave it out. The C compiler then targets whatever processor it assumes by default. On Ubuntu 25.10 and later, that is the RVA23 profile, which includes vectors. If your compiler assumes less and your processor has vectors, use them with `make apps APPFLAGS='-O3 -march=rv64gcv'`.

The tests for [checked commands](../lab/test_native_proof.py) and [libraries](../lab/test_library.py) also run on the board. Most tests of the [RISC-V proofs](../lab/test_riscv64_proof.py) work on any computer because the checker only reads the file. To run all of them on another Linux machine, install `qemu-user`, `gcc-riscv64-linux-gnu` and [Zig](../docs/development.md#development-setup).

CI has no RISC-V computer. It compiles the [vector code](marks.h) with Zig and runs it under QEMU, which can imitate registers of any size. It also builds RISC-V libraries with Zig and GCC, checks their machine code, and compares the checker's instructions with QEMU.

The [byte searches](byte_search.h) and [`count_byte`](system.h) ask the processor how many bytes it can handle on each pass, so the same code works with vector registers of 128 to 1,024 bits without a scalar tail. [`mark_byte` and `mark_any`](marks.h) load only the remaining bytes at the end instead of copying a short tail. [Their test](test_search_runtime.py) compares every vector search and count against a byte-by-byte loop under QEMU at 128 to 1,024 bits, placing each slice right against memory pages that stop the program if anything reads past either end.

A portable 64-bit RISC-V build includes both versions of each loop. [`rvv.h`](rvv.h) checks with Linux once: first via `riscv_hwprobe` to see whether the hardware has vectors, then via `prctl` to see whether this process is allowed to use them (since Linux can turn vectors off per process). Any `riscv_hwprobe` error falls back to scalar code. Vector instructions stay isolated in their own out-of-line functions, so the rest of the binary runs safely on any RV64GC processor. GCC 13, Clang 18, and older compilers emit only the scalar loops, and checked commands and libraries contain neither vector instructions nor the probe. The tests run a single baseline binary under QEMU both with and without vectors, and plant a bug in each vector loop to prove that only vector-enabled runs reach it.

### Testing on Windows

Use 64-bit Windows with PowerShell 7.4 or later and Python 3.12 or later. Install [Zig and Z3](../GUIDE.md#windows) in `.venv`, then build Slop with `./tools/windows.ps1`. The script verifies the seed against its manifest and confirms that two generations of the compiler emit identical C. Pass `-Optimize 2` for the slower release build.

To run the full Windows test suite as well, use `./tools/test_windows.ps1 -Libraries FOLDER -Bundle LIBRARY.wasm`. `FOLDER` needs PCRE2 and zlib DLLs, which [MSYS2](https://www.msys2.org) provides in `C:\msys64\ucrt64\bin`. `LIBRARY.wasm` is the certified byte-search library built by the [Windows workflow](../.github/workflows/windows.yml) on Ubuntu. That workflow runs the script on Windows Server 2025 every week, on `v*` release tags, and on manual dispatch.

#### Commands

Slop starts each command directly—never through `cmd.exe`—and passes its arguments literally. It adds `.exe` only to an extensionless name without a dot, looks up bare commands on `PATH` (never in the working directory), and refuses `.bat` and `.cmd` files.

A command and everything it starts run inside one [job object](win32_process.h). Everything in the job stops on a timeout, on cancellation, or when the parent exits. If a command in a process pool exits normally, child processes it started may keep running, just like on Linux and macOS. Exit codes above 255 become 255, and common crash codes are reported as signals.

#### Files

Paths can use `/` or `\`, and must either be relative or start with a drive letter; network shares (`\\server\share`) and device paths are refused. Slop never opens or creates a file through a junction or symbolic link, including through any ancestor folder. A directory walk lists links and follows them only when asked (for example, with `sfd -L`).

Only your account and Windows itself get access to files that a Slop program stages and to `slopc.exe`'s private cache (as with any file, an administrator can still take ownership). Multiple compiler runs can share that cache safely; if another program holds a cache record open, the build still finishes normally, though it may skip saving its own record.

#### Search libraries

Ordinary patterns need no extra libraries. `sgrep -P` and patterns on non-ASCII text need PCRE2, and `sgrep -z` needs zlib or Zstandard. Put the DLL next to `sgrep.exe`; outside the program's own folder, Slop checks only `System32`—never the working directory or `PATH`.

#### Not available on Windows

These features fail cleanly with an error rather than weakening guarantees:

- [Workers](#streams-files-and-workers), [supervised workers](#supervised-slop-workers), [copies of a program](#copies-of-a-program), and the [heap they share](#build-one-result-together)
- [Durable file replacement](#durable-file-replacement) and reading the target of a [link](#inspect-files-and-links)
- Saved compiler states (`SLOP_SAVED_STATE`) and the [cache shared by Python tools](../design/shared-cache.md)
- Verification of Windows PE/COFF machine code in executables and DLLs (source proofs and WebAssembly proofs work)

### Earlier build results

Eight earlier compiler versions from `d2a9950` through `a5b7ab2` upgraded without Python on the test machine. They produced the same final compiler C and core header as the clean build. Three additional Linux targets regenerated both outputs and passed twelve examples, `outline` and all five app smoke tests. We used Zig for static musl builds, ran 32-bit x86 directly and used QEMU for ARM64 and 64-bit RISC-V.

In the earlier `cac732a` campaign, across eleven runs spanning several checkpoints, Slop rebuilt without Python and matched the clean build's final C output and native binary on the test machine. ARM64 and 64-bit RISC-V smoke tests used static musl cross-builds with Zig under QEMU user-mode emulation. On both targets, Slop regenerated its own C identically, the nine examples and outline passed, and a smoke test for each of the five CLI apps passed. Speed measurements apply only to native Linux x86-64.

## Measuring the compiler core

Run `make compiler-share` after `make check`. The [Slop counter](../tools/compiler_share.slop) compares the dependencies that `cc -MM` reports for the live compiler and an empty program. It counts nonblank physical lines, skipping whole-line `//` comments. Both generated C files go to the preprocessor through stdin, so neither contributes source lines. The target checks the 95% threshold before rounding.

| Compiler | Slop | Compiler-specific handwritten C | Slop share |
| --- | ---: | ---: | ---: |
| [`35d22dd`](https://github.com/callmemorgan/sloplang/commit/35d22dde10db28ebc61fc0d0b460c46524613e31) | 3,334 | 1,364 | 71.0% |
| [`5ceb5c2`](https://github.com/callmemorgan/sloplang/commit/5ceb5c27846392772ae8441de8e1a416bf1d908e) | 4,694 | 155 | 96.8% |
| [`a5b7ab2`](https://github.com/callmemorgan/sloplang/commit/a5b7ab2d397eb6dfd39bdf402ac180b00188bddf) | 5,509 | 155 | 97.3% |
| [`10ca631`](https://github.com/callmemorgan/sloplang/commit/10ca6311f9a7b249204a98690086dc2895c81cf2) | 5,598 | 155 | 97.3% |
| [Native Focus (`08c2c91`)](https://github.com/callmemorgan/sloplang/commit/08c2c911437ac7259ee0b9b93616a5ce0f799fbd) | 7,078 | 155 | 97.9% |
| [Persistent native cache (`8ceb1b3`)](https://github.com/callmemorgan/sloplang/commit/8ceb1b3a6a3290f3d2e86f6b56446ba296a01693) | 7,724 | 298 | 96.3% |

At `8ceb1b3`, the Linux build used 3,984 lines of shared handwritten runtime headers. The generated `core.h` accounted for 178 more lines. Both appear separately. The count includes entire shared headers, even helpers the compiler never calls. Headers used only by ordinary programs also stay outside the compiler count. Tests, development tools, the generated snapshot and the [archived C implementation](legacy/) sit outside the core. A [cold build](test_c_bootstrap.py) works with the archive absent. The [measurement test](test_host.py) checks the dependency lists and counts independently.

## What runs in Slop

Slop now runs its own [token cursor](../compiler/host_parser.slop), [builds syntax trees](../compiler/host_tree.slop), [manages locals and declarations](../compiler/host_symbols.slop), [copies generic instances](../compiler/host_instances.slop), [resolves module paths](../compiler/host_load.slop), [formats diagnostics](../compiler/host_diagnostic.slop) and [decides which function bodies to reuse](../compiler/host_recheck.slop).

The [tree](../compiler/host_tree.slop) converts the parser's 75 event names to [`NodeKind`](../compiler/node_kinds.slop). Expression checking and emission use exhaustive matches. [`Type`](../compiler/types.slop) distinguishes integer widths, ordinary declarations, concrete generic instances and access modes. `NodeFact` keeps numeric annotations, expression types and constructor roles separate. Stable keys still identify module-qualified names and specializations.

Each request owns typed tables in [`CompilerState`](../compiler/host_state.slop). Syntax nodes carry a `Span` with a file ID and two source byte offsets. `ChildOffset` indexes the shared list of children and `ChildIndex` selects one child of a node. `OutputOffset` refers to bytes in the emitted C. The `locals:Vec[Binding]` table grows with scopes. Separate `WordMap` indexes track function, type and signature names. Only a writable compiler or parser context can update a vector table. The [compiler](../compiler/state.slop) generates cleanup code from the field declarations. Read-only contexts allow direct queries on the output buffer and name indexes without exposing writable handles. Those permissions stay private to the compiler. Ordinary records use [field loans and ownership](#storage-and-borrowing).

The [prelude](../compiler/compile.slop) registers each ordinary built-in signature with its effects, worker restrictions and target support. The [effects pass](../compiler/effects.slop) reads the registered mask. Unknown names start with every effect. At [`10ca631`](https://github.com/callmemorgan/sloplang/commit/10ca6311f9a7b249204a98690086dc2895c81cf2), checks of all 145 ordinary built-ins matched the prior compiler on signatures, generated C, effect diagnostics and WASI availability. The [private library bindings](../compiler/host_library.slop) use internal names that Slop source cannot spell. They still go through the same type, effect and target checks as the other native operations.

Run `./slop focus find_local` to see the signature, binding type and fields used by that function. To compare two trusted builds of the same language and emitter, run `python3 -m benchmarks.host_parity --reference /path/to/reference/slopc --compiler build/slopc`. The [comparison](../benchmarks/host_parity.py) checks ordinary C output, trees, diagnostics and edit sessions, allowing the compiler's own generated C to change.

The first successful request in a session becomes its read-only baseline. Invalid edits discard their temporary state and leave the baseline untouched. Handwritten C supplies [the entry point and request recovery](compile_driver.c), [file and byte operations and floating-point conversion](host.h), and [disk cache storage](cache.h). You still need the shared C runtime and a C11 compiler.

## Building the standard library

[`std/core.slop`](../std/core.slop) implements `is_ascii`, `ascii_eq`, `compare_bytes`, `rfind_byte`, `parse_num`, `number_text` and `join_bytes`. The compiler uses an [isolated prelude](../compiler/host_core.slop) for this module so a call cannot silently fall back to a previous implementation. It checks the module and emits a private header using the ordinary C emitter. The two byte builders use an internal `ByteVec` and take a snapshot before releasing it. Their internal implementations declare `alloc` and `state`. Calls through the public prelude expose `alloc` and leave the caller's state unchanged.

```sh
build/slopc --core < std/core.slop | cmp - bootstrap/core.h
./slop focus parse_num --file std/core.slop
```

`make verify-seed` checks both generated files. See [snapshot regeneration](snapshot/README.md) before updating them. [`std/tree.slop`](../std/tree.slop) is a regular importable module. It gives `grep`, `fd` and `du` typed traversal options and file kinds. [`std.ignore`](../std/ignore.slop) lets `grep` and `fd` opt into [ignore rules](path_ignore.h), including the behavior of nested Git repositories. The [walker](path_tree.h) passes the filter to child jobs. POSIX operations, allocation, regex engines and parallel traversal still use C.

## Standard input

Only an explicit `fn main(in src:[u8])` opts into reading stdin **automatically**. Both that form and `fn main()` can return `Unit` or `usize`. The [input driver](program_input.h) reads raw bytes, including NUL, through EOF up to a default limit of 16 MiB inclusive. The input buffer stays alive throughout the call to `main`. A read error or oversized input exits with status 2 before `main` starts.

Change the limit at compile time with a flag such as `-DSLOP_STDIN_LIMIT=4096`. For example, run `make run VERIFY=0 FILE=examples/wc.slop CPPFLAGS=-DSLOP_STDIN_LIMIT=4096 < examples/reply.slop`. The limit applies to automatic input. The compiler still reads its source independently.

`make run` defaults to [the verified greeting](../examples/contracts/hello.slop) through the launcher. For the older native path with custom C flags, use `make run VERIFY=0` on the command line. This defaults to `examples/hello.slop`. Pass the import root directly in the command, for example `make run VERIFY=0 FILE=examples/hello.slop ROOT=.`, since an exported `ROOT` has no effect on the import path.

- `print_bytes(Bytes)->Unit` writes bytes without a trailing newline.
- `utf8_error(Bytes)->usize` returns the first invalid byte offset or the input length when valid.
- `report_error(Bytes,usize)->Unit` prints the message and byte offset to stderr. The caller decides whether to exit.

`make build/slop-outline` builds [the outline command](../tools/outline.slop) with the [unmodified tokenizer](../compiler/tokenizer.slop). Both are ordinary Slop source. The launcher `./slop outline` runs the installed executable. Use `make outline` to rebuild and run with new compiler flags.

## Streams, files and workers

To read [a stream](stream.h), use `open_input(path)`, `input_chunk(cursor,65536)`, `input_error(cursor)`, `input_close(cursor)` and `input_reopen(cursor,path)`. Passing `"-"` borrows stdin. Reads return empty after EOF or an error, so check `input_error`. Copies of `Input` share a single cursor. Leaving the `scratch` block that owns a cursor closes its files automatically.

Native programs can switch between `stdin_chunk`, `input_chunk` on a borrowed stdin cursor, `read_into` and whole-input reads without losing data. `stdin_chunk` fills the requested size up to 65,536 bytes unless it hits EOF first. `input_chunk` can return a short read while the writer is still open. Once one reader sees EOF, other standard-input readers return empty so terminal users do not have to press Ctrl-D twice. Whole-input reads stay buffered.

On a nonblocking pipe, `stdin_chunk` waits when no data is ready. For callers that handle `EAGAIN` themselves, `input_chunk` still reports it through `input_error` and `read_into` returns it without changing the destination buffer. A best-effort `read_prefix` returns empty if a path contains a NUL byte.

On 32-bit Linux with GCC or Clang, the runtime asks for 64-bit file offsets and time values by default. That lets it inspect files dated after 2038 before clamping timestamps to the target `usize` range. Large-file handling still depends on target size limits. During a directory walk on a 32-bit target, `tree_size` returns `usize_max()` when a file's size does not fit. Reading that file is still an error.

[std.io](../std/io.slop) wraps file errors in `Result`. `read` returns an error for a file that doesn't fit in memory. It also stops at 64 MiB if a regular file reports no size, because some generated files are practically endless. Keep regular files unchanged while a mapping from `mapped` is in use. Reading in chunks alone does not guarantee bounded memory. Release temporary allocations as you go.

`stdout_is_tty()` tests whether the output goes to a terminal, and `flush_stdout()` makes buffered output available. Use `input_chunk` for a pipe when you need short reads before EOF, since `stdin_chunk` can wait for the full request.

`env_value("NAME")` needs `env` and `alloc`. It returns raw bytes, or an empty value if the name is missing, empty or invalid. Never print private settings.

[`mark_byte` and `mark_any`](marks.h) compare 64 bytes at once with AVX2, SSE2, NEON or RISC-V vectors, depending on what the C compiler can use. Other builds work on eight bytes at a time with ordinary 64-bit arithmetic. A [test](test_marks.py) compares each version the computer can run against a loop over single bytes, plus the RISC-V version if QEMU is installed. It covers all pairs of byte values and every offset in texts of up to 199 bytes. Slop's proofs trust this code.

[`std.regex.pattern`](../std/regex.slop), [`std.pcre.perl_pattern` and `std.pcre.byte_pattern`](../std/pcre.slop) return `Result[Pattern,Bytes]`. The last two need native PCRE2. [`std.encoding`](../std/encoding.slop) decodes UTF-8, UTF-16 and Windows-1252, with Latin-1 names selecting Windows-1252. For those single-byte encodings, if input starts with a UTF-8 mark followed by valid UTF-8, Slop keeps the text after the mark. If the remaining bytes are invalid UTF-8, Slop uses Windows-1252. The `none` mode keeps the original bytes, including any mark.

For POSIX regular expressions, the [runtime](byte_search.h) uses `REG_STARTEND` where available to search a bounded slice. Without it, a NUL byte in the searched suffix raises a runtime error. A NUL before the starting offset is allowed. On that fallback path, a word boundary at the starting offset cannot see the character before it.

glibc's POSIX engine recurses, so a short pattern such as `(a?){30000}` could use up the stack. The runtime refuses a pattern with more than about 4,000 groups and repeats in a row, 40,000 alternatives in one group or 1,000 nested groups. Counted repeats count once per copy. `regex_compile` then stops the program, while `regex_error` and `std.regex.pattern` report `regular expression too complex`.

Back references have limits as well. A repeat cannot contain two references to groups that can match nothing, as in `()(\1\1)*`, because glibc would recurse forever. A pattern with a reference inside `*`, `+` or `{n,}` can search at most 1 MiB at a time, or half of that if its group can match nothing. Text over 8,192 or 4,096 bytes is searched in a thread with a larger stack. In WebAssembly, those are the limits. Longer text stops the program with an error. To search longer text, use [`std.pcre`](../std/pcre.slop). None of these limits covers memory or time. A pattern of 75 word boundaries in a row takes glibc more than 8 GB.

When glibc runs out of memory during a POSIX search, it can report no match. Slop checks for `ENOMEM` and stops with `regex match failed` if it cannot confirm the result. This check cannot catch every failure inside glibc. For example, glibc can also report no match without setting an error when a pattern like `^a*b` reads more than about 1 GiB from one starting point. Use `std.pcre` for text that long.

Some sanitizer wrappers require a NUL-terminated string. With `REG_STARTEND` in a single-byte locale, Slop can copy a small window and grow it as needed for patterns with a known maximum match length. When a pattern has no safe bound, like `.*`, Slop copies the rest of the input, and finding every match that way can cause quadratic copying. Pass `-DSLOP_REGEXEC_COPY` for other wrappers that require a terminated string.

PCRE2 versions can behave differently on malformed UTF-8. For Unicode patterns that might look past the match, including lookahead, conditionals, and `\K`, the runtime uses the interpreter. Because this check is conservative, even a quoted spelling can turn off JIT. The interpreter checks the UTF-8 it receives on every call, so the runtime searches a short prefix of a long subject first and only expands it when the search reaches the end. A lookahead that reads far ahead can still make finding every match quadratic.

If a PCRE2 search reaches its step limit, the runtime falls back to `pcre2_dfa_match`, which doesn't backtrack. The search still fails with `regex match failed` if the pattern has a backreference, an atomic group, a possessive repeat, `\K`, `\G`, `\X`, `\E`, `(?x)`, a comment or a verb, or if the text isn't valid UTF-8. It also fails if the match that takes too many steps starts at the search offset, or if a long line would take more than a few seconds.

When a subject ends with malformed UTF-8, PCRE2 can miss an empty match after those bytes. The runtime checks that position too so `$` still matches there, except when the pattern contains `\G`.

[File folds](../compiler/parallel.slop) can share immutable context and call a named visitor. `scan_tree_if` uses pure predicates on file name and kind. `walk_files` can filter files before reading, cap file size and insert separators between nonempty groups. When links are followed, it passes a link that leads nowhere to the predicate as a file. Rejecting it skips the failure. `scan_tree_if` always returns a link like that as an error entry. A link back to a parent folder is always reported. The explicit root path is never filtered.

When `sum_files`, `probe_files`, or `walk_files` returns `usize_max()`, call [`last_file_walk()`](../std/fs.slop) from `std.fs` before the next file fold or tree scan. Its `total` field holds the sum from successful visits, and `path` and `code` identify one failing path and its system error number. If more than one file fails, the reported path can vary from run to run. After a tree scan, `path` and `code` identify an ignore file that couldn't be reached or read. The tree has an entry for that file only if the scan includes hidden names. A missing ignore file, or a `.git` folder closed to the user, isn't a failure. A file fold or tree scan without such a failure clears the error.

A file worker has its own temporary storage. It can write output, unpack data and build local `Vec[T]` and `ByteVec` values. Shared collection mutation, arbitrary I/O, environment access and nested workers stay unavailable. The caller flushes earlier output before starting workers. File visits have no input order. A fatal trap ends the process and can discard buffered output from file workers, even from visits that already finished.

[`probe_files(root,flags,jobs,ctx,enough,visit)`](../bootstrap/test_probe_files.py) works like `sum_files`. For files larger than 64 KiB, it first calls the pure predicate `enough(ctx,prefix,size)` with immutable context, the opening 65,536 bytes and the file size at open. If the predicate returns true, the visitor receives only that prefix. Otherwise, reading continues on the same file descriptor before calling the visitor. Smaller files pass their full contents straight to the visitor.

[`sum_chunks(data,10,0,level,locate)`](../examples/log_offsets.slop) returns a checked `usize` sum across consecutive chunks of `data`. Each chunk ends at the first separator at or beyond 256 KiB, including that byte, or at the end of the data. Empty input returns zero without calling the visitor. The named visitor `fn locate(level block:Bytes,base:usize)->usize` receives the immutable shared context, a whole-record chunk and its absolute starting byte offset. Output from callbacks is printed in input order.

If a check fails in a `sum_chunks` visitor, the runtime keeps the output from earlier chunks and the bytes that visitor printed up to the failure. If two checks fail, the earlier chunk in input order gets to report the error. A sum overflow happens after the visitor returns, so its output is kept too. The runtime writes the diagnostic to standard error before flushing standard output. The two streams can reach you in either order.

A full pipe can hold up a successful write for as long as a plain loop would wait. The first failing check starts a two-second alarm for the whole process. Within that time, a failed visitor waits up to one second for its turn. If an earlier visitor or writer still holds it up, the earliest known failure reports the error and leaves its own bytes out of the stream. The alarm ends the process with status 2 even if a write is still blocked. In that case you may receive only a prefix of the output.

[Verified chunk folds](../design/verification.md#parallel-chunk-proofs) check shared context, partial sums and ordered copies. Run `make prove-chunks` to check the arithmetic and publication model on both word sizes.

[`try_sum_chunks`](supervised_chunks.h) uses a separate process for each worker, even with one job. It sends offsets into the inherited input and requires a pure visitor. Empty input returns `Ok(0)` immediately. A failed launch returns `Err(0)`. The supervisor accepts a sum only after [confirming each result in order](../design/verification.md#supervised-chunk-results). On failure it stops the team and returns the first unconfirmed byte offset. The runtime makes no automatic retries.

Using [`sum_chunks`](chunks.h) requires `alloc` and `parallel` plus the visitor's effects, with the same visitor restrictions as `sum_files`. A job count of zero chooses up to eight workers. One stays serial. The worker count is capped at 32. Large records or output groups can still need significant memory. [`grep`](../apps/grep/search.slop) uses `sum_chunks` for independent records in large mapped files and falls back for queries that need context across records.

### Copies of a program

[`run_copies(n,replies,ends,ctx,work)`](copies.h) splits work that needs a large amount of shared data, such as the syntax trees of a whole project. It starts `n` copies of the running program and calls `work(ctx,i)` in copy `i`. The operating system shares memory between the copies until one of them writes to it, so starting a copy is cheap and nothing has to be sent to it. Each copy returns `Bytes`.

The caller waits for all the copies. Then it either gets every reply or none:

- `true` means that every copy finished. Their replies are appended to `replies` in order, and `ends` gains one position per copy. Each position counts from the start of `replies`, including bytes that were there before the call. An empty reply repeats the previous position.
- `false` means that something failed. `replies` and `ends` are unchanged and any remaining copies are stopped. The caller can do the work itself to find out why.

Asking for zero copies returns `true` and more than 256 returns `false`. If memory runs out while the finished replies are being appended, the program stops.

A copy can use its own memory, read whole regular files by name, look at file metadata and read the clock and the environment. Those results can change between runs. A copy ends at once if it tries to print, read standard input, write files, open pipes or devices, read a file in parts with `open_input`, start another program or launch workers. The call then returns `false`. A failed check does the same and prints nothing. The runtime checks each operation when it happens, including calls through stored functions.

On Linux, a copy can call `run_copies` too. Its copies start with everything it has changed so far, send their replies only to it and end when it ends. If one fails, the caller gets `false` and can go on. On other systems, asking for one or more copies inside a copy returns `false`. While the [heap is shared](#build-one-result-together), any nested call ends the calling copy, even if it asks for zero copies.

The program stops if it calls `run_copies` while its own workers are active. The proof tools have no rule for it yet, so verified builds reject it. [The tests](test_copies.py) cover these cases.

#### Build one result together

By default, a copy can only send back bytes. If the copies build something large, such as a project's syntax trees, they can put it straight into the caller's [`WordHeap`](#storage-and-borrowing) instead. This needs 64-bit Linux and a program built with both `-DSLOP_HEAP_WORDS=N` and `-DSLOP_NUMBERED_KEYS`.

`heap_share(h,m,at)` shares the heap from word `at` on, along with the map `m`, with the copies that the next `run_copies` starts. `at` must be a multiple of 262,144, and the program must not have used any words from there on. The map must last until the program ends and have fewer than 1,572,864 keys. It returns `false` if the map breaks either rule, if no words are left or if this system can't share memory. When that happens, nothing changes. Only the program itself can share its heap, so a copy that calls `heap_share` ends at once.

While the heap is shared, the caller and the copies use these operations:

- `heap_part(h,n)` takes `n` words that nobody else has and returns the index of the first. The words start at zero, and every copy can read and write them.
- `map_number(m,key)` returns the number of a key, starting at 1. A new key gets the next number, and all copies see the same one. The map can hold up to 3,145,728 keys. `map_key(m,i)` works too, for numbers `map_number` has returned. The map's other operations stop the program until the copies are done.
- `heap_add(h,i,n)` adds to a word in one step and returns what it was before. `heap_swap(h,i,old,new)` changes a word only if it still equals `old` and says whether it did.
- `heap_wait(h,i,old)` returns the value of a word as soon as it's no longer `old`, or after about a tenth of a second.

Use the last three to read a word that another copy may change at the same time. A loop that waits with `heap_get` might never see the change. If one copy writes some words and then changes another one with `heap_add` or `heap_swap`, any copy that sees that change with one of these operations also sees the words written before it.

Words before `at` work as usual, so what a copy writes there stays in the copy. That includes anything there that points to shared words. If several copies start with the same list of free blocks, for example, they all take the same block.

If `run_copies` returns `true`, the caller has everything the copies wrote and all the new keys. `heap_part(h,0)` returns the end of the part they used. If it returns `false`, the words from `at` on are zero again and the map has only its earlier keys. Don't use a new key's number or its text after that. Either way, the memory belongs only to the caller again, so later copies start with their own view of it. A program can share its heap many times. [The tests](test_sharing.py) stop copies at different points and compare the numbers that eight copies give to the same keys.

### Running other programs

The [process library](../std/process.slop) runs an explicit executable path with literal arguments. `capture_for` collects output and status for one command. `run_batch` runs commands in groups of up to 32 and returns reports in submission order. Each deadline starts when its command launches. A zero timeout disables the deadline. Commands start even if the program's own stdin, stdout, or stderr is closed. Each command still gets its own input and two output pipes. A command with empty input reads `/dev/null`. Some tools, such as `rg`, then search the current directory instead of their input, so pass them `-` if the input can be empty. Both functions need the `process` effect and are unavailable in file workers and WebAssembly programs.

The [test runner](../tools/testing.md) uses these operations to distinguish a failed test, a timeout and a launch error. For a [per-command working directory](../tools/testing.md#choose-a-working-directory), the runtime on Linux and macOS uses a child-only spawn action and gives the child its own `PWD`, leaving the parent unchanged. Only run trusted commands. The runner provides no sandbox.

If a signal such as `SIGINT`, `SIGTERM`, `SIGHUP` or `SIGQUIT` would end the program while a command is running, Slop stops the command first and then ends with the same signal. This also applies to `SIGALRM`, `SIGUSR1`, `SIGUSR2`, `SIGXCPU` and `SIGXFSZ`. After a pool has started its first command, these signals take effect at the next pool call until you close the pool. Slop keeps any inherited settings that ignore these signals. If C code around Slop has its own handler for `SIGQUIT`, `SIGALRM`, `SIGUSR1`, `SIGUSR2`, `SIGXCPU` or `SIGXFSZ`, that handler stays in place. During capture, it temporarily turns off automatic reaping so it can collect the exit status, and custom `SIGCHLD` handlers still receive notifications. Let Slop reap the commands it starts. If it detects that another handler has already reaped a child, it reports `CaptureError(ECHILD)` and skips signaling a process ID that may have been reused. When that happens, descendant processes can outlive the command.

The directory operation needs `posix_spawn_file_actions_addchdir_np`. When targeting glibc before 2.29 or building with `-DSLOP_HAVE_SPAWN_CHDIR=0`, a request to set the directory returns `LaunchError(ENOTSUP)`. Commands that inherit the caller's directory still run.

### Refill a process pool

The [dispatch example](../examples/dispatch.slop) uses [`std.process`](../std/process.slop) to keep up to two commands running. One dispatcher owns the pool and makes all calls. A program can have only one open pool at a time. Close it before using `capture` or `run_batch`.

- `open_pool(limit)` accepts 1 through 32 workers. `submit(pool,id,argv,input,ms)` starts a command with literal arguments and a private copy of stdin. Use an explicit executable path. Zero disables the timeout.
- If you already store arguments in a `Strings` table, call `submit_args(pool,id,args,count,input,ms)`. Put the executable path in slot 0. The pool copies the first `count` slots before returning, so you can reuse them right away. Any unset slot counts as an empty argument.
- Pick a unique ID for each outstanding job. A full pool or duplicate ID returns an error immediately. An accepted job holds its slot until you collect its reply. Even a failed launch produces a `Completed(job)` event with `job.id` and `job.report`.
- `wait_event(pool,0)` waits for a completion or returns `Idle` if there are no jobs. Pass a positive byte count to watch stdin at the same time. That call can also return `InputData(bytes)` with up to 64 KiB or `EndOfInput`. After EOF, pass zero to finish collecting replies. `poll_event(pool)` checks for a completion without waiting or reading stdin.
- `cancel_job(pool,id)` stops one job and leaves its reply available. `close_pool(pool)` stops all remaining jobs, discards pending replies and invalidates every alias of the pool. Leaving the scratch scope that opened a pool also closes it.
- A job ends when its first process exits. If that process exits by itself, with any status or signal, other processes it started keep running. They're stopped with the job on a timeout, an output limit, a stream error, `cancel_job`, a signal to the program, or when the pool closes while the job is running. `capture` and `run_batch` always stop them.
- The pool doesn't wait for processes left behind by a finished job, and it closes the job's output pipes. A process that writes to them later gets `SIGPIPE`, so redirect its stdout and stderr if it needs to finish its work.

Keep calling the event functions to drain pipes and check deadlines. Each reply includes the child's output, with each stream capped at 1 MiB. A timeout or interruption can happen after a command changes a file. The pool never retries a job. See the [process pool tests](test_process_pool.py) for examples of cancellation and cleanup.

### Supervised Slop workers

On Linux and macOS, [`std.workers`](../std/workers.slop) runs a pure Slop callback in each long-lived child process. The dispatcher calls `fork` at startup. This is process isolation for trusted code. Children inherit a copy of the parent's address space and can inherit file descriptors. The API provides no sandbox. One program can have one active team. Close it before using `std.process`, which needs the same signal handlers.

The [native support](workers.h) maps a bounded array of rows for each slot. The dispatcher fills the array directly. The child mapping is read-only. The filter mode adds a separate bitmap the child can write and the dispatcher can only read. A child receives a sequence number and count over a dedicated socket. It sends a scalar answer and a separate acknowledgement. Linux uses sequenced packets. On macOS, the runtime reads and writes each message in full over a Unix stream socket, even when a transfer takes several calls. No snapshot of the array travels through the socket.

The [compiler](../compiler/host_library.slop) reserves these operations for the selected standard library and keeps process management out of parallel file visitors. The opaque team and batch each own a two-word vector with a cleanup function. A unique ticket protects each slot. Sending a batch invalidates that ticket. Counters stop issuing new IDs before they would wrap. Normal scope exit drops an unsent reservation or closes the whole team. Shutdown kills and reaps remaining children and releases the mappings. A cancelled worker stays retired. The team never starts a replacement or retries a pending job.

Use `available`, `pending` and `live` for dispatcher counts. The dispatcher may only notice an exited worker during communication. `storage_bytes` reports the requested input and bitmap storage, excluding mapping alignment and process overhead. The [benchmark](../benchmarks/workers/README.md) measures those costs separately. The [tests](test_workers.py) cover cancellation, partial launch, signals and a lost acknowledgement.

Use [`std.workers`](../std/workers.slop) on Linux or macOS. A `Row` carries a `u32` tag and a `usize` value. In [the report](../examples/workers.slop) they stand for status and duration. Each child can have one batch in flight. One dispatcher handles submissions and replies.

- `start(workers,rows,handler)` returns `Result[Team,usize]`. Choose 1 through 32 processes and a positive row limit per slot. A pure `fn(Job)->Answer !{}` receives `number(job)` and can read `item(job,i)` for `i<size(job)`. Return `Value(n)` or `Failed(n)`. A handler error is still an answer.
- `reserve(team)` returns an owned `Batch` or a reason such as `Full`. Each reservation takes one slot. Use `room(b)` and `push(mut b,Row(503,137),mut ok)`. If the row does not fit, `ok` is false. Dropping an unsent batch returns its slot.
- `send(mut b,mut status)` sets `Sent(id)` and seals the batch on admission. IDs start at zero. `Empty` leaves the ticket available for filling. `Expired` means the ticket is no longer usable. `SequenceFull` means the team ran out of IDs.
- `wait(team)` returns the oldest pending receipt as `Next(r)`, or `Idle` when nothing is pending. `wait_for(team,ms)` can also return `Waiting`. Passing `0` for `ms` waits without a deadline. A timeout leaves the job pending.
- `Confirmed(answer)` means the worker published and acknowledged its answer. `Uncertain(Some(answer))` preserves a publication with a missing acknowledgement. `Uncertain(None)` means no publication reached the dispatcher. The library never resubmits a job.
- For [ordered selection](../examples/worker_filter.slop), call `start_filter(workers,rows,keep)` with a pure `fn(Row)->Bool !{}`. Use `receive(team,ms,mut hits,mut event)` to append confirmed matches to a `Vec[Hit]`. Each hit contains the batch-local `index` and `row`. A confirmed `Value(n)` gives the number of matches. Sum-only handlers need no selection bitmap.
- `cancel(team,id)` stops that worker. Drain its receipt because it might already have replied. Surviving workers can take new work. `stop(mut team)` or dropping the owner reaps all children and discards pending replies. Stopped teams return `Stopped` from waits.

### Versions of a sorted map

Use [`std.history`](../std/history.slop) to keep several versions of a sorted map with `usize` keys and plain values. The [example](../examples/history.slop) branches twice from the same baseline. One `History[T]` owns the pages and directories. Its `opaque` declaration lets only the module see its fields and call its constructor.

- Start with `let mut h=history[Sample]()` and `let mut result=StaleVersion`. Call `publish(mut h,entries,mut result)` to copy a sorted `Vec[Entry[usize,Sample]]`. For new input, `stage(mut b,row)` into a `batch[Sample]()` and use `publish_staged(mut h,mut b,mut result)` to move the pages. A rejected batch keeps its rows. Use `staged(b)` to count them or `discard(mut b)` to start over.
- Match `Saved(v)` to get a version. `OutOfOrder(i)` gives the first duplicate or descending key's zero-based position. `HistoryFull` means the program has used every nonzero version number available at its word width.
- `revise(mut h,v,key,value,mut result)` changes an existing key or reports `MissingKey`. `refilter(mut h,v,keep,mut result)` calls a pure `keep(key,value)` once per entry. Each success creates a new version and leaves `v` intact. Both reject a stale or foreign handle with `StaleVersion`.
- `lookup(h,v,key)`, `entry_at(h,v,index)`, `size(h,v)` and `fold(h,v,seed,step)` return an `Option`. A fold visits keys in order and calls `step(total,key,value)`. Check `active(h,v)` to distinguish a retired version from a missing entry.
- `release(mut h,v)` retires the version, including copies of its handle. Calling it again does nothing. Dropping the history frees everything still live. Use `live_versions(h)` and `live_pages(h)` for counts. See the [memory comparison](../benchmarks/history/README.md) for storage that stays allocated after release.

### Inspect files and links

[std.inspect](../std/inspect.slop) treats every argument as a literal path, including `"-"`. Its three operations use `!{io,fs,alloc,state}`. Use [the example](../examples/inspect_file.slop) to read a file or the target of a link.

| Call | Result | When to use it |
| --- | --- | --- |
| `open_regular(path)` | `Result[Input,InspectError]` | Read a regular file in chunks. Call `input_close` and check `input_error` when you're done. |
| `read_regular(path,limit)` | `Result[Bytes,ReadError]` | Check and keep the same bytes. Reject a larger file without returning a partial result. |
| `read_link(path)` | `Result[Bytes,InspectError]` | Read the final link itself, including a relative, dangling or non-UTF-8 target. |

`InspectError` distinguishes `MissingPath`, `WrongKind` and `InspectFailed`. Each carries a [`FileError`](../std/io.slop) with the path and system error number. A link to a missing file is still a link. For that path, `open_regular` returns `WrongKind` and `read_link` returns the target.

`read_regular` wraps inspection, read and close errors in `ReadFailed`. It reads up to one byte past the requested limit, capped at `usize_max()/2` for the largest representable buffer length. On excess input it returns `TooLarge(path)`. The limit bounds the accepted byte count. Buffer capacity and temporary reads also use memory. Use a scratch scope for each attempt when processing many files.

The [Linux runtime](inspect.h) opens one path component at a time with `O_PATH` and `O_NOFOLLOW`. Each parent must be a directory. It checks the final entry before trying to read data, so a FIFO won't block waiting for a writer. The regular file reader requires a trusted procfs at `/proc/self/fd`. It opens the pinned object there, checks its device and inode and never looks up the original name again. A link uses `readlinkat` on its own descriptor, including when the buffer has to grow.

On macOS 13 and later, `read_link` pins a symlink with `O_SYMLINK` and reads its target using `freadlink`. The regular file reader keeps both the parent directory and the final entry pinned, opens the file with `O_NOFOLLOW`, and verifies that its type, device, and inode still match before reading. Both operations reject symlinks in parent directories.

These operations allow absolute paths and `..`. They provide no directory confinement or guarantee against concurrent changes to file contents. Calling `input_reopen` on a returned cursor starts a new lookup with the ordinary input rules.

[Tests](test_inspect.py) replace files, directory entries and links during lookup. They also check interrupted reads, cleanup failures, a missing procfs and repeated calls with a 32-descriptor limit.

### Create a file without replacing one

Use [std.fs](../std/fs.slop) to write a new file in an existing, trusted local directory on Linux or macOS. The [runtime](file_sink.h) opens the parent once, creates a temporary file with mode `0600` subject to the umask and closes it before publication. Linux uses `renameat2` with `RENAME_NOREPLACE`. macOS uses `renameatx_np` with `RENAME_EXCL`. An existing file, directory or symlink at the destination blocks publication, including one created after the first check. Parent paths can follow symlinks. The API requires filesystem and kernel support for this operation.

| Call | Result | Behavior |
| --- | --- | --- |
| `create_new(path)` | `Result[NewFile,FileError]` | Stage a new output in the destination directory. |
| `write_chunk(file,data)` | `Result[Unit,FileError]` | Handle short writes and retry interrupted writes. Keep the first failure even if the caller tries to write again. |
| `finish_new(file)` | `Result[Unit,CreateError]` | Close the file. Publish only if all writes and the close succeeded. |
| `cancel_new(file)` | `Result[Unit,FileError]` | Close and remove the temporary file. |

`NewFile` is opaque and has a single owner. `write_chunk` borrows it. On every path the owner must call `finish_new` to publish the file or `cancel_new` to discard it, or pass it to another owner. A parameter written `in file:NewFile` borrows the file. A parameter written `file:NewFile` takes responsibility for closing it. Returning the file transfers that responsibility to the caller. After a transfer or close, the old name is no longer usable.

The underlying `FileSink` operations are private to `std.fs`. The runtime still cancels unfinished output when its arena is released. Printed text never ends up in the new file, even if stdout or stderr was closed when the program started. Printing to a closed stream still stops the program.

`NotCreated(e)` means this attempt did not publish the file. `CreationUnknown(e)` means it may be visible, for example after an I/O error during publication or a failed close of the directory afterward. Check the destination before deciding whether to retry. Staging files have names like `.slop-out-0123456789abcdef.tmp`. A crash or failed cleanup can leave one behind. This API does no file or directory sync and makes no power-loss guarantee.

[The copy example](../examples/copy_file.slop) uses `copy_new(source,destination)`. A source of `"-"` borrows stdin. Other sources use the normal input cursor, including its handling of symlinks. The destination is always a path. The Slop loop releases each chunk before the next read. Both handles belong to an outer scratch scope that ends before the call returns.

- `SourceError(e)` covers failure to open, read or close the input.
- `DestinationError(reason)` carries `NotCreated` or `CreationUnknown`.
- `CopyLimit` means the loop used all `usize_max()` reads without reaching EOF. It discards the pending output.

[Tests](test_file_sink.py) force partial writes, failed closes, a lost rename response and a race between eight writers. Use `make prove-copy` to [check the publication and cleanup rules](../design/verification.md#publishing-a-new-file) after a successful open. The [memory measurement](../benchmarks/README.md#copying-binary-files) includes a file larger than the process address-space limit.

### Durable file replacement

To save a small local record on Linux or macOS, add `use std.fs.{replace_durable,ReplaceError}` before the first declaration. [`replace_durable(path,data)`](../std/fs.slop) returns `Result[Unit,ReplaceError]` and requires `io`, `fs` and `alloc`.

| Outcome | What the caller knows |
| --- | --- |
| `Ok` | Slop synced the complete file, renamed it into place and synced the parent directory. |
| `Err(NotReplaced(e))` | This call left the destination unchanged. Check `e.path` and the system error number in `e.code`. |
| `Err(DurabilityUnknown(e))` | The new record may already be visible. Check the saved state before deciding whether to retry. |

Both error cases carry a [`FileError`](../std/io.slop). The [runtime](durable.h) writes a temporary file in the same directory, [replaces the destination atomically](https://man7.org/linux/man-pages/man2/rename.2.html) and [syncs the directory entry](https://man7.org/linux/man-pages/man2/fsync.2.html). An I/O error during the rename, or a failure while syncing or closing the directory, can leave the outcome uncertain. Slop never retries the replacement on its own.

Use an existing, trusted parent directory on a local filesystem that supports these operations. Slop makes no guarantees on arbitrary filesystems. Parent paths can follow symlinks, and the final name rejects any existing symlink, directory or special file. The new file starts with mode `0600` subject to the process umask. Replacing a file discards its old metadata. Concurrent writers can overwrite one another, and an interrupted process can leave a temporary file behind.

[Tests](test_durable.py) interrupt the process on either side of the rename and simulate failed writes and syncs. Surviving a power loss also depends on the filesystem and storage device.

## Storage and borrowing

[`Vec[T]`](../design/card.md#growable-vectors) owns one contiguous allocation. The [Slop checker](../compiler/vectors.slop) keeps the concrete element type, including its module, on every loan and transfer. The [C storage helpers](vector.h) check allocation size, indexing, replacement and popping from an empty vector. Reading a plain element copies its value. Indexing an owned element borrows it. For `Bytes` this copies a pointer and length, leaving the bytes in their original storage.

A [view](../compiler/ownership.slop) is read-only and keeps the owner from changing or moving until its last use. In ordinary programs, `in xs:Vec[T]` borrows for reading and `mut xs:Vec[T]` gives the helper exclusive use. Any later argument must respect earlier loans, including implicit `self`. For methods such as `xs.push(xs[0])` and `xs.set(i,xs[i]+1)`, the C helpers receive a copy of the plain element before they grow or write to the array. A nested write or move of the same storage is still an error.

When a caller lends a vector through `mut xs:Vec[T]` or `mut xs:ByteVec`, the checker prevents other arguments from accessing the same vector. A [helper without a loop](../compiler/places.slop) can update the caller's pointer, length and capacity directly. A helper with a `for` or `while` loop still copies that small descriptor on entry and writes it back on exit. This can keep the length and capacity in registers. Neither approach copies the elements. Both preserve writes made before an early return or [`?`](test_mut_results.py).

A [typed slice](../design/card.md#typed-slices) uses the existing `SlopView` pointer and element count. A whole vector passed to `in xs:[T]` lends a view. A range checks both bounds, then advances the pointer by the lower index times the element size. An empty range uses a null pointer and length zero, avoiding pointer arithmetic on an empty input. [The ownership walk](../compiler/ownership.slop) protects the source through both bound expressions, later arguments and the call. Binding a slice to a name keeps the loan active until the last use of that name. Borrowing one named field still lets you write to a disjoint field. Indexing an array of owners protects the containing vector.

A literal `in src:[u8]` uses the same address and length as `src:Bytes`. The caller can lend a `Vec[u8]`, a `ByteVec` or a view for the duration of a call. The [signature check](../compiler/vectors.slop) rejects results and parameters that could keep the pointer. The argument keeps its original type and owner in both the ownership walk and the proof tree. A generic `in xs:[T]` specialized to `u8` still takes a typed view.

`vec_extend` copies the source into the destination vector. For `Vec[u8]`, the [C helper](vector.h) passes a separate descriptor to the existing byte builder and writes the new pointer, length and capacity back to the owner. The checker rules out any overlap with the source. Only an explicit snapshot such as `vec_bytes(v)` copies the contents into the current scratch arena or the program arena.

A [writable slice](../design/card.md#writable-slices) is a `SlopSlice` holding a pointer to the first element and a count. The callee writes through that pointer and has nothing to copy back. A range checks both bounds before the call. Two explicit ranges can share an owner when at least one is writable and the [checker](../compiler/ownership.slop) proves they do not overlap. All other arguments must respect both loans. For bounds with products, the [stride check](../compiler/host_strides.slop) expands the difference between two bounds and looks for a negative term, using up to one comparison from an enclosing `if` or `for`. The [verifier](../lab/loan_check.py) repeats the check on its own copy of the program. A `mut dst:[u8]` can be read as `Bytes` during a call. [The checker](../compiler/vectors.slop) looks at the types in the callee's signature first and rejects the call if one of them could hold the bytes afterward. [Tests](test_writable_slices.py) compare random programs with a list and look for changes outside each loan.

Generated C frees the allocation on normal scope exits, loop jumps, early returns and `?`. An explicit `move(xs)` transfers the allocation. A successful `Result[Vec[T],E]` can transfer ownership through `?` or a direct `match`. Fatal checks terminate the process without unwinding local owners.

`in data:ByteVec` lets a helper read the named owner. With `mut data:ByteVec` a helper can grow it exclusively. Never move a loan or hold a view during mutation. [Slop checks this](../compiler/ownership.slop) across the entire call, including an implicit `self` and nested later arguments. See the [hex decoder](../examples/unhex.slop) for an owned result and cleanup on `?`.

Ordinary records can own a vector, a byte buffer or another owning record or union. Construct one from fresh values or explicit moves. The [checker](../compiler/record_owners.slop) treats the entire record as an owner, including through a generic record like [`Series[i16]`](../examples/deltas.slop). Use `in` or `mut` to lend the record or a named field. A view of one vector field blocks writes to that field and moves of the whole record. Disjoint fields can still change. A [record pattern](../compiler/host_unpack.slop) moves every field out in one step. Each owned field then belongs to its new binding, or is freed right away if matched with `_`. Moving a single field out of a named record and returning an owning record directly from `scratch` are not supported.

A tagged union owns its storage if any case holds a `Vec`, `ByteVec` or another owner. In `type Packet = Empty | Rows(Vec[usize])`, `match p` borrows the payload so you can use `p` again. Use `match move(p)` to take the rows. Matching a fresh result also transfers its payload. [The generated cleanup](../compiler/record_owners.slop) frees only the active payload unless you move it out. [The tests](test_union_owners.py) exercise moves, borrows, loop exits and early returns.

An owning record can hold a shared handle such as `WordMap` alongside a `Vec` or `ByteVec`. Moving the record transfers its owned fields, and dropping it frees them in reverse order. Because the handle still belongs to its arena, neither a temporary handle nor a record holding one can escape `scratch`. A `Vec` element still cannot contain a handle, even inside another record.

Each vector descriptor includes one cleanup function pointer. Plain elements leave that pointer null. Dropping or clearing a vector of owners releases its live elements in reverse order. Replacing a slot releases the previous item, while popping transfers ownership. The [runner](../tools/test.slop) uses [a batch of commands](../std/process.slop) in which each command owns a vector of arguments alongside its input. The [nested vector tests](test_nested_vectors.py) check evaluation order, transfers, cleanup and rejected aliases. Ordinary functions can borrow an indexed owner for a read. To mutate a row, use an indexed method like `rows[i].push(x)` or lend the outer vector with `mut rows`. For a mutable indexed loan, call `vec_extend(mut rows[i],text)`. The entire vector stays borrowed until the call returns. Recursive layouts are unsupported.

Shared `Buffer`, `Words`, `WordMap` and `Strings` values last for the current `scratch` block or the process lifetime. A `WordMap` copies the bytes of its keys into its own storage. A `scratch { ... }` block frees temporary bytes, snapshots, file mappings and collections, including those allocated in helper functions. Patterns and directory snapshots still keep process lifetime.

If a program keeps most of its data in one large array, it can use a [`WordHeap`](collections.h). `word_heap(n)` creates `n` words that start at zero. `heap_len`, `heap_get` and `heap_set` work like the ones for `Words`, and every access still checks its index. A program can create only one heap. Its length never changes, and it lasts until the program ends.

On 64-bit Linux, build with `-DSLOP_HEAP_WORDS=n -fPIE -pie` to put the heap at an address known in advance. Reads and writes then don't have to look up where the heap is or how long it is. The program stops if it asks for a different length or if something else already uses that address. The address is the same in every run, so address randomization doesn't hide the heap from an attacker. Other systems ignore this setting, as do builds without PIE or with AddressSanitizer. [Programs translated from Go](../tools/ts/translate/README.md) use it. [The tests](test_word_heap.py) cover both layouts.

With `-DSLOP_NUMBERED_KEYS` on 64-bit Linux, a `WordMap` that lasts until the program ends also stores the number of each entry just before its key. Looking up a key that came from the map then takes no hash. It reserves 64 GiB of addresses for these keys but uses memory only as they are added. Maps created inside `scratch` work as before and free their keys. [The tests](test_numbered_keys.py) compare both kinds.

An [ordered `Map[K,V]`](../design/card.md#ordered-maps) owns two vectors. Removing a map entry only updates the tree links until the final `swap_remove`, which moves the last entry into the vacant slot and returns the old entry without dropping it. A freshly removed record can give up its only owned field, while a named record can only be taken apart as a whole. `find` and `slot_at` return an index into the entries so a caller can update an owned value in place.

Storing a `Bytes` key or value copies the descriptor and keeps the same backing bytes. The checker rejects a write through `mut` to an outer map from inside `scratch`. To keep a key from a temporary buffer, copy the bytes to an outer `ByteVec` named `data`, leave the block, then pass `vec_bytes(data)` to `put`.

The checker rejects assignments or arguments that store temporary data outside the block. Primitive scalars, independent owners and flat records made of integers, `f64` and `Bool` can cross the boundary. The [checker](../compiler/ownership.slop) inspects each concrete field type, including hidden fields. It applies the record rule to assignment, a `mut` call, a direct return and the error sent by `?`. A `Copy` bound alone is not enough because a copied `Bytes` value still points to its original storage.

In [the UTF-8 reader](../examples/check_utf8.slop), the counters live outside `scratch` and the input chunk lives inside. Each iteration can update the outer record before the chunk disappears. The [scratch tests](test_scratch.py) cover all four ways out. Nested records and records with handles stay restricted. A `Vec[usize]` owns all its storage. The checker still rejects writes from inside `scratch` to an outer `Vec[Bytes]` or a vector of records.

## Local modules

Running the following command loads [the tokenizer](../compiler/tokenizer.slop) through `use compiler.tokenizer.{Token,next_token}` in [the outline program](../tools/outline.slop).

```sh
build/slopc --file tools/outline.slop --root . > build/outline.c
cc -std=c11 -O2 -fstack-clash-protection -Ibootstrap -pthread build/outline.c -lm -o build/outline
build/outline < examples/reply.slop
```

The project root defaults to the entry file's directory. Project imports map to `.slop` files under that root. Imports starting with `std.` use a separate [standard library root](#standard-library-root). Each resolved path must be a regular file inside the selected root. The [loader](../compiler/host_load.slop) reads each resolved path once, allows modules to import each other and preserves the original bytes of every source. Only the entry file may declare `main`.

Place `use` statements before declarations. Export names with `pub fn` and `pub type`. Importing a type includes its public constructors. The [resolver](../compiler/modules.slop) rejects conflicting names and private types in public signatures. There are no wildcards, aliases or implicit reexports. Stdin compilation never follows imports. The compiler itself still builds from one combined source in `--compiler` mode.

For [`private` records](../design/language.md#records-and-local-modules), the resolver checks calls against the module that defines the record. This includes calls in generic bodies. The writable place checker rejects loans into these records. You can still replace the whole record with another valid value. `--symbols --json` marks the declaration with `private_constructor: true`, and `--tree` reports a `private_record` event.

An `opaque` record also restricts construction. Outside its defining module the checker rejects reads and writable loans into its fields with `opaque_field`. The module can change its own storage, including fields with private types. The symbol includes both `private_constructor: true` and `opaque: true`, and the parser emits `opaque_record`. Changing visibility invalidates cached client checks.

The [history library](../std/history.slop) manages its pages in Slop. Its one [private runtime operation](system.h) issues a fresh nonzero `usize` stamp for each version, or zero on exhaustion. Both native and WASI builds support it. The compiler marks this operation serial, so publishing a version from a parallel visitor fails even through a helper.

Use `--file PATH --overlay-stdin` to check a replacement for an existing entry file while reading its dependencies from disk. This leaves the files untouched. File diagnostics report the source path, a zero-based half-open byte range within that file, and one-based line and byte column. Add `--json` for structured output.

A file overlay or an index can include modules with contracts when you pass `--no-verify` explicitly. This also works for a [checked Focus view or body edit](../tools/focus.md#ask-the-checker) of a file. `--symbols --checked` also accepts `--no-verify` for a file, though `--symbols` on its own does not. The compiler still checks types, ownership and effects. Proof requests and compiler sessions reject this flag.

### Standard library root

You can build a project without copying the standard library into it. Try the following commands from the repository root.

```sh
./slop check --no-verify --root examples --std-root std examples/verify_pair.slop
./slop focus replace_durable --file examples/verify_pair.slop --std-root std --callers --all-files
```

The first command checks the example. The second reports `verify_pair.slop.main`. Here `use std.fs.{replace_durable}` resolves to `std/fs.slop`, even if `examples/std/fs.slop` exists.

A compiler in `build/` finds the adjacent `std/` directory using `/proc/self/exe` on Linux or `_NSGetExecutablePath` on macOS. For a standalone binary or another install layout, pass `--std-root DIR` to point directly at a trusted library directory. Slop never falls back to project files for a missing `std.*` import. Library modules can only import other library modules, and a single file cannot serve both roles in one build.

`--std-root` only affects imports. Built-in functions from [`std/core.slop`](../std/core.slop) and the native runtime still come from the toolchain.

The [native library interface](../compiler/host_library.slop) keeps low-level process and file operations private. The resolver binds them only inside the matching imported `process.slop` or `fs.slop` in the selected library. An entry file, a replacement on stdin or a project file with a matching name gets no special access, so raw calls to those operations in application code are rejected. Applications can still define their own functions with those names and call the public native helpers.

- For one command, import `capture`, `capture_for` or `capture_in` from `std.process`. For several commands, use `batch`, `enqueue` or `enqueue_in`, then `run_batch`.
- To save a file, import `replace_durable` and `ReplaceError` from `std.fs`. This preserves the [two error outcomes](#durable-file-replacement) instead of exposing the runtime's integer status.

[Focus](../tools/focus.md), [cached builds](#persistent-native-cache) and compiler sessions use the same roots. Changing the selected library path invalidates earlier results. Editing an imported file always changes the Focus revision, even when some functions can be reused. Programs with no standard library imports and no explicit `--std-root` keep their existing behavior when you move the compiler.

## Compiler boundary

To see the intermediate C and build it directly, run these commands from the repository root after `make check`.

```sh
build/slopc < examples/hello.slop > build/hello.c
cc -std=c11 -O2 -fstack-clash-protection -Ibootstrap -pthread build/hello.c -lm -o build/hello
./build/hello
```

On Linux, the launcher and Makefile pass `-Wl,--as-needed` just before `-lm` for hosted programs. The linker keeps `libm` only when a math call needs it. Other hosts still use the portable link flags above. Standalone builds continue to link without system libraries.

The Slop compiler reads a UTF-8 source unit from stdin or a program via `--file`, and writes C11 on stdout. Compile the result with `-Ibootstrap` for the runtime headers. Source errors go to stderr with zero-based byte ranges and produce no partial C. The code generator accepts a smaller subset than the parser. Proof contracts remain outside the native backend.

[Records](../compiler/records.slop) are distinct by declaration. The compiler emits them as C value structs, placing each definition after the types of its fields. It rejects recursive layouts and uses a conservative host-size limit to catch oversized layouts. Target layout and available stack space still matter when using large records.

Both ordinary programs and the compiler can declare tagged unions. A variant can hold one ordinary value, including a record or another finite sum, or none. The backend emits C11 structs with a tag and union, then switches on the tag. In ordinary code, `Token` is a user-defined union. Only `--compiler` mode reserves a leading `Token` with the private scanner representation (kind and end offset).

Several [match labels](../compiler/sums.slop) can share one body when none carry data. The checker records an index on every label and still requires complete, duplicate-free coverage. The C emitter uses one switch label per case and emits the shared body once.

[Local matches](../GUIDE.md#bind-a-match-result) also use a switch. The compiler prepares the subject once and stores the chosen value in a separate temporary before cleaning up that arm. `make prove-bounds` checks that type inference visits every arm exactly once on both native word widths. [Execution tests](test_match_values.py) also check the effects and release of storage on early exits.

An [embedded match](../GUIDE.md#use-a-match-in-an-expression) follows the same lowering. The [emitter](../compiler/emit.slop) saves ordinary reads that could change before the final C call. A match in a conditional operand stays inside the corresponding branch. [Tests](test_match_expressions.py) cover both short-circuit operators, loop headers and cleanup of earlier record fields when a later arm exits.

The compiler emits a [comparison helper](../compiler/equality.slop) only for a record or union that needs one, including dependencies. Comparing plain values visits their fields or active payload and ignores padding. A braced [guard](../design/language.md#native-guards-shared-arms-and-equality) without an `else` has just two children in the tree. The bounds pass checks that a third child exists before passing an inverted condition to it.

Add `--json` to ordinary compilation, `--compiler` or `--tree` for structured source diagnostics on stderr. Success output stays the same. A diagnostic includes a category, code, message and a zero-based, half-open UTF-8 byte range (`start`, `end`). Type mismatches can include `expected`, `actual`, `callee` and `argument`, counting arguments as written from 1. An implicit receiver takes no argument number. Incomplete matches report the first missing case in declaration order.

The compiler offers [hints](../compiler/host_hints.slop) for common mistakes and can use names and types from your program to suggest a fix. The [tests](test_hints.py) compile the corrected examples. Tools should rely on `code` and the other JSON fields because the wording can change.

The low eight bits of a `usize` entry point result become the exit status. Generic `Result[T,E]`, callbacks, effects and owned buffers are available in ordinary programs. Compiler mode has a narrower language and extra trusted primitives. It supports bitwise operations as well as wrapping and saturating arithmetic on `usize`. Fallible arithmetic is available only in ordinary programs. See the [native card](../design/card.md#native-compiler) for working syntax.

## Runtime checks

The native subset checks indices, integer arithmetic and `while` loop measures at runtime. The compiler leaves out a few checks that can never fail. `make prove-bounds`, `make prove-successor` and `make prove-progress` below cover the arithmetic behind these decisions. Native programs also [drop overflow checks](../design/verification.md#dropping-overflow-checks) in verified functions. [Counted loops](../design/language.md#counted-loops-and-receivers) need no explicit measure. A failed runtime check in an ordinary program prints `Slop runtime error: ` followed by the reason and exits with status 2.

[Integer types](../compiler/integers.slop) cover signed and unsigned 8, 16, 32 and 64-bit values plus target-sized `isize` and `usize`. For native compilation these use the compiler's word size. The WASI target uses 32 bits. Select a matching C toolchain when compiling the output. The portable `--compiler` subset retains its 32-bit ceiling for literals. In ordinary programs the checker rejects out-of-range literals and the [runtime](integers.h) checks arithmetic and conversions. Signed division truncates toward zero. Division or remainder by zero and the minimum signed value divided by or taken modulo −1 are errors.

The [explicit modes](../design/card.md#choose-an-overflow-policy) cover binary addition, subtraction and multiplication. Each fallible operation returns a concrete `Result[T,Overflow]`. The [compiler](../compiler/host_arithmetic.slop) checks that the visible `Overflow` type is a single empty case of that name. A record named `Overflow` cannot supply this marker. [Type discovery](../compiler/host_instances.slop) reuses the same layout as a written result type. Both caches revisit functions that can introduce new layouts.

In native 64-bit builds, the [C helpers](integers.h) can use GCC and Clang's overflow builtins. For both signed and unsigned operands, `+?`, `-?` and `*?` return the value from the builtin on success. On overflow they discard that value and return `Err(Overflow)`.

Ordinary unsigned operations still use comparisons. For ordinary signed addition and subtraction, the compiler can use the processor's overflow flag. If it knows the sign of an operand, the helper compares the operands with the type's limits so the compiler can often use SIMD instructions in a loop. Saturating sums and differences also use comparisons. The exception is `i8` and `i16` with Clang or GCC 15 and later, because those compilers can use a single instruction for them.

WebAssembly has no overflow flag, so it always uses comparisons. Native [libraries](../design/verification.md#native-library-proofs) and [commands](../design/verification.md#native-command-proofs) do too if Slop checks their machine code. The command checker doesn't model the flag. The library checker does, but some multiplications then take too much work to prove.

The wrapping helpers convert operands to `uint64_t` before the operation, keep the low bits and reconstruct signed values with representable casts. [Execution tests](test_integer_modes.py) compare all nine explicit operators with Python integers for all 131,072 signed and unsigned byte pairs and selected wider inputs.

The [compiler](../compiler/host_recursion.slop) checks for direct and mutual recursion. On Linux and macOS, native calls in a cycle check how much space is left on the current thread’s stack. The proof assumes enough stack space for recursive calls, while WASI keeps a limit of 128 active calls.

For callbacks, the compiler runs a second pass that connects each callback type to every function or lambda the program supplies for it, including functions passed through other helpers or stored in records and vectors. If a cycle is possible, the function invoking the callback checks the stack. Because a library can receive a callback from outside the build, every library function that calls one keeps its check. Each edit regenerates these wrappers outside cached bodies.

On its first guarded call, each thread looks up its stack bounds. [The guard](recursion.h) keeps 512 KiB free, or a quarter of a smaller stack, and an unlimited stack stops after 1 GiB. The compiler rejects stack frames larger than 256 KiB. Even so, a very small stack or foreign code can still run out of space before a check runs.

When compiling generated C yourself, use the flags in [the Makefile](../Makefile). `-fno-optimize-sibling-calls` stops a tail call from turning into a loop. `-Wframe-larger-than=262144 -DSLOP_CHECK_FRAMES` enforces the frame limit. Where supported, `-fstack-clash-protection` ensures a large frame touches each page. On targets without stack bounds, the runtime falls back to counting calls. An explicit `-DSLOP_RECURSION_LIMIT=256` adds a call-count limit to an unverified native build.

- `make prove-range` checks [a handwritten model](../lab/prove_range.py) of the scalar and AVX2 versions of `skip_range`. Its 23 goals cover byte comparisons, finding the first mismatch, safe indexing and progress. A [separate Slop test](test_system.py) exercises all 16,777,216 combinations of range endpoints and starting byte on sorted input. The model assumes valid immutable bytes, an in-range start and the specified integer and SIMD operations. It leaves callers and machine code unproved.
- `make prove-integers` checks [98 arithmetic goals](../lab/prove_integers.py). Eight check that a fallible operation succeeds exactly when the mathematical result fits, and that it returns that result on success. The rest cover 23 guard properties including division and remainder, six saturation choices, signed decoding, 12 low-bit identities for wrapping and 48 checks of bitwise operators. This model excludes conversions, formatting, result construction, callers and machine code. It assumes the overflow builtins do what GCC and Clang document. The [runtime tests](test_integer_runtime.py) compare both kinds of guards with Python's integers.
- `make prove-format` checks [90 arithmetic goals](../lab/prove_format.py) for the two decimal formatting loops, including zeroes at the end of a number. It assumes successful storage operations. Both jobs use Z3 models and source digests. Neither proves the emitted code.
- `make prove-bounds` checks [direct indexing](../compiler/bounds.slop) in selected immutable counted ranges and simple guards, including `i<s.len` and its `>=` complement in `if` conditions and short-circuit expressions.
- `make prove-progress` checks [eight properties](../lab/prove_progress.py) for bounded increments, increasing indices, binary search and the exit test for a WebAssembly counter. A digest pins the [reviewed rules](../compiler/host_progress.slop). The proof assumes the compiler identifies writes and exits correctly. It leaves the recognizer and machine code unproved. See [progress in `while` loops](../design/verification.md#progress-in-while-loops) for when the compiler keeps the runtime check.
- `make prove-successor` checks [`i+1` and `1+i`](../compiler/successor.slop) with the literal spelled exactly `1` and a counted index. The loop guard places the index below a `usize` upper bound. It also checks [simple counters](../design/verification.md#counters-in-for-loops), which start at 0 and go up at most once per pass. Ordinary native builds can also skip checks on [some counters in `while` loops](../design/verification.md#more-counters-in-native-builds). The proof checks the compiler rules against a reviewed copy or a digest of their syntax.

`make prove-bounds` also checks two [local-variable loops](../compiler/host_symbols.slop). Z3 verifies a model of `find_local` that returns the most recent matching slot plus one, or zero when there is no match. It also confirms that `rewind_locals` safely pops back to a previously saved count. The proof assumes valid vector storage, stable name comparisons and that popping preserves earlier entries. Other tables, callers and the C implementation stay outside this proof.

These independent Z3 jobs check both 32-bit and 64-bit widths. They assume correct syntax metadata, immutability, scopes, storage lifetime and faithful lowering. Generated C, the runtime and the rest of the compiler remain unproved. Native builds need no solver. Compile with `-DSLOP_KEEP_CHECKS` to retain runtime checks for comparison. The [scalar lab](../design/lab.md) verifies separate programs.

Run `make prove-vector` to check a [handwritten model](../lab/prove_vector.py) tied to the [vector](vector.h) and [byte vector](byte_vec.h) helpers by a source digest. Four claims cover byte counts, slice offsets and allocation sizes for any positive element size. Two more keep a writable range and each write through it inside the allocation. Another 21 per target cover growth, indexing, slicing, replacement, popping, reset indices, byte extension and snapshot sizes for 32-bit and 64-bit `usize` and `ptrdiff_t` of matching widths. A [verified vector build](../design/verification.md#owned-vectors) runs the checks for its target automatically. Every path must be reachable before the solver can rule out a counterexample.

The proof assumes valid starting storage, the correct element type, faithful translation, successful allocation on normal paths and stopping on failed checks. Lifetimes, aliasing, allocation success and cleanup, generated code and compiler correctness remain outside scope. All vector runtime checks stay in place.

For a specific use of those vectors, [`make prove-report`](../design/verification.md#report-storage-and-cleanup) checks the ownership of the collected prefix, the input view's scope and cleanup on both outcomes of the report.

## Floating point

In ordinary Slop programs, `1.25`, `5e-3` and `-0.0` have binary64 type `f64`. Real literals round once and compile to exact hexadecimal C constants. Nonfinite literals are rejected. Write `real(1)+0.5` to convert explicitly. On 32-bit x86, programs built with GCC use SSE2 so each result rounds once, as `f64` requires. They need a processor with SSE2. A multiply and an add also round separately, even on a processor that can do both in one step.

`parse_real("12.5ms")` parses the longest numeric prefix and returns zero when none is present. `real_end` reports where parsing stopped. Guard conversions with `real_fits` before calling `real_uint`, which requires a finite, nonnegative input whose truncated value fits. Division and `real_rem` check for zero. [Floating-point arithmetic](real.h) is outside the proof lab.

## Native command proofs

On Linux with an x86-64 or 64-bit RISC-V processor, the launcher can link a pure command without the C runtime and [check its exit instructions](../design/verification.md#native-command-proofs). The [linker script](../tools/command.ld) keeps the layout simple enough to check without a disassembler. Use `--hosted` with `./slop build` or `./slop run` for a source-verified build that needs the C runtime, including builds with sanitizers.

## Native libraries

`./slop lib examples/contracts/validated.slop --export selected -o build/filter.so` builds a [verified shared library](../docs/libraries.md#build-a-verified-native-library) on 64-bit Linux with no `main` function or runtime dependencies. See [the C interface](../design/verification.md#calling-from-c) for integer widths and the symbol prefix. If the compiler emits unsupported instructions, the build stops before replacing the old library.

## WebAssembly

Run `./slop wasm --no-verify tools/outline.slop --root . -o build/outline.wasm` with Python and Zig on PATH, or set `ZIG` to the executable path. The [wrapper](../tools/wasm.py) builds a `wasm32-wasi` command for a WASI Preview 1 runtime with 32-bit `usize`. Unsupported services, including host files, parallel traversal, PCRE2, decompression and `stdin_is_pipe`, fail in Slop before linking.

Node 22 can crash if it collects garbage during a WASI call. Use Node 24 or later, or pass `--no-turbo-fast-api-calls` to `node`.

For a pure, loop-free command, [check the linked code](../docs/libraries.md#prove-the-linked-webassembly) with `./slop wasm examples/contracts/service.slop --export selected -o build/service.wasm`. The launcher can also [recheck the module](../design/verification.md#webassembly-code-proofs) with `--recheck build/service.wasm` in place of `-o build/service.wasm`.

Use `./slop wasm std/bounds.slop --library fits_range --no-z3 -o build/bounds.wasm` to build a [verified WebAssembly library](../docs/libraries.md#build-a-verified-webassembly-library). The library has no `_start` and imports nothing.

## Callback effects

A callback type bounds what its provider can do. Slop [tracks each parameter](../compiler/host_effects.slop) that a helper might call, even through recursive forwarding or a conditional branch. The helper's own effect list has to cover every legal provider for those parameters. Its general index entry reports that upper bound.

At each call, Slop combines the helper's own operations and explicit effects with the effects of the providers it might invoke. Passing an unused callback requires a compatible signature and effect bound. Evaluating arguments still counts. Parallel visitors still forbid indirect calls, even with a pure provider.

The checker repeats this analysis after a body edit, including on reused definitions. [Focus](../tools/focus.md#inspect-callback-effects) shows the effects at a call. A [diagnostic path](../compiler/host_effect_trace.slop) can lead through a helper and its callback to the operation or the declared effect that requires permission.

### Stored functions

A `static fn` type is a plain C function pointer. The [checker](../compiler/callbacks.slop) rejects captures for these types, so a stored value never points at a local. If a program declares one, the C output names every record and union before defining any of them, so a record can hold a function that takes that same record. Calling a stored function counts the full effect row of its type.

### Scoped callbacks

[Lambda lifting](../compiler/host_lambdas.slop) gives each inline callback a private function with concrete argument types and its own control flow. The copy starts with fresh bounds and arithmetic facts. The [proof checks](../lab/prove_bounds.py) recognize the header, body copy and the two syntax forms used for a provider and a case preview. They leave general closure safety to the checker and tests.

[Captured values](../compiler/host_captures.slop) become additional parameters to that function. For each concrete callback type that needs an environment, the C output passes a function pointer and a pointer to a block-local record. Named functions can use the same type. Other callback types keep the original function-pointer representation. No environment needs a heap allocation. Copying a large plain value can still be expensive. A captured `Bytes` copies the slice descriptor and keeps the same backing data.

The [tests](test_lambdas.py) cover recursive calls with different active captures, mixed providers, local cleanup and capture rejection. The [benchmark](../benchmarks/iteration/README.md#capturing-a-threshold) checks the emitted report against a direct loop.

### Scoped filters

During module resolution, [the compiler](../compiler/host_streams.slop) recognizes an unbound `filter` only in the first argument of a [standard stream consumer](../std/stream.slop). It checks the resolved module and honors ordinary function and callback bindings. The consumer receives the source and predicate followed by its remaining arguments. Existing checks for callback effects, argument loans, evaluation order and cleanup then apply to one ordinary call.

Focus keeps the stage span and restores the original argument list before comparing a case preview with a fresh parse. [The bounds checks](../lab/prove_bounds.py) verify the shape and operand order of this rewrite. [Program tests](test_streams.py) cover collection, nested calls, conflicting mutation in the seed and the first failing step. This does not establish general memory safety.

## Generics

[Generic records, tagged unions, functions and callback types](../design/card.md#generics) specialize on demand. The [parser](../compiler/parser.slop) reads `name[types](args)` as a typed call while `src[i]` stays an index. A call can also omit its type arguments. The [inference pass](../compiler/inference.slop) uses the expected result, other arguments and named callback signatures. A local type annotation can guide a constructor or a generic call. For `let rows:Rows[i16] = load()?`, the binding supplies the success type and the enclosing function supplies the error type. It never inserts implicit casts. Use explicit arguments when local clues are insufficient.

The native compiler supports one built-in bound, `T:Copy`. The [structural check](../compiler/host_copy.slop) also applies to lambda captures. It follows the resolved fields and payloads, including opaque ones. If a type refers to a later definition, the compiler waits for all headers before checking its layout. A [failed bound](test_copy.py) reports `copy_bound`, the parameter, the concrete type and the declaration that required it. The generated C adds no extra arguments.

The compiler validates template interfaces up front. It parses unused bodies, which can still contain type errors. Each combination of a resolved declaration and an ordered list of concrete types gets one [fresh syntax tree](../compiler/host_instances.slop) with the original source locations. The [Slop compiler](../compiler/generics.slop) applies the usual checks for concrete layouts, moves, calls and effects before emitting C. A recursive call at the same types reuses the instance. Each generic callback gets a concrete signature. Pass a named concrete function or an inline lambda. You can call a generic function from inside that lambda.

Layouts must be finite. The compiler limits chains of new instances to 64 levels and caps distinct user specializations at 4,096 per compilation. It also limits cloned nodes and type argument slots to 1,048,576 each. Specialization can increase build time and binary size. The [generic benchmark](../benchmarks/generics.py) compares a small example with separate definitions.

In `--compiler` mode, [function lookup](../compiler/locations.slop) uses `Option[NodeId]`, with its own declaration in the combined compiler source. The [template collection pass](../compiler/templates.slop) returns a `Vec[NodeId]`. The [Slop request handler](../compiler/host_driver.slop) keeps the table with its syntax tree. Both are released together, including when a session rejects an edit. The earlier compiler interface remains available to the compatibility build. Callback types, vector parameters and the built-in `Result` remain ordinary-program features.

A [test with 97 generic declarations](test_compiler.py) forces the table to grow. It checks that rejected edits leave the next valid input's C unchanged. A session with 64 rejected edits must reach the same peak number of live vectors as a session with one rejection, and both must release all vectors on exit.

## Native Focus

[Focus](../tools/focus.md) reads live files in the [Slop driver](../compiler/host_focus_driver.slop). The launcher supplies the repository root for compiler queries. Use `build/slopc --focus NAME` for a program on stdin, `--file PATH [--root DIR] [--std-root DIR]` for modules or `--compiler` for trusted combined compiler source on stdin. When stdin supplies the source it cannot also supply a patch.

For a [body edit](../compiler/host_focus_edit.slop), the driver first stages any explicit [`--import`](../tools/focus.md#preview-an-import-and-a-body) as a single `use` line. It then reparses the candidate, checks its declaration boundaries and preserves the import links. Ordinary edits use the same checker and C emitter as a build. [Type queries](../compiler/host_focus_facts.slop) read the resulting annotations. A standalone [`--matches` query](../compiler/host_focus_matches.slop) collects missing cases for one resolved type without calling the C emitter.

For a [case preview](../compiler/host_focus_case.slop), Focus first checks the original program and groups concrete matches by file and source offset so a shared generic body gets one edit. Next, it reparses all loaded files in memory and checks that the only additions are the requested variant, arms and optional call in `main`, including a block around an expression when needed. Keeping the import links and built-in signatures intact, it then repeats name resolution, specialization, typing, ownership and effect checks. Missing arms stop C generation. Before returning, a successful preview rechecks the original paths, bytes and import targets. See the [walkthrough](../tools/focus.md#add-a-reply-case) for the patch format.

The [ownership checker](../compiler/ownership.slop) distinguishes a moved owner, a temporary argument loan and a named view. For a [live view](../tools/focus.md#find-the-view-blocking-a-write), the primary location marks the conflicting operation. The two related locations cover the binding and the last read of the view. The checker protects every statement up to that read, including reads through another view of it. In the last statement, it looks inside a block and into each arm of an `if` or `match`, even if a binding, an assignment or a `return` takes the value. A loop that reads the view in its body is protected as a whole, because a later iteration can read it again. A [test](test_view_lifetimes.py) compares this rule and the [independent check for proofs](../lab/loan_check.py) against every path through random programs.

For [`./slop focus NAME --file FILE --prove`](../tools/focus.md#prove-an-edit), the [native exporter](../compiler/host_focus_proof.slop) sends the checked trees and fixed contracts to a separate Python and Z3 verifier. The internal `--proof-input` flag only exports verifier inputs. It never certifies a result or emits C. The [program launcher](../docs/verification.md#verify-a-program-before-you-run-it) requires proof by default. Bootstrap and the raw C translator remain independent of the verifier.

[Native revision keys](../compiler/host_focus_revision.slop) include the running executable. The compiler looks up its executable through `/proc/self/exe` on Linux or `_NSGetExecutablePath` on macOS. If that is unavailable, the launcher supplies `SLOP_FOCUS_EXE`. Revisions also cover the mode, target, name, source root, source contents, paths and import edges. Each compiler process re-hashes the entire executable. Focus and the disk cache use the [system BLAKE2s-256 implementation](cache.h) when available, falling back to [the same digest written in Slop](../compiler/host_digest.slop). That way, changing the compiler changes the revision even when the file name stays the same. A compact view shares the same key as the full view.

## Find the source of generated C

To trace a program back to its Slop files, ask the native compiler for a [module map](../compiler/host_module_map.slop).

```sh
build/slopc --file examples/generics.slop --root . --json --module-map --no-verify
```

The JSON includes `candidate_c`, the target and word size, a revision and the source files in `modules`. The compiler runs its usual type, ownership and effect checks. This command explicitly skips proofs and reports `"verification":"disabled"`.

In `module_map` version 1, each entry in `parts` is `[module, start, end]`. The first number indexes `modules` starting at zero. The other two are UTF-8 byte offsets into the decoded `candidate_c` string. Include `start` and stop before `end`. A specialized function belongs to the file that defines its template.

The ranges run in order from `prefix` to `end` with no gaps or overlaps. The shared C headers come before `prefix`. The executable driver starts at `end`. The `--proof-unit` and `--proof-library` exports include a map in the same format. A library's map ends at the last range because a library has no driver. See the [map tests](test_module_map.py) for an example that compares an imported module with its standalone translation.

Add `--proof-tree` to get the checked syntax tree in the same JSON. `definitions` holds every function, record and union, with resolved names, types and effects. A record whose fields are hidden has `"opaque":true`. The C and the module map don't change. [`--partial`](../design/verification.md#proving-one-function-at-a-time) uses the tree to prove one function at a time.

## Compiler edit sessions

Use a session to check a series of independent edits against a fixed starting point in one process. To save the last accepted translation between processes, use the [disk cache](#persistent-native-cache). Standalone [Focus](../tools/focus.md) queries start fresh.

`build/slopc --tree` parses stdin and emits each child before its parent, without type checking. Discard the stream if parsing fails. `--spans` returns declaration boundaries that [Python Focus](../tools/focus.py) uses to isolate body edits. `--index` reports function spans, C byte intervals and effective service labels, which are `null` in compiler mode. Each emitted generic function repeats the template’s original source span with a distinct C interval and a readable `specialization`. Unused generic functions have no row. JSON errors can show a bounded `via` path through calls, including type arguments.

[Impact](../tools/impact.py) traces syntactic dependencies and can replay an identical successful edit. [Recheck](../tools/recheck.py) tests new edits against a fixed source snapshot.

- `python3 -m tools.recheck --benchmark` tries a new inert branch in every compiler function and compares each result against a clean process. Session startup is excluded from edit medians.
- Add `--file apps/sgrep.slop --root .` to edit functions in an ordinary entry file and recheck its imports.
- `python3 -m tools.recheck --json` reads one JSON request per line. Include `name`, `revision` from `python3 -m tools.focus NAME --json` and either `body` or `replace` as `[old,new]`. Edits are independent. The first valid snapshot stays fixed for that process.

Use `build/slopc --compiler --session` for trusted compiler sources, or `build/slopc --session --file examples/first_line.slop --root . --overlay-stdin` for a regular program. Each request sends a decimal byte count, a newline and the full replacement source bytes. Imported files are read from disk again on every request.

On success, the compiler returns a JSON line with `bytes`, `reused` and `checked`, followed by that many C bytes. The counts refer to emitted functions. If any are generic specializations, the header also includes their count in `specializations`. It counts the functions made from inline lambdas in `lambdas`. Edits can change the total. On a source error, it prints a single JSON diagnostic to stdout and leaves the baseline unchanged.

The first valid input sets the baseline for that process. Each session edit is independent and stays in memory. Every request parses the whole program, resolves headers again and rebuilds global effect information for ordinary programs.

[Reuse](../compiler/host_recheck.slop) requires the same declarations in the same order with matching signatures, visibility and parse structure. A body edit in any imported file can preserve unrelated work. Changing the import graph or an interface disables reuse. To reuse a function's previous C, its body and parse tree must match too. Functions that supply extra information to global checks, such as callback providers, worker registrations, generic calls and contextual `Result` constructors, can also require fresh checks. This is a conservative optimization with no general proof of compiler correctness.

### Earlier session measurements

At [`08c2c91`](https://github.com/callmemorgan/sloplang/commit/08c2c911437ac7259ee0b9b93616a5ce0f799fbd), all 595 compiler edits and 52 app entry edits matched fresh builds. Each independent compiler edit rechecked one function and reused 594. This test uses the session protocol. Each standalone `./slop focus` invocation starts fresh.

At [`10ca631`](https://github.com/callmemorgan/sloplang/commit/10ca6311f9a7b249204a98690086dc2895c81cf2), all 496 compiler edits and 52 app entry edits matched clean C output byte for byte. A reused function still requests the comparison helpers it needs. Only the [historical intermediate compiler](legacy/) disables body reuse because its archived cache lacks those requests.

On the typed build, [488 independent compiler edits and 52 app entry edits](../benchmarks/README.md#after-the-compiler-adopted-typed-syntax-and-types) matched clean builds byte for byte. Each compiler edit reused 487 functions.

At the 95% milestone, all 406 compiler edits and all 54 entry-file edits across the five apps matched fresh C output byte for byte. Each independent compiler edit added one inert branch, rechecked one function and reused the other 405.

In an [earlier comparison of 205 compiler edits and 54 entry-file edits](../benchmarks/recheck.json) on Linux x86-64, a full Focus check of a compiler edit took a median of 29.9 ms. Reusing 204 of 205 functions cut that to 16.3 ms. Both paths still check the source revision and the edited function’s boundaries. Each change adds a branch that does not affect behavior, and session startup is excluded. These results do not measure real model edits or Blood compiler speed.

## Persistent native cache

Pass `--cache-dir DIR` and optional `--cache-stats` with `--no-verify` on `./slop build`, `./slop check` or `./slop run` to reuse generated C across processes. With verification enabled these flags select the [proof cache](../design/verification.md#when-a-proof-can-be-reused). Without `--cache-dir`, no disk cache is used. On Linux and macOS, `build/slopc` accepts these flags with `--compiler` on stdin or `--file PATH`, including `--overlay-stdin`. The native cache does not apply to `--session`, `--index`, Focus queries or WASI. [Focus proofs](../tools/focus.md#reuse-proofs-after-an-edit) have a separate cache. Building and running still use `cc` as usual.

Each successful translation may replace one cache entry per canonical program path, or one slot for `--compiler` stdin. An exact hit checks the compiler executable, target word size, root, every source byte and where imports lead, then returns the saved C without parsing. Rejecting an edit leaves the last accepted translation in place.

After any edit, Slop parses every file and resolves all headers. The [Slop checker](../compiler/host_cache.slop) compares the import graph separately from the file contents. The graph includes both roots, canonical paths, each `use` declaration and where each lookup leads. A change to the graph, an interface or the compiler forces a full check.

When only a function body changes, Slop can reuse matching bodies in the entry file and all imported modules. Before copying generated C, it checks the source bytes, parsed structure and resolved names. Functions that supply bindings for callbacks, workers, generic instances or some constructors are still checked fresh. Ordinary generic functions regenerate their concrete bodies from the current templates. Global effect and recursion checks run again, so a changed helper can still cause an error in an unchanged caller.

Passing `--cache-stats` prints one JSON line to stderr after a successful translation. The `cache` field reports `hit`, `partial`, `miss` or `bypass`. The line also includes `reason`, the number of functions `reused` and `checked`, and `stored` to show whether this run wrote a file. Failed integrity checks and damaged records found during reuse report `corrupt`. Changes to the import graph report `inputs`, and a changed declaration header reports `interfaces`. The first build with a version 1 entry reports `format_changed` and replaces it after a successful translation.

Use a trusted private directory. Slop creates the last directory if its parent already exists and requires owner-only permissions because cache files contain both source and generated C.

[The host](cache.h) publishes entries up to 64 MiB by atomically renaming a uniquely named temporary file into place. Each time it writes a new entry, it also looks for abandoned `.slopc-<16 hex digits>.tmp` files that are at least a day old. It skips locked files, symlinks, files with extra hard links, and files without owner-only permissions. It leaves older `.slop-` names alone because durable writes use them too.

Cache files are disposable. Slop skips reuse if it cannot open the directory or identify the running compiler. BLAKE2s-256 from [Slop](../compiler/host_digest.slop) or optionally `libcrypto.so.3` detects changes and corruption without authenticating cached code.

Run `make check-cache` with the Python development dependencies to [compare edits, rejected changes and repeated builds](../tools/check_cache.py) against clean processes. This covers the compiler, the five app entry files and the dependencies of the apps, outline and the test runner. [Focused tests](test_disk_cache.py) also cover changed imports, failed writes, concurrent processes and damaged entries.

## Inspect individual passes

These optional tools use the Python seed to isolate each pass. The native rebuild works without them. Install the [development dependencies](../docs/development.md#development-setup) and run the examples below from the repository root, using `.venv/bin/python` in place of `python3` if needed.

The [tokenizer](../compiler/tokenizer.slop) decides where each token ends and what kind it is. The [Python bootstrap compiler](seed.py) translates a small [subset of Slop](seed.lark) to C11. The [runtime](runtime.h) checks byte access and arithmetic as the program runs. Each `while` loop's `decreases` expression must get smaller between successive true tests.

The standalone front-end tools compile the trusted tokenizer and parser sources. The [scalar verifier](../design/lab.md) handles proof contracts separately.

### Run the tokenizer

```sh
python3 -m bootstrap.lex --check
python3 -m bootstrap.lex examples/mid.slop
printf 'fn id(x:u32)->u32 = x\n' | python3 -m bootstrap.lex
python3 -m unittest discover -s bootstrap -v
```

Pass a file path or pipe UTF-8 source through stdin. The [command](lex.py) prints one JSON object per token. Each object contains `kind`, `text`, zero-based `start` and exclusive `end` byte offsets, and one-based `line` and `column` numbers. Columns count bytes. The output keeps spaces, comments, newlines and the final `Eof`. CRLF counts as one newline.

The scanner recognizes ASCII names, decimal integers and reals, operators, punctuation, `//` comments and double-quoted UTF-8 strings. Strings can escape a quote, a backslash, or use `\n`, `\r` and `\t`. The scanner emits `BadEscape`, `UnclosedString` or `Invalid` and keeps going. The command exits with status 1 if any token is an error. Invalid UTF-8 stops the command before scanning.

### What the tokenizer self-check establishes

1. Lark reads the tokenizer source for the first build. Python generates C and `cc` builds the native executable.
2. That executable reads the same source. Joining the token texts must reproduce it exactly. Every significant token and its byte range must agree with the initial lexer.
3. Slop's tokens go straight into Lark's parser, skipping spaces, comments and newlines for this limited grammar. The generated C must match the first build byte for byte.

For a standalone build, `python3 -m bootstrap.lex --emit-c` prints the complete C11 source. The [native driver](driver.c) reads stdin and prints just the token kind and exclusive end offset. The Python command adds the original text, positions and JSON formatting.

## Parser bootstrap

For this optional parser comparison, Python and Lark first read the trusted compiler sources and Python emits C. The [archived runtime](legacy/parser_runtime.h) supplies the token cursor and a stream of tree nodes. The native [Slop parser](../compiler/parser.slop) reads user input directly. [Python](parse.py) reconstructs the tree from those records without asking Lark to parse the user's file.

```sh
python3 -m bootstrap.parse --check
python3 -m bootstrap.parse examples/mid.slop
printf 'fn f(a b c:u32)->u32 = a+b*c\n' | python3 -m bootstrap.parse
```

The check compares Slop's syntax trees with Lark's for the tokenizer alone and for the combined tokenizer and parser sources. Both comparisons require identical generated C.

Pass a file path or pipe UTF-8 source through stdin. Each JSON node includes `kind`, zero-based `start` and exclusive `end` byte offsets, and either `children` or the original token `text`. Errors go to stderr as JSON with a one-based line number and byte column. The parser stops at the first error. The runtime limits nested parser calls to 512.

The parser handles the syntax in the example files. Parsing does not establish correct types, prove contracts or enable arbitrary Slop programs to compile. For instance, the parser can read [the meter proposal](../examples/meter.slop), including its contract. A normal build still rejects a contract.

`python3 -m bootstrap.parse --emit-c` prints the standalone C11 parser source. Its [driver](parse_driver.c) reads UTF-8 on stdin and writes each child before its parent. The Python command turns those records into JSON.
