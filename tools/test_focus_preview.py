"""Source changes staged by native Focus, with no Python or cc on its PATH."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SLOPC = Path(os.environ.get("SLOPC", ROOT / "build/slopc")).resolve()


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="focus edits "))).resolve()
        self.entry = self.root / "main.slop"
        self.helper = self.root / "answers.slop"
        self.original = '// 🦕\r\nfn answer()->usize = 0\r\nfn main()->Unit = print_num(answer())\r\n'.encode()
        self.entry.write_bytes(self.original)
        self.helper.write_bytes(b'pub fn get()->usize = 42\nfn hidden()->usize = 1\n')
        self.add = ("--import", "answers.{get}")
        self.prefix = b"use answers.{get}\n"
        self.edit = ("--body", "get()")
        self.env = {"SLOPC": str(SLOPC), "PATH": "/missing", "PYTHON": "/missing"}

    def invoke(self, *args, data=b"", status=0, name="answer"):
        result = subprocess.run([ROOT / "slop", "focus", name, "--file", self.entry, *args],
                                input=data, cwd=self.root, env=self.env, capture_output=True,
                                check=False, timeout=15)
        self.assertEqual(result.returncode, status, result.stderr[:512])
        self.assertEqual(result.stdout if status else result.stderr, b"")
        return result.stderr if status else result.stdout

    def query(self, *args, **kwargs):
        return json.loads(self.invoke(*args, "--json", **kwargs))

    def test_import_and_body_are_an_exact_patch_against_the_original_file(self):
        plain = self.query()
        view = self.query(*self.add)
        self.assertIn("pub fn get()->usize", view["context"])
        self.assertNotIn("hidden", view["context"])
        self.assertIn("use answers.{get}", view["context"])
        self.assertEqual(plain["body"], view["body"])
        self.assertEqual(plain["declaration"], view["declaration"])
        self.assertNotEqual(view["revision"], plain["revision"])
        self.assertEqual(self.original[slice(*view["body"])], b"0")
        flags = *self.add, "--against", view["revision"], "--range", "0", "1", "get()"
        edit = self.query(*flags)
        self.assertEqual(edit["file"], str(self.entry))
        self.assertTrue(edit["body_checked"])
        self.assertEqual(edit["instances"][0]["effects"], [])
        self.assertEqual(edit["revision"], view["revision"])
        self.assertEqual(edit["edits"][0], {"start": 0, "end": 0, "text": self.prefix.decode()})
        expected = self.prefix + self.original.replace(b"0", b"get()")
        applied = self.original
        for item in reversed(edit["edits"]):
            applied = applied[:item["start"]] + item["text"].encode() + applied[item["end"]:]
        self.assertEqual(applied, expected)
        self.assertEqual(self.invoke(*flags, "--preview"), expected)
        self.assertEqual(self.invoke(*self.add, "--patch", "--preview", data=b'["0","get()"]'), expected)
        self.assertEqual(self.invoke(*self.add, "--body", "-", "--preview", data=b"get()"), expected)
        clean = subprocess.check_output([SLOPC, "--file", self.entry, "--overlay-stdin"], input=expected)
        self.assertEqual(self.invoke(*flags, "--emit-c"), clean)
        self.assertEqual(self.entry.read_bytes(), self.original)

    def test_dependency_and_overlay_are_both_pinned(self):
        key = self.query(*self.add)["revision"]
        request = "--against", key, *self.edit
        self.helper.write_bytes(self.helper.read_bytes().replace(b"42", b"43"))
        self.assertEqual(self.query(*self.add, *request, status=1)["code"], "stale_context")
        self.helper.write_bytes(self.helper.read_bytes().replace(b"43", b"42"))
        self.entry.write_bytes(self.prefix + self.original)
        self.assertEqual(self.query(*request, status=1)["code"], "stale_context")

    def test_entry_patch_never_names_a_dependency_or_builtin_as_its_target(self):
        for name in ("get", "print_num"):
            with self.subTest(name=name):
                problem = self.query(*self.add, name=name, status=1)
                self.assertEqual(problem["code"], "not_editable")
                self.assertNotIn("edits", problem)
        self.assertEqual(self.entry.read_bytes(), self.original)

    def test_standard_library_selection_is_part_of_the_edit(self):
        folder = self.root / "std"
        folder.mkdir()
        (folder / "answers.slop").write_text("this file must not be loaded")
        choices = [self.root / name for name in ("one", "two")]
        for directory in choices:
            directory.mkdir()
            (directory / self.helper.name).write_bytes(self.helper.read_bytes())
        opts = "--import", "std.answers.{get}", "--std-root"
        view = self.query(*opts, choices[0])
        self.assertTrue(self.query(*opts, choices[0], *self.edit)["body_checked"])
        self.assertEqual(self.query(*opts, choices[1], *self.edit, "--against", view["revision"],
                                    status=1)["code"], "stale_context")

    def test_invalid_import_cannot_grant_a_second_edit(self):
        for proposal in ("answers.{get} fn extra()->Unit = ()", "answers.{get}\nuse missing.{foo}",
                         "answers.{get} //", "answers.{get}\r", "answers.{get", "../answers.{get}"):
            with self.subTest(proposal=proposal):
                problem = self.query("--import", proposal, *self.edit, status=1)
                self.assertIn(problem["code"], ("invalid_import", "syntax", "lexical"))
        for name in ("hidden", "missing"):
            self.query("--import", f"answers.{{{name}}}", status=1)
        self.helper.write_bytes(b"pub fn answer()->usize = 1")
        self.query("--import", "answers.{answer}", status=1)
        self.helper.write_bytes(b"use main.{answer}\npub fn get()->usize = 1")
        self.assertEqual(self.query(*self.add, status=1)["code"], "module_cycle")
        self.assertEqual(self.entry.read_bytes(), self.original)

    def test_body_still_cannot_change_other_declarations(self):
        for text in ("get() fn extra()->Unit = ()", "get() use missing.{evil}"):
            info = self.query(*self.add, "--body", text, status=1)
            self.assertEqual(info["code"], "declarations_changed")
        problem = self.query(*self.add, "--body", "false", status=1)
        self.assertEqual(problem["body"], [0, 5])
        self.assertEqual(self.entry.read_bytes(), self.original)

    def test_preview_reports_effects_and_is_optional(self):
        text = '{ print_num(42)\n 42 }'
        flags = "--replace", "0", "42"
        self.assertNotIn("edits", self.query(*flags))
        self.assertEqual(self.invoke(*flags, "--preview"), self.original.replace(b"0", b"42"))
        self.entry.write_bytes(self.original.replace(b"usize = 0", b'Unit = ()').replace(
            b"print_num(answer())", b"answer()"))
        change = self.query("--body", "print_num(42)", "--preview")
        self.assertEqual(change["instances"][0]["effects"], ["io"])
        self.assertEqual(change["edits"][0]["text"], "print_num(42)")
        self.assertEqual(self.query("--body", text, "--preview", status=1)["category"], "compile")

    def test_literal_prove_is_not_a_request_to_run_the_lab(self):
        self.entry.write_bytes(b'fn answer()->Bytes = "--prove"\nfn main()->Unit = ()')
        self.assertEqual(self.invoke("--replace", "--prove", "ok", "--preview"),
                         self.entry.read_bytes().replace(b"--prove", b"ok"))
        self.invoke("--body", "--prove", status=1)

    def test_incompatible_modes_do_not_emit_source_or_c(self):
        for flags in [("--preview",), ("--preview", "--emit-c", *self.edit),
                      ("--import", "x.{y}", "--overlay-stdin"), (*self.add, "--matches"),
                      (*self.add, "--callers"), (*self.add, *self.add),
                      ("--proof-input", "--emit-c", "--json", *self.edit),
                      ("--proof-input", "--index", "--json"), ("--proof-input",)]:
            with self.subTest(flags=flags):
                self.invoke(*flags, status=2)


if __name__ == "__main__":
    unittest.main()
