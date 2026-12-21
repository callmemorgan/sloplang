"""Exercise immutable version branches and page retirement through real generated code."""

import json
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

from bootstrap.sources import compiler_path
from bootstrap.test_file_input import ROOT, build_c


IMPORTS = """use std.history.{History,Version,Change,history,publish,refilter,revise,lookup,entry_at,
  release,active,size,live_versions,live_pages,page_size}
use std.history.{batch,stage,staged,discard,publish_staged,fold}
use std.map.{Entry}
use std.option.{Option,unwrap_or}
"""
DRIVER = IMPORTS + """
fn keep(key value:usize)->Bool !{} = value%3!=0 && key%5!=0
fn yes(key value:usize)->Bool !{} = true
fn no(key value:usize)->Bool !{} = false

fn describe(mut versions:Vec[Version],result:Change)->Unit = match result {
  Saved(v) => {
    versions.push(v)
    print_line("saved")
  },
  StaleVersion => print_line("stale"),
  MissingKey => print_line("missing"),
  OutOfOrder(i) => print_num(i),
  HistoryFull => print_line("full")
}

fn show(in h:History[usize],v:Version)->Unit = {
  if !active(h,v) {
    if lookup(h,v,1)!=None || entry_at(h,v,0)!=None || size(h,v)!=None { print_line("bad") }
    print_line("stale")
    return ()
  }
  let n=unwrap_or(size(h,v),usize_max())
  if entry_at(h,v,n)!=None { print_line("past end") }
  for j in 0..n {
    match entry_at(h,v,j) {
      None => print_line("missing"),
      Some(row) => {
        if unwrap_or(lookup(h,v,row.key),usize_max())!=row.value { print_line("wrong lookup") }
        if lookup(h,v,row.key+1)!=None { print_line("wrong gap") }
        write_num(row.key)
        write_byte(58)
        write_num(row.value)
        write_byte(32)
      }
    }
  }
  write_byte(10)
}

fn main()->Unit = {
  let mut h=history[usize]()
  let mut versions=Vec[Version]()
  let mut entries=Vec[Entry[usize,usize]]()
  let mut result=StaleVersion
  for i in 0..parse_num(arg(0)) { entries.push(Entry(3*i+1,i+7)) }
  publish(mut h,entries,mut result)
  describe(mut versions,result)
  entries.clear()
  for j in 0..((argc()-1)/4) {
    let offset=4*j+1
    let op=arg(offset)
    let base=versions[parse_num(arg(offset+1))]
    if op=="get" then show(h,base)
    else if op=="drop" then {
      release(mut h,base)
      print_num(live_versions(h))
    } else if op=="pages" then print_num(live_pages(h))
    else {
      if op=="keep" then refilter(mut h,base,keep,mut result)
      else if op=="all" then refilter(mut h,base,yes,mut result)
      else if op=="none" then refilter(mut h,base,no,mut result)
      else revise(mut h,base,parse_num(arg(offset+2)),parse_num(arg(offset+3)),mut result)
      describe(mut versions,result)
    }
  }
}
"""
STAGED = IMPORTS + """
fn visit(sum key:usize,value:Bytes)->usize !{} =
  if value=="row" && sum==key then sum+1 else 0

fn show(in h:History[Bytes],change:Change)->Unit = match change {
  Saved(v) => {
    print_num(unwrap_or(fold(h,v,0,visit),usize_max()))
    print_num(unwrap_or(size(h,v),usize_max()))
  },
  StaleVersion | MissingKey => print_line("bad"),
  HistoryFull => print_line("full"),
  OutOfOrder(i) => print_num(i)
}

fn main()->Unit = {
  let mut h=history[Bytes]()
  let mut b=batch[Bytes]()
  let mut change=MissingKey
  for i in 0..page_size() { stage(mut b,Entry(i,"row")) }
  stage(mut b,Entry(page_size()-1,"duplicate"))
  publish_staged(mut h,mut b,mut change)
  show(h,change)
  print_num(staged(b))
  print_num(live_versions(h))
  discard(mut b)
  for i in 0..(page_size()*3+1) { stage(mut b,Entry(i,"row")) }
  publish_staged(mut h,mut b,mut change)
  show(h,change)
  print_num(staged(b))
  let first=change
  stage(mut b,Entry(0,"row"))
  publish_staged(mut h,mut b,mut change)
  show(h,change)
  print_num(staged(b))
  print_num(live_pages(h))
  show(h,first)
  discard(mut b)
  publish_staged(mut h,mut b,mut change)
  show(h,change)
}
"""
VALIDATION = IMPORTS + """
fn main()->Unit = {
  let mut h=history[usize]()
  let mut g=history[usize]()
  let mut rows=Vec[Entry[usize,usize]]()
  rows.push(Entry(0,7))
  rows.push(Entry(usize_max(),13))
  let mut a=MissingKey
  let mut b=MissingKey
  publish(mut h,rows,mut a)
  publish(mut g,rows,mut b)
  match a {
    Saved(v) => {
      print_num(unwrap_or(lookup(h,v,usize_max()),0))
      if active(g,v) { print_line("foreign version") }
      release(mut g,v)
      print_num(live_versions(g))
      revise(mut g,v,0,1,mut b)
      if b==StaleVersion { print_line("stale") }
    },
    MissingKey | StaleVersion => print_line("bad"),
    OutOfOrder(i) => print_num(i),
    HistoryFull => print_line("full")
  }
  rows.push(Entry(2,0))
  publish(mut h,rows,mut b)
  if b==OutOfOrder(2) { print_line("unsorted") }
  rows.set(1,Entry(0,1))
  publish(mut h,rows,mut b)
  if b==OutOfOrder(1) { print_line("duplicate") }
  print_num(live_versions(h))
}
"""


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.exe = self.work / "history"

    def compile(self, source, status=0):
        cmd = [compiler_path(), "--file", ROOT / "examples/history.slop", "--overlay-stdin", "--json"]
        result = subprocess.run(cmd, input=source.encode(), capture_output=True, timeout=20)
        self.assertEqual(result.returncode, status, result.stderr[:800])
        return result.stdout if not status else json.loads(result.stderr)

    def build(self, source, exhausted=False):
        generated = self.compile(source)
        if exhausted:
            header = (ROOT / "bootstrap/system.h").read_bytes()
            marker = b"static size_t last;\n    return last == SIZE_MAX"
            self.assertEqual(header.count(marker), 1)
            altered = self.work / "test_system.h"
            altered.write_bytes(header.replace(marker, b"static size_t last=SIZE_MAX-1;\n    return last == SIZE_MAX"))
            generated = generated.replace(b'#include "system.h"', f'#include "{altered}"'.encode())
        build_c(self.exe, b"#define SLOP_VEC_TRACE\n" + generated)

    def execute(self, *args):
        run = subprocess.run([self.exe, *map(str, args)], capture_output=True, timeout=20)
        self.assertEqual(run.returncode, 0, run.stderr[-600:])
        trace = run.stderr.splitlines()
        self.assertEqual(set(trace), {b"vec alloc", b"vec free"})
        self.assertEqual(trace.count(b"vec alloc"), trace.count(b"vec free"))
        return run.stdout.decode().splitlines()

    def test_pages_released_only_when_the_last_reference_retires(self):
        self.build(DRIVER)
        self.assertEqual(self.execute(385, "pages", 0, 0, 0, "put", 0, 385, 12, "pages", 0, 0, 0,
                                      "all", 1, 0, 0, "pages", 0, 0, 0, "drop", 1, 0, 0,
                                      "pages", 0, 0, 0, "drop", 0, 0, 0, "pages", 0, 0, 0,
                                      "none", 2, 0, 0, "drop", 2, 0, 0, "pages", 0, 0, 0,
                                      "drop", 2, 0, 0, "get", 3, 0, 0),
                         ["saved", "4", "saved", "5", "saved", "5", "2", "5", "1", "4",
                          "saved", "1", "0", "1", ""])

    def test_differential_branching_changes_releases_and_search(self):
        self.build(DRIVER)
        rng = random.Random(1105)
        for n in (0, 1, 127, 128, 129, 385, 1025):
            with self.subTest(n=n):
                versions = [{3*i+1: i+7 for i in range(n)}]
                args, expected = [n], ["saved"]
                for j in range(100):
                    op = rng.choice(["put", "put", "keep", "none", "all", "get", "drop"])
                    base = rng.randrange(len(versions))
                    if j % 3 == 0:
                        base = rng.choice([i for i, v in enumerate(versions) if v is not None] or [0])
                    source = versions[base]
                    key = rng.choice(list(source)) if source and j%4 else 2
                    value = rng.randrange(100000)
                    args.extend((op, base, key, value))
                    if op == "drop":
                        versions[base] = None
                        expected.append(str(sum(v is not None for v in versions)))
                    elif source is None:
                        expected.append("stale")
                    elif op == "get":
                        expected.append("".join(f"{k}:{v} " for k, v in source.items()))
                    elif op == "put" and key not in source:
                        expected.append("missing")
                    else:
                        if op == "put":
                            versions.append(source | {key: value})
                        else:
                            versions.append({k: v for k, v in source.items()
                                             if op == "all" or op == "keep" and v%3 and k%5})
                        expected.append("saved")
                for i, items in enumerate(versions):
                    args.extend(("get", i, 0, 0))
                    expected.append("stale" if items is None else "".join(f"{k}:{v} " for k, v in items.items()))
                self.assertEqual(self.execute(*args), expected)

    def test_invalid_sort_and_foreign_versions_do_not_modify_the_map(self):
        self.build(VALIDATION)
        self.assertEqual(self.execute(), ["13", "1", "stale", "unsorted", "duplicate", "1"])

    def test_staged_pages_move_only_on_success(self):
        self.build(STAGED)
        self.assertEqual(self.execute(), ["128", "129", "0", "385", "385", "0", "1", "1", "0",
                                          "5", "385", "385", "0", "0"])
        self.build(STAGED, exhausted=True)
        self.assertEqual(self.execute(), ["128", "129", "0", "385", "385", "0", "full", "1",
                                          "4", "385", "385", "full"])

    def test_no_callbacks_from_a_stale_version(self):
        self.build(IMPORTS + """
fn count(total key value:usize)->usize = {
  print_num(key)
  total+value
}
fn main()->Unit = {
  let mut h=history[usize]()
  let mut b=batch[usize]()
  let mut result=MissingKey
  for i in 0..3 { stage(mut b,Entry(i+3,i*5)) }
  publish_staged(mut h,mut b,mut result)
  match result {
    Saved(v) => {
      print_num(unwrap_or(fold(h,v,7,count),100))
      release(mut h,v)
      print_num(unwrap_or(fold(h,v,7,count),100))
    },
    StaleVersion | MissingKey | HistoryFull => (),
    OutOfOrder(i) => ()
  }
}
""")
        self.assertEqual(self.execute(), ["3", "4", "5", "22", "100"])

    def test_worker_cannot_request_a_stamp_through_a_helper(self):
        src = IMPORTS + """
fn work()->usize = {
  let mut h=history[usize]()
  let rows=Vec[Entry[usize,usize]]()
  let mut result=MissingKey
  publish(mut h,rows,mut result)
  live_versions(h)
}
fn visit(c:usize,path data:Bytes)->usize = work()
fn main()->usize = sum_files(".",0,1,0,visit)
"""
        self.assertIn("unsupported operation in parallel visitor", self.compile(src, status=1)["message"])

    def test_history_cannot_hold_interior_mutable_handles(self):
        src = IMPORTS + "fn main()->Unit = { let h=history[Words]() }\n"
        self.assertIn("resource handle", self.compile(src, status=1)["message"])

    def test_stamp_exhaustion_never_reuses_an_id(self):
        self.build(DRIVER, exhausted=True)
        self.assertEqual(self.execute(1, "put", 0, 1, 33, "all", 0, 0, 0, "get", 0, 0, 0,
                                      "pages", 0, 0, 0), ["saved", "full", "full", "1:7 ", "1"])

    def test_reusing_a_slot_cannot_revive_an_old_version(self):
        self.build(DRIVER)
        self.assertEqual(self.execute(1, "all", 0, 0, 0, "drop", 0, 0, 0, "put", 1, 1, 44,
                                      "get", 0, 0, 0, "put", 0, 1, 11, "drop", 0, 0, 0,
                                      "get", 1, 0, 0, "get", 2, 0, 0),
                         ["saved", "saved", "1", "saved", "stale", "stale", "2", "1:7 ", "1:44 "])

    def test_cannot_rewrite_pages_forge_handles_or_run_effectful_filter(self):
        cases = [
            ("entries.clear()", "h.pages.clear()", "opaque_field"),
            ("entries.clear()", "let v=Version(0,1)", "private_constructor"),
            ("value%3!=0 && key%5!=0", "monotonic_ms()>1", "missing_effect"),
        ]
        for before, after, code in cases:
            with self.subTest(after=after):
                self.assertEqual(self.compile(DRIVER.replace(before, after), status=1)["code"], code)
