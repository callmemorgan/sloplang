"""Where does `slop check` give up on a program that is right?

- Eight versions of the task streak come from the blind trial. The gate refused
  each of them with "solver could not decide".
- Two versions of our own are checked with their invariants in every order,
  which changes nothing about their meaning.
- Two small programs have a precondition about arrays. Slop has to find an input
  that meets it, and that search can fail.
- Two programs that pass are checked again with one more function that nothing
  calls, one of them with two different functions.

The programs of the first three groups are checked twice, with Z3 and with Slop's
own search (--no-z3). If neither finds a proof, 1,000 random inputs test them.

The status is 0 once the plain command proves at least 5 of the 8 programs, 47 of
the 48 orders and both programs about arrays, and an extra function never costs a
proof. Until then it is 1. This needs no Bend and takes about two minutes on a
busy computer.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from itertools import permutations
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from benchmarks.bend.toolchain import HERE, ROOT, slop


JOBS = int(os.environ.get("BEND_JOBS", 4))
START = "    invariant "
WANTED = {"trial": 5, "orders": 47, "inputs": 2}


def orders(text):
    """Yield the program once for each order of its invariants. The last of these lines also opens the loop."""
    lines = text.splitlines(keepends=True)
    places = [number for number, line in enumerate(lines) if line.startswith(START)]
    given = [lines[number].rstrip("\n").removesuffix(" {") for number in places]
    for order in permutations(given):
        for number, line in zip(places, order):
            lines[number] = line + " {" * (number == places[-1]) + "\n"
        yield "".join(lines)


def proved(name, text, *options):
    """Return whether the check proves this program. Any answer but a proof or a failed search is an error."""
    with tempfile.TemporaryDirectory(prefix="bend-") as work:
        file = Path(work) / f"{name}.slop"
        file.write_text(text)
        library = () if "\nfn main(" in text else ("--library", name)
        done = slop("check", *library, *options, file, timeout=600)
    if done.status == 0 and "verified source" in done.output:
        return True
    if done.status == 1 and re.search("solver could not decide|cannot certify question", done.output):
        return False
    raise RuntimeError(done.output)


def ask(name, text):
    """Return whether the plain check and --no-z3 prove this program."""
    answers = proved(name, text), proved(name, text, "--no-z3")
    if not any(answers):
        with tempfile.TemporaryDirectory(prefix="bend-") as work:
            file = Path(work) / f"{name}.slop"
            file.write_text(text)
            done = slop("fuzz", file, name, timeout=300)
        if done.status or "no failure in 1,000 different inputs" not in done.output:
            raise RuntimeError(done.output)
    return answers


def beside(row):
    """Return whether the plain check proves a program alone and together with one more function."""
    name, text = (row["name"], row["program"]) if "program" in row else (Path(row["file"]).stem, (ROOT / row["file"]).read_text())
    return proved(name, text), proved(name, text + row["text"])


def main():
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    data = json.loads((HERE / "undecided.json").read_text())
    groups = [("trial", "streak", row["from"], [row["text"]]) for row in data["trial"]]
    groups += [("orders", "streak", row["from"], list(orders(row["text"]))) for row in data["orders"]]
    groups += [("inputs", "pick", row["from"], [row["text"]]) for row in data["inputs"]]
    with ThreadPoolExecutor(JOBS) as pool:
        jobs = [(kind, label, [pool.submit(ask, name, text) for text in texts]) for kind, name, label, texts in groups]
        pairs = [(row["from"], pool.submit(beside, row)) for row in data["beside"]]
    missed, lost, plain = 0, 0, dict.fromkeys(WANTED, 0)
    print(f"{'Program':<62}{'versions':>9}{'proved':>8}{'proved with --no-z3':>21}")
    for kind, label, found in jobs:
        answers = [job.result() for job in found]
        plain[kind] += sum(usual for usual, _ in answers)
        missed += sum(own and not usual for usual, own in answers)
        print(f"{label:<62}{len(answers):>9}{sum(usual for usual, _ in answers):>8}{sum(own for _, own in answers):>21}")
    print(f"\n{'Program and one more function':<62}{'alone':>9}{'both':>8}")
    for name, job in pairs:
        alone, both = job.result()
        lost += alone and not both
        print(f"{name:<62}{'proved' if alone else 'no':>9}{'proved' if both else 'no':>8}")
    print(f"\nThe plain command gives up on {missed} programs that --no-z3 proves, and on {lost} after a function was added.")
    return int(lost > 0 or any(plain[kind] < least for kind, least in WANTED.items()))


if __name__ == "__main__":
    sys.exit(main())
