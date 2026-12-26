"""Fill the tables of README.md and draw trials.svg from the files in results/. This runs no program and calls no model.

python3 -m benchmarks.bend.report [--check]
"""

import argparse
import json
from html import escape
from math import exp, log
from random import Random
import re
from statistics import median
import sys

from .toolchain import HERE, RESULTS


PAGE, CHART = HERE / "README.md", HERE / "trials.svg"
MODELS = {"claude-haiku-5-5": "Haiku 5.5", "claude-opus-5-6": "Opus 5.6"}
LANGUAGES = {"bend": "Bend", "slop": "Slop"}
INK, SOFT, GRID, COLORS = "#191919", "#666666", "#e4e4e4", {"bend": "#c2478f", "slop": "#257de0"}


def load(name):
    return json.loads((RESULTS / f"{name}.json").read_text())


def mean(numbers):
    """Return the geometric mean, the right one for ratios."""
    numbers = list(numbers)
    return exp(sum(map(log, numbers)) / len(numbers))


def table(head, rows):
    """Return a Markdown table. All columns but the first hold numbers."""
    lines = [head, ["---", *["---:"] * (len(head) - 1)], *rows]
    return "\n".join("| " + " | ".join(str(cell) for cell in line) + " |" for line in lines)


def proofs():
    tokens = load("pairs")["tokens"]
    rows = [[task, *(row[side][part] for part in ("promise", "proof") for side in ("bend", "slop"))] for task, row in tokens.items()]
    return table(["Task", "Promise in Bend", "Promise in Slop", "Proof in Bend", "Proof in Slop"], rows)


def edits():
    summary = load("pairs")["summary"]
    passed = "harmless edits that pass"
    return table(["Version", "Planted bugs refused", "Harmless edits that keep the proof"], [
        ["Bend, our first proofs", summary["bend"]["bugs caught"], summary["bend"][passed]],
        ["Bend, with each comparison in a function of its own", summary["sturdy bend"]["bugs caught"], summary["sturdy bend"][passed]],
        ["Slop, right after the edit", summary["slop"]["bugs caught"], summary["slop"][passed]],
        ["Slop, once a new helper has its contract and an invariant has the new name", summary["slop"]["bugs caught"],
         summary["slop"]["once they are finished"]]])


def recursion():
    names = {"sort": "A sort that keeps every count", "parallel": "The sum of a tree", "split": "The sum of two halves"}
    rows = []
    for name, sides in load("recursion")["compared"].items():
        cost = sides["instructions"]
        rows.append([names[name], sides["bend"]["tokens"]["proof"], sides["slop"]["tokens"]["proof"],
                     *(f"{cost[side] / 1e9:.1f}" for side in ("bend", "slop prototype"))])
    return table(["Promise", "Proof in Bend", "Proof in Slop", "Check in Bend", "Check in Slop"], rows)


def speed():
    programs = load("native")["published"]
    sides = ("bend", "bend-ours", "slop-build", "slop-proved")
    ported = [name for name, row in programs.items() if "slop-build" in row["builds"]]

    def ratio(name, side, count):
        builds = programs[name]["builds"]  # Where we wrote no Bend version, the authors' one stands in for it.
        return builds.get(side, builds["bend"])[count] / builds["c"][count]

    def cell(value):
        return "{:.2f} ({:.2f})".format(*map(value, ("instructions", "cycles")))

    ported.sort(key=lambda name: -ratio(name, "bend", "cycles"))
    rows = [[name, *(cell(lambda count: ratio(name, side, count)) if side in programs[name]["builds"] else "the same" for side in sides)]
            for name in ported]
    rows.append(["**Geometric mean**", *(cell(lambda count: mean(ratio(name, side, count) for name in ported)) for side in sides)])
    return table(["Instructions (cycles) against C", "Bend by its authors", "Bend by us", "Slop without a proof", "Slop with a proof"], rows)


def text():
    rows = load("text")["programs"]
    return table(["Program", "Bend", "Slop", "Slop with Clang", "Slop, written for speed"], [
        [name, *(f"{row[side]['instructions']:.1f}" for side in ("bend", "slop", "slop-clang", "own"))] for name, row in rows.items()])


def tokens():
    rows = load("text")["programs"].values()
    return table(["The five text programs", "Bend", "Slop"], [
        [title, *(f"{sum(row[side][part] for row in rows):,}" for side in ("bend", "slop"))]
        for title, part in (("Whole files", "whole"), ("Types and functions only", "kernel"))])


def checks():
    data = load("checking")
    first, claims = data["start"]["smallest file"], data["claims"]
    rows = [["The smallest file", *(first[side] for side in ("slop", "bend", "bend --verdict"))]]
    rows += [[title, *(claims[f"{kind}, {side}"]["400"] for side in ("slop", "bend", "bend --verdict"))]
             for title, kind in (("400 trivial claims", "same"), ("400 sums", "sum"))]
    return table(["User instructions, in billions", "Slop", "Bend", "Bend with its proven checker"],
                 [[title, *(f"{count / 1000:.2f}" for count in counts)] for title, *counts in rows])


def valid(model=None, language=None):
    return [row for row in load("trials")["trials"] if not row["invalid"] and model in (None, row["model"]) and language in (None, row["language"])]


def trials():
    rows = []
    for model, name in MODELS.items():
        for language, title in LANGUAGES.items():
            mine = valid(model, language)
            good = [row for row in mine if row["accepted"]]
            rows.append([f"{name}, {title}", f"{len(good)} of {len(mine)}", f"{sum(row['first_run_passed'] and row['accepted'] for row in mine)} of {len(mine)}",
                         f"{median(row['gate_runs'] for row in good):g}" if good else "", f"{median(row['output_tokens'] for row in good):,.0f}" if good else ""])
    return table(["Model and language", "Accepted", "Right on the first run of the gate", "Gate runs, median", "Output tokens, median"], rows)


def trial_tasks():
    names = list(dict.fromkeys(sorted((row["task"] for row in valid()), key=["nickel", "stamps", "palindrome", "deal", "pair_sum", "streak"].index)))
    rows = []
    for task in names:
        cells = []
        for language in LANGUAGES:
            mine = [row for row in valid(language=language) if row["task"] == task]
            good = [row["output_tokens"] for row in mine if row["accepted"]]
            cells += [f"{len(good)} of {len(mine)}", f"{sum(good) / len(good):,.0f}" if good else ""]
        rows.append([task, cells[0], cells[2], cells[1], cells[3]])
    return table(["Task", "Accepted in Bend", "Accepted in Slop", "Output tokens in Bend, mean", "Output tokens in Slop, mean"], rows)


def spread(draws=20_000):
    """Compare the tokens of accepted answers task by task. Draw the six tasks again at random for a range of 95%."""
    ratios = {}
    for row in (row for row in valid() if row["accepted"]):
        ratios.setdefault((row["task"], row["model"]), {}).setdefault(row["language"], []).append(row["output_tokens"])
    ratios = {key: mean(sides["bend"]) / mean(sides["slop"]) for key, sides in ratios.items() if len(sides) == 2}
    names, rng = sorted({task for task, _ in ratios}), Random(1)
    by_task = {task: [log(ratio) for (name, _), ratio in ratios.items() if name == task] for task in names}

    def centre(chosen):
        logs = [value for task in chosen for value in by_task[task]]
        return exp(sum(logs) / len(logs))

    found = sorted(centre(rng.choices(names, k=len(names))) for _ in range(draws))
    return centre(names), found[int(draws * 0.025)], found[int(draws * 0.975)]


def guide():
    """One row for each group and model, and one for both models together."""
    # All eight repeats passed the audit. Keep this report independent of the trial's compilers.
    rows = [row for row in load("find_guide")["trials"] if not row["invalid"]]
    table_rows = []
    for group, title in (("old", "No guide"), ("new", "Guide in help"), ("named", "Guide in help and request")):
        for model, name in ((None, "both models"), *MODELS.items()):
            mine = [row for row in rows if row["group"] == group and model in (None, row["model"])]
            right = sum(row["outcome"] == "passed" for row in mine)
            found = sum(any(call["words"] == ["guide"] and call["status"] == 0 for call in row["calls"]) for row in mine)
            tokens = median(row["output_tokens"] for row in mine)
            table_rows.append([f"{title}, {name}", f"{right} of {len(mine)}", f"{found} of {len(mine)}" if group != "old" else "n/a",
                               f"{tokens:,}" if tokens % 1 else f"{tokens:,.0f}"])
    return table(["Group", "Right on the first try", "Opened the guide", "Output tokens, median"], table_rows)


def write(x, y, words, size=17, color=INK, anchor="start", weight=400):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" text-anchor="{anchor}" font-weight="{weight}">{escape(words)}</text>'


def swarm(places, gap):
    """Move dots up or down until none of them touch, and return how far each one moved."""
    done = []
    for x in places:
        tries = (sign * step * gap for step in range(9) for sign in (1, -1))
        done.append((x, next(y for y in tries if all((x - a) ** 2 + (y - b) ** 2 >= gap ** 2 for a, b in done))))
    return [y for _, y in done]


def chart():
    """Draw one dot for each trial, on a logarithmic scale."""
    left, right, low, high, top, row = 210, 1000, 400, 260_000, 164, 100
    at = lambda count: left + (right - left) * log(count / low) / log(high / low)
    end = top + 4 * row
    shapes = [write(30, 44, "Tokens that a model writes for one answer", 25, weight=600),
              write(30, 72, "48 blind trials with six small tasks. Each dot is one trial, with thinking. The scale is logarithmic.", color=SOFT)]
    for tick in (500, 1000, 2000, 5000, 10_000, 20_000, 50_000, 100_000, 200_000):
        shapes += [f'<path d="M{at(tick):.1f} {top - 44}V{end - 30}" stroke="{GRID}"/>', write(at(tick), end - 8, f"{tick:,}", 15, SOFT, "middle")]
    for number, (model, language) in enumerate((model, language) for model in MODELS for language in LANGUAGES):
        y = top + number * row
        mine = sorted(valid(model, language), key=lambda found: found["output_tokens"])
        middle = median(found["output_tokens"] for found in mine if found["accepted"])
        shapes += [write(30, y + 6, MODELS[model], weight=600)] * (language == "bend") + [write(left - 24, y + 6, LANGUAGES[language], anchor="end")]
        for found, move in zip(mine, swarm([at(found["output_tokens"]) for found in mine], 13)):
            fill, line = (COLORS[language], "#ffffff") if found["accepted"] else ("#ffffff", COLORS[language])
            shapes.append(f'<circle cx="{at(found["output_tokens"]):.1f}" cy="{y + move:.1f}" r="6" fill="{fill}" stroke="{line}" stroke-width="2"/>')
        shapes += [f'<path d="M{at(middle):.1f} {y - 42}V{y + 42}" stroke="{INK}" stroke-width="1.5"/>', write(at(middle), y - 48, f"median {middle:,.0f}", 15, anchor="middle")]
    shapes.append(write(30, end + 26, "The open dot is the one trial without an accepted answer. It was stopped at the limit of 200,000. The medians leave it out.", 15, SOFT))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1040 {end + 44}" width="1040" height="{end + 44}" '
            f'font-family="Inter, \'Helvetica Neue\', Arial, \'Liberation Sans\', sans-serif" role="img" aria-label="Output tokens of 48 blind trials">\n'
            f'<rect width="1040" height="{end + 44}" fill="#ffffff"/>\n' + "\n".join(shapes) + "\n</svg>\n")


TABLES = {"proofs": proofs, "edits": edits, "recursion": recursion, "speed": speed, "text": text, "tokens": tokens, "checks": checks,
          "trials": trials, "trial tasks": trial_tasks, "guide": guide}


def update(page):
    for name, fill in TABLES.items():
        pattern = rf"(<!-- {name} -->\n).*?(<!-- end {name} -->)"
        page, count = re.subn(pattern, lambda found: f"{found[1]}\n{fill()}\n\n{found[2]}", page, flags=re.S)
        if count != 1:
            raise ValueError(f"README.md needs one place for the table {name!r}")
    return page


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="change nothing, and fail if a table or the chart is out of date")
    options = parser.parse_args()
    files = {PAGE: update(PAGE.read_text()), CHART: chart()}
    if options.check:
        old = [file.name for file, text in files.items() if text != file.read_text()]
        if old:
            print(f"{' and '.join(old)} don't match results/. Run python3 -m benchmarks.bend.report", file=sys.stderr)
        return int(bool(old))
    for file, text in files.items():
        file.write_text(text)
    print("In the trials, Bend took {:.2f} times the output tokens of Slop ({:.2f} to {:.2f})".format(*spread()))


if __name__ == "__main__":
    sys.exit(main())
