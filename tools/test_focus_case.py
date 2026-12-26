"""Apply native Focus case previews to fresh trees and compare clean builds."""

import json
import os
from pathlib import Path
import select
import shlex
import subprocess
import tempfile
import unittest

from bootstrap.sources import compiler_path
from tools.focus import ROOT


SLOPC = compiler_path()
ADD = ("--add-case", "Cancelled")
SHOW = (*ADD, "--arm", 'print_line("cancelled")', "--append-main", "show(Cancelled)")


class CasePreviewTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="focus union "))).resolve()
        self.entry = self.root / "main.slop"
        self.original = (ROOT / "examples/reply.slop").read_bytes()
        self.entry.write_bytes(self.original)
        self.env = dict(SLOPC=str(SLOPC), PATH="", CC="/missing", PYTHON="/missing")

    def invoke(self, *args, name="Reply", data=b"", status=0):
        run = subprocess.run([ROOT / "slop", "focus", name, "--file", self.entry, *args],
                             cwd=self.root, env=self.env, capture_output=True, input=data, timeout=15)
        self.assertEqual(run.returncode, status, (args, run.stderr[:512]))
        self.assertFalse(run.stdout if status else run.stderr)
        return run.stderr if status else run.stdout

    def query(self, *args, **kwargs):
        return json.loads(self.invoke(*args, "--json", **kwargs))

    def sources(self):
        return {p: p.read_bytes() for p in self.root.glob("*.slop")}

    def apply(self, preview):
        edited = self.sources()
        limits = {p: len(src) for p, src in edited.items()}
        for edit in reversed(preview["edits"]):
            path = Path(edit["file"])
            start, end = edit["start"], edit["end"]
            self.assertTrue(0 <= start <= end <= limits[path])
            limits[path] = start
            src = edited[path]
            edited[path] = src[:start] + edit["text"].encode() + src[end:]
        for row in preview["matches"]:
            self.assertEqual(row["missing"], [])
            site = edited[Path(row["file"])][slice(*row["file_span"])]
            self.assertTrue(site.startswith(b"match ") and site.endswith(b"}"), site)
        return edited

    def compare(self, preview, *args, name="Reply", output=None):
        before = self.sources()
        proposed = self.invoke(*args, "--emit-c", name=name)
        self.assertEqual(self.sources(), before)
        revised = self.apply(preview)
        with tempfile.TemporaryDirectory(prefix="clean case ") as directory:
            work = Path(directory)
            for p, src in revised.items():
                (work / p.name).write_bytes(src)
            entry = work / self.entry.name
            clean = subprocess.check_output([SLOPC, "--file", entry], timeout=15)
            self.assertEqual(clean, proposed)
            if output is not None:
                cc = shlex.split(os.environ.get("CC", "cc"))
                subprocess.run([*cc, "-std=c11", "-I", ROOT / "bootstrap", "-pthread",
                                "-x", "c", "-", "-lm", "-o", work / "program"],
                               input=clean, check=True, timeout=30)
                self.assertEqual(subprocess.check_output([work / "program"], timeout=5), output)
        return revised

    def test_worker_reply_is_checked_and_exercised_without_changing_any_source(self):
        revision = self.query("--matches")["revision"]
        args = *SHOW, "--against", revision
        result = self.query(*args, "--preview")
        self.assertEqual(result["revision"], revision)
        self.assertEqual((result["checked"], result["case"]), ("Reply", "Cancelled"))
        self.assertEqual(len(result["edits"]), 3)
        src = self.compare(result, *args, output=b"42\noffline\nwaiting\ncancelled\n")[self.entry]
        self.assertEqual(self.invoke(*args), src)
        self.assertEqual(self.invoke(*ADD, "--arm", "-", "--append-main", "show(Cancelled)",
                                     data=b'print_line("cancelled")\n'), src)
        self.assertEqual(self.entry.read_bytes(), self.original)
        self.assertEqual(src, self.original.replace(b"| Pending", b"| Pending | Cancelled")
                         .replace(b'"waiting")', b'"waiting"),\n  Cancelled => print_line("cancelled")')
                         .replace(b"show(Pending)", b"show(Pending)\n  show(Cancelled)"))

    def modules(self):
        model, first, second, other = [self.root / (file + ".slop")
                                      for file in ("model", "left", "right", "other")]
        model.write_bytes(b"pub type Reply = Ready | Pending // state\r\n")
        first.write_bytes(('use model.{Reply}\r\n// 🦕 Cancelled => no\r\n'
                           'pub fn show(r:Reply)->Unit=match r {\r\n'
                           '\tReady | Pending => print_line("old") // old comment\r\n}\r\n').encode())
        second.write_bytes(b"use model.{Reply}\n"
                           b"pub fn code(r:Reply)->usize=match r {\n"
                           b" Ready => match r { Ready => 1, Pending => 0 }, Pending => 2\n}\n")
        other.write_bytes(b'type Reply=Cancelled | Ready\n'
                          b'pub fn unrelated()->Unit=match Cancelled { Cancelled | Ready => () }\n')
        self.entry.write_bytes(b"use model.{Reply}\nuse left.{show}\nuse right.{code}\n"
                               b'use other.{unrelated}\nfn main()->Unit={\n'
                               b' show(Pending)\n print_num(code(Ready))\n unrelated()\n}\n')
        return model, first, second, other

    def test_project_sites_include_two_modules_and_nested_matches_but_no_lookalikes(self):
        model, first, second, other = self.modules()
        before = self.sources()
        view = self.query("--matches")
        self.assertEqual([row["site"] for row in view["matches"]], [1, 2, 3])
        args = *ADD, "--against", view["revision"], "--arm-at", "1", 'print_line("cancelled")'
        problem = self.query(*args, status=1)
        self.assertEqual((problem["code"], problem["missing"]), ("missing_case", "Cancelled"))
        self.assertEqual(problem["file"], str(second))
        self.assertEqual((problem["line"], problem["column"]), (3, 11))
        self.assertEqual([r["missing"] for r in problem["matches"]], [[], ["Cancelled"], ["Cancelled"]])
        self.assertNotIn("edits", problem)
        self.assertEqual(self.invoke(*args, "--emit-c", status=1).count(b"missing Cancelled"), 2)
        args = *args, "--arm", "7", "--arm-at", "2", "8", "--append-main", "show(Cancelled)"
        result = self.query(*args)
        self.assertEqual({Path(e["file"]) for e in result["edits"]}, {model, first, second, self.entry})
        self.assertEqual(self.sources(), before)
        revised = self.compare(result, *args, output=b"old\n1\ncancelled\n")
        self.assertEqual(revised[other], before[other])
        self.assertEqual(revised[model], before[model].replace(b" //", b" | Cancelled //"))
        self.assertEqual(revised[first], before[first].replace(
            b" // old comment", b', // old comment\r\n\tCancelled => print_line("cancelled")'))
        self.assertIn(b"Pending => 0, Cancelled => 8 }, Pending => 2,\n  Cancelled => 7", revised[second])
        self.assertNotIn(b"// other.slop", self.invoke(*args))

    def test_handlers_can_import_a_type_that_main_does_not_see(self):
        self.modules()
        self.entry.write_text("use left.{show}\nuse right.{code}\nfn main()->Unit=()")
        opts = *ADD, "--arm", "0", "--arm-at", "1", "()"
        for name in ("Reply", "model.slop.Reply"):
            rev = self.query("--matches", name=name)["revision"]
            r = self.query(*opts, "--against", rev, name=name)
            self.assertEqual(len(r["edits"]), 4)
        (self.root / "other.slop").write_text("pub type Reply=A | B\npub fn f()->Unit=()")
        self.entry.write_text("use other.{f}\n" + self.entry.read_text())
        self.assertEqual(self.query(*opts, "--against", self.query(
            "--matches", name="model.slop.Reply")["revision"], status=1)["code"], "stale_context")
        self.assertEqual(self.query(*ADD, status=1)["code"], "ambiguous_symbol")
        self.assertEqual(len(self.query("--matches", name="model.slop.Reply")["matches"]), 3)

    def test_one_edit_for_multiple_instances_and_an_unrelated_builtin_result(self):
        self.entry.write_text("""type Reply[T] = Ok(T) | Err(Bytes)
fn get[T](x:Reply[T],fallback:T)->T = match x { Ok(v) => v, Err(e) => fallback }
fn never[T](x:Reply[T])->T = match x { Ok(v) => v }
fn result(x:Result[usize,Bytes])->usize = match x { Ok(n) => n, Err(e) => 0 }
fn main()->Unit = {
 print_num(get(Ok(42),0))
 print_line(get(Ok("hi"),""))
}
""")
        view = self.query("--matches")
        self.assertEqual([row["site"] for row in view["matches"]], [1, 1])
        args = *ADD, "--arm-at", "1", "fallback", "--against", view["revision"]
        r = self.query(*args)
        self.assertEqual(len(r["edits"]), 2)
        revised = self.compare(r, *args, output=b"42\nhi\n")[self.entry]
        self.assertEqual(revised.count(b"Cancelled =>"), 1)
        self.assertEqual(self.invoke(*args), revised)
        self.assertEqual(self.query(*ADD, "--arm", "0", status=1)["code"], "type_mismatch")

    def test_site_numbers_remain_bound_to_the_original_even_with_new_matches(self):
        value = "match Pending { Ok(n) => (), Failed(e) => (), Pending | Cancelled => () }"
        r = self.query(*ADD, "--arm", value)
        new, old = r["matches"]
        self.assertNotIn("site", new)
        self.assertEqual(old["site"], 1)
        self.compare(r, *ADD, "--arm", value)
        incomplete = value.replace(" | Cancelled", "")
        error = self.query(*ADD, "--arm", incomplete, "--emit-c", status=1)
        self.assertEqual(error["code"], "missing_case")
        self.assertNotIn("site", error["matches"][0])

    def test_payload_and_call_around_an_expression_main_with_its_own_match(self):
        self.entry.write_bytes(b"type Reply = Waiting | Ready\r\n"
                               b"fn show(x:Reply)->Unit = match x { Waiting => print_num(5), Ready => () }\r\n"
                               b"fn main()->Unit=(match Waiting { Waiting | Ready => show(Waiting) }) // old\r\n"
                               b"fn later()->Unit=()\r\n")
        args = ("--add-case", "Timeout(usize)", "--bind", "ms", "--arm", "print_num(ms)",
                "--append-main", "show(Timeout(35))")
        r = self.query(*args)
        src = self.compare(r, *args, output=b"5\n35\n")[self.entry]
        self.assertEqual(src, self.invoke(*args))
        self.assertEqual(len(r["matches"]), 2)
        self.assertEqual(src.count(b"Timeout(ms) => print_num(ms)"), 2)
        self.assertIn(b"}) // old\r\n  show(Timeout(35))\r\n}\r\nfn later()->Unit=()", src)
        for call in ("show(Waiting)\nshow(Ready)", "show(Ready)\n}\nfn hidden()->Unit={"):
            issue = self.query(*args[:-1], call, status=1)
            self.assertEqual(issue["code"], "escaped_case")

    def test_payload_type_resolves_in_its_own_module_and_binding_is_local(self):
        (self.root / "model.slop").write_text("pub type Stamp = {n:usize}\npub type Reply=A | B\n")
        self.entry.write_text("use model.{Reply,Stamp}\nfn main()->Unit=show(A)\n"
                              "fn show(r:Reply)->Unit=match r { A | B => () }")
        args = ("--add-case", "Timeout(Stamp)", "--bind", "t", "--arm", "print_num(t.n)",
                "--append-main", "show(Timeout(Stamp(7)))")
        self.compare(self.query(*args), *args, output=b"7\n")
        problem = self.query(*args[:3], "r", *args[4:], status=1)
        self.assertIn("duplicate local", problem["message"])
        for opts in ((*ADD, "--bind", "x"), ("--add-case", "New(Bytes)", "--bind", "a,b"),
                     ("--add-case", "New(Bytes)", "--bind", "return")):
            self.assertEqual(self.query(*opts, status=1)["code"], "invalid_case")
        issue = self.query("--add-case", "Bad(usize) | Extra(usize)", "--bind", "x",
                           "--arm", "()", status=1)
        self.assertEqual(issue["code"], "escaped_case")
        issue = self.query("--add-case", "Bad(usize,Bytes)", "--bind", "x",
                           "--arm", "()", status=1)
        self.assertIn("a case holds one value", issue["message"])

    def test_stale_entry_dependencies_and_even_unchanged_targets_in_a_different_root(self):
        self.modules()
        before = self.sources()
        rev = self.query("--matches")["revision"]
        args = *ADD, "--against", rev, "--arm", "7", "--arm-at", "1", "()"
        self.query(*args)
        for path, src in before.items():
            with self.subTest(path=path):
                path.write_bytes(src + b"\n// comment only")
                self.assertEqual(self.query(*args, status=1)["code"], "stale_context")
                path.write_bytes(src)
        other = self.root / "copy"
        other.mkdir()
        for path, src in before.items():
            (other / path.name).write_bytes(src)
        self.entry = other / self.entry.name
        self.assertEqual(self.query(*args, status=1)["code"], "stale_context")

    def test_new_alias_target_with_identical_bytes_invalidates_the_revision(self):
        model, *_ = self.modules()
        twin = self.root / "twin.slop"
        twin.write_bytes(model.read_bytes())
        rev = self.query("--matches")["revision"]
        model.unlink()
        model.symlink_to(twin)
        r = self.query(*ADD, "--against", rev, status=1)
        self.assertEqual(r["code"], "stale_context")

    def test_an_edit_while_reading_stdin_invalidates_the_preview(self):
        _, _, _, other = self.modules()
        rev = self.query("--matches")["revision"]
        # Wait for Focus to consume at least one page of the expression.
        reader, writer = os.pipe()
        with os.fdopen(reader, "rb") as src, os.fdopen(writer, "wb", buffering=0) as dst:
            os.set_blocking(writer, False)
            with self.assertRaises(BlockingIOError):
                while True:
                    os.write(writer, b" " * 4096)
            args = [ROOT / "slop", "focus", "Reply", "--file", self.entry, *ADD,
                    "--against", rev, "--arm", "-", "--arm-at", "1", "()", "--json"]
            with subprocess.Popen(args, stdin=src, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  cwd=self.root, env=self.env) as proc:
                try:
                    self.assertTrue(select.select([], [writer], [], 15)[1])
                    other.write_bytes(other.read_bytes() + b"\n// no match on Reply here")
                    dst.write(b"1")
                    dst.close()
                    stdout, stderr = proc.communicate(timeout=15)
                finally:
                    if proc.poll() is None:
                        proc.kill()
                self.assertEqual((proc.returncode, stdout), (1, b""))
                self.assertEqual(json.loads(stderr)["code"], "stale_context")

    def test_input_must_stay_inside_one_case_one_arm_and_one_call(self):
        for name in ("Pending", "New | Another", "fn", "New(Bytes)", "New\nfn surprise()->Unit=()"):
            with self.subTest(name=name):
                issue = self.query("--add-case", name, "--arm", "()", status=1)
                self.assertIn(issue["code"], ("invalid_case", "compile"))
        for opts in (("--arm", "(), Pending => ()"),
                     ("--arm", "() } fn hidden()->Unit={ ()"),
                     ("--arm", "() } use missing.{oops} fn hidden()->Unit={ ()"),
                     ("--arm", "()", "--append-main", "show(Cancelled)\nshow(Pending)"),
                     ("--arm", "()", "--append-main", "show(Cancelled)\n}\nfn extra()->Unit={"),
                     ("--arm", "()", "--append-main", "let c=Cancelled"),
                     ("--arm", "()", "--append-main", "()")):
            with self.subTest(opts=opts):
                issue = self.query(*ADD, *opts, status=1)
                self.assertEqual(issue["code"], "escaped_case")
                self.assertNotIn("edits", issue)
        self.assertEqual(self.entry.read_bytes(), self.original)

    def test_usage_is_unambiguous_and_numbered_sites_require_the_exact_revision(self):
        rev = self.query("--matches")["revision"]
        for args in [("--add-case",), ("--arm", "1"), ("--append-main", "f()"),
                     ("--arm-at", "1", "0"), (*ADD, "--body", "1"), (*ADD, "--checked"),
                     (*ADD, "--preview", "--emit-c"), (*ADD, "--import", "x.{y}"),
                     (*ADD, "--proof-input"), (*ADD, "--overlay-stdin"), (*ADD, "--callers"),
                     (*ADD, "--arm", "--prove"), (*ADD, "--arm-at", "1", "--prove")]:
            with self.subTest(args=args):
                self.assertTrue(self.invoke(*args, status=2).startswith(b"usage:"))
        site = "--arm-at", "1", "()"
        self.assertEqual(self.query(*ADD, *site, status=1)["code"], "revision_required")
        self.assertEqual(self.query(*ADD, *site, *site, "--against", rev, status=1)["code"], "duplicate_site")
        for n in ("0", "01", "2", "bad", str(2**70)):
            with self.subTest(n=n):
                issue = self.query(*ADD, "--arm-at", n, "()", "--against", rev, status=1)
                self.assertIn(issue["code"], ("unknown_site", "invalid_range"))

    def test_builtin_result_and_library_edits_are_out_of_scope(self):
        self.assertEqual(self.query(*ADD, name="Result", status=1)["code"], "not_editable")
        self.entry.write_text("use std.option.{Option}\nfn main()->Unit = ()")
        issue = self.query(*ADD, "--std-root", ROOT / "std", name="Option", status=1)
        self.assertEqual(issue["code"], "not_editable")

    def test_earlier_omissions_and_independent_type_errors_still_fail(self):
        self.entry.write_bytes(self.original.replace(b"| Pending", b"| Pending | Busy"))
        issue = self.query(*SHOW, status=1)
        self.assertEqual(issue["missing"], "Busy")
        self.entry.write_bytes(self.original.replace(b"->Unit = match", b"->Unit !{} = match"))
        self.assertEqual(self.query(*SHOW, status=1)["code"], "missing_effect")
        self.entry.write_bytes(self.original)
        self.assertEqual(self.query(*ADD, "--arm", "print_num(false)", status=1)["code"], "argument_type")
        issue = self.query(*ADD, "--arm", "-", data=b'"\xff"', status=1)
        self.assertEqual(issue["category"], "lexical")

    def test_second_pass_rechecks_effects_and_keeps_private_operations_private(self):
        # The original program uses a library with private runtime calls.
        # A new arm changes the effects of an unmodified caller in main.
        self.entry.write_text("""use std.process.{Status}
type Reply=Ready | Pending
fn dispatch(x:Reply)->Unit = match x { Ready | Pending => () }
fn main()->Unit !{} = dispatch(Ready)
""")
        args = *ADD, "--std-root", ROOT / "std", "--arm"
        self.query(*args, "()")
        error = self.query(*args, 'print_line("cancelled")', status=1)
        self.assertEqual((error["code"], error["expected"]), ("missing_effect", "io"))
        error = self.query(*args, "proc_capture()", status=1)
        self.assertEqual(error["code"], "private_native")
        self.assertEqual(error["callee"], "proc_capture")

    def test_blocked_write_in_a_proposed_arm_uses_all_three_candidate_spans(self):
        model = self.root / "model.slop"
        model.write_bytes(b"pub type Reply=Idle | Busy\n")
        handler = self.root / "handler.slop"
        handler.write_bytes(b"""use model.{Reply}
type Pair={left:Vec[usize],right:Vec[usize]}
pub fn handle(reply:Reply)->Unit = {
  let mut p=Pair(Vec[usize](),Vec[usize]())
  {
    let items=p.left.view()
    match reply { Idle | Busy => print_num(items.len) }
    print_num(items.len+1)
  }
}
""")
        self.entry.write_bytes(b"use model.{Reply}\nuse handler.{handle}\nfn main()->Unit=handle(Idle)")
        before = self.sources()
        key = self.query("--matches")["revision"]
        args = *ADD, "--against", key, "--append-main", "handle(Cancelled)", "--arm"
        error = self.query(*args, "p.left.push(7)", status=1)
        self.assertEqual((error["code"], error["view"], error["owner"]), ("live_view", "items", "p.left"))
        self.assertNotIn("edits", error)
        proposed = before[handler].replace(b"items.len) }", b"items.len), Cancelled => p.left.push(7) }")
        for item, text in zip((error, *error["related"]), (b"p.left.push(7)", b"let items=p.left.view()", b"items.len"),
                              strict=True):
            self.assertEqual(item["file"], str(handler))
            self.assertEqual(proposed[slice(*item["file_span"])], text)
        self.assertEqual([item["line"] for item in (error, *error["related"])], [7, 6, 8])
        self.assertEqual(self.sources(), before)
        ok = *args, "p.right.push(7)"
        self.compare(self.query(*ok), *ok, output=b"0\n1\n1\n")
        # The blocked write fits once nothing after the match reads the view.
        # The arm that reads it never runs together with the new one.
        handler.write_bytes(before[handler].replace(b"    print_num(items.len+1)\n", b""))
        key = self.query("--matches")["revision"]
        ok = *ADD, "--against", key, "--append-main", "handle(Cancelled)", "--arm", "p.left.push(7)"
        self.compare(self.query(*ok), *ok, output=b"0\n")

    def test_unused_union_and_an_integer_entry_do_not_require_an_exercise(self):
        self.entry.write_text("type Reply=A | B\nfn main()->usize=0")
        result = self.query(*ADD)
        self.assertEqual(result["matches"], [])
        self.assertEqual(len(result["edits"]), 1)
        self.compare(result, *ADD)
        issue = self.query(*ADD, "--append-main", "print_num(1)", status=1)
        self.assertEqual(issue["code"], "invalid_main")


if __name__ == "__main__":
    unittest.main()
