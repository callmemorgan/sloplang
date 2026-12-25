"""Time every kernel. Run this only on a quiet computer.

Instruction counts say how much work a build does, and native.py collects them
on any computer. Times also depend on caches, branch prediction and everything
else that is running, so this runner keeps to one core, shuffles the order in
every round, and refuses to start while the computer is busy.

Hot runs repeat the kernel right away. Before each cold run, the driver writes
to 256 MiB of other memory, so the workload has to come from memory again.
"""

import argparse
import json
import os
from pathlib import Path
from random import Random
from statistics import median, quantiles
import subprocess
from time import monotonic

from . import native
from .suite import HERE, cached, cases, names


SAVED = HERE / "times.json"
CACHES = ("hot", "cold")
BUSY = 1.5  # Load average of the last minute.
SHAKY = 0.05  # Flag a time whose middle half spreads over more than this share.


def describe():
    """Return what a reader needs to know about the computer."""
    model = next(line.split(":")[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("model name"))
    governor = Path("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor")
    return {"processor": model, "governor": governor.read_text().strip() if governor.exists() else "unknown"}


def collect(chosen, core, rounds, runs):
    """Return the median time of each process, in nanoseconds, as kernel -> workload -> cache -> build -> rounds."""
    jobs, times = [], {}
    for name in chosen:
        native.measure(name, runs=1)  # Every build has to agree before anything is timed.
        for load in native.WORKLOADS:
            data = getattr(cases(name), load)(Random(f"{name} {load}"))
            path = cached(f"{name}-{load}", [data.hex()], lambda made: made.write_bytes(data))
            for build in native.BUILDS:
                program = native.executable(name, build)[1]
                jobs += [(name, load, cache, build, [program, path, str(runs), *(["cold"] if cache == "cold" else [])]) for cache in CACHES]
    os.sched_setaffinity(0, {core})
    order, started = Random(1), monotonic()
    for number in range(1, rounds + 1):
        order.shuffle(jobs)
        for name, load, cache, build, command in jobs:
            row = json.loads(subprocess.run(command, capture_output=True, check=True).stdout)
            times.setdefault(name, {}).setdefault(load, {}).setdefault(cache, {}).setdefault(build, []).append(row["nanoseconds"][1])
        print(f"round {number} of {rounds}, {monotonic() - started:.0f} s, load {os.getloadavg()[0]:.1f}", flush=True)
    return times


def spread(values):
    """Return how far the middle half of the rounds spreads, as a share of the median."""
    low, _, high = quantiles(values, n=4)
    return (high - low) / median(values)


def show(results):
    times = results["times"]
    for load in native.WORKLOADS:
        for cache in CACHES:
            print(f"\n{load.replace('_', ' ')}, {cache} caches: Slop's time divided by each build's")
            columns = {build: [median(row[load][cache]["slop"]) / median(row[load][cache][build]) for row in times.values()]
                       for build in native.BUILDS if build not in ("slop", "slop-gcc")}
            print(f"{'':16}" + "".join(f"{build:>14}" for build in columns))
            for i, name in enumerate(times):
                print(f"{name:16}" + "".join(f"{column[i]:14.2f}" for column in columns.values()))
            print(f"{'geometric mean':16}" + "".join(f"{native.geometric_mean(column):14.2f}" for column in columns.values()))
    shaky = [(spread(values), name, load, cache, build) for name, loads in times.items() for load, caches in loads.items()
             for cache, builds in caches.items() for build, values in builds.items() if spread(values) > SHAKY]
    print(f"\n{len(shaky)} times spread over more than {SHAKY:.0%}" + "".join(f"\n  {s:.0%} {' '.join(rest)}" for s, *rest in sorted(shaky, reverse=True)[:10]))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("kernels", nargs="*", help="kernels to time (default: all)")
    parser.add_argument("--core", type=int, default=0, help="the processor core to use (default: 0)")
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--runs", type=int, default=3, help="runs per process (default: 3)")
    parser.add_argument("--busy", action="store_true", help="start on a busy computer and save nothing, to test the runner")
    parser.add_argument("--show", action="store_true", help="print the saved times")
    args = parser.parse_args()
    if args.show:
        show(json.loads(SAVED.read_text()))
        return
    before = os.getloadavg()[0]
    if before > BUSY and not args.busy:
        parser.error(f"the computer is busy (load {before:.1f}). Wait until the load is below {BUSY}")
    times = collect(args.kernels or names(), args.core, args.rounds, args.runs)
    results = {**describe(), "core": args.core, "runs_per_process": args.runs, "load_before": before, "load_after": os.getloadavg()[0], "times": times}
    if not args.busy:
        SAVED.write_text(json.dumps(results, indent=1) + "\n")
    show(results)


if __name__ == "__main__":
    main()
