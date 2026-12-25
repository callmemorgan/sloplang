"""Let models change whole projects, and count every token that they read and write.

Each trial is a fresh agent with one project, one request and the commands in
desk.py. It decides what to read, when to compile and when to submit. Agents
that edit Slop also get the short language card, and one group of them gets
Slop's own Focus and rename commands on top.

--prepare writes one folder per trial with the task and a small client.
--serve answers those clients. The projects, the tests and the log stay on the
server's side. trials.json holds every command of every trial. This runner
carries them out again and counts what the agent read.

The large suite asks for changes to two large Slop programs. Only the groups
that edit Slop take part. The reading suite asks for the same changes in two
groups of its own. One is plain. The other can't print a file. It reads by name,
with Focus as the only way to see what is inside a function.

The tools suite asks for them once more, in three groups that can all print
files. One has only the plain commands. The second can also run the program's own
tests and add to them. The third gets slop refs, slop holes and slop cover too.

The focus suite repeats the reading suite with a Focus that finds names in any
file and shows each type and signature only once.

In the mcp suite, everybody can print files. One group also has a `slop mcp`
server of its own and decides whether to use it.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import socketserver
from threading import Lock, Semaphore

from benchmarks.encodings import counters
from .. import large, projects
from ..suite import JOBS
from .desk import ARMS, KINDS, SERVED, SUBMISSIONS, TESTED, TOOLS, Desk, cards, prompt


SUITES = {"projects": projects, "large": large, "reading": large, "tools": large, "focus": large, "mcp": large}
GROUPS = {"projects": ("slop", "slop-focus", "rs", "cpp", "go"), "large": ("slop", "slop-focus", "slop-holes"), "reading": ("slop", "slop-reader"), "tools": ("slop-files", "slop-tests", "slop-tools"),
          "focus": ("slop-files", "slop-names"), "mcp": ("slop-files", "slop-mcp")}
SLOTS = 4  # Builds and tools that may run at once.
CLIENT = """#!/usr/bin/python3 -SE
import json, os, socket, sys
args = sys.argv[1:]
text = sys.stdin.read() if args[:1] == ["edit"] or args[:1] == ["mcp"] and len(args) < 3 or "-" in args or "--patch" in args else ""
desk = socket.socket(socket.AF_UNIX)
desk.connect({socket!r})
desk.sendall(json.dumps([os.path.basename(os.path.dirname(os.path.abspath(sys.argv[0]))), args, text]).encode())
desk.shutdown(socket.SHUT_WR)
while data := desk.recv(65536):
    sys.stdout.buffer.write(data)
"""


def key(trial):
    return "-".join(str(trial[part]) for part in ("model", "trial", "task", "arm"))


def saved(suite):
    return SUITES[suite].HERE / (f"{suite}.json" if suite in ("reading", "tools", "focus", "mcp") else "trials.json")


def load(suite="projects"):
    return json.loads(saved(suite).read_text()) if saved(suite).exists() else []


def plan(suite, models, repeat):
    return [{"model": model, "trial": trial, "task": task, "arm": arm}
            for model in models for trial in range(1, repeat + 1) for task in SUITES[suite].names() for arm in GROUPS[suite]]


def prepare(trials, work, socket):
    """Write a folder for each trial. Its name says nothing about it."""
    order = sorted(trials, key=lambda trial: (trial["model"], sha256(key(trial).encode()).digest()))
    index = {f"{i:03}": trial for i, trial in enumerate(order, 1)}
    for name, trial in index.items():
        folder = work / name
        folder.mkdir(parents=True)
        card = cards(trial["arm"])
        (folder / "task.md").write_text(prompt(trial["task"], trial["arm"], folder / "dev") + (f"\n{card}" if card else ""))
        (folder / "dev").write_text(CLIENT.format(socket=str(socket)))
        (folder / "dev").chmod(0o755)
    (work.with_name(work.name + ".json")).write_text(json.dumps(index, indent=1))
    return index


def serve(index, logs, socket):
    """Answer the clients until this process is stopped. After a restart, carry on from the logs."""
    logs.mkdir(parents=True, exist_ok=True)
    desks, locks, slots = {}, {name: Lock() for name in index}, Semaphore(SLOTS)

    def desk(name):
        if name not in desks:
            desks[name] = Desk(index[name]["task"], index[name]["arm"])
            log = logs / f"{name}.jsonl"
            for line in log.read_text().splitlines() if log.exists() else []:
                args, text, _ = json.loads(line)
                desks[name].run(args, text)
        return desks[name]

    class Answer(socketserver.BaseRequestHandler):
        def handle(self):
            data = b""
            while part := self.request.recv(65536):
                data += part
            name, args, text = json.loads(data)
            with locks[name]:
                if args[:1] and args[0] in ("list", "show", "find", "edit"):
                    reply = desk(name).run(args, text)
                else:
                    with slots:
                        reply = desk(name).run(args, text)
                with (logs / f"{name}.jsonl").open("a") as log:
                    log.write(json.dumps([args, text, reply]) + "\n")
            self.request.sendall(reply.encode())

    class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
        daemon_threads = True
        request_queue_size = 128

    socket.unlink(missing_ok=True)
    with Server(str(socket), Answer) as server:
        server.serve_forever()


def replay(trial):
    """Carry out a trial's commands again. Return them with their replies, and the outcome of each submission."""
    desk, turns, outcomes = Desk(trial["task"], trial["arm"]), [], []
    for args, text in trial["calls"]:
        before = desk.submitted
        reply = desk.run(args, text)
        turns.append((args, text, reply))
        if desk.submitted > before:
            outcomes.append(desk.passed)
    # An agent that stops with work it never submitted is graded on that work.
    if not desk.passed and desk.submitted < SUBMISSIONS and desk.tried != desk.files:
        desk.refused = False
        desk.run(["submit"])
        outcomes.append(desk.passed)
    desk.close()
    return turns, outcomes


def measure(trial, encoder):
    """Return the outcome and the tokens of one trial. Each text counts once, when the agent first reads or writes it."""
    turns, outcomes = replay(trial)
    row = {"first_try": outcomes[0], "solved": outcomes[-1], "submissions": len(outcomes), "calls": len(turns),
           "failed_checks": sum(args[:1] == ["check"] and reply != "It compiles.\n" for args, _, reply in turns),
           "card": encoder(cards(trial["arm"])), "task": encoder(prompt(trial["task"], trial["arm"], "DEV/dev")),
           "read": 0, "tools": 0, "messages": 0, "edits": 0, "output": trial["output_tokens"]}
    for args, text, reply in turns:
        row[KINDS.get(args[0] if args else "", "messages")] += encoder(reply)
        row["edits"] += encoder(text) if args[:1] == ["edit"] else 0
    row["total"] = sum(row[part] for part in ("card", "task", "read", "tools", "messages", "output"))
    for tool in (*TOOLS.get(trial["arm"], ()), *(["test"] if trial["arm"] in TESTED else [])):
        row[f"used_{tool}"] = any(args[:1] == [tool] for args, _, _ in turns)
    if "mcp" in TOOLS.get(trial["arm"], ()):
        for tool in SERVED:
            row[f"used_{tool}"] = any(args[:2] == ["mcp", tool] for args, _, _ in turns)
    if "output_first" in trial:
        # What it takes from the reply to the first submission on. The message that submits still belongs to the part before.
        first = next((i for i, (args, _, _) in enumerate(turns) if args[:1] == ["submit"]), len(turns))
        row["later"] = trial["output_tokens"] - trial["output_first"] + sum(encoder(reply) for _, _, reply in turns[first:])
    return row


def measured(trials, encoder):
    """Measure every trial, a few at a time."""
    with ThreadPoolExecutor(JOBS) as pool:
        return list(zip(trials, pool.map(lambda trial: measure(trial, encoder), trials)))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--suite", choices=SUITES, default="projects", help="the changes to ask for (default: projects)")
    parser.add_argument("--start", nargs="+", metavar="MODEL", help="plan new trials for these models")
    parser.add_argument("--repeat", type=int, default=1, help="trials per model, change and group (default: 1)")
    parser.add_argument("--prepare", type=Path, metavar="DIR", help="write a folder per planned trial, and DIR.json that lists them")
    parser.add_argument("--serve", type=Path, metavar="DIR", help="answer the agents in the folders under DIR")
    parser.add_argument("--collect", nargs=2, type=Path, metavar=("DIR", "TOKENS"), help="save the logs for DIR, with the output tokens per folder in a JSON file, up to the first submission too if that matters")
    args = parser.parse_args()
    if args.prepare:
        print(f"{len(prepare(plan(args.suite, args.start, args.repeat), args.prepare, args.prepare.with_name(args.prepare.name + '.sock')))} trials")
        return
    if args.serve or args.collect:
        work = args.serve or args.collect[0]
        index, logs = json.loads(work.with_name(work.name + ".json").read_text()), work.with_name(work.name + "-logs")
    if args.serve:
        serve(index, logs, work.with_name(work.name + ".sock"))
    trials = load(args.suite)
    if args.collect:
        known = {key(trial) for trial in trials}
        for name, tokens in json.loads(args.collect[1].read_text()).items():
            if key(index[name]) not in known:
                calls = [json.loads(line)[:2] for line in (logs / f"{name}.jsonl").read_text().splitlines()] if (logs / f"{name}.jsonl").exists() else []
                trials.append({**index[name], "calls": calls, **({"output_tokens": tokens} if isinstance(tokens, int) else tokens)})
        saved(args.suite).write_text(json.dumps(trials, indent=None, separators=(",", ":")).replace('{"model"', '\n{"model"') + "\n")
    show(trials, counters(False)["o200k_base"])


def show(trials, encoder):
    rows = {}
    for trial, row in measured(trials, encoder):
        rows.setdefault((trial["model"], trial["arm"]), []).append(row)
    for (model, arm), group in sorted(rows.items(), key=lambda item: (item[0][0], list(ARMS).index(item[0][1]))):
        count = len(group)
        print(f"{model}, {ARMS[arm]}: {count} trials, " + ", ".join(
            f"{part} {sum(row[part] for row in group)}" if part in ("first_try", "solved") or part.startswith("used") else f"{part} {sum(row[part] for row in group) / count:,.1f}"
            for part in group[0]))


if __name__ == "__main__":
    main()
