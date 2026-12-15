"""Validate and combine full, sandboxed Blood comparisons without rerunning them.

Give each raw report explicitly. Choose a roster before measuring and pass it
with --expect-seeds. Hashes identify inputs. They cannot authenticate a run or
prove that unreported runs do not exist. Keep the raw reports for check replay.
"""

import argparse
from dataclasses import asdict
from datetime import datetime, timedelta
from hashlib import sha256
import json
import math
from pathlib import Path
import random
import re
from statistics import median
import sys

from . import run
from .cases import CASES
from .releases import RELEASES


SIDES = ("blood", "slop")
SUITE = run.suite_files({})
TASKS = tuple(f"{c.tool}/{c.name}" for c in CASES)
GATES = ("coverage", "speed_coverage", "matched_geomean")


def require(condition, why):
    if not condition:
        raise ValueError(why)


def selected(suite, extra_speed):
    """Keep the original extra_speed=True Python API for existing callers."""
    require(not extra_speed or suite == "primary", "select one comparison suite")
    return "extra-speed" if extra_speed else suite


def decision_key(suite):
    return "meets_target" if suite == "primary" else "supplemental_meets_target"


def manifest(extra_speed=False, *, suite="primary"):
    # Select the suite from the caller's explicit choice, never the input file.
    suite = selected(suite, extra_speed)
    commands = run.commands({**run.suite_flags(suite), "coverage_only": False})
    count = run.DIAGNOSTICS.get(suite, 10)
    cases = {f"{c.tool}/{c.name}": c for c in commands}
    require(len(cases) == len(commands) == count * len(run.TOOLS) and
            all(sum(c.tool == name for c in commands) == count for name in run.TOOLS),
            f"expected {count} distinct {suite} tasks per tool")
    return cases


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def keys(obj, fields, label):
    require(isinstance(obj, dict) and obj.keys() == set(fields), f"unexpected {label} fields")


def same(actual, expected, label):
    """Compare computed fields, keeping booleans distinct from counts."""
    if isinstance(expected, dict):
        keys(actual, expected, label)
        for key, value in expected.items():
            same(actual[key], value, f"{label}.{key}")
    elif isinstance(expected, float):
        # The final ulp of exp/log can vary across Python builds.
        tolerance = 1e-14 if label.endswith(".matched_geomean") else 0
        require(type(actual) in (int, float) and math.isclose(actual, expected, rel_tol=tolerance),
                f"inconsistent {label}")
    else:
        require(type(actual) is type(expected) and actual == expected, f"inconsistent {label}")


def is_digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


def identity(report, *, extra_speed=False, suite="primary"):
    """Facts held fixed across seeds, including the exact executable set."""
    keys(report, ("configuration", "machine", "versions", "source_sha256", "binary_sha256",
                  "fixture_sha256", "started_utc", "traces", "overall", "families", "meets_target"),
         "report")
    config = report["configuration"].copy()
    fields = {"tools", "coverage_only", "trials", "warmups", "seed", "scale", "sandbox",
              "target", "drain", "seeds"}
    suite = selected(suite, extra_speed)
    for flag in run.suite_flags(suite):
        fields.add(flag)
        require(config.get(flag) is True, f"expected a --{suite} report")
    keys(config, fields, "configuration")
    seed, seeds = config.pop("seed"), config.pop("seeds")
    require(type(seed) is int, "invalid seed")
    same(seeds, dict(small=seed, holdout=seed + 1, large=seed + 2), "fixture seeds")
    tools = config["tools"]
    require(isinstance(tools, list) and sorted(tools) == sorted(run.TOOLS), "need all five tools once")
    config["tools"] = list(run.TOOLS)
    require(config["coverage_only"] is False and config["sandbox"] is True and
            type(config["scale"]) in (int, float) and config["scale"] == 1 and
            config["target"] == run.TARGET and config["drain"] == run.DRAIN and
            type(config["trials"]) is int and config["trials"] >= run.TRIALS and
            type(config["warmups"]) is int and config["warmups"] >= run.WARMUPS,
            "need a full sandboxed run at scale 1 with the original target and timing protocol")
    machine = report["machine"]
    keys(machine, ("system", "kernel", "arch", "logical_cpus", "generator_python", "cpu"), "machine")
    require(machine["system"] == "Linux" and machine["arch"] == "x86_64" and
            type(machine["logical_cpus"]) is int and machine["logical_cpus"] > 0 and
            all(isinstance(machine[k], str) and machine[k].strip() for k in ("kernel", "cpu", "generator_python")),
            "invalid machine")
    same(report["versions"], {name: v for name, (v, _, _) in RELEASES.items()}, "reference versions")
    files = run.suite_files(config)
    same(report["source_sha256"], {file: run.digest(run.HERE / file) for file in files}, "suite digest")
    binaries = report["binary_sha256"]
    keys(binaries, (p + name for name in run.TOOLS for p in "bs"), "binaries")
    references = {"b" + name: binary for name, (_, _, binary) in RELEASES.items()}
    for name, expected in references.items():
        same(binaries[name], expected, "pinned " + name)
    for name in run.TOOLS:
        value = binaries["s" + name]
        require(is_digest(value) and value not in references.values(), "invalid Slop binary digest")
    keys(report["fixture_sha256"], seeds, "fixture digests")
    require(all(map(is_digest, report["fixture_sha256"].values())), "invalid fixture digest")
    stamp = datetime.fromisoformat(report["started_utc"])
    require(stamp.utcoffset() == timedelta(0), "need a UTC timestamp")
    return {"configuration": config, "machine": machine, "versions": report["versions"],
            "source_sha256": report["source_sha256"], "binary_sha256": binaries}


def timing(value):
    require(type(value) is int and 0 < value <= run.TIMEOUT * 1_000_000_000, "invalid timing in nanoseconds")


def check_observation(case, item, capture):
    if "error" in item:
        keys(item, ("error",), "error")
        require(item["error"] in ("timeout", "output limit"), "unexpected process error")
    else:
        fields = () if capture else ("ns",)
        keys(item, ("status", "stdout_bytes", "stderr_bytes", "stdout_sha256", "stderr_sha256", *fields),
             "observation")
        require(type(item["status"]) is int and -128 <= item["status"] <= 255, "invalid exit status")
        for stream, cap in (("stdout", run.MAX_OUTPUT), ("stderr", 1 << 20)):
            size = item[stream + "_bytes"]
            require(type(size) is int and 0 <= size <= cap, "invalid stream size")
            value = item[stream + "_sha256"]
            # The runner strips at most the executable's leading "name: "
            # from stderr before hashing, but records its raw byte count.
            prefix_only = stream == "stderr" and size == len(case.tool) + 3 and value == run.EMPTY_SHA256
            require(is_digest(value) and (prefix_only or (size == 0) == (value == run.EMPTY_SHA256)),
                    "invalid stream digest")
        if not capture:
            timing(item["ns"])


def replay_timing(case, trace, config, first):
    """Derive accepted timing pairs from every attempted invocation in order."""
    before = trace["checks"]["before"]
    observations, samples = trace["observations"], trace["samples"]
    pos = 0
    for i in range(-config["warmups"], config["trials"]):
        order = SIDES if (first + i) % 2 == 0 else SIDES[::-1]
        pair = {"first": order[0]}
        for side in order:
            require(pos < len(observations), "missing timing observation")
            entry = observations[pos]
            pos += 1
            keys(entry, ("index", "side", "result"), "timing observation")
            same(entry["index"], i, "run index")
            same(entry["side"], side, "alternating order")
            item = entry["result"]
            check_observation(case, item, False)
            if reason := run.check_repeat(case, item, before[side]):
                require(pos == len(observations), "observations after a failed run")
                require(len(samples) == max(0, i), "samples after a failed run")
                return f"run {i} {side} {reason}"
            pair[side + "_ns"] = item["ns"]
        if i >= 0:
            require(i < len(samples), "missing timed sample")
            same(samples[i], pair, "timing pair")
    require(pos == len(observations) and len(samples) == config["trials"], "extra timing data")


def failure(case, trace, config, first):
    """Replay the runner's first-failure path, including partial timing runs."""
    checks = trace["checks"]
    phases = ["small", "holdout"] + (["before", "after"] if case.timed else [])
    for index, phase in enumerate(phases):
        if phase == "after":
            if reason := replay_timing(case, trace, config, first):
                keys(checks, phases[:index], "checks before failed run")
                return reason
        pair = checks[phase]
        keys(pair, SIDES, "check pair")
        for side in SIDES:
            check_observation(case, pair[side], True)
        reason = run.compare_checks(case, phase, pair)
        ref, slop = pair["blood"], pair["slop"]
        if not reason:
            require(ref["stdout_bytes"] == slop["stdout_bytes"], "equal outputs have different sizes")
            delta = abs(ref["stderr_bytes"] - slop["stderr_bytes"])
            require(delta in (0, len(case.tool) + 3), "inconsistent diagnostic sizes")
        if not reason and phase == "after":
            for side in SIDES:
                if run.check_repeat(case, pair[side], checks["before"][side]):
                    reason = "unstable reference output" if side == "blood" else "unstable candidate output"
                    break
        if reason:
            keys(checks, phases[:index + 1], "checks at failure")
            require(phase == "after" or not (trace["samples"] or trace["observations"]),
                    "timings after failed check")
            return reason
    keys(checks, phases, "completed checks")


def validate_trace(case, trace, config, first):
    header = {**asdict(case), "args": list(case.args)}
    for key, value in header.items():
        same(trace[key], value, key)
    samples = trace["samples"]
    for key in ("samples", "observations"):
        require(isinstance(trace[key], list) and (case.timed or not trace[key]), f"unexpected {key}")
    why = failure(case, trace, config, first)
    same(trace["correct"], why is None, "correctness")
    expected_fields = set(header) | {"checks", "samples", "observations", "correct", "speed"}
    ratio = None
    if why:
        expected_fields.add("failure")
        same(trace["failure"], why, "failure reason")
        ratio = 0 if case.timed else None
    elif case.timed:
        times = {}
        for name in SIDES:
            values = [row[name + "_ns"] for row in samples]
            mid = times[name + "_ns"] = median(values)
            times[name + "_mad_ns"] = median(abs(t - mid) for t in values)
        for key, value in times.items():
            same(trace[key], value, key)
        expected_fields.update(times)
        ratio = times["blood_ns"] / times["slop_ns"]
    keys(trace, expected_fields, "trace")
    same(trace["speed"], ratio, "speed")
    return {"correct": why is None, "speed": ratio}


def validate_report(report, *, extra_speed=False, suite="primary"):
    suite = selected(suite, extra_speed)
    common = identity(report, suite=suite)
    cases = manifest(suite=suite)
    config = report["configuration"]
    traces = report["traces"]
    require(isinstance(traces, list) and len(traces) == len(cases), "missing or extra tasks")
    rng = random.Random(config["seed"])
    rows, misses, samples = {}, {}, {}
    for (key, case), trace in zip(cases.items(), traces):
        try:
            row = validate_trace(case, trace, config, rng.randrange(2))
        except (ValueError, KeyError, TypeError) as exc:
            raise ValueError(f"{key}: {exc}") from exc
        rows[key] = row
        if case.timed:
            samples[key] = [[s["first"], s["blood_ns"], s["slop_ns"]] for s in trace["samples"]]
        if not row["correct"] or case.timed and row["speed"] < run.TARGET:
            misses[key] = {**row, "reason": trace.get("failure", "below target")}
    overall = run.score(list(rows.values()))
    families = {name: run.score([rows[key] for key in cases if key.startswith(name + "/")]) for name in run.TOOLS}
    ok = run.verdict(overall, config)
    same(report["overall"], overall, "overall score")
    same(report["families"], families, "family scores")
    same(report["meets_target"], ok, "verdict")
    result = {"seed": config["seed"], "seeds": config["seeds"], "started_utc": report["started_utc"],
              "fixture_sha256": report["fixture_sha256"], "overall": overall, "families": families,
              "meets_target": ok, "misses": misses, "samples": samples,
              "ratios": {key: rows[key]["speed"] for key in samples}}
    if suite != "primary":
        # Keep the official verdict null. Only these separate diagnostics
        # apply the same three thresholds to the supplemental workloads.
        require(ok is None, "supplemental runs cannot have a primary verdict")
        result["supplemental_meets_target"] = all((overall[k] or 0) >= run.TARGET for k in GATES)
    return common, result, rows


def aggregate(tasks, scores):
    """Give each timed task one vote after taking its median across seeds."""
    medians = [t["median_ratio"] for t in tasks.values() if "median_ratio" in t]
    return {"tasks": len(tasks), "timed": len(medians),
            "common_passed": sum(t["passed"] == len(scores) for t in tasks.values()),
            "common_fast": sum(t.get("fast") == len(scores) for t in tasks.values()),
            "median_ratio": median(medians), "median_fast": sum(x >= run.TARGET for x in medians),
            "pooled": run.score([score[key] for score in scores for key in tasks])}


def combine(paths, expected_seeds=None, *, extra_speed=False, suite="primary"):
    """Check all supplied reports. A zero speed is a failed timed case."""
    suite = selected(suite, extra_speed)
    fixed, results, scores = None, [], []
    seeds, hashes = set(), set()
    for path in map(Path, paths):
        try:
            require(path.is_file(), "expected a regular JSON file")
            data = path.read_bytes()
            report = json.loads(data, object_pairs_hook=unique_object)
            common, result, rows = validate_report(report, suite=suite)
            if fixed is None:
                fixed = common
            require(common == fixed, "incompatible protocol, machine or binaries")
            # Random(n) and Random(-n) are the same generator.
            for number in result["seeds"].values():
                require(abs(number) not in seeds, "overlapping fixture seeds")
                seeds.add(abs(number))
            for value in result["fixture_sha256"].values():
                require(value not in hashes, "repeated fixture digest")
                hashes.add(value)
            result["report_sha256"] = sha256(data).hexdigest()
            results.append(result)
            scores.append(rows)
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError) as exc:
            raise ValueError(f"{path}: {exc}") from exc
    require(results, "need at least one report")
    results.sort(key=lambda r: r["seed"])
    if expected_seeds is not None:
        expected_seeds = sorted(expected_seeds)
        require(expected_seeds == [r["seed"] for r in results], "reports do not match expected seeds")
    tasks = {}
    for key, case in manifest(suite=suite).items():
        rows = [score[key] for score in scores]
        tasks[key] = {"passed": sum(r["correct"] for r in rows)}
        if case.timed:
            ratios = [r["speed"] for r in rows]
            tasks[key].update(fast=sum(x >= run.TARGET for x in ratios), median_ratio=median(ratios))
    overall = aggregate(tasks, scores)
    families = {name: aggregate({k: t for k, t in tasks.items() if k.startswith(name + "/")}, scores)
                for name in run.TOOLS}
    # A gate at 100% caps the minimum on perfect runs. Break ties with speed.
    worst = min(results, key=lambda r: (min(r["overall"][gate] or 0 for gate in GATES),
                                        r["overall"]["matched_geomean"] or 0))
    result = {"schema": 1, "suite": suite, **fixed,
              "campaign_sha256": run.digest(Path(__file__)), "expected_seeds": expected_seeds,
              "sample_columns": ["first", "blood_ns", "slop_ns"], "runs": results,
              "families": families, "tasks": tasks, "worst_seed": worst["seed"],
              "pooled": overall["pooled"], "common_passed": overall["common_passed"],
              "common_fast": overall["common_fast"], "median_ratio": overall["median_ratio"],
              "median_fast": overall["median_fast"],
              "meets_target": None}
    key = decision_key(suite)
    result[key] = all(r[key] for r in results)
    return result


def summarize(campaign):
    n = len(campaign["runs"])
    suite = campaign["suite"]
    decision = decision_key(suite)
    print("Primary CLI comparison" if suite == "primary" else f"Supplemental speed diagnostics only ({suite})")
    print("Seed        Correct    >=70% speed    Matched geometric mean")
    for result in campaign["runs"]:
        row = result["overall"]
        mean = row["matched_geomean"]
        print(f"{result['seed']:<11} {row['passed']:2}/{row['tasks']}      {row['fast']:2}/{row['timed']}          "
              + (f"{mean:.3f}x" if mean else "-") + ("  PASS" if result[decision] else "  MISS"))
        for key, miss in result["misses"].items():
            print(f"  {key}  " + (f"{miss['speed']:.4f}x" if miss["correct"] else miss["reason"]))
    timed = sum("median_ratio" in t for t in campaign["tasks"].values())
    print(f"Every run passed {campaign['common_passed']}/{len(campaign['tasks'])} of the same tasks "
          f"and reached 70% speed on {campaign['common_fast']}/{timed}.")
    pooled = campaign["pooled"]
    if pooled["matched"]:
        print(f"Geometric mean of {pooled['matched']}/{pooled['timed']} matched ratios "
              f"was {pooled['matched_geomean']:.4f}x.")
    print(f"The lowest of the three target measures occurred on seed {campaign['worst_seed']}.")
    print("Tool     Median of task ratios    Tasks at 70% by median")
    for tool, family in campaign["families"].items():
        print(f"{tool:8} {family['median_ratio']:.4f}x                  {family['median_fast']}/{family['timed']}")
    print("Median speed ratios by task (failed timings count as zero)")
    for key, task in campaign["tasks"].items():
        if "median_ratio" in task:
            print(f"  {key:23} {task['median_ratio']:.4f}x  {task['fast']}/{n} at speed")
    label = "CLI target" if suite == "primary" else "Supplemental threshold"
    print(label + (" met in every run" if campaign[decision] else " missed"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("reports", type=Path, nargs="+")
    parser.add_argument("--expect-seeds", help="require these comma-separated base seeds exactly once")
    run.add_speed_options(parser.add_mutually_exclusive_group())
    parser.add_argument("--json", type=Path, metavar="FILE", help="write compact results and paired timings")
    args = parser.parse_args(argv)
    try:
        expected = None if args.expect_seeds is None else [int(s) for s in args.expect_seeds.split(",")]
        suite = run.selected_suite(args)
        campaign = combine(args.reports, expected, suite=suite)
        if args.json:
            require(not args.json.exists() or not any(args.json.samefile(p) for p in args.reports),
                    "cannot overwrite a raw report")
            args.json.write_text(json.dumps(campaign, separators=(",", ":"), allow_nan=False) + "\n")
        summarize(campaign)
        return int(not campaign[decision_key(suite)])
    except (ValueError, OSError) as exc:
        parser.exit(2, f"Invalid campaign: {exc}\n")


if __name__ == "__main__":
    sys.exit(main())
