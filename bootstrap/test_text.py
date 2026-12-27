"""UTF-8 text construction, zero-copy views and the scalar boundary contract."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from bootstrap.program_test import ROOT
from bootstrap.sources import compiler_path
from bootstrap.test_stream import build_strict


ENTRY = ROOT / "examples/text.slop"
ZIG = os.environ.get("ZIG", "zig")


def translate(*options, source=None):
    args = [compiler_path(), "--file", ENTRY, "--json", *options]
    if source is None:
        return subprocess.check_output(args, timeout=15)
    return subprocess.run([*args, "--overlay-stdin"], input=source.encode(), capture_output=True, timeout=15)


# Exercise the actual Slop functions. Only wrap the validation call to
# check that neither slicing nor counting validates the input again.
TRACK = rb"""
static unsigned validations;
#if defined(__GNUC__) || defined(__clang__)
__attribute__((noinline))
#endif
static size_t measured(Bytes b) { ++validations; return sl_utf8_error(b); }
#define sl_utf8_error measured
"""
DRIVER = rb"""
int main(void) {
    slop_program_init(0,NULL);
    Bytes data = slop_entry_input();
    ty_0R0 r = sl_1_from_utf8(data);
    if (r.tag != 1) return 1;
    ty_1_Text t = r.data.p_Ok;
    if (sl_1_byte_len(t) != data.len || sl_1_text_bytes(t).data != data.data) return 2;
    if (sl_1_scalar_count(t) != 0x110000 - 0x800) return 3;
    size_t start = 0;
    for (unsigned cp = 0; cp < 0x110000; ++cp) {
        if (0xd800 <= cp && cp < 0xe000) continue;
        size_t width = cp < 0x80 ? 1 : cp < 0x800 ? 2 : cp < 0x10000 ? 3 : 4;
        for (size_t j=0; j < width; ++j) {
            if (sl_1_is_boundary(t,start+j) != (j==0)) return 4;
            if (!j) continue;
            ty_0R1 cut = sl_1_text_slice(t,start,start+j);
            if (cut.tag != 2 || cut.data.p_Err.tag != 3 ||
                cut.data.p_Err.data.p_1_SplitCodePoint != start+j) return 5;
        }
        ty_0R1 slice = sl_1_text_slice(t,start,start+width);
        if (slice.tag != 1) return 6;
        Bytes view = sl_1_text_bytes(slice.data.p_Ok);
        if (view.data != data.data+start || view.len != width || sl_1_scalar_count(slice.data.p_Ok) != 1) return 7;
        start += width;
    }
    if (start != data.len || !sl_1_is_boundary(t,start) || sl_1_is_boundary(t,SIZE_MAX)) return 8;
    if (sl_1_text_slice(t,start,start).tag != 1 || validations != 1) return 9;
    uint8_t answer[256+65536];
    size_t used = 0;
    for (unsigned n = 1; n <= 2; ++n) {
        unsigned stop = n == 1 ? 256 : 65536;
        for (unsigned i = 0; i < stop; ++i) {
            uint8_t pair[2] = {(uint8_t)i, (uint8_t)(i>>8)};
            ty_0R0 parsed = sl_1_from_utf8((Bytes){pair,n});
            if (parsed.tag == 1) answer[used++] = (uint8_t)n;
            else if (parsed.tag == 2 && parsed.data.p_Err.f_offset < n)
                answer[used++] = (uint8_t)parsed.data.p_Err.f_offset;
            else return 10;
        }
    }
    if (fwrite(answer, 1, used, stdout) != used) return 11;
    return finish_program(0);
}
"""


def expected(data):
    try:
        data.decode("utf-8")
        return len(data)
    except UnicodeDecodeError as error:
        return error.start


class TextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = Path(cls.enterClassContext(tempfile.TemporaryDirectory())).resolve()
        cls.exe = cls.work / "text"
        build_strict(cls.exe, translate())

    def run_text(self, data, *args, out=b"", error=b"", status=0):
        result = subprocess.run([self.exe, *map(str, args)], input=data, capture_output=True, timeout=10)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (status, out, error), (data[:80], args))

    def test_opaque_construction_and_lifetime(self):
        for body, code in [
            ("fn bad(d:Bytes)->Text = Text(d)", "private_constructor"),
            ("fn bad(t:Text)->Bytes = t.data", "opaque_field"),
            ("fn bad(d:Bytes)->Text = d", "type_mismatch"),
            ('fn bad()->Result[Text,InvalidUtf8] = { scratch { return from_utf8("hello") }\n from_utf8("") }',
             "scratch value cannot escape"),
        ]:
            source = "use std.text.{Text,from_utf8,InvalidUtf8}\n" + body + "\nfn main()->Unit = ()"
            result = translate(source=source)
            self.assertEqual(result.returncode, 1)
            detail = json.loads(result.stderr)
            self.assertTrue(detail["code"] == code or code in detail["message"], detail)

    def test_every_range_in_mixed_text_and_empty_input(self):
        original = "a\0é中🎯e\u0301"
        data = original.encode()
        points = {len(original[:i].encode()) for i in range(len(original)+1)}
        self.run_text(data, out=f"bytes {len(data)}\nscalars {len(original)}\n".encode())
        self.run_text(b"", out=b"bytes 0\nscalars 0\n")
        self.run_text(b"", 0, 0)
        for lo in range(len(data)+2):
            for hi in range(len(data)+2):
                if lo > hi:
                    error = b"reversed range\n"
                elif hi > len(data):
                    error = f"past end at byte {hi}\n".encode()
                elif lo not in points or hi not in points:
                    at = lo if lo not in points else hi
                    error = f"split code point at byte {at}\n".encode()
                else:
                    self.run_text(data, lo, hi, out=data[lo:hi])
                    continue
                self.run_text(data, lo, hi, status=1, error=error)

    def test_first_bad_sequence_and_usage(self):
        for tail in (b"\x80", b"\xc0\x80", b"\xc2", b"\xe0\x9f\xbf", b"\xed\xa0\x80",
                     b"\xf0\x90", b"\xf0\x8f\xbf\xbf", b"\xf4\x90\x80\x80", b"\xf5\x80\x80\x80"):
            for before in (b"", b"01234567", "aé\0🎯".encode()):
                data = before + tail
                self.run_text(data, status=1, error=f"invalid UTF-8 at byte {expected(data)}\n".encode())
        for args in [(0,), ("-1", 1), (0, "x"), ("", 2), (0, "9"*100)]:
            self.run_text(b"ok", *args, status=2, error=b"usage: text [START END]\n")

    def check_target(self, target):
        unit = translate("--target", target)
        self.assertEqual(unit.count(b"\nint main("), 1)
        driver = unit.split(b"\nint main(")[0].replace(b'#include "system.h"', b'#include "system.h"\n'+TRACK) + DRIVER
        if target == "native":
            exe = self.work / "boundaries"
            build_strict(exe, driver)
            command = [exe]
        else:
            wasm = self.work / "boundaries.wasm"
            subprocess.run([ZIG, "cc", "-target", target, "-std=c11", "-O2", "-I", ROOT / "bootstrap",
                            "-x", "c", "-", "-o", wasm], input=driver, check=True, timeout=120)
            command = ["node", "--no-warnings", "-e", """
const { WASI } = require("node:wasi")
const wasi = new WASI({version:"preview1", returnOnExit:true})
const mod = new WebAssembly.Module(require("node:fs").readFileSync(process.argv[1]))
const app = new WebAssembly.Instance(mod, {wasi_snapshot_preview1:wasi.wasiImport})
process.exitCode = wasi.start(app)
""", wasm]
        with tempfile.TemporaryFile() as source, tempfile.TemporaryFile() as output:
            for low, high in ((0, 0xd800), (0xe000, 0x110000)):
                source.write("".join(map(chr, range(low, high))).encode())
            source.seek(0)
            subprocess.run(command, stdin=source, stdout=output, check=True, timeout=30)
            output.seek(0)
            actual = output.read()
        want = bytes(expected(i.to_bytes(n, "little")) for n in (1, 2) for i in range(256**n))
        self.assertTrue(actual == want)

    def test_native_scalars_and_short_inputs(self):
        self.check_target("native")

    @unittest.skipUnless(shutil.which(ZIG) and shutil.which("node"), "requires Zig and Node for WASI execution")
    def test_wasi_scalars_and_short_inputs(self):
        self.check_target("wasm32-wasi")


if __name__ == "__main__":
    unittest.main()
