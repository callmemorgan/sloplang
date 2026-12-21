"""Prove both checked even sums by induction over the emitted slice loops.

At entry to iteration i the accumulator equals the mathematical prefix
sum P(i). P(0) = 0, and P(i+1) adds the current element iff it is even.
At every reachable loop head, all prefixes through i fit in u32. The
step reasons about an arbitrary element without unrolling the loop.
"""

import argparse
from dataclasses import asdict
import json
import subprocess
import sys

import z3

from lab import prove_integers, prove_vector, stream_flow
from lab.prove_range import OPTIONS, Proof


MAX = 2**32 - 1


def check_fold(loop, bits):
    p = Proof("QF_LIA")
    ptrdiff, word = 2**(bits-1)-1, 2**bits-1
    offset, length, owner = z3.Ints("offset length owner")
    i, total, prefix = z3.Ints("i total prefix")
    x, half, bit = z3.Ints("x half bit")
    earlier, rest = z3.Ints("earlier rest")
    # offset is relative to the backing allocation, i is relative to the
    # supplied view. An empty view need not have a non-null data pointer.
    valid = z3.And(0 <= offset, 0 <= length, offset + length <= owner, 4*owner <= ptrdiff)

    def invariant(pos, acc, exact):
        return z3.And(valid, 0 <= pos, pos <= length, 0 <= exact, exact <= MAX,
                      exact <= pos*(MAX-1), exact % 2 == 0, acc == exact)

    p.prove("start at the empty prefix with zero", valid,
            z3.And(loop.start == 0, invariant(loop.start, loop.seed, 0)))
    head = invariant(i, total, prefix)
    guard = i <= length if loop.inclusive else i < length
    active = z3.And(head, guard)
    p.prove("read one live element within the borrowed interval", active,
            z3.And(prove_vector.valid_index(i, length), offset <= offset+i, offset+i < owner,
                   (offset+i+1)*4 <= ptrdiff))
    p.prove("increment fits and the remaining length decreases", active,
            z3.And(i+1 <= word, 0 <= length-(i+1), length-(i+1) < length-i))

    # A spec-level decomposition into pairs plus at most one leftover
    # distinguishes even and odd without reusing the emitted remainder.
    p.prove("every u32 has a parity witness", z3.And(0 <= x, x <= MAX),
            z3.And(x == 2*(x/2) + x%2, 0 <= x%2, x%2 <= 1))
    element = z3.And(active, 0 <= x, x <= MAX, x == 2*half + bit, 0 <= bit, bit <= 1)
    kept = x % 2 == loop.parity
    p.prove("the callback selects exactly even elements", element, kept == (bit == 0))
    exact = prefix + z3.If(bit == 0, x, 0)
    # Monotonicity propagates the bound on every earlier prefix, and
    # ensures a suffix can never bring an overflowing prefix back in range.
    p.prove("the exact prefix cannot decrease", element, exact >= prefix)
    p.prove("skip preserves the exact sum", z3.And(element, z3.Not(kept)),
            invariant(i+1, total, exact))

    selected = z3.And(element, kept)
    amount = {"v_x": x, "v_total": total, "0": 0}[loop.amount]
    # Guards and successful values from the pinned unsigned helper macros.
    if loop.operation == "add":
        success, result = total <= MAX - amount, total + amount
    elif loop.operation == "sub":
        success, result = total >= amount, total - amount
    else:
        raise ValueError("unreviewed step operation")
    p.prove("step succeeds exactly when the next prefix fits", selected,
            success == (exact <= MAX))
    p.prove("success stores the exact representable prefix", z3.And(selected, success),
            z3.And(0 <= result, result <= MAX, invariant(i+1, result if loop.updated else total, exact)))
    failed = z3.And(selected, z3.Not(success))
    p.prove("first failure crosses the limit and no earlier prefix did",
            z3.And(failed, 0 <= earlier, earlier <= prefix),
            z3.And(earlier <= MAX, prefix <= MAX, exact > MAX, i < length))
    p.prove("no remaining suffix can restore a representable sum",
            z3.And(failed, 0 <= rest, rest <= (length-i-1)*(MAX-1)), exact+rest > MAX)
    if loop.name == "try_fold_at":
        row = {"v_i": i, "0": 0}[loop.row]
        p.prove("error row is the first failing index relative to the supplied slice", failed,
                z3.And(row == i, 0 <= row, row < length, offset+row < owner))
    p.prove("normal exit returns the full exact sum", z3.And(head, z3.Not(guard)),
            z3.And(i == length, total == prefix, 0 <= total, total <= MAX))
    return p.goals


def verify(compiler=None):
    sources = stream_flow.source_digests()
    integers = prove_integers.verify()
    vectors = prove_vector.verify()
    targets = {}
    for target, widths in (("native", (32, 64)), ("wasm32-wasi", (32,))):
        targets[target] = {}
        for name in stream_flow.PROGRAMS:
            bodies, digest = stream_flow.extract(compiler, target, name)
            loop = stream_flow.read(name, bodies)
            targets[target][name] = {"generated_c_sha256": digest, "fold": asdict(loop),
                                     "checks": {bits: check_fold(loop, bits) for bits in widths}}
    if stream_flow.source_digests() != sources:
        raise ValueError("stream sources changed during verification")
    return {
        "proved": "checked even prefix sums and first overflow for the two sum_even loops",
        "targets": targets, "source_sha256": sources,
        "integer_helpers_sha256": integers["runtime_helpers_sha256"],
        "vector_helpers_sha256": vectors["runtime_helpers_sha256"],
        "solver": {"z3": z3.get_version_string(), "logic": "QF_LIA for the folds", **OPTIONS},
        "requires": ["valid, immutable borrowed u32 storage with four bytes per element",
                     "matching widths for size_t and ptrdiff_t and backing bytes at most PTRDIFF_MAX"],
        "assumes": ["the reader, hand translation, runtime helper models and Z3",
                    "C11 arithmetic, macro expansion, Result tags and payloads, and stack guards that return normally"],
        "unproved": ["arbitrary filters or folds, the Slop and C compilers, machine code and process termination"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler")
    try:
        print(json.dumps(verify(parser.parse_args().compiler), indent=2))
    except (OSError, ValueError, subprocess.SubprocessError, z3.Z3Exception) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        sys.exit(1)
