"""Show how often a model gets a change right, and what the exchange costs.

Each trial is a fresh agent with one program and one request from edits/. It
knows how the program is built, and that hidden tests compare the output and
the exit status. An agent that edits Slop also gets the native part of Slop's
language card, because no model learned Slop in training. No agent sees the
repository, the tests, a scripted edit or another language.

When a reply fails, a new agent gets the whole exchange so far, followed by the
real compiler output or one failing test. A trial ends after three repairs.

trials.json holds every reply and the output tokens of the message that carried
it, thinking included. This runner applies, builds and tests the replies again.
The scripted edits in edits.py are a separate measure, and so are the source
counts in tokens.py.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from benchmarks.encodings import counters
from . import edits
from .suite import CC, CXX, HERE, LANGUAGES, ROOT, RUSTC, version


SAVED = HERE / "trials.json"
REPAIRS = 3
BUILT = {
    "slop": "The Slop compiler translates the file to C. Only the modules in Slop's standard library are available.",
    "rs": f"{version(RUSTC)} builds the file with --edition=2024. Only the standard library is available.",
    "cpp": f"{version(CXX)} builds the file with -std=c++23 -Wall -Wextra -Werror. Only the standard library is available.",
    "go": f"{version(['go'], 'version').removeprefix('go version ')} builds the file. Only the standard library is available.",
}
TASK = """{request}Copy whole lines into the old text, and change only what the request needs.
{built}
Hidden tests compare the output and the exit status with the expected ones.

The program, kernel.{language}:

{source}"""
CARD = """
The file card.md in the same folder is the reference card for Slop. Read it too. Its links lead to files that you don't have.
"""
FAILED = """
Your reply number {number}:

{reply}
{applied}

{feedback}
Reply with more edits in the same form and nothing else.
"""
APPLIED = "Your edits were applied, but the program still fails. The next edits change the program as it is now."
REFUSED = "None of these edits were applied, so the program is as it was before this reply."


def card():
    """Return the part of the language card that describes the native compiler."""
    return re.search(r"^## Native compiler\n.*?(?=^## )", (ROOT / "design/card.md").read_text(), re.M | re.S)[0]


def clean(reply):
    """Forgive a Markdown fence around the whole reply and blank lines at its ends."""
    reply = reply.strip("\n")
    fenced = re.fullmatch(r"```\w*\n(.*)\n```", reply, re.S)
    return (fenced[1] if fenced else reply).strip("\n") + "\n"


def tested(language, source, checks, program):
    """Test a program. Keep the verdict next to the build, for as long as both stay the same."""
    saved = program.with_name(f"verdict-{sha256(repr(checks).encode()).hexdigest()[:16]}")
    if not saved.exists():
        saved.write_text(edits.attempt(language, source, checks))
    return saved.read_text()


def play(name, language, replies):
    """Apply the replies in order. Return each one's outcome and the message that it led to."""
    spec = edits.load(name)
    source = (HERE / spec["kernel"] / f"kernel.{language}").read_text()
    checks, turns = edits.tests(spec), []
    for reply in replies:
        try:
            source = edits.apply(source, clean(reply))
        except ValueError as error:
            # Don't send the whole reply back as its own error message.
            turns.append(("refused", "malformed edit\n" if str(error).startswith("malformed") else f"{error}\n"))
            continue
        compiler, program = edits.build(language, source)
        message = compiler or tested(language, source, checks, program)
        turns.append(("compiler" if compiler else "test" if message else "passed", message))
    return turns


def prompt(name, language, replies=()):
    """Return the task for this trial's next agent, with the exchange so far."""
    spec = edits.load(name)
    source = (HERE / spec["kernel"] / f"kernel.{language}").read_text()
    text = TASK.format(request=edits.REQUEST.format(language=LANGUAGES[language], task=spec["task"].strip()),
                       built=BUILT[language], language=language, source=source)
    if language == "slop":
        text += CARD
    for number, (reply, (outcome, feedback)) in enumerate(zip(replies, play(name, language, replies)), 1):
        text += FAILED.format(number=number, reply=clean(reply), feedback=feedback,
                              applied=REFUSED if outcome == "refused" else APPLIED)
    return text


def key(trial):
    return "-".join(str(trial[part]) for part in ("model", "trial", "scenario", "language"))


def load():
    return json.loads(SAVED.read_text()) if SAVED.exists() else []


def unfinished(trials):
    """Return the trials that still need a reply."""
    waiting = []
    for trial in trials:
        turns = play(trial["scenario"], trial["language"], trial["replies"])
        if not turns or turns[-1][0] != "passed" and len(turns) <= REPAIRS:
            waiting.append(trial)
    return waiting


def prepare(trials, work):
    """Write one prompt per unfinished trial, each in a folder whose name says nothing about it."""
    order = sorted(unfinished(trials), key=lambda trial: (trial["model"], sha256(key(trial).encode()).digest()))
    index = {f"{i:03}": key(trial) for i, trial in enumerate(order, 1)}
    for name, trial in zip(index, order):
        (work / name).mkdir(parents=True)
        (work / name / "task.md").write_text(prompt(trial["scenario"], trial["language"], trial["replies"]))
        if trial["language"] == "slop":
            (work / name / "card.md").write_text(card())
    (work / "index.json").write_text(json.dumps(index, indent=1))
    return index


def collect(trials, replies):
    """Add each agent's reply to its trial."""
    for trial in trials:
        if reply := replies.get(key(trial)):
            trial["replies"].append(reply["reply"])
            trial["output_tokens"].append(reply["output_tokens"])


def summarize(trials, encoder):
    """Return the outcomes and the tokens per model and language."""
    result = {}
    for trial in trials:
        turns = play(trial["scenario"], trial["language"], trial["replies"])
        row = result.setdefault(trial["model"], {}).setdefault(trial["language"], {
            "trials": 0, "first_try": 0, "solved": 0, "repairs": 0, "refused": 0, "compiler": 0, "test": 0, "written": 0, "read": 0, "output": 0})
        row["trials"] += 1
        row["first_try"] += turns[0][0] == "passed"
        row["solved"] += turns[-1][0] == "passed"
        row["repairs"] += len(turns) - 1
        # A message after the last allowed reply reaches nobody.
        for i, (outcome, message) in enumerate(turns):
            if outcome != "passed":
                row[outcome] += 1
                row["read"] += encoder(message) if i < REPAIRS else 0
        row["written"] += sum(encoder(clean(reply)) for reply in trial["replies"])
        row["output"] += sum(trial["output_tokens"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--start", nargs="+", metavar="MODEL", help="add new trials for these models")
    parser.add_argument("--repeat", type=int, default=1, help="trials per model, change and language (default: 1)")
    parser.add_argument("--prepare", type=Path, metavar="DIR", help="write a prompt for every unfinished trial")
    parser.add_argument("--collect", type=Path, metavar="FILE", help="add the replies in this JSON file, by trial")
    args = parser.parse_args()
    trials = load()
    known = {key(trial) for trial in trials}
    new = [{"model": model, "trial": trial, "scenario": scenario, "language": language, "replies": [], "output_tokens": []} for model in args.start or []
           for trial in range(1, args.repeat + 1) for scenario in edits.scenarios() for language in LANGUAGES]
    trials += [trial for trial in new if key(trial) not in known]
    if args.collect:
        collect(trials, json.loads(args.collect.read_text()))
    if args.start or args.collect:
        SAVED.write_text(json.dumps(trials, indent=1) + "\n")
    if args.prepare:
        print(f"{len(prepare(trials, args.prepare))} trials need a reply")
        return
    finished = [trial for trial in trials if trial["replies"]]
    for model, rows in summarize(finished, counters(False)["o200k_base"]).items():
        print(f"\n{model}\n  {'':6}" + "".join(f"{label:>11}" for label in rows["slop"]))
        for language, row in rows.items():
            print(f"  {LANGUAGES[language]:6}" + "".join(f"{n:11,}" for n in row.values()))


if __name__ == "__main__":
    main()
