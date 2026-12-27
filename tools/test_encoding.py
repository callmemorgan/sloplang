"""Exercise std.encoding directly with both Slop compilers."""

import codecs
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from benchmarks.test_baseline import PYTHON
from bootstrap.program_test import ROOT
from bootstrap.test_compiler import build_native
from tools.focus import DEFAULT_COMPILER


PROGRAM = """
use std.encoding.{encoding,decode,utf16_marked}

fn main(in data:[u8])->usize !{args,io,alloc,state} = {
  let mode = encoding(arg(0))
  if mode==usize_max() then { return 2 } else ()
  if argc()>1 then {
    print_num(mode)
    print_num(if utf16_marked(data) then 1 else 0)
    print_bytes(decode(data,mode))
  } else {
    scratch { print_bytes(decode(data,mode)) }
  }
  0
}
"""


class EncodingChecks:
    @classmethod
    def setUpClass(cls):
        cls.work = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        (cls.work / "std").mkdir()
        shutil.copy(ROOT / "std/encoding.slop", cls.work / "std")
        (cls.work / "main.slop").write_text(PROGRAM)
        generated = subprocess.check_output(
            [*cls.compiler, "--file", "main.slop", "--root", "."], cwd=cls.work, timeout=10
        )
        cls.exe = cls.work / "decode"
        build_native(generated, cls.exe)

    def check(self, name, raw, expected, *, status=0, info=False):
        with self.subTest(name=name, sample=raw[:12]):
            command = [self.exe, name] + (["info"] if info else [])
            result = subprocess.run(command, input=raw, cwd=self.work, capture_output=True, timeout=5)
            self.assertEqual(result.returncode, status, result.stderr)
            self.assertEqual(result.stderr, b"")
            self.assertEqual(result.stdout, expected)

    def test_mode_names(self):
        for mode, names in enumerate((
            "Auto", "NONE", "utf-8 Utf8", "UTF-16 utf16 utf-16LE Utf16Le", "utf-16be UTF16BE",
            "latin1 latin-1 iso-8859-1 iso_8859_1 Windows-1252 cp1252 x-cp1252 "
            "ascii us-ascii ansi_x3.4-1968 l1 cp819 ibm819 iso-ir-100",
        )):
            for name in names.split():
                self.check(name, b"", f"{mode}\n0\n".encode(), info=True)
        for name in ("", "bad", "utf-32", "utf_8", "utf-16-le", "iso8859-1", " utf-8 ", "auto none"):
            self.check(name, b"", b"", status=2)

    def test_auto_and_none_preserve_opaque_bytes(self):
        for raw in (b"", b"\xff", b"\xfe", b"\xef\xbb", b"A\0\xff\xc0\x80", b"\0A\0B"):
            self.check("auto", raw, raw)
            self.check("auto", codecs.BOM_UTF8 + raw, raw)
        for mark in (codecs.BOM_UTF8, codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE):
            self.check("none", mark + b"A\0\xff", mark + b"A\0\xff")
            self.check("auto", mark, b"")
            self.check("auto", mark * 2, codecs.BOM_UTF8)
        self.check("auto", codecs.BOM_UTF8 + b"\xff\xfeA\0", b"\xff\xfeA\0")

    def test_utf16_byte_order_and_scalar_boundaries(self):
        text = "\0\x7f\x80\u07ff\u0800\ud7ff\ue000\uffff\U00010000🐉\U0010ffff"
        for codec, mark in (("utf-16le", codecs.BOM_UTF16_LE), ("utf-16be", codecs.BOM_UTF16_BE)):
            raw = text.encode(codec)
            self.check(codec, raw, text.encode())
            self.check("auto", mark + raw, b"0\n1\n" + text.encode(), info=True)
            for name in ("auto", "utf-16", "utf-16le", "utf-16be", "utf-8", "cp1252"):
                self.check(name, mark + raw, text.encode())
            self.check(codec, codecs.BOM_UTF8, codecs.BOM_UTF8.decode(codec, "replace").encode())
        self.check("utf-16", text.encode("utf-16le"), text.encode())

    def test_utf16_consumes_one_bad_unit_at_a_time(self):
        # The final high surrogate and the trailing single byte each produce a replacement.
        units = [0xD800, 65, 0xDFFF, 0xD800, 0xD800, 0xDC00, 0xDBFF]
        for order, mode in (("little", "utf-16le"), ("big", "utf-16be")):
            raw = b"".join(n.to_bytes(2, order) for n in units)
            self.check(mode, raw + b"x", "\ufffdA\ufffd\ufffd\U00010000\ufffd\ufffd".encode())

    def test_utf8_replaces_invalid_prefixes_only_when_requested(self):
        for raw in (
            "café 🐉".encode(), b"\x80\xc0\x80\xc2a\xe1\x80b\xf0\x90\x80c",
            b"\xf5\x80\xe0\x9f\x80\xed\xa0\x80\xf0\x8f\x80\x80\xf4\x90\x80\x80",
            b"a" * 4095 + b"\xf0\x9f\x90\x89\xc3\xa9\xf1\x80\x85", bytes(range(256)),
        ):
            self.check("utf-8", raw, raw.decode("utf-8", "replace").encode())
            self.check("utf-8", codecs.BOM_UTF8 + raw, raw.decode("utf-8", "replace").encode())

    def test_code_unit_ranges_against_python_codecs(self):
        # An ASCII separator after each case detects lost bytes in error recovery.
        pairs = b"".join(bytes((a, b, 65)) for a in range(128, 256) for b in range(256))
        self.check("utf-8", pairs, pairs.decode("utf-8", "replace").encode())
        units = "".join(chr(n) + "A" for n in range(65536))
        for codec in ("utf-16le", "utf-16be"):
            raw = units.encode(codec, "surrogatepass")
            self.check(codec, raw, raw.decode(codec, "replace").encode())

    def test_utf8_mark_with_valid_text_takes_priority_over_a_legacy_label(self):
        text = "café 🦕".encode()
        for label in ("latin1", "cp1252", "ascii"):
            self.check(label, codecs.BOM_UTF8 + text, text)
            self.check(label, codecs.BOM_UTF8 * 2 + text, codecs.BOM_UTF8 + text)
            self.check(label, b"\xc3\xa9", "Ã©".encode())
            self.check(label, codecs.BOM_UTF8 + b"caf\xe9", "café".encode())

    def test_latin_labels_share_the_windows_table(self):
        raw = bytes(range(256))
        expected = "".join(
            chr(c) if c in (129, 141, 143, 144, 157) else bytes([c]).decode("cp1252") for c in raw
        ).encode()
        for name in ("cp1252", "windows-1252", "latin1", "iso-8859-1"):
            self.check(name, raw, expected)
            self.check(name, codecs.BOM_UTF8 + raw, expected)


class NativeEncodingTests(EncodingChecks, unittest.TestCase):
    compiler = [DEFAULT_COMPILER]


class PythonEncodingTests(EncodingChecks, unittest.TestCase):
    compiler = PYTHON
