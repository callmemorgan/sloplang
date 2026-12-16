"""The same editing surface must keep byte locations and whole-unit checks."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tools.focus import AmbiguousEdit, Diagnostic, Program, ROOT, replace_once, replace_range


class EditTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.file = Path(tmp) / "case.slop"

    def program(self, text):
        self.file.write_bytes(text.encode())
        return Program.load(self.file)

    def cli(self, *args, success=False):
        result = subprocess.run([sys.executable, "-m", "tools.focus", *args, "--json"],
                                capture_output=True, cwd=ROOT, timeout=10)
        self.assertEqual(result.returncode, 0 if success else 1, result.stderr)
        self.assertFalse(result.stderr if success else result.stdout)
        return json.loads(result.stdout if success else result.stderr)

    def test_real_argument_and_boundary(self):
        wrong = self.cli("letter", "--body", 'contains("abc",true)')
        self.assertEqual(wrong["code"], "argument_type")
        self.assertEqual((wrong["function"], wrong["callee"], wrong["argument"]),
                         ("letter", "contains", 2))
        self.assertEqual((wrong["expected"], wrong["actual"], wrong["body"]), ("u8", "Bool", [15, 19]))
        self.assertEqual(wrong["file"], "compiler/tokenizer.slop")
        end = self.cli("letter", "--body", 'contains("abc",c')
        self.assertEqual((end["expected"], end["body"]), (")", [16, 16]))
        self.assertGreater(end["original"]["start"], end["end"])

    def test_every_final_delimiter_in_the_compiler(self):
        program = Program.load()
        for name in program.names():
            body = program.body(name)
            if body[-1] in ")}]":
                with self.subTest(name=name):
                    with self.assertRaises(Diagnostic) as result:
                        program.check(name, body[:-1])
                    d = result.exception.fields
                    n = len(body[:-1].encode())
                    self.assertEqual(d["body"], [n, n])
                    self.assertEqual(d["function"], name)
                    # After a bare opening parenthesis both a Unit literal and
                    # a zero-argument call could still take an expression.
                    self.assertEqual(d["expected"], "expression" if body.endswith("()") else body[-1])

    def test_utf8_and_crlf_boundary(self):
        text = '// 🦕\r\nfn f()->Unit = ()\r\nfn main()->Unit = f()\r\n'
        program = self.program(text)
        for body, expected in [('print_line("é"', ")"), ("{\r\n ()", "}"),
                               ('{ let t = "🐉"\r\n print_num(widen(t[1', "]"), ("(", "expression")]:
            with self.subTest(body=body), self.assertRaises(Diagnostic) as caught:
                program.check("f", body)
            d = caught.exception.fields
            self.assertEqual(d["expected"], expected)
            self.assertEqual(d["body"], [len(body.encode())] * 2)
            prefix = text.split("()\r\nfn main")[0] + body
            self.assertEqual(d["file_span"], [len(prefix.encode())] * 2)
            self.assertEqual(d["line"], 2 + body.count("\n"))
            self.assertEqual(d["column"], len(prefix.split("\n")[-1].encode()) + 1)

    def test_another_function_stays_responsible(self):
        program = self.program("fn id(x:Bool)->Bool = x\r\nfn main()->Unit = print_num(id(1))")
        with self.assertRaises(Diagnostic) as failure:
            program.check("id", "true")
        d = failure.exception.fields
        self.assertEqual((d["line"], d["function"], d["callee"]), (2, "main", "id"))
        self.assertEqual((d["expected"], d["actual"]), ("Bool", "usize"))
        self.assertNotIn("body", d)

    def test_delimiter_directly_before_next_function(self):
        program = self.program("fn f()->Unit=()fn main()->Unit=f()")
        body = 'print_line("🐉"'
        with self.assertRaises(Diagnostic) as failure:
            program.check("f", body)
        d = failure.exception.fields
        self.assertEqual(d["body"], [len(body.encode())] * 2)
        self.assertEqual(d["expected"], ")")
        self.assertEqual(d["original"]["start"], d["end"])

    def test_missing_case_and_receiver(self):
        error = self.cli("show", "--file", "examples/reply.slop", "--body",
                         "match reply { Ok(n) => print_num(n), Failed(s) => print_line(s) }")
        self.assertEqual((error["code"], error["missing"]), ("missing_case", "Pending"))
        for call in ['write("hi")', 'write(mut self,"hi")']:
            error = self.cli("spelling", "--body", call)
            self.assertEqual((error["code"], error["receiver"], error["callee"]),
                             ("receiver_type", "self", "write"))
            self.assertEqual((error["actual"], error["expected"]), ("in Compiler", "mut Compiler"))
            self.assertEqual(error["file"], "compiler/compile.slop")

    def test_revision_bound_byte_ranges_never_write(self):
        text = 'fn main()->Unit = print_line("🦕 aa aa")'
        program = self.program(text)
        args = ("main", "--file", self.file)
        error = self.cli(*args, "--replace", "aa", "X")
        self.assertEqual(error["code"], "ambiguous_text")
        self.assertEqual(error["ranges"], [[17, 19], [20, 22]])
        self.assertFalse(error["more"])
        revision = error["revision"]
        self.assertEqual(revision, program.revision("main"))
        edit = (*args, "--range", "20", "22", "X")
        self.assertIn("--against", self.cli(*edit)["error"])
        self.assertEqual(self.cli(*edit, "--against", revision, success=True)["checked"], "main")
        self.assertIn(b"aa X", program.check_range("main", 20, 22, "X", revision))
        self.assertEqual(self.file.read_bytes(), text.encode())
        for start, end in [(-1, 0), (0, 300), (18, 10), (13, 14), (12, 15)]:
            with self.subTest(span=(start, end)), self.assertRaises(ValueError):
                replace_range(program.body("main"), start, end, "x")
        self.program(text + "\nfn new_fn()->Unit = ()\n")
        self.assertIn("stale", self.cli(*edit, "--against", revision)["error"])
        stale = self.cli(*args, "--replace", "aa", "Z", "--against", revision)
        self.assertIn("stale", stale["error"])
        self.assertNotIn("ranges", stale)
        with self.assertRaisesRegex(ValueError, "stale"):
            program.check_range("main", 20, 22, "X", revision)

    def test_range_cannot_change_interface_or_sibling(self):
        program = self.program("fn constant()->usize = 0 fn main()->usize = constant()")
        revision = program.revision("constant")
        for replacement in ["0 fn extra()->usize = 1", "0 //", "requires false = 0"]:
            with self.subTest(body=replacement), self.assertRaises(ValueError):
                program.check_range("constant", 0, 1, replacement, revision)

    def test_ambiguous_ranges_are_bounded_and_overlap(self):
        with self.assertRaises(AmbiguousEdit) as caught:
            replace_once("1" * 100, ["11", "2"])
        self.assertEqual(caught.exception.ranges, [[i, i + 2] for i in range(8)])
        self.assertTrue(caught.exception.more)

    def test_caller_queries(self):
        direct = self.cli("call_form", "--callers", success=True)
        self.assertEqual(direct["callers"], ["check_call"])
        self.assertNotIn("context", direct)
        group = self.cli("show", "--file", "examples/reply.slop", "--with-callers", success=True)
        self.assertEqual(group["callers"], ["main"])
        for declaration in ["type Reply =", "fn show(", "fn main("]:
            self.assertEqual(group["context"].count(declaration), 1)


if __name__ == "__main__":
    unittest.main()
