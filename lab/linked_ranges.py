"""Check evidence about linked instructions using word inputs and one memory."""

from . import integer_kernel as kernel, local_ranges, range_kernel


def needed(nodes):
    """Does a question ask about ranges, computed arrays or counts, not just about integers and single reads?"""
    return any(op in ("forall", "select", "prefix") for op, *_ in nodes)


def find(nodes, budget, *, values=None, hints=(), focused=False):
    """Return an assignment to try, or check a refutation before returning None."""
    proof, candidate = local_ranges.search(nodes, budget, values=values, hints=hints, focused=focused)
    if proof is None:
        if values is not None or candidate is None:
            raise kernel.Unsupported("missing evidence for a range proof")
        return candidate
    if values is not None and proof.get("values") != values:
        raise kernel.Invalid("wrong inputs in a linked range proof")
    range_kernel.check(nodes, proof, budget, witness=values is not None)
    return None


def answer(nodes, budget, *, focused=False):
    """Return None for an impossibility or a checked assignment for existence."""
    if any(sort == "Bool" for sort, _ in range_kernel.inputs(nodes)):
        raise kernel.Unsupported("linked ranges need integer word parts and arrays of bytes")
    result = find(nodes, budget, focused=focused)
    if result is None:
        return None
    args, indices = result
    # Holding the inputs fixed, refute the negation of the *original*
    # quantified question. Indices only guide the search for a proof.
    find(nodes, budget, values=args, hints=indices)
    return args
