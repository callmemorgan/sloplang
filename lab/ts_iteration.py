"""Cursor and history checks for the map helpers used by translated range loops."""

import z3

from lab.ts_growth import field
from lab.ts_heap import (BITS, MAX_ROOM, MAX_WORDS, call, expect, loop, number, parts,
                         read, value, var, word)
from lab.ts_lookup import returned


def check_accessors(c, runtime):
    m = z3.BitVec("m", BITS)
    for name, kind in (("map_size", "isize"), ("map_first", "usize"), ("map_era", "usize")):
        test, nil, some = parts(runtime.body(name, "m", kind), "branch", 3)
        expect(nil, number(0))
        c.prove(name+" returns zero before a nil map access", True, c.expr(test, {"m": m}) == (m == 0))
        if name == "map_first":
            expect(call(some, "map_next", 2), (var("m"), number(0)))
        elif name == "map_era":
            expect(read(some), field(7))
        else:
            source, = call(some, "isize", 1)
            expect(read(source), field(0))
            live = z3.BitVec("live", BITS)
            c.prove("the live entry count fits isize", z3.ULE(live, MAX_ROOM), z3.ULT(live, word(1 << 63)))


def check_next(c, runtime):
    load, walk, miss = parts(runtime.body("map_next", "m e"), "block", 3)
    expect((read(value(load, "n")), miss), (field(1), number(0)))
    lo, hi, candidate = loop(walk, "i", 1)
    test, result = returned(candidate)
    dead, = parts(test, "negate", 1)
    expect(call(dead, "map_dead", 2), (var("m"), var("i")))
    cursor, i, n, first = z3.Ints("cursor i n first")
    env = {"e": cursor, "n": n}
    # A clear between iterations can leave a cursor beyond the new end.
    bounds = z3.And(0 <= cursor, cursor <= MAX_ROOM, 0 <= n, n <= MAX_ROOM)
    start, end = c.nat(lo, env), c.nat(hi, env)
    c.prove("map_next scans the suffix after the cursor and skips an exhausted range", bounds,
            start == cursor, end == n, z3.Implies(cursor >= n, start >= end), logic="QF_LIA")
    # first is the first retained index in the suffix, or n when none
    # remains. The only continuing step skips one deleted entry.
    active = z3.And(bounds, cursor <= i, i < n)
    selected = c.nat(result, {"i": i})
    c.prove("map_next returns the live entry number and advances the cursor", active,
            selected == i+1, selected > cursor, selected <= n, logic="QF_LIA")
    removed = z3.Bool("removed")
    scanning = z3.And(active, i <= first, first <= n, removed == (i < first))
    c.prove("map_next cannot skip a live entry or stall on a deleted one", scanning,
            z3.Implies(removed, z3.And(i+1 <= first, n-(i+1) < n-i)),
            z3.Implies(z3.Not(removed), selected == first+1),
            z3.Implies(z3.And(removed, i+1 == n), first == n), logic="QF_LIA")


def check_moved(c, runtime):
    initial, cursor, walk, result = parts(runtime.body("map_moved", "log since e"), "block", 4)
    lo, hi, step, load, cursor_step, exit_test = loop(walk, "i", 4)
    expect(result, var("pos"))
    expect(read(value(step, "at", "assign")), var("at"))
    expect(read(value(load, "used")), ("add", var("at"), number(1)))
    stop, finish = parts(exit_test, "branch", 2)
    expect(finish, ("block", ("break",)))

    tail, since, e = z3.Ints("tail since e")
    env = {"log": tail, "since": since, "e": e}
    valid = z3.And(0 <= since, since <= tail, tail <= MAX_WORDS, 0 <= e, e <= MAX_ROOM)
    start = c.nat(value(initial, "at", "mutable"), env)
    pos = c.nat(value(cursor, "pos", "mutable"), env)
    bound = c.nat(hi, env)
    c.prove("map_moved begins at the saved record or the link to the oldest", valid,
            start == z3.If(since == 0, tail, since), pos == e, c.nat(lo, env) == 0,
            bound == tail-since, (bound == 0) == (tail == since), logic="QF_LIA")

    # prior is zero before the first cleanup, even though at holds the
    # tail address for the initial read. Every subsequent link increases.
    prior, at, i = z3.Ints("prior at i")
    step_ok = z3.And(valid, since <= prior, prior < at, at <= tail, 0 <= i, i <= prior-since)
    done = c.nat(stop, {"log": tail, "at": at})
    c.prove("map_moved reaches the newest record without exhausting its bound", step_ok,
            i < bound, done == (at == tail), i+1 <= at-since, tail-at < tail-prior,
            z3.Implies(z3.Not(done), i+1 < bound), logic="QF_LIA")

    used, before = z3.Ints("used before")
    request = read(value(cursor_step, "pos", "assign"))
    addr = c.nat(request, {"at": at, "pos": before, "used": used})
    record = z3.And(128 <= at, 0 < used, used <= MAX_ROOM,
                    at+used+3 <= MAX_WORDS, 0 <= before, before <= MAX_ROOM)
    prefix = z3.If(before < used, before, used)
    c.prove("map_moved reads the retained count for the clamped prefix", record,
            addr == at+2+prefix, at+2 <= addr, addr < at+used+3, logic="QF_LIA")

    # check_compaction proved that the prefix count starts at zero
    # and each retained entry increases it by one. First show that a
    # count at an earlier position never exceeds a later count.
    earlier, count, kept = z3.Ints("earlier count kept")
    c.prove("retained prefix counts stay ordered and bounded",
            z3.And(0 <= earlier, earlier <= count, count <= i, i < used, z3.Or(kept == 0, kept == 1)),
            earlier <= count+kept, count+kept <= i+1, logic="QF_LIA")
    # For a survivor at one-based position j, r entries survived before
    # it. Its new position is r+1. Apply monotonicity on either side of
    # j. The same relation composes across any number of records.
    j, r, after = z3.Ints("j r after")
    ordered = z3.And(record, 1 <= j, j <= used, 0 <= r, r < j, 0 <= after, after <= prefix,
                     z3.Implies(prefix < j, after <= r), z3.Implies(j <= prefix, r+1 <= after))
    c.prove("compaction keeps each survivor on the same side of the cursor", ordered,
            (j <= before) == (r+1 <= after), after <= before,
            z3.Implies(before == 0, after == 0), logic="QF_LIA")


def check_iteration(c, runtime):
    check_accessors(c, runtime)
    check_next(c, runtime)
    check_moved(c, runtime)
