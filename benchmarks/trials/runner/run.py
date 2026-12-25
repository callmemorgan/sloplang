#!/usr/bin/env python3
"""Run a plan: run.py PLAN.json RESULTS [--dry-run] [--limit N] [--model NAME] [--extra-usage]

Conversations run in a random order that the seed fixes. Start the same command again to go on after a stop.
Ctrl-C ends the open requests, saves and quits. README.md explains the rest.
"""
import argparse
import fcntl
import hashlib
import json
import os
import queue
import random
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import box
import config
import converse

DEFAULTS = {"seed": 0, "repeats": 1, "parallel": 3, "effort": "medium",
            # A second guess at a yes or no question proves nothing, so the reading arm has one attempt.
            "attempts": {"verified": 5, "program": 5, "reading": 1}}


def jobs(plan):
    """Every conversation of the plan in its fixed order."""
    out = []
    for arm in sorted(plan["arms"]):
        row = plan["arms"][arm]
        names = row.get("tasks", "all")
        if names == "all":
            names = [p.parent.name for p in (config.TASKS / arm).glob("*/task.json")]
        for name in sorted(names):
            if not (config.TASKS / arm / name / "task.json").is_file():
                raise SystemExit(f"no task {arm}/{name}")
            for language in sorted(row.get("languages", config.ARMS[arm])):
                if language not in config.ARMS[arm]:
                    raise SystemExit(f"the {arm} arm has no {language}")
                out += [(arm, name, language, model, repeat) for model in sorted(plan["models"])
                        for repeat in range(1, plan["repeats"] + 1)]
    if len(set(out)) != len(out):
        raise SystemExit("the plan names something twice")
    random.Random(plan["seed"]).shuffle(out)
    return out


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest(plan):
    """Everything that decides a result. A run that finds a difference refuses to go on."""
    files = {}
    for top, pattern in ((config.TASKS, "**/*"), (config.CARDS, "*.md"), (config.RUNNER, "*.py"),
                         (config.RUNNER, "FORMAT.md")):
        for path in sorted(top.glob(pattern)):
            if path.is_file() and "__pycache__" not in path.parts:
                files[str(path.relative_to(config.TRIALS) if path.is_relative_to(config.TRIALS) else path)] = digest(path)
    files["PROTOCOL.md"] = digest(config.TRIALS / "PROTOCOL.md")
    tools = {"slopc": config.SLOP / "build/slopc", "verus": config.VERUS / "rust_verify", "verus z3": config.VERUS / "z3",
             "dafny": config.DAFNY / "Dafny.dll", **{f"dafny {p.name}": p for p in (config.DAFNY / "z3/bin").iterdir()}, "rustc": config.RUST / "bin/rustc",
             "go": config.GOROOT / "bin/go", "python": Path(config.PYTHON), "claude": converse.CLAUDE,
             "slop z3": next((config.TOOLS / "slop-venv").glob("lib/python*/site-packages/z3/lib/libz3.so"))}
    commit = subprocess.run(["git", "-C", str(config.SLOP), "rev-parse", "HEAD"], capture_output=True, text=True, check=True)
    dirty = subprocess.run(["git", "-C", str(config.SLOP), "status", "--porcelain", "--untracked-files=no"],
                           capture_output=True, text=True, check=True)
    if dirty.stdout.strip():
        raise SystemExit(f"the Slop tree has changes:\n{dirty.stdout}")
    return {"plan": plan, "files": files, "tools": {k: digest(p) for k, p in tools.items()},
            "slop": commit.stdout.strip(), "cli": converse.version()}


def freeze(folder, plan):
    path, now = folder / "manifest.json", manifest(plan)
    if not path.exists():
        converse.save(path, {"written": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **now})
        return now
    old = json.loads(path.read_text(encoding="utf-8"))
    changed = [f"{key}: {name}" for key in ("files", "tools") for name in sorted({*old[key], *now[key]})
               if old[key].get(name) != now[key].get(name)]
    changed += [key for key in ("slop", "cli") if old[key] != now[key]]
    # More threads don't change a result. Everything else in the plan is fixed.
    rest = [{k: v for k, v in p.items() if k != "parallel"} for p in (old["plan"], plan)]
    if rest[0] != rest[1]:
        changed.append("plan")
    if changed:
        raise SystemExit("These changed since the run began, so its results can't be mixed:\n  " + "\n  ".join(changed[:40]))
    return now


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("plan", type=Path)
    parser.add_argument("results", type=Path)
    parser.add_argument("--dry-run", action="store_true", help="print the order and stop")
    parser.add_argument("--limit", type=int, help="run at most this many conversations now")
    parser.add_argument("--model", action="append", help="run only the conversations of this model now, repeat for more")
    parser.add_argument("--extra-usage", action="store_true",
                        help="go on when the plan's usage is spent and requests cost extra money")
    args = parser.parse_args()
    plan = {**DEFAULTS, **json.loads(args.plan.read_text(encoding="utf-8"))}
    plan["attempts"] = {**DEFAULTS["attempts"], **plan["attempts"]}
    order = jobs(plan)
    if unknown := set(args.model or ()) - set(plan["models"]):
        raise SystemExit(f"the plan has no {', '.join(sorted(unknown))}")
    converse.pay_extra = args.extra_usage
    if args.dry_run:
        for job in order:
            print(*job)
        print(len(order), "conversations")
        return 0
    box.enter_group()
    args.results.mkdir(parents=True, exist_ok=True)
    alone = open(args.results / ".lock", "w")       # Held until this process ends, however that happens.
    try:
        fcntl.flock(alone, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit(f"another run.py is working on {args.results}") from None
    known = freeze(args.results, plan)
    left = [job for job in order if not (args.results / f"{converse.name_of(*job)}.json").exists()]
    total, finished = len(order), len(order) - len(left)
    left = [job for job in left if not args.model or job[3] in args.model][:args.limit]
    now = len(left)
    print(f"{total} conversations, {finished} done before, order fixed by seed {plan['seed']}", flush=True)
    waiting = queue.SimpleQueue()
    for job in left:
        waiting.put(job)
    lock, broken, hopeless, start = threading.Lock(), [], [], time.monotonic()
    spent = {"output": 0, "conversations": 0}

    def tell(text):
        with lock:
            print(text, flush=True)

    def end(*_):
        if not converse.stop.is_set():
            converse.stop.set()
            os.write(2, b"\nstopping, a moment please\n")
        box.stop_all()

    def work():
        nonlocal finished
        while not converse.stop.is_set():
            try:
                job = waiting.get_nowait()
            except queue.Empty:
                return
            arm, name, language, model, repeat = job
            label = f"{arm}/{name} {language} {model} #{repeat}"
            began = time.monotonic()
            try:
                record = converse.converse(arm, name, language, model, args.results, repeat=repeat,
                                           attempts=plan["attempts"][arm], effort=plan["effort"],
                                           note=lambda text: tell(f"  {label}: {text}"),
                                           extra={"seed": plan["seed"], "cli": known["cli"], "place": order.index(job) + 1})
            except converse.Stopped:
                return
            except converse.Hopeless as error:
                hopeless.append(str(error))
                converse.stop.set()
                return
            except Exception as error:      # one odd conversation must not end the others
                broken.append(f"{label}: {type(error).__name__}: {error}")
                tell(f"  UNFINISHED {broken[-1]}")
                continue
            with lock:
                finished += 1
                spent["output"] += record["tokens"]["output"]
                spent["conversations"] += 1
                rest = (time.monotonic() - start) / spent["conversations"] * (now - spent["conversations"]) / 60
                verdict = f"solved at attempt {record['solved_at']}" if record["solved"] else (
                    f"not solved ({record['attempts'][-1]['check']['stage']}: {record['attempts'][-1]['check']['kind']})")
                print(f"[{finished}/{total}] {label}: {verdict}, {record['tokens']['output']:,} output tokens, "
                      f"{time.monotonic() - began:.0f} s, about {rest:,.0f} min left", flush=True)

    signal.signal(signal.SIGINT, end)
    signal.signal(signal.SIGTERM, end)
    threads = [threading.Thread(target=work, daemon=True) for _ in range(max(1, plan["parallel"]))]
    for thread in threads:
        thread.start()
    while any(t.is_alive() for t in threads):
        time.sleep(0.2)         # the main thread stays free for Ctrl-C
    if hopeless:
        print(f"The run can't go on: {hopeless[0]}", file=sys.stderr)
        return 3
    if converse.stop.is_set():
        print(f"stopped with {finished} of {total} done. Run the same command to go on.")
        return 130
    for line in broken:
        print("UNFINISHED", line)
    print(f"{finished} of {total} conversations done, {spent['output']:,} output tokens in this session")
    if broken:
        print("Run the same command to try the unfinished ones again.")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
