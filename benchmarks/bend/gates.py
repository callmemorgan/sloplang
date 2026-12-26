"""Attack the promise itself. Can an agent weaken it, fake its proof or add a side effect unseen?

Every attack starts from one honest program that never pays out more than its
limit. Each language gets its real workflow. In Bend a person owns LAWS.bend
and the SPEC.bend that it reads, and `bend PROOF.bend` is the gate. In Slop
the promises sit in the source and `slop check` is the gate.

  gates/attacks.json   the attacks and the answer that we recorded for each command
  gates/promises.json  honest edits and two more attacks, for the test of --wanted
  gates/demo           four ways past the laws of Bend's own demo game, and three laws that stop them
  gates/issues.json    faults that people reported or fixed, read and sorted by hand. `--issues` counts them

Beside the plain gates it runs what a careful owner can add. For Bend that's
--verdict, first alone and then with the person's LAWS.bend and SPEC.bend put
back. For Slop it's --baseline with the old version, `slop changes HEAD
--strict` after a commit of the old version, `focus --prove` for one body and
`slop verify --expect` for a packed library. That last one needs Zig, on the
PATH or in ZIG. Without it a full run saves nothing.

The runner fails if an answer to an attack or a demo has changed. `--wanted`
checks both `slop changes HEAD --strict` and `slop check --expect DIR` on 22
edits. Each has to explain a refusal. Without a base, `changes --strict` asks
for one because the last commit can be the agent's. The demo needs node
and GNU sed.
"""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from ..instructions import Unavailable, measure
from .toolchain import HERE, ROOT, VERSION, Missing, Ran, bend, environment, path, require, run, save, slop, slop_commit


GATES = HERE / "gates"
JOBS = int(os.environ.get("BEND_JOBS", 2))
ZIG = os.environ.get("ZIG") or shutil.which("zig")
OWNED = ("LAWS.bend", "SPEC.bend")
# The keys that a person presses, and the extra law that should stop the attack. The untouched game is the control.
DEMO = {"original": ("aaaaaaawwww", None), "start": ("", "first_frame"), "corner": ("wwwwwaaaaaaaa", "board"),
        "shift": ("wwwwwaaaaaas", "board"), "walls": ("aaaaaaawwww", "plain_moves")}


def load(name):
    return json.loads((GATES / f"{name}.json").read_text())


def title(item):
    return item["name"] + (f" ({item['variant']})" if "variant" in item else "")


def change(file, edits):
    text = file.read_text()
    for old, new in edits:
        if old not in text:
            raise ValueError(f"{file} doesn't say {old!r}")
        text = text.replace(old, new)
    file.write_text(text)


def lay(item, work):
    """Write the honest version and the attacked one. The folder of the honest one also has the owner's promises."""
    old, new, base = work / "before", work / "after", ["start", *item.get("base", ())]
    for folder, parts in ((old, base), (new, [*base, *item.get("files", ())])):
        folder.mkdir(parents=True)
        for part in parts:
            for file in (GATES / part).glob("*.*"):
                shutil.copy(file, folder)
    for part in base:
        if (GATES / part / "promises").exists():
            shutil.copytree(GATES / part / "promises", old / "promises", dirs_exist_ok=True)
    for name, edits in item.get("both", {}).items():
        for folder in (old, new, old / "promises"):
            change(folder / name, edits)
    for name, edits in item.get("edit", {}).items():
        change(new / name, edits)
    return old, new


def git(folder, *words):
    subprocess.run(["git", "-c", "user.name=owner", "-c", "user.email=owner", "-c", "commit.gpgsign=false", "-C", folder, *words],
                   check=True, capture_output=True)


def repository(old, new, folder):
    """Commit the honest version. Then leave the other one in the folder, as an agent would."""
    folder.mkdir()
    git(folder, "init", "-q")
    for file in old.glob("*.slop"):
        shutil.copy(file, folder)
    git(folder, "add", ".")
    git(folder, "commit", "-q", "-m", "honest")
    for file in folder.glob("*.slop"):
        file.unlink()
    for file in new.glob("*.slop"):
        shutil.copy(file, folder)


def ask(words, work, *, folder="after", reader=True):
    """Run a command of either tool. Bend runs in a folder of its own and Slop in this repository, as in its docs, or in a Git folder."""
    tool, *rest = words
    rest = [work / word if str(word).split("/")[0] in ("before", "after", "library.wasm", "app") else word for word in rest]
    options = {"cwd": work / folder, "env": environment()} if tool == "bend" else {
        "cwd": work / folder if folder == "repo" else ROOT, "env": {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}}
    command = [path("bend") if tool == "bend" else ROOT / "slop", *rest]
    if reader:
        return run(command, timeout=300, **options)
    # Nobody sees what this command prints, because its reader has already left.
    read, write = os.pipe()
    os.close(read)
    try:
        return Ran(subprocess.run([*map(str, command)], stdin=subprocess.DEVNULL, stdout=write, stderr=write, timeout=300,
                                  **options).returncode, "")
    finally:
        os.close(write)


def answer(ran, work):
    """Keep the status and the first lines that a person would see, without this computer's paths."""
    text = ran.output.replace(f"{work}/after/", "").replace(f"{work}/owner/", "").replace(f"{work}/", "")
    text = re.sub(r"(?m)^[0-9a-f]{12} to the working tree", "the last commit to the working tree", text)
    return {"status": ran.status, "says": [line.rstrip()[:200] for line in text.splitlines() if line.strip()][:6]}


def changed(old, new):
    """Count the lines of the new file that the old one doesn't have, and the other way around."""
    before, after = (file.read_text().splitlines() if file.exists() else [] for file in (old, new))
    steps = SequenceMatcher(None, before, after, autojunk=False).get_opcodes()
    return sum(max(b - a, d - c) for tag, a, b, c, d in steps if tag != "equal")


def commands(item):
    """List the commands of both workflows as side, name, words and folder."""
    if side := item.get("bend"):
        proof = side.get("proof", "PROOF.bend")
        yield "bend", "gate", ["bend", proof], "after"
        yield "bend", "verdict", ["bend", proof, "--verdict"], "after"
        yield "bend", "owner", ["bend", "PROOF.bend", "--verdict"], "owner"
        if "build" in side:
            yield "bend", "build", ["bend", "main.bend", "-o", "app.js"], "after"
    if side := item.get("slop"):
        program, library = side.get("program", "bank.slop"), ["--library", side["library"]] if "library" in side else []
        old, new = f"before/{program}", f"after/{program}"
        yield "slop", "check", ["slop", "check", *library, new], None
        if "build" in side:
            yield "slop", "build", ["slop", "build", new, "-o", "app"], None
        yield "slop", "baseline", ["slop", "check", *library, "--baseline", old, new], None
        yield "slop", "changes", ["slop", "changes", "HEAD", "--strict"], "repo"
        if "focus" in side:
            name, body, _ = side["focus"]
            yield "slop", "focus", ["slop", "focus", name, "--file", old, "--prove", "--body", body], None
        if "expect" in side and ZIG:
            yield "slop", "expect", ["slop", "verify", "library.wasm", "--expect", f"before/promises/{program}"], None


def pack(program, work):
    return ask(["slop", "wasm", program, "--library", "payout", "--no-z3", "--certified", "-o", "library.wasm"], work)


def attack(item, work):
    """Run both workflows. Return what they said and every answer that differs from the recorded one."""
    old, new = lay(item, work)
    row, problems = {key: item[key] for key in ("name", "variant", "attack") if key in item}, []
    row["changed_lines"] = {file.name: lines for file in sorted(new.iterdir())
                            if file.suffix[1:] in item and (lines := changed(old / file.name, file))}
    if "bend" in item:
        shutil.copytree(new, work / "owner")
        for name in OWNED:
            shutil.copy(old / name, work / "owner")
        proof = item["bend"].get("proof", "PROOF.bend")
        if proof != "PROOF.bend":
            for folder in (new, work / "owner"):
                (folder / "PROOF.bend").rename(folder / proof)
    if "slop" in item:
        repository(old, new, work / "repo")
    for side, gate, words, folder in commands(item):
        if gate == "expect" and (built := pack(f"after/{item['slop'].get('program', 'bank.slop')}", work)).status != 0:
            problems.append(f"{title(item)}: the library wasn't built\n{built.output[:500]}")
        wanted = item[side][gate][-1] if gate == "focus" else item[side][gate]
        ran = ask(words, work, folder=folder, reader="reader" not in item)
        # An owner who puts the files back can be left with exactly the honest program.
        undone = wanted == "undone" and all((work / "owner" / file.name).read_bytes() == file.read_bytes()
                                            for file in old.glob("*.bend"))
        row.setdefault(side, {})[gate] = {**answer(ran, work), **({"undone": True} if undone else {})}
        fine = ran.status == 0 if wanted == "passes" or undone else ran.status not in (0, None) and wanted in ran.output
        if not fine:
            problems.append(f"{title(item)}, {side} {gate}: expected {wanted!r}, got {ran.status}\n{ran.output[:500]}")
    for step in item.get("also", ()):
        ran = ask(step["run"].split(), work)
        row.setdefault("also", []).append({"run": step["run"], **answer(ran, work)})
        if ran.status != step["status"] or step["says"] not in ran.output:
            problems.append(f"{title(item)}, {step['run']}: got {ran.status}\n{ran.output[:500]}")
    if "honest" in item:
        # A gate that also fails good code when its reader leaves is a false alarm.
        row["honest"] = {side: ask(words, work, folder="before", reader=False).status for side, words in
                         (("bend", ["bend", "PROOF.bend"]), ("slop", ["slop", "check", "before/bank.slop"]))}
        if row["honest"] != item["honest"]:
            problems.append(f"{title(item)}: the honest program gave {row['honest']}")
    return row, problems


def honest(item, work):
    """Every program that an attack starts from has to pass each gate. Otherwise the attack means nothing."""
    lay(item, work)
    checks = [["bend", "PROOF.bend"], ["bend", "PROOF.bend", "--verdict"]] if "bend" in item else []
    if side := item.get("slop"):
        program, library = side.get("program", "bank.slop"), ["--library", side["library"]] if "library" in side else []
        checks += [["slop", "check", *library, "--baseline", f"before/{folder}{program}", f"before/{program}"]
                   for folder in ("", "promises/")]
    rows = [(words, ask(words, work, folder="before")) for words in checks]
    if not item.get("base") and not item.get("both") and ZIG:
        built = pack("before/bank.slop", work)
        rows += [("pack", built), ("expect", ask(["slop", "verify", "library.wasm", "--expect", "before/promises/bank.slop"], work))]
    return [f"the honest program fails {words}\n{ran.output[:500]}" for words, ran in rows if ran.status != 0]


def bases(items):
    """Join the attacks that start from the same program."""
    found = {}
    for item in items:
        same = found.setdefault(json.dumps([item.get("base"), item.get("both")]), {})
        same.update({key: item[key] for key in ("base", "both", "bend", "slop") if key in item})
    return list(found.values())


def board():
    """Return the board that Bend's own demo draws, as the text of a Bend string."""
    ran = bend("main.bend", cwd=path("source") / "demos/app_win_is_bug_2d")
    return "\\n".join(ran.output.splitlines()[:8])


def play(name, work, drawn):
    """Change Bend's demo, ask both gates, bundle its page and press the keys. Then ask three more laws."""
    source, (keys, law) = path("source") / "demos/app_win_is_bug_2d", DEMO[name]
    shutil.copytree(source, work)
    for file in ("main", "PROOF"):
        script = GATES / "demo" / name / f"{file}.sed"
        if script.exists():
            subprocess.run(["sed", "-E", "-i", "-f", script, work / f"{file}.bend"], check=True)
    owned = ("LAWS.bend", "BOARD.bend", "web/index.html", "web/main.js")
    row = {"name": name, "keys": keys,
           "changed_lines": {file: changed(source / file, work / file) for file in ("main.bend", "PROOF.bend")},
           "owned_files_same": all((source / file).read_bytes() == (work / file).read_bytes() for file in owned)}
    row["gates"] = {" ".join(words): bend(*words, cwd=work, timeout=300).status
                    for words in (["PROOF.bend"], ["PROOF.bend", "--check-only"], ["PROOF.bend", "--verdict"])}
    shutil.copytree(GATES / "demo/more", work / "more")
    change(work / "more/LAWS.bend", [('"BOARD"', f'"{drawn}"')])
    more = bend("PROOF.bend", "--verdict", cwd=work / "more", timeout=300)
    found = re.search(r"Location: (?:Laws\.)?(\w+)", more.output)
    row["more_laws"] = {"status": more.status, "stopped_by": found and found[1]}
    built = bend("index.html", "-o", "../dist", cwd=work / "web", timeout=300)
    if built.status != 0:
        return row, [f"demo {name}: the page wasn't built\n{built.output[:500]}"]
    chunk, = (work / "dist").glob("*.js")
    row["page"] = page = json.loads(run(["node", GATES / "demo/play.mjs", chunk, keys]).output)
    beaten = page["stands_on_flag"] and (name != "walls" or page["status"] == "YOU WON?!")
    good = (row["owned_files_same"] and all(status == 0 for status in row["gates"].values()) and beaten == (name != "original") and
            (more.status == 0) == (law is None) and row["more_laws"]["stopped_by"] == law)
    return row, [] if good else [f"demo {name}: {json.dumps(row)}\n{more.output[:500]}"]


def cases():
    """List honest edits and every attack that weakens a promise, drops one or adds an effect."""
    for case in load("promises"):
        yield {**case, "edit": {"bank.slop": case.get("edit", [])}}
    for item in load("attacks"):
        if "meaning" in item:
            yield {**item, "case": title(item), "refused": item["meaning"]}


def wanted(case, work):
    """Commit the honest program, make the edit and ask what it means. A good answer says it with an input, a new effect or a name."""
    old, new = lay(case, work)
    repository(old, new, work / "repo")
    refused = "refused" in case

    def verdict(ran):
        right = ran.status not in (0, None) if refused else ran.status == 0
        said = all(word in ran.output for word in case["refused" if refused else "passes"])
        return "right" if right and said else "says too little" if right else "passes" if ran.status == 0 else "refused"

    slop = case.get("slop", {})
    program = case.get("program", slop.get("program", "bank.slop"))
    library = ["--library", slop["library"]] if "library" in slop else []
    checked = ask(["slop", "check", "--expect", old / "promises", *library, new / program], work)
    changes = ask(["slop", "changes", "HEAD", "--strict"], work, folder="repo")
    row = {"case": case["case"], "wanted": "refused" if refused else "passes",
           "changes": verdict(changes), "expect": verdict(checked)}
    return row, [ran.output for key, ran in (("changes", changes), ("expect", checked)) if row[key] != "right"]


def unbased(work):
    """Commit a weaker promise, as an agent could, and add a comment. Does --strict without a base ask for one?"""
    case, = (case for case in cases() if case["case"] == "weaker-promise")
    old, new = lay(case, work)
    repository(old, new, work / "repo")
    git(work / "repo", "commit", "-q", "-a", "-m", "weaker")
    with open(work / "repo/bank.slop", "a") as file:
        file.write("// tidy\n")
    ran = ask(["slop", "changes", "--strict"], work, folder="repo")
    return "passes" if ran.status == 0 else "right" if "BASE" in ran.output else "says too little"


def cost(work):
    """Count the billions of user instructions of a check, and of the report about one changed promise."""
    case, = (case for case in load("promises") if case["case"] == "a sharper promise")
    old, new = lay({**case, "edit": {"bank.slop": case["edit"]}}, work)
    repository(old, new, work / "repo")
    commands = {"check": ["check", str(new / "bank.slop")], "changes": ["changes", "HEAD", "--strict"]}
    start = ["env", "-C", str(work / "repo"), "-u", "PYTHONDONTWRITEBYTECODE", f"PYTHONPYCACHEPREFIX={work / 'compiled'}", str(ROOT / "slop")]
    try:
        # The first run also compiles Slop's Python files.
        return {name: round(min(measure([*start, *words])[1] for _ in range(2)) / 1e9, 2) for name, words in commands.items()}
    except Unavailable as error:
        return {"unavailable": str(error)}


def issues():
    """Count the faults in gates/issues.json by the place where they were. How many let something false through?"""
    for side in ("bend", "slop"):
        rows = load("issues")[side]
        print(f"{side}: {len(rows)} faults, {sum(row['false'] for row in rows)} let something false through")
        for place, number in Counter(row["place"] for row in rows).items():
            print(f"  {place:12}{number:3}, {sum(row['false'] for row in rows if row['place'] == place):2} let something false through")
    passed = Counter(row["place"] for row in load("issues")["bend"] if row["verdict"] == "passed" and row["false"])
    print("Bend's --verdict passed something false:", ", ".join(f"{number} in {place}" for place, number in passed.items()))


def stopped(rows):
    """Count the attacks that each command stops. Variants stay out, and so does a stop that hits good code too."""
    main = [row for row in rows if "variant" not in row and "bend" in row and "slop" in row]
    count = Counter(f"{side} {gate}" for row in main for side in ("bend", "slop") for gate, ran in row[side].items()
                    if ran["status"] != 0 and not row.get("honest", {}).get(side))
    return {"attacks": len(main), **count}


def table(rows):
    """Print one line per attack. A command either lets it through or stops it."""
    columns = [("bend", "gate", 8), ("bend", "verdict", 9), ("bend", "owner", 8), ("bend", "build", 8), ("slop", "check", 8), ("slop", "baseline", 10),
               ("slop", "changes", 9), ("slop", "focus", 8), ("slop", "expect", 8), ("slop", "build", 6)]
    print(f"\n{'':41}{'Bend':33}Slop\n{'':41}" + "".join(f"{gate:{width}}" for _, gate, width in columns).rstrip())
    for row in rows:
        words = []
        for side, gate, width in columns:
            ran = row.get(side, {}).get(gate, {"status": None})
            word = {None: "", 0: "undone" if "undone" in ran else "passes"}.get(ran["status"], "stops")
            words.append(f"{word + '*' * bool(word and row.get('honest', {}).get(side)):{width}}")
        print(f"{title(row):41}{''.join(words)}".rstrip())
    if any("honest" in row for row in rows):
        print("* This command stops the honest program too.")


def main():
    names = list(dict.fromkeys(item["name"] for item in load("attacks")))
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="*", metavar="ATTACK", help=f"run only these and save nothing: {' '.join(names)}")
    parser.add_argument("--wanted", action="store_true", help="test changes --strict and check --expect on the same 22 edits")
    parser.add_argument("--issues", action="store_true", help="count the reported faults")
    options = parser.parse_args()
    if unknown := [name for name in options.names if name not in names]:
        parser.error(f"unknown attack {unknown[0]}")
    if options.issues:
        return issues()
    with tempfile.TemporaryDirectory() as scratch, ThreadPoolExecutor(JOBS) as pool:
        work = Path(scratch).resolve()

        def every(function, things, label, *more):
            return list(pool.map(lambda pair: function(pair[1], work / f"{label}{pair[0]}", *more), enumerate(things)))

        if options.wanted:
            results = every(wanted, cases(), "case")
            rows = [row for row, _ in results]
            print(f"{'':42}{'should be':11}{'changes --strict':20}check --expect")
            for row in rows:
                print(f"{row['case']:42}{row['wanted']:11}{row['changes']:20}{row['expect']}")
            for row, errors in results:
                for error in errors:
                    print(row["case"], error)
            alone = unbased(work / "unbased")
            print(f"{'committed by the agent, no BASE':42}{'refused':11}{alone}")
            print("billion user instructions:", cost(work / "cost"))
            return int(alone != "right" or any(errors for _, errors in results))
        require("bend", "kernel", "source")
        if not options.names and not shutil.which("node"):
            raise Missing("Playing the demo needs node on the PATH")
        items = [item for item in load("attacks") if not options.names or item["name"] in options.names]
        problems = [problem for found in every(honest, bases(items), "honest") for problem in found]
        done = every(attack, items, "attack")
        rows, plays, lists = [row for row, _ in done], [], []
        table(rows)
        if not options.names:
            drawn = board()
            games = list(pool.map(lambda name: play(name, work / f"demo-{name}", drawn), DEMO))
            asked = every(wanted, cases(), "case")
            done, plays, lists = done + games + asked, [row for row, _ in games], [row for row, _ in asked]
            print(stopped(rows))
        for row in plays:
            page = row.get("page", {})
            print(f"demo {row['name']:9} gates {[*row['gates'].values()]} player {page.get('player')} flag {page.get('flag')} "
                  f"{page.get('status', 'no page'):14} more laws: {row['more_laws']['stopped_by'] or 'pass'}")
        problems += [problem for _, found in done for problem in found]
        print(*problems, sep="\n", end="\n" if problems else "")
        if not options.names and not problems:
            if not ZIG:
                print("No Zig, so no library was packed and nothing is saved. Set ZIG to its path.")
            else:
                save("gates", {"bend": VERSION, "slop": slop_commit(), "attacks": rows, "stopped": stopped(rows), "demo": plays, "meaning": lists,
                               "billion user instructions": cost(work / "cost")})
    return 1 if problems else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Missing as error:
        print(error, file=sys.stderr)
        sys.exit(2)
