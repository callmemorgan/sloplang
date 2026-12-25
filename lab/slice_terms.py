"""Reduce finitely many reads of immutable integer arrays to scalar facts.

Only the checked program supplies reads, indices and array identities. A
certificate may suggest cell values or a refutation, never alias rules.
"""

from .integer_kernel import MAX_NODES, Question, Unsupported, well_formed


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
    groups.setdefault(base, {}).setdefault(delta, []).append(value)


def all_pairs(nodes):
    reads = {}
    for value, node in enumerate(nodes):
        if node[0] == "read":
            _, array, index = node
            for prior in aliases(reads.setdefault(array, {}), nodes, index, value):
                yield prior, value


def lower(nodes, *, refutation_pairs=None):
    """Replace reads with integers. Rebuild every implication from the source.

    Full consistency is required for a witness. Consistent cells define a
    partial array, with zero at every unobserved index. A refutation can
    omit pairs, which only admits additional assignments. In either case
    equality of cell values follows only if their addresses coincide.
    """
    nodes = well_formed(nodes)
    selected = refutation_pairs is not None
    if selected and type(refutation_pairs) is not list:
        raise Unsupported("expected a list of read pairs")
    result = [("Int", f"$cell{i}") if node[0] == "read" else node for i, node in enumerate(nodes)]
    conditions = []
    previous = None
    for pair in (refutation_pairs if selected else all_pairs(nodes)):
        if selected:
            if (type(pair) is not list or len(pair) != 2 or any(type(i) is not int for i in pair)
                    or previous is not None and pair <= previous):
                raise Unsupported("expected ordered read pairs")
            previous = pair
        a, b = pair
        if not 0 <= a < b < len(nodes) or nodes[a][0] != "read" or nodes[b][0] != "read":
            raise Unsupported("invalid read pair")
        if nodes[a][1] != nodes[b][1]:
            raise Unsupported("paired reads require the same array")
        # Reserve one node for the final conjunction, including when
        # there are thousands of distinct reads of the same array.
        if len(result)+4 > MAX_NODES:
            raise Unsupported("slice read constraints exceed the node limit")
        pos = len(result)
        result.extend((("=", nodes[b][2], nodes[a][2]), ("=", b, a), ("=>", pos, pos+1)))
        conditions.append(pos+2)
    if conditions:
        result.append(("and", len(nodes)-1, *conditions))
    return Question(result)
