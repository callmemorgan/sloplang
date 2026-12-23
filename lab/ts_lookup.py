"""Bind lookup and update rules to the translator's scalar, pair and wide map bodies.

A pair is a key of two words. It has its own lookup, and shares the rest with
wide keys.
"""

import z3

from lab.ts_growth import entry_start, field, trap_guard
from lab.ts_heap import (BITS, HALF, MAX_ROOM, MAX_WORDS, between, call, empty_return, expect,
                         loop, number, offset_of, parts, read, value, var, word, words, write)


def returned(branch):
    test, yes = parts(branch, "branch", 2)
    ret, = parts(yes, "block", 1)
    result, = parts(ret, "return", 1)
    return test, result


def header(i):
    return ("call", "heap_get", ("field", "self", "h"), field(i))


def key_hash(wide, pair=False):
    if pair:
        return "call", "pair_hash", var("a"), var("b")
    # entry_hash uses exactly these two functions. A wide key can have
    # zero words. A key of one word must use the scalar calls.
    return ("call", "hash_words", var("k"), var("size")) if wide else ("call", "mixed", var("k"))


def check_same(c, runtime):
    walk, last = parts(runtime.body("same_words", "a b n", "Bool"), "block", 2)
    lo, hi, branch = loop(walk, "i", 1)
    test, miss = returned(branch)
    expect((lo, hi, miss, last), (number(0), var("n"), ("no",), ("yes",)))
    a, _, b = parts(test, "compare", 3)
    i, n, left, right, common = words("i n left right common")
    domain = z3.And(z3.ULE(n, HALF), z3.ULT(i, n))
    first = offset_of(c, read(a), "a", {"i": i})
    second = offset_of(c, read(b), "b", {"i": i})
    c.prove("same_words compares corresponding in-range words", domain,
            first == i, second == i, z3.ULT(i+1, n+1))
    stop = c.expr(test, {a: left, b: right})
    c.prove("same_words stops precisely on a differing word", True, stop == (left != right))
    # common is the length of the longest common prefix. At i==common<n
    # there is a mismatch. A shorter matching prefix advances by one.
    active = z3.And(domain, z3.ULE(i, common), z3.ULE(common, n), (left == right) == z3.ULT(i, common))
    c.prove("same_words reaches a mismatch or exhausts two equal keys", active,
            stop == (i == common), z3.Implies(z3.Not(stop), z3.ULE(i+1, common)),
            z3.Implies(z3.And(z3.Not(stop), i+1 == n), common == n))


def check_value_address(c, result, wide, name, pair=False):
    """A zero-width value can have a one-past address, never a nil address."""
    p, size, step = z3.Ints("p size step")
    domain = z3.And(128 <= p, p+step <= MAX_WORDS, step >= 1, 0 <= size, size <= step,
                    size == 2 if pair else size != 1 if wide else size == 1)
    at = c.nat(result, {"p": p, "size": size} if wide else {"p": p})
    c.prove(name+" returns the nonzero value address", domain,
            at == p+size, p <= at, at <= p+step, at > 0, logic="QF_LIA")


def check_candidate(c, branch, wide, indexed, name, pair=False):
    test, address = returned(branch)
    same, live = parts(test, "both", 2)
    if wide:
        expect(call(same, "same_words", 3), (var("p"), var("k"), var("size")))
    elif pair:
        one, two = parts(same, "both", 2)
        first, second = (read(parts(side, "compare", 3)[0]) for side in (one, two))
        expect((first, second), (var("p"), ("add", var("p"), number(1))))
        u, v, a, b = words("data_0 data_1 key_0 key_1")
        fetched = {("call", "heap_get", ("field", "self", "h"), at): word for at, word in ((first, u), (second, v))}
        c.prove(name+" compares both words of the key", True,
                c.expr(same, {**fetched, var("a"): a, var("b"): b}) == z3.And(u == a, v == b))
    else:
        left, _, _ = parts(same, "compare", 3)
        expect(read(left), var("p"))
        data, key = words("data key")
        c.prove(name+" compares the key", True,
                c.expr(same, {left: data, "k": key}) == (data == key))
    dead, = parts(live, "negate", 1)
    m, ordinal = call(dead, "map_dead", 2)
    expect(m, var("m"))
    i = z3.BitVec("i", BITS)
    index = c.expr(ordinal, {"e": i+1} if indexed else {"i": i})
    c.prove(name+" tests the deletion bit of the same entry", z3.ULT(i, MAX_ROOM), index == i)
    check_value_address(c, address, wide, name, pair)


def check_linear(c, branch, wide, name, pair=False):
    test, body = parts(branch, "branch", 2)
    table = z3.BitVec("table", BITS)
    c.prove(name+" scans only when there is no table", True,
            c.expr(test, {"table": table}) == (table == 0))
    if wide:
        walk, miss = parts(body, "block", 2)
    else:
        init, walk, miss = parts(body, "block", 3)
        expect(value(init, "p", "mutable"), var("base"))
    lo, hi, first, second = loop(walk, "i", 2)
    expect((lo, read(hi), miss), (number(0), field(1), ("return", number(0))))
    if wide:
        entry_start(c, value(first, "p"), "base", "i", name+" reads the indexed key")
        match = second
    else:
        match = first
        # The entry bound already gives p+step <= end for e=i+1.
        # Check the recurrence and its closed form independently.
        p, step, end, base, i = z3.Ints("p step end base i")
        after = c.nat(value(second, "p", "assign"), {"p": p, "step": step})
        c.prove(name+" advances one entry within the block",
                z3.And(128 <= p, step > 0, p+step <= end, end <= MAX_WORDS),
                after == p+step, p < after, after <= end, logic="QF_LIA")
        c.prove(name+" follows the same addresses as map_entry", z3.And(i >= 0, step > 0),
                base+i*step+step == base+(i+1)*step, logic="QF_NIA")
    check_candidate(c, match, wide, False, name, pair)


def check_indexed(c, nodes, wide, name, pair=False):
    init, first, walk, miss = nodes
    expect(miss, number(0))
    lo, hi, get, stop, addr, match, update = loop(walk, "i", 5)
    expect(call(value(get, "e"), "table_get", 2), (var("table"), var("slot")))
    vacant, result = returned(stop)
    expect(result, number(0))
    room, hashed, slot, e = words("room hash slot e")
    valid = between(room, 9, MAX_ROOM+1)
    mask = c.expr(value(init, "mask"), {header(3): room})
    start = c.expr(value(first, "slot", "mutable"), {key_hash(wide, pair): hashed, "mask": mask})
    c.prove(name+" starts at the insertion hash and allows a full turn", valid,
            mask == 2*room-1, start == (hashed & (2*room-1)),
            c.expr(lo, {}) == 0, c.expr(hi, {"mask": mask}) == room*2)
    c.prove(name+" stops at a vacant slot", True, c.expr(vacant, {"e": e}) == (e == 0))
    following = c.expr(value(update, "slot", "assign"), {"slot": slot, "mask": mask})
    c.prove(name+" follows the insertion sequence", z3.And(valid, z3.ULT(slot, room*2)),
            following == ((slot+1) & (2*room-1)))
    entry_start(c, value(addr, "p"), "base", "e", name+" reads the selected entry", one_based=True)
    check_candidate(c, match, wide, True, name, pair)


def check_find(c, runtime, *, wide):
    name = "map_find_wide" if wide else "map_find"
    body = runtime.body(name, "m k")
    nil, *init, table, scan, mask, start, walk, miss = parts(body, "block", 11 if wide else 9)
    test, result = returned(nil)
    expect(result, number(0))
    m, size = words("m size")
    c.prove(name+" returns zero before accessing a nil map", True,
            c.expr(test, {"m": m}) == (m == 0))
    if wide:
        key, two, stride, base = init
        # The pair lookup gets the same map and key, and the map is not nil.
        expect(returned(two), (("compare", var("size"), "==", number(2)),
                               ("call", "map_find_pair", var("m"), var("k"))))
        expect(call(value(key, "size"), "key_size", 1), (var("m"),))
        expect(call(value(stride, "step"), "stride", 1), (var("m"),))
    else:
        base, stride = init
        step = c.expr(value(stride, "step"), {("call", "value_size", var("m")): size})
        c.prove(name+" includes the key in the stride", z3.ULE(size, HALF), step == 1+size)
    expect((read(value(base, "base")), read(value(table, "table"))), (field(2), field(4)))
    check_linear(c, scan, wide, name+" linear")
    check_indexed(c, (mask, start, walk, miss), wide, name+" indexed")


def check_find_pair(c, runtime):
    """The pair lookup reads the key once and then follows map_find."""
    name = "map_find_pair"
    first, second, base, stride, table, scan, mask, start, walk, miss = parts(runtime.body(name, "m k"), "block", 10)
    expect(read(value(first, "a")), var("k"))
    offset = offset_of(c, read(value(second, "b")), "k", {})
    c.prove(name+" reads both words of the key", True, offset == 1)
    size = z3.BitVec("size", BITS)
    step = c.expr(value(stride, "step"), {("call", "value_size", var("m")): size})
    c.prove(name+" includes the key in the stride", z3.ULE(size, HALF), step == 2+size)
    expect((read(value(base, "base")), read(value(table, "table"))), (field(2), field(4)))
    check_linear(c, scan, False, name+" linear", True)
    check_indexed(c, (mask, start, walk, miss), False, name+" indexed", True)


def check_add(c, runtime):
    nil, grow, count, used, live, put, result = parts(runtime.body("map_add_entry", "m hash"), "block", 7)
    m, prior, active, room = words("m used live room")
    c.prove("map_add_entry traps before growing a nil map", True,
            c.expr(trap_guard(nil), {"m": m}) == (m == 0))
    expect(call(grow, "map_room", 1), (var("m"),))
    index, store = write(used)
    target, updated = write(live)
    expect((index, target), (field(1), field(0)))
    valid = z3.And(between(room, 2, MAX_ROOM+1), z3.ULT(prior, room), z3.ULE(active, prior))
    n = c.expr(value(count, "n"), {header(1): prior})
    total = c.expr(updated, {header(0): active})
    c.prove("map_add_entry advances both counts within the new capacity", valid,
            n == prior+1, between(n, 1, MAX_ROOM+1), z3.ULE(n, room),
            c.expr(store, {"n": n}) == n, total == active+1, z3.ULE(total, n))
    expect(call(put, "map_enter", 3), (var("m"), var("hash"), var("n")))
    expect(call(result, "map_entry", 2), (var("m"), var("n")))


def check_slot(c, runtime, *, wide):
    name = "map_slot_wide" if wide else "map_slot"
    find = "map_find_wide" if wide else "map_find"
    lookup, hit, *width, fresh, put, clear = parts(runtime.body(name, "m k"), "block", 6 if wide else 5)
    expect(call(value(lookup, "was"), find, 2), (var("m"), var("k")))
    test, result = returned(hit)
    was = z3.BitVec("was", BITS)
    c.prove(name+" returns an existing address without adding a duplicate", True,
            c.expr(test, {"was": was}) == (was != 0), c.expr(result, {"was": was}) == was)
    if wide:
        expect(call(value(width[0], "size"), "key_size", 1), (var("m"),))
        expect(call(put, "copy_words", 3), (var("p"), var("k"), var("size")))
    else:
        expect(write(put), (var("p"), var("k")))
    expect(call(value(fresh, "p"), "map_add_entry", 2), (var("m"), key_hash(wide)))
    at, count = call(clear, "clear_frame", 2)
    check_value_address(c, at, wide, name)
    # clear_frame returns its first argument. It must clear the entire
    # value even when the block was previously used by a cleared map.
    p, key, size = z3.Ints("p key size")
    length = c.nat(count, {("call", "value_size", var("m")): size})
    region = z3.And(p >= 128, key >= 0, size >= 0, key+size > 0, p+key+size <= MAX_WORDS)
    c.prove(name+" initializes exactly the new value field", region,
            length == size, p+key+length <= MAX_WORDS, logic="QF_LIA")


def check_ordinal(c, position):
    """Undo the key offset and stride for a current, successful lookup."""
    dividend, op, divisor = parts(position, "binary", 3)
    expect((op, divisor), ("/", ("call", "stride", var("m"))))
    base, offset, key, step = z3.Ints("base offset key step")
    valid = z3.And(base >= 128, 0 <= offset, step > 0, 0 <= key, key <= step,
                   base+offset+step <= MAX_WORDS)
    before = c.nat(dividend, {"p": base+offset+key, ("call", "key_size", var("m")): key, header(2): base})
    c.prove("map_drop recovers the word offset even for a zero-width value", valid,
            before == offset, step > 0, logic="QF_LIA")
    # At entry i the offset is i*step. Unsigned division yields the unique q
    # such that 0 <= offset-q*step < step.
    i, q, r = z3.Ints("i q r")
    c.prove("map_drop division recovers the zero-based entry number",
            z3.And(i >= 0, step > 0, q >= 0, r >= 0, r < step, i*step == q*step+r),
            q == i, r == 0, logic="QF_NIA")


def check_drop(c, runtime):
    nodes = parts(runtime.body("map_drop", "m p", "Unit"), "block", 6)
    missing, locate, allocate, where, store, decrement = nodes
    p, bits, i, room, old, live = words("p bits i room old live")
    c.prove("map_drop returns without reading the map on a miss", True,
            c.expr(empty_return(missing), {"p": p}) == (p == 0))
    check_ordinal(c, value(locate, "i"))
    condition, body = parts(allocate, "branch", 2)
    install, = parts(body, "block", 1)
    position, reuse = write(install)
    count, = call(reuse, "reuse", 1)
    cap, = call(count, "dead_size", 1)
    expect((position, read(cap)), (field(5), field(3)))
    c.prove("map_drop allocates a zeroed bitmap only when absent", True,
            c.expr(condition, {header(5): bits}) == (bits == 0))

    start, disp = parts(value(where, "at"), "add", 2)
    expect(read(start), field(5))
    active = z3.And(between(room, 2, MAX_ROOM+1), z3.ULT(i, room))
    offset = c.expr(disp, {"i": i})
    c.prove("map_drop selects the same word as map_dead", active,
            offset == z3.LShR(i, 6), z3.ULT(offset, z3.LShR(room+63, 6)))
    target, change = write(store)
    fetch, _, _ = parts(change, "binary", 3)
    expect((target, read(fetch)), (var("at"), var("at")))
    updated = c.expr(change, {fetch: old, "i": i})
    bit = word(1) << (i & 63)
    c.prove("map_drop marks just the selected bit and leaves all others alone", active,
            updated & bit == bit, updated & ~bit == old & ~bit)
    j = z3.BitVec("other_bit", BITS)
    observed = word(1) << (j & 63)
    c.prove("deletion leaves every other bit in the same word unchanged",
            z3.And(active, i != j, z3.LShR(i, 6) == z3.LShR(j, 6)),
            updated & observed == old & observed)
    target, after = write(decrement)
    expect(target, field(0))
    c.prove("map_drop decrements only the live count after a successful lookup",
            between(live, 1, MAX_ROOM+1), c.expr(after, {header(0): live}) == live-1)


def check_lookup(c, runtime):
    check_same(c, runtime)
    check_add(c, runtime)
    for wide in (False, True):
        check_find(c, runtime, wide=wide)
        check_slot(c, runtime, wide=wide)
    check_find_pair(c, runtime)
    check_drop(c, runtime)
