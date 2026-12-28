"""Check vector growth and byte offsets in a source-pinned model of the C helpers."""

from hashlib import sha256
from pathlib import Path
import sys

if __package__:
    from .proof_cli import run
    from .runtime_proof import model
else:
    from proof_cli import run
    from runtime_proof import model


ROOT = Path(__file__).resolve().parents[1]
HELPERS = "e237b6a694855692118664418a146eddd1c8534505f7fea941591611163c56b4"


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
    # Each grower gives the allocator a local capacity and copies it back
    # on success. Include the callers that choose the size and element width.
    for name in ("slop_grow_buffer", "sl_buf_push", "sl_buf_append", "slop_grow_words",
                 "sl_word_push", "sl_text_set"):
        code += function("collections.h", b"static inline void " + name.encode() + b"(")
    code += function("copies.h", b"static inline bool slop_run_copies(")
    for signature in (b"static inline void *slop_zero_array(", b"static inline Words sl_words(",
                      b"static inline Strings sl_strings(", b"static inline Buffer slop_buffer_in(",
                      b"static inline WordMap slop_word_map_in("):
        code += function("collections.h", signature)
    for signature in (b"static inline Buffer sl_buffer(", b"static inline WordMap sl_word_map("):
        line, = (line for line in read("collections.h").splitlines() if line.startswith(signature))
        code += line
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


def replace_cell(ops, i, at, before, value):
    return ops.If(i == at, value, before)


def copy_index(i, length, first):
    return first + (i - length)


def take(ops, allocated, owner):
    """Outstanding allocations on the source and destination after one field moves."""
    transferred = ops.If(owner, allocated, 0)
    return allocated - transferred, transferred


def transfers(bits, evidence=None):
    """Follow one arbitrary element and one allocation across a change in ownership.

    An allocation is counted once even if a handle to it is copied many
    times. The arena retains its own allocation when an enclosing record
    moves. The allocator and the C primitives themselves remain trusted.
    """
    ops, p = model("vector", "QF_LIA", evidence)
    limit = 2**(bits - 1) - 1
    n, cap, i, at, old, value = ops.Ints("length capacity index at old value")
    live = ops.And(0 <= i, i < n, n <= cap, cap <= limit)
    grown = growth(ops, cap, n+1, ops.IntVal(limit))
    p.prove("growth and append preserve the live prefix", ops.And(live, n == cap, n < limit),
            ops.And(i < grown, grown <= limit, replace_cell(ops, i, n, old, value) == old))
    p.prove("replacement changes only the selected field slot", ops.And(live, 0 <= at, at < n),
            ops.And(ops.Implies(at == i, replace_cell(ops, i, at, old, value) == value),
                    ops.Implies(at != i, replace_cell(ops, i, at, old, value) == old)))
    first, end = ops.Ints("first end")
    extent = n + (end - first)
    source = copy_index(i, n, first)
    p.prove("extension copies the matching source byte",
            ops.And(0 <= n, 0 <= first, end <= limit, n <= i, i < extent, extent <= limit),
            ops.And(first <= source, source < end, source - first == i - n))
    p.prove("extension cannot overwrite a prefix byte", ops.And(live, 0 <= first, first <= end, extent <= limit),
            ops.And(i < extent, copy_index(i, n, first) < first))
    # Reverse cleanup visits each live slot once. Earlier pops have already
    # transferred the tail, even though the old bytes may still be present.
    retired = ops.Int("retired")
    drop = after_drop(n - retired)
    p.prove("cleanup visits exactly the remaining suffix in reverse",
            ops.And(live, 0 <= retired, retired < n),
            ops.And(0 <= drop, drop < n, (i == drop) == (retired == n-1-i)))
    remaining = last(n) - retired
    p.prove("a popped slot is outside subsequent cleanup",
            ops.And(1 < n, n <= limit, 0 <= retired, retired < n-1),
            ops.And(last(n) == n-1, 0 <= after_drop(remaining), after_drop(remaining) < last(n)))
    allocated, owns = ops.Ints("allocated owns")
    source, dest = take(ops, allocated, owns == 1)
    p.prove("owner move transfers the only release", ops.And(0 <= allocated, allocated <= 1, owns == 1),
            ops.And(source == 0, dest == allocated, source + dest == allocated))
    p.prove("a shared handle leaves the release with its arena", ops.And(allocated == 1, owns == 0),
            ops.And(source == 1, dest == 0))
    return p.goals


def bulk_growth(bits):
    """Reservations for copies and indexed strings are outside Vec certificates."""
    ops, p = model("vector", "QF_LIA", None)
    maximum = 2**bits - 1
    length, cap, slots, extra = ops.Ints("length cap slots extra")
    requested = length + extra
    valid = ops.And(0 <= length, length <= cap, cap <= slots, slots <= maximum // 2,
                    0 <= extra, extra <= maximum - length)
    grown = growth(ops, cap, requested, slots)
    p.prove("a successful bulk growth covers the requested slots",
            ops.And(valid, cap < requested, grown <= slots),
            ops.And(cap < grown, requested <= grown, grown <= maximum // 2))
    p.prove("a reservation can reuse exactly the remaining space", valid,
            (extra <= cap - length) == (requested <= cap))
    return p.goals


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
        "byte_goals": byte_arithmetic(), "range_goals": range_arithmetic(),
        "bulk_goals": {bits: bulk_growth(bits) for bits in (32, 64)},
        "transfer_goals": {bits: transfers(bits) for bits in (32, 64)},
        "checks": {bits: check_width(bits) for bits in (32, 64)},
        "solver": {"z3": z3.get_version_string(), "logics": ["QF_LIA", "QF_NIA"], **OPTIONS},
        "requires": "0 <= len <= cap <= PTRDIFF_MAX / sizeof(T) and a valid element type",
        "assumes": ["the hand translation and Z3", "matching size_t and ptrdiff_t widths",
                    "successful allocations provide aligned storage and preserve existing elements",
                    "failed checks stop execution and each operation uses the correct element type"],
        "unproved": ["ownership, lifetimes, aliasing, allocation success and destructor behavior",
                     "the Slop and C compilers, code generation and machine code"],
    }


if __name__ == "__main__":
    sys.exit(run(verify))
