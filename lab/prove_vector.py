"""Check vector growth and byte offsets in a source-pinned model of the C helpers."""

from hashlib import sha256
import json
from pathlib import Path
import sys

if __package__:
    from .runtime_proof import model
else:
    from runtime_proof import model


ROOT = Path(__file__).resolve().parents[1]
HELPERS = "b9e21925dc9377d2f8ee3a46d98478d820a0fae53dbeaff152408932187e584b"


def source_digest():
    def function(name, signature):
        source = read(name)
        if source.count(signature) != 1:
            raise ValueError(f"review missing or duplicate {signature!r}")
        start = source.index(signature)
        return source[start:source.index(b"\n}", start) + 2]

    def read(name):
        return (ROOT / "bootstrap" / name).read_bytes().replace(b"\r\n", b"\n")

    code = read("vector.h") + read("byte_vec.h")
    code += function("collections.h", b"typedef struct SlByteBlock {")
    code += function("collections.h", b"static inline uint8_t *slop_alloc_bytes_in(")
    code += function("collections.h", b"static inline Bytes slop_copy_bytes_in(")
    code += function("collections.h", b"static inline Bytes slop_copy_bytes(")
    code += function("collections.h", b"static void *slop_grow_array(")
    code += function("runtime.h", b"static inline size_t add(")
    code += function("runtime.h", b"static inline void require(")
    return sha256(code).hexdigest()


def byte_arithmetic(evidence=None):
    # Universal lemmas for any object size and signed pointer limit. Model
    # floor(limit / width) by the division algorithm, with no fixed width.
    ops, p = model("vector", "QF_NIA", evidence)
    width, maximum, slots, remainder, cap, i = ops.Ints("width maximum slots remainder cap i")
    division = ops.And(width > 0, slots >= 0, maximum == slots * width + remainder,
                       remainder >= 0, remainder < width)
    p.prove("allocation fits ptrdiff", ops.And(division, cap >= 0, cap <= slots),
            ops.And(slots <= maximum, cap * width >= 0, cap * width <= maximum))
    p.prove("larger allocations exceed ptrdiff", ops.And(division, cap > slots),
            cap * width > maximum)
    # Applies to both memcpy destinations and typed indexing, including pop.
    p.prove("complete element fits allocation",
            ops.And(width > 0, i >= 0, i < cap, cap * width <= maximum),
            ops.And(i * width >= 0, i * width + width <= cap * width,
                    i * width + width <= maximum))
    lo, hi = ops.Ints("lo hi")
    span = ops.And(width > 0, 0 <= lo, lo < hi, hi <= cap, cap * width <= maximum)
    offset = lo * width
    size = (hi - lo) * width
    p.prove("nonempty slice offset and byte span fit the allocation", span,
            ops.And(0 <= offset, 0 < size, offset + size == hi * width,
                    offset + size <= cap * width, offset + size <= maximum))
    return p.goals


def range_arithmetic(evidence=None):
    """A writable range can be empty, so its pointer may sit right after the last element."""
    ops, p = model("vector", "QF_NIA", evidence)
    width, maximum, cap, length, lo, hi, i = ops.Ints("width maximum cap length lo hi i")
    span = ops.And(width > 0, 0 <= lo, valid_slice(ops, lo, hi, length), length <= cap, cap * width <= maximum)
    # Name each product on the way, so that the check without a solver can compare them one by one.
    p.prove("writable range stays inside the allocation", span,
            ops.And(0 <= lo * width, lo * width <= hi * width, hi * width <= length * width,
                    length * width <= cap * width, hi * width <= maximum))
    at = lo + i
    p.prove("replacement through a writable range stays inside it",
            ops.And(width > 0, 0 <= lo, 0 <= i, valid_index(i, slice_length(lo, hi)), hi * width <= maximum),
            ops.And(lo * width <= at * width, at * width + width <= hi * width, at * width + width <= maximum))
    return p.goals


def growth(ops, cap, need, slots):
    initial = ops.If(cap == 0, 16, cap)
    changed = ops.If(ops.And(initial < need, initial <= slots / 2), initial * 2, initial)
    return ops.If(changed < need, need, changed)


def valid_index(i, length):
    return i < length


def valid_slice(ops, lo, hi, length):
    return ops.And(lo <= hi, hi <= length)


def slice_length(lo, hi):
    return hi - lo


def can_pop(length):
    return length > 0


def last(length):
    return length - 1


def after_drop(length):
    # slop_vec_reset decrements before dispatching the element destructor.
    return length - 1


def check_width(bits, evidence=None):
    ops, p = model("vector", "QF_LIA", evidence)
    maximum = 2**bits - 1
    ptrdiff = maximum // 2
    length, cap, slots, i = ops.Ints("length cap slots i")
    valid = ops.And(0 <= length, length <= cap, cap <= slots, slots <= ptrdiff)
    need = length + 1
    growing = ops.And(valid, need > cap)
    new = growth(ops, cap, need, slots)
    p.prove("checked successor fits usize", valid, ops.And(length < need, need <= maximum))
    p.prove("reuse reaches next free slot", ops.And(valid, need <= cap), length < cap)
    p.prove("growth arithmetic fits usize", growing, ops.And(cap < new, new <= maximum))
    p.prove("successful push preserves length and capacity",
            ops.And(growing, new <= slots), ops.And(length < new, need <= new, new <= ptrdiff))
    p.prove("insufficient space fails the allocation guard",
            ops.And(growing, need > slots), new > slots)
    # A fresh allocation requests at least 16 slots, even for a single push.
    p.prove("growth with room for the minimum fits",
            ops.And(growing, need <= slots, slots >= 16), new <= slots)
    p.prove("read and replacement use a live slot",
            ops.And(valid, 0 <= i, i <= maximum, valid_index(i, length)),
            ops.And(i < length, i < cap))
    p.prove("end and unused capacity rejected",
            ops.And(valid, length <= i, i <= maximum), ops.Not(valid_index(i, length)))
    p.prove("zero length rejects pop",
            ops.And(valid, length == 0), ops.Not(can_pop(length)))
    p.prove("pop reads the last live element",
            ops.And(valid, can_pop(length)),
            ops.And(0 <= last(length), last(length) < cap, last(length) + 1 == length))
    lo, hi, j, k = ops.Ints("lo hi j k")
    bounds = ops.And(valid, 0 <= lo, lo <= maximum, 0 <= hi, hi <= maximum)
    accepted = valid_slice(ops, lo, hi, length)
    count = slice_length(lo, hi)
    p.prove("slice rejects a reversed or past-end range",
            ops.And(bounds, ops.Or(lo > hi, hi > length)), ops.Not(accepted))
    p.prove("slice admits the full range and every subrange",
            ops.And(bounds, lo <= hi, hi <= length),
            ops.And(accepted, 0 <= count, count <= length, lo + count == hi))
    p.prove("empty slice has no valid index",
            ops.And(bounds, accepted, lo == hi, i >= 0), ops.Not(valid_index(i, count)))
    p.prove("slice index selects a live original slot",
            ops.And(bounds, accepted, 0 <= i, valid_index(i, count)),
            ops.And(lo <= lo+i, lo+i < hi, lo+i < length, lo+i < cap))
    p.prove("nested slice lies in the original interval",
            ops.And(bounds, accepted, 0 <= j, 0 <= k, valid_slice(ops, j, k, count)),
            ops.And(lo <= lo+j, lo+j <= lo+k, lo+k <= hi, lo+k <= maximum,
                    valid_slice(ops, lo+j, lo+k, length), slice_length(lo+j, lo+k) == k-j))
    # For a nonempty prefix, reset retires exactly the next live slot.
    # This models the slot arithmetic, not the behavior of the destructor.
    rest = after_drop(length)
    p.prove("reset step stays in bounds and decreases", ops.And(valid, length > 0),
            ops.And(0 <= rest, rest < length, rest < cap))
    p.prove("reset removes exactly the last live index",
            ops.And(valid, length > 0, 0 <= i, i < length),
            (i < rest) != (i == rest))
    p.prove("cleared or moved owner has no live slot",
            ops.And(valid, 0 <= i, i <= maximum), ops.Not(valid_index(i, 0)))
    extra, header = ops.Ints("extra header")
    requested = length + extra
    extending = ops.And(valid, slots == ptrdiff, 0 <= extra, requested <= ptrdiff)
    reserved = ops.If(requested <= cap, cap, growth(ops, cap, requested, slots))
    p.prove("byte extension has room for the complete suffix", extending,
            ops.And(length <= requested, requested <= reserved, reserved <= ptrdiff))
    p.prove("a byte extension writes after the old prefix", ops.And(extending, 0 <= i, i < extra),
            ops.And(length <= length+i, length+i < reserved, length+i < requested))
    header_bound = 3 * (bits // 8)
    snapshot = ops.And(0 <= header, header <= header_bound, 0 <= length, length <= ptrdiff - header_bound)
    block = ops.If(length > 4096, length, 16384)
    p.prove("a snapshot fits its arena block and header", snapshot,
            ops.And(length <= block, block + header <= ptrdiff))
    return {"usize_max": maximum, "ptrdiff_max": ptrdiff, "goals": p.goals}


def verify():
    import z3
    if __package__:
        from .prove_range import OPTIONS
    else:
        from prove_range import OPTIONS

    if source_digest() != HELPERS:
        raise ValueError("review changed vector helpers and their model")
    return {
        "proved": "Vec storage arithmetic model", "runtime_helpers_sha256": HELPERS,
        "byte_goals": byte_arithmetic(), "range_goals": range_arithmetic(), "checks": {bits: check_width(bits) for bits in (32, 64)},
        "solver": {"z3": z3.get_version_string(), "logics": ["QF_LIA", "QF_NIA"], **OPTIONS},
        "requires": "0 <= len <= cap <= PTRDIFF_MAX / sizeof(T) and a valid element type",
        "assumes": ["the hand translation and Z3", "matching size_t and ptrdiff_t widths",
                    "successful allocations provide aligned storage and preserve existing elements",
                    "failed checks stop execution and each operation uses the correct element type"],
        "unproved": ["ownership, lifetimes, aliasing, allocation success and destructor behavior",
                     "the Slop and C compilers, code generation and machine code"],
    }


if __name__ == "__main__":
    import z3
    try:
        print(json.dumps(verify(), indent=2))
    except (OSError, ValueError, z3.Z3Exception) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        sys.exit(1)
