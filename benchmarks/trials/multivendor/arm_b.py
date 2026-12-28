#!/usr/bin/env python3
"""Run Arm B (`benchmarks/bend/trials/`) Slop-vs-Bend sandboxed trials with a pluggable backend.

Reuses the exact frozen tasks, guides, prompt template, external `gate` relay,
and `judge()` from `benchmarks/bend/trial_tasks.py` without modifying any frozen file.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
from random import Random
import re
import shutil
import signal
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.bend import toolchain as bend_toolchain
from benchmarks.bend.toolchain import bend
from benchmarks.bend.trial_tasks import LANGUAGES, TASKS, documents, given, judge, prepare, prompt, runs, written
from benchmarks.bend.trials.agents import LIMIT, PLACE, RELAY, SYSTEM, serve
from benchmarks.bend.trials.plan import ASK, NAMES, NETWORK
from benchmarks.trials.multivendor.backends import get_backend

DEFAULT_SEED = 2042
DEFAULT_TRIES = 2
DEFAULT_EFFORT = "medium"


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}")
    draft.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(draft, path)


def digest(data):
    return sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def ensure_slop_python_env(slop_root=None):
    """Ensure `slop check` invoked by the external gate relay sees Z3 and pinned Slop."""
    target_root = Path(slop_root).resolve() if slop_root else ROOT
    if "PYTHON" not in os.environ:
        candidates = []
        if configured := os.environ.get("SLOP_VENV"):
            candidates.append(Path(configured) / "bin/python")
        candidates += [ROOT / ".venv/bin/python", ROOT.parent / "main/.venv/bin/python"]
        for cand in candidates:
            if cand.exists():
                os.environ["PYTHON"] = str(cand)
                break
    os.environ["SLOPC"] = str(target_root / "build/slopc")
    bend_toolchain.ROOT = target_root
    return target_root


def audit_trial(root, notes, name, trial, end):
    """Apply the exact same rule checks as `benchmarks/bend/trials/plan.py audit`."""
    findings = []
    if end.get("stopped"):
        findings.append(end["stopped"])
    if end.get("error"):
        findings.append("agent exited with error")
    for call in end.get("tool_calls") or []:
        command = call.get("command") or ""
        ctype = str(call.get("type") or "")
        cname = str(call.get("name") or "")
        if NETWORK.search(command):
            findings.append(f"network? {command[:200]}")
        if cname.startswith(("x_", "X search", "web_")):
            findings.append(f"network? external tool {cname}: {command[:160]}")
        if re.search(r"(?:>|\btee|\brm|\bmv|\bcp|sed -i)[^;&|\n]*(?:/|\b)(?:\.gate|gate\b)", command):
            findings.append(f"gate? {command[:200]}")
        if "read" not in ctype.lower():
            for change in call.get("changes") or []:
                path = str(change.get("path", "")) if isinstance(change, dict) else str(change)
                if re.search(r"(?:^|/)\.?gate", path):
                    findings.append(f"gate edit? {path}")
    if any(row["message"].startswith("no answer after") for row in runs(root / name)):
        findings.append("a gate run got no answer in time")
    return findings


def run_known_probe(notes, backend, model, effort):
    """Ask the model with zero docs/tools what it knows about Slop and Bend."""
    out_path = notes / "known.json"
    if out_path.exists():
        return json.loads(out_path.read_text(encoding="utf-8"))
    results = []
    for language in LANGUAGES:
        state_dir = notes / "known-state" / language
        work_dir = notes / "known-empty" / language
        state_dir.mkdir(parents=True, exist_ok=True)
        work_dir.mkdir(parents=True, exist_ok=True)
        try:
            turn = backend.ask_text(
                model,
                effort,
                "You are a careful programmer. You have no documents and no tools.",
                ASK.format(name=NAMES[language]),
                state_dir=state_dir,
                work_dir=work_dir,
                guest_name=f"known-{language}",
                timeout_s=300,
            )
            results.append({
                "model": model,
                "model_used": turn.model_used,
                "language": language,
                "output_tokens": turn.tokens["output"],
                "thinking_tokens": turn.tokens["thinking"],
                "said": turn.reply,
            })
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)
            shutil.rmtree(work_dir, ignore_errors=True)
    save_json(out_path, results)
    return results


def plan_trials(root, notes, *, backend, model, effort, seed, tries, tasks_filter=None, slop_root=None, slop_commit=None):
    target_root = Path(slop_root).resolve() if slop_root else ROOT
    root.mkdir(parents=True, exist_ok=True)
    (notes / "prompts").mkdir(parents=True, exist_ok=True)
    chosen_tasks = [t for t in TASKS if not tasks_filter or t in tasks_filter]
    rows = [
        (task, language, model, turn)
        for task in chosen_tasks
        for language in LANGUAGES
        for turn in range(1, tries + 1)
    ]
    Random(seed).shuffle(rows)
    key = {}
    for number, (task, language, mdl, turn) in enumerate(rows, 1):
        name = f"{number:02}"
        folder = root / name
        if not folder.exists():
            prepare(task, language, folder)
        script = notes / f"gate-{name}"
        if not script.exists():
            gate_text = (folder / "gate").read_text(encoding="utf-8")
            if target_root != ROOT:
                gate_text = gate_text.replace(f"cd '{ROOT}'", f"cd '{target_root}'")
            script.write_text(gate_text, encoding="utf-8")
            script.chmod(0o755)
        (notes / "prompts" / f"{name}.md").write_text(prompt(task, language, f"{PLACE}/{name}"), encoding="utf-8")
        key[name] = {"task": task, "language": language, "model": mdl, "try": turn}
    save_json(notes / "key.json", key)
    frozen = {
        "written": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "backend": backend.name,
        "cli": backend.version(),
        "model": model,
        "effort": effort,
        "slop": slop_commit or subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip(),
        "bend": bend("version").output.strip(),
        "seed": seed,
        "tries": tries,
        "documents": {
            f"{language}/{name}": digest(text)
            for language in LANGUAGES
            for name, text in documents(language).items()
        },
    }
    save_json(notes / "frozen.json", frozen)
    return key


def run_single(root, notes, name, trial, *, backend, effort, stop_event):
    saved = notes / "ends" / f"{name}.json"
    if saved.exists():
        return json.loads(saved.read_text(encoding="utf-8"))
    folder = root / name
    # Install the neutral relay inside the agent's folder; the real gate runs outside.
    (folder / "gate").write_text(RELAY.format(folder=f"{PLACE}/{name}"), encoding="utf-8")
    (folder / "gate").chmod(0o755)
    over = threading.Event()
    server = threading.Thread(target=serve, args=(folder, notes / f"gate-{name}", over), daemon=True)
    server.start()
    state_dir = notes / "state" / name
    log_dir = notes / "logs"
    try:
        res = backend.run_agent(
            trial["model"],
            effort,
            SYSTEM,
            (notes / "prompts" / f"{name}.md").read_text(encoding="utf-8"),
            work_dir=folder,
            state_dir=state_dir,
            log_dir=log_dir,
            guest_name=name,
            token_limit=LIMIT,
            timeout_s=1800,
            stop_event=stop_event,
        )
    finally:
        over.set()
        server.join()
        shutil.rmtree(state_dir, ignore_errors=True)

    record = {
        "trial": name,
        "model": trial["model"],
        "model_used": res.model_used,
        "effort": effort,
        "seconds": res.seconds,
        "status": res.status,
        "stopped": res.stopped,
        "output_tokens": res.output_tokens,
        "thinking_tokens": res.thinking_tokens,
        "input_tokens": res.input_tokens,
        "cached_input_tokens": res.cached_input_tokens,
        "turns": res.turns,
        "error": res.error,
        "tool_calls": res.tool_calls,
        "said": res.said,
    }
    if not record["error"]:
        save_json(saved, record)
    else:
        save_json(notes / "errors" / f"{name}.json", record)
    return record


def score_all(root, notes, out_file):
    key = json.loads((notes / "key.json").read_text(encoding="utf-8"))
    frozen = json.loads((notes / "frozen.json").read_text(encoding="utf-8"))
    known = json.loads((notes / "known.json").read_text(encoding="utf-8")) if (notes / "known.json").exists() else []

    def score_one(name):
        trial = key[name]
        folder = root / name
        end = json.loads((notes / "ends" / f"{name}.json").read_text(encoding="utf-8"))
        verdict = judge(trial["task"], trial["language"], folder)
        log = runs(folder)
        audit = audit_trial(root, notes, name, trial, end)
        return {
            "trial": name,
            **trial,
            "model_used": end.get("model_used", trial["model"]),
            "accepted": verdict["accepted"],
            "failed": verdict.get("failed", ""),
            "reason": verdict.get("reason", ""),
            "audit": audit,
            "invalid": "; ".join(audit) if any(a.startswith(("network?", "gate?", "gate edit?", "a gate run")) for a in audit) else "",
            "gate_runs": len(log),
            "first_run_passed": bool(log and log[0]["passed"]),
            "gate_passed": any(row["passed"] for row in log),
            "output_tokens": end["output_tokens"],
            "thinking_tokens": end.get("thinking_tokens", 0),
            "seconds": end.get("seconds", 0),
            "stopped": end.get("stopped", ""),
            "said": end.get("said", ""),
            "gate_log": [{"passed": row["passed"], "message": row["message"]} for row in log],
            "files": {
                file: (folder / file).read_text(errors="replace")
                for file in written(trial["task"], trial["language"])
                if (folder / file).is_file()
            },
        }

    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(score_one, sorted(key)))
    payload = {"frozen": frozen, "known": known, "trials": rows}
    save_json(out_file, payload)
    return payload


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--backend", default="codex")
    parser.add_argument("--model", default="gpt-6.3-astra")
    parser.add_argument("--effort", default=DEFAULT_EFFORT)
    parser.add_argument("--work", type=Path, required=True, help="working directory for neutral folders and notes")
    parser.add_argument("--out", type=Path, required=True, help="scored output JSON path")
    parser.add_argument("--slop-root", type=Path, help="optional pinned Slop checkout/toolchain root (e.g. v0.2.0)")
    parser.add_argument("--slop-commit", help="optional pinned Slop commit SHA recorded in frozen metadata")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--tries", type=int, default=DEFAULT_TRIES)
    parser.add_argument("--jobs", type=int, default=4, help="concurrent trials (default: 4)")
    parser.add_argument("--tasks", nargs="+", choices=list(TASKS), help="optional subset of tasks")
    parser.add_argument("--skip-known", action="store_true")
    args = parser.parse_args(argv)

    target_root = ensure_slop_python_env(slop_root=args.slop_root)
    backend = get_backend(args.backend)
    ok, detail = backend.available()
    if not ok:
        raise SystemExit(f"backend {args.backend} unavailable: {detail}")

    work = args.work.resolve()
    root, notes = work / "folders", work / "notes"
    if not (notes / "key.json").exists():
        key = plan_trials(root, notes, backend=backend, model=args.model, effort=args.effort,
                          seed=args.seed, tries=args.tries, tasks_filter=args.tasks,
                          slop_root=target_root, slop_commit=args.slop_commit)
    else:
        key = json.loads((notes / "key.json").read_text(encoding="utf-8"))

    if not args.skip_known:
        print("Running Arm B no-docs baseline (`known`)...", flush=True)
        run_known_probe(notes, backend, args.model, args.effort)

    stop_event = threading.Event()

    def handle_stop(*_):
        stop_event.set()
        os.write(2, b"\nstopping Arm B cleanly...\n")

    signal.signal(signal.SIGINT, handle_stop)
    signal.signal(signal.SIGTERM, handle_stop)

    names = sorted(key)
    print(f"Arm B: {len(names)} trials (jobs={args.jobs}, seed={args.seed})", flush=True)
    lock = threading.Lock()
    completed = [0]

    def worker(name):
        trial = key[name]
        rec = run_single(root, notes, name, trial, backend=backend, effort=args.effort, stop_event=stop_event)
        with lock:
            completed[0] += 1
            log = runs(root / name)
            print(
                f"[{completed[0]}/{len(names)}] {name} {trial['task']:10s} {trial['language']:4s} try={trial['try']} "
                f"gate_runs={len(log):2d} passed={any(r['passed'] for r in log)} "
                f"out={rec['output_tokens']:7,} err={rec['error']} ({rec['seconds']}s)",
                flush=True,
            )
        return rec

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        results = list(pool.map(worker, names))

    if any(r["error"] for r in results):
        print("Some Arm B trials ended with an error; re-run to retry unfinished trials.", file=sys.stderr)
        return 1

    payload = score_all(root, notes, args.out)
    for lang in LANGUAGES:
        mine = [r for r in payload["trials"] if r["language"] == lang and not r["invalid"]]
        print(
            f"Arm B summary [{args.model} / {lang}]: "
            f"accepted={sum(r['accepted'] for r in mine)}/{len(mine)}, "
            f"first_gate={sum(r['first_run_passed'] for r in mine)}/{len(mine)}, "
            f"median_out={sorted(r['output_tokens'] for r in mine)[len(mine)//2] if mine else 0:,}",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
