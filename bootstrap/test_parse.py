import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from lark import Token

from bootstrap.parse import PARSER_SOURCE, ParseError, as_json, front_end_source, parse, self_check
from bootstrap.seed import PARSER, SOURCE, emit_c


ROOT = Path(__file__).resolve().parent.parent


def shape(node):
    if isinstance(node, Token):
        return str(node)
    return (node.data, *map(shape, node.children))


class ParserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from bootstrap.lex import build

        cls.source = front_end_source()
        cls.seed = PARSER.parse(cls.source)
        cls.c = emit_c(cls.seed, parser=True)
        cls.exe = cls.enterClassContext(build(cls.c))

    def body(self, expr):
        tree = parse(self.exe, f"fn f()->u32 = {expr}".encode())
        return tree.children[0].children[-1]

    def test_bootstrap(self):
        self_check(self.exe, self.source, self.seed, self.c)
        # The first build needs Lark. A built parser can read both files on its own.
        with patch.object(PARSER, "parse", side_effect=AssertionError), \
             patch.object(PARSER, "parse_interactive", side_effect=AssertionError), \
             patch.object(PARSER, "lex", side_effect=AssertionError):
            tokenizer = parse(self.exe, SOURCE.read_bytes())
            parser = parse(self.exe, PARSER_SOURCE.read_bytes())
            self.assertEqual(tokenizer.children + parser.children, self.seed.children)

    def test_examples(self):
        expected = {
            "advance": ["branch", "requires", "ensures", "compare"],
            "gap": ["branch", "sub"],
            "mid": ["requires", "ensures", "add", "binary"],
            "transfer": ["exclusive", "block", "assign"],
            "meter": ["record", "where", "variant", "arm", "match", "try", "store"],
            "pipeline": ["generics", "lambda", "borrowed", "type_apply", "index"],
        }
        for name, kinds in expected.items():
            with self.subTest(name=name):
                root = parse(self.exe, (ROOT / "examples" / f"{name}.slop").read_bytes())
                actual = {n.data for n in root.iter_subtrees()}
                self.assertTrue(set(kinds) <= actual, set(kinds) - actual)

    def test_precedence_and_associativity(self):
        a, b, c = [("variable", name) for name in "abc"]
        self.assertEqual(shape(self.body("a+b*c")), ("add", a, ("binary", b, "*", c)))
        self.assertEqual(shape(self.body("(a+b)*c")), ("binary", ("add", a, b), "*", c))
        self.assertEqual(shape(self.body("a-b-c")), ("sub", ("sub", a, b), c))
        self.assertEqual(shape(self.body("a ==> b ==> c")), ("binary", a, "==>", ("binary", b, "==>", c)))
        self.assertEqual(shape(self.body("a < b <= c")), ("compare", a, "<", b, "<=", c))
        self.assertEqual(shape(self.body("!a || b && c?")),
                         ("either", ("negate", a), ("both", b, ("try", c))))
        self.assertEqual(shape(self.body("a |> b\n |> c")), ("pipe", ("pipe", a, "b"), "c"))
        self.assertEqual(shape(self.body("a+b |> f[T](c)?")),
                         ("try", ("pipe", ("add", a, b), ("type_apply", "f", "T"), c)))

    def test_layout_and_spans(self):
        self.assertEqual(shape(self.body("(a\n - b)")), shape(self.body("a-b")))
        self.assertEqual(shape(self.body("{ a\n -b }")),
                         ("block", ("variable", "a"), ("minus", ("variable", "b"))))
        data = '// 🐉\r\nfn f( )->u32 = "é" // comment'.encode()
        fn = as_json(parse(self.exe, data))["children"][0]
        self.assertEqual(data[fn["start"]:fn["end"]].decode(), 'fn f( )->u32 = "é"')
        name, params, result, body = fn["children"]
        self.assertEqual((name["text"], result["text"]), ("f", "u32"))
        self.assertEqual(params["start"], params["end"])
        self.assertEqual(data[body["start"]:body["end"]].decode(), '"é"')

    def test_range_bounds_are_expressions(self):
        loop = self.body("{ for i in a+1..b-1 { use_it(i) } }").children[0]
        self.assertEqual(shape(loop), ("range_loop", "i",
            ("add", ("variable", "a"), ("number", "1")),
            ("sub", ("variable", "b"), ("number", "1")),
            ("call", "use_it", ("variable", "i"))))

    def test_decimal_literal_shapes_and_spans(self):
        for literal in ("1.0", "003.40E+5", "12e-3", "7E4"):
            with self.subTest(literal=literal):
                tree = self.body("-" + literal)
                self.assertEqual(shape(tree), ("minus", ("real", literal)))
                leaf = tree.children[0].children[0]
                self.assertEqual(leaf.type, "REAL")
                self.assertEqual((leaf.start_pos, leaf.end_pos), (15, 15 + len(literal)))
        self.assertEqual(shape(self.body("1.member")), ("project", ("number", "1"), "member"))
        self.assertEqual(shape(self.body("a[0..3]")), ("slice", "a", ("number", "0"), ("number", "3")))
        for invalid in (".5", "1.", "2e", "2.0e-", "2E+x"):
            with self.subTest(invalid=invalid), self.assertRaises(ParseError):
                self.body(invalid)

    def test_module_record_and_call_shapes(self):
        data = (b"use compiler.positions.{FileId,Span}\n"
                b"pub type Entry = {src:Span}\n"
                b"pub fn inspect(e:Entry)->usize = origin(e.src,FileId(0)).start.raw")
        use, record, export = parse(self.exe, data).children
        self.assertEqual(shape(use), ("use", ("path", "compiler", "positions"), "FileId", "Span"))
        self.assertEqual(shape(record), ("public", ("record", "Entry", ("field_decl", "src", "Span"))))
        self.assertEqual(export.data, "public")
        # CallSite and the emitter both rely on child zero naming the callee,
        # followed by the written arguments. Project only after the call.
        body = export.children[0].children[-1]
        call = ("call", "origin", ("field", "e", "src"), ("call", "FileId", ("number", "0")))
        self.assertEqual(shape(body), ("project", ("project", call, "start"), "raw"))

    def test_diagnostics(self):
        for expr, expected in [
            ("(a+b", ")"), ("if a then b", "else"), ("x+", "expression"),
            ("f(a,)", "expression"), ("{ let n = 2", "}"),
            ("{ a.b+1 = 3 }", "writable place"), ("{ a b }", "newline or }"),
            ("x y", "fn or type"), ("a[2", "]"),
        ]:
            with self.subTest(expr=expr), self.assertRaises(ParseError) as caught:
                self.body(expr)
            self.assertEqual(caught.exception.diagnostic["expected"], expected)
        with self.assertRaises(ParseError) as caught:
            parse(self.exe, b"// input\r\nfn bad(x:u32 ->u32 = x")
        self.assertEqual(caught.exception.diagnostic, {
            "error": "syntax", "start": 23, "end": 25, "line": 2, "column": 14,
            "expected": ")", "found": "->",
        })

    def test_lexical_errors(self):
        for text, detail in [(b"@", "Invalid"), (b'"a', "UnclosedString"),
                             (b'"\\q"', "BadEscape"), (b"\xff", "invalid UTF-8")]:
            with self.subTest(text=text), self.assertRaises(ParseError) as caught:
                parse(self.exe, b"fn g()->u8 = " + text)
            self.assertEqual(caught.exception.diagnostic["error"], "lexical")
            self.assertEqual(caught.exception.diagnostic["detail"], detail)

    def test_nesting_limit(self):
        with self.assertRaises(ParseError) as caught:
            self.body("(" * 2000 + "x" + ")" * 2000)
        self.assertEqual(caught.exception.diagnostic["error"], "limit")

    def test_cli_failure_has_no_partial_tree(self):
        result = subprocess.run([sys.executable, "-m", "bootstrap.parse"], cwd=ROOT,
                                input=b"fn a()->u32 = 1\nfn b(", capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"")
        self.assertEqual(json.loads(result.stderr)["found"], "EOF")


if __name__ == "__main__":
    unittest.main()
