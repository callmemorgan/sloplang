"""Impact fingerprints are hints. Native whole-program checks decide admission."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools.focus import DEFAULT_COMPILER, Program, ROOT, native
from tools.impact import Impact, benchmark, index


class ImpactTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.path = self.root / "main.slop"

    def load(self, source):
        self.path.write_bytes(source.encode())
        return Impact(Program.load(self.path))

    def test_callers_collapse_cycles_and_diamonds_in_source_order(self):
        session = self.load("""fn bottom()->usize = bottom()
fn left()->usize = bottom()+bottom()
fn top()->usize = left()+right()+loopback()
fn loopback()->usize = top()
fn right()->usize = bottom()
fn main()->usize = top()
""")
        data = session.report("bottom")
        self.assertEqual(data["validation"], "unchecked")
        self.assertEqual(data["direct_callers"], ["bottom", "left", "right"])
        self.assertEqual(data["indirect_callers"], ["top", "loopback", "main"])
        self.assertEqual(data["calls"], ["bottom"])
        with self.assertRaisesRegex(ValueError, "unknown"):
            session.report("absent")

    def test_visitors_are_calls_but_patterns_and_locals_are_not(self):
        session = self.load("""type State = Idle | Busy
fn pick()->State = Idle
fn value(s:State)->usize = match s { Idle => 0, Busy => 1 }
fn shadow(Idle:usize)->usize = Idle
fn visit(v:State,p b:Bytes)->usize = value(v)
fn run()->usize = sum_files(".",0,1,pick(),visit)
fn main()->usize = run()
""")
        self.assertEqual(session.report("Idle")["direct_callers"], ["pick"])
        visit = session.report("visit")
        self.assertEqual(visit["direct_callers"], ["run"])
        self.assertEqual(visit["indirect_callers"], ["main"])
        self.assertIn("sum_files", session.report("run")["calls"])

    def test_dependency_fingerprints_ignore_line_shifts_and_follow_body_edits(self):
        source = """fn item()->usize = 1
fn other()->usize = 2
fn link()->usize = item()
fn main()->usize = link()
"""
        before = self.load(source)
        new = before.report("link", ["item()", "other()"])
        self.assertTrue(new["clean_match"])
        self.assertFalse(new["written_signature_changed"])
        self.assertEqual(new["after"]["calls"], ["other"])
        self.assertNotEqual(new["interfaces_sha256"], new["after"]["interfaces_sha256"])
        after = self.load(source.replace("= 1", "= 1024"))
        for name in ("item", "link", "main", "other"):
            a, b = before.graph.describe(name), after.graph.describe(name)
            for key in ("signature_sha256", "interfaces_sha256"):
                self.assertEqual(a[key], b[key])
            self.assertEqual(a["definition_sha256"] != b["definition_sha256"], name == "item")
            self.assertEqual(a["dependencies_sha256"] != b["dependencies_sha256"], name != "other")

    def test_imported_public_types_and_private_implementation(self):
        model, lib = self.root / "model.slop", self.root / "lib.slop"
        model.write_text("pub type Count = {raw:usize}")
        lib.write_text("use model.{Count}\nfn helper()->usize = 1\npub fn get()->Count = Count(helper())")
        first = self.load("use lib.{get}\nfn main()->usize = get().raw")
        self.assertEqual(first.report("get")["direct_callers"], ["main"])
        a = first.report("main", ["raw", "raw"])
        self.assertFalse(a["changed"])
        lib.write_text(lib.read_text().replace("= 1", "= 2"))
        with self.assertRaisesRegex(ValueError, "stale"):
            first.check("main", "get().raw")
        second = Impact(Program.load(self.path))
        b = second.report("main")
        self.assertEqual(a["interfaces_sha256"], b["interfaces_sha256"])
        self.assertNotEqual(a["dependencies_sha256"], b["dependencies_sha256"])
        second.check("main", "get().raw")
        model.write_text("pub type Count = {raw:Bool}")
        with self.assertRaisesRegex(ValueError, "stale"):
            second.check("main", "get().raw")
        third = Impact(Program.load(self.path))
        self.assertNotEqual(b["interfaces_sha256"], third.report("main")["interfaces_sha256"])
        with self.assertRaisesRegex(ValueError, "type mismatch"):
            third.check("main", "get().raw")

    def test_lru_only_reuses_identical_successful_checks(self):
        p = self.load("fn first()->usize = 1\nfn main()->usize = first()").program
        session = Impact(p, capacity=2)
        with patch.object(p, "check", wraps=p.check) as checked:
            for target, body, hit in [("first", "2", False), ("main", "2", False),
                                      ("first", "2", True), ("main", "3", False),
                                      ("first", "2", True), ("main", "2", False)]:
                value, actual = session.check(target, body)
                self.assertEqual(actual, hit)
                self.assertEqual(value, session.clean(target, body))
            self.assertEqual(checked.call_count, 4)
            for bad in ("false", "false", "1 fn extra()->usize = 0"):
                with self.assertRaises(ValueError):
                    session.check("first", bad)
            self.assertEqual(checked.call_count, 7)
        with self.assertRaisesRegex(ValueError, "stale"):
            session.check("main", "2", p.revision("first"))
        self.path.write_text(self.path.read_text().replace("1", "3"))
        with self.assertRaisesRegex(ValueError, "stale"):
            session.check("main", "2")

    def test_invalid_sibling_prevents_a_successful_local_edit(self):
        session = self.load("fn broken()->usize = false\nfn main()->usize = 0")
        self.assertEqual(session.report("main")["validation"], "unchecked")
        with self.assertRaisesRegex(ValueError, "type mismatch"):
            session.report("main", ["0", "1"])

    def test_focus_binds_standalone_revisions_to_the_canonical_entry_and_root(self):
        p = self.load("fn main()->usize = 0").program
        revision = p.revision("main")
        same = Program.load(self.path, root=self.root)
        self.assertEqual(same.revision("main"), revision)
        other = self.root / "other.slop"
        other.write_bytes(p.data)
        for changed in (Program.load(other), Program.load(self.path, root=self.root.parent)):
            self.assertNotEqual(changed.revision("main"), revision)
            with self.assertRaisesRegex(ValueError, "stale"):
                changed.check("main", "1", revision)

    def test_cache_rejects_changed_compiler_and_retargeted_entry(self):
        compiler = Path(shutil.copy(DEFAULT_COMPILER, self.root / "slopc"))
        data = "fn main()->usize = 0"
        a, b = self.root / "one.slop", self.root / "two.slop"
        a.write_text(data)
        b.write_text(data)
        self.path.symlink_to(a)
        session = Impact(Program.load(self.path, compiler))
        revision = session.program.revision("main")
        self.assertEqual(revision, Program.load(a, compiler).revision("main"))
        session.check("main", "1")
        self.path.unlink()
        self.path.symlink_to(b)
        with self.assertRaisesRegex(ValueError, "stale"):
            session.check("main", "1")
        second = Impact(Program.load(self.path, compiler))
        for p in (session.program, second.program):
            with self.assertRaisesRegex(ValueError, "stale"):
                p.check("main", "1", revision)
        second.check("main", "1")
        compiler.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "stale"):
            second.check("main", "1")

    def test_focus_rejects_entry_retargeted_during_native_emission(self):
        a, b = self.root / "a.slop", self.root / "b.slop"
        for path in (a, b):
            path.write_text("fn main()->usize = 0")
        self.path.symlink_to(a)
        p = Program.load(self.path)

        def retarget(compiler, data, *flags):
            output = native(compiler, data, *flags)
            if "--file" in flags:
                self.path.unlink()
                self.path.symlink_to(b)
            return output

        with patch("tools.focus.native", side_effect=retarget), self.assertRaisesRegex(ValueError, "stale"):
            p.check("main", "1", p.revision("main"))

    def test_source_replaced_during_check_and_clean_oracle_disagreement(self):
        session = self.load("fn main()->usize = 0")
        with patch.object(session.program, "check", side_effect=lambda *args: self.path.write_text("changed")):
            with self.assertRaisesRegex(ValueError, "stale"):
                session.check("main", "1")
        self.path.write_bytes(session.program.data)
        self.assertFalse(session.check("main", "1")[1])
        with patch.object(session, "clean", return_value=b"disagreement"):
            with self.assertRaisesRegex(ValueError, "differ"):
                session.report("main", ["0", "1"])
        self.assertFalse(session.check("main", "1")[1])

    def test_inserted_branch_changes_c_and_keeps_every_other_definition(self):
        (self.root / "lib.slop").write_text("pub fn value()->usize = 1")
        session = self.load("""use lib.{value}
pub type State = Idle | Busy(usize)
pub fn get(n:State)->usize = match n { Busy(x) => x, Idle => value() }
fn send()->Unit = ((print_num(get(Idle))))
fn main()->Unit = { // 🐉
 let impact_probe = 0
 send()
}
""")
        result = benchmark(session.program)
        self.assertEqual(result["clean_matches"], 3)
        self.assertEqual(result["changed_c"], 3)
        self.assertTrue(all(row["reused_definitions"] == 3 for row in result["rows"]))
        self.assertTrue(all(t > 0 for t in result["median_ns"].values()))
        self.assertEqual(session.program.data, self.path.read_bytes())

    def test_bad_index_cannot_claim_reuse(self):
        p = self.load("fn main()->usize = 0").program
        row = dict(file=str(self.path), name="main", start=0, end=len(p.data),
                   c_start=1, c_end=3, effects=[])
        for data in ([row, row], [dict(row, c_end=4)], [dict(row, end=-1)], [], [False]):
            with patch("tools.impact.native", return_value=json.dumps(data)), self.assertRaises(ValueError):
                index(p, p.data, b"abc")

    def test_cli_indexed_effects_and_revision(self):
        session = self.load("fn act()->Unit = ()\nfn main()->Unit = act()")
        cmd = [sys.executable, "-m", "tools.impact", "act", "--file", self.path, "--json"]
        info = json.loads(subprocess.check_output(cmd, cwd=ROOT))
        result = json.loads(subprocess.check_output(
            [*cmd, "--index", "--against", info["revision"], "--replace", "()", "print_num(1)"], cwd=ROOT))
        self.assertEqual(result["validation"], "checked")
        self.assertTrue(result["changed"])
        self.assertFalse(result["written_signature_changed"])
        self.assertEqual(result["after"]["effects"], {"act": ["io"], "main": ["io"]})
        bad = subprocess.run([*cmd, "--replace", "()", "print_num(false)"], capture_output=True, cwd=ROOT)
        self.assertEqual(bad.returncode, 1)
        self.assertEqual(bad.stdout, b"")
        self.assertIn("type mismatch", json.loads(bad.stderr)["error"])
        self.assertEqual(self.path.read_bytes(), session.program.data)
