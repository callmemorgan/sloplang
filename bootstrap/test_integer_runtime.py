"""Compare checked integer arithmetic with Python's unbounded integers."""

import os
import shlex
import subprocess
import tempfile
import unittest
from itertools import product
from math import isqrt
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HARNESS = rb"""
#include "runtime.h"
#include <setjmp.h>

// Catch each failed check so all operand pairs can run in one process.
static jmp_buf trap;
#define require(ok, reason) do { if (!(ok)) longjmp(trap, 1); } while (0)
#include "integers.h"
#undef require

#define RESULT(write, expr) do { \
    if (setjmp(trap)) sl_write_byte('!'); \
    else write(expr); \
} while (0)

#define CHECK(name, T, parse, write) \
    if (strcmp(type, #name) == 0) { \
        T a = (T)parse(left, NULL, 10), b = (T)parse(right, NULL, 10); \
        RESULT(write, slop_int_##name##_add(a, b)); sl_write_byte(' '); \
        RESULT(write, slop_int_##name##_sub(a, b)); sl_write_byte(' '); \
        RESULT(write, slop_int_##name##_mul(a, b)); sl_write_byte(' '); \
        RESULT(write, slop_int_##name##_div(a, b)); sl_write_byte(' '); \
        RESULT(write, slop_int_##name##_rem(a, b)); sl_write_byte('\n'); \
        continue; \
    }

int main(void) {
    char type[6], left[21], right[21];
    printf("%zu %zu\n", 8 * sizeof(ptrdiff_t), 8 * sizeof(size_t));
    while (scanf("%5s %20s %20s", type, left, right) == 3) {
        CHECK(i8, int8_t, strtoll, slop_int_write_signed)
        CHECK(i16, int16_t, strtoll, slop_int_write_signed)
        CHECK(i32, int32_t, strtoll, slop_int_write_signed)
        CHECK(i64, int64_t, strtoll, slop_int_write_signed)
        CHECK(isize, ptrdiff_t, strtoll, slop_int_write_signed)
        CHECK(u8, uint8_t, strtoull, slop_int_write_unsigned)
        CHECK(u16, uint16_t, strtoull, slop_int_write_unsigned)
        CHECK(u32, uint32_t, strtoull, slop_int_write_unsigned)
        CHECK(u64, uint64_t, strtoull, slop_int_write_unsigned)
        CHECK(usize, size_t, strtoull, slop_int_write_unsigned)
        return 1;
    }
    return finish_program(0);
}
"""


def reference(a, b, low, high):
    values = [a + b, a - b, a * b]
    if b and not (a == low and b == -1):
        quotient = abs(a) // abs(b)
        if (a < 0) != (b < 0):
            quotient = -quotient
        values.extend((quotient, a - b * quotient))
    else:
        values.extend((None, None))
    return " ".join(str(n) if n is not None and low <= n <= high else "!" for n in values)


def operands(low, high):
    if high - low == 255:
        return range(low, high + 1)
    # Include products immediately around the overflow boundary in each quadrant.
    edges = (0, 1, 2, isqrt(high), high // 2, high)
    points = {sign * n + d for n in edges for sign in (-1, 1) for d in (-1, 0, 1)}
    return sorted(n for n in points if low <= n <= high)


def compile_harness(exe, source):
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-O2",
                    "-Wall", "-Wextra", "-Werror", "-pedantic", "-Ibootstrap",
                    "-x", "c", "-", "-o", exe], cwd=ROOT, input=source, check=True, timeout=60)


class IntegerRuntimeTests(unittest.TestCase):
    def test_standalone_guard_at_unsigned_64_bit_limits(self):
        # Exercise the freestanding guard even on builders without Zig.
        # Keep the hosted test harness so we can observe checked traps.
        source = HARNESS.replace(b'#include "integers.h"',
                                 b'#define SLOP_WASM_STANDALONE 1\n#include "integers.h"')
        high = 2**64-1
        pairs = {(a, 0) for a in (0, 1, high)}
        for i in range(65):
            for b in (2**i-1, 2**i, 2**i+1):
                if 1 <= b <= high:
                    edge = high // b
                    pairs.update((a, b) for a in (0, 1, high, edge-1, edge, edge+1) if a <= high)
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "standalone"
            compile_harness(exe, source)
            data = "".join(f"u64 {a} {b}\n" for a, b in sorted(pairs))
            results = subprocess.check_output([exe], input=data, text=True, timeout=30).splitlines()[1:]
            for (a, b), line in zip(sorted(pairs), results, strict=True):
                self.assertEqual(line, reference(a, b, 0, high), (a, b))

    def test_all_byte_pairs_and_wider_boundaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "arithmetic"
            compile_harness(exe, HARNESS)
            widths = subprocess.check_output([exe], input=b"", timeout=10).split()
            for prefix, width in zip("iu", widths, strict=True):
                for size in ("8", "16", "32", "64", "size"):
                    name = prefix + size
                    bits = int(width if size == "size" else size)
                    high = (1 << (bits - (prefix == "i"))) - 1
                    low = -high - 1 if prefix == "i" else 0
                    points = operands(low, high)
                    data = "".join(f"{name} {a} {b}\n" for a, b in product(points, repeat=2))
                    lines = subprocess.check_output([exe], input=data, text=True,
                                                    timeout=30).splitlines()[1:]
                    for (a, b), line in zip(product(points, repeat=2), lines, strict=True):
                        self.assertEqual(line, reference(a, b, low, high), (name, a, b))


if __name__ == "__main__":
    unittest.main()
