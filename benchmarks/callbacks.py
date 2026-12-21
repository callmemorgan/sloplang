"""Measure the cost of checking calls, separately from running generated code."""

import argparse
import json
from pathlib import Path
from statistics import median
import subprocess
from time import perf_counter_ns

from bootstrap.sources import compiler_path


ROOT = Path(__file__).resolve().parents[1]


def chain(size):
    # The last helper invokes a callback. Declaring the callers first makes
    # a solver that rescans every body take one round per forwarding hop.
    helpers = [f"fn run{i}(f:Get)->usize = run{i+1}(f)" for i in range(size - 1)]
    return "\n".join(["type Get = fn()->usize !{clock}", "fn main()->usize = run0(now)",
                      *helpers, f"fn run{size-1}(f:Get)->usize = f()",
                      "fn now()->usize = monotonic_ms()", ""]).encode()


def measure(compilers, trials, args, source=b""):
    samples = {label: [] for label in compilers}
    reference = None
    for i in range(trials + 1):
        for label in (reversed(compilers) if i % 2 else compilers):
            start = perf_counter_ns()
            output = subprocess.check_output([compilers[label], *args], input=source, cwd=ROOT, timeout=60)
            elapsed = perf_counter_ns() - start
            if reference is None:
                reference = output
            if not output or reference != output:
                raise ValueError(f"output mismatch for {label} {args}")
            if i:  # Omit one warmup per compiler.
                samples[label].append(elapsed)
    return reference, {k: round(median(v) / 1e6, 3) for k, v in samples.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, help="also run a compatible earlier compiler")
    parser.add_argument("--trials", type=int, default=7)
    args = parser.parse_args()
    if args.trials < 1:
        parser.error("trials must be positive")
    compilers = {"current": compiler_path()}
    if args.before:
        compilers["before"] = compiler_path(args.before.resolve())
    timings = {}
    for size in (100, 500, 1000, 2000):
        data, timing = measure(compilers, args.trials, ["--index"], chain(size))
        index = json.loads(data)
        if len(index) != size + 2 or any(row["effects"] != ["clock"] for row in index):
            raise ValueError(f"incorrect effect index for {size} forwarding helpers")
        timings[f"chain_{size}"] = timing
    for name in ("sgrep", "sjq", "sdiff"):
        _, timing = measure(compilers, args.trials, ["--root", ".", "--file", f"apps/{name}.slop"])
        timings[name] = timing
    print(json.dumps({"trials": args.trials, "median_ms": timings}, indent=2))


if __name__ == "__main__":
    main()
