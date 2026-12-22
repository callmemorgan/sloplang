"""Compare compiled position helpers with unbounded Python arithmetic."""

from itertools import product
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

from bootstrap.sources import compiler_path
from bootstrap.test_file_input import build_c
from lab import verified
from tools.ts import compile as sts


class Positions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = Path(cls.enterClassContext(tempfile.TemporaryDirectory())).resolve()
        cls.compiler = compiler_path()
        try:
            cls.app, cls.reports = sts.translate(cls.compiler)
        except sts.UnsupportedTarget as exc:
            raise unittest.SkipTest(str(exc)) from exc
        cls.code, _, _ = sts.POSITIONS.verify(cls.compiler)

    def test_both_modules_have_to_match_before_building(self):
        self.assertEqual(set(self.reports), {sts.READER.name, sts.POSITIONS.name})
        for report in self.reports.values():
            self.assertEqual(report["certificate"]["solver_queries"], 0)
        for fragment in (b'#include "system.h"', b"sl_0_raw_tag(", b"#define slop_body_0_node_index",
                         b"slop_body_0_list_id(", b"8589934592", b"_Static_assert"):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, self.code)
                with self.assertRaises(ValueError):
                    sts.POSITIONS.attach(self.app, self.code.replace(fragment, b"changed"))
        with self.assertRaises(ValueError):
            sts.POSITIONS.attach(self.app.replace(b"_raw_tag", b"_other"), self.code)
        # Two copies of the alias cannot identify a unique module.
        alias = re.search(rb"^#define slop_body_[0-9]+_raw_tag .+$", self.app, re.M)[0]
        with self.assertRaises(ValueError):
            sts.POSITIONS.attach(self.app+alias+b"\n", self.code)

    def test_stale_position_proof_halts_the_build(self):
        root = self.work/"stale"
        directory = root/"apps/ts"
        directory.mkdir(parents=True)
        for name in ("utf8.slop", "utf8-64.proof", "positions.proof"):
            shutil.copyfile(sts.ROOT/"apps/ts"/name, directory/name)
        src = (sts.ROOT/"apps/ts/positions.slop").read_text()
        (directory/"positions.slop").write_text(src.replace("field>=5", "field>5"))
        with self.assertRaises(verified.Failure) as exc:
            sts.translate(self.compiler, root)
        self.assertEqual(exc.exception.fields["code"], "certificate_context")

    def test_tags_and_fields_near_every_limit(self):
        program = self.code+b"""
int main(void) {
    size_t row[4];
    while (fread(row,sizeof(size_t),4,stdin)==4) {
        size_t a=row[0], b=row[1], c=row[2], d=row[3];
        size_t res[]={
            sl_0_raw_start(a),sl_0_raw_end(a),sl_0_raw_tag(a,b),
            sl_0_stored_tag(a>PTRDIFF_MAX ? -1 : (ptrdiff_t)a),
            sl_0_node_id(a),sl_0_list_id(a),
            sl_0_node_index(a,b,c),sl_0_list_index(a,b,c),
            sl_0_child_index(a,b,c,d),sl_0_last_child(a,b,c)
        };
        if (fwrite(res,sizeof(res),1,stdout)!=1) return 1;
    }
    return ferror(stdin) || ferror(stdout);
}
"""
        binary = self.work/"positions"
        build_c(binary, program)
        base, high = 2**32, 2**64-1
        limits = [0,1,4,5,7,8,2**31,base,base+2**31-2,8*base,2**63,high//5+base,high]
        numbers = sorted({n+delta for n in limits for delta in (-1,0,1) if 0<=n+delta<=high})
        rows = (struct.Struct("=4Q"), struct.Struct("=10Q"))
        inputs, expected = bytearray(), bytearray()
        for a,b,c,d in product(numbers, numbers, (0,1,2,4,5,7,8,high), (0,1,4,7,high)):
            inputs.extend(rows[0].pack(a,b,c,d))
            pos = (a>>1) & (base-1)
            raw = ((b-a)<<33) | (a<<1) if a<base and 0<=b-a<2**31 else 1
            node = 8*b+c if b<base and b<a//8 and c<8 else a
            slot = 5*(b-base)+c if base<=b<base+a//5 and c<5 else a
            child = b+d if b+c<=a and d<c else a
            last = b+c-1 if c and b+c<=a else a
            expected.extend(rows[1].pack(pos, pos+(a>>33), raw, 2*a+1 if a<2**63 else 0,
                                         a//8, base+a//5, node, slot, child, last))
        result = subprocess.check_output([binary], input=inputs, timeout=30)
        self.assertEqual(len(result), len(expected))
        for i,(got,want) in enumerate(zip(rows[1].iter_unpack(result), rows[1].iter_unpack(expected))):
            if got != want:
                self.fail(f"positions{rows[0].unpack_from(inputs, i*rows[0].size)} returned {got}, expected {want}")

    @classmethod
    def parser_probe(cls):
        if hasattr(cls, "binary"):
            return cls.binary
        state = re.search(rb"^#define slop_body_([0-9]+)_token_value ", cls.app, re.M)[1]
        scan = re.search(rb"^#define slop_body_([0-9]+)_s_raw ", cls.app, re.M)[1]
        probe = b"""
#undef main
#if defined(__linux__)
#include <sys/mman.h>
#endif
int main(int argc, char **argv) {
    slop_program_init(argc,argv);
    if (argc>1) {
        ty_STATE_P p={.f_n=sl_words(8), .f_ls=sl_words(5), .f_kids=sl_words(2)};
        sl_word_set(p.f_n,5,1);
        sl_word_set(p.f_ls,3,1);
        sl_word_set(p.f_kids,1,17);
        if (argv[1][0]=='n') return (int)sl_STATE_slot(p,0,1);
        if (argv[1][0]=='l') return (int)sl_STATE_litem(p,sl_STATE_list_bit(),1);
        sl_word_set(p.f_ls,2,1);
        sl_word_set(p.f_ls,3,0);
        sl_STATE_replace_last(p,sl_STATE_list_bit(),8,10);
        return 0;
    }
#if defined(__linux__)
    size_t base=UINT64_C(1)<<32, size=base+4096;
    uint8_t *src=mmap(NULL,size,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS|MAP_NORESERVE,-1,0);
    if (src==MAP_FAILED) return 77;
    ty_STATE_P p={.f_src={src,size}, .f_s=sl_words(20), .f_texts=sl_strings()};
    sl_word_set(p.f_s,sl_SCAN_s_raw(),1);
    for (size_t pos=base-1; pos<=base+1; pos++) {
        sl_word_set(p.f_s,sl_SCAN_s_start(),pos);
        sl_word_set(p.f_s,sl_SCAN_s_end(),pos+3);
        memcpy(src+pos,"bar",3);
        size_t word=sl_STATE_token_value(p);
        if (word%2!=(pos>=base)) return 1;
        if (pos>=base) memcpy(src+pos,"zzz",3);
        Bytes read=sl_STATE_text_at(p,word);
        if (read.len!=3 || memcmp(read.data,"bar",3)) return 2;
    }
    munmap(src,size);
    return finish_program(0);
#else
    return 77;
#endif
}
"""
        probe = probe.replace(b"_STATE_", b"_"+state+b"_").replace(b"_SCAN_", b"_"+scan+b"_")
        binary = cls.work/"parser-probe"
        build_c(binary, b"#define main sts_main\n"+cls.app+probe)
        cls.binary = binary
        return binary

    def test_accesses_cannot_cross_into_other_children(self):
        # Both storage slots exist. Only the first belongs to this record.
        for operation in ("node", "list", "replace_empty"):
            with self.subTest(operation=operation):
                result = subprocess.run([self.parser_probe(), operation], capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(b"word index out of range", result.stderr)

    @unittest.skipUnless(sys.platform.startswith("linux"), "uses an anonymous Linux mapping")
    def test_parser_preserves_text_at_the_four_gibibyte_boundary(self):
        # Only touch two pages. The sparse mapping lets the real parser use
        # offsets on either side of 2^32 without allocating a 4 GiB file.
        result = subprocess.run([self.parser_probe()], capture_output=True, timeout=15)
        if result.returncode == 77:
            self.skipTest("could not reserve the virtual address range")
        self.assertEqual((result.returncode,result.stderr), (0, b""))
