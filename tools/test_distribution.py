"""Check installs and release archives from a directory outside the source tree."""

from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from tools import distribute as release


ROOT = release.ROOT
PROGRAM = """use std.bounds.{fits_range}
fn main()->usize ensures out==0 = if fits_range(2,3,5) then 0 else 1
"""


def windows_program(*libraries, machine=0x8664, debug=16):
    """Build the headers and import table of a Windows program."""
    table, names = b"", b""
    for name in libraries:
        table += struct.pack("<IIIII", 0, 0, 0, 0x1200+len(names), 0)
        names += name.encode()+b"\0"
    directories = [(0, 0)]*16
    directories[1], directories[6] = (0x1000, len(table)+20), (0x1300, 28)
    optional = struct.pack("<H", 0x20b)+bytes(110)+b"".join(struct.pack("<II", *row) for row in directories)
    header = b"PE\0\0"+struct.pack("<HHIIIHH", machine, 1, 0, 0, 0, len(optional), 2)+optional
    header += struct.pack("<8sIIII", b".idata", 0x400, 0x1000, 0x400, 0x400)+bytes(16)
    start = b"MZ"+bytes(58)+struct.pack("<I", 64)+header
    return start.ljust(0x400, b"\0")+(table+bytes(20)).ljust(0x200, b"\0")+names.ljust(0x100, b"\0")+struct.pack("<IIHHIIII", 0, 0, 0, 0, debug, 0, 0, 0).ljust(0x100, b"\0")


def certified_selected(compiler, root, work):
    """Build a small certified Wasm library and a tampered copy without Zig or Z3."""
    from lab import bundle, certificates, codeproof, verified
    from tools import wasm

    def sec(tag, data):
        return bytes([tag, len(data)]) + data

    src = work / "certified_filter"
    src.mkdir(exist_ok=True)
    entry = src / "filter.slop"
    entry.write_text("pub fn selected(code:u32)->Bool !{} ensures out==(500<=code<600) = code>=500 && code<600\n")
    # Minimal Wasm 1 library exporting memory and selected: (code - 500) <u 100.
    body = b"\x00" + bytes.fromhex("20 00 41 8c 7c 6a 41 e4 00 49") + b"\x0b"
    header = (b"\0asm\x01\0\0\0"
              + sec(1, b"\x01\x60\x01\x7f\x01\x7f")
              + sec(3, b"\x01\x00")
              + sec(5, b"\x01\x00\x01")
              + sec(7, b"\x02\x06memory\x02\x00\x08selected\x00\x00"))
    code = header + sec(10, b"\x01" + bytes([len(body)]) + body)
    cmd = verified.command_for(compiler, root, entry, src, root / "std", bundle.TARGET, subject="selected")
    program = verified.build_unit(cmd, library=True, no_z3=True)[2]
    modules = bundle.collect(program, src, root / "std")
    cert = certificates.packed(program.evidence.document)
    code_cert = wasm.code_certificate(code, codeproof.library_profile(program, ("selected",), wasm=True), {})
    valid = bundle.attach(code, bundle.encode(("selected",), modules, cert, code_certificate=code_cert))
    bad_body = b"\x00" + bytes.fromhex("20 00 41 8c 7c 6a 41 e3 00 49") + b"\x0b"
    bad_code = header + sec(10, b"\x01" + bytes([len(bad_body)]) + bad_body)
    bad_cert = json.loads(json.dumps(code_cert))
    bad_cert["functions"][0]["body_sha256"] = sha256(bad_body).hexdigest()
    tampered = bundle.attach(bad_code, bundle.encode(("selected",), modules, cert, code_certificate=bad_cert))
    return valid, tampered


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
        for key in ("SLOPC", "SLOP_VERIFY", "PYTHONPATH", "SLOP_DIST", "SLOP_DIST_MUSL",
                    "MAKEFLAGS", "MAKEOVERRIDES", "MFLAGS"):
            self.env.pop(key, None)

    def command(self, prefix, *args, data=None, env=None, status=0):
        run_env = dict(self.env, PATH=str(prefix/"bin")+os.pathsep+self.env["PATH"])
        if env:
            run_env.update(env)
        result = subprocess.run(args, cwd=self.project, env=run_env, capture_output=True, input=data, timeout=30)
        self.assertEqual(result.returncode, status, (args, result.stderr[:600]))
        return result.stdout

    def exercise(self, root, *, full=False):
        moved = root.rename(self.work/("moved "+root.name))
        self.assertEqual((moved/"bin/slopc").resolve(), moved/release.LIB/"build/slopc")
        self.assertEqual(self.command(moved, "slop", "--version"), subprocess.check_output([ROOT/"slop", "--version"]))
        self.env["SLOP_CACHE_DIR"] = str(self.work/("private cache "+moved.name))
        doctor = json.loads(self.command(moved, "slop", "doctor", "--json"))
        self.assertEqual(Path(doctor["tools"]["slopc"]), moved/release.LIB/"build/slopc")
        self.assertEqual(Path(doctor["tools"]["slop-verify"]), moved/release.LIB/"build/slop-verify")
        shutil.copyfile(ROOT/"examples/contracts/increment.proof", self.project/"increment.proof")
        shutil.copyfile(ROOT/"examples/contracts/increment.slop", self.project/"increment.slop")
        self.command(moved, moved/release.LIB/"build/slop-verify", "--parse-cert", "increment.proof")
        replayed = self.command(moved, "slop", "check", "increment.slop", "--proof", "increment.proof",
                                env={"PYTHON": "/nonexistent"})
        self.assertIn(b"verified source", replayed)
        self.assertIn(b"Replayed ", replayed)
        if sys.maxsize > 2**32:
            shutil.copyfile(ROOT/"tools/ts/translate/bounds-64.proof", self.project/"bounds-64.proof")
            lib_replayed = self.command(
                moved, "slop", "check", str(moved/release.LIB/"std/bounds.slop"),
                "--library", "fits_range", "--proof", "bounds-64.proof",
                env={"PYTHON": "/nonexistent"},
            )
            self.assertIn(b"Replayed ", lib_replayed)
        tampered = json.loads((self.project/"increment.proof").read_bytes())
        tampered["questions"][0]["question"] = "0" * 64
        (self.project/"tampered.proof").write_text(json.dumps(tampered, separators=(",", ":")))
        self.assertEqual(
            self.command(moved, "slop", "check", "increment.slop", "--proof", "tampered.proof",
                         env={"PYTHON": "/nonexistent"}, status=1),
            b"",
        )
        valid_wasm, tampered_wasm = certified_selected(moved/release.LIB/"build/slopc", moved/release.LIB, self.work)
        (self.project/"selected.wasm").write_bytes(valid_wasm)
        (self.project/"tampered.wasm").write_bytes(tampered_wasm)
        verified_wasm = self.command(moved, "slop", "verify", "selected.wasm", env={"PYTHON": "/nonexistent"})
        self.assertIn(b"Verified selected.wasm", verified_wasm)
        self.assertIn(b"the native verifier", verified_wasm)
        self.assertEqual(
            self.command(moved, "slop", "verify", "tampered.wasm", env={"PYTHON": "/nonexistent"}, status=1),
            b"",
        )
        self.command(moved, "slop", "check", "main.slop", "--no-z3")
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
        migration_04 = json.loads(self.command(moved, "slop", "migrate", "--from", "0.3.0", "--to", "0.4.0",
                                               "--json", "main.slop"))
        self.assertEqual([(note["path"], note["symbol"]) for note in migration_04["notes"]], [("main.slop", "@contract")])
        self.assertEqual(migration_04["edits"], [])
        migration_05 = json.loads(self.command(moved, "slop", "migrate", "--from", "0.4.0", "--to", "0.5.0",
                                               "--json", "main.slop"))
        self.assertEqual([(note["path"], note["symbol"]) for note in migration_05["notes"]], [("main.slop", "@contract")])
        self.assertEqual(migration_05["edits"], [])
        self.assertEqual((self.project/"main.slop").read_text(), PROGRAM)
        self.assertIn(b'#include "runtime.h"', self.command(moved, "slopc", "--no-verify", "--file", "main.slop"))
        self.assertIn(b"fits_range", self.command(moved, "slop", "focus", "main", "--file", "main.slop"))
        for path, text in (("low/one.slop", "pub fn one()->usize !{} ensures out==1 = 1\n"),
                           ("high/two.slop", "use low.one.{one}\npub fn two()->usize !{} ensures out==2 = one()+1\n"),
                           ("app/main.slop", "use high.two.{two}\nfn main()->usize !{} ensures out==0 = two()-2\n")):
            (self.work/path).parent.mkdir(exist_ok=True)
            (self.work/path).write_text(text)
        for name, folder in (("low", "high"), ("high", "app")):
            digest = self.command(moved, "slop", "pkg", "digest", f"../{name}")
            self.command(moved, "slop", "pkg", "lock", name, f"../{name}", "--root", f"../{folder}")
            self.assertEqual((self.work/folder/"slop.packages").read_bytes(), f"{name} ../{name} ".encode()+digest)
        self.assertIn(b"2 packages match their locks", self.command(moved, "slop", "pkg", "check", "../app"))
        self.assertEqual(self.command(moved, "slop", "run", "--no-z3", "../app/main.slop"), b"")
        self.assertIn(b"high/two.slop:2", self.command(moved, "slop", "refs", "../app/main.slop", "--symbol", "two", "--root", "../app"))
        self.assertEqual(self.command(moved, "slop", "run", "--no-verify", "main.slop"), b"")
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
            self.assertIn(prefix+"releases/migrations/to-0.4.0.json", files)
            self.assertIn(prefix+"releases/migrations/to-0.5.0.json", files)
            if name == source:
                self.assertFalse(any(s.startswith("build/") for s in files))
                self.assertTrue({"slop", "Makefile", "bootstrap/snapshot/slopc.c",
                                 "bootstrap/snapshot/manifest.sha256", "tools/distribute.py",
                                 "tools/test_distribution.py", "tools/native_kernel/main.slop",
                                 "bootstrap/recursion.h", "examples/tests.tsv",
                                 "tools/windows.ps1", "tools/slop_win.c"} <= files)
            else:
                self.assertTrue({"bin/slop", "bin/slopc", "lib/slop/THIRD_PARTY_NOTICES.md",
                                 "lib/slop/build/slopc", "lib/slop/build/slop-verify", "lib/slop/bootstrap/runtime.h",
                                 "lib/slop/tools/native_kernel/main.slop",
                                 "lib/slop/bootstrap/recursion.h"} <= files)
                self.assertFalse(any("snapshot/" in s or s.endswith((".pyc", "_checks.py")) for s in files))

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
        base, static = source.removesuffix("src"), os.environ.get("SLOP_DIST_MUSL")
        # Either this machine's archives, or a static one for a machine that QEMU stands in for.
        targets = {None: [native], "1": [native, native+"-musl"]}.get(static) or [f"{base}{static}-musl"]
        archives = [source, *targets]
        self.assertEqual((dest/"SHA256SUMS").read_text(),
                         release.checksums(dest/(name+".tar.gz") for name in archives))
        for name in archives:
            with tarfile.open(dest/(name+".tar.gz")) as archive:
                archive.extractall(self.work, filter="data")
        for name in targets:
            if name.endswith("-musl"):
                for binary in (self.work/name/release.LIB/"build").iterdir():
                    release.check_static(binary, name.removeprefix(base).removesuffix("-musl"))
            self.exercise(self.work/name, full=full)
        if full:
            prefix = self.work/"fresh install"
            subprocess.run(["make", "-s", "verify-seed", "install", f"PREFIX={prefix}", "DESTDIR=", "CFLAGS=-O1", "APPFLAGS=-O0",
                            f"PYTHON={sys.executable}"], cwd=self.work/source, check=True, env=self.env, timeout=600)
            # Resolve the standalone kernel's entire import graph from the unpacked sources.
            self.command(prefix, "slopc", "--root", self.work/source,
                         "--file", self.work/source/"tools/native_kernel/main.slop")
            self.exercise(prefix, full=True)

    def test_release_tags_match_the_cli_and_preserve_candidates(self):
        with patch.object(release.subprocess, "check_output", return_value="slop 0.4.0\n"):
            for tag in ("v0.4.0", "v0.4.0-rc1", "v0.4.0-rc.12"):
                with self.subTest(tag=tag), patch.dict(os.environ, SLOP_RELEASE_TAG=tag):
                    self.assertEqual(release.names(ROOT)[0], "slop-"+tag[1:]+"-src")
            for tag in ("0.4.0", "v0.4.1", "v0.3.0-rc1", "v0.4.0-rc../1", "v0.4.0\nother=value"):
                with self.subTest(tag=tag), patch.dict(os.environ, SLOP_RELEASE_TAG=tag):
                    with self.assertRaisesRegex(ValueError, "does not match"):
                        release.release_tag(ROOT)

    def test_source_bytes_ignore_host_cpu_permissions_and_zlib(self):
        script = self.project/"slop"
        script.write_bytes((ROOT/"slop").read_bytes())
        script.chmod(0o755)
        payload = self.project/"main.slop"
        payload.write_bytes(PROGRAM.encode()*1000)  # Multiple DEFLATE blocks.
        copies = []
        for os_name, arch, target in (("Linux", "x86_64", "linux-x86_64"), ("Linux", "aarch64", "linux-arm64"),
                                      ("Linux", "riscv64", "linux-riscv64"), ("Darwin", "arm64", "macos-arm64"),
                                      ("Windows", "AMD64", "windows-x86_64")):
            with patch.object(release.platform, "system", return_value=os_name), \
                    patch.object(release.platform, "machine", return_value=arch):
                self.assertEqual(release.host(), target)
                source, native = release.names(ROOT)
                self.assertTrue(native.endswith("-"+target))
                payload.chmod(0o755 if arch == "arm64" else 0o600)
                path = release.archive(self.project, [Path("slop"), Path("main.slop")], self.work, source, 0, source=True)
                copies.append(path.read_bytes())
                with tarfile.open(path) as tar:
                    self.assertEqual(tar.getmember(source+"/slop").mode, 0o755)
                    self.assertEqual(tar.getmember(source+"/main.slop").mode, 0o644)
                    self.assertEqual(tar.extractfile(source+"/main.slop").read(), payload.read_bytes())
        self.assertEqual(len(set(copies)), 1)

    def test_static_check_rejects_wrong_targets_and_dynamic_programs(self):
        binary = self.work/"tool"
        for machine, number, other in (("linux-x86_64", b"\x3e", "linux-riscv64"), ("linux-riscv64", b"\xf3", "linux-x86_64")):
            binary.write_bytes(b"#!/bin/sh\n")
            with self.assertRaisesRegex(ValueError, "ELF executable for "+machine):
                release.check_static(binary, machine)
            binary.write_bytes(b"\x7fELF\x02\x01"+bytes(10)+b"\x02\x00"+number+b"\x00")
            with self.assertRaisesRegex(ValueError, "ELF executable for "+other):
                release.check_static(binary, other)
            for output in ("LOAD\nINTERP", "LOAD\nDYNAMIC", ""):
                with patch.object(release.subprocess, "check_output", return_value=output):
                    with self.assertRaisesRegex(ValueError, "static executable"):
                        release.check_static(binary, machine)
            with patch.object(release.subprocess, "check_output", return_value="LOAD\n"):
                release.check_static(binary, machine)

    def test_static_builds_need_linux_zig_and_a_way_to_run_them(self):
        def build(host, machine, zig="zig", run=lambda *args, **kwargs: None):
            with patch.object(release, "host", return_value=host), patch.object(release.subprocess, "run", side_effect=run):
                release.musl_install(self.work/"missing.tar.gz", self.work/"prefix", [], zig, machine)

        def no_emulator(args, **_):
            if args[0] == self.work/"probe":
                raise OSError(8, "Exec format error")

        for host, machine in (("linux-x86_64", "linux-arm64"), ("macos-arm64", "macos-arm64"), ("macos-arm64", "linux-riscv64")):
            with self.assertRaisesRegex(ValueError, "build a static archive"):
                build(host, machine)
        with self.assertRaisesRegex(ValueError, "set ZIG"):
            build("linux-x86_64", "linux-x86_64", zig=None)
        with self.assertRaisesRegex(ValueError, "qemu-user-static"):
            build("linux-x86_64", "linux-riscv64", run=no_emulator)
        # This machine can run its own programs, and it gets as far as the source.
        for host in release.STATIC:
            with self.assertRaises(FileNotFoundError):
                build(host, host, run=no_emulator)

    def windows_tree(self):
        """A build tree with stand-ins for the programs that windows.ps1 makes."""
        root = self.work/"windows"
        for name in release.inventory(ROOT, source=True):
            (root/name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT/name, root/name)
        (root/"build").mkdir()
        for name in ("slop", *release.NATIVE, *release.APPS):
            (root/"build"/(name+".exe")).write_bytes(windows_program("KERNEL32.dll", "api-ms-win-crt-heap-l1-1-0.dll"))
            (root/"build"/(name+".pdb")).write_bytes(b"debug data")
        return root

    def test_windows_archive_has_plain_files_in_a_fixed_order(self):
        root, archives = self.windows_tree(), []
        for epoch, copy in ((0, "one"), (0, "two"), (1_800_000_001, "three")):
            prefix = self.work/copy/"prefix"
            release.install(root, prefix, (*release.NATIVE, *release.APPS), windows=True)
            files = [p.relative_to(prefix) for p in prefix.rglob("*") if not p.is_dir()]
            self.assertFalse([name for name in files if (prefix/name).is_symlink()])
            if copy == "two":
                files.reverse()
                for name in files:
                    (prefix/name).chmod(0o600)
            archives.append(release.zip_archive(prefix, files, self.work/copy, "slop-1.2.3-windows-x86_64", epoch))
        first, second, third = (path.read_bytes() for path in archives)
        self.assertEqual(first, second)
        self.assertNotEqual(first, third)
        programs = ["bin/slop.exe", *(f"lib/slop/build/{name}.exe" for name in (*release.NATIVE, *release.APPS))]
        runtime = ["lib/slop/"+name.as_posix() for name in release.inventory(ROOT)]
        for path, date in zip(archives, ((1980, 1, 1, 0, 0, 0), (1980, 1, 1, 0, 0, 0), (2027, 1, 15, 8, 0, 0))):
            self.assertEqual(sorted(release.zip_files(path)), sorted([*programs, *runtime]))
            with zipfile.ZipFile(path) as bundle:
                for entry in bundle.infolist():
                    mode = 0o755 if entry.filename.endswith(".exe") else 0o644
                    self.assertEqual((entry.external_attr >> 16, entry.create_system, entry.date_time),
                                     (stat.S_IFREG | mode, 3, date))
                self.assertEqual(bundle.read("slop-1.2.3-windows-x86_64/lib/slop/THIRD_PARTY_NOTICES.md"),
                                 (ROOT/"THIRD_PARTY_NOTICES.md").read_bytes())
        # The Makefile and the Windows archive name the same tools.
        self.assertIn("\nAPPS := "+" ".join(release.APPS)+"\n", (ROOT/"Makefile").read_text())

    def test_windows_archive_refuses_links_and_unsafe_names(self):
        folder = self.work/"linked"
        folder.mkdir()
        (folder/"tool.exe").symlink_to(self.project/"main.slop")
        with self.assertRaisesRegex(ValueError, "expected a regular file"):
            release.zip_archive(folder, [Path("tool.exe")], self.work, "linked-archive", 0)
        regular, link = (stat.S_IFREG | 0o644) << 16, (stat.S_IFLNK | 0o777) << 16
        for names, kind in ((["top/a", "top/A"], regular), (["top/a"], link), (["other/a"], regular), (["top/../a"], regular),
                            (["top/a\\b"], regular), (["top/a:b"], regular), (["top/a."], regular), (["top//a"], regular),
                            (["top/a/"], regular), (["top/é"], regular)):
            path = self.work/"top.zip"
            with self.subTest(names=names, kind=kind):
                with zipfile.ZipFile(path, "w") as bundle:
                    for name in names:
                        entry = zipfile.ZipInfo(name)
                        entry.external_attr = kind
                        bundle.writestr(entry, b"data")
                with self.assertRaisesRegex(ValueError, "unexpected entry"):
                    release.zip_files(path)

    def test_windows_programs_need_only_windows(self):
        path = self.work/"tool.exe"
        good = windows_program("KERNEL32.dll", "ntdll.dll", "api-ms-win-crt-runtime-l1-1-0.dll")
        path.write_bytes(good)
        release.check_windows(path)
        for data, message in ((b"#!/bin/sh\n", "x86-64 Windows program"), (good[:80], "x86-64 Windows program"),
                              (windows_program("KERNEL32.dll", machine=0xaa64), "x86-64 Windows program"),
                              (windows_program("KERNEL32.dll", "libpcre2-8-0.dll"), "from outside Windows"),
                              (windows_program(), "from outside Windows"),
                              (windows_program("KERNEL32.dll", debug=2), "debug data")):
            path.write_bytes(data)
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                release.check_windows(path)

    def test_windows_builds_need_windows_and_zig(self):
        source = self.work/"slop-1.2.3-src.tar.gz"
        for host, shell, zig, message in (("linux-x86_64", "pwsh", "zig", "on x86-64 Windows"),
                                          ("windows-x86_64", None, "zig", "PowerShell"), ("windows-x86_64", "pwsh", None, "set ZIG")):
            with patch.object(release, "host", return_value=host), patch.object(release.shutil, "which", return_value=shell), \
                    self.assertRaisesRegex(ValueError, message):
                release.windows_install(source, self.work/"prefix", release.NATIVE, zig)

    def test_windows_order_and_version_match_linux(self):
        names = ("README.md", "a-b/x", "a/y", "lab/Z", "lab/a")
        for kind in (PurePosixPath, PureWindowsPath):
            ordered = release.ordered(map(kind, reversed(names)))
            self.assertEqual([path.as_posix() for path in ordered], ["README.md", "a/y", "a-b/x", "lab/Z", "lab/a"])
        with patch.object(release.os, "name", "nt"), patch.dict(os.environ, SLOP_RELEASE_TAG=""):
            tag = release.release_tag(ROOT)
        with patch.dict(os.environ, SLOP_RELEASE_TAG=""):
            self.assertEqual(tag, release.release_tag(ROOT))
        launcher = (ROOT/"tools/slop_win.c").read_text()
        self.assertEqual(re.findall(r'^#define VERSION "slop (.+)"$', launcher, re.M), [tag[1:]])

    def test_api_diff_uses_release_history_or_initial_snapshot(self):
        repo = self.project
        shutil.copyfile(ROOT/"slop", repo/"slop")
        (repo/"slop").chmod(0o755)
        api = repo/"std/bounds.slop"
        report = self.work/"api-diff.txt"

        def git(*args):
            subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.org", *args],
                           cwd=repo, check=True, capture_output=True)

        with patch.dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        SLOPC=str(ROOT/"build/slopc"), SLOP_RELEASE_TAG=""):
            git("init", "-q")
            api.write_text("pub fn first()->usize = 1\n")
            git("add", ".")
            git("commit", "-qm", "first")
            release.api_diff(repo, report)
            self.assertTrue(report.read_text().startswith("Slop API v1\n"))
            git("tag", "v0.0.1")
            git("tag", "v0.0.2")
            git("tag", "v0.0.2-rc1")
            api.write_text("pub fn next()->usize = 2\n")
            git("commit", "-qam", "next")
            tag = release.release_tag(repo)
            git("tag", "-am", "current", tag)
            api.write_text("invalid working copy")
            release.api_diff(repo, report)
            self.assertIn("Slop API diff v0.0.2.."+tag, report.read_text())
            self.assertIn("+ fn std.bounds.next", report.read_text())
            self.assertIn("- fn std.bounds.first", report.read_text())
            release.api_diff(repo, report, "v0.0.1")
            self.assertIn("Slop API diff v0.0.1.."+tag, report.read_text())
            for invalid in (tag, "v9.9.9", "--help"):
                with self.assertRaisesRegex(ValueError, "unknown previous"):
                    release.api_diff(repo, report, invalid)

    def test_merge_requires_matching_sources_and_exact_verified_assets(self):
        base = "slop-"+release.release_tag(ROOT)[1:]+"-"
        inputs = self.work/"artifacts"
        source = base+"src.tar.gz"
        expected = {source, "api-diff.txt", base+"windows-x86_64.zip"}
        for runner, targets in (("linux-x86_64", ["linux-x86_64", "linux-x86_64-musl"]), ("linux-arm64", ["linux-arm64"]),
                                ("linux-riscv64", ["linux-riscv64-musl"]), ("macos-arm64", ["macos-arm64"]),
                                ("windows-x86_64", ["windows-x86_64"])):
            folder = inputs/("archives-"+runner)
            folder.mkdir(parents=True)
            (folder/source).write_bytes(b"identical source")
            for target in targets:
                name = base+target+(".zip" if target == "windows-x86_64" else ".tar.gz")
                (folder/name).write_text(target)
                expected.add(name)
            (folder/"SHA256SUMS").write_text(release.checksums(folder.iterdir()))

        dest = self.work/"merged"
        with patch.object(release, "api_diff", side_effect=lambda root, path, previous: path.write_text("diff")):
            release.assemble(ROOT, inputs, dest)
        self.assertEqual({p.name for p in dest.iterdir()}, expected | {"SHA256SUMS"})
        self.assertEqual(sum(name.endswith((".tar.gz", ".zip")) for name in expected), 7)
        lines = [sha256((dest/name).read_bytes()).hexdigest()+"  "+name for name in sorted(expected)]
        self.assertEqual((dest/"SHA256SUMS").read_text().splitlines(), lines)
        for target in release.ARCHIVES:
            folder = inputs/("archives-"+target)
            original = (folder/source).read_bytes()
            manifest = (folder/"SHA256SUMS").read_text()
            (folder/source).write_bytes(original+b"!")
            with self.assertRaisesRegex(ValueError, "SHA256SUMS mismatch"):
                release.assemble(ROOT, inputs, self.work/("corrupted-"+target))
            (folder/"SHA256SUMS").write_text(release.checksums(p for p in folder.iterdir() if p.name != "SHA256SUMS"))
            with self.assertRaisesRegex(ValueError, "source archive differs"):
                release.assemble(ROOT, inputs, self.work/("different-"+target))
            (folder/source).write_bytes(original)
            (folder/"SHA256SUMS").write_text(manifest)
        for machine, suffix in (("linux-x86_64", "-musl.tar.gz"), ("linux-riscv64", "-musl.tar.gz"), ("windows-x86_64", ".zip")):
            path = inputs/("archives-"+machine)/(base+machine+suffix)
            data = path.read_bytes()
            path.unlink()
            with self.assertRaisesRegex(ValueError, "unexpected archive set from "+machine):
                release.assemble(ROOT, inputs, self.work/("missing-"+machine))
            path.write_bytes(data)
