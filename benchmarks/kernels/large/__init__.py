"""Changes to two large Slop programs, to see what Slop's tools are worth when reading every file is expensive.

Both programs come from apps/ at one fixed revision, so work on apps/ doesn't
change these tasks. Every group works in Slop, because the programs have no
counterpart in another language. The groups differ in the tools they get.

A task names a request, a reference solution and its cases. A case holds the
arguments, the input, the expected output and the exit status. KEPT lists more
arguments and inputs whose answers must stay what the untouched program gives.
Some tasks plant a bug first and describe only what a user would notice.

tests.tsv next to a program's tasks holds short cases from the program's own
tests at that revision. Some groups get to see them.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from importlib import import_module
import json
import os
from pathlib import Path
import re
import subprocess

from .. import projects
from ..edits import LIMIT
from ..suite import JOBS, ROOT


HERE = Path(__file__).parent
REVISION = "3c9d4ac0bd21bb5b48e6fce77879b7fcc35752a7"
PROGRAMS = {"sawk": "apps/sawk.slop", "sjq": "apps/sjq.slop"}
# Visible tests that a right change would break, that a planted bug breaks, or that are hidden tests too.
LEFT_OUT = json.loads((HERE / "left_out.json").read_text())
IMPORT = re.compile(r"^use (apps(?:\.\w+)+)\.\{", re.M)


def names():
    """Return every change as program/change."""
    return sorted(f"{path.parent.name}/{path.stem}" for path in HERE.glob("*/*.py"))


def load(name):
    return import_module(f"{__name__}.{name.replace('/', '.')}")


def entry(name):
    return PROGRAMS[name.split("/")[0]]


@cache
def untouched(program):
    """Return the program's own files at the fixed revision, without the standard library."""
    files, wanted = {}, [PROGRAMS[program]]
    while wanted:
        path = wanted.pop()
        if path not in files:
            files[path] = subprocess.run(["git", "show", f"{REVISION}:{path}"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
            wanted += [f"{module.replace('.', '/')}.slop" for module in IMPORT.findall(files[path])]
    return dict(sorted(files.items()))


@cache
def source(name, language="slop"):
    """Return the files that an agent starts from."""
    files, planted = untouched(name.split("/")[0]), getattr(load(name), "PLANTED", None)
    return projects.edited(files, planted, language) if planted else files


@cache
def visible(name):
    """Return the program's own tests, in the form that slop test and slop cover read."""
    lines = (HERE / name.split("/")[0] / "tests.tsv").read_text().splitlines(keepends=True)
    return "".join(line for line in lines if line.split("\t")[0] not in LEFT_OUT.get(name, ()))


@cache
def tests(name):
    """Return the hidden tests. The task's own cases come first, because a failure reports the first one."""
    task = load(name)
    message, program = projects.build(untouched(name.split("/")[0]), "slop", entry(name))
    if message:
        raise AssertionError(message)
    checks = [(data, output, status, *args) for args, data, output, status in task.CASES.values()]
    for args, data in task.KEPT.values():
        done = subprocess.run([*LIMIT, program, *args], input=data, capture_output=True, timeout=20)
        checks.append((data, done.stdout, done.returncode, *args))
    return checks


def check(name):
    """Prove that the reference solution works, and that the starting files do not."""
    before, checks = source(name), tests(name)
    message, _ = projects.build(before, "slop", entry(name))
    if message:
        raise AssertionError(f"{name}: the starting files don't compile:\n{message}")
    failing = sum(bool(projects.attempt(before, "slop", [test], entry(name))) for test in checks)
    if not failing:
        raise AssertionError(f"{name}: the starting files already pass")
    after = projects.edited(before, load(name).SOLUTION, "slop")
    failure = projects.attempt(after, "slop", checks, entry(name))
    if failure:
        raise AssertionError(f"{name}: the solution fails:\n{failure}")
    # The tests that an agent may see hold before and after the change, and give no hidden test away.
    hidden = {(data, *map(os.fsencode, args)) for data, _, _, *args in checks}
    for label, files in (("the starting files", before), ("the solution", after)):
        _, program = projects.build(files, "slop", entry(name))
        for line in visible(name).splitlines():
            title, _, *texts, status, args = line.split("\t", 6) if line.count("\t") > 5 else [*line.split("\t"), None]
            data, stdout, stderr = map(projects.unescaped, texts)
            args = [projects.unescaped(arg) for arg in args.split("\t")] if args is not None else []
            done = projects.launch(program, args, data)
            if done is None or (done.stdout, done.stderr, done.returncode) != (stdout, stderr, int(status)):
                raise AssertionError(f"{name}: {label} fail the visible test {title}")
            if (data, *args) in hidden:
                raise AssertionError(f"{name}: the visible test {title} is a hidden test too")
    return len(checks), failing


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="*", help="changes to check (default: all)")
    args = parser.parse_args()
    chosen = args.names or names()
    with ThreadPoolExecutor(JOBS) as pool:
        for name, (count, failing) in zip(chosen, pool.map(check, chosen)):
            print(f"{name}: the solution passes {count} tests, and the starting files fail {failing} of them", flush=True)
