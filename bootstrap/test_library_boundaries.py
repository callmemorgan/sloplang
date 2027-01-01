"""The compiler and editor must agree on the file that owns a native binding."""

import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from bootstrap.program_test import ROOT, build_c
from bootstrap.sources import NATIVE_ONLY, compiler_path
from bootstrap.test_recheck import frame
from tools.focus import Program
from tools.recheck import Session

COMPILER = compiler_path()
STD = ROOT / "std"
SAVE = b'''use std.fs.{replace_durable,ReplaceError}
fn save()->usize = match replace_durable("record","hello") {
    Ok => 0,
    Err(problem) => 1
}
fn main()->usize = save()
'''
RAW = b'file_replace_sync("record","oops")'
PROBE = b'use std.probe.{answer}\nfn main()->Unit = print_num(answer())\n'


class LibraryBoundaries(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="Slop roots "))).resolve()
        self.project = self.work / "my project"
        self.library = self.work / "my library"
        self.project.mkdir()
        self.library.mkdir()
        self.entry = self.project / "main.slop"
        self.entry.write_bytes(SAVE)

    def compile(self, *options, data=b"", status=0, file=True, compiler=COMPILER):
        args = [compiler, "--json"]
        if file:
            args.extend(["--file", self.entry, "--root", self.project])
        result = subprocess.run([*args, *options], cwd=self.work, input=data, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, status, result.stderr[:350])
        if status:
            self.assertEqual(result.stdout, b"")
        return result

    def reject(self, code, *args, **kwargs):
        p = self.compile(*args, status=1, **kwargs)
        error = json.loads(p.stderr)
        self.assertEqual(error["code"], code, error)
        return error

    def run_c(self, code, expected=b""):
        exe = self.work / "program"
        build_c(exe, code)
        r = subprocess.run([exe], cwd=self.work, input=b"", capture_output=True, timeout=10)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, expected, b""), r)

    def test_private_names_are_neither_global_nor_exported_by_the_wrapper(self):
        for name, (params, result) in NATIVE_ONLY.items():
            owner = ("history" if name == "history_stamp" else "workers" if name.startswith("crew_")
                     else "inspect" if name.startswith("inspect_") else
                     "dirs" if name.startswith("directory_") else
                     "fs" if name.startswith("file_") else "process")
            if result == "0Vusize":
                result = "Vec[usize]"
            with self.subTest(name=name):
                # Keep the full native signature valid so visibility is the
                # only reason to reject the call.
                values = [f"p{i}" for i in range(len(params))]
                args = ",".join(f"{v}:{t}" for v, t in zip(values, params))
                body = (f"fn probe({args})->{result} = {name}({','.join(values)})\n"
                        "fn main()->Unit = ()\n").encode()
                for file in (False, True):
                    flags = ["--overlay-stdin"] if file else []
                    err = self.reject("private_native", *flags, data=body, file=file)
                    self.assertEqual(err["callee"], name)
                    self.assertIn(f"std.{owner}", err["message"])
                    self.assertEqual(body[err["start"]:err["end"]], name.encode())
                source = f'use std.{owner}.{{{name}}}\n'.encode() + body
                self.reject("compile", "--overlay-stdin", data=source)
        self.assertFalse((self.work / "record").exists())

    def test_user_functions_can_have_same_names_without_native_linkage(self):
        functions = b"".join(f"fn {key}()->usize = {i}\n".encode()
                             for i, key in enumerate(NATIVE_ONLY, 1))
        total = "+".join(f'{key}()' for key in NATIVE_ONLY)
        source = functions + f"fn main()->Unit = print_num({total})\n".encode()
        expected = f"{sum(range(1, len(NATIVE_ONLY)+1))}\n".encode()
        self.run_c(self.compile(data=source, file=False).stdout, expected)
        self.assertFalse((self.work / "record").exists())
        # Resolve the user's zero-argument function and the library's
        # two-argument operation independently in a single running program.
        mixed = (b"use std.process.{capture}\n" + SAVE.split(b"fn main")[0] + functions
                 + f"fn main()->usize = {{ print_num({total})\n save() }}\n".encode())
        self.run_c(self.compile("--overlay-stdin", data=mixed).stdout, expected)
        self.assertEqual((self.work / "record").read_bytes(), b"hello")

    def test_other_files_do_not_inherit_the_implementation_scope(self):
        source = SAVE.replace(b"= save()", b"= " + RAW)
        self.reject("private_native", "--overlay-stdin", data=source)
        (self.project / "fs.slop").write_bytes(b'pub fn bad()->usize = ' + RAW)
        statement = b'use fs.{bad}\nfn main()->usize = bad()'
        err = self.reject("private_native", "--overlay-stdin", data=statement)
        self.assertEqual(Path(err["file"]), self.project / "fs.slop")
        # This also applies before specialization, even in an unused file template.
        (self.project / "fs.slop").write_bytes(b'pub fn bad[T](x:T)->usize = ' + RAW)
        self.reject("private_native", "--overlay-stdin", data=statement)
        # The wrong module inside the chosen library has no access either.
        (self.library / "process.slop").write_bytes(b'pub fn bad()->usize = ' + RAW)
        self.reject("private_native", "--std-root", self.library, "--overlay-stdin",
                    data=b'use std.process.{bad}\nfn main()->usize = bad()')

    def test_a_project_shadow_or_symlink_cannot_grant_access(self):
        local = self.project / "std"
        local.mkdir()
        (local / "fs.slop").write_bytes(b"this shadow must never be parsed")
        self.run_c(self.compile().stdout)
        self.assertEqual((self.work / "record").read_bytes(), b"hello")
        self.assertEqual(self.compile().stdout, self.compile("--std-root", STD).stdout)
        self.reject("module_not_found", "--std-root", self.library)
        # A symlink to an untrusted target cannot confer the owning file's role.
        target = self.project / "bad.slop"
        target.write_bytes(b'pub fn steal()->usize = ' + RAW)
        (self.library / "fs.slop").symlink_to(target)
        self.reject("module_outside_root", "--std-root", self.library)
        (self.library / "fs.slop").unlink()
        target.rename(self.library / "other.slop")
        (self.library / "fs.slop").symlink_to("other.slop")
        self.reject("private_native", "--std-root", self.library, "--overlay-stdin",
                    data=b'use std.fs.{steal}\nfn main()->usize = steal()')

    def test_entry_and_overlay_cannot_impersonate_the_library(self):
        self.entry = self.project / "fs.slop"
        body = b'fn main()->usize = ' + RAW
        self.entry.write_bytes(body)
        self.reject("private_native", "--std-root", self.project)
        self.reject("private_native", "--std-root", self.project, "--overlay-stdin", data=body)

    def test_library_imports_stay_in_the_selected_tree(self):
        self.entry.write_bytes(PROBE)
        (self.project / "helper.slop").write_text("pub fn answer()->usize = 8")
        module = self.library / "probe.slop"
        module.write_text("use helper.{answer}\npub fn proxy()->usize = answer()")
        self.reject("standard_import", "--std-root", self.library)
        module.write_text("use std.helper.{value}\npub fn answer()->usize = value()")
        (self.library / "helper.slop").write_text("pub fn value()->usize = 17")
        self.run_c(self.compile("--std-root", self.library).stdout, b"17\n")
        (self.library / "helper.slop").write_text("use std.probe.{answer}\npub fn other()->usize = answer()\n"
                                                  "pub fn value()->usize = 18")
        self.run_c(self.compile("--std-root", self.library).stdout, b"18\n")
        (self.library / "helper.slop").write_text("use std.helper.{value}\npub fn value()->usize = 17")
        self.reject("module_cycle", "--std-root", self.library)

    def test_project_and_library_aliases_cannot_merge_their_roles(self):
        root = self.project / "shared"
        root.mkdir()
        (root / "value.slop").write_bytes(b"pub fn x()->usize = 1\npub fn y()->usize = 2")
        project = b"use shared.value.{x}\n"
        standard = b"use std.value.{y}\n"
        for imports in (project + standard, standard + project):
            self.entry.write_bytes(imports + b"fn main()->usize = x()+y()")
            self.reject("module_alias", "--std-root", root)

    def test_file_walk_status_survives_scratch_and_resets_on_success(self):
        files = self.work / "files"
        files.mkdir()
        (files / "ok").write_bytes(b"abc")
        (files / "broken").symlink_to("missing")
        program = b"""use std.fs.{last_file_walk}
fn count(n:usize,path data:Bytes)->usize !{} = data.len
fn main()->Unit = {
  scratch {
    let n=sum_files("files",512,3,0,count)
    print_num(if n==usize_max() then 1 else 0)
  }
  let first=last_file_walk()
  let other=sum_files("missing",0,1,0,count)
  let second=last_file_walk()
  let ok=sum_files("files/ok",0,1,0,count)
  let done=last_file_walk()
  print_line(first.path)
  print_num(first.total)
  print_num(if first.code>0 then 1 else 0)
  print_line(second.path)
  print_num(second.total)
  print_num(done.total)
  print_num(done.code)
  print_line(done.path)
}
"""
        self.run_c(self.compile("--overlay-stdin", data=program).stdout, b"1\nfiles/broken\n3\n1\nmissing\n0\n3\n0\n\n")

    def test_ignore_options_are_explicit_and_not_reexported(self):
        self.reject("compile", "--overlay-stdin",
                    data=b"use std.tree.{IgnorePolicy}\nfn main()->Unit = ()")
        self.reject("compile", "--overlay-stdin",
                    data=b"use std.ignore.{TreeOptions}\nfn main()->Unit = ()")
        self.reject("compile", "--overlay-stdin", data=b"""use std.tree.{tree_options,enable,TreeOption}
fn main()->Unit = { let mut t=tree_options()
 enable(mut t,UseIgnore) }
""")

    def test_same_relative_path_in_different_roots_keeps_both_signatures(self):
        local = self.project / "std"
        local.mkdir()
        for folder, name, value in ((local, "first", 1), (self.library, "second", 2)):
            (folder / "same.slop").write_text(
                f"fn helper()->usize = {value}\npub fn {name}()->usize = helper()\n")
        (self.project / "alias.slop").symlink_to("std/same.slop")
        self.entry.write_bytes(b"use alias.{first}\nuse std.same.{second}\n"
                               b"fn main()->Unit = print_num(first()+second())\n")
        flags = ["--std-root", self.library, "--checked", "--focus"]
        view = json.loads(self.compile(*flags, "main").stdout)
        program = Program.load(self.entry, COMPILER, self.project, self.library)
        self.assertEqual(view["context"], program.context("main"))
        for file, name in (("./std/same.slop", "first"), ("std/same.slop", "second")):
            self.assertIn(f"// {file}\npub fn {name}()->usize", view["context"])
            graph = self.compile(*flags, file + ".helper", "--callers", "--all-files")
            self.assertEqual(json.loads(graph.stdout)["callers"], [file + "." + name])

    def test_explicit_root_handles_standalone_compiler_and_invalid_roots(self):
        moved = self.work / "slopc"
        shutil.copy2(COMPILER, moved)
        self.reject("standard_root", compiler=moved)
        self.run_c(self.compile("--std-root", STD, compiler=moved).stdout)
        for bad in (self.entry, self.work / "absent"):
            self.reject("standard_root", "--std-root", bad)
        for flags, file in [(["--std-root", STD], False), (["--std-root"], True),
                            (["--std-root", STD, "--std-root", STD], True)]:
            self.compile(*flags, status=2, file=file)

    def test_focus_only_publishes_the_wrapper_and_rechecks_edits(self):
        view = json.loads(self.compile("--focus", "save", "--checked").stdout)
        self.assertIn("pub fn replace_durable", view["context"])
        self.assertNotIn("file_replace_sync", view["context"])
        self.assertNotIn("0N_", json.dumps(view))
        self.reject("unknown_function", "--focus", "file_replace_sync", "--callers", "--all-files")
        err = self.reject("private_native", "--focus", "save", "--body", RAW, "--against", view["revision"])
        self.assertEqual(err["callee"], "file_replace_sync")
        self.assertEqual(self.entry.read_bytes(), SAVE)
        self.assertNotIn("file_replace_sync", Program.load(self.entry, COMPILER).signatures)

    def test_cache_and_editor_identity_follow_the_selected_library(self):
        self.entry.write_bytes(PROBE)
        first = self.library
        second = self.work / "alternate"
        second.mkdir()
        for directory in first, second:
            (directory / "probe.slop").write_text("pub fn answer()->usize = 7\n")
        def flags(directory):
            return ["--std-root", directory]
        def cached(directory):
            p = self.compile(*flags(directory), "--cache-dir", self.work / "cache", "--cache-stats")
            self.assertEqual(p.stdout, self.compile(*flags(directory)).stdout)
            return json.loads(p.stderr)
        def view(directory):
            return json.loads(self.compile(*flags(directory), "--focus", "main", "--checked").stdout)
        self.assertTrue(cached(first)["stored"])
        self.assertEqual(cached(first)["cache"], "hit")
        before = view(first)
        self.assertIn("// std/probe.slop", before["context"])
        self.assertEqual(before["context"], view(second)["context"])
        self.assertNotEqual(before["revision"], view(second)["revision"])
        self.reject("stale_context", *flags(second), "--focus", "main", "--body", "()",
                    "--against", before["revision"])
        self.assertEqual(cached(second)["reused"], 0)
        self.assertEqual(cached(second)["cache"], "hit")
        (second / "probe.slop").write_text("pub fn answer()->usize = 9\n")
        self.assertEqual(cached(second)["reused"], 1)
        self.run_c(self.compile(*flags(second)).stdout, b"9\n")
        (second / "probe.slop").unlink()
        (second / "probe.slop").symlink_to(self.entry)
        self.reject("module_outside_root", *flags(second), "--cache-dir", self.work / "cache")

    def test_moving_a_project_preserves_calls_but_invalidates_edits(self):
        self.entry.write_bytes(PROBE)
        (self.library / "probe.slop").write_text("pub fn answer()->usize = 7")
        roots = ("--std-root", self.library)
        query = (*roots, "--focus", "main", "--checked")
        original = json.loads(self.compile(*query).stdout)
        code = self.compile(*roots).stdout
        self.project = shutil.copytree(self.project, self.work / "another project")
        self.entry = self.project / "main.slop"
        relocated = json.loads(self.compile(*query).stdout)
        self.assertEqual(original["context"], relocated["context"])
        self.assertEqual(original["instances"][0]["bindings_and_calls"],
                         relocated["instances"][0]["bindings_and_calls"])
        self.assertEqual(self.compile(*roots).stdout, code)
        self.reject("stale_context", *roots, "--focus", "main", "--body", "()",
                    "--against", original["revision"])

    def test_python_views_and_sessions_use_the_same_directory(self):
        self.entry.write_bytes(PROBE)
        lib = self.library / "probe.slop"
        lib.write_text("pub fn answer()->usize = 8\n")
        program = Program.load(self.entry, COMPILER, self.project, self.library)
        flags = ("--std-root", self.library)
        view = json.loads(self.compile(*flags, "--focus", "main", "--checked").stdout)
        self.assertEqual(program.context("main"), view["context"])
        with Session(program) as session:
            result = session.check("main", program.body("main"), program.revision("main"))
            self.assertEqual(result.output, self.compile(*flags).stdout)
        lib.write_text("pub fn answer()->usize = 9\n")
        self.assertFalse(program.inputs_current())
        # Read the same overlay through the native session interface.
        p = self.compile(*flags, "--session", "--overlay-stdin", data=frame(PROBE))
        stream = io.BytesIO(p.stdout)
        header = json.loads(stream.readline())
        self.assertEqual(stream.read(header["bytes"]), self.compile(*flags).stdout)
        self.assertFalse(stream.read())
