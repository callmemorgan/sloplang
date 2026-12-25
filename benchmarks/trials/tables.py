#!/usr/bin/env python3
"""Work out the tables of README.md, TABLES.md and causes.md again: python3 benchmarks/trials/tables.py [--check]

Run unpack.py first. The numbers and intervals come from runner/report.py, so this takes a few minutes. --check
changes nothing and fails if a table differs.
"""
import json
import re
import statistics
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "runner"))
import config
import report

ROUNDS = ("first", "second", "pooled")
HEADS = ("Round 1", "Round 2", "Both")
MODELS = {"Fable": "claude-fable-5-2", "Opus": "claude-opus-5-6", "Sonnet": "claude-sonnet-5-6", "Haiku": "claude-haiku-5-5"}
BROKEN = {"program/p02", "reading/r09"}
DOUBTFUL = {"verified/v08", "verified/v09", "verified/v10", "verified/v22", "verified/v30", "verified/v34",
            "reading/r08", "reading/r23", "reading/r25", "reading/r30"}
NAMES = {**config.LANGUAGE, "verus": "Verus"}


def figures(name):
    """What report.py says about one round: with all tasks, without the broken ones and without the doubtful ones."""
    rows = report.load(config.DATA / "results" / name)
    if not rows:
        raise SystemExit("run unpack.py first")
    out = {}
    for part, skip in (("all", set()), ("sound", BROKEN), ("neutral", BROKEN | DOUBTFUL)):
        arms = {task.partition("/")[0] for task in skip} or set(config.ARMS)
        if part == "neutral":
            arms = {task.partition("/")[0] for task in DOUBTFUL}
        report.tell([r for r in rows if r["arm"] in arms and f"{r['arm']}/{r['task']}" not in skip], out.setdefault(part, {}))
    return out


def share(value, whole=True):
    return report.percent(value[0], value[1] if whole else None)


def number(value, whole=True):
    return report.count(value[0], value[1] if whole else None)


def ratio(value, whole=True):
    return f"{value[0]:.2f}" + (f" [{value[1][0]:.2f}, {value[1][1]:.2f}]" if whole else "")


def points(value):
    return f"{100 * value[0]:+.0f} [{100 * value[1][0]:+.0f}, {100 * value[1][1]:+.0f}]"


def cells(data, arm, part="all"):
    """Each model and language with its figures in the given rounds."""
    for title, model in MODELS.items():
        for at, language in enumerate(config.ARMS[arm]):
            found = [data[name][part][f"{arm}/{model}"] for name in ROUNDS]
            yield (title if not at else "", f"**{NAMES[language]}**" if language == "slop" else NAMES[language], language,
                   [f[language] for f in found], [f["slop_against"].get(language) for f in found])


def main_table(data, arm):
    head = ["Model", "Language", "Solved at first attempt", "Round 2", "Solved within five", "Round 2", "Tokens", "Round 2",
            "Slop against it", "Round 2"]
    return report.table(head, [
        [title, name, *(show(f[key], not at) for show, key in ((share, "first"), (share, "solved"), (number, "output"))
                        for at, f in enumerate(own[:2])),
         *(ratio(f["output_ratio"], not at) if f else "" for at, f in enumerate(against[:2]))]
        for title, name, _, own, against in cells(data, arm)])


def reading_table(data):
    names = config.ARMS["reading"]
    rows = []
    for title, model in MODELS.items():
        found = [data[name]["all"][f"reading/{model}"] for name in ROUNDS[:2]]
        rows.append([title, *(share(f[language]["solved"], not at) for language in names for at, f in enumerate(found)),
                     *(", ".join(ratio(f["slop_against"][language]["output_ratio"], False) for language in names[1:])
                       for f in found)])
    return report.table(["Model", *(h for n in names for h in (NAMES[n], "Round 2")),
                         "Slop's tokens against Rust, Go and Python", "Round 2"], rows)


def full_table(data, arm, part="all"):
    keys = ((share, "first", "First attempt"), (share, "solved", "Within five"), (number, "output", "Tokens"))
    keys = keys[1:] if arm == "reading" else keys
    return report.table(["Model", "Language", *(f"{title if arm != 'reading' or key != 'solved' else 'Right'}, {h.lower()}"
                                                for _, key, title in keys for h in HEADS)],
                        [[title, name, *(show(f[key]) for show, key, _ in keys for f in own)]
                         for title, name, _, own, _ in cells(data, arm, part)])


def paired(data, arm, keys):
    rows = []
    for title, _, language, _, against in cells(data, arm):
        if language == "slop":
            start = title
            continue
        rows.append([start, NAMES[language]])
        start = ""
        for key, _ in keys:
            for f in against:
                rows[-1].append(points(f[key]) if key in ("first", "solved") else f"{f['better']} / {f['worse']}"
                                if key == "tasks" else ratio(f[key]) + (f" ({f['both_solved']})" if "both" in key else ""))
    return report.table(["Model", "Against", *(f"{title}, {h.lower()}" for _, title in keys for h in HEADS)], rows)


def pooled_table(data, arm, key):
    names, rows = config.ARMS[arm], []
    for title, model in MODELS.items():
        found = data["pooled"]["all"][f"{arm}/{model}"]
        rows.append([title, *(share(found[n][key]) for n in names), *(ratio(found["slop_against"][n]["output_ratio"]) for n in names[1:])])
    return report.table(["Model", *(NAMES[n] for n in names), *(f"Tokens against {NAMES[n]}" for n in names[1:])], rows)


def failures(rounds):
    rows = []
    for arm, names in config.ARMS.items():
        for language in names:
            row = [arm if language == "slop" else "", NAMES[language]]
            for found in rounds:
                tries = [a["check"] for r in found if (r["arm"], r["language"]) == (arm, language) for a in r["attempts"]]
                kinds = Counter(f"{c['stage']}: {c['kind']}" for c in tries if not c["accepted"])
                row += [len(tries), ", ".join(f"{k} {n}" for k, n in sorted(kinds.items(), key=lambda kn: (-kn[1], kn[0]))) or "none"]
            rows.append(row)
    return report.table(["Arm", "Language", "Attempts, round 1", "Failed, round 1", "Attempts, round 2", "Failed, round 2"], rows)


def slop_failures(rounds):
    """How Slop's answers failed, without the reading arm."""
    rows = []
    for arm in ("verified", "program"):
        for title, model in MODELS.items():
            row = [arm if title == "Fable" else "", title]
            for found in rounds:
                mine = [r for r in found if (r["arm"], r["language"], r["model"]) == (arm, "slop", model)]
                bad = [a["check"] for r in mine for a in r["attempts"] if not a["check"]["accepted"]]
                row += [sum(r["solved_at"] != 1 for r in mine), sum(not r["solved"] for r in mine), len(bad),
                        sum("solver could not decide" in c["feedback"] for c in bad) if arm == "verified" else ""]
            rows.append(row)
    head = ("Conversations with a failure", "Unsolved", "Failed attempts", "Solver could not decide")
    return report.table(["Arm", "Model", *(f"{h}, {r.lower()}" for r in HEADS[:2] for h in head)], rows)


def extra(rounds):
    """Where Slop's extra tokens go. The shares add up to 100% before rounding."""
    def parts(row):
        first = row["attempts"][0]["tokens"]
        return first["thinking"], first["output"] - first["thinking"], row["tokens"]["output"] - first["output"]
    rows = []
    for arm in ("verified", "program"):
        for title, model in MODELS.items():
            for at, language in enumerate(config.ARMS[arm][1:]):
                row = [arm if title == "Fable" and not at else "", title if not at else "", NAMES[language]]
                for found in rounds:
                    by = {n: {r["task"]: r for r in found if (r["arm"], r["language"], r["model"]) == (arm, n, model)}
                          for n in ("slop", language)}
                    pairs = [(row_, by[language][task]) for task, row_ in by["slop"].items()]
                    gap = sum(a["tokens"]["output"] - b["tokens"]["output"] for a, b in pairs)
                    longest = sorted((a["tokens"]["output"] for a, _ in pairs), reverse=True)
                    split = [sum(parts(a)[i] - parts(b)[i] for a, b in pairs) for i in range(3)]
                    row += [f"{statistics.median(a['tokens']['output'] / b['tokens']['output'] for a, b in pairs):.2f}",
                            f"{100 * sum(longest[:6]) / sum(longest):.0f}%", f"{gap / len(pairs):,.0f}",
                            " / ".join(f"{round(100 * s / gap)}%" for s in split) if gap > 0 else "none"]
                rows.append(row)
    head = ("Median ratio", "Six longest", "Extra tokens per task", "Thinking / text / repairs")
    return report.table(["Arm", "Model", "Against", *(f"{h}, {r.lower()}" for r in HEADS[:2] for h in head)], rows)


def ranked(rounds):
    """causes.json gives each failed Slop answer of the first round one cause. Count them and what the repairs cost."""
    seen = {f"{r['task']}-{r['model'].split('-')[1]}": r for r in rounds[0] if r["language"] == "slop" and r["arm"] != "reading"}
    rows = []
    for cause, places in json.loads((HERE / "causes.json").read_text(encoding="utf-8")).items():
        after = [seen[name]["attempts"][n]["tokens"]["output"] for name, numbers in places.items() for n in numbers
                 if n < len(seen[name]["attempts"])]
        rows.append([len(rows) + 1, cause, len(places), " + ".join(str(sum(name[0] == arm for name in places)) for arm in "vp"),
                     sum(map(len, places.values())), sum(1 in numbers for numbers in places.values()),
                     sum(not seen[name]["solved"] for name in places), f"{sum(after):,}"])
    return report.table(["Rank", "Cause", "Conversations", "Verified + programs", "Failed attempts", "First attempts", "Unsolved",
                         "Tokens after"], rows)


def by_task(rounds, arm):
    seen = [defaultdict(dict), defaultdict(dict)]
    for at, found in enumerate(rounds):
        for r in found:
            if r["arm"] == arm:
                seen[at][r["task"]][r["language"], r["model"]] = str(r["solved_at"] or "-")
    rows = []
    for task in sorted(seen[0]):
        title = json.loads((config.TASKS / arm / task / "task.json").read_text(encoding="utf-8"))["title"]
        rows.append([task, title, *(" ".join("".join(s[task].get((n, m), "?") for m in MODELS.values()) for s in seen)
                                    for n in config.ARMS[arm])])
    return report.table(["Task", "Title", *(NAMES[n] for n in config.ARMS[arm])], rows)


def tables():
    with ProcessPoolExecutor(3) as pool:
        data = dict(zip(ROUNDS, pool.map(figures, ROUNDS)))
    rounds = [report.load(config.DATA / "results" / name) for name in ROUNDS[:2]]
    rates = (("first", "First attempt"), ("solved", "Within five"), ("tasks", "Better / worse"))
    tokens = (("output_ratio", "Tokens"), ("output_ratio_both_solved", "Both solved"))
    out = {"verified": main_table(data, "verified"), "program": main_table(data, "program"), "reading": reading_table(data),
           "pooled verified": pooled_table(data, "verified", "solved"), "pooled program": pooled_table(data, "program", "first")}
    for arm in config.ARMS:
        out[f"full {arm}"] = full_table(data, arm)
        out[f"rates {arm}"] = paired(data, arm, rates[1:] if arm == "reading" else rates)
        out[f"tokens {arm}"] = paired(data, arm, tokens)
        out[f"tasks {arm}"] = by_task(rounds, arm)
    for arm in ("program", "reading"):
        out[f"sound {arm}"] = full_table(data, arm, "sound")
    for arm in ("verified", "reading"):
        out[f"neutral {arm}"] = full_table(data, arm, "neutral")
    return {**out, "failures": failures(rounds), "slop failures": slop_failures(rounds), "extra": extra(rounds),
            "causes": ranked(rounds)}


def main():
    check, found, wrong = sys.argv[1:] == ["--check"], tables(), []
    for name in ("README.md", "TABLES.md", "causes.md"):
        path = HERE / name
        text = new = path.read_text(encoding="utf-8")
        for mark in re.findall(r"(?m)^<!-- table (.+) -->$", text):
            new = re.sub(rf"(?s)(<!-- table {mark} -->\n).*?(<!-- end -->)", lambda m: m[1] + found.pop(mark) + "\n" + m[2], new, count=1)
        wrong += [name] * (new != text)
        if not check:
            path.write_text(new, encoding="utf-8")
    if found:
        raise SystemExit(f"no page has a place for {', '.join(found)}")
    print(f"{' and '.join(wrong)} {'differ' if check else 'changed'}" if wrong else "all tables are up to date")
    return check and bool(wrong)


if __name__ == "__main__":
    sys.exit(main())
