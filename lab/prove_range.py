"""Check a source-pinned model of sl_skip_range, independent of the Slop build."""

from hashlib import sha256
from pathlib import Path
import sys

import z3

if __package__:
    from .proof_cli import run
else:
    from proof_cli import run


ROOT = Path(__file__).resolve().parents[1]
HELPERS = "33ea11ab353a7d93cb4b1b561d80ce0545acf7da0c8a17b2f35f48262d4c61bb"
OPTIONS = {"rlimit": 200_000, "random_seed": 0}


def check_runtime():
    def body(source, signature):
        if source.count(signature) != 1:
            raise ValueError(f"review missing or duplicate {signature!r}")
        start = source.index(signature)
        return source[start:source.index(b"\n}", start) + 2]

    search = (ROOT / "bootstrap/byte_search.h").read_bytes().replace(b"\r\n", b"\n")
    runtime = (ROOT / "bootstrap/runtime.h").read_bytes().replace(b"\r\n", b"\n")
    # Include the AVX2 guard, slop_load32, slop_search_end, and all of what
    # decides whether the RISC-V loop runs.
    code = (ROOT / "bootstrap/rvv.h").read_bytes().replace(b"\r\n", b"\n")
    code += search[:search.index(b"#ifdef SLOP_RVV")]
    code += body(search, b"SLOP_RVV size_t slop_rvv_skip_range(")
    code += body(search, b"static inline size_t sl_skip_range(")
    code += body(runtime, b"static inline void require(")
    layout, = (line for line in runtime.splitlines() if line.endswith(b"} Bytes;"))
    if sha256(code + layout).hexdigest() != HELPERS:
        raise ValueError("review changed skip_range helpers and their model")


class Proof:
    def __init__(self, logic):
        self.logic = logic
        self.goals = []

    def prove(self, name, path, claim):
        solver = z3.SolverFor(self.logic, ctx=claim.ctx if z3.is_expr(claim) else None)
        solver.set(**OPTIONS)
        solver.add(path)
        status = solver.check()
        if status == z3.unknown:
            raise ValueError(f"{name} reachability unknown: {solver.reason_unknown()}")
        if status != z3.sat:
            raise ValueError(f"{name} requires a reachable path, got {status}")
        solver.add(z3.Not(claim))
        status = solver.check()
        if status != z3.unsat:
            detail = solver.model() if status == z3.sat else solver.reason_unknown()
            raise ValueError(f"{name} {'counterexample' if status == z3.sat else 'unknown'}: {detail}")
        self.goals.append(name)


def scalar(x, low, high):
    # The cast wraps the byte difference. The guard makes high-low fit a byte.
    return z3.ULE(x - low, high - low)


def cmp_byte(equal):
    return z3.If(equal, z3.BitVecVal(255, 8, equal.ctx), z3.BitVecVal(0, 8, equal.ctx))


def lane(x, low, high):
    # set1 broadcasts low and width. sub_epi8 wraps, subs_epu8 clamps at zero.
    delta, width = x - low, high - low
    rest = z3.If(z3.ULT(delta, width), 0, delta - width)
    return cmp_byte(rest == 0)


def vector_miss(x, low, high):
    # RISC-V: vsub wraps and vmsgtu compares without a sign. A miss sets its bit.
    return z3.UGT(x - low, high - low)


def miss_mask(flags):
    # movemask places the high bit of lane zero in the least significant bit.
    return ~z3.Concat(*(z3.Extract(7, 7, cmp_byte(f)) for f in reversed(flags)))


def ctz(mask):
    count = z3.BitVecVal(32, 6, mask.ctx)
    for j in reversed(range(32)):
        count = z3.If(z3.Extract(j, j, mask) == 1, j, count)
    return count


def check_bytes():
    p = Proof("QF_BV")
    # Keep the fixed solver budget independent of term IDs allocated by
    # previous compiler proofs and mutation tests in the same process.
    ctx = z3.Context()
    x, low, high = z3.BitVecs("x low high", 8, ctx)
    ordered = z3.ULE(low, high)
    inside = z3.And(z3.ULE(low, x), z3.ULE(x, high))
    p.prove("reversed range consumes nothing", z3.Not(ordered), z3.Not(inside))
    # Prove the unsigned subtraction identity once. Compare the SIMD lane
    # to that proved predicate so the bit-vector solver need not rediscover
    # the same identity while reasoning about saturation.
    predicate = scalar(x, low, high)
    p.prove("unsigned scalar predicate", ordered, predicate == inside)
    p.prove("AVX2 lane comparison", ordered, lane(x, low, high) == cmp_byte(predicate))
    p.prove("RISC-V lane comparison", ordered, vector_miss(x, low, high) == z3.Not(predicate))

    # The lane result above holds independently for every byte. Allow all
    # possible vectors of membership flags, including an all-inside block.
    flags = [z3.Bool(f"inside_{j}", ctx) for j in range(32)]
    mask = miss_mask(flags)
    p.prove("empty miss mask", True, (mask == 0) == z3.And(*flags))
    offset = ctz(mask)
    first = [z3.ULT(offset, 32)]
    for j, keep in enumerate(flags):
        first.extend([z3.Implies(z3.ULT(j, offset), keep), z3.Implies(offset == j, z3.Not(keep))])
    p.prove("nonzero mask selects first miss", mask != 0, z3.And(*first))
    return p.goals


def can_load(remaining):
    return remaining >= 32


def granted(length, remaining):
    # vsetvl never returns zero or more than it was asked for. How many bytes
    # the processor grants depends on its registers, so allow any other answer.
    return z3.And(1 <= length, length <= remaining)


def check_indices(bits):
    p = Proof("QF_UFLIA")
    maximum = 2**bits - 1
    start, n, i, k, offset = z3.Ints("start length i k offset")
    inside = z3.Function("inside", z3.IntSort(), z3.BoolSort())

    # k is arbitrary, so the invariant covers every position already skipped.
    def prefix(a, b):
        return z3.Implies(z3.And(a <= k, k < b), inside(k))

    def invariant(pos):
        return z3.And(0 <= start, start <= pos, pos <= n, n <= maximum, prefix(start, pos))

    def result(pos):
        return z3.And(invariant(pos), z3.Or(pos == n, z3.Not(inside(pos))))

    def advance(step):
        return z3.And(invariant(i + step), 0 <= n - (i + step), n - (i + step) < n - i)

    p.prove("initial prefix", z3.And(0 <= start, start <= n, n <= maximum), invariant(start))
    here = invariant(i)
    p.prove("end offset", z3.And(here, i >= n), z3.And(i == n, result(n)))
    p.prove("remaining length", here, z3.And(0 <= n - i, n - i <= maximum))
    read = z3.And(here, i < n)
    p.prove("scalar load", read, z3.And(0 <= i, i + 1 <= n, i + 1 <= maximum))
    p.prove("scalar progress", z3.And(read, inside(i)), advance(1))
    p.prove("scalar miss or reversed range", z3.And(read, z3.Not(inside(i))), result(i))
    block = z3.And(here, can_load(n - i))
    p.prove("32-byte load", block, z3.And(i + 31 < n, i + 32 <= maximum))
    p.prove("full block progress", z3.And(block, prefix(i, i + 32)), advance(32))
    # For a nonzero mask the bit-vector lemma supplies the offset range,
    # membership of the preceding lanes and the miss at the selected lane.
    stop = i + offset
    hit = z3.And(block, 0 <= offset, offset < 32, prefix(i, stop), z3.Not(inside(stop)))
    p.prove("first miss offset", hit, z3.And(stop < n, result(stop)))

    # A RISC-V pass covers as many bytes as the processor grants, and no scalar
    # loop follows. vfirst returns the lowest set bit, or -1 without one.
    length, lane_index = z3.Ints("granted lane")
    block = z3.And(here, i < n, granted(length, n - i))
    p.prove("vector load", z3.And(block, 0 <= lane_index, lane_index < length),
            z3.And(0 <= i + lane_index, i + lane_index < n, i + length <= maximum))
    p.prove("vector progress", z3.And(block, prefix(i, i + length)), advance(length))
    p.prove("vector first miss", z3.And(block, 0 <= offset, offset < length, prefix(i, stop), z3.Not(inside(stop))),
            z3.And(stop < n, result(stop)))
    p.prove("vector end", z3.And(here, z3.Not(i < n)), result(i))
    # A program can ask Linux whether to take the vector loop or the scalar one.
    # Each stops at a result. There is only one, so the answer makes no difference.
    other = z3.Int("other")

    def stops(pos, before):
        skipped = z3.Implies(z3.And(start <= before, before < pos), inside(before))
        return z3.And(start <= pos, pos <= n, skipped, z3.Or(pos == n, z3.Not(inside(pos))))

    p.prove("both loops stop at the same place", z3.And(stops(i, other), stops(other, i)), i == other)
    return {"usize_max": maximum, "goals": p.goals}


def verify():
    check_runtime()
    return {
        "proved": "sl_skip_range model", "runtime_helpers_sha256": HELPERS,
        "byte_goals": check_bytes(), "checks": {bits: check_indices(bits) for bits in (32, 64)},
        "solver": {"z3": z3.get_version_string(), "logics": ["QF_BV", "QF_UFLIA"], **OPTIONS},
        "requires": "valid immutable Bytes and 0 <= start <= len <= SIZE_MAX",
        "ensures": "safe loads and progress to the first byte outside [low,high] or len",
        "assumes": ["the hand translation and Z3", "8-bit bytes, bit-preserving char casts, 32-bit unsigned",
                    "memcpy preserves 32 bytes in lane order and intrinsics have the modeled semantics",
                    "for a nonzero request, RISC-V vsetvl grants from 1 byte up to the request",
                    "Linux reports vectors only where a process can use them"],
        "unproved": ["callers, preprocessing, C compiler and emitted machine code"],
    }


if __name__ == "__main__":
    sys.exit(run(verify))
