"""Check vector growth and byte offsets in a source-pinned model of the C helpers."""

from hashlib import sha256
import json
from pathlib import Path
import sys

import z3

if __spec__ is None:
    from prove_range import OPTIONS, Proof
else:
    from lab.prove_range import OPTIONS, Proof


ROOT = Path(__file__).resolve().parents[1]
HELPERS = "9e9b0648534d1e0be57d7b45589c3082f6af873df9903b15eb273e822bcb3660"


def source_digest():
    def function(name, signature):
        source = read(name)
        if source.count(signature) != 1:
            raise ValueError(f"review missing or duplicate {signature!r}")
        start = source.index(signature)
        return source[start:source.index(b"\n}", start) + 2]

    def read(name):
        return (ROOT / "bootstrap" / name).read_bytes().replace(b"\r\n", b"\n")

    code = read("vector.h")
    code += function("collections.h", b"static void *slop_grow_array(")
    code += function("runtime.h", b"static inline size_t add(")
    code += function("runtime.h", b"static inline void require(")
    return sha256(code).hexdigest()


def byte_arithmetic():
    # Universal lemmas for any object size and signed pointer limit. Model
    # floor(limit / width) by the division algorithm, with no fixed width.
    p = Proof("QF_NIA")
    width, maximum, slots, remainder, cap, i = z3.Ints("width maximum slots remainder cap i")
    division = z3.And(width > 0, slots >= 0, maximum == slots * width + remainder,
                      remainder >= 0, remainder < width)
    p.prove("allocation fits ptrdiff", z3.And(division, cap >= 0, cap <= slots),
            z3.And(slots <= maximum, cap * width >= 0, cap * width <= maximum))
    p.prove("larger allocations exceed ptrdiff", z3.And(division, cap > slots),
            cap * width > maximum)
    # Applies to both memcpy destinations and typed indexing, including pop.
    p.prove("complete element fits allocation",
            z3.And(width > 0, i >= 0, i < cap, cap * width <= maximum),
            z3.And(i * width >= 0, i * width + width <= cap * width,
                   i * width + width <= maximum))
    return p.goals


def growth(cap, need, slots):
    initial = z3.If(cap == 0, 16, cap)
    changed = z3.If(z3.And(initial < need, initial <= slots / 2), initial * 2, initial)
    return z3.If(changed < need, need, changed)


def valid_index(i, length):
    return i < length


def can_pop(length):
    return length > 0


def last(length):
    return length - 1


def after_drop(length):
    # slop_vec_reset decrements before dispatching the element destructor.
    return length - 1


def check_width(bits):
    p = Proof("QF_LIA")
    maximum = 2**bits - 1
    ptrdiff = maximum // 2
    length, cap, slots, i = z3.Ints("length cap slots i")
    valid = z3.And(0 <= length, length <= cap, cap <= slots, slots <= ptrdiff)
    need = length + 1
    growing = z3.And(valid, need > cap)
    new = growth(cap, need, slots)
    p.prove("checked successor fits usize", valid, z3.And(length < need, need <= maximum))
    p.prove("reuse reaches next free slot", z3.And(valid, need <= cap), length < cap)
    p.prove("growth arithmetic fits usize", growing, z3.And(cap < new, new <= maximum))
    p.prove("successful push preserves length and capacity",
            z3.And(growing, new <= slots), z3.And(length < new, need <= new, new <= ptrdiff))
    p.prove("insufficient space fails the allocation guard",
            z3.And(growing, need > slots), new > slots)
    # A fresh allocation requests at least 16 slots, even for a single push.
    p.prove("growth with room for the minimum fits",
            z3.And(growing, need <= slots, slots >= 16), new <= slots)
    p.prove("read and replacement use a live slot",
            z3.And(valid, 0 <= i, i <= maximum, valid_index(i, length)),
            z3.And(i < length, i < cap))
    p.prove("end and unused capacity rejected",
            z3.And(valid, length <= i, i <= maximum), z3.Not(valid_index(i, length)))
    p.prove("zero length rejects pop",
            z3.And(valid, length == 0), z3.Not(can_pop(length)))
    p.prove("pop reads the last live element",
            z3.And(valid, can_pop(length)),
            z3.And(0 <= last(length), last(length) < cap, last(length) + 1 == length))
    # For a nonempty prefix, reset retires exactly the next live slot.
    # This models the slot arithmetic, not the behavior of the destructor.
    rest = after_drop(length)
    p.prove("reset step stays in bounds and decreases", z3.And(valid, length > 0),
            z3.And(0 <= rest, rest < length, rest < cap))
    p.prove("reset removes exactly the last live index",
            z3.And(valid, length > 0, 0 <= i, i < length),
            z3.Xor(i < rest, i == rest))
    p.prove("cleared or moved owner has no live slot",
            z3.And(valid, 0 <= i, i <= maximum), z3.Not(valid_index(i, 0)))
    return {"usize_max": maximum, "ptrdiff_max": ptrdiff, "goals": p.goals}


def verify():
    if source_digest() != HELPERS:
        raise ValueError("review changed vector helpers and their model")
    return {
        "proved": "Vec storage arithmetic model", "runtime_helpers_sha256": HELPERS,
        "byte_goals": byte_arithmetic(), "checks": {bits: check_width(bits) for bits in (32, 64)},
        "solver": {"z3": z3.get_version_string(), "logics": ["QF_LIA", "QF_NIA"], **OPTIONS},
        "requires": "0 <= len <= cap <= PTRDIFF_MAX / sizeof(T) and a valid element type",
        "assumes": ["the hand translation and Z3", "matching size_t and ptrdiff_t widths",
                    "successful allocations provide aligned storage and preserve existing elements",
                    "failed checks stop execution and each operation uses the correct element type"],
        "unproved": ["ownership, lifetimes, aliasing, allocation success and destructor behavior",
                     "the Slop and C compilers, code generation and machine code"],
    }


if __name__ == "__main__":
    try:
        print(json.dumps(verify(), indent=2))
    except (OSError, ValueError, z3.Z3Exception) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        sys.exit(1)
