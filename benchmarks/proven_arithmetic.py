"""Time the C that a verified build releases, with and without --keep-checks.

Both programs come from the same proof. The two sums can use SIMD once their
checks are gone. The binary search is a control that has little to gain.
"""

import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory

from bootstrap.sources import compiler_path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "benchmarks/proven_arithmetic.slop"
IMPORTS = ("byte_total", "lower_bound", "halves")
KERNELS = ("total", "signed_total", "lower_bound")
HARNESS = r"""
#undef main
#include <time.h>
#define KEEP __attribute__((noinline))
KEEP static size_t run_total(Bytes xs) { return sl_1_total(xs); }
KEEP static int64_t run_signed(SlopView xs) { return sl_0_signed_total(xs); }
KEEP static size_t run_search(Bytes xs, uint8_t key) { return sl_2_lower_bound(xs, key); }
static double now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1e3 + t.tv_nsec * 1e-6;
}
int main(void) {
    enum { N = 1 << 16 };
    static uint8_t bytes[N], sorted[N];
    static int16_t words[N];
    uint32_t seed = 1;
    for (size_t i = 0; i < N; i++) {
        seed = seed * 1664525u + 1013904223u;
        bytes[i] = (uint8_t)(seed >> 24);
        words[i] = (int16_t)((int32_t)(seed >> 16) - 32768);
        sorted[i] = (uint8_t)(i >> 8);
    }
    size_t a = 0, c = 0;
    int64_t b = 0;
    double t0 = now();
    for (int k = 0; k < 6000; k++) { __asm__ volatile("" ::: "memory"); a += run_total((Bytes){bytes, N}); }
    double t1 = now();
    for (int k = 0; k < 6000; k++) { __asm__ volatile("" ::: "memory"); b += run_signed((SlopView){.data=words, .len=N}); }
    double t2 = now();
    for (int k = 0; k < 2000000; k++) {
        seed = seed * 1664525u + 1013904223u;
        c += run_search((Bytes){sorted, N}, (uint8_t)(seed >> 24));
    }
    double t3 = now();
    printf("%.3f %.3f %.3f %zu %lld %zu\n", t1-t0, t2-t1, t3-t2, a, (long long)b, c);
    return 0;
}
"""


def released(work, keep):
    """Ask the build driver for its C. Never edit the translation by hand."""
    command = [sys.executable, ROOT / "lab/verified.py", compiler_path(), ROOT, "prepare", "--work", work,
               "--file", work / SOURCE.name, "--hosted", "--json"]
    if keep:
        command.append("--keep-checks")
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
    report, _ = json.loads((work / "verification.json").read_bytes())
    return (work / "program.c").read_text(), report["arithmetic"]


def measure(compilers, runs):
    result = {"runs": runs, "compilers": {}}
    with TemporaryDirectory() as name:
        work = Path(name)
        shutil.copy(SOURCE, work)
        for item in IMPORTS:
            # An imported file cannot have its own entry point.
            text = (ROOT / f"examples/contracts/{item}.slop").read_text()
            (work / f"{item}.slop").write_text(text.split("fn main(", 1)[0])
        programs = {label: released(work, label == "kept") for label in ("kept", "removed")}
        result["sites"] = programs["removed"][1]["sites"]
        for cc in compilers:
            exes = {}
            for label, (code, _) in programs.items():
                exes[label] = work / f"{Path(shlex.split(cc)[0]).name}-{label}"
                subprocess.run([*shlex.split(cc), "-std=gnu11", "-O2", "-w", "-pthread", "-I", ROOT / "bootstrap",
                                "-x", "c", "-", "-lm", "-o", exes[label]],
                               input="#define main slop_main\n" + code + HARNESS, text=True, check=True)
            times = {label: [] for label in exes}
            answers = set()
            for turn in range(runs):
                # Alternate the order so drift affects both sides.
                for label in list(exes)[::1 if turn % 2 else -1]:
                    row = subprocess.check_output([exes[label]], text=True).split()
                    times[label].append([float(x) for x in row[:3]])
                    answers.add(tuple(row[3:]))
            if len(answers) != 1:
                raise ValueError(f"the two builds disagree ({answers})")
            version = subprocess.check_output([*shlex.split(cc), "--version"], text=True).splitlines()[0]
            rows = {}
            for i, kernel in enumerate(KERNELS):
                samples = {label: sorted(t[i] for t in times[label]) for label in times}
                rows[kernel] = {label: {"median_ms": round(median(v), 1), "min_ms": round(v[0], 1),
                                        "max_ms": round(v[-1], 1)} for label, v in samples.items()}
                rows[kernel]["speedup"] = round(median(samples["kept"]) / median(samples["removed"]), 2)
            result["compilers"][cc] = {"version": version, "kernels": rows}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cc", action="append", help="C compiler to test. Repeat for several")
    parser.add_argument("--runs", type=int, default=7)
    args = parser.parse_args()
    if args.runs < 3:
        parser.error("use at least three runs")
    print(json.dumps(measure(args.cc or [os.environ.get("CC", "cc")], args.runs), indent=2))


if __name__ == "__main__":
    main()
