"""Say what the loop of a built-in search or test has established so far.

A library's module can't call memchr or memcmp, because nothing would prove
what they do. It uses the plain loops in bootstrap/wasm_search.h instead. Those
have no invariants in the source, so state here what each one has passed over.
Like every other guess, none of this is trusted. The checker proves each claim
about the linked instructions before it uses it.
"""

from . import byte_logic


COMPARISONS = ("==", "starts_with", "ascii_eq")
NAMES = byte_logic.SEARCHES | byte_logic.PREDICATES


def inner(name, view, terms, unknown):
    """The test that a search repeats at each offset, if that needs a loop of its own."""
    if name in ("find_any", "skip_any"):
        return "contains", terms[-1], unknown("byte", "u8")
    if name == "find_bytes":
        return "starts_with", view, unknown("offset", "usize"), terms[-1]
    return None


def split(name, terms, zero):
    """Separate the offset where a search begins and the one where a comparison reads from the other arguments."""
    if name in byte_logic.SEARCHES:
        return terms[0], zero, terms[1:]
    if name == "starts_with":
        return zero, terms[0], terms[1:]
    return zero, zero, terms


def goes_on(ops, name, i, view, at, *terms):
    """Whether the loop passes over this offset."""
    if name in COMPARISONS:
        left, right = view.data[view.start+at+i], terms[0].data[terms[0].start+i]
        if name == "ascii_eq":
            left, right = byte_logic.fold(ops, left), byte_logic.fold(ops, right)
        return left == right
    search = {"contains": "find_byte", "is_ascii": "find_non_ascii"}.get(name, name)
    return ops.Not(byte_logic.stops(ops, search, view, i, terms))


def passed(ops, name, first, here, *values):
    """Every offset between the first one and this one."""
    low, high = (here, first) if name == "rfind_byte" else (first, here)
    i = ops.Int("scan_offset")
    return ops.ForAll(i, ops.Implies(ops.And(low <= i, i < high), goes_on(ops, name, i, *values)))
