import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from tools.focus import DEFAULT_COMPILER, Program, ROOT, replace_once


class FocusTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.file = Path(tmp) / "program.slop"

    def program(self, source):
        self.file.write_bytes(source.encode())
        return Program.load(self.file)

    def test_compiler_context(self):
        compiler = Program.load()
        self.assertIn("compile", compiler.names())
        self.assertIn("advance(self:mut Parser)->Unit", compiler.context("parse"))
        self.assertIn("fn parse(mut self:Parser)", compiler.context("parse"))
        self.assertIn("Name(usize)->Token", compiler.context("word"))
        self.assertNotIn("fn parse(", compiler.context("word"))
        compiler.check("word", compiler.body("word"), compiler.revision("word"))

    def test_direct_callees_only_and_implicit_self(self):
        program = self.program("""fn helper(x:usize)->usize = x+1
fn plus(self y:usize)->usize = helper(self)+y
fn bump(self:usize)->usize = plus(1)+plus(2)
fn main()->Unit = print_num(bump(1))
""")
        self.assertEqual(program.context("bump"),
                         "fn plus(self y:usize)->usize\nfn bump(self:usize)->usize = plus(1)+plus(2)\n")
        self.assertIn("print_num(usize)->Unit", program.context("main"))
        self.assertNotIn("helper", program.context("main"))
        program.check("bump", "plus(4)")
        program.check("bump", "helper(self)")
        with self.assertRaisesRegex(ValueError, "type mismatch"):
            program.check("bump", 'plus("x")')

    def test_bytes_grouping_and_comments(self):
        program = self.program('// 🐉\r\nfn main()->usize // =\r\n= ((2+3)) // comment\r\n')
        self.assertEqual(program.body("main"), "((2+3))")
        program.check("main", "42")
        self.assertEqual(program.data, self.file.read_bytes())

    def test_match_context_keeps_unhandled_variants(self):
        program = self.program("""type Reply = Ok(usize) | Pending
type Color = Blue | Green
fn get()->Reply = Pending
fn main()->usize = match get() { Ok(n) => n }
""")
        context = program.context("main")
        self.assertIn("type Reply = Ok(usize) | Pending", context)
        self.assertNotIn("Color", context)
        with self.assertRaisesRegex(ValueError, "non-exhaustive"):
            program.check("main", program.body("main"))
        program.check("main", "match get() { Ok(n) => n, Pending => 0 }")

    def test_replace_only_a_unique_fragment_of_the_body(self):
        program = self.program("fn main()->usize = 111+1")
        for bad in ("", "main", "1", "11", "absent"):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "exactly one"):
                replace_once(program.body("main"), [bad, "0"])
        body = replace_once(program.body("main"), ["+1", "+10"])
        self.assertEqual(body, "111+10")
        self.assertIn(b"size_t)10", program.check("main", body))
        self.assertEqual(program.data, self.file.read_bytes())

    def test_cannot_inject_or_hide_declarations(self):
        program = self.program("fn old_value()->usize = 1 fn main()->usize = old_value()")
        for body in ["2 fn extra()->usize = 0", "2 //", "2 fn main()->usize = 42 //",
                     "ensures true = 2", "2 fn old_value(x:usize)->usize = x"]:
            with self.subTest(body=body), self.assertRaises(ValueError):
                program.check("old_value", body)
        self.assertEqual(program.data, self.file.read_bytes())

    def test_stale_interface_and_wrong_target(self):
        program = self.program("fn id(x:usize)->usize = x\nfn main()->usize = id(2)")
        revision = program.revision("main")
        with self.assertRaisesRegex(ValueError, "stale"):
            program.check("id", "x+1", revision)
        new = self.program("fn id(x:Bool)->Bool = x\nfn main()->usize = id(2)")
        for p in (new, program):
            with self.assertRaisesRegex(ValueError, "stale"):
                p.check("main", "2", revision)
        new.check("main", "2")
        # The edited function itself is fine but the other declaration is not.
        with self.assertRaisesRegex(ValueError, "type mismatch"):
            new.check("id", "true")

    def test_stale_binary(self):
        self.file.write_text("fn main()->usize = 0")
        compiler = shutil.copy(DEFAULT_COMPILER, self.file.with_name("slopc"))
        program = Program.load(self.file, compiler)
        revision = program.revision("main")
        # Changing the compiler invalidates a revision even before re-parsing.
        Path(compiler).unlink()
        Path(compiler).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "stale"):
            program.check("main", "42", revision)

    def test_cli(self):
        program = self.program("fn main()->usize = 0")
        cmd = [sys.executable, "-m", "tools.focus", "main", "--file", self.file,
               "--compiler", DEFAULT_COMPILER]
        plain = subprocess.check_output(cmd, cwd=ROOT).decode()
        self.assertEqual(plain, program.context("main"))
        obj = json.loads(subprocess.check_output([*cmd, "--json"], cwd=ROOT))
        self.assertEqual(obj["context"], plain)
        self.assertNotIn(obj["revision"], plain)
        command = [*cmd, "--body", "-", "--against", obj["revision"], "--json"]
        result = subprocess.check_output(command, cwd=ROOT, input=b"42")
        self.assertEqual(json.loads(result)["checked"], "main")
        small = [*cmd, "--replace", "0", "3", "--against", obj["revision"]]
        self.assertEqual(subprocess.check_output(small, cwd=ROOT), b"checked main\n")
        patch = [*cmd, "--patch", "--against", obj["revision"]]
        self.assertEqual(subprocess.check_output(patch, input=b'["0","1+2"]', cwd=ROOT), b"checked main\n")
        for bad_pair in (b'["0",false]', b'{"0":"1","1":"2"}', b'["0"]', b'["0","1","2"]'):
            result = subprocess.run(patch, cwd=ROOT, input=bad_pair, capture_output=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn(b"pair of strings", result.stderr)
        wrong = subprocess.run([*cmd, "--replace", "0", "false"], cwd=ROOT, capture_output=True)
        self.assertEqual(wrong.returncode, 1)
        self.assertIn(b"type mismatch", wrong.stderr)
        bad = subprocess.run(command, cwd=ROOT, input=b"true", capture_output=True)
        self.assertEqual(bad.returncode, 1)
        self.assertFalse(bad.stdout)
        self.assertEqual(json.loads(bad.stderr)["error"], "compile body 0 4 type mismatch")
        self.assertEqual(program.data, self.file.read_bytes())
