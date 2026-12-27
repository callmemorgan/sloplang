"""Exercise release comparison with a compiler, saved snapshots and real Git objects."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
COMPILER = Path(shutil.which(os.getenv("SLOPC") or str(ROOT / "build/slopc"))).resolve()
GIT = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
SCRIPT = """#!/bin/sh
print_help() {
    printf '%s\\n' \\
        'usage: slop build [--json] FILE -o FILE' \\
        '       slop one|two [--list]' \\
        '                       [--more]' \\
        'Use --shared to set the same option everywhere.'
}
touch executed
"""
SOURCE = """// pub fn hidden()
fn helper()->u32 = 7
type Local = Alone
pub type Point = {x:u32,y:u32}
pub type Score = private {n:u32} where n<100
pub type State = opaque {secret:Local}
pub type Choice[T] = Left(T) | Right
pub type Mapper[A,B] = fn(A)->B !{}
pub fn count(n:u32)->u32 !{}
  requires n<42
  ensures out==n
= (n)
pub fn text()->Bytes !{} ensures out=="//  x" = "//  x"
"""


class ApiDiffTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="api diff "))).resolve()
        self.env = dict(os.environ, **GIT, SLOPC=str(COMPILER))
        self.script = self.work / "slop"
        self.script.write_text(SCRIPT)
        self.source = self.work / "std" / "nested" / "demo.slop"
        self.source.parent.mkdir(parents=True)
        self.source.write_text(SOURCE)

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.work, env=self.env, text=True)

    def tool(self, *args, status=0):
        result = subprocess.run([sys.executable, "-I", "-S", ROOT / "tools/api_diff.py", *args],
                                cwd=self.work, env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        if status:
            self.assertFalse(result.stdout)
            return result.stderr
        self.assertFalse(result.stderr)
        return result.stdout

    def snapshot(self):
        return json.loads(self.tool("snapshot", "--root", ".", "--json"))["signatures"]

    def test_nested_module_visibility_and_ordered_members(self):
        entries = self.snapshot()
        self.assertEqual(list(entries), sorted(entries))
        self.assertIn("module std.nested.demo", entries)
        self.assertEqual(entries["field std.nested.demo.Point.y"], "2 y:u32")
        self.assertEqual(entries["field std.nested.demo.Score.n"], "1 n:u32")
        self.assertIn("where n<100", entries["type std.nested.demo.Score"])
        self.assertIn("opaque", entries["type std.nested.demo.State"])
        self.assertEqual(entries["variant std.nested.demo.Choice.Left"], "1 Left(T)")
        self.assertEqual(entries["variant std.nested.demo.Choice.Right"], "2 Right")
        self.assertIn("fn(A)->B!{}", entries["type std.nested.demo.Mapper"])
        self.assertIn("requires n<42 ensures out==n", entries["fn std.nested.demo.count"])
        self.assertIn('"//  x"', entries["fn std.nested.demo.text"])
        for hidden in ("secret", "helper", "Local", "hidden"):
            self.assertNotIn(hidden, str(entries))

    def test_cli_uses_continuations_and_aliases_without_running_the_script(self):
        entries = self.snapshot()
        for key in ("command build", "flag build -o", "flag build --json", "command one",
                    "flag one --list", "flag two --more", "flag --shared"):
            self.assertIn(key, entries)
        self.assertFalse((self.work / "executed").exists())

    def test_layout_body_comments_and_opaque_fields_do_not_change_the_api(self):
        before = self.snapshot()
        self.source.write_text(SOURCE.replace("secret:Local", "other:u32,flag:Bool")
                               .replace("= (n)", "= helper()").replace("==n", " == n // = value")
                               .replace("x:u32,y:u32", "x : u32,\n  y : u32"))
        self.assertEqual(before, self.snapshot())

    def test_import_identity_matters_but_effect_order_does_not(self):
        source = """use std.left.{Thing}
pub fn send(value:Thing)->Thing !{state,io} = value
pub fn keep[Thing](value:Thing)->Thing !{} = value
"""
        self.source.write_text(source)
        first = self.snapshot()
        self.source.write_text(source.replace("state,io", "io,state"))
        self.assertEqual(first, self.snapshot())
        self.source.write_text(source.replace("std.left", "std.right"))
        next_api = self.snapshot()
        self.assertIn("std.right.Thing", next_api["fn std.nested.demo.send"])
        self.assertEqual([key for key in first if first[key] != next_api[key]], ["fn std.nested.demo.send"])

    def test_json_text_round_trip_and_structured_diff(self):
        self.assertEqual(self.tool("snapshot", "--root", ".", "-o", "old.txt"), "")
        self.tool("snapshot", "--root", ".", "--json", "-o", "old.json")
        same = json.loads(self.tool("diff", "old.json", "old.txt", "--json"))
        self.assertEqual(same, {"schema_version": 1, "added": {}, "removed": {}, "changed": {}})
        self.source.write_text(SOURCE.replace("Right", "Missing").replace("x:u32,y:u32", "y:u32,x:u32")
                               .replace("n<42", "n<41").replace('"//  x"', '"// x"'))
        self.script.write_text(SCRIPT.replace("--list", "--all"))
        self.tool("snapshot", "--root", ".", "--json", "-o", "new.json")
        report = json.loads(self.tool("diff", "old.json", "new.json", "--json"))
        self.assertIn("variant std.nested.demo.Choice.Missing", report["added"])
        self.assertIn("variant std.nested.demo.Choice.Right", report["removed"])
        self.assertIn("flag two --all", report["added"])
        self.assertIn("flag one --list", report["removed"])
        self.assertIn("field std.nested.demo.Point.x", report["changed"])
        self.assertIn("fn std.nested.demo.text", report["changed"])
        self.assertIn("n<42", report["changed"]["fn std.nested.demo.count"]["before"])
        self.assertIn("n<41", report["changed"]["fn std.nested.demo.count"]["after"])
        text = self.tool("diff", "old.txt", "new.json")
        self.assertEqual(text, self.tool("diff", "old.json", "new.json"))
        self.assertIn("~ fn std.nested.demo.count", text)
        self.assertIn("- variant std.nested.demo.Choice.Right", text)

    def test_git_refs_ignore_dirty_files_and_preserve_the_index(self):
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-qm", "first")
        self.git("tag", "v1")
        self.source.write_text(SOURCE.replace("n<42", "n<40"))
        self.git("commit", "-qam", "next")
        self.source.write_text("invalid source")
        self.git("add", ".")
        self.script.write_text("invalid script")
        before = self.git("status", "--porcelain")
        args = ("git-diff", "--root", ".", "--from", "v1", "--to", "HEAD")
        text = self.tool(*args)
        self.assertIn("Slop API diff v1..HEAD", text)
        self.assertIn("Changed (1)", text)
        self.assertIn("n<40", text)
        self.assertEqual(text, self.tool(*args))
        self.assertEqual(json.loads(self.tool(*args, "--json"))["from"], "v1")
        self.tool(*args[:-1], "missing", status=2)
        self.assertEqual(before, self.git("status", "--porcelain"))
        self.assertEqual(self.source.read_text(), "invalid source")
        self.assertEqual(self.script.read_text(), "invalid script")
        self.assertFalse((self.work / "executed").exists())

    def test_invalid_input_leaves_existing_output_alone(self):
        self.source.write_text("pub fn unfinished(")
        self.assertIn("demo.slop", self.tool("snapshot", "--root", ".", "-o", "slop", status=2))
        self.assertEqual(self.script.read_text(), SCRIPT)
        self.source.write_text('{"schema_version": 7, "signatures": {}}')
        self.assertIn("invalid API snapshot", self.tool("diff", self.source, self.source, status=2))

    def test_real_standard_library_and_launcher(self):
        data = json.loads(self.tool("snapshot", "--json"))
        self.assertEqual(data["schema_version"], 1)
        entries = data["signatures"]
        self.assertIn("flag migrate --allow-dirty", entries)
        self.assertIn("flag focus --arm-at", entries)
        self.assertIn("variant std.option.Option.Some", entries)
        self.assertIn("fn std.option.unwrap_or", entries)
        self.assertIn("ensures", entries["fn std.lines.next_line"])
        self.assertIn("module std.core", entries)


if __name__ == "__main__":
    unittest.main()
