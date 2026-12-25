"""Time type checks after edits, with a saved state.

    time_edits.py TOOL LIBS PROJECT FILE --body TEXT --shared TEXT [--runs N] [--other NAME=COMMAND]...

The script makes three kinds of change to FILE in PROJECT and puts the old text
back after each one: another statement in the function whose body starts with
--body, a new export, and another member in the exported type that starts with
--shared. Each run of TOOL then has a saved state
from before the edit. The table has the middle time of all runs in seconds, next
to a run without TS_STATE and any other commands, which start from scratch.
"""
import argparse
import os
import pathlib
import resource
import shlex
import statistics
import subprocess
import sys
import tempfile
import time


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("tool"); parser.add_argument("libs", type=pathlib.Path); parser.add_argument("project", type=pathlib.Path)
    parser.add_argument("file", type=pathlib.Path); parser.add_argument("--body", required=True); parser.add_argument("--shared", required=True)
    parser.add_argument("--runs", type=int, default=5); parser.add_argument("--other", action="append", default=[])
    args = parser.parse_args()
    file, limit = args.project / args.file, resource.getrlimit(resource.RLIMIT_STACK)[1]
    old = file.read_text()
    assert old.count(args.body) == 1 == old.count(args.shared), "--body and --shared must each be in the file once"
    edits = {"a function's body": lambda n: old.replace(args.body, args.body + f" /* {n} */ void {n};"),
             "a new export": lambda n: old + f"\nexport const added{n} = {n};\n",
             "a shared type": lambda n: old.replace(args.shared, args.shared + f" readonly added{n}?: {n};")}
    times = {}

    def run(name, command, **more):
        env = {**os.environ, "TS_LIBS": str(args.libs.resolve()), "PWD": str(args.project.resolve()), "SLOP_STATE_WHY": "1", **more}
        start = time.perf_counter()
        ran = subprocess.run([*command, "-p", ".", "--noEmit"], cwd=args.project, env=env, capture_output=True, text=True,
                             preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_STACK, (limit, limit)))
        times.setdefault(name, []).append(time.perf_counter() - start)
        return " ".join(line for line in ran.stderr.splitlines() if line.startswith("state: checked"))

    tool, notes = [str(pathlib.Path(args.tool).resolve())], {}
    try:
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as state:
            for n in range(1, args.runs + 1):
                for text in args.other:
                    name, _, command = text.partition("=")
                    run(name, shlex.split(command))
                run("no saved state", tool)
                run("saving the state", tool, TS_STATE=f"{state}/{n}")
                run("no change", tool, TS_STATE=f"{state}/{n}")
                for name, edit in edits.items():
                    file.write_text(edit(n))
                    notes[name] = run(name, tool, TS_STATE=f"{state}/{n}")
                    file.write_text(old)
                    run("undone: " + name, tool, TS_STATE=f"{state}/{n}")
                for path in pathlib.Path(state, str(n)).iterdir():
                    path.unlink()
    finally:
        file.write_text(old)
    for name, all_ in times.items():
        print(f"{name:32}{statistics.median(all_):8.2f}{min(all_):8.2f}{max(all_):8.2f}  {notes.get(name, '')}")


if __name__ == "__main__":
    sys.exit(main())
