"""Measure native --partial coverage on the 48 entry points from roadmap commit c7ad26be."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess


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
# Extra cohorts stay separate from the historical 48-program summary so a
# coverage change in sts, a kernel, or a project cannot hide in that total.
KERNELS = ("bit_select brackets byte_search csv_total decimal_parse escape_text even_sum grid_path "
           "hash_count lexer log_report lower_bound minute_stats money_format order_total range_merge "
           "stack_machine tree_lookup utf8_scan varint_sum")
PROJECTS = {
    "ledger": "benchmarks/kernels/projects/ledger/slop/main.slop",
    "sched": "benchmarks/kernels/projects/sched/slop/main.slop",
    "sheet": "benchmarks/kernels/projects/sheet/slop/main.slop",
}


def measure(path, root="."):
    # Use the launcher's Python selection and isolation, with fresh solver limits per program.
    run = subprocess.run([ROOT/"slop", "check", "--partial", "--json", "--root", root, path],
                         cwd=ROOT, stdout=subprocess.PIPE, check=True)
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
    kernel_paths = [f"benchmarks/kernels/{name}/kernel.slop" for name in KERNELS.split()]
    project_paths = list(PROJECTS.values())
    with ThreadPoolExecutor(args.jobs) as pool:
        programs = dict(zip(paths, pool.map(measure, paths), strict=True))
        kernels = dict(zip(kernel_paths, pool.map(measure, kernel_paths), strict=True))
        projects = {}
        for path in project_paths:
            folder = str(Path(path).parent)
            projects[path] = measure(path, root=folder)
    sts = {"apps/sts.slop": programs["apps/sts.slop"]}
    print(json.dumps({
        "summary": summarize(programs),
        "programs": programs,
        "sts": summarize(sts),
        "kernels": {"summary": summarize(kernels), "programs": kernels},
        "projects": {"summary": summarize(projects), "programs": projects},
    }, indent=2))


if __name__ == "__main__":
    main()
