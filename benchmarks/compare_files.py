"""Compare builds of one program with and without the checks that a proof made redundant.

Only the library that counts differing bytes is proved. The rest of
examples/compare_files.slop reads its arguments and files, which Slop can't
prove yet. The benchmark builds it with two versions of that library. They have
the same contract.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from benchmarks.instructions import Unavailable, measure
from benchmarks.proven_arithmetic import pin
from bootstrap.sources import compiler_path


ROOT = Path(__file__).resolve().parents[1]
APP = Path("examples/compare_files.slop")
LISTING = APP.with_suffix(".modules.json")
LIBRARY = Path("examples/contracts/differences.slop")
LIBRARIES = {"one counter": ROOT / "benchmarks/one_counter.slop", "a counter per block": ROOT / LIBRARY}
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
    """Copy the program, swap in a library and prove it."""
    (folder / LIBRARY).parent.mkdir(parents=True)
    for path in (APP, LISTING):
        shutil.copy(ROOT / path, folder / path)
    shutil.copy(library, folder / LIBRARY)
    row, = json.loads((folder / LISTING).read_bytes())
    subprocess.run([sys.executable, ROOT / "tools/certify.py", folder / LIBRARY, "--library", row["entry"], "--no-z3",
                    "-o", folder / LISTING.parent / row["proof"]], check=True, stdout=subprocess.DEVNULL)


def build(folder, number, cc, keep):
    # Two compilers can have the same file name.
    exe = folder / f"{number}-{'kept' if keep else 'removed'}"
    subprocess.run([ROOT / "slop", "build", folder / APP, "--root", folder, "--no-verify",
                    "--module-proofs", folder / LISTING, *["--keep-checks"] * keep, "-o", exe],
                   env={**os.environ, "CC": cc, "SLOPC": str(compiler_path()), "PYTHON": sys.executable},
                   check=True, stdout=subprocess.DEVNULL)
    return exe


def compare(exes, files, answers, runs):
    result = {}
    for name, answer in answers.items():
        best = {}
        for turn in range(runs):
            # Alternate the order so drift affects both builds.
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
        with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
            list(pool.map(project, folders.values(), LIBRARIES.values()))
            jobs = {(cc, label, keep): pool.submit(build, folders[label], number, cc, keep)
                    for number, cc in enumerate(compilers) for label in LIBRARIES for keep in (True, False)}
            exes = {key: job.result() for key, job in jobs.items()}
        pin()
        result = {"bytes": SIZE, "runs": args.runs, "compilers": {}}
        for cc in compilers:
            version = subprocess.check_output([cc, "--version"], text=True).splitlines()[0]
            rows = {label: compare({"kept": exes[cc, label, True], "removed": exes[cc, label, False]},
                                   files, answers, args.runs) for label in LIBRARIES}
            result["compilers"][cc] = {"version": version, "libraries": rows}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Unavailable as error:
        sys.exit(str(error))
