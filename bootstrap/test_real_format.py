"""Cross-check the binary64 decimal grid and shortest text on both product paths."""

from decimal import Decimal, localcontext
from fractions import Fraction
import math
import os
from pathlib import Path
import random
import shlex
import struct
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
EXPONENTS = range(-1074, 972)
HARNESS = rb"""
#include "runtime.h"
#include "collections.h"
#include "real.h"

int main(void) {
    for (int e = -1074; e <= 971; ++e) {
        int k = slop_decimal_grid(e);
        SlopWide factor = slop_decimal_factor(e, -k);
        printf("%d %016llx%016llx\n", k, (unsigned long long)factor.hi,
               (unsigned long long)factor.lo);
    }
    unsigned long long word;
    while (scanf("%llx", &word) == 1) {
        double x = sl_real_bits((uint32_t)word, (uint32_t)(word >> 32));
        Bytes text = sl_real_text(x);
        if (isfinite(x) && slop_real_pattern(sl_parse_real(text)) != word) return 1;
        sl_print_line(text);
    }
    return finish_program(0);
}
"""


def samples():
    rng = random.Random(87599)
    words = {0, 1 << 63, 0x7fefffffffffffff, 0x7ff0000000000000, 0x7ff8000000000001}
    for field in range(2047):
        boundary = field << 52
        # Check both rounding intervals at each change in binary spacing.
        words.update((max(0, boundary - 1), boundary, boundary + 1,
                      boundary | rng.getrandbits(52)))
    for e in range(-324, 309):
        word, = struct.unpack(">Q", struct.pack(">d", float(f"1e{e}")))
        words.update((max(0, word - 1), word, word + 1))
    return sorted(words | {word | (1 << 63) for word in words})


def shortest(word):
    value, = struct.unpack(">d", struct.pack(">Q", word))
    if not math.isfinite(value):
        return repr(value)
    # Python supplies the closest shortest significant digits. Slop chooses
    # the shorter layout, breaking ties in favor of ordinary decimal notation.
    dec = Decimal(repr(value)).normalize()
    fixed = format(dec, "f")
    mantissa, exponent = format(dec, "e").split("e")
    return min(fixed, f"{mantissa}e{int(exponent)}", key=len)


class RealFormatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.words = samples()
        inputs = "".join(f"{word:x}\n" for word in cls.words).encode()
        cls.outputs = {}
        for label, flags in (("default", []), ("portable", ["-DSLOP_SOFT_PRODUCT"])):
            exe = tmp / label
            subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-O2",
                            "-Wall", "-Wextra", "-Werror", "-pedantic", *flags, "-Ibootstrap",
                            "-x", "c", "-", "-lm", "-o", exe], cwd=ROOT, input=HARNESS,
                           check=True, timeout=60)
            result = subprocess.check_output([exe], input=inputs, timeout=30)
            cls.outputs[label] = result.decode("ascii").splitlines()

    def test_scale_bounds_at_every_exponent(self):
        # Exact rational inequalities also verify the generated power table.
        for label, lines in self.outputs.items():
            for e, line in zip(EXPONENTS, lines[:len(EXPONENTS)], strict=True):
                k, bits = line.split()
                k, factor = int(k), int(bits, 16)
                spacing = Fraction(2) ** e
                unit = Fraction(10) ** k
                error = spacing * (1 << 121) / unit - factor
                self.assertTrue(10 * unit <= spacing < 100 * unit, (label, e, k))
                self.assertTrue(0 <= error < 3, (label, e, k, error))
                if k <= 0 and e - k + 121 >= 64:
                    self.assertEqual(error, 0)
                    self.assertEqual(factor % (1 << 64), 0)

    def test_shortest_spelling_and_round_trip(self):
        with localcontext() as ctx:
            ctx.prec = 20
            expected = [shortest(word) for word in self.words]
        for label, lines in self.outputs.items():
            actual = lines[len(EXPONENTS):]
            for word, got, want in zip(self.words, actual, expected, strict=True):
                self.assertEqual(got, want, (label, hex(word)))


ARITHMETIC = rb"""
#include "runtime.h"
#include "collections.h"
#include "real.h"

static uint64_t bits(double x) { return slop_real_pattern(x); }

int main(void) {
    double x, y;
    while (scanf("%la %la", &x, &y) == 2) {
        double p = x * y, q = slop_real_div(x, y), s = x + y;
        printf("%016llx %016llx %016llx %d\n", (unsigned long long)bits(p),
               (unsigned long long)bits(q), (unsigned long long)bits(s),
               p == x * y && q == slop_real_div(x, y) && s == x + y);
    }
    return finish_program(0);
}
"""


class RoundingTests(unittest.TestCase):
    def test_each_operation_rounds_once(self):
        # GCC uses 80-bit registers on 32-bit x86 unless it is told not to.
        rng = random.Random(3087)
        pairs = [(886.554827, 806.242), (242.02297, 475.072607)]
        pairs += [(rng.uniform(1, 1000), rng.uniform(1, 1000)) for _ in range(20000)]
        # Subnormal results show a second rounding far more often.
        pairs += [(math.ldexp(rng.uniform(1, 2), -530), math.ldexp(rng.uniform(1, 2), -530))
                  for _ in range(2000)]
        inputs = "".join(f"{x.hex()} {y.hex()}\n" for x, y in pairs).encode()
        want = [" ".join(struct.pack(">d", v).hex() for v in (x * y, x / y, x + y)) + " 1"
                for x, y in pairs]
        cc = shlex.split(os.environ.get("CC", "cc"))
        with tempfile.TemporaryDirectory() as tmp:
            for flags in ([], ["-m32"], ["-m32", "-march=i686"]):
                with self.subTest(flags=flags):
                    probe = subprocess.run([*cc, *flags, "-x", "c", "-", "-lm", "-o", f"{tmp}/probe"],
                                           input=b"#include <stdio.h>\nint main(void) { return 0; }\n",
                                           capture_output=True, timeout=60)
                    if flags and probe.returncode:
                        self.skipTest("this C compiler cannot build 32-bit programs")
                    subprocess.run([*cc, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic",
                                    *flags, "-Ibootstrap", "-x", "c", "-", "-lm", "-o", f"{tmp}/arithmetic"],
                                   cwd=ROOT, input=ARITHMETIC, check=True, timeout=60)
                    got = subprocess.check_output([f"{tmp}/arithmetic"], input=inputs, timeout=30)
                    wrong = [row for row in zip(pairs, got.decode("ascii").splitlines(), want, strict=True)
                             if row[1] != row[2]]
                    self.assertEqual(wrong[:3], [], f"{len(wrong)} of {len(pairs)} pairs")


if __name__ == "__main__":
    unittest.main()
