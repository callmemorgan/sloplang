"""Compare shared immutable pages with full copies and replay on 64-bit Linux."""

import argparse
import json
import os
from pathlib import Path
import shlex
from statistics import median
import subprocess
from tempfile import TemporaryDirectory

from bootstrap.sources import compiler_path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = Path(__file__).with_name("history")
METHODS = ("copies", "shared", "borrowed", "replay")
AUDIT = ("sum", "rows_checked", "allocations", "resizes", "frees", "build_peak",
         "update_peak", "baseline", "retained_all", "retained_last", "final")
STAGES = ("build", "edit", "read_all", "retire", "read_last", "cleanup")


def run(cmd):
    return subprocess.run(cmd, check=True, timeout=120, stdout=subprocess.PIPE).stdout


def build(work):
    cc = shlex.split(os.environ.get("CC", "cc"))
    generated = run([compiler_path(), "--file", SOURCES / "versions.slop"])
    # Intercept only the two output calls in the generated benchmark.
    for original, replacement, count in [(b"slop_int_print_unsigned(", b"checkpoint(", 15),
                                         (b"slop_int_write_unsigned(", b"OBSERVE(", 5)]:
        if generated.count(original) != count:
            raise AssertionError(f"check instrumentation for {original!r}")
        generated = generated.replace(original, replacement)
    (work / "versions.c").write_bytes(generated)
    base = [*cc, "-O3", "-std=c11", "-pthread", "-I", work, "-I", ROOT / "bootstrap",
            SOURCES / "driver.c", "-lm"]
    wrap = [f"-Wl,--wrap={fn}" for fn in ("malloc", "realloc", "calloc", "free")]
    run([*base, "-fno-builtin", "-DAUDIT", *wrap, "-o", work / "audit"])
    run([*base, "-o", work / "measure"])
    return run([*cc, "--version"]).decode().splitlines()[0]


def compare(work, rows, branches, refilter, trials):
    args = [str(rows), str(branches), str(int(refilter))]
    samples = {method: [] for method in METHODS}
    audit = {}
    for method in METHODS:
        values = run([work / "audit", *args, method]).split()
        audit[method] = dict(zip(AUDIT, map(int, values), strict=True))
        audit[method]["peak"] = max(audit[method]["build_peak"], audit[method]["update_peak"])
    for field in ("sum", "rows_checked"):
        if len({a[field] for a in audit.values()}) != 1:
            raise AssertionError(f"methods disagree on {field}")
    for i in range(trials):
        start = i % len(METHODS)
        for method in METHODS[start:] + METHODS[:start]:
            total, *times = map(int, run([work / "measure", *args, method]).split())
            if total != audit[method]["sum"]:
                raise AssertionError("audit and timed build disagree")
            stage = dict(zip(STAGES, times, strict=True))
            stage["total"] = sum(times)
            samples[method].append(stage)
    return {"rows": rows, "branches": branches, "refilter": refilter, "audit": audit,
            "median_ns": {k: {stage: median(s[stage] for s in seq) for stage in seq[0]}
                          for k, seq in samples.items()}, "samples_ns": samples}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=65536)
    parser.add_argument("--branches", type=int, default=32)
    parser.add_argument("--trials", type=int, default=9)
    args = parser.parse_args()
    if not (1 <= args.rows <= 1048576 and 2 <= args.branches <= 256
            and args.rows * args.branches <= 8388608 and args.trials >= 1):
        parser.error("use 1 to 1048576 rows, 2 to 256 branches, <=8388608 combined rows and positive trials")
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        compiler = build(work)
        results = [compare(work, args.rows, branches, refilter, args.trials)
                   for branches, refilter in [(1, False), (args.branches, False), (1, True)]]
        print(json.dumps({"compiler": compiler, "trials": args.trials, "cases": results}, indent=2))


if __name__ == "__main__":
    main()
