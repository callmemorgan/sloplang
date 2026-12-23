"""Check the Slop map bodies, including edits that used to pass Go comparisons."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import z3

from bootstrap.sources import compiler_path
from bootstrap.test_file_input import build_c
from lab import prove_ts_maps as proof, ts_heap, verified
from lab.ts_heap import Checks, Runtime


PROBE = b"""
// Layout and clearing on the actual word store. Guard each table with
// one nonzero word on either side.
fn probe(self:G)->Unit = {
  word_set(self.h,0,25)
  word_set(self.h,1,128)
  let tiny=new_map(0,0)
  print_num(stride(tiny))
  word_set(self.h,tiny,8)
  word_set(self.h,tiny+1,8)
  word_set(self.h,tiny+2,160)
  word_set(self.h,tiny+3,8)
  map_empty(0)
  map_empty(tiny)
  print_num(word_get(self.h,0))
  print_num(word_get(self.h,1))
  print_num(word_get(self.h,tiny))
  let m=new_map(1,1)
  word_set(self.h,m+2,180)
  word_set(self.h,m+3,16)
  word_set(self.h,m+4,512)
  word_set(self.h,511,28)
  word_set(self.h,528,29)
  map_enter(m,31,1)
  map_enter(m,31,2)
  map_enter(m,31,3)
  print_num(table_get(512,31))
  print_num(table_get(512,0))
  print_num(table_get(512,1))
  for i in 0..3 { word_set(self.h,180+i*2,13+i) }
  word_set(self.h,m,3)
  word_set(self.h,m+1,3)
  map_empty(m)
  for i in 0..16 { print_num(word_get(self.h,512+i)) }
  print_num(word_get(self.h,511))
  print_num(word_get(self.h,528))
  word_set(self.h,m,1)
  word_set(self.h,m+1,1)
  let hash=entry_hash(m,180)
  map_enter(m,hash,1)
  print_num(table_get(512,hash&31))
  map_empty(m)
  print_num(table_get(512,hash&31))
  print_num(word_get(self.h,m+2))
  print_num(word_get(self.h,m+3))
  print_num(word_get(self.h,m+4))
  word_set(self.h,m+3,128)
  word_set(self.h,m+5,800)
  word_set(self.h,65,900)
  word_set(self.h,m+1,64)
  map_empty(m)
  print_num(word_get(self.h,800))
  print_num(word_get(self.h,65))
  print_num(word_get(self.h,m+5))
  print_num(word_get(self.h,m+1))
}
fn main()->Unit = probe(G(words(1024),word_map()))
"""


class MapProofs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = proof.RUNTIME.read_bytes()
        cls.compiler = compiler_path()
        command = verified.command_for(cls.compiler, ts_heap.ROOT, ts_heap.ROOT/"examples/contracts/increment.slop")
        cls.width = json.loads(subprocess.check_output([*command, "--proof-unit"], timeout=10))["usize_bits"]

    def edit(self, before, after, *, source=None):
        data = source or self.source
        self.assertEqual(data.count(before), 1, before)
        return Runtime(data.replace(before, after), self.compiler)

    def reject(self, checker, edits):
        for before, after, goal in edits:
            with self.subTest(change=after):
                runtime = self.edit(before, after)
                with self.assertRaisesRegex(ValueError, goal):
                    checker(Checks(), runtime)

    def test_clear_requires_a_real_table_in_both_branches(self):
        self.reject(proof.check_empty, (
            (b"if table!=0 && used>room/8", b"if used>room/8", "missing table: sat"),
            (b"else if table!=0 {", b"else {", "missing table: sat"),
            (b"clear_frame(table,room)", b"clear_frame(table,room+1)", "dense clear.*sat"),
            (b"if used==0 { return () }", b"if used==1 { return () }", "no entries.*sat"),
            (b"word_set(self.h,m+5,0)\n  word_set(self.h,m,0)",
             b"word_set(self.h,m+8,0)\n  word_set(self.h,m,0)", "field 5.*sat"),
        ))

    def test_a_probe_cannot_escape_the_table_or_clear_the_other_half(self):
        self.reject(proof.check_empty, (
            (b"let at=table+slot/2\n        word_set", b"let at=table+slot\n        word_set", "selected word.*sat"),
            (b"~(4294967295<<(slot%2*32))", b"~(4294967295<<(slot%2*31))", "neighboring slot.*sat"),
            (b"map_entry(m,i+1)", b"map_entry(m,i+2)", "existing entry.*sat"),
            (b"slot=slot+1&(room*2-1)", b"slot=slot+1", "next probe.*sat"),
        ))

    def test_slot_selection_is_checked_for_every_hash(self):
        self.reject(proof.check_enter, (
            (b"let mut slot=hash&mask", b"let mut slot=hash", "first probe.*sat"),
            (b"word_get(self.h,at)|e<<(slot%2*32)", b"word_get(self.h,at)|e", "neighboring slot.*sat"),
        ))
        self.reject(proof.check_table, (
            (b"table+slot/2)>>(slot", b"table+slot/3)>>(slot", "stays in the table.*sat"),
            (b"table+slot/2)>>(slot", b"slot+slot/2)>>(slot", "review Slop runtime"),
            (b"table+slot/2)>>(slot%2*32)", b"table+slot/2)>>(slot%2*31)", "chosen half.*sat"),
        ))
        # A different expression for the correct offset still passes.
        other = self.edit(b"table+slot/2)>>(slot", b"table+(slot>>1))>>(slot")
        checked = Checks()
        proof.check_table(checked, other)
        self.assertEqual(len(checked.finish()), 2)

    def test_zero_width_map_entries_and_header_size(self):
        self.reject(proof.check_layout, (
            (b"k<<32|(if k+v==0 then 1 else v)", b"k<<32|v", "empty entries.*sat"),
            (b"let m=alloc(8)", b"let m=alloc(7)", "eight words.*sat"),
            (b"k<<32|(if", b"k<<31|(if", "empty entries.*sat"),
        ))

    def test_block_and_free_list_writes_are_checked(self):
        self.reject(proof.check_clear, (
            (b"at..at+n { word_set(self.h,i,0)", b"at..at+n { word_set(self.h,i+1,0)", "write.*sat"),
        ))
        self.reject(proof.size_class, ((b"if n>>i<2", b"if n>>i<3", "size_class.*sat"),))
        classify = proof.size_class(Checks(), Runtime(self.source, self.compiler))
        self.reject(lambda c, r: proof.check_release(c, r, classify), (
            (b"if n>1 && p!=0", b"if n>1", "skips nil.*sat"),
            (b"64+size_class(n)\n", b"65+size_class(n)\n", "own list.*sat"),
        ))

    def test_reject_unmodeled_operations_and_changed_runtime_storage(self):
        self.reject(proof.check_empty, (
            (b"fn map_empty(self:G,m:usize)->Unit = {", b"fn map_empty(self:G,m:usize)->Unit = {\n"
                                                    b"  word_set(self.h,0,0)", "review Slop runtime"),
        ))
        self.reject(proof.check_entry, ((b"(e-1)*stride(m)", b"e*stride(m)", "review Slop runtime"),))
        self.reject(proof.check_hash_reads, (
            (b"mixed(h ^ word_get(self.h,p+i))", b"mixed(h ^ word_get(self.h,p+i+1))", "review Slop runtime"),
            (b"mixed(h ^ word_get(self.h,p+i))", b"mixed(h ^ word_get(self.h,p+(i+1)))", "only the key.*sat"),
        ))
        data = ts_heap.WORDS.read_bytes()
        self.assertEqual(ts_heap.word_digest(data), ts_heap.WORD_HELPERS)
        altered = data.replace(b"((SlWord *)v->data)[i].value", b"((SlWord *)v->data)[i+1].value")
        self.assertNotEqual(ts_heap.word_digest(altered), ts_heap.WORD_HELPERS)

    def test_unknown_and_vacuous_proofs_never_succeed(self):
        c = Checks()
        with self.assertRaisesRegex(ValueError, "reachable"):
            c.prove("dead", False, True)
        with patch.object(z3, "SolverFor") as solver:
            solver.return_value.check.side_effect = [z3.sat, z3.unknown]
            with self.assertRaisesRegex(ValueError, "unknown"):
                c.prove("undecided", True, True)
        c.expr(("sub", ("number", "0"), ("number", "1")), {})
        with self.assertRaisesRegex(ValueError, "unchecked"):
            c.finish()
        with self.assertRaisesRegex(ValueError, "underflow.*sat"):
            c.prove("underflow", True, True)

    def test_proof_is_bound_to_the_translated_runtime_prefix(self):
        if self.width != 64:
            self.skipTest("the translated runtime needs a 64-bit compiler")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"app.slop"
            path.write_bytes(self.source+b"\nfn main()->Unit = ()\n")
            report = proof.verify(self.compiler, translated=path)
            self.assertEqual(report["runtime_prefix_bytes"], len(self.source))
            self.assertEqual(report["runtime_sha256"], sha256(self.source).hexdigest())
            self.assertIn("map_empty", report["functions"])
            self.assertIn("map_enter", report["functions"])
            self.assertIn("small maps never touch a missing table", report["goals"])
            self.assertTrue(report["requires"] and report["unproved"])
            path.write_bytes(self.source.replace(b"else if table!=0 {", b"else {"))
            with self.assertRaisesRegex(ValueError, "checked runtime"):
                proof.verify(self.compiler, translated=path)

    def test_native_packed_slots_wrap_and_header_sentinels(self):
        if self.width != 64:
            self.skipTest("the translated runtime needs a 64-bit compiler")
        runtime = Runtime(self.source, self.compiler)
        proof.check_bodies(runtime)
        code = subprocess.check_output([self.compiler], input=runtime.excerpt()+PROBE, timeout=30)
        with tempfile.TemporaryDirectory() as folder:
            exe = Path(folder)/"map"
            build_c(exe, code)
            got = subprocess.check_output([exe], timeout=10)
        expected = [1, 25, 136, 0, 1, 2, 3] + [0]*16 + [28, 29, 1, 0, 180, 16, 512, 900, 800, 0, 0]
        self.assertEqual(list(map(int, got.splitlines())), expected)
