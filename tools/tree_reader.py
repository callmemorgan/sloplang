"""Read the postorder records printed by slopc --tree."""


class TreeError(ValueError):
    """The compiler's records do not describe a complete syntax tree."""


def read_tree(output, size, make_node):
    """Build nodes from their kind, byte range and children in source order.

    Each reduction takes the last count nodes off the stack. Give the
    caller its own list so it can keep, reorder or freeze the children.
    """
    stack = []
    for line in output.splitlines():
        event, start, end, count, kind = line.decode("ascii").split()
        start, end, count = int(start), int(end), int(count)
        if event not in ("L", "N") or not 0 <= count <= len(stack) or not 0 <= start <= end <= size:
            raise TreeError("malformed syntax tree")
        base = len(stack) - count
        children = stack[base:]
        del stack[base:]
        stack.append(make_node(kind, start, end, children))
    if len(stack) != 1 or stack[0].kind != "start":
        raise TreeError("missing syntax tree")
    return stack[0]
