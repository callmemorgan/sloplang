"""Induction rules for the runtime's circular, linearly probed map table.

check_enter, check_empty and check_find bind the loop bounds, tests, reads
and writes to these rules. Positions are measured from a key's home slot.
A deleted key still occupies its slot. Only zero ends a search.
"""

import z3

from lab.ts_growth import power_of_two
from lab.ts_heap import MAX_ROOM, between, words


def position(start, turn, slots):
    return z3.If(start+turn < slots, start+turn, start+turn-slots)


def distance(start, pos, slots):
    return z3.If(start <= pos, pos-start, slots-start+pos)


def check_circle(c):
    room, slot = words("room slot")
    slots = room*2
    valid = z3.And(power_of_two(room), between(room, 9, MAX_ROOM+1), z3.ULT(slot, slots))
    c.prove("the runtime mask advances by one and wraps only at the end", valid,
            ((slot+1) & (slots-1)) == z3.If(slot+1 == slots, 0, slot+1))

    observed, = words("observed")
    c.prove("each packed word contains exactly two distinct table slots", valid,
            z3.ULT(slot ^ 1, slots),
            (z3.LShR(observed, 1) == z3.LShR(slot, 1)) == z3.Or(observed == slot, observed == (slot ^ 1)))

    start, i, j, n = z3.Ints("start i j slots")
    circle = z3.And(0 <= start, start < n)
    active = z3.And(circle, 0 <= i, i < n)
    at = position(start, i, n)
    successor = z3.If(at+1 == n, 0, at+1)
    c.prove("the probe formula starts at home and follows the masked successor", active,
            position(start, 0, n) == start, 0 <= at, at < n,
            successor == position(start, i+1, n), position(start, n, n) == start, logic="QF_LIA")
    turn = distance(start, i, n)
    c.prove("every slot has a turn in the bounded loop", active, 0 <= turn, turn < n,
            position(start, turn, n) == i, distance(start, at, n) == i, logic="QF_LIA")
    c.prove("no turn repeats an earlier slot", z3.And(active, 0 <= j, j < i),
            position(start, j, n) != at, logic="QF_LIA")


def check_vacancy(c):
    """Count nonzero slots in [0,i). Inserting at t adds one iff t<i."""
    n, i, t, e, count, used, room = z3.Ints("slots i t entry count used room")
    table = z3.Array("table", z3.IntSort(), z3.IntSort())
    bound = z3.And(n == 2*room, room > 8, 0 <= t, t < n)
    # The prefix count starts at zero. If no slot were empty, it would
    # be i at every i. At n this contradicts the occupancy bound.
    active = z3.And(bound, 0 <= i, i < n, 0 <= count, count <= i)
    before = z3.If(table[i] == 0, 0, 1)
    c.prove("an all-occupied prefix counts every slot", z3.And(active, count == i, table[i] != 0),
            count+before == i+1, logic="QF_AUFLIA")
    c.prove("a table with at most one slot per used entry has a vacancy",
            z3.And(bound, 0 <= count, count <= used, used <= room),
            count < n, z3.Implies(used < room, count+1 <= room), logic="QF_LIA")

    # The packed-word checks establish the single-slot update. The
    # following step applies both to a new insertion and a rebuild.
    stored = z3.Store(table, t, e)
    inserted = z3.If(stored[i] == 0, 0, 1)
    c.prove("insertion increases the occupied count exactly once",
            z3.And(active, table[t] == 0, e > 0),
            z3.If(t < 0, 1, 0) == 0,
            count+z3.If(t < i, 1, 0)+inserted == count+before+z3.If(t < i+1, 1, 0),
            z3.If(t < n, 1, 0) == 1, logic="QF_AUFLIA")

    h, k, j = z3.Ints("home turn earlier")
    target = distance(h, t, n)  # t is any vacant slot
    probe = z3.And(bound, table[t] == 0, 0 <= h, h < n, 0 <= k, k <= target)
    # Carry one arbitrary earlier slot through the loop. A continuing
    # iteration extends the unbroken prefix to include the current slot.
    prior = table[position(h, j, n)] != 0
    occupied = table[position(h, k, n)] != 0
    step = z3.And(probe, 0 <= j, j < n, z3.Implies(j < k, prior))
    c.prove("a probe stops by the vacant slot with no hole before insertion", step,
            k < n, z3.Implies(occupied, k+1 <= target),
            z3.Implies(z3.And(occupied, j < k+1), prior), logic="QF_AUFLIA")


def check_search(c):
    """Fix a live key, if present, and reason about one arbitrary search turn."""
    n, h, t, i = z3.Ints("slots home target i")
    occupied, equal, dead = z3.Bools("occupied equal dead")
    circle = z3.And(0 <= h, h < n, 0 <= t, t < n)
    rank = distance(h, t, n)
    at = position(h, i, n)
    # Before a live target its probe path has no holes. No other live
    # entry has an equal key. A collision with a deleted equal key is OK.
    live_match = z3.And(occupied, equal, z3.Not(dead))
    path = z3.And(circle, 0 <= i, i <= rank, z3.Implies(i < rank, occupied),
                  z3.Implies(at == t, z3.And(occupied, equal, z3.Not(dead))),
                  z3.Implies(at != t, z3.Or(z3.Not(equal), dead)))
    advance = z3.And(occupied, z3.Not(live_match))
    c.prove("lookup reaches the unique live key before an empty slot or loop exit", path,
            0 <= rank, rank < n, i < n, occupied, live_match == (i == rank),
            z3.Implies(advance, z3.And(i+1 <= rank, rank-(i+1) < rank-i)), logic="QF_LIA")
    c.prove("a deleted equal key does not terminate a search",
            z3.And(0 <= i, i < n, occupied, equal, dead),
            advance, i+1 <= n, logic="QF_LIA")
    # In the small-map path every used entry is inspected in order. The
    # same live-key test applies, with no early exit on a vacant slot.
    c.prove("a linear search reaches its live entry before the end",
            z3.And(0 <= i, i <= t, t < n, z3.Implies(i == t, z3.And(equal, z3.Not(dead))),
                   z3.Implies(i < t, z3.Or(dead, z3.Not(equal)))),
            i < n, z3.And(equal, z3.Not(dead)) == (i == t),
            z3.Implies(z3.Or(dead, z3.Not(equal)), i+1 <= t), logic="QF_LIA")
    c.prove("no search can return a deleted key or a nonmatching key",
            z3.And(0 <= i, i < n, z3.Or(dead, z3.Not(equal))), z3.Not(live_match),
            z3.Implies(advance, z3.And(i+1 <= n, n-(i+1) < n-i)), logic="QF_LIA")


def check_round_trip(c):
    """One logical slot per array element, as established by the packed-word checks."""
    n, h, turn, i, e, q = z3.Ints("slots home hit i new_id q")
    table = z3.Array("table", z3.IntSort(), z3.IntSort())
    equal = z3.Array("equal_to_key", z3.IntSort(), z3.BoolSort())
    deleted = z3.Array("deleted", z3.IntSort(), z3.BoolSort())
    target = position(h, turn, n)
    # The slot was empty and the entry number is fresh. Earlier probes
    # are occupied and the miss before insertion found no live match.
    base = z3.And(0 <= h, h < n, 0 <= turn, turn < n, e > 0, table[target] == 0)
    entered = z3.Store(table, target, e)
    c.prove("insertion preserves every previously occupied slot",
            z3.And(base, 0 <= q, q < n, table[q] != 0),
            entered[q] == table[q], entered[q] != 0, logic="QF_AUFLIA")
    at = position(h, i, n)
    old, new = table[at], entered[at]
    miss = z3.Or(z3.Not(equal[old]), deleted[old])
    prefix = z3.And(base, 0 <= i, i <= turn,
                    z3.Implies(i < turn, z3.And(old > 0, old < e, miss)))
    # The key copy and the fresh deletion bit supply the two facts at e.
    keys = z3.Store(equal, e, True)
    bits = z3.Store(deleted, e, False)
    match = z3.And(keys[new], z3.Not(bits[new]))
    c.prove("lookup after insertion passes every earlier collision and returns the inserted entry",
            prefix, new != 0, z3.Implies(i < turn, z3.And(z3.Not(match), i+1 <= turn)),
            z3.Implies(i == turn, z3.And(match, new == e)), logic="QF_AUFLIA")

    # Removal changes the bit for e. It leaves all numbers in the table,
    # including deleted entries in the middle of another key's path.
    removed = z3.Store(bits, e, True)
    c.prove("deletion prevents a hit on the removed entry and preserves every other deletion bit",
            z3.And(base, 0 <= q, q < n), removed[entered[target]],
            z3.Implies(entered[q] != e, removed[entered[q]] == bits[entered[q]]), logic="QF_AUFLIA")


def check_sparse_sweep(c):
    """One sweep clears [0,k) from h. It leaves no holes before survivors."""
    n, h, k, start, j, q = z3.Ints("slots sweep_start cleared home j q")
    valid = z3.And(0 <= h, h < n, 0 <= k, k <= n, 0 <= start, start < n)
    before = z3.Array("before", z3.IntSort(), z3.IntSort())
    current = z3.Array("current", z3.IntSort(), z3.IntSort())
    at = position(h, k, n)

    def swept(slot, count):
        return z3.If(distance(h, slot, n) < count, 0, before[slot])

    # Induct on the sweep length for an arbitrary observed slot q. In
    # particular the current slot has not been visited before this turn.
    step = z3.And(valid, k < n, 0 <= q, q < n, current[q] == swept(q, k))
    c.prove("a sparse sweep starts with an unchanged table", step, swept(q, 0) == before[q],
            swept(at, k) == before[at], logic="QF_AUFLIA")
    c.prove("each sparse write clears exactly the next slot of the run",
            z3.And(step, current[at] != 0),
            z3.Store(current, at, 0)[q] == swept(q, k+1), logic="QF_AUFLIA")

    # If the sweep stops before one turn, it has found an original vacancy.
    # Induct backwards on any surviving entry's originally occupied path.
    # If its next slot survived, that slot was neither in the cleared run
    # nor the vacancy at k. Therefore the current slot survived too.
    finished = z3.And(valid, z3.Implies(k < n, before[at] == 0))
    here = position(start, j, n)
    following = position(start, j+1, n)
    c.prove("a sparse sweep preserves the search path of every surviving entry",
            z3.And(finished, 0 <= j, j+1 < n, before[here] != 0, swept(following, k) != 0),
            swept(here, k) != 0, logic="QF_AUFLIA")

    # When this sweep is for entry t, its own search path has no holes
    # through t. The sweep cannot encounter a zero before clearing t.
    t = z3.Int("target")
    rank = distance(h, t, n)
    reachable = z3.And(0 <= t, t < n, before[t] != 0, z3.Implies(k < rank, before[at] != 0))
    c.prove("a sweep from the entry hash clears that entry if still present",
            z3.And(finished, reachable), k > rank, swept(t, k) == 0, logic="QF_AUFLIA")

    # Among surviving slots only numbers >i remain after i sweeps. The
    # next one removes i+1 (if present) and no sweep inserts a number.
    i, used = z3.Ints("i used")
    prior, result = before[q], swept(q, k)
    remaining = z3.And(valid, 0 <= q, q < n, 0 <= i, i < used,
                       z3.Or(prior == 0, z3.And(i < prior, prior <= used)),
                       z3.Implies(prior == i+1, result == 0))
    c.prove("no entry number survives the last sparse sweep", remaining,
            z3.Or(result == 0, z3.And(result > i+1, result <= used)),
            z3.Implies(i+1 == used, result == 0), logic="QF_AUFLIA")


def check_probes(c):
    check_circle(c)
    check_vacancy(c)
    check_search(c)
    check_round_trip(c)
    check_sparse_sweep(c)
