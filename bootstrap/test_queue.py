"""Bounded transfers of owned messages, including both ends shutting down."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from bootstrap.sources import compiler_path
from bootstrap.test_file_input import ROOT, build_c

IMPORT = """use std.queue.{Queue,Transfer,bounded,queued,try_send,try_receive,close,stop}
"""
START = IMPORT + """fn main()->Unit = {
  let mut q=bounded[ByteVec](2)
  let mut pending=Vec[ByteVec]()
  let mut status=Empty
  let mut x=byte_vec()
  vec_extend(mut x,"hello")
"""


class QueueTests(unittest.TestCase):
    def compile(self, source=None, status=0):
        cmd = [compiler_path(), "--json", "--file", ROOT / "examples/dispatch.slop"]
        if source is not None:
            cmd.append("--overlay-stdin")
        result = subprocess.run(cmd, input=(source or "").encode(), capture_output=True, timeout=20)
        self.assertEqual(result.returncode, status, result.stderr[:500])
        if status:
            self.assertFalse(result.stdout)
            return json.loads(result.stderr)
        return result.stdout

    def run_traced(self, source, expected, allocations=None):
        c = self.compile(source)
        exe = Path(self.enterContext(tempfile.TemporaryDirectory())) / "transfer"
        build_c(exe, b"#define SLOP_VEC_TRACE\n" + c)
        p = subprocess.run([exe], capture_output=True, timeout=10)
        self.assertEqual((p.returncode, p.stdout), (0, expected), p.stderr[:500])
        trace = p.stderr.splitlines()
        self.assertEqual(set(trace), {b"vec alloc", b"vec free"})
        self.assertEqual(trace.count(b"vec alloc"), trace.count(b"vec free"))
        if allocations is not None:
            self.assertEqual(trace.count(b"vec alloc"), allocations)

    def test_dispatch_example_orders_real_child_replies(self):
        self.run_traced(None, b"sender kept three\none\ntwo\nthree\n", 8)

    def test_receiver_stops_with_items_in_both_stacks(self):
        self.run_traced(START + """
  let mut other=Vec[ByteVec]()
  let mut dst=Vec[ByteVec]()
  try_receive(mut q,mut dst,mut status)
  if status==Empty { print_line("empty") }
  pending.push(move(x))
  try_send(mut q,mut pending,mut status)
  if status==Sent { print_num(pending.len) }
  for i in 0..2 {
    let mut m=byte_vec()
    vec_push(mut m,65+narrow(i))
    pending.push(move(m))
    try_send(mut q,mut pending,mut status)
  }
  if status==Full { print_line(vec_bytes(pending[0])) }
  try_receive(mut q,mut dst,mut status)
  if status==Received { print_line(vec_bytes(dst[0])) }
  try_send(mut q,mut pending,mut status)
  print_num(queued(q))
  let mut a=byte_vec()
  vec_extend(mut a,"sender one")
  let mut b=byte_vec()
  vec_extend(mut b,"sender two")
  pending.push(move(a))
  other.push(move(b))
  try_send(mut q,mut pending,mut status)
  if status==Full { print_line("full") }
  try_send(mut q,mut other,mut status)
  if status==Full { print_line("full") }
  stop(mut q)
  stop(mut q)
  try_receive(mut q,mut dst,mut status)
  if status==Closed { print_num(queued(q)) }
  try_send(mut q,mut pending,mut status)
  if status==Closed { print_line(vec_bytes(pending[0])) }
  try_send(mut q,mut other,mut status)
  if status==Closed { print_line(vec_bytes(other[0])) }
}
""", b"empty\n0\nB\nhello\n2\nfull\nfull\n0\nsender one\nsender two\n", 10)

    def test_close_drains_in_fifo_order_even_across_reversals(self):
        self.run_traced(IMPORT + """
fn main()->Unit = {
  let mut q=bounded[usize](17)
  let mut source=Vec[usize]()
  let mut target=Vec[usize]()
  let mut status=Empty
  try_send(mut q,mut source,mut status)
  if status==Empty { print_line("nothing to send") }
  for i in 0..4096 {
    source.push(i)
    try_send(mut q,mut source,mut status)
    if status==Full {
      try_receive(mut q,mut target,mut status)
      try_send(mut q,mut source,mut status)
    }
  }
  close(mut q)
  source.push(9000)
  try_send(mut q,mut source,mut status)
  if status==Closed { print_num(source.pop()) }
  for i in 0..18 { try_receive(mut q,mut target,mut status) }
  if status==Closed { print_num(target.len) }
  for i in 0..target.len { if target[i]!=i { print_num(i) } }
  let mut zero=bounded[usize](0)
  source.push(1)
  try_send(mut zero,mut source,mut status)
  if status==Full { print_num(source.len) }
}
""", b"nothing to send\n9000\n4096\n1\n")

    def test_messages_must_be_owned_and_cannot_alias(self):
        for body, code in [
            ("pending.push(move(x))\n  try_send(mut q,mut pending,mut status)\n  print_num(vec_len(x))",
             "use_after_move"),
            ("let v=vec_view(x)\n  pending.push(move(x))\n  print_view(v)", "live_view"),
            ("pending.push(vec_view(x))", "compile"),
            ("let bad=bounded[ByteView](2)", "compile"),
            ("try_send(mut q,mut q.incoming,mut status)", None),
            ("try_receive(mut q,mut q.outgoing,mut status)", None),
        ]:
            with self.subTest(body=body):
                issue = self.compile(START + body + "\n}\n", 1)
                self.assertEqual(issue["category"], "compile")
                if code:
                    self.assertEqual(issue["code"], code, issue)
