"""Check the scanner's compiled reader and the boundary with the rest of sts."""

from itertools import product
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from bootstrap.sources import compiler_path
from bootstrap.test_file_input import build_c
from lab import verified
from tools.ts import compile as sts


READER = sts.ROOT/"apps/ts/utf8.slop"


class CompiledReader(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = Path(cls.enterClassContext(tempfile.TemporaryDirectory())).resolve()
        cls.compiler = compiler_path()
        cls.reader, cls.report, _ = sts.verify_reader(cls.compiler)
        cls.bits = cls.report["usize_bits"]
        cls.proof = READER.with_name(f"utf8-{cls.bits}.proof")

    def test_the_same_module_is_used_in_the_scanner(self):
        self.assertEqual(self.report["certificate"]["solver_queries"], 0)
        self.assertEqual({r["name"] for r in self.report["functions"]}, {
            "at", "low6", "tail", "char_at", "wide_break", "line_break", "first_break",
            "blank", "marker_start", "conflict", "marker_change", "skip_conflict", "closer",
            "block_stop", "gap", "marker", "wide_gap", "is_token", "after_one", "skip_trivia"
        })
        self.assertTrue(all(r["guarantee"] == "contract" for r in self.report["functions"]))
        guard = f"sizeof(size_t) * CHAR_BIT == {self.bits}".encode()
        self.assertIn(guard, self.reader)
        if self.bits != 64:
            with self.assertRaisesRegex(sts.UnsupportedTarget, "packed text offsets"):
                sts.translate(self.compiler)
            return
        self.app, _ = sts.translate(self.compiler)
        self.assertIn(guard, self.app)
        name = re.search(rb"^#define slop_body_([0-9]+)_char_at ", self.app, re.M)[1]
        self.assertGreater(self.app.count(b"sl_"+name+b"_char_at("), 1)
        for fragment in (b'#include "runtime.h"', b"f_size;", b"sl_0_tail(",
                         b"#define slop_body_0_at", b"slop_body_0_char_at(", b"65533"):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, self.reader)
                with self.assertRaises(ValueError):
                    sts.attach_reader_checks(self.app, self.reader.replace(fragment, b"changed"))
        with self.assertRaises(ValueError):
            sts.attach_reader_checks(self.app.replace(b"_char_at", b"_other"), self.reader)

    def test_source_change_stops_before_building_the_app(self):
        root = self.work/"stale"
        target = root/"apps/ts"
        target.mkdir(parents=True)
        shutil.copyfile(self.proof, target/self.proof.name)
        (target/READER.name).write_text(READER.read_text().replace("b<194", "b<193"))
        with self.assertRaises(verified.Failure) as fail:
            sts.translate(self.compiler, root)
        self.assertEqual(fail.exception.fields["code"], "certificate_context")

    def test_every_scalar_and_every_truncated_prefix(self):
        # Use Python's encoder for the expected sequence. Call the actual
        # reader in the generated program at a nonzero offset. A truncated
        # character has valid trailing bytes in memory, outside its slice.
        program = self.reader+b"""
int main(void) {
    uint8_t bytes[5] = {255};
    for (unsigned cp=0; cp<=0x10ffff; ++cp) {
        if (0xd800<=cp && cp<=0xdfff) continue;
        int n=getchar();
        if (n<1 || n>4 || fread(bytes+1,1,n,stdin)!=(size_t)n) return 1;
        for (size_t len=0; len<=(size_t)n; ++len) {
            Bytes src = {bytes, len+1};
            ty_0_Char got=sl_0_char_at(src,1);
            unsigned want=len==(size_t)n ? cp : len ? 0xfffd : 0;
            if (got.f_code!=want || got.f_size!=(len==(size_t)n ? len : 1)) return 2;
        }
    }
    for (size_t i=0; i<4; ++i) {
        ty_0_Char end=sl_0_char_at((Bytes){NULL,0},SIZE_MAX-i);
        if (end.f_code || end.f_size!=1) return 3;
    }
    return getchar()==EOF ? 0 : 4;
}
"""
        binary = self.work/"decode"
        build_c(binary, program)
        data = bytearray()
        for cp in range(0x110000):
            if 0xd800 <= cp <= 0xdfff:
                continue
            encoded = chr(cp).encode()
            data.append(len(encoded))
            data.extend(encoded)
        subprocess.run([binary], input=data, check=True, timeout=35)

    def test_first_line_break_from_every_offset(self):
        program = self.reader+b"""
int main(void) {
    uint8_t bytes[255];
    int n;
    while ((n=getchar())!=EOF) {
        if (fread(bytes,1,(size_t)n,stdin)!=(size_t)n) return 1;
        Bytes src={bytes,(size_t)n};
        if (sl_0_first_break(src,SIZE_MAX)!=SIZE_MAX) return 2;
        for (size_t i=0; i<=src.len+1; ++i) {
            size_t result=sl_0_first_break(src,i);
            if (result>255) return 3;
            putchar((int)result);
        }
    }
    return ferror(stdin) || ferror(stdout);
}
"""
        binary = self.work/"lines"
        build_c(binary, program)
        markers = (b"\r", b"\n", "\u2028".encode(), "\u2029".encode())
        inputs, expected = bytearray(), bytearray()

        def sample(row):
            inputs.append(len(row))
            inputs.extend(row)
            for pos in range(len(row)+2):
                stops = [row.find(marker, pos) for marker in markers]
                expected.append(min((n for n in stops if n>=0), default=max(len(row),pos)))

        for n in range(6):
            for parts in product(b"\0a\r\n\xe2\x80\xa8\xa9\xff", repeat=n):
                sample(bytes(parts))
        sample(b"z"*250+b"\xe2\x80\xa8\n")
        sample(b"\x85\xc2\x85\xe2\x80\xaa")
        result = subprocess.check_output([binary], input=inputs, timeout=30)
        self.assertEqual(len(result), len(expected))
        if result != expected:
            i = next(j for j,(a,b) in enumerate(zip(result,expected)) if a != b)
            self.fail(f"offset result {i} gave {result[i]}, expected {expected[i]}")

    def test_skip_stops_at_the_first_token_or_error_byte(self):
        # Join known pieces at byte boundaries, including incomplete
        # encodings and comments where no closing delimiter follows.
        program = self.reader+b"""
int main(void) {
    uint8_t bytes[255];
    int n;
    while ((n=getchar())!=EOF) {
        int start=getchar();
        if (start<0 || fread(bytes,1,(size_t)n,stdin)!=(size_t)n) return 1;
        Bytes src={bytes,(size_t)n};
        if (sl_0_conflict(src,SIZE_MAX) || sl_0_skip_trivia(src,SIZE_MAX)!=SIZE_MAX) return 2;
        size_t result=sl_0_skip_trivia(src,(size_t)start);
        if (result>255) return 3;
        putchar((int)result);
    }
    return ferror(stdin) || ferror(stdout);
}
"""
        binary = self.work/"skip"
        build_c(binary, program)
        inputs, expected = bytearray(), bytearray()

        def case(prefix, token=b"x", before=b""):
            row = before+prefix+token
            inputs.extend((len(row), len(before)))
            inputs.extend(row)
            expected.append(len(before)+len(prefix))

        spaces = (" ", "\r", "\t", "\n", "\v", "\f", "\u0085", "\u00a0", "\u1680", "\u2028",
                  "\u2029", "\u202f", "\u205f", "\u3000", "\ufeff", *map(chr, range(8192,8204)))
        tokens = (b"name", b"0", b"+", b";", b"\0", b"\xff", b"\x80", b"\xe2\x80",
                  b"\xf0\x90", b"<<<<<<<", b"=======", b"/", b"*/", "é".encode())
        for a, b in product((b"", *(v.encode() for v in spaces)), repeat=2):
            for token in tokens:
                case(a+b"/*text*/"+b, token, before=b"a")
        for end in (b"\n", b"\r", b"\r\n", b"\xe2\x80\xa8", b"\xe2\x80\xa9"):
            case(b"//line"+end)
            case(b"#!cmd"+end+b"//other"+end)
            case(b"<<<<<<< ours"+end)
            group = b"||||||| base"+end+b"discard"+end+b"======="+end+b"discard"+end+b">>>>>>> theirs"+end
            # TypeScript 7.1 checks the preceding byte, then decodes the
            # rune ending two bytes back. An immediately preceding U+2028
            # or U+2029 does not satisfy either marker-start test.
            if len(end)==3:
                case(group+b"x", token=b"")
                case(b"<<<<<<< ours"+end, before=end+b"ab")
            else:
                case(group)
        for prefix in (b"//", b"/*", b"/*/", b"/*one*/ /*two", b"#!", b"=======\ntext", b"/**/"):
            case(prefix, token=b"")
        case(b" ", b"#!cmd")
        case(b"", b"#!cmd", before=b"!")
        case(b"", b"<<<<<<< ours\n", before=b"!")
        case(b"/**/", b"*/")
        case(b"\xef\xbb\xbf", b"#!cmd")
        result = subprocess.check_output([binary], input=inputs, timeout=30)
        self.assertEqual(len(result), len(expected))
        pos = 0
        for got, want in zip(result, expected):
            size, start = inputs[pos:pos+2]
            if got != want:
                raw = bytes(inputs[pos+2:pos+2+size])
                self.fail(f"skip_trivia({raw!r}, {start}) returned {got}, expected {want}")
            pos += 2+size

    def test_every_leading_pair_at_the_width_boundaries(self):
        # Python's replacement mode may consume multiple invalid bytes.
        # Slop follows TypeScript's Go scanner and consumes just the first.
        program = self.reader+b"""
int main(void) {
    uint8_t bytes[4];
    while (fread(bytes,1,4,stdin)==4) {
        ty_0_Char got=sl_0_char_at((Bytes){bytes,4},0);
        putchar((int)got.f_size);
        putchar((int)(got.f_code>>16));
        putchar((int)(got.f_code>>8)&255);
        putchar((int)got.f_code&255);
    }
    return ferror(stdin) || ferror(stdout);
}
"""
        binary = self.work/"leading"
        build_c(binary, program)
        pairs, expected = bytearray(), bytearray()
        for i in range(65536):
            first = i.to_bytes(2,"big")
            for ending in (b"\x80\x80",b"\xbf\xbf",b"\x80\xc0",b"\x7f\x80"):
                raw = first+ending
                pairs.extend(raw)
                char = raw.decode(errors="replace")[0]
                n = len(char.encode()) if char != "\ufffd" or raw.startswith(b"\xef\xbf\xbd") else 1
                expected.append(n)
                expected.extend(ord(char).to_bytes(3,"big"))
        actual = subprocess.check_output([binary], input=pairs, timeout=35)
        self.assertEqual(len(actual), len(expected))
        if actual != expected:
            i = next(j for j,(a,b) in enumerate(zip(actual, expected)) if a != b)//4*4
            self.fail(f"{pairs[i:i+4].hex()} decoded as {actual[i:i+4].hex()}, expected {expected[i:i+4].hex()}")
