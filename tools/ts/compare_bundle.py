"""Compare two builds of esbuild on the same inputs.

    compare_bundle.py GO SLOP [--option=OPTION]... PATH...

Each PATH is an entry point, or @FILE for a list of them. Both programs run in
the entry point's directory with the same options and must give the same exit
status, the same text, and output files with the same names, bytes and
permissions. Text goes without its timing line, and its messages can come in any
order, because Go reads files on several threads. Pass --option=--log-limit=0 to
see every message.
"""
import argparse
import collections
import concurrent.futures
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from tools.ts.compare_tsc import files_in  # noqa: E402
from tools.ts.translate import deep_stack  # noqa: E402


def run(tool, path, args, out):
    command = [tool, path.name, f"--outdir={out}", *args.option]
    if args.metafile:
        command.append(f"--metafile={out}/meta.json")
    start = time.monotonic()
    try:
        done = subprocess.run(command, cwd=path.parent, capture_output=True, timeout=args.time, stdin=subprocess.DEVNULL,
                              preexec_fn=deep_stack)
        code, text = done.returncode, done.stdout + b"\0" + re.sub(rb"Done in \S+", b"Done", done.stderr)
    except subprocess.TimeoutExpired:
        code, text = "timeout", b""
    seconds = time.monotonic() - start
    written = files_in(out) if out.exists() else {}
    for name in written:
        (out / name).unlink()
    return code, text, written, seconds


def messages(text):
    return sorted(re.split(rb"\0|\n\n(?=\S)", text))


def compare(path, args):
    path = pathlib.Path(path).resolve()
    with tempfile.TemporaryDirectory() as temp:
        # The output directory can show up in messages, so both use one.
        out = pathlib.Path(temp) / "out"
        want, got = (run(tool, path, args, out) for tool in (args.go, args.slop))
    if b"Slop runtime error" in got[1]:
        why = "stopped: " + got[1].split(b"\0")[-1].decode(errors="replace").strip()[:200]
    elif want[0] != got[0]:
        why = f"exit {want[0]} became {got[0]}"
    elif messages(want[1]) != messages(got[1]):
        a, b = want[1].splitlines(), got[1].splitlines()
        k = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        why = "text: " + " | ".join((s[k] if k < len(s) else b"<end>").decode(errors="replace")[:160] for s in (a, b))
    else:
        names = [n for n in sorted(want[2].keys() | got[2].keys()) if want[2].get(n) != got[2].get(n)]
        why = "files: " + ", ".join(names[:4]) if names else ""
    return path, why, want, got


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("go")
    parser.add_argument("slop")
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--option", action="append", default=[])
    parser.add_argument("--metafile", action="store_true")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--time", type=float, default=120)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    args.go, args.slop = (str(pathlib.Path(p).resolve()) for p in (args.go, args.slop))
    paths = []
    for p in args.paths:
        paths += pathlib.Path(p[1:]).read_text().splitlines() if p.startswith("@") else [p]
    same = files = failed = size = 0
    seconds = [0.0, 0.0]
    reasons = collections.Counter()
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        for path, why, want, got in pool.map(lambda p: compare(p, args), paths):
            seconds[0] += want[3]
            seconds[1] += got[3]
            if why:
                reasons[why.split(":")[0]] += 1
                print(f"DIFFERENT {path}\n  {why}", flush=True)
                continue
            same, files, failed = same + 1, files + len(want[2]), failed + (want[0] != 0)
            size += sum(len(data) for data, _ in want[2].values())
            if args.verbose:
                print(f"same {want[3]:7.2f} {got[3]:7.2f} {len(want[2]):6} files {path}", flush=True)
    print(f"{same} of {len(paths)} the same, {failed} with errors, {files} files with {size} bytes;"
          f" {seconds[0]:.1f} s and {seconds[1]:.1f} s")
    for why, n in reasons.most_common():
        print(f"  {n:5} {why}")
    return same != len(paths)


if __name__ == "__main__":
    sys.exit(main())
