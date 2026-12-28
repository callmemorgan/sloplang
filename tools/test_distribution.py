"""Check installs and both archives from a directory outside the source tree."""

from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest

from tools import distribute as release


ROOT = release.ROOT
PROGRAM = """use std.bounds.{fits_range}
fn main()->usize ensures out==0 = if fits_range(2,3,5) then 0 else 1
"""


class Distribution(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="Slop release "))).resolve()
        self.project = self.work/"project"
        self.project.mkdir()
        (self.project/"main.slop").write_text(PROGRAM)
        # The compiler must find its own std/, even when the user has one.
        (self.project/"std").mkdir()
        (self.project/"std/bounds.slop").write_text("this must not be imported")
        self.env = dict(os.environ, PYTHON=sys.executable)
        for key in ("SLOPC", "PYTHONPATH", "SLOP_DIST", "MAKEFLAGS", "MAKEOVERRIDES", "MFLAGS"):
            self.env.pop(key, None)

    def command(self, prefix, *args, data=None):
        env = dict(self.env, PATH=str(prefix/"bin")+os.pathsep+self.env["PATH"])
        result = subprocess.run(args, cwd=self.project, env=env, capture_output=True, input=data, timeout=30)
        self.assertEqual(result.returncode, 0, (args, result.stderr[:600]))
        return result.stdout

    def exercise(self, root, *, full=False):
        moved = root.rename(self.work/("moved "+root.name))
        self.assertEqual((moved/"bin/slopc").resolve(), moved/release.LIB/"build/slopc")
        self.assertEqual(self.command(moved, "slop", "--version"), subprocess.check_output([ROOT/"slop", "--version"]))
        self.env["SLOP_CACHE_DIR"] = str(self.work/"private cache")
        doctor = json.loads(self.command(moved, "slop", "doctor", "--json"))
        self.assertEqual(Path(doctor["tools"]["slopc"]), moved/release.LIB/"build/slopc")
        self.assertEqual(Path(doctor["tools"]["slop-verify"]), moved/release.LIB/"build/slop-verify")
        for source in ROOT.glob("tools/native_kernel/*.slop"):
            self.assertEqual((moved/release.LIB/source.relative_to(ROOT)).read_bytes(), source.read_bytes())
        self.assertEqual(json.loads(self.command(moved, "slop", "cache", "status", "--json"))["entries"], 0)
        self.command(moved, "slop", "init", moved.name)
        self.assertTrue((self.project/moved.name/"main.slop").is_file())
        self.assertIn(b"--signature", self.command(moved, "slop", "completions", "bash"))
        self.assertIn(b"fn main()", self.command(moved, "slop", "focus", "main", "--file", "main.slop",
                                                  "--signature", "fn main()->usize", "--no-verify"))
        self.assertEqual(self.command(moved, "slop", "guide"), (ROOT/"design/short-guide.md").read_bytes())
        self.assertEqual((moved/release.LIB/"UPGRADE.md").read_bytes(), (ROOT/"UPGRADE.md").read_bytes())
        migration = json.loads(self.command(moved, "slop", "migrate", "--from", "0.2.0", "--to", "0.3.0",
                                            "--json", "main.slop"))
        self.assertEqual([(note["path"], note["symbol"]) for note in migration["notes"]], [("main.slop", "@contract")])
        self.assertEqual(migration["edits"], [])
        self.assertEqual((self.project/"main.slop").read_text(), PROGRAM)
        self.assertIn(b'#include "runtime.h"', self.command(moved, "slopc", "--no-verify", "--file", "main.slop"))
        self.assertIn(b"fits_range", self.command(moved, "slop", "focus", "main", "--file", "main.slop"))
        self.command(moved, "slop", "run", "--no-verify", "main.slop")
        report = json.loads(self.command(moved, "slop", "build", "main.slop", "--json", "--no-z3", "-o", "program"))
        self.assertTrue(report["certificate"]["replayed"])
        self.assertEqual(self.command(moved, "./program"), b"")
        if "executable_proof" in report:
            self.command(moved, "slop", "check", "main.slop", "--no-z3", "--recheck", "program")
            args = ("slop", "lib", str(moved/release.LIB/"std/bounds.slop"), "--export", "fits_range", "--no-z3")
            self.command(moved, *args, "-o", "bounds.lib")
            self.command(moved, *args, "--recheck", "bounds.lib")
        if full:
            for name in release.NATIVE + ("sgrep", "sfd", "sdu", "sjq", "sawk", "scsv", "sdiff", "sparallel"):
                self.assertTrue(os.access(moved/release.LIB/"build"/name, os.X_OK), name)
            self.assertIn(b"fn main", self.command(moved, "slop", "fmt", data=PROGRAM.encode()))
            self.assertEqual(self.command(moved, "slop", "grep", "fits_range", data=b"fits_range\n"), b"fits_range\n")
            self.assertIn(b"main", self.command(moved, "slop", "outline", data=b"fn main()->Unit = ()\n"))

    def test_staged_install_can_move_and_replace_only_its_files(self):
        prefix = release.destination("/opt/slop tools", str(self.work))
        self.assertEqual(prefix, self.work/"opt/slop tools")
        (prefix/"bin").mkdir(parents=True)
        keep = prefix/"bin/other-tool"
        keep.write_text("keep")
        release.install(ROOT, prefix, ["slopc", "slop-verify"])
        (prefix/"bin/slop").write_text("stale")
        release.install(ROOT, prefix, ["slopc", "slop-verify"])
        self.assertEqual(keep.read_text(), "keep")
        self.exercise(prefix)

    def test_bad_paths_and_incomplete_staging_leave_an_old_install_intact(self):
        with self.assertRaises(ValueError):
            release.destination("../elsewhere", str(self.work))
        prefix = self.work/"prefix"
        (prefix/"bin").mkdir(parents=True)
        old = prefix/"bin/slop"
        old.write_text("still installed")
        with self.assertRaises(FileNotFoundError):
            release.install(ROOT, prefix, ["missing-tool"])
        (prefix/"lib").symlink_to(self.project, target_is_directory=True)
        with self.assertRaises(ValueError):
            release.install(ROOT, prefix, ["slopc"])
        self.assertFalse((self.project/"slop").exists())
        self.assertEqual(old.read_text(), "still installed")
        self.assertFalse(list(prefix.glob(".slop-install-*")))

    def test_archives_are_reproducible_and_do_not_package_the_checkout(self):
        dest = self.work/"out"
        source, native = release.names(ROOT)
        release.distribute(ROOT, dest, ["slopc", "slop-verify"], 123)
        first = (dest/"SHA256SUMS").read_bytes()
        release.distribute(ROOT, dest, ["slopc", "slop-verify"], 123)
        self.assertEqual((dest/"SHA256SUMS").read_bytes(), first)
        for name in (source, native):
            path = dest/(name+".tar.gz")
            self.assertIn(f"{sha256(path.read_bytes()).hexdigest()}  {path.name}\n", first.decode())
            with tarfile.open(path) as archive:
                files = set()
                for member in archive:
                    parts = Path(member.name).parts
                    self.assertEqual(parts[0], name)
                    self.assertFalse({"benchmarks", ".git", ".venv", "__pycache__", ".."} & set(parts))
                    self.assertEqual((member.uid, member.gid, member.mtime), (0, 0, 123))
                    files.add("/".join(parts[1:]))
            prefix = "" if name == source else "lib/slop/"
            self.assertIn(prefix+"UPGRADE.md", files)
            self.assertIn(prefix+"releases/migrations/to-0.3.0.json", files)
            if name == source:
                self.assertFalse(any(s.startswith("build/") for s in files))
                self.assertTrue({"slop", "Makefile", "bootstrap/snapshot/slopc.c",
                                 "bootstrap/snapshot/manifest.sha256", "tools/distribute.py",
                                 "tools/test_distribution.py", "tools/native_kernel/main.slop",
                                 "bootstrap/recursion.h", "examples/tests.tsv"} <= files)
            else:
                self.assertTrue({"bin/slop", "bin/slopc", "lib/slop/THIRD_PARTY_NOTICES.md",
                                 "lib/slop/build/slopc", "lib/slop/build/slop-verify", "lib/slop/bootstrap/runtime.h",
                                 "lib/slop/tools/native_kernel/main.slop",
                                 "lib/slop/bootstrap/recursion.h"} <= files)
                self.assertFalse(any("snapshot/" in s or s.endswith(".pyc") for s in files))

    def test_unpack_and_run(self):
        # The normal tools suite needs the compiler and verifier. make check-dist
        # exercises the actual prebuilt release and rebuilds the source tar.
        full = bool(os.environ.get("SLOP_DIST"))
        if full:
            dest = Path(os.environ["SLOP_DIST"])
        else:
            dest = self.work/"release"
            release.distribute(ROOT, dest, ["slopc", "slop-verify"], 0)
        source, native = release.names(ROOT)
        for name in (source, native):
            with tarfile.open(dest/(name+".tar.gz")) as archive:
                archive.extractall(self.work, filter="data")
        self.exercise(self.work/native, full=full)
        if full:
            prefix = self.work/"fresh install"
            subprocess.run(["make", "-s", "verify-seed", "install", f"PREFIX={prefix}", "DESTDIR=", "CFLAGS=-O1", "APPFLAGS=-O0",
                            f"PYTHON={sys.executable}"], cwd=self.work/source, check=True, env=self.env, timeout=600)
            # Resolve the standalone kernel's entire import graph from the unpacked sources.
            self.command(prefix, "slopc", "--root", self.work/source,
                         "--file", self.work/source/"tools/native_kernel/main.slop")
            self.exercise(prefix, full=True)
