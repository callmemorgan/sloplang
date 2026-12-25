"""Plant bugs in proven programs and edit them harmlessly. What does each proof say?

Eight small tasks have a program and a proof in Bend and in Slop. The task.toml in
each folder of pairs/ has four bugs and four edits that keep every result. The
runner makes one change at a time and asks the gates. A proof that breaks on a
harmless edit has a repair next to that edit, which is checked too.

The first versions and these 64 changes were written before any proof met a change.
The files in the folders named sturdy came later. They are meant to survive the
edits, so they show what is possible and what it costs. The three edits under
[[later]] change a loop. They came after the first run, which had none of that kind.

Bugs and edits have to be what they say, so every program also runs on every
combination of a few small inputs, before and after each change.

--slop and --no-z3 need no Bend.
"""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from functools import cache
from itertools import product
import json
import os
from pathlib import Path
import re
import shutil
from statistics import median
import sys
import tempfile
import tomllib

import tiktoken

from .toolchain import HERE, VERSION, Missing, bend, require, save, saved, slop, slop_commit


FOLDER = HERE / "pairs"
TASKS = ("clamp", "transfer", "find", "cap", "sorted", "largest", "pages", "insert")
VERSIONS = {"bend": "main.bend", "sturdy bend": "main.bend", "slop": "{}.slop", "sturdy slop": "{}.slop"}
JOBS = int(os.environ.get("BEND_JOBS", 2))
CLAUSES = dict(requires="promise", ensures="promise", invariant="proof", decreases="proof", prove="proof", ghost="proof")
# In Slop these two edits aren't finished yet. A caller knows a private function by its contract, and invariants need the new name.
UNFINISHED = ("extract a helper", "rename a variable")


@cache
def encoder():
    return tiktoken.get_encoding("o200k_base").encode_ordinary


def count(text):
    return len(encoder()(text))


def change(text, pairs):
    """Replace each old text by the new one after it. A single text is the whole new file."""
    if len(pairs) == 1:
        return pairs[0]
    for old, new in zip(pairs[::2], pairs[1::2], strict=True):
        if text.count(old) != 1:
            raise ValueError(f"the old text matches {text.count(old)} times:\n{old}")
        text = text.replace(old, new)
    return text


def inputs(spec):
    """Return every valid combination of the small numbers and short lists that the task names."""
    names = [name for name in spec if name not in ("valid", "bend", "slop")]
    choices = [range(size) if isinstance(size, int) else
               [list(xs) for length in range(size[0] + 1) for xs in product(range(size[1]), repeat=length)]
               for size in map(spec.get, names)]
    return [case for case in product(*choices) if eval(spec.get("valid", "True"), {}, dict(zip(names, case)))]


def lay(name, version, work):
    """Copy a version of a task and return its program. The second one replaces some files of the first."""
    for folder in ("", "sturdy")[:1 + version.startswith("sturdy")]:
        for file in (FOLDER / name / folder).glob("*.*"):
            shutil.copy(file, work)
    return work / VERSIONS[version].format(name)


def run_bend(name, work, spec, cases):
    def value(item):
        return f"{item}n" if isinstance(item, int) else f"[{', '.join(map(value, item))}]"
    rows = ", ".join(f"row({', '.join(map(value, case))})" for case in cases)
    (work / "run.bend").write_text(f"import Base\nimport ./main.bend as P\n\n{spec['bend'].strip()}\n\n"
                                   f"def main() -> +List<+List<Nat>>:\n  [{rows}]\n")
    ran = bend("run.bend", cwd=work)
    if ran.status != 0:
        raise ValueError(f"{name} doesn't run in Bend\n{ran.output}")
    return json.loads(ran.output.replace("n", ""))


def run_slop(name, work, spec, cases):
    scalars = sum(isinstance(item, int) for item in cases[0])
    arguments = [f"n[{i}]" for i in range(scalars)] + ["mut xs" if "mut xs" in spec["slop"] else "xs"] * (len(cases[0]) - scalars)
    driver = (FOLDER / "driver.txt").read_text()
    (work / "run.slop").write_text(driver.format(name=name, row=spec["slop"].strip(), scalars=scalars, arguments=",".join(arguments)))
    lines = "".join(" ".join(str(n) for item in case for n in (item if isinstance(item, list) else [item])) + "\n" for case in cases)
    ran = slop("run", "--no-verify", "--root", work, work / "run.slop", stdin=lines)
    if ran.status != 0 and "Slop runtime error: " not in ran.output:
        raise ValueError(f"{name} doesn't run in Slop\n{ran.output}")
    return [list(map(int, line.split())) for line in ran.output.splitlines()] if ran.status == 0 else "stops"


def bare(text):
    return "\n".join(line for line in text.splitlines() if line.strip() and not line.strip().startswith(("#", "//", "import ")))


def parts(text):
    """Sort the lines of a Slop file into program, promise and proof. A clause goes on while its lines are indented further."""
    found, part, depth = {"program": [], "promise": [], "proof": []}, "program", 0
    for line in bare(text).splitlines():
        indent = len(line) - len(line.lstrip())
        if part == "program" or indent <= depth:
            part, depth = CLAUSES.get(line.split()[0], "program"), indent
        if part != "program" and line.endswith(" {"):
            found["program"].append("{")
            line = line[:-2]
        found[part].append(line)
    return {part: "\n".join(lines) for part, lines in found.items()}


def facts(proof):
    """Split a Bend proof. What names neither the program nor its laws is a fact about numbers, fit for a library."""
    names = "|".join([*re.findall(r" as (\w+)$", proof, re.M), "given"])
    blocks = [(bool(re.search(rf"\b({names})\b", block)), block) for block in re.split(r"\n(?=def )", bare(proof))]
    return ["\n".join(block for mine, block in blocks if mine == want) for want in (False, True)]


def sizes(name, version):
    with tempfile.TemporaryDirectory(prefix="pairs-") as work:
        program = lay(name, version, Path(work)).read_text()
        if version.endswith("slop"):
            return {part: count(lines) for part, lines in parts(program).items()}
        text = {file.name: file.read_text() for file in Path(work).iterdir()}
    return {"program": count(bare(program)), "promise": count(bare(text["LAWS.bend"] + text.get("SPEC.bend", ""))),
            "proof": count(bare(text["PROOF.bend"]))}


def difference(old, new):
    a, b = encoder()(old), encoder()(new)
    steps = [step for step in SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if step[0] != "equal"]
    return {"tokens removed": sum(j - i for _, i, j, _, _ in steps), "added": sum(l - k for _, _, _, k, l in steps)}


def finished(ran):
    """A check that ran out of time has said nothing about the program."""
    if ran.status is None:
        raise ValueError(f"a check took too long\n{ran.output}")
    return ran


def gate(version, name, work, flags=()):
    ran = finished(bend("PROOF.bend", "--verdict", cwd=work, timeout=900) if version.endswith("bend") else
                   slop("check", *flags, "--root", work, "--library", name, work / f"{name}.slop", timeout=900))
    return ran.status == 0, ran.output.replace(f"{work}/", "")


def replay(name, work, message):
    """What does Slop's program do on the input that the message shows?"""
    call = re.search(rf"^{name}\((.*)\)$", message, re.M)
    if not call:
        return "none"
    given = "{" + re.sub(r"(^|, )(\w+)=", r'\1"\2": ', call[1]) + "}"
    ran = slop("fuzz", work / f"{name}.slop", name, "--root", work, "--input", given)
    return ("stops the program" if "the program stopped" in ran.output else
            "breaks a promise" if f"{name}: FAILED" in ran.output else "is fine" if ran.status == 0 else ran.output)


def repair(version, name, work, item, pairs):
    """Check the repair in the task file. It must not change the program or drop a promise."""
    file = work / ("PROOF.bend" if version.endswith("bend") else f"{name}.slop")
    old = file.read_text()
    new = change(old, pairs)
    file.write_text(new)
    passes, message = gate(version, name, work)
    if not passes:
        raise ValueError(f"{name}: the {version} repair of {item['name']} fails\n{message}")
    if version.endswith("bend"):
        return dict(zip(("facts about numbers", "the rest"), map(difference, facts(old), facts(new))))
    was, now = parts(old), parts(new)
    if was["program"].split() != now["program"].split() or was["promise"] not in now["promise"]:
        raise ValueError(f"{name}: the {version} repair of {item['name']} changes more than the proof")
    if "rename_slop" in item:
        before, after, at = item["rename_slop"].split()
        slop("rename", before, after, "--file", lay(name, version, work), "--at", at, "--root", work)
    return {"annotations": difference(bare(old), bare(new)), "slop rename does it": "rename_slop" in item and file.read_text() == new}


def attempt(name, spec, version, item=None, expected=None, flags=()):
    """Make one change in one version, or none. What do the program and the gate do?"""
    language, cases = version.split()[-1], inputs(spec["inputs"])
    with tempfile.TemporaryDirectory(prefix="pairs-") as folder:
        work = Path(folder)
        file = lay(name, version, work)
        if item:
            file.write_text(change(file.read_text(), item.get("sturdy", item["bend"]) if version == "sturdy bend" else item[language]))
        results = (run_bend if language == "bend" else run_slop)(name, work, spec["inputs"], cases)
        passes, message = gate(version, name, work, flags)
        if not item:
            if not passes or results == "stops":
                raise ValueError(f"{name}: {version} fails before any change\n{message}")
            return results
        wrong = results if results == "stops" else sum(a != b for a, b in zip(results, expected, strict=True))
        if (wrong == 0) != item["harmless"]:
            raise ValueError(f"{name}: {item['name']} in {version} is not what it says: {wrong} of {len(cases)} results change")
        row = {"other results": wrong, "passes": passes}
        if language == "slop":
            tried = slop("fuzz", file, name, "--root", work, "--runs", "200")
            row["fuzz"] = "fails" if f"{name}: FAILED" in tried.output else "finds nothing" if tried.status == 0 else tried.output
        if passes:
            return row
        row |= {"message": message, "message tokens": count(message)}
        if language == "slop":
            row |= {"shown input": replay(name, work, message), "doubted": "might never reach it" in message}
        pairs = item.get("repair_sturdy" if version == "sturdy bend" else f"repair_{language}")
        if item["harmless"] and pairs and not flags:
            row["repair"] = repair(version, name, work, item, pairs)
        return row


def added(repair):
    return sum(size["added"] for size in repair.values() if isinstance(size, dict))


def middle(values):
    return median(values) if values else None


def share(results):
    return f"{sum(results)} of {len(results)}"


def twins(bugs, edits):
    """Count the harmless edits that get a real bug's message, apart from the one line that quotes the changed program."""
    mine, theirs = ([(row["task"], re.sub(r"- expected : .*", "", result["message"])) for row, result in group if not result["passes"]]
                    for group in (edits, bugs))
    return sum(message in theirs for message in mine)


def summary(rows, version, flags):
    """Count what one version of the proofs does. Without a second version, the first one counts."""
    bugs, edits, loops = ([(row, row.get(version) or row[version.split()[-1]]) for row in rows if row["group"] == group]
                          for group in ("bug", "edit", "later"))
    broken = [result for _, result in edits if not result["passes"]]
    repairs = [result["repair"] for result in broken if "repair" in result]
    found = {"bugs caught": share([not result["passes"] for _, result in bugs]),
             "harmless edits that pass": share([result["passes"] for _, result in edits]),
             "by kind": {kind: share([result["passes"] for row, result in edits + loops if row["kind"] == kind])
                         for kind in dict.fromkeys(row["kind"] for row, _ in edits + loops)},
             "median message tokens": {"bug": middle([result["message tokens"] for _, result in bugs if "message" in result]),
                                       "harmless edit": middle([result["message tokens"] for result in broken])}}
    if not flags:
        ends = [result["passes"] or version.endswith("slop") and row["kind"] in UNFINISHED for row, result in edits]
        numbers = [size["facts about numbers"]["added"] for size in repairs if "facts about numbers" in size]
        found |= {"once they are finished": share(ends),
                  "repairs of the edits": {"number": len(repairs), "tokens added": sum(map(added, repairs)),
                                           "median": middle(list(map(added, repairs))), "facts about numbers": sum(numbers)},
                  "repairs of the loops": {row["change"]: added(result["repair"]) for row, result in loops if "repair" in result}}
    if version.endswith("bend"):
        return found | {"harmless edits with a bug's message": twins(bugs, edits)}
    for label, group in (("bugs", bugs), ("harmless edits", edits)):
        failed = [result for _, result in group if not result["passes"]]
        inputs = Counter(result["shown input"] for result in failed)
        found[f"input shown for {label}"] = {**inputs, "doubted": sum(result["doubted"] for result in failed)}
        found[f"fuzz on {label}"] = dict(Counter(result["fuzz"] for _, result in group))
    return found


def tools():
    """Name the versions behind the results."""
    solver = json.loads(slop("check", "--json", "--library", "clamp", FOLDER / "clamp/clamp.slop").output)["solver"]
    return {"bend": VERSION, "slop": slop_commit(), "z3": solver["z3"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tasks", nargs="*", choices=[[], *TASKS], metavar="TASK", help=f"any of {', '.join(TASKS)}, without saving")
    parser.add_argument("--messages", action="store_true", help="print every message")
    parser.add_argument("--check", action="store_true", help="compare with the saved results and don't save")
    parser.add_argument("--slop", action="store_true", help="run only Slop's half and don't save")
    parser.add_argument("--no-z3", action="store_true", help="prove only Slop's half, without Z3. Skips the repairs and doesn't save")
    options = parser.parse_args()
    half, flags = options.slop or options.no_z3, ["--no-z3"] * options.no_z3
    if options.check and (options.tasks or half):
        parser.error("--check compares a full run")
    if not half:
        require("bend", "kernel")
    versions = [version for version in VERSIONS if "slop" in version or not half]
    specs = {name: tomllib.loads((FOLDER / name / "task.toml").read_text()) for name in options.tasks or TASKS}
    pairs = [(name, version) for name in specs for version in versions
             if "sturdy" not in version or any((FOLDER / name / "sturdy").glob(f"*.{version.split()[-1]}"))]
    with ThreadPoolExecutor(JOBS) as pool:
        before = dict(zip(pairs, pool.map(lambda pair: attempt(pair[0], specs[pair[0]], pair[1], flags=flags), pairs)))
        if odd := [pair for pair in pairs if before[pair] != before[pair[0], "slop"]]:
            raise ValueError(f"other results than Slop's before any change: {odd}")
        rows, jobs = [], []
        for name, spec in specs.items():
            for group, item in [(group, item) for group in ("bug", "edit", "later") for item in spec.get(group, ())]:
                rows.append({"task": name, "change": item["name"], "kind": item["kind"], "group": group})
                item["harmless"] = group != "bug"
                jobs += [(rows[-1], version, pool.submit(attempt, name, spec, version, item, before[name, "slop"], flags))
                         for version in versions if (name, version) in before]
        for row, version, job in jobs:
            row[version] = found = job.result()
            if row["group"] != "bug" and version in ("bend", "slop") and not (found["passes"] or "repair" in found or flags):
                raise ValueError(f"{row['task']}: {row['change']} breaks the {version} proof and has no repair")
    found = {version: summary(rows, version, flags) for version in versions}
    if "bend" in versions:
        found["repairs of what breaks both first versions"] = {
            f"{row['task']}, {row['change']}": {side: added(row[side]["repair"]) for side in ("bend", "slop")}
            for row in rows if row["group"] != "bug" and not (row["bend"]["passes"] or row["slop"]["passes"])}
    tokens = {name: {"inputs": len(before[name, "slop"])} for name in specs}
    for name, version in before:
        tokens[name][version] = sizes(name, version)
    for row in rows:
        words = [f"{version} {'passes' if row[version]['passes'] else 'breaks'}" for version in versions if version in row]
        print(f"{row['task']:9}{row['group']:6}{row['change']:36}", *words)
        messages = [f"{version}\n{text}" for version in versions if version in row and (text := row[version].pop("message", ""))]
        print(*messages if options.messages else (), sep="\n", end="\n" if options.messages and messages else "")
    print(json.dumps({"tokens": tokens, "summary": found}, indent=1))
    if options.tasks or half:
        return 0
    data = {"summary": found, "tokens": tokens, "changes": rows}
    if options.check:
        old = {key: value for key, value in saved("pairs").items() if key in data}
        wrong = [f"{row['task']}, {row['change']}" for row in rows if row not in old["changes"]]
        print("as saved" if data == old else f"differs from the saved results: {', '.join(wrong) or 'summary or tokens'}")
        return int(data != old)
    save("pairs", {"versions": tools(), **data})
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Missing, ValueError) as error:
        sys.exit(str(error))
