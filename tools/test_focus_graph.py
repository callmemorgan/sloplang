"""Exercise cross-module source identity and reachability in native Focus."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from bootstrap.sources import compiler_path
from tools.focus import Program, ROOT

SLOPC = compiler_path()


class FocusGraph(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="focus imports "))).resolve()
        self.entry = self.work / "entry.slop"
        self.env = dict(os.environ, PATH="", SLOPC=str(SLOPC))

    def write(self, name, source):
        path = self.work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(source.encode())
        return path

    def run_focus(self, *args, status=0, data=b"", project=False):
        files = [] if project else ["--file", self.entry, "--root", self.work]
        p = subprocess.run([ROOT / "slop", "focus", *args, *files], cwd=self.work, env=self.env,
                           input=data, capture_output=True, timeout=30)
        self.assertEqual(p.returncode, status, (p.stdout[:400], p.stderr[:400]))
        if status == 0:
            self.assertEqual(p.stderr, b"")
            return p.stdout
        self.assertFalse(p.stdout)
        return p.stderr

    def query(self, name, *args, group=False, **kwargs):
        flag = "--with-callers" if group else "--callers"
        return json.loads(self.run_focus(name, flag, "--all-files", "--json", *args, **kwargs))

    def check_sites(self, rows):
        for site in rows:
            path = Path(site["file"])
            data = path.read_bytes()
            lo, hi = site["file_span"]
            self.assertEqual(data[lo:hi].decode(), site["callee"].rsplit(".", 1)[-1], site)
            self.assertEqual(site["line"], 1 + data[:lo].count(b"\n"))
            self.assertEqual(site["column"], lo - data[:lo].rfind(b"\n"))
            self.assertIn(path.name + ".", site["caller"])

    def diamond(self):
        self.write("entry.slop", """use a.{left}
use b.{right}
fn main()->Unit = print_num(left()+right())
""")
        self.write("a.slop", """use data.math.{twice}
fn local()->usize = twice(2)
pub fn left()->usize = local()
""")
        self.write("b.slop", """use data.math.{twice}
fn local()->usize = 2
pub fn right()->usize = twice(local())+twice(1)
""")
        self.write("data/math.slop", "// 🦕\r\npub fn twice(n:usize)->usize = n+n\r\n")
        self.write("unrelated.slop", "this file is not reachable and must never be read")

    def test_diamond_duplicate_sites_original_spans_and_shortest_depth(self):
        self.diamond()
        direct = self.query("twice")
        self.assertEqual(direct["symbol"], "data/math.slop.twice")
        self.assertEqual(direct["callers"], ["a.slop.local", "b.slop.right"])
        self.assertEqual(len(direct["sites"]), 3)
        self.check_sites(direct["sites"])
        full = self.query("data/math.slop.twice", "--transitive", "--checked")
        self.assertTrue(full["checked"])
        self.assertEqual(full["callers"], direct["callers"] + ["a.slop.left", "entry.slop.main"])
        self.assertEqual([r["depth"] for r in full["sites"]], [1, 1, 1, 2, 2, 3])
        self.check_sites(full["sites"])
        plain = self.run_focus("twice", "--callers", "--transitive")
        self.assertEqual(plain.decode().splitlines(), full["callers"])
        self.assertEqual(self.query("entry.slop.main")["callers"], [])

    def test_private_homonyms_require_qualification_and_entry_wins(self):
        self.diamond()
        issue = self.query("local", status=1)
        self.assertEqual(issue["code"], "ambiguous_symbol")
        for prefix, expected in [("a", "left"), ("b", "right")]:
            name = f"{prefix}.slop.local"
            self.assertIn(name, issue["message"])
            self.assertEqual(self.query(name)["callers"], [f"{prefix}.slop.{expected}"])
        self.entry.write_text(self.entry.read_text() + "fn local()->usize = 0\n")
        self.assertEqual(self.query("local")["symbol"], "entry.slop.local")

    def test_grouping_and_compact_reports_keep_sources_separate(self):
        self.diamond()
        grouped = self.query("twice", "--transitive", group=True)
        ctx = grouped["context"]
        self.assertEqual(ctx.count("pub fn twice("), 1)
        self.assertIn("fn local()->usize = twice(2)", ctx)
        self.assertNotIn("fn local()->usize = 2", ctx)
        self.assertIn("// a.slop.local line 2", ctx)
        slim = self.query("twice", "--transitive", "--compact", group=True)
        self.assertEqual(grouped["revision"], slim["revision"])
        self.assertEqual(grouped["sites"], slim["sites"])
        self.assertIn("pub fn twice(n:usize)->usize", slim["context"])
        self.assertNotIn(" = n+n", slim["context"])
        self.assertLess(len(slim["context"]), len(ctx))

    def test_cycles_terminate_with_distinct_callers(self):
        self.write("entry.slop", "use lib.{start}\nfn main()->Unit = print_num(start(0))")
        self.write("lib.slop", """pub fn start(n:usize)->usize = if n==0 then 0 else next(n-1)
fn next(n:usize)->usize = if n==0 then 1 else start(n-1)+next(0)
""")
        q = self.query("next", "--transitive", "--checked")
        self.assertEqual(q["callers"], ["lib.slop.start", "lib.slop.next", "entry.slop.main"])
        self.assertEqual(len(q["sites"]), 4)
        self.check_sites(q["sites"])

    def test_imported_callback_and_generic_calls_are_source_references(self):
        self.write("entry.slop", "use lib.{run}\nfn main()->Unit = print_num(run(6))")
        self.write("lib.slop", """use shared.{Sink,send,echo}
fn print(n:usize)->usize !{} = n
fn local(f:Sink)->usize = f(2)
fn unused[T](x:T)->T = echo[T](x)
pub fn run(n:usize)->usize = send(print,echo(n))+local(print)
""")
        self.write("shared.slop", """pub type Sink = fn(usize)->usize !{}
pub fn send(f:Sink,n:usize)->usize = f(n)
pub fn echo[T](x:T)->T = x
""")
        for flags in [(), ("--checked",)]:
            callbacks = self.query("print", *flags)
            self.assertEqual(callbacks["callers"], ["lib.slop.run"])
            self.assertEqual(len(callbacks["sites"]), 2)
            self.check_sites(callbacks["sites"])
            generic = self.query("echo", *flags)
            self.assertEqual(generic["callers"], ["lib.slop.unused", "lib.slop.run"])
            self.check_sites(generic["sites"])

    def test_stored_functions_are_source_references(self):
        self.write("entry.slop", "use lib.{run}\nfn main()->Unit = print_num(run())")
        self.write("lib.slop", """use shared.{Act,inc}
type Box = {act:Act}
fn twice(n:usize)->usize = n*2
fn near()->Box = Box(twice)
fn far()->Box = Box(inc)
fn hidden(inc:usize)->usize = inc
pub fn run()->usize = {
  let act=near().act
  let other:Act=inc
  act(1)+other(2)+hidden(3)
}
""")
        self.write("shared.slop", """pub type Act = static fn(usize)->usize !{}
pub fn inc(n:usize)->usize = n+1
""")
        for flags in [(), ("--checked",)]:
            for name, callers in (("twice", ["lib.slop.near"]), ("inc", ["lib.slop.far", "lib.slop.run"])):
                stored = self.query(name, *flags)
                self.assertEqual(stored["callers"], callers)
                self.assertEqual(len(stored["sites"]), len(callers))
                self.check_sites(stored["sites"])
        for name, callers in (("twice", ("near",)), ("inc", ("far", "run"))):
            program = Program.load(self.work / "lib.slop", SLOPC, self.work)
            self.assertEqual(program.callers(name), callers)

    def test_constructors_ignore_match_labels_and_shadowing(self):
        self.write("entry.slop", "use lib.{run}\nfn main()->Unit = print_num(run())")
        self.write("lib.slop", """use data.{Item}
fn make()->Item = Empty
fn pattern(x:Item)->usize = match x { Empty => 0, Full(Empty) => Empty }
fn shadow(Empty:usize)->usize = Empty
pub fn run()->usize = pattern(make())+pattern(Full(shadow(4)))
""")
        self.write("data.slop", "pub type Item = Empty | Full(usize)")
        self.assertEqual(self.query("Empty", "--checked")["callers"], ["lib.slop.make"])
        full = self.query("Full", "--checked")
        context = self.query("Full", "--checked", group=True)["context"]
        self.assertIn("pub type Item = Empty | Full(usize)", context)
        self.assertEqual(full["symbol"], "data.slop.Full")
        self.assertEqual(full["callers"], ["lib.slop.run"])
        self.check_sites(full["sites"])

    def test_draft_queries_respect_imports_and_revision(self):
        self.diamond()
        before = self.query("twice")
        self.write("a.slop", "use data.math.{twice}\npub fn left()->usize = twice(false)")
        after = self.query("twice")
        self.assertNotEqual(before["revision"], after["revision"])
        self.assertIn("a.slop.left", after["callers"])
        self.assertEqual(self.query("twice", "--checked", status=1)["code"], "argument_type")
        self.write("data/math.slop", "fn twice(n:usize)->usize = n+n")
        self.assertIn("private", self.query("twice", status=1)["message"])
        self.write("data/math.slop", "pub fn no(n:usize)->usize = n")
        self.assertIn("unknown import", self.query("twice", status=1)["message"])

    def test_no_graph_edits_or_implicit_files(self):
        self.diamond()
        for flags in [("--all-files",), ("--transitive",), ("--callers", "--all-files", "--body", "()"),
                      ("--all-files", "--matches"), ("--callers", "--all-files", "--all-files")]:
            self.assertIn(b"usage:", self.run_focus("main", *flags, status=2))
        self.assertEqual(self.query("absent", status=1)["code"], "unknown_function")

    def test_compiler_units_report_physical_source_files(self):
        q = self.query("check_call", project=True)
        self.assertEqual(q["symbol"], "compiler/check.slop.check_call")
        self.assertIn("compiler/inference.slop.check_generic", q["callers"])
        self.check_sites(q["sites"])
        deep = self.query(q["symbol"], "--transitive", "--checked", project=True)
        self.assertEqual(deep["scope"], "compiler")
        self.assertEqual(deep["instances"][0]["result"], "Unit")
        self.assertIn("compiler/host_driver.slop.run_request", deep["callers"])
        self.check_sites(deep["sites"])

    def test_overlay_uses_import_edges_and_counts_implicit_receivers(self):
        self.write("entry.slop", "use a.{run}\nfn main()->usize = run(0)")
        self.write("a.slop", "use b.{add}\npub fn run(self:usize)->usize = add(2)")
        self.write("b.slop", "pub fn add(self n:usize)->usize = self+n\n")
        original = self.query("add", "--transitive")
        self.assertEqual(original["callers"], ["a.slop.run", "entry.slop.main"])
        self.check_sites(original["sites"])
        changed = self.query("add", "--checked", "--overlay-stdin", "--transitive",
                             data=b"use b.{add}\nfn main()->usize = add(1,2)")
        self.assertEqual(changed["callers"], ["entry.slop.main"])
        self.assertNotEqual(original["revision"], changed["revision"])
        self.assertEqual(self.query("add", "--transitive"), original)

    def test_retargeted_symlink_changes_identity_and_does_not_cross_root(self):
        self.write("entry.slop", "use alias.{go}\nfn main()->usize = go()")
        first = self.write("first.slop", "pub fn go()->usize = 1")
        second = self.write("second.slop", "pub fn go()->usize = 1")
        alias = self.work / "alias.slop"
        alias.symlink_to(first)
        before = self.query("go")
        self.assertEqual(before["symbol"], "first.slop.go")
        alias.unlink()
        alias.symlink_to(second)
        after = self.query("go")
        self.assertEqual(after["symbol"], "second.slop.go")
        self.assertNotEqual(after["revision"], before["revision"])
        alias.unlink()
        alias.symlink_to(ROOT / "examples/hello.slop")
        problem = self.query("go", status=1)
        self.assertIn("root", problem["message"])

    def test_direct_queries_preserve_the_entry_only_default(self):
        self.write("entry.slop", "use a.{echo,both}\nfn main()->usize = echo(5)+both()")
        self.write("a.slop", "pub fn echo(n:usize)->usize = n\npub fn both()->usize = echo(7)")
        self.assertEqual(self.run_focus("echo", "--callers"), b"main\n")
        q = self.query("echo", "--checked")
        self.assertEqual(q["callers"], ["entry.slop.main", "a.slop.both"])
        self.check_sites(q["sites"])
        self.assertEqual(self.query("echo", "--checked", group=True)["sites"], q["sites"])
