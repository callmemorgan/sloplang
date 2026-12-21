# Sloplang roadmap

**Slop can now move owned buffers through a bounded queue.** The first application is [Parallel](../apps/README.md#parallel-and-xargs), which hands work to child processes as slots open up.

Each milestone keeps its ID when priorities change. See the [changelog](../CHANGELOG.md) for completed work and the [language card](card.md#native-compiler) for syntax you can use today.

For a bigger design choice, compare [seven possible futures for Slop](futures.md). Each path applies the same change to a log report and asks what Slop should make easiest for a model.

## Latest milestone

### M6. Send owned data through a bounded queue

Run `./slop run examples/dispatch.slop` to watch [three buffers pass through two slots](../examples/README.md#hand-off-three-buffers). The sender keeps the third buffer until a slot opens. The compiler rejects sending a borrowed message, reading the previous owner after a move and moving a buffer with a live view.

The [queue tests](../bootstrap/test_queue.py) stop the receiver with both internal vectors holding messages. They check that allocations and frees balance and that each sender can recover its unsent buffer. The [process tests](../bootstrap/test_process_pool.py) cancel a job after it writes a file. Its sibling finishes and the file records just one attempt.

The queue lives in one dispatcher. Moving a buffer through it transfers ownership without copying the contents. In `--pipe` mode the dispatcher copies each group into an owned buffer, takes a snapshot and writes the bytes to the child's private input. [Long-lived workers exchanging messages directly](feature-map.md#exchange-owned-data-between-workers) remain an open question.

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
