# Keeping old reports available

Use [`std.history`](../../std/history.slop) when you need several versions with fast lookups. **A small edit can share almost all its data.** When a filter changes every page, a simple copy can leave less memory behind. Replay works well when an edit is cheap to apply and you can afford to keep the baseline.

## Reproduce the comparison

On 64-bit Linux with a linker that supports `--wrap`, start in the repository root.

```sh
make check
.venv/bin/python -m benchmarks.versions --trials 16
CC=clang .venv/bin/python -m benchmarks.versions --trials 16
```

The [Slop programs](versions.slop) start with 65,536 sorted rows. Each holds a key, an unsigned status code and a duration. Each program creates one correction, 32 independent corrections to the same baseline, or a version containing only statuses 500 through 599. It reads every version in order, retires all but the last, reads the survivor again, then drops the owner.

- **Copy** builds a new flat vector for each branch.
- **Share** builds the baseline in 128-row pages with `stage` and moves those pages into the history. A correction copies one page and builds a directory with one entry per page. A refilter shares whole pages whose rows all pass and rebuilds the others, skipping empty pages.
- **Share from a vector** borrows a flat input and copies the rows into pages before releasing the input. This is useful when the original vector must stay intact during publication.
- **Replay** stores the baseline and one small edit per branch. It applies the change during each scan without building a result vector. These branches have one edit apiece. A long chain of dependent edits would be a different workload.

## What stayed in memory

The [audit build](driver.c) checks every key, status and duration in order against an independent C calculation. It checks 196,608 rows for one correction, 2,228,224 for 32 corrections and 113,428 for the refilter. Each method must release every tracked allocation when it exits. Both compiler builds agreed on every count.

These figures are **KiB of requested live heap storage**, rounded to the nearest KiB. Peak covers the entire run, including construction. The other columns show all versions together and the surviving version after retirement. Wrappers count direct allocations from the executable, including spare capacity. They exclude the instrumentation, allocator metadata, temporary space inside `realloc`, the stack and shared library internals. This measure differs from process RSS.

| Workload | Method | Peak | All live | Last only |
| --- | --- | ---: | ---: | ---: |
| One correction | Copy | 3,073 | 3,073 | 1,537 |
| | Share | 1,604 | 1,604 | 1,589 |
| | Share from a vector | 3,105 | 1,604 | 1,589 |
| | Replay | 1,537 | 1,537 | 1,537 |
| 32 corrections | Copy | 50,690 | 50,690 | 1,538 |
| | Share | 2,072 | 2,072 | 1,592 |
| | Share from a vector | 3,105 | 2,072 | 1,592 |
| | Replay | 1,538 | 1,538 | 1,538 |
| Full refilter | Copy | 2,305 | 2,305 | 769 |
| | Share | 2,369 | 2,369 | 825 |
| | Share from a vector | 3,105 | 2,369 | 825 |
| | Replay | 1,537 | 1,537 | 1,537 |

A history releases a page's backing array when its last version goes away. Empty slots and the space for tracking reusable slots stay with the owner. The final refilter kept 23,946 of the original rows. Replay still needed the entire original vector.

## How much time it took

Medians in milliseconds across 16 trials on a Ryzen 9 9900X3D, pinned to logical CPU 4. These are separate `-O3` builds with the allocation wrappers and row tracing removed. The [runner](../versions.py) rotates the order across trials. Each trial starts a new process. Timing includes building the baseline, the edits, both reads, retirement and cleanup. It excludes process startup, calculating the reference sum and printing. The driver checks the combined sum on every run.

| Compiler | Workload | Copy | Share | Share from a vector | Replay |
| --- | --- | ---: | ---: | ---: | ---: |
| GCC 16.2.1 | One correction | 1.160 | 0.774 | 0.678 | 0.420 |
| | 32 corrections | 24.418 | 1.381 | 1.340 | 1.225 |
| | Full refilter | 0.520 | 1.017 | 0.841 | 0.433 |
| Clang 23.1.7 | One correction | 0.441 | 0.403 | 0.521 | 0.272 |
| | 32 corrections | 6.445 | 1.054 | 1.185 | 0.760 |
| | Full refilter | 0.330 | 0.635 | 0.682 | 0.270 |

Replay finished first in each of these short runs. Repeated reads can change the decision. For example, with GCC, reading the surviving refiltered version once took about 29 µs with replay, 9 µs with sharing and 5 µs with a flat copy. The runner's JSON output also includes separate measurements for building, editing, reading, retiring and cleaning up. These numbers describe this machine, input pattern and sequence of operations.

See the [branch and release tests](../../bootstrap/test_history.py) and [proof assumptions](../../design/verification.md#history-search-and-reference-counts) for the checks behind the library.
