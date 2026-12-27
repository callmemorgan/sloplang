"""Measure native --partial coverage on the 48 entry points from roadmap commit c7ad26be."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
# Keep this cohort fixed as new examples and tools arrive. An imported function
# counts once per program that includes it, just like its generated check sites.
PROGRAMS = {
    "apps": "sawk scsv sdiff sdu sfd sgrep sjq sparallel sts",
    "examples": ("accumulate adjust calculator check_utf8 commands copy_file deltas dispatch factorial first_line "
                 "generics hello history inspect_file inventory line_offsets log_offsets nested overlap permissions "
                 "pipeline read_sizes reply report row_error status stream sum_even text threshold transpose unhex "
                 "verify_pair wc worker_filter workers"),
    "tools": "compiler_share outline test",
}


def measure(path):
    # A fresh process gives every command its own solver limits.
    run = subprocess.run([ROOT/"slop", "check", "--partial", "--json", "--root", ".", path],
                         cwd=ROOT, stdout=subprocess.PIPE, check=True,
                         env=dict(os.environ, PYTHON=sys.executable, PYTHONHASHSEED="0"))
    report = json.loads(run.stdout)
    functions = report["functions"]
    proved = [row for row in functions if row["verification"] == "source"]
    return {"functions": len(functions), "proved": len(proved),
            "safety_only": sum(row["guarantee"] == "safety_only" for row in proved),
            "checks": report["checks"]}


def summarize(programs):
    functions, total, removed = Counter(), Counter(), Counter()
    for row in programs.values():
        functions.update({k: row[k] for k in ("functions", "proved", "safety_only")})
        for kind, checks in row["checks"].items():
            total[kind] += checks["total"]
            removed[kind] += checks["removed"]
    return {"programs": len(programs), **functions, "removed": sum(removed.values()), "total": sum(total.values()),
            "checks": {kind: {"removed": removed[kind], "total": total[kind]} for kind in total}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    paths = [f"{folder}/{name}.slop" for folder, names in PROGRAMS.items() for name in names.split()]
    with ThreadPoolExecutor(args.jobs) as pool:
        programs = dict(zip(paths, pool.map(measure, paths), strict=True))
    print(json.dumps({"summary": summarize(programs), "programs": programs}, indent=2))


if __name__ == "__main__":
    main()
