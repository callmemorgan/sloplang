"""Exercise the independent seed and the tools that build it."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from lark.exceptions import UnexpectedInput

from bootstrap import lex, sources
from bootstrap.seed import PARSER, emit_c


BASE = "type Token = Eof(usize)\nfn next_token(in src:[u8],i:usize)->Token = Eof(i)\n"


class SeedToolTests(unittest.TestCase):
    def test_valid_string_bytes_and_invalid_escapes(self):
        for text, expected in [('a\tb\x01c\0é', b'a\tb\x01c\0\xc3\xa9'),
                               (r'\"\\\n\r\t', b'"\\\n\r\t')]:
            code = emit_c(PARSER.parse(BASE + f'fn f()->Bytes = "{text}"\n'))
            self.assertIn('"' + ''.join(f'\\{b:03o}' for b in expected) + '"', code)
        for bad in (r'\u0041', r'\x41', r'\q', r'\b', r'\/'):
            with self.subTest(bad=bad), self.assertRaises(UnexpectedInput):
                PARSER.parse(BASE + f'fn f()->Bytes = "{bad}"\n')

    def test_unsupported_expressions_report_a_seed_error(self):
        for expr in ("()", "if true then { 1 } else 2"):
            with self.subTest(expr=expr), self.assertRaisesRegex(ValueError, "unsupported expression"):
                emit_c(PARSER.parse(BASE + f"fn f()->usize = {expr}\n"))

    def test_compiler_files_exclude_hidden_editor_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("tokenizer.slop", "parser.slop", "visible.slop", ".hidden.slop", "._parser.slop"):
                (root / name).touch()
            (root / ".#parser.slop").symlink_to(root / "missing.slop")
            with mock.patch.object(sources, "SOURCE", root / "tokenizer.slop"):
                self.assertEqual([p.name for p in sources.compiler_files()],
                                 ["tokenizer.slop", "parser.slop", "visible.slop"])

    def test_previous_source_resolves_only_bare_names_on_path(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(sources, "lower_previous") as lower:
            compiler = Path(tmp, "previous")
            compiler.touch(mode=0o700)
            for name, path in (("previous", tmp), (str(compiler), "")):
                with mock.patch.dict(os.environ, SLOPC=name, PATH=path):
                    sources.previous_source()
                    self.assertEqual(lower.call_args.args[1], [compiler.resolve()])
            with mock.patch.dict(os.environ, SLOPC="previous", PATH=""):
                with self.assertRaises(FileNotFoundError):
                    sources.previous_source()
            with mock.patch.dict(os.environ, SLOPC=""):
                self.assertEqual(sources.compiler_path(), sources.HERE.parent / "build/slopc")

    def test_lex_build_uses_configured_compiler_and_flags(self):
        with mock.patch.dict(os.environ, CC="my-cc '--name=a b'"), mock.patch.object(subprocess, "run") as run:
            with lex.build("source"):
                self.assertEqual(run.call_args.args[0][:3], ["my-cc", "--name=a b", "-std=c11"])

    def test_front_end_tools_report_lark_errors_without_tracebacks(self):
        script = """
import runpy, sys
from pathlib import Path
from unittest.mock import patch
with patch.object(Path, 'read_bytes', return_value=b'invalid source'):
    runpy.run_module(sys.argv.pop(), run_name='__main__', alter_sys=True)
"""
        for module in ("lex", "parse"):
            result = subprocess.run([sys.executable, "-c", script, "--check", f"bootstrap.{module}"],
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 1)
            self.assertTrue(result.stderr.startswith(f"slop-{module}:"), result.stderr)
            self.assertNotIn("Traceback", result.stderr)
