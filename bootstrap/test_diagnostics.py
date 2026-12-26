"""Check the native compiler's JSON diagnostics against its plain stderr."""

from itertools import permutations
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from bootstrap.sources import compiler_source


SLOPC = Path(__file__).resolve().parent.parent / "build/slopc"
PREFIX = "// 🐉\r\n".encode()


def compile_source(source, *flags):
    return subprocess.run([SLOPC, *flags], input=source, capture_output=True, timeout=10)


def accepts(source):
    """Compile a program with contracts, which only a file can have."""
    with tempfile.NamedTemporaryFile(suffix=".slop") as file:
        file.write(source)
        file.flush()
        return not compile_source(b"", "--file", file.name, "--no-verify").returncode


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

    def test_operators_that_read_like_two_conditions(self):
        def bits(op, operand, joined=""):
            return (f"{op} works on bits and binds tighter than a comparison, so this compares {operand}. "
                    f"Write {joined}({operand}) to keep this meaning")

        both, either = "&& to join two conditions or ", "|| to join two conditions or "
        rules = ("{} binds tighter than ==>, so the second ==> depends on both sides of it. "
                 "Put each rule in parentheses or in a clause of its own")
        head = "fn main()->usize "
        for clause, span, message in (
            ("ensures out>=1 & out<=31", "1 & out", bits("&", "1 & out", both)),
            ("requires 0==0 | 1==1 ensures out==0", "0 | 1", bits("|", "0 | 1", either)),
            ("ensures (0<=out) && 0<=out^1<=7", "out^1", bits("^", "out^1")),
            ("ensures out&1<=1<=2", "out&1", bits("&", "out&1", both)),
            ("ensures (out&1<=1<=2)", "out&1", bits("&", "out&1", both)),
            ("ensures 0<=1<=(out)|2", "(out)|2", bits("|", "(out)|2", either)),
            ("ensures (0<= // (\n out|2<=3)", "out|2", bits("|", "out|2", either)),
            ("ensures out==1 ==> 1==1 && out==2 ==> 2==2", None, rules.format("&&")),
            ("ensures out==1 ==> 1==1 || out==2 ==> 2==2", None, rules.format("||")),
        ):
            with self.subTest(clause=clause):
                self.check_error(f"{head}{clause} = 0".encode(), (span or clause.partition(" ")[2]).encode(), message, code="grouping")
        # A body has no chains, but a & there means the same mistake.
        self.check_error(b"fn main()->usize = if 1<=2 & 3<=4 then 1 else 0", b"2 & 3", bits("&", "2 & 3", both), code="grouping")
        for clause in ("ensures 0<=(out&1)<=1", "ensures 0<= // note\n ( out|2 )<=3", "ensures (out&1)<=(1)<=((2|1))", "ensures out&1==0",
                       "ensures out==0 && 1<=2+3<=9", "ensures 0<=out*2<=9", "ensures out==1 ==> out==2 ==> out==3",
                       "ensures out==1 && out==2 ==> out==3", "ensures (out==1 ==> 1==1) && (out==2 ==> 2==2)",
                       "ensures out==1 ==> (1==1 && out==2) ==> 2==2", "ensures out==1 ==> (1==1 && out==2 ==> 2==2)"):
            with self.subTest(clause=clause):
                self.assertTrue(accepts(f"{head}{clause} = 0".encode()))

    def test_a_pipeline_takes_no_bare_condition(self):
        source = b"fn no(b:Bool)->Bool = !b\nfn main()->usize = if @ then 1 else 0"
        note = "parentheses around a comparison, && or || before |>"
        for condition in (b"1==2 |> no", b"true && false |> no", b"true || false |> no", b"1+1<2 |> no"):
            with self.subTest(condition=condition):
                self.check_error(source.replace(b"@", condition), b"|>", note, category="syntax", expected=note)
        for condition in (b"(1==2) |> no", b"1==1 && (true |> no)", b"true |> no |> no", b"(1==2 && true) |> no"):
            with self.subTest(condition=condition):
                self.assertTrue(accepts(source.replace(b"@", condition)))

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
