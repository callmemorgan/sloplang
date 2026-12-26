import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from bootstrap.sources import source_paths
from tools.focus import (DEFAULT_COMPILER, Program, ROOT, declaration_spans, declarations,
                         replace_once, source)


class FocusTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.file = Path(tmp) / "program.slop"

    def program(self, source):
        self.file.write_bytes(source.encode())
        return Program.load(self.file)

    def test_stalled_compiler_is_an_operational_error_without_a_source_span(self):
        self.file.write_text("fn main()->usize = 42")
        compiler = self.file.with_name("stall")
        compiler.write_text("#!/bin/sh\nexec /bin/sleep 60\n")
        compiler.chmod(0o700)
        cmd = [sys.executable, "-m", "tools.focus", "main", "--file", self.file,
               "--compiler", compiler, "--json"]
        env = dict(os.environ, SLOP_COMPILER_TIMEOUT="0.1")
        result = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout), (1, b""))
        self.assertEqual(json.loads(result.stderr), {"error": "slopc timed out after 0.1 seconds"})
        for invalid in ("0", "-1", "inf", "nan", "1e20", "slow"):
            with self.subTest(invalid=invalid), patch.dict(os.environ, SLOP_COMPILER_TIMEOUT=invalid):
                with self.assertRaisesRegex(ValueError, "SLOP_COMPILER_TIMEOUT"):
                    Program.load(self.file)

    def test_compiler_searches_path_but_honors_an_explicit_relative_path(self):
        self.file.write_text("fn main()->usize = 42")
        installed = self.file.parent / "bin"
        installed.mkdir()
        (installed / "local-slopc").symlink_to(DEFAULT_COMPILER)
        local = self.file.parent / "local-slopc"
        local.write_text("#!/bin/sh\nexit 7\n")
        local.chmod(0o700)
        command = [sys.executable, "-m", "tools.focus", "main", "--file", self.file]
        env = {"PATH": str(installed), "PYTHONPATH": str(ROOT), "SLOPC": "local-slopc"}
        for args, status in (([], 0), (["--compiler", "local-slopc"], 0),
                             (["--compiler", "./local-slopc"], 1)):
            result = subprocess.run([*command, *args], cwd=self.file.parent, env=env,
                                    capture_output=True, timeout=10)
            self.assertEqual(result.returncode, status, result.stderr)
            self.assertIn(b"exited 7" if status else b"main", result.stderr if status else result.stdout)

    def test_compact_edit_boundaries_match_all_top_level_nodes(self):
        # The grammar permits incomplete draft constructs in --tree and
        # --spans. Neither mode follows imports or performs type checking.
        def shape(node):
            return (node.kind, node.declaration_start, node.start, node.end,
                    node.children[0].start, node.children[0].end)

        unit = ('use missing.{T}\r\npub // π\r\nfn f(a:T)->T = a\r'
                'type R={a:usize} pub type K=A|B(T)\nfn main()->Unit=()')
        data = [source(None), unit.encode()]
        for directory in ("apps", "examples", "std"):
            data.extend(path.read_bytes() for path in source_paths(ROOT / directory, "**/*.slop"))
        for text in data:
            with self.subTest(prefix=text[:50]):
                expected = [shape(node) for node in declarations(DEFAULT_COMPILER, text)]
                actual = [shape(node) for node in declaration_spans(DEFAULT_COMPILER, text)]
                self.assertEqual(actual, expected)

    def test_spans_refuse_incompatible_modes_and_corrupt_metadata(self):
        for flags in (["--index"], ["--file", "fake.slop"], ["--target", "native"],
                      ["--compiler"], ["--tree"], ["--spans"]):
            result = subprocess.run([DEFAULT_COMPILER, "--spans", *flags], capture_output=True,
                                    input=b"fn main()->Unit=()", timeout=5)
            self.assertEqual((result.returncode, result.stdout), (2, b""))
        for records in ({}, [[]], [["function", 0, 0, 19, -1, 5]],
                        [["function", False, 0, 15, 3, 7]], [["function", 0, 0, 15, 3, 7]] * 2):
            with patch("tools.focus.native", return_value=json.dumps(records).encode()):
                with self.assertRaises(ValueError):
                    declaration_spans(DEFAULT_COMPILER, b"fn main()->Unit=()")

    def test_reserved_word_error_names_the_problem(self):
        result = subprocess.run([DEFAULT_COMPILER, "--json", "--spans"],
                                input=b"fn main()->Unit={ let match=1\nprint_num(match) }", capture_output=True)
        self.assertEqual((result.returncode, result.stdout), (1, b""))
        self.assertIn("reserved keyword", json.loads(result.stderr)["message"])

    def test_logical_old_is_part_of_the_contract_only(self):
        entry = ROOT / "examples/transfer.slop"
        program = Program.load(entry)
        self.assertEqual(program.context("transfer"), entry.read_text())
        self.assertNotIn("old", program.references("transfer")[0])

    def test_compiler_context(self):
        compiler = Program.load()
        self.assertIn("compile", compiler.names())
        self.assertIn("fn advance(mut self:Parser)->Unit", compiler.context("parse"))
        self.assertIn("ensure(Bool,Bytes)->Unit", compiler.context("advance"))
        self.assertIn("current:Lookahead", compiler.context("advance"))
        lookup = compiler.context("find_local")
        self.assertIn("locals:Vec[Binding]", lookup)
        self.assertIn("type Binding =", lookup)
        self.assertNotIn("type CompilerState =", lookup)
        self.assertNotIn("type SyntaxNode =", lookup)
        self.assertIn("saved_output:Bytes", compiler.context("reuse_definitions"))
        self.assertIn("fn parse(mut self:Parser)", compiler.context("parse"))
        self.assertIn("Name(usize)->Token", compiler.context("word"))
        self.assertNotIn("type Token", compiler.context("word"))
        self.assertNotIn("fn parse(", compiler.context("word"))
        compiler.check("word", compiler.body("word"), compiler.revision("word"))
        self.assertEqual(compiler.context("check_call").count(
            "type CallForm = FullArgs | InsertSelf | BadArity"), 1)
        compiler.check("check_call", compiler.body("check_call"), compiler.revision("check_call"))

    def test_bare_constructor_respects_local_scope(self):
        program = self.program("""type State = Idle | Busy
type Item = Count(usize)
fn parameter(Idle:usize)->usize = Idle
fn local()->Unit = { let mut Idle = 0
  print_num(Idle) }
fn index()->Unit = { for Idle in 0..2 { print_num(Idle) } }
fn pattern(x:Item)->usize = match x { Count(idle) => idle }
fn before()->Unit = { let Idle = Idle }
fn after()->Unit = { for Idle in 0..2 { print_num(Idle) }
  let x = Idle }
fn called(Idle:usize)->Unit = { let s = Idle() }
fn main()->Unit = ()
""")
        for name in ("parameter", "local", "index", "pattern"):
            self.assertNotIn("type State", program.context(name), name)
        for name in ("before", "after", "called"):
            self.assertIn("type State", program.context(name), name)
        program.check("main", "()")

    def test_compiler_sums_are_projected_once(self):
        # Use the real parser and a small compiler unit so each dependency is
        # visible in isolation, including sums in callee signatures only.
        forms = "type CallForm = FullArgs | InsertSelf | BadArity"
        payload = "type Reply = Ok(usize) | Pending"
        source = f"""type Token = Name(usize) | Integer(usize)
{forms}
{payload}
type Unused = Other
fn call_form(expected given:usize)->CallForm = if expected==given then FullArgs else InsertSelf
fn check_call()->usize = match call_form(2,1) {{ FullArgs => 0, InsertSelf => 1 }}
fn takes(form:CallForm)->usize = 0
fn bare()->Unit = {{ let x = BadArity }}
fn calls()->Unit = {{ let x = Ok(2) }}
fn via_result()->Unit = {{ let x = call_form(2,1) }}
fn via_param()->Unit = {{ let x = takes(unknown()) }}
fn via_arm()->usize = match unknown() {{ BadArity => 1 }}
fn scanner()->Token = Name(0)
"""
        with patch("tools.focus.compiler_source", return_value=source):
            program = Program.load()
        for target in ("call_form", "check_call", "takes", "bare", "via_result", "via_param", "via_arm"):
            with self.subTest(target=target):
                context = program.context(target)
                self.assertEqual(context.count(forms), 1)
                self.assertNotIn("type Token", context)
                self.assertNotIn("type Unused", context)
                self.assertNotIn("type Reply", context)
        self.assertIn("fn call_form(expected given:usize)->CallForm\n", program.context("check_call"))
        self.assertEqual(program.context("calls"), payload + "\nfn calls()->Unit = { let x = Ok(2) }\n")
        self.assertEqual(program.context("scanner"), "Name(usize)->Token\nfn scanner()->Token = Name(0)\n")
        revision = program.revision("check_call")
        changed = source.replace(forms, forms + " | NewCase")
        with patch("tools.focus.compiler_source", return_value=changed):
            with self.assertRaisesRegex(ValueError, "stale"):
                program.check("check_call", "0", revision)

    def test_direct_callees_only_and_implicit_self(self):
        program = self.program("""fn helper(x:usize)->usize = x+1
fn plus(self y:usize)->usize = helper(self)+y
fn bump(self:usize)->usize = plus(1)+plus(2)
fn main()->Unit = print_num(bump(1))
""")
        self.assertEqual(program.context("bump"),
                         "fn plus(self y:usize)->usize\nfn bump(self:usize)->usize = plus(1)+plus(2)\n")
        self.assertIn("print_num(integer)->Unit", program.context("main"))
        self.assertNotIn("helper", program.context("main"))
        program.check("bump", "plus(4)")
        program.check("bump", "helper(self)")
        with self.assertRaisesRegex(ValueError, "type mismatch"):
            program.check("bump", 'plus("x")')

    def test_typed_local_mentions_an_otherwise_invisible_type(self):
        program = self.program("""type Row = {position:usize}
type Choice[T] = Missing | Present(T)
type Hidden = Vacant
fn main()->Unit = {
  let mut Vacant:i16 = -10
  let r:Choice[Row] = Missing
  write_num(u32(8))
  print_num(Vacant)
}
""")
        context = program.context("main")
        self.assertIn("type Row =", context)
        self.assertIn("type Choice[T]", context)
        self.assertNotIn("type Hidden =", context)
        self.assertIn("u32(integer)->u32", context)
        self.assertIn("write_num(integer)->Unit", context)
        program.check("main", program.body("main"))

    def test_standard_library_edits_use_the_core_prelude(self):
        program = Program.load(ROOT / "std/core.slop")
        self.assertIn("core_require(Bool,Bytes)->Unit", program.context("parse_num"))
        self.assertEqual(program.check("number_text", program.body("number_text")),
                         (ROOT / "bootstrap/core.h").read_bytes())
        # Paths with the same basename do not select the private prelude.
        other = self.file.with_name("core.slop")
        other.write_text("fn main()->Unit = ()")
        self.assertNotIn("core_require", Program.load(other).signatures)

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
