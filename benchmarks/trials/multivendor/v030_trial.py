#!/usr/bin/env python3
"""Run the separate v0.3.0 (`8abeb3ff`) vs v0.2.0 (`564099c0`) diagnostic/ergonomics trial.

Strictly separate from the frozen v0.2.0 Arm A/B baseline tables and from
whole-source token counts, language-only comparisons, and editing costs.
Uses the same strict bubblewrap zero-contamination isolation and 0-tool-call
protocol as Arm A.
"""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import queue
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.trials.multivendor.backends import FatalBackendError, TransientError, bwrap_base, get_backend
from benchmarks.trials.multivendor.v030_tasks import (
    TASKS,
    TASKS_BY_ID,
    V020_COMMIT,
    V030_COMMIT,
    card_for,
)

DEFAULT_SEED = 20261228
DEFAULT_EFFORT = "medium"
DEFAULT_ATTEMPTS = 5
DEFAULT_REPEATS = 2
VERSIONS = ("v0.2.0", "v0.3.0")
VERSION_COMMITS = {"v0.2.0": V020_COMMIT, "v0.3.0": V030_COMMIT}

SYSTEM = (
    "You are a careful programmer. You solve one small task at a time and reply in the exact format that the task "
    "asks for. You have no tools, and nobody can answer questions. Decide for yourself when something is open."
)
ANSWER_HINT = "Reply with one fenced code block that holds the complete program."
FENCE_RE = re.compile(r"(?m)^[ \t]*(`{3,}|~{3,})[ \t]*([^`\n]*)$")
TALK_LABELS = {"text", "txt", "plaintext", "output", "console", "terminal", "shell", "sh", "bash", "zsh"}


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


def find_slop_venv():
    candidates = []
    if configured := os.environ.get("SLOP_VENV"):
        candidates.append(Path(configured))
    candidates += [ROOT / ".venv", ROOT.parent / "main/.venv"]
    for path in candidates:
        if (path / "bin/python").exists():
            return path
    return None


def ensure_toolchains(data_dir):
    """Unpack and build exact v0.2.0 (`564099c0`) and v0.3.0 (`8abeb3ff`) Slop compilers."""
    tc_root = Path(data_dir).resolve() / "toolchains"
    tc_root.mkdir(parents=True, exist_ok=True)
    paths = {}
    for ver, commit in VERSION_COMMITS.items():
        dest = tc_root / f"slop-{ver}"
        slopc = dest / "build/slopc"
        if not slopc.is_file():
            dest.mkdir(parents=True, exist_ok=True)
            archive = subprocess.Popen(["git", "-C", str(ROOT), "archive", commit], stdout=subprocess.PIPE)
            subprocess.run(["tar", "-x", "-C", str(dest)], stdin=archive.stdout, check=True)
            assert archive.stdout is not None
            archive.stdout.close()
            if archive.wait() != 0:
                raise RuntimeError(f"git archive failed for {ver} ({commit})")
            subprocess.run(["make", "-C", str(dest), "-s", "build/seed"], check=True)
            shutil.copyfile(dest / "build/seed", slopc)
            os.chmod(slopc, 0o755)
        paths[ver] = dest
    return paths


def clean_tool_output(data):
    text = data.decode("utf-8", errors="replace") if isinstance(data, bytes) else str(data)
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)
    text = re.sub(r"/home/[^/\s:'\"`]+", "/path", text)
    text = re.sub(r"/Users/[^/\s:'\"`]+", "/path", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.strip()
    if len(text) > 3500:
        text = text[:2600] + "\n[...]\n" + text[-700:]
    return text


def tidy_bytes(data):
    return b"\n".join(line.rstrip() for line in data.split(b"\n")).rstrip(b"\n")


def fenced(text):
    longest = max((len(m) for m in re.findall(r"`+", text)), default=0)
    mark = "`" * max(3, longest + 1)
    return f"{mark}\n{text}{'' if text.endswith(chr(10)) or not text else chr(10)}{mark}"


def extract_code_block(reply):
    blocks, mark, lines, label = [], None, [], ""
    for line in reply.splitlines():
        found = FENCE_RE.match(line)
        if mark is None:
            if found:
                mark, lines = found[1], []
                label = (found[2].split() or [""])[0].lower()
        elif found and found[1][0] == mark[0] and len(found[1]) >= len(mark) and not found[2].strip():
            blocks.append((label, "\n".join(lines) + "\n"))
            mark = None
        else:
            lines.append(line)
    if mark is not None:
        blocks.append((label, "\n".join(lines) + "\n"))
    if not blocks:
        return None, "The reply has no fenced code block."
    filtered = [b for b in blocks if b[0] not in TALK_LABELS] or blocks
    return filtered[-1][1], None


def _run_in_bwrap(cmd, *, work_host, work_guest, binds, writable, stdin=b"", env=None, timeout_s=30):
    full = bwrap_base(binds, work_host, work_guest, writable=writable, env=env) + cmd
    try:
        proc = subprocess.run(full, input=stdin, capture_output=True, timeout=timeout_s, check=False)
        return proc.returncode, proc.stdout, proc.stderr, ""
    except subprocess.TimeoutExpired:
        return -1, b"", b"", "time limit"


def check_submission(task, version, source, toolchains):
    """Compile and test a candidate Slop program inside bwrap with exact v0.2.0 or v0.3.0 toolchain."""
    started = time.monotonic()
    slop_root = toolchains[version]
    venv_path = find_slop_venv()
    result = {
        "accepted": False,
        "stage": "",
        "kind": "",
        "feedback": "",
        "visible": 0,
        "hidden": 0,
        "hidden_total": len(task["hidden"]),
        "seconds": 0.0,
    }
    with tempfile.TemporaryDirectory(prefix="v030_chk_") as td:
        td_path = Path(td)
        build_dir = td_path / "work"
        build_dir.mkdir()
        (build_dir / "program.slop").write_text(source, encoding="utf-8")

        binds = [("--ro-bind", slop_root, "/opt/slop")]
        env = {"PYTHONDONTWRITEBYTECODE": "1", "PATH": "/usr/bin"}
        if venv_path is not None:
            binds.append(("--ro-bind", venv_path, "/opt/venv"))
            env["PYTHON"] = "/opt/venv/bin/python"

        rc, out, err, limit_err = _run_in_bwrap(
            ["/opt/slop/slop", "build", "--no-verify", "program.slop", "-o", "program"],
            work_host=build_dir,
            work_guest="/work",
            binds=binds,
            writable=True,
            env=env,
            timeout_s=45,
        )
        if limit_err or rc != 0:
            msg = clean_tool_output(out + err)
            if limit_err:
                msg = f"The build hit the {limit_err}.\n{msg}".strip()
            result.update(
                stage="build",
                kind=limit_err or "compile",
                feedback=f"The program did not build.\n{msg}".strip(),
                seconds=round(time.monotonic() - started, 3),
            )
            return result

        exe_host = build_dir / "program"

        def run_case(case):
            run_dir = Path(tempfile.mkdtemp(dir=td_path, prefix="run_"))
            args = list(case.get("args") or ())
            stdin_b = case.get("stdin", "").encode("utf-8")
            rc_r, out_r, err_r, lim = _run_in_bwrap(
                ["/opt/bin/program", *args],
                work_host=run_dir,
                work_guest="/run",
                binds=[("--ro-bind", exe_host, "/opt/bin/program")],
                writable=True,
                stdin=stdin_b,
                timeout_s=10,
            )
            if lim:
                return lim, f"It ran past the {lim}."
            want_exit = int(case.get("exit", 0))
            if rc_r != want_exit:
                return (
                    "wrong exit status",
                    f"It exited with status {rc_r} instead of {want_exit}.\n"
                    f"Your output:\n{clean_tool_output(out_r) or '(nothing)'}"
                    + (f"\nOn stderr:\n{clean_tool_output(err_r)}" if err_r.strip() else ""),
                )
            want_out = case.get("stdout", "").encode("utf-8")
            if tidy_bytes(out_r) != tidy_bytes(want_out):
                return (
                    "wrong output",
                    f"Expected output:\n{clean_tool_output(want_out) or '(nothing)'}\n\n"
                    f"Your output:\n{clean_tool_output(out_r) or '(nothing)'}"
                    + (f"\n\nOn stderr:\n{clean_tool_output(err_r)}" if err_r.strip() else ""),
                )
            for fname, expected_text in (case.get("expect_file") or {}).items():
                fpath = run_dir / fname
                if not fpath.is_file():
                    return "missing file", f"Expected published file `{fname}` to exist, but it was not created."
                actual_text = fpath.read_text(encoding="utf-8", errors="replace")
                if actual_text != expected_text:
                    return (
                        "wrong file content",
                        f"File `{fname}` had unexpected contents.\n"
                        f"Expected:\n{expected_text!r}\nActual:\n{actual_text!r}",
                    )
            for fname in case.get("expect_absent") or ():
                if (run_dir / fname).exists():
                    return "unexpected file", f"Expected `{fname}` to stay absent after abort, but it exists."
            leftovers = [p.name for p in run_dir.iterdir() if p.name not in (case.get("expect_file") or {})]
            if leftovers:
                return "leftover temp file", f"Unexpected leftover files remained in working directory: {leftovers}"
            return None

        for case in task["examples"]:
            failure = run_case(case)
            if failure:
                kind, detail = failure
                result.update(
                    stage="visible",
                    kind=kind,
                    feedback=f"This example fails ({kind}).\n\n{detail}",
                    seconds=round(time.monotonic() - started, 3),
                )
                return result
            result["visible"] += 1

        first_hidden = None
        for case in task["hidden"]:
            failure = run_case(case)
            if failure:
                first_hidden = first_hidden or failure[0]
            else:
                result["hidden"] += 1

        if first_hidden:
            result.update(
                stage="hidden",
                kind=first_hidden,
                feedback=f"The visible examples pass, but at least one hidden test fails. The first failure is: {first_hidden}.",
            )
        else:
            result.update(accepted=True, stage="done", kind="", feedback="Accepted.")
        result["seconds"] = round(time.monotonic() - started, 3)
        return result


def format_example(number, case):
    parts = [f"Example {number}"]
    if case.get("args"):
        parts.append("Arguments: " + " ".join(json.dumps(a) for a in case["args"]))
    stdin_s = case.get("stdin", "")
    parts.append(f"Input:\n{fenced(stdin_s)}" if stdin_s else "Input: nothing")
    stdout_s = case.get("stdout", "")
    parts.append(f"Output:\n{fenced(stdout_s)}" if stdout_s else "Output: nothing")
    if case.get("exit"):
        parts.append(f"Exit status: {case['exit']}")
    for fname, content in (case.get("expect_file") or {}).items():
        parts.append(f"Published file `{fname}`:\n{fenced(content)}" if content else f"Published file `{fname}`: empty")
    for fname in case.get("expect_absent") or ():
        parts.append(f"File `{fname}` must NOT exist.")
    return "\n".join(parts)


def build_first_prompt(task, version, starter_check, attempts):
    card = card_for(task["group"], version)
    parts = [
        f"These notes describe Slop.\n\n<notes>\n{card}\n</notes>",
        f"Solve this task in Slop.\n\n# Task\n\n{task['statement']}",
    ]
    if task["kind"] == "repair":
        parts.append(f"Starting program (`program.slop`):\n\n{fenced(task['starter'])}")
        parts.append(f"Current failure when checked:\n\n{fenced(starter_check['feedback'])}")
    parts.append(
        "The program gets its arguments on the command line and its input on standard input. "
        "It exits with status 0 unless the task says otherwise."
    )
    parts.append("\n\n".join(format_example(i, c) for i, c in enumerate(task["examples"], 1)))
    parts.append("More tests stay hidden.")
    if attempts > 1:
        parts.append(f"You have {attempts} attempts. After a failed one you see what the tools say.")
    parts.append(ANSWER_HINT)
    return "\n\n".join(parts) + "\n"


def build_again_prompt(feedback, left):
    more = "This is your last attempt." if left == 1 else f"You have {left} attempts left."
    return f"That attempt failed.\n\n{fenced(feedback)}\n\n{more} {ANSWER_HINT}\n"


def verify_all_tasks(toolchains):
    """Deterministically verify all 14 reference solutions and all 8 repair starters on both v0.2.0 and v0.3.0."""
    starter_checks = {}
    ok = True
    for task in TASKS:
        tid = task["id"]
        for ver in VERSIONS:
            ref_res = check_submission(task, ver, task["refs"][ver], toolchains)
            if not ref_res["accepted"]:
                print(f"FAIL REF [{tid} / {ver}]: {ref_res['stage']} {ref_res['kind']}: {ref_res['feedback']}", file=sys.stderr)
                ok = False
            else:
                print(f"OK   REF [{tid:26s} / {ver}] vis={ref_res['visible']} hid={ref_res['hidden']}/{ref_res['hidden_total']} ({ref_res['seconds']}s)")
            if task["kind"] == "repair":
                st_res = check_submission(task, ver, task["starter"], toolchains)
                starter_checks[(tid, ver)] = st_res
                if st_res["accepted"]:
                    print(f"FAIL STARTER [{tid} / {ver}]: starter unexpectedly passed!", file=sys.stderr)
                    ok = False
                else:
                    first_line = st_res["feedback"].splitlines()[1] if len(st_res["feedback"].splitlines()) > 1 else st_res["feedback"]
                    print(f"OK   BUG [{tid:26s} / {ver}] stage={st_res['stage']:7s} kind={st_res['kind']:12s} | {first_line[:90]}")
    return ok, starter_checks


def conv_name(task_id, version, model, repeat):
    return f"{task_id}--{version}--{model}--{repeat}"


def run_one(task, version, model, repeat, *, backend, effort, attempts, out_dir, scratch_dir,
            toolchains, starter_check, check_sem, stop_event, note, extra):
    name = conv_name(task["id"], version, model, repeat)
    done_path = out_dir / f"{name}.json"
    partial_path = out_dir / "partial" / f"{name}.json"
    if done_path.exists():
        return json.loads(done_path.read_text(encoding="utf-8"))

    if partial_path.exists():
        record = json.loads(partial_path.read_text(encoding="utf-8"))
    else:
        record = {
            "name": name,
            "suite": "v030-ergonomics",
            "group": task["group"],
            "kind": task["kind"],
            "task": task["id"],
            "version": version,
            "slop_commit": VERSION_COMMITS[version],
            "model": model,
            "backend": backend.name,
            "repeat": repeat,
            "effort": effort,
            "attempts_allowed": attempts,
            "system_prompt": SYSTEM,
            "starter_stage": starter_check["stage"] if starter_check else "",
            "starter_kind": starter_check["kind"] if starter_check else "",
            **(extra or {}),
            "started": round(time.time()),
            "state": "open",
            "attempts": [],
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
                    build_again_prompt(before["check"]["feedback"], attempts - number + 1)
                    if before
                    else build_first_prompt(task, version, starter_check, attempts)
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
                            SYSTEM,
                            prompt,
                            session=session,
                            earlier_totals=earlier_totals,
                            state_dir=state_dir,
                            work_dir=work_dir,
                            guest_name=room_id,
                            timeout_s=900,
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
                code_text, missing = extract_code_block(row["reply"])
                if missing:
                    chk = {
                        "accepted": False,
                        "stage": "format",
                        "kind": "no answer",
                        "feedback": missing,
                        "visible": 0,
                        "hidden": 0,
                        "hidden_total": len(task["hidden"]),
                        "seconds": 0.0,
                    }
                else:
                    with check_sem:
                        chk = check_submission(task, version, code_text, toolchains)
                row["answer"] = code_text
                row["check"] = chk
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
            repair_tokens={k: sum(t[k] for t in used[1:]) for k in used[0]},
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
    parser.add_argument("--backend", default="codex")
    parser.add_argument("--model", default="gpt-6.3-astra")
    parser.add_argument("--effort", default=DEFAULT_EFFORT)
    parser.add_argument("--out", type=Path, help="results output directory")
    parser.add_argument("--data", type=Path, default=ROOT / "build/trials/v030")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--repeats", type=int, default=DEFAULT_REPEATS)
    parser.add_argument("--attempts", type=int, default=DEFAULT_ATTEMPTS)
    parser.add_argument("--parallel", type=int, default=6)
    parser.add_argument("--checks", type=int, default=4)
    parser.add_argument("--groups", nargs="+", choices=("diagnostics", "owning_unions", "linear_newfile"))
    parser.add_argument("--tasks", nargs="+", help="optional task IDs")
    parser.add_argument("--verify-tasks", action="store_true", help="verify all reference solutions and repair starters then exit")
    args = parser.parse_args(argv)

    toolchains = ensure_toolchains(args.data)
    if args.verify_tasks:
        ok, _ = verify_all_tasks(toolchains)
        return 0 if ok else 1

    if not args.out:
        parser.error("--out is required unless --verify-tasks is set")

    backend = get_backend(args.backend)
    ok_b, detail = backend.available()
    if not ok_b:
        raise SystemExit(f"backend {args.backend} unavailable: {detail}")

    selected_tasks = [
        t for t in TASKS
        if (not args.groups or t["group"] in args.groups)
        and (not args.tasks or t["id"] in args.tasks)
    ]

    # Pre-compute starter checks deterministically for all repair tasks.
    starter_checks = {}
    for task in selected_tasks:
        if task["kind"] == "repair":
            for ver in VERSIONS:
                chk = check_submission(task, ver, task["starter"], toolchains)
                if chk["accepted"]:
                    raise SystemExit(f"repair task {task['id']} starter unexpectedly passed on {ver}")
                starter_checks[(task["id"], ver)] = chk

    jobs = [
        (task["id"], ver, args.model, rep)
        for task in selected_tasks
        for ver in VERSIONS
        for rep in range(1, args.repeats + 1)
    ]
    random.Random(args.seed).shuffle(jobs)

    out_dir = args.out.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    lock_file = (out_dir / ".lock").open("w")
    try:
        fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit(f"another v0.3.0 trial run is active in {out_dir}") from None

    manifest_path = out_dir / "manifest.json"
    if not manifest_path.exists():
        cli_ver = backend.version()
        v2_ver = subprocess.check_output([str(toolchains["v0.2.0"] / "slop"), "--version"], text=True).strip()
        v3_ver = subprocess.check_output([str(toolchains["v0.3.0"] / "slop"), "--version"], text=True).strip()
        manifest = {
            "written": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "suite": "v030-ergonomics",
            "plan": {
                "backend": args.backend,
                "model": args.model,
                "effort": args.effort,
                "seed": args.seed,
                "repeats": args.repeats,
                "attempts": args.attempts,
                "tasks": [t["id"] for t in selected_tasks],
                "versions": list(VERSIONS),
            },
            "tools": {
                "cli": cli_ver,
                "slop_v020": f"{v2_ver} ({V020_COMMIT[:8]})",
                "slop_v030": f"{v3_ver} ({V030_COMMIT[:8]})",
            },
        }
        save_atomic(manifest_path, manifest)

    pending = [j for j in jobs if not (out_dir / f"{conv_name(*j)}.json").exists()]
    done_before = len(jobs) - len(pending)
    print(
        f"v0.3.0 ergonomics trial: {len(jobs)} total, {done_before} done, {len(pending)} queued "
        f"(parallel={args.parallel}, seed={args.seed})",
        flush=True,
    )

    stop_event = threading.Event()
    check_sem = threading.Semaphore(args.checks)
    scratch_dir = out_dir / ".scratch"
    scratch_dir.mkdir(parents=True, exist_ok=True)

    def handle_stop(*_):
        if not stop_event.is_set():
            stop_event.set()
            os.write(2, b"\nstopping v0.3.0 trial cleanly...\n")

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
            tid, ver, model, rep = job
            task = TASKS_BY_ID[tid]
            label = f"{tid} {ver} r{rep}"
            t0 = time.monotonic()
            try:
                rec = run_one(
                    task,
                    ver,
                    model,
                    rep,
                    backend=backend,
                    effort=args.effort,
                    attempts=args.attempts,
                    out_dir=out_dir,
                    scratch_dir=scratch_dir,
                    toolchains=toolchains,
                    starter_check=starter_checks.get((tid, ver)),
                    check_sem=check_sem,
                    stop_event=stop_event,
                    note=lambda msg, _l=label: print(f"  [{_l}] {msg}", flush=True),
                    extra={"seed": args.seed, "cli": cli_ver, "place": jobs.index(job) + 1},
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
                verdict = (
                    f"PASS@{rec['solved_at']}"
                    if rec["solved"]
                    else f"FAIL({rec['attempts'][-1]['check']['stage']}:{rec['attempts'][-1]['check']['kind']})"
                )
                print(
                    f"[{stats['done']}/{len(jobs)}] {label:38s} {verdict:18s} "
                    f"out={rec['tokens']['output']:6,} rep={rec['repair_tokens']['output']:5,} "
                    f"think={rec['tokens']['thinking']:5,} tools={rec['tool_call_count']} ({time.monotonic() - t0:.1f}s)",
                    flush=True,
                )

    threads = [threading.Thread(target=worker) for _ in range(max(1, min(args.parallel, len(pending) or 1)))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    if failures:
        print(f"v0.3.0 trial finished with {len(failures)} failures:", file=sys.stderr)
        for label, msg in failures:
            print(f"  {label}: {msg}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
