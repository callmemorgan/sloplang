"""Compare native Focus proof inputs with exhaustive u8 rotation tables."""

import argparse
import itertools
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from lab.contracts import Check, Program, Rejected
from lab.focus_proof import native


def cases():
    # Rotate a byte by adding n modulo 256, with the wrap expressed as
    # subtraction. Perturb the branch boundary and each arithmetic arm.
    for restricted, n in itertools.product((False, True), range(3, 253)):
        pivot = 256 - n
        for dk, da, db in itertools.product((-1, 0, 1, -2, 2), (0, -1), (0, -1)):
            cap = (n * 73 + dk * 41 + db * 19 + da * 127) % 256 if restricted else 255
            yield pivot + dk, n + da, pivot + db, n, cap


def outcome(x, threshold, add, subtract, n):
    value = x + add if x < threshold else x - subtract
    if not 0 <= value <= 255:
        return "out_of_range"
    return "proved" if value == (x + n) % 256 else "postcondition"


def check_one(program, fn, case):
    threshold, add, subtract, n, cap = case
    table = [outcome(x, threshold, add, subtract, n) for x in range(cap + 1)]
    expected = next(status for status in ("out_of_range", "postcondition", "proved") if status in table)
    actual = "proved"
    if any(fn.body.calls()):
        raise ValueError("generated functions must be independent")
    try:
        Check(program, fn).verify()
    except Rejected as exc:
        issue = exc.diagnostic
        actual = issue["code"]
        x = issue.get("inputs", {}).get("x")
        if x is None or not 0 <= x <= cap or table[x] != actual:
            raise ValueError(f"incorrect witness for {case}: {issue}") from exc
    if expected != actual:
        raise ValueError(f"{case}: expected {expected}, got {actual}")
    return actual


def compare(compiler):
    totals = Counter()
    pending = cases()
    with TemporaryDirectory() as tmp:
        src = Path(tmp) / "rotation.slop"
        # Amortize the compiler launch. A rejected function must not hide
        # the next test, so use the single-function checker for each leaf.
        while batch := list(itertools.islice(pending, 125)):
            src.write_text("".join(
                f"fn p{i}(x:u8)->u8 requires x <= {cap} ensures out == (x+{n})%256 "
                f"= if x < {k} then x+{a} else x-{b}\n"
                for i, (k, a, b, n, cap) in enumerate(batch)))
            data = native([compiler, "--focus", "p0", "--file", src, "--json", "--proof-input"])
            program = Program(data)
            for fn, case in zip(program.functions.values(), batch, strict=True):
                totals[check_one(program, fn, case)] += 1
    if totals.total() != 10_000 or set(totals) != {"proved", "out_of_range", "postcondition"}:
        raise ValueError(f"incomplete rotation test: {totals}")
    return dict(totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, default=Path("build/slopc"))
    print(json.dumps(compare(parser.parse_args().compiler), sort_keys=True))
