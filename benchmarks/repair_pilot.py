"""Replay the two saved sets of patch answers. Only --behavior executes their code."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.focus import Program, native, replace_once

from .behavior import Failure, Probes
from .encodings import counters, tokenizer_options
from .process import ProcessLimit
from .repairs import PATCH, PROMPT


def verify(program, c, tests):
    """Check the exact outputs and rejections recorded for this version."""
    with TemporaryDirectory(prefix="slop-pilot-") as directory:
        probes = Probes(Path(directory), c, program)
        for test in tests:
            source = test["source"].encode()
            if "stdout" in test:
                probes.execute(source, test["stdout"].encode())
            elif test.get("accepted"):
                # A faulty compiler can accept an ill-typed program. Never run it.
                result = probes.translate(source, "--json")
                if result.returncode or not result.stdout or result.stderr:
                    raise Failure(f"did not reproduce incorrect acceptance of {source!r}")
            else:
                result = probes.translate(source, "--json")
                if result.returncode != 1 or result.stdout:
                    raise Failure(f"expected rejection for {source!r}")
                diagnostic = json.loads(result.stderr)
                if any(diagnostic.get(k) != v for k, v in test["diagnostic"].items()):
                    raise Failure(f"unexpected rejection for {source!r}: {diagnostic}")


def control_tests(cases, target):
    """Only the targeted bug's observed failures should change before the fix."""
    if not any("before" in test for test in target["tests"]):
        raise ValueError(f"{target['name']} has no recorded failure")
    for task in cases:
        for test in task["tests"]:
            if task is target and "before" in test:
                yield {"source": test["source"], **test["before"]}
            else:
                yield test


def native_patch(program, name, mode, broken, expected_context, replacement):
    """Send the actual broken unit to Slop and bind the repair to its native revision."""
    end = program.function(name).end
    start = end - len(program.body(name).encode())
    source = program.data[:start] + broken.encode() + program.data[end:]
    query = ("--compiler", "--focus", name)
    flags = ("--compact",) if mode == "compact" else ()
    view = json.loads(native(program.compiler, source, *query, *flags))
    if view.get("context") != expected_context or not view.get("revision"):
        raise ValueError(f"{name} {mode} native context differs from the recorded prompt")
    # Stdin carries the compiler source, so pass the two decoded strings as arguments.
    return native(program.compiler, source, *query, "--against", view["revision"],
                  "--replace", *replacement, "--emit-c")


def replay(encoders, behavior=False, *, native_focus=False):
    cases = json.loads(Path(__file__).with_suffix(".json").read_bytes())
    tests = [test for task in cases for test in task["tests"]]
    program = Program.load()
    reference = native(program.compiler, program.data, "--compiler")
    verified = set()
    rows = []
    for task in cases:
        name = task["name"]
        original = program.body(name)
        broken = replace_once(original, [task["good"], task["bad"]])
        if behavior:
            control = program.check(name, broken, program.revision(name))
            verify(program, control, control_tests(cases, task))
        for mode in ("full", "compact"):
            saved = task[mode]
            text = program.context(name, compact=mode == "compact")
            context = replace_once(text, [original, broken])
            prompt = PROMPT.format(name=name, reason=task["task"], instruction=PATCH, context=context)
            # Check the exact prompt originally sent, including all visible
            # declarations, line endings, and the inserted fault.
            if sha256(prompt.encode()).hexdigest() != saved["prompt_sha256"]:
                raise ValueError(f"{name} {mode} prompt changed. Use the matching pilot revision.")
            answer = saved["answer"]
            replacement = json.loads(answer)
            body = replace_once(broken, replacement)
            c = program.check(name, body, program.revision(name))
            if native_focus:
                checked = native_patch(program, name, mode, broken, context, replacement)
                if checked != c:
                    raise ValueError(f"{name} {mode} native edit changed the generated C")
                c = checked
            digest = sha256(c).digest()
            if behavior and digest not in verified:
                verify(program, c, tests)
                verified.add(digest)
            rows.append({"name": name, "mode": mode, "identical_c": c == reference,
                         "tokens": {label: [count(prompt), count(answer)] for label, count in encoders.items()}})
    return {"rows": rows, "tests_per_patch": len(tests) if behavior else 0,
            "bugs_reproduced": len(cases) if behavior else 0,
            "distinct_builds_tested": len(verified)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    tokenizer_options(parser)
    parser.add_argument("--json", action="store_true", help="include input and answer counts for each repair")
    parser.add_argument("--behavior", action="store_true", help="compile and run trusted answers without a sandbox")
    parser.add_argument("--native-focus", action="store_true",
                        help="also replay each recorded context and patch through native Focus")
    args = parser.parse_args()
    try:
        encoders = counters(args.extended, unigram=args.unigram)
        report = replay(encoders, args.behavior, native_focus=args.native_focus)
    except (Failure, OSError, ProcessLimit, ValueError) as error:
        parser.error(str(error))
    if args.json:
        if args.native_focus:
            report["native_focus_matches"] = len(report["rows"])
        print(json.dumps(report, indent=2))
    else:
        rows = report["rows"]
        print(f"{len(rows)} saved answers compiled, {sum(r['identical_c'] for r in rows)} reproduced identical C")
        if args.native_focus:
            print(f"Native Focus matched all {len(rows)} recorded contexts and repaired C outputs.")
        if args.behavior:
            print(f"Reproduced {report['bugs_reproduced']} original bugs.")
            print(f"Each repair passed {report['tests_per_patch']} tests across "
                  f"{report['distinct_builds_tested']} distinct repaired compiler builds.")
        else:
            print("Behavior unchecked. Pass --behavior to run the reviewed answers.")
        print("Task prompts plus replies, full Focus -> compact Focus")
        for name in encoders:
            full, compact = (sum(sum(r["tokens"][name]) for r in rows if r["mode"] == mode)
                             for mode in ("full", "compact"))
            print(f"{name:27} {full:7,} -> {compact:7,} ({compact/full-1:+.1%})")
