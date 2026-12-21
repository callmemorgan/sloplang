"""Check ordered report sums, bounded input storage and end-to-end throughput."""

import argparse
import json
import os
from pathlib import Path
import shlex
from statistics import median
import subprocess
from tempfile import TemporaryDirectory
import time

from benchmarks.parallel import MONITOR
from bootstrap.sources import compiler_path

ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "examples/workers.slop"
DRIVER = Path(__file__).with_name("workers") / "driver.slop"


def build(work):
    cc = shlex.split(os.environ.get("CC", "cc"))
    prefix, split, _ = ENTRY.read_text().partition("fn submit(")
    if not split or prefix.count("item,size,stop}") != 1:
        raise AssertionError("review the worker example before running this comparison")
    prefix = prefix.replace("item,size,stop}", "item,size,stop,storage_bytes,pending}")
    source = "use std.process.{batch,enqueue,run_batch,Status}\n" + prefix + DRIVER.read_text()
    c = subprocess.run([compiler_path(), "--file", ENTRY, "--overlay-stdin"], input=source.encode(),
                       stdout=subprocess.PIPE, check=True, timeout=30).stdout
    exe = work / "report"
    monitor = work / "measure"
    for path, code, flags in [(exe, c, ["-I", ROOT / "bootstrap", "-pthread"]), (monitor, MONITOR, [])]:
        subprocess.run([*cc, "-std=c11", "-O3", *flags, "-x", "c", "-", "-lm", "-o", path],
                       input=code, check=True, timeout=60)
    return monitor, exe, subprocess.check_output([*cc, "--version"], text=True).splitlines()[0]


def sums(count, width):
    for i in range(count):
        value, total = (i+42) % 65536, 0
        for _ in range(width):
            value = (value*25173+13849) % 65536
            if 3*8192 <= value < 6*8192:
                total += 1+value % 251
        yield total


def measure(work, count, width, workers, trials, *, pipes=True):
    monitor, exe, compiler = build(work)
    expected = list(sums(count, width))
    modes = [("direct", 0), ("serial", 0), ("shared", 1), ("shared", workers)]
    if pipes:
        modes.extend([("pipes", 1), ("pipes", workers)])
    runs = {}
    for trial in range(trials):
        first = trial % len(modes)
        for mode, jobs in modes[first:]+modes[:first]:
            cmd = [monitor, exe, mode, str(count), str(width), str(jobs), exe]
            start = time.perf_counter_ns()
            run = subprocess.run(cmd, input=b"", capture_output=True, timeout=120, check=True)
            elapsed = time.perf_counter_ns() - start
            values = list(map(int, run.stdout.splitlines()))
            reserved = values.pop() if mode == "shared" else None
            if mode == "shared" and reserved != jobs * width * 16:
                raise AssertionError((mode, jobs, reserved, "expected a 64-bit row layout"))
            if values != expected:
                raise AssertionError(f"{mode} with {jobs} workers returned incorrect or reordered sums")
            name = f"{mode}_{jobs}" if jobs else mode
            case = runs.setdefault(name, {"workers": jobs, "input_mapping_bytes": reserved,
                                          "ns": [], "max_rss_kib": []})
            case["ns"].append(elapsed)
            case["max_rss_kib"].append(int(run.stderr))
    for case in runs.values():
        case["median_seconds"] = median(case["ns"]) / 1e9
        case["median_rows_per_second"] = count * width / case["median_seconds"]
        case["peak_kib"] = max(case["max_rss_kib"])
    return {"cc": compiler, "trials": trials, "batches": count, "rows_per_batch": width,
            "total": sum(expected), "distinct_sums": len(set(expected)), "cases": runs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batches", type=int, default=256)
    parser.add_argument("--width", type=int, default=16384)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--trials", type=int, default=6)
    parser.add_argument("--skip-pipes", action="store_true",
                        help="skip launching a fresh process per batch in small-batch comparisons")
    args = parser.parse_args()
    if not 1 <= args.batches <= 16384 or not 1 <= args.width <= 1048576:
        parser.error("use 1 to 16384 batches of 1 to 1048576 rows")
    if args.trials < 1 or not 2 <= args.workers <= 32:
        parser.error("use positive trials and 2 to 32 workers")
    with TemporaryDirectory() as temp:
        print(json.dumps(measure(Path(temp), args.batches, args.width, args.workers, args.trials,
                                 pipes=not args.skip_pipes),
                         indent=2))


if __name__ == "__main__":
    main()
