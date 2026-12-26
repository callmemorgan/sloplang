"""Check the arithmetic behind the native compiler's while-loop shortcuts."""

from hashlib import sha256
import json
from pathlib import Path
import sys

import z3

from lab.prove_range import OPTIONS, Proof


ROOT = Path(__file__).resolve().parents[1]
REVIEWED = "04aae05fc52edbe4e05d7c9b58f6e8ce05920da19da56d18f8ec04714726e969"


def sources():
    def read(path):
        return (ROOT / path).read_bytes().replace(b"\r\n", b"\n")

    runtime = read("bootstrap/runtime.h")
    start = runtime.index(b"// A bounded step proves")
    end = runtime.index(b"// A module can export several", start)
    return [read("compiler/host_progress.slop"), read("compiler/flow.slop"), runtime[start:end]]


def midpoint(lo, hi):
    return lo + (hi - lo) / 2


def check():
    p = Proof("QF_LIA")
    i, end, step, limit, top = z3.Ints("i end step limit top")
    # On Wasm a plain counter can be compared before a test that cannot
    # write it. A failed comparison must still give the test a chance to exit.
    again = z3.Bool("again")
    path = z3.And(0 <= i, i <= top, 0 <= step, step <= top)
    p.prove("a counter can exit without a decrease", path,
            z3.If(step < i, True, z3.Not(again)) == z3.Implies(again, step < i))
    for slack in (0, 1):
        # Entry has already evaluated end+slack and the original subtraction.
        bound = end + slack
        path = z3.And(0 <= i, i < end, bound <= top, 1 <= step, step <= 1 + slack)
        p.prove(f"bounded step with slack {slack}", path,
                z3.And(i + step <= top, 0 <= bound - (i + step), bound - (i + step) < bound - i))

    # Calls that return normally may leave the cursor unchanged. At least
    # one step must be strict on every path reaching the next iteration.
    a, b, c = z3.Ints("a b c")
    p.prove("compose increases across helpers", z3.And(0 <= i, i <= a, a < b, b <= c, c <= top),
            z3.And(i < c, c <= top))
    path = z3.And(0 <= i, i <= limit, limit <= top, i < c, c <= top)
    p.prove("checked subtraction still catches every overshoot", path,
            (c <= limit) == z3.And(0 <= limit - c, limit - c < limit - i))

    lo, hi = z3.Ints("lo hi")
    mid = midpoint(lo, hi)
    path = z3.And(0 <= lo, lo < hi, hi <= top)
    p.prove("midpoint and successor fit", path, z3.And(lo <= mid, mid < hi, mid + 1 <= top))
    for name, after in (("lower", hi - (mid + 1)), ("upper", mid - lo)):
        p.prove(name + " endpoint moves inward", path, z3.And(0 <= after, after < hi - lo))
    return p.goals


def verify():
    digest = sha256(b"\0".join(sources())).hexdigest()
    if digest != REVIEWED:
        raise ValueError(f"review changed progress rules and their model ({digest})")
    return {
        "proved": "arithmetic of bounded increments, increasing cursors and bisection",
        "source_sha256": digest, "checks": check(),
        "solver": {"z3": z3.get_version_string(), "logic": "QF_LIA", **OPTIONS},
        "assumes": ["the compiler recognizes the reviewed forms and checks every write and exit",
                    "a fixed limit stays constant, arithmetic traps on overflow and loans are disjoint"],
        "unproved": ["the recognizer, control flow, compiler, C implementation and machine code"],
    }


if __name__ == "__main__":
    try:
        print(json.dumps(verify(), indent=2))
    except (OSError, ValueError, z3.Z3Exception) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        sys.exit(1)
