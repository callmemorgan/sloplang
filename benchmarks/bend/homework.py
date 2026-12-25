"""Swap homework. Can each language keep the promises that the other one's authors chose?

One half takes Bend's 20 evals to Slop. The other takes 20 of Slop's contract
examples to Bend. A seed picked those before anyone tried them. An answer may
use its own language's natural data. Only the promise has to stay. --list marks
the tasks that nobody has finished.

Every promise has one status:
  proved    the language states it and proves it
  weaker    it proves something useful that says less
  unproved  it can say it, but we found no proof
  unstated  it has no way to say it

This runner checks each file behind those answers again. A refusal has to come
with the message that we recorded, and a file that passes needs every function
that states a promise. The sets easy and hard need only Slop. --tokens counts
them next to Bend's files instead. For the other set, homework/slop/measure.py
does that. --no-z3 asks which of them Slop proves without Z3, and whether Bend's
proven checker accepts the originals.
"""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
from random import Random
import re
import subprocess
import sys

from .toolchain import HERE, ROOT, Missing, bend, path, require, slop


FOLDER = HERE / "homework"
SETS = {"easy": "bend", "hard": "bend", "slop": "slop"}
STATUSES = ("proved", "weaker", "unproved", "unstated")
JOBS = int(os.environ.get("BEND_JOBS", 2))
SEED = 2026
COMMIT = "05bf5b5d"  # The seed drew from its examples.


def evals():
    """Return Bend's evals, the easier half first."""
    require("source")
    tiers = ("cake", "easy", "firm", "hard", "hell")
    names = sorted((path("source") / "evals").glob("*.bend"), key=lambda p: (tiers.index(p.name.split(".")[0]), p.name))
    return [f"evals/{name.name}" for name in names]


def sample():
    """Return the 20 Slop examples that the seed picks. Those added after COMMIT don't change the draw."""
    shown = subprocess.run(["git", "ls-tree", "--name-only", COMMIT, "examples/contracts/"], cwd=ROOT, capture_output=True, text=True)
    names = sorted(Path(line).name for line in shown.stdout.split() if line.endswith(".slop"))
    if not names:  # A shallow checkout doesn't have the commit.
        return sorted(Path(row["from"]).name for row in entries("slop"))
    return sorted(Random(SEED).sample(names, 20))


def entries(name):
    file = FOLDER / f"{name}.json"
    return json.loads(file.read_text()) if file.exists() else []


def tokens(name):
    """Print the size of each answer and of Bend's own file, in o200k_base tokens without comments."""
    from .pairs import bare, count
    require("source")
    total = Counter()
    for row in entries(name):
        answer = "\n".join((FOLDER / item["file"]).read_text() for item in row["checks"] if item["expect"] == "pass")
        sizes = {"Slop": count(bare(answer)), "Bend": count(bare((path("source") / row["from"]).read_text()))}
        total.update(sizes)
        print(f"{row['name']:32}{sizes['Slop']:>8,}{sizes['Bend']:>8,}{sizes['Slop'] / sizes['Bend']:>8.2f}")
    print(f"{name + ', all ' + str(len(entries(name))):32}{total['Slop']:>8,}{total['Bend']:>8,}{total['Slop'] / total['Bend']:>8.2f}\n")


def check(item, *options):
    """Check one file. Return what's wrong, or nothing."""
    file = FOLDER / item["file"]
    if file.suffix == ".slop":
        library = [] if "\nfn main(" in "\n" + file.read_text() else ["--library", file.stem]
        ran = slop("check", *options, "--root", file.parent, *library, file, timeout=900)
    else:
        # A deliberate refusal may come from the checker, before the kernel sees anything.
        ran = bend(file, "--verdict", cwd=file.parent, timeout=900)
    if (ran.status == 0) != (item["expect"] == "pass"):
        return f"{item['file']}: expected {item['expect']}, got status {ran.status}\n{ran.output[:600]}"
    if item.get("message", "") not in ran.output:
        return f"{item['file']}: the message changed\n{ran.output[:600]}"


def missing(row):
    """Name the laws of a task that none of its passing files has. A file that passes proves only what's in it."""
    text = "\n".join((FOLDER / item["file"]).read_text() for item in row["checks"] if item["expect"] == "pass")
    laws = {promise["law"] for promise in row["promises"] if "law" in promise}
    return [f"{row['name']}: no passing file has the law {law}" for law in sorted(laws) if not re.search(rf"(?m)^(pub )?fn {law}\(", text)]


def independent(name):
    """Print which answers pass without Z3, and which originals pass Bend's proven checker."""
    require("bend", "kernel", "source")

    def ask(row):
        original = bend(path("source") / row["from"], "--verdict", cwd=path("source") / "evals", timeout=900)
        return not any(check(item, "--no-z3") for item in row["checks"] if item["expect"] == "pass"), original.status == 0

    rows = entries(name)
    with ThreadPoolExecutor(JOBS) as pool:
        answers = list(pool.map(ask, rows))
    for row, answer in zip(rows, answers):
        print(f"{row['name']:32}{'no yes'.split()[answer[0]]:>8}{'no yes'.split()[answer[1]]:>8}")
    print(f"{name + ', all ' + str(len(rows)):32}{sum(slop for slop, _ in answers):>8}{sum(bend for _, bend in answers):>8}\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("sets", nargs="*", choices=[[], *SETS], metavar="SET", help=f"any of {', '.join(SETS)}")
    parser.add_argument("--list", action="store_true", help="print the tasks and stop")
    parser.add_argument("--tokens", action="store_true", help="count the answers to Bend's evals next to the originals and stop")
    parser.add_argument("--no-z3", action="store_true", help="ask who needs to trust a solver and stop")
    options = parser.parse_args()
    if options.list:
        done = {row["from"] for name in SETS for row in entries(name)}
        for task in (*evals(), *(f"examples/contracts/{name}" for name in sample())):
            print(task if task in done else f"{task} (no answer yet)")
        return 0
    if options.tokens:
        print(f"{'':32}{'Slop':>8}{'Bend':>8}{'ratio':>8}")
        for name in options.sets or SETS:
            if SETS[name] == "bend":
                tokens(name)
        return 0
    if options.no_z3:
        print(f"{'proved without a solver':32}{'Slop':>8}{'Bend':>8}")
        for name in options.sets or SETS:
            if SETS[name] == "bend":
                independent(name)
        return 0
    failed = 0
    for name in options.sets or SETS:
        if SETS[name] == "slop":  # Its answers are Bend programs.
            require("bend", "kernel")
        rows = entries(name)
        promises = [promise for row in rows for promise in row["promises"]]
        checks = [item for row in rows for item in row["checks"]]
        with ThreadPoolExecutor(JOBS) as pool:
            wrong = [problem for problem in pool.map(check, checks) if problem]
        problems = wrong + [law for row in rows for law in missing(row)]
        found = Counter(promise["status"] for promise in promises)
        print(f"{name}: {len(rows)} tasks, {len(promises)} promises,", ", ".join(f"{found[s]} {s}" for s in STATUSES),
              f"({len(checks) - len(wrong)} of {len(checks)} files as recorded)")
        blockers = Counter(blocker for promise in promises for blocker in promise.get("blockers", ()))
        for blocker, count in blockers.most_common():
            print(f"  {count:3} {blocker}")
        print(*problems, sep="\n", end="\n" if problems else "")
        failed += len(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Missing as error:
        sys.exit(str(error))
