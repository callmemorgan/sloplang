"""Check the Slop map bodies, including edits that used to pass Go comparisons."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import z3

from bootstrap.program_test import build_c
from bootstrap.sources import compiler_path
from lab import prove_ts_maps as proof, ts_growth as growth, ts_heap, verified
from lab.ts_heap import Checks, Runtime


PROBE = b"""
// Layout and clearing on the actual word store. Guard each table with
// one nonzero word on either side.
fn probe(self:G)->Unit = {
  heap_set(self.h,0,25)
  heap_set(self.h,1,128)
  heap_set(self.h,38,heap_len(self.h))
  let tiny=new_map(0,0)
  print_num(stride(tiny))
  heap_set(self.h,tiny,8)
  heap_set(self.h,tiny+1,8)
  heap_set(self.h,tiny+2,160)
  heap_set(self.h,tiny+3,8)
  map_empty(0)
  map_empty(tiny)
  print_num(heap_get(self.h,0))
  print_num(heap_get(self.h,1))
  print_num(heap_get(self.h,tiny))
  let m=new_map(1,1)
  heap_set(self.h,m+2,180)
  heap_set(self.h,m+3,16)
  heap_set(self.h,m+4,512)
  heap_set(self.h,511,28)
  heap_set(self.h,528,29)
  map_enter(m,31,1)
  map_enter(m,31,2)
  map_enter(m,31,3)
  print_num(table_get(512,31))
  print_num(table_get(512,0))
  print_num(table_get(512,1))
  for i in 0..3 { heap_set(self.h,180+i*2,13+i) }
  heap_set(self.h,m,3)
  heap_set(self.h,m+1,3)
  map_empty(m)
  for i in 0..16 { print_num(heap_get(self.h,512+i)) }
  print_num(heap_get(self.h,511))
  print_num(heap_get(self.h,528))
  heap_set(self.h,m,1)
  heap_set(self.h,m+1,1)
  let hash=entry_hash(m,180)
  map_enter(m,hash,1)
  print_num(table_get(512,hash&31))
  map_empty(m)
  print_num(table_get(512,hash&31))
  print_num(heap_get(self.h,m+2))
  print_num(heap_get(self.h,m+3))
  print_num(heap_get(self.h,m+4))
  heap_set(self.h,m+3,128)
  heap_set(self.h,m+5,800)
  heap_set(self.h,65,900)
  heap_set(self.h,m+1,64)
  map_empty(m)
  print_num(heap_get(self.h,800))
  print_num(heap_get(self.h,65))
  print_num(heap_get(self.h,m+5))
  print_num(heap_get(self.h,m+1))
}
fn main()->Unit = probe(G(word_heap(1024),word_map()))
"""


# Check every deletion pattern through capacity 16. Fill a block before
# releasing it so missing zeroes and writes past the requested prefix show up.
GROWTH = b"""
fn check_map(self:G,cap gone:usize)->usize = {
  let reset=clear_frame(64,448)
  heap_set(self.h,1,128)
  heap_set(self.h,38,heap_len(self.h))
  let m=new_map(2,1)
  let base=if cap==0 then 0 else alloc(cap*3)
  let table=if cap>8 then alloc(cap) else 0
  let bits=if gone==0 then 0 else alloc(dead_size(cap))
  if gone!=0 { heap_set(self.h,bits,gone) }
  heap_set(self.h,m+1,cap)
  heap_set(self.h,m+2,base)
  heap_set(self.h,m+3,cap)
  heap_set(self.h,m+4,table)
  heap_set(self.h,m+5,bits)
  let mut live=0
  for i in 0..cap {
    let p=map_entry(m,i+1)
    heap_set(self.h,p,21+i)
    heap_set(self.h,p+1,42+i)
    heap_set(self.h,p+2,63+i)
    map_enter(m,entry_hash(m,p),i+1)
    if gone>>i&1==0 { live=live+1 }
  }
  heap_set(self.h,m,live)
  let room=if cap==0 then 2 else if live*2<cap then cap else cap*2
  let span=1<<(size_class(room*3-1)+1)
  let spare=alloc(span+1)
  for i in spare..spare+span+1 { heap_set(self.h,i,817) }
  release(spare,span)
  map_room(m)
  if heap_get(self.h,m)!=live || heap_get(self.h,m+1)!=live { return 1 }
  if heap_get(self.h,m+2)!=spare || heap_get(self.h,m+3)!=room { return 2 }
  if heap_get(self.h,m+5)!=0 || stride(m)!=3 { return 3 }
  for i in spare+3*live..spare+3*room { if heap_get(self.h,i)!=0 { return 4 } }
  for i in spare+3*room..spare+span+1 { if heap_get(self.h,i)!=817 { return 5 } }
  let log=heap_get(self.h,m+7)
  if (log==0)!=(gone==0) { return 6 }
  if log!=0 && (heap_get(self.h,log+1)!=cap || heap_get(self.h,log+2)!=0) { return 7 }
  let mut n=0
  for i in 0..cap {
    if gone>>i&1==0 {
      let p=spare+3*n
      if heap_get(self.h,p)!=21+i || heap_get(self.h,p+1)!=42+i || heap_get(self.h,p+2)!=63+i { return 8 }
      n=n+1
    }
    if log!=0 && heap_get(self.h,log+3+i)!=n { return 9 }
  }
  let fresh=heap_get(self.h,m+4)
  if (fresh!=0)!=(room>8) { return 10 }
  if fresh!=0 {
    let mut seen=0
    for slot in 0..2*room {
      let e=table_get(fresh,slot)
      if e>live { return 11 }
      if e!=0 {
        if seen>>e&1!=0 { return 12 }
        seen=seen|1<<e
        let home=entry_hash(m,map_entry(m,e))%(room*2)
        for j in 0..2*room {
          let probe=(home+j)%(room*2)
          if probe==slot { break }
          if table_get(fresh,probe)==0 { return 13 }
        }
      }
    }
    if seen!=(2<<live)-2 { return 14 }
  }
  let used=heap_get(self.h,1)
  map_room(m)
  if heap_get(self.h,1)!=used || heap_get(self.h,m+2)!=spare { return 15 }
  0
}
fn copy_cases(self:G)->usize = {
  let mut runs=0
  for n in 0..18 {
    for a in 0..18-n {
      for b in 0..18-n {
        for i in 0..19 { heap_set(self.h,128+i,i+1) }
        copy_words(129+b,129+a,n)
        for i in 0..19 {
          let want=if i>b && i<=b+n then a+(i-b)+1 else i+1
          if heap_get(self.h,128+i)!=want { return 20 }
        }
        runs=runs+1
      }
    }
  }
  print_num(runs)
  0
}
fn exercise(self:G)->usize = {
  let mut tested=0
  for power in 0..5 {
    let cap=if power==0 then 0 else 1<<power
    for mask in 0..1<<cap {
      let result=check_map(cap,mask)
      if result!=0 {
        print_num(cap)
        print_num(mask)
        return result
      }
      tested=tested+1
    }
  }
  print_num(tested)
  copy_cases()
}
fn main()->usize = exercise(G(word_heap(512),word_map()))
"""


class RuntimeChecks:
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

    def run_native(self, probe, data=None):
        if self.width != 64:
            self.skipTest("the translated runtime needs a 64-bit compiler")
        runtime = Runtime(self.source, self.compiler)
        proof.check_bodies(runtime)
        code, _ = runtime.compile(probe)
        with tempfile.TemporaryDirectory() as folder:
            exe = Path(folder)/"map"
            build_c(exe, code)
            got = subprocess.check_output([exe], input=data, timeout=10)
        return list(map(int, got.splitlines()))


class MapProofs(RuntimeChecks, unittest.TestCase):
    def test_clear_requires_a_real_table_in_both_branches(self):
        self.reject(proof.check_empty, (
            (b"if table!=0 && used>room/8", b"if used>room/8", "missing table: sat"),
            (b"else if table!=0 {", b"else {", "missing table: sat"),
            (b"clear_frame(table,room)", b"clear_frame(table,room+1)", "dense clear.*sat"),
            (b"if used==0 { return () }", b"if used==1 { return () }", "no entries.*sat"),
            (b"heap_set(self.h,m+5,0)\n  heap_set(self.h,m,0)",
             b"heap_set(self.h,m+8,0)\n  heap_set(self.h,m,0)", "field 5.*sat"),
        ))

    def test_a_probe_cannot_escape_the_table_or_clear_the_other_half(self):
        self.reject(proof.check_empty, (
            (b"let at=table+slot/2\n        heap_set", b"let at=table+slot\n        heap_set", "selected word.*sat"),
            (b"~(4294967295<<(slot%2*32))", b"~(4294967295<<(slot%2*31))", "neighboring slot.*sat"),
            (b"map_entry(m,i+1)", b"map_entry(m,i+2)", "existing entry.*sat"),
            (b"slot=slot+1&(room*2-1)", b"slot=slot+1", "next probe.*sat"),
        ))

    def test_slot_selection_is_checked_for_every_hash(self):
        self.reject(proof.check_enter, (
            (b"let mut slot=hash&mask", b"let mut slot=hash", "first probe.*sat"),
            (b"heap_get(self.h,at)|e<<(slot%2*32)", b"heap_get(self.h,at)|e", "neighboring slot.*sat"),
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
            (b"at..at+n { heap_set(self.h,i,0)", b"at..at+n { heap_set(self.h,i+1,0)", "write.*sat"),
        ))
        self.reject(proof.size_class, ((b"if n>>i<2", b"if n>>i<3", "size_class.*sat"),))
        classify = proof.size_class(Checks(), Runtime(self.source, self.compiler))
        self.reject(lambda c, r: proof.check_release(c, r, classify), (
            (b"if n>1 && p>heap_get(self.h,39)", b"if n>1", "skips nil.*sat"),
            (b"if n>1 && p>heap_get(self.h,39)", b"if n>1 && p!=0", "skips nil.*sat"),
            (b"if n>1 && p>heap_get(self.h,39)", b"if n>1 && p>=heap_get(self.h,39)", "skips nil.*sat"),
            (b"64+size_class(n)\n", b"65+size_class(n)\n", "own list.*sat"),
        ))

    def test_checked_allocator_and_frame_are_bound_to_their_own_limit(self):
        self.reject(proof.check_alloc, (
            (b"if !fits_range(p,n,", b"if fits_range(p,n,", "expected negate"),
            (b"fits_range(p,n,heap_get", b"fits_range(p,n-1,heap_get", "request does not fit.*sat"),
            (b"fits_range(p,n,heap_get", b"fits_range(p,n+1,heap_get", "request does not fit.*sat"),
            (b"fits_range(p,n,heap_get", b"fits_range(p,0,heap_get", "request does not fit.*sat"),
            (b"return next_part(n)", b"return next_part(n-1)", "expected"),
            (b"heap_set(self.h,1,p+n)\n  p\n}\n// Copies", b"heap_set(self.h,1,p+n+1)\n  p\n}\n// Copies", "within the limit.*sat"),
            (b"if heap_get(self.h,39)==0 { trap", b"if heap_get(self.h,38)==0 { trap", "expected"),
            (b"(if n>usual then n else usual)", b"usual", "at least what was asked.*sat"),
            (b"if share<1 then 1 else", b"if share<1 then 0 else", "at least what was asked.*sat"),
            (b"+262143)/262144*262144", b"+262143)", "at least what was asked.*sat"),
            (b"let p=heap_part(self.h,size)", b"let p=heap_part(self.h,n)", "at least what was asked.*sat"),
            (b"heap_set(self.h,1,p+n)\n  heap_set(self.h,38", b"heap_set(self.h,1,p)\n  heap_set(self.h,38", "keeps the rest.*sat"),
            (b"heap_set(self.h,38,p+size)", b"heap_set(self.h,38,p+size+1)", "keeps the rest.*sat"),
            (b"fits_range(frame,n,heap_get(self.h,61))", b"fits_range(frame,n,heap_get(self.h,60))",
             "review Slop address"),
            (b"heap_set(self.h,60,frame+n)", b"heap_set(self.h,60,n)", "within the limit.*sat"),
            (b"heap_set(self.h,60,frame)\n", b"heap_set(self.h,60,0)\n", "saved frame.*sat"),
        ))
        with self.assertRaisesRegex(ValueError, "must use fits_range"):
            self.edit(b"use std.bounds.{fits_range}", b"")
        data = ts_heap.WORDS.read_bytes()
        for before, after in ((b"(void)h; return SLOP_HEAP_WORDS;", b"(void)h; return SLOP_HEAP_WORDS+1;"),
                              (b"{ return h->len; }", b"{ return h->len+1; }"),
                              (b"n == SLOP_HEAP_WORDS", b"n <= SLOP_HEAP_WORDS"),
                              (b"SLOP_HEAP_WORDS <= PTRDIFF_MAX / sizeof(SlWord)", b"SLOP_HEAP_WORDS <= PTRDIFF_MAX"),
                              (b"MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE | MAP_FIXED_NOREPLACE",
                               b"MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE | MAP_FIXED")):
            with self.subTest(before=before):
                self.assertEqual(data.count(before), 1)
                self.assertNotEqual(ts_heap.word_digest(data.replace(before, after)), ts_heap.WORD_HELPERS)
        core = (ts_heap.ROOT/"bootstrap/core.h").read_bytes()
        search = (ts_heap.ROOT/"bootstrap/byte_search.h").read_bytes()
        changed = core.replace(b"sl_core_require(v_ok,", b"sl_core_require(true,")
        runtime = (ts_heap.ROOT/"bootstrap/runtime.h").read_bytes()
        self.assertNotEqual(ts_heap.assertion_digest(changed, search, runtime), ts_heap.ASSERT_HELPERS)
        for old, new in ((b"if (!condition) slop_fail_bytes(message);", b"if (condition) slop_fail_bytes(message);"),
                         (b"slop_fail_check(text);", b"return;"),
                         (b"slop_stop();", b"return;")):
            with self.subTest(old=old):
                self.assertEqual(search.count(old), 1)
                self.assertNotEqual(ts_heap.assertion_digest(core, search.replace(old, new), runtime),
                                    ts_heap.ASSERT_HELPERS)
        changed = runtime.replace(b"if (!slop_workers_active) exit(2);", b"if (!slop_workers_active) return;")
        self.assertNotEqual(ts_heap.assertion_digest(core, search, changed), ts_heap.ASSERT_HELPERS)

    def test_a_weaker_proved_contract_is_not_an_allocation_check(self):
        from tools import certify
        from tools.ts import capacity

        with tempfile.TemporaryDirectory() as folder:
            project = Path(folder).resolve()
            app = project / "app/main.slop"
            bounds = project / "std/bounds.slop"
            listing = project / "tools/ts/translate/modules.json"
            for path in (app, bounds, listing):
                path.parent.mkdir(parents=True)
            app.write_text("use std.offsets.{element_at,subspan,has_prefix}\n"
                           "use std.bounds.{fits_range}\nfn main()->usize = "
                           "if fits_range(5,1,5) then 1 else 0\n")
            listing.write_bytes((proof.RUNTIME.parent / "modules.json").read_bytes())
            for name in ("offsets.slop", "arithmetic.slop"):
                bounds.with_name(name).write_bytes((ts_heap.ROOT/"std"/name).read_bytes())
            certify.certify(bounds.with_name("offsets.slop"), compiler=self.compiler, library="element_at",
                            output=listing.with_name("offsets-64.proof"), no_z3=True)
            cert = listing.with_name("bounds-64.proof")
            original = (ts_heap.ROOT / "std/bounds.slop").read_text()
            bounds.write_text(original)
            certify.certify(bounds, compiler=self.compiler, output=cert, library="fits_range", no_z3=True)
            if self.width != 64:
                with self.assertRaisesRegex(verified.Failure, "64-bit words"):
                    capacity.prepare_imports(self.compiler, app, project)
                return
            _, report = capacity.prepare_imports(self.compiler, app, project)
            self.assertEqual(report["verification"], "partial")
            self.assertEqual(report["libraries"][0]["certificate"]["solver_queries"], 0)
            self.assertEqual(report["bounds_module_sha256"], sha256(bounds.read_bytes()).hexdigest())
            # Deliberately prove a weaker but true statement about a broken implementation.
            bounds.write_text(original.replace("at+count<=limit", "at<=limit").replace(" && count<=limit-at", ""))
            certify.certify(bounds, compiler=self.compiler, output=cert, library="fits_range", no_z3=True)
            with self.assertRaisesRegex(verified.Failure, "expected fits_range to prove"):
                capacity.prepare_imports(self.compiler, app, project)
            with self.assertRaisesRegex(verified.Failure, "changed"):
                capacity.confirm(self.compiler, app, report, project)

    def test_heap_and_frames_allow_exact_fits_and_stop_before_overflow(self):
        if self.width != 64:
            self.skipTest("the translated runtime needs a 64-bit compiler")
        runtime = Runtime(self.source, self.compiler)
        proof.check_bodies(runtime)
        code, _ = runtime.compile(b"""
fn exercise(self:G)->Unit = {
  heap_set(self.h,1,192)
  heap_set(self.h,38,heap_len(self.h))
  heap_set(self.h,60,128)
  heap_set(self.h,61,192)
  let before=enter_frame(64)
  let p=alloc(64)
  if before!=128 || p!=192 || alloc(0)!=256 || enter_frame(0)!=192 { trap("wrong span") }
  if argc()>0 {
    if arg(0)=="heap" { let past=alloc(1) }
    if arg(0)=="overflow" { let huge=alloc(usize_max()) }
    if arg(0)=="frame" { let extra=enter_frame(1) }
    if arg(0)=="wrap" { let larger=enter_frame(usize_max()) }
  }
  leave_frame(before)
  print_num(heap_get(self.h,1))
  print_num(heap_get(self.h,60))
}
fn main()->Unit = exercise(G(word_heap(256),word_map()))
""")
        with tempfile.TemporaryDirectory() as folder:
            exe = Path(folder)/"reserve"
            build_c(exe, code)
            self.assertEqual(subprocess.check_output([exe], timeout=10), b"256\n128\n")
            for which in ("heap", "overflow", "frame", "wrap"):
                failure = subprocess.run([exe, which], capture_output=True, timeout=10)
                reason = (b"translated heap exhausted. Rebuild with a larger --heap" if which in ("heap", "overflow")
                          else b"stack overflow")
                self.assertEqual((failure.returncode, failure.stdout, failure.stderr),
                                 (2, b"", b"Slop runtime error: "+reason+b"\n"))

    def test_reuse_requires_rounding_up_and_unlinking_first(self):
        self.reject(growth.check_reuse, (
            (b"size_class(n-1)+1", b"size_class(n-2)+1", "preceding size.*sat"),
            (b"64+size_class(n-1)+1", b"63+size_class(n-1)+1", "reserved free list.*sat"),
            (b"p==0 { return alloc(n) }", b"p==1 { return alloc(n) }", "on a miss.*sat"),
            (b"p==0 { return alloc(n) }", b"p==0 { return alloc(n+1) }", "on a miss.*sat"),
            (b"heap_set(self.h,list,heap_get(self.h,p))", b"heap_set(self.h,list,heap_get(self.h,p+1))",
             "unlinks.*sat"),
            (b"  clear_frame(p,n)\n", b"  clear_frame(p,n+1)\n", "unlinks.*sat"),
        ))
        data = ts_heap.WORDS.read_bytes()
        for before, after in ((b"PTRDIFF_MAX / width", b"PTRDIFF_MAX"),
                              (b"calloc(count, width)", b"malloc(count*width)")):
            self.assertNotEqual(ts_heap.word_digest(data.replace(before, after)), ts_heap.WORD_HELPERS)

    def test_copy_direction_and_offsets_are_proved(self):
        self.reject(growth.check_copy, (
            (b"if to<=from {", b"if to>=from {", "safe direction.*sat"),
            (b"to+(n-1-i),heap_get", b"to+(n-i),heap_get", "backward copy.*sat"),
            (b"to+i,heap_get(self.h,from+i)", b"to+i,heap_get(self.h,from+i+1)", "forward copy.*sat"),
        ))
        # An algebraically equivalent final index cannot hide a trapping intermediate.
        c = Checks()
        expr = ("sub", ("add", proof.number(ts_heap.MASK), proof.number(1)), proof.number(1))
        with self.assertRaisesRegex(ValueError, "overflow.*sat"):
            c.prove("overflow", True, c.nat(expr, {}) == ts_heap.MASK, logic="QF_LIA")

    def test_growth_rejects_bad_sizes_and_wrong_blocks(self):
        self.reject(growth.check_growth, (
            (b"if used<cap {", b"if used<=cap {", "space remains.*sat"),
            (b"cap==0 then 2 else if", b"cap==0 then 1 else if", "starts at two.*sat"),
            (b"live*2<cap then cap", b"live*2<cap then cap+1", "power of two.*sat"),
            (b"if room>2147483648", b"if room>=2147483648", "at most doubles.*sat"),
            (b"reuse(room*step)", b"reuse(room*step-1)", "entry block.*sat"),
            (b"release(from,cap*step)", b"release(from,room*step)", "entry block.*sat"),
            (b"copy_words(to,from,used*step)", b"copy_words(to,from,used*step+1)", "bulk copy fits.*sat"),
            (b"then reuse(room) else 0", b"then reuse(room-1) else 0", "installs.*sat"),
            (b"entry_hash(m,to+i*step)", b"entry_hash(m,to+(i+1)*step)", "retained entry.*sat"),
        ))
        self.reject(growth.check_trap, (
            (b"assert(false,why)", b"assert(true,why)", "trap.*sat"),
        ))

    def test_compaction_uses_deletion_bits_and_preserves_the_history(self):
        self.reject(growth.check_dead, (
            (b"bits!=0 && heap_get", b"bits==0 && heap_get", "skips.*sat"),
            (b"bits+i/64)", b"bits+i/32)", "bitmap.*sat"),
            (b">>(i%64)&1==1", b">>(i%32)&1==1", "requested bit.*sat"),
        ))
        self.reject(growth.check_growth, (
            (b"let log=alloc(used+3)", b"let log=alloc(used+2)", "reserves the history.*sat"),
            (b"copy_words(to+n*step", b"copy_words(to+i*step", "review Slop address"),
            (b"step)\n        n=n+1", b"step)\n        n=n+2", "live count.*sat"),
            (b"log+3+i,n)", b"log+2+i,n)", "prefix count.*sat"),
            (b"log+3+i,n)", b"log+3+i,i)", "prefix count.*sat"),
            (b"if !map_dead(m,i) {\n        copy_words", b"if map_dead(m,i) {\n        copy_words",
             "review Slop runtime"),
        ))

    def test_reject_unmodeled_operations_and_changed_runtime_storage(self):
        self.reject(proof.check_empty, (
            (b"fn map_empty(self:G,m:usize)->Unit = {", b"fn map_empty(self:G,m:usize)->Unit = {\n"
                                                    b"  heap_set(self.h,0,0)", "review Slop runtime"),
        ))
        self.reject(proof.check_entry, ((b"(e-1)*stride(m)", b"e*stride(m)", "review Slop runtime"),))
        self.reject(proof.check_hash_reads, (
            (b"mixed(h ^ heap_get(self.h,p+i))", b"mixed(h ^ heap_get(self.h,p+i+1))", "review Slop runtime"),
            (b"mixed(h ^ heap_get(self.h,p+i))", b"mixed(h ^ heap_get(self.h,p+(i+1)))", "only the key.*sat"),
        ))
        data = ts_heap.WORDS.read_bytes()
        self.assertEqual(ts_heap.word_digest(data), ts_heap.WORD_HELPERS)
        altered = data.replace(b"slop_heap_data(h)[i].value", b"slop_heap_data(h)[i+1].value")
        self.assertNotEqual(ts_heap.word_digest(altered), ts_heap.WORD_HELPERS)

    def test_reachability_witness_does_not_restrict_counterexamples(self):
        n, k = z3.Ints("n k")
        guard = z3.And(n > 0, k > 0, n*k <= ts_heap.MAX_WORDS)
        with self.assertRaisesRegex(ValueError, "valid reachability witness"):
            Checks().prove("invalid", guard, n*k > 0, logic="QF_NIA", witness={n: 0, k: 2})
        with self.assertRaisesRegex(ValueError, "valid reachability witness"):
            Checks().prove("incomplete", guard, n*k > 0, logic="QF_NIA", witness={n: 2})
        with self.assertRaisesRegex(ValueError, "counterexample.*sat"):
            Checks().prove("counterexample", guard, n*k <= 4, logic="QF_NIA", witness={n: 2, k: 2})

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

    def test_every_small_deletion_pattern_and_overlapping_copy(self):
        maps = sum(1 << cap for cap in (0, 2, 4, 8, 16))
        copies = sum((18-n)**2 for n in range(18))
        self.assertEqual(self.run_native(GROWTH), [maps, copies])

    def test_native_packed_slots_wrap_and_header_sentinels(self):
        expected = [1, 25, 136, 0, 1, 2, 3] + [0]*16 + [28, 29, 1, 0, 180, 16, 512, 900, 800, 0, 0]
        self.assertEqual(self.run_native(PROBE), expected)
