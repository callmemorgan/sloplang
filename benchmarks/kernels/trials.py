"""Show how often a model gets a change right, and what the exchange costs.

Each trial is a fresh agent with one program and one request. It knows how the
program is built, and that hidden tests compare the output and the exit status.
An agent that edits Slop also gets the native part of Slop's language card,
because no model learned Slop in training. No agent sees the repository, the
tests, a scripted edit or another language.

The results of two suites never mix. The easy suite asks for the changes in
edits/, the hard one for those in hard/. The hard suite also asks for the Slop
changes with a shorter card and with no card at all.

The suites before and after compare two versions of Slop. Both ask for the
changes in hard/ and in held_out/. Run each of them in a checkout with the
version's own compiler and library. Their files also keep what became of every
reply, so that the results can be counted with any version.

When a reply fails, a new agent gets the whole exchange so far, followed by the
real compiler output or one failing test. A trial ends after three repairs.

Each suite's trials.json holds every reply and the output tokens of the message
that carried it, thinking included. This runner applies, builds and tests the
replies again.
The scripted edits in edits.py are a separate measure, and so are the source
counts in tokens.py.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import re

from benchmarks.encodings import counters
from . import edits, hard
from .suite import CC, CXX, HERE, JOBS, LANGUAGES, ROOT, RUSTC, version


SAVED = {"easy": HERE / "trials.json", "hard": HERE / "hard/trials.json", "before": HERE / "held_out/before.json", "after": HERE / "held_out/after.json"}
VERSIONS = {"before": "Before", "after": "After"}
VERSION_MODELS = ("Haiku 5.5", "Opus 5.6")
VERSION_SEED = 8174
CARDS = {"full": "full card", "short": "short card", "none": "no card"}
SHORT = {"before": "short_v2.md", "after": "short_v3.md"}  # The hard suite had the first short card.
CARD_TOKENS = {"full": 10064, "short": 3497, "none": 0}  # In o200k_base when the hard trials ran. The full card can change later.
REPAIRS = 3


@cache
def built(language):
    """Describe the toolchain for one language on demand, so importing this module needs no compilers."""
    if language == "slop":
        return "The Slop compiler translates the file to C. Only the modules in Slop's standard library are available."
    if language == "rs":
        return f"{version(RUSTC)} builds the file with --edition=2024. Only the standard library is available."
    if language == "cpp":
        return f"{version(CXX)} builds the file with -std=c++23 -Wall -Wextra -Werror. Only the standard library is available."
    if language == "go":
        return f"{version(['go'], 'version').removeprefix('go version ')} builds the file. Only the standard library is available."
    raise KeyError(language)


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


def card(kind="full", suite="hard"):
    """Return the part of the language card that describes the native compiler, or the shorter card."""
    if kind == "short":
        return (HERE / "cards" / SHORT.get(suite, "short.md")).read_text()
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


def start(name, language):
    """Return the program to change, the request and the hidden tests."""
    if name in hard.names() + hard.names(hard.HELD_OUT):
        return hard.source(name, language), hard.load(name).TASK, hard.tests(name)
    spec = edits.load(name)
    return edits.original(spec["kernel"], language), spec["task"], edits.tests(spec)


def play(name, language, replies):
    """Apply the replies in order. Return each one's outcome and the message that it led to."""
    source, _, checks = start(name, language)
    turns = []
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


def prompt(name, language, replies=(), kind="full", turns=None):
    """Return the task for this trial's next agent, with the exchange so far."""
    source, task, _ = start(name, language)
    text = TASK.format(request=edits.REQUEST.format(language=LANGUAGES[language], task=task.strip()),
                       built=built(language), language=language, source=source)
    if language == "slop" and kind != "none":
        text += CARD
    for number, (reply, (outcome, feedback)) in enumerate(zip(replies, turns or play(name, language, replies)), 1):
        text += FAILED.format(number=number, reply=clean(reply), feedback=feedback,
                              applied=REFUSED if outcome == "refused" else APPLIED)
    return text


def carried(trial):
    """Name the card that came with a trial. Only Slop has one, and only a trial of another card says which."""
    return trial.get("card", "full")


def key(trial):
    parts = [trial["model"], trial["trial"], trial["scenario"], trial["language"]]
    return "-".join(map(str, parts + [carried(trial)] * ("card" in trial)))


def load(suite="easy"):
    return json.loads(SAVED[suite].read_text()) if SAVED[suite].exists() else []


def played(trials, again=False):
    """Play every trial, a few at a time. Trials of another version already say what became of each reply."""
    with ThreadPoolExecutor(JOBS) as pool:
        return list(pool.map(lambda trial: [tuple(turn) for turn in trial["turns"]] if "turns" in trial and not again
                             else play(trial["scenario"], trial["language"], trial["replies"]), trials))


def unfinished(trials):
    """Return the trials that still need a reply."""
    return [trial for trial, turns in zip(trials, played(trials))
            if not turns or turns[-1][0] != "passed" and len(turns) <= REPAIRS]


def prepare(trials, work, suite="hard"):
    """Write one prompt per unfinished trial, each in a folder whose name says nothing about it."""
    order = sorted(unfinished(trials), key=lambda trial: (trial["model"], sha256(key(trial).encode()).digest()))
    index = {f"{i:03}": key(trial) for i, trial in enumerate(order, 1)}
    for name, trial in zip(index, order):
        (work / name).mkdir(parents=True)
        kind = carried(trial)
        (work / name / "task.md").write_text(prompt(trial["scenario"], trial["language"], trial["replies"], kind, trial.get("turns")))
        if trial["language"] == "slop" and kind != "none":
            (work / name / "card.md").write_text(card(kind, suite))
    (work / "index.json").write_text(json.dumps(index, indent=1))
    return index


def collect(trials, replies):
    """Add each agent's reply to its trial."""
    for trial in trials:
        if reply := replies.get(key(trial)):
            trial["replies"].append(reply["reply"])
            trial["output_tokens"].append(reply["output_tokens"])
            trial.pop("turns", None)


def summarize(trials, encoder, group=lambda trial: trial["language"]):
    """Return the outcomes and the tokens per model and language, or per model and another group."""
    result = {}
    for trial, turns in zip(trials, played(trials)):
        row = result.setdefault(trial["model"], {}).setdefault(group(trial), {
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


def compare(trials, group, base):
    """Divide each group's output tokens by the base group's, per model. Add the middle 95% over resampled changes.

    Every group makes the same changes, so a resample picks whole changes and compares like with like.
    """
    spent = {}
    for trial in trials:
        by_task = spent.setdefault(trial["model"], {}).setdefault(group(trial), {})
        by_task[trial["scenario"]] = by_task.get(trial["scenario"], 0) + sum(trial["output_tokens"])
    result = {}
    for model, groups in spent.items():
        tasks, rng = sorted(groups[base]), Random(1)
        picks = [rng.choices(tasks, k=len(tasks)) for _ in range(4000)]
        for name, rows in groups.items():
            ratios = sorted(sum(rows[task] for task in pick) / sum(groups[base][task] for task in pick) for pick in [tasks, *picks])
            middle = sum(rows.values()) / sum(groups[base].values())
            result.setdefault(model, {})[name] = [round(n, 3) for n in (middle, ratios[100], ratios[-101])]
    return result


def by_task(trials):
    """Count the first tries that were right for each change, by language and card."""
    result = {}
    for trial, turns in zip(trials, played(trials)):
        name = trial["language"] if carried(trial) == "full" else f"slop, {trial['card']}"
        row = result.setdefault(trial["scenario"], {}).setdefault(name, {"trials": 0, "first_try": 0})
        row["trials"] += 1
        row["first_try"] += turns[0][0] == "passed"
    return result


def scenarios(suite):
    return edits.scenarios() if suite == "easy" else hard.names() + (hard.names(hard.HELD_OUT) if suite in VERSIONS else [])


def version_plan():
    """Mix both compilers and both cards once. Each repair round keeps this order."""
    changes = scenarios("before")
    if len(changes) != 24 or len(set(changes)) != 24:
        raise ValueError("the version trial needs two separate sets of twelve changes")
    rows = [(version, {"model": model, "scenario": change, "language": "slop", "card": card, "trial": number, "replies": [], "output_tokens": []})
            for version in VERSIONS for model in VERSION_MODELS for change in changes
            for card, repeats in (("none", 3), ("short", 1)) for number in range(1, repeats + 1)]
    Random(VERSION_SEED).shuffle(rows)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--suite", choices=SAVED, default="easy", help="the changes to ask for (default: easy)")
    parser.add_argument("--start", nargs="+", metavar="MODEL", help="add new trials for these models")
    parser.add_argument("--card", choices=CARDS, default="full", help="start Slop trials only, with another card or none")
    parser.add_argument("--repeat", type=int, default=1, help="trials per model, change and language (default: 1)")
    parser.add_argument("--prepare", type=Path, metavar="DIR", help="write a prompt for every unfinished trial")
    parser.add_argument("--collect", type=Path, metavar="FILE", help="add the replies in this JSON file, by trial")
    parser.add_argument("--check", action="store_true", help="play the trials again, and compare with what the file says became of them")
    args = parser.parse_args()
    trials = load(args.suite)
    if args.check:
        if args.start or args.collect or args.prepare:
            parser.error("--check only replays saved trials")
        if not trials or any(not trial.get("turns") or len(trial["replies"]) != len(trial["turns"]) for trial in trials):
            parser.error("--check needs a saved verdict for every reply")
        wrong = [key(trial) for trial, turns in zip(trials, played(trials, again=True)) if [list(turn) for turn in turns] != trial["turns"]]
        print(f"{len(trials) - len(wrong)} of {len(trials)} trials give the same verdicts and messages")
        if wrong:
            raise SystemExit("\n".join(f"{name} differs" for name in wrong))
        return
    if args.suite in VERSIONS and args.start:
        if args.card == "full":
            parser.error("use --card short or --card none for the two versions")
        if not hard.names(hard.HELD_OUT):
            parser.error("the new changes are missing")
    known = {key(trial) for trial in trials}
    other = {"card": args.card} if args.card != "full" else {}
    new = [{"model": model, "trial": trial, "scenario": scenario, "language": language, **other, "replies": [], "output_tokens": []}
           for model in args.start or [] for trial in range(1, args.repeat + 1)
           for scenario in scenarios(args.suite) for language in (["slop"] if other or args.suite in VERSIONS else LANGUAGES)]
    trials += [trial for trial in new if key(trial) not in known]
    if args.collect:
        collect(trials, json.loads(args.collect.read_text()))
        if args.suite in VERSIONS:
            for trial, turns in zip(trials, played(trials)):
                trial["turns"] = turns
    if args.start or args.collect:
        SAVED[args.suite].write_text(json.dumps(trials, indent=1) + "\n")
    if args.prepare:
        print(f"{len(prepare(trials, args.prepare, args.suite))} trials need a reply")
        return
    finished = [trial for trial in trials if trial["replies"]]
    encoder = counters(False)["o200k_base"]
    show(summarize([trial for trial in finished if "card" not in trial], encoder), LANGUAGES)
    if args.suite != "easy":
        show(summarize([trial for trial in finished if trial["language"] == "slop"], encoder, carried), CARDS)


def show(summary, labels):
    for model, rows in summary.items():
        print(f"\n{model}\n  {'':16}" + "".join(f"{label:>11}" for label in next(iter(rows.values()))))
        for group, label in labels.items():
            if group in rows:
                print(f"  {label:16}" + "".join(f"{n:11,}" for n in rows[group].values()))


if __name__ == "__main__":
    main()
