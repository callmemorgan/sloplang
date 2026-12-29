"""Suggest range instances using a candidate model. No suggestion is a proof."""

from copy import copy

from . import integer_kernel as kernel


def trials(ground, useful):
    """Try many indices against one model without copying the full DAG for each one."""
    probe = None

    def test(action):
        nonlocal probe
        if probe is None:
            ground.budget.use(len(ground.nodes)+len(ground.memo))
            probe = copy(ground)
            for field in ("nodes", "ids", "memo", "integers", "claims", "fresh", "actions", "rules", "seen"):
                setattr(probe, field, getattr(ground, field).copy())
        # Ground only appends nodes, rules and new map keys. Prefix
        # positions can change an existing key, so give them a fresh copy.
        probe.prefixes = ground.prefixes.copy()
        probe.instance(action)
        if useful(probe):
            return True
        for field in ("ids", "memo", "claims", "fresh"):
            table, size = getattr(probe, field), len(getattr(ground, field))
            while len(table) > size:
                table.popitem()
        for pos in range(len(ground.nodes), len(probe.nodes)):
            probe.integers.discard(pos)
        del probe.nodes[len(ground.nodes):]
        del probe.rules[len(ground.rules):]
        probe.actions.pop()
        probe.seen.remove(tuple(action))
        return False

    return test


def relative_reads(ground, body):
    """Visit reads of base+i without entering the scope of another index."""
    source, todo, seen = ground.source, [body], set()
    while todo:
        i = todo.pop()
        if i in seen:
            continue
        ground.budget.use()
        seen.add(i)
        op, *args = source[i]
        if op == "read":
            array, at = args
            address = source[at]
            if address[0] == "+":
                yield array, source[address[1]], source[address[2]]
            todo.append(at)
        elif op not in ("int", "bool", "Int", "Bool", "array", "bound", "forall", "lambda"):
            todo.extend(args)


def read_index(ground):
    """Index range facts by the arrays they read at the quantified position."""
    source, by_array = ground.source, {}
    for q, (body, scope) in ground.claims.items():
        if scope or source[body][0] != "=>":
            continue
        for array, base, pos in relative_reads(ground, body):
            if pos[0] == "-" and source[pos[2]] == ("int", 0):
                pos = source[pos[1]]
            if base[0] == "Int" and pos == ("bound", 0):
                by_array.setdefault(array, []).append(q)
    return by_array


def positions(ground, start):
    """The index of a read at base+i, or its address when the base itself includes an offset."""
    nodes = ground.nodes
    ground.budget.use(len(nodes)-start)
    for i in range(start, len(nodes)):
        node = nodes[i]
        if node[0] == "read" and node[2] >= start:
            address = nodes[node[2]]
            if address[0] == "+":
                yield node[1], address[2] if nodes[address[1]][0] == "Int" else node[2]


def at_failure(ground, value, test, shifted, offsets):
    """Try the failing index and its offsets before unrelated positions in other loops."""
    if shifted or not ground.fresh:
        for q in reversed(ground.claims):
            if q not in ground.fresh and value(q) is False:
                return [q]
            if not shifted:
                break  # Only the last claim, usually the goal itself.
    for pos in dict.fromkeys([*reversed(ground.fresh.values()), *offsets]):
        for q in reversed(ground.claims):
            ground.budget.use()
            if value(q) is True and (q, pos) not in ground.seen and test([q, pos]):
                return [q, pos]


def copies(ground, index, before, value):
    """Follow a bounded chain of copies at a fresh index, including shifted slice reads."""
    nodes, source, links = ground.nodes, ground.source, {}
    for q in before:
        ground.budget.use()
        body, scope = ground.claims[q]
        if scope or source[body][0] != "=>" or value(q) is not True:
            continue
        i = source[body][2]
        while source[i][0] == "and" and len(source[i]) == 2:
            i = source[i][1]
        if source[i][0] != "=":
            continue
        for side in source[i][1:]:
            if source[side][0] == "read":
                _, array, at = source[side]
                if source[at][0] == "+" and source[source[at][2]] == ("bound", 0):
                    links.setdefault(array, []).append(q)
    # Each instance may introduce another read. Only use positions
    # already constructed by the kernel, never synthesize an offset.
    limit = len(ground.actions)+12
    start = index
    while start < len(nodes):
        end = len(nodes)
        for array, pos in positions(ground, start):
            if nodes[pos][0] == "-" and nodes[nodes[pos][2]] == ("int", 0):
                pos = nodes[pos][1]
            for q in links.get(array, ()):
                if pos >= index and (q, pos) not in ground.seen:
                    ground.instance([q, pos])
                    if len(ground.actions) == limit:
                        return
        start = end


def candidates(ground):
    # A counterexample or an actual read usually identifies the desired
    # index. Try those before other arithmetic expressions in the program.
    yield from ground.fresh.values()
    for op, *args in ground.nodes:
        if op == "read":
            yield args[1]
    yield from sorted(ground.integers)


def constants(ground, hints):
    # A useful witness can be a number occurring only inside a quantifier
    # or at the boundary of an input interval. Try both adjacent positions.
    starts = {n[1] for n in ground.source if n[0] == "int"}
    starts.update(hints)
    for (sort, _), value in (ground.fixed or {}).items():
        if sort == "Int":
            starts.add(value)
        if sort == "Array":
            starts.update(i for i, _ in value[1])
    for n in sorted({v+d for v in starts for d in (-1,0,1)}, key=lambda x: (abs(x), x)):
        if ("int", n) not in ground.ids and n.bit_length() <= kernel.MAX_BITS:
            yield n


def choose(ground, value, test, hints=(), *, retry=True):
    active = []
    for q in ground.claims:
        truth = value(q)
        if truth is False and q not in ground.fresh:
            return [q]
        if truth is True:
            active.append(q)
    # Distinct fresh counterexamples often name the same position in
    # this particular model. Instantiating a nested claim again there can
    # create another identical counterexample indefinitely. Try new values
    # first. Always reconsider symbolic equality when the model changes.
    evaluated = {}

    def position(step):
        if len(step) == 3:
            return step[0], step[2]
        q, i = step
        if i not in evaluated:
            evaluated[i] = value(i)
        return q, evaluated[i]

    def options():
        # First try each counterexample against every live universal.
        # Trying all offsets of an unrelated claim first can exhaust the
        # search before reaching the one that mentions this position.
        fresh = set(ground.fresh.values())
        choices = [i for i in dict.fromkeys(candidates(ground)) if i not in fresh]
        for group in (ground.fresh.values(), choices):
            for q in reversed(active):
                for i in group:
                    if (q, i) not in ground.seen:
                        yield [q, i]
        for n in constants(ground, hints):
            for q in reversed(active):
                yield [q, "int", n]

    used = {position(step) for step in ground.actions if len(step) > 1}
    for revisit in (False, True) if used and retry else (False,):
        for action in options():
            ground.budget.use()
            if used and (position(action) in used) != revisit:
                continue
            if test(action):
                return action
    return None
