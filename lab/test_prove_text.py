"""Require counterexamples for errors in the UTF-8 checker and emitted text."""

from unittest.mock import patch
import unittest

import z3

from lab import prove_text as text, utf8_flow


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
        incremental = summary["incremental"]["checks"]
        self.assertEqual(incremental[32], incremental[64])
        self.assertEqual(len(incremental[32]), 9)

    def test_streaming_counterexamples_at_chunk_boundaries(self):
        original = utf8_flow.extract(None, "native")
        batch = text.read(self.code, self.runtime)
        for old, new, goal in [
            ("v_start = v_seen;", "v_start = v_i;", "absolute offset"),
            ("v_byte<((size_t)194)", "v_byte<((size_t)193)", "lead and first"),
            ("((size_t)144) :", "((size_t)143) :", "lead and first"),
            ("((size_t)159) :", "((size_t)160) :", "lead and first"),
            ("v_seen==sl_usize_max", "v_seen!=sl_usize_max", "next byte"),
            ("v_run>(t_122", "v_run>=(t_122", "ASCII run"),
            ("sub(v_left, ((size_t)1))", "sub(v_left, ((size_t)0))", "consume one"),
            ("add(v_count, ((size_t)1))", "add(v_count, ((size_t)2))", "last continuation"),
            ("t_33!=", "t_33==", "EOF rejects"),
            ("t_9!=", "t_9==", "prior failure"),
        ]:
            with self.subTest(change=new):
                self.assertEqual(original.count(old.encode()), 1)
                facts = utf8_flow.read(original.replace(old.encode(), new.encode()))
                with self.assertRaisesRegex(ValueError, goal + ".*counterexample"):
                    utf8_flow.check(facts, batch, 32)
        with self.assertRaisesRegex(ValueError, "review"):
            utf8_flow.read(original.replace(b"v_lo = ((size_t)128);", b"v_lo = ((size_t)129);"))

    def test_the_incremental_reader_pins_both_loop_shapes_and_their_choices(self):
        native = utf8_flow.extract(None, "native")
        wasm = utf8_flow.extract(None, "wasm32-wasi")
        for old, new in ((b"progress(v_data.len, before, v_i)", b"progress(v_data.len, before, v_seen)"),
                         (b"v_byte<((size_t)194)", b"v_byte<((size_t)193)")):
            self.assertEqual(wasm.count(old), 1)
            with patch.object(utf8_flow, "extract", side_effect=[native, wasm.replace(old, new)]):
                with self.assertRaisesRegex(ValueError, "review"):
                    utf8_flow.verify(None, {})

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
