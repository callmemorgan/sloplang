"""Check the translated TypeScript runtime's bytes and maps on a 64-bit heap."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess

import z3

from lab.focus_proof import Failure
from lab.ts_bytes import check_bytes
from lab.ts_growth import check_copy, check_dead, check_growth, check_reuse, check_trap, size_class_facts, trap_guard
from lab.ts_iteration import check_iteration
from lab.ts_lookup import check_lookup, returned
from lab.ts_probes import check_probes
from lab.ts_slices import check_elements
from lab.ts_heap import (BITS, HALF, MASK, MAX_ROOM, MAX_WORDS, OPTIONS, RUNTIME, WORD_HELPERS,
                         Checks, Runtime, between, block, call, check_words, empty_return, expect, inside,
                         loop, number, offset_of, parts, read, value, var, word, words, write)


def check_clear(c, runtime):
    """A range loop writes just its current word. Its end is exclusive."""
    body = runtime.body("clear_frame", "at n")
    head, result = parts(body, "block", 2)
    start, stop, statement = loop(head, "i", 1)
    target, item = write(statement)
    at, size, i, limit = words("at size i limit")
    env = {"at": at, "n": size, "i": i}
    region = z3.Or(size == 0, block(at, size, limit))
    lo, hi = c.expr(start, env), c.expr(stop, env)
    c.prove("clear_frame range", region, lo == at, hi == at+size, c.expr(result, env) == at)
    c.prove("clear_frame write", z3.And(region, between(i, lo, hi)),
            c.expr(target, env) == i, c.expr(item, env) == 0, inside(i, at, size),
            z3.ULT(i, limit), z3.UGT(i+1, i))


def size_class(c, runtime):
    """Unroll the fixed loop, keeping the break guard from the source."""
    body = runtime.body("size_class", "n", pure=True)
    init, steps, result = parts(body, "block", 3)
    lo, hi, branch, update = loop(steps, "i", 2)
    test, stop = parts(branch, "branch", 2)
    expect(stop, ("block", ("break",)))
    expect((lo, hi), (number(0), number(63)))
    n = z3.BitVec("n", BITS)
    current = c.expr(value(init, "c", "mutable"), {"n": n})
    active = z3.BoolVal(True)
    for i in range(63):
        env = {"i": word(i), "c": current, "n": n}
        active = z3.And(active, z3.Not(c.expr(test, env)))
        current = z3.If(active, c.expr(value(update, "c", "assign"), env), current)
    bucket = z3.simplify(c.expr(result, {"c": current, "n": n}))
    # Class 0 contains 0 and 1. Class i>0 is [2^i, 2^(i+1)).
    c.prove("size_class covers every word", True, size_class_facts(n, bucket))
    return lambda size: z3.substitute(bucket, (n, size))


def check_release(c, runtime, classify):
    body = runtime.body("release", "p n", "Unit")
    branch, = parts(body, "block", 1)
    test, yes = parts(branch, "branch", 2)
    slot, save, link = parts(yes, "block", 3)
    base, size, limit, shared = words("base size limit shared")
    # Word 39 is 0, or where the part that copies share starts.
    env = {"p": base, "n": size, ("call", "heap_get", ("field", "self", "h"), number(39)): shared}
    active = c.expr(test, env)
    c.prove("release skips nil, single words and what copies found in place", True,
            active == z3.And(base != 0, z3.UGT(base, shared), z3.UGT(size, 1)))
    which = classify(size)
    env[("call", "size_class", var("n"))] = which
    index = c.expr(value(slot, "list"), env)
    env["list"] = index
    store, old = write(save)
    head, new = write(link)
    c.prove("release writes the block head and its own list", z3.And(active, block(base, size, limit)),
            index == 64+which, between(index, 64, 128), z3.ULT(index, limit),
            c.expr(store, env) == base, c.expr(read(old), env) == index,
            c.expr(head, env) == index, c.expr(new, env) == base)


def check_alloc(c, runtime):
    """Every successful reservation fits, even for a machine-sized request."""
    p, n, limit = z3.Ints("base n limit")
    for name, local, cursor, length in (
        ("alloc", "p", 1, ("call", "heap_get", ("field", "self", "h"), number(38))),
        ("enter_frame", "frame", 60, ("call", "heap_get", ("field", "self", "h"), number(61))),
    ):
        fetch, guard, save, result = parts(runtime.body(name, "n"), "block", 4)
        expect(read(value(fetch, local)), number(cursor))
        if name == "alloc":
            # Only next_part can go beyond the current part.
            test, more = parts(guard, "branch", 2)
            expect(more, ("block", ("return", ("call", "next_part", var("n")))))
        else:
            test = trap_guard(guard)
        condition, = parts(test, "negate", 1)
        at, count, end = call(condition, "fits_range", 3)
        env = {local: p, "n": n, length: limit}
        # The imported Slop proof establishes this equation on the
        # mathematical sum for all arguments, even when p+n would trap.
        fits = c.nat(at, env) + c.nat(count, env) <= c.nat(end, env)
        valid = z3.And(128 <= p, p <= MAX_WORDS, 128 <= limit, limit <= MAX_WORDS, 0 <= n, n <= MASK)
        c.prove(name+" stops before changing the cursor exactly when the request does not fit",
                valid, fits == (p+n <= limit), logic="QF_LIA")
        target, bump = write(save)
        updated = c.nat(bump, env)
        c.prove(name+" returns the previous cursor and advances within the limit", z3.And(valid, fits),
                c.nat(target, env) == cursor, c.nat(result, env) == p,
                updated == p+n, p <= updated, updated <= limit, logic="QF_LIA")
    check_parts(c, runtime)
    target, frame = write(runtime.body("leave_frame", "frame", "Unit"))
    c.prove("leave_frame restores the saved frame pointer",
            z3.And(128 <= p, p <= limit, limit <= MAX_WORDS),
            c.nat(target, {}) == 60, c.nat(frame, {"frame": p}) == p, logic="QF_LIA")


def check_parts(c, runtime):
    """A part from heap_part belongs to one copy. It has to hold the request."""
    p, n, limit = z3.Ints("base n limit")
    guard, choice, fetch, save, bound, result = parts(runtime.body("next_part", "n"), "block", 6)
    expect(trap_guard(guard), ("compare", ("call", "heap_get", ("field", "self", "h"), number(39)), "==", number(0)))
    heap, amount = call(value(fetch, "p"), "heap_part", 2)
    expect(heap, ("field", "self", "h"))
    # Any share gives a part that is large enough. The sizes must be nonzero
    # multiples of 2 MB, or two parts could have a large page in common.
    share = z3.Int("share")
    asked, share_of = call(value(choice, "size"), "part_size", 2)
    expect(asked, var("n"))
    least, whole = parts(runtime.body("part_size", "n share"), "block", 2)
    env = {"n": n, "share": share}
    env["usual"] = c.nat(value(least, "usual"), env)
    size = c.nat(whole, env)
    env["size"] = size
    # A larger request stops at the sum, which Slop checks.
    c.prove("next_part takes at least what was asked for", z3.And(0 <= n, n+262143 <= MASK, 0 <= share, share <= MASK),
            c.nat(amount, env) == size, size >= n, size > 0, size % 262144 == 0, logic="QF_LIA")
    # sl_heap_part stops unless all of its words are inside the heap.
    env["p"] = p
    (at, top), (index, end) = write(save), write(bound)
    c.prove("next_part gives the start of the part and keeps the rest of it",
            z3.And(128 <= p, 0 <= n, n+262143 <= MASK, 0 <= share, share <= MASK, p+size <= limit, limit <= MAX_WORDS),
            c.nat(at, env) == 1, c.nat(index, env) == 38, c.nat(result, env) == p,
            c.nat(top, env) == p+n, c.nat(end, env) == p+size, p+n <= p+size, logic="QF_LIA")


def check_layout(c, runtime):
    """Relate initialization, both decoders and the stride used by growth."""
    alloc, store, result = parts(runtime.body("new_map", "k v"), "block", 3)
    count, = call(value(alloc, "m"), "alloc", 1)
    index, packed = write(store)
    m, k, v, limit = words("m k v limit")
    env = {"m": m, "k": k, "v": v}
    domain = z3.And(z3.ULE(k, HALF), z3.ULE(v, HALF), block(m, 8, limit))
    address = c.expr(index, env)
    c.prove("new_map reserves eight words", domain, c.expr(count, {}) == 8, address == m+6,
            inside(address, m, 8), c.expr(result, env) == m)
    data = c.expr(packed, env)
    decoders = {}
    for name in ("key_size", "value_size"):
        expression = runtime.body(name, "m")
        source, _, _ = parts(expression, "binary", 3)
        expect(read(source), ("add", var("m"), number(6)))
        decoders[("call", name, var("m"))] = c.expr(expression, {source: data})
    key, payload = decoders.values()
    step = c.expr(runtime.body("stride", "m"), decoders)
    c.prove("new_map encodes both widths including empty entries", domain,
            key == k, payload == z3.If(k+v == 0, word(1), v),
            step == key+payload, z3.UGT(step, 0), z3.ULE(step, 2*HALF))


def check_address(c):
    """A checked offset into an allocated block gives a valid usize address.

    Prove the final addition once over the integers. Each use below checks
    the actual base operand and proves the offset in unsigned word arithmetic.
    """
    base, size, offset, limit = z3.Ints("base size offset limit")
    region = z3.And(base >= 128, 0 <= offset, offset < size, base+size <= limit, limit < 1 << BITS)
    at = base+offset
    c.prove("a block offset gives a valid word address", region,
            base <= at, at < base+size, at < limit, at < 1 << BITS, logic="QF_LIA")


def check_table(c, runtime):
    """The two 32-bit halves have independent values and one shared address."""
    slot, room, cell = words("slot room cell")
    env = {"slot": slot}
    domain = z3.And(z3.ULE(room, MAX_ROOM), z3.ULT(slot, room*2))
    operation = runtime.body("table_get", "table slot")
    shifted, _, _ = parts(operation, "binary", 3)
    fetch, _, _ = parts(shifted, "binary", 3)
    offset = offset_of(c, read(fetch), "table", env)
    c.prove("table_get stays in the table", domain, offset == z3.LShR(slot, 1), z3.ULT(offset, room))
    found = c.expr(operation, {**env, fetch: cell})
    c.prove("table_get reads just the chosen half", True, found == half(cell, slot))


def half(cell, slot):
    return z3.If(slot & 1 == 0, cell & HALF, z3.LShR(cell, 32))


def table_step(c, env, init, head, at, store, update, *, hashed, inserting):
    """Induct on an arbitrary probe, whether or not an empty slot exists."""
    name = "map_enter" if inserting else "map_empty"
    room, table = env["room"], env["table"]
    slot, cell, limit = words("slot cell limit")
    slots = room*2
    domain = z3.And(z3.UGT(room, 8), z3.ULE(room, MAX_ROOM), block(table, room, limit))
    start = c.expr(init, env)
    c.prove(name+" first probe", domain, z3.ULT(start, slots), start == (hashed & (slots-1)))
    env = {**env, "slot": slot}
    # Either exit reaches the write in map_enter. The loop starts in
    # bounds and every iteration that continues preserves those bounds.
    test, end = parts(head, "branch", 2)
    expect(end, ("block", ("break",)))
    selected = ("call", "table_get", var("table"), var("slot"))
    empty = c.expr(test, {selected: half(cell, slot)})
    c.prove(name+" stops at an empty slot", True, empty == (half(cell, slot) == 0))
    active = z3.And(domain, z3.ULT(slot, slots))
    following = c.expr(value(update, "slot", "assign"), env)
    c.prove(name+" next probe", active, z3.ULT(following, slots),
            following == ((slot+1) & (slots-1)))
    offset = offset_of(c, value(at, "at"), "table", {"slot": slot})
    target, change = write(store)
    old, _, _ = parts(change, "binary", 3)
    expect((target, read(old)), (var("at"), var("at")))
    c.prove(name+" updates only the selected word", active,
            offset == z3.LShR(slot, 1), z3.ULT(offset, room))
    updated = c.expr(change, {**env, old: cell})
    other = slot ^ 1
    c.prove(name+" preserves the neighboring slot",
            z3.ULE(env["e"], MAX_ROOM) if inserting else True,
            half(updated, other) == half(cell, other))
    if inserting:
        c.prove(name+" stores the entry in an empty slot",
                z3.And(empty, between(env["e"], 1, MAX_ROOM+1)), half(updated, slot) == env["e"])
    else:
        c.prove(name+" clears the selected slot", True, half(updated, slot) == 0)


def check_enter(c, runtime):
    entry = runtime.body("map_enter", "m hash e", "Unit")
    fetch, skip, mask, initial, walk, at, put = parts(entry, "block", 7)
    m, table, room, limit, hashed, entry_id = words("m table room limit hash e")
    header = block(m, 8, limit)
    env = {"m": m, "hash": hashed, "e": entry_id, "table": table, "room": room}
    c.prove("map_enter locates the table", header,
            c.expr(read(value(fetch, "table")), {"m": m}) == m+4,
            c.expr(empty_return(skip), {"table": table}) == (table == 0))
    room_load = ("call", "heap_get", ("field", "self", "h"), ("add", var("m"), number(3)))
    env["mask"] = c.expr(value(mask, "mask"), {room_load: room})
    lo, hi, stop, step = loop(walk, "i", 2)
    domain = z3.And(z3.UGT(room, 8), z3.ULE(room, MAX_ROOM))
    c.prove("map_enter probe count", domain,
            env["mask"] == room*2-1, c.expr(lo, env) == 0, c.expr(hi, env) == room*2)
    table_step(c, env, value(initial, "slot", "mutable"), stop, at, put, step, hashed=hashed, inserting=True)


def check_hash_reads(c, runtime):
    """A read-only hash gives equal results for keys with the same words."""
    p, n, i, limit, x = words("p n i limit x")
    body = runtime.body("mixed", "x", pure=True)
    mix, finish = parts(body, "block", 2)
    y = c.expr(value(mix, "y"), {"x": x})
    result = c.expr(finish, {"x": x, "y": y})
    c.prove("mixed uses defined word operations", True, z3.is_bv(result) and result.size() == BITS)

    # Insertion hashes a stored pair with hash_words and lookup calls
    # pair_hash with the two words of its key, so both must agree.
    expect(runtime.body("pair_hash", "a b", pure=True),
           ("call", "mixed", ("binary", ("binary", var("a"), "*%", number(14181476777654086739)), "+%", var("b"))))
    two, init, walk, end = parts(runtime.body("hash_words", "p n"), "block", 4)
    test, result_of_two = returned(two)
    expect(test, ("compare", var("n"), "==", number(2)))
    first, second = call(result_of_two, "pair_hash", 2)
    expect(read(first), var("p"))
    c.prove("hash_words reads both words of a pair", True, offset_of(c, read(second), "p", {}) == 1)
    expect(value(init, "h", "mutable"), var("n"))
    expect(end, var("h"))
    lo, hi, update = loop(walk, "i", 1)
    expect((lo, hi), (number(0), var("n")))
    item, = call(value(update, "h", "assign"), "mixed", 1)
    previous, op, fetch = parts(item, "binary", 3)
    expect((previous, op), (var("h"), "^"))
    offset = offset_of(c, read(fetch), "p", {"i": i, "n": n})
    c.prove("hash_words reads only the key", z3.And(z3.ULE(n, HALF), z3.ULT(i, n)),
            offset == i, z3.ULT(offset, n), z3.UGT(i+1, i))

    # Both runs start at n. The matched loop folds the same mixed call
    # over the words in order, so equal prefixes have equal accumulators.
    a, b, u, v = words("prior_a prior_b key_a key_b")
    left = z3.substitute(result, (x, a ^ u))
    right = z3.substitute(result, (x, b ^ v))
    c.prove("equal key prefixes keep identical hashes", z3.And(a == b, u == v), left == right)

    size, branch = parts(runtime.body("entry_hash", "m p"), "block", 2)
    expect(value(size, "size"), ("call", "key_size", var("m")))
    one, short, wide = parts(branch, "branch", 3)
    expect(one, ("compare", var("size"), "==", number(1)))
    fetch, = call(short, "mixed", 1)
    expect(read(fetch), var("p"))
    expect(call(wide, "hash_words", 2), (var("p"), var("size")))
    c.prove("one-word key read", block(p, 1, limit), z3.ULT(p, limit))


def check_entry(c, runtime):
    """Prove the multiplication and both additions before reducing to words."""
    a, b = parts(runtime.body("map_entry", "m e"), "add", 2)
    expect(read(a), ("add", var("m"), number(2)))
    expect(b, ("binary", ("sub", var("e"), number(1)), "*", ("call", "stride", var("m"))))
    base, e, step, room, key, size = z3.Ints("base e step room key size")
    domain = z3.And(base >= 128, 1 <= e, e <= room, room <= MAX_ROOM,
                    step > 0, 0 <= key, key <= step, base + room*step <= size, size <= (1 << BITS)-1)
    at = base + (e-1)*step
    c.prove("map_entry and its key fit in the entries block", domain,
            e-1 >= 0, at >= base, at+key <= at+step, at+step <= base+room*step, at+step <= size,
            logic="QF_NIA", witness={base: 128, e: 2, step: 2, room: 2, key: 1, size: 132})


def check_dead_size(c, runtime):
    room, i = words("room i")
    size = c.expr(runtime.body("dead_size", "room", pure=True), {"room": room})
    domain = z3.ULE(room, MAX_ROOM)
    c.prove("dead_size rounds up to whole words", domain,
            size == z3.LShR(room+63, 6), (size == 0) == (room == 0), z3.ULE(size, 1 << 25))
    c.prove("each deletion bit fits", z3.And(domain, z3.ULT(i, room)), z3.ULT(z3.LShR(i, 6), size))


def check_empty(c, runtime):
    stmt = parts(runtime.body("map_empty", "m", "Unit"), "block", 10)
    nil, used_load, unused, capacity, table_load, branch, release, reset, live, count = stmt
    m, limit, used, room, table, i, hashed = words("m limit used room table i hash")
    env = {"m": m}
    c.prove("nil map returns before any access", True, c.expr(empty_return(nil), env) == (m == 0))
    header = block(m, 8, limit)
    address = c.expr(read(value(used_load, "used")), env)
    env["used"] = used
    c.prove("map_empty returns on no entries", header, address == m+1,
            c.expr(empty_return(unused), env) == (used == 0))
    cap_at = c.expr(read(value(capacity, "room")), env)
    table_at = c.expr(read(value(table_load, "table")), env)
    c.prove("map_empty reads capacity and table", header, cap_at == m+3, table_at == m+4)
    env.update(room=room, table=table)
    test, dense, rest = parts(branch, "branch", 3)
    if rest[0] == "branch":
        when, sparse = parts(rest, "branch", 2)
        condition = c.expr(when, env)
    else:
        # An unconditional else must also pass the no-table proof.
        condition, sparse = z3.BoolVal(True), rest
    whole = c.expr(test, env)
    few = z3.And(z3.Not(whole), condition)
    nonempty = z3.And(z3.UGT(used, 0), z3.ULE(used, room), between(room, 2, MAX_ROOM+1),
                      (table != 0) == z3.UGT(room, 8))
    # Charge arithmetic in the guards to both table representations.
    c.prove("small maps never touch a missing table", nonempty,
            z3.Implies(table == 0, z3.And(z3.Not(whole), z3.Not(few))))
    c.prove("map_empty selects one clearing path", z3.And(nonempty, table != 0),
            whole == z3.UGT(used, z3.LShR(room, 3)), few == z3.Not(whole))

    clear, = parts(dense, "block", 1)
    start, amount = call(value(clear, "done"), "clear_frame", 2)
    region = z3.And(nonempty, block(table, room, limit))
    c.prove("dense clear covers exactly the table", z3.And(region, whole),
            c.expr(start, env) == table, c.expr(amount, env) == room)

    outer, = parts(sparse, "block", 1)
    lo, hi, slot, inner = loop(outer, "i", 2)
    first, last, stop, at, put, update = loop(inner, "turn", 4)
    init = value(slot, "slot", "mutable")
    source, _, _ = parts(init, "binary", 3)
    owner, site = call(source, "entry_hash", 2)
    location, ordinal = call(site, "map_entry", 2)
    expect((owner, location), (var("m"), var("m")))
    c.prove("sparse clear visits the used entries", z3.And(region, few),
            c.expr(lo, env) == 0, c.expr(hi, env) == used)
    env["i"] = i
    e = c.expr(ordinal, env)
    c.prove("sparse clear hashes an existing entry", z3.And(region, few, z3.ULT(i, used)),
            e == i+1, between(e, 1, used+1), z3.ULE(e, room))
    env[source] = hashed
    c.prove("sparse clear has a bounded probe loop", z3.And(region, few),
            c.expr(first, env) == 0, c.expr(last, env) == room*2)
    table_step(c, env, init, stop, at, put, update, hashed=hashed, inserting=False)

    pointer, length = call(release, "release", 2)
    expect(call(length, "dead_size", 1), (var("room"),))
    c.prove("map_empty releases only the deletion bits", header,
            c.expr(read(pointer), env) == m+5)
    for operation, field in ((reset, 5), (live, 0), (count, 1)):
        target, data = write(operation)
        index = c.expr(target, env)
        c.prove(f"map_empty resets header field {field}", header,
                index == m+field, inside(index, m, 8), c.expr(data, env) == 0)


def check_bodies(runtime):
    c = Checks()
    check_alloc(c, runtime)
    check_clear(c, runtime)
    classify = size_class(c, runtime)
    check_release(c, runtime, classify)
    check_reuse(c, runtime)
    check_copy(c, runtime)
    check_bytes(c, runtime)
    check_elements(c, runtime)
    check_layout(c, runtime)
    check_address(c)
    check_table(c, runtime)
    check_enter(c, runtime)
    check_entry(c, runtime)
    check_hash_reads(c, runtime)
    check_dead_size(c, runtime)
    check_dead(c, runtime)
    check_trap(c, runtime)
    check_growth(c, runtime)
    check_empty(c, runtime)
    check_lookup(c, runtime)
    check_probes(c)
    check_iteration(c, runtime)
    return c.finish()


def verify(compiler=None, *, translated=None):
    """Prove the helper bodies and optionally check a generated runtime prefix."""
    data = RUNTIME.read_bytes()
    check_words()
    runtime = Runtime(data, compiler)
    goals = check_bodies(runtime)
    unit = runtime.check_unit()
    if translated is not None:
        # A multi-million-line translation need not be loaded to check
        # its embedded library. Make no claims about the generated suffix.
        with translated.open("rb") as stream:
            if not data.endswith(b"\n") or stream.read(len(data)) != data:
                raise ValueError("the translated file does not start with the checked runtime")
        unit["runtime_prefix_bytes"] = len(data)
    if RUNTIME.read_bytes() != data:
        raise ValueError("Slop runtime changed during verification")
    check_words()
    return {
        "proved": "heap and frame limits, packed bytes, slices of whole words, map layout, growth, reuse, word-key lookup, insertion, deletion, clearing and iteration",
        "usize_bits": BITS, "runtime_sha256": sha256(data).hexdigest(),
        "word_helpers_sha256": WORD_HELPERS, **unit, "goals": goals,
        "solver": {"z3": z3.get_version_string(), "logics": ["QF_BV", "QF_LIA", "QF_NIA", "QF_AUFLIA", "QF_UFBV", "QF_UFLIA"], **OPTIONS},
        "requires": [
            "A 64-bit WordHeap of at most 2^60-1 words with 128 reserved words.",
            "Live blocks, free blocks and the untouched zero-filled tail are disjoint.",
            "Each free list links blocks of its size class. No block is linked twice.",
            "The capacity of a slice fits inside a live block or takes no words. Text lies outside the heap.",
            "Both positions of a swap lie inside the slice. A slice never grows by a negative count.",
            "The eight-word header, entry storage and any table and deletion bits fit their allocations.",
            "Key and value widths fit 32 bits with a positive stride.",
            "Capacity is zero or a power of two from 2 to 2^31.",
            "Live keys are unique by word equality. Width one uses scalar calls, other widths use wide calls.",
            "Wide key storage stays readable and separate from map writes. Each operation has one writer.",
            "Deletion takes a current lookup result. Unused deletion bits are zero.",
            "Insertion uses the stored key's hash, a fresh entry number and space for it.",
            "Used count is at most capacity. The live count agrees with the deletion bits.",
            "The table has one word per entry of capacity above eight, and is absent otherwise.",
            "Each used entry, even a deleted one, has one slot and no vacancy on its path from its hash.",
            "All other slots are empty. A rebuild starts with a zeroed table.",
            "Saved cursors refer to this map. Its cleanup records follow allocation order and remain live.",
        ],
        "assumes": [
            "The native parser, the proof rules for the selected Slop operations and Z3.",
            "The reviewed assertion, allocation and word access helpers. Initial word storage must exist.",
            "The reviewed operations that share a heap give each part of it to one copy.",
            "Pushing to a buffer adds one byte at its end.",
            "The heap cursor and frame bounds delimit valid, disjoint regions. Frames are released in order.",
        ],
        "unproved": [
            "Whether every caller establishes the layout and maintains the lists. Requests can exhaust memory.",
            "Go key encoding and equality, loop bodies, their termination and concurrent access.",
            "The rest of the translation, code generation and machine code.",
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--compiler")
    parser.add_argument("--translated", type=Path, help="also match the runtime prefix in generated Slop")
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.compiler, translated=args.translated), indent=2))
    except (Failure, ValueError, OSError, RuntimeError, subprocess.SubprocessError, z3.Z3Exception) as exc:
        parser.exit(1, str(exc)+"\n")
