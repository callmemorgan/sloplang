"""Require counterexamples for errors in the UTF-8 checker and emitted text."""

from unittest.mock import patch
import unittest

import z3

from lab import prove_text as text


class TextProof(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.code = text.generate(None, "native")
        cls.runtime = text.RUNTIME.read_bytes()

    def test_encoding_native_and_wasi(self):
        summary = text.verify()
        self.assertEqual(len(summary["encoding"]), 11)
        self.assertEqual(set(summary["checks"]), {32, 64})
        self.assertEqual(summary["checks"][32], summary["checks"][64])
        self.assertEqual(len(summary["checks"][32]), 13)

    def test_encoding_errors_produce_counterexamples(self):
        for old, new, goal in [
            ("0x8080808080808080", "0x8080808000808080", "word shortcut"),
            ("lead < 0xc2", "lead < 0xc1", "2-byte"),
            ("lead > 0xf4", "lead > 0xf5", "4-byte"),
            ("0xe0 ? 0xa0", "0xe0 ? 0x9f", "3-byte"),
            ("0xed ? 0x9f", "0xed ? 0xa0", "3-byte"),
            ("0xf0 ? 0x90", "0xf0 ? 0x8f", "4-byte"),
            ("0xf4 ? 0x8f", "0xf4 ? 0x90", "4-byte"),
            ("i == source.len ||", "i != source.len ||", "continuation 1"),
            ("source.len - i >= 8", "source.len - i <= 8", "word read"),
        ]:
            with self.subTest(change=new):
                self.assertEqual(self.runtime.count(old.encode()), 1)
                f = text.read(self.code, self.runtime.replace(old.encode(), new.encode()))
                with self.assertRaisesRegex(ValueError, goal + ".*counterexample"):
                    text.check_encoding(f)
                    text.check_width(f, 32)

    def test_changed_slice_and_count_guards(self):
        for old, new, goal in [
            ("v_at==v_data.len", "v_at!=v_data.len", "text construction"),
            ("v_byte<(", "v_byte<=(", "continuation bytes"),
            ("v_byte>=(", "v_byte>(", "continuation bytes"),
            ("v_i==v_data.len", "v_i!=v_data.len", "short circuit"),
            ("v_i<v_data.len", "v_i>v_data.len", "short circuit"),
            ("v_lo>v_hi", "v_lo>=v_hi", "reversed"),
            ("v_hi>(v_value.f_data)", "v_hi>=(v_value.f_data)", "past the end"),
            ("!sl_1_is_boundary(v_value, v_lo)", "sl_1_is_boundary(v_value, v_lo)", "first split"),
            ("!sl_1_is_boundary(v_value, v_hi)", "sl_1_is_boundary(v_value, v_hi)", "first split"),
            ("v_i < stop; ++v_i) {\nif (sl_1_starts_scalar",
             "v_i <= stop; ++v_i) {\nif (sl_1_starts_scalar", "count loop"),
            ("v_total, ((size_t)1)", "v_total, ((size_t)2)", "exactly one"),
        ]:
            with self.subTest(change=new):
                self.assertEqual(self.code.count(old.encode()), 1)
                f = text.read(self.code.replace(old.encode(), new.encode()), self.runtime)
                with self.assertRaisesRegex(ValueError, goal + ".*counterexample"):
                    text.check_encoding(f)
                    text.check_width(f, 64)

    def test_unrecognized_or_divergent_programs_require_review(self):
        for old, new in [(b"v_lo, v_hi))", b"v_hi, v_lo))"),
                         (b"sl_1_InvalidUtf8(v_at)", b"sl_1_InvalidUtf8(0)")]:
            with self.assertRaisesRegex(ValueError, "review"):
                text.read(self.code.replace(old, new), self.runtime)
        with self.assertRaisesRegex(ValueError, "review"):
            text.read(self.code, self.runtime.replace(b"return start;", b"return i;"))
        with patch.object(text, "generate", return_value=self.code):
            with self.assertRaisesRegex(ValueError, "divergent"):
                text.verify()
        with patch.object(z3.Solver, "check", return_value=z3.unknown):
            with self.assertRaisesRegex(ValueError, "unknown"):
                text.verify()


if __name__ == "__main__":
    unittest.main()
