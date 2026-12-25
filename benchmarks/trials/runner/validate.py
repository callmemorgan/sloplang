#!/usr/bin/env python3
"""Check tasks before the freeze: validate.py ARM [TASK ...] [--jobs N]

A task is fine if its files are complete, reference.py agrees with every test, the solution in each language passes
every check and no stage needs more than a third of its limit. An unchanged contract with an empty body must fail.
"""
import argparse
import importlib.util
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import box
import check
import config
import drivers
import languages
import prompts

KEYS = ("id", "title", "statement", "category", "difficulty", "author")
SHARE = 1 / 3


def solution(folder, language):
    name = "program" if folder.parent.name == "reading" else "solution"
    return (folder / f"{name}.{config.SUFFIX[language]}").read_text(encoding="utf-8")


def tight(result):
    out = []
    for stage, row in result.get("tools", {}).items():
        limit = config.LIMITS.get({"audit": "verify", "translate": "build"}.get(stage, stage))
        if row["most_cpu"] > limit["cpu"] * SHARE:
            out.append(f"{stage} takes {row['most_cpu']:.1f} of {limit['cpu']} s")
        if row["peak_mb"] * config.MB > limit["memory"] * SHARE:
            out.append(f"{stage} takes {row['peak_mb']} of {limit['memory'] // config.MB} MB")
    return out


def reference_program(folder, tests):
    out = []
    with languages.Workspace("python") as space:
        space.write("program.py", (folder / "reference.py").read_text(encoding="utf-8"))
        for at, test in enumerate(tests):
            failure = check.program_case(space, test)
            if failure:
                out.append(f"reference.py disagrees with test {at}: {failure[0]}")
    return out


def reference_function(folder, task, tests):
    spec = importlib.util.spec_from_file_location(f"reference_{folder.name}", folder / "reference.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    signature, out = drivers.Signature(task), []
    for at, test in enumerate(tests):
        try:
            want = signature.expected(test)
            signature.arguments(test)
            found = getattr(module, task["function"])(*json.loads(json.dumps(test["args"])))
            result, after = found if signature.after else (found, [])
            mine = signature.expected({"result": json.loads(json.dumps(result)), "after": json.loads(json.dumps(after))})
            if mine != want:
                out.append(f"reference.py disagrees with test {at}")
        except Exception as error:
            out.append(f"test {at}: {type(error).__name__}: {error}")
    return out


def files(arm, name):
    folder, task, hidden = check.load(arm, name)
    out = [f"task.json has no {key}" for key in KEYS if key not in task]
    if task.get("id") != name:
        out.append("the id isn't the folder name")
    if task.get("difficulty") not in (1, 2, 3):
        out.append("difficulty must be 1, 2 or 3")
    if arm == "reading":
        needed = ("question",) if (folder / "answers.json").exists() else ("question", "answer")
        out += [f"task.json has no {key}" for key in needed if key not in task]
        for lang in config.ARMS[arm] if not out else ():
            for answer in check.answers(folder, task, lang):
                if not check.simplify(answer):
                    out.append(f"the answer for {lang} is empty")
        return out
    if len(task.get("examples", ())) != 3:
        out.append("expected three visible examples")
    if len(hidden) < 20:
        out.append(f"only {len(hidden)} hidden tests")
    seen = [json.dumps({k: t.get(k) for k in ("args", "stdin", "stdin_b64")}, sort_keys=True)
            for t in [*task.get("examples", ()), *hidden]]
    if len(set(seen)) != len(seen):
        out.append("two tests have the same input")
    if arm == "program":
        out += reference_program(folder, [*task["examples"], *hidden])
    else:
        out += reference_function(folder, task, [*task["examples"], *hidden])
    return out


def language(arm, name, lang):
    folder, task, _ = check.load(arm, name)
    text = solution(folder, lang)
    out = []
    if arm == "reading":
        with languages.Workspace(lang) as space:
            languages.build(space, text)
            if "run" in task:
                # The output is a text, or one text for each language where they differ.
                run = dict(task["run"])
                if isinstance(run.get("stdout"), dict):
                    run["stdout"] = run["stdout"][lang]
                failure = check.program_case(space, run)
                if failure:
                    out.append(f"`run` fails: {failure[1]}")
        return out, {}
    result = check.check(arm, name, lang, text)
    if not result["accepted"]:
        out.append(f"the solution fails at {result['stage']} ({result['kind']}): {result['feedback']}")
        if result.get("failed"):
            out.append(f"failed hidden tests: {result['failed']}")
    out += tight(result)
    if arm == "verified" and check.check(arm, name, lang, "=== helpers\n=== body\n")["accepted"]:
        out.append("an empty body is accepted")
    if (config.CARDS / f"{arm}-{lang}.md").exists():
        prompts.first(arm, name, lang, 5)
    return out, result.get("tools", {})


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("arm", choices=config.ARMS)
    parser.add_argument("tasks", nargs="*")
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args()
    box.enter_group()
    names = args.tasks or sorted(p.parent.name for p in (config.TASKS / args.arm).glob("*/task.json"))
    jobs = [(name, lang) for name in names for lang in (None, *config.ARMS[args.arm])]

    def one(job):
        try:
            return (files(args.arm, job[0]), {}) if job[1] is None else language(args.arm, *job)
        except languages.Failure as failure:
            return [f"{failure.stage}: {failure.text}"], {}
        except (box.BoxError, drivers.BadTask, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
            return [f"{type(error).__name__}: {error}"], {}
    bad = 0
    with ThreadPoolExecutor(args.jobs) as pool:
        for (name, lang), (problems, tools) in zip(jobs, pool.map(one, jobs)):
            bad += bool(problems)
            used = ", ".join(f"{k} {v['most_cpu']:.1f} s" for k, v in tools.items())
            print(f"{'BAD ' if problems else 'ok  '} {name} {lang or 'files'} {used}", flush=True)
            for problem in problems:
                print("      " + problem.replace("\n", "\n      "))
    print(f"{len(names)} tasks, {bad} problems")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
