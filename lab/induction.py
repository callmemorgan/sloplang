"""Structure of induction proofs. Graph keys are resolved function symbols."""

from graphlib import CycleError, TopologicalSorter


def components(graph):
    """Partition a cyclic graph without depending on Python's recursion limit."""
    reverse = {name: [] for name in graph}
    for caller, targets in graph.items():
        for target in targets:
            reverse[target].append(caller)

    def finish(start, edges, seen):
        seen.add(start)
        stack = [(start, iter(edges[start]))]
        while stack:
            current, children = stack[-1]
            target = next(children, None)
            if target is None:
                stack.pop()
                yield current
            elif target not in seen:
                seen.add(target)
                stack.append((target, iter(edges[target])))

    postorder, seen = [], set()
    for name in graph:
        if name not in seen:
            postorder.extend(finish(name, graph, seen))
    seen.clear()
    for name in reversed(postorder):
        if name not in seen:
            yield tuple(sorted(finish(name, reverse, seen)))


def proof_order(graph):
    """Check callees first. Count recursive groups along the deepest call chain."""
    try:
        return tuple(TopologicalSorter(graph).static_order()), {}, 0
    except CycleError:
        pass
    groups = {name: group for group in components(graph) for name in group}
    edges = {group: set() for group in groups.values()}
    for name, calls in graph.items():
        edges[groups[name]].update(groups[target] for target in calls if groups[target] != groups[name])
    order, recursive, depth = [], {}, {}
    # Keep diagnostics and report order stable across hash seeds.
    ordered = {group: sorted(children) for group, children in edges.items()}
    for group in TopologicalSorter(ordered).static_order():
        order.extend(group)
        cyclic = len(group) > 1 or group[0] in graph[group[0]]
        if cyclic:
            recursive.update(dict.fromkeys(group, group))
        depth[group] = int(cyclic) + max((depth[dep] for dep in edges[group]), default=0)
    return order, recursive, max(depth.values())


def frame_allowance(graph, recursive, invokers, limit):
    """Largest uniform rank budget after charging indirect call wrappers.

    The runtime guards every function with an indirect call, even those
    outside any cycle. A wrapper inside a recursive component already
    counts against that component's bound. Only nested groups add up.
    """
    groups = {s: recursive.get(s, (s,)) for s in graph}
    deps = {g: set() for g in groups.values()}
    for caller, targets in graph.items():
        group = groups[caller]
        deps[group].update(groups[t] for t in targets if groups[t] != group)
    order = tuple(TopologicalSorter(deps).static_order())

    def fits(allowance):
        stack = {}
        for g in order:
            frames = allowance if g[0] in recursive else int(g[0] in invokers)
            stack[g] = frames + max((stack[d] for d in deps[g]), default=0)
            if stack[g] > limit:
                return False
        return True

    if not fits(1):
        return 0
    low, high = 1, limit
    while low < high:
        mid = (low + high + 1)//2
        if fits(mid):
            low = mid
        else:
            high = mid - 1
    return low


def loop_parts(node):
    """The native tree keeps ghost clauses in source order before the body."""
    ranged = node.kind == "range_loop"
    first = end = 3 if ranged else 1
    while end < len(node.args) and node.args[end].kind == "invariant":
        end += 1
    return node.args[first:end], None if ranged else node.args[end], node.args[end if ranged else end+1:]


# Runtime traversals need the statement location, never the syntax of
# mathematical expressions that the compiler erases.
PROOF_ONLY = ("invariant", "prove", "ghost")


def preorder(node):
    yield node
    if node.kind not in PROOF_ONLY:
        for child in node.args:
            yield from preorder(child)


def loops(body):
    for node in preorder(body):
        if node.kind in ("loop", "range_loop"):
            rules, _, _ = loop_parts(node)
            yield {"kind": "for" if node.kind == "range_loop" else "while",
                   "start": node.start, "end": node.end, "invariants": len(rules)}
