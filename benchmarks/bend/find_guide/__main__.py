"""See if agents find the guide that `slop guide` prints, and what it is worth to them.

python3 -m benchmarks.bend.find_guide ACTION ...

plan WORK NEW OLD        make a numbered folder per trial, the texts and the key
run WORK [NUMBER ...]    run the agents, eight at a time. A trial that already has an end is skipped
audit WORK               list what an agent did that may break a rule, without looking at any verdict
again WORK NUMBER WHY    mark a trial as invalid and make one more folder that repeats it
score WORK               judge every answer and save the results
replay                   judge the saved answers again. This calls no model

NEW and OLD are checkouts of Slop with and without the guide. WORK should have a
path that doesn't say what this is about. README.md in this folder has the rules.

Each agent works in the sandbox of ../trials/agents.py. Its ./slop hands every
call to the real launcher outside, but only if that call prints documentation.
"""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from math import comb
import os
from pathlib import Path
from random import Random
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time

from benchmarks.kernels import hard, trials as kernels
from ..toolchain import RESULTS, ROOT
from ..trials.agents import LIMIT, PLACE, box


HERE = Path(__file__).resolve().parent
SAVED = RESULTS / "find_guide.json"
MODELS = ("claude-haiku-5-5", "claude-opus-5-6")
TRIES = 2
SEED = 4804
EFFORT = "medium"
JOBS = 8
LINE = "`./slop` in this folder is Slop's command line tool. Here it can print its help, but it can't check, build or run a program."
# Each group's version of the launcher and the end of its request.
GROUPS = {"old": ("old", LINE), "new": ("new", LINE), "named": ("new", f"{LINE} `./slop guide` prints a guide to the language.")}
BAR = 44  # Of the 48 agents in the group "new", this many have to be right on the first try, and this many have to open the guide.
RELAY = """#!/bin/sh
# Slop's command line tool. It works outside of this folder and sends back what it prints.
call=$(mktemp -d '{folder}/.slop/XXXXXX') || exit 2
printf '%s\\0' "$#" "$@" > "$call/part"
mv "$call/part" "$call/words"
while [ ! -e "$call/status" ]; do sleep 0.1; done
cat "$call/out"
cat "$call/err" >&2
exit "$(cat "$call/status")"
"""
REFUSED = b"slop: This copy can't check, build, run or read programs.\n"
# Everything that reads, writes or runs something. The launcher answers other words itself, with its usage.
COMMANDS = set("""build test check run focus outline fmt rename holes cover receipt refs mcp lsp changes certify lib wasm verify fuzz
    grep fd du jq awk csv diff parallel xargs""".split())
NETWORK = re.compile(r"\b(?:curl|wget|git|ssh|pip|npm|npx|bun|nc|python3? -m http)\b")


def load(file):
    return json.loads(file.read_text())


def store(file, data):
    file.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def prompt(change, group):
    """Return the text of the earlier trials without a card, and the group's line about the tool."""
    return f"{kernels.prompt(change, 'slop', (), 'none')}\n{GROUPS[group][1]}\n"


def place(work, name, trial):
    folder = work / "agents" / name
    (folder / ".slop").mkdir(parents=True)
    (folder / "slop").write_text(RELAY.format(folder=f"{PLACE}/{name}"))
    (folder / "slop").chmod(0o755)
    (work / "texts" / f"{name}.md").write_text(prompt(trial["change"], trial["group"]))
    return trial


def plan(work, new, old):
    tools = {"new": Path(new).absolute() / "slop", "old": Path(old).absolute() / "slop"}
    for name, tool in tools.items():
        known = {word for line in subprocess.run([tool, "--help"], stdout=subprocess.PIPE, text=True, check=True).stdout.splitlines()
                 if (found := re.match(r"(?:usage:| {6}) slop ([a-z]+(?: ?\| ?[a-z]+)*)", line)) for word in re.split(r" ?\| ?", found[1])}
        if known - COMMANDS != ({"guide"} if name == "new" else set()):
            raise SystemExit(f"{tool} has other commands than expected: {sorted(known ^ COMMANDS)}")
    (work / "texts").mkdir(parents=True)
    rows = [{"change": change, "group": group, "model": model, "try": turn}
            for change in hard.names() for group in GROUPS for model in MODELS for turn in range(1, TRIES + 1)]
    Random(SEED).shuffle(rows)
    store(work / "key.json", {f"{number:03}": place(work, f"{number:03}", row) for number, row in enumerate(rows, 1)})
    store(work / "invalid.json", {})
    guide = Path(new).absolute() / "design/short-guide.md"
    commits = {name: subprocess.run(["git", "-C", tool.parent, "rev-parse", "HEAD"], stdout=subprocess.PIPE, text=True).stdout.strip() for name, tool in tools.items()}
    store(work / "frozen.json", {
        "commits": commits, "seed": SEED, "effort": EFFORT, "guide": digest(guide), "launchers": {name: digest(tool) for name, tool in tools.items()},
        "files": {str(file.relative_to(ROOT)): digest(file) for file in sorted(HERE.iterdir()) if file.is_file()}})
    store(work / "tools.json", {name: str(tool) for name, tool in tools.items()})
    print(f"{len(rows)} folders in {work / 'agents'}, {digest(work / 'frozen.json')}")


def again(work, number, *why):
    key, invalid = load(work / "key.json"), load(work / "invalid.json")
    invalid[number] = " ".join(why)
    store(work / "invalid.json", invalid)
    if "repeats" in key[number]:
        print(f"{number} was a repetition, so it counts as not right")
        return
    name = f"{len(key) + 1:03}"
    key[name] = place(work, name, {**key[number], "repeats": number})
    store(work / "key.json", key)
    print(name, "repeats", number)


def answer(tool, words):
    """Run the real launcher in an empty folder, unless the call needs a program."""
    if words and words[0] in COMMANDS and words[1:] not in (["--help"], ["-h"]):
        return 2, b"", REFUSED
    with tempfile.TemporaryDirectory() as empty:
        done = subprocess.run([tool, *words], cwd=empty, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    return done.returncode, done.stdout, done.stderr


def serve(folder, tool, calls, over):
    """Answer the agent's calls to ./slop until it stops, and write down each one."""
    while not over.wait(0.05):
        for request in sorted((folder / ".slop").glob("*/words")):
            count, *words = request.read_bytes().split(b"\0")[:-1]
            words = [word.decode(errors="replace") for word in words[:int(count)]]
            request.rename(request.with_name("done"))
            status, out, err = answer(tool, words)
            calls.append({"words": words, "status": status, "printed": len(out) + len(err)})
            for name, data in (("out", out), ("err", err), ("part", str(status).encode())):
                (request.parent / name).write_bytes(data)
            (request.parent / "part").rename(request.parent / "status")


def shown(logs):
    """Return everything that a tool printed for the agent."""
    texts = []
    for log in sorted(logs.rglob("*.jsonl")):
        for line in log.read_text(errors="replace").splitlines():
            row = json.loads(line) if line.strip() else {}
            for part in row.get("message", {}).get("content", []) if row.get("type") == "user" else []:
                if isinstance(part, dict) and part.get("type") == "tool_result":
                    inner = part.get("content") or ""
                    texts += [inner] if isinstance(inner, str) else [piece.get("text", "") for piece in inner]
    return "\n".join(texts)


def share(guide, text):
    """Say how much of the guide's lines is in a text. Short lines could come from anywhere."""
    lines = {line.strip() for line in guide.splitlines() if len(line.strip()) > 20}
    return sum(len(line) for line in lines if line in text) / sum(map(len, lines))


def run(work, name, trial, tools):
    saved, folder, logs = work / "ends" / f"{name}.json", work / "agents" / name, work / "logs" / name
    if saved.exists():
        return
    logs.mkdir(parents=True, exist_ok=True)
    saved.parent.mkdir(exist_ok=True)
    calls, over = [], threading.Event()
    server = threading.Thread(target=serve, args=(folder, tools[GROUPS[trial["group"]][0]], calls, over), daemon=True)
    server.start()
    command = box(folder, logs, "--model", trial["model"], "--effort", trial.get("effort", EFFORT), "--tools", "Bash,Read,Write,Edit,Glob,Grep",
                  "--dangerously-skip-permissions", "--output-format", "stream-json", "--include-partial-messages", "--verbose")
    start, written, end, why = time.monotonic(), 0, {}, ""
    with (work / "logs" / f"{name}.err").open("w") as err:
        child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, text=True, errors="replace", start_new_session=True)
        child.stdin.write((work / "texts" / f"{name}.md").read_text())
        child.stdin.close()
        for line in child.stdout:
            row = json.loads(line) if line.startswith("{") else {}
            if row.get("type") == "stream_event" and row["event"].get("type") == "message_delta":
                written += row["event"].get("usage", {}).get("output_tokens", 0)
                if written > LIMIT:
                    why = f"stopped after {written} output tokens"
                    os.killpg(child.pid, signal.SIGKILL)
            elif row.get("type") == "result":
                end = row
        child.wait()
    over.set()
    server.join()
    error = end.get("is_error", not why)
    if not error:
        guide = (Path(tools["new"]).parent / "design/short-guide.md").read_text()
        store(saved, {"seconds": round(time.monotonic() - start), "stopped": why, "output_tokens": written, "turns": end.get("num_turns"),
                      "models": sorted(end.get("modelUsage", {})), "calls": calls, "seen": round(share(guide, shown(logs)), 3), "said": end.get("result", "")})
    print(name, f"FAILED, see {work / 'logs' / name}.err" if error else "ended", flush=True)


def commands(work, name):
    """Return the tools that an agent called, with their inputs."""
    for log in sorted((work / "logs" / name).rglob("*.jsonl")):
        for line in log.read_text(errors="replace").splitlines():
            row = json.loads(line) if line.strip() else {}
            for part in row.get("message", {}).get("content", []) if row.get("type") == "assistant" else []:
                if isinstance(part, dict) and part.get("type") == "tool_use":
                    yield part["name"], part["input"]


def audit(work):
    """The sandbox hides everything else, so look for the network, for changes to ./slop and for another model."""
    for name, trial in load(work / "key.json").items():
        saved = work / "ends" / f"{name}.json"
        if not saved.exists():
            print(f"{name}  has no end")
            continue
        end, found = load(saved), []
        if end["models"] != [trial["model"]]:
            found.append(f"models {end['models']}")
        if end["stopped"]:
            found.append(end["stopped"])
        if (work / "agents" / name / "slop").read_text() != RELAY.format(folder=f"{PLACE}/{name}"):
            found.append("changed ./slop")
        for tool, given in commands(work, name):
            if NETWORK.search(given.get("command", "")):
                found.append(f"network? {given['command'][:200]}")
        print("\n    ".join([f"{name}  {'look at' if found else 'nothing found'}", *found]))


def judge(row):
    """Apply the answer and run the hidden tests, as in the earlier trials."""
    if not row["said"].strip():
        return "nothing", "no answer\n"
    return kernels.play(row["change"], "slop", [row["said"]])[0]


def opened(row):
    return any(call["words"] == ["guide"] and call["status"] == 0 for call in row["calls"])


def ended(work):
    """Return every trial with its end. The service may have failed before there was one."""
    rows, invalid = [], load(work / "invalid.json")
    for name, trial in load(work / "key.json").items():
        end, why = work / "ends" / f"{name}.json", invalid.get(name, "")
        if not end.exists() and not why:
            raise SystemExit(f"{name} has no end. Run it, or mark it as invalid with again")
        rows.append({"trial": name, **trial, "invalid": why, **(load(end) if end.exists() else {"output_tokens": 0, "calls": [], "said": ""})})
    return rows


def counted(rows):
    """Leave out the trials that were repeated. If the repetition is invalid too, it counts as not right."""
    return [{**row, "outcome": "invalid"} if row["invalid"] else row for row in rows if not row["invalid"] or "repeats" in row]


def score(work):
    rows = ended(work)
    with ThreadPoolExecutor(4) as pool:
        for row, (outcome, message) in zip(rows, pool.map(judge, rows)):
            row.update(outcome=outcome, message=message)
    store(SAVED, {"frozen": load(work / "frozen.json"), "trials": rows})
    show(rows)


def chance(good, size, other_good, other_size):
    """Fisher's exact test with two sides: how often would luck alone make two groups differ at least this much?"""
    total = good + other_good
    ways = {k: comb(size, k) * comb(other_size, total - k) for k in range(max(0, total - other_size), min(size, total) + 1)}
    return sum(way for way in ways.values() if way <= ways[good]) / sum(ways.values())


def show(rows):
    counts = {}
    for group in GROUPS:
        for model in MODELS:
            mine = [row for row in counted(rows) if (row["group"], row["model"]) == (group, model)]
            right, found = sum(row["outcome"] == "passed" for row in mine), sum(map(opened, mine))
            counts[group] = [a + b for a, b in zip(counts.get(group, (0, 0, 0)), (right, found, len(mine)))]
            print(f"{group:6} {model:17} right {right:2} of {len(mine)}, opened the guide {found:2}, output tokens {sorted(row['output_tokens'] for row in mine)}")
    for group, (right, found, size) in counts.items():
        print(f"{group:6} right {right} of {size}, opened the guide {found}")
    right, found, size = counts["new"]
    print(f"The bar is {BAR} of 48. Right on the first try: {'passed' if right >= BAR else 'missed'}. Opened the guide: {'passed' if found >= BAR else 'missed'}")
    for one, other in (("new", "old"), ("named", "old"), ("named", "new")):
        print(f"{one} against {other}, right on the first try: p = {chance(counts[one][0], counts[one][2], counts[other][0], counts[other][2]):.3f}")


def replay():
    rows = load(SAVED)["trials"]
    with ThreadPoolExecutor(4) as pool:
        wrong = [row["trial"] for row, (outcome, _) in zip(rows, pool.map(judge, rows)) if outcome != row["outcome"]]
    show(rows)
    print(f"Other verdicts than before: {', '.join(wrong) or 'none'}")
    return int(bool(wrong))


def start(work, *names):
    key, tools = load(work / "key.json"), load(work / "tools.json")
    with ThreadPoolExecutor(JOBS) as pool:
        list(pool.map(lambda name: run(work, name, key[name], tools), names or sorted(key.keys() - load(work / "invalid.json"))))


def main():
    actions = {"plan": (plan, 3, 3), "run": (start, 1, 999), "audit": (audit, 1, 1), "again": (again, 3, 99), "score": (score, 1, 1), "replay": (replay, 0, 0)}
    name, *rest = sys.argv[1:] or [""]
    if name not in actions or not actions[name][1] <= len(rest) <= actions[name][2]:
        sys.exit(__doc__)
    return actions[name][0](*(Path(os.path.abspath(part)) if number == 0 else part for number, part in enumerate(rest)))


if __name__ == "__main__":
    sys.exit(main())
