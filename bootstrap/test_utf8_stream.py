"""Check incremental UTF-8 at every scalar split and across real input blocks."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from bootstrap.program_test import ROOT
from bootstrap.sources import compiler_path
from bootstrap.test_stream import build_strict


ENTRY = ROOT / "examples/check_utf8.slop"
ZIG = os.environ.get("ZIG", "zig")
DRIVER = rb"""
// Keep the batch reader separate. GCC's inliner would otherwise
// diagnose the unreachable eight-byte fast path on a two-byte array.
#if defined(__GNUC__) || defined(__clang__)
__attribute__((noinline))
#endif
static size_t batch_error(Bytes data) { return sl_utf8_error(data); }
static int accepted(ty_1_Utf8Check s, size_t bytes, size_t scalars) {
    ty_0R0 r = sl_1_finish_utf8(&s);
    return r.tag == 1 && r.data.p_Ok.f_bytes == bytes && r.data.p_Ok.f_scalars == scalars;
}
static int rejected(ty_1_Utf8Check s, size_t offset) {
    ty_0R0 r = sl_1_finish_utf8(&s);
    return r.tag == 2 && r.data.p_Err.tag == 1 && r.data.p_Err.data.p_1_BadSequence == offset;
}
int main(void) {
    slop_program_init(0,NULL);
    Bytes all = read_stdin(8*1024*1024);
    size_t offset = 0;
    ty_1_Utf8Check single = sl_1_utf8_check();
    for (unsigned cp=0; cp<0x110000; ++cp) {
        if (0xd800 <= cp && cp < 0xe000) continue;
        size_t n = cp < 128 ? 1 : cp < 2048 ? 2 : cp < 65536 ? 3 : 4;
        for (size_t j=0; j<n; ++j)
            sl_1_feed_utf8(&single,slice(all,offset+j,offset+j+1));
        for (size_t j=0; j<=n; ++j) {
            ty_1_Utf8Check s = sl_1_utf8_check();
            sl_1_feed_utf8(&s,SL_BYTES("ab"));
            sl_1_feed_utf8(&s,slice(all,offset,offset+j));
            sl_1_feed_utf8(&s,SL_BYTES(""));
            if (sl_1_utf8_failed(&s)) return 1;
            if (j && j<n && !rejected(s,2)) return 2;
            sl_1_feed_utf8(&s,slice(all,offset+j,offset+n));
            if (!accepted(s,2+n,3)) return 3;
        }
        offset += n;
    }
    if (offset != all.len || !accepted(single,all.len,0x110000-0x800)) return 4;
    free((void *)all.data);

    for (unsigned x=0; x<65536; ++x) {
        uint8_t data[2] = {(uint8_t)x, (uint8_t)(x>>8)};
        size_t first = batch_error((Bytes){data,2});
        ty_1_Utf8Check s = sl_1_utf8_check();
        sl_1_feed_utf8(&s,(Bytes){data,1});
        sl_1_feed_utf8(&s,(Bytes){data+1,1});
        if (first == 2) {
            if (!accepted(s,2,data[0] < 128 ? 2 : 1)) return 5;
        } else {
            if (!rejected(s,first)) return 6;
            sl_1_feed_utf8(&s,SL_BYTES("more input"));
            if (!sl_1_utf8_failed(&s) || !rejected(s,first)) return 7;
        }
    }

    ty_1_Utf8Check near = sl_1_utf8_check();
    near.f_bytes = near.f_scalars = SIZE_MAX-1;
    ty_1_Utf8Check run = near;
    sl_1_feed_utf8(&near,SL_BYTES("a"));
    if (!accepted(near,SIZE_MAX,SIZE_MAX)) return 8;
    sl_1_feed_utf8(&near,SL_BYTES("b"));
    sl_1_feed_utf8(&run,SL_BYTES("ab"));
    ty_0R0 one=sl_1_finish_utf8(&near), two=sl_1_finish_utf8(&run);
    if (one.tag!=2 || one.data.p_Err.tag!=2 || two.tag!=2 || two.data.p_Err.tag!=2) return 9;
    return finish_program(0);
}
"""


class StreamingUtf8(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = Path(cls.enterClassContext(tempfile.TemporaryDirectory())).resolve()
        cls.exe = cls.work / "count"
        cls.command = [compiler_path(), "--file", ENTRY]
        build_strict(cls.exe, subprocess.check_output(cls.command, timeout=15))

    def test_every_split_at_a_real_block_boundary(self):
        for tail in ("é".encode(), "中".encode(), "🎯".encode(), b"\xe0\x80\x80", b"\xc0\xbf",
                     b"\xed\xa0\x80", b"\xf4\x90\x80\x80", b"\xf0\x80\xbf\xbf", b"\xff", b"\xf0\x90"):
            for cut in range(len(tail)+1):
                prefix = b"x"*(65536-cut)
                data = prefix + tail
                result = subprocess.run([self.exe], input=data, capture_output=True, timeout=10)
                try:
                    scalars = len(data.decode())
                except UnicodeDecodeError as e:
                    answer = (1, b"", f"invalid UTF-8 at byte {e.start}\n".encode())
                else:
                    answer = (0, f"bytes {len(data)}\nscalars {scalars}\n".encode(), b"")
                self.assertEqual((result.returncode, result.stdout, result.stderr), answer, (tail, cut))

    def test_temporary_buffer_is_released_after_every_chunk(self):
        exe = self.work / "scratch"
        build_strict(exe, b"#define SLOP_SCRATCH_TRACE\n" + subprocess.check_output(self.command))
        data = b"A"*65535 + "🎯".encode() + b"z"*65536
        result = subprocess.run([exe], input=data, capture_output=True, check=True, timeout=10)
        self.assertEqual(result.stdout, f"bytes {len(data)}\nscalars {len(data)-3}\n".encode())
        self.assertEqual(result.stderr, b"scratch enter\nscratch leave\n"*4)

    def run_scalars(self, target):
        code = subprocess.check_output([*self.command, "--target", target], timeout=15)
        self.assertEqual(code.count(b"\nint main("), 1)
        driver = code.split(b"\nint main(")[0] + DRIVER
        if target == "native":
            exe = self.work / "scalars"
            build_strict(exe, driver)
            command = [exe]
        else:
            wasm = self.work / "stream.wasm"
            subprocess.run([ZIG, "cc", "-target", target, "-std=c11", "-O2", "-I", ROOT / "bootstrap",
                            "-x", "c", "-", "-o", wasm], input=driver, check=True, timeout=120)
            command = ["node", "--no-warnings", "-e", """
const { WASI } = require("node:wasi")
const wasi = new WASI({version:"preview1", returnOnExit:true})
const mod = new WebAssembly.Module(require("node:fs").readFileSync(process.argv[1]))
const app = new WebAssembly.Instance(mod, {wasi_snapshot_preview1:wasi.wasiImport})
process.exitCode = wasi.start(app)
""", wasm]
        with tempfile.TemporaryFile() as stream:
            for a, b in ((0, 0xd800), (0xe000, 0x110000)):
                stream.write("".join(map(chr, range(a, b))).encode())
            stream.seek(0)
            subprocess.run(command, stdin=stream, timeout=60, check=True)

    def test_native_split_points_and_counter_limits(self):
        self.run_scalars("native")

    @unittest.skipUnless(shutil.which(ZIG) and shutil.which("node"), "requires Zig and Node for WASI execution")
    def test_wasi_split_points_and_counter_limits(self):
        self.run_scalars("wasm32-wasi")


if __name__ == "__main__":
    unittest.main()
