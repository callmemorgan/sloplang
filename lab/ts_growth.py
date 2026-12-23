"""Proofs for allocation, copying and growth in the translator's Slop runtime."""

import z3

from lab.ts_heap import (BITS, HALF, MASK, MAX_ROOM, MAX_WORDS, between, block, call,
                         empty_return, expect, loop, number, offset_of, parts, read,
                         value, var, word, words, write)


def size_class_facts(size, bucket):
    """Class zero contains 0 and 1. The other classes start at 2**bucket."""
    return z3.And(z3.ULT(bucket, BITS),
                  z3.Or(bucket == 0, z3.UGE(size, word(1) << bucket)),
                  z3.ULT(z3.LShR(size, bucket), 2))


def check_reuse(c, runtime):
    """Use the class bounds proved from size_class, including the n=1 case."""
    choice, fetch, miss, link, clear = parts(runtime.body("reuse", "n"), "block", 5)
    n, k, p, held, limit = words("request bucket p held limit")
    # Reuse rounds the request up, release rounds the block size down.
    expr = value(choice, "list")
    left, _ = parts(expr, "add", 2)
    _, classification = parts(left, "add", 2)
    argument, = call(classification, "size_class", 1)
    valid = between(n, 1, (1 << 63)+1)
    c.prove("reuse classifies the preceding size", valid,
            c.expr(argument, {"n": n}) == n-1)
    chosen = c.expr(expr, {classification: k})
    domain = z3.And(valid, size_class_facts(n-1, k))
    c.prove("reuse selects a reserved free list", domain,
            chosen == 65+k, between(chosen, 65, 128),
            c.expr(read(value(fetch, "p")), {"list": chosen}) == chosen)
    c.prove("reuse rounds up to enough words", domain,
            z3.ULE(n, word(1) << (k+1)), z3.ULT(k+1, BITS))

    missing, yes = parts(miss, "branch", 2)
    ret, = parts(yes, "block", 1)
    operand, = parts(ret, "return", 1)
    amount, = call(operand, "alloc", 1)
    c.prove("reuse falls back to the full allocation on a miss", valid,
            c.expr(missing, {"p": p}) == (p == 0), c.expr(amount, {"n": n}) == n)

    index, head = write(link)
    addr, size = call(clear, "clear_frame", 2)
    # A well-formed nonempty list has a detached block of its recorded
    # class at the head. It can be larger than the prefix we now use.
    hit = z3.And(valid, z3.ULT(k, 63), z3.ULE(n, word(1) << (k+1)),
                 size_class_facts(held, k+1), block(p, held, limit))
    c.prove("a released block in the selected list fits the request", hit,
            z3.ULE(n, held), z3.ULT(p, limit))
    env = {"list": chosen, "p": p, "n": n}
    c.prove("reuse unlinks the head before clearing the requested prefix", hit,
            c.expr(index, env) == chosen, c.expr(read(head), env) == p,
            c.expr(addr, env) == p, c.expr(size, env) == n)
    base, size, prefix, end = z3.Ints("base size prefix end")
    c.prove("a reused prefix stays in the original allocation",
            z3.And(base >= 128, 0 < prefix, prefix <= size, base+size <= end, end <= MASK),
            base < base+prefix, base+prefix <= base+size, base+prefix <= end, base+prefix <= MASK,
            logic="QF_LIA")


def check_copy(c, runtime):
    """A word copy visits every output once and never overwrites a later input."""
    branch, = parts(runtime.body("copy_words", "to from n", "Unit"), "block", 1)
    test, forward, reverse = parts(branch, "branch", 3)
    to, src, count, i, j = z3.Ints("to src count i j")
    region = z3.And(to >= 0, src >= 0, count >= 0, to+count <= MAX_WORDS, src+count <= MAX_WORDS)
    env = {"to": to, "from": src, "n": count, "i": i}
    direction = c.nat(test, env)
    c.prove("copy_words chooses a safe direction", region, direction == (to <= src), logic="QF_LIA")
    for name, path, body, offset in (("forward", direction, forward, i),
                                      ("backward", z3.Not(direction), reverse, count-1-i)):
        stmt, = parts(body, "block", 1)
        start, stop, item = loop(stmt, "i", 1)
        dest, fetch = write(item)
        domain = z3.And(region, path)
        c.prove(name+" copy visits precisely n words", domain,
                c.nat(start, env) == 0, c.nat(stop, env) == count, logic="QF_LIA")
        target = c.nat(dest, env)
        source = c.nat(read(fetch), env)
        active = z3.And(domain, 0 <= i, i < count)
        c.prove(name+" copy reads and writes matching positions", active,
                target == to+offset, source == src+offset, 0 <= offset, offset < count,
                z3.substitute(target, (i, offset)) == to+i, logic="QF_LIA")
        prior = z3.substitute(target, (i, j))
        c.prove(name+" copy preserves unread words and earlier results", z3.And(active, 0 <= j, j < i),
                prior != source, prior != target, logic="QF_LIA")


def field(index):
    """Address of a word in the eight-word map header."""
    if not 0 <= index < 8:
        raise ValueError("bad map header offset")
    return var("m") if not index else ("add", var("m"), number(index))


def check_trap(c, runtime):
    report, stop = parts(runtime.body("trap", [("why", "Bytes")], "Unit"), "block", 2)
    expect(call(report, "report_error", 2), (var("why"), number(0)))
    at = c.expr(read(value(stop, "stop")), {})
    limit = z3.BitVec("limit", BITS)
    c.prove("trap cannot return from its final read", z3.ULE(limit, MAX_WORDS), z3.UGE(at, limit))


def trap_guard(node):
    condition, body = parts(node, "branch", 2)
    stop, = parts(body, "block", 1)
    message, = call(stop, "trap", 1)
    parts(message, "string", 1)
    return condition


def check_dead(c, runtime):
    load, test = parts(runtime.body("map_dead", "m i", "Bool"), "block", 2)
    expect(read(value(load, "bits")), field(5))
    exists, bit = parts(test, "both", 2)
    bits, cell, i, room = words("bits cell i room")
    c.prove("map_dead skips the read without deletion bits", True,
            c.expr(exists, {"bits": bits}) == (bits != 0))
    masked, _, _ = parts(bit, "compare", 3)
    shifted, _, _ = parts(masked, "binary", 3)
    source, _, _ = parts(shifted, "binary", 3)
    offset = offset_of(c, read(source), "bits", {"i": i})
    domain = z3.And(z3.ULT(i, room), z3.ULE(room, MAX_ROOM))
    c.prove("map_dead reads a word of the deletion bitmap", domain,
            offset == z3.LShR(i, 6), z3.ULT(offset, z3.LShR(room+63, 6)))
    result = c.expr(bit, {source: cell, "i": i})
    c.prove("map_dead reads exactly the requested bit", domain,
            result == ((cell & (word(1) << (i & 63))) != 0))


def power_of_two(x):
    return z3.And(x != 0, x & (x-1) == 0)


def check_capacity(c, prefix):
    count, current, enough, present, new, stop = prefix
    expect(read(value(count, "used")), field(1))
    expect(read(value(current, "cap")), field(3))
    expect(read(value(present, "live")), field(0))
    cap, used, live = words("cap used live")
    env = {"cap": cap, "used": used, "live": live}
    capacity = z3.Or(cap == 0, z3.And(power_of_two(cap), between(cap, 2, MAX_ROOM+1)))
    domain = z3.And(capacity, z3.ULE(live, used), z3.ULE(used, cap))
    skip = c.expr(empty_return(enough), env)
    c.prove("map_room returns immediately exactly when space remains", domain, skip == (used != cap))
    room = c.expr(value(new, "room"), env)
    full = z3.And(domain, used == cap)
    too_large = c.expr(trap_guard(stop), {"room": room})
    c.prove("map_room starts at two and at most doubles a full allocation", full,
            z3.If(cap == 0, room == 2, z3.And(z3.UGE(room, cap), z3.ULE(room, cap*2))),
            too_large == z3.UGT(room, MAX_ROOM))
    c.prove("map_room keeps a power of two and leaves space for the next entry",
            z3.And(full, z3.Not(too_large)), power_of_two(room), between(room, 2, MAX_ROOM+1),
            z3.ULT(live, room), z3.ULE(used, room))
    c.prove("the capacity limit stops a doubling before allocation", z3.And(full, cap == MAX_ROOM),
            too_large == z3.UGE(live, MAX_ROOM//2))


def check_requests(c, step_load, to_load, from_load, releases):
    expect(call(value(step_load, "step"), "stride", 1), (var("m"),))
    expect(read(value(from_load, "from")), field(2))
    request, = call(value(to_load, "to"), "reuse", 1)
    entries, table, deleted = (call(node, "release", 2) for node in releases)
    expect(entries[0], var("from"))
    expect((read(table[0]), table[1]), (field(4), var("cap")))
    expect((read(deleted[0]), call(deleted[1], "dead_size", 1)), (field(5), (var("cap"),)))

    cap, step, room = z3.Ints("cap step room")
    # The current allocation fits an actual Words vector. We do not assume
    # that the larger request fits, even on the path that needs a new block.
    growth = z3.Or(z3.And(cap == 0, room == 2), z3.And(cap >= 2, cap <= room, room <= 2*cap))
    domain = z3.And(growth, room <= MAX_ROOM, 1 <= step, step <= 2*HALF, cap*step <= MAX_WORDS)
    env = {"cap": cap, "step": step, "room": room}
    amount = c.nat(request, env)
    released = c.nat(entries[1], env)
    c.prove("map_room requests a positive entry block within the free list range", domain,
            amount == room*step, amount > 0, amount <= 1 << 63,
            released == cap*step, released <= MAX_WORDS, logic="QF_NIA",
            witness={cap: 2, room: 4, step: 2})


def entry_start(c, node, base, index, goal, *, one_based=False):
    """Relate a multiplication in the runtime to a whole entry, without wrapping."""
    p, i, size, count, end = z3.Ints("p i step count end")
    region = z3.And(p >= 128, size >= 1, 0 <= i, i < count, count <= MAX_ROOM,
                    p+count*size <= end, end <= MASK)
    start = c.nat(node, {base: p, index: i+1 if one_based else i, "step": size})
    c.prove(goal, region, start == p+i*size, p <= start, start+size <= p+count*size,
            logic="QF_NIA", witness={p: 128, i: 1, size: 2, count: 2, end: 132})


def check_history(c, runtime):
    """Appending a record preserves the oldest link and all earlier successors."""
    body = runtime.body("map_history", "m used")
    save, previous, link, count, install, result = parts(body, "block", 6)
    length, = call(value(save, "log"), "alloc", 1)
    expect(read(value(previous, "prev")), field(7))
    expect(write(count), (("add", var("log"), number(1)), var("used")))
    expect(write(install), (field(7), var("log")))
    expect(result, var("log"))
    prev, log, used, other = z3.Ints("prev log used other")
    valid = z3.And(0 < used, used <= MAX_ROOM)
    c.prove("compaction reserves the history including the zero prefix", valid,
            c.nat(length, {"used": used}) == used+3, logic="QF_LIA")
    # log is freshly allocated above all older records. Its word at +2
    # is the zero prefix and is untouched by linking and compaction.
    domain = z3.And(valid, log >= 128, log+used+3 <= MAX_WORDS, 0 <= prev, prev < log)
    condition, first, later = parts(link, "branch", 3)
    env = {"log": log, "prev": prev}
    begin = c.nat(condition, env)
    c.prove("map_history distinguishes the first cleanup", domain, begin == (prev == 0), logic="QF_LIA")
    single, = parts(first, "block", 1)
    target, payload = write(single)
    c.prove("the first cleanup links to itself", z3.And(domain, begin),
            c.nat(target, env) == log, c.nat(payload, env) == log, logic="QF_LIA")

    save_first, attach = parts(later, "block", 2)
    destination, oldest = write(save_first)
    old_tail, added = write(attach)
    links = z3.Array("links", z3.IntSort(), z3.IntSort())
    a = c.nat(destination, env)
    b = c.nat(old_tail, env)
    stored = z3.Store(links, a, links[c.nat(read(oldest), env)])
    new = z3.Store(stored, b, c.nat(added, env))
    chain = z3.And(domain, 128 <= links[prev], links[prev] <= prev)
    c.prove("map_history keeps the first cleanup and links the previous tail forward", chain,
            a == log, b == prev, c.nat(read(oldest), env) == prev,
            new[log] == links[prev], new[prev] == log,
            z3.Implies(z3.And(other != prev, other != log), new[other] == links[other]),
            logic="QF_AUFLIA")


def check_compaction(c, sparse):
    save, zero, sweep = parts(sparse, "block", 3)
    expect(call(value(save, "log"), "map_history", 2), (var("m"), var("used")))
    lo, hi, conditional, record = loop(sweep, "i", 2)
    test, keep = parts(conditional, "branch", 2)
    dead, = parts(test, "negate", 1)
    expect(call(dead, "map_dead", 2), (var("m"), var("i")))
    move, bump = parts(keep, "block", 2)
    to, src, amount = call(move, "copy_words", 3)
    expect(amount, var("step"))
    entry_start(c, src, "from", "i", "compaction reads the next old entry")
    entry_start(c, to, "to", "n", "compaction writes the next retained entry")

    log, used, live, i, n = z3.Ints("log used live i n")
    domain = z3.And(0 <= live, live < used, used <= MAX_ROOM)
    env = {"used": used, "live": live, "i": i, "n": n, "log": log}
    c.prove("compaction starts at the empty prefix", domain,
            c.nat(value(zero, "n", "mutable"), {"used": used}) == 0,
            c.nat(lo, {"used": used}) == 0, c.nat(hi, {"used": used}) == used, logic="QF_LIA")
    # n counts retained entries before i. Among the remaining entries
    # exactly live-n are retained. Removing this one leaves at most
    # used-i-1 retained entries still to copy.
    retain = z3.Bool("retain")
    chosen = z3.If(retain, 1, 0)
    next_count = z3.If(retain, c.nat(value(bump, "n", "assign"), env), n)
    progress = z3.And(domain, 0 <= i, i < used, 0 <= n, n <= i,
                      chosen <= live-n, live-n-chosen <= used-i-1)
    c.prove("compaction keeps live entries in order and copies exactly the live count", progress,
            z3.Implies(retain, n < live), next_count == n+chosen,
            0 <= next_count, next_count <= i+1, next_count <= live, live-next_count <= used-i-1,
            z3.Implies(i+1 == used, next_count == live), logic="QF_LIA")
    at, data = write(record)
    env["n"] = next_count
    dest = c.nat(at, env)
    c.prove("compaction records every prefix count inside the history block",
            z3.And(progress, log >= 128, log+used+3 <= MAX_WORDS),
            dest == log+3+i, log+2 < dest, dest < log+used+3, c.nat(data, env) == n+chosen, logic="QF_LIA")


def check_move(c, branch):
    test, dense, sparse = parts(branch, "branch", 3)
    live, used, room, step = z3.Ints("live used room step")
    counts = z3.And(0 <= live, live <= used, used <= room, room <= MAX_ROOM)
    c.prove("map_room copies in bulk exactly when every entry is live", counts,
            c.nat(test, {"used": used, "live": live}) == (live == used), logic="QF_LIA")
    move, = parts(dense, "block", 1)
    to, src, size = call(move, "copy_words", 3)
    expect((to, src), (var("to"), var("from")))
    amount = c.nat(size, {"used": used, "step": step})
    c.prove("the bulk copy fits both allocations including a zero length",
            z3.And(counts, live == used, step > 0, room*step <= MAX_WORDS),
            amount == used*step, amount <= room*step, logic="QF_NIA",
            witness={live: 2, used: 2, room: 4, step: 2})
    check_compaction(c, sparse)


def check_install(c, stores, branch):
    room = z3.BitVec("room", BITS)
    valid = between(room, 2, MAX_ROOM+1)
    env = {"room": room}
    expected = (var("live"), var("to"), var("room"), None, number(0))
    for i, (store, want) in enumerate(zip(stores, expected, strict=True), 1):
        dest, expr = write(store)
        expect(dest, field(i))
        if i != 4:
            expect(expr, want)
            continue
        condition, allocate, absent = parts(expr, "branch", 3)
        request, = call(allocate, "reuse", 1)
        c.prove("map_room installs one table word per entry of capacity above eight", valid,
                c.expr(condition, env) == z3.UGT(room, 8),
                c.expr(request, env) == room, c.expr(absent, env) == 0)
    when, body = parts(branch, "branch", 2)
    c.prove("map_room reindexes exactly when it has a table", valid,
            c.expr(when, env) == z3.UGT(room, 8))
    walk, = parts(body, "block", 1)
    lo, hi, put = loop(walk, "i", 1)
    owner, hashed, entry = call(put, "map_enter", 3)
    m, source = call(hashed, "entry_hash", 2)
    expect((owner, m), (var("m"), var("m")))
    entry_start(c, source, "to", "i", "reindexing hashes the retained entry in its new location")
    i, live = words("i live")
    counts = z3.And(valid, z3.UGT(room, 8), z3.ULT(live, room))
    c.prove("reindexing visits all retained entries", counts, c.expr(lo, {}) == 0,
            c.expr(hi, {"live": live}) == live)
    ordinal = c.expr(entry, {"i": i})
    c.prove("reindexing inserts the matching one-based entry number", z3.And(counts, z3.ULT(i, live)),
            ordinal == i+1, z3.UGT(ordinal, 0), z3.ULE(ordinal, live))


def check_growth(c, runtime):
    """The order is significant. Copy before releasing, install before reindexing."""
    check_history(c, runtime)
    nodes = parts(runtime.body("map_room", "m", "Unit"), "block", 19)
    check_capacity(c, nodes[:6])
    check_requests(c, *nodes[6:9], nodes[10:13])
    check_move(c, nodes[9])
    check_install(c, nodes[13:18], nodes[18])
