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
    manifest = directory / "slop.packages"
    rows = [line.split() for line in manifest.read_bytes().splitlines()] if manifest.exists() else []
    if rows := sorted((row[0], row[2]) for row in rows if row and not row[0].startswith(b"#")):
        for value in (b"slop.packages", *(value for row in rows for value in row)):
            result.update(b"%d:" % len(value) + value)
    return result.hexdigest()


class PackageTest(unittest.TestCase):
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


class Packages(PackageTest):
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


class Transitive(PackageTest):
    """The project declares math. Only the manifest of math declares util."""

    def setUp(self):
        super().setUp()
        self.util = self.package("util", "bits", "pub fn number()->usize = 42\n")
        self.calc.write_text("use util.bits.{number}\npub fn answer()->usize = number()\n")
        self.nested = self.pkg / "slop.packages"
        self.relock()

    def package(self, name, module, source, *uses):
        folder = self.work / "a" / name
        folder.mkdir(exist_ok=True)
        (folder / f"{module}.slop").write_text(source)
        if uses:
            (folder / "slop.packages").write_text("".join(map(self.line, uses)))
        return folder

    def line(self, folder, name=None):
        return f"{name or folder.name} ../{folder.name} {digest(folder)}\n"

    def relock(self, extra=""):
        self.nested.write_text(self.line(self.util))
        self.lock.write_text(self.line(self.pkg, "math") + extra)

    def test_nested_imports_build_and_survive_a_move(self):
        code = self.invoke(*self.flags)
        exe = self.work / "answer"
        build_c(exe, code, "-O0")
        self.assertEqual(subprocess.check_output([exe], timeout=5), b"42\n")
        revision = json.loads(self.invoke(*self.flags, "--focus", "main"))["revision"]
        # Other places, comments and line ends keep every digest.
        libs = self.root / "vendor"
        libs.mkdir()
        self.pkg.rename(libs / "first")
        self.util.rename(libs / "second")
        nested = libs / "first/slop.packages"
        nested.write_text(f"# moved\r\n\r\n\tutil  ../second\t{digest(libs / 'second')}  ")
        self.assertEqual(self.invoke("--package-digest", libs / "first").decode().strip(), digest(libs / "first"))
        self.lock.write_text(f"math vendor/first {digest(libs / 'first')}\n")
        self.assertEqual(self.invoke(*self.flags), code)
        self.assertEqual(json.loads(self.invoke(*self.flags, "--focus", "main"))["revision"], revision)

    def test_digest_adds_the_rows_of_a_manifest_in_the_order_of_their_names(self):
        self.nested.write_text("# no rows\n\n")
        plain = self.invoke("--package-digest", self.pkg)
        self.nested.unlink()
        self.assertEqual(self.invoke("--package-digest", self.pkg), plain)
        rows = [f"{name} ../{name} {number * 64}\n" for name, number in (("b", "1"), ("a", "2"), ("a_b", "3"), ("B", "4"))]
        found = set()
        for text in ("".join(rows), "".join(reversed(rows)), "# note\n" + "".join(rows).replace("../", "other/")):
            self.nested.write_text(text)
            self.assertEqual(self.invoke("--package-digest", self.pkg).decode().strip(), digest(self.pkg))
            found.add(digest(self.pkg))
        self.nested.write_text("".join(rows[1:]))
        found.add(digest(self.pkg))
        self.assertEqual(len(found), 2)
        self.nested.write_text("fn ../fn " + "0" * 64)
        error = self.invoke("--package-digest", self.pkg, status=1)
        self.assertIn(os.fsencode(self.nested), error)

    def test_a_dependency_cannot_change_behind_the_lock_of_the_project(self):
        before = self.lock.read_text()
        (self.util / "bits.slop").write_text("pub fn number()->usize = 43\n")
        error = json.loads(self.invoke(*self.flags, status=1))
        self.assertEqual((error["code"], error["file"]), ("package_digest", str(self.nested)))
        # The author of math accepts the new version. The project hasn't.
        self.nested.write_text(self.line(self.util))
        error = json.loads(self.invoke(*self.flags, status=1))
        self.assertEqual((error["code"], error["file"]), ("package_digest", str(self.lock)))
        self.relock()
        self.assertNotEqual(self.lock.read_text(), before)
        self.invoke(*self.flags)

    def test_a_cache_or_focus_never_hides_a_change_below(self):
        cache = ["--cache-dir", self.work / "cache"]
        self.assertEqual(self.invoke(*self.flags, *cache), self.invoke(*self.flags, *cache))
        revision = json.loads(self.invoke(*self.flags, "--focus", "main"))["revision"]
        (self.util / "unused.slop").write_text("// new\n")
        for args in (cache, ["--focus", "main"], ["--focus", "main", "--against", revision, "--body", "()"], ["--symbols"]):
            self.error("package_digest", *args)
        self.relock()
        self.invoke(*self.flags, *cache)
        self.assertNotEqual(json.loads(self.invoke(*self.flags, "--focus", "main"))["revision"], revision)

    def test_only_declared_names_can_be_imported(self):
        self.entry.write_text("use util.bits.{number}\nfn main()->Unit = print_num(number())\n")
        error = json.loads(self.invoke(*self.flags, status=1))
        self.assertEqual((error["code"], error["file"], error["line"], error["column"]),
                         ("package_undeclared", str(self.entry), 1, 5))
        self.assertIn(str(self.lock), error["message"])
        # The same package can be declared twice.
        for text in (self.line(self.util) + self.lock.read_text(), self.lock.read_text() + self.line(self.util)):
            self.lock.write_text(text)
            self.invoke(*self.flags)
        # A manifest limits a package to its own rows, whatever the project declares.
        other = self.package("other", "one", "pub fn one()->usize = 1\n")
        self.calc.write_text("use other.one.{one}\nuse util.bits.{number}\npub fn answer()->usize = number()+one()\n")
        self.relock(self.line(other))
        self.entry.write_text("use math.calc.{answer}\nfn main()->Unit = print_num(answer())\n")
        error = json.loads(self.invoke(*self.flags, status=1))
        self.assertEqual((error["code"], error["file"]), ("package_undeclared", str(self.calc)))
        self.assertIn(str(self.nested), error["message"])
        # Without one it sees the packages of the project, but not those of another package.
        (self.util / "bits.slop").write_text("use other.one.{one}\npub fn number()->usize = one()\n")
        self.calc.write_text("use util.bits.{number}\npub fn answer()->usize = number()\n")
        self.relock(self.line(other))
        self.invoke(*self.flags)
        self.nested.write_text(self.line(self.util) + self.line(other))
        self.lock.write_text(self.line(self.pkg, "math"))
        self.assertIn(str(self.lock), self.error("package_undeclared"))

    def test_a_local_directory_never_stands_in_for_a_package(self):
        (self.root / "util").mkdir()
        self.assertIn("project directory", self.error("package_conflict"))
        (self.root / "util").rmdir()
        (self.pkg / "util").mkdir()
        self.assertIn("directory in math", self.error("package_conflict"))
        # math doesn't declare other, so this is no module of its own either.
        (self.pkg / "util").rename(self.pkg / "other")
        (self.pkg / "other/one.slop").write_text("pub fn one()->usize = 2\n")
        other = self.package("other", "one", "pub fn one()->usize = 1\n")
        self.calc.write_text("use other.one.{one}\npub fn answer()->usize = one()\n")
        self.relock(self.line(other))
        self.error("package_undeclared")

    def test_a_shared_package_is_one_package(self):
        left = self.package("left", "one", "use util.bits.{number}\npub fn one()->usize = number()\n", self.util)
        self.entry.write_text("use math.calc.{answer}\nuse left.one.{one}\nfn main()->Unit = print_num(answer()+one())\n")
        self.relock(self.line(left))
        code = self.invoke(*self.flags)
        exe = self.work / "answer"
        build_c(exe, code, "-O0")
        self.assertEqual(subprocess.check_output([exe], timeout=5), b"84\n")
        revision = json.loads(self.invoke(*self.flags, "--focus", "main"))["revision"]
        self.lock.write_text("".join(reversed(self.lock.read_text().splitlines(True))))
        self.assertEqual(json.loads(self.invoke(*self.flags, "--focus", "main"))["revision"], revision)
        # Another version, and the same one in another place.
        fresh = self.package("deeper", "bits", "pub fn number()->usize = 43\n")
        for source in (fresh / "bits.slop").read_text(), (self.util / "bits.slop").read_text():
            (fresh / "bits.slop").write_text(source)
            (left / "slop.packages").write_text(self.line(fresh, "util"))
            self.relock(self.line(left))
            message = self.error("package_conflict")
            self.assertIn(str(self.nested), message)
            self.assertTrue(digest(self.util) in message if "43" in source else str(fresh) in message, message)

    def test_packages_that_depend_on_each_other_are_refused(self):
        # A digest cannot contain itself. Every other lock here is right.
        (self.util / "slop.packages").write_text(f"math ../pkg {'0' * 64}\n")
        self.relock()
        self.assertIn("math -> util -> math", self.error("package_cycle"))
        (self.util / "slop.packages").write_text(f"util ../util {'0' * 64}\n")
        self.relock()
        self.assertIn("util -> util", self.error("package_cycle"))

    def test_nested_paths_and_manifests_follow_the_same_rules(self):
        for path, code in (("/absolute", "package_path"), ("../../util", "package_path"), ("x/../util", "package_path"),
                           ("../proj", "package_conflict"), ("../pkg", "package_conflict"), ("../missing", "package_root")):
            with self.subTest(path=path):
                self.nested.write_text(self.line(self.util).replace("../util", path))
                self.lock.write_text(self.line(self.pkg, "math"))
                self.error(code)
        # A package can't hold another one.
        inner = self.pkg / "vendor"
        inner.mkdir()
        (inner / "bits.slop").write_text("pub fn number()->usize = 42\n")
        self.nested.write_text(f"util vendor {digest(inner)}\n")
        self.lock.write_text(self.line(self.pkg, "math"))
        self.assertIn("overlaps math", self.error("package_conflict"))
        shutil.rmtree(inner)
        for data, code in ((b"\0", "package_manifest"), (b"#\xff", "package_manifest"), (b"std ../util " + b"0" * 64, "package_name"),
                           (self.line(self.util).encode() * 2, "package_name"), (b"util ../util", "package_manifest")):
            with self.subTest(data=data):
                self.nested.write_bytes(data)
                error = json.loads(self.invoke(*self.flags, status=1))
                self.assertEqual((error["code"], error["file"]), (code, str(self.nested)))
        self.relock()
        saved = self.nested.rename(self.work / "saved")
        self.nested.symlink_to(saved)
        self.error("package_manifest")
        self.invoke("--package-digest", self.pkg, status=1)
        self.nested.unlink()
        self.nested.mkdir()
        self.error("package_manifest")
