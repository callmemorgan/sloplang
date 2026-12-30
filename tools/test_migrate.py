"""Run migrations against the native Slop parser, real files and temporary Git repositories."""

from argparse import Namespace
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools import migrate

ROOT = Path(__file__).resolve().parents[1]
COMPILER = Path(shutil.which(os.getenv("SLOPC") or str(ROOT / "build/slopc"))).resolve()
GIT = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
RENAME = {"kind": "rename", "from": "math.plus", "to": "math.add"}
REPLACE = {"kind": "replace", "from": "math.less", "to": "math.greater", "args": [1, 0]}
NOTE = {"kind": "note", "symbol": "math.plus", "message": "Check the result.", "hint": "Read the contract."}
SOURCE = "use math.{plus}\nfn f()->u32 = plus(1,2)\n"
API = "pub fn plus(a b:u32)->u32 = a+b\npub fn less(a b:u32)->Bool = a<b\n"


class MigrationTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="migration "))).resolve()
        self.env = dict(os.environ, **GIT, PYTHON=sys.executable, SLOPC=str(COMPILER))
        self.source = self.write("client.slop", SOURCE)
        self.rules = self.spec([RENAME])

    def write(self, name, text):
        path = self.work / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(text.encode())
        return path

    def spec(self, rules, start="0.2.0", end="0.3.0", **extra):
        spec = {"schema_version": 1, "from": start, "to": end, "rules": rules, **extra}
        return self.write(f"specs/to-{end}.json", json.dumps(spec))

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.work, env=self.env, text=True)

    def tool(self, *args, status=0, end="0.3.0", shipped=False, direct=False):
        cmd = [sys.executable, "-I", "-S", ROOT / "tools/migrate.py"] if direct else [ROOT / "slop", "migrate"]
        cmd += ["--from", "0.2.0", "--to", end]
        if not shipped:
            cmd += ["--rules", self.rules]
        result = subprocess.run([*cmd, *args], cwd=self.work, env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        if status == 2:
            self.assertFalse(result.stdout)
            return result.stderr
        self.assertFalse(result.stderr)
        return result.stdout

    def test_dry_run_check_apply_and_second_apply_outside_git(self):
        self.source.chmod(0o750)
        previous = self.source.stat()
        text = self.tool()
        self.assertIn("--- client.slop\n+++ client.slop", text)
        self.assertIn("-use math.{plus}", text)
        self.assertIn("+fn f()->u32 = add(1,2)", text)
        self.assertEqual(self.tool("--check", status=1, direct=True), text)
        self.assertEqual(self.source.stat().st_mtime_ns, previous.st_mtime_ns)
        self.assertEqual(self.source.read_text(), SOURCE)
        data = json.loads(self.tool("--apply", "--json"))
        self.assertTrue(data["applied"])
        self.assertEqual(self.source.read_text(), SOURCE.replace("plus", "add"))
        self.assertEqual(self.source.stat().st_mode, previous.st_mode)
        self.assertNotEqual(self.source.stat().st_ino, previous.st_ino)
        after = self.source.stat()
        self.assertEqual(self.tool("--apply"), "")
        self.assertEqual(self.source.stat().st_ino, after.st_ino)
        self.assertEqual(self.tool("--check"), "")
        self.assertEqual(list(self.work.glob(".*")), [])

    def test_resolved_declarations_imports_and_shadows(self):
        provider = self.write("math.slop", API)
        other = self.write("other.slop", API)
        unrelated = self.write("unrelated.slop", SOURCE.replace("math", "other"))
        before = """// plus(1,2) • ß
use math.{plus,less}
type Row = {plus:u32}
fn message()->Bytes = "plus(1,2)"
fn local(plus:u32)->u32 = plus
fn field(row:Row)->u32 = row.plus
fn block()->u32 = {
  let plus=1
  plus
}
fn use_it(n:u32)->u32 ensures out==plus(n,1) = plus(n,1)
"""
        self.source.write_text(before)
        self.tool("--apply", ".")
        self.assertEqual(self.source.read_text(), before.replace("{plus,less}", "{add,less}").replace("plus(n,1)", "add(n,1)"))
        self.assertEqual(provider.read_text(), API.replace("plus", "add"))
        self.assertEqual(other.read_text(), API)
        self.assertEqual(unrelated.read_text(), SOURCE.replace("math", "other"))
        self.assertEqual(self.tool("--check"), "")

    def test_types_generic_calls_and_pipes(self):
        self.write("lib.slop", "pub type Box[T] = {value:T}\npub fn box[T](x:T)->Box[T] = Box(x)\n")
        self.spec([{"kind": "rename", "from": "lib.Box", "to": "lib.Cell"},
                   {"kind": "rename", "from": "lib.box", "to": "lib.pack"}])
        before = "use lib.{Box,box}\nfn f(n:u32)->Box[u32] = box[u32](n)\nfn g(n:u32)->Box[u32] = n |> box()\n"
        self.source.write_text(before)
        self.tool("--apply", self.source)
        self.assertEqual(self.source.read_text(), before.replace("Box", "Cell").replace("box", "pack"))

    def test_removed_export_does_not_hide_a_callback_parameter(self):
        self.write("callbacks.slop", "pub type Op = fn(u32,u32)->u32 !{}\n")
        before = SOURCE.replace("use math", "use callbacks.{Op}\nuse math")
        callback = "fn local(plus:Op)->u32 = plus(1,2)\n"
        self.source.write_text(before + callback)
        self.tool("--apply", self.source)
        self.assertEqual(self.source.read_text(), before.replace("plus", "add") + callback)

    def test_variant_renames_follow_the_union_into_match_arms(self):
        api = self.write("lib.slop", "pub type State = On | Off\n")
        self.spec([{"kind": "rename", "from": "lib.State.On", "to": "lib.State.Ready"}])
        before = "use lib.{State}\nfn show(s:State)->Bool = match s { On => true, Off => false }\nfn new()->State = On\n"
        self.source.write_text(before)
        self.tool("--apply")
        self.assertEqual(self.source.read_text(), before.replace("On", "Ready"))
        self.assertEqual(api.read_text(), "pub type State = Ready | Off\n")
        self.assertEqual(self.tool("--check"), "")

    def test_notes_for_module_import_and_builtin(self):
        self.spec([{**NOTE, "symbol": "math"}, {**NOTE, "symbol": "print_num"}])
        self.source.write_text(SOURCE + "fn main()->Unit = print_num(f())\n")
        data = json.loads(self.tool("--json"))
        self.assertEqual([n["symbol"] for n in data["notes"]], ["math", "print_num"])

    def test_qualified_paths_and_local_receivers(self):
        self.spec([{"kind": "rename", "from": "old.math.plus", "to": "new.ops.add"}])
        self.source.write_text("""use old.math.{plus,less}
fn f()->u32 = old.math.plus(1,2)+plus(1,2)
fn local(old:Row)->u32 = old.math.plus(1,2)
fn field(old:Row)->u32 = old.math.plus
""")
        self.tool("--apply")
        self.assertEqual(self.source.read_text(), """use new.ops.{add}
use old.math.{less}
fn f()->u32 = new.ops.add(1,2)+add(1,2)
fn local(old:Row)->u32 = old.math.plus(1,2)
fn field(old:Row)->u32 = old.math.plus
""")

    def test_a_missing_old_module_and_multihop_byte_offsets(self):
        self.rules = self.rules.parent
        self.spec([{"kind": "rename", "from": "math.plus", "to": "intermediate.long_name"}])
        self.spec([{"kind": "rename", "from": "intermediate.long_name", "to": "new.math.add"}], "0.3.0", "0.4.0")
        before = ("// 你好\r\n" + SOURCE.rstrip().replace("\n", "\r\n")).encode()
        self.source.write_bytes(before)
        preview = self.tool("--json", end="0.4.0")
        self.assertEqual(preview, self.tool("--json", direct=True, end="0.4.0"))
        data = json.loads(preview)
        self.assertEqual(set(data), {"from", "to", "schema_version", "applied", "edits", "notes"})
        self.assertEqual((data["from"], data["to"], data["schema_version"]), ("0.2.0", "0.4.0", 1))
        self.assertFalse(data["applied"])
        replay = before
        for edit in data["edits"]:
            start, end = edit["start"], edit["end"]
            self.assertEqual(edit["path"], "client.slop")
            self.assertEqual(replay[start:end], edit["before"].encode())
            replay = replay[:start] + edit["after"].encode() + replay[end:]
        self.assertEqual(replay, before.replace(b"math", b"new.math").replace(b"plus", b"add"))
        self.assertEqual(self.source.read_bytes(), before)
        self.assertIn("No newline at end of file", self.tool("--apply", end="0.4.0"))
        self.assertEqual(self.source.read_bytes(), replay)
        self.assertEqual(self.tool("--apply", end="0.4.0"), "")

    def test_replace_only_simple_arguments_preserving_comments(self):
        self.spec([REPLACE])
        self.write("math.slop", API)
        self.source.write_text("use math.{less}\nfn test(x:u32)->Bool = less(x, // first\n  42)\n")
        data = json.loads(self.tool("--apply", "--json", self.source))
        self.assertEqual(data["notes"], [])
        self.assertEqual(self.source.read_text(), "use math.{greater}\nfn test(x:u32)->Bool = greater(42, // first\n  x)\n")
        self.assertEqual(self.tool("--check", self.source), "")

    def test_unsafe_replacement_keeps_the_entire_import(self):
        self.spec([REPLACE])
        for expression in ("less(f(),2)", "less", "1 |> less(2)", "less(1)", "less(mut n,2)", "less(1+2,2)"):
            with self.subTest(expression):
                before = f"use math.{{less}}\nfn g()->Bool = less(1,2)\nfn f()->Bool = {expression}\n"
                self.source.write_text(before)
                report = json.loads(self.tool("--apply", "--json"))
                self.assertEqual(len(report["notes"]), 1)
                self.assertFalse(report["applied"])
                self.assertEqual(report["edits"], [])
                self.assertEqual(self.source.read_text(), before)
                self.tool("--check", status=1)

    def test_name_capture_and_conflicting_imports(self):
        for before in ("use math.{plus}\nfn f(add:u32)->u32 = plus(add,1)\n",
                       "use math.{plus}\nuse other.{plus}\nfn f()->u32 = plus(1,2)\n"):
            with self.subTest(before):
                self.source.write_text(before)
                report = json.loads(self.tool("--check", "--json", status=1))
                self.assertEqual(report["edits"], [])
                self.assertEqual(len(report["notes"]), 1)

    def test_a_collision_in_one_client_keeps_the_declaration_and_all_uses(self):
        self.spec([{"kind": "rename", "from": "lib.inc", "to": "lib.size"}])
        library = self.write("lib.slop", "pub fn inc(n:usize)->usize = n+1\n")
        main = self.write("main.slop", "use lib.{inc}\nfn size()->usize = 1\nfn main()->usize = inc(size())\n")
        client = self.write("a.slop", "use lib.{inc}\nfn more()->usize = inc(1)\n")
        original = {path: path.read_bytes() for path in (library, main, client)}
        for options, status in (((), 0), (("--check",), 1), (("--apply",), 0)):
            report = json.loads(self.tool("--json", *options, status=status))
            self.assertFalse(report["applied"])
            self.assertEqual(report["edits"], [])
            self.assertEqual([(row["path"], row["line"]) for row in report["notes"]],
                             [("a.slop", 1), ("a.slop", 2), ("lib.slop", 1), ("main.slop", 1), ("main.slop", 3)])
            for row in report["notes"]:
                self.assertIn("size is already in use", row["message"])
                if row["path"] != "main.slop":
                    self.assertIn("main.slop", row["message"])
        self.assertEqual({path: path.read_bytes() for path in original}, original)
        run = subprocess.run([COMPILER, "--no-verify", "--file", main], cwd=self.work, capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_a_refused_replacement_leaves_other_rules_independent(self):
        self.spec([REPLACE, RENAME])
        good = self.write("a.slop", "use math.{less}\nfn f()->Bool = less(1,2)\n")
        bad = self.write("z.slop", "use math.{less}\nfn f()->Bool = less(1+1,2)\n")
        original = [path.read_bytes() for path in (good, bad)]
        report = json.loads(self.tool("--apply", "--json"))
        self.assertEqual({row["path"] for row in report["notes"]}, {"a.slop", "z.slop"})
        self.assertEqual([path.read_bytes() for path in (good, bad)], original)
        self.assertEqual(self.source.read_text(), SOURCE.replace("plus", "add"))

    def test_notes_have_locations_and_exclude_comments_strings_and_parameters(self):
        self.spec([NOTE, {"kind": "note", "symbol": "@match", "message": "Review the cases."}])
        self.source.write_text(SOURCE + """// match
fn local(plus:Bytes)->Bytes = plus
fn text()->Bytes = "plus"
fn read(x:Choice)->u32 = match x { A => 1, B => 2 }
""")
        text = self.tool("--check", status=1)
        self.assertEqual(text.count("client.slop:"), 1)
        self.assertIn("Read the contract.", text)
        report = json.loads(self.tool("--json"))
        self.assertEqual([n["line"] for n in report["notes"]], [1, 2, 6])
        for note in report["notes"][:2]:
            self.assertEqual(self.source.read_bytes()[note["start"]:note["end"]], b"plus")

    def test_shipped_notes_exclude_loop_measures_and_make_no_edits(self):
        before = """fn down(n:usize)->usize
  requires n<=42
  ensures out==0
  decreases n
= if n==0 then 0 else down(n-1)
fn loop(mut n:usize)->Unit = { while n>0 decreases n { n=n-1 } }
"""
        self.source.write_text(before)
        data = json.loads(self.tool("--json", "--check", shipped=True, status=1))
        self.assertEqual([n["symbol"] for n in data["notes"]], ["@contract", "@decreases"])
        self.assertIn("slop receipt", data["notes"][0]["message"])
        self.assertIn("WASI", data["notes"][1]["message"])
        self.assertEqual(data["edits"], [])
        self.tool("--apply", shipped=True)
        self.assertEqual(self.source.read_text(), before)

    def test_staged_file_notes_find_calls_even_when_an_early_return_leaves_the_file_open(self):
        before = """use std.fs.{create_new,write_chunk,cancel_new}
use std.io.{FileError}
fn save()->Result[Unit,FileError] = {
  let file=create_new("out")?
  write_chunk(file,"data")?
  cancel_new(file)
}
"""
        self.source.write_text(before)
        data = json.loads(self.tool("--json", "--check", shipped=True, status=1))
        self.assertEqual([(n["line"], n["symbol"]) for n in data["notes"]],
                         [(1, "std.fs.create_new"), (1, "std.fs.write_chunk"),
                          (4, "std.fs.create_new"), (5, "std.fs.write_chunk")])
        create, write = data["notes"][-2:]
        self.assertIn("NewFile", create["message"])
        self.assertIn("finish_new", create["hint"])
        self.assertIn("cancel_new", create["hint"])
        self.assertIn("borrow", write["message"])
        self.assertIn("in file:NewFile", write["hint"])
        self.assertEqual(data["edits"], [])
        self.tool("--apply", shipped=True)
        self.assertEqual(self.source.read_text(), before)

    def test_staged_file_notes_ignore_other_modules_with_the_same_names(self):
        self.write("other.slop", "pub fn create_new()->usize = 1\npub fn write_chunk(n:usize)->usize = n\n")
        self.source.write_text("use other.{create_new,write_chunk}\nfn main()->usize = write_chunk(create_new())\n")
        self.assertEqual(self.tool("--check", shipped=True), "")

    def test_shipped_040_notes_flag_contracts_and_map_copy_reads_and_chain_from_020(self):
        before = """use std.map.{Map,empty,lookup,lookup_by,entry_at}
fn cmp(a:usize,b:usize)->usize = if a<b then 0 else if a>b then 2 else 1
fn check_map(in m:Map[Bytes,usize],in nums:Map[usize,usize])->usize
  ensures out==0
= {
  let _a=lookup(m,"k")
  let _b=lookup_by(nums,1,cmp)
  let _c=entry_at(m,0)
  0
}
"""
        self.source.write_text(before)
        data = json.loads(self.tool("--from", "0.3.0", "--to", "0.4.0", "--json", "--check", shipped=True, status=1))
        symbols = [n["symbol"] for n in data["notes"]]
        self.assertIn("@contract", symbols)
        self.assertIn("std.map.lookup", symbols)
        self.assertIn("std.map.lookup_by", symbols)
        self.assertIn("std.map.entry_at", symbols)
        self.assertEqual(data["edits"], [])
        self.tool("--from", "0.3.0", "--to", "0.4.0", "--apply", shipped=True)
        self.assertEqual(self.source.read_text(), before)
        chained = json.loads(self.tool("--from", "0.2.0", "--to", "0.4.0", "--json", "--check", shipped=True, status=1))
        messages = [n["message"] for n in chained["notes"] if n["symbol"] == "@contract"]
        self.assertTrue(any("slop receipt" in m for m in messages))
        self.assertTrue(any("build/slop-verify" in m for m in messages))

    def test_shipped_050_notes_flag_contracts_and_chain_from_020(self):
        before = "fn check(n:usize)->usize\n  ensures out==n\n= n\n"
        self.source.write_text(before)
        data = json.loads(self.tool("--from", "0.4.0", "--to", "0.5.0", "--json", "--check", shipped=True, status=1))
        self.assertEqual([(n["path"], n["symbol"]) for n in data["notes"]], [("client.slop", "@contract")])
        self.assertEqual(data["edits"], [])
        self.tool("--from", "0.4.0", "--to", "0.5.0", "--apply", shipped=True)
        self.assertEqual(self.source.read_text(), before)
        chained = json.loads(self.tool("--from", "0.2.0", "--to", "0.5.0", "--json", "--check", shipped=True, status=1))
        messages = [n["message"] for n in chained["notes"] if n["symbol"] == "@contract"]
        self.assertTrue(any("slop receipt" in m for m in messages))
        self.assertTrue(any("trusting Z3 alone" in m for m in messages))
        self.assertTrue(any("slop certify --recheck" in m for m in messages))

    def test_upgrade_example_passes_the_compiler_ownership_checks(self):
        parts = (ROOT/"UPGRADE.md").read_text().split("```slop\n")[1:]
        examples = [part.partition("```")[0] for part in parts]
        self.assertGreaterEqual(len(examples), 3)
        self.assertTrue(any("find(" in ex for ex in examples))
        self.assertTrue(any("remove(" in ex for ex in examples))
        self.assertTrue(any("write_chunk(" in ex for ex in examples))
        for example in examples:
            self.source.write_text(example)
            result = subprocess.run([COMPILER, "--no-verify", "--file", self.source], cwd=self.work, env=self.env,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_git_guard_for_index_and_worktree_and_only_changed_targets(self):
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-qm", "first")
        clean = self.write("[a].slop", SOURCE)
        self.git("add", clean)
        self.git("commit", "-qm", "second")
        self.source.write_text(SOURCE + "// user edit\n")
        self.tool("--check", status=1)
        self.assertIn("--allow-dirty", self.tool("--apply", status=2))
        self.assertEqual(clean.read_text(), SOURCE)
        self.git("add", self.source)
        self.tool("--apply", status=2)
        self.tool("--apply", clean)
        self.assertEqual(clean.read_text(), SOURCE.replace("plus", "add"))
        self.tool("--apply", "--allow-dirty")
        self.assertEqual(self.source.read_text(), SOURCE.replace("plus", "add") + "// user edit\n")
        self.assertEqual(self.tool("--apply"), "")

    def test_invalid_source_cannot_leave_a_partial_upgrade(self):
        self.write("z.slop", "fn broken(")
        self.assertIn("z.slop", self.tool("--apply", status=2))
        self.assertEqual(self.source.read_text(), SOURCE)

    def test_rollback_on_failed_second_replace(self):
        other = self.write("z.slop", SOURCE)
        replace = os.replace

        def fail_second(src, dst):
            if Path(dst) == other:
                raise OSError(5, "test error")
            replace(src, dst)

        args = Namespace(start="0.2.0", to="0.3.0", rules=self.rules, paths=[str(self.source), str(other)],
                         apply=True, allow_dirty=False, json=False, check=False)
        with patch.dict(os.environ, self.env), patch("os.replace", side_effect=fail_second):
            with self.assertRaisesRegex(migrate.names.Problem, "test error"):
                migrate.run(args)
        for path in (self.source, other):
            self.assertEqual(path.read_text(), SOURCE)
        self.assertEqual(list(self.work.glob(".*")), [])

    def test_duplicate_inputs_hidden_files_and_symlinks(self):
        self.write(".hidden.slop", "invalid")
        self.write("comments.slop", "// only a comment\n")
        link = self.work / "link.slop"
        link.symlink_to(self.source)
        self.assertEqual(self.tool(".", self.source).count("--- client.slop"), 1)
        self.tool("--apply", link, status=2)
        self.assertTrue(link.is_symlink())

    def test_schema_and_version_errors(self):
        for values in ({"schema_version": True}, {"schema_version": 2}, {"schema_version": 1.0},
                       {"surprise": 1}, {"rules": {}}, {"from": "v0.2.0"}, {"from": "0.2"},
                       {"to": "0.03.0"}, {"to": "0.1.0"}, {"to": "0.4.0"}):
            with self.subTest(values):
                self.rules.write_text(json.dumps({"schema_version": 1, "from": "0.2.0", "to": "0.3.0", "rules": [], **values}))
                self.tool("--apply", status=2)
        self.rules.write_text('{"rules": [], "rules": []}')
        self.assertIn("duplicate", self.tool(status=2))
        self.rules.write_text('{"invalid"')
        self.tool(status=2)
        self.tool(end="0.3", status=2)
        self.assertEqual(self.source.read_text(), SOURCE)

    def test_invalid_rules_and_missing_hop(self):
        for rule in (None, {}, {"kind": "bad"}, {**RENAME, "from": ""}, {**RENAME, "to": 123},
                     {**RENAME, "to": "x()"}, {**RENAME, "hint": "?"}, {**RENAME, "to": "math.plus"},
                     {**RENAME, "from": "not_here", "to": "fn"},
                     {**NOTE, "symbol": "@other"}, {**NOTE, "hint": []}, {**NOTE, "message": ""},
                     {**NOTE, "typo": "bad"}, {"kind": "note"}, {**REPLACE, "args": [False]},
                     {**REPLACE, "args": [0, 0]}, {**REPLACE, "args": [-1, 1]}, {**REPLACE, "args": "0"}):
            with self.subTest(rule):
                self.spec([rule])
                self.tool(status=2)
        self.rules = self.rules.parent
        self.tool("--apply", end="0.4.0", status=2)
        self.assertEqual(self.source.read_text(), SOURCE)


if __name__ == "__main__":
    unittest.main()
