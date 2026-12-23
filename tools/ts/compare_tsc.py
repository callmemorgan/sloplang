"""Run two builds of the same tsc and compare everything they produce.

    compare_tsc.py GO SLOP LIBS [--emit] [--jobs N] [--time S] [--option=X]... PATH...

A PATH is a project directory, a source file, or @LIST with one path a line.
The exit status, stdout and stderr must match separately. With --emit, the
bytes and permissions of every written file must also match.
"""
import argparse
import collections
import concurrent.futures
from itertools import zip_longest
import os
import pathlib
import resource
import subprocess
import sys
import tempfile
import time


def deep_stack():
    hard = resource.getrlimit(resource.RLIMIT_STACK)[1]
    resource.setrlimit(resource.RLIMIT_STACK, (hard, hard))


def files_in(root):
    """Map each file under a directory to its bytes and permissions."""
    return {str(p.relative_to(root)): (p.read_bytes(), p.stat().st_mode) for p in sorted(root.rglob("*")) if p.is_file()}


def run(tool, path, args, out):
    path = pathlib.Path(path).resolve()
    command = [tool, *args.option]
    if args.emit:
        # TypeScript removes the output directory from what it reads, so both
        # tools must use the same one.
        command += ["--noEmit", "false", "--outDir", str(out)]
    if path.is_dir():
        where = path
    else:
        where = path.parent
        command += ["--ignoreConfig", path.name]
    start = time.monotonic()
    try:
        done = subprocess.run(command, cwd=where, capture_output=True, timeout=args.time,
                              env={**os.environ, "TS_LIBS": str(pathlib.Path(args.libs).resolve())},
                              preexec_fn=deep_stack)
        code, text, error = done.returncode, done.stdout, done.stderr
    except subprocess.TimeoutExpired:
        code, text, error = "timeout", b"", b""
    seconds = time.monotonic() - start
    written = {}
    if out.exists():
        written = files_in(out)
        for name in written:
            (out / name).unlink()
    return code, text, written, error, seconds


def difference(left, right):
    """Show the first changed line, including a missing final newline."""
    for a, b in zip_longest(left.splitlines(keepends=True), right.splitlines(keepends=True)):
        if a != b:
            return " | ".join("<end>" if line is None else repr(line[:160]) for line in (a, b))


def compare(path, args):
    with tempfile.TemporaryDirectory() as temp:
        out = pathlib.Path(temp) / "out"
        want = run(args.go, path, args, out)
        got = run(args.slop, path, args, out)
    if "timeout" in (want[0], got[0]):
        why = "timeout"
    elif b"Slop runtime error" in got[3]:
        why = "stopped: " + got[3].decode(errors="replace").splitlines()[0][:120]
    elif want[0] != got[0]:
        why = f"exit {want[0]} became {got[0]}"
    elif got[0] < 0:
        why = f"signal {-got[0]}"
    elif want[1] != got[1]:
        why = "text: " + difference(want[1], got[1])
    elif want[3] != got[3]:
        why = "stderr: " + difference(want[3], got[3])
    elif want[2] != got[2]:
        names = [n for n in sorted(want[2].keys() | got[2].keys()) if want[2].get(n) != got[2].get(n)]
        why = "files: " + ", ".join(names[:4])
    else:
        why = ""
    return path, why, len(want[2]), want[1].count(b": error TS"), want[4], got[4]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("go")
    parser.add_argument("slop")
    parser.add_argument("libs")
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--emit", action="store_true")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--time", type=float, default=120)
    parser.add_argument("--option", action="append", default=[])
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    args.go, args.slop = (str(pathlib.Path(p).resolve()) for p in (args.go, args.slop))
    paths = []
    for p in args.paths:
        paths += pathlib.Path(p[1:]).read_text().split() if p.startswith("@") else [p]
    same = files = errors = 0
    seconds = [0.0, 0.0]
    reasons = collections.Counter()
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        for path, why, n, e, a, b in pool.map(lambda p: compare(p, args), paths):
            seconds[0] += a
            seconds[1] += b
            if why:
                reasons[why.split(":")[0]] += 1
                print(f"DIFFERENT {path}\n  {why}", flush=True)
            else:
                same, files, errors = same + 1, files + n, errors + e
            if args.verbose:
                print(f"{'different' if why else 'same':9} {a:7.2f} {b:7.2f} {n:5} files {e:4} errors {path}", flush=True)
    print(f"{same} of {len(paths)} the same, with {errors} errors and {files} files; "
          f"{seconds[0]:.1f} s and {seconds[1]:.1f} s")
    for why, n in reasons.most_common():
        print(f"  {n} {why}")
    sys.exit(same != len(paths))


if __name__ == "__main__":
    main()
