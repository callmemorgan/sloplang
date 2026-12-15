"""Replay an entire Blood series and export a compact table of per-seed medians.

Read the raw observations, never the saved totals. Neither the original
executables nor synthetic files are needed to recompute the scores.
"""

import argparse
import json
from pathlib import Path
from statistics import median

from . import campaign, run, series


def compact(result):
    """Keep successes, misses and median times in seed order for every task."""
    runs = result["runs"]
    cases = {}
    for name, task in result["tasks"].items():
        entry = {"matched": task["passed"]}
        if "fast" in task:
            entry["at_speed"] = task["fast"]
            entry["median_ns"] = []
            for trial in runs:
                # A failed task can still have 7 timings if the final output
                # comparison failed. Never display them as a valid speed.
                if trial["ratios"][name]:
                    pairs = trial["samples"][name]
                    entry["median_ns"].append([median(row[i] for row in pairs) for i in (1, 2)])
                else:
                    entry["median_ns"].append(None)
        cases[name] = entry
    return {
        "all_seeds_met_thresholds": result[campaign.decision_key(result["suite"])],
        "common_passed": result["common_passed"], "common_fast": result["common_fast"],
        "matched_geomean": result["pooled"]["matched_geomean"],
        "runs": [{k: trial[k] for k in ("seed", "started_utc", "report_sha256",
                                        "fixture_sha256", "overall", "misses")} for trial in runs],
        "commands": cases,
    }


def replay(directory, *, extended=False, validation=False, confirmation=False):
    inputs = json.loads((directory / "inputs.json").read_bytes(), object_pairs_hook=campaign.unique_object)
    suites, seeds = series.roster(extended, validation, confirmation)
    campaign.require(isinstance(inputs, dict) and inputs.get("suites") == list(suites),
                     "unexpected suite list (check --extended, --validation or --confirmation)")
    campaign.require(inputs.get("seeds") == list(seeds), "unexpected seed list")
    scripts = {"series.py", "campaign.py", "releases.py"}
    for suite in suites:
        scripts.update(run.suite_files(run.suite_flags(suite)))
    hashes = {file: run.digest(run.HERE / file) for file in scripts}
    campaign.same(inputs.get("suite_sha256"), hashes, "runner files")
    campaign.require(inputs.get("runner_sha256") == hashes["series.py"], "unexpected runner")
    # The implementation being measured may already have changed. Preserve
    # its recorded fingerprints rather than taking them from this checkout.
    report = {"schema": 1, "inputs": inputs, "median_ns_columns": ["blood", "slop"], "suites": {}}
    fixtures = {}
    for suite in suites:
        paths = [directory / f"{suite}-{seed}.json" for seed in seeds]
        result = campaign.combine(paths, seeds, suite=suite)
        campaign.same(result["binary_sha256"], inputs["binary_sha256"], "executables")
        # Every suite using the same generator should have seen the same
        # three logical filesystems at each seed, including contents and links.
        generator = run.generator(result["configuration"])
        corpus = [trial["fixture_sha256"] for trial in result["runs"]]
        campaign.require(fixtures.setdefault(generator, corpus) == corpus, "inconsistent fixture digests")
        for key in ("machine", "versions"):
            campaign.same(result[key], report.setdefault(key, result[key]), key)
        if suite == suites[0]:
            report["configuration"] = result["configuration"]
        else:
            expected = {**report["configuration"], **run.suite_flags(suite)}
            campaign.same(result["configuration"], expected, "configuration")
        report["suites"][suite] = compact(result)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="saved series directory")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--extended", action="store_true", help="require all five command sets")
    group.add_argument("--validation", action="store_true", help="require the separate release check")
    group.add_argument("--confirmation", action="store_true", help="require the separate confirmation run")
    args = parser.parse_args(argv)
    try:
        result = replay(args.directory, extended=args.extended, validation=args.validation,
                        confirmation=args.confirmation)
    except (ValueError, TypeError, KeyError, OSError) as exc:
        parser.exit(2, f"Could not replay the series. {exc}\n")
    print(json.dumps(result, separators=(",", ":"), allow_nan=False))
    return int(not all(s["all_seeds_met_thresholds"] for s in result["suites"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
