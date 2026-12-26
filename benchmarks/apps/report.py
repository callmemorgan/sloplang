"""Write the tables of README.md from results.json.

Size, building and work are different questions, so each has its own tables. The averages keep the commands that a tool was
tuned on apart from those that are new to it.
"""

import argparse
import json
from math import exp, log
from pathlib import Path
from statistics import median

from .cases import APART, APPS, NEW, PARTS


HERE = Path(__file__).resolve().parent
PAGE, SAVED = HERE / "README.md", HERE / "results.json"
OTHERS = {"sgrep": ("rg", "grep"), "sfd": ("fd", "find"), "sdu": ("du",), "sjq": ("jq",), "sawk": ("gawk, LC_ALL=C",),
          "scsv": ("gawk --csv", "python csv"), "sdiff": ("diff",), "sparallel": ("parallel", "xargs"), "sts": ("TypeScript's Go code",)}
# GNU parallel's Perl crashes after each of these jobs on the computer that measured them, and the count includes that.
CRASHES = {("parallel", "B 1,000 jobs through pipes")}
# These versions gave sawk missing features and left its work the same, so the table of changes leaves them out.
SAME_WORK = {"d756c578", "4d925dbd"}
SETS = {"B": "second", "C": "third", "D": "fourth"}
NAMES = {"gawk, LC_ALL=C": "`gawk` with `LC_ALL=C`", "python csv": "Python's `csv`", "TypeScript's Go code": "TypeScript's Go code"}


def code(name):
    return NAMES.get(name, f"`{name}`")


def count(cost):
    return median(cost["instructions"])


def ratio(x, bold=True):
    text = f"{x:.2f}×" if x >= .01 else f"{x:.4f}×"
    return f"**{text}**" if bold and x >= 1.005 else text


def millions(n):
    return f"{n / 1e6:,.0f}" if n >= 1e8 else f"{n / 1e6:,.1f}" if n >= 1e6 else f"{n / 1e6:.2f}"


def ratios(saved, app, other, parts, version=None):
    """Compare only runs with the same answer. Earlier versions of a tool meet the same runs of the other programs."""
    mine = lambda name, rows: version["instructions"][app][name] if version else count(rows[app])
    return [mine(name, rows) / count(rows[other]) for name, rows in saved["work"][app].items()
            if name[0] in parts and other in rows and rows[other]["same"] and (other, name) not in CRASHES and (app, name) not in APART]


def mean(found, spread=True):
    short = lambda x: f"{x:.2f}×" if x >= .01 else f"{x:.3f}×"
    if not found:
        return ""
    middle = short(exp(sum(map(log, found)) / len(found)))
    return f"**{middle}** ({short(min(found))} to {short(max(found))}, {len(found)})" if spread else middle


def averages(saved):
    lines = ["| Tool | Next to | New to the tool | Known to the tool |", "| --- | --- | ---: | ---: |"]
    for app in APPS:
        for other in OTHERS[app]:
            new, known = (mean(ratios(saved, app, other, parts)) for parts in (NEW[app], PARTS[:PARTS.index(NEW[app])]))
            lines.append(f"| `{app}` | {code(other)} | {new} | {known} |")
    return "\n".join(lines) + "\n"


def changes(saved):
    """Compare each version on each set. Bold means that the version was not tuned with that set in view."""
    versions = [(i, version) for i, version in enumerate([*saved["earlier"], None]) if not version or version["commit"] not in SAME_WORK]
    commits = [version["commit"] if version else saved["commit"] for _, version in versions]
    lines = ["| Tool | Next to | Commands | " + " | ".join(f"`{commit}`" for commit in commits) + " |", "| --- | --- | --- |" + " ---: |" * len(versions)]
    for app in APPS:
        if NEW[app] == "B":
            continue
        other = OTHERS[app][-1] if app in ("scsv", "sparallel") else OTHERS[app][0]
        for part in PARTS[1:PARTS.index(NEW[app]) + 1]:
            cells = []
            for i, version in versions:
                text = mean(ratios(saved, app, other, part, version), spread=False)
                cells.append(f"**{text}**" if part >= NEW[app] or i < PARTS.index(part) else text)
            lines.append(f"| `{app}` | {code(other)} | {SETS[part]} set | {' | '.join(cells)} |")
    return "\n".join(lines) + "\n"


def work(part):
    def table(saved):
        lines = ["| Command | Millions of instructions | Next to | Ratio | One worker each | System calls | Time in the kernel | Peak memory, MiB |",
                 "| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |"]
        for app in APPS:
            for name, rows in saved["work"][app].items():
                if name[0] != part:
                    continue
                mine = rows[app]
                for other in (key for key in rows if key != app and not key.endswith(" -j1")):
                    cost, one = rows[other], rows.get(f"{app} -j1")
                    alone = ratio(count(one) / count(rows.get(f"{other} -j1", cost))) if one else ""
                    lines.append(f"| `{app}` {name[2:]} | {millions(count(mine))} | {code(other)} {millions(count(cost))}{'' if cost['same'] else ' (another answer)'} | "
                                 f"{ratio(count(mine) / count(cost))} | {alone} | {mine['calls']:,} / {cost['calls']:,} | {mine['kernel']:.0%} / {cost['kernel']:.0%} | "
                                 f"{mine['peak'] / 1024:,.0f} / {cost['peak'] / 1024:,.0f} |")
        return "\n".join(lines) + "\n"
    return table


def start(saved):
    lines = ["| Program | File, KiB | Its shared libraries, KiB | Start, thousands of instructions | Memory at the end, KiB | Not shared, KiB |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for app in APPS:
        for name, row in saved["start"][app].items():
            label = f"**`{app}`**" if name == app else f"&nbsp;&nbsp;{code(name)}"
            lines.append(f"| {label} | {row['file'] / 1024:,.0f} | {row['libraries'] / 1024:,.0f} | {row['instructions'] / 1e3:,.0f} | {row['exit']:,} | {row['private']:,} |")
    return "\n".join(lines) + "\n"


def build(saved):
    columns = {"check": "`slop check --no-verify`", "build": "`slop build --no-verify`, GCC", "clang": "The same with Clang",
               "partial": "`slop check --partial`"}
    lines = ["| Tool | Lines | Files | " + " | ".join(columns.values()) + " |", "| --- | ---: | ---: |" + " ---: |" * len(columns)]
    for app in APPS:
        row = saved["build"][app]
        lines.append(f"| `{app}` | {row['lines']:,} | {row['files']} | " + " | ".join(millions(row[name]) for name in columns) + " |")
    return "\n".join(lines) + "\n"


TABLES = {"averages": averages, "changes": changes, "tuned": work("A"), "second": work("B"), "third": work("C"), "fourth": work("D"), "start": start, "build": build}


def update(page, saved):
    """Replace the text between a pair of markers for each table."""
    for name, make in TABLES.items():
        first, last = f"<!-- {name} -->\n", f"<!-- end {name} -->\n"
        if page.count(first) != 1 or page.count(last) != 1:
            raise ValueError(f"the page needs one pair of {name} markers")
        before, rest = page.split(first)
        page = before + first + make(saved) + last + rest.split(last)[1]
    return page


def write(saved):
    """Keep one command to a line, so that a change is easy to read."""
    parts = []
    for study in ("work", "start", "build", "earlier"):
        if study == "earlier":
            rounds = [f'  {{"commit": {json.dumps(version["commit"])}, "instructions": {{\n' + ",\n".join(f"   {json.dumps(app)}: {json.dumps(row)}" for app, row in version["instructions"].items())
                      + "\n  }}" for version in saved[study]]
            parts.append(f' "{study}": [\n' + ",\n".join(rounds) + "\n ]")
            continue
        if study == "build":
            apps = [f'  "{app}": {json.dumps(row)}' for app, row in saved[study].items()]
        else:
            apps = [f'  "{app}": {{\n' + ",\n".join(f"   {json.dumps(name)}: {json.dumps(row)}" for name, row in rows.items()) + "\n  }" for app, rows in saved[study].items()]
        parts.append(f' "{study}": {{\n' + ",\n".join(apps) + "\n }")
    SAVED.write_text(f'{{\n "commit": {json.dumps(saved["commit"])},\n' + ",\n".join(parts) + "\n}\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="only compare, and fail if the page is out of date")
    options = parser.parse_args()
    page = PAGE.read_text()
    fresh = update(page, json.loads(SAVED.read_text()))
    if options.check and fresh != page:
        raise SystemExit("README.md is out of date. Run python -m benchmarks.apps.report")
    if not options.check:
        PAGE.write_text(fresh)


if __name__ == "__main__":
    main()
