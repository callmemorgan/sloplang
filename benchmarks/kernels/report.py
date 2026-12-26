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
from random import Random
import subprocess
from xml.sax.saxutils import escape

from benchmarks.encodings import counters
from . import edits, hard, native, tokens, trials
from .projects import desk, trials as projects
from .suite import CC, CXX, HERE, LANGUAGES, ROOT, RUSTC, names, version


RESULTS = HERE / "results.json"
PAGE = HERE / "README.md"
GRAPHIC = ROOT / "assets/kernels.svg"
ENCODING = "o200k_base"
INK, SOFT, GRID, SURFACE = "#191919", "#666666", "#e4e4e4", "#ffffff"
# A language keeps its color in every panel.
COLORS = {"slop": "#257de0", "rs": "#f47230", "cpp": "#00b894", "go": "#f2a600"}
FONT = "Inter, 'Helvetica Neue', Arial, 'Liberation Sans', sans-serif"
WIDTH, HEIGHT = 1600, 3316
# The request and the file are also part of an exchange, but the file already shows up under whole source.
WRITTEN = ("edit", "repair")
EDIT_ROWS = {"First edits": ("edit",), "Repairs": ("repair",), "**Written:** edits and repairs": WRITTEN,
             "**Read:** compiler and test messages": ("feedback",)}
# Which groups are compared, not only in tokens but also in right answers.
STEPS = {"tools": (("slop-tests", "slop-files"), ("slop-tools", "slop-tests"), ("slop-tools", "slop-files")), "focus": (("slop-names", "slop-files"),), "mcp": (("slop-mcp", "slop-files"),)}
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
            "tokens": tokens.measure(chosen, encoders), "tokens_before": tokens.measure(chosen, encoders, edits.original)["whole"],
            "edits": edits.measure(edits.scenarios(), encoders), "trials": trials.summarize(trials.load(), encoders[ENCODING]),
            **collect_hard(encoders[ENCODING]), "versions": collect_versions(trials.load("before"), trials.load("after"), encoders[ENCODING]), "native": costs,
            **{key: part for suite in projects.SUITES for key, part in collect_projects(suite, encoders[ENCODING]).items()}}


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


def compile_cause(message):
    """Classify only the first diagnostic. The same mistake can have two different messages."""
    line = message.partition("\n")[0]
    for cause, phrases in (
        ("Reserved name", ("reserved keyword", "cannot redefine a primitive")),
        ("Other syntax", (" syntax ", " lexical ")),
        ("Unknown type", ("unknown type",)),
        ("Type mismatch", ("type mismatch", "vector of u8", "place needs ByteVec")),
        ("Expression or unused result", ("unsupported expression", "a block gives no value", "a value comes from", "nothing uses it")),
        ("Ownership or mutation", ("owns its storage", "scoped storage", "owner", "explicit mut", "mutable argument", "write an element", "parameter type or mode")),
        ("Variant or record", ("expected a variant", "a case holds", "expected a record")),
        ("Missing effect", ("missing effect",)),
        ("Other name or call", ("unknown function", "unknown local", "duplicate local", "wrong number of arguments")),
    ):
        if any(phrase in line for phrase in phrases):
            return cause
    return "Other"


def collect_versions(before, after, encoder):
    """Compare two versions of Slop. The two sets of changes and the two cards each keep their own numbers."""
    if sorted(map(trials.key, before)) != sorted(map(trials.key, after)):
        raise ValueError("both versions need the same trials")
    saved = [{**trial, "version": version} for version, rows in (("before", before), ("after", after)) for trial in rows]
    if any(not trial.get("turns") or len(trial["turns"]) != len(trial["replies"]) for trial in saved):
        raise ValueError("each reply needs the verdict from its own version")
    found = {}
    for name, folder in (("held_out", hard.HELD_OUT), ("hard", hard.HARD)):
        tasks = set(hard.names(folder))
        for card in ("none", "short"):
            chosen = [trial for trial in saved if trial["scenario"] in tasks and trial["card"] == card]
            if not chosen:
                continue
            summary, measured = trials.summarize(chosen, encoder, lambda trial: trial["version"]), []
            for trial, turns in zip(chosen, trials.played(chosen)):
                row, outcomes = summary[trial["model"]][trial["version"]], [outcome for outcome, _ in turns]
                causes = row.setdefault("causes", {})
                for outcome, message in turns:
                    if outcome == "compiler":
                        cause = compile_cause(message)
                        causes[cause] = causes.get(cause, 0) + 1
                follow = [then for outcome, then in zip(outcomes, outcomes[1:]) if outcome == "compiler"]
                for part, count in (("stuck", len(follow)), ("freed", sum(then in ("test", "passed") for then in follow)), ("fixed", follow.count("passed"))):
                    row[part] = row.get(part, 0) + count
                measured.append(({"model": trial["model"], "arm": trial["version"], "task": trial["scenario"]}, {"first_try": outcomes[0] == "passed", "solved": outcomes[-1] == "passed"}))
            found[f"{name}, {card}"] = {"trials": summary, "tasks": {task: {version: sum(row["first_try"] for trial, row in measured if (trial["task"], trial["arm"]) == (task, version)) for version in trials.VERSIONS}
                                                                    for task in sorted({trial["task"] for trial, _ in measured})},
                                        "output": trials.compare(chosen, lambda trial: trial["version"], "before"),
                                        **{part: gains(measured, "after", "before", part) for part in ("first_try", "solved")}}
    return found


def collect_projects(suite, encoder):
    """Summarize the trials with whole projects or with large programs. Every kind of token keeps its own sum."""
    summary, tasks, costs, measured = {}, {}, [], projects.measured(projects.load(suite), encoder)
    for trial, row in measured:
        total = summary.setdefault(trial["model"], {}).setdefault(trial["arm"], {"trials": 0})
        total["trials"] += 1
        for part, value in row.items():
            total[part] = total.get(part, 0) + value
        cell = tasks.setdefault(trial["task"], {}).setdefault(trial["arm"], {"trials": 0, "first_try": 0, "solved": 0})
        for part, value in (("trials", 1), ("first_try", row["first_try"]), ("solved", row["solved"])):
            cell[part] += value
        costs.append({"model": trial["model"], "scenario": trial["task"], "arm": trial["arm"], "output_tokens": [row["total"]]})
    found = {f"{suite}_trials": summary, f"{suite}_tasks": tasks, f"{suite}_ratios": trials.compare(costs, lambda trial: trial["arm"], projects.GROUPS[suite][0])}
    # What one more tool adds to Focus and rename.
    more = [cost for cost in costs if cost["arm"] in ("slop-focus", "slop-holes")]
    if any(cost["arm"] == "slop-holes" for cost in more):
        found[f"{suite}_holes_ratios"] = trials.compare(more, lambda trial: trial["arm"], "slop-focus")
    if suite in STEPS and measured:
        # In the tools suite, each step adds one thing: first the tests, then the tools. The last pair is both together.
        found[f"{suite}_steps"] = {f"{arm} against {base}": {"tokens": trials.compare([cost for cost in costs if cost["arm"] in (arm, base)], lambda trial: trial["arm"], base),
                                                          "right": gains(measured, arm, base)} for arm, base in STEPS[suite]}
    return found


def gains(measured, arm, base, part="first_try"):
    """Return how many more trials out of 100 start (or end) right than in the base group, per model and in all. Add the middle 95% over resampled changes."""
    result = {}
    for label in (*dict.fromkeys(trial["model"] for trial, _ in measured), "both"):
        differences = {}
        for trial, row in measured:
            if trial["arm"] in (arm, base) and label in (trial["model"], "both"):
                differences.setdefault(trial["task"], []).append(row[part] if trial["arm"] == arm else -row[part])
        tasks, rng = sorted(differences), Random(1)
        count = len(differences[tasks[0]]) / 2
        means = sorted(sum(sum(differences[task]) for task in rng.choices(tasks, k=len(tasks))) / len(tasks) / count * 100 for _ in range(4000))
        result[label] = [round(n, 1) for n in (sum(map(sum, differences.values())) / len(tasks) / count * 100, means[100], means[-101])]
    return result


def ratios(results, build, against, label="workload"):
    """Divide one build's instructions by another's, for every kernel."""
    rows = {name: row[label]["builds"] for name, row in results["native"].items()}
    return {name: row[build]["instructions"] / row[against]["instructions"] for name, row in rows.items()}


def table(header, rows):
    lines = [header, ["---"] + ["---:"] * (len(header) - 1), *rows]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines) + "\n"


def token_table(results):
    labels = {"whole": "Whole source", "kernel": "Language only", "kernel_without_layout": "Language only, without layout"}
    return count_table("Tokens", {label: results["tokens"][measure] for measure, label in labels.items()})


def library_table(results):
    """Compare whole programs before and after Slop's library learned to read lines and numbers."""
    return count_table("Whole source", {"Before": results["tokens_before"], "Now": results["tokens"]["whole"]})


def count_table(title, measures):
    """Show each measure on one tokenizer, and how far the ratio to Slop moves across all of them."""
    others = [language for language in LANGUAGES if language != "slop"]
    rows = []
    for label, counted in measures.items():
        by_encoding = {encoding: tokens.totals(counts) for encoding, counts in counted.items()}
        chosen = by_encoding[ENCODING]
        spreads = [[total[language] / total["slop"] for total in by_encoding.values()] for language in others]
        rows.append([label, f"{chosen['slop']:,}", *(f"{chosen[language]:,}" for language in others),
                     ", ".join(f"{LANGUAGES[language]} {min(spread):.2f}–{max(spread):.2f}" for language, spread in zip(others, spreads))])
    return table([title, *LANGUAGES.values(), f"Compared with Slop on {len(by_encoding)} tokenizers"], rows)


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


def version_table(results, group):
    """Count what happened after a compile error only when there was a next reply."""
    rows = []
    for model, summary in results["versions"][group]["trials"].items():
        for version, label in trials.VERSIONS.items():
            row = summary[version]
            count = row["trials"]
            follow = [f"{row[key]} of {row['stuck']}" if row["stuck"] else "—" for key in ("freed", "fixed")]
            rows.append([f"{model}, {label.lower()}", f"{row['first_try']} of {count}", f"{row['solved']} of {count}", str(row["compiler"]),
                         *follow, f"{row['written'] / count:,.0f}", f"{row['output'] / count:,.0f}"])
    return table(["Model and version", "Right on the first try", "Right in the end", "Replies that don't compile", "The next reply compiles", "The next reply is right",
                  "Edit tokens", "Output with thinking"], rows)


def version_cause_table(results):
    """Omit columns in which neither version had a compile error."""
    columns = {}
    for name, label in (("held_out", "New"), ("hard", "Original")):
        for card in ("none", "short"):
            for model, rows in results["versions"][f"{name}, {card}"]["trials"].items():
                if any(row["compiler"] for row in rows.values()):
                    title = f"{label}, {model}" + (", short card" if card == "short" else "")
                    columns[title] = [rows[version]["causes"] for version in trials.VERSIONS]
    causes = sorted({cause for pair in columns.values() for counts in pair for cause in counts})
    return table(["First diagnostic", *columns],
                 [[cause, *(f"{a.get(cause, 0)} → {b.get(cause, 0)}" for a, b in columns.values())] for cause in causes])


def version_step_table(results):
    """Compare the two versions: tokens, and answers that are right. Every set of changes and every card has its own rows."""
    names = {"held_out": "New changes", "hard": "Original changes", "none": "no card", "short": "short card"}
    rows = []
    for group in (f"{name}, {card}" for card in ("none", "short") for name in ("held_out", "hard")):
        found = results["versions"][group]
        for model, versions in found["output"].items():
            rows.append([f"{', '.join(names[part] for part in group.split(', '))}, {model}", "{:.3f} ({:.3f}–{:.3f})".format(*versions["after"]),
                         *("{:+.0f} ({:+.0f} to {:+.0f})".format(*found[part][model]) for part in ("first_try", "solved"))])
    return table(["After, compared with before", "Written tokens, with thinking", "Right on the first try, out of 100", "Right in the end, out of 100"], rows)


def version_task_table(results):
    folders = {"held_out": "held_out", "hard": "hard"}
    rows = []
    for name, folder in folders.items():
        found = [results["versions"].get(f"{name}, {card}") for card in ("none", "short")]
        for task in found[0]["tasks"] if found[0] else ():
            rows.append([f"[{task}]({folder}/{task}.py)", *(f"{part['tasks'][task][version]} of {sum(arms[version]['trials'] for arms in part['trials'].values()) // len(part['tasks'])}" if part else ""
                                                       for part in found for version in trials.VERSIONS)])
    return table(["Right on the first try", *(f"{card}, {version.lower()}" for card in ("No card", "Short card") for version in trials.VERSIONS.values())], rows)


def project_table(results, suite="projects"):
    """Show how often each group got a change right, and what a change took in all."""
    rows = []
    for model, summary in results[f"{suite}_trials"].items():
        for arm in (arm for arm in desk.ARMS if arm in summary):
            row, (middle, low, high) = summary[arm], results[f"{suite}_ratios"][model][arm]
            count = row["trials"]
            rows.append([f"{model}, {desk.ARMS[arm]}", f"{row['first_try']} of {count}", f"{row['solved']} of {count}",
                         *(f"{row[part] / count:.1f}" for part in ("submissions", "failed_checks", "calls")), f"{row['total'] / count:,.0f}",
                         f"{(row['total'] - row['card']) / count:,.0f}", "" if arm == projects.GROUPS[suite][0] else f"{middle:.2f} ({low:.2f}–{high:.2f})"])
    return table(["Model and group", "Right on the first submission", "Right in the end", "Submissions", "Failed compilations", "Commands", "All tokens",
                  "All tokens without the card", "All tokens, compared with plain Slop"], rows)


def project_token_table(results, suite="projects"):
    """Show where the tokens of a change go. The columns before the last one add up to all tokens."""
    parts = {"card": "Read: card", "task": "Read: request", "read": "Read: files and searches", "tools": "Read: Slop's tools",
             "messages": "Read: compiler, tests and edit replies", "output": "Written, with thinking", "edits": "Part of it: edits"}
    rows = [[f"{model}, {desk.ARMS[arm]}", *(f"{summary[arm][part] / summary[arm]['trials']:,.0f}" for part in parts)]
            for model, summary in results[f"{suite}_trials"].items() for arm in desk.ARMS if arm in summary]
    return table(["Tokens per change", *parts.values()], rows)


def step_table(results, suite="tools"):
    """Compare each group with a smaller one: all tokens, and first submissions that are right."""
    rows = []
    for (arm, base), pair in ((pair, results[f"{suite}_steps"]["{} against {}".format(*pair)]) for pair in STEPS[suite]):
        for model, groups in pair["tokens"].items():
            rows.append([f"{model}, {desk.ARMS[arm]}, compared with {desk.ARMS[base]}", "{:.2f} ({:.2f}–{:.2f})".format(*groups[arm]),
                         "{:+.0f} ({:+.0f} to {:+.0f})".format(*pair["right"][model])])
    return table(["Groups", "All tokens", "Right on the first submission, out of 100"], rows)


def use_table(results):
    """Show how many agents used each tool, and what it cost after the first submission."""
    rows = []
    for model, summary in results["tools_trials"].items():
        for arm in projects.GROUPS["tools"]:
            row = summary[arm]
            rows.append([f"{model}, {desk.ARMS[arm]}", *(f"{row[f'used_{tool}']} of {row['trials']}" if f"used_{tool}" in row else "" for tool in ("test", "refs", "holes", "cover")),
                         f"{row['later'] / row['trials']:,.0f}"])
    return table(["Agents that used", "`dev test`", "`slop refs`", "`slop holes`", "`slop cover`", "Tokens after the first submission"], rows)


def choice_table(results):
    """Show how many agents chose to use slop mcp, and which of its tools."""
    rows = [[model, *(f"{arms['slop-mcp'][f'used_{tool}']} of {arms['slop-mcp']['trials']}" for tool in ("mcp", *desk.SERVED))] for model, arms in results["mcp_trials"].items()]
    return table(["Agents that used", "Any of the tools", *(f"`{tool}`" for tool in desk.SERVED)], rows)


def project_task_table(results, suite="projects"):
    arms = projects.GROUPS[suite]
    rows = [[f"[{name}]({f'projects/{name.replace("/", "/tasks/")}' if suite == 'projects' else f'large/{name}'}.py)",
             *(f"{row[arm]['first_try']} of {row[arm]['trials']}" for arm in arms)] for name, row in sorted(results[f"{suite}_tasks"].items())]
    return table(["Right on the first submission", *(desk.ARMS[arm] for arm in arms)], rows)


TABLES = {"projects": project_table, "project tokens": project_token_table, "project tasks": project_task_table,
          "large": lambda results: project_table(results, "large"), "large tokens": lambda results: project_token_table(results, "large"),
          "large tasks": lambda results: project_task_table(results, "large"),
          "reading": lambda results: project_table(results, "reading"), "reading tokens": lambda results: project_token_table(results, "reading"),
          "reading tasks": lambda results: project_task_table(results, "reading"),
          "tools": lambda results: project_table(results, "tools"), "tools steps": step_table, "tools use": use_table,
          "tools tokens": lambda results: project_token_table(results, "tools"), "tools tasks": lambda results: project_task_table(results, "tools"),
          "focus": lambda results: project_table(results, "focus"), "focus steps": lambda results: step_table(results, "focus"),
          "focus tokens": lambda results: project_token_table(results, "focus"), "focus tasks": lambda results: project_task_table(results, "focus"),
          "mcp": lambda results: project_table(results, "mcp"), "mcp steps": lambda results: step_table(results, "mcp"), "mcp use": choice_table,
          "mcp tokens": lambda results: project_token_table(results, "mcp"), "mcp tasks": lambda results: project_task_table(results, "mcp"),
          "tokens": token_table, "library": library_table, "edits": edit_table, "changes": change_table, "trials": trial_table, "hard trials": hard_table,
          "hard tasks": task_table, "cards": card_table, "native": native_table, "code": code_table, "memory": memory_table}


VERSION_TABLES = {"versions": lambda results: version_table(results, "held_out, none"),
                  "versions first": lambda results: version_table(results, "hard, none"),
                  "versions short": lambda results: version_table(results, "held_out, short"),
                  "versions first short": lambda results: version_table(results, "hard, short"),
                  "versions causes": version_cause_table, "versions steps": version_step_table, "versions tasks": version_task_table}


def update_page(page, results, tables=None):
    """Replace the text between a pair of markers for each table."""
    if tables is None:
        tables = TABLES | VERSION_TABLES if results.get("versions") else TABLES
    for name, make in tables.items():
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
            shapes.append(f'<g opacity="0.35">{bar(end + 2, middle - thick / 2, more[language] * scale, thick, colors[language])}</g>')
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


def trial_panels(x, y, models, title, subtitle, labels=LANGUAGES, colors=COLORS):
    """Show one suite of blind trials in a band of its own."""
    right, whole = first_tries(models, labels)
    return [rule(x, y), *bars(x, y, 640, 38, f"{title}: right on the first try", subtitle, right, whole=whole, labels=labels, colors=colors),
            *spending(800, y, models, title, "Tokens per change: the reply and its thinking", labels, colors)]


def card_panels(x, y, results):
    """Show what the reference card does for Slop. Every bar is Slop, so they all have its color."""
    labels, colors = {"full": "Full", "short": "Short", "none": "None"}, dict.fromkeys(trials.CARDS, COLORS["slop"])
    models = results["card_trials"]
    right, whole = first_tries(models, labels)
    size = {name: results["card_tokens"][name] for name in labels}
    return [rule(x, y), *bars(x, y, 340, 38, "Slop's card: size", "Tokens that an agent reads first", size, labels=labels, colors=colors),
            *bars(x + 370, y, 340, 38, "First tries that are right", "The harder changes, in Slop", right, whole=whole, labels=labels, colors=colors),
            *spending(800, y, models, "By card", "Tokens per change: reply and thinking", labels, colors)]


def focused(models):
    """Say how many of the agents that had Focus used it. Otherwise the panel would seem to compare agents who did."""
    rows = [row for arms in models.values() for row in arms.values() if "used_focus" in row]
    return f"{sum(row['used_focus'] for row in rows) or 'None'} of {sum(row['trials'] for row in rows)} agents with Focus used it"


def project_panels(x, y, results, suite, title, subtitle):
    """Show the trials with whole projects or with large programs. All groups that edit Slop have its color."""
    models = results[f"{suite}_trials"]
    labels = {arm: label for arm, label in {**LANGUAGES, "slop-focus": "Focus", "slop-holes": "Holes", "slop-reader": "Focus", "slop-files": "Slop", "slop-tests": "Tests", "slop-tools": "Tools", "slop-names": "Focus", "slop-mcp": "MCP"}.items() if arm in next(iter(models.values()))}
    labels = dict(sorted(labels.items(), key=lambda item: list(desk.ARMS).index(item[0])))
    colors = {arm: COLORS[arm.split("-")[0]] for arm in labels}
    right, whole = first_tries(models, labels)
    shapes = [rule(x, y), *bars(x, y, 640, 38, f"{title}: right on the first submission", subtitle, right, whole=whole, labels=labels, colors=colors)]
    for i, (model, rows) in enumerate(models.items()):
        written = {arm: round(rows[arm]["output"] / rows[arm]["trials"]) for arm in labels}
        read = {arm: round((rows[arm]["total"] - rows[arm]["output"]) / rows[arm]["trials"]) for arm in labels}
        shapes += bars(800 + 380 * i, y, 360, 38, f"{title}: {model}", "Tokens per change: written + read (pale)", written, read, labels=labels, colors=colors)
    return shapes


def draw(results):
    count = len(results["native"])
    whole = tokens.totals(results["tokens"]["whole"][ENCODING])
    kernel = tokens.totals(results["tokens"]["kernel"][ENCODING])
    bare = tokens.totals(results["tokens"]["kernel_without_layout"][ENCODING])
    changes = results["edits"][ENCODING]
    shapes = [text(60, 72, "What code costs to read, change and run in Slop, Rust, C++ and Go", 38, weight=700),
              text(60, 106, f"{count} small kernels, three projects and two large programs. Each panel answers its own question. Fewer is better, except for right answers.", 21, SOFT)]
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
    if results["projects_trials"]:
        shapes += project_panels(60, 1944, results, "projects", "Whole projects", f"{len(results['projects_tasks'])} changes across several files. {focused(results['projects_trials'])}")
    if results["large_trials"]:
        shapes += project_panels(60, 2250, results, "large", "Large programs", f"{len(results['large_tasks'])} changes to 40,000 or 49,000 tokens of Slop. {focused(results['large_trials'])}")
    if results["reading_trials"]:
        shapes += project_panels(60, 2480, results, "reading", "Read with Focus", "The same changes. In the Focus group, only Focus prints whole functions")
    if results["tools_trials"]:
        shapes += project_panels(60, 2672, results, "tools", "With tools", "Once more, with the program's own tests, or with tests, refs, holes and cover")
    if results["focus_trials"]:
        shapes += project_panels(60, 2902, results, "focus", "New Focus", "Read with a Focus that prints each type and signature only once")
    if results["mcp_trials"]:
        rows = [arms["slop-mcp"] for arms in results["mcp_trials"].values()]
        shapes += project_panels(60, 3094, results, "mcp", "Offered slop mcp",
                                 f"{sum(row['used_mcp'] for row in rows) or 'None'} of {sum(row['trials'] for row in rows)} agents with slop mcp used its tools. Nothing is forbidden")
    height = HEIGHT
    if results.get("versions"):
        height += 192
        shapes += trial_panels(60, height - 222, results["versions"]["held_out, none"]["trials"], "Slop versions", "New syntax and messages on 12 new changes without a card",
                               trials.VERSIONS, dict.fromkeys(trials.VERSIONS, COLORS["slop"]))
    shapes += [text(60, height - 62, f"Token counts use {ENCODING}, except in the trials, where thinking is counted by the model's own tokenizer.{note}", 17, SOFT),
               text(60, height - 36, "Instruction counts cover the kernel only, with Clang and Rust at their highest optimization level. They are not times.", 17, SOFT)]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" width="{WIDTH}" height="{height}" '
            f'font-family="{FONT}" role="img" aria-label="Token and instruction counts for {count} kernels, three projects and two large programs">\n'
            f'<rect width="{WIDTH}" height="{height}" fill="{SURFACE}"/>\n' + "\n".join(shapes) + "\n</svg>\n")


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
