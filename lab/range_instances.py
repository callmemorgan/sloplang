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
