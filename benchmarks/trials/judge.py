#!/usr/bin/env python3
"""Judge saved answers again: judge.py ROUND ARM LANGUAGE [--count N] [--jobs N]

ROUND is first or second. This takes N attempts at random, 30 unless you say otherwise, always the same ones for the
same N. It checks them with the runner and compares the verdict, the reason and the message with the saved ones. 0 takes
all attempts. runner/README.md lists the tools that each language needs.
"""
import argparse
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "runner"))
import box
import check
import config
import report


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("round", choices=("first", "second"))
    parser.add_argument("arm", choices=config.ARMS)
    parser.add_argument("language")
    parser.add_argument("--count", type=int, default=30)
    parser.add_argument("--jobs", type=int, default=2)
    args = parser.parse_args()
    if args.language not in config.ARMS[args.arm]:
        parser.error(f"{args.arm} has {', '.join(config.ARMS[args.arm])}")
    # An answer without code never reached the checker.
    jobs = [(row, tried) for row in report.load(config.DATA / "results" / args.round)
            if (row["arm"], row["language"]) == (args.arm, args.language) for tried in row["attempts"] if tried["answer"]]
    if not jobs:
        raise SystemExit("run unpack.py first")
    box.enter_group()
    if args.count:
        jobs = random.Random(1).sample(jobs, min(args.count, len(jobs)))

    def one(job):
        return check.check(args.arm, job[0]["task"], args.language, job[1]["answer"])
    same = passed = 0
    with ThreadPoolExecutor(args.jobs) as pool:
        for (row, tried), now in zip(jobs, pool.map(one, jobs)):
            old = tried["check"]
            differ = [key for key in ("accepted", "stage", "kind", "hidden", "feedback") if now[key] != old[key]]
            same += not differ
            passed += old["accepted"]
            print(f"{'ok  ' if not differ else 'DIFFERS'} {row['task']} {row['model']} attempt {tried['number']}: "
                  f"{'accepted' if now['accepted'] else now['stage'] + ' ' + now['kind']}"
                  + (f" ({', '.join(differ)})" if differ else ""), flush=True)
    print(f"{same} of {len(jobs)} have the same verdict and message, {passed} accepted and {len(jobs) - passed} failed in the trial")
    return same != len(jobs)


if __name__ == "__main__":
    sys.exit(main())
