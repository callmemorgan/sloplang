#!/usr/bin/env python3
"""Tables from a results folder: report.py RESULTS [--broken ARM/TASK ...] [--without ARM/TASK ...] [--json FILE]

Every number is an average over tasks first, so a task with more repeats doesn't count for more. The intervals come
from drawing whole tasks at random with replacement. Differences compare the same tasks in both languages.
"""
import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

import config
import converse

DRAWS = 10000


def mean(values):
    values = list(values)
    return sum(values) / len(values) if values else float("nan")


def interval(tasks, figure, seed=1):
    """95% bootstrap interval of figure(tasks), drawing tasks with replacement."""
    if len(tasks) < 2:
        return None
    dice, found = random.Random(seed), []
    for _ in range(DRAWS):
        value = figure(dice.choices(tasks, k=len(tasks)))
        if value is not None:
            found.append(value)
    # Some draws have no solved task, so a cost per solved task doesn't exist there.
    if len(found) < DRAWS * 0.975:
        return None
    found.sort()
    return found[int(len(found) * 0.025)], found[min(len(found) - 1, int(len(found) * 0.975))]


def surprise(count):
    """How often something can still happen if it never happened in `count` tasks (one side of an exact 95% interval).

    Drawing tasks again can't show this. If every task was solved, each draw says 100% and the interval has no width.
    """
    return 1 - 0.025 ** (1 / count)


def rate_interval(tasks, key):
    values = {t[key] for t in tasks}
    if len(tasks) > 1 and values in ({0}, {1}):
        return (0.0, surprise(len(tasks))) if values == {0} else (1 - surprise(len(tasks)), 1.0)
    return interval(tasks, rate(key))


def load(folder):
    rows = []
    for path in sorted(folder.glob("*--*.json")):
        row = json.loads(path.read_text(encoding="utf-8"))
        if row["state"] == "done":
            rows.append(row)
    return rows


def summary(rows):
    """One value per task, averaged over its repeats."""
    by = defaultdict(list)
    for row in rows:
        by[row["task"]].append(row)
    out = {}
    for task, group in by.items():
        out[task] = {"first": mean(r["solved_at"] == 1 for r in group), "solved": mean(r["solved"] for r in group),
                     "output": mean(r["tokens"]["output"] for r in group),
                     "thinking": mean(r["tokens"]["thinking"] for r in group),
                     "input": mean(r["tokens"]["input"] + r["tokens"]["cache_write"] + r["tokens"]["cache_read"] for r in group),
                     "solved_output": mean(r["tokens"]["output"] * r["solved"] for r in group),
                     "output_if_solved": mean(r["tokens"]["output"] for r in group if r["solved"]),
                     "attempts": mean(len(r["attempts"]) for r in group),
                     "seconds": mean(sum(a["model_ms"] for a in r["attempts"]) / 1000 for r in group),
                     "cost": mean(r["cost_usd"] for r in group)}
    return out


def rate(key):
    return lambda tasks: mean(t[key] for t in tasks)


def each_solved(key):
    """Tokens divided by solved tasks."""
    def figure(tasks):
        solved = sum(t["solved"] for t in tasks)
        return sum(t[key] for t in tasks) / solved if solved else None
    return figure


def percent(value, span=None):
    text = f"{100 * value:.0f}%"
    return text if span is None else f"{text} [{100 * span[0]:.0f}, {100 * span[1]:.0f}]"


def count(value, span=None):
    if value is None:
        return "none"
    return f"{value:,.0f}" if span is None else f"{value:,.0f} [{span[0]:,.0f}, {span[1]:,.0f}]"


def table(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + " --- |" * len(head),
                      *("| " + " | ".join(map(str, row)) + " |" for row in rows)])


def tell(rows, data):
    out = []
    groups = defaultdict(lambda: defaultdict(list))
    for row in rows:
        groups[row["arm"], row["model"]][row["language"]].append(row)
    for (arm, model), languages in sorted(groups.items()):
        out.append(f"### {arm}, {model}\n")
        done = {name: summary(group) for name, group in languages.items()}
        order = [name for name in config.ARMS[arm] if name in done]
        counts = {name: Counter(r["task"] for r in languages[name]) for name in order}
        if len(order) < len(config.ARMS[arm]) or any(counts[name] != counts[order[0]] for name in order):
            out.append("**The languages don't have the same finished conversations here. The first table compares different "
                       "tasks, so use the paired table.**\n")
        lines, store = [], data.setdefault(f"{arm}/{model}", {})
        for name in order:
            tasks = list(done[name].values())
            figures = {}
            for key, figure in (("first", rate("first")), ("solved", rate("solved")),
                                ("output_in_solved", each_solved("solved_output")),
                                ("output_per_solved", each_solved("output")), ("output", rate("output")),
                                ("thinking", rate("thinking")), ("input", rate("input")), ("attempts", rate("attempts")),
                                ("seconds", rate("seconds")), ("cost", rate("cost"))):
                figures[key] = (figure(tasks), rate_interval(tasks, key) if key in ("first", "solved") else interval(tasks, figure))
            store[name] = {"tasks": len(tasks), "conversations": len(languages[name]), **figures}
            lines.append([config.LANGUAGE[name], len(tasks), len(languages[name]), percent(*figures["first"]),
                          percent(*figures["solved"]), count(*figures["output_in_solved"]),
                          count(*figures["output_per_solved"]), count(*figures["output"]), count(figures["thinking"][0]),
                          count(figures["input"][0]), f"{figures['attempts'][0]:.1f}", f"{figures['seconds'][0]:.0f}"])
        out.append(table(["Language", "Tasks", "Conversations", "Solved at first attempt", "Solved in the end",
                          "Output tokens in a solved conversation", "All output tokens per solved task",
                          "Output tokens per task", "Thinking per task", "Input per task", "Attempts", "Model seconds"], lines))
        if "slop" in done:
            lines = []
            for name in order:
                shared = sorted(done["slop"].keys() & done[name].keys())
                if name == "slop" or not shared:
                    continue
                pairs = [(done["slop"][t], done[name][t]) for t in shared]
                cells, kept = [], {}
                for key in ("first", "solved"):
                    figure = lambda chosen, key=key: mean(a[key] - b[key] for a, b in chosen)
                    span = interval(pairs, figure)
                    if span and all(a[key] == b[key] for a, b in pairs):
                        span = -surprise(len(pairs)), surprise(len(pairs))
                    kept[key] = (figure(pairs), span)
                    value, span = kept[key]
                    cells.append(f"{100 * value:+.0f}" + (f" [{100 * span[0]:+.0f}, {100 * span[1]:+.0f}]" if span else ""))

                def ratio(chosen):
                    other = sum(b["output"] for _, b in chosen)
                    return sum(a["output"] for a, _ in chosen) / other if other else None
                kept["output_ratio"] = (ratio(pairs), interval(pairs, ratio))
                value, span = kept["output_ratio"]
                cells.append(f"{value:.2f}" + (f" [{span[0]:.2f}, {span[1]:.2f}]" if span else "") if value else "none")
                # Hard tasks cost the most. Without this, a language that solves only easy ones would look cheap.
                same = [(a, b) for a, b in pairs if a["solved"] and b["solved"]]

                def solved_ratio(chosen):
                    other = sum(b["output_if_solved"] for _, b in chosen)
                    return sum(a["output_if_solved"] for a, _ in chosen) / other if other else None
                kept["both_solved"] = len(same)
                kept["output_ratio_both_solved"] = (solved_ratio(same), interval(same, solved_ratio))
                value, span = kept["output_ratio_both_solved"]
                cells.append((f"{value:.2f}" + (f" [{span[0]:.2f}, {span[1]:.2f}]" if span else "") if value else "none")
                             + f" ({len(same)} tasks)")
                only = sum(a["solved"] > b["solved"] for a, b in pairs), sum(a["solved"] < b["solved"] for a, b in pairs)
                store.setdefault("slop_against", {})[name] = {"tasks": len(shared), **kept, "better": only[0], "worse": only[1]}
                lines.append([config.LANGUAGE[name], len(shared), *cells, only[0], only[1]])
            if lines:
                out.append("\nSlop against each language on the same tasks. Differences are in percentage points.\n")
                out.append(table(["Against", "Tasks", "First attempt", "Solved in the end", "Slop's output tokens as a ratio",
                                  "The same for tasks that both solved", "Tasks where Slop did better", "Tasks where it did worse"], lines))
        lines = []
        for name in order:
            kinds = Counter(f"{a['check']['stage']}: {a['check']['kind']}" for row in languages[name] for a in row["attempts"]
                            if not a["check"]["accepted"])
            lines.append([config.LANGUAGE[name], sum(len(r["attempts"]) for r in languages[name]),
                          ", ".join(f"{k} {n}" for k, n in kinds.most_common()) or "none"])
        out.append("\nWhy attempts failed.\n")
        out.append(table(["Language", "Attempts", "Failures"], lines) + "\n")
    return "\n".join(out)


def unfinished(folder, plan):
    """What is missing, by language. A gap that belongs to one language makes the rest of its numbers look too good."""
    import run
    lines = Counter()
    for job in run.jobs(plan):
        name = converse.name_of(*job)
        if not (folder / f"{name}.json").exists():
            path = folder / "partial" / f"{name}.json"
            waits = json.loads(path.read_text(encoding="utf-8"))["waits"] if path.exists() else []
            lines[job[0], job[2], job[3], waits[-1]["text"][:80] if waits else "not run" if not path.exists() else "stopped"] += 1
    return lines


ARM_OF = {"v": "verified", "p": "program", "r": "reading"}


def dropped():
    """Ideas that got no task because one language can't express or prove them, from the authors' lists."""
    out = Counter()
    for path in sorted(config.TASKS.glob("dropped-*.json")):
        for row in json.loads(path.read_text(encoding="utf-8")):
            if row.get("language") and not row.get("status", "").startswith("kept"):
                out[ARM_OF[path.stem.partition("-")[2][0]], row["language"]] += 1
    return out


def by_task(rows):
    """Which task was solved by whom. A task that nobody solves in one language deserves a look."""
    cells = defaultdict(lambda: defaultdict(list))
    for row in rows:
        cells[row["arm"], row["task"]][row["language"]].append(row["solved_at"] or 0)
    out = []
    for arm in sorted({a for a, _ in cells}):
        names = config.ARMS[arm]
        out.append(f"### {arm}\n")
        out.append(table(["Task", *(config.LANGUAGE[n] for n in names)],
                         [[task, *(" ".join(str(n) if n else "-" for n in sorted(found.get(name, []), key=lambda n: n or 99))
                                   for name in names)] for (a, task), found in sorted(cells.items()) if a == arm]) + "\n")
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("results", type=Path)
    parser.add_argument("--broken", nargs="*", default=[], metavar="ARM/TASK", help="report with and without these tasks")
    parser.add_argument("--without", nargs="*", default=[], metavar="ARM/TASK",
                        help="also report without these sound but doubtful tasks, such as one whose wording suits a language")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    known = json.loads((args.results / "manifest.json").read_text(encoding="utf-8"))
    rows = load(args.results)
    if not rows:
        raise SystemExit("no finished conversations")
    names = {f"{r['arm']}/{r['task']}" for r in rows}
    if unknown := {*args.broken, *args.without} - names:
        raise SystemExit(f"no results for {', '.join(sorted(unknown))}")
    data = {"manifest": {k: known[k] for k in ("written", "slop", "cli")}, "all": {}}
    print(f"# Results of {known['plan'].get('name', args.results.name)}\n")
    print(f"{len(rows)} finished conversations, frozen {known['written']}, Slop {known['slop'][:7]}, {known['cli']}, "
          f"effort {known['plan']['effort']}. Brackets hold 95% bootstrap intervals over tasks.\n")
    if missing := unfinished(args.results, known["plan"]):
        many = sum(missing.values())
        print(f"**{many} conversation{'s' if many > 1 else ''} not finished and not counted here.**\n")
        print(table(["Arm", "Language", "Model", "Why", "Conversations"],
                    [[arm, config.LANGUAGE[name], model, why, n] for (arm, name, model, why), n in sorted(missing.items())]) + "\n")
    print("## All tasks\n")
    print(tell(rows, data["all"]))
    if args.broken:
        data["without_broken"] = {}
        print(f"## Without the broken tasks {', '.join(args.broken)}\n")
        print(tell([r for r in rows if f"{r['arm']}/{r['task']}" not in args.broken], data["without_broken"]))
    if args.without:
        data["without_doubtful"] = {}
        print(f"## Without the doubtful tasks {', '.join(args.without)}\n")
        arms = {name.partition("/")[0] for name in args.without}
        print(tell([r for r in rows if r["arm"] in arms and f"{r['arm']}/{r['task']}" not in {*args.broken, *args.without}],
                   data["without_doubtful"]))
    if lost := dropped():
        data["dropped"] = [{"arm": arm, "language": name, "ideas": n} for (arm, name), n in sorted(lost.items())]
        print("## Ideas that never became tasks\n\nEvery task has a solution in every language, so a task that one language "
              "can't express is missing from all tables above. That flatters the languages in this list.\n")
        tasks = {arm: len({r["task"] for r in rows if r["arm"] == arm}) for arm, _ in lost}
        print(table(["Arm", "Because of", "Ideas", "Tasks", "Rates shrink by this factor if each idea counts as unsolved"],
                    [[arm, config.LANGUAGE[name], n, tasks[arm], f"{tasks[arm] / (tasks[arm] + n):.2f}"]
                     for (arm, name), n in sorted(lost.items()) if tasks[arm]]) + "\n")
    print("## Task by task\n\nThe attempt that solved each task, one per conversation. A dash means it wasn't solved.\n")
    print(by_task(rows))
    pairs = sum(4 * len(store.get("slop_against", ())) for store in data["all"].values())
    print(f"The paired tables hold {pairs} differences for rates and token ratios. About one in 20 intervals misses the true "
          "value, so a single one that leaves out zero proves little. Nothing here is corrected for that.")
    again = Counter(r["language"] for r in rows for a in r["attempts"] if (a.get("turns") or 1) > 1)
    if again:
        print("The CLI asked for the rest of a cut or empty reply within an attempt: "
              + ", ".join(f"{config.LANGUAGE[n]} {k}" for n, k in again.items()) + ".")
    waits = sum(len(a["waits"]) for r in rows for a in r["attempts"])
    print(f"Requests repeated after a limit or a network fault: {waits}. They count as no attempt.")
    if args.json:
        args.json.write_text(json.dumps(data, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
