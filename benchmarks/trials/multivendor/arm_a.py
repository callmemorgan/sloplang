#!/usr/bin/env python3
"""Run Arm A (`benchmarks/trials/`) cold-start blind trials with a pluggable backend.

Reuses the exact frozen tasks, <=2,000-token cards, system prompt, and
bubblewrap + cgroup grading harness from `benchmarks/trials/runner/` without
modifying any frozen file.
"""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import queue
import random
import shutil
import signal
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[3]
TRIALS_DIR = ROOT / "benchmarks/trials"
RUNNER_DIR = TRIALS_DIR / "runner"
HERE = Path(__file__).resolve().parent

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.trials.multivendor.backends import FatalBackendError, TransientError, get_backend

DEFAULT_SEED = 20261227
DEFAULT_EFFORT = "medium"
DEFAULT_ATTEMPTS = {"verified": 5, "program": 5, "reading": 1}
DEFAULT_ARMS = {
    "program": ["slop", "rust", "go", "python"],
    "reading": ["slop", "rust", "go", "python"],
    "verified": ["slop"],  # Verus and Dafny are not installed locally on this host.
}


def find_slop_venv():
    """Locate a Python venv with Z3 for Slop verification inside the checker box."""
    candidates = []
    if configured := os.environ.get("SLOP_VENV"):
        candidates.append(Path(configured))
    candidates += [
        ROOT / ".venv",
        ROOT.parent / "main/.venv",
    ]
    for path in candidates:
        if (path / "bin/python").exists():
            return path
    raise SystemExit("cannot find a .venv with Z3 for Slop verification (set SLOP_VENV or create .venv)")


def ensure_trial_env(data_dir, slop_root=None):
    """Unpack frozen tasks and wire local toolchains into `data_dir`."""
    data_dir = Path(data_dir).resolve()
    slop_target = Path(slop_root).resolve() if slop_root else ROOT
    os.environ["TRIALS_DATA"] = str(data_dir)
    if "TRIALS_GOROOT" not in os.environ:
        goroot = subprocess.check_output(["go", "env", "GOROOT"], text=True).strip()
        os.environ["TRIALS_GOROOT"] = goroot
    os.environ.setdefault("TRIALS_PYTHON", "/usr/bin/python3")

    if not (data_dir / "tasks/program/p01/task.json").is_file():
        subprocess.run([sys.executable, str(TRIALS_DIR / "unpack.py"), str(data_dir)], check=True)

    toolchains = data_dir / "toolchains"
    rust_link = toolchains / "rustup/toolchains/stable-x86_64-unknown-linux-gnu"
    rust_link.parent.mkdir(parents=True, exist_ok=True)
    if not rust_link.exists():
        sysroot = subprocess.check_output(["rustc", "--print", "sysroot"], text=True).strip()
        rust_link.symlink_to(sysroot)

    venv_link = toolchains / "slop-venv"
    if not venv_link.exists():
        venv_link.symlink_to(find_slop_venv())

    slop_link = data_dir / "slop"
    if slop_link.is_symlink() or not slop_link.exists():
        slop_link.unlink(missing_ok=True)
        slop_link.symlink_to(slop_target)

    if str(RUNNER_DIR) not in sys.path:
        sys.path.insert(0, str(RUNNER_DIR))


def save_atomic(path, record):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}")
    with draft.open("w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=1, ensure_ascii=False)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(draft, path)


def digest_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build_jobs(tasks_root, arms_map, model, seed, repeats=1, task_filter=None):
    jobs = []
    for arm in sorted(arms_map):
        names = sorted(p.parent.name for p in (tasks_root / arm).glob("*/task.json"))
        if task_filter:
            wanted = {t for t in task_filter if "/" not in t or t.startswith(f"{arm}/")}
            names = [n for n in names if n in wanted or f"{arm}/{n}" in wanted]
        for task in names:
            for lang in sorted(arms_map[arm]):
                for repeat in range(1, repeats + 1):
                    jobs.append((arm, task, lang, model, repeat))
    random.Random(seed).shuffle(jobs)
    return jobs


def conv_name(arm, task, lang, model, repeat):
    return f"{arm}--{task}--{lang}--{model}--{repeat}"


def build_manifest(plan, backend, tasks_root, slop_commit=None):
    files = {}
    for top, pattern in (
        (tasks_root, "**/*"),
        (TRIALS_DIR / "cards", "*.md"),
        (RUNNER_DIR, "*.py"),
        (HERE, "*.py"),
    ):
        for path in sorted(top.glob(pattern)):
            if path.is_file() and "__pycache__" not in path.parts:
                rel = str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path.relative_to(tasks_root.parent))
                files[rel] = digest_file(path)
    files["benchmarks/trials/PROTOCOL.md"] = digest_file(TRIALS_DIR / "PROTOCOL.md")
    slop_sha = slop_commit or subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
    tool_versions = {
        "slop_commit": slop_sha,
        "cli": backend.version(),
        "rustc": subprocess.check_output(["rustc", "--version"], text=True).strip(),
        "go": subprocess.check_output(["go", "version"], text=True).strip(),
        "python": subprocess.check_output([os.environ["TRIALS_PYTHON"], "--version"], text=True).strip(),
    }
    return {
        "written": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "plan": plan,
        "tools": tool_versions,
        "files_sha256": hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest(),
        "file_count": len(files),
    }


def run_one(arm, task, lang, model, repeat, *, backend, effort, attempts, out_dir, scratch_dir,
            check_sem, stop_event, note, extra, timeout_s=900):
    import box
    import check
    import drivers
    import prompts

    name = conv_name(arm, task, lang, model, repeat)
    done_path = out_dir / f"{name}.json"
    partial_path = out_dir / "partial" / f"{name}.json"
    if done_path.exists():
        return json.loads(done_path.read_text(encoding="utf-8"))

    if partial_path.exists():
        record = json.loads(partial_path.read_text(encoding="utf-8"))
    else:
        record = {
            "name": name,
            "arm": arm,
            "task": task,
            "language": lang,
            "model": model,
            "backend": backend.name,
            "repeat": repeat,
            "effort": effort,
            "attempts_allowed": attempts,
            "system_prompt": prompts.SYSTEM,
            **(extra or {}),
            "started": round(time.time()),
            "state": "open",
            "attempts": [],
            "waits": [],
        }

    room_id = hashlib.sha256(f"{done_path.resolve()}".encode()).hexdigest()[:10]
    room_root = scratch_dir / room_id
    state_dir = room_root / "state"
    work_dir = room_root / "empty"
    state_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    session = None
    earlier_totals = None
    try:
        for number in range(1, attempts + 1):
            if len(record["attempts"]) >= number:
                row = record["attempts"][number - 1]
                session = row["session"]
                earlier_totals = row.get("totals")
            else:
                before = record["attempts"][-1] if record["attempts"] else None
                prompt = (
                    prompts.again(arm, before["check"]["feedback"], attempts - number + 1)
                    if before
                    else prompts.first(arm, task, lang, attempts)
                )
                waits, delay = [], 15
                turn = None
                for retry in range(6):
                    if stop_event.is_set():
                        raise InterruptedError("stopped")
                    try:
                        turn = backend.ask_text(
                            model,
                            effort,
                            prompts.SYSTEM,
                            prompt,
                            session=session,
                            earlier_totals=earlier_totals,
                            state_dir=state_dir,
                            work_dir=work_dir,
                            guest_name=room_id,
                            timeout_s=timeout_s,
                            stop_event=stop_event,
                        )
                        break
                    except TransientError as err:
                        waits.append({"at": round(time.time()), "text": str(err)[:400]})
                        if retry == 5:
                            raise
                        sleep_s = delay * random.uniform(0.9, 1.1)
                        note(f"retry {retry + 1}: waiting {sleep_s:.0f}s ({str(err)[:100]})")
                        if stop_event.wait(sleep_s):
                            raise InterruptedError("stopped")
                        delay = min(delay * 2, 180)
                assert turn is not None
                row = {
                    "number": number,
                    "prompt": prompt,
                    "reply": turn.reply,
                    "session": turn.session_id,
                    "resumed": session,
                    "tokens": turn.tokens,
                    "totals": turn.totals,
                    "model_used": turn.model_used,
                    "tool_calls": turn.tool_calls,
                    "wall_seconds": turn.wall_seconds,
                    "waits": waits,
                    "check": None,
                }
                record["attempts"].append(row)
                save_atomic(partial_path, record)
                session = row["session"]
                earlier_totals = row["totals"]

            if row["check"] is None:
                answer_text, missing = prompts.answer(arm, row["reply"])
                if missing:
                    result = {
                        "accepted": False,
                        "stage": "format",
                        "kind": "no answer",
                        "feedback": missing,
                        "visible": 0,
                        "hidden": 0,
                        "hidden_total": 0,
                        "seconds": 0.0,
                    }
                else:
                    result = None
                    for left in (2, 1, 0):
                        try:
                            with check_sem:
                                result = check.check(arm, task, lang, answer_text)
                            break
                        except (box.BoxError, OSError) as err:
                            if stop_event.is_set():
                                raise InterruptedError("stopped") from None
                            if not left:
                                raise RuntimeError(f"checker failed: {err}") from err
                            time.sleep(3)
                        except drivers.BadTask as err:
                            raise RuntimeError(f"bad task: {err}") from err
                row["answer"] = answer_text
                row["check"] = result
                save_atomic(partial_path, record)

            if row["check"]["accepted"]:
                break

        used = [a["tokens"] for a in record["attempts"]]
        last = record["attempts"][-1]
        record.update(
            state="done",
            solved=last["check"]["accepted"],
            solved_at=last["number"] if last["check"]["accepted"] else None,
            tokens={k: sum(t[k] for t in used) for k in used[0]},
            tool_call_count=sum(len(a.get("tool_calls") or []) for a in record["attempts"]),
            finished=round(time.time()),
        )
        save_atomic(done_path, record)
        partial_path.unlink(missing_ok=True)
        return record
    finally:
        if done_path.exists():
            shutil.rmtree(room_root, ignore_errors=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--backend", default="codex", help="backend name (default: codex)")
    parser.add_argument("--model", default="gpt-6.3-astra", help="model id")
    parser.add_argument("--effort", default=DEFAULT_EFFORT, help="reasoning effort (default: medium)")
    parser.add_argument("--out", type=Path, required=True, help="results output directory")
    parser.add_argument("--data", type=Path, default=ROOT / "build/trials", help="unpacked trials folder")
    parser.add_argument("--slop-root", type=Path, help="optional pinned Slop checkout/toolchain root (e.g. v0.2.0)")
    parser.add_argument("--slop-commit", help="optional pinned Slop commit SHA recorded in manifest")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--parallel", type=int, default=4, help="concurrent conversations (default: 4)")
    parser.add_argument("--checks", type=int, default=3, help="concurrent cgroup checks (default: 3)")
    parser.add_argument("--timeout", type=int, default=900, help="per-turn model timeout in seconds (default: 900)")
    parser.add_argument("--arms", nargs="+", choices=list(DEFAULT_ARMS), default=list(DEFAULT_ARMS))
    parser.add_argument("--tasks", nargs="+", help="optional task filter, e.g. program/p01 reading/r01 verified/v01")
    parser.add_argument("--languages", nargs="+", help="optional language filter")
    parser.add_argument("--limit", type=int, help="run at most N unfinished conversations")
    parser.add_argument("--dry-run", action="store_true", help="print scheduled jobs and exit")
    args = parser.parse_args(argv)

    ensure_trial_env(args.data, slop_root=args.slop_root)
    import box
    import config
    import languages

    backend = get_backend(args.backend)
    ok, detail = backend.available()
    if not ok:
        raise SystemExit(f"backend {args.backend} unavailable: {detail}")

    arms_map = {}
    for arm in args.arms:
        langs = DEFAULT_ARMS[arm]
        if args.languages:
            langs = [l for l in langs if l in args.languages]
        if langs:
            arms_map[arm] = langs

    order = build_jobs(config.TASKS, arms_map, args.model, args.seed, task_filter=args.tasks)
    if args.dry_run:
        for job in order:
            print(*job)
        print(f"{len(order)} conversations")
        return 0

    box.enter_group()
    languages.prepare()

    out_dir = args.out.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    lock_file = (out_dir / ".lock").open("w")
    try:
        fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit(f"another Arm A run is active in {out_dir}") from None

    plan = {
        "backend": args.backend,
        "model": args.model,
        "effort": args.effort,
        "seed": args.seed,
        "repeats": 1,
        "attempts": DEFAULT_ATTEMPTS,
        "arms": arms_map,
        "verified_note": "Slop only (Verus and Dafny are not installed locally)",
    }
    manifest_path = out_dir / "manifest.json"
    if not manifest_path.exists():
        save_atomic(manifest_path, build_manifest(plan, backend, config.TASKS, slop_commit=args.slop_commit))

    pending = [job for job in order if not (out_dir / f"{conv_name(*job)}.json").exists()]
    done_before = len(order) - len(pending)
    if args.limit is not None:
        pending = pending[: args.limit]
    print(f"Arm A: {len(order)} total, {done_before} done, {len(pending)} queued (parallel={args.parallel}, seed={args.seed})", flush=True)

    stop_event = threading.Event()
    check_sem = threading.Semaphore(args.checks)
    scratch_dir = out_dir / ".scratch"
    scratch_dir.mkdir(parents=True, exist_ok=True)

    def handle_stop(*_):
        if not stop_event.is_set():
            stop_event.set()
            os.write(2, b"\nstopping Arm A cleanly...\n")
        box.stop_all()

    signal.signal(signal.SIGINT, handle_stop)
    signal.signal(signal.SIGTERM, handle_stop)

    work_q = queue.SimpleQueue()
    for job in pending:
        work_q.put(job)

    print_lock = threading.Lock()
    failures = []
    stats = {"done": done_before, "solved": 0, "tokens": 0}
    cli_ver = backend.version()

    def worker():
        while not stop_event.is_set():
            try:
                job = work_q.get_nowait()
            except queue.Empty:
                return
            arm, task, lang, model, repeat = job
            label = f"{arm}/{task} {lang}"
            t0 = time.monotonic()
            try:
                rec = run_one(
                    arm, task, lang, model, repeat,
                    backend=backend,
                    effort=args.effort,
                    attempts=DEFAULT_ATTEMPTS[arm],
                    out_dir=out_dir,
                    scratch_dir=scratch_dir,
                    check_sem=check_sem,
                    stop_event=stop_event,
                    note=lambda msg, _l=label: print(f"  [{_l}] {msg}", flush=True),
                    extra={"seed": args.seed, "cli": cli_ver, "place": order.index(job) + 1},
                    timeout_s=args.timeout,
                )
            except InterruptedError:
                return
            except FatalBackendError as err:
                with print_lock:
                    failures.append((label, f"FATAL: {err}"))
                    print(f"FATAL [{label}]: {err}", file=sys.stderr, flush=True)
                stop_event.set()
                return
            except Exception as err:
                with print_lock:
                    failures.append((label, str(err)))
                    print(f"ERR [{label}]: {err}", file=sys.stderr, flush=True)
                continue
            with print_lock:
                stats["done"] += 1
                stats["solved"] += int(rec["solved"])
                stats["tokens"] += rec["tokens"]["output"]
                verdict = f"PASS@{rec['solved_at']}" if rec["solved"] else f"FAIL({rec['attempts'][-1]['check']['stage']}:{rec['attempts'][-1]['check']['kind']})"
                print(
                    f"[{stats['done']}/{len(order)}] {label:22s} {verdict:20s} "
                    f"out={rec['tokens']['output']:6,} think={rec['tokens']['thinking']:5,} "
                    f"tools={rec['tool_call_count']} ({time.monotonic() - t0:.1f}s)",
                    flush=True,
                )

    threads = [threading.Thread(target=worker) for _ in range(max(1, min(args.parallel, len(pending) or 1)))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    if failures:
        print(f"Arm A finished with {len(failures)} failures:", file=sys.stderr)
        for label, msg in failures:
            print(f"  {label}: {msg}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
