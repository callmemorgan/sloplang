#!/usr/bin/env python3
"""Run one conversation: ask a model, check its answer, show it what went wrong, up to a fixed number of attempts.

converse.py ARM TASK LANG MODEL --out FOLDER

Every step is saved, so a stopped conversation goes on where it was. A reply that arrived is never asked for again.
"""
import argparse
import hashlib
import json
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import box
import check
import config
import drivers
import prompts

BLIND = config.HOME / ".cache/blind-box"
CLAUDE = config.TOOLS / "claude/claude"        # a copy, because the installed one updates itself
SESSIONS = config.HOME / ".claude/projects"
MODEL_SECONDS = 3600
LONGEST_WAIT = 900
stop = threading.Event()
# Set to go on when the plan's usage is spent and each request costs extra money.
pay_extra = False
checks = threading.Semaphore(config.CHECKS)

# The model gets the prompt and little else. These switches drop the working folder, the date, the system and any
# memory from its context, and they forbid a quiet change of model. The account's email address still gets in.
ENVIRONMENT = {
    "HOME": str(config.HOME), "PATH": "/usr/bin", "LANG": "C.UTF-8",
    **dict.fromkeys(("DISABLE_AUTOUPDATER", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC",
                     "CLAUDE_CODE_DISABLE_ENVIRONMENT_INFO", "CLAUDE_CODE_DISABLE_CURRENT_DATE",
                     "CLAUDE_CODE_DISABLE_ATTACHMENTS", "CLAUDE_CODE_DISABLE_CLAUDE_MDS",
                     "CLAUDE_CODE_DISABLE_AUTO_MEMORY", "CLAUDE_CODE_NO_MODEL_FALLBACK",
                     "CLAUDE_CODE_DISABLE_MODEL_ACCESS_FALLBACK", "CLAUDE_CODE_DISABLE_REFUSAL_FALLBACK",
                     "CLAUDE_CODE_DISABLE_LEGACY_MODEL_REMAP"), "1"),
}


class Stopped(Exception):
    """The user stopped the run. Everything so far is saved."""


class Hopeless(Exception):
    """Waiting won't help, such as a missing login. The whole run must end."""


class Broken(Exception):
    """This conversation can't go on, but others can."""


def save(path, record):
    """Write a file in one step, so that it's either old or new and never half."""
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}")
    with open(draft, "w", encoding="utf-8") as file:
        json.dump(record, file, indent=1, ensure_ascii=False)
        file.flush()
        os.fsync(file.fileno())
    os.replace(draft, path)


def version():
    out = subprocess.run([CLAUDE, "--version"], env=ENVIRONMENT, capture_output=True, text=True, timeout=60, check=True)
    return out.stdout.strip()


def read(out):
    """The events of one request: the result with the whole reply in it, or None."""
    result, limit, texts, cut = None, {}, {}, ""
    last = None
    for line in out.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        kind = event.get("type") if isinstance(event, dict) else None
        if kind == "rate_limit_event":
            limit = event.get("rate_limit_info") or {}
        elif kind == "assistant":
            last = event["message"].get("id")
            texts.setdefault(last, []).extend(b["text"] for b in event["message"]["content"] if b.get("type") == "text")
        elif kind == "user" and "Output token limit hit" in json.dumps(event.get("message")):
            # The CLI asks for the rest of a reply that got too long and then returns only that rest.
            cut += "\n\n".join(texts.get(last, []))
        elif kind == "result":
            result = event
    if result and not result.get("is_error"):
        result["result"] = cut + (result.get("result") or "")
    if result:
        result["limit"] = limit
    return result


def call(model, effort, folder, prompt, session):
    """One request. Return the parsed result, or None and a text if no result came back."""
    command = [str(CLAUDE), "-p", "--model", model, "--tools", "", "--strict-mcp-config", "--setting-sources", "",
               "--disable-slash-commands", "--output-format", "stream-json", "--verbose", "--effort", effort,
               "--system-prompt", prompts.SYSTEM]
    if session:
        # A fork leaves the old session as it was, so a failed request can start again from it.
        command += ["--resume", session, "--fork-session"]
    child = subprocess.Popen(command, cwd=folder, env=ENVIRONMENT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", start_new_session=True)
    start, sent = time.monotonic(), prompt
    try:
        while True:
            try:
                out, err = child.communicate(sent, timeout=0.5)
                break
            except subprocess.TimeoutExpired:
                sent = None
                if stop.is_set():
                    raise Stopped from None
                if time.monotonic() - start > MODEL_SECONDS:
                    return None, f"no reply after {MODEL_SECONDS} seconds"
    finally:
        if child.poll() is None:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.communicate()
    if stop.is_set() and child.returncode:
        raise Stopped
    result = read(out)
    return result, "" if result else f"exit {child.returncode}: {err.strip()[-400:] or out.strip()[-400:]}"


def too_long(result):
    """Did the reply hit the output limit again and again? The CLI asks for the rest three times and then gives up."""
    return bool(result.get("is_error") and result.get("api_error_status") is None
                and re.search(r"output token maximum|context window limit", str(result.get("result") or "")))


def judge(result, text, model):
    """Is this the model's answer, or did something in between fail? Return (verdict, reason)."""
    if result is None:
        return "wait", text
    status, said = result.get("api_error_status"), str(result.get("result") or "")
    # A reply without an end is an attempt. Asking again for free would help most in the language where it happens most.
    if result.get("is_error") and not too_long(result):
        # Without its model or its login the plan can't be finished, so don't go through all the other conversations.
        if status in (401, 403, 404) or re.search(r"(?i)not logged in|please run /login|failed to authenticate|credit balance",
                                                  said):
            return "hopeless", said
        if result.get("stop_reason") == "refusal":
            return "refusal", said
        if status is not None and 400 <= status < 500 and status not in (408, 409, 425, 429):
            return "broken", said
        return "wait", said
    used = {row.get("canonicalModel", name) for name, row in (result.get("modelUsage") or {}).items()}
    if not used:
        return "wait", f"no model answered: {said}"
    if not all(name == model or name.startswith(model + "-") for name in used):
        return "broken", f"asked for {model} but got {', '.join(sorted(used))}"
    return "answer", ""


def pause(seconds):
    if stop.wait(seconds):
        raise Stopped


# When the plan's usage is spent and requests cost extra: the time at which the plan's own usage starts again.
closed_until = 0.0


def ask(record, folder, prompt, session, note):
    """Ask until an answer arrives. Limits and network trouble never count as an attempt."""
    global closed_until
    waits, delay = [], 20
    while True:
        while not pay_extra and closed_until > time.time():
            note(f"the plan's usage is spent and more would cost extra, waiting until {clock(closed_until)}")
            pause(min(closed_until - time.time() + random.uniform(5, 60), LONGEST_WAIT))
        started = time.time()
        result, text = call(record["model"], record["effort"], folder, prompt, session)
        verdict, reason = judge(result, text, record["model"])
        limit = (result or {}).get("limit") or {}
        reset = limit.get("resetsAt") or 0
        if limit.get("isUsingOverage"):
            closed_until = max(closed_until, reset or time.time() + LONGEST_WAIT)
        if verdict == "answer":
            return result, waits
        waits.append({"at": round(started), "verdict": verdict, "status": (result or {}).get("api_error_status"),
                      "text": reason[:500]})
        if verdict == "hopeless":
            raise Hopeless(reason)
        if verdict == "broken":
            raise Broken(reason)
        if len(waits) >= 5 and result is None:
            raise Broken(f"no result after {len(waits)} tries: {reason}")
        # The model's provider stopped the reply. Asking for ever won't help, and it isn't an answer either.
        if [w["verdict"] for w in waits[-3:]] == ["refusal"] * 3:
            raise Broken(f"refused {len(waits)} times: {reason}")
        seconds = delay * random.uniform(0.9, 1.1)
        if reset > time.time():
            # The limit can open earlier than announced, so look now and then.
            seconds = min(reset - time.time() + random.uniform(5, 60), LONGEST_WAIT)
        note(f"waiting {seconds:.0f} s: {reason[:120]}")
        pause(seconds)
        delay = min(delay * 2, LONGEST_WAIT)


def clock(seconds):
    return time.strftime("%H:%M", time.localtime(seconds))


def tokens(result):
    use = result.get("usage") or {}
    return {"input": use.get("input_tokens", 0), "cache_write": use.get("cache_creation_input_tokens", 0),
            "cache_read": use.get("cache_read_input_tokens", 0), "output": use.get("output_tokens", 0),
            "thinking": (use.get("output_tokens_details") or {}).get("thinking_tokens", 0)}


def test(record, reply):
    """Check a reply. Trouble with the box is tried again and never blamed on the model."""
    text, missing = prompts.answer(record["arm"], reply)
    if missing:
        return None, {"accepted": False, "stage": "format", "kind": "no answer", "feedback": missing, "visible": 0,
                      "hidden": 0, "hidden_total": 0, "seconds": 0.0}
    for left in (2, 1, 0):
        try:
            with checks:
                result = check.check(record["arm"], record["task"], record["language"], text)
        except (box.BoxError, OSError) as error:
            if stop.is_set():
                raise Stopped from None
            if not left:
                raise Broken(f"the checker failed: {error}") from error
            pause(5)
            continue
        except drivers.BadTask as error:
            raise Broken(f"the task is broken: {error}") from error
        if stop.is_set():
            raise Stopped       # the box was killed, so this verdict means nothing
        return text, result
    raise AssertionError


def name_of(arm, task, language, model, repeat):
    return f"{arm}--{task}--{language}--{model}--{repeat}"


def room(name):
    """An empty folder whose name says nothing."""
    folder = BLIND / hashlib.sha256(name.encode()).hexdigest()[:8]
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def sessions(folder):
    """Where the CLI keeps the sessions of a folder."""
    return SESSIONS / re.sub(r"[^A-Za-z0-9]", "-", str(folder))


def bring_back(theirs, kept):
    """Restore a session that the CLI no longer has, for example because the results have moved."""
    if not theirs.exists():
        if not kept.exists() or theirs.stem not in kept.read_text(encoding="utf-8"):
            raise Broken(f"the session {theirs.stem} is gone. Delete the file in `partial` to start this conversation again")
        theirs.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(kept, theirs)


def leave(folder):
    """Remove the empty folder and the sessions that belong to it."""
    if re.fullmatch(r"[0-9a-f]{8}", folder.name) and folder.parent == BLIND:
        shutil.rmtree(sessions(folder), ignore_errors=True)
        try:
            folder.rmdir()
        except OSError:
            pass


def converse(arm, task, language, model, out, *, repeat=1, attempts=5, effort="medium", note=lambda text: None, extra=None):
    name = name_of(arm, task, language, model, repeat)
    done, partial = Path(out) / f"{name}.json", Path(out) / "partial" / f"{name}.json"
    if done.exists():
        return json.loads(done.read_text(encoding="utf-8"))
    if partial.exists():
        record = json.loads(partial.read_text(encoding="utf-8"))
        same = {"attempts_allowed": attempts, "effort": effort, "system_prompt": prompts.SYSTEM}
        if any(record[k] != v for k, v in same.items()):
            raise Broken("the settings changed since this conversation began")
    else:
        record = {"name": name, "arm": arm, "task": task, "language": language, "model": model, "repeat": repeat,
                  "effort": effort, "attempts_allowed": attempts, "system_prompt": prompts.SYSTEM, **(extra or {}),
                  "started": round(time.time()), "state": "open", "attempts": [], "waits": []}
    # Two results folders may hold the same conversation, so the folder's name depends on both.
    folder, kept = room(f"{done.resolve()}"), partial.with_suffix(".jsonl")
    session = None
    for number in range(1, attempts + 1):
        if len(record["attempts"]) >= number:
            row = record["attempts"][number - 1]
        else:
            before = record["attempts"][-1] if record["attempts"] else None
            prompt = (prompts.again(arm, before["check"]["feedback"], attempts - number + 1) if before
                      else prompts.first(arm, task, language, attempts))
            start = time.time()
            if session:
                bring_back(sessions(folder) / f"{session}.jsonl", kept)
            try:
                result, waits = ask(record, folder, prompt, session, note)
            except Broken as error:
                record["waits"].append({"at": round(time.time()), "verdict": "broken", "text": str(error)[:500]})
                save(partial, record)
                raise
            # The CLI adds up cost and time over a resumed session, so take the difference.
            totals = {"cost_usd": result.get("total_cost_usd") or 0, "model_ms": result.get("duration_api_ms") or 0}
            earlier = before["totals"] if before else {}
            own = {k: round(v - earlier.get(k, 0), 8) if v >= earlier.get(k, 0) else v for k, v in totals.items()}
            row = {"number": number, "prompt": prompt, "reply": "" if too_long(result) else result.get("result") or "",
                   "too_long": too_long(result), "session": result["session_id"],
                   "resumed": session, "tokens": tokens(result), **own, "totals": totals,
                   "models": sorted(result.get("modelUsage") or {}), "stop_reason": result.get("stop_reason"),
                   "turns": result.get("num_turns"), "limit": result.get("limit"),
                   "asked": round(start), "wall_seconds": round(time.time() - start, 1), "waits": waits, "check": None}
            record["attempts"].append(row)
            save(partial, record)
            if number < attempts and (theirs := sessions(folder) / f"{row['session']}.jsonl").exists():
                shutil.copyfile(theirs, kept)
        if row["check"] is None:
            row["answer"], row["check"] = test(record, row["reply"])
            if row.get("too_long"):
                row["check"].update(kind="too long", feedback="The reply was too long and never got to its end.")
            save(partial, record)
        session = row["session"]
        if row["check"]["accepted"]:
            break
    used = [a["tokens"] for a in record["attempts"]]
    last = record["attempts"][-1]
    record.update(state="done", solved=last["check"]["accepted"],
                  solved_at=last["number"] if last["check"]["accepted"] else None,
                  tokens={k: sum(t[k] for t in used) for k in used[0]},
                  cost_usd=round(sum(a["cost_usd"] for a in record["attempts"]), 6), finished=round(time.time()))
    save(done, record)
    partial.unlink(missing_ok=True)
    kept.unlink(missing_ok=True)
    leave(folder)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("arm", choices=config.ARMS)
    parser.add_argument("task")
    parser.add_argument("language")
    parser.add_argument("model")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--attempts", type=int, default=5)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--effort", default="medium")
    args = parser.parse_args()
    box.enter_group()

    def end(*_):
        stop.set()
        box.stop_all()
    signal.signal(signal.SIGINT, end)
    signal.signal(signal.SIGTERM, end)
    try:
        record = converse(args.arm, args.task, args.language, args.model, args.out, repeat=args.repeat,
                          attempts=args.attempts, effort=args.effort, note=lambda t: print(t, file=sys.stderr),
                          extra={"cli": version()})
    except Stopped:
        print("stopped, saved", file=sys.stderr)
        return 130
    except (Hopeless, Broken) as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 3
    print(json.dumps({k: record[k] for k in ("name", "solved", "solved_at", "tokens")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
