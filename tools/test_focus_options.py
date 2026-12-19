"""Regressions for Focus usage, import splicing and diagnostics."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SLOPC = Path(os.environ.get("SLOPC", ROOT / "build/slopc")).resolve()
STD = ("--std-root", str(ROOT / "std"))


class FocusOptionTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="focus options "))).resolve()

    def write(self, name, text):
        path = self.root / name
        path.write_text(text)
        return path

    def slopc(self, *args, status=0):
        run = subprocess.run([SLOPC, *args, *STD], cwd=self.root, capture_output=True, timeout=15)
        self.assertEqual(run.returncode, status, (args, run.stderr[:512]))
        return run

    def test_usage_lists_every_focus_mode(self):
        run = subprocess.run([SLOPC, "--focus"], capture_output=True, timeout=15)
        self.assertNotEqual(run.returncode, 0)
        for flag in (b"--project DIR", b"--proof-input", b"--all-files", b"--arm-at SITE EXPR"):
            self.assertIn(flag, run.stderr)

    def test_imported_union_matched_only_by_arms_keeps_its_import(self):
        self.write("b.slop", "pub type Reply = Found(usize) | Missing\n"
                             "pub fn lookup(n:usize)->Reply = if n>0 then Found(n) else Missing\n")
        entry = self.write("a.slop", "use b.{Reply,lookup}\n\n"
                                     "type Other = Hit | Miss\n\n"
                                     "fn report(n:usize)->usize = match lookup(n) {\n"
                                     "  Found(v) => v,\n  Missing => 0\n}\n\n"
                                     "fn main()->Unit = print_num(report(3))\n")
        view = self.slopc("--focus", "report", "--file", entry).stdout.decode()
        self.assertIn("use b.{Reply,lookup}\n", view)
        self.assertIn("pub type Reply = Found(usize) | Missing\n", view)
        self.assertNotIn("Other", view)

    def test_import_into_an_entry_without_declarations_is_not_misreported(self):
        self.write("math.slop", "pub fn mid(a:usize)->usize = a\n")
        for text in ("", "// nothing yet\n"):
            with self.subTest(text=text):
                entry = self.write("empty.slop", text)
                run = self.slopc("--focus", "mid", "--file", entry, "--import", "math.{mid}",
                                 "--json", status=1)
                problem = json.loads(run.stderr)
                self.assertEqual(problem["code"], "not_editable")
                for bad in ("math.{mid} //", "math.{mid}\nuse other.{x}", "math.{mid"):
                    run = self.slopc("--focus", "mid", "--file", entry, "--import", bad, "--json", status=1)
                    self.assertIn(json.loads(run.stderr)["code"], ("invalid_import", "syntax", "lexical"))
                self.assertEqual(entry.read_text(), text)

    def test_text_ambiguity_names_the_revision_for_range(self):
        entry = self.write("amb.slop", "fn f(x:usize)->usize = x+x\nfn main()->Unit = print_num(f(1))\n")
        flags = ("--focus", "f", "--file", entry, "--replace", "x", "y")
        revision = json.loads(self.slopc(*flags, "--json", status=1).stderr)["revision"]
        text = self.slopc(*flags, status=1).stderr.decode()
        self.assertIn(f"Use --range with --against {revision}. Matching byte ranges [[0,1],[2,3]]", text)
        # The printed revision is accepted, so the hint can be followed as written.
        run = self.slopc("--focus", "f", "--file", entry, "--range", "0", "1", "1", "--against", revision)
        self.assertEqual(run.stderr, b"")
        tool = [sys.executable, "-m", "tools.focus", "f", "--file", entry, "--compiler", SLOPC, *STD,
                "--replace", "x", "y"]
        python = subprocess.run(tool, cwd=ROOT, capture_output=True, timeout=30)
        self.assertEqual(python.returncode, 1, python.stderr[:512])
        python_revision = json.loads(subprocess.run([*tool, "--json"], cwd=ROOT, capture_output=True,
                                                    timeout=30).stderr)["revision"]
        self.assertIn(f"Use --range with --against {python_revision}. ".encode(), python.stderr)

    def test_append_main_requires_main_in_the_entry(self):
        entry = self.write("nomain.slop", "type Reply = Ok(usize) | Pending\n"
                                          "fn show(r:Reply)->Unit = match r {\n"
                                          "  Ok(n) => print_num(n),\n  Pending => print_line(\"p\")\n}\n")
        run = self.slopc("--focus", "Reply", "--file", entry, "--add-case", "Cancelled", "--arm", "()",
                         "--append-main", "show(Cancelled)", "--preview", status=1)
        self.assertEqual(run.stdout, b"")
        self.assertIn(b"missing fn main", run.stderr)

    def test_checked_facts_keep_text_and_json_separate(self):
        entry = self.write("facts.slop", "fn main()->Unit = { let n=arg(0)\nprint_num(parse_num(n)) }\n")
        args = "--focus", "main", "--file", entry
        facts = json.loads(self.slopc(*args, "--checked", "--json").stdout)
        rows = facts["instances"][0]["bindings_and_calls"]
        self.assertEqual([row["kind"] for row in rows], ["call", "bind", "call", "call"])
        self.assertEqual(self.slopc(*args, "--at", "8").stdout, b"main  Bytes  [8, 14)\n")

    def test_arm_at_options_are_still_validated_while_parsing(self):
        entry = self.write("r.slop", (ROOT / "examples/reply.slop").read_text())
        for tail in (("--arm-at",), ("--arm-at", "1"), ("--arm-at", "1", "--json"), ("--arm-at", "--x", "1")):
            with self.subTest(tail=tail):
                run = subprocess.run([SLOPC, "--focus", "Reply", "--file", entry, *STD,
                                      "--add-case", "Cancelled", "--arm", "()", *tail],
                                     capture_output=True, timeout=15)
                self.assertNotEqual(run.returncode, 0)
                self.assertIn(b"usage:", run.stderr)


if __name__ == "__main__":
    unittest.main()
