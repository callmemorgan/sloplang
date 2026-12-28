"""Native package locks cover the complete tree, independently of the checkout."""

from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from bootstrap.program_test import ROOT, build_c
from bootstrap.sources import compiler_path


COMPILER = compiler_path()


def digest(directory):
    """Independent encoding, sorting each path component by its filesystem bytes."""
    if directory.is_symlink():
        raise ValueError(directory)
    result = sha256()
    paths = sorted(directory.rglob("*.slop"), key=lambda p: tuple(map(os.fsencode, p.relative_to(directory).parts)))
    for path in paths:
        if path.is_symlink():
            raise ValueError(path)
        if path.is_file():
            for value in (os.fsencode(path.relative_to(directory)), path.read_bytes()):
                result.update(b"%d:" % len(value) + value)
    return result.hexdigest()


class Packages(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="Slop packages "))).resolve()
        self.root = self.work / "a/proj"
        self.pkg = self.work / "a/pkg"
        self.root.mkdir(parents=True)
        self.pkg.mkdir()
        self.entry = self.root / "main.slop"
        self.entry.write_text("use math.calc.{answer}\nfn main()->Unit = print_num(answer())\n")
        self.calc = self.pkg / "calc.slop"
        self.calc.write_text("use local.{number}\npub fn answer()->usize = number()\n")
        (self.pkg / "local.slop").write_text("pub fn number()->usize = 42\n")
        (self.root / "local.slop").write_text("pub fn number()->usize = 99\n")
        self.lock = self.root / "slop.packages"
        self.row = f"math ../pkg {digest(self.pkg)}\n"
        self.lock.write_text(self.row)
        self.flags = ["--file", self.entry, "--json"]

    def invoke(self, *args, status=0, tool=COMPILER):
        result = subprocess.run([tool, *args], env=dict(os.environ, SLOPC=str(COMPILER)),
                                cwd=self.work, input=b"", capture_output=True, timeout=15)
        self.assertEqual(result.returncode, status, (args, result.stderr[:500]))
        if status:
            self.assertEqual(result.stdout, b"")
            return result.stderr
        self.assertEqual(result.stderr, b"")
        return result.stdout

    def error(self, code, *args):
        error = json.loads(self.invoke(*self.flags, *args, status=1))
        self.assertEqual(error["code"], code, error)
        return error["message"]

    def test_c_and_focus_survive_a_move_and_imports_stay_in_their_package(self):
        other = self.work / "b/deeper/checkout"
        shutil.copytree(self.work / "a", other)
        moved = other / "proj/main.slop"
        code = self.invoke(*self.flags)
        self.assertEqual(self.invoke("--file", moved, "--root", moved.parent), code)
        self.assertNotIn(os.fsencode(self.work), code)
        exe = self.work / "answer"
        build_c(exe, code, "-O0")
        self.assertEqual(subprocess.check_output([exe], timeout=5), b"42\n")
        revisions = []
        for entry in (self.entry, moved):
            view = json.loads(self.invoke("focus", "main", "--file", entry, "--checked", "--json", tool=ROOT / "slop"))
            self.assertEqual(view["file"], str(entry))
            revisions.append(view["revision"])
        self.assertEqual(*revisions)
        self.assertEqual(self.invoke("--file", moved, "--focus", "main", "--against", revisions[0],
                                     "--body", "print_num(answer())", "--emit-c"), code)

    def test_standalone_digest_framing_sort_hidden_files_and_padding(self):
        folder = self.work / "tree"
        folder.mkdir()
        for size in (None, 0, 42, 43, 44, 45, 50, 51, 52, 53, 54, 110, 5000):
            if size is not None:
                (folder / "a.slop").write_bytes(b"x" * size)
            self.assertEqual(self.invoke("--package-digest", folder), (digest(folder)+"\n").encode())
        for file in ("a/z.slop", "a-b.slop", ".x/hidden.slop", "b/é.slop", "a.slop.txt", "README"):
            path = folder / file
            path.parent.mkdir(exist_ok=True)
            path.write_text(file)
        self.assertEqual(self.invoke("--package-digest", folder), (digest(folder)+"\n").encode())
        (folder / "a/z.slop").rename(folder / "a/y.slop")
        self.assertEqual(self.invoke("--package-digest", folder), (digest(folder)+"\n").encode())
        self.invoke("--package-digest", folder, "--file", self.entry, status=2)

    def test_explicit_root_vendored_package_and_trusted_std(self):
        vendor = self.root / "vendor/tools"
        vendor.mkdir(parents=True)
        std = self.work / "trusted"
        std.mkdir()
        (std / "base.slop").write_text("pub fn value()->usize = 1\n")
        (vendor / "ops.slop").write_text("use std.base.{value}\npub fn plus()->usize=value()\n")
        self.calc.write_text("use tools.ops.{plus}\npub fn answer()->usize=plus()\n")
        self.lock.write_text(f"# pinned\r\n tools\tvendor/tools  {digest(vendor)}  \r\nmath ../pkg {digest(self.pkg)}")
        entry = self.root / "bin/start.slop"
        entry.parent.mkdir()
        self.entry.rename(entry)
        self.flags = ["--file", entry, "--root", self.root, "--std-root", std, "--json"]
        self.invoke(*self.flags)
        before = json.loads(self.invoke(*self.flags, "--focus", "main"))["revision"]
        self.lock.write_text("\n".join(reversed(self.lock.read_text().splitlines())))
        after = json.loads(self.invoke(*self.flags, "--focus", "main"))["revision"]
        self.assertEqual(before, after)
        (std / "base.slop").write_text("use math.local.{number}\npub fn value()->usize=number()\n")
        self.error("standard_import")
        entry.write_text("use vendor.tools.ops.{plus}\nfn main()->Unit = print_num(plus())\n")
        self.error("package_alias")
        self.flags[-2] = vendor
        self.error("package_conflict")

    def test_no_fallback_to_project_or_private_std_operations(self):
        (self.pkg / "local.slop").unlink()
        self.lock.write_text(f"math ../pkg {digest(self.pkg)}")
        self.error("module_not_found")
        self.calc.write_text('pub fn answer()->usize = { let f=inspect_regular("x",words(2))\n 1 }\n')
        self.lock.write_text(f"math ../pkg {digest(self.pkg)}")
        self.error("private_native")

    def test_tampering_rejected_even_on_a_cache_hit_or_outside_the_import_graph(self):
        cache = ["--cache-dir", self.work / "cache"]
        self.assertEqual(self.invoke(*self.flags, *cache), self.invoke(*self.flags, *cache))
        original = digest(self.pkg)
        for path in (self.calc, self.pkg / "unused.slop"):
            before = path.read_bytes() if path.exists() else None
            path.write_bytes((before or b"") + b" ")
            for args in (cache, ["--focus", "main"], ["--symbols"]):
                message = self.error("package_digest", *args)
                for part in ("math", "expected", original, "actual", digest(self.pkg)):
                    self.assertIn(part, message)
            if before is None:
                path.unlink()
            else:
                path.write_bytes(before)
        self.lock.unlink()
        self.error("module_not_found", *cache)

    def test_relocking_unused_source_invalidates_focus_revision(self):
        def revision():
            return json.loads(self.invoke(*self.flags, "--focus", "main"))["revision"]

        before = revision()
        (self.pkg / "unused.slop").write_text("// new file\n")
        self.lock.write_text(f"math ../pkg {digest(self.pkg)}\n")
        self.assertNotEqual(before, revision())
        self.error("stale_context", "--focus", "main", "--against", before, "--body", "()")

    def test_bad_manifest_names_paths_and_locks(self):
        for name in ("std", "not.ok", "fn", "0bad", "bad-name"):
            self.lock.write_text(self.row.replace("math", name))
            self.error("package_name")
        self.lock.write_text(self.row * 2)
        self.error("package_name")
        for path in ("/absolute/pkg", "../..", "../../pkg", "x/../../pkg", "../pkg/../pkg", "../pkg/", "d//pkg", "."):
            with self.subTest(path=path):
                self.lock.write_text(self.row.replace("../pkg", path))
                self.error("package_path")
        for data in (b"math ../pkg\n", b"math ../pkg ABC", self.row.encode() + b"\0", b"#\xff",
                     self.row.strip().encode() + b" extra", b"math ../pkg " + b"Z" * 64):
            self.lock.write_bytes(data)
            self.error("package_manifest")
        self.lock.write_text(self.row + self.row.replace("math", "alias"))
        self.error("package_conflict")
        self.lock.write_text(self.row)
        (self.root / "math").mkdir()
        self.error("package_conflict")

    def test_digest_and_locked_build_reject_a_symlinked_unused_source(self):
        source = self.pkg / "nested/unused.slop"
        source.parent.mkdir()
        source.write_text("// locked but never imported\n")
        self.lock.write_text(f"math ../pkg {digest(self.pkg)}\n")
        target = source.rename(self.work / "original")
        source.symlink_to(target)
        with self.assertRaises(ValueError):
            digest(self.pkg)
        self.assertIn(b"unused.slop", self.invoke("--package-digest", self.pkg, status=1))
        self.assertIn("unused.slop", self.error("package_source"))

    def test_links_and_non_regular_sources_are_never_followed(self):
        original = self.lock.rename(self.work / "manifest")
        self.lock.symlink_to(original)
        self.error("package_manifest")
        self.lock.unlink()
        original.rename(self.lock)
        real = self.pkg.rename(self.work / "elsewhere")
        self.pkg.symlink_to(real)
        self.error("package_root")
        self.invoke("--package-digest", self.pkg, status=1)
        self.pkg.unlink()
        real.rename(self.pkg)
        (self.root / "alias").symlink_to(self.pkg.parent)
        self.lock.write_text(self.row.replace("../pkg", "alias/pkg"))
        self.error("package_root")
        self.lock.write_text(self.row)
        saved = self.calc.rename(self.work / "saved")
        self.calc.symlink_to(saved)
        self.error("package_source")
        self.calc.unlink()
        os.mkfifo(self.calc)
        self.error("package_source")
        self.calc.unlink()
        self.calc.write_bytes(b"//\0")
        self.error("package_source")
