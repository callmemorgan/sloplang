"""Count what one small change to a kernel costs, message by message.

Each scenario in edits/ asks for the same change in four languages. The runner
applies the first edit to a copy of the program, builds it, and runs the cases.
If that fails, the next message is the real compiler output, or one failing
case when the program builds. Then it applies the repair, which has to pass.

The edits are scripted. This measures the size of an exchange, and says nothing
about how often a model would get the edit right. Whole-source and
language-only counts are separate measures. See tokens.py.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import tempfile
import tomllib

from benchmarks.encodings import counters, tokenizer_options
from bootstrap.sources import compiler_path
from .suite import BUILD, CC, CXX, HERE, JOBS, LANGUAGES, ROOT, RUSTC, MATH_LIB, cases, check_layout, library, version


SCENARIOS = HERE / "edits"
KINDS = {"clean": "The first edit works", "compile": "A slip that a compiler can catch",
         "behavior": "A slip that only a test can catch"}
MESSAGES = ("request", "source", "edit", "feedback", "repair")
REQUEST = """Change this {language} program. {task}
Reply with one or more edits in this form and nothing else. The old text must match exactly once.
<<<<<<<
old text
=======
new text
>>>>>>>

"""
LIMIT = ["prlimit", f"--data={4 << 30}"]  # Stop a program that would fill the memory.
MIDDLE = 3  # A longer run of unchanged lines inside one edit is cheaper as two edits.
THREAD = re.compile(r"(thread '\w+') \(\d+\)")  # A panic in Rust names a thread number that changes in every run.
EDIT = re.compile(r"<<<<<<<\n((?:.*\n)*?)=======\n((?:.*\n)*?)>>>>>>>\n")


def scenarios():
    return sorted(path.stem for path in SCENARIOS.glob("*.toml"))


def load(name):
    spec = tomllib.loads((SCENARIOS / f"{name}.toml").read_text())
    if spec["kind"] not in KINDS or not (HERE / spec["kernel"]).is_dir():
        raise ValueError(f"{name}: unknown kind or kernel")
    return spec


def trim(source, old, new):
    """Return the smallest whole-line edit that makes the same change and still matches once.

    Quoting more context than needed would make one language look expensive.
    """
    old, new = old.splitlines(keepends=True), new.splitlines(keepends=True)
    for end in (0, -1):
        while old and new and old[end] == new[end]:
            shorter = old[1:] if end == 0 else old[:-1]
            if source.count("".join(shorter)) != 1:
                break
            old, new = shorter, new[1:] if end == 0 else new[:-1]
    return "".join(old), "".join(new)


def check_size(source, reply):
    """Reject an edit that repeats more unchanged text than it has to."""
    for old, new in EDIT.findall(reply):
        if trim(source, old, new) != (old, new):
            raise ValueError(f"this edit needs less context:\n{old}")
        same = [block.size for block in SequenceMatcher(None, old.splitlines(), new.splitlines(), autojunk=False).get_matching_blocks()]
        if max(same) > MIDDLE:
            raise ValueError(f"split this edit, since it repeats {max(same)} unchanged lines in a row:\n{old}")
        source = source.replace(old, new)


def apply(source, reply):
    """Replace text the way an editing tool would. Reject an edit that could land in two places."""
    edits = EDIT.findall(reply)
    if not edits or EDIT.sub("", reply).strip():
        raise ValueError(f"malformed edit:\n{reply}")
    for old, new in edits:
        if source.count(old) != 1:
            raise ValueError(f"the old text matches {source.count(old)} times:\n{old}")
        source = source.replace(old, new)
    return source


def build(language, source):
    """Build one version. Return the compiler's messages and the program. Reuse earlier results."""
    commands = {"slop": [*CC, "-std=c11", "-O1", "-w", "-pthread", "-I", ROOT / "bootstrap", "-x", "c", "-", *MATH_LIB, "-o", "program"],
                "rs": [*RUSTC, "--edition=2024", "-o", "program", "kernel.rs"],
                "cpp": [*CXX, "-std=c++23", "-O1", "-Wall", "-Wextra", "-Werror", "-o", "program", "kernel.cpp"],
                "go": ["go", "build", "-o", "program", "kernel.go"]}
    command = commands[language]
    key = sha256(repr((source, command, version(command[:1], "version" if language == "go" else "--version"))).encode())
    if language == "slop":
        key.update(compiler_path().read_bytes())
        for path in [*sorted((ROOT / "bootstrap").glob("*.h")), *library()]:
            key.update(path.read_bytes())
    path = BUILD / f"edit-{language}-{key.hexdigest()[:20]}"
    if not path.is_dir():
        BUILD.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=BUILD) as work:
            # Build in the program's own folder, so that messages show short paths.
            folder = Path(work) / "made"
            folder.mkdir()
            (folder / f"kernel.{language}").write_text(source)
            translated, message = None, b""
            if language == "slop":
                done = subprocess.run([compiler_path(), "--no-verify", "--file", "kernel.slop"], cwd=folder, capture_output=True, timeout=60)
                translated, message = done.stdout, done.stderr if done.returncode else b""
            if not message:
                done = subprocess.run(list(map(str, command)), input=translated, cwd=folder, capture_output=True, timeout=300)
                message = (done.stderr or b"unknown error\n") if done.returncode else b""
                if message and language == "slop":
                    raise RuntimeError(f"the C compiler rejected Slop's translation: {message.decode()}")
            (folder / "message").write_text(message.decode().replace(f"{folder}/", ""))
            try:
                folder.rename(path)
            except OSError:
                pass  # Another run finished the same build first.
    return (path / "message").read_text(), path / "program"


def attempt(language, source, tests):
    """Return the message that a failed attempt produces, or an empty string."""
    message, path = build(language, source)
    if message:
        return message
    for data, output, status in tests:
        try:
            done = subprocess.run([*LIMIT, path], input=data, capture_output=True, timeout=10)
        except subprocess.TimeoutExpired:
            return f"input {data.decode('latin-1')!r}\nexpected {output.decode()!r} and exit status {status}\nreceived no answer within 10 seconds\n"
        if (done.stdout, done.returncode) != (output, status):
            received = THREAD.sub(r"\1", (done.stdout + done.stderr).decode("latin-1"))
            return (f"input {data.decode('latin-1')!r}\nexpected {output.decode()!r} and exit status {status}\n"
                    f"received {received!r} and exit status {done.returncode}\n")
    return ""


def tests(spec):
    """Keep the kernel's own cases, except where the scenario changes the answer."""
    changed = {case["input"].encode("latin-1"): (case["output"].encode(), case["status"]) for case in spec["cases"]}
    kept = {data: (text.encode(), status) for data in cases(spec["kernel"]).CASES.values()
            if data not in changed for text, status in [cases(spec["kernel"]).model(data)]}
    # New behavior first. That is what a developer would look at.
    return [(data, *expected) for data, expected in [*changed.items(), *kept.items()]]


def original(kernel, language):
    """Return the program that every editing experiment starts from. before/ keeps the ones that have changed since."""
    kept = HERE / f"before/{kernel}.{language}"
    return (kept if kept.exists() else HERE / kernel / f"kernel.{language}").read_text()


def exchange(name, language):
    """Run one scenario. Return its messages."""
    spec = load(name)
    source = original(spec["kernel"], language)
    checks = tests(spec)
    replies = spec[language]
    messages = {"request": REQUEST.format(language=LANGUAGES[language], task=spec["task"].strip()), "source": source,
                "edit": replies["edit"], "feedback": "", "repair": replies.get("repair", "")}
    edited = apply(source, replies["edit"])
    check_size(source, replies["edit"])
    messages["feedback"] = attempt(language, edited, checks)
    if messages["feedback"] and not messages["repair"]:
        raise AssertionError(f"{name}, {language}: the edit fails without a repair:\n{messages['feedback']}")
    if messages["repair"] and not messages["feedback"]:
        raise AssertionError(f"{name}, {language}: a repair follows an edit that already works")
    final = edited
    if messages["repair"]:
        check_size(edited, messages["repair"])
        final = apply(edited, messages["repair"])
        failure = attempt(language, final, checks)
        if failure:
            raise AssertionError(f"{name}, {language}: the repair fails:\n{failure}")
    check_layout(language, final, f"{name}, {language}: the finished program")
    return messages


def exchanges(chosen, jobs=JOBS):
    pairs = [(name, language) for name in chosen for language in LANGUAGES]
    with ThreadPoolExecutor(jobs) as pool:
        return dict(zip(pairs, pool.map(lambda pair: exchange(*pair), pairs)))


def measure(chosen, encoders):
    """Return tokens as encoding -> scenario -> language -> message."""
    result = {encoding: {} for encoding in encoders}
    for (name, language), messages in exchanges(chosen).items():
        for encoding, count in encoders.items():
            result[encoding].setdefault(name, {})[language] = {
                key: count(text) if text else 0 for key, text in messages.items()}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("scenarios", nargs="*", help="scenarios to run (default: all)")
    parser.add_argument("--transcript", action="store_true", help="print the messages instead of their sizes")
    parser.add_argument("--json", action="store_true")
    tokenizer_options(parser)
    args = parser.parse_args()
    chosen = args.scenarios or scenarios()
    if args.transcript:
        for (name, language), messages in exchanges(chosen).items():
            for key, text in messages.items():
                print(f"--- {name}, {LANGUAGES[language]}, {key}\n{text}")
        return
    result = measure(chosen, counters(args.extended, unigram=args.unigram))
    if args.json:
        print(json.dumps(result, indent=2))
        return
    for encoding, rows in result.items():
        print(f"\n{encoding}: tokens in each message, for {len(rows)} scenarios")
        print(f"  {'':10}" + "".join(f"{key:>10}" for key in MESSAGES) + f"{'total':>10}")
        for language, label in LANGUAGES.items():
            sums = [sum(row[language][key] for row in rows.values()) for key in MESSAGES]
            print(f"  {label:10}" + "".join(f"{n:10,}" for n in sums) + f"{sum(sums):10,}")


if __name__ == "__main__":
    main()
