"""Compare sts with TypeScript over whole directories.

Usage: TS_API=PACKAGE python3 -I tools/ts/compare.py STS DIR... [--bind|--graph] [--show N]
Every .ts, .tsx, .mts and .cts file that is valid UTF-8 is parsed by both.
The tree, texts, flags and error codes and spans must all agree. With --bind,
so must what the binder adds: its flags, its errors and the symbol of every
named declaration. --graph compares every scope, symbol and flow node with
TypeScript's own binder, and takes the program built from graph.go as TS_GRAPH.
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


def agree(got, want):
    """A dash stands for symbols that TypeScript's checker has changed since they were bound."""
    return got[0] == want[0] and want[1] in (got[1], "-") and got[2] == want[2]


def hashes(command, files, *, merged=False):
    """Require one complete, well-formed row per input before comparing results."""
    done = subprocess.run(command, capture_output=True, text=True)
    tool = command[0]
    if done.returncode:
        raise SystemExit(f"{tool} failed: {done.stderr[:400]}")
    pending = set(map(str, files))
    result = {}
    lines = done.stdout.split("\n")
    if lines.pop():
        raise SystemExit(f"{tool} returned an incomplete final row")
    for line in lines:
        row = line.split(" ", 3)
        if len(row) != 4:
            raise SystemExit(f"{tool} returned a malformed row {line[:120]!r}")
        path = row[3]
        if path not in pending:
            raise SystemExit(f"{tool} returned a duplicate or unexpected file {path!r}")
        for i, value in enumerate(row[:3]):
            if merged and i == 1 and value == "-":
                continue
            if not (value.isascii() and value.isdecimal() and len(value) <= 10 and int(value) < 2**32):
                raise SystemExit(f"{tool} returned an invalid hash for {path!r}")
        pending.remove(path)
        result[path] = tuple(row[:3])
    if pending:
        raise SystemExit(f"{tool} returned {len(result)} of {len(files)} rows. Missing {min(pending)!r}")
    return result


def main():
    args = sys.argv[1:]
    show = int(args.pop(args.index("--show") + 1)) if "--show" in args else 0
    graph = "--graph" in args
    tree, hashed = (("graph", "hash-graph") if graph else
                    ("bind", "hash-bind") if "--bind" in args else ("tree", "hash"))
    args = [arg for arg in args if arg not in ("--show", "--bind", "--graph")]
    if len(args) < 2 or ("TS_GRAPH" if graph else "TS_API") not in os.environ:
        raise SystemExit(__doc__)
    sts = Path(args[0]).resolve()
    found = sorted({path.resolve() for root in args[1:] for path in Path(root).rglob("*")
                    if path.suffix in KINDS and path.is_file()})
    if any("\n" in str(p) or "\r" in str(p) for p in found):
        raise SystemExit("comparison lists cannot represent paths containing a line break")
    files = [path for path in found if readable(path)]
    if not files:
        raise SystemExit("no TypeScript files found")
    jobs = min(8, os.cpu_count() or 1, len(files))
    with tempfile.TemporaryDirectory() as work, futures.ThreadPoolExecutor() as pool:
        full = Path(work) / "all"
        full.write_text("".join(f"{path}\n" for path in files))
        want, runs = [], []
        for i in range(jobs):
            batch = files[i::jobs]
            part = Path(work) / f"list{i}"
            part.write_text("".join(f"{path}\n" for path in batch))
            runs.append(pool.submit(hashes, [sts, hashed, part], batch))
            command = ([os.environ["TS_GRAPH"], hashed, part] if graph else
                       ["node", "--stack-size=6000", ORACLE, hashed, full, str(i), str(jobs), work])
            want.append(pool.submit(hashes, command, batch, merged=hashed == "hash-bind"))
        got = {path: value for run in runs for path, value in run.result().items()}
        expected = {path: value for run in want for path, value in run.result().items()}
        bad = [str(path) for path in files if not agree(got[str(path)], expected[str(path)])]
        for path in bad[:show]:
            command = ([os.environ["TS_GRAPH"], tree, path] if graph else
                       ["node", "--stack-size=6000", ORACLE, tree, path, Path(work) / "one"])
            left, right = (subprocess.run(run, capture_output=True, text=True, errors="replace").stdout.splitlines()
                           for run in (command, [sts, tree, path]))
            print(*list(difflib.unified_diff(left, right, "typescript", path, lineterm="", n=1))[:12], sep="\n")
    size = sum(path.stat().st_size for path in files)
    print(f"{len(files) - len(bad)} of {len(files)} files match ({size} bytes, "
          f"{len(found) - len(files)} skipped as not UTF-8)")
    changed = [path for path in files if expected[str(path)][1] == "-"]
    if changed:
        print(f"symbols not compared in {len(changed)} files that TypeScript's checker had changed")
    for path in bad[:20]:
        print(f"differs: {path}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
