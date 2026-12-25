"""Drop overflow checks that a proof made redundant."""

import re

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


def release_part(code):
    """Wrap the arithmetic in one part of a translation and restore the checks after it. Count them too."""
    calls = checks(code)
    used = [name for name in NAMES if name in calls]
    restore = "".join(f"#undef {name}\n" for name in used).encode()
    return aliases(used) + code + restore, len(calls)


# The compiler gives the body of each function a range of its own.
BODY = re.compile(rb"^SL_LOCAL [^\n;]*\b(slop_body_\w+)\([^\n]*\) \{$", re.M)


def bodies(code, parts, owners=None):
    """Find the ranges that hold one function body. Return its module and name with each."""
    for owner, first, last in parts:
        # A translated program can have tens of thousands of other ranges.
        names = BODY.findall(code[first:last]) if owners is None or owner in owners else ()
        if len(names) == 1:
            yield (owner, names[0]), first, last


def release_functions(code, parts, proved):
    """Drop the overflow checks from these functions and count them. All other C stays the same.

    Each function is a module number and the C name of its body.
    """
    pieces, pos, sites = [], 0, 0
    for name, first, last in bodies(code, parts, {owner for owner, _ in proved}):
        if name in proved:
            part, found = release_part(code[first:last])
            pieces += code[pos:first], part
            pos = last
            sites += found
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
