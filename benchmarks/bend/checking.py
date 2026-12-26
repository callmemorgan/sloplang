"""Count how much work it takes to check proofs in Bend, Slop and Lean.

  start     the smallest files, and what Slop does before it proves anything
  claims    generated functions with one small promise each, in Bend and in Slop
  edit      change one function and check again
  chart     the files behind the chart in Bend's README, for Bend and Lean
  tasks     real tasks that both languages solved, from homework/
  numbers   generated sums with larger constants
  programs  files that each project wrote for itself
  inside    where the work of slop check goes
  savings   what the changes that we propose would save
  lean      the chart's largest Lean files, which take ten to twenty minutes

The first four run by default and take one to two minutes with BEND_JOBS=3. --full
adds the others and larger sizes and takes about ten. The last part has to be named.

Counts are millions of user instructions in a command and everything that it
starts. Slop's and Lean's repeat to within about 1%. Most of Bend's move by up to
15% and a few by a quarter, because its runtime compiles and collects garbage on
other threads. So Bend's files, apart from its demos, run several times and the
middle count is kept. Cycles depend on what else the computer does. They are a hint.

A run compares its counts with the saved ones. Without Bend or Lean it leaves
out their columns.
"""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
import inspect
import json
import os
from pathlib import Path
import platform
import re
from statistics import median
import sys
import tempfile

from benchmarks import instructions

from .toolchain import HERE, LEAN, RESULTS, ROOT, VERSION, Missing, available, environment, path, require, run, save, saved, slop_commit


JOBS = int(os.environ.get("BEND_JOBS", 2))
LIMIT = 300  # Seconds. Only a very busy computer gets near it.
NEAR, NEAR_BEND = 0.03, 0.35  # A count may differ from the saved one by this share before the report flags it.
ROUNDING = 5  # Small counts are whole millions, so they may also differ by this much.
NEEDS = {"bend": "bend", "verdict": "kernel", "lean": "lean"}  # Words in a row or column, and the tool behind them.
PYTHON = os.environ.get("PYTHON") or ROOT / ".venv/bin/python"

# X is the number of the function and K a small constant.
BEND = {
    "same": ("", """
def sameX(n: U32) -> U32:
  n

def sameX.kept(n: U32) -> {sameX(n) == n : U32}:
  {==}
"""),
    # The exact sum. Every claim uses one general proof, which is how a library would do it.
    "sum": ("""
def swap.zero(a: Nat) -> {Nat.add(a, 0n) == a : Nat}:
  match a:
    case 0n:
      {==}
    case 1n+p:
      %swap.zero(p) : {1n+Nat.add(p, 0n) == 1n+_ : Nat}
      {==}

def swap.next(a: Nat, -b: Nat) -> {Nat.add(a, 1n+b) == 1n+Nat.add(a, b) : Nat}:
  match a:
    case 0n:
      {==}
    case 1n+p:
      %swap.next(p, b) : {1n+Nat.add(p, 1n+b) == 1n+_ : Nat}
      {==}

def swap(a: Nat, +b: Nat) -> {Nat.add(b, a) == Nat.add(a, b) : Nat}:
  match a:
    case 0n:
      swap.zero(b)
    case 1n+p:
      %swap(p, b) : {Nat.add(b, 1n+p) == 1n+_ : Nat}
      swap.next(b, p)
""", """
def sumX(a: Nat, b: Nat) -> Nat:
  Nat.add(a, Kn+b)

def sumX.kept(a: Nat, +b: Nat) -> {sumX(a, b) == Kn+Nat.add(b, a) : Nat}:
  swap(Kn+b, a)
"""),
    # The sum of machine words wraps around. The proof uses a lemma from Bend's library.
    "wrap": ("", """
def wrapX(a: U32, b: U32) -> U32:
  (a + (K + b) : U32)

def wrapX.kept(a: U32, b: U32) -> {wrapX(a, b) == (K + b + a : U32) : U32}:
  U32.add_comm(a, (K + b : U32))
"""),
    "turn": ("""
type Light is Data:
  Red{}
  Green{}
  Blue{}

def Light.is_eq(a: Light, b: Light) -> Bool:
  match a b:
    case Red{} Red{}:
      True{}
    case Green{} Green{}:
      True{}
    case Blue{} Blue{}:
      True{}
    case _ _:
      False{}
""", """
def turnX(c: Light) -> Light:
  match c:
    case Red{}:
      Green{}
    case Green{}:
      Blue{}
    case Blue{}:
      Red{}

def turnX.kept(+c: Light) -> {Light.is_eq(turnX(c), c) == False{} : Bool}:
  match c:
    case Red{}:
      {==}
    case Green{}:
      {==}
    case Blue{}:
      {==}
"""),
}
SLOP = {
    "same": ("", """
fn sameX(n:u32)->u32
  ensures out==n
= n
"""),
    # A u32 can overflow, so Slop also proves that it doesn't. Bend's Nat has no limit in a proof.
    "sum": ("", """
fn sumX(a b:u32)->u32
  requires a<1000 && b<1000
  ensures out==b+a+K
= a+K+b
"""),
    "wrap": ("", """
fn wrapX(a b:u32)->u32
  ensures u64(out)==(K+u64(b)+u64(a))%4294967296
= a+%(K+%b)
"""),
    "turn": ("""
type Light = Red | Green | Blue
""", """
fn turnX(c:Light)->Light
  ensures out!=c
= match c {
  Red => Green,
  Green => Blue,
  Blue => Red
}
"""),
}
MAIN = "\nfn main()->usize\n  ensures out==0\n= 0\n"
LIBRARY, OWN_BOOL = "import Base\n", "type Bool is Data:\n  True{}\n  False{}\n"
# The edit makes one light go around the other way, so its promise and Bend's proof stay as they are. The mistake lets one stay.
EDITS = {
    "edit": {"bend": ("Green{}\n    case Green{}:\n      Blue{}\n    case Blue{}:\n      Red{}",
                      "Blue{}\n    case Green{}:\n      Red{}\n    case Blue{}:\n      Green{}"),
             "slop": ("Red => Green,\n  Green => Blue,\n  Blue => Red", "Red => Blue,\n  Green => Red,\n  Blue => Green")},
    "mistake": {"bend": ("Red{}:\n      Green{}", "Red{}:\n      Red{}"), "slop": ("Red => Green", "Red => Red")},
}
BODIES = (f"match c {{\n  {EDITS['edit']['slop'][1]}\n}}", "if c==Red then Blue else Red", "if c==Blue then Green else Blue",
          "if c==Green then Blue else Green")

# A published file is a row of similar items. These texts start item N in Bend and in Lean.
ITEMS = {
    "defs_12800": ("law faN:", "def faN "),
    "generics_3200": ("type KN ", "inductive KN "),
    "proofs_3200": ("type AnN ", "inductive AnN "),
    "trees_400": ("law ftN:", "theorem ftN "),
}
# Bend's file writes its proofs out as terms. The published Lean proofs call tactics. These steps prove
# the same claims as terms. T is the constructor that repeats its type and F the function.
STEPS = {
    ("zero", "succ"): "rfl (fun _ ih => congrArg T ih)",
    ("comm",): "(F_zero b).symm (fun a ih => (congrArg T ih).trans (F_succ b a).symm)",
    ("nil", "assoc"): "rfl (fun h _ ih => congrArg (T h) ih)",
    ("cat",): "rfl (fun _ _ ih => congrArg Nat.S ih)",
    ("cmir_mir",): "(fun _ => rfl) (fun _ _ il ir => show T _ _ = _ from congr (congrArg T il) ir)",
    ("csize_mir",): "(fun _ => rfl) (fun _ _ il ir => show add _ _ = _ from (congr (congrArg add ir) il).trans (add_comm _ _))",
}
REPEATS = {"Nat": "S", "An": "As", "Bl": "Bc", "Ct": "Cn"}
UNUSED = ("genSizeOf", "genInjectivity", "linter.all", "autoImplicit")  # Work that Lean does for each item and nothing here needs.
READER, TREE = ROOT / "apps/ts/utf8.slop", "hell.avl_leaderboard"


class Count(int):
    """Millions of instructions. It also remembers the cycles and what the command said."""


def program(language, family, n, constant=None):
    head, claim = (BEND if language == "bend" else SLOP)[family]
    claims = (claim.replace("X", str(i)).replace("K", str(i % 10 if constant is None else constant)) for i in range(n))
    text = head + "".join(claims)
    return LIBRARY + text if language == "bend" else (text + MAIN).lstrip()


def changed(kind, side, number):
    """Return the file with 400 turns after an edit or a mistake in one of them."""
    text = program(side, "turn", 400)
    start = text.index(f"turn{number}(")
    return text[:start] + text[start:].replace(*EDITS[kind][side], 1)


def write(folder, name, text):
    (folder / name).write_text(text)
    return folder / name


def count(*command, want="", status=0, limit=LIMIT):
    command = ["timeout", "-s", "KILL", str(limit), *map(str, command)]
    for attempt in range(5):
        try:
            ran, n, cycles, seconds = instructions.measure(command)
            break
        except instructions.Unavailable:  # Another profiler can hold the processor's counters for a moment.
            if attempt == 4:
                raise
    if ran.returncode in (137, -9) and seconds >= limit:
        return f"at least {round(n / 1e6)}"
    said = (ran.stdout + ran.stderr).decode(errors="replace")
    if status not in (ran.returncode, None) or want not in said:
        raise ValueError(f"{' '.join(command[4:])} ended with status {ran.returncode}\n{said[-2000:]}")
    n = Count(round(n / 1e6))
    n.cycles, n.said = round(cycles / 1e6), said
    return n


def bend(file, *options, runs=3, want="ALL PROOFS CHECK", **how):
    counts = [count(path("bend"), file, *options, want=want, **how) for _ in range(runs)]
    return next((n for n in counts if isinstance(n, str)), None) or sorted(counts)[runs // 2]


def library(file):
    """A file without a main is a library, and any of its functions can stand for it."""
    main, first = (re.search(start, file.read_text(), re.M) for start in (r"^(pub )?fn main\(", r"^(?:pub )?fn (\w+)"))
    return () if main else ("--library", first[1])


def slop(file, *options, want="verified source", **how):
    return count(ROOT / "slop", "check", *library(file), *options, file, want=want, **how)


def focus(file, *options):
    return count(ROOT / "slop", "focus", "turn77", "--file", file, "--prove", *options, want="turn77")


def lean(file, limit=LIMIT):
    return count(path("lean") / "lean", file, limit=limit)


def measured(jobs, pool):
    """Run {row: {column: function}} side by side. A column stays out if this computer doesn't have its tool."""
    def possible(name):
        return all(available(tool) for word, tool in NEEDS.items() if word in name)
    running = {row: {column: pool.submit(job) for column, job in columns.items() if possible(f"{row} {column}")}
               for row, columns in jobs.items()}
    return {row: {column: job.result() for column, job in columns.items()} for row, columns in running.items() if columns}


def with_cycles(row):
    return {**row, **{f"{column}, cycles": n.cycles for column, n in row.items() if isinstance(n, Count)}}


def start(work, pool, full):
    compiler, runs = ROOT / "build/slopc", 7 if full else 3
    one = write(work, "one.slop", MAIN.lstrip())
    bare = write(work, "bare.bend", "type One is Data:\n  One{}\n\ndef one() -> {One{} == One{} : One}:\n  {==}\n")
    base = write(work, "base.bend", LIBRARY + "\ndef one() -> {1 == 1 : U32}:\n  {==}\n")
    small = write(work, "small.lean", "theorem one : 1 = 1 := rfl\n")
    request = [compiler, "--project", ROOT, "--focus", "main", "--file", one]
    fresh = ["env", "PYTHONDONTWRITEBYTECODE=1", f"PYTHONPYCACHEPREFIX={work / 'nothing'}"]
    python = [PYTHON, "-c"]
    digest = f"import hashlib; hashlib.blake2s(open({str(compiler)!r}, 'rb').read()).hexdigest()"
    load = f"import sys; sys.path.insert(0, {str(ROOT)!r}); import z3, lab.verified, lab.contracts"
    rows = measured({
        "smallest file": {
            "slop": lambda: slop(one),
            "slop --no-z3": lambda: slop(one, "--no-z3"),
            "slop --no-verify": lambda: slop(one, "--no-verify", want=""),
            "bend, no library": lambda: bend(bare),
            "bend": lambda: bend(base, runs=runs),
            "bend --verdict": lambda: bend(base, "--verdict", runs=runs),
            "lean": lambda: lean(small),
        },
        "inside Slop's start": {
            "Python": lambda: count(*python, "pass"),
            "with Z3": lambda: count(*python, "import z3"),
            "with Z3 and the verifier": lambda: count(*python, load),
            "one request to slopc": lambda: count(*request, "--json"),
            "the same without a revision": lambda: count(*request),
            "that digest with hashlib": lambda: count(*python, digest) - count(*python, "import hashlib"),
        },
        "no compiled Python files": {"slop": lambda: count(*fresh, ROOT / "slop", "check", one, want="verified source")},
    }, pool)
    if full and available("lean") and available("kernel"):
        rows["smallest file"].update(kernels(base, small, work))
    return rows


def claims(work, pool, full):
    jobs = {}
    for family in BEND:
        for n in (1, 20, 30, 40, 100, 400, 1600) if full else (1, 400):
            b, s = (write(work, f"{family}{n}.{side}", program(side, family, n)) for side in ("bend", "slop"))
            runs = 7 if full and n <= 40 else 3
            tools = {"slop": lambda s=s: slop(s), "bend": lambda b=b, runs=runs: bend(b, runs=runs)}
            if n not in (20, 30, 40):  # These sizes show where both cost the same.
                tools["bend --verdict"] = lambda b=b, runs=runs: bend(b, "--verdict", runs=runs)
                if full and n <= 400:
                    tools["slop --no-z3"] = lambda s=s: slop(s, "--no-z3")
            if full and n in (1, 400):
                tools["slop --proof"] = lambda s=s: replay(s)
            for tool, job in tools.items():
                jobs.setdefault(f"{family}, {tool}", {})[str(n)] = job
    rows = measured(jobs, pool)
    for row in rows.values():
        for last in "400", "1600":
            if last in row:  # Without the start.
                row[f"each to {last}, in thousands"] = round((row[last] - row["1"]) / (int(last) - 1) * 1000)
    if full:
        limit = {"want": "certificate question limit exceeded", "status": 1}
        rows["past the limit of slop --no-z3"] = {
            f"{n} of {family}": slop(write(work, f"beyond-{family}.slop", program("slop", family, n)), "--no-z3", **limit)
            for n, family in ((1600, "wrap"), (2800, "same"))}
        size = tokens()
        for family in BEND:
            sizes = {"bend": lambda n: program("bend", family, n), "bend, with separate laws": lambda n: laws(program("bend", family, n)),
                     "slop": lambda n: program("slop", family, n)}
            rows[f"{family}, tokens for each claim"] = {
                side: round((size(text(400)) - size(text(100))) / 300, 1) for side, text in sizes.items()}
    return rows


def tokens():
    from benchmarks.encodings import counters
    return counters()["o200k_base"]


def laws(text):
    """State each claim as a law of its own above its proof, as Bend's guide does for the claims that people should read."""
    def split(found):
        name, given, claim = found.groups()
        given = given.split(", ")
        names = ", ".join(one.split(":")[0].lstrip("+-") for one in given)
        return f"law {name}:\n" + "".join(f"  for {one}\n" for one in given) + f"  {claim}\n\ndef {name}({names}):"
    return re.sub(r"^def (\S+)\((.+)\) -> ({.+}):", split, text, flags=re.M)


def replay(file):
    """Save a proof, then check it without any search."""
    proof = file.with_suffix(".proof")
    count(ROOT / "slop", "certify", "--no-z3", file, "-o", proof, want="verified source")
    return slop(file, "--proof", proof)


def edit(work, pool, full):
    files = {(kind, side): write(work, f"{kind}.{side}", changed(kind, side, number))
             for kind, number in (("edit", 77), ("mistake", 399)) for side in ("bend", "slop")}
    alone = write(work, "alone.bend", changed("edit", "bend", 77).replace(LIBRARY, OWN_BOOL, 1))

    def cached(name, old, new):
        file, cache = write(work, f"{name}.slop", old), work / f"cache-{name}"
        cache.mkdir(mode=0o700)
        row = {"first check": slop(file, "--cache-dir", cache), "nothing changed": slop(file, "--cache-dir", cache)}
        file.write_text(new)
        return {**row, "one function changed": slop(file, "--cache-dir", cache)}

    def session():
        file, cache = write(work, "session.slop", program("slop", "turn", 400)), work / "session"
        cache.mkdir(mode=0o700)
        focus(file, "--cache-dir", cache, "--body", BODIES[0])
        spent = []
        for bodies in BODIES[:1], BODIES:
            edits = write(work, "edits.jsonl", "".join(json.dumps({"body": body}) + "\n" for body in bodies))
            spent.append(count("sh", "-c", 'exec "$@" < "$0"', edits, ROOT / "slop", "focus", "turn77", "--file", file, "--prove",
                               "--session", "--cache-dir", cache, want='"checked_functions":401'))
        return {"an edit in a session": round((spent[1] - spent[0]) / (len(BODIES) - 1)),
                "one edit": focus(file, "--cache-dir", cache, "--body", BODIES[1])}

    rows = {"slop --cache-dir": pool.submit(cached, "turns", program("slop", "turn", 400), files["edit", "slop"].read_text()),
            "slop focus --prove --cache-dir": pool.submit(session)}
    if full:
        tree = answers()[TREE].read_text()
        rows["slop --cache-dir, the AVL tree"] = pool.submit(cached, "tree", tree, renamed(tree))
    fresh = measured({
        "slop": {"one function changed": lambda: slop(files["edit", "slop"]),
                 "a mistake in the last one": lambda: slop(files["mistake", "slop"], want="turn399", status=1)},
        "slop focus --prove": {"one edit": lambda: focus(write(work, "plain.slop", program("slop", "turn", 400)), "--body", BODIES[0])},
        "bend": {"one function changed": lambda: bend(files["edit", "bend"]),
                 "a mistake in the last one": lambda: bend(files["mistake", "bend"], want="turn399", status=1)},
        "bend --verdict": {"one function changed": lambda: bend(files["edit", "bend"], "--verdict")},
        "bend, no library": {"one function changed": lambda: bend(alone)},
        "bend --verdict, no library": {"one function changed": lambda: bend(alone, "--verdict")},
    }, pool)
    return {**fresh, **{row: job.result() for row, job in rows.items()}}


def renamed(text):
    """Rename the first local of the longest function. That changes one function and none of its promises."""
    starts = [found.start() for found in re.finditer(r"^(?:pub )?fn ", text, re.M)] + [len(text)]
    a, b = max(zip(starts, starts[1:]), key=lambda ends: ends[1] - ends[0])
    name = re.search(r"\blet (?:mut )?(\w+)", text[a:b])[1]
    return text[:a] + re.sub(rf"\b{name}\b", f"{name}_too", text[a:b]) + text[b:]


def piece(family, n, language, work):
    """Copy the first items of a published file, or all of them."""
    text = (path("source") / "bench/checker" / family / f"main.{language}").read_text()
    if n:
        end = text.index("\n" + ITEMS[family][language == "lean"].replace("N", str(n)))
        text = text[:end] + ("\n\nend Bench\n" if language == "lean" else "\n")
    return write(work, f"{family}_{n or 'all'}.{language}", text)


def rewritten(file):
    """Write a published Lean file for speed. It keeps every definition and claim.

    Functions use the recursors of their types, so Lean has no equations to compile. They
    aren't compiled to code. Proofs are terms, and the kernel computes the trees.
    """
    text, repeats = file.read_text(), {}
    for type_, rows in re.findall(r"^inductive (\S+).*\n((?:  \| .+\n)+)", text, re.M):
        for name, kinds in re.findall(r"\| (\S+) : (.+)", rows):
            *kinds, result = kinds.split(" → ")
            repeats[type_, name] = [kind == result for kind in kinds]

    def proof(found):
        function, kind, names, type_, claim, over = found.groups()
        full = re.sub(r"\d", "", f"{function}_{kind}")
        steps, = (steps for kinds, steps in STEPS.items() if kind in kinds or full in kinds)
        steps = steps.replace("T", f"{type_}.{REPEATS[type_.rstrip('0123456789')]}").replace("F", function)
        return f"theorem {function}_{kind} ({names} : {type_}) : {claim} :=\n  {type_}.rec (motive := fun {over} => {claim}) {steps} {over}"

    def function(found):
        name, given, types, rows = found.groups()
        first, *others, result = types.split(" → ")
        type_, arms, second = first.split()[0], [], "_"
        for constructor, other, body in re.findall(r"  \| \.([^,]+?)(?:, (\w+))? => (.+)", rows):
            constructor, *names = constructor.split()
            second = other if other not in ("", "_") else second
            again = [f"{one}'" for one, same in zip(names, repeats[type_, constructor]) if same]
            body = re.sub(rf"\({name} (\w+)[^()]*\)", r"\1'", body)
            arms.append(f"(fun {' '.join(names + again)} => {body})" if names else f"({body})")
        more = "".join(f" ({second} : {kind})" for kind in others)
        return f"def {name}{given} (it : {first}){more} : {result} :=\n  {type_}.rec (motive := fun _ => {result}) {' '.join(arms)} it\n"

    text = re.sub(r"theorem (\w+)_(\w+) \(([\w ]+) : (\w+)\) : (.+) := by\n  induction (\w+) with(?:\n .+)+", proof, text)
    text = re.sub(r"^def (\S+)((?: [({][^)}]*[)}])*) : (.+)\n((?:  \| .+\n)+)", function, text, flags=re.M)
    text = re.sub(r"^(inductive (?:Bool'|Tree) .+\n(?:  \| .+\n)+)", r"\1  deriving DecidableEq\n", text, flags=re.M)
    text = re.sub(r"^def ", "noncomputable def ", text, flags=re.M).replace(":= rfl", ":= by decide +kernel")
    return write(file.parent, f"rewritten_{file.name}", "".join(f"set_option {name} false\n" for name in UNUSED) + text)


def kernels(b, l, work):
    """Count the last step alone, which checks proofs that are already complete."""
    out = b.with_suffix(".bendtt")
    count(path("bend"), b, "-o", out)
    count(path("lean") / "lean", f"--root={work}", "-o", l.with_suffix(".olean"), l)
    tools = ["env", f"LEAN_PATH={work}", f"PATH={path('lean')}:{os.environ['PATH']}"]
    return {"bendtt alone": count(path("kernel"), out, want="ALL PROOFS CHECK"),
            "Lean's kernel alone": count(*tools, path("lean") / "leanchecker", l.stem)}


def checkers(family, n, work, runs, *languages):
    b, l = (piece(family, n, language, work) for language in ("bend", "lean"))
    columns = {"bend": lambda: bend(b, runs=runs), "bend --verdict": lambda: bend(b, "--verdict", runs=runs),
               "lean": lambda: lean(l, 900), "lean, rewritten": lambda: lean(rewritten(l), 900)}
    return {column: job for column, job in columns.items() if column.split()[0].strip(",") in languages}


def chart(work, pool, full):
    require("source")
    jobs = {f"{family}, first 96": checkers(family, 96, work, 3, "bend", "lean") for family in ITEMS}
    if full:
        jobs["proofs_3200, first 384"] = checkers("proofs_3200", 384, work, 3, "bend", "lean")
        for family in ITEMS:
            jobs[f"{family}, all"] = checkers(family, None, work, 3, "bend", *(["lean"] if family == "trees_400" else []))
    rows = measured(jobs, pool)
    if full and available("lean") and available("kernel"):
        for family in ITEMS:
            rows[f"{family}, first 96"].update(kernels(*(work / f"{family}_96.{language}" for language in ("bend", "lean")), work))
    return {row: with_cycles(columns) if row.endswith("all") else columns for row, columns in rows.items()}


def large_lean(work, pool, full):
    """Bend's own script gives up after five minutes, which is where Lean is on proofs_3200. We stop that one after a minute."""
    require("source", "lean")
    jobs = {f"{family}, all": checkers(family, None, work, 1, "lean") for family in ("defs_12800", "generics_3200", "proofs_3200")}
    jobs["proofs_3200, all"]["lean"] = lambda: lean(work / "proofs_3200_all.lean", 60)
    return {row: with_cycles(columns) for row, columns in measured(jobs, pool).items()}


def homework():
    """Return each task that both languages solved, with Slop's file, Bend's file and whether both prove every promise.

    One of the files comes from its own project. The other one is our answer.
    """
    rows = []
    for half in ("easy", "hard", "slop"):
        for task in json.loads((HERE / "homework" / f"{half}.json").read_text()):
            files = [HERE / "homework" / one["file"] for one in task["checks"] if one["expect"] == "pass"]
            original = (ROOT if half == "slop" else path("source")) / task["from"]
            if files:
                rows.append((task["name"], *((original, files[0]) if half == "slop" else (files[0], original)),
                             all(promise["status"] == "proved" for promise in task["promises"])))
    return rows


def answers():
    """Return our Slop answers to Bend's evals. They are the larger programs.

    The recorded numbers are from before we had the last three.
    """
    later = "hell.combinator_confluence", "hell.glob_backtrack_match", "hell.loop_normalization"
    return {name: s for name, s, _, _ in homework() if HERE in s.parents and name not in later}


def tasks(work, pool, full):
    """Compare the tasks where both sides prove every promise. Look at both halves, because each language is at home in one."""
    require("bend", "source")
    size, files = tokens(), [(name, s, b) for name, s, b, complete in homework() if complete]
    rows = measured({name: {"slop": lambda s=s: slop(s), "bend": lambda b=b: bend(b, "--check-only"),
                            "bend --verdict": lambda b=b: bend(b, "--verdict")} for name, s, b in files}, pool)
    totals = {}
    for group, ours in ("Bend's evals", True), ("Slop's examples", False):
        half = [(name, s, b) for name, s, b in files if (HERE in s.parents) == ours]
        counts = [rows[name] for name, _, _ in half]
        ratios = sorted(row["slop"] / row["bend"] for row in counts)
        totals[f"{group}, together"] = {
            "tasks": len(half), **{column: sum(row[column] for row in counts) for column in counts[0]},
            "slop by bend, smallest": round(ratios[0], 2), "slop by bend, median": round(median(ratios), 2),
            "slop by bend, largest": round(ratios[-1], 1),
            "slop cheaper than bend in": sum(ratio < 1 for ratio in ratios),
            "tokens in slop": sum(size(s.read_text()) for _, s, _ in half), "tokens in bend": sum(size(b.read_text()) for _, _, b in half)}
    return {**totals, **rows}


def numbers(work, pool, full):
    jobs = {}
    for family, kind, constants in ("sum", "sums", (5, 50, 256, 257, 500)), ("wrap", "wrapping sums", (5, 500, 500_000)):
        for constant in constants:
            b, s = (write(work, f"{family}-{constant}.{side}", program(side, family, 100, constant)) for side in ("bend", "slop"))
            jobs[f"100 {kind} with {constant}"] = {"slop": lambda s=s: slop(s), "bend": lambda b=b: bend(b),
                                                   "bend --verdict": lambda b=b: bend(b, "--verdict")}
    return measured(jobs, pool)


def programs(work, pool, full):
    """Count files that each project wrote for itself. They do different things, so compare each row only with itself."""
    jobs = {"slop, contract examples": {file.name: lambda file=file: slop(file)
                                        for file in sorted((ROOT / "examples/contracts").glob("*.slop"))}}
    for file in sorted((path("source") / "demos").glob("*/PROOF.bend")):
        # Bend refuses this one, because its laws sit next to @unsafe code.
        if file.parent.name != "pure_hvm5_mini":
            for options in (), ("--verdict",):
                jobs.setdefault(" ".join(("bend", *options)) + ", demos", {})[file.parent.name] = (
                    lambda file=file, options=options: bend(file, *options, runs=1))
    rows = {row: {"files": len(n), "smallest": min(n), "median": round(median(n)), "largest": max(n), "together": sum(n)}
            for row, n in ((row, list(columns.values())) for row, columns in measured(jobs, pool).items())}
    rows["slop, libraries in apps/ts"] = {file.name: slop(file) for file in (READER, READER.with_name("positions.slop"))}
    return rows


def child(call, pool):
    """Call a function of this file in a process of its own and return the object that it prints."""
    def work():
        ran = run([PYTHON, "-c", f"import sys; sys.path.insert(0, {str(ROOT)!r}); from benchmarks.bend import checking; checking.{call}"],
                  timeout=LIMIT, env=dict(os.environ))
        if ran.status:
            raise ValueError(f"{call} ended with status {ran.status}\n{ran.output}")
        return json.loads(ran.output)
    return pool.submit(work)


def inside(work, pool, full):
    files = {f"400 of {family}": write(work, f"inside-{family}.slop", program("slop", family, 400)) for family in SLOP}
    groups = {name: {name: file} for name, file in {**files, "the UTF-8 reader": READER}.items()}
    groups["our answers to Bend's evals"] = answers()
    groups["Slop's contract examples"] = {file.name: file for file in sorted((ROOT / "examples/contracts").glob("*.slop"))}
    jobs = {title: [child(f"look_inside({str(file)!r})", pool) for file in group.values()] for title, group in groups.items()}
    alone = {name: child(f"ask_as_text({str(file)!r})", pool) for name, file in files.items()}
    rows = {}
    for title, running in jobs.items():
        parts = [job.result() for job in running]
        total = sum(map(Counter, parts), Counter())
        rows[title] = {part: total[part] for part in sorted(total, key=total.get, reverse=True)}
        if len(parts) > 1:
            shares = sorted(round(100 * row.get("Z3 decides", 0) / row["together"]) for row in parts)
            rows[title].update({"files": len(parts), "Z3's smallest share in percent": shares[0], "its largest in percent": shares[-1]})
    return {**rows, "Z3 alone, with the same questions as one text": {name: job.result() for name, job in alone.items()}}


def own_count():
    """Return a function that reads how many instructions this process has spent."""
    from fcntl import ioctl
    counter = instructions.counter(instructions.INSTRUCTIONS)
    ioctl(counter, 0x2400, 0)  # PERF_EVENT_IOC_ENABLE
    return lambda: instructions.total(counter)


def check_here(file):
    """Run slop check in this process, without its report."""
    from lab import verified
    given = ["--std-root", str(ROOT / "std"), "--file", file, *library(Path(file))]
    sys.argv = ["verified.py", str(ROOT / "build/slopc"), str(ROOT), "check", *given]
    report, sys.stdout = sys.stdout, open(os.devnull, "w")
    status = verified.main()
    sys.stdout = report
    if status:
        sys.exit(status)


def ask_as_text(file):
    """Send the verifier's own questions about a file to Z3 as one SMT-LIB text. Print what Z3 needs to read and answer it."""
    import z3
    from lab import contracts
    model, asked = contracts.Check.model, []

    def note(self, test, site, *more, **options):
        result = model(self, test, site, *more, **options)
        if not hasattr(self, "asked"):
            # Keep only text. A term would keep its function's solver alive, and hundreds of them reach Slop's limit for Z3's memory.
            self.asked = {"names": {}, "facts": 0, "text": [], "answers": []}
            asked.append(self.asked)
        row, facts, terms = self.asked, self.solver.assertions(), (test, *more)
        new = [facts[i] for i in range(row["facts"], len(facts))]
        row["facts"] = len(facts)
        row["names"].update(constants((*new, *terms)))
        row["text"] += [f"(assert {fact.sexpr()})" for fact in new]
        row["text"].append("(push)" + "".join(f"(assert {term.sexpr()})" for term in terms) + "(check-sat)(pop)")
        row["answers"].append("unsat" if result is None else "sat")
        return result

    def constants(terms):
        found, left, seen = {}, list(terms), set()
        while left:
            term = left.pop()
            if term.get_id() not in seen:
                seen.add(term.get_id())
                left += term.children()
                if z3.is_const(term) and term.decl().kind() == z3.Z3_OP_UNINTERPRETED:
                    found[term.decl().name()] = term.sort().sexpr()
        return found

    contracts.Check.model = note
    check_here(file)
    text, expected = [f"(set-logic {contracts.LOGIC})(set-option :rlimit {contracts.OPTIONS['rlimit']})"], []
    for row in asked:
        text.append("(push)" + "".join(f"(declare-const {name} {sort})" for name, sort in row["names"].items()))
        text += [*row["text"], "(pop)"]
        expected += row["answers"]
    now, context = own_count(), z3.Context()
    before = now()
    answers = z3.Z3_eval_smtlib2_string(context.ref(), "\n".join(text)).split()
    spent = now() - before
    if answers != expected:
        raise ValueError("Z3 gave other answers")
    print(round(spent / 1e6))


def look_inside(file):
    """Check a file in this process and count each part of the work, after Python and its modules are loaded.

    A part leaves out the other parts inside it.
    """
    import z3
    from lab import contracts, verified
    count_now = own_count()
    spent, parts, unused = Counter(), ["the rest"], set()
    last = count_now()

    def mark():
        nonlocal last
        now = count_now()
        spent[parts[-1]] += now - last
        last = now

    def split(owner, name, part):
        function = getattr(owner, name)

        def inner(*arguments, **options):
            mark()
            # A solver does most of its set-up when it gets its first fact.
            first = name == "Z3_solver_assert" and arguments[1].value in unused
            parts.append("set up a solver for each function" if first else part)
            try:
                result = function(*arguments, **options)
            finally:
                mark()
                parts.pop()
            if first:
                unused.discard(arguments[1].value)
            if name == "Z3_mk_solver_for_logic":
                unused.add(result.value)
            return result
        setattr(owner, name, inner)

    split(contracts.Program, "__init__", "read the program")
    split(verified, "native", "wait for slopc")
    for name in ("fresh", "predicate", "body"):
        split(contracts.Check, name, "build terms")
    # Programs with unions, arrays or generics also get a new context for each function.
    for name in "mk_solver_for_logic solver_set_params solver_inc_ref solver_dec_ref mk_context_rc translate del_context".split():
        split(z3.z3, "Z3_" + name, "set up a solver for each function")
    for name in ("solver_assert", "solver_check_assumptions", "solver_get_model"):
        split(z3.z3, "Z3_" + name, "Z3 decides")
    check_here(file)
    mark()
    print(json.dumps({part: round(n / 1e6) for part, n in [("together", sum(spent.values())), *spent.items()]}))


def settings(z3):
    """Two changes of one line each. An incremental question never uses the strategy that SolverFor sets up."""
    z3.z3.Z3_DEBUG = False
    make = z3.SolverFor
    z3.SolverFor = lambda logic, ctx=None: z3.SimpleSolver(ctx=ctx) if logic == "QF_LIA" else make(logic, ctx=ctx)


def thinner(z3):
    """Build common terms without the conversions in Z3's Python wrapper. Z3 gets the same terms, and anything unusual still goes there."""
    core, Bool, Int, numbers = z3.z3, z3.BoolRef, z3.ArithRef, {}

    def term(value, context):
        key = value, id(context)
        if key not in numbers:
            numbers[key] = z3.IntVal(value, context)
        return numbers[key]

    def replace(owner, name, make, kind, result, listed=False):
        make, old = getattr(core, "Z3_mk_" + make), getattr(owner, name)

        def new(*terms):
            given = terms[0] if listed and len(terms) == 1 and type(terms[0]) in (list, tuple) else terms
            context = getattr(given[0], "ctx", None) if given else None
            if kind is Int and type(given[-1]) is int:
                given = given[0], term(given[-1], context)
            for one in given or [None]:
                if not isinstance(one, kind) or one.ctx is not context:
                    return old(*terms)
            if listed:
                return result(make(context.ref(), len(given), (z3.Ast * len(given))(*[one.ast for one in given])), context)
            return result(make(context.ref(), *[one.ast for one in given]), context)
        setattr(owner, name, new)

    def choose(test, yes, no, ctx=None):
        if isinstance(test, Bool) and type(yes) is type(no) and type(yes) in (Bool, Int) and test.ctx is yes.ctx is no.ctx:
            return type(yes)(core.Z3_mk_ite(test.ctx.ref(), test.ast, yes.ast, no.ast), test.ctx)
        return either(test, yes, no, ctx)

    def read(array, index):
        if not isinstance(index, Int):
            return select(array, index)
        context = array.ctx.ref()
        value = core.Z3_mk_select(context, array.ast, index.ast)
        plain = core.Z3_get_sort_kind(context, core.Z3_get_sort(context, value)) == z3.Z3_INT_SORT
        return (Int if plain else z3.z3._to_expr_ref)(value, array.ctx)

    either, z3.If = z3.If, choose
    select, z3.z3._array_select = z3.z3._array_select, read
    Int.is_int = lambda self: True  # The verifier has no other numbers.
    for name, make, listed in ("And", "and", True), ("Or", "or", True), ("Not", "not", False), ("Implies", "implies", False):
        replace(z3, name, make, Bool, Bool, listed)
    for name, make in ("__le__", "le"), ("__lt__", "lt"), ("__ge__", "ge"), ("__gt__", "gt"), ("__eq__", "eq"):
        replace(Int, name, make, Int, Bool)
    for name, make in ("__add__", "add"), ("__sub__", "sub"), ("__mul__", "mul"):
        replace(Int, name, make, Int, Int, True)


def savings(work, pool, full):
    """Run slop check with three changes, one after the other. Each has to print the same report as today, apart from the revision."""
    source, digest = (ROOT / "build/stage3.c").read_text(), "static Bytes sl_focus_digest(Bytes v_src);\n"
    # The compiler hashes itself for every request. Let it use the digest that its native cache already has.
    fast = source.replace("sl_focus_digest(sl_buf_take_bytes(", "slop_cache_digest(sl_buf_take_bytes(").replace(
        digest, digest + "static Bytes slop_cache_digest(Bytes data);\n")
    if fast.count("slop_cache_digest(") != source.count("slop_cache_digest(") + 3:
        raise ValueError("the compiler no longer hashes itself in the two places that this part changes")
    count("cc", "-std=c11", "-O2", f"-I{ROOT / 'bootstrap'}", "-pthread", write(work, "fast.c", fast), "-lm", "-o", work / "slopc")

    def patched(*patches):
        """The launcher runs the program that PYTHON names. Ours changes Z3's wrapper and then runs the verifier."""
        folder = work / patches[-1].__name__
        folder.mkdir()
        run_it = write(folder, "patched.py", "import runpy\nimport sys\n\nimport z3\n\n"
                       + "\n".join(map(inspect.getsource, patches)) + "".join(f"\n{patch.__name__}(z3)" for patch in patches)
                       + "\nsys.argv.pop(0)\nsys.path[0] = sys.argv[0].rpartition('/')[0]\nrunpy.run_path(sys.argv[0], run_name='__main__')\n")
        starter = write(folder, "python", f"""#!/bin/sh
case $1 in */lab/verified.py) set -- '{run_it}' "$@" ;; esac
exec '{PYTHON}' "$@"
""")
        starter.chmod(0o755)
        return f"SLOPC={work / 'slopc'}", f"PYTHON={starter}"

    changes = {"today": (), "a faster digest": (f"SLOPC={work / 'slopc'}",), "and two settings": patched(settings),
               "and thinner terms": patched(settings, thinner)}

    def reports(file):
        command = [ROOT / "slop", "check", "--json", "--std-root", ROOT / "std", *library(file), file]
        row = {change: count("env", *environment, *command, status=None) for change, environment in changes.items()}
        first, *others = ({**json.loads(n.said), "revision": None} for n in row.values())
        if any(other != first for other in others):
            raise ValueError(f"{file.name} gets another report after a change")
        return row

    files = {"smallest file": write(work, "least.slop", MAIN.lstrip()),
             **{f"400 of {family}": write(work, f"savings-{family}.slop", program("slop", family, 400)) for family in SLOP},
             "the UTF-8 reader": READER}
    groups = {name: {name: file} for name, file in files.items()}
    groups["our answers to Bend's evals"] = answers()
    groups[f"{TREE}, one of them"] = {TREE: answers()[TREE]}
    groups["files that Slop refuses"] = {file.name: file for file in sorted((HERE / "homework").glob("*/refused*.slop"))}
    jobs = {title: [pool.submit(reports, file) for file in group.values()] for title, group in groups.items()}
    return {title: {change: sum(job.result()[change] for job in running) for change in changes} for title, running in jobs.items()}


PARTS = {"start": start, "claims": claims, "edit": edit, "chart": chart, "tasks": tasks, "numbers": numbers, "programs": programs,
         "inside": inside, "savings": savings, "lean": large_lean}
SHORT = ("start", "claims", "edit", "chart")


def setup():
    """Say what the counts depend on."""
    model = re.search(r"model name\s*: (.+)", Path("/proc/cpuinfo").read_text())
    solver = run([PYTHON, "-c", "import platform, z3; print(platform.python_version(), 'and Z3', z3.get_version_string())"]).output.strip()
    return (f"Bend {VERSION}, Lean {LEAN}, Slop {slop_commit()[:8]}, Python {solver}, tiktoken {version('tiktoken')}, "
            f"{model[1] if model else platform.machine()}")


def saved_counts():
    return saved("checking") if (RESULTS / "checking.json").exists() else {}


def bare(n):
    return int(n.split()[-1]) if isinstance(n, str) else n


def slack(row, column, was):
    """How far may this number be from the saved one? Only instructions move from run to run, and who wins a close race."""
    if "tokens" in f"{row} {column}" or column in ("files", "tasks"):
        return 0
    if "percent" in column or "cheaper" in column:
        return 3 if "percent" in column else 1
    # The tool is spelled "bend". Rows about "Bend's evals" also count Slop.
    return (NEAR_BEND if "bend" in f"{row} {column}" else NEAR) * bare(was) + ROUNDING * isinstance(was, int)


def names(rows):
    return {f"{row}, {column}" for row, columns in rows.items() if isinstance(columns, dict) for column in columns}


def show(part, rows, known, whole):
    """Print one part. Return how many counts have a saved one, and what changed. Only a whole run can tell that a count is gone."""
    print(f"\n{part}")
    compared, moved = 0, []
    if known:
        moved += [f"{part}: {name} has no saved count" for name in sorted(names(rows) - names(known))]
        moved += [f"{part}: {name} is gone" for name in sorted(names(known) - names(rows)) if whole]
    for row, columns in rows.items():
        cells = []
        for column, n in columns.items():
            cells.append(f"{column} {n:,}" if isinstance(n, (int, float)) else f"{column} {n}")
            was, name = known.get(row, {}).get(column), f"{row}, {column}"
            # Cycles depend on other programs. The difference between two of Bend's counts moves more than they do.
            if was is None or "cycles" in name or "bend" in name and "each to" in name:
                continue
            compared += 1
            far = slack(row, column, was)
            # A run that was stopped only says "at least".
            if not isinstance(n, str) and bare(n) < bare(was) - far or not isinstance(was, str) and bare(n) > bare(was) + far:
                moved.append(f"{part}: {name} was {was}, now {n}")
        print(f"  {row}:", " | ".join(cells))
    return compared, moved


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("parts", nargs="*", choices=[[], *PARTS], metavar="PART", help=f"any of {', '.join(PARTS)}")
    parser.add_argument("--full", action="store_true", help="also count the parts and sizes that take longer")
    parser.add_argument("--save", action="store_true", help="replace the saved counts of these parts, which needs --full")
    options = parser.parse_args()
    if options.save and not options.full:
        parser.error("--save needs --full, so that all counts of a part come from one run")
    known = saved_counts()
    absent = [tool for tool in ("bend", "kernel", "source", "lean") if not available(tool)]
    if absent:
        print(f"Not here: {', '.join(absent)}. Their counts are left out. See python3 -m benchmarks.bend.toolchain --help")
    compared, moved, here = 0, [], setup()
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(JOBS) as pool:
        work = Path(folder)
        # Let Python keep the verifier's compiled files, as it does for everybody else, but outside the repository.
        os.environ.pop("PYTHONDONTWRITEBYTECODE", None)
        os.environ.update(environment(PYTHONPYCACHEPREFIX=str(work / "compiled")))
        warm = write(work, "warm.slop", program("slop", "turn", 78))
        for command in (slop, lambda file: slop(file, "--no-z3"), lambda file: focus(file, "--cache-dir", work / "warm")):
            command(warm)
        for part in options.parts or [part for part in PARTS if part in SHORT or options.full and part != "lean"]:
            try:
                rows = PARTS[part](work, pool, options.full)
            except Missing as error:
                print(f"\n{part}\n  left out. {error}")
                continue
            before = known.get(part, {})
            more, changed = show(part, rows, before, options.full and not absent)
            compared += more
            moved += changed
            if changed and before.get("measured with") != here:
                moved.append(f"  {part} was measured with {before.get('measured with')}, now with {here}")
            if options.save:
                rows = {**saved_counts(), part: {"measured with": here, **rows}}
                save("checking", {name: rows[name] for name in PARTS if name in rows})
    if moved:
        print(f"\nThese changed. Instructions may move by {NEAR:.0%}, or {NEAR_BEND:.0%} for Bend:", *moved, sep="\n")
    elif compared:
        print(f"\nAll {compared} saved numbers still hold. Instructions may move by {NEAR:.0%}, or {NEAR_BEND:.0%} for Bend.")
    return 1 if moved and not options.save else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Missing, instructions.Unavailable, ValueError) as error:
        sys.exit(str(error))
