"""Drop overflow checks that a proof made redundant."""

import re

from . import versions
from .contracts import checked_arithmetic

HEADERS = b'#include "system.h"\n'
WORDS = ("i8", "i16", "i32", "i64", "isize", "u8", "u16", "u32", "u64")
USIZE = {"add": "add", "sub": "sub", "mul": "sl_mul"}
NAMES = {old: f"slop_int_usize_wrap_{op}" for op, old in USIZE.items()}
NAMES.update({f"slop_int_{word}_{op}": f"slop_int_{word}_wrap_{op}" for word in WORDS for op in USIZE})
# Skip strings, which can hold text that looks like a call.
CALLS = re.compile(rf'"(?:[^"\\]|\\.)*"|\b({"|".join(NAMES)})\('.encode())


def aliases(names=NAMES):
    """Wrap instead of assuming that overflow is impossible.

    A mistaken proof can then give a wrong number. It cannot give the C
    compiler undefined behavior, and every index check stays in place.
    """
    # A function-like macro leaves any other use of a short name alone.
    return "".join(f"#define {old}(a, b) {NAMES[old]}((a), (b))\n" for old in names).encode()


def checks(code):
    """The overflow checks in a part of a translation. The C holds the measure of a while loop twice."""
    return [name.decode() for name in CALLS.findall(code) if name]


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


def release_part(code, second=()):
    """Wrap the arithmetic in one part of a translation and restore the checks after it. Count them too.

    A call to a function that has a second version goes there directly.
    """
    calls, code = checks(code), progress(code)
    used = [name for name in NAMES if name in checks(code)]
    direct = [name for name in dict.fromkeys(CALLED.findall(code)) if name in second]
    routes = b"".join(b"#define %s(...) %s(__VA_ARGS__)\n" % (name, second[name]) for name in direct)
    restore = b"".join(b"#undef %s\n" % name for name in (*map(str.encode, used), *direct))
    return aliases(used) + routes + code + restore, len(calls)


# The compiler gives the body of each function a range of its own.
BODY = re.compile(rb"^SL_LOCAL [^\n;]*\b(slop_body_\w+)\([^\n]*\) \{$", re.M)
CALLED = re.compile(rb'"(?:[^"\\]|\\.)*"|\b(sl_\w+)\(')


def bodies(code, parts, owners=None):
    """Find the ranges that hold one function body. Return its module and name with each."""
    for owner, first, last in parts:
        # A translated program can have tens of thousands of other ranges.
        names = BODY.findall(code[first:last]) if owners is None or owner in owners else ()
        if len(names) == 1:
            yield (owner, names[0]), first, last


def release_functions(code, parts, proved, second=(), tests={}):
    """Drop the overflow checks from these functions and count them. All other C stays the same.

    Each function is a module number and the C name of its body. A function in
    `second` keeps its checks and gets a second version without them. Only
    code without checks calls that one directly. `tests` has a C condition for
    the requires clauses of some functions. Any other call to such a function
    goes to the second version if the condition holds.
    """
    routes = {b"sl_" + versions.symbol(name): b"slop_proved_" + versions.symbol(name) for _, name in second}
    owners = {owner for owner, _ in (*proved, *second)}
    pieces, declared, pos, sites = [], [], 0, 0
    for key, first, last in bodies(code, parts, owners):
        if key not in proved and key not in second:
            continue
        part, checked = code[first:last], b""
        if key in second:
            checked, part = part, versions.copy(part, b"slop_proved_")
            declared.append(versions.declare(part))
        if key in tests and (checked or versions.indexes_parameter(part)):
            if checked:
                checked = versions.hand_over(checked, part, tests[key])
            part = versions.rely(part, tests[key])
        part, count = release_part(part, routes)
        pieces += code[pos:first], part, checked
        pos = last
        sites += count * (key in proved)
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
    if code.count(HEADERS) != 1:
        raise ValueError("expected one system header before the Slop definitions")
    sites = sum(1 for f in program.functions.values() for _ in checked_arithmetic(f.body))
    if keep:
        code = b"#define SLOP_KEEP_CHECKS 1\n" + code
    elif sites:
        # The runtime's own inline functions are already defined by now.
        code = code.replace(HEADERS, HEADERS + aliases())
    return code, row(sites, keep)


def row(sites, keep):
    return {"sites": sites, "overflow_checks": "kept" if keep else "removed"}
