#!/usr/bin/env python3
"""Check one answer: check.py ARM TASK LANG FILE prints one JSON object."""
import argparse
import base64
import functools
import json
import re
import sys
import time

import box
import config
import drivers
import languages
import rules


@functools.lru_cache(maxsize=None)
def load(arm, name):
    folder = config.TASKS / arm / name
    path = folder / "tests.json"
    try:
        task = json.loads((folder / "task.json").read_text(encoding="utf-8"))
        hidden = json.loads(path.read_text(encoding="utf-8")) if arm != "reading" else []
    except (OSError, ValueError) as error:
        raise drivers.BadTask(f"can't read {arm}/{name}: {error}") from None
    if arm != "reading" and not hidden:
        raise drivers.BadTask(f"{arm}/{name} has no hidden tests")
    return folder, task, hidden


def contract_file(folder, language):
    return (folder / f"contract.{config.SUFFIX[language]}").read_text(encoding="utf-8")


HELPERS = re.compile(r"(?m)^[ \t]*//[ \t]*HELPERS[ \t]*$")
BODY = re.compile(r"(?m)^[ \t]*//[ \t]*BODY[ \t]*$")


PARTS = re.compile(r"(?mi)^[ \t]*===[ \t]*body[ \t]*(?:===)?[ \t]*$")
HELPER_PART = re.compile(r"(?mi)^[ \t]*===[ \t]*helpers[ \t]*(?:===)?[ \t]*$")


def split_answer(text):
    """An answer for the verified arm: `=== helpers`, code, `=== body`, code."""
    text = text.replace("\r\n", "\n")
    found = PARTS.search(text)
    if not found:
        raise rules.Refused("The answer has no line `=== body`.")
    before, body = text[:found.start()], text[found.end():]
    start = HELPER_PART.search(before)
    if before.strip() and not start:
        raise rules.Refused("The answer has code before the line `=== helpers`.")
    return before[start.end():].strip("\n") if start else "", body.strip("\n")


def assemble(contract, helpers, body):
    """Put both parts into the contract. Return the file and the first line of each part."""
    marks = [list(p.finditer(contract)) for p in (HELPERS, BODY)]
    if any(len(m) != 1 for m in marks) or marks[0][0].start() > marks[1][0].start():
        raise drivers.BadTask("a contract needs // HELPERS and then // BODY, once each and on their own lines")
    (first,), (second,) = marks
    before, middle, after = contract[:first.start()], contract[first.end():second.start()], contract[second.end():]
    text = before + helpers + middle
    lines = before.count("\n") + 1, text.count("\n") + 1
    return text + body + after, lines


def tidy(data):
    """Spaces at the ends of lines and blank lines at the end don't matter."""
    return b"\n".join(line.rstrip() for line in data.split(b"\n")).rstrip(b"\n")


def data_of(test, key):
    if key + "_b64" in test:
        return base64.b64decode(test[key + "_b64"])
    return test.get(key, "").encode()


def show(data, size=600):
    text = languages.clean(data[:64 * size]).rstrip("\n")
    text = text if len(text) <= size else text[:size] + " [...]"
    return text or "(nothing)"


def show_error(data, start=300, end=600):
    """Rust, Go and Slop name the error in the first line on stderr, Python in the last one."""
    text = languages.clean(data[:1 << 16] + (b"\n" + data[-(1 << 16):] if len(data) > 1 << 17 else data[1 << 16:])).strip("\n")
    return text if len(text) <= start + end else f"{text[:start]}\n[...]\n{text[-end:]}"


def trouble(run):
    """Say what went wrong with a run, in the same words for every language."""
    limit = config.LIMITS["test"]
    if run.kind == "time":
        return "time limit", f"It ran past the time limit of {limit['cpu']} seconds."
    if run.kind == "memory":
        return "memory limit", f"It used more than {limit['memory'] // config.MB} MB of memory."
    if run.kind == "output":
        return "output limit", "It printed too much."
    if run.kind == "signal":
        return "crash", f"It stopped with {box.signal_name(run.status)}."
    return None, ""


def program_case(space, test):
    """Return None for a pass, or the kind of failure and a description for a visible example."""
    run = space.test(test.get("args", ()), data_of(test, "stdin"))
    kind, note = trouble(run)
    if not kind and run.status != test.get("exit", 0):
        kind, note = "wrong exit status", f"It exited with status {run.status} instead of {test.get('exit', 0)}."
    if not kind and tidy(run.out) != tidy(data_of(test, "stdout")):
        kind = "wrong output"
    if not kind:
        return None
    parts = []
    if test.get("args"):
        parts.append("Arguments: " + " ".join(json.dumps(a) for a in test["args"]))
    parts += [f"Input:\n{show(data_of(test, 'stdin'))}", f"Expected output:\n{show(data_of(test, 'stdout'))}",
              f"Your output:\n{show(run.out)}", note]
    if run.err.strip():
        parts.append(f"On stderr:\n{show_error(run.err)}")
    return kind, "\n\n".join(p for p in parts if p)


def call_text(task, test):
    args = ", ".join(f"{p['name']} = {json.dumps(v)}" for p, v in zip(task["params"], test["args"]))
    return f"{task['function']}({args})"


def result_text(task, values):
    parts = [f"returns {json.dumps(values[0])}"] if task.get("result") else []
    names = [p["name"] for p in task["params"] if p.get("mode") == "inout"]
    parts += [f"leaves {n} = {json.dumps(v)}" for n, v in zip(names, values[len(parts):])]
    return " and ".join(parts)


def wanted(task, test):
    return result_text(task, ([test["result"]] if task.get("result") else []) + test.get("after", []))


def function_case(space, task, signature, test):
    numbers = [str(n) for n in signature.arguments(test)]
    # Dafny programs can't read stdin, so they get the numbers as arguments.
    given = (numbers, b"") if space.language == "dafny" else ((), (" ".join(numbers) + "\n").encode())
    run = space.test(*given)
    kind, note = trouble(run)
    found = run.out.split()
    if not kind and run.status:
        kind, note = "crash", f"It stopped with status {run.status}."
    if not kind and found == [str(n).encode() for n in signature.expected(test)]:
        return None
    if not kind:
        try:
            kind, note = "wrong result", "But your function " + result_text(task, signature.read([int(n) for n in found]))
        except (ValueError, IndexError, KeyError):
            kind, note = "wrong result", f"But the output was:\n{show(run.out)}"
    text = f"{call_text(task, test)}\nExpected: it {wanted(task, test)}\n{note}"
    if run.err.strip():
        text += f"\nOn stderr:\n{show_error(run.err)}"
    return kind, text


def run_tests(case, visible, hidden, result):
    """Visible examples first. The model learns nothing about a hidden test except how it failed."""
    for test in visible:
        failure = case(test)
        if failure:
            result.update(stage="visible", kind=failure[0], feedback=f"This example fails ({failure[0]}).\n\n{failure[1]}")
            return
        result["visible"] += 1
    slow, first = 0, None
    for at, test in enumerate(hidden):
        failure = case(test)
        if not failure:
            result["hidden"] += 1
            continue
        first = first or failure[0]
        result.setdefault("failed", []).append([at, failure[0]])
        slow += failure[0] == "time limit"
        if slow == 2:
            break
    if first:
        result.update(stage="hidden", kind=first, feedback="The visible examples pass, but at least one hidden test "
                      f"fails. The first failure is: {first}.")
    else:
        result.update(accepted=True, stage="done", kind="", feedback="Accepted.")


def simplify(answer):
    return "\n".join(line.rstrip() for line in answer.strip().splitlines()).casefold()


def answers(folder, task, language):
    """The accepted answers. A file answers.json holds one answer for each language where the right ones differ."""
    path = folder / "answers.json"
    found = json.loads(path.read_text(encoding="utf-8"))[language] if path.exists() else task["answer"]
    return found if isinstance(found, list) else [found]


def check(arm, name, language, text):
    """Check the text of an answer. Raise BoxError or BadTask if the fault isn't in the answer."""
    folder, task, hidden = load(arm, name)
    result = {"accepted": False, "stage": "", "feedback": "", "visible": 0, "hidden": 0, "hidden_total": len(hidden),
              "seconds": 0.0, "kind": ""}
    start = time.monotonic()
    runs = []
    try:
        if arm == "reading":
            right = simplify(text) in map(simplify, answers(folder, task, language))
            result.update(accepted=right, stage="done" if right else "answer", kind="" if right else "wrong answer",
                          feedback="Accepted." if right else "That answer is wrong.")
        else:
            with languages.Workspace(language) as space:
                runs = space.runs
                if arm == "program":
                    languages.build(space, text)
                    run_tests(lambda t: program_case(space, t), task["examples"], hidden, result)
                else:
                    contract = contract_file(folder, language)
                    helpers, body = split_answer(text)
                    lines = place = None
                    try:
                        helpers, body = rules.review(helpers, body, contract, language, drivers.RESERVED[language])
                        source, lines = assemble(contract, helpers, body)
                        languages.verify(space, task, source)
                        own = folder / f"driver.{config.SUFFIX[language]}"
                        languages.link(space, task, contract, source, own.read_text() if own.exists() else None)
                    except languages.Failure as failure:
                        # Tools name lines of the whole file, which the model never sees.
                        if lines and failure.stage in ("verify", "build"):
                            place = (f"In submission.{config.SUFFIX[language]}, your helpers start at line {lines[0]} "
                                     f"and your body starts at line {lines[1]}.\n")
                        raise languages.Failure(failure.stage, (place or "") + failure.text, failure.kind) from None
                    signature = drivers.Signature(task)
                    run_tests(lambda t: function_case(space, task, signature, t), task["examples"], hidden, result)
    except rules.Refused as refused:
        result.update(stage="rules", kind="refused", feedback=str(refused))
    except languages.Failure as failure:
        result.update(stage=failure.stage, kind=failure.kind, feedback=failure.text)
    result["feedback"] = languages.cut(result["feedback"])
    result["seconds"] = round(time.monotonic() - start, 3)
    result["tools"] = {}
    for label, run in runs:
        row = result["tools"].setdefault(label, {"runs": 0, "cpu": 0.0, "most_cpu": 0.0, "peak_mb": 0})
        row["runs"] += 1
        row["cpu"] = round(row["cpu"] + run.cpu, 3)
        row["most_cpu"] = round(max(row["most_cpu"], run.cpu), 3)
        row["peak_mb"] = max(row["peak_mb"], run.peak // config.MB)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=config.ARMS)
    parser.add_argument("task")
    parser.add_argument("language")
    parser.add_argument("file")
    args = parser.parse_args()
    if args.language not in config.ARMS[args.arm]:
        parser.error(f"{args.arm} has {', '.join(config.ARMS[args.arm])}")
    box.enter_group()
    with open(args.file, encoding="utf-8", errors="replace") as file:
        text = file.read()
    try:
        print(json.dumps(check(args.arm, args.task, args.language, text)))
    except (box.BoxError, drivers.BadTask) as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
