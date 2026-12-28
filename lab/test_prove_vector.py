"""The arithmetic model must distinguish off-by-one errors and source drift."""

import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import z3

from lab import prove_vector as vector


class VectorProof(unittest.TestCase):
    def test_direct_invocation_matches_module(self):
        direct = subprocess.check_output([sys.executable, "-B", vector.__file__],
                                         cwd=vector.ROOT.parent, timeout=30)
        module = subprocess.check_output([sys.executable, "-B", "-m", "lab.prove_vector"],
                                         cwd=vector.ROOT, timeout=30)
        self.assertEqual(direct, module)

    def test_concrete_targets_and_arbitrary_element_width(self):
        report = vector.verify()
        self.assertIn("complete element fits allocation", report["byte_goals"])
        self.assertEqual(len(report["range_goals"]), 2)
        self.assertEqual(set(report["checks"]), {32, 64})
        for bits, result in report["checks"].items():
            self.assertEqual(result["usize_max"], 2**bits - 1)
            self.assertEqual(result["ptrdiff_max"], 2**(bits-1) - 1)
            self.assertIn("growth arithmetic fits usize", result["goals"])
            self.assertIn("pop reads the last live element", result["goals"])
            self.assertIn("nested slice lies in the original interval", result["goals"])
            self.assertIn("byte extension has room for the complete suffix", result["goals"])
            self.assertIn("a successful bulk growth covers the requested slots", report["bulk_goals"][bits])
            self.assertIn("a snapshot fits its arena block and header", result["goals"])

    def test_broken_helpers_have_counterexamples(self):
        for name, change, reason in (
            ("growth", lambda ops, cap, need, slots: cap, "growth arithmetic"),
            ("valid_index", lambda i, n: i <= n, "live slot"),
            ("can_pop", lambda n: n >= 0, "zero length"),
            ("valid_slice", lambda ops, lo, hi, n: hi <= n, "slice rejects"),
            ("valid_slice", lambda ops, lo, hi, n: lo <= hi, "slice rejects"),
            ("slice_length", lambda lo, hi: hi - lo + 1, "slice admits"),
            ("last", lambda n: n, "last live element"),
            ("after_drop", lambda n: n, "reset step"),
            ("after_drop", lambda n: n - 2, "reset step"),
            ("after_drop", lambda n: z3.If(n > 1, n - 2, n - 1), "removes exactly"),
        ):
            for bits in (32, 64):
                with self.subTest(name=name, bits=bits), patch.object(vector, name, change):
                    with self.assertRaisesRegex(ValueError, reason + ".*counterexample"):
                        vector.check_width(bits)

    def test_broken_writable_ranges_have_counterexamples(self):
        for name, change, reason in (
            ("valid_index", lambda i, n: i <= n, "replacement"),
            ("valid_slice", lambda ops, lo, hi, n: lo <= hi, "writable range"),
            ("slice_length", lambda lo, hi: hi - lo + 1, "replacement"),
        ):
            with self.subTest(name=name), patch.object(vector, name, change):
                with self.assertRaisesRegex(ValueError, reason + ".*counterexample"):
                    vector.range_arithmetic()

    def test_transfer_proofs_detect_corruption_and_double_release(self):
        for name, change, reason in (
            ("replace_cell", lambda ops, i, at, before, value: value, "live prefix"),
            ("replace_cell", lambda ops, i, at, before, value: before, "selected field"),
            ("copy_index", lambda i, length, first: i-length, "matching source byte"),
            ("after_drop", lambda n: n, "remaining suffix"),
            ("take", lambda ops, allocated, owner: (allocated, allocated), "only release"),
            ("take", lambda ops, allocated, owner: (0, allocated), "arena"),
        ):
            for bits in (32, 64):
                with self.subTest(name=name, bits=bits), patch.object(vector, name, change):
                    with self.assertRaisesRegex(ValueError, reason + ".*counterexample"):
                        vector.transfers(bits)

    def test_modified_c_needs_review(self):
        original = Path.read_bytes
        for file, before, after in (
            ("byte_vec.h", b"v->len = end;", b"v->len = end+1;"),
            ("collections.h", b"cap <= PTRDIFF_MAX - sizeof *b", b"cap <= PTRDIFF_MAX"),
            ("vector.h", b"owner->cap = v.cap", b"owner->cap = v.len"),
            ("vector.h", b"owner->cap = cap;", b"owner->cap = owner->len;"),
            ("byte_vec.h", b"v->cap = cap;", b"v->cap = need;"),
            ("collections.h", b"v->cap = cap;", b"v->cap = need;"),
            ("collections.h", b"i = t->cap; i < cap", b"i = t->cap; i <= cap"),
            ("copies.h", b"slop_grow_words(ends, ends->len + count)", b"slop_grow_words(ends, count)"),
            ("vector.h", b"index < len", b"index <= len"),
            ("vector.h", b"owner->len * width", b"end * width"),
            ("vector.h", b"--owner->len", b"owner->len--"),
            ("vector.h", b"lo * width", b"hi * width"),
            ("vector.h", b"lo <= hi", b"lo >= hi"),
            ("vector.h", b"lo == hi", b"lo > hi"),
            ("vector.h", b"hi <= slice.len", b"hi >= slice.len"),
            ("vector.h", b"slop_vec_index(slice.len, index)", b"index"),
            ("runtime.h", b"SIZE_MAX - b", b"SIZE_MAX"),
            ("collections.h", b"PTRDIFF_MAX / width / 2", b"PTRDIFF_MAX / width"),
            ("collections.h", b"count <= PTRDIFF_MAX / width", b"count < PTRDIFF_MAX / width"),
            ("collections.h", b"slop_zero_array(n, sizeof *v->data)", b"slop_zero_array(n, 1)"),
        ):
            def edited(path):
                data = original(path)
                return data.replace(before, after) if path.name == file else data

            with self.subTest(change=after), patch.object(Path, "read_bytes", edited):
                with self.assertRaisesRegex(ValueError, "review changed vector"):
                    vector.verify()

    def test_fast_push_matches_checked_push(self):
        for bits in (32, 64):
            maximum = 2**bits - 1
            ptrdiff = maximum // 2
            length, cap, slots = z3.Ints("length cap slots")
            valid = z3.And(0 <= length, length <= cap, cap <= slots, slots <= ptrdiff)
            need = length + 1
            solver = z3.SolverFor("QF_LIA")
            solver.add(valid, length < cap, z3.Not(z3.And(need <= cap, need <= maximum, need <= ptrdiff)))
            self.assertEqual(solver.check(), z3.unsat)
            solver = z3.SolverFor("QF_LIA")
            solver.add(valid, (length >= cap) != (need > cap))
            self.assertEqual(solver.check(), z3.unsat)


if __name__ == "__main__":
    unittest.main()
