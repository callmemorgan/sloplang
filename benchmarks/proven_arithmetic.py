"""Time the C that a verified build releases, with and without --keep-checks.

Both builds come from the same proof. The two sums can use SIMD once their
checks are gone. The two binary searches meet the same contract, but only one
has to branch on the data. A third build, "bare", also drops the index and loop
measure checks. Slop never ships that one.

Moving unchanged code to another address can change its speed by 10% or more,
so every build runs at eight addresses. Compare medians and look at the spread.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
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
ADDRESSES = range(0, 128, 16)
LOADS = ("known keys", "chained keys", "same key", "known keys, 16 MiB", "chained keys, 16 MiB")
KERNELS = ("total", "signed_total", *(f"{name}, {load}" for name in ("lower_bound", "halving_bound") for load in LOADS))
# For the bare build. Slop uses these names for its byte index and loop measure checks.
# The runtime's own inline functions come before the last header and keep theirs.
LAST_HEADER = '#include "system.h"\n'
BARE = ("#define at(s, i) ((s).data[(i)])\n#define require(ok, why) ((void)sizeof(ok))\n"
        "#define progress(limit, before, now) ((void)(before))\n")
HARNESS = r"""
#undef main
#include <time.h>
// Start each timed function OFFSET bytes after a page boundary. A no-op is one byte on x86.
#if defined(__x86_64__) || defined(__i386__)
#define NOPS OFFSET
#else
#define NOPS (OFFSET / 4)
#endif
#define TIMED __attribute__((noinline, aligned(4096), patchable_function_entry(NOPS, NOPS))) static
TIMED size_t run_total(Bytes xs) { return sl_1_total(xs); }
TIMED int64_t run_signed(SlopView xs) { return sl_0_signed_total(xs); }
TIMED size_t run_lower(Bytes xs, uint8_t key) { return sl_3_lower_bound(xs, key); }
TIMED size_t run_halving(Bytes xs, uint8_t key) { return sl_0_halving_bound(xs, key); }
// Volatile pointers stop the optimizer from fitting a function to these arguments.
static size_t (*volatile total)(Bytes) = run_total;
static int64_t (*volatile signed_total)(SlopView) = run_signed;
static size_t (*volatile search[])(Bytes, uint8_t) = {run_lower, run_halving};
static volatile size_t zero;
static double now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1e9 + t.tv_nsec;
}
enum { N = 1 << 16, LARGE = 1 << 24, KEYS = 1 << 14, PASSES = 8, SLICES = 20 };
// Interrupts only add time, so keep the fastest of many short slices.
#define TIME(calls, ...) do { \
    double best = 1e300; \
    size_t sum = 0; \
    for (int s = 0; s < SLICES; s++) { \
        double start = now(); \
        for (int k = 0; k < (calls); k++) { __VA_ARGS__; } \
        double spent = now() - start; \
        if (spent < best) best = spent; \
    } \
    printf("%.3f %zu\n", best / (calls), sum); \
} while (0)
int main(void) {
    static uint8_t bytes[N], sorted[N], large[LARGE], keys[KEYS];
    static int16_t words[N];
    uint32_t seed = 1;
    for (size_t i = 0; i < N; i++) {
        seed = seed * 1664525u + 1013904223u;
        bytes[i] = (uint8_t)(seed >> 24);
        words[i] = (int16_t)((int32_t)(seed >> 16) - 32768);
        sorted[i] = (uint8_t)(i >> 8);
        if (i < KEYS) keys[i] = bytes[i];
    }
    for (size_t i = 0; i < LARGE; i++) large[i] = (uint8_t)(i >> 16);
    TIME(PASSES, sum += total((Bytes){bytes, N}));
    TIME(PASSES, sum += (size_t)signed_total((SlopView){.data=words, .len=N}));
    for (int f = 0; f < 2; f++) {
        // A chained key waits for the last answer. Masking with zero leaves the key unchanged.
        size_t last = 0;
        TIME(KEYS, sum += search[f]((Bytes){sorted, N}, keys[k]));
        TIME(KEYS, sum += last = search[f]((Bytes){sorted, N}, keys[k] ^ (uint8_t)(last & zero)));
        TIME(KEYS, sum += search[f]((Bytes){sorted, N}, 98));
        TIME(KEYS, sum += search[f]((Bytes){large, LARGE}, keys[k]));
        TIME(KEYS, sum += last = search[f]((Bytes){large, LARGE}, keys[k] ^ (uint8_t)(last & zero)));
    }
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


def without_checks(code):
    """Also drop the checks that a verified build keeps in these loops."""
    if code.count(LAST_HEADER) != 1:
        raise ValueError("cannot find the last header of the runtime")
    return code.replace(LAST_HEADER, LAST_HEADER + BARE)


def pin():
    """Stay on one core. Cores in the same computer can differ in speed and cache size."""
    if hasattr(os, "sched_setaffinity"):
        os.sched_setaffinity(0, {max(os.sched_getaffinity(0))})


def measure(compilers, runs):
    result = {"runs": runs, "addresses": len(ADDRESSES), "unit": "ns per call", "compilers": {}}
    with TemporaryDirectory() as name:
        work = Path(name)
        shutil.copy(SOURCE, work)
        for item in IMPORTS:
            # An imported file cannot have its own entry point.
            text = (ROOT / f"examples/contracts/{item}.slop").read_text()
            (work / f"{item}.slop").write_text(text.split("fn main(", 1)[0])
        kept, _ = released(work, True)
        removed, arithmetic = released(work, False)
        programs = {"kept": kept, "removed": removed, "bare": without_checks(removed)}
        result["sites"] = arithmetic["sites"]
        for cc in compilers:
            def build(key):
                label, offset = key
                exe = work / f"{Path(shlex.split(cc)[0]).name}-{label}-{offset}"
                subprocess.run([*shlex.split(cc), "-std=gnu11", "-O2", "-ftree-vectorize", "-fstack-clash-protection", "-w", "-pthread",
                                f"-DOFFSET={offset}", "-I", ROOT / "bootstrap", "-x", "c", "-", "-lm", "-o", exe],
                               input="#define main slop_main\n" + programs[label] + HARNESS, text=True, check=True)
                return key, exe
            with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
                exes = dict(pool.map(build, [(label, offset) for offset in ADDRESSES for label in programs]))
            best, answers = {}, set()
            for turn in range(runs):
                # Alternate the order so drift affects every build.
                for key in list(exes)[::1 if turn % 2 else -1]:
                    rows = [line.split() for line in
                            subprocess.check_output([exes[key]], text=True, preexec_fn=pin).splitlines()]
                    answers.add(tuple(answer for _, answer in rows))
                    best[key] = [min(pair) for pair in zip([float(ns) for ns, _ in rows], best.get(key, [1e300] * len(rows)))]
            if len(answers) != 1:
                raise ValueError(f"the builds disagree ({answers})")
            version = subprocess.check_output([*shlex.split(cc), "--version"], text=True).splitlines()[0]
            kernels = {}
            for i, kernel in enumerate(KERNELS):
                times = {label: [best[label, offset][i] for offset in ADDRESSES] for label in programs}
                kernels[kernel] = {label: {"median": round(median(v), 1), "min": round(min(v), 1), "max": round(max(v), 1)}
                                   for label, v in times.items()}
                kernels[kernel]["speedup"] = round(median(times["kept"]) / median(times["removed"]), 2)
            result["compilers"][cc] = {"version": version, "kernels": kernels}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cc", action="append", help="C compiler to test. Repeat for several")
    parser.add_argument("--runs", type=int, default=3, help="Times to run each build. Keeps the fastest (default: 3)")
    args = parser.parse_args()
    if args.runs < 3:
        parser.error("use at least three runs")
    print(json.dumps(measure(args.cc or [os.environ.get("CC", "cc")], args.runs), indent=2))


if __name__ == "__main__":
    main()
