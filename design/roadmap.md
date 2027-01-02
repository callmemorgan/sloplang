# Sloplang roadmap

**Starting with `v0.4.0`, milestones are numbered per release (`0.4-M1`, `0.4-M2`, …).** Earlier shipped milestones (`M1–M65`, `V1–V43`, and `B1–B15`) remain below under their original headings so existing links keep working. The [seven goals](futures.md) share a small language core, and [proofs](verification.md#verified-builds) are the default for programs built with the Slop launcher.

| Start here | What to try |
| --- | --- |
| [Next release: v0.5.5 · 0.5.5-M1 to 0.5.5-M4](#next-release-v055) | Delivered on `main`: Slop runs natively on 64-bit Windows, with all eight command-line tools, saved proofs, editor servers, and a relocatable ZIP release archive. |
| [Shipped in v0.5.4 · 0.5.4-M1 to 0.5.4-M2](#shipped-in-v054) | Delivered in `v0.5.4`: faster 64-bit RISC-V text search using vector registers of any size, plus automatic runtime vector dispatch in static RISC-V release builds. |
| [Shipped in v0.5.3 · 0.5.3-M1 to 0.5.3-M3](#shipped-in-v053) | Delivered in `v0.5.3`: native builds, checked machine code, and static release archives for 64-bit RISC-V Linux. |
| [Shipped in v0.5.0 · 0.5-M1 to 0.5-M10](#shipped-in-v050) | Delivered in `v0.5.0`: full native-kernel checking, an independent Slop scalar question encoder, language uniformity and `std.sort`, transitive `slop.packages` and `slop pkg`, certified Wasm packages and binary-only component reuse, wider `--partial` proofs, compositional `V40` effects, Linux x86-64/ARM64 ELF slice libraries with `--header`, richer LSP/MCP workflows, and multi-seed `-O2`/ASan differential fuzzing. |
| [Shipped in v0.4.0 · 0.4-M1 to 0.4-M10](#shipped-in-v040) | Delivered in `v0.4.0`: CLI and macOS QoL, runtime speedups, default native-kernel checking, effect proofs, Wasm and ARM64 parity, owned map values, local packages, blind trials, and automated releases. |
| [Shipped in v0.3.0](#shipped-in-v030) | Upgrade a project, move an owned payload, or check a proof on Apple Silicon. |
| [V32a onward · Put the proofs to work](#put-the-proofs-to-work) | Time a proved loop without its overflow checks, then see what shipped for `--partial`. |
| [V33 onward · Correctness you can distribute](#make-correctness-something-you-can-distribute) | Find a gap in a contract, then follow the work toward libraries that prove themselves. |
| [M7–M12 · One report, seven goals](#milestones-after-m6) | Change a filter, check its callers, measure allocations, and handle a lost worker reply. |
| [M13–M21 · Pipelines and edits](#pipelines-and-edits) | Borrow a slice, pass a callback, and keep the first failing row. Compare three complete repairs. |
| [M22–M28 · Contracts and pattern matching](#contracts-and-pattern-matching) | Prove a generic function at concrete types and catch a misclassified payload. |
| [M29–M33 · Files and text](#files-and-text) | Copy a large file, inspect a link, and validate UTF-8 across read boundaries. |

## Next release: v0.5.5

This release adds 64-bit Windows support alongside Linux and macOS.

| Milestone | Status | What it adds |
| --- | --- | --- |
| 0.5.5-M1 · Bootstrap on Windows | Delivered on `main` | [`tools/windows.ps1`](../tools/windows.ps1) builds the compiler from the checked C seed with Zig and reproduces both generated files. All 40 examples build (36 pass and four report that process isolation isn't supported), and `slop-verify.exe` verifies all 52 saved proofs without Python or Z3. |
| 0.5.5-M2 · Files, commands, and tools on Windows | Delivered on `main` | Programs can run commands in job objects, walk folders with ignore rules, publish files atomically without replacing existing ones, and use all eight command-line tools. Junctions and symbolic links are [never followed unless requested](../bootstrap/README.md#testing-on-windows), and certified WebAssembly libraries verify without Python. |
| 0.5.5-M3 · `slop.exe` | Delivered on `main` | The [native launcher](../tools/slop_win.c) replays saved proofs, verifies certified WebAssembly libraries, and runs the command-line tools without Python. With Python 3.12+, it also supports new source proofs, WebAssembly builds, tests, coverage, packages, edits, LSP, and MCP. Windows PE/COFF machine-code proofs aren't supported yet, so native builds need `--no-verify`. |
| 0.5.5-M4 · Windows release archive | Delivered on `main` | Each release includes [`slop-VERSION-windows-x86_64.zip`](../docs/development.md#build-release-archives), which runs from any local folder and uses no symlinks. Releases now build seven archives across five runner types, and every runner must produce the exact same source archive byte for byte. |

## Shipped in v0.5.4

This release speeds up text search, counting, and scanning on 64-bit RISC-V hardware with the vector extension, including in portable static release builds.

| Milestone | Status | What it adds |
| --- | --- | --- |
| 0.5.4-M1 · Vector byte searches on RISC-V | Shipped in `v0.5.4` | Nine byte searches and counts (`find_byte`, `find_bytes`, `find_any`, `skip_any`, `skip_range`, `find_control`, `find_non_ascii`, `find_ascii_fold`, and `count_byte`) and the PCRE2 ASCII pre-check now use RISC-V vectors of any register size. [`mark_byte` and `mark_any`](../bootstrap/marks.h) also load each window once without copying short tails, and the [`skip_range` proof](../lab/prove_range.py) covers any vector length the processor grants. |
| 0.5.4-M2 · Runtime RISC-V vector dispatch | Shipped in `v0.5.4` | Portable RV64GC builds—including the static `linux-riscv64-musl` release archive—check with Linux once through `riscv_hwprobe` and `prctl` to see whether they can use vectors. When allowed, they use RVV 1.0 for byte searches, counts, marks, and the PCRE2 ASCII pre-check, while staying safe on RV64GC hardware without vectors. The [`skip_range` proof](../lab/prove_range.py) also confirms that the vector and scalar loops stop at the same offset. |

## Shipped in v0.5.3

This release makes 64-bit RISC-V Linux a full platform alongside x86-64 and ARM64.

| Milestone | Status | What it adds |
| --- | --- | --- |
| 0.5.3-M1 · Native builds on 64-bit RISC-V | Shipped in `v0.5.2` ([`b612497`](https://github.com/callmemorgan/sloplang/commit/b6124976f5b4826890d1e2f77cf948bafac3d7c4)) and `v0.5.3` | Slop bootstraps and reproduces its seed on a SpacemiT K3 board, and all 40 examples and all eight command-line tools work there. [`mark_byte` and `mark_any`](../bootstrap/marks.h) use the vector extension with registers of any size, recursion checks read the stack pointer directly, and default app builds no longer ask for `-march=native`. See the [RISC-V test notes](../bootstrap/README.md#testing-on-64-bit-risc-v). |
| 0.5.3-M2 · Verified RISC-V commands and libraries | Shipped in `v0.5.3` | `slop run`, `slop build`, and `slop lib` check the linked RV64 instructions against the source and its contracts, covering loops, borrowed byte slices, helper calls, and `--no-z3`. You can also build a library with a cross compiler and recheck it on another machine. See [how the checker follows RISC-V code](verification.md#following-risc-v-instructions). |
| 0.5.3-M3 · RISC-V release archives | Shipped in `v0.5.3` | Each release includes a static Linux RISC-V archive (`slop-VERSION-linux-riscv64-musl.tar.gz`). The release workflow [builds it with Zig](../docs/development.md#build-release-archives) and runs its programs under QEMU, along with the usual unpacked-archive tests. |

## Shipped in v0.5.0

All ten `v0.5.0` milestones (`0.5-M1` through `0.5-M10`) shipped in `v0.5.0`.

```mermaid
flowchart LR
    M1["0.5-M1 · Complete native-kernel checks & --no-z3 lift"]
    M2["0.5-M2 · Independent Slop scalar encoder"]
    M3["0.5-M3 · Language uniformity, map borrows & sort_by"]
    M4["0.5-M4 · Transitive packages, slop pkg & tooling"]
    M5["0.5-M5 · Certified Wasm packages & binary components"]
    M6["0.5-M6 · Wider --partial proofs & native baseline"]
    M7["0.5-M7 · Compositional V40 file & worker effects"]
    M8["0.5-M8 · Linux x86-64/ARM64 ELF proofs & --header"]
    M9["0.5-M9 · LSP completions/fixes/inlays & MCP upgrades"]
    M10["0.5-M10 · Multi-seed -O2/ASan fuzzing & crash sim"]
    M1 --> M2
    M1 --> M8
    M3 --> M4
    M5 --> M4
    M9 --> M4
    M3 --> M10
    M2 --> M10
```

| Milestone | Status | What shipped |
| --- | --- | --- |
| 0.5-M1 · Native-kernel completeness and `--no-z3` lift | Delivered | Routed source proofs through `build/slop-verify` across `slop lib`, regular `slop wasm` builds and rechecks, and `slop certify --recheck`, failing closed on forged witnesses or altered questions after Python checking. Extended `--no-z3` range search to lift the Bend homework set from 10/20 to 13/20 on both default and `--no-z3` routes, with every generated question accepted by both `build/slop-verify` and the Lean-proved kernel. See [verification docs](../docs/verification.md). |
| 0.5-M2 · Independent Slop scalar question encoder | Delivered | Added `--encode-unit` and `--verify-unit` to [`build/slop-verify`](../tools/native_kernel/main.slop) so scalar proof units (fixed/word integers, `Bool`, checked arithmetic, casts, division/remainder, overflow `Result` matches, contracts, and scalar recursion) can be encoded and verified directly in Slop without Python or Z3. It matches all 285 questions across the 17 supported saved proofs and fails closed with `unsupported_native_encode` for anything outside that scope. |
| 0.5-M3 · Language uniformity, owned map views, and `sort_by` | Delivered | Accepted `Ok(_)` on `Result[Unit,E]`, added local `ByteVec` methods, and added borrowing map lookups (`find`, `find_by`, `slot_at`, `contains`, `contains_by`) in `std.map`. Also allowed consuming and copyable record patterns (`match move(p) { P(a,b) => ... }`), extended disjoint slice loans to mixed read/write and row-strided slices, and added stable [`std.sort.sort_by`](../std/sort.slop) along with a refreshed bootstrap seed. |
| 0.5-M4 · Package-first tooling, transitive manifests, and `slop pkg` | Delivered | Added compiler support for transitive per-package `slop.packages` manifests—framing direct dependency digests into `package_digest`, enforcing strict per-manifest visibility, and failing closed on `package_undeclared`, `package_conflict`, and `package_cycle` (with a refreshed bootstrap seed). Added `slop pkg` (`digest`, `lock`, `check`), fixed `slop holes` on record and `_` patterns, and wired locked packages through `slop refs`, `slop holes`, `slop changes`, `slop cover`, `slop test` pass-cache invalidation, `slop lsp`, `slop mcp`, and certified Wasm bundles while refusing edits to locked packages. See [local packages](../docs/packages.md). |
| 0.5-M5 · Certified Wasm packages and binary-only component reuse | Delivered | Embedded locked package names, digests, canonical module IDs, and full `.slop` source trees inside `--certified` WebAssembly bundles, so `slop verify` can replay sibling and vendored package projects offline without original sources, Zig, or Z3. Also allowed `--component` callers to reuse verified certified components without keeping dependency sources on disk. See [libraries](../docs/libraries.md) and [local packages](../docs/packages.md#ship-a-package-in-a-certified-library). |
| 0.5-M6 · Wider `--partial` proofs and native kernel baseline refresh | Delivered | Extended `--partial` check elision to handle-using functions (`Words`, `Buffer`, and `WordMap`, while keeping helper checks), disjoint writable slices, and closed recursive groups. This raised `sts` from 44 to 51 proved functions (335 to 528 of 861 checks removed) and the 48-program cohort from 175 proved functions (3,575 checks removed) to 184 (3,947 of 8,103 checks removed). Refreshed the `--no-verify` and `--partial` native instruction baselines, keeping them separate from saved token counts, editing costs, and blind trials. See [kernel benchmarks](../benchmarks/kernels/README.md). |
| 0.5-M7 · Compositional `V40` file and worker effects | Delivered | Tracked `NewFile` ownership, borrowing, and sticky errors across helper functions, and verified symbolic-length `std.workers` chunk folds with inductive receipt accounting. Backed by runnable [staged file helper](../examples/contracts/effects/staged_helpers.slop) and [streaming worker fold](../examples/contracts/effects/worker_stream.slop) examples, plus native fault-injection and damaged-proof tests. |
| 0.5-M8 · Linux x86-64/ARM64 ELF slice libraries and `slop lib --header` | Delivered | Extended Linux x86-64 and cross-compiled/native Linux ARM64 ELF library proofs to cover borrowed byte slices, loops, helper calls, and up to eight slice ABI words, matching Apple Silicon Mach-O parity on `byte_search.slop` and `buffers.slop`. Added `slop lib --header FILE` to emit strict C11 headers with the library SHA-256 digest only after proofs succeed, verified with real C11 callers on x86-64, QEMU AArch64, and Apple Silicon. See [libraries](../docs/libraries.md). |
| 0.5-M9 · LSP completion, quick fixes, inlay hints, and MCP upgrades | Delivered | Added prefix, dot, `use` import, and `_` hole completions, structured `quickfix` code actions, and inlay hints to [`slop lsp`](../tools/lsp.md) with macOS support. For [`slop mcp`](../tools/mcp.md), added `affected` test/caller mapping in `slop_changes` and `fmt` formatting in `slop_edit`, while keeping the MCP tool schema under 3,800 characters. |
| 0.5-M10 · Continuous multi-seed `-O2`/ASan differential fuzzing and crash simulation | Delivered | Extended [`lab/test_encoder_fuzz.py`](../lab/test_encoder_fuzz.py) to configurable multi-seed differential testing across `-O0`, `-O2`, ASan/UBSan, Z3, `--no-z3`, and `build/slop-verify --verify-unit` (covering `0.5-M2` and `0.5-M3`). Added deterministic `std.sim` crash-recovery and sanitizer stress suites for owned maps and disjoint writable slices (including a fix for macOS arm64 ASan leak-detection gating), added the scheduled [differential fuzzing workflow](../.github/workflows/fuzz.yml), hardened CI `apt-get` retries, and enabled `tools.test_lsp` on `macos-15`. |

## Shipped in v0.4.0

All ten `v0.4.0` milestones (`0.4-M1` through `0.4-M10`) shipped in `v0.4.0`. For `0.4-M9`, the `codex` and `grok` rounds, the separate `v0.3.0` ergonomics trial, and the `agy` adapter and tests all landed; running `agy` live still awaits local sign-in.

```mermaid
flowchart LR
    M1["0.4-M1 · CLI, diagnostics, and macOS QoL"]
    M2["0.4-M2 · Runtime speedups and shared cache"]
    M3["0.4-M3 · Default native-kernel checks (V42b)"]
    M4["0.4-M4 · File and worker effects (V40)"]
    M5["0.4-M5 · Multi-component Wasm chains"]
    M6["0.4-M6 · ARM64 slice and loop proofs"]
    M7["0.4-M7 · Owned maps and disjoint slices"]
    M8["0.4-M8 · Local packages with digests"]
    M9["0.4-M9 · Multi-vendor blind trials"]
    M10["0.4-M10 · Automated v* tag releases"]
    M1 --> M3
    M2 --> M3
    M2 --> M4
    M3 --> M4
    M3 --> M5
    M2 --> M6
    M3 --> M6
    M2 --> M7
    M1 --> M10
    M3 --> M10
```

| Milestone | Status | Acceptance test |
| --- | --- | --- |
| 0.4-M1 · CLI, diagnostics, and macOS quality-of-life | Delivered | Require Python 3.12+ (Ubuntu 24.04 baseline) up front with a clear version error instead of a raw `SyntaxError`, and update the documented floor from 3.11+ to 3.12+. Add a read-only `slop doctor` command (behind `own_paths`, never probing untrusted project dirs) covering `slopc`, `slop-verify`, `cc`, Python 3.12+, Z3, `zig`, `SLOP_CACHE_DIR`, and every silent pass-cache disable reason (environment variables, `ulimit -f`, `#!` `cc` shims, and relative cache paths). Make `slop test` pass caching work on stock macOS without Homebrew `gfind` by moving both GNU `find -printf` (`tools/test.slop`) and the two-look timestamp check into Python 3.12+ (`lab/saved_passes.py`). Add `slop cache` (`status`, `prune`, `clear`, reusing `shared_cache.py` descriptor and owner checks, never `rm -rf`) and `slop init [DIR]`, and make `slop test` and `slop cover` check `./tests.tsv` before `examples/tests.tsv` so a new project passes out of the box. Trim `slop --help` toward 300 tokens while having `slop CMD --help` print single-command help and keeping `usage()` working; name clashing flags on conflicts; add TTY checks to pathless `slop fmt`/`slop outline`, clear missing-parent errors on `slop build -o`, installed-prefix hints (instead of `Run make check`), the 16 MiB `main(in src:[u8])` limit message with an opt-in flag and `stdin_chunk` guidance, and shell completions. Unify the version string across CLI, LSP, and MCP; add signature previews and direct save to `slop focus` and affected-test/stale-check mapping to `slop changes`; and close the four follow-ups from `4a34b082` (`tools/cover.py` launcher flags, deterministic `slop changes --json` ordering, MCP `missing_cases`, and multi-word `CC` in `tools/library.py`). |
| 0.4-M2 · Runtime speedups and cross-program proof cache | Delivered | Review and update the pinned proof models before landing out-of-line assertion failures ([`assertions.patch`](../benchmarks/bend/prototypes/assertions.patch), extending `lab/ts_heap.py` to pin `slop_fail_bytes` alongside `slop_require_bytes` and updating `lab/prove_chunks.py`) and local-copy vector growth (rebased from [`growing-vectors.patch`](../benchmarks/bend/prototypes/growing-vectors.patch) across current `bootstrap/vector.h` and sibling `&x->cap` sites, updating `lab/prove_vector.py` and `lab/prove_decimal.py`). Keep instruction and cycle measurements separate from token counts. Share module-level proofs across programs in [`lab/shared_cache.py`](../lab/shared_cache.py) to remove the `2.7×` cold-importer penalty. |
| 0.4-M3 · Default native-kernel checking (`V42b`) | Delivered | `slop check`, `slop build`, and `slop verify` check proof certificates through `build/slop-verify` (matching the Lean-proved kernel rules) instead of trusting Z3 alone. Ship `build/slop-verify` in `Makefile` `all`, `install`, and `dist` (with `tools/native_kernel/*.slop` in `RUNTIME`), include it in the pass-cache tool digest, and bump the shared proof-cache key/version (`sloplang/v2`) so older Z3-only proofs cannot be silently reused. Fuzz the Python question encoder (`lab/contracts.py`, `lab/replay_terms.py`), add earlier `--no-z3` cutoffs with exact file and line diagnostics, lift `--no-z3` from 5/17 to at least 10/17 on Bend's homework set, and reject tampered certificates or mismatched question lists. |
| 0.4-M4 · File and worker effects (`V40`) | Delivered | `slop check` verifies contracts for programs using `std.fs` staged files (`NewFile` publication and cancellation), bounded regular-file reads (`std.inspect.read_regular`), failure paths, and `std.workers` chunk folds. Reject any path that drops a staged file, ignores an unconfirmed worker reply, or promises output that a failure path skips, and state every runtime and OS assumption in the proof report. |
| 0.4-M5 · Multi-component Wasm proof composition | Delivered | Extend `--certified --component` Wasm composition from two components to chains and trees of certified libraries verified offline without sources, Zig, or Z3. Reject a one-byte instruction edit, a weakened export contract, or a stale component digest. |
| 0.4-M6 · Apple Silicon ARM64 slice and loop proofs | Delivered | Extend [`lab/arm64_proof.py`](../lab/arm64_proof.py) beyond register-only leaf functions to memory operations, loop back-edges, and calls for borrowed-slice and loop libraries (matching [`examples/contracts/byte_search.slop`](../examples/contracts/byte_search.slop) on x86-64 and Wasm). Reject a one-byte instruction edit or a weakened export contract. |
| 0.4-M7 · Owned map values and disjoint writable slice borrows | Delivered | Store, replace, and remove owned values (`Vec`, `ByteVec`, and owning records or unions) inside maps with single-drop cleanup on every path. Allow a single call to borrow two writable sub-slices of the same vector when a proof shows they cannot overlap. Reject any overlapping call, use after removal, or unproved split at compile or check time, and confirm clean ASan/UBSan runs with zero leaks. |
| 0.4-M8 · Local packages with stable identities and lockable digests | Delivered | Import local packages outside a single checkout root using explicit manifest entries, stable module identities, and content digests checked by `slopc`, `slop focus`, and proof certificates. Reject silent dependency drift, path escapes, and symlinked package roots, and verify identical builds and proof replay across two different checkout directories. |
| 0.4-M9 · Multi-vendor cold-start blind trials | Delivered | Run the frozen [cold-start blind trials](../benchmarks/trials/multivendor/README.md) with Gemini 4 Neon (`agy`) and Grok 4.7 (`grok`) alongside `gpt-6.3-astra`, plus a separate `v0.3.0` trial measuring the effect of clearer diagnostics, owning unions, and linear `NewFile` (keeping trial results separate from whole-source counts, language-only comparisons, and scripted editing costs). Kept independent of deterministic release gates. |
| 0.4-M10 · Automated multi-platform `v*` tag release pipeline | Delivered | Add a release workflow triggered on signed `v*` tags (dry-run early on `-rc` tags) after Linux and `macos-15` checks pass. Build and test `slop-VERSION-src.tar.gz` (checking cross-OS byte-for-byte identity), `linux-x86_64`, `linux-arm64`, static `linux-x86_64-musl` (via Zig), and `macos-arm64` archives—each shipping `slop-verify`—along with `api-diff.txt` and combined `SHA256SUMS`, uploading verified assets to a draft GitHub Release ready for publication. |

## Shipped in v0.3.0

The B numbers come from [Lessons from Bend](bend-lessons.md#what-we-propose). Each row describes the part that shipped. The [changelog](../CHANGELOG.md) lists changes by release.

| Step | What you can try |
| --- | --- |
| [Install and package Slop](../docs/development.md#install-slop-outside-a-checkout) · Delivered | Move an installation to a new prefix, or run [`make check-dist`](../docs/development.md#build-release-archives) to test the source and prebuilt archives outside the checkout. |
| [Upgrade a project](../UPGRADE.md) · Delivered | Preview versioned rules with `slop migrate` and [compare public APIs](../docs/development.md#compare-two-releases) across two revisions. |
| [Owning tagged unions](card.md#tagged-unions-and-records) · Delivered | Borrow a payload with `match p` or transfer it with `match move(p)`, including in a generic union. |
| [Linear staged files](../UPGRADE.md#give-each-staged-file-one-owner) · Delivered | Borrow a `NewFile` for each write. The compiler rejects any path that leaves the file open without passing it to another owner. |
| [Pinned regular files](../bootstrap/README.md#inspect-files-and-links) · Delivered | On macOS 13 and later, reject symlinks in the path and verify the file’s identity before reading. |
| [ARM64 Mach-O proofs](../docs/libraries.md#check-a-native-executable) · Delivered | On Apple Silicon, recheck the entry point of a closed command or the exports of a [scalar library](../docs/libraries.md#build-a-verified-native-library) without loading the binary. |
| B5 · [Explain an unfinished proof](../docs/verification.md#when-the-solver-gives-up) · Delivered | When `--no-z3` hits its search limit, see the [exact clause and source location](../lab/test_verified.py) that remain open. |
| B7 · [Speed up source checks](shared-cache.md) · Delivered | Reuse repeated expressions within a function and [cached proofs](../lab/shared_cache.py) across runs. [Focus revisions](../bootstrap/README.md#native-focus) use the same fast digest as the disk cache. |
| B8 · [Guard native recursion](../bootstrap/README.md#runtime-checks) · Delivered | Check how much stack space the thread has left on Linux and macOS. [Proofs still check descent](verification.md#induction-and-termination) and assume enough stack space. |
| B13 · [Swap bitwise operands](../lab/test_bit_contracts.py) · Delivered | With or without Z3, prove that `a & b` equals `b & a` for 64-bit words and find an input where `a & ~b` differs from `~a & b`. |
| [Compiler diagnostics](../bootstrap/test_diagnostics.py) · Delivered | See the expected signature at a bad call and every missing case in an incomplete match. |
| [Proof receipts](../tools/receipt.md) · Delivered | If a generated input contradicts a proof for the same function instance, `slop receipt` [withdraws the proof](../UPGRADE.md#review-recursion-and-proof-results). |
| [Multi-vendor cold-start trials](../benchmarks/trials/multivendor/README.md) · Delivered | Inspect the `gpt-6.3-astra` runs against v0.2.0 separately from whole-source counts, language-only comparisons, and editing costs. |

## Put the proofs to work

Blood [published its compiler](https://github.com/anomalyco/blood/tree/6f9339d) in December 2026. Slop can prove more about a program, but Blood gets more daily use from what it knows. It drops checks, skips tests that can't have changed and shrinks failing inputs. This campaign brings those ideas to Slop.

V32a only speeds up a native program when Slop can prove all of it. That covers the small programs in `examples/contracts/`, but when we planned these steps it covered none of the 48 others in `apps/`, `examples/`, and `tools/`. V32c through V32m let proofs speed up the parts of a program they can cover (`--partial`) and widen what gets dropped—from overflow and loop-progress checks to bounds, slice, vector, and division checks.

| Step | Acceptance test |
| --- | --- |
| V32a · [Drop proved overflow checks](verification.md#dropping-overflow-checks) · Delivered | Speed up a proved sum using C from the build driver. Match the checked build on every permitted byte pair. Break a premise and show an index check still stops the program. |
| V32b · Keep the other checks · Closed | Index checks and loop progress checks stay, even when a proof rules them out. Removing every check from six apps saved only about 2% on average. A [branch-free search](../benchmarks/README.md#what-limits-a-binary-search) spends about 19% of its time on these two with GCC, but nothing measurable when each search waits for the last. If the verifier is wrong, a program without overflow checks can print a wrong number. Without the other two, it could also read outside a slice. |
| V32c · [Drop proved checks in part of a program](verification.md#in-a-partly-verified-program) · Delivered | A proved module drops its overflow checks even when the rest of the program isn't proved. Count the bytes that differ between two files. With GCC, the checked build must run at least 1.6 times as many instructions. |
| V32d · [Find the proofs automatically](verification.md#proving-one-function-at-a-time) · Delivered | `slop build --partial app.slop` proves the functions it can and lists them. Prove one in a file that imports `std.io`, which is rejected today. If an edit breaks a proof, the program still builds and gets those checks back. |
| V32e · [Test a promise once](verification.md#proving-one-function-at-a-time) · Delivered | Add `requires a.len==b.len` to the function that counts differing bytes and call it from unproved code. The program tests the promise once per call and runs as fast as in V32c. A call with two different lengths behaves just as it does today. |
| V32f · [Use newer processors](verification.md#versions-for-newer-processors) · Delivered | A build that drops overflow checks adds another version of simple loops for AVX2 processors, and the program picks one while it runs. Both give the same answer. With [one counter for the whole input](../benchmarks/one_counter.slop), the checked build must run at least 4 times as many instructions with GCC and 2.5 times as many with Clang. |
| V32g · [Count without a contract](verification.md#counters-in-for-loops) · Delivered | A simple counter in a `for` loop drops its overflow check without a proof. Take the contract out of [the library with one counter](../benchmarks/one_counter.slop), and it still runs as fast as with its proof. A counter that can go up twice per pass keeps its check. |
| V32h · [Read CSV files faster](../apps/README.md#csv) · Delivered | `scsv` marks the commas, quotes and line ends in 64 bytes at once. The verifier learns rules for bits and proves that the marks match what a byte-by-byte loop would set. The old `scsv count` must run at least twice as many instructions on a 56 MB file. On one-digit fields, the new version stays within 10% of the old speed. |
| V32i · [Compare 64 bytes at once](../apps/README.md#awk) · Delivered | `sawk` finds commas and line ends together, with the rules for bits from V32h. With AVX2, the old version must run at least 1.7 times as many instructions to add up the third column of a 56 MB file. The verifier rejects code that skips a comma. |
| V32j · [Drop loop progress and per-check overflow checks](verification.md#proving-one-function-at-a-time) · Delivered | `--partial` now handles `state` and `alloc` effects (excluding writable slices), drops proved `while`-loop progress checks and individual overflow checks, infers simple loop invariants, and rose from 3/186 to 161/186 overflow checks dropped across the 20 kernels (plus 38/41 `while` checks). See [v0.2.0](../CHANGELOG.md#v020). |
| V32k · [Drop proved bounds, slice, vector, and division checks](verification.md#proving-one-function-at-a-time) · Delivered | `--partial` records exact C check sites for bounds, slices, `Vec.set`, `Vec.pop`, and variable `div`/`rem`, enforces `Bytes.len <= PTRDIFF_MAX`, speeds up plain `Vec` ops, and drops 168/186 overflow, 80/104 index, 17/23 slice, 7/7 `Vec.set`, 2/2 `Vec.pop`, and 2/2 `div`/`rem` checks across the 20 kernels. See [v0.2.0](../CHANGELOG.md#v020). |
| V32l · [Refresh kernel benchmarks and separate `--partial` suite](../benchmarks/kernels/README.md#native-code) · Delivered | Re-measured all 20 kernels on `168cec5f` and added a separate `benchmarks.kernels.partial_native` runner and graphic (`assets/kernels-partial.{svg,png}`), keeping `--partial` strictly separate from `--no-verify`. See [v0.2.0](../CHANGELOG.md#v020). |
| V32m · [Prove more safety checks](verification.md#proving-one-function-at-a-time) · Delivered | Run [`python3 -m lab.contract_coverage`](../lab/contract_coverage.py) with Z3 on the original 48 programs. It counts proved functions and removed check sites separately, counting imports once per program. Even functions with only bounds or division checks can benefit. |
| M45 · [Skip unchanged tests](../tools/testing.md#skip-unchanged-tests) · Delivered | Run the contract suite twice with no edits and launch nothing the second time. Edit a helper and rerun only the programs that import it. Always rerun a test that can read a file, the clock or the environment. |
| M46 · [Test contracts with generated inputs](../docs/simulation.md#test-a-contract-on-generated-inputs) · Delivered | Break a function the verifier doesn't support. Shrink the failure to a small input that still meets `requires`, then replay it with one command. Never report a passing run as a proof. |
| M47 · [End a view at its last use](../tools/focus.md#find-the-view-blocking-a-write) · Delivered | Accept a `push` after a view's last read. Still reject it if a later loop iteration, branch or proof can read that view. Compare the rule with every path through random programs. |
| M48 · [Replace a service in a test](../docs/simulation.md#replace-a-service-in-a-test) · Delivered | Run the same function with both a real clock and a fixed one. Make an in-memory file write fail and check that the old contents survive. |
| M61 · [Crash a program in a test](../docs/simulation.md#crash-a-program-in-a-test) · Delivered | Crash a job runner at every step, start it again and check that no job is silently lost and no unsafe job runs twice. Plant crash bugs and find each one with a short input that always fails the same way. Stop the real file code at every step and compare what's left on disk. |
| M63 · [Test programs that talk to each other](../docs/simulation.md#test-programs-that-talk-to-each-other) · Delivered | Run a replicated log on simulated computers that crash, lose power, get cut off and have wrong clocks. Plant bugs in it and reduce each failure to a few faults that always fail the same way. Refuse to compile a test that reads the real clock. Give the same messages to real processes and compare their answers and files. |
| M64 · [Check what several clients were told](../docs/simulation.md#check-what-several-clients-were-told) · Delivered | Check whether a service's answers can all be right when clients overlap and some calls never get an answer. Show conflicting calls in a diagram and report an inconclusive search. Test a replicated key-value store for stale reads, duplicate writes and snapshots that lose changes. |

## Make correctness something you can distribute

Can someone who receives a Slop program check what it does without trusting whoever built it? That takes three answers. Does the contract ask for the right behavior? Does the source keep that contract? Does the executable still do what the source says? This campaign covers all three. Its step numbers are provisional, and several steps can run at once.

The first goal is a small byte-search library that carries its own evidence. It grows from five programs that already have source proofs. They [read a byte](../examples/contracts/peek.slop), [read a row](../examples/contracts/row_byte.slop), [find a byte](../examples/contracts/newline.slop), [search sorted bytes](../examples/contracts/lower_bound.slop) and [print the first line](../examples/contracts/first_line.slop). The [library](../examples/contracts/byte_search.slop) now covers all five. Instead of printing the first line, it copies the line into a buffer that belongs to its caller.

| Step | Acceptance test |
| --- | --- |
| V33a · [What a contract leaves open](verification.md#what-a-contract-leaves-open) · Delivered | Show two allowed results for one input, prove there is only one, or say the search was inconclusive. Check each example without a solver, or say that it is too large to check. Say when a body fails because no result could meet its contract. |
| V33b · [Compare two versions](verification.md#comparing-two-versions) · Delivered | Accept a stricter contract. Catch a new version that promises less or asks its callers for more, and show an input that proves it. |
| V34 · [Memory reads](verification.md#reading-a-slice) · Delivered | Prove the linked `peek` and the row read. Accept equivalent instructions. Reject a shifted address, a wide read that crosses the end of the input and an extra read outside the input, even if its result is thrown away. |
| V34b · [Promises from a caller](verification.md#promises-from-a-caller) · Delivered | Export a function with a `requires` clause. Show that a caller that breaks it can get a wrong result or a trap, but can't cause an endless loop or a read outside its slices. |
| V35a · [Writable slices](card.md#writable-slices) · Delivered | Let a function write into its caller's buffer. Refuse every call in which two loans could overlap. Refuse to prove such a function until there is a rule for it. |
| V35 · [Memory writes](verification.md#writing-into-a-slice) · Delivered | Export a function that copies the first line into its caller's buffer. Prove from the finished file which bytes change, that every other byte stays the same and that the call never stops halfway. Reject a write next to the buffer, a wrong byte and a missing overlap test. |
| V36 · [Loops in linked code](verification.md#loops-in-linked-code) · Delivered | Prove `locate` for every input length, including its first state, each iteration, its progress and every exit. Reject a version that returns the last match. |
| V36b · [More kinds of loops](verification.md#loops-in-linked-code) · Delivered | Prove loops that keep a flag, step through records or compare two slices at an offset. Keep proving every loop that V36 could. |
| V36c · [Sets of characters](verification.md#what-the-checker-reads) · Delivered | Prove a check against several characters after the compiler turns it into a shift and a mask. Reject the code if any bit of the mask is wrong. |
| V37 · [Dynamic storage](../examples/contracts/README.md#update-a-field-in-an-owned-vector) · Delivered | Prove which fields change in a vector of records, and check growth, copying, moves, and cleanup under the runtime assumptions (including successful allocation). |
| V38 · [Certified Wasm components](../examples/contracts/README.md#combine-two-certified-libraries) · Delivered | Prove a caller against one standalone library’s exported contracts, check the linked instructions, and replay both proofs offline from the combined module. |
| V39 · [Programs that carry their evidence](verification.md#libraries-with-their-own-evidence) · First library delivered | Give the byte-search library to another computer. Check it there, offline, against the contract its user expects. Name everything the check still trusts. |
| V40 · Effects (planned as [0.4-M4](#v040)) | Establish what a program does with files, output, failures and workers. |
| V41 · [The trusted core](verification.md#a-proof-of-the-kernels-rules) · Rules of the proof kernel delivered | Justify the checker's basic rules without relying on the checker. The rules of the proof kernel have a proof in Lean, and a checker with that proof accepts every saved proof in the repository. Still trusted: the Python kernel itself, `slopc`, the source rules and the encoder that writes the questions. |
| V42 · [Native Slop proof kernel](../docs/verification.md#replay-saved-proofs-with-the-native-slop-kernel) · Delivered | Check a certificate against trusted questions with `build/slop-verify` alone, or run `make check-native-kernel` to rebuild questions from source with Python and replay saved proofs in Slop. |
| V43 · [Recursive functions in contracts](verification.md#recursive-functions-in-contracts) · Delivered | Let a contract use a sum, a count or another function that calls itself. Prove that it ends before anyone uses it, with Z3 and without it. Refuse a definition that no function can meet, and any claim that only holds outside its domain. |

The broader goal of checking more of Slop’s compiler and runtime in Slop remains open. The [trust boundary](proof-kernel.md) explains what the native kernel checks.

## A faster TypeScript compiler

The Slop build of `tsc` is translated from Go. We want it to check a project faster than the Go version does, and to check it again after an edit faster than a fresh run of [ts-rattle](https://github.com/pingdotgg/ts-rattle). On T3 Code's server, a full check took 7.2 seconds in Go, 6.1 in Slop with a profile-guided build and 1.6 in ts-rattle. We measured those times before M55, M59 and M54. Together, the three changes cut the longest chain of work in a check by more than half. It ran 95 billion instructions in a row before them, and 51 after the first two. M54 cuts off about another third. We don't have a plan to reach 1.6 seconds. Most of the gap comes from the work Go's checker does, so changing the language alone won't close it. With [M60](#m60-check-again-after-an-edit) and [M62](#m62-follow-a-changed-type), changing a server constant took 0.34 seconds to check. [M65](#m65-reuse-work-when-checking-an-edit) skips rechecking some callers when a function accepts more types. A change to a widely used type or an edit that introduces errors can still take longer than a fresh run of ts-rattle.

The times below are for a full check of that server on our test computer. For steps that aren't done yet, the numbers are estimates from trial builds.

| Step | Target |
| --- | --- |
| M49 · [Race the TypeScript compilers](#m49-race-the-typescript-compilers) · Delivered | Time ts-rattle, tsc-rs, Go and Slop with [one script](../tools/ts/race.py) on the same computer. |
| M50 · [Check types on several cores](#m50-check-types-on-several-cores) · Delivered | 12 seconds. It takes 11.2 with a profile-guided build. |
| M51 · [Choose what to translate](#m51-choose-what-to-translate) · Delivered | Decide between Go and tsc-rs's Rust by measuring where the time goes. We're staying with Go. |
| M56 · [Make calls and loads cheaper](#m56-make-calls-and-loads-cheaper) · Delivered | 8.8 seconds with a profile-guided build. |
| M57 · [Keep the heap at one address](#m57-keep-the-heap-at-one-address) · Delivered | 7.7 seconds with a profile-guided build. Reads and writes no longer look up where the heap is. |
| M58 · [Do less in the checker](#m58-do-less-in-the-checker) · Delivered | 6.1 seconds with a profile-guided build. Members of a class or interface are created when something reads them, and cache keys take less work. |
| M55 · [Read files in parallel](#m55-read-files-in-parallel) · Delivered | Eight copies of the program read, parse and bind the files. On the server, the busiest copy runs 3 to 5 billion instructions. A single process used to run 29 billion. |
| M59 · [Share the checking evenly](#m59-share-the-checking-evenly) · Delivered | Eight copies check the files, and a new plan gives each one roughly the same amount of work. On the server, the slowest copy runs 46 billion instructions instead of 66. |
| M60 · [Check again after an edit](#m60-check-again-after-an-edit) · Delivered | `tsc` can save the loaded project and resume from it. After a change inside one function, checking the server takes 1.6 billion instructions instead of 359. |
| M54 · [Skip more checking work](#m54-skip-more-checking-work) · Delivered | Remember more answers in the checker and skip searches that can't find anything. A full check of the server takes 252 billion instructions instead of 360. |
| M62 · [Follow a changed type](#m62-follow-a-changed-type) · Delivered | After an edit, `tsc` follows each changed name from file to file. Changing a function parameter in T3 Code's web app took 1.17 seconds to check, down from 2.56. |
| M65 · [Reuse work when checking an edit](#m65-reuse-work-when-checking-an-edit) · Delivered | Letting `isWindowsPlatform` accept `null` in T3 Code's web app now checks 4 files, down from 12. When several checks for a dropped error need the same return type, they can share that work. |

M52 and M53 are no longer separate steps. Smaller values cut memory use by about a fifth in a trial build, but they stopped saving time once the other changes were in. M56 to M58 cover cheaper text, maps and calls.

## Make proof part of the language

A program should say what it promises and carry enough information for the compiler to check those promises. The V numbers track this work alongside the existing milestones.

| Step | Acceptance test |
| --- | --- |
| V1 · [Verified builds](verification.md#verified-builds) · Delivered | Check the same tree that supplies the executable. Reject a bad caller or a changed import and preserve the last good binary. |
| V2 · [Default verification](verification.md#verified-builds) · Delivered | Require proof in native, WebAssembly and test builds. Only `--no-verify` opts out. |
| V3 · [Induction and termination](verification.md#induction-and-termination) · Delivered | Prove loop invariants, progress, and early exits. Check recursive descent and the WASI call limit. Native proofs assume enough stack space. |
| V4a · [Byte input](verification.md#byte-strings-and-bounded-quantifiers) · Delivered | Prove every access in a byte search and show that no earlier position matches. |
| V4b · [Generic data](verification.md#generic-records-and-variants) · Delivered as M34 | Check the same generic union at different payload types and widths. |
| V5 · [Owned vectors](verification.md#owned-vectors) · Delivered | Prove an append preserves earlier elements, check the allocation size, move the result and reject writes under a live view. |
| V6 · [Output contracts](verification.md#output-contracts) · Delivered | Prove the bytes written to stdout and stderr, including helper calls and early returns. State the assumptions about writes and flushing. |
| V7a · [Parallel chunks](verification.md#parallel-chunk-proofs) · Delivered | Prove a byte count across all chunks, preserve output order and reject a worker that shares writable state. |
| V7b · [Supervised processes](verification.md#supervised-chunk-results) · Delivered | Return a complete sum or identify the first unconfirmed chunk, including when a reply loses its acknowledgement. |
| V8a · [WebAssembly code proofs](verification.md#webassembly-code-proofs) · Delivered | Check the linked command and the contracts of exported scalar functions. Catch a one-value error and recheck a saved module without executing it. |
| V8b · [Native command proofs](verification.md#native-command-proofs) · Delivered | Check a Linux x86-64 command from the ELF entry point through its exit. Reject a changed instruction or a different exit status. |
| V8c · [Native library proofs](verification.md#native-library-proofs) · Delivered | Resolve an exported function in a Linux x86-64 shared library and prove its linked code for every input. Reject a one-value error or a misleading symbol table. |
| V9a · [Variable operands](verification.md#variable-operands) · Delivered | Prove multiplication at every width and reject unsafe division or remainder on the paths where the operation runs. |
| V9b · [Guarded division](verification.md#guarded-division-in-linked-code) · Delivered | Check the linked instructions for every input and report a failing pair if a missing guard lets a division trap. |
| V10 · [Cover each output](verification.md#cover-each-output) · Delivered | Reject a swap that promises only one side, and catch a command whose exit status makes its output promise meaningless. |
| V11a · [Source proof certificates](verification.md#source-proof-certificates) · Delivered | Move a proof to another checkout, check every linear integer question without solver queries and reject a missing case or a changed import. |
| V11b · [Replay without Z3](../docs/verification.md#save-and-replay-a-proof) · Delivered | Rebuild the questions using Python’s standard library and check the saved status filter proof without installing a solver. |
| V11c · [Build with a saved proof](verification.md#builds-with-a-saved-proof) · Delivered | Build and run without Z3, check the native exit instructions and refuse a binary with the wrong exit status. |
| V11d · [Linked integer checks](verification.md#linked-integer-checks) · Delivered | Check native and WebAssembly exports for every input without Z3. Report the exact value that a changed filter misclassifies. |
| V12 · [Local proof statements](verification.md#local-proof-statements) · Delivered | Prove a bound inside a block and reject a false claim at its source line. Check that the proof adds no runtime instructions. |
| V13 · [Check every pair of indices](../examples/contracts/README.md#check-every-pair-of-indices) · Delivered | Prove the linked average for every pair of unsigned 32-bit inputs. Reject a reachable trap, a cycle or a result that depends on an unused upper bit. |
| V14 · [Proof snapshots](verification.md#proof-snapshots) · Delivered | Remember the total before two transfers and the balance after the first. Prove that the second transfer preserves the total and that the snapshots add no runtime storage. |
| V15a · [Proof calls](verification.md#proof-calls) · Delivered | Check a helper before using its equation in another contract. Reject a circular dependency and recheck callers when an imported equation changes. |
| V15b · [Proofs in Focus](../tools/focus.md#see-the-helpers-in-a-proof) · Delivered | Show the equations that a contract uses. Keep private helpers in their own module and proof calls out of the executable caller list. |
| V16 · [Lemmas](verification.md#lemmas) · Delivered | Prove one fact about halving a range and use it in two functions. Verify a binary search on sorted bytes, reject a step that can stall and recheck the rounded half in linked code. |
| V17 · [Local state in linked code](verification.md#local-state-in-linked-code) · Delivered | Verify the exit of a command that makes two transfers. Prove each balance for every input to a transfer and catch a changed rule when the amount equals the available funds. |
| V18a · [Slice certificates](verification.md#slice-certificates) · Delivered | Replay a proof about indexing a borrowed window without a solver. Reject inconsistent values for a shared cell and keep distinct inputs independent. |
| V18b · [Range certificates](verification.md#range-certificates) · Delivered | Replay a proof that a loop returns the first maximum in any nonempty slice of signed readings. Reject a change that picks the last one. |
| V18c · [Ranges in linked code](verification.md#ranges-in-linked-code) · Delivered | Check that every counted pair fits and that one more would exceed the input. Verify native and WebAssembly instructions without Z3 and catch rounding errors in either direction. |
| V18d · [Byte certificates](verification.md#byte-certificates) · Delivered | Build a binary search using saved proofs on both targets. Check duplicates and empty inputs. Replay a search over arbitrary stdin bytes. |
| V19a · [Bitwise proofs](verification.md#bitwise-operations) · Delivered | Prove that clearing a mask preserves the other bits. Check every shift count and replay the proof on both targets. |
| V20 · [Return values and writes](verification.md#return-values-and-writes) · Delivered | Prove that a reader consumes exactly the matching bytes. Reject a loop test that resets its measure on each iteration. |
| V21 · [Proofs across module cycles](verification.md#proofs-across-module-cycles) · Delivered | Prove that a recursive tree reader makes progress across files. Reject a circular proof and invalidate cached results when an imported promise changes. |
| V22a · [Stored calls](verification.md#stored-functions) · Delivered | Check the preconditions of the selected function, reject a circular proof through a stored call and account for the runtime stack guard. |
| V22b · [Vectors of functions](verification.md#vectors-of-functions) · Delivered | Replace one stored function and return the previous one. Prove that every other slot is unchanged and check that the element size matches the build target. |
| V23a · [Slices in proof calls](../examples/contracts/README.md#read-a-slice-in-a-proof) · Delivered | Prove that a suffix starts at the requested byte, reject a read at the end and replay the proof without a solver. |
| V23b · [The TypeScript character reader](../apps/ts/README.md#what-the-reader-proves) · Delivered | Prove the code point and width of each valid prefix. Consume one byte on an invalid prefix. Check the generated C for the reader before building `sts`. |
| V23c · [Line breaks](../apps/ts/README.md#where-a-line-ends) · Delivered | Find the first line break from any offset. Prove every step stays in bounds and the loop terminates without missing a separator. |
| V23d · [What the scanner skips](../apps/ts/README.md#what-the-scanner-skips) · Delivered | Prove where each comment, whitespace or merge marker step ends. Check progress and bounds from any offset, including malformed input. |
| V23e · [Parser positions](../apps/ts/README.md#where-the-parser-finds-text-and-children) · Delivered | Prove that packed text spans round trip and field indices stay in their records. Preserve text beyond the 32-bit offset limit. |
| V24a · [Full-width products](verification.md#checking-division-by-five) · Delivered | Check both halves of a product. Prove all eleven position helpers in a Linux x86-64 library and reject a one-bit change to the division constant. |
| V24b · [Signed division by a constant](../examples/contracts/README.md#split-a-signed-day-count) · Delivered | Prove quotient and remainder for positive and negative day counts. Check all input words in a native library and a WebAssembly module without Z3. |
| V25a · [Trace generated C to its source](verification.md#match-generated-code-to-a-module) · Delivered | Record which module produced each range of C in a program or standalone library. Check that the ranges fit together while leaving the generated C unchanged. |
| V25b · [Proofs for selected imports](../docs/verification.md#check-selected-libraries-in-a-larger-program) · Delivered | Replay proofs for libraries and their dependencies inside a larger program. Require an explicit opt-out and name every unverified file. |
| V25c · [Check the TypeScript build](../apps/ts/README.md#what-the-build-checks) · Delivered | Require the reader and position proofs on every build. Keep the previous executable if an input changes during linking. |
| V26a · [Make a proof without Z3](../docs/verification.md#make-a-proof-without-z3) · Delivered | Create and replay fresh proofs for linear integers, Booleans and read-only integer slices. Use a fresh proof to check the linked exit instructions. |
| V26b · [Fresh range and byte proofs](../examples/contracts/README.md#build-a-byte-search-without-z3) · Delivered | Prove without Z3 that binary search finds the first byte at least as large as the key, or the end of the input. Check complete array witnesses and reuse arithmetic contradictions across branches. |
| V26c · [Prove the reader from source](../examples/contracts/README.md#prove-the-typescript-reader-from-source) · Delivered | Generate fresh proofs for the TypeScript reader on both word sizes without Z3. Check all 336 obligations across 20 functions. |
| V27a · [Prove a build from source](../docs/verification.md#build-without-z3-or-a-saved-proof) · Delivered | Construct and replay a fresh proof in memory for native builds, Wasm, libraries and test programs. Reject a changed source file or incomplete proof before publishing. |
| V27b · [Local counterexamples](../docs/verification.md#read-a-counterexample-without-z3) · Delivered | Show failing inputs without Z3. Check possible helper results against their bodies and distinguish a loop state from a program input. |
| V27c · [Prove edits without Z3](../tools/focus.md#prove-edits-without-z3) · Delivered | Reject a broken UTF-8 edit and prove its repair in one Focus session. Keep the file unchanged and prevent a build from accepting draft evidence. |
| V28a · [Sequential output](verification.md#output-certificates) · Delivered | Prove the bytes written to stdout and stderr without Z3. Check the first-line example, an echo loop and a report with decimal numbers. Reject a missing newline. |
| V28b · [Vector certificates](verification.md#vector-certificates) · Delivered | Check moves, views, updates and every element of a countdown without Z3. Replay the storage arithmetic at both pointer widths. Reject a push past the allocation limit. |
| V28c · [Byte count certificates](verification.md#byte-count-certificates) · Delivered | Prove rollback, leaf counts and termination across three files without Z3. Check exact counts for every saved witness and reject an impossible count as evidence of a restrictive contract. |
| V28d · [Product certificates](verification.md#product-certificates) · Delivered | Prove all four multiplication policies at both word widths. Check the linked area function on Linux x86-64 and WebAssembly without Z3. Find a concrete mismatch if the product becomes a sum. |
| V28e · [Division certificates](verification.md#division-certificates) · Delivered | Prove the quotient and remainder for all ten integer types without Z3. Check the linked `divide_or` function on Linux x86-64 and WebAssembly. Catch a missing guard or a wrong fallback. |
| V28f · [Parallel certificates](verification.md#parallel-certificates) · Delivered | Prove and run all 41 contract cases without Z3. Check worker preconditions, output order and confirmation. Reject a total based on an unconfirmed reply. |
| V29a · [64-bit overflow checks](verification.md#unsigned-64-bit-multiplication) · Delivered | Link a standalone WebAssembly module without a wide multiplication helper. Verify a handwritten limit check, saturation, a fallback and wrapping on both WebAssembly and Linux x86-64. |
| V29b · [Optimized overflow checks](verification.md#how-the-compiler-checks-a-product) · Delivered | Verify unsigned saturation at every width. Check two combined bounds and report a failing input when a strict comparison becomes inclusive. |
| V29c · [Signed products](verification.md#signed-products-in-the-linked-code) · Delivered | Prove signed saturation, wrapping and overflow handling with both proof modes. Reject wrong sign bits, missing return paths and incompatible binaries. |
| V30a · [Exact export results](verification.md#exact-export-results) · Delivered | Prove that each supported scalar export returns the same value as its source on every input. Accept equivalent instructions. Reject a changed answer that still meets the written contract. |
| V30b · [Structured helper values](../examples/contracts/README.md#check-a-retry-delay-through-two-helpers) · Delivered | Follow a parser's result and an optional delay through a scalar export. Reject a stale result at 60 seconds and show that unused payloads cannot affect the answer. |
| V30c · [Exit status from the body](../docs/libraries.md#check-the-exit-status-when-a-contract-allows-a-choice) · Delivered | Check the actual exit byte when the contract permits several answers. Reject a stale binary after a helper changes, including on a cache hit. |
| V31k · [Whole-word slices](verification.md#whole-word-slices-in-translated-programs) · Delivered | Prove growth, appends, copies and swaps for elements of every width at once. Reject a move that loses an element and a capacity that grows too slowly. |
| V31j · [Packed bytes](verification.md#packed-bytes-in-translated-programs) · Delivered | Prove that the target of a copy gets every original source byte, even when the ranges overlap. Show that an append changes nothing else. Reject a read past the end of the heap and a loop that stops early. |
| V31i · [Slice offsets](verification.md#slice-offsets-in-translated-programs) · Delivered | Prove a byte read through a checked offset. Replay the slice arithmetic in every Go translation and reject a call that confuses length with capacity. |
| V31h · [Byte offsets](../examples/contracts/README.md#convert-element-positions-to-byte-offsets) · Delivered | Follow a chain of index bounds through multiplication without Z3. Find an overflowing input when a comparison is missing. |
| V31g · [WebAssembly libraries](../docs/libraries.md#build-a-verified-webassembly-library) · Delivered | Export a public function without a `main` or WASI host. Check every exported result against the source. Reject unexpected imports, extra functions and stale code. |
| V31f · [Heap and stack limits](verification.md#heap-and-stack-limits) · Delivered | Prove that an exact fit succeeds and an oversized request stops before the cursor moves. Replay the range proof against the C in every translated build. |
| V31e · [Runtime assertions](verification.md#runtime-assertions) · Delivered | Reject a false assertion before building and keep its runtime check when verification is disabled. Replay saved native and WebAssembly proofs. |
| V31d · [Map iteration after cleanup](verification.md#map-iteration-after-cleanup) · Delivered | Resume an iteration after a million cleanups with constant stack space. Check that the saved position stays on the same side of each surviving entry. |
| V31c · [Map lookup and deletion](verification.md#map-lookup-and-deletion) · Delivered | Find an inserted key after collisions and wraparound. Preserve access to the remaining keys after deletion and leave no occupied slots after a sparse clear. |
| V31b · [Map growth and memory reuse](verification.md#map-growth-and-memory-reuse) · Delivered | Prove that a full map can make room for another entry within the capacity limit and with enough heap space. Check the order of surviving entries and the size of recycled blocks. |
| V31a · [Map writes in the translated runtime](verification.md#map-writes-in-the-translated-runtime) · Delivered | Check entry widths, table slots and clearing writes under the map layout assumptions. Detect an empty entry with no storage or an access to an absent table. |

[Try a small edit](../tools/focus.md#prove-a-generic-variant) that breaks a contract at one integer width and leaves the other intact.

[How we judge progress](#how-we-judge-progress) · [All shipped milestones](#delivered-work) · [Language card](card.md#native-compiler) · [Open design questions](feature-map.md)

## Milestones after M6

M7 and M8 address independent questions that meet in the same report. After checking its storage in M10, we tried two independent ways to extend it with shared history and supervised workers.

```mermaid
flowchart LR
    E["M7 · Callback effects"] --> P["M9 · One-pass pipelines"]
    B["M8 · Verified boundaries"] --> P
    P --> L["M10 · Cleanup proofs"]
    L --> S["M11 · Shared snapshots"]
    L --> W["M12 · Supervised workers"]
```

We use [one shared report](futures.md#one-change-seven-designs) to test these milestones. Given unsigned status codes and durations, keep only 500 through 599. Return the durations in order or compute their checked sum. The public entry must handle 600. Keep the specification fixed when testing repairs.

| Milestone | Status | What would count as success |
| --- | --- | --- |
| M7 · Precise callback effects | [Delivered](#m7-check-callback-effects-at-each-call) | A pure callback can pass through a reusable helper without requiring allocation or mutation. A collector still declares its effects. A printing callback fails in a pure context. Focus explains why. |
| M8 · Verified module boundaries | [Delivered](#m8-validate-a-status-at-the-module-boundary) | A module controls construction of a validated status. Prove that callers validate it and that the public filter excludes 600. Reject an attempt to forge the value. |
| M9 · One-pass pipelines | [Delivered](#m9-run-a-report-in-one-pass) | Reuse one filter for collection and summation. Preserve order and the first error. Show the sum takes one pass without an intermediate list. Measure actual allocations separately from effect permissions. |
| M10 · Ownership and cleanup proofs | [Delivered](#m10-check-the-reports-storage-and-cleanup) | Prove that the report's borrowed view stays inside its loop and each temporary buffer is released once, including on early exits. Identify the assumptions about the runtime. |
| M11 · Shared snapshots | [Delivered](#m11-keep-old-reports-available) | Compare opt-in snapshots, copying and replay for a single correction and a full refilter. Measure retained memory before and after releasing old versions. |
| M12 · Supervised workers | [Delivered](#m12-run-the-report-on-supervised-workers) | Transfer owned batches to long-lived workers. Interrupt a worker after publication and before its reply. Keep the sibling's result, flag the uncertain outcome and prevent double counting. |

The [verifier plan](lab.md#build-order) tracks a separate question. Which parts of a running program can we prove? A feature may work in the native compiler while its proof remains open.

## Beyond the first report

### Pipelines and edits

The [same report](../examples/pipeline.slop) now runs on a whole vector or a borrowed range. A caller can keep an error's original row without building an intermediate list.

```mermaid
flowchart TD
    P["M9 · One-pass report"] --> C["M13 · Scoped lambdas"]
    C --> F["M15 · Filter and fold"]
    A["M14 · Arithmetic policies"] --> F
    A --> V["M16 · Arithmetic contracts"]
    F --> S["M17 · Borrowed slices"]
    S --> T["M18 · Copy bounds"]
    S --> I["M19 · Prove the first element"]
    V --> I
    I --> G["M20 · Measure a repair"]
    B["M8 · Verified boundaries"] --> G
    F --> R["M21 · Keep the error row"]
```

[The latest measurements](../benchmarks/README.md#from-m6-to-m33) separate compiler size, language choices and editing cost. [The repair measurement](#m20-measure-a-complete-repair) includes failed attempts, diagnostics and a final proof. The tasks and proposals were scripted. Whether models solve unfamiliar tasks more reliably is an [evaluation question](#how-we-judge-progress). In the [first blind trials](../benchmarks/trials/README.md) they did not.

### Contracts and pattern matching

[Focus](../tools/focus.md#prove-an-edit) checks a restricted part of the language. [M25](#m25-prove-the-checked-fold) uses a separate proof job for two generated loops. [M34](#m34-prove-generic-variants) brings generic function proofs and custom variants together.

```mermaid
flowchart TD
    I["M19 · Slice queries"] --> O["M22 · Optional results"]
    T["M18 · Copy bounds"] --> O
    O --> G["M23 · Generic calls"]
    G --> N["M24 · Signed arithmetic"]
    V["M16 · Arithmetic contracts"] --> N
    V --> F["M25 · Prove the checked fold"]
    S["M17 and M21 · Slices and rows"] --> F
    O --> M["M26 · Bind a match result"]
    M --> X["M27 · Match expressions"]
    X --> U["M28 · Custom variants"]
    G --> A["M34 · Generic variants"]
    U --> A
```

### Files and text

The [file inspection helpers](../bootstrap/README.md#inspect-files-and-links) work on Linux and on macOS 13 and later, and the [text examples](../GUIDE.md#validate-utf-8-once) also run on WebAssembly. File inspection and text validation are separate choices—a program can always work directly with bytes.

```mermaid
flowchart TD
    D["M29 · Bounded file copy"] --> P["M30 · Check publication"]
    D --> I["M31 · Inspect files and links"]
    I --> T["M32 · Validated text"]
    T --> U["M33 · Streaming UTF-8"]
```

### Decision tests

| Milestone | Status | Decision test |
| --- | --- | --- |
| M13 · Scoped lambdas | [Delivered](#m13-pass-a-scoped-lambda) | Capture a threshold in the report. Check effect bounds, cleanup on early exits and the absence of heap allocations for captures. |
| M14 · Recoverable arithmetic | [Delivered](#m14-handle-integer-overflow) | Let a checked sum return an error on overflow. Test every integer width and keep error handling visible. |
| M15 · Filter and fold | [Delivered](#m15-feed-a-filter-directly-to-its-consumer) | Feed a filter directly to a checked fold. Keep a single pass, observable callback order, original error positions and a bounded loan. |
| M16 · Arithmetic contracts | [Delivered](#m16-prove-what-happens-on-overflow) | Prove when an unsigned sum succeeds. Find a concrete counterexample when a contract rules out a possible overflow. Replay the proof after a code change. |
| M17 · Typed input slices | [Delivered](#m17-borrow-a-typed-slice) | Run the sum over a borrowed range of a vector. Keep the owner live, reject conflicting access and make bounds failures predictable. |
| M18 · Copy constraints | [Delivered](#m18-check-copy-at-specialization) | Let a generic helper state that its argument type can be copied. Reject an owner or a hidden handle before entering the helper. |
| M19 · Prove the first element | [Delivered](#m19-prove-the-first-element) | Specify the empty and nonempty cases of a read-only query. Reject an invalid read and show an input that distinguishes first from last. |
| M20 · Measure a complete repair | [Delivered](#m20-measure-a-complete-repair) | Fix a filter across imports under a fixed contract. Count queries, diagnostics, metadata and retries. Reproduce a failing edit and a clean repair. |
| M21 · Label errors on demand | [Delivered](#m21-label-errors-on-demand) | Attach a row to the first overflow. Measure how much work happens on successful rows and keep stack protection on indirect calls. |
| M22 · Prove an optional result | [Delivered](#m22-prove-an-optional-result) | Check the empty and nonempty cases using `None` and `Some`. Reject the wrong case or the wrong payload. State which element types the proof covers. |
| M23 · Check generic instances | [Delivered](#m23-check-generic-instances) | Use one contracted body with several concrete types. List every checked instance. Reject an unused target and show which instance failed after an edit. |
| M24 · Prove signed arithmetic | [Delivered](#m24-prove-signed-arithmetic) | Check both ends of the signed range, including negative operands. Compare native behavior with proofs and check minimum-value corner cases. |
| M25 · Prove the checked fold | [Delivered](#m25-prove-the-checked-fold) | Check the sum and the first failing row for borrowed input of arbitrary length. Tie the proof to the generated loops. |
| M26 · Bind the result of a match | [Delivered](#m26-bind-the-result-of-a-match) | Use a match to initialize a local. Evaluate the subject once, run only the chosen arm and preserve cleanup, effects and type checks. |
| M27 · Use a match inside an expression | [Delivered](#m27-use-a-match-inside-an-expression) | Pass a match directly to a function. Preserve left-to-right evaluation, short-circuiting, borrowing and cleanup. |
| M28 · Prove custom variants | [Delivered](#m28-prove-custom-variants) | Check a contract over a user-defined tagged union. Report the failing case and payload, cover grouped labels and distinguish imported types. |
| M29 · Copy a file in bounded memory | [Delivered](#m29-copy-a-file-in-bounded-memory) | Stream binary data to a new file. Protect existing destinations, surface write and close failures and measure memory as the input grows. |
| M30 · Check publication and cleanup | [Delivered](#m30-check-publication-and-cleanup) | Check the conditions for publishing a staged file. Cover short writes, early exits, failure after publication and repeated calls through an alias. |
| M31 · Inspect files and links | [Delivered](#m31-inspect-files-and-links) | Read a regular file in chunks without following a final symlink. Return a link target as bytes on request. Distinguish a missing file from an entry of the wrong kind. |
| M32 · Validate UTF-8 once | [Delivered](#m32-validate-utf-8-once) | Distinguish arbitrary bytes from checked text. Report the first invalid sequence and reject slices that split a code point. |
| M33 · Validate a stream of UTF-8 | [Delivered](#m33-validate-a-stream-of-utf-8) | Split a multibyte sequence anywhere. Carry only the information needed for up to three continuation bytes, report the original error offset and catch unfinished input at EOF. |
| M34 · Prove generic variants | [Delivered](#m34-prove-generic-variants) | Check a user-defined generic union at two widths. Reject a faulty payload at one width, keep type identities separate across modules and replay the same counterexample after an edit. |
| M35 · Parse TypeScript | [Delivered](#m35-parse-typescript) | Match TypeScript's tree, positions, flags and syntax errors on its own test files. Recover from damaged input without stopping. |
| M36 · Bind TypeScript | [Delivered](#m36-bind-typescript) | Match TypeScript's scopes, symbols, control flow graph and binding errors on the same files. Show that the comparison catches deliberate mistakes. |
| M37 · Work with bits | [Delivered](#m37-work-with-bits) | Compare every operator with exact arithmetic at every integer width. Stop on a shift count that is out of range. |
| M38 · Return a value and change an argument | [Delivered](#m38-return-a-value-and-change-an-argument) | Compare random expressions with an interpreter that runs them left to right. Update the caller on every exit. |
| M39 · Let modules import each other | [Delivered](#m39-let-modules-import-each-other) | Load a cycle from any starting file. Keep visibility, layout and reuse checks unchanged. |
| M40 · Store functions in data | [Delivered](#m40-store-functions-in-data) | Hold a function in a record, union, vector and local. Reject captures, effects outside the type and unbounded recursion. |
| M41 · Translate the TypeScript compiler | [Delivered](#m41-translate-the-typescript-compiler) | Match the Go compiler's errors, JavaScript, declarations and source maps on TypeScript's own tests and on a large real project. |
| M42 · Speed up the translated compiler | [Delivered](#m42-speed-up-the-translated-compiler) | Keep every output file the same as Go's. Cut the time and memory needed to check a large real project. |
| M43 · Build TypeScript projects incrementally | [Delivered](#m43-build-typescript-projects-incrementally) | Run the same series of builds with both compilers. Keep the printed text and every file the same as Go's after each one. |
| M44 · Bundle an app with a translated esbuild | [Delivered](#m44-bundle-an-app-with-a-translated-esbuild) | Translate a second large Go program with the same tool. Write the same bundles as Go for a large real app. |
| M49 · Race the TypeScript compilers | [Delivered](#m49-race-the-typescript-compilers) | Time ts-rattle, tsc-rs, Go and Slop on the same files and the same computer with one script. |
| M50 · Check types on several cores | [Delivered](#m50-check-types-on-several-cores) | Split the work between copies of the program. Keep every message and output file the same as Go's. |

## How we judge progress

The same seven questions apply across releases. Check the first four at each milestone and the remaining three as those capabilities develop. Record what was tested, proved, assumed or left open. Keep failures visible even when another measure improves.

| Goal | Evidence to collect |
| --- | --- |
| [1. Standalone source](futures.md#1-standalone-source) | Give models a short language card and unfamiliar tasks without Focus. Track first-pass success, reading accuracy and total tokens. Keep whole-file size and syntax-only comparisons separate. |
| [2. Compiler-guided editing](futures.md#2-compiler-guided-editing) | Compare repairs with and without Focus. Charge every query, diagnostic and retry. Reject stale edits and compare both success and error results with clean builds. |
| [3. Verified components](futures.md#3-verified-components) | Freeze contracts. Try invalid callers, weakened guarantees and unsupported constructs. Report the exact scope of each proof, including unknown results. |
| [4. Native systems](futures.md#4-native-systems) | Compare with Rust and C++ loops that perform the same checks. Measure time, allocations, copies, peak memory and code size on success and failure. |
| [5. Functional pipelines](futures.md#5-functional-pipelines) | Compare with a handwritten loop. Check effect order, intermediate storage, the first failure and the cost of specializing more callbacks. |
| [6. Persistent values](futures.md#6-persistent-values) | Check that previous versions keep their values. Find when sharing saves work and when it retains too much storage. |
| [7. Supervised workers](futures.md#7-supervised-workers) | Check queue bounds, cancellation, lost replies and duplicate publication. Compare ordered results with a serial run. |

The report is a public example. Reserve unseen tasks for the [model evaluation](lab.md#tests-that-could-change-the-design). Its target of 25% fewer median tokens for verified generation and repair also requires maintaining solve rates and reading accuracy. Our local checks alone do not establish that result.

## Delivered work

Milestone IDs stay fixed when priorities change. The [changelog](../CHANGELOG.md#unreleased-on-main) records what shipped. The table links each milestone to an example or a check.

| Milestone | Evidence on main |
| --- | --- |
| M1 | [Reuse native work across imports](building-slop.md#check-a-build-against-a-clean-process) |
| M2 | [Reuse proofs after a checked edit](verification.md#when-a-proof-can-be-reused) |
| M3 | [Preview a new case across files](../tools/focus.md#add-a-reply-case) |
| M4 | [Explain which view blocks a write](../tools/focus.md#find-the-view-blocking-a-write) |
| M5 | [Count inventory with a typed ordered map](../examples/README.md#count-inventory) |
| M.Stable | [Stability review](stability.md) and [second review](review-wave2.md) |
| M6 | [Pass owned buffers through a bounded queue](#m6-send-owned-data-through-a-bounded-queue) |
| M7 | [Check callback effects at each call](#m7-check-callback-effects-at-each-call) |
| M8 | [Validate a status at the module boundary](#m8-validate-a-status-at-the-module-boundary) |
| M9 | [Run a report in one pass](#m9-run-a-report-in-one-pass) |
| M10 | [Check the report's storage and cleanup](#m10-check-the-reports-storage-and-cleanup) |
| M11 | [Keep old reports available](#m11-keep-old-reports-available) |
| M12 | [Run the report on supervised workers](#m12-run-the-report-on-supervised-workers) |
| M13 | [Pass a scoped lambda](#m13-pass-a-scoped-lambda) |
| M14 | [Handle integer overflow](#m14-handle-integer-overflow) |
| M15 | [Feed a filter directly to its consumer](#m15-feed-a-filter-directly-to-its-consumer) |
| M16 | [Prove what happens on overflow](#m16-prove-what-happens-on-overflow) |
| M17 | [Borrow a typed slice](#m17-borrow-a-typed-slice) |
| M18 | [Check Copy at specialization](#m18-check-copy-at-specialization) |
| M19 | [Prove the first element](#m19-prove-the-first-element) |
| M20 | [Measure a complete repair](#m20-measure-a-complete-repair) |
| M21 | [Label errors on demand](#m21-label-errors-on-demand) |
| M22 | [Prove an optional result](#m22-prove-an-optional-result) |
| M23 | [Check generic instances](#m23-check-generic-instances) |
| M24 | [Prove signed arithmetic](#m24-prove-signed-arithmetic) |
| M25 | [Prove the checked fold](#m25-prove-the-checked-fold) |
| M26 | [Bind the result of a match](#m26-bind-the-result-of-a-match) |
| M27 | [Use a match inside an expression](#m27-use-a-match-inside-an-expression) |
| M28 | [Prove custom variants](#m28-prove-custom-variants) |
| M29 | [Copy a file in bounded memory](#m29-copy-a-file-in-bounded-memory) |
| M30 | [Check publication and cleanup](#m30-check-publication-and-cleanup) |
| M31 | [Inspect files and links](#m31-inspect-files-and-links) |
| M32 | [Validate UTF-8 once](#m32-validate-utf-8-once) |
| M33 | [Validate a stream of UTF-8](#m33-validate-a-stream-of-utf-8) |
| M34 | [Prove generic variants](#m34-prove-generic-variants) |
| M35 | [Parse TypeScript](#m35-parse-typescript) |
| M36 | [Bind TypeScript](#m36-bind-typescript) |
| M37 | [Work with bits](#m37-work-with-bits) |
| M38 | [Return a value and change an argument](#m38-return-a-value-and-change-an-argument) |
| M39 | [Let modules import each other](#m39-let-modules-import-each-other) |
| M40 | [Store functions in data](#m40-store-functions-in-data) |
| M41 | [Translate the TypeScript compiler](#m41-translate-the-typescript-compiler) |
| M42 | [Speed up the translated compiler](#m42-speed-up-the-translated-compiler) |
| M43 | [Build TypeScript projects incrementally](#m43-build-typescript-projects-incrementally) |
| M44 | [Bundle an app with a translated esbuild](#m44-bundle-an-app-with-a-translated-esbuild) |
| M49 | [Race the TypeScript compilers](#m49-race-the-typescript-compilers) |
| M50 | [Check types on several cores](#m50-check-types-on-several-cores) |
| M51 | [Choose what to translate](#m51-choose-what-to-translate) |
| M56 | [Make calls and loads cheaper](#m56-make-calls-and-loads-cheaper) |
| M57 | [Keep the heap at one address](#m57-keep-the-heap-at-one-address) |
| M58 | [Do less in the checker](#m58-do-less-in-the-checker) |
| M55 | [Read files in parallel](#m55-read-files-in-parallel) |
| M59 | [Share the checking evenly](#m59-share-the-checking-evenly) |
| M60 | [Check again after an edit](#m60-check-again-after-an-edit) |
| M54 | [Skip more checking work](#m54-skip-more-checking-work) |
| M62 | [Follow a changed type](#m62-follow-a-changed-type) |
| M65 | [Reuse work when checking an edit](#m65-reuse-work-when-checking-an-edit) |

### M65. Reuse work when checking an edit

Changing a function from `f(x: string): boolean` to `f(x: string | null): boolean` doesn't have to make the checker revisit every caller. Any string that worked before still works, and the result is still a boolean. The Slop build of `tsc` uses that shortcut for simple calls through named imports. It still rechecks overloads, callbacks, inferred return types, earlier errors and uses of the function as a value. It also recognizes an immediate undo. If you edit a caller in between, it checks the narrower type again.

When you add a plain comment at the end of a TypeScript file, `tsc` can reuse the old syntax tree as long as the statements, their positions and the weight Go assigns to that file stay the same. It still reads the file and records the edit, and a directive like `@ts-expect-error` still gets the usual check.

[M62](#m62-follow-a-changed-type) tries different ways to reach an error because Go can drop one while reporting another message. Several of those runs start by working out the same function's return type, so one checker now does that work once. Each run then continues in its own copy, so the types it looks up can't affect the others. Independent starting points can also run at the same time. After an edit, `tsc` uses the way Go assigns files to checkers to skip pairs that can't run together on this edit.

If many files import a name that disappears, those extra runs can take more work than a full check. In that case `tsc` can keep the parsed project and check all of its files together again. That way each worker can reuse the library types it works out for the first file. Some edits that introduce errors can still take longer than a fresh check, and the [known differences from Go](#known-differences-from-go) still apply.

We timed three edits in T3 Code's web app. Before the last two edits, we renamed `setDraftThreadContext` so the project already had 39 errors.

| Edit | Before M62 | M62 | M65 | Fresh ts-rattle |
| --- | ---: | ---: | ---: | ---: |
| Let `isWindowsPlatform` take `null` | 5.71 s | 2.58 s | 0.47 s | 2.15 s |
| Add a comment at the end of `BranchToolbar.tsx` | 4.41 s | 6.50 s | 0.10 s | 2.26 s |
| Add an export to `AddProjectToMachineDialog.tsx` | 3.64 s | 5.80 s | 5.19 s | 1.96 s |

Each time is the median of three edits. We rotated which build ran first, used `TS_STATE` for the Slop builds, and timed the undos separately. The machine was busy, so compare the times within each row. The comment needed no type checks, while the new export still required checking 22 files and ran slower than both the build before M62 and a fresh ts-rattle run.

Letting `isWindowsPlatform` accept `null` checked 4 of 7,017 files, down from 12 with M62. On the server, adding a field to `ServerConfig` still reached 1,012 of 4,474 files.

We repeated eight edits that introduced errors and were slow with M62. M65 shortened the longest chain of work in all eight. Renaming an export in `src/state/assets.ts` ran 32.4 billion instructions in a row, down from 121 billion, compared with 35.7 billion for a full first check. Six of the eight edits had shorter chains than a full first check. Compared with the version before M62, five improved and three still ran 6–14% more instructions in a row. These counts do not measure elapsed time or total work.

### M62. Follow a changed type

Suppose you add a field to `Draft`. With [a saved project](#m60-check-again-after-an-edit), `tsc` checks the files that import `Draft`. If one exports a function that returns a `Draft`, it also checks the files that import that function. If another uses `Draft` only inside a function and its exports stay the same, the search stops there. When the return type is inferred, `tsc` follows the names in the type the checker found.

| Edit in T3 Code | Files checked | Before M62 | With M62 |
| --- | ---: | ---: | ---: |
| Change `DEFAULT_PORT` on the server | 2 of 4,474 | 3.48 s | 0.34 s |
| Let `isWindowsPlatform` in the web app take `null` | 12 of 7,017 | 2.56 s | 1.17 s |

These are median times for three edits and three undos with `TS_STATE`. In a separate test of 90 edits to exported types and values, 67 required checking at most ten files. The largest change reached 279. In another test, adding one field to the widely used `ServerConfig` meant checking 1,012 files.

For a large change, one checker starts with the most expensive files. It can then [make copies of itself](../bootstrap/README.md#copies-of-a-program) that already know many of the same types. If the next files look likely to take more than two fifths of the project's work early in a check, `tsc` can save time by checking all the files that use them in parallel.

Errors can depend on the order of the files. For example, while writing one message, Go can look up a type for the first time and drop another error it finds in the process. The Slop build records where the checker needed types for messages. It tries those places with fresh checkers and falls back to a full check or Go's way of dividing the files if an error could disappear.

**An edit that introduces errors can cost more than a full check.** In the slowest of the 90 edits, renaming an export in `src/state/assets.ts` meant checking just 20 files in the web app. Even so, the fresh checkers had to work out library types over and over. The longest chain of work reached 121 billion instructions, about 3.5 times the 35 billion for a full first check. These are instruction counts. Elapsed time also depends on how busy the machine is.

#### Known differences from Go

M62 matched Go on all 12,976 TypeScript test files, all 40 T3 Code projects and 16,483 randomly generated projects. Reviewers also built 2,668 cases to look for mistakes. **18 differed**, both before and after M62.

- **11 changed only the message.** Nine put union members in a different order. One printed a different type for a recursive JavaScript generator and one for a loop variable.
- **5 reported extra errors** about nulls or missing properties in loops in files that import each other.
- **2 missed an error.** One missed a possibly null loop variable. The other missed an invalid assignment between deeply nested generic types (`TS2322`) after a comment edit and exited successfully.

Three of the union cases differed even on a fresh check. The other 15 differed only after resuming. For a final check, unset `TS_STATE` and pass the same explicit checker count to both builds, such as `--checkers 4`. Fresh checks with matching counts agreed in all 18 cases.

With [M65](#m65-reuse-work-when-checking-an-edit), 9 of those 18 cases now match Go, including the one that used to pass after missing `TS2322`. Of the 9 that still differ, 8 change only the message and one misses a possibly null loop variable. That last case still reports other errors. Three of the union cases differ on the first check. The other six differences occur only after resuming.

### M54. Skip more checking work

Go's checker answers many questions more than once. Before building anything, we counted how often that happens on T3 Code and how much each answer costs. Several of our ideas come from ts-rust and ts-rattle, two other ports of the same compiler that remember a lot more. Next, we tried each idea in a small Go version. Here are the ones we kept and what each saves in Go with one checker:

| What the checker does now | `apps/server` | `apps/web` |
| --- | ---: | ---: |
| When inferring types from one object to another, it saves the steps for next time and skips searches that found nothing before | 11.2% | 5.1% |
| When a type picks a union member by its tag, it compares only the tag instead of the whole member | 5.5% | none |
| When finding a variable's type at a given point, it skips assignments and conditions that can't affect that variable | 3.9% | 5.8% |
| When comparing two objects, it steps through both property lists in order because the names are mostly in the same places | 1.6% | 6.4% |
| It checks first whether a type can be simplified at all | 2.8% | 3.3% |
| It works out the attributes of `<div>` once instead of for every `<div>` | none | 1.9% |
| It skips work for editor suggestions, which `tsc` never prints | 1.1% | 1.2% |
| Everything together, with some smaller changes | 26.5% | 24.2% |

The Slop build saves about as much:

| Billions of instructions in a full check | Before | Now | Go | ts-rattle |
| --- | ---: | ---: | ---: | ---: |
| `apps/server` | 360 | 252 | 394 | 51 |
| `apps/server`, in a row | 59 | 38 | | |
| `apps/web` | 345 | 264 | 262 | 38 |
| `apps/web`, in a row | 41 | 32 | | |

The rows marked "in a row" show the longest chain of work, which decides how long you wait when enough processors are free. We'll add times when our test computer is quiet.

Remembering an answer is only safe if nothing can change it. A second reviewer tried to break each idea. Five of the first versions printed wrong errors on small programs. Neither T3 Code nor TypeScript's own test files caught any of them. In one case, a function returned early for both kinds of a union, and a loop after it used a property that no longer exists there. We fixed two of those ideas, used another version of the third and dropped the other two. Those small programs are now [part of our tests](../tools/ts/testdata/shortcuts). The output matches Go's across all 12,976 of TypeScript's test files, all 40 of T3 Code's projects and 720 random programs.

### M60. Check again after an edit

Most checks follow a small edit, and nearly everything the last check found is still true. If `TS_STATE` names a folder, `tsc` saves its memory there after a check: the syntax trees, the errors, what each file shows to others and which files use which. The next run maps that memory back in at the same address instead of loading the project again.

First it has to find out what changed. The saved state lists every question the last run asked the disk, about 28,000 for T3 Code's server: which files exist, what they contain and what each folder holds. The next run asks all of them again. If every answer is the same, it prints the saved errors. If source files were changed or added, it parses those and carries on. Anything else, such as a changed setting or a deleted file, leads to an ordinary run.

Then it has to find out which errors an edit can change. Go's `incremental` option compares the declarations of a changed file before and after the edit. If they differ, it checks every file that uses the module, even through other files. That misses some changes. The functions `f = () => c ? 1 : 2` and `f = (): 1 | 2 => c ? 1 : 2` have the same declaration, but `let x = f()` can only be assigned another number with the first one. It also checks far too much, because one new export counts as a change for every file that uses the module.

`tsc` compares what other files can see of the source text instead. That leaves out function bodies and private helpers. Where a type isn't written, it uses the one the checker found. Because it compares each exported name, an edit only affects files that mention a changed name and the files that use those. If a project's errors could depend on the order of checking, it saves nothing at all.

| Edit in `apps/server` | Files to check, of 4,474 | Billions of instructions | In a row |
| --- | ---: | ---: | ---: |
| Nothing | 0 | 0.01 | 0.01 |
| The body of a function | 1 | 1.6 | 1.4 |
| A new export | 1 | 2.0 | 1.6 |
| Another member in a type that much of the server uses | 1,013 | 262 | 54 |
| Any edit, without `TS_STATE` | 4,474 | 359 | 61 |

The third column counts all processes together. The last column is the longest chain of work, which decides how long you wait if enough processors are free. A fresh run of ts-rattle takes 51 billion instructions for this project, and Go takes 394. We'll add times when our test computer is quiet.

Before [M62](#m62-follow-a-changed-type), changing the type of almost any export in T3 Code's web app cost about as much as a full check because it reached a `declare module` block that applies everywhere. A new export or a change inside a function checks 4 of its 7,017 files.

To test this, [a script](../tools/ts/random_edits.py) makes random edits to a project and compares every run with a fresh run of Go. After 4,000 edits, there was no difference. Nine reviewers also tried to make earlier versions print stale errors, and often did. Every kind of edit that worked is now among the cases in [another script](../tools/ts/repeat_cases.py).

### M59. Share the checking evenly

Go checks types with four checkers unless you ask for another number. On T3 Code's server, the slowest of our four copies ran 66 billion instructions, 2.2 times as many as the fastest, and the others waited for it. `tsc` now uses eight copies when it can use at least eight processors. The slowest one runs 46 billion.

More copies alone weren't enough. Go shares out the files by size and keeps files that import each other together. In a large project, a file near the top needs the types of almost everything below it. Each copy that gets one works out the same types again. The new plan looks at everything a file can reach through its imports and gives it to the copy where it adds the least. `tsc` estimates the slowest copy under both plans and only uses the new one if it saves enough. Among T3 Code's projects, that is the server.

Errors must not depend on how many processors a computer has. For most programs they can't. But when types depend on each other in a cycle, for example, which one gets checked first can decide what the errors say. Go prints different errors for a program like that when you change `--checkers`. So the copies watch for these cases. If they find one, `tsc` drops their work and checks again with Go's four shares. Two of the signs are also common in healthy code: types that nest deeply and generic types that need each other to decide whether `Box<Cat>` can stand in for `Box<Animal>`. For these, a copy repeats just that part with a new checker and carries on if the result is the same.

[A new test](../tools/ts/compare_shares.py) runs nine projects like these on one to eight processors and compares each run with Go. Two reviews tried to break the safeguard with thousands of random projects. They found fourteen causes the first version missed. `tsc` now watches for all fourteen, though it can't catch every case of one kind: Go's limits on deeply nested types. Go gives up on a nested type at a certain depth. It gets there sooner if it hasn't worked out part of the type before. Healthy programs, including T3 Code's web app, come close to these limits thousands of times. Treating every close call as a problem would send nearly every project back to four copies. In rare cases, an error that depends on a limit can still differ from Go's default. `--checkers 4` always shares out the files the way Go does.

We haven't timed M55 and M59 yet because our test computer was busy. When enough processors are free, total time depends mostly on the longest chain of work. That is everything the original process does, plus the slowest copy at each step. With a profile-guided build on the server, the two changes cut that chain from 95 billion instructions to 51.

### M55. Read files in parallel

`tsc` used several cores to check types, but it still read the whole project on one. Now eight copies of the program read, parse and bind the files. On T3 Code's server, that part used to run 29 billion instructions in a row. Now the busiest copy runs 3 to 5 billion, depending on which files it gets.

M50's copies could only send back text, and syntax trees are far too large for that. The copies now build them [directly in shared memory](../bootstrap/README.md#build-one-result-together) that the original process keeps. Each copy takes the next file from a shared list and adds the files it imports. No file is sent, copied or parsed twice.

Which copy gets which file changes from run to run, but the output doesn't. When the copies finish, the original process goes through the project in the order Go uses with `--singleThreaded`. For each file, it takes the finished tree instead of loading it. If any copy fails, the original process discards their work and loads everything itself.

A copy that changes older memory only changes its own view of it, so anything stored there is lost. We compared that memory before and after to find every such place. All of them turned out to be caches, except for the list of `package.json` files that an incremental build saves. The copies now hand that list over.

`tsc` reads files in one process with `--singleThreaded`, `--traceResolution`, `--generateTrace`, `preserveSymlinks` and content mappers. `tsc -b` does the same for a project with fewer than 16 files of its own once an earlier project has read the library, and whenever less than a quarter of the heap is left. The output matches Go's on TypeScript's 12,976 test files and all 40 of T3 Code's projects.

### M58. Do less in the checker

Most of what was left was work that Go's checker does too, so we changed the checker itself. When code uses `Array<string>`, Go creates its own copy of every array method for that type, even if nothing calls them. Now all uses of a class or interface share one list of names, and a member is created when something reads it. In T3 Code's `packages/contracts`, that means 508,000 symbols instead of 927,000.

The checker also looks up millions of results by the numbers of the types involved. It used to write those numbers to a buffer and hash the bytes. Now it mixes each number into a 128-bit key directly, and a pair of types needs no hash at all. It also remembers which union a list of types makes.

These changes live in [a patch](../tools/ts/patches/checker.patch) to the Go source, which the build applies to a temporary copy. We also built the patched source with Go and compared it with the original on every test file, so a mistake in the patch can't hide behind the translation.

Two changes to the runtime help as well. Most of the checker's maps have two-word keys, and those now have [their own lookup](verification.md#map-lookup-and-deletion) with its own proofs. Text from the program's table of texts carries its number, so storing it again takes no hash.

To check T3 Code's server on one core, `tsc` now runs 201 billion instructions instead of 270, or 146 with a profile-guided build instead of 197. Go runs 206.

That makes Slop faster than Go on this project for the first time. With four checkers, a full check takes 6.1 seconds in a profile-guided build and 7.6 without a profile, while Go takes 7.2. Checking all 40 of T3 Code's projects takes 34.2 seconds with a profile and 39.7 with Go.

### M57. Keep the heap at one address

A program translated from Go keeps all its data in one array of words. Every read used to load the array's address and length first, because both could have changed. They never do, so on 64-bit Linux the build now locks them in. The array starts at the same address in every run, and the processor finds a word from its index alone.

This needed a type that can't grow. A `Words` array can, so the new [`WordHeap`](../bootstrap/README.md#storage-and-borrowing) has a length that never changes, and a program can have only one. The checks for a wrong index are still there, and the [proofs about the heap](verification.md#heap-and-stack-limits) still hold for both ways of storing it.

To check T3 Code's server on one core, `tsc` runs 270 billion instructions instead of 313, or 197 with a profile-guided build instead of 241. Large heaps are fastest when the heap and stack together have at most 2,147,483,648 words. The heap size we used to suggest was slightly larger and cost about 4% more instructions.

### M56. Make calls and loads cheaper

Programs translated from Go used to spend about a fifth of their instructions checking for runaway recursion, with every call counting itself on the way in and out. Now [each call compares the stack pointer with one limit](../bootstrap/README.md#runtime-checks) and has nothing to do on return. The build fails if the C compiler creates a stack frame too big for that check. Runaway recursion still stops with an error, including on workers and with an unlimited stack.

Loading an 8, 16 or 32-bit number no longer checks that its word fits.

To check T3 Code's server on one core, `tsc` now runs 313 billion instructions instead of 422, or 241 with a profile-guided build. We count instructions because other programs running on the computer affect the timing. On a quiet computer with four checkers, the profile-guided build takes 8.8 seconds.

### M51. Choose what to translate

tsc-rs and ts-rattle are both much faster than Go, so we asked whether we should translate the Rust source instead. Version 0.8 of tsc-rs was a direct port of Go, and its authors measured it at 1.4 times Go's speed. Version 0.9 changed how data is stored and skipped more work, reaching 3.7 times. The language didn't change, so the design made the difference. Much of that design can be applied to the Go source, and we can keep comparing every result with Go. Translating the Rust would also mean writing a new translator for about 800,000 lines.

We then counted instructions instead of seconds. On T3 Code's web app on one core, ts-rattle runs 22 billion instructions, Go runs 136 and Slop ran 256. Nearly all of the gap between Slop and Go came from checks added by the translation. M56 and M57 make those checks cheaper.

### M50. Check types on several cores

The translated `tsc` did everything on one core, while Go's version checks types on four threads. Slop programs have no threads that can share the kind of data `tsc` builds. But most of that data never changes once the files are read, so `tsc` can copy itself instead. The operating system lets the copies share memory until one of them writes to it.

The new operation is [`run_copies`](../bootstrap/README.md#copies-of-a-program). Each copy checks its share of the files and sends back the errors as bytes. A copy can't print, write files or read shared input. If it tries, the call fails and nothing it did is visible.

Checking T3 Code's server now takes 12.8 seconds instead of 21.1, or 11.2 with a profile-guided build. Go takes 13.3 seconds on one thread and 7.1 on four. It costs memory: 7.4 GB, up from 5.0 and about the same as Go with four threads.

Builds that write declaration files still check in one process. Writing those files needs most of the types that checking finds, so four copies would work them out twice.

All 12,976 of TypeScript's own test files still match Go, both with four copies and in one process. The first full comparison found seven that didn't. In most of them, a copy noticed which imports a file really uses, but the process that writes the JavaScript never heard about it. Now the copies report that too.

### M49. Race the TypeScript compilers

ts-rattle's authors published times from their own server, which we couldn't compare with ours. So we built ts-rattle and the Rattle compiler it needs, then timed it alongside the npm release of tsc-rs, Go and Slop. [One script](../tools/ts/race.py) runs them in turn on the same files.

On T3 Code's server, ts-rattle takes 1.60 seconds, tsc-rs 1.66, Go 7.1 and Slop 11.3 with a profile-guided build. So Slop needs to get seven times faster to catch up. ts-rattle's `--fast` mode was slower than its default on this computer, at 1.90 seconds.

More threads won't close that gap. With one thread each, ts-rattle takes 3.3 seconds and Slop 18.6. Both create between 2.6 and 2.7 million types, so ts-rattle isn't skipping that work. It does the same work in less time and with less memory. Go itself needs 13.3 seconds on one thread, so translating Go more faithfully won't be enough either. That's why the plan compares Go with tsc-rs's Rust as a source and then shrinks the data.

The race also found that ts-rattle and tsc-rs report two errors in one of T3 Code's 40 projects, `packages/client-runtime`, where Go and Slop report none. The other 39 match.

### M44. Bundle an app with a translated esbuild

`tsc` checks types and writes one JavaScript file for each source file. To ship an app, you also need a bundler, which joins those files and shrinks them. esbuild is a widely used bundler written in Go, so it was a good test of whether the translator works on more than one program. It now builds with little left out: watch mode, the development server, packages inside Yarn's zip files and colored messages.

Both builds of esbuild write the same bundles for T3 Code's server and web app: 2,960 files and 289 MB, down to the last byte. The server bundle starts under Node. The two also agree on 8,783 snippets and 1,603 entry points from esbuild's own tests, each with three sets of options. Only one warning differs, and Go itself does not always print that one the same way.

The first version needed 13.5 GB for the server bundle because every byte took a whole word of memory. Packing eight bytes into a word and freeing temporary text cut that to 3.5 GB, or about twice what Go uses. Slop now uses slightly less processor time than Go. Go still finishes about nine times sooner because it spreads the work over many threads, so threads are what the port needs next.

Preparing the tests turned up a few bugs that `tsc` never ran into. For example, inserting several bytes into the middle of a slice used the wrong bytes.

### M43. Build TypeScript projects incrementally

Large TypeScript repositories split their code into projects that refer to each other. `tsc -b` builds them in order and skips the ones that are up to date. The Slop build of `tsc` now does this too, and it reuses earlier results for `incremental` projects. Go writes its `.tsbuildinfo` files through reflection, so the overlay has its own reader and writer for them.

To test it, [a new script](../tools/ts/compare_build.py) edits a file between builds and compares everything both compilers print and write. All 13 builds match on Effect's 53 projects. They cover new errors, fixed errors, forced builds and cleaning up. Eight incremental checks of T3 Code's server also match.

An early version took 49 seconds for the first Effect build. Two thirds of that time was spent comparing a file's text with itself, over and over, while looking for comments. Slop now stops as soon as it sees that both sides are the same bytes in memory. The build now takes 15 seconds, compared to 5.6 for Go. Parsing is now furthest behind, so we plan to work on that next.

### M42. Speed up the translated compiler

In M41, `tsc` took 1.9 times as long as Go and used over twice the memory on the largest apps. Most maps now take about 40% less space. Short-lived lists and function values share a stack, and loops over library functions such as `slices.Backward` no longer allocate. Because the C compiler knows that writing a word never moves the heap, it can keep the heap's address in a register. Checking for a full stack now takes a few instructions instead of a call.

On T3 Code, `tsc` now takes 1.7 times as long as Go, or 1.5 times with a profile-guided build. T3 Code's two largest apps need 1.2 to 1.3 times Go's memory. All output still matches Go's.

A new test caught a bug that the 12,976 comparison files had missed. Go promises that a loop visits every map entry that is still there, but the old maps could move entries during a loop and skip some. Loops now follow entries when they move.

### M41. Translate the TypeScript compiler

The TypeScript port started with a hand-written scanner, parser and binder. The checker is far larger, so M41 adds [a translator from Go to Slop](../tools/ts/translate/README.md). Starting at `main` in TypeScript 7.1's `tsc`, it follows every call, including the parts of Go's standard library it needs. The result is about 250,000 lines of Slop.

We compared it with the same command built by Go. Errors, JavaScript, declarations and source maps match on 12,976 of TypeScript's own test files. Errors and output files also match on all 40 projects in [T3 Code](https://github.com/pingdotgg/t3code), a large app we chose as the real-world target. Checking those projects takes 1.9 times as long as Go on one thread. Memory use is over twice Go's on the two largest apps because the Slop build frees very little.

The translated code is not verified. It has no watch mode, build mode or language server, and it does not bundle. Next, we plan to reduce time and memory use, then prove properties of the small runtime that every translated function relies on.

### M40. Store functions in data

TypeScript's checker has about 490 closures and several tables of functions. Slop could pass a function to a call, but it could not store one. A `static fn` type now marks a function without captures so it can live in ordinary data. [The commands example](../examples/commands.slop) looks one up by name.

[The tests](../bootstrap/test_static_functions.py) store functions in every kind of value, including a record whose function takes that same record. They also check that a captured local, an effect outside the type, and endless recursion are all caught. This closes the four gaps that the TypeScript port found. A closure that keeps captured values still needs a record to hold them.

### M39. Let modules import each other

TypeScript's parser and checker are split across files that call each other. Slop used to reject these cycles, so the port kept its whole grammar in one file. Now the loader reads each file once and resolves names after it has seen them all. [The nested list example](../examples/nested.slop) shows two files that import each other.

[The tests](../bootstrap/test_modules.py) enter a cycle from both sides and check private names, missing names and records that would contain each other. [An edit session](../bootstrap/test_file_recheck.py) that adds a cycle produces the same C as a clean build.

### M38. Return a value and change an argument

A scanner reads a token and moves its position in one step. Until now, a Slop function with a `mut` parameter had to return `Unit`, so the TypeScript port passed extra parameters around. [The calculator example](../examples/calculator.slop) reads numbers and operators with functions that do both.

C leaves the order of operands open, so a change in the middle of an expression could give different answers under different compilers. [The tests](../bootstrap/test_mut_results.py) build 400 random expressions and check each result and every variable afterwards against a small interpreter in Python. We also restored the old operand handling on purpose, and the tests caught it.

### M37. Work with bits

TypeScript's checker uses about 4,200 bitwise operations, most of them on flags. Slop now has `&`, `|`, `^`, `~`, `<<` and `>>` for every integer type. [The permissions example](../examples/permissions.slop) tests and clears bits in a file mode.

[The tests](../bootstrap/test_bitwise.py) check all pairs of bytes, along with boundary values for wider types, against Python's integers. `make prove-integers` checks the C helpers for every input. [The operator table](card.md#work-with-bits) lists the precedence and the rules for shift counts.

### M36. Bind TypeScript

[`sts`](../apps/ts/README.md) can now bind a file: it works out what each name declares, which scope holds it and how control flows between statements. This is the last step before type checking, and it adds about 2,400 lines of Slop.

[A small Go program](../tools/ts/graph.go) runs TypeScript's own binder and prints everything it builds, so the comparison covers the parts that TypeScript's public API hides. To test the comparison, we broke the Slop binder in six places. The API comparison missed three of those mistakes, while the full comparison caught all six.

### M35. Parse TypeScript

[`sts`](../apps/ts/README.md) is a scanner and parser for TypeScript, ported from the Go source of TypeScript 7.1 to about 5,500 lines of Slop.

[The comparison](../apps/ts/README.md#check-it) checks the whole tree and every syntax error against TypeScript. The port also shows what the language still lacks for a program this size: bitwise operators, functions that both change a `mut` parameter and return a value, cyclic module imports and tables that can store a function.

### M34. Prove generic variants

The [same function](../examples/contracts/readings.slop) advances a sample in `Reading[u8]` and `Reading[u16]`. A [faulty edit](../tools/focus.md#prove-a-generic-variant) passes at eight bits and fails at sixteen. Focus names the failing instance and shows the input and result.

[The tests](../lab/test_data_contracts.py) check every counter value at both widths against the compiled program. They also verify that identical case names in separate modules stay distinct and that a warm proof cache reproduces the same counterexample.

### M33. Validate a stream of UTF-8

[The streaming reader](../examples/check_utf8.slop) counts bytes and scalar values across arbitrary chunks. It reports the original byte offset for a malformed sequence, even when the sequence started in an earlier chunk. Its record of counters, bounds and error status can [outlive a scratch block](../bootstrap/README.md#storage-and-borrowing) without retaining any input bytes.

[The checks](verification.md#utf-8-and-text-slices) compare the incremental and whole-input rules. [Native and WebAssembly tests](../bootstrap/test_utf8_stream.py) split every scalar at each possible byte offset and test counter overflow.

### M32. Validate UTF-8 once

[Convert bytes to text](../GUIDE.md#validate-utf-8-once) and take a slice without copying or revalidating the data. The [checks](verification.md#utf-8-and-text-slices) cover valid encodings, scalar counts and the byte offsets a slice may use. Native and WebAssembly tests cover all 1,112,064 Unicode scalar values.

### M31. Inspect files and links

[Read a regular file or a link target](../bootstrap/README.md#inspect-files-and-links) without following symlinks on Linux or macOS 13 and later. The reader checks the kind of entry it opened and can return a cursor, a complete file within a byte limit, or a link’s raw target.

[The tests](../bootstrap/test_inspect.py) replace a file, its parent directory and a link during separate reads. Each read returns the original bytes.

### M30. Check publication and cleanup

Run `make prove-copy` to [check the copy loop and staged output](verification.md#publishing-a-new-file) at both native word widths. A short write must preserve the exact prefix. No incomplete copy may reach the destination. The proof starts after a successful open and assumes local Linux filesystem behavior.

[The tests](../lab/test_prove_copy.py) combine failures, compare 1,792 outcomes with a separate calculation and check that 29 deliberate mistakes yield counterexamples.

### M29. Copy a file in bounded memory

[Copy a file on Linux](../GUIDE.md#copy-a-binary-file-on-linux) or write a new file in chunks. The [staging API](../bootstrap/README.md#create-a-file-without-replacing-one) refuses to replace an existing path. If a late error leaves the outcome unclear, the caller gets `CreationUnknown`.

[The tests](../bootstrap/test_file_sink.py) exercise short writes, interruptions, cleanup and a competing writer. The [measurements](../benchmarks/README.md#copying-binary-files) compare peak memory across three input sizes and two C compilers.

### M28. Prove custom variants

Check the [classifier](../examples/contracts/reading.slop), then try a [threshold edit](../tools/focus.md#prove-a-custom-variant). Focus reports `Sample(100)` and the incorrect result, `Normal`.

[Tests](../lab/test_union_contracts.py) compare native execution with a reference calculation for all 65,538 inputs. They also check nested payloads, grouped labels and two modules with identically named variants.

### M27. Use a match inside an expression

A match can feed a call, supply an index or serve as one side of an operation. [Try the checked addition](../GUIDE.md#use-a-match-in-an-expression) without the local binding. [Focus and a fresh build](../tools/test_native_focus.py) produce identical C for this edit.

[Execution tests](../bootstrap/test_match_expressions.py) cover evaluation order, skipped operands, active loans and cleanup of partially constructed records. [Proof tests](../lab/test_option_contracts.py) check which changes reach the caller.

### M26. Bind the result of a match

[Adjust a reading](../GUIDE.md#bind-a-match-result) with a local `match`, then prove the result for every signed 16-bit reading and adjustment. [The tests](../bootstrap/test_match_values.py) check inference, single evaluation and cleanup, including `?` and jumps out of loops.

The [token comparison](../benchmarks/iteration/README.md#binding-a-match-result) separates a constant default from work that should happen only for a missing value.

### M25. Prove the checked fold

`make prove-stream` checks [two generated loops](verification.md#checked-folds-over-borrowed-slices) for every valid input length. The [original sum](../examples/pipeline.slop) returns the exact sum of the even values or reports overflow. The [indexed sum](../examples/row_error.slop) also returns the first failing row, relative to the supplied slice.

[The tests](../lab/test_prove_stream.py) change the initial value, the filter and the operation in Slop. Each edit must produce a counterexample. Separate tests change how the generated code passes along the row.

### M24. Prove signed arithmetic

[Distance](../examples/contracts/distance.slop) returns an error when the difference or its magnitude exceeds the signed range. [Two plausible edits](../tools/focus.md#prove-a-signed-distance) fail at the smallest input. [Division](verification.md#signed-arithmetic) makes the rounding rule explicit.

[Tests](../lab/test_signed_contracts.py) cover all nine explicit policies at all five signed widths. They check the quotient and remainder against native execution for every valid signed byte pair.

### M23. Check generic instances

The original [`first[T:Copy]` contract](../examples/contracts/generic_first.slop) now passes for both `u16` and `u32` slices. Focus names each checked instance and refuses templates without a concrete call.

[An edit to the successor](../tools/focus.md#prove-a-generic-function) passes for one width and fails for the other. The [proof rules](verification.md#generic-function-proofs) explain how the cache keeps type arguments distinct. A proof for every possible `T:Copy` remains open.

### M22. Prove an optional result

The [optional query](../examples/contracts/optional.slop) uses the postcondition from the [original design](language.md#reading-a-definition) for a concrete `u32` slice. [Its caller](../examples/contracts/first_or.slop) supplies a fallback. The [walkthrough](../tools/focus.md#prove-a-first-element-or-a-fallback) shows failures for both the wrong case and the wrong payload.

The [proof](verification.md#optional-results) tracks the identity of the module that declared `Option`. Checking `first` for every possible `T:Copy` remains open.

### M21. Label errors on demand

Use [`at_row`](../examples/row_error.slop) to add the index of the first failed step without losing the original error. Only a failure builds the record. The [stack check](../bootstrap/test_row_error.py) still catches nested indirect calls.

In the [four-way comparison](../benchmarks/iteration/README.md#keeping-the-error-and-its-row) the helper took about as long as a direct `match` with both GCC and Clang. It used fewer tokens in the example on all eight encodings.

### M20. Measure a complete repair

A [proof session](../tools/focus.md#try-several-edits-against-one-revision) pins the source and import once. Every proposal gets a fresh check against that revision. Changing a dependency ends the session.

The [comparison](../benchmarks/README.md#complete-proof-repairs) counts three scripted repairs from prompt to proved patch. On `o200k_base`, sessions saved 23.2% with full replies and 46.1% with short ones. Live model trials and comparisons with other languages remain open.

### M19. Prove the first element

Focus proves the [first-element query](../examples/contracts/first.slop) for every valid read-only `u32` slice. It checks the empty case, the helper and the return value. [Two edits](../tools/focus.md#prove-a-slice-read) show why a bounds check alone is insufficient. Even an in-bounds read can return the wrong element.

The [slice proof](verification.md#read-only-slice-contracts) uses a concrete `Result` type. [M23](#m23-check-generic-instances) checks the generic `Option` contract at two widths.

### M18. Check Copy at specialization

The [pipeline](../examples/pipeline.slop) and [standard vector helpers](../std/vec.slop) spell out which elements they copy. The compiler checks `T:Copy` when it knows the concrete type. A handle hidden inside a private field or an unused variant still rules out copying.

The [tests](../bootstrap/test_copy.py) cover inference, explicit types, forward references and diagnostics. The constraint adds nothing at runtime. User-defined traits and a proof for every possible specialization remain open.

### M17. Borrow a typed slice

[The original `sum_even`](../examples/pipeline.slop) accepts a whole vector and a half-open subrange. Neither case needs a copy. [Tests](../bootstrap/test_slices.py) cover nested ranges, record fields, empty storage, alias conflicts and all 703 valid ranges of a 36-element vector.

The [window benchmark](../benchmarks/iteration/README.md#borrowing-overlapping-windows) compares borrowing and copying the same ranges. [M23](#m23-check-generic-instances) checks the generic first-element query for two slice types.

### M16. Prove what happens on overflow

[The charge example](../examples/contracts/charge.slop) doubles an unsigned price and adds a fee. Focus checks that the result is exact whenever it fits and that overflow returns an error. The [walkthrough](../tools/focus.md#prove-an-overflow-policy) shows a one-operator edit that gets the answer wrong.

[The tests](../lab/test_integer_contracts.py) check all nine explicit operations on the five unsigned types. They compare a counterexample with native execution and exercise the first error across two `?` expressions. [V9a](verification.md#variable-operands) covers products of two variable operands. [M24](#m24-prove-signed-arithmetic) adds signed arithmetic.

### M15. Feed a filter directly to its consumer

[The vector version](../examples/stream.slop) runs the same two stages as [the slice version](../examples/pipeline.slop). A filter feeds one [stream consumer](../std/stream.slop) immediately. The sum visits each input at most once and builds no intermediate vector. The caller can also request the original row index or collect the selected values.

[Execution tests](../bootstrap/test_streams.py) observe callback order, effects, allocation and early exits. A seed expression that tries to mutate the borrowed vector fails to compile. The [performance and token controls](../benchmarks/iteration/README.md#filtering-without-an-intermediate-vector) compare several ways to express the same work.

### M14. Handle integer overflow

[The new sum](../examples/sum_even.slop) adds even `u32` values with `+?`. It uses a [scoped lambda](card.md#scoped-lambdas) to put the original row number in the error. The [operator table](card.md#choose-an-overflow-policy) also covers wrapping and saturation for all ten native integer types.

The [tests](../bootstrap/test_integer_modes.py) compare all nine operators with unbounded arithmetic on every pair of signed and unsigned byte inputs and samples at larger widths. A [separate proof](../lab/prove_integers.py) checks a model of the underlying arithmetic. [Counting tokens](../benchmarks/iteration/README.md#choosing-an-overflow-policy) shows a saving on a scalar sum and a small increase for the row-indexed report.

### M13. Pass a scoped lambda

[The selector](../examples/threshold.slop) captures a different minimum duration on each call. The [checker](../compiler/host_captures.slop) allows immutable plain data and rejects owners, views and resource handles. [Tests](../bootstrap/test_lambdas.py) exercise nested and recursive calls, local returns and cleanup.

The [measurements](../benchmarks/iteration/README.md#capturing-a-threshold) cover compiler growth, callback spelling and the cost of reading and returning four bodies. In this example, inlining a callback once saves tokens. Reusing a named helper four times costs less than repeating the lambda.

### M12. Run the report on supervised workers

Each of [the two examples](../examples/README.md#run-the-report-on-supervised-workers) gives every worker one bounded input slot. One returns partial sums. The other keeps selected durations in order and can name the original row if the total overflows.

The [tests](../bootstrap/test_workers.py) kill a worker after it publishes 137 and before it acknowledges the job. The dispatcher reports the uncertainty, accepts the sibling's 5 and withholds the combined total. A test journal records just one write. The [protocol model](verification.md#ordered-worker-receipts) checks when a result can reach the caller.

**Keep supervision optional.** In the [local comparison](../benchmarks/workers/README.md), four workers finished ahead of a direct loop for batches of 4,096 rows and up. At 256 rows per batch the direct loop finished first. The implementation supports short records on native Linux. Arbitrary typed messages, automatic recovery and durable delivery remain open.

### M11. Keep old reports available

[Run the example](../examples/README.md#keep-old-reports-available) to read three versions of the same report. The [library](../std/history.slop) shares pages that stay the same. One history owns all the storage. A version is a small copyable handle, and releasing it invalidates every copy of that handle.

**Keep sharing optional.** In the [comparison](../benchmarks/history/README.md), keeping 32 independent corrections took about 2.0 MiB with shared pages, 49.5 MiB with full copies and 1.5 MiB with replay. After a full refilter, a plain copy kept the least memory once the old version was gone. [Proofs](verification.md#history-search-and-reference-counts) cover search and reference count arithmetic under explicit assumptions.

### M10. Check the report's storage and cleanup

Run `make prove-report` to check the [loop and ownership model](verification.md#report-storage-and-cleanup) against the compiler's native and WebAssembly output. A successful collection hands one owned vector to the caller. On overflow, the consumer releases any partial vector and leaves the caller's input alone.

The [tests](../lab/test_prove_report.py) remove cleanup from the compiler and verify that the resulting translation fails the proof. This work covers the report's three consumers and example caller. It relies on the stated runtime assumptions and leaves general memory safety open.

### M9. Run a report in one pass

[The report](../examples/report.slop) uses one selector to collect durations, compute their checked sum, or do both in one pass. The sum needs no intermediate vector. The combined report releases the partial collection when it hits an overflow. [Tests](../bootstrap/test_iter.py) compare 71 batches with an independent calculation and check the order of calls on error.

The [benchmark](../benchmarks/iteration/README.md) compares Slop, C++ and Rust over the same batches. It measures runtime, allocation calls, memory use and code size separately. The [token counts](../benchmarks/iteration/README.md#three-token-measurements) cover source size, the spelling of the three pipes and the cost of reading and returning the existing function bodies.

### M8. Validate a status at the module boundary

Run `./slop run --no-verify examples/status.slop`. The [validator](../std/http.slop) accepts codes from 100 through 599, so the helper that receives a `Status` only has to check the lower bound of 500. Callers can read the code. Only the module can construct a value.

[Focus proves](../tools/focus.md#prove-a-status-filter) that every construction meets the range rule and that the public filter selects exactly 500 through 599 for every `u32`. Using the shorter test directly on the raw input fails at 600. [Tests](../lab/test_invariants.py) compare the proof and runtime definitions and check 63 variations of a smaller validator against all 256 byte inputs.

On one Linux x86-64 machine, the optimized filter and a direct C range check produced identical 13-byte functions within each build using GCC 16.2.1 and Clang 23.1.7 at `-O3`. The proof ran separately in about 109 ms, the median of five uncached runs including startup. To check your own build, run `python3 -m benchmarks.status` with [lab dependencies](../docs/development.md#development-setup) and GNU binutils. The [measurement](../benchmarks/status.py) covers this one filter. The proof leaves C generation and machine code outside its scope.

### M7. Check callback effects at each call

Run `./slop run --no-verify examples/accumulate.slop` to collect two durations and add them. [Focus](../tools/focus.md#inspect-callback-effects) reports separate effects for the two calls to `accumulate`. Addition needs no services. Appending to the collection needs `alloc` and `state`.

[Native tests](../bootstrap/test_callback_effects.py) check recursive forwarding, unused arguments, effect diagnostics and the restrictions on parallel visitors. They also compare the compiler with a separate evaluator on 324 combinations of recursive calls and callback arguments. We check changes across imports in both [edit sessions](../bootstrap/test_file_recheck.py) and [fresh processes](../bootstrap/test_disk_cache.py).

These checks cover permissions. [M9](#m9-run-a-report-in-one-pass) measures allocations and tests the complete report, including overflow.

The [compiler benchmark](../benchmarks/callbacks.py) tests a chain of 2,000 helpers forwarding a callback. On one Linux x86-64 machine over 11 trials, the median time to build the same effect index dropped from 202 ms before M7 to 15 ms with M7. The difference was much smaller for `sgrep`, `sjq` and `sdiff`, where both compilers emitted identical C. Run `python3 -m benchmarks.callbacks` after `make check`. Add `--before PATH` to compare with a compatible older compiler.

### M6. Send owned data through a bounded queue

Run `./slop run --no-verify examples/dispatch.slop` to watch [three buffers pass through two slots](../examples/README.md#hand-off-three-buffers). The sender keeps the third buffer until a slot opens. The compiler rejects sending a borrowed message, reading the previous owner after a move and moving a buffer with a live view.

The [queue tests](../bootstrap/test_queue.py) stop the receiver with both internal vectors holding messages. They check that allocations and frees balance and that each sender can recover its unsent buffer. The [process tests](../bootstrap/test_process_pool.py) cancel a job after it writes a file. Its sibling finishes and the file records just one attempt.

The queue lives in one dispatcher. Moving a buffer through it transfers ownership without copying the contents. In `--pipe` mode the dispatcher copies each group into an owned buffer, takes a snapshot and writes the bytes to the child's private input. [M12](#m12-run-the-report-on-supervised-workers) tests direct handoff of typed rows to long-lived workers.

### Reproduce the measurement

```sh
make apps
python3 -m benchmarks.parallel
```

The [Linux benchmark](../benchmarks/parallel.py) sends 2,048 records of 32 KiB each through `/bin/cat` with ordered output. It checks all 64 MiB byte for byte on every run. A local run across five trials per worker count gave these results.

| Workers | Median seconds | Jobs per second | Peak RSS in KiB |
| ---: | ---: | ---: | ---: |
| 1 | 0.4515 | 4,536 | 3,088 |
| 4 | 0.1489 | 13,755 | 3,052 |

Peak RSS is the highest single-process figure reported by `wait4` across the trials. It excludes the combined memory of simultaneous children. Timing includes starting a process for each record. Both measures depend on the machine and workload.

## How we choose features

Start with a program that needs the change. Prefer a library or tool when it can solve the problem just as safely. Test both working examples and code the compiler must reject. Count the extra work, including copies, allocations and retries.

The [feature map](feature-map.md) tracks open questions about functional pipelines, read-only record views, ownership and concurrent tasks. The [evaluation plan](lab.md#tests-that-could-change-the-design) explains how to test whether a change helps people and models solve real tasks, including the cost of failed attempts.

Have a small program that exposes one of these problems? [Share the example](../CONTRIBUTING.md#report-a-problem) along with the result you expected.
