#!/usr/bin/env python3
"""Work out the answers of the reading arm again: reading.py [TASK ...] [--jobs N]

Nobody types an answer by hand. For each task this builds the four programs, runs every test of tests.json on them
and on reference.py, and gets the answer from `evidence` in task.json in every language. Then it compares that with
the key. The programs are ours, so this runs them without the sandbox. validate.py and check.py use it.

`evidence` is one of
- {"kind": "output"}: the answer is what the program prints for `run`,
- {"kind": "edit", "edits": {LANG: [[OLD, NEW], ...]}, "args": [...], "stdin": "..."}: it is what the edited program prints,
- {"kind": "search", "inputs": [[ARG, ...], ...], "hit": {"stdout": TEXT} or "prints", "give": "count" or "first"}:
  it is the number of inputs that print TEXT (or anything at all), or the first one. A program that runs for a second
  of CPU time counts as endless.
"""
import argparse
import json
import os
import resource
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import check
import config

LANGUAGES = config.ARMS["reading"]


def limit(seconds):
    def apply():
        resource.setrlimit(resource.RLIMIT_CPU, (seconds, seconds))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    return apply


def edit(text, edits):
    for old, new in edits:
        if text.count(old) != 1:
            raise ValueError(f"{old!r} occurs {text.count(old)} times")
        text = text.replace(old, new)
    return text


def build(folder, language, text):
    """Build with the flags of languages.py. Return the command that runs the program."""
    folder.mkdir()
    name = "program." + config.SUFFIX[language]
    (folder / name).write_text(text, encoding="utf-8")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    if language == "python":
        line, command = [config.PYTHON, "-I", "-m", "py_compile", name], [config.PYTHON, "-I", "-B", str(folder / name)]
    else:
        command = [str(folder / "program")]
    if language == "slop":
        env["PYTHON"] = str(config.TOOLS / "slop-venv/bin/python")
        line = [str(config.SLOP / "slop"), "build", "--no-verify", name, "-o", "program"]
    elif language == "rust":
        line = [str(config.RUST / "bin/rustc"), "--edition", "2024", "-O", name, "-o", "program"]
    elif language == "go":
        env.update(GO111MODULE="off", CGO_ENABLED="0", GOTOOLCHAIN="local", GOPROXY="off", GOTELEMETRY="off",
                   GOFLAGS="", GOENV="off", GOCACHE=str(Path(tempfile.gettempdir()) / "gocache"))
        line = [str(config.GOROOT / "bin/go"), "build", "-o", "program", name]
    done = subprocess.run(line, cwd=folder, env=env, capture_output=True, text=True, timeout=900)
    if done.returncode:
        raise ValueError(f"{language} does not build\n{done.stdout}{done.stderr}")
    if language == "rust" and "warning" in done.stderr:
        raise ValueError(f"rust warns\n{done.stderr}")
    return command


def run(command, args=(), stdin="", seconds=5):
    """Return the exit status, or None if the time ran out, with the output and stderr."""
    done = subprocess.run([*command, *args], input=stdin.encode(), capture_output=True, preexec_fn=limit(seconds),
                          timeout=900)
    status = None if done.returncode in (-24, -9) else done.returncode
    return status, check.tidy(done.stdout).decode(errors="replace"), done.stderr.decode(errors="replace")


def of(value, language):
    return value[language] if isinstance(value, dict) else value


def search(command, evidence):
    hits = []
    for args in evidence["inputs"]:
        status, out, _ = run(command, args, seconds=1)
        # A loop without progress prints nothing. Slop stops the program there, the others run on.
        want = evidence["hit"]
        if status == 0 and (out != "" if want == "prints" else out == want["stdout"]):
            hits.append(" ".join(args))
    if evidence["give"] == "count":
        return str(len(hits))
    if not hits:
        raise ValueError("no input hits")
    return hits[0]


def derive(root, language, source, command, task):
    evidence = task["evidence"]
    if evidence["kind"] == "search":
        return search(command, evidence)
    given = task.get("run", {})
    if evidence["kind"] == "edit":
        command = build(root / f"{language}-edit", language, edit(source, evidence["edits"][language]))
        given = {**given, **{k: evidence[k] for k in ("args", "stdin") if k in evidence}}
    status, out, err = run(command, given.get("args", ()), given.get("stdin", ""), 20)
    if status != given.get("exit", 0):
        raise ValueError(f"the program ended with {status}\n{out}\n{err}")
    return out


def one(folder, language, root):
    """Return the answer that this language gives and a list of problems."""
    task, bad = json.loads((folder / "task.json").read_text(encoding="utf-8")), []
    tests = json.loads((folder / "tests.json").read_text(encoding="utf-8"))
    if language == "reference":
        command = [config.PYTHON, "-I", "-B", str(folder / "reference.py")]
        answer = None
    else:
        source = (folder / f"program.{config.SUFFIX[language]}").read_text(encoding="utf-8")
        command = build(root / language, language, source)
        answer = derive(root, language, source, command, task)
    for at, test in enumerate(tests):
        status, out, err = run(command, test.get("args", ()), test.get("stdin", ""))
        want = test["stdout"]
        if isinstance(want, dict) and language == "reference":
            continue
        if status != test.get("exit", 0) or out != check.tidy(of(want, language).encode()).decode():
            bad.append(f"test {at} {test.get('args', '')} {test.get('stdin', '')!r}: status {status}, "
                       f"{out!r} instead of {of(want, language)!r} {err[:200]}")
    return answer, bad, len(tests)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tasks", nargs="*")
    parser.add_argument("--jobs", type=int, default=2)
    args = parser.parse_args()
    names = args.tasks or sorted(p.parent.name for p in (config.TASKS / "reading").glob("*/task.json"))
    jobs, wrong = [(name, lang) for name in names for lang in ("reference", *LANGUAGES)], 0
    root = Path(tempfile.mkdtemp(prefix="reading-"))

    def work(job):
        folder = config.TASKS / "reading" / job[0]
        (root / job[0]).mkdir(exist_ok=True)
        try:
            answer, bad, count = one(folder, job[1], root / job[0])
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
            return None, [f"{type(error).__name__}: {error}"], 0
        if job[1] != "reference":
            task = json.loads((folder / "task.json").read_text(encoding="utf-8"))
            keys = check.answers(folder, task, job[1])
            if check.simplify(answer) not in map(check.simplify, keys):
                bad.append(f"the key says {keys}")
        return answer, bad, count
    try:
        with ThreadPoolExecutor(args.jobs) as pool:
            for (name, lang), (answer, bad, count) in zip(jobs, pool.map(work, jobs)):
                wrong += bool(bad)
                print(f"{'BAD ' if bad else 'ok  '} {name} {lang:9} {count - len(bad)}/{count} tests"
                      + ("" if answer is None else f", answer {answer!r}"), flush=True)
                for text in bad[:4]:
                    print("      " + text.replace("\n", "\n      "))
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print(f"{len(names)} tasks, {wrong} problems")
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main())
