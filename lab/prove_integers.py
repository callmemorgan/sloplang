#!/usr/bin/env python3
"""Prove the arithmetic guards in a hand model of bootstrap/integers.h."""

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
HELPERS = "2ed307df7905dca40c965702d6cb61027a0e84e2e278bc1fe2b7c724e999a949"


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
    allowed = unsigned_div_rem(b)
    p.prove("division and remainder reject zero", z3.And(inputs, b == 0), z3.Not(allowed))
    p.prove("division and remainder fit for nonzero divisor",
            z3.And(inputs, truncation(a, b, q, r)), z3.And(allowed, fits(q, 0, hi), fits(r, 0, hi)))
    return p.goals


def verify():
    if source_digest() != HELPERS:
        raise ValueError("review changed integer helpers and their model")
    return {
        "proved": "integer arithmetic guard model", "runtime_helpers_sha256": HELPERS,
        "checks": {"signed": check_signed(), "unsigned": check_unsigned()},
        "solver": {"z3": z3.get_version_string(), "logics": ["QF_NIA"], **OPTIONS},
        "requires": "Operands in [-H-1,H] for signed or [0,H] for unsigned, for any integer H >= 1",
        "ensures": "Guard calculations fit and arithmetic is accepted exactly when defined in range",
        "assumes": ["the hand translation and Z3", "failed checks stop before the operation",
                    "C11 integer promotions preserve inputs and conditional evaluation short-circuits",
                    "for d != 0, n = q*d + r with |r| < |d| and r zero or the same sign as n"],
        "unproved": ["conversions and formatting", "callers, preprocessing, compilers and machine code"],
    }


if __name__ == "__main__":
    try:
        print(json.dumps(verify(), indent=2))
    except (OSError, ValueError, z3.Z3Exception) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        sys.exit(1)
