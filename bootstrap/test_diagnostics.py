"""Check the native compiler's JSON diagnostics against its plain stderr."""

from itertools import permutations
import json
from pathlib import Path
import subprocess
import unittest

from bootstrap.sources import compiler_source


SLOPC = Path(__file__).resolve().parent.parent / "build/slopc"
PREFIX = "// 🐉\r\n".encode()


def compile_source(source, *flags):
    return subprocess.run([SLOPC, *flags], input=source, capture_output=True, timeout=10)


class DiagnosticTests(unittest.TestCase):
    def check_error(self, source, span, message, *flags, category="compile", code=None, **details):
        start = source.rindex(span)
        end = start + len(span)
        plain = compile_source(source, *flags)
        self.assertEqual(plain.returncode, 1, plain.stderr)
        self.assertEqual(plain.stderr, f"{category} {start} {end} {message}\n".encode())
        # The tree driver may already have streamed records before a parse error.
        if "--tree" not in flags:
            self.assertEqual(plain.stdout, b"")

        for options in permutations((*flags, "--json")):
            with self.subTest(options=options):
                result = compile_source(source, *options)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout, plain.stdout)
                self.assertEqual(len(result.stderr.splitlines()), 1)
                self.assertEqual(json.loads(result.stderr), {
                    "category": category, "code": code or category, "message": message,
                    "start": start, "end": end, **details,
                })

    def test_missing_entry_is_distinct_from_wrong_result(self):
        missing = b"fn helper()->usize = 1"
        wrong = b"fn main()->Bool = true"
        self.check_error(missing, missing, "missing fn main")
        self.check_error(wrong, wrong, "expected main returning Unit or usize")

    def test_type_mismatch_uses_byte_offsets(self):
        source = PREFIX + 'fn main()->usize = "茶"\r\n'.encode()
        self.check_error(source, '"茶"'.encode(), "type mismatch",
                         code="type_mismatch", expected="usize", actual="Bytes")

    def test_first_missing_case_in_declaration_order(self):
        match = b"match Ok { Done => 1, Ok => 0 }"
        source = (b"type Reply = Ok | Pending(usize) | Done | Error\r\n"
                  b"fn main()->usize = " + match + b"\r\n")
        self.check_error(source, match, "non-exhaustive match", code="missing_case",
                         expected="Pending", missing="Pending")

    def test_argument_number_counts_only_written_arguments(self):
        for args, number in [(b'self,true,"x"', 2), (b'true,"x"', 1)]:
            with self.subTest(args=args):
                source = (b"fn main()->Unit = ()\n"
                          b"fn test(self:Bytes)->Bool = starts_with(" + args + b")")
                self.check_error(source, b"true", "type mismatch", code="argument_type",
                                 expected="usize", actual="Bool", callee="starts_with",
                                 argument=number)

    def test_receiver_mode_mismatch(self):
        source = compiler_source().encode() + b"\nfn bad(in self:Parser)->Unit = "
        self.check_error(source + b"advance()", b"advance()", "receiver type mismatch", "--compiler",
                         code="receiver_type", expected="mut Parser", actual="in Parser",
                         callee="advance", receiver="self")
        self.check_error(source + b"advance(self)", b"self", "type mismatch", "--compiler",
                         code="argument_type", expected="mut Parser", actual="in Parser",
                         callee="advance", argument=1)

    def test_invalid_source(self):
        self.check_error(PREFIX + b"// \xe2\x82!", b"\xe2\x82", "invalid UTF-8",
                         "--compiler", category="lexical")
        self.check_error(PREFIX + "fn main()->usize = é".encode(), "é".encode(),
                         "Invalid", category="lexical")
        self.check_error(PREFIX + b'fn main()->Unit = print_line("x"\r\n', b"", ")",
                         "--tree", category="syntax", expected=")")
        self.check_error(b"fn main()->usize = missing", b"missing", "unknown local")

    def test_tree_depth_limit(self):
        # With 510 terms the file node exceeds the 512-level limit.
        fn = b"fn main()->usize = " + b"+".join([b"1"] * 510)
        self.check_error(PREFIX + fn + b"\r\n", fn, "tree depth", category="limit")

    def test_success_preserves_output_in_either_flag_order(self):
        program = PREFIX + b"fn main()->usize = 42\r\n"
        for flags, source in [((), program), (("--tree",), b"fn main()->usize = false"),
                              (("--compiler",), compiler_source().encode())]:
            plain = compile_source(source, *flags)
            self.assertEqual(plain.returncode, 0, plain.stderr)
            self.assertTrue(plain.stdout)
            self.assertEqual(plain.stderr, b"")
            for options in permutations((*flags, "--json")):
                with self.subTest(options=options):
                    result = compile_source(source, *options)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stderr, b"")
                    self.assertEqual(result.stdout, plain.stdout)

    def test_invalid_flags_are_usage_errors(self):
        for flags in [("--json", "--json"), ("--json", "--unknown"),
                      ("--tree", "--json", "--tree"), ("--compiler", "--compiler", "--json"),
                      ("--json", "--compiler", "--tree"), ("--tree", "--compiler", "--json")]:
            with self.subTest(flags=flags):
                result = compile_source(b"", *flags)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertTrue(result.stderr.startswith(b"usage: slopc "), result.stderr)


if __name__ == "__main__":
    unittest.main()
