"""Compare two builds of tsc over a series of incremental builds.

    compare_build.py GO SLOP LIBS PROJECT --edit FILE [--arg=ARG]...

PROJECT is a directory. The script copies it once for each compiler and edits
FILE, a path inside it, between runs. After every run both copies must hold
the same files and both compilers must have printed the same text, apart from
the time of day. The arguments default to `-b --verbose`.
"""
import argparse
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from tools.ts.translate import deep_stack  # noqa: E402


def steps(name, first):
    """Yield a title, the file's new text or None, and extra arguments."""
    yield "first build", None, []
    yield "nothing changed", None, []
    yield "comment added", first + "\n// a comment\n", []
    yield "export added", first + "\nexport const added_ = [1, 'two'];\n", []
    yield "error added", first + "\nexport const added_: string = 3;\n", []
    yield "nothing changed after an error", None, []
    yield "error fixed", first + "\nexport const added_: string = '3';\n", []
    yield "original text", first, []


BUILD_ONLY = (("dry run", ["--dry"]), ("forced", ["--force"]), ("dry clean", ["--clean", "--dry"]), ("clean", ["--clean"]),
              ("build after clean", []))


def files(root):
    out = {}
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d != "node_modules"]
        for name in names:
            path = pathlib.Path(folder) / name
            if not path.is_symlink():
                # Messages kept in a .tsbuildinfo file can hold whole paths.
                data = path.read_bytes().replace(str(root).encode(), b"ROOT")
                out[str(path.relative_to(root))] = data, path.stat().st_mode
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("go")
    parser.add_argument("slop")
    parser.add_argument("libs")
    parser.add_argument("project")
    parser.add_argument("--edit", required=True)
    parser.add_argument("--arg", action="append", default=[])
    parser.add_argument("--time", type=float, default=300)
    args = parser.parse_args()
    command = args.arg or ["-b", "--verbose"]
    env = {**os.environ, "TS_LIBS": str(pathlib.Path(args.libs).resolve())}
    tools = [str(pathlib.Path(t).resolve()) for t in (args.go, args.slop)]
    bad = 0
    with tempfile.TemporaryDirectory() as temp:
        # The same path for both, one after the other, would hide nothing but
        # would mix their files. So use two paths of the same length.
        roots = [pathlib.Path(temp) / side / "project" for side in ("a", "b")]
        for root in roots:
            shutil.copytree(args.project, root, symlinks=True)
        original = (roots[0] / args.edit).read_text()

        def run(side, extra):
            start = time.monotonic()
            # tsc rejects --clean together with --verbose.
            options = [x for x in command if x != "--verbose" or "--clean" not in extra]
            ran = subprocess.run([tools[side], *options, *extra], cwd=roots[side], env=env, capture_output=True,
                                 text=True, timeout=args.time, preexec_fn=deep_stack)
            text = re.sub(r"\d\d:\d\d:\d\d [AP]M", "TIME", ran.stdout + ran.stderr)
            return ran.returncode, text.replace(str(roots[side]), "ROOT"), time.monotonic() - start

        plan = list(steps(args.edit, original))
        if command[0] in ("-b", "--build"):
            plan += [(title, None, extra) for title, extra in BUILD_ONLY]
        for title, text, extra in plan:
            # File systems need a moment between two writes to tell them apart.
            time.sleep(0.02)
            for root in roots:
                if text is not None:
                    (root / args.edit).write_text(text)
            with ThreadPoolExecutor(2) as pool:
                left, right = pool.map(lambda side: run(side, extra), (0, 1))
            a, b = map(files, roots)
            differ = sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))
            same = left[:2] == right[:2] and not differ
            bad += not same
            print(f"{'same     ' if same else 'DIFFERENT'} {left[2]:7.2f} {right[2]:7.2f} {len(a):6} files  exit {left[0]}  {title}")
            if not same:
                if left[:2] != right[:2]:
                    print(f"--- first, exit {left[0]}\n{left[1]}--- second, exit {right[0]}\n{right[1]}")
                for name in differ[:10]:
                    print("differs:", name)
    print(f"{len(plan) - bad} of {len(plan)} runs the same")
    return bad != 0


if __name__ == "__main__":
    sys.exit(main())
