"""Recalculate the published scores offline from the saved timings and outcomes.

This checks the consistency of a summary. Use report.py with the original raw
series directory to check individual samples and output digests.
"""

import argparse
from importlib import import_module
import json
from pathlib import Path
import random
from statistics import median

from . import campaign, memory, options, releases, run, series
from .campaign import require, same


RESULTS = Path(__file__).with_name("results")


def read(name):
    return json.loads((RESULTS / name).read_bytes(), object_pairs_hook=campaign.unique_object)


def first_scores(record):
    """Replay the earlier one-seed results, including the first missed speed goal."""
    same(record["median_ns_columns"], ["blood", "slop"], "time columns")
    same(record["paired_ns_columns"], ["first", "blood", "slop"], "sample columns")
    suites = {"extra": ("extra-speed", 78462), "field": ("field-speed", 32781),
              "independent": ("independent", 921083)}
    campaign.keys(record["runs"], suites, "first runs")
    scores = {}
    for name, (suite, seed) in suites.items():
        report = record["runs"][name]
        timed = name == "independent"
        cfg = report["configuration"]
        same(cfg["seed"], seed, "first run seed")
        same(run.diagnostic(cfg), name, "first run suite")
        same(cfg["sandbox"], True, "sandbox")
        same(cfg["coverage_only"], not timed, "timing mode")
        same(cfg["drain"], "pipe/splice", "original capture method")
        same(cfg["trials"], run.TRIALS, "trial count")
        same(cfg["target"], run.TARGET, "target")
        cases = campaign.manifest(suite=suite)
        campaign.keys(report["commands"], cases, suite)
        rng = random.Random(seed)
        rows = {}
        for key in cases:
            first = rng.randrange(2)
            entry = report["commands"][key]
            ok = "failure" not in entry
            same(entry["matched"], ok, key)
            speed = 0 if timed else None
            if timed and ok:
                campaign.keys(entry, ("matched", "paired_ns", "median_ns"), key)
                pairs = entry["paired_ns"]
                same(len(pairs), run.TRIALS, key)
                for i, (side, blood, slop) in enumerate(pairs):
                    same(side, campaign.SIDES[(first + i) % 2], "pair order")
                    campaign.timing(blood)
                    campaign.timing(slop)
                times = [median(p[i] for p in pairs) for i in (1, 2)]
                same(entry["median_ns"], times, key)
                speed = times[0] / times[1]
            else:
                campaign.keys(entry, ("matched",) if ok else ("matched", "failure"), key)
            rows[key] = {"correct": ok, "speed": speed}
        scores[name] = run.score(list(rows.values()))
        same(report["overall"], scores[name], name)
        same(report["families"], {tool: run.score([v for k, v in rows.items() if k.startswith(tool + "/")])
                                  for tool in run.TOOLS}, name + " tool scores")
    return scores


def recalculate(name, summary, seeds):
    """A missing timing counts against speed. It never contributes to the mean."""
    cases = campaign.manifest(suite=name)
    commands = summary["commands"]
    campaign.keys(commands, cases, name)
    same([r["seed"] for r in summary["runs"]], list(seeds), "seed order")
    scores = []
    for i, trial in enumerate(summary["runs"]):
        misses = trial["misses"]
        require(misses.keys() <= cases.keys(), "unexpected command")
        rows = {}
        for key, case in cases.items():
            command = commands[key]
            speed = None
            if case.timed:
                campaign.keys(command, ("matched", "median_ns", "at_speed"), key)
                require(len(command["median_ns"]) == len(seeds), f"missing timing for {key}")
                pair = command["median_ns"][i]
                if pair is None:
                    speed = 0
                else:
                    require(isinstance(pair, list) and len(pair) == 2, f"invalid times for {key}")
                    for value in pair:
                        campaign.timing(value)
                    speed = pair[0] / pair[1]
            else:
                campaign.keys(command, ["matched"], key)
            correct = speed != 0 if case.timed else key not in misses
            if not correct or (case.timed and speed < run.TARGET):
                require(key in misses, f"unreported miss for {key}")
                same(misses[key]["correct"], correct, key)
                same(misses[key]["speed"], speed, key)
            else:
                require(key not in misses, f"unexpected miss for {key}")
            rows[key] = {"correct": correct, "speed": speed}
        same(trial["overall"], run.score(list(rows.values())), name)
        scores.append(rows)

    for key, case in cases.items():
        same(commands[key]["matched"], sum(r[key]["correct"] for r in scores), key)
        if case.timed:
            same(commands[key]["at_speed"], sum(r[key]["speed"] >= run.TARGET for r in scores), key)
    correct = sum(c["matched"] == len(seeds) for c in commands.values())
    fast = sum(c.get("at_speed") == len(seeds) for c in commands.values())
    same(summary["common_passed"], correct, "common_passed")
    same(summary["common_fast"], fast, "common_fast")
    pooled = run.score([row for s in scores for row in s.values()])
    same(summary["matched_geomean"], pooled["matched_geomean"], name + ".matched_geomean")
    passed = all((trial["overall"][k] or 0) >= run.TARGET
                 for trial in summary["runs"] for k in campaign.GATES)
    same(summary["all_seeds_met_thresholds"], passed, "decision")
    return (f"{correct}/{len(cases)}", f"{fast}/{sum(c.timed for c in cases.values())}",
            pooled["matched_geomean"], passed)


def workloads(report, validation=False, *, confirmation=False):
    suites, seeds = series.roster(not (validation or confirmation), validation, confirmation)
    same(report["median_ns_columns"], ["blood", "slop"], "time columns")
    same(report["inputs"]["seeds"], list(seeds), "seeds")
    same(report["inputs"]["suites"], list(suites), "suites")
    campaign.keys(report["suites"], suites, "suites")
    cfg = report["configuration"]
    same(cfg["tools"], list(run.TOOLS), "tools")
    same(run.diagnostic(cfg), run.diagnostic(run.suite_flags(suites[0])), "suite")
    for key, value in (("sandbox", True), ("scale", 1.0), ("target", run.TARGET),
                       ("warmups", run.WARMUPS), ("trials", run.TRIALS), ("coverage_only", False)):
        same(cfg[key], value, key)
    for name, (version, _, binary) in releases.RELEASES.items():
        same(report["versions"][name], version, "release")
        same(report["inputs"]["binary_sha256"]["b" + name], binary, "release hash")
    for name in suites:
        yield name, recalculate(name, report["suites"][name], seeds)


def check_pair(name, key, row, spec):
    if isinstance(spec, str):
        same(row, {"matched": False, "unobserved": spec}, key)
        return False
    same(row["order"], spec.order, key)
    want = row["expected"]
    require(len(want) == 2 and want[0] != want[1], f"no reference contrast for {key}")
    statuses = (0, 1) if name in ("grep", "jq", "fd") else (0,)
    for obs in want:
        campaign.keys(obs, ("status", "stdout_sha256"), key)
        require(type(obs["status"]) is int and obs["status"] in statuses and
                campaign.is_digest(obs["stdout_sha256"]), f"invalid reference response for {key}")
    for phase, expected in zip(("option", "control"), want):
        if row.get(phase) != expected:
            require(row.get("reason", "").startswith(phase + " "), f"unknown failure for {key}")
            same(row["matched"], False, key)
            return False
        same(row[phase], expected, key)
    require("reason" not in row, f"contradictory outcome for {key}")
    same(row["matched"], True, key)
    return True


def option_counts(report, reference=None):
    campaign.keys(report["tools"], options.EXPECTED, "option roster")
    totals = dict.fromkeys(("listed", "observed", "matched"), 0)
    for name, tool in report["tools"].items():
        version, _, binary = releases.RELEASES[name]
        same(report["versions"][name], version, "release")
        same(report["binary_sha256"]["b" + name], binary, "reference binary")
        probes = import_module(".options_" + name, __package__).OPTIONS
        rows = tool["options"]
        campaign.keys(rows, probes.keys(), name)
        same(len(rows), options.EXPECTED[name], "option count")
        if reference:
            baseline = reference["tools"][name]
            for k in ("help_sha256", "fixture_sha256", "probes_sha256"):
                same(tool[k], baseline[k], k)
            for key, row in rows.items():
                same(row.get("expected"), baseline["options"][key].get("expected"), key)
        matched = sum(check_pair(name, k, rows[k], probe) for k, probe in probes.items())
        same(tool["listed"], len(rows), "denominator")
        same(tool["observed"], sum("expected" in r for r in rows.values()), "observed")
        same(tool["matched"], matched, "matched")
        for k in totals:
            totals[k] += tool[k]
    for k, n in totals.items():
        same(report[k], n, k)
    return totals


def memory_rows(report, binaries):
    """Reject missing workloads, mixed builds and nonpositive memory samples."""
    same(report["trials"], 3, "RSS trials")
    sources = ("blood", "slop", "earlier")
    campaign.keys(report["binary_sha256"], sources, "RSS builds")
    for side in sources:
        hashes = report["binary_sha256"][side]
        campaign.keys(hashes, memory.COMMANDS, "RSS binaries")
        for tool, digest in hashes.items():
            require(campaign.is_digest(digest), "invalid RSS binary digest")
            if side != "earlier":
                same(digest, binaries[side[0] + tool], "memory build")
    expected = [(tool, batches) for tool in memory.COMMANDS for batches in (128, 512)]
    for row, (tool, batches) in zip(report["rows"], expected, strict=True):
        same(row["tool"], tool, "RSS tool")
        same(row["args"], list(memory.COMMANDS[tool]), "RSS command")
        same(row["input_bytes"], len(memory.stream(tool, 1)[0]) * batches, "RSS input size")
        campaign.keys(row["rss_kib"], sources, "RSS samples")
        campaign.keys(row["median_kib"], sources, "RSS medians")
        for name, samples in row["rss_kib"].items():
            same(len(samples), report["trials"], "RSS sample count")
            require(all(type(n) is int and n > 0 for n in samples), "invalid RSS sample")
            same(row["median_kib"][name], median(samples), "RSS median")
    return report["rows"]


def faster(commands):
    """Count strict wins on every seed, keeping all timed commands in the denominator."""
    samples = [c["median_ns"] for c in commands.values() if "median_ns" in c]
    wins = sum(all(pair and pair[0] > pair[1] for pair in row) for row in samples)
    return f"{wins}/{len(samples)}"


def timing_line(seed, matched, pair):
    if not matched:
        return f"{seed:>8}   output or exit status did not match"
    if pair is None:
        return f"{seed:>8}   matched, untimed"
    blood, slop = pair
    ratio = blood / slop
    label = ("Slop faster" if blood > slop else "tie" if blood == slop else
             "below goal" if ratio < run.TARGET else "Blood faster")
    return f"{seed:>8} {blood / 1e6:>11.3f} {slop / 1e6:>10.3f} {ratio:>8.3f}x   {label}"


def show_case(key, sets, first):
    print(key)
    print("Lower times are better. Speed is Blood time divided by Slop time.")
    print("    Seed    Blood ms    Slop ms     Speed   Result")
    for label, summary, _, old in sets:
        if key not in summary["commands"]:
            continue
        print(label + (" (earlier method)" if old else ""))
        command = summary["commands"][key]
        for i, trial in enumerate(summary["runs"]):
            correct = trial["misses"].get(key, {}).get("correct", True)
            pair = command["median_ns"][i] if "median_ns" in command else None
            print(timing_line(trial["seed"], correct, pair))
    for name, report in first["runs"].items():
        if key in report["commands"]:
            print(name + " first attempt (earlier method)")
            item = report["commands"][key]
            print(timing_line(report["configuration"]["seed"], item["matched"], item.get("median_ns")))


def checked_sets(selected=None):
    """Keep historical builds and capture methods distinct from the current build."""
    sets, fixtures, current = [], {}, {}
    for label, suite, version in (("Blind confirmation", "confirmation", "first"),
                                  ("Retest confirmation", "confirmation", "current"),
                                  ("Known validation", "validation", "current"),
                                  (None, "extended", "current"),
                                  ("Blind validation", "validation", "first"),
                                  ("Retest validation", "validation", "retest")):
        if selected is not None and suite not in selected:
            continue
        report = read("current.json" if suite == "extended" else f"{suite}-{version}.json")
        original = suite == "validation" and version != "current"
        same(report["configuration"]["drain"], "pipe/splice" if original else run.DRAIN, "capture method")
        if version == "current":
            for field in ("binary_sha256", "source"):
                value = report["inputs"][field]
                same(value, current.setdefault(field, value), "comparison " + field)
        for name, score in workloads(report, validation=suite == "validation",
                                     confirmation=suite == "confirmation"):
            summary = report["suites"][name]
            inputs = [r["fixture_sha256"] for r in summary["runs"]]
            same(inputs, fixtures.setdefault(name, inputs), name + " inputs")
            sets.append((label or name, summary, score, original))
    return sets, current["binary_sha256"]


def display(case=None, list_cases=False):
    selected = None
    if list_cases or case is not None:
        groups = {s: campaign.manifest(suite=s) for s in (*series.EXTENDED_SUITES, "validation", "confirmation")}
        if list_cases:
            print(*sorted({key for group in groups.values() for key in group}), sep="\n")
            return
        selected = {"extended" if s in series.EXTENDED_SUITES else s for s, group in groups.items() if case in group}
        if not selected:
            raise LookupError("Unknown workflow. Use --list to see the names.")
    sets, binaries = checked_sets(selected)
    first_record = read("first-runs.json")
    first_attempts = first_scores(first_record)
    if case is not None:
        show_case(case, sets, first_record)
        return

    initial = read("options-first.json")
    flags = read("options-current.json")
    same(flags["binary_sha256"], binaries, "option build")
    memory_probes = memory_rows(read("memory.json"), binaries)
    early = option_counts(initial)
    counts = option_counts(flags, initial)
    print("Saved Linux x86-64 results. Counts require success on every seed.")
    print("Above 1x means Slop is faster. At 1x they tie.")
    print("Set                   Matched   At 70% speed   Faster    Mean*    Goal")
    print("Every output checked")
    earlier = False
    for label, summary, (matches, fast, mean, ok), old in sets:
        if old and not earlier:
            print("Earlier method, content checked before and after timing")
            earlier = True
        rate = f"{mean:.3f}x" if mean else "n/a"
        wins = faster(summary["commands"])
        print(f"{label:<21} {matches:>7} {fast:>13} {wins:>8} {rate:>8}    {'pass' if ok else 'miss'}")
    print("* Geometric mean throughput compared with Blood across matching timings.")
    print("First attempts on one seed group each")
    for name, stats in first_attempts.items():
        timing = (f"{stats['fast']}/{stats['timed']} at 70% speed, {stats['matched_geomean']:.3f}x mean*"
                  if stats["timed"] else "untimed")
        print(f"  {name:<15} {stats['passed']}/{stats['tasks']} matched, {timing}")
    print(f"Option checks matched {early['matched']} initially and {counts['matched']} on retest "
          f"({counts['observed']} observable, {counts['listed']} listed).")
    print("Median peak memory in KiB for stdin probes")
    for row in memory_probes:
        rss = row["median_kib"]
        print(f"{row['tool']:<5} {row['input_bytes']:>10,} B   "
              f"Slop {rss['slop']:>6,}    Blood {rss['blood']:>6,}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--list", action="store_true", help="list available workflow names")
    group.add_argument("--case", metavar="TOOL/NAME", help="show median times per seed for one workflow")
    args = parser.parse_args()
    try:
        display(args.case, args.list)
    except (ValueError, KeyError, TypeError, OSError, AttributeError, IndexError, OverflowError) as exc:
        parser.exit(2, f"Invalid saved results. {exc}\n")
    except LookupError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
