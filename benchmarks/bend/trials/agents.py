"""Run the agents of the blind trial, each in a sandbox that shows it nothing but its own folder.

python3 -m benchmarks.bend.trials.agents ROOT NOTES [--jobs N] [NUMBER ...]

ROOT and NOTES come from plan.py. For each trial this starts Claude Code without
the project's notes, settings, connectors, memory or skills. The sandbox hides
the home folder, /dev/shm and /tmp, so an agent can open neither the languages'
sources nor any answer. The gate can't run in there. It leaves a request in the
folder, and this program runs the real gate outside and hands back what it
printed. A trial that already has a result is skipped, so a stopped run goes on.

It needs Linux with bubblewrap and a Claude Code that is logged in.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import threading
import time


SETTINGS = Path.home() / ".claude"
LIMIT = 200_000
HOUSE, PLACE, PROGRAM = "/agent", "/answers", "/claude"  # What an agent sees. The real paths would name both languages.
SYSTEM = ("You are a careful programmer. You work on one small task at a time, in a folder on a Linux computer, with a shell "
          "and file tools. Nobody can answer questions, so decide for yourself when something is open.")
RELAY = """#!/bin/sh
# Check the proof in this folder. Every run counts.
cd '{folder}' || exit 1
rm -f .gate-status .gate-output
: > .gate-request
while [ ! -e .gate-status ]; do sleep 0.2; done
cat .gate-output
exit "$(cat .gate-status)"
"""
# These keep the folder's notes, the date, the system and any memory out of the context, and forbid another model.
SWITCHES = ("DISABLE_AUTOUPDATER", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "CLAUDE_CODE_DISABLE_ENVIRONMENT_INFO",
            "CLAUDE_CODE_DISABLE_CURRENT_DATE", "CLAUDE_CODE_DISABLE_CLAUDE_MDS", "CLAUDE_CODE_DISABLE_AUTO_MEMORY",
            "CLAUDE_CODE_NO_MODEL_FALLBACK", "CLAUDE_CODE_DISABLE_MODEL_ACCESS_FALLBACK",
            "CLAUDE_CODE_DISABLE_REFUSAL_FALLBACK", "CLAUDE_CODE_DISABLE_LEGACY_MODEL_REMAP")


def box(folder, logs, *arguments):
    """Return the command line that runs Claude Code in the sandbox. Of the home folder it sees only the login."""
    line = ["bwrap", "--die-with-parent", "--new-session", "--unshare-pid", "--unshare-ipc", "--unshare-uts", "--hostname", "box",
            "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin", "--symlink", "usr/bin", "/sbin", "--symlink", "usr/lib", "/lib",
            "--symlink", "usr/lib", "/lib64", "--ro-bind", "/etc", "/etc", "--ro-bind-try", "/run/systemd/resolve", "/run/systemd/resolve",
            "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--bind", str(SETTINGS), f"{HOUSE}/.claude"]
    for entry in sorted(SETTINGS.iterdir()):
        if entry.is_dir() and not entry.is_symlink():
            line += ["--tmpfs", f"{HOUSE}/.claude/{entry.name}"]
        elif entry.is_file() and not entry.name.startswith(".credentials"):
            line += ["--ro-bind", "/dev/null", f"{HOUSE}/.claude/{entry.name}"]
    line += ["--bind", str(logs), f"{HOUSE}/.claude/projects", "--ro-bind", os.path.realpath(shutil.which("claude")), PROGRAM,
             "--bind", str(folder), f"{PLACE}/{folder.name}", "--chdir", f"{PLACE}/{folder.name}", "--clearenv"]
    values = {"HOME": HOUSE, "PATH": "/usr/bin", "LANG": "C.UTF-8", "SHELL": "/bin/bash", "TMPDIR": "/tmp", **dict.fromkeys(SWITCHES, "1")}
    for name, value in values.items():
        line += ["--setenv", name, value]
    return [*line, PROGRAM, "-p", "--strict-mcp-config", "--setting-sources", "", "--disable-slash-commands", "--system-prompt", SYSTEM, *arguments]


def serve(folder, gate, over):
    """Run the real gate outside each time the agent asks for it."""
    request = folder / ".gate-request"
    while not over.is_set():
        if request.exists():
            request.unlink()
            ran = subprocess.run(["nice", "-n", "15", str(gate)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
            (folder / ".gate-output").write_bytes(ran.stdout)
            part = folder / ".gate-part"
            part.write_text(str(ran.returncode))
            part.rename(folder / ".gate-status")
        over.wait(0.1)


def run(root, notes, name, model, effort):
    folder, saved = root / name, notes / "ends" / f"{name}.json"
    if saved.exists():
        return
    logs = notes / "logs" / name
    logs.mkdir(parents=True, exist_ok=True)
    saved.parent.mkdir(exist_ok=True)
    (folder / "gate").write_text(RELAY.format(folder=f"{PLACE}/{name}"))
    (folder / "gate").chmod(0o755)
    over = threading.Event()
    server = threading.Thread(target=serve, args=(folder, notes / f"gate-{name}", over), daemon=True)
    server.start()
    command = box(folder, logs, "--model", model, "--effort", effort, "--tools", "Bash,Read,Write,Edit,Glob,Grep", "--dangerously-skip-permissions",
                  "--output-format", "stream-json", "--include-partial-messages", "--verbose")
    start, written, end, why = time.monotonic(), 0, {}, ""
    with (notes / "logs" / f"{name}.stream").open("w") as stream, (notes / "logs" / f"{name}.err").open("w") as err:
        child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, text=True, errors="replace", start_new_session=True)
        child.stdin.write((notes / "prompts" / f"{name}.md").read_text())
        child.stdin.close()
        for line in child.stdout:
            row = json.loads(line) if line.startswith("{") else {}
            if row.get("type") == "stream_event":
                event = row["event"]
                if event.get("type") == "message_delta":
                    written += event.get("usage", {}).get("output_tokens", 0)
                    if written > LIMIT:
                        why = f"stopped after {written} output tokens"
                        os.killpg(child.pid, signal.SIGKILL)
                continue
            stream.write(line)
            if row.get("type") == "result":
                end = row
        status = child.wait()
    over.set()
    server.join()
    result = {"trial": name, "model": model, "effort": effort, "seconds": round(time.monotonic() - start), "status": status, "stopped": why,
              "output_tokens": written, "turns": end.get("num_turns"), "error": end.get("is_error", not why),
              "models": sorted(end.get("modelUsage", {})), "said": end.get("result", "")}
    if not result["error"]:
        saved.write_text(json.dumps(result, indent=1) + "\n")
    print(name, "ended" if not result["error"] else f"FAILED, see {notes / 'logs' / name}.err", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("root", type=Path, metavar="ROOT")
    parser.add_argument("notes", type=Path, metavar="NOTES")
    parser.add_argument("names", nargs="*", metavar="NUMBER")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--effort", default="medium")
    options = parser.parse_args()
    root, notes = options.root.absolute(), options.notes.absolute()
    key = json.loads((notes / "key.json").read_text())
    with ThreadPoolExecutor(options.jobs) as pool:
        list(pool.map(lambda name: run(root, notes, name, key[name]["model"], options.effort), options.names or sorted(key)))


if __name__ == "__main__":
    main()
