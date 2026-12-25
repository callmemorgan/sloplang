"""What does an agent read after a wrong edit, and what can it ask the tool?

  slips     twelve ordinary mistakes, each at the same place of the same program in both languages
  recorded  every compiler message that a model met in the Slop trials of benchmarks/kernels
  random    five kinds of slips at random places in both projects' own programs
  lookups   what it costs to learn the language or to look something up
  hole      what each tool says about an unfinished function
  round     what it costs to get from a wrong edit to a verdict, and which checks notice the slip

Only recorded runs without Bend.

A message is enough on its own if an agent that knows the language, but can't
see the program, could write the edit. That takes four things. The message has
to point at the right place (place), quote the wrong line (text), contain every
word that the fix adds and that the language's card or guide doesn't explain
(words), and say what's wrong (clear). A type mismatch is only clear if both
types are there. For other mistakes, slips.toml quotes the words that make a
message clear. Everything else is computed.

This is a rule and not a trial. Slop quotes a broken promise but never the code
that is wrong, so its messages can't pass alone. That's why the rule also judges
every message together with the code that an agent can look at next.

Tokens are o200k_base. Folders are cut from every path before counting, because
both tools print the full path of the file.
"""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from functools import cache
from hashlib import sha256
import json
import os
from pathlib import Path
from random import Random
import re
import shlex
import shutil
from statistics import fmean, median
import sys
import tempfile
import tomllib

from benchmarks.encodings import counters
from benchmarks.instructions import Unavailable, measure
from benchmarks.kernels import edits, trials
from bootstrap.sources import compiler_path
from .toolchain import HERE, RESULTS, ROOT, Missing, bend, environment, path, require, run, save, saved, slop, slop_commit


# Both tools print the real path of a file, so a link would stay in every message.
tempfile.tempdir = os.path.realpath(tempfile.gettempdir())
FOLDER = HERE / "messages"
JOBS = int(os.environ.get("BEND_JOBS", 3))
SIDES = ("slop", "bend")
PIECE = re.compile(r"[A-Za-z_]\w*|\d+")
PLACES = {"slop": re.compile(r"^(\S*?):(\d+):(\d+)", re.M), "bend": re.compile(r"^--> (.*):(\d+):(\d+)$", re.M)}
# The program behind `slop check --no-verify`. It can read a changed file from its input.
SLOPC = compiler_path()
# Does a sketch of a better Slop message add what the compiler knows, and how many lines of code does it quote?
SKETCHES = {"with the line": (False, 1), "with facts": (True, 0), "with facts and the line": (True, 1),
            "with facts and three lines": (True, 3)}
SHOWN = (("slop", "text"), ("slop", "then Focus"), ("slop", "with facts and the line"), ("bend", "text"), ("bend", "then the file"))
OFFSETS = re.compile(r"(: \w+) \d+ \d+ ")
# Where does a function start, and which names does it bind?
START = {"slop": re.compile(r"(?:pub )?fn "), "bend": re.compile(r"(?:@unsafe )?def |law ")}
BIND = {"slop": re.compile(r"\b(?:let(?: mut)?|for|ghost) (\w+)|\((\w+)\) =>|[(,]((?:\w+ )*\w+):|\|(\w+(?: \w+)*)\|"),
        "bend": re.compile(r"[(,]\s*[-+~]?([a-z_]\w*)\s*:|^\s+case (.*):$|^\s+([^=<\n]*?) (?:=|<-) |([a-z_]\w*) =>", re.M)}
NAME = re.compile(r"(?<![\w.])[a-z_]\w*")
REVISION = sha256(b"postage").hexdigest()
count = counters()["o200k_base"]


def slips(kind="slip"):
    return tomllib.loads((FOLDER / "slips.toml").read_text())[kind]


def tidy(text, folder):
    """Cut the folder from every path. A revision depends on the folder's name, so put the same one into every message."""
    return re.sub(r"\b[0-9a-f]{64}\b", REVISION, text.replace(f"{folder}/", ""))


def pieces(text):
    """Return the names and numbers in a text. A dotted name counts as its parts."""
    return set(PIECE.findall(text))


def bound(side, code):
    """Return the names of parameters and variables, in the order in which the code binds them."""
    names = (name for groups in BIND[side].findall(code) for name in NAME.findall(" ".join(groups)))
    return dict.fromkeys(name for name in names if name not in ("in", "mut", "_"))


def scope(side, lines, at):
    """Return the names that a function has bound up to a line, also those from blocks that have ended."""
    first = next((i for i in range(at, -1, -1) if START[side].match(lines[i])), 0)
    return bound(side, "\n".join(lines[first:at + 1]))


@cache
def reference(side):
    """Return the names that the language's own reference shows in code, without those that an example defines for itself."""
    if side == "bend":
        require("source")
    text = {"slop": ROOT / "design/card.md", "bend": path("source") / "guide/GUIDE.md"}[side].read_text()
    code = "\n".join(re.findall(r"^```\w*\n(.*?)^```", text, re.M | re.S) + re.findall(r"`([^`\n]+)`", text))
    code = re.sub(r"(?:#|//) .*", "", code)  # Bend's guide explains much in comments, and their words aren't names.
    own = {*bound(side, code), *re.findall(r"\b(?:fn|def|law|type) (\w+)", code)}
    return frozenset(word for word in pieces(code) - own if not word.isdigit())


def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"this text occurs {text.count(old)} times:\n{old}")
    return text.replace(old, new)


# Judging one message


def indent(line):
    return len(line) - len(line.lstrip())


def changes(right, wrong):
    """Return the hunks of the fix as line ranges in the wrong program and the lines that it writes."""
    right, wrong = right.splitlines(), wrong.splitlines()
    codes = SequenceMatcher(None, wrong, right, autojunk=False).get_opcodes()
    return [(range(a, b), right[c:d]) for tag, a, b, c, d in codes if tag != "equal"]


def head(lines, at, depth):
    """Return the line that opens the block around a position."""
    return next((i for i in range(at - 1, -1, -1) if lines[i].strip() and indent(lines[i]) < depth), None)


def judge(message, line, right, wrong, *, known=frozenset(), types=(), top=False):
    """Say whether a message has the right place, the wrong text, all the words of the fix and both types of a mismatch."""
    lines, place, text, words = wrong.splitlines(), False, top, set()
    # Bend puts a line number and a bar before each line of code that it quotes.
    quoted = {re.sub(r"^\s*\d*\s*>?\| ", "", l).strip() for l in message.splitlines()}
    for span, written in changes(right, wrong):
        old = [lines[i] for i in span]
        words |= pieces("\n".join(written)) - pieces("\n".join(old))
        near = {head(lines, span.start, indent((old or written)[0]))} - {None}
        place |= line - 1 in span or line - 1 in near
        # A fix that only adds lines has no wrong text. Then the block or a neighbor shows where it goes.
        near = {lines[i].strip() for i in near | {span.start - 1, span.start} if 0 <= i < len(lines) and pieces(lines[i])}
        text |= bool(near & quoted) if not old else {l.strip() for l in old} <= quoted
    # An import always goes to the top, so its place needs no pointer.
    return {"place": place or top, "text": text, "missing": sorted(words - pieces(message) - known),
            "clear": pieces(" ".join(types)) <= pieces(message)}


def short(name):
    return re.sub(r"[\w./-]+\.slop\.", "", name)


def types(note):
    """Return both types of a mismatch from the compiler's JSON, or nothing for another error."""
    return (short(note["expected"]), short(note["actual"])) if note["message"] == "type mismatch" else ()


def facts(note, source):
    """Return what Slop's compiler has in hand about an error and leaves out of its text."""
    said = source.encode()[note["start"]:note["end"]].decode(errors="replace")
    if types(note):
        return " (expected {}, got {})".format(*types(note))
    if "missing" in note:
        return f" (missing {short(note['missing'])})"
    if note["message"].startswith("wrong number of") and (name := PIECE.match(said)):
        made = re.search(rf"^(?:pub )?((?:fn {name[0]}\b.*?->\s*[^\s{{=]+)|(?:type {name[0]}\b.*))", source, re.M)
        return f" ({made[1]})" if made else ""
    if re.match(r"unknown|.*reserved keyword", note["message"]):
        known = ", ".join(scope("slop", source.splitlines(), note["line"] - 1)) if note["message"] == "unknown local" else ""
        return f" {said}" + f" (known: {known})" * bool(known)
    return ""


def sketch(message, note, source, added=True, lines=1):
    """Drop the byte offsets from a message, add the facts and quote some lines. Slop doesn't print this. It's a sketch of the cost."""
    if note["category"] == "proof":
        return message
    at = note["line"] - 1
    code = source.splitlines()[max(at - lines // 2, 0):at + lines // 2 + 1] if lines else []
    return "\n".join([OFFSETS.sub(r"\1 ", message).rstrip() + (facts(note, source) if added else ""),
                      *("  " + line.strip() if lines == 1 else line for line in code)]) + "\n"


def declaration(side, source, line):
    """Return the function around a line, the way an agent would read it from the file."""
    lines = source.splitlines()
    first = max((i for i in range(line) if START[side].match(lines[i])), default=0)
    last = next((i for i in range(first + 1, len(lines)) if re.match(r"[\w#/@]", lines[i])), len(lines))
    return "\n".join(lines[first:last]).rstrip() + "\n"


def looks(side, file, source, line, text, note):
    """Return the message with the code that an agent looks at next. For Slop, add our sketches and what Focus shows."""
    views = {"then the function": declaration(side, source, line), "then the file": source}
    if side == "bend":
        return {form: text + code for form, code in views.items()}
    views["then Focus"] = ""
    if name := re.match(r"(?:pub )?fn (\w+)", views["then the function"]):  # The error may also be in another file.
        root = ROOT if file.is_relative_to(ROOT) else file.parent
        status, view = slop("focus", name[1], "--file", file, "--root", root, "--overlay-stdin", stdin=source)
        if status:
            raise ValueError(f"Focus doesn't show {name[1]}:\n{view}")
        views["then Focus"] = tidy(view, file.parent)
    messages = {form: sketch(text, note, source, *how) for form, how in SKETCHES.items()}
    for form, code in views.items():
        messages |= {form: text + code, f"with facts, {form}": messages["with facts"] + code}
    return messages


# Twelve slips


def attempt(side, item, folder, right=False):
    """Put one slip into a copy of the program. Return both versions and the tool's messages."""
    program, files = item.get("program", "postage"), item[side]
    file = files.get("file", f"{program}.{side}")
    for source in FOLDER.glob(f"*.{side}"):
        shutil.copy(source, folder)
    good = (folder / file).read_text()
    bad = good if right else once(good, files["right"].lstrip("\n") if "\n" in files["right"] else files["right"],
                                  files["wrong"].lstrip("\n"))
    (folder / file).write_text(bad)
    clean = lambda ran: ran._replace(output=tidy(ran.output, folder))
    if side == "bend":
        gate = "PROOF.bend" if program == "postage" else file
        return good, bad, {"text": clean(bend(gate, cwd=folder))}
    library = ["--library", "price"] if program == "postage" else []
    return good, bad, {"text": clean(slop("check", *library, folder / file)),
                       "json": clean(slop("check", "--json", *library, folder / file))}


def study(item):
    """Judge every message about one slip, alone and together with the code that an agent can look at next."""
    row = {"name": item["name"], "mistake": item["mistake"]}
    for side in SIDES:
        with tempfile.TemporaryDirectory() as work:
            good, bad, ran = attempt(side, item, Path(work))
            messages = {form: result.output for form, result in ran.items()}
            text, note = messages["text"], {"message": ""}
            name, line, _ = PLACES[side].findall(text)[-1 if side == "bend" else 0]
            file, line = Path(work) / name, int(line)
            if side == "slop":
                note = json.loads(messages["json"].splitlines()[0])
            messages |= looks(side, file, file.read_text(), line, text, note)
        for form, message in messages.items():
            says = dict(item[side].get("json" if form == "json" else "text", {}))
            if form in ran and ran[form].status != 1:
                raise ValueError(f"{item['name']}: the {side} gate gave status {ran[form].status}\n{message}")
            if form in ran and (gone := [quote for quote in says.values() if quote not in message]):
                raise ValueError(f"{item['name']}: the {side} {form} message no longer says {gone}\n{message}")
            known = reference(side) | set(item.get("free", ()))
            verdict = judge(message, line, good, bad, known=known, types=types(note), top=item.get("top", False))
            verdict["clear"] &= "reason" in says or {"expected", "found"} <= says.keys()
            row.setdefault(side, {})[form] = {
                "tokens": count(message), **({"says": sorted(says)} if form in ran else {}), **verdict,
                "enough": verdict["place"] and verdict["text"] and not verdict["missing"] and verdict["clear"], "message": message}
        row[side]["why"] = item[side]["why"]
    return row


def working():
    """The unchanged programs have to pass, or a message could come from something else."""
    for program in ("postage", "notice"):
        for side in SIDES:
            with tempfile.TemporaryDirectory() as work:
                _, _, ran = attempt(side, {"program": program, side: {}}, Path(work), right=True)
            if ran["text"].status:
                raise ValueError(f"{program}.{side} fails without a slip:\n{ran['text'].output}")


def twelve():
    working()
    with ThreadPoolExecutor(JOBS) as pool:
        rows, more = list(pool.map(study, slips())), list(pool.map(study, slips("more")))
    totals = {}
    for side in SIDES:
        for form in (form for form in rows[0][side] if form != "why"):
            cells = [row[side][form] for row in rows]
            totals[f"{side} {form}"] = {
                "tokens": sum(cell["tokens"] for cell in cells), "largest": max(cell["tokens"] for cell in cells),
                "words": sum(not cell["missing"] for cell in cells),
                **{key: sum(cell[key] for cell in cells) for key in ("place", "text", "clear", "enough")}}
            if form in ("text", "json"):
                said = Counter(fact for cell in cells for fact in cell["says"])
                totals[f"{side} {form}"] |= {fact: said[fact] for fact in ("expected", "found", "reason", "fix")}
    detailed = {"why", "json", *(form for _, form in SHOWN)}
    for forms in (row[side] for row in rows + more for side in SIDES):
        for form in forms:
            # Keep the file small. --show prints everything about one slip.
            if form not in detailed:
                forms[form] = {key: forms[form][key] for key in ("tokens", "enough")}
            elif form not in ("why", "text", "with facts and the line"):
                del forms[form]["message"]
    return {"totals": totals, "repaired from Slop's answer alone": blind(), "slips": rows, "more": more}


def blind():
    """Repair two slips with edits made from nothing but Slop's answer, although our rule calls neither answer enough."""
    items, repaired = {item["name"]: item for item in slips()}, {}
    with tempfile.TemporaryDirectory() as work:
        file = Path(work) / "postage.slop"
        _, bad, ran = attempt("slop", items["argument_type"], Path(work))
        note, code = json.loads(ran["json"].output.splitlines()[0]), bad.encode()
        start, end = note["file_span"]
        file.write_bytes(code[:start] + f"{note['expected']}(".encode() + code[start:end] + b")" + code[end:])
        repaired["argument_type, JSON"] = not slop("check", "--library", "price", file).status
        _, bad, ran = attempt("slop", items["broken_promise"], Path(work))
        case, was, wanted = (re.search(found, ran["text"].output)[1] for found in (r'zone="(\w+)"', r"out=(\d+)", r"out==(\d+)"))
        file.write_text(once(bad, f"{case} => {was}", f"{case} => {wanted}"))
        repaired["broken_promise, text"] = not slop("check", "--library", "price", file).status
    return repaired


# The same slips at random places in the projects' own programs


KINDS = ("misspelled call", "dropped argument", "swapped arguments", "dropped case", "wrong variable")
CALL = re.compile(r"(?<![\w.])([A-Za-z_][\w.]*)\(")
# A name before a bracket is a call. In Bend, a dot is a part of the name.
USE = {"slop": re.compile(NAME.pattern + r"(?![\w(])"), "bend": re.compile(NAME.pattern + r"(?![\w.(])")}
# Declarations, patterns and comments are no place for a slip. A quote could hide a bracket.
OTHER = {"slop": re.compile(r"""\s*(?:pub|fn|type|use|requires|ensures)\b|.*(?://|"|')"""),
         "bend": re.compile(r"""\s*(?:def|law|type|import|for|exs|case)\b|.*(?:#|"|')|\s*@""")}
ARM = {"slop": re.compile(r"\s+[A-Z]\w*(?:\(\w+\))?(?: \| [A-Z]\w*)* => .*,$"), "bend": re.compile(r"\s+case .*:$")}


def corpus(side):
    """Return the programs that each project's authors wrote and that pass a check as they are."""
    if side == "bend":
        files = sorted((path("source") / "demos").glob("*/main.bend"))
    else:
        files = [file for folder in ("apps", "examples", "tools") for file in sorted((ROOT / folder).glob("*.slop"))
                 if "fn main(" in file.read_text()]
    return {file: file.read_text() for file in files if not check(side, file, file.read_text()).status}


def check(side, file, text, *flags):
    """Check a changed copy of a program where its imports still work. Never run it."""
    if side == "slop":
        # The verifier can't take most of these programs yet, so this is the check without proofs.
        ran = run([SLOPC, "--file", file, "--root", ROOT, "--no-verify", "--overlay-stdin", *flags], stdin=text)
        return ran._replace(output=tidy(ran.output, file.parent) if ran.status else "")
    with tempfile.TemporaryDirectory() as work:
        for other in file.parent.glob("*.*"):
            shutil.copy(other, work)
        (Path(work) / file.name).write_text(text)
        ran = bend(file.name, "--check-only", cwd=work)
    return ran._replace(output=tidy(ran.output, work))


def arguments(side, line, at):
    """Return the spans of a call's arguments, or nothing if the call doesn't end on this line."""
    spans, start, depth = [], at, 0
    for i in range(at, len(line)):
        # In Bend, a type's arguments stand in angle brackets without a space before them.
        angle = side == "bend"
        if line[i] in "([{" or angle and line[i] == "<" and line[i - 1].isalnum() and line[i + 1:i + 2] not in (" ", "="):
            depth += 1
        elif line[i] in ")]}" or angle and line[i] == ">" and depth and line[i - 1] not in "-= ":
            if not depth:
                return [*spans, (start, i)] if line[start:i].strip() else []
            depth -= 1
        elif line[i] == "," and not depth:
            spans.append((start, i))
            start = i + 1
    return []


def places(side, text):
    """Yield every place for a slip, with the changed program."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        put = lambda new: "\n".join([*lines[:i], *new, *lines[i + 1:]]) + "\n"
        if not OTHER[side].match(line):
            for call in CALL.finditer(line):
                # An arm in Slop starts with a pattern that looks like a call.
                if side == "slop" and "=>" in line[call.end():] and line.lstrip()[:1].isupper():
                    continue
                spans = arguments(side, line, call.end())
                yield "misspelled call", put([line[:call.end(1)] + "s" + line[call.end(1):]])
                if len(spans) > 1:
                    (a, b), (c, d), end = spans[0], spans[1], spans[-1]
                    yield "dropped argument", put([line[:end[0] - 1] + line[end[1]:]])
                    if (one := line[a:b].strip()) != (two := line[c:d].strip()):
                        yield "swapped arguments", put([line[:a] + two + line[b:c] + line[c:d].replace(two, one, 1) + line[d:]])
            known, after = scope(side, lines, i), max((found.end() for found in BIND[side].finditer(line)), default=0)
            for use in USE[side].finditer(line, after):
                if use[0] in known:
                    yield "wrong variable", put([line[:use.start()] + "nosuch" + line[use.end():]])
        if side == "slop" and ARM[side].match(line):
            yield "dropped case", put([])
        elif ARM[side].match(line):
            end = next((j for j in range(i + 1, len(lines)) if lines[j].strip() and indent(lines[j]) <= indent(line)), len(lines))
            # Leave at least one other case in the match.
            near = [lines[j] for j in (end, i - 2, i - 3) if 0 <= j < len(lines)]
            if any(other.startswith(line[:indent(line)] + "case ") for other in near):
                yield "dropped case", "\n".join([*lines[:i], *lines[end:]]) + "\n"


def random_slips(each=100, most=8, seed=2026):
    """Make the same number of every kind of slip in both languages, with a few at most per program."""
    require("bend", "source")
    result = {}
    for side in SIDES:
        programs, chosen = corpus(side), []
        sites = [(kind, file, wrong) for file, text in programs.items() for kind, wrong in places(side, text)]
        Random(seed).shuffle(sites)
        for kind in KINDS:
            used = Counter()
            for site in sites:
                if site[0] == kind and used[site[1]] < most and used.total() < each:
                    used[site[1]] += 1
                    chosen.append(site)
        with ThreadPoolExecutor(JOBS) as pool:
            rows = list(pool.map(lambda site: random_slip(side, *site, programs[site[1]]), chosen))
        kinds = {kind: summary([row for row in rows if row["kind"] == kind]) for kind in KINDS}
        total = summary(rows)
        for form, cell in total["messages"].items():
            # Every kind counts the same. Bend's programs swap arguments of one type more often, and no tool can catch those.
            cell["percent"] = round(100 * fmean(kinds[kind]["messages"][form]["enough"] / kinds[kind]["caught"] for kind in KINDS), 1)
        result[side] = {"programs": len(programs), "lines": sum(len(text.splitlines()) for text in programs.values()),
                        "places": Counter(site[0] for site in sites), **kinds, "all": total}
        if cost := [row["types"] for row in rows if row.get("types")]:
            result[side]["tokens of both types"] = {"mismatches": len(cost), "median": median(cost), "largest": max(cost)}
    return result


def random_slip(side, kind, file, wrong, right):
    ran = check(side, file, wrong)
    row = {"kind": kind, "caught": bool(ran.status), "messages": {}}
    if not ran.status:
        return row
    found = PLACES[side].findall(ran.output)
    name, line, _ = found[-1 if side == "bend" else 0] if found else ("", 0, 0)
    line, note = int(line) if name == file.name else 0, {"message": ""}
    if side == "slop":
        note = json.loads(check(side, file, wrong, "--json").output.splitlines()[0])
    messages = {"text": ran.output, **looks(side, file, wrong, line, ran.output, note)}
    if types(note):
        row["types"] = count(messages["with facts"]) - count(sketch(ran.output, note, wrong, False, 0))
    if side == "bend":
        # What is each part of the message worth? Leave one out at a time.
        messages["no variables"] = re.sub(r"^Context:\n(?:- .*\n(?:(?![-L]).*\n)*)+", "", ran.output, flags=re.M)
        messages["no code"] = re.sub(r"^\s*\d*\s*>?\|.*\n", "", ran.output, flags=re.M)
    for form, message in messages.items():
        verdict = judge(message, line, right, wrong, known=reference(side), types=types(note))
        verdict["words"] = not verdict.pop("missing")
        row["messages"][form] = {"tokens": count(message), **verdict, "enough": all(verdict.values())}
    return row


def summary(rows):
    caught = [row["messages"] for row in rows if row["caught"]]
    result = {"slips": len(rows), "caught": len(caught), "messages": {}}
    for form in caught[0]:
        cells = [messages[form] for messages in caught]
        tokens = [cell["tokens"] for cell in cells]
        result["messages"][form] = {"median": median(tokens), "largest": max(tokens), "sum": sum(tokens),
                                    **{key: sum(cell[key] for cell in cells) for key in ("place", "text", "words", "clear", "enough")}}
    return result


# Messages that models really met


def noted(file):
    """Return the compiler's JSON about a program, or nothing if there's no error."""
    ran = run([SLOPC, "--file", file, "--no-verify", "--json"])
    return {**json.loads(ran.output.splitlines()[0]), "file": file.name} if ran.status else {}


def replay(trial, file):
    """Yield each program that a model wrote in one trial, with the compiler's text and JSON and the tokens of the reply."""
    source = trials.start(trial["scenario"], "slop")[0]
    for reply, written in zip(trial["replies"], trial["output_tokens"]):
        try:
            source = edits.apply(source, trials.clean(reply))
        except ValueError:
            yield None, "", {}, written  # The edit didn't fit, so no compiler saw it.
            continue
        file.write_text(source)
        ran = run([SLOPC, "--file", file, "--no-verify"])
        yield source, tidy(ran.output, file.parent) if ran.status else "", noted(file), written


def stood(source, program, later, file):
    """Repair one declaration after the other, the way the model did, for as long as the compiler asks.

    If that ends at the later error, say where it stood. Otherwise return nothing.
    """
    def split(text):
        marks = [*re.finditer(r"^(?:pub )?(?:fn|type) (\w+)", text, re.M)]
        ends = [mark.start() for mark in marks[1:]] + [len(text)]
        return {"": text[:marks[0].start()], **{mark[1]: text[mark.start():end] for mark, end in zip(marks, ends)}}

    old, new = split(source), split(program)
    now, first = dict(old), None
    while True:
        text, last = "".join(now.values()), 0
        file.write_text(text)
        if not (note := noted(file)):
            return ""
        for name, part in now.items():
            last += part.count("\n")
            if note["line"] <= last:
                break
        first = name if first is None else first
        if now[name] == new.get(name, ""):  # The model left it alone, or this is its version already.
            break
        now[name] = new.get(name, "")
        now |= {name: part for name, part in new.items() if name not in old}
    # The model may also have written the wrong line anew, or moved it to another function.
    line = text.splitlines()[note["line"] - 1].strip()
    same = (note["message"], line) == (later["message"], program.splitlines()[later["line"] - 1].strip())
    if not same or line not in map(str.strip, old.get(name, "").splitlines()):
        return ""
    return "in the same function" if name == first else "in another function"


def recorded():
    """Read what Slop's compiler answers to the edits from the kernels' trials, and what the model did next."""
    rows, replies, played, written = [], 0, Counter(), Counter()
    with tempfile.TemporaryDirectory() as work:
        file = Path(work) / "kernel.slop"
        kept = [(suite, trial) for suite in ("easy", "hard") for trial in trials.load(suite) if trial["language"] == "slop"]
        for number, (suite, trial) in enumerate(kept):
            steps, group = list(replay(trial, file)), f"{suite}, {trials.CARDS[trials.carried(trial)]}"
            replies += len(steps)
            played[group] += 1
            written[group] += sum(trial["output_tokens"])
            for i, (source, text, note, _) in enumerate(steps):
                if not text:
                    continue
                fact = facts(note, source).strip()
                row = {"trial": number, "group": group, "message": note["message"], "types": fact if types(note) else "",
                       "fact": bool(fact), "last": i + 1 == len(steps), "answered": False, "gone": False, "hid": "", "later": 0,
                       "text": count(text), "offsets": count(text) - count(OFFSETS.sub(r"\1 ", text)),
                       **{form: count(sketch(text, note, source, *how)) for form, how in SKETCHES.items()}}
                rows.append(row)
                if row["last"] or steps[i + 1][0] is None:
                    continue
                program, after, later, _ = steps[i + 1]
                row.update(answered=True, gone=not after or later["message"] != note["message"])
                if after and (later["message"], later["line"]) != (note["message"], note["line"]):
                    # The next error may have stood in the program all along, on a line that the model didn't touch.
                    row["hid"] = stood(source, program, later, file)
                    row["later"] = steps[i + 2][3] if row["hid"] and i + 2 < len(steps) else 0
    total = lambda key, rows=rows: sum(row[key] for row in rows)
    ended = [[bool(row["hid"]) for row in rows if row["trial"] == last["trial"]] for last in rows if last["last"]]
    kinds = {}
    for name, seen in Counter(row["message"] for row in rows).most_common():
        some = [row for row in rows if row["message"] == name]
        kinds[name] = {"seen": seen, "answered": total("answered", some), "gone": total("gone", some)}
    return {"trials": played, "output tokens": written, "replies": replies, "messages": len(rows),
            "messages by trials": Counter(row["group"] for row in rows), "answered": total("answered"),
            "gone after one reply": total("gone"), "came after the last repair": total("last"),
            "hid another error": Counter(row["group"] for row in rows if row["hid"]),
            "where that error stood": Counter(row["hid"] for row in rows if row["hid"]),
            "output tokens of the replies to those later errors": total("later"),
            "hidden errors in each trial that ended with a message": list(map(sum, ended)),
            "types behind a type mismatch": Counter(row["types"] for row in rows if row["types"]), "would get a fact": total("fact"),
            "tokens": {form: total(form) for form in ("text", "offsets", *SKETCHES)}, "kinds": kinds}


# Learning the language and looking things up


LOOKUPS = (
    ("list the commands", ["--help"], ["--help"]),
    ("learn the language", None, ["guide"]),
    ("list the library's types", None, ["base", "--types"]),
    ("list the functions for lists", None, ["base", "List"]),
    ("a function that tests for a prefix", ["focus", "starts_with"], ["base", "String.starts_with"]),
    ("read an item that may be missing", ["focus", "get", "--file", "std/vec.slop"], ["base", "List.get"]),
    ("insert into a map", ["focus", "put", "--file", "std/map.slop"], ["base", "Map.set"]),
    ("a library function by its bare name", ["focus", "get"], ["base", "get"]),
    ("a name that Slop's compiler has too", ["focus", "lookup"], None),
    ("a function that doesn't exist", ["focus", "nosuch"], ["base", "nosuch"]),
    ("an option that doesn't exist", ["check", "--nosuch", "hello.slop"], ["hello.bend", "--nosuch"]),
)


def lookups():
    require("bend", "source")
    rows = []
    for question, *commands in LOOKUPS:
        row = {"question": question}
        for side, tool, command in zip(SIDES, (slop, bend), commands):
            if command:
                ran = tool(*command)
                name = "./slop" if side == "slop" else "bend"
                row[side] = {"command": " ".join([name, *command]), "status": ran.status, "tokens": count(ran.output)}
        rows.append(row)
    guide, base = (path("source") / "guide/GUIDE.md").read_text(), bend("base").output
    if bend("guide").output != guide:
        raise ValueError("bend guide doesn't print the guide of this release")
    std = [file.read_text() for file in sorted((ROOT / "std").glob("*.slop"))]
    names, heads = slop("outline", stdin="".join(std)), "".join(line for line in base.splitlines(True) if line.startswith("def "))
    rows.append({"question": "list every function of the library",
                 "slop": {"command": "cat std/*.slop | ./slop outline", "status": names.status, "tokens": count(names.output)},
                 "bend": {"command": "bend base | grep '^def '", "status": 0, "tokens": count(heads)}})
    files = ("design/card.md", "GUIDE.md", "tools/focus.md", "std/vec.slop", "std/map.slop")
    documents = {"bend guide": count(guide), "bend base": count(base), "slop short card": count(trials.card("short")),
                 **{f"slop {file}": count((ROOT / file).read_text()) for file in files},
                 "slop std/": sum(map(count, std))}
    helps = {side: tool("--help").output for side, tool in zip(SIDES, (slop, bend))}
    return {"documents": documents, "lookups": rows,
            "help names a document": {side: bool(re.search(r"card|guide|\.md", text, re.I)) for side, text in helps.items()}}


# An unfinished function


BODY = {"slop": "    if grams[i]>limit { n=n+1 }\n", "bend": "      Nat.add(one((g > limit : U32)), heavy(rest, limit))\n"}
WHOLE = "  match grams:\n    case Nil{}:\n      0n\n    case Con{g, rest}:\n" + BODY["bend"]
STEP = "      heavy_step((g > limit : U32), Postage.heavy(rest, limit), List.length(&2, U32, rest), Laws.heavy_fits(rest, limit))\n"
MAIN = """
fn main()->usize !{}
  ensures out==0
= 0
"""


def hole():
    """Leave out the same loop body in both languages and ask each tool what belongs there."""
    rows = []
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)

        def ask(question, command, *changed, main=""):
            for file in FOLDER.glob("*.*"):
                shutil.copy(file, work)
            for name, old, new in changed:
                (work / name).write_text(once((work / name).read_text(), old, new))
            tool, *parts = command.split()
            file = work / parts[-1]
            file.write_text(file.read_text() + main)
            ran = bend(file.name, cwd=work) if tool == "bend" else slop(*parts[:-1], file)
            answer = tidy(ran.output, work)
            rows.append({"side": "bend" if tool == "bend" else "slop", "question": question, "wrote": [new.strip() for *_, new in changed],
                         "command": command, "status": ran.status, "tokens": count(answer), "answer": answer})

        def body(side, new):
            return f"postage.{side}", BODY[side], new

        near = "postage.bend", "(300 + grams / 100 : U32)", "?near"
        ask("What belongs here?", "bend postage.bend", body("bend", "      ?body\n"))
        ask("What belongs in this argument?", "bend postage.bend", body("bend", "      Nat.add(one(?over), heavy(rest, limit))\n"))
        ask("What belongs in these two places?", "bend postage.bend", body("bend", "      ?body\n"), near)
        ask("Is everything else fine?", "bend postage.bend", body("bend", "      ?TODO\n"))
        ask("Does an empty case pass?", "bend postage.bend", body("bend", ""))
        ask("What is left to prove?", "bend PROOF.bend", ("PROOF.bend", STEP, "      ?goal\n"))
        ask("Does a body that counts nothing pass?", "bend PROOF.bend", ("postage.bend", WHOLE, "  0n\n"))
        ask("The same with a new proof", "bend PROOF.bend", ("postage.bend", WHOLE, "  0n\n"), ("PROOF.bend", STEP, "      {==}\n"))
        value, view = body("slop", "    n=_\n"), "./slop focus {} --checked --no-verify --file postage.slop"
        ask("What belongs here?", "./slop holes postage.slop", value)
        ask("What belongs here? A whole statement", "./slop holes postage.slop", body("slop", "    _\n"))
        ask("What belongs in this condition?", "./slop holes postage.slop", body("slop", "    if _ { n=n+1 }\n"))
        ask("What belongs in these two places?", "./slop holes postage.slop", value, ("postage.slop", "Near => 300+grams/100", "Near => _"))
        ask("Does the gate refuse a hole?", "./slop check --library heavy postage.slop", value)
        ask("Can we look at another function?", view.format("fee"), value, main=MAIN)
        # `slop holes` shows types and no proof. There, an assertion that always fails is the nearest thing to a hole.
        # The gate refuses it, and the rest of the file stays usable.
        stub = body("slop", '    assert(false,"unfinished")\n')
        ask("What is in scope here? An assertion that fails", "./slop focus heavy --prove --file postage.slop", stub)
        ask("The same with a false claim", "./slop focus heavy --prove --file postage.slop", body("slop", "    prove 0==1\n"))
        ask("Can we look at another function now?", view.format("fee"), stub, main=MAIN)
        ask("Does an empty loop pass?", "./slop check --library heavy postage.slop", body("slop", ""))
        ask("Which type does this finished code have?", "./slop focus heavy --at 75 --no-verify --file postage.slop", main=MAIN)
        ask("Which matches use this type?", "./slop focus Zone --matches --file postage.slop", main=MAIN)
        ask("Does a body that counts nothing pass?", "./slop focus heavy --prove --body 0 --file postage.slop")
        ask("What does the contract leave open?", "./slop focus heavy --prove --outcomes --body 0 --file postage.slop")
        ask("What is left to prove?", "./slop focus heavy --prove --file postage.slop", ("postage.slop", " invariant n<=i", ""))
    return rows


# From a wrong edit to a verdict


def effort(folder, command, env=()):
    """Return the millions of instructions for one command. Bend's runtime varies by a tenth, so take the lowest of three."""
    # The first run may compile Slop's Python files, which costs more than the check. Keep them for the next two runs.
    env = ["-u", "PYTHONDONTWRITEBYTECODE", f"PYTHONPYCACHEPREFIX={folder}/compiled", *env]
    try:
        return min(measure(["env", "-C", str(folder), *env, *map(str, command)])[1] for _ in range(3)) // 10**6
    except Unavailable as reason:
        print(reason, file=sys.stderr)
        return None


def smaller(side, program):
    """Return the program for a check that the documents don't call the gate, with its name and its command.

    Slop's check without proofs wants a main function. Bend's check of the program alone sees the laws if they stand in the same file.
    """
    if side == "slop":
        return "slop check --no-verify", program + MAIN, lambda file: slop("check", "--no-verify", file)
    proofs = "".join(re.sub(r"^import .*\n", "", (FOLDER / name).read_text(), flags=re.M) for name in ("LAWS.bend", "PROOF.bend"))
    return ("bend postage.bend with the laws in it", program + re.sub(r"\b(?:Laws|Postage)\.", "", proofs),
            lambda file: bend(file.name, cwd=file.parent))


def trip(item, passing):
    """Yield what one slip costs on each way to a verdict, and whether the smaller checks notice it."""
    edit = lambda before, after: count("<<<<<<<\n{}=======\n{}>>>>>>>\n".format(*edits.trim(before, before, after)))
    cells = lambda typed, edited, *read: {"slips": 1, "commands": len(typed), "typed": sum(map(count, typed)), "edits": edited,
                                          "read": sum(map(count, read))}
    for side in SIDES:
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            good, bad, ran = attempt(side, item, work)
            both = edit(good, bad) + edit(bad, good)
            if side == "bend":
                yield "bend PROOF.bend", cells(["bend PROOF.bend\n"] * 2, both, ran["text"].output, passing["bend"]["text"])
                yield "bend postage.bend", {"slips": 1, "noticed": int(bend("postage.bend", cwd=work).status != 0)}
            else:
                for flag, form in (("", "text"), (" --json", "json")):
                    command = f"./slop check{flag} --library price postage.slop\n"
                    yield f"slop check{flag}", cells([command] * 2, both, ran[form].output, passing["slop"][form])
                # An import stands outside of every function. Focus wants the text of a body without the equals sign before it.
                if not item.get("top"):
                    right, wrong = (item["slop"][key].strip("\n").removeprefix("= ") for key in ("right", "wrong"))
                    tried = [["focus", item["slop"]["function"], "--prove", "--replace", right, new, "--file"] for new in (wrong, right)]
                    (work / "postage.slop").write_text(good)
                    replies = [slop(*command, work / "postage.slop") for command in tried]
                    if [reply.status for reply in replies] != [1, 0]:
                        raise ValueError(f"{item['name']}: Focus answers {replies}")
                    typed = [f"./slop {shlex.join(command)} postage.slop\n" for command in tried]
                    yield "slop focus --prove", cells(typed, edit(good, bad), *(tidy(reply.output, work) for reply in replies))
            name, program, check = smaller(side, bad)
            (work / f"postage.{side}").write_text(program)
            yield name, {"slips": 1, "noticed": int(check(work / f"postage.{side}").status != 0)}


def rounds():
    """Count the way from a wrong edit to a passing verdict, with the commands that each project's documents recommend.

    In every flow the agent makes the slip, runs the gate, reads the message,
    repairs the file and runs the gate again. Focus tries both versions without
    touching the file, so its agent writes only the last one into the file.
    """
    flows, passing = {}, {}
    for side in SIDES:
        with tempfile.TemporaryDirectory() as work:
            good, _, ran = attempt(side, {side: {}}, Path(work), right=True)
            passing[side] = {form: result.output for form, result in ran.items()}
            name, program, check = smaller(side, good)
            (Path(work) / f"postage.{side}").write_text(program)
            if (ran := check(Path(work) / f"postage.{side}")).status:
                raise ValueError(f"{name} fails without a slip:\n{ran.output}")
    with ThreadPoolExecutor(JOBS) as pool:
        for name, cells in (pair for pairs in pool.map(lambda item: list(trip(item, passing)), slips()) for pair in pairs):
            flows.setdefault(name, Counter()).update(cells)
    with tempfile.TemporaryDirectory() as work:
        for file in FOLDER.glob("*.*"):
            shutil.copy(file, work)
        (Path(work) / "quick.slop").write_text(smaller("slop", (FOLDER / "postage.slop").read_text())[1])
        env = [f"{key}={value}" for key, value in environment().items()]
        for name in ("bend postage.bend", "bend PROOF.bend"):
            flows[name]["million instructions"] = effort(work, [path("bend"), name.split()[1]], env)
        gates = {"slop check": "check --library price postage.slop", "slop check --no-verify": "check --no-verify quick.slop",
                 "slop focus --prove": "focus heavy --prove --file postage.slop"}
        for name, command in gates.items():
            flows[name]["million instructions"] = effort(work, [ROOT / "slop", *command.split()])
    return flows


PARTS = {"slips": twelve, "recorded": recorded, "random": random_slips, "lookups": lookups, "hole": hole, "round": rounds}


def stored():
    """Read the saved results. Do it late, because another part may have finished in the meantime."""
    return saved("messages") if (RESULTS / "messages.json").exists() else {}


def show(data):
    has = lambda cell: (cell["place"], cell["text"], not cell["missing"], cell["clear"])
    marks = lambda cell: "".join(mark if ok else "-" for mark, ok in zip("ptwc", has(cell)))
    if "slips" in data:
        print("Twelve slips, tokens of the messages and how many are enough")
        for name, row in data["slips"]["totals"].items():
            print(f"  {name:36} {row['tokens']:5} tokens, largest {row['largest']:3}, enough {row['enough']:2} of 12")
        print("What a message has (p place, t text, w words, c clear)", *map(" ".join, SHOWN), sep=" | ")
        for row in data["slips"]["slips"] + data["slips"]["more"]:
            print(f"  {row['name']:20}", *(f"{row[side][form]['tokens']:4} {marks(row[side][form])}" for side, form in SHOWN))
    if "recorded" in data:
        print("Messages in the recorded trials", *(f"  {key}: {value}" for key, value in data["recorded"].items()), sep="\n")
    for side, rows in data.get("random", {}).items():
        if side not in SIDES:
            continue
        print(f"Random slips in {rows['programs']} {side} programs, {rows['all']['caught']} of {rows['all']['slips']} caught")
        if cost := rows.get("tokens of both types"):
            print(f"  both types add a median of {cost['median']} tokens to {cost['mismatches']} mismatches, {cost['largest']} at most")
        for form, cell in rows["all"]["messages"].items():
            print(f"  {form:30} median {cell['median']:5}, enough {cell['percent']:5}%",
                  *(f"{kind} {rows[kind]['messages'][form]['enough']} of {rows[kind]['caught']}" for kind in KINDS), sep=", ")
    if "lookups" in data:
        print("Documents", data["lookups"]["documents"])
        for row in data["lookups"]["lookups"]:
            cells = [row[side] for side in SIDES if side in row]
            print(f"  {row['question']:44}", *(f"{cell['command']} ({cell['tokens']})" for cell in cells), sep="  ")
    for row in data.get("hole", ()):
        print(f"Hole, {row['side']}: {row['question']:46} status {row['status']}, {row['tokens']:3} tokens")
    for name, row in data.get("round", {}).items():
        print(f"{name:20}", ", ".join(f"{key} {value}" for key, value in row.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("parts", nargs="*", metavar="PART", help="run only these parts and keep the other saved results")
    parser.add_argument("--show", metavar="SLIP", help="print every message about one slip and stop")
    parser.add_argument("--seed", type=int, help="make other random slips and save only their totals. The main sample has seed 2026")
    options = parser.parse_args()
    if wrong := set(options.parts) - PARTS.keys():
        parser.error(f"unknown part {', '.join(sorted(wrong))}")
    if options.show:
        found = [item for item in slips() + slips("more") if item["name"] == options.show]
        row = study(found[0]) if found else parser.error(f"unknown slip {options.show}")
        for side in SIDES:
            for form, cell in row[side].items():
                if form != "why":
                    print(f"--- {side} {form}, {cell['tokens']} tokens, enough: {cell['enough']}, missing: {cell['missing']}")
                    print(cell["message"])
        return 0
    if options.seed is not None:
        if "random" not in stored():
            parser.error("run the random part before you add another sample")
        part, data = random_slips(seed=options.seed), stored()
        show({"random": part})
        # A new main sample drops the others, because the programs may have changed.
        data["random"].setdefault("other samples", {})[str(options.seed)] = {
            side: {form: {key: cell[key] for key in ("median", "enough", "percent")}
                   for form, cell in part[side]["all"]["messages"].items()} for side in SIDES}
        save("messages", data)
        return 0
    failed = 0
    for name in options.parts or PARTS:
        try:
            part = PARTS[name]()
        except Missing as reason:
            # The recorded trials need only Slop, so go on with the next part.
            print(f"{name}: {reason}", file=sys.stderr)
            failed = 1
            continue
        data = {**stored(), name: part}
        commits = {**data.get("measured on", {}), name: slop_commit()[:8]}
        save("messages", {"measured on": commits, **{name: data[name] for name in PARTS if name in data}})
        show({name: part})
    return failed


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Missing as reason:
        sys.exit(str(reason))
