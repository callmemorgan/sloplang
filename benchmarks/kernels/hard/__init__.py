"""Harder changes for the blind trials, each in a file of its own.

A task names a kernel, the request, a reference solution in every language and
an independent Python model of the new behavior. Two tasks first plant a bug
and describe only what a user would notice. The hidden tests are the task's
own cases, the kernel's cases under the new rules, and random inputs.

The solutions only prove that a task can be done in every language. No agent
sees them, and their size is not a result.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import cache
import importlib
from pathlib import Path
from random import Random

from .. import edits
from ..suite import HERE, JOBS, LANGUAGES, cases, check_layout


RANDOM = 60  # Random inputs per task, the same ones for every language and every trial.


def names():
    return sorted(path.stem for path in Path(__file__).parent.glob("*.py") if not path.stem.startswith("__"))


@cache
def load(name):
    return importlib.import_module(f"{__name__}.{name}")


def source(name, language):
    """Return the program that an agent starts from."""
    task = load(name)
    text = (HERE / task.KERNEL / f"kernel.{language}").read_text()
    planted = getattr(task, "PLANTED", None)
    return edits.apply(text, planted[language].lstrip("\n")) if planted else text


@cache
def tests(name, count=RANDOM, seed=1):
    """Return the hidden tests. The task's own cases come first, because a failure reports the first one."""
    task, rng = load(name), Random(f"{name} {seed}")
    inputs = [*task.CASES.values(), *cases(task.KERNEL).CASES.values(), *(task.random_case(rng) for _ in range(count))]
    return [(data, text.encode(), status) for data in dict.fromkeys(inputs) for text, status in [task.model(data)]]


def check(name, language, count, seed):
    """Prove that the reference solution works, and that the starting program does not."""
    before, checks = source(name, language), tests(name, count, seed)
    if not edits.attempt(language, before, checks):
        raise AssertionError(f"{name}, {language}: the starting program already passes")
    check_layout(language, before, f"{name}, {language}: the starting program")
    after = edits.apply(before, load(name).SOLUTION[language].lstrip("\n"))
    failure = edits.attempt(language, after, checks)
    if failure:
        raise AssertionError(f"{name}, {language}: the solution fails:\n{failure}")
    check_layout(language, after, f"{name}, {language}: the solution")
    return len(checks)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tasks", nargs="*", help="tasks to check (default: all)")
    parser.add_argument("--language", choices=LANGUAGES, help="check one language only")
    parser.add_argument("--random", type=int, default=RANDOM, help=f"random inputs per task (default: {RANDOM})")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    pairs = [(name, language) for name in args.tasks or names() for language in ([args.language] if args.language else LANGUAGES)]
    with ThreadPoolExecutor(JOBS) as pool:
        for (name, language), count in zip(pairs, pool.map(lambda pair: check(*pair, args.random, args.seed), pairs)):
            print(f"{name}, {LANGUAGES[language]}: the solution passes {count} tests, and the starting program doesn't")
