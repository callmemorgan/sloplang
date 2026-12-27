# When workers help the report

**Batch size matters.** At 256 rows per batch a direct loop beat four long-lived workers on both builds. At 4,096 rows and above, four workers finished sooner in this run. A single worker took longer than the direct loop at every size we tried.

## Run it locally

Use 64-bit Linux, a C compiler and the [development environment](../../docs/development.md#development-setup). Run these commands from the repository root. Set `CC=clang` to repeat a comparison with Clang.

```sh
make check
.venv/bin/python -m benchmarks.workers --trials 12
.venv/bin/python -m benchmarks.workers --trials 12 --width 4096 --batches 1024 --skip-pipes
```

The [runner](../workers.py) reads the selector and sum function from the [worker example](../../examples/workers.slop) and compiles them with the [driver](driver.slop). The driver generates an unsigned status and a duration for each row. Each mode prints one checked sum per batch. A separate Python calculation checks every sum in order on every run.

- **Direct** generates, filters and sums each row immediately.
- **Vector** fills and reuses one flat vector in the same process.
- **Shared** fills one mapped input slot per child. Each handoff sends the sequence number and row count through a control socket. Each child sends one publication and one acknowledgement. There is no second copy of the input at handoff.
- **Pipes** uses [`std.process.run_batch`](../../std/process.slop) to launch a fresh process for each batch, in windows of one or four. A tag index and a duration fit in two bytes per row for this input. Each child decodes that representation from stdin. This comparison includes process launch, encoding, snapshots and pipe traffic.

## Local measurements

The test used 4,194,304 rows on a Ryzen 9 9900X3D with the processes restricted to logical CPUs 0 through 5. Each table entry is a median in milliseconds over 12 trials. Each trial starts a fresh command. The runner rotates the order of the modes. It times startup, data generation, all work, output capture and shutdown. It excludes compilation and the independent Python calculation. Both builds used `-O3`.

| Build | Rows per batch | Direct | Vector | Shared, 1 | Shared, 4 |
| --- | ---: | ---: | ---: | ---: | ---: |
| GCC 16.2.1 | 256 | 13.594 | 22.226 | 68.440 | 24.846 |
| | 1,024 | 12.067 | 21.004 | 24.729 | 12.139 |
| | 4,096 | 11.697 | 20.638 | 16.448 | 9.134 |
| | 8,192 | 11.744 | 20.690 | 14.765 | 8.578 |
| | 16,384 | 15.028 | 26.790 | 17.180 | 10.514 |
| Clang 23.1.7 | 256 | 9.895 | 12.407 | 67.914 | 23.619 |
| | 1,024 | 9.255 | 10.414 | 23.105 | 10.800 |
| | 4,096 | 8.483 | 10.047 | 15.322 | 7.664 |
| | 8,192 | 8.486 | 9.969 | 14.026 | 7.026 |
| | 16,384 | 9.699 | 12.598 | 15.231 | 8.070 |

For each width, set `--batches` to 4,194,304 divided by that width. The generator starts a different sequence in each batch. Changing the width changes the data and the number of output lines. Only compare methods within the same row. These results cannot establish a universal threshold.

The default case has 256 batches of 16,384 rows. Every run returned the expected 256 sums, adding up to 197,838,111. Here are the timings and rates for that case, including the fresh-process comparison.

| Method | GCC ms | Clang ms | GCC million rows/s | Clang million rows/s | Peak RSS, GCC / Clang KiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Direct | 15.028 | 9.699 | 279.09 | 432.46 | 1,900 / 2,100 |
| Vector | 26.790 | 12.598 | 156.56 | 332.94 | 2,288 / 2,332 |
| Shared, 1 | 17.180 | 15.231 | 244.13 | 286.19 | 2,240 / 2,140 |
| Shared, 4 | 10.514 | 8.070 | 398.91 | 519.72 | 3,008 / 2,908 |
| Pipes, 1 | 344.271 | 333.567 | 12.18 | 12.61 | 2,484 / 2,472 |
| Pipes, 4 | 96.366 | 94.817 | 43.52 | 44.24 | 2,852 / 2,844 |

## What the memory numbers cover

The [monitor](../parallel.py) records the maximum RSS reported by Linux `wait4`. The table shows the largest reading across trials. This metric can include the largest child and does not sum simultaneous memory across the process family.

The worker library separately reports the exact requested queue storage. On this target a row uses 16 bytes. In the default case one sum worker reserves 256 KiB and four reserve 1 MiB. The bound stays fixed as more batches pass through. The optional [list consumer](../../examples/worker_filter.slop) adds one bit per row, rounded up to a byte per slot. These figures exclude mapping alignment, process memory, kernel sockets, tickets, caller storage and any result vectors. The timed sum uses no selection bitmap.

The [worker tests](../../bootstrap/test_workers.py) check the separate list path, including partial batches and overflow. They stop a process between publication and acknowledgement, verify a single journal entry and check that every child is reaped on cleanup. See the [protocol model](../../design/verification.md#ordered-worker-receipts) for the safety claims and their assumptions.
