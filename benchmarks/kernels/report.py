"""Collect every measure into results.json, then draw the graphic and fill in the README tables.

The graphic keeps whole source, language only, editing costs and each set of
blind trials in separate panels with separate axes. They answer different
questions, so never add them.
"""

import argparse
import json
from math import log
from pathlib import Path
import platform
import subprocess
from xml.sax.saxutils import escape

from benchmarks.encodings import counters
from . import edits, native, tokens, trials
from .suite import CC, CXX, HERE, LANGUAGES, ROOT, RUSTC, names, version


RESULTS = HERE / "results.json"
PAGE = HERE / "README.md"
GRAPHIC = ROOT / "assets/kernels.svg"
ENCODING = "o200k_base"
INK, SOFT, GRID, SURFACE = "#191919", "#666666", "#e4e4e4", "#ffffff"
# A language keeps its color in every panel.
COLORS = {"slop": "#257de0", "rs": "#f47230", "cpp": "#00b894", "go": "#f2a600"}
FONT = "Inter, 'Helvetica Neue', Arial, 'Liberation Sans', sans-serif"
WIDTH, HEIGHT = 1600, 1970
# The request and the file are also part of an exchange, but the file already shows up under whole source.
WRITTEN = ("edit", "repair")
EDIT_ROWS = {"First edits": ("edit",), "Repairs": ("repair",), "**Written:** edits and repairs": WRITTEN,
             "**Read:** compiler and test messages": ("feedback",)}
ENOUGH = 6  # Fewer editing scenarios than this say more about the scenario than the language.


def collect(chosen, extended):
    """Run every measure. Whatever fails to agree raises an error, so nothing partial is saved."""
    encoders = counters(extended, unigram=extended)
    native.prepare(chosen, native.JOBS)
    costs = {}
    for name in chosen:
        full = native.measure(name)
        costs[name] = {"code_bytes": full["code_bytes"]}
        for label in native.WORKLOADS:
            # Keep only the numbers that a busy computer cannot change much.
            costs[name][label] = {"input_bytes": full[label]["input_bytes"], "builds": {
                build: {"instructions": row["instructions"][1], "branches": row["branches"][1],
                        "allocator_calls": row["allocations"] + row["resizes"], "releases": row["releases"],
                        "peak_heap_bytes": row["peak_heap_bytes"], "peak_rss_kib": row["peak_rss_kib"]}
                for build, row in full[label]["builds"].items()}}
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    return {"base_revision": revision, "machine": f"{platform.system()} {platform.machine()}",
            "tools": {"clang": version(CC), "clang++": version(CXX), "gcc": version(["gcc"]), "g++": version(["g++"]),
                      "rustc": version(RUSTC), "go": version(["go"], "version")},
            "tokens": tokens.measure(chosen, encoders),
            "edits": edits.measure(edits.scenarios(), encoders), "trials": trials.summarize(trials.load(), encoders[ENCODING]),
            **collect_hard(encoders[ENCODING]), "native": costs}


def collect_hard(encoder):
    """Summarize the hard suite. Trials with another card only count towards the comparison of cards."""
    saved = trials.load("hard")
    current = [trial for trial in saved if "card" not in trial]
    slop = [trial for trial in saved if trial["language"] == "slop"]
    return {"hard_trials": trials.summarize(current, encoder), "hard_tasks": trials.by_task(saved),
            "hard_ratios": trials.compare(current, lambda trial: trial["language"], "slop"),
            "card_trials": trials.summarize(slop, encoder, trials.carried),
            "card_ratios": trials.compare(slop, trials.carried, "full"),
            "card_tokens": trials.CARD_TOKENS}


def ratios(results, build, against, label="workload"):
    """Divide one build's instructions by another's, for every kernel."""
    rows = {name: row[label]["builds"] for name, row in results["native"].items()}
    return {name: row[build]["instructions"] / row[against]["instructions"] for name, row in rows.items()}


def table(header, rows):
    lines = [header, ["---"] + ["---:"] * (len(header) - 1), *rows]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines) + "\n"


def token_table(results):
    """Show each measure on one tokenizer, and how far the ratio to Slop moves across all of them."""
    labels = {"whole": "Whole source", "kernel": "Language only", "kernel_without_layout": "Language only, without layout"}
    others = [language for language in LANGUAGES if language != "slop"]
    rows = []
    for measure, label in labels.items():
        by_encoding = {encoding: tokens.totals(counts) for encoding, counts in results["tokens"][measure].items()}
        chosen = by_encoding[ENCODING]
        spreads = [[total[language] / total["slop"] for total in by_encoding.values()] for language in others]
        rows.append([label, f"{chosen['slop']:,}", *(f"{chosen[language]:,}" for language in others),
                     ", ".join(f"{LANGUAGES[language]} {min(spread):.2f}–{max(spread):.2f}" for language, spread in zip(others, spreads))])
    return table(["Tokens", *LANGUAGES.values(), f"Compared with Slop on {len(results['tokens']['whole'])} tokenizers"], rows)


def native_table(results):
    """Show instructions per input byte, and Slop's ratio to the matched builds."""
    against = {"rust-checked": ratios(results, "slop", "rust-checked"), "cpp-checked": ratios(results, "slop", "cpp-checked")}
    rows = []
    for name, costs in sorted(results["native"].items()):
        load = costs["workload"]
        cells = [f"{load['builds'][build]['instructions'] / load['input_bytes']:.1f}" for build in native.BUILDS]
        rows.append([f"[{name}]({name}/kernel.slop)", *cells, *(f"{pair[name]:.2f}" for pair in against.values())])
    blanks = [""] * len(native.BUILDS)
    rows.append(["**Geometric mean**", *blanks, *(f"**{native.geometric_mean(pair.values()):.2f}**" for pair in against.values())])
    return table(["Instructions per input byte", "Slop", "Rust, checked", "C++, checked", "Rust", "C++", "Slop, GCC", "C++, GCC",
                  "Slop ÷ Rust, checked", "Slop ÷ C++, checked"], rows)


def code_table(results):
    rows = [[name, *(f"{costs['code_bytes'][build]:,}" for build in native.MATCHED)] for name, costs in sorted(results["native"].items())]
    return table(["Bytes of code", "Slop", "Rust", "C++"], rows)


def memory_table(results):
    """Show the kernels that build a result. Every other one must make no allocator calls."""
    rows = []
    for name, costs in sorted(results["native"].items()):
        builds = costs["workload"]["builds"]
        if any(builds[build]["allocator_calls"] for build in native.BUILDS):
            rows.append([name, *(str(builds[build]["allocator_calls"]) for build in native.MATCHED),
                         *(f"{builds[build]['peak_heap_bytes'] / 1024:,.0f}" for build in native.MATCHED)])
    return table(["Kernel", *(f"{language}, {what}" for what in ("allocator calls", "peak heap KiB") for language in ("Slop", "Rust", "C++"))], rows)


def spent(changes, parts):
    """Add up the chosen messages of every scripted change, by language."""
    return {language: sum(row[language][part] for row in changes.values() for part in parts) for language in LANGUAGES}


def edit_table(results):
    """Show who writes what in the scripted changes, and how the total compares across tokenizers."""
    changes = results["edits"][ENCODING]
    rows = []
    for label, parts in EDIT_ROWS.items():
        total = spent(changes, parts)
        spreads = {}
        for counts in results["edits"].values():
            by_language = spent(counts, parts)
            for language in LANGUAGES:
                spreads.setdefault(language, []).append(by_language[language] / by_language["slop"])
        rows.append([label, *(f"{n:,}" for n in total.values()),
                     ", ".join(f"{LANGUAGES[language]} {min(spread):.2f}–{max(spread):.2f}"
                               for language, spread in spreads.items() if language != "slop")])
    repaired = [sum(1 for row in changes.values() if row[language]["repair"]) for language in LANGUAGES]
    rows.append([f"Changes that needed a repair, out of {len(changes)}", *map(str, repaired), ""])
    return table(["Tokens", *LANGUAGES.values(), f"Compared with Slop on {len(results['edits'])} tokenizers"], rows)


def change_table(results):
    """Show what each scripted change takes to write and to read."""
    rows = []
    for name, row in results["edits"][ENCODING].items():
        cells = []
        for language in LANGUAGES:
            read = row[language]["feedback"]
            cells.append(str(sum(row[language][part] for part in WRITTEN)) + (f" + {read}" if read else ""))
        rows.append([f"[{name}](edits/{name}.toml)", *cells])
    return table(["Written + read", *LANGUAGES.values()], rows)


def trial_table(results, suite="trials", labels=LANGUAGES, group="language", ratios=None, base=""):
    """Show how often each model got a change right. Tokens are averages per trial."""
    rows = []
    for model, summary in results[suite].items():
        for name in (name for name in labels if name in summary):
            row = summary[name]
            count = row["trials"]
            cells = [f"{model}, {labels[name]}", f"{row['first_try']} of {count}", f"{row['solved']} of {count}", str(row["repairs"]),
                     *(f"{row[part] / count:,.0f}" for part in ("written", "read", "output"))]
            if ratios:
                middle, low, high = results[ratios][model][name]
                cells.append("" if name == next(iter(labels)) else f"{middle:.2f} ({low:.2f}–{high:.2f})")
            rows.append(cells)
    return table([f"Model and {group}", "Right on the first try", "Right in the end", "Repairs", "Written tokens", "Read tokens",
                  "Written, with thinking", *([f"With thinking, compared with {base}"] if ratios else [])], rows)


def hard_table(results):
    return trial_table(results, "hard_trials", ratios="hard_ratios", base="Slop")


def card_table(results):
    return trial_table(results, "card_trials", trials.CARDS, "card", "card_ratios", "the full card")


def task_table(results):
    """Show which hard changes went wrong, and where."""
    columns = {**LANGUAGES, "slop, short": "Slop, short card", "slop, none": "Slop, no card"}
    rows = [[f"[{name}](hard/{name}.py)", *(f"{row[column]['first_try']} of {row[column]['trials']}" for column in columns)]
            for name, row in sorted(results["hard_tasks"].items())]
    return table(["Right on the first try", *columns.values()], rows)


TABLES = {"tokens": token_table, "edits": edit_table, "changes": change_table, "trials": trial_table, "hard trials": hard_table,
          "hard tasks": task_table, "cards": card_table, "native": native_table, "code": code_table, "memory": memory_table}


def update_page(page, results):
    """Replace the text between a pair of markers for each table."""
    for name, make in TABLES.items():
        start, end = f"<!-- {name} -->\n", f"<!-- end {name} -->\n"
        if page.count(start) != 1 or page.count(end) != 1:
            raise ValueError(f"the page needs one pair of {name} markers")
        before, rest = page.split(start)
        page = before + start + make(results) + end + rest.split(end)[1]
    return page


def text(x, y, content, size=20, color=INK, anchor="start", weight=400):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(content)}</text>')


def bar(x, y, width, height, color):
    """Round the end that shows the value and keep the end at zero square."""
    r = min(4, width / 2)
    return (f'<path d="M{x:.1f} {y:.1f}h{width - r:.1f}q{r:.1f} 0 {r:.1f} {r:.1f}v{height - 2 * r:.1f}'
            f'q0 {r:.1f} {-r:.1f} {r:.1f}h{r - width:.1f}z" fill="{color}"/>')


def bars(x, y, width, step, title, subtitle, values, more=None, whole=0, labels=LANGUAGES, colors=COLORS):
    """Draw one measure as labeled bars from zero. A paler part can follow, with its own number.

    With whole, every number is a part of that many, and a full bar means all of them.
    """
    shapes = [text(x, y, title, 25, weight=600), text(x, y + 28, subtitle, 18, SOFT)]
    unit = f" of {whole}" if whole else ""
    top, left, room, thick = y + 46, x + 66, width - 66 - (170 if more else 90) - 9 * len(unit), step * 3 // 5
    more = more or dict.fromkeys(values, 0)
    scale = room / (whole or max(values[language] + more[language] for language in values))
    shapes.append(f'<path d="M{left - .5} {top - 4}v{len(values) * step}" stroke="{GRID}"/>')
    for i, (language, value) in enumerate(values.items()):
        middle, end, label = top + step * i + thick / 2, left + value * scale, f"{value:,}{unit}"
        shapes += [text(left - 12, middle + 6, labels[language], 19, anchor="end"),
                   *([bar(left, middle - thick / 2, value * scale, thick, colors[language])] if value else [])]
        if more[language]:
            shapes.append(f'<g opacity="0.35">{bar(end + 2, middle - thick / 2, more[language] * scale, thick, COLORS[language])}</g>')
            end, label = end + 2 + more[language] * scale, f"{label} + {more[language]:,}"
        shapes.append(text(end + 10, middle + 7, label, 19))
    return shapes


def dots(x, y, width, height, results):
    """Compare instruction counts kernel by kernel on a log scale."""
    pairs = {"rs": ratios(results, "slop", "rust-checked"), "cpp": ratios(results, "slop", "cpp-checked")}
    order = sorted(pairs["rs"], key=lambda name: pairs["rs"][name] * pairs["cpp"][name])
    shapes = [text(x, y, "Native code: instructions that Slop runs", 25, weight=600),
              text(x, y + 28, "Relative to Rust and C++ builds that also check overflow and indices", 18, SOFT)]
    for i, (language, label) in enumerate((("rs", "compared with Rust"), ("cpp", "compared with C++"))):
        shapes += [f'<circle cx="{x + 7 + 210 * i}" cy="{y + 58}" r="7" fill="{COLORS[language]}"/>',
                   text(x + 21 + 210 * i, y + 64, label, 18)]
    left, right, top = x + 158, x + width - 20, y + 104
    everything = [value for row in pairs.values() for value in row.values()]
    ticks = [t for t in (.125, .25, .5, 1, 2, 4, 8, 16) if t >= min(everything) / 2 and t <= max(everything) * 2]
    low, high = min(ticks[0], min(everything) * .95), max(ticks[-1], max(everything) * 1.05)

    def place(value):
        return left + (right - left) * log(value / low) / log(high / low)

    step = (height - 150) / len(order)
    bottom = top + step * len(order)
    for tick in ticks:
        label = "same" if tick == 1 else f"{tick:g}x"
        shapes.append(text(place(tick), top - 10, label, 17, SOFT, "middle"))
        style = f'stroke="{SOFT}" stroke-width="1.5" stroke-dasharray="6 4"' if tick == 1 else f'stroke="{GRID}"'
        shapes.append(f'<path d="M{place(tick):.1f} {top}V{bottom:.1f}" {style}/>')
    for i, name in enumerate(order):
        middle = top + step * (i + .5)
        ends = [place(pairs[language][name]) for language in pairs]
        shapes.append(text(left - 14, middle + 6, name.replace("_", " "), 18, anchor="end"))
        # Two dots can share a value, so they sit slightly above and below the line.
        for end, side in zip(ends, (-5, 5)):
            shapes.append(f'<path d="M{place(1):.1f} {middle + side:.1f}H{end:.1f}" stroke="{GRID}" stroke-width="2"/>')
        for language, end, side in zip(pairs, ends, (-5, 5)):
            shapes.append(f'<circle cx="{end:.1f}" cy="{middle + side:.1f}" r="7" fill="{COLORS[language]}" stroke="{SURFACE}" stroke-width="2"/>')
    means = [native.geometric_mean(pairs[language].values()) for language in pairs]
    shapes.append(text(x, bottom + 34, f"Geometric mean: {means[0]:.2f}x Rust and {means[1]:.2f}x C++. "
                       "Left of the dashed line, Slop runs fewer.", 18, SOFT))
    return shapes


def spending(x, y, models, title, subtitle, labels=LANGUAGES, colors=COLORS):
    """Draw one panel per model with the tokens that an average change takes."""
    shapes = []
    for i, (model, rows) in enumerate(models.items()):
        each = {name: round(rows[name]["output"] / rows[name]["trials"]) for name in labels}
        shapes += bars(x + 380 * i, y, 360, 38, f"{title}: {model}", subtitle, each, labels=labels, colors=colors)
    return shapes


def first_tries(models, labels):
    """Add up the first tries that were right, and count how many there were."""
    right = {name: sum(rows[name]["first_try"] for rows in models.values()) for name in labels}
    return right, sum(rows[next(iter(labels))]["trials"] for rows in models.values())


def rule(x, y):
    """Set the next band apart from the one above it."""
    return f'<path d="M{x} {y - 48}H{WIDTH - x}" stroke="{GRID}"/>'


def trial_panels(x, y, models, title, subtitle):
    """Show one suite of blind trials in a band of its own."""
    right, whole = first_tries(models, LANGUAGES)
    return [rule(x, y), *bars(x, y, 640, 38, f"{title}: right on the first try", subtitle, right, whole=whole),
            *spending(800, y, models, title, "Tokens per change: the reply and its thinking")]


def card_panels(x, y, results):
    """Show what the reference card does for Slop. Every bar is Slop, so they all have its color."""
    labels, colors = {"full": "Full", "short": "Short", "none": "None"}, dict.fromkeys(trials.CARDS, COLORS["slop"])
    models = results["card_trials"]
    right, whole = first_tries(models, labels)
    size = {name: results["card_tokens"][name] for name in labels}
    return [rule(x, y), *bars(x, y, 340, 38, "Slop's card: size", "Tokens that an agent reads first", size, labels=labels, colors=colors),
            *bars(x + 370, y, 340, 38, "First tries that are right", "The harder changes, in Slop", right, whole=whole, labels=labels, colors=colors),
            *spending(800, y, models, "By card", "Tokens per change: reply and thinking", labels, colors)]


def draw(results):
    count = len(results["native"])
    whole = tokens.totals(results["tokens"]["whole"][ENCODING])
    kernel = tokens.totals(results["tokens"]["kernel"][ENCODING])
    bare = tokens.totals(results["tokens"]["kernel_without_layout"][ENCODING])
    changes = results["edits"][ENCODING]
    shapes = [text(60, 72, f"What {count} small kernels cost in Slop, Rust, C++ and Go", 38, weight=700),
              text(60, 106, "Each panel answers a different question. Fewer is better, except for first tries that are right.", 21, SOFT)]
    panels = [("Whole source", f"Tokens in {count} complete programs, with imports, input and output", whole, None),
              ("Language only", "Tokens in the kernels alone. Same algorithms, names and comments", kernel, None),
              ("Language only, without layout", "The same kernels without indentation and optional spaces", bare, None)]
    if len(changes) >= ENOUGH:
        panels.append(("Editing", f"Tokens in {len(changes)} scripted changes: edits and repairs + messages to read (pale)",
                       spent(changes, WRITTEN), spent(changes, ("feedback",))))
    for i, panel in enumerate(panels):
        shapes += bars(60, 176 + i * 920 / len(panels), 640, 44 if len(panels) < 4 else 38, *panel)
    shapes += dots(800, 176, 740, 880, results)
    note = " The editing count leaves out the request and the file being edited." if len(changes) >= ENOUGH else ""
    shapes += trial_panels(60, 1172, results["trials"], "Blind trials", f"{' and '.join(results['trials'])} make the same changes without seeing any test")
    if results["hard_trials"]:
        shapes += trial_panels(60, 1442, results["hard_trials"], "Harder trials", f"{len(results['hard_tasks'])} larger changes and bug fixes, with the same rules")
        shapes += card_panels(60, 1712, results)
    shapes += [text(60, HEIGHT - 62, f"Token counts use {ENCODING}, except in the trials, where thinking is counted by the model's own tokenizer.{note}", 17, SOFT),
               text(60, HEIGHT - 36, "Instruction counts cover the kernel only, with Clang and Rust at their highest optimization level. They are not times.", 17, SOFT)]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" height="{HEIGHT}" '
            f'font-family="{FONT}" role="img" aria-label="Token and instruction counts for {count} kernels in four languages">\n'
            f'<rect width="{WIDTH}" height="{HEIGHT}" fill="{SURFACE}"/>\n' + "\n".join(shapes) + "\n</svg>\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("kernels", nargs="*", help="kernels to include (default: all)")
    parser.add_argument("--chart-only", action="store_true", help="redraw the graphic from the saved results")
    parser.add_argument("--extended", action="store_true", help="count with all eight tokenizers instead of two")
    args = parser.parse_args()
    if not args.chart_only:
        RESULTS.write_text(json.dumps(collect(args.kernels or names(), args.extended), indent=1, sort_keys=True) + "\n")
    results = json.loads(RESULTS.read_text())
    GRAPHIC.write_text(draw(results))
    PAGE.write_text(update_page(PAGE.read_text(), results))
    subprocess.run(["rsvg-convert", "--zoom=2", "-o", GRAPHIC.with_suffix(".png"), GRAPHIC], check=True)
    print(f"wrote {RESULTS.relative_to(ROOT)}, {GRAPHIC.relative_to(ROOT)} and {GRAPHIC.with_suffix('.png').relative_to(ROOT)}")


if __name__ == "__main__":
    main()
