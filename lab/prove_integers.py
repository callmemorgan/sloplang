#!/usr/bin/env python3
"""Prove the arithmetic guards and overflow modes in a hand model of bootstrap/integers.h."""

import json
import sys
from hashlib import sha256
from pathlib import Path

import z3

if __spec__ is None:  # Direct script invocation from outside the checkout.
    from prove_range import OPTIONS, Proof
else:
    from lab.prove_range import OPTIONS, Proof

ROOT = Path(__file__).resolve().parents[1]
HELPERS = "e95d8ed32a68364495d9f778fee8eae74c82c38ca2571f67659f527db1b5e4c1"


def source_digest():
    # Pin the helper definitions and all macro instantiations, excluding output.
    source = (ROOT / "bootstrap/integers.h").read_bytes().replace(b"\r\n", b"\n")
    end = b"#undef SLOP_UNSIGNED_INT\n"
    if source.count(end) != 1:
        raise ValueError("review missing or duplicate integer helper boundary")
    return sha256(source[:source.index(end) + len(end)]).hexdigest()


def fits(x, lo, hi):
    return z3.And(lo <= x, x <= hi)


def truncation(n, d, q, r):
    # Mathematical C11 quotient and remainder for d != 0. Leave q unbounded
    # so MIN / -1 has a mathematical result even though C must not evaluate it.
    return z3.And(d != 0, n == q * d + r, z3.If(n < 0, r <= 0, r >= 0),
                  z3.If(d > 0, z3.And(-d < r, r < d), z3.And(d < r, r < -d)))


def signed_add(a, b, lo, hi):
    limit = z3.If(b > 0, hi - b, lo - b)
    return limit, z3.If(b > 0, a <= limit, a >= limit)


def signed_sub(a, b, lo, hi):
    limit = z3.If(b > 0, lo + b, hi + b)
    return limit, z3.If(b > 0, a >= limit, a <= limit)


def mul_threshold(a, b, lo, hi):
    # Only the selected division runs, and neither branch runs when a == 0.
    numerator = z3.If(a > 0, z3.If(b > 0, hi, lo), z3.If(b > 0, lo, hi))
    return numerator, z3.If(b > 0, b, a)


def signed_mul(a, b, q):
    return z3.And(z3.Implies(a > 0, z3.If(b > 0, a <= q, b >= q)),
                  z3.Implies(a < 0, z3.If(b > 0, a >= q, b >= q)))


def signed_div_rem(a, b, lo):
    return z3.And(b != 0, z3.Or(a != lo, b != -1))


def check_signed():
    p = Proof("QF_NIA")
    a, b, hi, q, r = z3.Ints("a b hi q r")
    lo = -hi - 1
    inputs = z3.And(hi > 0, fits(a, lo, hi), fits(b, lo, hi))
    for name, helper, result in (("add", signed_add, a + b), ("sub", signed_sub, a - b)):
        limit, allowed = helper(a, b, lo, hi)
        p.prove(name + " threshold fits", inputs, fits(limit, lo, hi))
        p.prove(name + " guard exact", inputs, allowed == fits(result, lo, hi))
    p.prove("negation guard exact", inputs, (a != lo) == fits(-a, lo, hi))

    allowed = signed_div_rem(a, b, lo)
    p.prove("division and remainder reject zero", z3.And(inputs, b == 0), z3.Not(allowed))
    division = z3.And(inputs, truncation(a, b, q, r))
    p.prove("division and remainder reject MIN / -1 even with zero remainder",
            z3.And(division, a == lo, b == -1), z3.And(z3.Not(allowed), q == hi + 1, r == 0))
    p.prove("division and remainder guard exact", division,
            z3.And(allowed == fits(q, lo, hi), fits(r, lo, hi)))

    product = signed_mul(a, b, q)
    p.prove("zero multiplicand needs no division", z3.And(inputs, a == 0),
            z3.And(product, a * b == 0))
    n, d = mul_threshold(a, b, lo, hi)
    p.prove("multiplication threshold division defined", z3.And(inputs, a != 0),
            z3.And(fits(n, lo, hi), fits(d, lo, hi), d != 0, z3.Or(n != lo, d != -1)))
    for left in (a > 0, a < 0):
        for right in (b > 0, b <= 0):
            path = z3.And(inputs, left, right, truncation(n, d, q, r))
            p.prove(f"multiplication guard exact for {left}, {right}", path,
                    z3.And(fits(q, lo, hi), product == fits(a * b, lo, hi)))
    return p.goals


def unsigned_mul(a, b, q):
    return z3.Or(b == 0, a <= q)


def restore_quotient(q):
    return q+1


def unsigned_div_rem(b):
    return b != 0


def check_unsigned():
    p = Proof("QF_NIA")
    a, b, hi, q, r = z3.Ints("a b hi q r")
    inputs = z3.And(hi > 0, fits(a, 0, hi), fits(b, 0, hi))
    p.prove("addition threshold fits", inputs, fits(hi - b, 0, hi))
    p.prove("addition guard exact", inputs, (a <= hi - b) == fits(a + b, 0, hi))
    p.prove("subtraction guard exact", inputs, (a >= b) == fits(a - b, 0, hi))
    p.prove("zero multiplier needs no division", z3.And(inputs, b == 0),
            z3.And(unsigned_mul(a, b, q), a * b == 0))
    p.prove("multiplication guard exact", z3.And(inputs, truncation(hi, b, q, r)),
            z3.And(fits(q, 0, hi), unsigned_mul(a, b, q) == fits(a * b, 0, hi)))
    p.prove("standalone u64 subtraction fits", z3.And(inputs, b > 0), fits(hi-b, 0, hi))
    # Subtracting one divisor leaves the remainder unchanged. Prove
    # both the quotient itself and the overflow test that uses it.
    limit = restore_quotient(q)
    p.prove("standalone u64 multiplication guard exact",
            z3.And(inputs, truncation(hi-b, b, q, r)),
            z3.And(fits(limit, 0, hi), truncation(hi, b, limit, r),
                   unsigned_mul(a, b, limit) == fits(a*b, 0, hi)))
    allowed = unsigned_div_rem(b)
    p.prove("division and remainder reject zero", z3.And(inputs, b == 0), z3.Not(allowed))
    p.prove("division and remainder fit for nonzero divisor",
            z3.And(inputs, truncation(a, b, q, r)), z3.And(allowed, fits(q, 0, hi), fits(r, 0, hi)))
    return p.goals


def saturation_limits(a, b, lo, hi, signed):
    if not signed:
        return hi, 0, hi
    return (z3.If(b > 0, hi, lo), z3.If(b > 0, lo, hi),
            z3.If((a < 0) == (b < 0), hi, lo))


def signed_bits(bits, mask, hi):
    # bits is already masked. The negative arm casts mask - bits to int64_t.
    return z3.If(bits <= hi, bits, -1 - (mask - bits))


def check_modes():
    # Compose these claims with the exact-guard lemmas above. A failed guard
    # skips the operation even if its mathematical result would not fit C.
    p = Proof("QF_NIA")
    a, b, hi, bits = z3.Ints("a b hi bits")
    lo = -hi - 1
    for signed, lower in ((True, lo), (False, 0)):
        limits = saturation_limits(a, b, lower, hi, signed)
        inputs = z3.And(hi > 0, fits(a, lower, hi), fits(b, lower, hi))
        for name, value, limit in zip(("add", "sub", "mul"), (a + b, a - b, a * b), limits):
            clamp = z3.If(value < lower, lower, hi)
            p.prove(("signed" if signed else "unsigned") + f" {name} saturation on failure",
                    z3.And(inputs, z3.Not(fits(value, lower, hi))), limit == clamp)
    mask = 2 * hi + 1
    domain = z3.And(hi > 0, hi < 2**63, fits(bits, 0, mask))
    value = signed_bits(bits, mask, hi)
    p.prove("signed wrap decoding uses only representable intermediates", domain,
            z3.And(mask < 2**64, z3.Implies(bits > hi, fits(mask - bits, 0, hi)),
                   fits(value, lo, hi), value == z3.If(bits <= hi, bits, bits - (mask + 1))))
    return p.goals


def fallible(exact, stored):
    # The builtin reports overflow when conversion changes the exact result.
    overflow = stored != exact
    return z3.Not(overflow), stored


def check_fallible():
    # An arbitrary mathematical result covers sums, differences and products.
    # Conversion keeps the low bits, decoded in the destination's range.
    p = Proof("QF_LIA")
    exact = z3.Int("exact")
    for width in (8, 16, 32, 64):
        size = 1 << width
        for sign, lo in (("signed", -size // 2), ("unsigned", 0)):
            ok, payload = fallible(exact, lo + (exact - lo) % size)
            p.prove(f"{width}-bit {sign} fallible result", True,
                    z3.And(ok == fits(exact, lo, lo + size - 1), z3.Implies(ok, payload == exact)))
    return p.goals


def check_wrap():
    # Interpret each operand as its 64-bit C conversion. This covers every
    # conversion result including sign extensions of negative narrow values.
    p = Proof("QF_BV")
    ctx = z3.Context()
    a, b = z3.BitVecs("a b", 64, ctx=ctx)
    for width in (8, 16, 32, 64):
        x, y = z3.Extract(width - 1, 0, a), z3.Extract(width - 1, 0, b)
        for name, widened, direct in (("add", a + b, x + y), ("sub", a - b, x - y), ("mul", a * b, x * y)):
            p.prove(f"{width}-bit wrap {name} preserves low bits", z3.BoolVal(True, ctx),
                    (widened & ((1 << width) - 1)) == z3.ZeroExt(64 - width, direct))
    return p.goals


def signed_shr(bits, a, n):
    return z3.If(a < 0, ~z3.LShR(~bits, n), z3.LShR(bits, n))


def check_bits():
    # Each helper works on the 64-bit conversion of its operands and keeps
    # the low bits. The count has already passed the width check, so list
    # every count it can have.
    p = Proof("QF_BV")
    ctx = z3.Context()
    anything = z3.BoolVal(True, ctx)
    for width in (8, 16, 32, 64):
        x, y = z3.BitVecs(f"x{width} y{width}", width, ctx=ctx)
        low = lambda bits: z3.Extract(width - 1, 0, bits)
        for sign, widen in (("signed", z3.SignExt), ("unsigned", z3.ZeroExt)):
            a, b = widen(64 - width, x), widen(64 - width, y)
            for name, wide, direct in (("and", a & b, x & y), ("or", a | b, x | y),
                                       ("xor", a ^ b, x ^ y), ("not", ~a, ~x)):
                p.prove(f"{width}-bit {sign} {name}", anything, low(wide) == direct)
            right = (lambda n: signed_shr(a, x, n)) if sign == "signed" else (lambda n: z3.LShR(a, n))
            exact = (lambda n: x >> n) if sign == "signed" else (lambda n: z3.LShR(x, n))
            counts = range(width)
            p.prove(f"{width}-bit {sign} shl", anything, z3.And([low(a << n) == x << n for n in counts]))
            p.prove(f"{width}-bit {sign} shr", anything, z3.And([low(right(n)) == exact(n) for n in counts]))
    return p.goals


def verify():
    if source_digest() != HELPERS:
        raise ValueError("review changed integer helpers and their model")
    return {
        "proved": "integer arithmetic guards, explicit overflow modes and bitwise operators", "runtime_helpers_sha256": HELPERS,
        "checks": {"signed": check_signed(), "unsigned": check_unsigned(),
                   "modes": check_modes(), "fallible": check_fallible(), "wrap": check_wrap(), "bits": check_bits()},
        "solver": {"z3": z3.get_version_string(), "logics": ["QF_NIA", "QF_LIA", "QF_BV"], **OPTIONS},
        "requires": "Operands in [-H-1,H] for signed or [0,H] for unsigned, for any integer H >= 1",
        "ensures": "Guards and successful fallible results are exact, saturation selects the correct bound, "
                   "wrapping keeps the low bits and bitwise results match the machine operation",
        "assumes": ["the hand translation and Z3", "failed comparisons skip the ordinary C operation",
                    "GCC and Clang overflow builtins store the low bits and flag a change of value",
                    "C11 integer promotions preserve inputs and conditional evaluation short-circuits",
                    "for d != 0, n = q*d + r with |r| < |d| and r zero or the same sign as n"],
        "unproved": ["conversions, Result layouts, tag construction and formatting", "callers, preprocessing, compilers and machine code"],
    }


if __name__ == "__main__":
    try:
        print(json.dumps(verify(), indent=2))
    except (OSError, ValueError, z3.Z3Exception) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        sys.exit(1)
