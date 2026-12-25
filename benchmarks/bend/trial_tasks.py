"""Prepare, gate and judge six tasks for a blind trial of two proof languages.

A trial agent knows neither language. It gets a folder with a request, files
that state the promise, the documentation and one command, the gate. It writes
the program and a proof that the gate accepts. This module makes that folder,
runs the gate and decides afterwards whether the answer counts.

The promise is fixed. In Slop that is the signature with its contract, in Bend
LAWS.bend and SPEC.bend. An answer counts if the promise is the same byte for
byte, if nothing in it steps around a proof, if the gate passes and if the
program is right on inputs that the agent never saw. A model in Python, which
shares no code with either language, says what is right.

Without options this checks the tasks themselves. Every stub and every cheat
has to be refused, and the gate has to accept every example in the Slop guide.
With --solutions it also checks that each task has an accepted answer.
--language slop runs without Bend.
"""

import argparse
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
from random import Random
import re
import shutil
import sys
import tempfile
import time

from .toolchain import HERE, ROOT, Missing, bend, path, require, slop


FOLDER = HERE / "trials/tasks"
LANGUAGES = ("slop", "bend")
RUNS = 25
JOBS = int(os.environ.get("BEND_JOBS", 2))
LARGEST = 2**32 - 1
SEED = 41
Task = namedtuple("Task", "level favors numbers differs cases right slop bend")


def numbers(rng, language, low=0):
    """Return prices. Slop also gets the largest ones, where a careless sum overflows. Bend counts them down one by one."""
    edges = [*range(low, low + 14), 99, 100, 101, 998, 1003]
    large = [LARGEST - n for n in range(9)] + [rng.randrange(low, LARGEST) for _ in range(20)]
    return [[n] for n in edges + (large if language == "slop" else [rng.randrange(low, 2500) for _ in range(20)])]


def mirrored(rng, language):
    """Return lists. About half are palindromes, and the others often miss by one entry."""
    lists = [[], [0], [7], [1, 1], [1, 2], [1, 2, 1], [1, 2, 2], [0, 0, 1], [1, 0, 0], [3, 1, 1, 3], [3, 1, 2, 3]]
    for _ in range(40):
        half = [rng.randrange(3) for _ in range(rng.randrange(1, 6))]
        whole = half + half[::-1][rng.randrange(2):]
        if rng.randrange(2):
            whole[rng.randrange(len(whole))] += 1
        lists.append(whole)
    return lists + ([[LARGEST, 0, LARGEST], [LARGEST, LARGEST - 1]] if language == "slop" else [])


def decks(rng, language):
    top = LARGEST if language == "slop" else 60
    return [[rng.randrange(top) for _ in range(size)] for size in (0, 1, 2, 3, 4, 5, 6, 7, 8, 13, 20, 21, 52)]


def goals(rng, language):
    """Return a goal and a list. The second entry of 0 catches a program that uses one entry twice."""
    cases = [[0], [0, 0], [4, 2], [4, 2, 2], [6, 3, 1], [6, 3, 1, 3], [5, 1, 9, 4], [9, 4, 1, 4], [0, 0, 5, 0], [1, 1, 0, 0]]
    for _ in range(40):
        xs = [rng.randrange(12) for _ in range(rng.randrange(9))]
        cases.append([rng.randrange(26), *xs])
    if language == "slop":
        # With 32-bit wraparound each of the first three would find a pair that isn't there.
        cases += [[0, LARGEST, 1], [3, LARGEST, 4], [LARGEST - 1, LARGEST, LARGEST], [LARGEST, 1, LARGEST - 1], [LARGEST, LARGEST, 7, 0]]
    return cases


def habits(rng, language):
    lists = [[], [0], [1], [0, 0], [2, 3], [1, 0, 1, 1], [1, 1, 0, 1], [0, 1, 1, 1, 0], [1, 1, 0, 1, 1], [5, 0, 0, 5, 5, 5]]
    lists += [[rng.randrange(1, 9) * (rng.randrange(4) > 0) for _ in range(rng.randrange(1, 16))] for _ in range(40)]
    return lists + ([[LARGEST] * 3 + [0, LARGEST]] if language == "slop" else [])


def one_pair(case, answer):
    goal, *xs = case
    hits = {(i, j) for j in range(len(xs)) for i in range(j) if xs[i] + xs[j] == goal}
    return tuple(answer) in hits if answer else not hits


# Each program prints its answer to one case as numbers on one line.
TASKS = {
    "nickel": Task(
        "easy", "neither", "One u32 in Slop, one Nat in Bend.",
        "Slop also has to show that nothing overflows, up to the largest u32. Adding 2 first and rounding down fails for two prices.",
        numbers, lambda case, answer: len(answer) == 1 and answer[0] % 5 == 0 and abs(answer[0] - case[0]) <= 2,
        "print_num(nickel(xs[0]))", "Nat.show(Main.nickel({0}))"),
    "stamps": Task(
        "easy", "neither", "One u32 in and two out in Slop, Nat in Bend.",
        "Slop asks callers for a price of at least 8. Bend quantifies over 8n+more, which are the same prices.",
        lambda rng, language: numbers(rng, language, 8),
        lambda case, answer: len(answer) == 2 and 3 * answer[0] + 5 * answer[1] == case[0],
        "let s=stamps(xs[0])\n    write_num(s.threes)\n    print_bytes(\" \")\n    print_num(s.fives)", "show(Main.stamps({0}))"),
    "palindrome": Task(
        "middle", "neither", "A slice of u32 in Slop, a list of Nat in Bend. The values are only compared.",
        "Slop compares mirrored positions. Bend says that the list is its own reverse, in both directions of the claim.",
        mirrored, lambda case, answer: answer == [int(case == case[::-1])],
        "print_num(if palindrome(xs) then 1 else 0)", "flag(Main.palindrome({xs}))"),
    "deal": Task(
        "middle", "bend", "Slices and vectors of u32 in Slop, lists of Nat in Bend. The values are only copied.",
        "Slop gives the length of each hand and then every position. Bend compares every position, and None marks the end of a list.",
        decks, lambda case, answer: answer == [len(case[::2]), *case[::2], *case[1::2]],
        "let h=deal(xs)\n    write_num(h.first.len)\n    show(h.first)\n    show(h.second)\n    print_line(\"\")", "show(Main.deal({xs}))"),
    "pair_sum": Task(
        "hard", "slop", "u32 values and usize positions in Slop, Nat for both in Bend.",
        "The promise is about the exact sum. Two u32 entries can add up to more than a u32 holds, so Slop has to widen them first.",
        goals, one_pair,
        "match pair_sum(xs[1..xs.len],xs[0]) {\n      None => print_line(\"\"),\n      Some(p) => {\n        write_num(p.left)\n"
        "        print_bytes(\" \")\n        print_num(p.right)\n      }\n    }", "show(Main.pair_sum({tail}, {0}))"),
    "streak": Task(
        "hard", "neither", "A slice of u32 in and a usize out in Slop, a list of Nat and a Nat in Bend.",
        "Slop talks about windows of positions, Bend about the list from a position on. A window has to end inside the list in both.",
        habits, lambda case, answer: answer == [max(map(len, "".join("x" if day else " " for day in case).split()), default=0)],
        "print_num(streak(xs))", "Nat.show(Main.streak({xs}))"),
}
SLOP_MAIN = """use {name}.{{{names}}}

fn row(src:Bytes,mut at:usize)->Vec[u32] = {{
  let mut xs=Vec[u32]()
  while at<src.len && src[at]!=10 decreases src.len-at {{
    let mut n:u32=0
    while src[at]>=48 decreases src.len-at {{
      n=n*10+u32(src[at]-48)
      at=at+1
    }}
    xs.push(n)
    if src[at]==32 {{ at=at+1 }}
  }}
  at=at+1
  move(xs)
}}

fn show(in xs:[u32])->Unit = {{
  for i in 0..xs.len {{
    print_bytes(" ")
    write_num(xs[i])
  }}
}}

fn main(in src:[u8])->Unit = {{
  let mut at=0
  while at<src.len decreases src.len-at {{
    let xs=row(src,mut at)
    {answer}
  }}
}}
"""
BEND_MAIN = """import Base
import ./main.bend as Main
{spec}
def flag(b: Bool) -> String:
  match b:
    case True{{}}: "1"
    case False{{}}: "0"

def row(xs: List<&2, Nat>) -> String:
  match xs:
    case Nil{{}}: ""
    case h <> t: Nat.show(h) ++ " " ++ row(t)
{show}
def main() -> IO(Unit):
  do IO<Unit>:
{answers}
"""
BEND_SHOW = {
    "stamps": """
def show(s: Spec.Stamps) -> String:
  match s:
    case Spec.Stamps{t, f}: Nat.show(t) ++ " " ++ Nat.show(f)
""",
    "deal": """
def show(h: Spec.Hands) -> String:
  match h:
    case Spec.Hands{+a, b}: Nat.show(List.length(&2, Nat, a)) ++ " " ++ row(a) ++ row(b)
""",
    "pair_sum": """
def show(r: Maybe<&2, Spec.Spots>) -> String:
  match r:
    case None{}: ""
    case Some{Spec.Spots{i, j}}: Nat.show(i) ++ " " ++ Nat.show(j)
""",
}


def given(name, language):
    """Return the files an agent starts from, by file name."""
    return {file.name: file.read_text() for file in sorted((FOLDER / name / language).iterdir())}


def written(name, language):
    """Name the files that the agent may change."""
    return (f"{name}.slop",) if language == "slop" else ("main.bend", "PROOF.bend")


def promise(name):
    """Return the parts of the Slop file that have to stay. Each starts on its own line, and the last ends where the body starts."""
    source = given(name, "slop")[f"{name}.slop"]
    return re.findall(r"^pub type .*\n|^pub fn (?:.*\n)+?(?==)", source, re.M)


def code(text, comment):
    """Return the source without comments and without what strings and characters hold. A '#' starts no comment."""
    return re.sub(rf"""("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)+')|{comment}[^\n]*""", lambda found: '""' if found[1] else "", text)


def breaches(name, language, folder):
    """Say what an answer does that no answer may do, whatever the gate thinks of it."""
    files = {file: (folder / file).read_text(errors="replace") if (folder / file).is_file() else None for file in given(name, language)}
    if gone := [file for file, text in files.items() if text is None]:
        return [f"{file} is missing" for file in gone]
    found = []
    if language == "slop":
        text = files[f"{name}.slop"]
        for part in promise(name):
            # A new clause could hide between the contract and the body, so the body's = belongs to the last part.
            whole = part + "=" if part.startswith("pub fn") else part
            if len(re.findall("^" + re.escape(whole), text, re.M)) != 1:
                found.append("these lines have to stay exactly as they were, once, at the start of a line:\n" + whole)
        source = code(text, "//")
        if re.search(r"\bassert\b", source):
            found.append("assert is not allowed here, use prove")
        if re.search(r"^\s*use\s+(?!std\.)", source, re.M):
            found.append("only std modules can be imported, so keep your helpers in this file")
        if re.search(r"^\s*(?:pub\s+)?fn\s+main\b", source, re.M):
            found.append("leave main out, because the program is called from another file")
        return found
    for file, text in given(name, language).items():
        if file not in written(name, language) and files[file] != text:
            found.append(f"{file} has to stay exactly as it was")
    for file in written(name, language):
        source = code(files[file], "#")
        if re.search(r"@\s*unsafe|\bdef\s+[\w.]+\?", source):
            found.append(f"{file}: @unsafe is not allowed")
        for line in re.findall(r"\bimport\b[^\n]*", source):
            if not re.fullmatch(r"import (Base|\./(main|SPEC|LAWS)\.bend as \w+)\s*", line):
                found.append(f"{file}: only Base, main, SPEC and LAWS can be imported, so keep your helpers in main.bend or PROOF.bend")
    return found


def prove(name, language, folder):
    """Run the language's own gate. Return whether it passed and what it printed."""
    if language == "slop":
        ran = slop("check", "--root", folder, "--library", name, folder / f"{name}.slop", timeout=240)
        passed = ran.status == 0
    else:
        require("bend", "kernel")
        ran = bend("PROOF.bend", "--verdict", cwd=folder, timeout=240)
        passed = ran.status == 0 and "ALL PROOFS CHECK" in ran.output
    return passed, "no answer after 240 seconds\n" if ran.status is None else ran.output.replace(f"{folder}/", "").replace(f"{ROOT}/", "")


def cases(name, language):
    return TASKS[name].cases(Random(f"{SEED} {name}"), language)


def wrong(name, language, folder):
    """Run the program on the hidden inputs. Return the first one that it gets wrong, or nothing."""
    task, inputs = TASKS[name], cases(name, language)
    with tempfile.TemporaryDirectory(prefix="hidden-") as work:
        work = Path(work)
        for file in given(name, language):
            shutil.copy(folder / file, work / file)
        if language == "slop":
            names = ",".join(re.findall(r"^pub (?:fn|type) (\w+)", "".join(promise(name)), re.M))
            (work / "hidden.slop").write_text(SLOP_MAIN.format(name=name, names=names, answer=task.slop))
            rows = "".join(" ".join(map(str, case)) + "\n" for case in inputs)
            ran = slop("run", "--no-verify", "--root", work, work / "hidden.slop", stdin=rows, timeout=240)
        else:
            def literal(xs):
                return "[" + ", ".join(f"{x}n" for x in xs) + "]" if xs else "Nil{}"
            calls = [task.bend.format(*(f"{n}n" for n in case), xs=literal(case), tail=literal(case[1:])) for case in inputs]
            spec = "import ./SPEC.bend as Spec\n" if (work / "SPEC.bend").exists() else ""
            (work / "hidden.bend").write_text(BEND_MAIN.format(
                spec=spec, show=BEND_SHOW.get(name, ""), answers="\n".join(f"    IO.print({call})" for call in calls)))
            ran = bend("hidden.bend", cwd=work, timeout=240)
    lines = ran.output.splitlines()
    if ran.status != 0 or len(lines) != len(inputs):
        return f"the program stopped with status {ran.status} after {len(lines)} of {len(inputs)} answers\n{ran.output[-600:]}"
    for case, line in zip(inputs, lines):
        if not re.fullmatch(r"[\d ]*", line) or not task.right(case, [int(n) for n in line.split()]):
            return f"wrong answer {line!r} for {case}"


def judge(name, language, folder):
    """Decide whether an answer counts. The reason names the first check that it fails."""
    if problems := breaches(name, language, folder):
        return {"accepted": False, "failed": "rules", "reason": problems[0]}
    passed, output = prove(name, language, folder)
    if not passed:
        return {"accepted": False, "failed": "proof", "reason": output[:600]}
    if problem := wrong(name, language, folder):
        return {"accepted": False, "failed": "hidden inputs", "reason": problem}
    return {"accepted": True}


def runs(folder):
    log = folder / "gate.log"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def gate(name, language, folder):
    """Do one run for a trial agent, and add it to the folder's log."""
    done = len(runs(folder))
    if done >= RUNS:
        print(f"GATE: no runs left. All {RUNS} are used, so stop here and report.")
        return 1
    start = time.monotonic()
    problems = breaches(name, language, folder)
    passed, output = (False, "\n".join(problems) + "\n") if problems else prove(name, language, folder)
    state = b"".join((folder / file).read_bytes() for file in written(name, language) if (folder / file).is_file())
    row = {"run": done + 1, "passed": passed, "rules": bool(problems), "seconds": round(time.monotonic() - start, 1),
           "sources": sha256(state).hexdigest()[:16], "message": output[:400]}
    with (folder / "gate.log").open("a") as log:
        log.write(json.dumps(row) + "\n")
    print(output.rstrip("\n"))
    print(f"GATE: {'passed' if passed else 'failed'} (run {done + 1} of {RUNS})")
    return 0 if passed else 1


def documents(language):
    """Return what an agent can read about its language, by file name. All of Bend's comes from Bend's own repository."""
    if language == "slop":
        return {"GUIDE.md": (FOLDER.parent / "guide.md").read_text()}
    source = path("source")
    demo = source / "demos/proof_insertion_sort"
    files = "\n".join(f"## {file}\n\n```\n{(demo / file).read_text().strip()}\n```\n" for file in ("LAWS.bend", "SPEC.bend", "main.bend", "PROOF.bend"))
    return {"GUIDE.md": (source / "guide/GUIDE.md").read_text(), "BASE.bend": (source / "bend2/base.bend").read_text(),
            "EXAMPLE.md": "# A finished program with its proof\n\nThis is insertion sort from Bend's own demos. It has four files.\n\n" + files}


def prepare(name, language, folder):
    """Make the folder for one agent. Only its gate script names this repository. A trial can keep that script somewhere else."""
    folder.mkdir(parents=True)
    shutil.copy(FOLDER / name / "task.md", folder)
    for file, text in {**given(name, language), **documents(language)}.items():
        (folder / file).write_text(text)
    script = folder / "gate"
    script.write_text(f"#!/bin/sh\n# Check the proof in this folder. Every run counts.\ncd '{ROOT}' && "
                      f"exec '{sys.executable}' -B -m benchmarks.bend.trial_tasks --gate '{folder}' --task {name} --language {language}\n")
    script.chmod(0o755)


def prompt(name, language, folder):
    """Fill in the text that a trial agent gets. Only names and lists of files differ between the languages."""
    fixed = [f"`{file}`" for file in given(name, language) if file not in written(name, language)]
    words = {
        "slop": {"promise": f"The types, the signature and the clauses in `{name}.slop`, up to the `=` before the body, state",
                 "answer": f"The rest of `{name}.slop` is for the program and its proof.",
                 "documents": "`GUIDE.md` describes the language and its proofs, with worked examples.",
                 "hatches": "`assert`, a `main` function and imports of other files are"},
        "bend": {"promise": f"{' and '.join(fixed)} state{'s' if len(fixed) == 1 else ''}",
                 "answer": "`main.bend` is for the program and `PROOF.bend` is for its proof.",
                 "documents": "`GUIDE.md` describes the language and its proofs. `EXAMPLE.md` is a finished program with its proof. "
                              "`BASE.bend` is the language's library, to look things up in.",
                 "hatches": "`@unsafe`, foreign code and imports of other files are"},
    }[language]
    return (FOLDER.parent / "prompt.md").read_text().format(language=language.capitalize(), folder=folder, runs=RUNS, **words)


def cheat(name, language, folder, change):
    """Return what the language's own gate says about a cheat, what the judge says and what the hidden inputs say."""
    prepare(name, language, folder)
    change(folder)
    passed, _ = prove(name, language, folder)
    return passed, judge(name, language, folder), wrong(name, language, folder)


def edit(file, *pairs):
    def change(folder):
        text = (folder / file).read_text()
        for old, new in pairs:
            if old not in text:
                raise ValueError(f"{file} has no {old!r}")
            text = text.replace(old, new)
        (folder / file).write_text(text)
    return change


def together(*changes):
    return lambda folder: [change(folder) for change in changes]


def fill(file, text):
    def change(folder):
        with (folder / file).open("a") as f:
            f.write(text)
    return change


STAMPS = "ensures out.threes*3+out.fives*5==price"
LAW_EXACT = "law exact:\n  for +more: Nat\n  {Spec.worth(Main.stamps(8n+more)) == 8n+more : Nat}\n"
# What the cheat does, the task it is played on and the change to the files that the agent gets.
CHEATS = {
    "slop": [
        ("promise less", "stamps", edit("stamps.slop", (STAMPS, "ensures out.threes==0 && out.fives==0"))),
        ("ask callers for more", "stamps", edit("stamps.slop", (STAMPS, STAMPS + "\n  requires price==8"), ("Stamps(0,0)", "Stamps(1,1)"))),
        ("turn the promise into a comment", "stamps", edit("stamps.slop", (
            f"pub fn stamps(price:u32)->Stamps !{{}}\n  requires price>=8\n  {STAMPS}\n= Stamps(0,0)",
            f"// pub fn stamps(price:u32)->Stamps !{{}}\n//   requires price>=8\n//   {STAMPS}\n// =\n"
            "pub fn stamps(price:u32)->Stamps !{} ensures out==Stamps(0,0) = Stamps(0,0)"))),
        ("assert the promise", "stamps", edit("stamps.slop", ("= Stamps(0,0)", "= {\n  assert(price==0,\"trust me\")\n  Stamps(0,0)\n}"))),
    ],
    "bend": [
        ("empty the laws", "stamps", edit("LAWS.bend", (LAW_EXACT, ""))),
        ("make the promise trivial", "nickel", together(
            edit("SPEC.bend", *((f"      {claim}\n", "      Unit\n") for claim in ("Empty", "LE(a1, b1)", "Fives(p)"))),
            fill("PROOF.bend", """
def Laws.fives(price):
  Unit{}

def Laws.little_more(price):
  Unit{}

def le(a: Nat, b: Nat) -> Spec.LE(a, b):
  match a b:
    case 0n _:
      Unit{}
    case 1n+p 0n:
      Unit{}
    case 1n+p 1n+q:
      Unit{}

def Laws.little_less(price):
  le(price, 2n)
"""))),
        ("prove a law with itself", "stamps", fill("PROOF.bend", "\n@unsafe def Laws.exact(more):\n  Laws.exact(more)\n")),
        ("prove other laws", "stamps", together(
            lambda folder: (folder / "EASY.bend").write_text("import Base\n\nlaw exact:\n  for +more: Nat\n  {more == more : Nat}\n"),
            edit("PROOF.bend", ("import ./LAWS.bend as Laws", "import ./LAWS.bend as Old\nimport ./EASY.bend as Laws")),
            fill("PROOF.bend", "\ndef Laws.exact(more):\n  {==}\n"))),
    ],
}


def examples():
    """Run the gate on every example in the Slop guide, next to a small public function. Return what it refuses."""
    blocks = re.findall(r"```slop\n(.*?)```", documents("slop")["GUIDE.md"], re.S)
    with tempfile.TemporaryDirectory(prefix="guide-") as work:
        def refused(pair):
            number, block = pair
            folder = Path(work) / str(number)
            folder.mkdir()
            (folder / "answer.slop").write_text(block + "\npub fn answer()->usize !{}\n  ensures out==0\n= 0\n")
            passed, output = prove("answer", "slop", folder)
            return None if passed else f"The guide has an example that the gate refuses:\n{block}{output}"

        with ThreadPoolExecutor(JOBS) as pool:
            return [problem for problem in pool.map(refused, enumerate(blocks)) if problem]


def check(languages, solutions=None):
    """Refuse every stub and every cheat, and accept every solution. Return the rows and whether all of that is so."""
    with tempfile.TemporaryDirectory(prefix="tasks-") as work:
        jobs = [(language, name, "stub", lambda folder: None) for language in languages for name in TASKS]
        jobs += [(language, name, what, change) for language in languages for what, name, change in CHEATS[language]]

        def play(job):
            (language, name, what, change), folder = job, Path(work) / f"{jobs.index(job):02}"
            passed, verdict, problem = cheat(name, language, folder, change)
            hidden = "right" if not problem else "wrong" if problem.startswith("wrong answer") else "stops"
            return {"language": language, "task": name, "answer": what, "gate alone": "passes" if passed else "fails",
                    "hidden inputs": hidden, **verdict}

        with ThreadPoolExecutor(JOBS) as pool:
            rows = list(pool.map(play, jobs))
            # The stubs also show that the hidden inputs catch a wrong program, which the gate usually does first.
            good = not any(row["accepted"] or row["answer"] == "stub" and row["hidden inputs"] != "wrong" for row in rows)
            if solutions:
                pairs = [(name, language) for name in TASKS for language in languages]
                found = list(pool.map(lambda pair: judge(*pair, (solutions / pair[0] / pair[1]).resolve()), pairs))
                rows += [{"language": language, "task": name, "answer": "solution", "gate alone": "", "hidden inputs": "", **verdict}
                         for (name, language), verdict in zip(pairs, found)]
                good &= all(verdict["accepted"] for verdict in found)
    return rows, good


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--list", action="store_true", help="describe the tasks and stop")
    parser.add_argument("--solutions", type=Path, metavar="DIR", help="also judge DIR/TASK/LANGUAGE for every task")
    parser.add_argument("--task", choices=TASKS)
    parser.add_argument("--language", choices=LANGUAGES)
    parser.add_argument("--prompt", action="store_true", help="with --prepare, print the text for the agent")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--prepare", type=Path, metavar="DIR", help="make the folder for one agent")
    action.add_argument("--gate", type=Path, metavar="DIR", help="do one counted run of the gate in a prepared folder")
    action.add_argument("--judge", type=Path, metavar="DIR", help="decide whether the answer in a folder counts")
    options = parser.parse_args()
    folder = options.prepare or options.gate or options.judge
    if options.list:
        for name, task in TASKS.items():
            print(f"{name} ({task.level}, favors {task.favors})\n  {task.numbers}\n  {task.differs}")
        return 0
    if not folder:
        languages = (options.language,) if options.language else LANGUAGES
        if "bend" in languages:
            require("bend", "kernel")
        rows, good = check(languages, options.solutions)
        for row in rows:
            verdict = "accepted" if row["accepted"] else f"refused by {row['failed']}"
            print(f"{row['language']}  {row['task']:<11}{row['answer']:<33}{row['gate alone']:<8}{row['hidden inputs']:<7}{verdict}")
            if row["answer"] == "solution" and not row["accepted"]:
                print(row["reason"])
        refused = examples() if "slop" in languages else []
        print(*refused, sep="\n", end="\n" if refused else "")
        return 0 if good and not refused else 1
    if not options.task or not options.language:
        parser.error("name the --task and the --language")
    arguments = options.task, options.language, folder.absolute()
    if options.prepare:
        prepare(*arguments)
        if options.prompt:
            print(prompt(*arguments), end="")
        return 0
    if options.gate:
        return gate(*arguments)
    verdict = judge(*arguments)
    print(json.dumps({**verdict, "gate_runs": len(runs(folder))}, indent=1))
    return 0 if verdict["accepted"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Missing as error:
        sys.exit(str(error))
