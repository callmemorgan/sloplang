"""Drop overflow checks that a proof made redundant."""

import re

from . import promises, versions
from .contracts import checked_arithmetic

WORDS = ("i8", "i16", "i32", "i64", "isize", "u8", "u16", "u32", "u64")
USIZE = {"add": "add", "sub": "sub", "mul": "sl_mul"}
NAMES = {old: f"slop_int_usize_wrap_{op}" for op, old in USIZE.items()}
NAMES.update({f"slop_int_{word}_{op}": f"slop_int_{word}_wrap_{op}" for word in WORDS for op in USIZE})


def aliases(names=NAMES):
    """Wrap instead of assuming that overflow is impossible.

    A mistaken proof can then give a wrong number. It cannot give the C
    compiler undefined behavior, and every index check stays in place.
    """
    # A function-like macro leaves any other use of a short name alone.
    return "".join(f"#define {old}(a, b) {NAMES[old]}((a), (b))\n" for old in names).encode()


def checks(code):
    """The overflow checks in a part of a translation. The C holds the measure of a while loop twice."""
    return [name for name in map(bytes.decode, versions.calls(code)) if name in NAMES]


# A while loop reads its measure before and after each pass.
MEASURE = re.compile(rb'^((?:size_t )?before = |require\()(.+?)(;| < before, "loop measure did not decrease"\);)$', re.M)
# It often has the form limit-i, with the limit in a temporary variable unless it is short.
DISTANCE = re.compile(rb"\((t_\d+) = (.+), sub\(\1, (v_[\w.]+)\)\)|sub\((\S+), (v_[\w.]+)\)")
CONSTANT = re.compile(rb"f_\w+|len|size_t|UINT64_C|add|sub|sl_mul|sl_usize_max|sl_argc")


def progress(function):
    """Test the progress of a while loop in a way that a C compiler can check in advance.

    If the limit never changes, limit-i falls exactly when i moves toward the
    limit and not past it. Without overflow checks, C compilers rarely see
    that the difference falls, but they do see that i rises. Both tests give
    the same answer for every number, even if a proof is wrong.
    """
    def fixed(name):
        if not name.startswith(b"v_"):
            return CONSTANT.fullmatch(name)
        # A type comes before the name in its declaration.
        return not re.search(rb"(?<!\w )\b%s\b[\w.]* = |&%s\b" % (name, name), function)

    def rises(line):
        if not (distance := DISTANCE.fullmatch(line[2])):
            return line[0]
        limit, i = distance[2] or distance[4], distance[3] or distance[5]
        if not all(map(fixed, re.findall(rb"[A-Za-z_]\w*", limit))):
            return line[0]
        return line[1] + i + line[3].replace(b" < before", b" - before - 1 < (%s) - before" % limit)

    return MEASURE.sub(rises, function)


def redirect(code, direct):
    """In one part of a translation, send calls to the functions in `direct` straight to another version."""
    called = [name for name in dict.fromkeys(versions.calls(code)) if name in direct]
    return b"".join([*(b"#define %s(...) %s(__VA_ARGS__)\n" % (name, direct[name]) for name in called), code,
                     *(b"#undef %s\n" % name for name in called)])


def release_part(code, direct=()):
    """Wrap the arithmetic in one part of a translation and restore the checks after it."""
    code = progress(code)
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


def release_functions(code, parts, proved, second=(), tests={}, loops={}):
    """Drop the overflow checks from these functions and count them. All other C stays the same.

    Each function is a module number and the C name of its body. A function in
    `second` keeps its checks and gets a second version without them. Only
    code without checks calls that one directly. `tests` has a C condition for
    the requires clauses of some functions. Any other call to such a function
    goes to the second version if the condition holds. `loops` says for each
    loop of a function if it could use SIMD. The function also gets a version
    for AVX2 if one of these has no overflow checks left. See versions.loops.
    """
    known = proved.union(second)
    found = list(bodies(code, parts))
    functions = [(key, code[first:last]) for key, first, last in found]
    unguarded = set(UNGUARDED.findall(code))
    cheap, indexing = versions.cheap(code, functions), versions.indexing(functions)
    simple = {key: any(simd and (key in known or not checks(loop))
                       for simd, loop in zip(loops[key], versions.loop_bodies(function)))
              for key, function in functions if key in loops}
    # A loop that calls such a function gains if both of them use AVX2.
    wide = versions.with_callers({key for key in simple if simple[key]},
                                 [(key, function) for key, function in functions if key in simple
                                  and (simple[key] or key in known or not checks(function))])

    def direct(prefix, keys):
        return {b"sl_" + versions.symbol(name): prefix + versions.symbol(name)
                for _, name in keys if name in unguarded}

    routes = direct(b"slop_proved_", second)
    routes_avx2 = {**routes, **direct(b"slop_avx2_", wide)}
    # Without a proof, a call has to test the requires clauses.
    open_avx2 = direct(b"slop_avx2_", wide.difference(second))
    pieces, declared, pos, sites = [], [], 0, 0
    for key, first, last in found:
        if key not in known and key not in wide:
            continue
        part, checked, avx2 = code[first:last], b"", b""
        if key in second:
            checked, part = part, versions.copy(part, b"slop_proved_")
            declared.append(versions.declare(part))
        # Any other function can have callers that break its requires clauses.
        if key in known and key in tests and (checked or key in indexing):
            if checked:
                checked = versions.hand_over(checked, part, tests[key])
            part = versions.rely(part, tests[key])
        if key in wide:
            part, avx2 = versions.for_avx2(part, cheap)
            declared.append(versions.when_avx2(versions.declare(avx2)))
            avx2 = release_part(avx2, routes_avx2) if key in known else redirect(avx2, open_avx2)
            avx2 = versions.when_avx2(avx2)
        if key in known:
            part = release_part(part, routes)
        pieces += code[pos:first], part, avx2, checked
        pos = last
        # A version can repeat the measure of a loop, so count the checks in the original.
        sites += len(checks(code[first:last])) * (key in proved)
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
        parts, definitions = program.data["module_map"]["parts"], program.data["definitions"]
        found = {name for name, _, _ in bodies(code, parts)}
        if found != {(item["file"], f"slop_body_{item['node'][5][4]}".encode())
                     for item in definitions if item["node"][0] == "function"}:
            raise ValueError("the C and the checked tree hold different functions")
        code, _ = release_functions(code, parts, found, tests=promises.conditions(program), loops=versions.loops(definitions))
    return code, row(sites, keep)


def row(sites, keep):
    return {"sites": sites, "overflow_checks": "kept" if keep else "removed"}
