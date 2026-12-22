"""Compare sts with TypeScript over whole directories.

Usage: TS_API=PACKAGE python3 -I tools/ts/compare.py STS DIR... [--show N]
Every .ts, .tsx, .mts and .cts file that is valid UTF-8 is parsed by both.
The tree, texts, flags and error codes and spans must all agree.
"""
import concurrent.futures as futures
import difflib
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ORACLE = Path(__file__).resolve().with_name("oracle.mjs")
KINDS = (".ts", ".tsx", ".mts", ".cts")


def readable(path):
    try:
        path.read_bytes().decode()
        return True
    except UnicodeDecodeError:
        return False


def hashes(command):
    done = subprocess.run(command, capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(f"{command[0]} failed: {done.stderr[:400]}")
    return {row[2]: tuple(row[:2]) for row in (line.split(" ", 2) for line in done.stdout.splitlines())}


def main():
    args = sys.argv[1:]
    show = int(args.pop(args.index("--show") + 1)) if "--show" in args else 0
    args = [arg for arg in args if arg != "--show"]
    if len(args) < 2 or "TS_API" not in os.environ:
        raise SystemExit(__doc__)
    sts = Path(args[0]).resolve()
    found = sorted(path.resolve() for root in args[1:] for path in Path(root).rglob("*")
                   if path.suffix in KINDS and path.is_file())
    files = [path for path in found if readable(path)]
    if not files:
        raise SystemExit("no TypeScript files found")
    jobs = min(8, os.cpu_count() or 1)
    with tempfile.TemporaryDirectory() as work, futures.ThreadPoolExecutor() as pool:
        full = Path(work) / "all"
        full.write_text("".join(f"{path}\n" for path in files))
        want, runs = {}, []
        for i in range(jobs):
            part = Path(work) / f"list{i}"
            part.write_text("".join(f"{path}\n" for path in files[i::jobs]))
            if files[i::jobs]:
                runs.append(pool.submit(hashes, [sts, "hash", part]))
            want[i] = pool.submit(hashes, ["node", "--stack-size=6000", ORACLE, "hash", full, str(i), str(jobs), work])
        got = {path: value for run in runs for path, value in run.result().items()}
        expected = {path: value for run in want.values() for path, value in run.result().items()}
        bad = [str(path) for path in files
               if str(path) not in expected or got.get(str(path)) != expected[str(path)]]
        for path in bad[:show]:
            left = subprocess.run(["node", "--stack-size=6000", ORACLE, "tree", path, Path(work) / "one"],
                                  capture_output=True, text=True).stdout.splitlines()
            right = subprocess.run([sts, "tree", path], capture_output=True, text=True).stdout.splitlines()
            print(*list(difflib.unified_diff(left, right, "typescript", path, lineterm="", n=1))[:12], sep="\n")
    size = sum(path.stat().st_size for path in files)
    print(f"{len(files) - len(bad)} of {len(files)} files match ({size} bytes, "
          f"{len(found) - len(files)} skipped as not UTF-8)")
    for path in bad[:20]:
        print(f"differs: {path}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
