"""Compact contexts change only the presentation of large types."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.focus import ROOT, Diagnostic, Program

MODEL = """pub type Row = {raw:usize}
pub type Detail = {line:usize}
pub // π
type Status[T] = Idle | Loading | Ready(T) | Cancelled | Paused | Resumed | Rejected(Detail) |
  Archived | Queued | Finished | Aborted | Invalid | Stopped
pub fn inspect(s:Status[Row])->usize = 1
"""
ENTRY = """use model.{Row,Status,inspect}
pub fn choose(Loading:usize)->Status[Row] =
 if Loading==0 then Idle else Ready[Row](Row(Loading))
fn main()->usize = inspect(choose(1))
"""
WIDE = """pub type Metrics = {len:usize,size:usize,index:usize,min:usize,max:usize,
 first:usize,last:usize,current:usize,previous:usize,pending:usize,remaining:usize,complete:usize}
"""


class CompactFocusTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.model = root / "model.slop"
        self.entry = root / "main.slop"
        self.model.write_bytes(MODEL.replace("\n", "\r\n").encode())
        self.entry.write_text(ENTRY)

    def test_imported_payloads_shadowing_and_grouped_requests(self):
        p = Program.load(self.entry)
        plain = p.context("choose")
        short = p.context("choose", compact=True)
        # Loading is a parameter. Rejected is unused, but its record is
        # still part of the transitive layout and remains visible.
        self.assertIn("pub // π\r\ntype Status[T] = Idle | Ready(T) | ... // 11 cases omitted", short)
        self.assertIn("pub type Detail = {line:usize}", short)
        self.assertIn("use model.{Row,Status}", short)
        self.assertTrue(short.endswith(p.function("choose").definition(p.data) + "\n"))
        self.assertIn("Ready(T) | Cancelled", plain)
        self.assertEqual(p.context("choose"), plain)
        for name in ("Status", "Ready", "inspect"):
            self.assertEqual(p.context(name, compact=True), p.context(name))

        via_call = p.context("main", compact=True)
        self.assertIn("type Status[T] = ... // 13 cases omitted", via_call)
        self.assertIn("pub fn inspect(s:Status[Row])->usize\n", via_call)
        self.assertIn("pub fn choose(Loading:usize)->Status[Row]\n", via_call)
        group = p.group_context(("choose", "main", "choose"), compact=True)
        self.assertEqual(group.count("type Status[T]"), 1)
        self.assertIn("Idle | Ready(T) | ...", group)
        self.assertTrue(group.endswith(ENTRY.split("\n", 1)[1]))

    def test_hidden_case_edits_diagnostics_and_revision(self):
        p = Program.load(self.entry)
        revision = p.revision("choose")
        short = p.context("choose", compact=True)
        self.assertNotIn("Cancelled", short)
        p.check("choose", "Cancelled", revision)
        with self.assertRaises(Diagnostic) as failure:
            p.check("choose", "Ready[Row](true)", revision)
        self.assertEqual(failure.exception.fields["code"], "argument_type")
        self.assertEqual(failure.exception.fields["body"], [11, 15])
        self.assertEqual(self.entry.read_bytes(), p.data)

        self.model.write_bytes(self.model.read_bytes().replace(b"Cancelled", b"Withdrawn"))
        fresh = Program.load(self.entry)
        self.assertEqual(fresh.context("choose", compact=True), short)
        self.assertNotEqual(fresh.revision("choose"), revision)
        for snapshot in (p, fresh):
            with self.assertRaisesRegex(ValueError, "stale context"):
                snapshot.check_range("choose", 0, 0, " ", revision)

    def test_incomplete_match_keeps_all_cases_for_entire_group(self):
        body = "match choose(1) { Ready(row) => row.raw }"
        self.entry.write_text(ENTRY.replace("inspect(choose(1))", body))
        p = Program.load(self.entry)
        for names in (("main",), ("main", "choose"), ("choose", "main")):
            short = p.group_context(names, compact=True)
            self.assertEqual(short, p.group_context(names))
            self.assertIn("Idle | Loading | Ready(T) | Cancelled", short)
        with self.assertRaises(Diagnostic) as failure:
            p.check("main", body, p.revision("main"))
        self.assertEqual(failure.exception.fields["code"], "missing_case")
        self.assertTrue(failure.exception.fields["missing"].endswith("Idle"))

    def test_grouped_patterns_are_not_constructor_calls(self):
        # In a draft the scrutinee can be unknown and the alternatives
        # can disagree. Both declarations must be visible for the repair.
        self.entry.write_text("""use model.{Status}
type Flag = On | Off
fn draft()->usize = match unknown() { On | Idle => 1 }
""")
        p = Program.load(self.entry)
        self.assertEqual(p.references("draft"), ({"unknown"}, {"Flag", "Status"}))
        self.assertEqual(p.callers("Idle"), ())
        short = p.context("draft", compact=True)
        self.assertEqual(short, p.context("draft"))
        self.assertIn("type Flag = On | Off", short)
        self.assertIn("Idle | Loading | Ready(T) | Cancelled", short)

    def test_matches_in_visible_contracts_and_local_sums(self):
        local = MODEL + ENTRY.split("\n", 1)[1]
        p = Program.load(self.entry)
        self.assertIn("cases omitted", p.context("main", compact=True))
        self.entry.write_text(local)
        self.assertIn("cases omitted", Program.load(self.entry).context("main", compact=True))
        for imported in (False, True):
            self.entry.write_text(ENTRY if imported else local)
            path = self.model if imported else self.entry
            path.write_text(path.read_text().replace("->usize = 1", "->usize requires match s { Idle => true } = 1"))
            p = Program.load(self.entry)
            self.assertEqual(p.context("main", compact=True), p.context("main"))
            self.assertIn("Idle | Loading | Ready(T) | Cancelled", p.context("main"))

    def test_duplicate_type_draft_preserves_the_visible_record(self):
        self.entry.write_text(MODEL + "type Status = {id:usize}\nfn read(s:Status)->usize = s.id")
        p = Program.load(self.entry)
        self.assertIn("type Status = {id:usize}", p.context("read"))
        self.assertEqual(p.context("read", compact=True), p.context("read"))

    def test_wide_record_reads_projections_and_writable_arguments(self):
        self.model.write_text(WIDE)
        self.entry.write_text("""use model.{Metrics}
type Frame = {metrics:Metrics}
type Flag = On | Off
fn bump(mut n:usize)->Unit = { n=n+1 }
fn update(mut f:Frame)->Unit = bump(mut f.metrics.index)
fn read(m:Metrics)->usize = m.len+m.size
fn start()->Metrics = Metrics(0,1,2,3,4,5,6,7,8,9,10,11)
fn state(f:Flag)->Bool = match f { On => true, Off => false }
fn main()->usize = {
 let mut f=Frame(start())
 update(mut f)
 read(f.metrics)+f.metrics.current
}
""")
        p = Program.load(self.entry)
        self.assertIn("{len:usize,size:usize,...} // 10 fields omitted", p.context("read", compact=True))
        self.assertIn("{index:usize,...} // 11 fields omitted", p.context("update", compact=True))
        self.assertIn("{current:usize,...} // 11 fields omitted", p.context("main", compact=True))
        group = p.group_context(("read", "update"), compact=True)
        self.assertIn("{len:usize,size:usize,index:usize,...} // 9 fields omitted", group)
        self.assertIn("fn bump(mut n:usize)->Unit\n", group)
        for names in (("Metrics",), ("start",), ("start", "read"), ("read", "state")):
            self.assertEqual(p.group_context(names, compact=True), p.group_context(names))

        revision = p.revision("read")
        p.check("read", "m.pending", revision)
        with self.assertRaisesRegex(Diagnostic, "unknown field"):
            p.check("read", "m.missing", revision)
        self.model.write_text(WIDE.replace("pending", "waiting"))
        self.assertEqual(Program.load(self.entry).context("read", compact=True), p.context("read", compact=True))
        with self.assertRaisesRegex(ValueError, "stale context"):
            p.check("read", "m.len", revision)

    def test_protected_or_unresolved_layouts_stay_complete(self):
        for field in ("ByteVec", "Vec[usize]", "ByteView", "Words", "Unknown", "Metrics", "Box[usize]"):
            with self.subTest(field=field):
                self.entry.write_text(WIDE.replace("last:usize", "last:" + field)
                                      + "type Box[T] = {n:T}\nfn read(m:Metrics)->usize = m.len")
                p = Program.load(self.entry)
                self.assertEqual(p.context("read", compact=True), p.context("read"))
        for layout in (WIDE.replace("Metrics", "Metrics[T]"), WIDE.rstrip() + " where true\n",
                       WIDE.replace("index:", "size:"), WIDE + WIDE):
            with self.subTest(layout=layout):
                self.entry.write_text(layout + "fn read(m:Metrics)->usize = m.len")
                p = Program.load(self.entry)
                self.assertEqual(p.context("read", compact=True), p.context("read"))

    def test_nested_layout_resolves_in_the_declaring_module(self):
        inner = self.entry.with_name("inner.slop")
        self.model.write_text("use inner.{Item}\n" + WIDE.replace("last:usize", "last:Item"))
        self.entry.write_text("""use model.{Metrics}
type Item = {value:usize}
fn read(m:Metrics)->usize = m.len
""")
        inner.write_text("pub type Item = {values:Vec[usize]}\n")
        p = Program.load(self.entry)
        self.assertEqual(p.context("read", compact=True), p.context("read"))
        inner.write_text("pub type Item = {value:usize}\n")
        short = Program.load(self.entry).context("read", compact=True)
        self.assertIn("{len:usize,last:Item,...} // 10 fields omitted", short)
        self.assertIn("pub type Item = {value:usize}", short)
        self.model.write_text("type Item = {values:ByteVec}\n" + self.model.read_text())
        p = Program.load(self.entry)
        self.assertEqual(p.context("read", compact=True), p.context("read"))

    def test_shared_nested_records_are_distinct_from_cycles(self):
        inner = self.entry.with_name("inner.slop")
        self.entry.write_text("use model.{Metrics}\nfn read(m:Metrics)->usize = m.len\n")
        layout = WIDE.replace("first:usize,last:usize", "first:Point,last:Point")
        self.model.write_text("use inner.{Point}\n" + layout)
        for fields, short in (("x:usize", True), ("x:Point", False), ("x:ByteVec", False),
                              ("x:Delta,y:Delta", True), ("x:Loop", False)):
            with self.subTest(fields=fields):
                inner.write_text("pub type Delta = {d:usize}\n"
                                 + ("pub type Loop = {other:Point}\n" if fields == "x:Loop" else "")
                                 + "pub type Point = {" + fields + "}\n")
                p = Program.load(self.entry)
                expected = p.context("read", compact=True)
                result = subprocess.check_output([p.compiler, "--file", self.entry, "--focus", "read",
                                                  "--compact"], timeout=10)
                self.assertEqual(result, expected.encode())
                self.assertEqual("fields omitted" in expected, short)
                self.assertIn("first:Point,last:Point", expected)
                if not short:
                    self.assertEqual(expected, p.context("read"))

    def test_shareable_pattern_is_never_omitted(self):
        self.entry.write_text(WIDE.replace("last:usize", "last:Pattern") +
                              "fn read(m:Metrics)->usize = m.len\nfn main()->Unit = ()")
        p = Program.load(self.entry)
        self.assertIn("{len:usize,last:Pattern,...} // 10 fields omitted", p.context("read", compact=True))
        p.check("read", p.body("read"), p.revision("read"))

    def test_compiler_state_and_small_sums(self):
        compiler = Program.load()
        short = compiler.context("find_local", compact=True)
        self.assertLess(len(short), len(compiler.context("find_local")))
        self.assertIn("locals:Vec[Binding]", short)
        self.assertIn(compiler.types["Binding"], short)
        self.assertIn("cases omitted", short)
        self.assertEqual(compiler.context("word", compact=True), compiler.context("word"))
        self.entry.write_text("type Flag = On | Off\nfn start()->Flag = On")
        p = Program.load(self.entry)
        self.assertEqual(p.context("start", compact=True), p.context("start"))

    def test_cli_context_and_revision(self):
        cmd = [sys.executable, "-m", "tools.focus", "choose", "--file", self.entry]
        plain = json.loads(subprocess.check_output([*cmd, "--json"], cwd=ROOT))
        short = json.loads(subprocess.check_output([*cmd, "--compact", "--json"], cwd=ROOT))
        self.assertEqual(short["revision"], plain["revision"])
        self.assertNotIn("cases omitted", plain["context"])
        self.assertIn("cases omitted", short["context"])
        self.assertEqual(subprocess.check_output([*cmd, "--compact"], cwd=ROOT), short["context"].encode())
        group = json.loads(subprocess.check_output([*cmd, "--compact", "--with-callers", "--json"], cwd=ROOT))
        self.assertEqual(group["callers"], ["main"])
        self.assertIn("cases omitted", group["context"])
        self.assertIn("fn main()", group["context"])
        check = [*cmd, "--body", "Cancelled", "--against", short["revision"]]
        self.assertEqual(subprocess.check_output(check, cwd=ROOT), b"checked choose\n")
        for invalid in ([*cmd, "--callers"], check):
            result = subprocess.run([*invalid, "--compact"], cwd=ROOT, capture_output=True, check=False)
            self.assertEqual(result.returncode, 2)
            self.assertIn(b"--compact requires a context request", result.stderr)
