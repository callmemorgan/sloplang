"""Compare native Focus proof inputs with exhaustive u8 rotation tables."""

import argparse
import itertools
import json
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from bootstrap.sources import compiler_path
from lab.certificates import Evidence
from lab.contracts import Check, Program, Rejected
from lab.focus_proof import native
from lab.proof_cache import ProofCache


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
        if type(x) is not int or not 0 <= x <= cap or table[x] != actual:
            raise ValueError(f"incorrect witness for {case}: {issue}") from exc
        key = "out" if actual == "postcondition" else "value"
        value = x+add if x < threshold else x-subtract
        if issue.get("outcome", {}).get(key) != value:
            raise ValueError(f"incorrect outcome for {case}: {issue}") from exc
    if expected != actual:
        raise ValueError(f"{case}: expected {expected}, got {actual}")
    return actual


def export(compiler, src, batch, *, no_z3=False):
    src.write_text("".join(
        f"fn p{i}(x:u8)->u8 requires x <= {cap} ensures out == (x+{n})%256 "
        f"= if x < {k} then x+{a} else x-{b}\n"
        for i, (k, a, b, n, cap) in enumerate(batch)))
    data = native([compiler, "--focus", "p0", "--file", src, "--json", "--proof-input"])
    evidence = Evidence(no_z3=True) if no_z3 else None
    program = Program(data, evidence=evidence)
    if evidence is not None:
        # Check independent functions, including broken ones. No batch
        # certificate is ever exported or treated as proof of the unit.
        evidence.begin(program, "native", library=False, focus=True)
    return program


def compare(compiler, *, check_reuse=False, no_z3=False):
    if no_z3 and check_reuse:
        raise ValueError("local proof search cannot use a proof cache")
    compiler = compiler_path(compiler)
    totals = Counter()
    hits = 0
    pending = cases()
    with TemporaryDirectory() as tmp:
        # macOS can put TMPDIR under /var, a link to /private/var.
        # Keep the cache's no-follow rule and name our own folder directly.
        directory = Path(tmp).resolve()
        src = directory / "rotation.slop"
        # Amortize the compiler launch. A rejected function must not hide
        # the next test, so use the single-function checker for each leaf.
        while batch := list(itertools.islice(pending, 125)):
            if check_reuse:
                # First prove the correct implementation of each contract.
                original = [(256-n, n, 256-n, n, cap) for _, _, _, n, cap in batch]
                good = export(compiler, src, original)
                with ProofCache(directory, compiler) as cache:
                    checked = good.verify(cache)
                    cache.publish(checked["functions"])
                    if not cache.stored:
                        raise ValueError("could not seed a private proof cache, check the environment and rebuild slopc")
            program = export(compiler, src, batch, no_z3=no_z3)
            with ProofCache(directory if check_reuse else None, compiler) as cache:
                if cache:
                    cache.prepare(program, checked["solver"])
                for i, (fn, case) in enumerate(zip(program.functions.values(), batch, strict=True)):
                    status = check_one(program, fn, case)
                    totals[status] += 1
                    if cache:
                        # No leaf calls another. Compare each lookup with
                        # its own fresh proof and exhaustive table above.
                        saved = cache.lookup(program, fn, ())
                        if (bool(saved) != (case == original[i]) or
                                saved and (status != "proved" or saved != checked["functions"][i])):
                            raise ValueError(f"incorrect proof reuse for {case}")
                        hits += int(saved is not None)
    if totals.total() != 10_000 or set(totals) != {"proved", "out_of_range", "postcondition"}:
        raise ValueError(f"incomplete rotation test: {totals}")
    if check_reuse:
        totals["reused"] = hits
    return dict(totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-reuse", action="store_true", help="also check every proof cache lookup")
    mode.add_argument("--no-z3", action="store_true", help="check locally generated proofs and counterexamples")
    args = parser.parse_args()
    if args.check_reuse and sys.platform != "darwin" and not (
            sys.platform.startswith("linux") and Path("/proc/self/maps").is_file()):
        print("Skipping the proof cache check on this host.", file=sys.stderr)
        args.check_reuse = False
    print(json.dumps(compare(args.compiler, check_reuse=args.check_reuse, no_z3=args.no_z3), sort_keys=True))
