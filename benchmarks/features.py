"""Measure Slop language features on paired programs with the same behavior."""

import argparse
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
from tempfile import TemporaryDirectory

from bootstrap.sources import compiler_source, lower_previous
from tools.focus import declarations

from .encodings import counters, tokenizer_options
from .python.slopc import compile_source
from .tokens import ROOT


OUTPUTS = {
    "calendar": [0, 1, 1, 0, 0, 1, 0, 0],
    "checksum": [32898], "gcd": [12], "pairs": [8], "range_sum": [3150],
    "transitions": [5], "vowels": [16], "windows": [4],
}
RECEIVERS = {"calendar": "year", "pairs": "text", "transitions": "text", "windows": "text"}
GUARDS = ROOT / "benchmarks/workloads/guards"


def variants(case):
    # Only these fixed examples use these exact patterns. Keep other spacing
    # and names intact. A non-counting while and the window guard stay put.
    source = (ROOT / "benchmarks/workloads" / (case + ".slop")).read_bytes().decode()
    param = RECEIVERS.get(case)
    receiver = source
    if param:
        receiver = re.sub(r"\(" + param + r"(, |(?=\)))", "(", source)
        receiver = re.sub(r"\b" + param + r"\b", "self", receiver)
    loop = (r"    let mut i = (\w+)\n    while i < ([\w.]+) decreases \2 - i \{\n"
            r"(.+?)        i = i \+ 1\n    \}")

    def counted(text):
        return re.sub(loop, r"    for i in \1..\2 {\n\3    }", text, flags=re.DOTALL)

    return {"original": source, "self": receiver, "for": counted(source), "both": counted(receiver)}


def guard_variants(case):
    source = (GUARDS / (case + ".slop")).read_bytes().decode()
    # In these fixed inputs every braced arm belongs to a guard, including
    # the else-if chain. Editing the delimiters also covers nested guards.
    guards = source.replace(" then {", " {").replace("} else ()", "}")
    return {"original": source, "guards": guards}


def check_output(source, cases, *, native_only):
    program = source.encode()
    with TemporaryDirectory() as temp:
        exe = Path(temp) / "test"
        builds = [subprocess.check_output([ROOT / "build/slopc"], input=program, timeout=10)]
        if not native_only:
            builds.append(compile_source(program).encode())
        for c in builds:
            subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-O2", "-Ibootstrap",
                            "-pthread", "-x", "c", "-", "-lm", "-o", exe],
                           cwd=ROOT, check=True, input=c, timeout=60)
            for data, output, status in cases:
                run = subprocess.run([exe], input=data.encode(), capture_output=True, timeout=5, check=False)
                actual = run.stdout, run.returncode, run.stderr
                expected = output.encode(), status, b""
                if actual != expected:
                    raise ValueError(f"input {data!r}, expected {expected!r}, got {actual!r} for {source}")


def compiler_variants(check):
    """Expand the three new forms using the same adapter as the historical build."""
    compiler = ROOT / "build/slopc"
    live = compiler_source().encode()
    items = declarations(compiler, live)
    # The adapter prints the parsed unit and one newline. Keep the same
    # file-level comments and whitespace outside the parser's root span.
    expanded = (live[:items[0].declaration_start] +
                lower_previous(live, [compiler]).removesuffix(b"\n") + live[items[-1].end:])
    if check:
        def translate(binary, source):
            return subprocess.check_output([binary, "--compiler"], input=source, cwd=ROOT, timeout=30)

        reference = translate(compiler, live)
        with TemporaryDirectory() as tmp:
            for name, source in (("expanded", expanded), ("live", live)):
                exe = Path(tmp) / name
                subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-O0", "-Ibootstrap",
                                "-pthread", "-x", "c", "-", "-lm", "-o", exe],
                               cwd=ROOT, check=True, input=translate(compiler, source), timeout=60)
                if translate(exe, live) != reference:
                    raise ValueError(f"{name} compiler disagrees on the live source")
    return {"expanded": expanded.decode(), "live": live.decode()}


def measure(encoders, check=False, *, guards=False, compiler_syntax=False):
    if compiler_syntax:
        samples = {"compiler": compiler_variants(check)}
        modes = ("expanded", "live")
    elif guards:
        cases = json.loads((GUARDS / "cases.json").read_bytes())
        samples = {name: guard_variants(name) for name in cases}
        modes = ("original", "guards")
    else:
        cases = {name: [("", "".join(f"{n}\n" for n in numbers), 0)]
                 for name, numbers in OUTPUTS.items()}
        samples = {name: variants(name) for name in cases}
        modes = ("original", "self", "for", "both")
    if check and not compiler_syntax:
        for name, inputs in samples.items():
            for text in dict.fromkeys(inputs.values()):
                check_output(text, cases[name], native_only=guards)
    results = {}
    for label, count in encoders.items():
        rows = {name: {mode: count(text) for mode, text in inputs.items()} for name, inputs in samples.items()}
        totals = {mode: sum(r[mode] for r in rows.values()) for mode in modes}
        results[label] = {"tokens": totals, "programs": rows}
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    tokenizer_options(parser)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--guards", action="store_true", help="compare braced guards on six standalone programs")
    selection.add_argument("--compiler-syntax", action="store_true",
                           help="expand guarded statements, grouped arms and direct comparisons in the compiler")
    parser.add_argument("--check", action="store_true",
                        help="check every variant (also use the frozen Python compiler for the default suite)")
    parser.add_argument("--json", action="store_true", help="show individual programs")
    args = parser.parse_args()
    results = measure(counters(args.extended, unigram=args.unigram), args.check,
                      guards=args.guards, compiler_syntax=args.compiler_syntax)
    if args.json:
        print(json.dumps(results, indent=2))
    elif args.guards or args.compiler_syntax:
        title, before, after = (("One compiler unit", "Expanded", "Live") if args.compiler_syntax
                                else ("Six programs", "Original", "Guards"))
        print(f"{title:27} {before:>9} {after:>8} {'Change':>8}")
        for name, row in results.items():
            a, b = row["tokens"].values()
            print(f"{name:27} {a:9,} {b:8,} {b/a-1:+8.1%}")
    else:
        print(f"{'Eight programs':27} {'Original':>9} {'self':>8} {'for':>8} {'Both':>8} {'Change':>8}")
        for name, row in results.items():
            a, b, c, d = row["tokens"].values()
            print(f"{name:27} {a:9,} {b:8,} {c:8,} {d:8,} {d/a-1:+8.1%}")
