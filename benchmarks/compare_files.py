"""Compare builds of one program with and without the checks that a proof made redundant.

Only the library that counts differing bytes is proved. The rest of
examples/compare_files.slop reads its arguments and files, which Slop can't
prove yet. The benchmark builds it with four versions of that library. One
has no contract. The last one requires inputs of the same length, which the
program tests itself. Another build leaves out the versions for AVX2, as if the
processor were older.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import random
import shlex
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from benchmarks.instructions import Unavailable, measure
from benchmarks.proven_arithmetic import pin
from bootstrap.sources import compiler_path


ROOT = Path(__file__).resolve().parents[1]
APP = Path("examples/compare_files.slop")
LIBRARY = Path("examples/contracts/differences.slop")
LIBRARIES = {"no contract": ROOT / "benchmarks/no_contract.slop", "one counter": ROOT / "benchmarks/one_counter.slop",
             "a counter per block": ROOT / LIBRARY, "equal lengths": ROOT / "benchmarks/equal_lengths.slop"}
# The first build even checks the additions that the compiler knows to be safe. Setting the include guard
# of a header leaves it out.
BUILDS = {"kept": "-DSLOP_KEEP_CHECKS", "removed": "", "removed, no AVX2": "-DSLOP_VERSIONS_H"}
SIZE = 1 << 24


def inputs(work):
    """Write a file, a copy with 1,024 changed bytes and a file of unrelated bytes."""
    first = random.Random(1).randbytes(SIZE)
    near = bytearray(first)
    for i in range(0, SIZE, SIZE // 1024):
        near[i] ^= 1
    others = {"nearly equal": bytes(near), "different": random.Random(2).randbytes(SIZE)}
    files = {}
    for i, (name, data) in enumerate([("first", first), *others.items()]):
        files[name] = work / f"input-{i}"
        files[name].write_bytes(data)
    answers = {name: sum(map(int.__ne__, first, data)) for name, data in others.items()}
    return files, answers


def project(folder, library):
    """Copy the program and swap in a library."""
    (folder / LIBRARY).parent.mkdir(parents=True)
    shutil.copy(ROOT / APP, folder / APP)
    shutil.copy(library, folder / LIBRARY)


def build(folder, number, cc, label):
    # Two compilers can have the same file name.
    exe = folder / f"{number}-{list(BUILDS).index(label)}"
    script = exe.with_suffix(".sh")
    script.write_text(f'#!/bin/sh\nexec {shlex.quote(cc)} {BUILDS[label]} "$@"\n')
    script.chmod(0o700)
    subprocess.run([ROOT / "slop", "build", "--partial", "--no-z3", folder / APP, "--root", folder,
                    *["--keep-checks"] * (label == "kept"), "-o", exe],
                   env={**os.environ, "CC": str(script), "SLOPC": str(compiler_path()), "PYTHON": sys.executable},
                   check=True, stdout=subprocess.DEVNULL)
    return exe


def compare(exes, files, answers, runs):
    result = {}
    for name, answer in answers.items():
        best = {}
        for turn in range(runs):
            # Alternate the order so drift affects all builds.
            for label in list(exes)[::1 if turn % 2 else -1]:
                ran, *counts = measure([exes[label], files["first"], files[name]])
                if (ran.returncode, ran.stdout) != (1, b"%d\n" % answer):
                    raise ValueError(f"wrong answer for {name} inputs ({ran})")
                best[label] = list(map(min, counts, best.get(label, counts)))
        units = "instructions", "cycles", "seconds"
        result[name] = {label: dict(zip(units, counts)) for label, counts in best.items()}
        result[name]["ratio"] = {unit: round(kept / removed, 2)
                                 for unit, kept, removed in zip(units, best["kept"], best["removed"])}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cc", action="append", help="C compiler to test, without flags. Repeat for several")
    parser.add_argument("--runs", type=int, default=9, help="times to run each build. Keeps the lowest counts (default: 9)")
    args = parser.parse_args()
    if args.runs < 3:
        parser.error("use at least three runs")
    compilers = list(dict.fromkeys(args.cc or [os.environ.get("CC", "cc")]))
    for cc in compilers:
        if not shutil.which(cc):
            parser.error(f"cannot find the C compiler {cc!r}. Leave out any flags")
    measure(["true"])  # Stop now if this computer can't count.
    with TemporaryDirectory() as name:
        work = Path(name)
        files, answers = inputs(work)
        folders = {label: work / str(i) for i, label in enumerate(LIBRARIES)}
        for label, folder in folders.items():
            project(folder, LIBRARIES[label])
        with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
            jobs = {(cc, label, kind): pool.submit(build, folders[label], number, cc, kind)
                    for number, cc in enumerate(compilers) for label in LIBRARIES for kind in BUILDS}
            exes = {key: job.result() for key, job in jobs.items()}
        pin()
        result = {"bytes": SIZE, "runs": args.runs, "compilers": {}}
        for cc in compilers:
            version = subprocess.check_output([cc, "--version"], text=True).splitlines()[0]
            rows = {label: compare({kind: exes[cc, label, kind] for kind in BUILDS}, files, answers, args.runs)
                    for label in LIBRARIES}
            result["compilers"][cc] = {"version": version, "libraries": rows}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Unavailable as error:
        sys.exit(str(error))
