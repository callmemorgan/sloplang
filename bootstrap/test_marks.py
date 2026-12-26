"""Compare 64 bytes at once with a plain loop over single bytes."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent.parent
CC = shlex.split(os.environ.get("CC", "cc"))
# The portable lanes run on every processor. Undefine the macros that select the others.
PORTABLE = ["-U__AVX2__", "-U__SSE2__", "-U__ARM_NEON"]

# Each text has a heap block of exactly its size, so a sanitizer sees any read past the end.
HARNESS = rb"""
#include "runtime.h"
#include "marks.h"

static uint64_t slowly(Bytes s, size_t from, Bytes set) {
    uint64_t out = 0;
    for (size_t k = 0; k < 64 && from + k < s.len; ++k)
        for (size_t i = 0; i < set.len; ++i)
            if (s.data[from + k] == set.data[i]) out |= UINT64_C(1) << k;
    return out;
}

static void compare(Bytes s, size_t from, Bytes set) {
    uint64_t want = slowly(s, from, set), got = sl_mark_any(s, from, set);
    if (set.len == 1 && sl_mark_byte(s, from, set.data[0]) != got) abort();
    if (want == got) return;
    printf("%zu bytes from %zu: %016llx, not %016llx\n", s.len, from, (unsigned long long)got, (unsigned long long)want);
    exit(1);
}

int main(int argc, char **argv) {
    (void)argv;
    Bytes abc = {(const uint8_t *)"abc", 3};
    compare((Bytes){NULL, 0}, 0, abc);
    compare((Bytes){NULL, 0}, 0, (Bytes){abc.data, 1});
    if (argc == 2) sl_mark_byte(abc, 4, 'a');
    if (argc == 3) sl_mark_any(abc, 4, abc);
    // Every byte against every other, at each place in a window.
    for (unsigned a = 0; a < 256; ++a)
        for (unsigned b = 0; b < 256; ++b) {
            uint8_t text[64], c = (uint8_t)b;
            memset(text, (int)a, sizeof text);
            text[(a * 7 + b) % 64] = c;
            compare((Bytes){text, 64}, 0, (Bytes){&c, 1});
        }
    // Every length and offset around one, two and three windows.
    uint32_t random = 1;
    for (size_t n = 0; n < 200; ++n) {
        uint8_t *text = malloc(n ? n : 1);
        if (!text) abort();
        for (unsigned round = 0; round < 4; ++round) {
            for (size_t i = 0; i < n; ++i) {
                random = random * 1664525u + 1013904223u;
                // Few different values in one round and all of them in another. Include zeros.
                text[i] = (uint8_t)(random >> 24) & (round & 1 ? 0xff : 0x83);
            }
            uint8_t set[20];
            for (size_t i = 0; i < sizeof set; ++i) set[i] = n ? text[(i * 13 + round) % n] : (uint8_t)i;
            set[2] = 0;
            for (size_t from = 0; from <= n; ++from)
                for (size_t size = 0; size <= sizeof set; size += size < 5 ? 1 : 5)
                    compare((Bytes){text, n}, from, (Bytes){set, size});
        }
        free(text);
    }
    // A set can have more bytes than a small counter can count.
    uint8_t many[300], one = 'x';
    memset(many, 'a', sizeof many);
    many[299] = one;
    compare((Bytes){&one, 1}, 0, (Bytes){many, sizeof many});
    if (sl_trailing_zeros(0) != 64) abort();
    for (unsigned k = 0; k < 64; ++k) {
        uint64_t bit = UINT64_C(1) << k;
        if (sl_trailing_zeros(bit) != k || sl_trailing_zeros(~(bit - 1)) != k) abort();
    }
    puts("same");
    return 0;
}
"""


class MarkTests(unittest.TestCase):
    def test_every_window_matches_a_plain_loop(self):
        has_avx2 = "avx2" in Path("/proc/cpuinfo").read_text().split() if Path("/proc/cpuinfo").exists() else False
        builds = {"usual": [], "portable": PORTABLE, **({"avx2": ["-mavx2"]} if has_avx2 else {})}
        for name, flags in builds.items():
            with self.subTest(build=name), tempfile.TemporaryDirectory() as tmp:
                exe = Path(tmp) / "marks"
                subprocess.run([*CC, "-std=c11", "-O1", "-g", "-Wall", "-Wextra", "-Wno-unused-function", "-Werror",
                                "-fsanitize=address,undefined", "-fno-sanitize-recover=all", *flags, "-Ibootstrap",
                                "-x", "c", "-", "-o", exe], cwd=ROOT, input=HARNESS, check=True, timeout=120)
                self.assertEqual(subprocess.run([exe], stdout=subprocess.PIPE, timeout=120).stdout, b"same\n")
                for late in ["mark_byte"], ["mark_any", "past the end"]:
                    stopped = subprocess.run([exe, *late], capture_output=True, timeout=60)
                    self.assertEqual((stopped.returncode, stopped.stdout), (2, b""), late)
                    self.assertIn(b"search offset out of range", stopped.stderr)

    def test_a_program_can_visit_the_marks(self):
        source = b"""fn main()->Unit = {
  let s=stdin_chunk(65536)
  let mut i=0
  while i<s.len decreases s.len-i {
    let mut m=mark_any(s,i,",;")
    while m!=0 decreases 64-trailing_zeros(m) {
      print_num(i+trailing_zeros(m))
      m=m&(m-%1)
    }
    if mark_byte(s,i,33)!=0 { print_line("found one") }
    i=if s.len-i<64 then s.len else i+64
  }
}
"""
        text = (b"a,b;" * 20 + b"x" * 50 + b"!") * 3
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "program"
            code = subprocess.run([os.environ.get("SLOPC", ROOT / "build/slopc")], input=source, capture_output=True, timeout=60)
            self.assertEqual((code.returncode, code.stderr), (0, b""))
            subprocess.run([*CC, "-std=c11", "-O2", "-Ibootstrap", "-pthread", "-x", "c", "-", "-lm", "-o", exe], cwd=ROOT,
                           input=code.stdout, check=True, timeout=120)
            found = subprocess.run([exe], input=text, stdout=subprocess.PIPE, check=True, timeout=30).stdout.split(b"\n")
            numbers = [int(line) for line in found if line.isdigit()]
            self.assertEqual(numbers, [i for i, c in enumerate(text) if c in b",;"])
            self.assertEqual(found.count(b"found one"), len({i // 64 for i, c in enumerate(text) if c == 33}))


if __name__ == "__main__":
    unittest.main()
