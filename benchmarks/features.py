"""Compare self and for under the same formatting on small, non-compiler programs."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from .encodings import counters
from .python.slopc import compile_source
from .tokens import ROOT


OUTPUTS = {
    "calendar": [0, 1, 1, 0, 0, 1, 0, 0],
    "checksum": [32898], "gcd": [12], "pairs": [8], "range_sum": [3150],
    "transitions": [5], "vowels": [16], "windows": [4],
}
RECEIVERS = {"calendar": "year", "pairs": "text", "transitions": "text", "windows": "text"}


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
        return re.sub(loop, r"    for i in \1..\2 {\n\3    }", text, flags=re.S)

    return {"original": source, "self": receiver, "for": counted(source), "both": counted(receiver)}


def check_output(source, numbers):
    program = source.encode()
    expected = "".join(f"{n}\n" for n in numbers).encode()
    with TemporaryDirectory() as temp:
        exe = Path(temp) / "test"
        native = subprocess.check_output([ROOT / "build/slopc"], input=program, timeout=10)
        for c in (native, compile_source(program).encode()):
            subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-O2", "-Ibootstrap",
                            "-x", "c", "-", "-o", exe], cwd=ROOT, check=True, input=c, timeout=30)
            actual = subprocess.check_output([exe], timeout=5)
            if actual != expected:
                raise ValueError(f"expected {expected!r}, got {actual!r} for {source}")


def measure(encoders, check=False):
    samples = {name: variants(name) for name in OUTPUTS}
    if check:
        for name, inputs in samples.items():
            for text in set(inputs.values()):
                check_output(text, OUTPUTS[name])
    results = {}
    for label, count in encoders.items():
        rows = {name: {mode: count(text) for mode, text in inputs.items()} for name, inputs in samples.items()}
        totals = {mode: sum(r[mode] for r in rows.values()) for mode in ("original", "self", "for", "both")}
        results[label] = {"tokens": totals, "programs": rows}
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extended", action="store_true", help="also use four pinned external tokenizers")
    parser.add_argument("--check", action="store_true", help="build and run every variant via both compilers")
    parser.add_argument("--json", action="store_true", help="show individual programs")
    args = parser.parse_args()
    results = measure(counters(args.extended), args.check)
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        print(f"{'Eight programs':27} {'Original':>9} {'self':>8} {'for':>8} {'Both':>8} {'Change':>8}")
        for name, row in results.items():
            a, b, c, d = row["tokens"].values()
            print(f"{name:27} {a:9,} {b:8,} {c:8,} {d:8,} {d/a-1:+8.1%}")
