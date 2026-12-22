"""Reduce finitely many reads of immutable integer arrays to scalar facts.

Only the checked program supplies reads, indices and array identities. A
certificate may suggest cell values or a refutation, never alias rules.
"""

from .integer_kernel import MAX_NODES, Unsupported


def address(nodes, index):
    """Separate a literal displacement in mathematical integer arithmetic."""
    op, *args = nodes[index]
    if op == "int":
        return None, args[0]
    if op in ("+", "-"):
        left, right = args
        if nodes[right][0] == "int":
            delta = nodes[right][1]
            return left, delta if op == "+" else -delta
        if op == "+" and nodes[left][0] == "int":
            return right, nodes[left][1]
    return index, 0


def aliases(groups, nodes, index, value):
    # Different constant offsets from one base cannot coincide. Group by
    # base first, so visiting a long run of consecutive cells takes linear
    # work. Reads from distinct bases can coincide and always need a rule.
    base, delta = address(nodes, index)
    for other, offsets in groups.items():
        if base == other:
            yield from offsets.get(delta, ())
        else:
            for cells in offsets.values():
                yield from cells
    groups.setdefault(base, {}).setdefault(delta, []).append((index, value))


def lower(nodes):
    """Replace each read with a fresh integer, keeping node order for witnesses.

    If a real array satisfies a question, its cells satisfy every added
    implication. Conversely, consistent cells define a partial array. Give
    every other index the value zero to obtain a total array. This argument
    requires read-only arrays and no comparisons of the arrays themselves.
    """
    result = list(nodes)
    reads = {}
    conditions = []
    for value, node in enumerate(nodes):
        if node[0] != "read":
            continue
        _, array, index = node
        result[value] = ("Int", f"$cell{value}")
        for other, prior in aliases(reads.setdefault(array, {}), nodes, index, value):
            # Leave room for the final conjunction. Bound the expansion
            # even on a question with thousands of distinct reads.
            if len(result) + 4 > MAX_NODES:
                raise Unsupported("slice read constraints exceed the node limit")
            base = len(result)
            result.extend((("=", index, other), ("=", value, prior), ("=>", base, base+1)))
            conditions.append(base+2)
    if conditions:
        result.append(("and", len(nodes)-1, *conditions))
    return result
