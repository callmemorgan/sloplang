"""Exercise the native build in a fresh tree without Python, Git or the bridge."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT = "bootstrap/snapshot/slopc.c"
MANIFEST = "bootstrap/snapshot/manifest.sha256"


class NativeBootstrapTests(unittest.TestCase):
    def setUp(self):
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.work = scratch / "tree"
        self.build = self.work / "build"
        for pattern in ("Makefile", "compiler/*.slop", "std/*.slop", "examples/*.slop",
                        "tools/outline.slop", "bootstrap/*.c", "bootstrap/*.h", SNAPSHOT, MANIFEST):
            for source in ROOT.glob(pattern):
                target = self.work / source.relative_to(ROOT)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)

        # Keep the parent make's overrides, virtualenv and other tools out of the build.
        tools = scratch / "bin"
        tools.mkdir()
        for name in ("make", "sh", "cc", "as", "ld", "cat", "cmp", "cp", "echo", "mkdir",
                     "mv", "printf", "rm", "test", "sha256sum", "shasum"):
            if path := shutil.which(name):
                (tools / name).symlink_to(Path(path).absolute())
        self.env = {"PATH": str(tools), "LC_ALL": "C", "CFLAGS": "-O0"}

    def make(self, target, *options, error=None):
        result = subprocess.run(["make", target, "PYTHON=/no-python", *options], cwd=self.work,
                                env=self.env, capture_output=True, text=True, timeout=120)
        log = result.stdout + result.stderr
        if error is None:
            self.assertEqual(result.returncode, 0, log)
        else:
            self.assertNotEqual(result.returncode, 0, log)
            self.assertIn(error, result.stderr, log)

    def test_cold_check_and_independent_seed_verification(self):
        self.assertFalse((self.work / "bootstrap/legacy").exists())
        self.make("check")
        self.assertEqual((self.build / "stage2.c").read_bytes(),
                         (self.build / "stage3.c").read_bytes())
        self.assertEqual((self.build / "outline.out").read_bytes(), b"add\t0\n")
        shutil.rmtree(self.build)
        self.make("verify-seed")

    def test_damaged_inputs_fail_before_compiling_or_running_the_seed(self):
        self.build.mkdir()
        # Catch both reuse of a stale seed and any attempt to invoke CC.
        seed = self.build / "seed"
        seed.write_text("#!/bin/sh\n: > build/invoked\nexit 1\n")
        seed.chmod(0o755)
        for name in (SNAPSHOT, "bootstrap/runtime.h"):
            with self.subTest(name=name):
                path = self.work / name
                content = path.read_bytes()
                path.write_bytes(content + b"\n/* damaged */\n")
                try:
                    self.make("bootstrap", "CC=build/seed",
                              error="bootstrap snapshot checksum mismatch")
                    self.assertFalse((self.build / "invoked").exists())
                finally:
                    path.write_bytes(content)

    def test_recreate_both_pinned_files_from_compatible_sources(self):
        self.make("build/seed")
        expected = {name: (self.work / name).read_bytes() for name in (SNAPSHOT, MANIFEST)}
        shutil.rmtree(self.work / "bootstrap/snapshot")
        # Only this route builds an intermediate with the old C interface.
        shutil.copytree(ROOT / "bootstrap/legacy", self.work / "bootstrap/legacy")
        self.make("build/previous", "SLOPC=build/seed")
        self.assertNotIn(b"ids.push(NodeId(d))", (self.build / "previous.slop").read_bytes())
        self.assertNotIn(b"type CompilerState", (self.build / "previous.slop").read_bytes())
        shutil.rmtree(self.work / "bootstrap/legacy")
        (self.build / "seed").unlink()
        self.make("refresh-seed", "SLOPC=build/previous")
        for path, data in expected.items():
            self.assertEqual((self.work / path).read_bytes(), data)
        self.make("verify-seed")

        # Even an interrupted digest calculation must leave both files intact.
        with (self.work / "compiler/compile.slop").open("a") as stream:
            stream.write("\nfn edited()->usize = 7\n")
        tools = Path(self.env["PATH"])
        for name in ("shasum", "sha256sum"):
            (tools / name).unlink(missing_ok=True)
        self.make("refresh-seed", "SLOPC=build/previous", error="shasum")
        for path, data in expected.items():
            self.assertEqual((self.work / path).read_bytes(), data)

    def test_bootstrap_accepts_live_edits_that_verify_seed_rejects(self):
        source = self.work / "compiler/compile.slop"
        helper = b"\nfn bootstrap_probe()->usize = 1\n"
        source.write_bytes(source.read_bytes() + helper)
        pinned = {path: (self.work / path).read_bytes() for path in (SNAPSHOT, MANIFEST)}
        self.make("bootstrap")
        installed = self.build / "slopc"
        original = installed.read_bytes()
        self.make("verify-seed", error="bootstrap snapshot is out of date")
        for path, content in pinned.items():
            self.assertEqual((self.work / path).read_bytes(), content)

        # A compiler source error after checksum validation must leave slopc usable.
        source.write_bytes(source.read_bytes() + helper)
        self.make("bootstrap", error="duplicate function")
        self.assertEqual(installed.read_bytes(), original)
        self.assertTrue(os.access(installed, os.X_OK))


if __name__ == "__main__":
    unittest.main()
