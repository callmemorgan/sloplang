import json
from itertools import product
from pathlib import Path
import re
import subprocess
import sys
import unittest
from unittest.mock import patch

from bootstrap.lex import ERRORS, TRIVIA, Token, build, rebuild, scan, self_check
from bootstrap.seed import PARSER, SOURCE, emit_c


ROOT = Path(__file__).resolve().parent.parent


class TokenizerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE.read_bytes().decode("utf-8")
        cls.c_source = emit_c(PARSER.parse(cls.source))
        cls.exe = cls.enterClassContext(build(cls.c_source))

    def tokens(self, text):
        tokens = list(scan(self.exe, text))
        data = text.encode()
        start = 0
        for token in tokens[:-1]:
            self.assertEqual(token.start, start)
            self.assertGreater(token.end, start)
            self.assertEqual(data[start:token.end], token.text.encode())
            start = token.end
        self.assertEqual(start, len(data))
        self.assertEqual((tokens[-1].kind, tokens[-1].text, tokens[-1].start, tokens[-1].end),
                         ("Eof", "", start, start))
        return tokens

    def significant(self, text):
        return [(t.kind, t.text) for t in self.tokens(text) if t.kind not in TRIVIA | {"Eof"}]

    def test_self_tokenization(self):
        self.assertGreater(self_check(self.exe, self.source, self.c_source), 0)
        tokens = self.tokens(self.source)
        # The second pass must feed the parser, never re-lex with the host.
        with patch.object(PARSER, "lex", side_effect=AssertionError), \
             patch.object(PARSER, "parse", side_effect=AssertionError):
            self.assertEqual(rebuild(tokens), self.c_source)

    def test_examples(self):
        for path in sorted((ROOT / "examples").glob("[!.]*.slop")):
            with self.subTest(path=path):
                tokens = self.tokens(path.read_bytes().decode("utf-8"))
                self.assertFalse([t for t in tokens if t.kind in ERRORS])

    def test_names_and_numbers(self):
        self.assertEqual(self.significant("fn fn2 _tmp X9 a_b u32 0123 if iffy old out"),
                         [("Keyword", "fn"), ("Name", "fn2"), ("Name", "_tmp"),
                          ("Name", "X9"), ("Name", "a_b"), ("Name", "u32"),
                          ("Integer", "0123"), ("Keyword", "if"),
                          ("Name", "iffy"), ("Name", "old"), ("Name", "out")])
        self.assertEqual(self.significant("x" * 20000), [("Name", "x" * 20000)])

    def test_real_literals_and_boundaries(self):
        self.assertEqual(self.significant("-0.50 01.20E+03 42e-7 3E4"),
                         [("Operator", "-"), ("Real", "0.50"), ("Real", "01.20E+03"),
                          ("Real", "42e-7"), ("Real", "3E4")])
        self.assertEqual(self.significant(".5 1. 0..3 42.field 1.5..2.5"),
                         [("Punct", "."), ("Integer", "5"), ("Integer", "1"), ("Punct", "."),
                          ("Integer", "0"), ("Operator", ".."), ("Integer", "3"),
                          ("Integer", "42"), ("Punct", "."), ("Name", "field"),
                          ("Real", "1.5"), ("Operator", ".."), ("Real", "2.5")])
        for base, kind in (("1", "Integer"), ("1.25", "Real")):
            for suffix in ("e", "E+", "e-"):
                with self.subTest(base=base, suffix=suffix):
                    self.assertEqual(self.significant(base + suffix),
                                     [(kind, base), ("Name", suffix[0])] +
                                     [("Operator", sign) for sign in suffix[1:]])

    def test_generated_real_tokens(self):
        # Compare full token boundaries, including leftovers after a bad exponent.
        words = ("".join(parts) for parts in product(
            ("0", "003", "1.", ".5", "1.25", "0..3"), ("", "e", "E"),
            ("", "+", "-", "+-"), ("", "0", "032", "x", ".1")))
        source = " ".join(words)
        reference = re.compile(
            r"(?P<Real>[0-9]+(?:\.[0-9]+(?:[eE][+-]?[0-9]+)?|[eE][+-]?[0-9]+))"
            r"|(?P<Integer>[0-9]+)|(?P<Name>[A-Za-z][A-Za-z0-9]*)|(?P<Operator>\.\.|[-+])|(?P<Punct>\.)")
        expected = [(m.lastgroup, m.group()) for m in reference.finditer(source)]
        self.assertEqual(self.significant(source), expected)

    def test_longest_operator_wins(self):
        ops = "==> == = => -> ! != <= < >= > && || |> | +? +% +| -? -% -| *? *% *| + - * / % ? .. << >> & | ^ ~"
        self.assertEqual(self.significant(ops), [("Operator", x) for x in ops.split()])
        self.assertEqual(self.significant("a==>b?//c\nx..y"),
                         [("Name", "a"), ("Operator", "==>"), ("Name", "b"),
                          ("Operator", "?"), ("Name", "x"), ("Operator", ".."), ("Name", "y")])
        self.assertEqual(self.significant("()[]{},:."), [("Punct", x) for x in "()[]{},:."])

    def test_layout_and_byte_positions(self):
        self.assertEqual(self.tokens(" \t//🐉\r\nx\ry\n"), [
            Token("Space", " \t", 0, 2, 1, 1),
            Token("Comment", "//🐉", 2, 8, 1, 3),
            Token("Newline", "\r\n", 8, 10, 1, 9),
            Token("Name", "x", 10, 11, 2, 1),
            Token("Newline", "\r", 11, 12, 2, 2),
            Token("Name", "y", 12, 13, 3, 1),
            Token("Newline", "\n", 13, 14, 3, 2),
            Token("Eof", "", 14, 14, 4, 1),
        ])
        self.assertEqual(self.tokens(""), [Token("Eof", "", 0, 0, 1, 1)])
        self.assertEqual(self.tokens("// no newline")[0].kind, "Comment")

    def test_strings_and_recovery(self):
        text = r'"// 🐉 \" \\ \n \r \t"'
        self.assertEqual(self.significant(text), [("StringLit", text)])
        self.assertEqual(self.significant(r'"\q" ""'), [("BadEscape", r'"\q"'), ("StringLit", '""')])
        for incomplete in ['"', '"bad', '"bad\\', '"\\"']:
            with self.subTest(incomplete=incomplete):
                self.assertEqual(self.significant(incomplete), [("UnclosedString", incomplete)])
                self.assertEqual(self.significant(incomplete + "\r\nfn"),
                                 [("UnclosedString", incomplete), ("Keyword", "fn")])
        self.assertEqual(self.significant("🐉@\x00fn"), [("Invalid", "🐉"), ("Invalid", "@"),
                                                      ("Invalid", "\x00"), ("Keyword", "fn")])

    def test_cli_reports_errors_and_continues(self):
        command = [sys.executable, "-m", "bootstrap.lex"]
        result = subprocess.run(command, cwd=ROOT, input=b'@\nfn', capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual([json.loads(line)["kind"] for line in result.stdout.splitlines()],
                         ["Invalid", "Newline", "Keyword", "Eof"])
        result = subprocess.run(command, cwd=ROOT, input=b'a\xff', capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stderr), {"error": "invalid UTF-8", "start": 1})

    def test_seed_checks_mutation_and_args(self):
        for old, new, message in [
            ("let mut bad", "let bad", "cannot assign"),
            ("digit(c)", "digit(src)", "expected u8"),
            ("word(src,i)", "word(src)", "wrong number"),
        ]:
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, message):
                emit_c(PARSER.parse(self.source.replace(old, new)))

    def test_seed_rejects_stalled_scanner(self):
        modified = self.source.replace("j+1", "j+0", 1)
        self.assertNotEqual(modified, self.source)
        with build(emit_c(PARSER.parse(modified))) as exe:
            result = subprocess.run([exe], input=b"abc", capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 2)
            self.assertIn(b"loop measure did not decrease", result.stderr)


if __name__ == "__main__":
    unittest.main()
