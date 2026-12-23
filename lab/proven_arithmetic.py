"""Drop overflow checks that a proof of the whole program made redundant."""

from .contracts import checked_arithmetic

HEADERS = b'#include "system.h"\n'
WORDS = ("i8", "i16", "i32", "i64", "isize", "u8", "u16", "u32", "u64")
USIZE = {"add": "add", "sub": "sub", "mul": "sl_mul"}


def aliases():
    """Wrap instead of assuming that overflow is impossible.

    A mistaken proof can then give a wrong number. It cannot give the C
    compiler undefined behavior, and every index check stays in place.
    """
    names = [(old, f"slop_int_usize_wrap_{op}") for op, old in USIZE.items()]
    names += [(f"slop_int_{word}_{op}", f"slop_int_{word}_wrap_{op}") for word in WORDS for op in USIZE]
    # A function-like macro leaves any other use of a short name alone.
    return "".join(f"#define {old}(a, b) {new}((a), (b))\n" for old, new in names).encode()


def release(code, program, *, keep=False):
    """Return the C and a report row for a fully verified native command.

    Libraries and partly verified programs have callers that never proved
    a precondition, so their drivers must not use this function.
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
    return code, {"sites": sites, "overflow_checks": "kept" if keep else "removed"}
