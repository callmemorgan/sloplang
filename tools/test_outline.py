from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from benchmarks.test_baseline import PYTHON
from bootstrap.sources import SOURCE, compiler_files, compiler_source
from bootstrap.test_compiler import build_native
from tools.focus import DEFAULT_COMPILER, ROOT, declarations


OUTLINE = ROOT / "tools/outline.slop"


class OutlineChecks:
    @classmethod
    def setUpClass(cls):
        cls.work = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.exe = cls.work / "outline"
        generated = subprocess.check_output([*cls.compiler, "--file", OUTLINE, "--root", ROOT],
                                            cwd=cls.work, timeout=10)
        build_native(generated, cls.exe)

    def check_outline(self, source, output=b"", error=b""):
        result = subprocess.run([self.exe], input=source, cwd=self.work, capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 1 if error else 0, result.stderr)
        self.assertEqual(result.stderr, error)
        self.assertEqual(result.stdout, output)

    def test_new_token_needs_a_match_arm(self):
        source = SOURCE.read_bytes()
        changed = source.replace(b"type Token =", b"type Token = Extra(usize) |", 1)
        self.assertNotEqual(changed, source)
        (self.work / "compiler").mkdir()
        (self.work / "compiler/tokenizer.slop").write_bytes(changed)
        shutil.copy(OUTLINE, self.work)
        result = subprocess.run([*self.compiler, "--file", "outline.slop"], cwd=self.work,
                                capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(b"non-exhaustive match", result.stderr)
        self.assertEqual(result.stdout, b"")

    def test_standalone_command_needs_no_toolchain(self):
        folder = self.work / "standalone tool"
        (folder / "build").mkdir(parents=True)
        shutil.copy(ROOT / "slop", folder)
        shutil.copy(self.exe, folder / "build/slop-outline")
        result = subprocess.run([folder / "slop", "outline"], cwd=self.work, env={"PATH": ""},
                                input=b"fn id()->usize = 42\n", capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b"id\t0\n")
        self.assertFalse(result.stderr)

    def compare_parser(self, source):
        expected = b"".join(
            f"{node.children[0].text(source)}\t{node.start}\n".encode()
            for node in declarations(DEFAULT_COMPILER, source) if node.kind == "function"
        )
        self.check_outline(source, expected)

    def test_compiler_examples_and_outline_match_parser(self):
        for path in [*compiler_files(), *sorted((ROOT / "examples").glob("[!.]*.slop")), OUTLINE]:
            with self.subTest(file=path.name):
                self.compare_parser(path.read_bytes())
        self.compare_parser(compiler_source().encode())

    def test_comments_escapes_and_byte_offsets(self):
        # The first multibyte character crosses a 4 KiB input buffer boundary.
        source = b"//".ljust(4095) + (
            '🐉 fn hidden() {\r\n'
            'fn // fn ignored() ]\r\n\t_first2()->Bytes = "é \\" fn fake() {"\r\n'
            'fn next()->Unit = () fn fn2()->Unit = () // fn last()'
        ).encode()
        self.compare_parser(source)

    def test_no_functions(self):
        for source in (b"", b" \t\r\n// fn ignored()", b"type Maybe = Nothing | Just(usize)", b"fn"):
            with self.subTest(source=source):
                self.check_outline(source)

    def test_only_top_level_fn_followed_by_name(self):
        source = (b'fn outer()->Unit = { "}" // }\n fn inner() }\n'
                  b'(fn in_parens()) [fn in_brackets()] fn 1 number fn "x" string '
                  b'fn + op fn , punct fn true keyword fn tail()->usize =')
        self.check_outline(source, b"outer\t0\n" + f"tail\t{source.index(b'fn tail')}\n".encode())

    def test_lexical_errors_discard_all_output(self):
        prefix = 'fn ok()->Unit = () // 🐉\r\n'.encode()
        for bad, message in [(b"@", "invalid character"), ("🐉".encode(), "invalid character"),
                             (b'"bad\\q"', "invalid escape"), (b'"open\r\n', "unclosed string")]:
            with self.subTest(bad=bad):
                self.check_outline(prefix + bad + b" @", error=f"{message} at byte {len(prefix)}\n".encode())

    def test_invalid_utf8_in_comments_and_strings(self):
        prefix = b"fn ok()->Unit = ()\r\n"
        for start, bad in [(b'fn text()->Bytes = "', b'\xff"'), (b"// ", b"\xe2\x82"),
                           (b"@ // ", b"\xc0\x80")]:
            with self.subTest(bad=bad):
                error = f"invalid UTF-8 at byte {len(prefix + start)}\n".encode()
                self.check_outline(prefix + start + bad, error=error)


class NativeOutlineTests(OutlineChecks, unittest.TestCase):
    compiler = [DEFAULT_COMPILER]


class PythonOutlineTests(OutlineChecks, unittest.TestCase):
    compiler = PYTHON
