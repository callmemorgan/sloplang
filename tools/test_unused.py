"""Tests for tools/check_unused.py: unused `use` imports and dead private functions."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import check_unused

COMPILER = Path(shutil.which(os.environ.get("SLOPC", str(ROOT / "build/slopc")))).resolve()


class CheckUnusedTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="slop-unused-"))).resolve()
        (self.work / "std").mkdir()
        # Copy std/arithmetic.slop so tests can exercise `use std.arithmetic.{Overflow}`.
        shutil.copyfile(ROOT / "std/arithmetic.slop", self.work / "std/arithmetic.slop")

    def write(self, files):
        paths = []
        for rel, text in files.items():
            path = self.work / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            paths.append(path)
        return paths

    def check(self, files, target=None, **kwargs):
        self.write(files)
        selected = [self.work / name for name in (target if target is not None else files)]
        return check_unused.check_modules(selected, compiler=COMPILER, root=self.work, std=self.work / "std", **kwargs)

    def test_unused_imports_records_functions_and_shadowed_locals(self):
        files = {
            "lib.slop": """\
pub type Boxed = {n:usize}
pub type Extra = {k:usize}
pub fn make()->Boxed = Boxed(7)
pub fn used_call(n:usize)->usize = n+1
pub fn used_pipe(n:usize)->usize = n+2
pub fn used_cb(n:usize)->usize = n+3
pub fn dead_fn()->usize = 9
pub fn shadowed()->usize = 11
""",
            "app.slop": """\
use lib.{Boxed,Extra,make,used_call,used_pipe,used_cb,dead_fn,shadowed}
type Step = fn(usize)->usize !{}
fn apply(f:Step,n:usize)->usize = f(n)
fn main()->Unit = {
  let b = make()
  let shadowed = b.n
  let total = used_call(shadowed) |> used_pipe
  print_num(apply(used_cb,total))
}
""",
        }
        issues = self.check(files, target=["app.slop"])
        self.assertEqual(
            [(i.file, i.kind, i.name) for i in issues],
            [
                ("app.slop", "unused_import", "Boxed"),
                ("app.slop", "unused_import", "Extra"),
                ("app.slop", "unused_import", "dead_fn"),
                ("app.slop", "unused_import", "shadowed"),
            ],
        )

    def test_union_imports_are_used_when_variants_are_referenced(self):
        files = {
            "types.slop": """\
pub type Color = Red | Blue(usize)
pub type Unused = Left | Right
""",
            "app.slop": """\
use types.{Color,Unused}
fn main()->Unit = {
  let c = Blue(4)
  let n = match c { Red => 0, Blue(v) => v }
  print_num(n)
}
""",
        }
        issues = self.check(files, target=["app.slop"])
        self.assertEqual([(i.file, i.kind, i.name) for i in issues], [("app.slop", "unused_import", "Unused")])

    def test_overflow_import_required_only_with_fallible_arithmetic(self):
        with_fallible = """\
use std.arithmetic.{Overflow}
fn main()->Unit = {
  let r = 1 +? 2
  match r { Ok(n) => print_num(n), Err(_) => print_num(0) }
}
"""
        without_fallible = """\
use std.arithmetic.{Overflow}
fn main()->Unit = print_num(1 + 2)
"""
        self.assertEqual(self.check({"ok.slop": with_fallible}), [])
        issues = self.check({"bad.slop": without_fallible})
        self.assertEqual([(i.file, i.kind, i.name) for i in issues], [("bad.slop", "unused_import", "Overflow")])

    def test_dead_private_functions_recursion_chains_and_live_uses(self):
        source = """\
pub type Bounded = {x:usize} where valid(x)
fn valid(n:usize)->Bool !{} = n < 100
fn live_pipe(n:usize)->usize = n + 1
fn live_cb(n:usize)->usize = n * 2
type Op = fn(usize)->usize !{}
fn run_op(f:Op,n:usize)->usize = f(n)
fn contract_helper(n:usize)->usize !{} = n + 1
pub fn exported(n:usize)->usize !{}
  ensures out == contract_helper(n)
= n + 1

fn dead_leaf()->usize = 1
fn dead_self(n:usize)->usize = if n==0 then 0 else dead_self(n-1)
fn dead_a(n:usize)->usize = if n==0 then 0 else dead_b(n-1)
fn dead_b(n:usize)->usize = if n==0 then 0 else dead_a(n-1)
fn dead_chain_top()->usize = dead_chain_leaf()
fn dead_chain_leaf()->usize = 42

fn main()->Unit = {
  let b = Bounded(3)
  let x = b.x |> live_pipe
  print_num(run_op(live_cb,exported(x)))
}
"""
        issues = self.check({"app.slop": source})
        self.assertEqual(
            [(i.kind, i.name) for i in issues],
            [
                ("unused_function", "dead_leaf"),
                ("unused_function", "dead_self"),
                ("unused_function", "dead_a"),
                ("unused_function", "dead_b"),
                ("unused_function", "dead_chain_top"),
                ("unused_function", "dead_chain_leaf"),
            ],
        )

    def test_string_named_functions_honored_while_comments_and_sentences_are_not(self):
        source = """\
fn run_request()->usize = helper_for_host()
fn helper_for_host()->usize = 1
// "commented_out" must not keep this alive.
fn commented_out()->usize = 2
fn word_in_sentence()->usize = 3
fn main()->Unit = {
  print_bytes("run_request")
  print_bytes("cannot word_in_sentence here")
}
"""
        issues = self.check({"host.slop": source})
        self.assertEqual(
            [(i.kind, i.name) for i in issues],
            [("unused_function", "commented_out"), ("unused_function", "word_in_sentence")],
        )

    def test_standalone_contract_snippets_and_contracted_targets(self):
        snippet = """\
fn mid(lo hi:u32)->u32
  requires lo <= hi
  ensures out == (lo+hi)/2
= lo+(hi-lo)/2
"""
        mixed = """\
pub fn ok(x:u32)->u32 !{} ensures out == x = x
fn proved_target(x:u32)->u32 !{} ensures out == x = ok(x)
fn actually_dead(x:u32)->u32 = x + 1
"""
        self.assertEqual(self.check({"snippet.slop": snippet}), [])
        issues = self.check({"mixed.slop": mixed})
        self.assertEqual([(i.kind, i.name) for i in issues], [("unused_function", "actually_dead")])

    def test_concatenated_unit_maps_files_and_lines(self):
        paths = self.write({
            "a.slop": """\
fn main()->Unit = {
  print_num(used_across())
  print_bytes("hook_fn")
}
""",
            "b.slop": """\
fn used_across()->usize = 1
fn hook_fn()->usize = hook_helper()
fn hook_helper()->usize = 2
fn dead_in_b()->usize = 3
""",
        })
        issues = check_unused.check_unit(paths, compiler=COMPILER, root=self.work, std=self.work / "std")
        self.assertEqual(
            [(i.file, i.line, i.kind, i.name) for i in issues],
            [("b.slop", 4, "unused_function", "dead_in_b")],
        )

    def test_cli_isolated_stdlib_json_and_entry(self):
        paths = self.write({
            "clean.slop": "fn main()->Unit = ()\n",
            "dirty.slop": "fn custom_entry()->usize = 1\nfn main()->Unit = ()\n",
        })
        base = [sys.executable, "-I", "-S", str(ROOT / "tools/check_unused.py"),
                "--compiler", str(COMPILER), "--root", str(self.work), "--std-root", str(self.work / "std")]

        ok = subprocess.run([*base, str(paths[0])], capture_output=True, text=True, check=False)
        self.assertEqual((ok.returncode, ok.stdout, ok.stderr), (0, "", ""))

        dirty = subprocess.run([*base, "--json", str(paths[1])], capture_output=True, text=True, check=False)
        self.assertEqual(dirty.returncode, 1, dirty.stderr)
        rows = json.loads(dirty.stdout)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["file"], rows[0]["line"], rows[0]["kind"], rows[0]["name"]),
                         ("dirty.slop", 1, "unused_function", "custom_entry"))

        allowed = subprocess.run([*base, "--entry", "custom_entry", str(paths[1])], capture_output=True, text=True, check=False)
        self.assertEqual((allowed.returncode, allowed.stdout), (0, ""))

        missing = subprocess.run([*base, str(self.work / "nope.slop")], capture_output=True, text=True, check=False)
        self.assertEqual(missing.returncode, 2)

    def test_repository_has_no_unexpected_unused_code(self):
        self.assertEqual(check_unused.check_repo(compiler=COMPILER), [])
        # Compiler sources must stay completely clean with no allowlist entries.
        self.assertEqual(
            check_unused.check_unit(check_unused.compiler_sources(ROOT), compiler=COMPILER, root=ROOT, std=ROOT / "std"),
            [],
        )


if __name__ == "__main__":
    unittest.main()
