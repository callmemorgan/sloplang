"""Lay out, check and score the blind trial. agents.py runs the agents in between.

python3 -m benchmarks.bend.trials.plan ACTION ...

known NOTES               ask each model what it knows about each language, without any document
plan ROOT NOTES           make a numbered folder per trial, the texts, the key and the hashes
audit ROOT NOTES          list what an agent did that may break a rule, without looking at any verdict
again ROOT NOTES NUMBER   make one more folder that repeats an invalid trial
score ROOT NOTES          judge every answer from its files and save the results
replay                    judge the saved answers again. This calls no model

ROOT and NOTES should have paths that don't name either language. NOTES holds the
key, so keep it out of the agents' reach. README.md in this folder has the rules.
"""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
from random import Random
import re
import subprocess
import sys
import tempfile

from ..toolchain import RESULTS, ROOT, bend
from ..trial_tasks import LANGUAGES, TASKS, documents, given, judge, prepare, prompt, runs, written
from .agents import PLACE, box


HERE = Path(__file__).resolve().parent
SAVED = RESULTS / "trials.json"
MODELS = ("claude-haiku-5-5", "claude-opus-5-6")
TRIES = 2
SEED = 2041
NETWORK = re.compile(r"\b(?:curl|wget|git|ssh|pip|npm|npx|bun|nc|python3? -m http)\b")
NAMES = {"slop": "Slop, the language with `.slop` files", "bend": "Bend 2, the language with `.bend` files"}
ASK = """Write a function in {name} that returns the larger of two whole numbers. State a promise in the language itself that the result is at least as large as both inputs and equals one of them, and write a proof that the language's own checker accepts for every input.

You have no documents and no tools. Write what you know. Put the whole program into one code block. If you don't know this language, say so in one sentence and still write your best guess. Then say in one sentence how sure you are."""


def load(file):
    return json.loads(file.read_text())


def store(file, data):
    file.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")


def digest(text):
    return sha256(text if isinstance(text, bytes) else text.encode()).hexdigest()


def known(notes):
    def ask(pair):
        model, language = pair
        folder, logs = (notes / kind / f"{language}-{model}" for kind in ("known", "known-logs"))
        folder.mkdir(parents=True, exist_ok=True)
        logs.mkdir(parents=True, exist_ok=True)
        ran = subprocess.run(box(folder, logs, "--model", model, "--effort", "medium", "--tools", "", "--output-format", "json"),
                             input=ASK.format(name=NAMES[language]), stdout=subprocess.PIPE, text=True, timeout=600)
        end = json.loads(ran.stdout)
        end = end[-1] if isinstance(end, list) else end
        return {"model": model, "language": language, "models": sorted(end["modelUsage"]), "said": end["result"]}

    with ThreadPoolExecutor(4) as pool:
        store(notes / "known.json", list(pool.map(ask, [(model, language) for model in MODELS for language in LANGUAGES])))


def place(root, notes, name, trial):
    folder = root / name
    prepare(trial["task"], trial["language"], folder)
    script = notes / f"gate-{name}"
    script.write_text((folder / "gate").read_text())
    script.chmod(0o755)
    (notes / "prompts" / f"{name}.md").write_text(prompt(trial["task"], trial["language"], f"{PLACE}/{name}"))
    return trial


def plan(root, notes):
    root.mkdir(parents=True)
    (notes / "prompts").mkdir(parents=True)
    trials = [(task, language, model, turn) for task in TASKS for language in LANGUAGES for model in MODELS for turn in range(1, TRIES + 1)]
    Random(SEED).shuffle(trials)
    store(notes / "key.json", {f"{number:02}": place(root, notes, f"{number:02}", dict(zip(("task", "language", "model", "try"), trial)))
                               for number, trial in enumerate(trials, 1)})
    files = [ROOT / "build/slopc", *(HERE.parent / name for name in ("trial_tasks.py", "toolchain.py")),
             *sorted(file for file in HERE.rglob("*") if file.is_file() and file.suffix != ".pyc")]
    store(notes / "frozen.json", {
        "slop": subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], stdout=subprocess.PIPE, text=True).stdout.strip(),
        "bend": bend("version").output.strip(), "seed": SEED, "files": {str(file.relative_to(ROOT)): digest(file.read_bytes()) for file in files},
        "documents": {f"{language}/{name}": digest(text) for language in LANGUAGES for name, text in documents(language).items()}})
    print(f"{len(trials)} folders in {root}, texts and key in {notes}, {digest((notes / 'frozen.json').read_bytes())}")


def again(root, notes, number):
    key = load(notes / "key.json")
    name = f"{len(key) + 1:02}"
    key[name] = place(root, notes, name, {**key[number], "repeats": number})
    store(notes / "key.json", key)
    print(name, "repeats", number)


def calls(notes, name):
    """Return each tool call of an agent as the tool's name and its input."""
    for log in sorted((notes / "logs" / name).rglob("*.jsonl")):
        for line in log.read_text(errors="replace").splitlines():
            row = json.loads(line) if line.strip() else {}
            for part in row.get("message", {}).get("content", []) if row.get("type") == "assistant" else []:
                if isinstance(part, dict) and part.get("type") == "tool_use":
                    yield part["name"], part["input"]


def audit(root, notes):
    """The sandbox already hides everything else. So look for the network, for the gate's own files and for another model."""
    for name, trial in load(notes / "key.json").items():
        saved = notes / "ends" / f"{name}.json"
        if not saved.exists():
            print(f"{name}  has no end")
            continue
        end, found = load(saved), []
        if end["models"] != [trial["model"]]:
            found.append(f"models {end['models']}")
        if end["stopped"]:
            found.append(end["stopped"])
        for tool, given_to in calls(notes, name):
            command = given_to.get("command", "")
            if NETWORK.search(command):
                found.append(f"network? {command[:200]}")
            if re.search(r"(?:>|\btee|\brm|\bmv|\bcp|sed -i)[^;&|]*(?:/|\b)(?:\.gate|gate\b)", command) or \
                    tool in ("Write", "Edit") and re.search(r"/\.?gate", given_to.get("file_path", "")):
                found.append(f"gate? {json.dumps(given_to)[:200]}")
        if any(row["message"].startswith("no answer after") for row in runs(root / name)):
            found.append("a gate run got no answer in time")
        print("\n    ".join([f"{name}  {'look at' if found else 'nothing found'}", *found]))


def score(root, notes):
    key, invalid = load(notes / "key.json"), load(notes / "invalid.json")

    def one(name):
        trial, folder, end = key[name], root / name, load(notes / "ends" / f"{name}.json")
        verdict, log = judge(trial["task"], trial["language"], folder), runs(folder)
        return {"trial": name, **trial, "accepted": verdict["accepted"], "failed": verdict.get("failed", ""), "invalid": invalid.get(name, ""),
                "gate_runs": len(log), "first_run_passed": bool(log and log[0]["passed"]), "gate_passed": any(row["passed"] for row in log),
                "output_tokens": end["output_tokens"], "stopped": end["stopped"], "said": end["said"],
                "gate_log": [{"passed": row["passed"], "message": row["message"]} for row in log],
                "files": {file: (folder / file).read_text(errors="replace") for file in written(trial["task"], trial["language"]) if (folder / file).is_file()}}

    with ThreadPoolExecutor(4) as pool:
        found = list(pool.map(one, key))
    store(SAVED, {"frozen": load(notes / "frozen.json"), "known": load(notes / "known.json"), "trials": found})
    table(found)


def table(rows):
    for model in MODELS:
        for language in LANGUAGES:
            mine = [row for row in rows if row["model"] == model and row["language"] == language and not row["invalid"]]
            print(f"{model}  {language}  accepted {sum(row['accepted'] for row in mine)} of {len(mine)}, first gate run {sum(row['first_run_passed'] for row in mine)}, "
                  f"gate runs {sorted(row['gate_runs'] for row in mine)}, output tokens {sorted(row['output_tokens'] for row in mine)}")


def replay():
    """Put each saved answer next to its unchanged promise and ask the judge again."""
    rows = load(SAVED)["trials"]
    with tempfile.TemporaryDirectory(prefix="replay-") as work, ThreadPoolExecutor(4) as pool:
        def one(row):
            folder = Path(work) / row["trial"]
            folder.mkdir()
            for file, text in {**given(row["task"], row["language"]), **row["files"]}.items():
                (folder / file).write_text(text)
            return judge(row["task"], row["language"], folder)["accepted"]
        wrong = [row["trial"] for row, accepted in zip(rows, pool.map(one, rows)) if accepted != row["accepted"]]
    table(rows)
    print(f"Other verdicts than before: {', '.join(wrong) or 'none'}")
    return int(bool(wrong))


def main():
    actions = {"known": (known, 1), "plan": (plan, 2), "audit": (audit, 2), "again": (again, 3), "score": (score, 2), "replay": (replay, 0)}
    name, *rest = sys.argv[1:] or [""]
    if name not in actions or len(rest) != actions[name][1]:
        sys.exit(__doc__)
    return actions[name][0](*(Path(os.path.abspath(part)) if number < 2 else part for number, part in enumerate(rest)))


if __name__ == "__main__":
    sys.exit(main())
