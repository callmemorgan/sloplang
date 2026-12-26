"""Check what the results of pairs.py owe to our programs, our proofs and our choice of edits.

swaps     change the order of two operands in the published programs with a proof
bits      swap the operands of bit operations, in Slop with and without Z3
rewrites  write each comparison of the eight tasks in two ways that the task files don't use
names     rename the private functions of the Bend programs
helpers   take an expression out of a Slop program, with and without a contract
shown     run the inputs from Slop's messages with Slop's own evaluator
cost      count the user instructions of single checks
sizes     count the tokens of the laws and proofs in Bend's demos

bits, helpers and shown need no Bend. Without it, bits leaves out Bend's row.
"""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import shutil
from statistics import median
import sys
import tempfile
from time import thread_time
import tomllib
from unittest import mock

from benchmarks.instructions import measure
from bootstrap.sources import compiler_path
from lab import contracts, evaluate
from lab.focus_proof import Failure, explain, native
from lab.induction import loop_parts
from lab.verified import command_for

from .pairs import FOLDER, JOBS, TASKS, attempt, bare, change, count, finished, lay, tools
from .toolchain import ROOT, Missing, Ran, available, bend, environment, path, require, save, saved, slop


EXAMPLES = ROOT / "examples/contracts"
# What an operation becomes when its operands change places. The sums keep their name.
MIRROR = {"<": ">", ">": "<", "<=": ">=", ">=": "<=", "==": "==", "!=": "!=", "is_eq": "is_eq", "is_ne": "is_ne",
          "is_lt": "is_gt", "is_gt": "is_lt", "is_le": "is_ge", "is_ge": "is_le"}
SUMS = "+ * & | ^ +% *% +| *| +? *? .&. .|. .^. add mul min max".split()
OPPOSITE = {"<": "<=", "<=": "<", ">": ">=", ">=": ">"}


def spec_of(name):
    return tomllib.loads((FOLDER / name / "task.toml").read_text())


def edit_of(task, **wanted):
    return next(edit["slop"] for edit in spec_of(task)["edit"] if wanted.items() <= edit.items())


def close(text, at):
    """Find the end of the bracket that opens here."""
    depth = 0
    for i in range(at, len(text)):
        depth += (text[i] in "([{") - (text[i] in ")]}")
        if depth == 0:
            return i
    return at


def split(text, mark):
    """Split at a mark outside every bracket."""
    found, depth, start = [], 0, 0
    for i, letter in enumerate(text):
        depth += (letter in "([{") - (letter in ")]}")
        if depth == 0 and i >= start and text.startswith(mark, i):
            found.append(text[start:i])
            start = i + len(mark)
    return [*found, text[start:]]


def bend_places(text):
    """Yield the place, the mirror image and a wrong value of each sum, product, bit operation and comparison of numbers."""
    def place(start, end, name, new, kind):
        old = text[start:end]
        return start, end, new, f"{kind}.add({'1n' if kind == 'Nat' else 1}, {old})" if name in SUMS else f"Bool.not({old})"
    for call in re.finditer(r"\b(?:Cmp\.(is_\w\w)\(Nat\.cmp|(Nat|U32)\.(\w+))\(", text):
        end, name = close(text, call.end() - 1) + 1, call[1] or call[3]
        sides = ", ".join(split(text[call.end():end - 1], ", ")[::-1])
        if call[1]:
            yield place(call.start(), end + 1, name, f"Cmp.{MIRROR[name]}(Nat.cmp({sides}))", None)
        elif name in SUMS or name in MIRROR:
            yield place(call.start(), end, name, f"{call[2]}.{MIRROR.get(name, name)}({sides})", call[2])
    for bracket in re.finditer(r"\(", text):
        end = close(text, bracket.start()) + 1
        typed = split(text[bracket.end():end - 1], " : ")
        words = split(typed[0], " ")
        if typed[1:] in (["Nat"], ["U32"]) and len(words) == 3 and (words[1] in SUMS or words[1] in MIRROR):
            left, sign, right = words
            yield place(bracket.start(), end, sign, f"({right} {MIRROR.get(sign, sign)} {left} : {typed[1]})", typed[1])


def bend_programs():
    """Yield Bend's published evals up to their solutions and its demos without effects. All have a proof."""
    for file in sorted((path("source") / "evals").glob("*.bend")):
        head, mark, tail = file.read_text().partition("\n# solution")
        yield file.stem, None, head, mark + tail
    for main in sorted((path("source") / "demos").glob("p*_*/main.bend")):
        yield main.parent.name, main.parent, main.read_text(), ""


def bend_check(folder, text, *flags):
    with tempfile.TemporaryDirectory(prefix="pairs-") as work:
        if folder:
            shutil.copytree(folder, work, dirs_exist_ok=True)
        (Path(work) / ("main.bend" if folder else "PROOF.bend")).write_text(text)
        return finished(bend("PROOF.bend", *flags, cwd=work, timeout=900))


def subject(text):
    """Return main or, for a library, its first function."""
    return "main" if "\nfn main(" in f"\n{text}" else re.search(r"^(?:pub )?fn (\w+)", text, re.M)[1]


def slop_check(file, text):
    """Check a changed copy of a Slop file next to its neighbours."""
    with tempfile.TemporaryDirectory(prefix="pairs-") as work:
        for near in file.parent.glob("*.slop"):
            shutil.copy(near, work)
        copy = Path(work) / file.name
        copy.write_text(text)
        library = [] if (name := subject(text)) == "main" else ["--library", name]
        ran = finished(slop("check", "--root", work, *library, copy, timeout=900))
        return Ran(ran.status, ran.output.replace(f"{work}/", ""))


def tree(file):
    """Return the checked syntax tree of a Slop file."""
    name = subject(file.read_text())
    command = command_for(compiler_path(), ROOT, file, file.parent, subject=name)
    return contracts.Program(native([*map(str, command), "--proof-unit" if name == "main" else "--proof-library"]))


def slop_places(node, data):
    """Yield the same for the body of a Slop function, without its proof."""
    if node.kind in ("invariant", "prove", "ghost", "decreases"):
        return
    sign = "+" if node.kind == "add" else node.args[1].text if node.kind in ("compare", "binary") else ""
    # A chained comparison has more than two sides.
    if (sign in SUMS or sign in MIRROR) and len(node.args) < 4:
        a, b = (data[side.start:side.end].decode() for side in (node.args[0], node.args[-1]))
        if a != b and "mut " not in a + b:
            wrong = f"!(({a}){sign}({b}))" if sign in MIRROR else f"({a}){sign}0" if "?" in sign else "0"
            yield node.start, node.end, f"({b}){MIRROR.get(sign, sign)}({a})", wrong
    for child in node.args:
        yield from slop_places(child, data)


def survey(pool, jobs, check):
    """Check each program with swapped operands. Where the proof still passes, does a wrong value pass too?"""
    def one(job):
        name, old, swapped, wrong = job
        ran = check(name, swapped)
        return name, old, "breaks" if ran.status != 0 else "misses a wrong value too" if check(name, wrong).status == 0 else "passes"
    rows = list(pool.map(one, jobs))
    for name, old, what in rows:
        print(f"{name:32}{what:26}{old!r:.80}")
    found = Counter(what for *_, what in rows)
    return {"places": len(rows), "programs": len({name for name, *_ in rows}), **found,
            "rare": [f"{name}, {old}: {what}" for name, old, what in rows if found[what] < 9]}


def swaps(pool):
    """Change the order of two operands, one place at a time."""
    programs, jobs, folders = list(bend_programs()), [], {}
    unchanged = pool.map(lambda program: bend_check(program[1], program[2] + program[3]), programs)
    for (name, folder, text, tail), ran in zip(programs, unchanged):
        folders[name] = folder
        if ran.status != 0:
            print(name, "fails before any change")
            continue
        for part in re.finditer(r"^def (?!main\b).*?(?=^\S|\Z)", text, re.M | re.S):
            for start, end, *new in bend_places(part[0]):
                old = part[0][start:end]
                if new[0] != old:
                    before, after = text[:part.start() + start], text[part.start() + end:] + tail
                    jobs.append((name, old, *(before + value + after for value in new)))
    found = {"bend": survey(pool, jobs, lambda name, text: bend_check(folders[name], text))}

    jobs = []
    with tempfile.TemporaryDirectory(prefix="pairs-") as work:
        shutil.copytree(EXAMPLES, work, dirs_exist_ok=True)
        files = sorted(Path(work).glob("*.slop"))
        for file, program in zip(files, pool.map(tree, files)):
            data = file.read_bytes()
            for fn in program.functions.values():
                if fn.name != "main" and program.paths[fn.file] == str(file):
                    for start, end, *new in slop_places(fn.body, data):
                        texts = ((data[:start] + value.encode() + data[end:]).decode() for value in new)
                        jobs.append((file.name, data[start:end].decode(), *texts))
    return found | {"slop": survey(pool, jobs, lambda name, text: slop_check(EXAMPLES / name, text))}


def bits(pool):
    """Prove that b & a is a & b. Ask Slop the same for the other operations and for a complement."""
    def one(job):
        kind, sign, right, *flags = job
        with tempfile.TemporaryDirectory(prefix="pairs-") as work:
            file = Path(work) / "f.slop"
            file.write_text(f"fn f(a b:{kind})->{kind} !{{}}\n  ensures out==a {sign} {right}\n= {right} {sign} a\n")
            ran, instructions, *_ = measure([ROOT / "slop", "check", *flags, "--root", work, "--library", "f", file])
        return ran.returncode == 0, round(instructions / 1e9, 1), ran.stderr.decode().replace(f"{work}/", "")
    found = {}
    if available("kernel"):
        text = (FOLDER / "bits.bend").read_text()
        passes, proof = bend_check(None, text, "--verdict").status == 0, bare(text[text.index("\ndef "):])
        found["bend, U32, & with b and ~b"] = {"passes": passes, "tokens of proof": count(proof)}
        print("bend", found)
    every = ("with Z3", ("u8", "u16", "u32", "u64"), ("b", "~b"))
    for label, types, rights, *flags in (every, ("without Z3", ("u32",), ("b",), "--no-z3")):
        jobs = [(kind, sign, right, *flags) for sign in "&|^" for right in rights for kind in types]
        rows = list(zip(jobs, pool.map(one, jobs)))
        for (kind, sign, right, *_), (passes, instructions, message) in rows:
            print(f"{label:12}{kind:5}{right} {sign} a   {instructions:6} billion instructions  {'passes' if passes else message:.90}")
        fails = {f"{kind}, {right} {sign} a": row[1] for (kind, sign, right, *_), row in rows if not row[0]}
        found[label] = {"passes": f"{len(rows) - len(fails)} of {len(rows)}", "fails after billions of instructions": fails}
    return found


def our_programs():
    """Yield both versions of the Bend programs, each with its laws."""
    for version in ("bend", "sturdy bend"):
        for name in TASKS:
            with tempfile.TemporaryDirectory(prefix="pairs-") as work:
                yield name, version, lay(name, version, Path(work)).read_text(), (Path(work) / "LAWS.bend").read_text()


def tries(pool, items):
    """Put changed Bend programs through the runner's own test, which also makes sure that every result stays."""
    pairs = dict.fromkeys(item[:2] for item in items)
    before = dict(zip(pairs, pool.map(lambda pair: attempt(pair[0], spec_of(pair[0]), pair[1]), pairs)))

    def one(item):
        name, version, label, new = item
        change = {"name": label, "harmless": True, "bend": new, "sturdy": new}
        return attempt(name, spec_of(name), version, change, before[name, version])["passes"]
    found = {}
    for (name, version, label, _), passes in zip(items, pool.map(one, items)):
        print(f"{name:10}{version:13}{label:20}{'passes' if passes else 'breaks'}")
        found.setdefault(f"{version}, {label}", []).append(passes)
    return {label: f"{sum(passed)} of {len(passed)}" for label, passed in found.items()}


def ways(test):
    """Ask the same question in two more ways. One negates the opposite question from the other side, one uses a sum."""
    a, sign, b, x, y = test.groups()
    if x:
        return f"Bool.not(Nat.is_ne({y}, {x}))", f"Nat.is_eq({x}, Nat.add({y}, 0n))"
    low, high = (a, b) if sign[0] == "<" else (b, a)
    low = low if "=" in sign else f"1n+{low}"
    return f"Bool.not(({b} {OPPOSITE[sign]} {a} : Nat))", f"Nat.is_eq(Nat.sub({low}, {high}), 0n)"


def rewrites(pool):
    """Write each comparison of the tasks in two ways that the task files don't use."""
    test = re.compile(r"\((\w+) ([<>]=?) (\w+) : Nat\)|Nat\.is_eq\((\w+), (\w+)\)")
    return tries(pool, [(name, version, label, [old[0], new]) for name, version, text, _ in our_programs()
                        for old in test.finditer(text) for label, new in zip(("negated", "with arithmetic"), ways(old))])


def names(pool):
    """Rename each Bend function that the laws don't mention, but only in the program."""
    return tries(pool, [(name, version, "another name", [re.sub(rf"\b{private}\b", f"{private}_2", text)])
                        for name, version, text, laws in our_programs()
                        for private in re.findall(r"^def (\w+)", text, re.M) if f".{private}(" not in laws])


def helpers(pool):
    """Take an expression out of a Slop program. Does the caller's proof survive, and does it notice a mistake?"""
    header, jobs, rows = re.compile(r"^(fn (\w+)\(.*\)->\w+ !\{\}) = (.*)$", re.M), [], {}
    for name, item in tomllib.loads((FOLDER / "helpers.toml").read_text()).items():
        file = FOLDER / name / f"{name}.slop" if name in TASKS else EXAMPLES / f"{name}.slop"
        text = file.read_text()
        private = change(text, item.get("edit") or edit_of(name, kind="extract a helper"))
        stored = change(text, item["lambda"])
        match = header.search(private)
        helper, body = match[2], match[3]
        variants = {"private function": private, "with ensures out==BODY": header.sub(r"\1\n  ensures out==(\3)\n= \3", private),
                    "stored function": stored, "with a mistake": change(stored, item["wrong"])}
        bound = item.get("bound")
        if bound:
            variants["with both clauses"] = variants["with ensures out==BODY"].replace(
                match[1], match[1] + f"\n  requires {bound}")
        else:
            variants["wrong private function"] = change(private, item["private_wrong"])
        for kind, new in variants.items():
            jobs.append((name, kind, helper, bound, body, count(bare(new)) - count(bare(text)), pool.submit(slop_check, file, new)))
    for name, kind, helper, bound, body, tokens, job in jobs:
        ran = job.result()
        rows.setdefault(name, {})[kind] = {"passes": ran.status == 0, "tokens added": tokens}
        if kind == "private function" and bound:
            if ran.status != 1 or f"requires {bound} to {helper}" not in ran.output:
                raise ValueError(f"{name}: expected a bound for {helper}\n{ran.output}")
        elif kind == "wrong private function":
            if ran.status != 1 or not re.search(r"(?m)^\w+\(\w+=", ran.output) or f" {helper} —" in ran.output:
                raise ValueError(f"{name}: expected a counterexample in the caller of {helper}\n{ran.output}")
        elif kind in ("private function", "with both clauses") or kind == "with ensures out==BODY" and not bound:
            if ran.status or "verified source" not in ran.output:
                raise ValueError(f"{name}: expected a proof using {helper}\n{ran.output}")
        why = " / ".join(ran.output.splitlines()[:4]) if ran.status else ""
        if kind == "private function":
            why = ran.output.splitlines()[-1] if bound else f"{helper} proves the caller without ensures out==({body})"
        print(f"{name:13}{kind:24}{'breaks' if ran.status else 'passes'} {tokens:+4} tokens  {why:.230}")
    return rows


def shown(pool):
    """Run the shown inputs with lab/evaluate.py, which --outcomes already uses. Does a run reach the loop state shown?"""
    def one(job):
        name, _, item = job
        with tempfile.TemporaryDirectory(prefix="pairs-") as work:
            file = Path(work) / f"{name}.slop"
            file.write_text(change((FOLDER / name / file.name).read_text(), item["slop"]))
            ran = slop("check", "--json", "--root", work, "--library", name, file)
            info = json.loads(ran.output) if ran.status else {}
            return info.get("diagnostics", [info])[0], tree(file)

    def plain(value):
        if not isinstance(value, dict):
            return value
        size, default, items = evaluate.sparse(value)
        return [items.get(i, default) for i in range(size)]

    def loop(self, node):
        """Run a loop as the evaluator does. Note the variables each time it starts over and when it ends."""
        _, measured, body = loop_parts(node)

        def turn(goes_on):
            states.append({name: list(value) if isinstance(value, list) else value for name, value in self.env.items()})
            for item in body if (more := goes_on()) else ():
                self.step(item)
            return more
        if measured is not None:
            while turn(lambda: self.expr(node.args[0])):
                pass
            return
        low, high = self.expr(node.args[1]), self.expr(node.args[2])
        for i in range(low, max(low, high) + 1):
            self.env[node.args[0].text] = i
            turn(lambda: i < high)

    def fine(program, fn, inputs):
        try:
            return "satisfied" if evaluate.permits(program, fn, inputs, evaluate.call(program, fn, inputs)) else "violated"
        except evaluate.Stopped:
            return "stopped"
    messages = {"satisfied": "keeps its promise on this input", "violated": "breaks its promise on this input",
                "stopped": "stops on this input"}
    rows, slowest = Counter(), 0
    jobs = [(name, group, item) for name in TASKS for group in ("bug", "edit") for item in spec_of(name)[group]]
    for (name, group, item), (info, program) in zip(jobs, pool.map(one, jobs)):
        if "inputs" not in info:
            if group == "bug" or item["name"] == "other side of equals" or item["kind"] == "extract a helper" and info:
                raise ValueError(f"{name} {item['name']}: unexpected verdict {info}")
            continue
        fn = next(fn for fn in program.functions.values() if fn.name == name)
        start = thread_time()
        verdict = fine(program, fn, info["inputs"])
        slowest = max(slowest, thread_time() - start)
        if ((verdict == "satisfied") != (group == "edit") or info.get("execution", {}).get("status") != verdict
                or messages[verdict] not in explain(info)):
            raise ValueError(f"{name} {item['name']}: expected {verdict}, got {info}")
        words = f"{group}, the run {'keeps' if verdict == 'satisfied' else 'breaks'} the promise"
        if heads := info.get("loop_heads"):
            states, want = [], {key: plain(value) for key, value in heads[0]["values"].items()}
            with mock.patch.object(evaluate.Body, "loop", loop):
                fine(program, fn, info["inputs"])
            words += f" and {'reaches' if any(want.items() <= state.items() for state in states) else 'never reaches'} the loop state"
        rows[words] += 1
        print(f"{name:10}{item['name']:36}{words}")
    return {**rows, "slowest verdict in milliseconds": round(1000 * slowest, 1)}


def cost(pool):
    """Count billions of user instructions. Slop is a Python program, which starts faster once its bytecode is cached."""
    with tempfile.TemporaryDirectory(prefix="pairs-") as work:
        work, jobs = Path(work), {}
        warm = ["env", "-u", "PYTHONDONTWRITEBYTECODE", f"PYTHONPYCACHEPREFIX={work}/cache", ROOT / "slop", "check"]
        cold = ["env", "PYTHONDONTWRITEBYTECODE=1", f"PYTHONPYCACHEPREFIX={work}/empty", ROOT / "slop", "check"]
        for name in TASKS:
            (folder := work / name).mkdir()
            tail = ["--root", folder, "--library", name, lay(name, "slop", folder)]
            proof = ["env", "-C", folder, *(f"{key}={value}" for key, value in environment().items()), path("bend"), "PROOF.bend"]
            jobs |= {f"{name}, bend": proof, f"{name}, bend --verdict": [*proof, "--verdict"],
                     f"{name}, slop": [*warm, *tail], f"{name}, slop without bytecode": [*cold, *tail]}
        edited = work / "edited/insert.slop"
        edited.parent.mkdir()
        edited.write_text(change((work / "insert/insert.slop").read_text(), edit_of("insert", name="opposite question")))
        other = ["--root", edited.parent, "--library", "insert", edited]
        jobs |= {"insert, slop --no-z3": [*warm, "--no-z3", *tail], "insert with an edit, slop": [*warm, *other],
                 "insert with an edit, slop --no-z3": [*warm, "--no-z3", *other]}
        for first in ("insert, slop", "insert, slop --no-z3"):
            measure(jobs[first])
        rows = {}
        for label, (ran, instructions, *_) in zip(jobs, pool.map(measure, jobs.values())):
            rows[label] = round(instructions / 1e9, 1)
            print(f"{label:36}{rows[label]:6}", ran.stderr.decode().replace(f"{edited.parent}/", "")[:200] if ran.returncode else "passes")
    kinds = ("bend", "bend --verdict", "slop", "slop without bytecode")
    return {"medians": {kind: median(rows[f"{name}, {kind}"] for name in TASKS) for kind in kinds}, **rows}


def sizes(pool):
    """Count tokens without comments and imports. The promise is in LAWS.bend and SPEC.bend, the proof in PROOF.bend."""
    rows = {}
    for proof in sorted((path("source") / "demos").glob("*/PROOF.bend")):
        files = {file.name: count(bare(file.read_text())) for file in proof.parent.glob("*.bend")}
        promise = files["LAWS.bend"] + files.get("SPEC.bend", 0)
        rows[proof.parent.name] = {"program": files["main.bend"], "promise": promise, "proof": files["PROOF.bend"]}
        print(f"{proof.parent.name:22}{rows[proof.parent.name]}  {files['PROOF.bend'] / promise:.1f} tokens of proof for each of promise")
    return rows


CHECKS = {check.__name__: check for check in (swaps, bits, rewrites, names, helpers, shown, cost, sizes)}
SLOP_ONLY = {"bits", "helpers", "shown"}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("checks", nargs="*", choices=[[], *CHECKS], metavar="CHECK", help="default: all of them")
    chosen = parser.parse_args().checks or CHECKS
    if not SLOP_ONLY.issuperset(chosen):
        require("bend", "kernel", "source")
    found = {}
    with ThreadPoolExecutor(JOBS) as pool:
        for name in chosen:
            print(f"\n{name}: {CHECKS[name].__doc__}", flush=True)
            found[name] = CHECKS[name](pool)
            print(json.dumps(found[name], indent=1), flush=True)
    versions, old = tools(), saved("pairs_checks")
    if len(found) < len(CHECKS) and (old["versions"] != versions or not available("kernel")):
        print("\nNot saved, because the saved results come from other versions. Run every check to replace them.")
        return 0
    found = old | found
    save("pairs_checks", {"versions": versions, **{name: found[name] for name in CHECKS if name in found}})
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Missing, ValueError, Failure) as error:
        sys.exit(str(error))
