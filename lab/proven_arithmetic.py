"""Drop overflow and loop progress checks that a proof made redundant."""

from bisect import bisect_right
from collections import defaultdict
import re

from . import promises, versions
from .contracts import checked_arithmetic

WORDS = ("i8", "i16", "i32", "i64", "isize", "u8", "u16", "u32", "u64")
USIZE = {"add": "add", "sub": "sub", "mul": "sl_mul"}
NAMES = {old: f"slop_int_usize_wrap_{op}" for op, old in USIZE.items()}
NAMES.update({f"slop_int_{word}_{op}": f"slop_int_{word}_wrap_{op}" for word in WORDS for op in USIZE})
SITE_ARITH, SITE_LOOP_BEFORE, SITE_LOOP_AFTER = 1, 2, 3
SITE_INDEX, SITE_SLICE, SITE_SET, SITE_POP, SITE_DIVREM = 4, 5, 6, 7, 8
PROVEN_SITES = {
    SITE_INDEX: {b"at": b"SL_AT_PROVEN", b"SL_VEC_AT": b"SL_VEC_AT_PROVEN"},
    SITE_SLICE: {b"slice": b"slop_slice_proven", b"slop_vec_slice": b"slop_vec_slice_proven"},
    SITE_SET: {b"SL_VEC_SET": b"SL_VEC_SET_PROVEN", b"SL_VEC_SET_PLAIN": b"SL_VEC_SET_PLAIN_PROVEN"},
    SITE_POP: {b"SL_VEC_POP": b"SL_VEC_POP_PROVEN"},
    SITE_DIVREM: {b"sl_div": b"sl_div_proven", b"sl_rem": b"sl_rem_proven"},
}
ALL_SITE_KINDS = (SITE_ARITH, SITE_LOOP_BEFORE, SITE_LOOP_AFTER, *PROVEN_SITES)
BEFORE_PREFIX = b"size_t before = "
AFTER_PREFIXES = tuple(b"if (entered) {\n" + op for op in (b"progress(", b"require(", b"SL_PROGRESS_PROVEN(", b"SL_RISE_PROVEN("))


def aliases(names=NAMES):
    """Wrap instead of assuming that overflow is impossible.

    A mistaken proof can then give a wrong number. It cannot give the C
    compiler undefined behavior, and every index check stays in place.
    """
    # A function-like macro leaves any other use of a short name alone.
    return "".join(f"#define {old}(a, b) {NAMES[old]}((a), (b))\n" for old in names).encode()


def checks(code):
    """The overflow checks in a part of a translation."""
    return [name for name in map(bytes.decode, versions.calls(code)) if name in NAMES]


def redirect(code, direct):
    """In one part of a translation, send calls to the functions in `direct` straight to another version."""
    called = [name for name in dict.fromkeys(versions.calls(code)) if name in direct]
    return b"".join([*(b"#define %s(...) %s(__VA_ARGS__)\n" % (name, direct[name]) for name in called), code,
                     *(b"#undef %s\n" % name for name in called)])


def release_part(code, direct=()):
    """Wrap the arithmetic in one part of a translation and restore the checks after it."""
    used = [name for name in NAMES if name in checks(code)]
    return aliases(used) + redirect(code, direct) + "".join(f"#undef {name}\n" for name in used).encode()


# The compiler gives the body of each function a range of its own.
BODY = re.compile(rb"^SL_LOCAL [^\n;]*\b(slop_body_\w+)\([^\n]*\) \{$", re.M)
# Other functions have a wrapper that limits recursion. No call may skip it.
UNGUARDED = re.compile(rb"^#define (slop_body_\w+) sl_\w+$", re.M)


def bodies(code, parts):
    """Find the ranges that hold one function body. Return its module and name with each."""
    for owner, first, last in parts:
        names = BODY.findall(code[first:last])
        if len(names) == 1:
            yield (owner, names[0]), first, last


def group_sites(code, found, site_map):
    """Validate compiler check sites and group them by function body with body-relative byte offsets."""
    grouped = {key: [] for key, _, _ in found}
    if not site_map:
        return grouped
    starts = [first for _, first, _ in found]
    for entry in site_map:
        if type(entry) is not list or len(entry) != 5 or any(type(x) is not int for x in entry):
            raise ValueError("invalid check site entry in module map")
        kind, s0, s1, c0, c1 = entry
        if kind not in ALL_SITE_KINDS or not 0 <= s0 <= s1 or not 0 <= c0 < c1 <= len(code):
            raise ValueError("invalid check site offsets in module map")
        slot = bisect_right(starts, c0) - 1
        if slot < 0:
            continue
        key, first, last = found[slot]
        if not (first <= c0 < c1 <= last):
            continue
        fragment = code[c0:c1]
        if kind == SITE_ARITH:
            if fragment.decode("ascii", "replace") not in NAMES or code[c1:c1 + 1] != b"(":
                raise ValueError("arithmetic check site does not match generated C")
        elif kind == SITE_LOOP_BEFORE:
            if not fragment.startswith(BEFORE_PREFIX) or not fragment.endswith(b";\n"):
                raise ValueError("loop entry site does not match generated C")
        elif kind == SITE_LOOP_AFTER:
            if not fragment.startswith(AFTER_PREFIXES) or not fragment.endswith(b");\n}\nprevious = before;\nentered = true;\n"):
                raise ValueError("loop progress site does not match generated C")
        elif fragment not in PROVEN_SITES[kind] or code[c1:c1 + 1] != b"(":
            raise ValueError("proved check site does not match generated C")
        grouped[key].append((kind, s0, s1, c0 - first, c1 - first))
    return grouped


def apply_edits(raw, edits):
    """Apply non-overlapping (start, end, replacement) edits to raw bytes."""
    if not edits:
        return raw
    ordered = sorted(edits, key=lambda item: (item[0], item[1]))
    prev_end = 0
    for start, end, _ in ordered:
        if not (prev_end <= start < end <= len(raw)):
            raise ValueError("overlapping or out-of-range check site edits")
        prev_end = end
    out = bytearray(raw)
    for start, end, replacement in reversed(ordered):
        out[start:end] = replacement
    return bytes(out)


def edit_body(raw, sites, *, is_full, allowed_arith=(), allowed_loops=(), allowed_after_loops=(),
              allowed_proven=None):
    """Drop proved loop progress, bounds, slice, set, pop, div/rem, and partial arithmetic checks."""
    befores, afters = defaultdict(list), defaultdict(list)
    for kind, s0, s1, r0, r1 in sites:
        if kind == SITE_LOOP_BEFORE:
            befores[s0, s1].append((r0, r1))
        elif kind == SITE_LOOP_AFTER:
            afters[s0, s1].append((r0, r1))
    loop_edits = []
    loop_deletes = []
    removed_loops = 0
    for span in sorted(befores):
        b_list, a_list = befores[span], afters.get(span, ())
        if not b_list or len(b_list) != len(a_list):
            continue
        if allowed_loops is True or span in allowed_loops:
            for r0, r1 in (*b_list, *a_list):
                loop_edits.append((r0, r1, b""))
                loop_deletes.append((r0, r1))
            removed_loops += len(b_list)
        elif span in allowed_after_loops:
            for r0, r1 in a_list:
                loop_edits.append((r0, r1, b"(void)before;\n"))
                loop_deletes.append((r0, r1))
            removed_loops += len(a_list)
    arith_edits = []
    removed_arith = 0
    if is_full:
        removed_arith = len(checks(raw))
    elif allowed_arith or loop_deletes:
        for kind, s0, s1, r0, r1 in sites:
            if kind != SITE_ARITH:
                continue
            if any(d0 <= r0 and r1 <= d1 for d0, d1 in loop_deletes):
                removed_arith += 1
            elif (s0, s1) in allowed_arith:
                arith_edits.append((r0, r1, NAMES[raw[r0:r1].decode()].encode()))
                removed_arith += 1
    proven_edits_all = []
    proven_edits_kept = []
    if allowed_proven:
        for kind, s0, s1, r0, r1 in sites:
            if kind not in PROVEN_SITES:
                continue
            allowed_kind = allowed_proven.get(kind)
            if not allowed_kind:
                continue
            if allowed_kind is True or (s0, s1) in allowed_kind:
                edit = (r0, r1, PROVEN_SITES[kind][raw[r0:r1]])
                proven_edits_all.append(edit)
                if not any(d0 <= r0 and r1 <= d1 for d0, d1 in loop_deletes):
                    proven_edits_kept.append(edit)
    with_arith = apply_edits(raw, [*arith_edits, *proven_edits_all])
    edited = apply_edits(raw, [*arith_edits, *proven_edits_kept, *loop_edits])
    return edited, with_arith, removed_arith, removed_loops


def release_functions(code, parts, proved, second=(), tests={}, loops={}, *,
                      site_map=(), partial_sites={}, progress_loops={}, progress_after_loops={},
                      proven_sites={}):
    """Drop proved overflow, loop progress, and bounds/division checks from these functions.

    Each function is a module number and the C name of its body. A function in
    `second` keeps its checks and gets a second version without them. Only
    code without checks calls that one directly. `tests` has a C condition for
    the requires clauses of some functions. Any other call to such a function
    goes to the second version if the condition holds. `partial_sites` maps a
    function not in `proved | second` to source spans `(start, end)` of proved
    arithmetic operations to replace individually. `progress_loops` maps a
    function to `True` or source spans `(measure_start, measure_end)` of proved
    while loops whose runtime progress checks can be dropped. `proven_sites`
    maps a function to `{site_kind: True | set_of_spans}` for proved index,
    slice, set, pop, and division/remainder checks. `loops` says for each loop
    of a function if it could use SIMD. The function also gets a version for
    AVX2 if one of these has no overflow checks left. See versions.loops.
    """
    known = proved.union(second)
    found = list(bodies(code, parts))
    grouped_sites = group_sites(code, found, site_map)
    edited_map, arith_map, partial_removed = {}, {}, {}
    full_partial = set()
    for key, first, last in found:
        raw = code[first:last]
        is_full = key in known
        allowed_arith = partial_sites.get(key, ())
        allowed_loops = progress_loops.get(key, ())
        allowed_after = progress_after_loops.get(key, ())
        allowed_proven = proven_sites.get(key)
        if not is_full and not allowed_arith and not allowed_loops and not allowed_after and not allowed_proven:
            continue
        edited, with_arith, removed_arith, _ = edit_body(
            raw, grouped_sites[key], is_full=is_full, allowed_arith=allowed_arith,
            allowed_loops=allowed_loops, allowed_after_loops=allowed_after,
            allowed_proven=allowed_proven)
        # If per-check elision proved every arithmetic check in the body, wrap the whole body consistently.
        total_here = len(checks(raw))
        if not is_full and total_here > 0 and removed_arith == total_here:
            edited, with_arith, _, _ = edit_body(
                raw, grouped_sites[key], is_full=True, allowed_loops=allowed_loops,
                allowed_after_loops=allowed_after, allowed_proven=allowed_proven)
            full_partial.add(key)
        edited_map[key] = edited
        arith_map[key] = with_arith
        if not is_full:
            partial_removed[key] = removed_arith
    wrapped = known | full_partial
    functions = [(key, edited_map.get(key, code[first:last])) for key, first, last in found]
    unguarded = set(UNGUARDED.findall(code))
    cheap, indexing = versions.cheap(code, functions), versions.indexing(functions)
    simple = {key: any(simd and (key in wrapped or not checks(loop))
                       for simd, loop in zip(loops[key], versions.loop_bodies(function)))
              for key, function in functions if key in loops}
    # A loop that calls such a function gains if both of them use AVX2.
    wide = versions.with_callers({key for key in simple if simple[key]},
                                 [(key, function) for key, function in functions if key in simple
                                  and (simple[key] or key in wrapped or not checks(function))])

    def direct(prefix, keys):
        return {b"sl_" + versions.symbol(name): prefix + versions.symbol(name)
                for _, name in keys if name in unguarded}

    routes = direct(b"slop_proved_", second)
    routes_avx2 = {**routes, **direct(b"slop_avx2_", wide)}
    # Without a proof, a call has to test the requires clauses.
    open_avx2 = direct(b"slop_avx2_", wide.difference(second))
    pieces, declared, pos, sites = [], [], 0, 0
    for key, first, last in found:
        if key not in wrapped and key not in wide and key not in edited_map:
            continue
        raw = code[first:last]
        part = edited_map.get(key, raw)
        with_arith = arith_map.get(key, raw)
        checked, avx2 = b"", b""
        if key in second:
            checked, part = raw, versions.copy(part, b"slop_proved_")
            declared.append(versions.declare(part))
        # Any other function can have callers that break its requires clauses.
        if key in known and key in tests and (checked or key in indexing):
            if checked:
                checked = versions.hand_over(checked, part, tests[key])
            part = versions.rely(part, tests[key])
        if key in wide:
            part, avx2 = versions.for_avx2(part, cheap, original=with_arith)
            declared.append(versions.when_avx2(versions.declare(avx2)))
            avx2 = release_part(avx2, routes_avx2 if key in known else open_avx2) if key in wrapped else redirect(avx2, open_avx2)
            avx2 = versions.when_avx2(avx2)
        if key in wrapped:
            part = release_part(part, routes if key in known else ())
        pieces += code[pos:first], part, avx2, checked
        pos = last
        # A version can repeat the measure of a loop, so count the checks in the original.
        if key in proved:
            sites += len(checks(raw))
        elif key in partial_removed:
            sites += partial_removed[key]
    if wide:
        declared.insert(0, b'#include "versions.h"\n')
    # The C declares every type and function before the first body.
    pieces[1:1] = declared
    return b"".join([*pieces, code[pos:]]), sites


def release(code, program, *, keep=False):
    """Return the C and a report row for a fully verified native command.

    Libraries have callers that never proved a precondition, so their
    drivers must not use this function. Partly verified programs can only
    release the functions that a proof covers. See release_functions.
    """
    main = program.functions.get("main")
    if main is None or main.pre:
        raise ValueError("expected a complete verified command")
    sites = sum(1 for f in program.functions.values() for _ in checked_arithmetic(f.body))
    if keep:
        code = b"#define SLOP_KEEP_CHECKS 1\n" + code
    else:
        mapping = program.data["module_map"]
        parts, definitions = mapping["parts"], program.data["definitions"]
        found = {name for name, _, _ in bodies(code, parts)}
        if found != {(item["file"], f"slop_body_{item['node'][5][4]}".encode())
                     for item in definitions if item["node"][0] == "function"}:
            raise ValueError("the C and the checked tree hold different functions")
        code, _ = release_functions(
            code, parts, found, tests=promises.conditions(program), loops=versions.loops(definitions),
            site_map=mapping.get("sites", ()), progress_loops=dict.fromkeys(found, True))
    return code, row(sites, keep)


def row(sites, keep):
    return {"sites": sites, "overflow_checks": "kept" if keep else "removed"}
