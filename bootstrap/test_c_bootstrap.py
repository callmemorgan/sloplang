"""Exercise the native build in a fresh tree without Python, Git or the bridge."""

import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

from bootstrap.program_test import ROOT


SNAPSHOT = "bootstrap/snapshot/slopc.c"
CORE = "bootstrap/core.h"
MANIFEST = "bootstrap/snapshot/manifest.sha256"


class NativeBootstrapTests(unittest.TestCase):
    def setUp(self):
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.work = scratch / "tree"
        self.build = self.work / "build"
        for pattern in ("Makefile", "compiler/*.slop", "std/*.slop", "examples/**/*.slop",
                        "tools/native_kernel/*.slop",
                        "tools/outline.slop", "tools/fmt.slop", "tools/test.slop", "tools/saved_passes.slop",
                        "examples/*.txt", "examples/tests.tsv", "bootstrap/*.c", "bootstrap/*.h", SNAPSHOT, MANIFEST):
            for source in ROOT.glob(pattern):
                if source.name.startswith("."):
                    continue
                target = self.work / source.relative_to(ROOT)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)

        # Keep the parent make's overrides, virtualenv and other tools out of the build.
        tools = scratch / "bin"
        tools.mkdir()
        for name in ("make", "sh", "cc", "as", "ld", "cat", "cmp", "cp", "echo", "mkdir",
                     "mktemp", "mv", "printf", "rm", "test", "sha256sum", "shasum"):
            if path := shutil.which(name):
                (tools / name).symlink_to(Path(path).absolute())
        self.env = {"PATH": str(tools), "LC_ALL": "C", "CFLAGS": "-O0"}

    def make(self, target, *options, error=None):
        result = subprocess.run(["make", target, "PYTHON=/no-python", *options], cwd=self.work,
                                env=self.env, capture_output=True, text=True, timeout=600)
        log = result.stdout + result.stderr
        if error is None:
            self.assertEqual(result.returncode, 0, log)
        else:
            self.assertNotEqual(result.returncode, 0, log)
            self.assertIn(error, result.stderr, log)

    def pinned(self):
        return {path: (self.work / path).read_bytes() for path in (SNAPSHOT, CORE, MANIFEST)}

    def test_cold_check_and_independent_seed_verification(self):
        self.assertFalse((self.work / "bootstrap/legacy").exists())
        self.make("check")
        self.assertEqual((self.build / "stage2.c").read_bytes(),
                         (self.build / "stage3.c").read_bytes())
        self.assertEqual((self.build / "outline.out").read_bytes(), b"add\t0\n")
        self.assertTrue(os.access(self.build / "slop-verify", os.X_OK))
        shutil.rmtree(self.build)
        self.make("verify-seed", "SLOPC=/no-installed-compiler")
        for path, generated in ((SNAPSHOT, "verified-seed.c"), (CORE, "verified-core.h")):
            self.assertEqual((self.work / path).read_bytes(), (self.build / generated).read_bytes())

    def test_single_example_bootstraps_or_uses_selected_compiler(self):
        self.make("build/examples/hello")
        hello = self.build / "examples/hello"
        self.assertEqual(subprocess.check_output([hello]), b"Hello from Slop!\n")
        # A direct request must honor SLOPC even when a live compiler exists.
        self.make("build/examples/hello", "SLOPC=/no-such-compiler", error="no-such-compiler")

    def test_run_uses_only_an_explicit_import_root(self):
        env = dict(self.env, ROOT="/environment", MAKEFLAGS="", VERIFY="0")
        default = subprocess.check_output(["make", "-n", "run", "SLOPC=/bin/true"], cwd=self.work, env=env)
        self.assertIn(b'./slop run --verify "examples/contracts/hello.slop"', default)
        self.assertNotIn(b"/environment", default)
        for extra, expected in (([], ""), (["ROOT=import dir"], ' --root "import dir"')):
            result = subprocess.run(["make", "-n", "run", "SLOPC=/bin/true", "VERIFY=0", *extra],
                                    cwd=self.work, env=env, capture_output=True, check=True, timeout=10)
            line, = [row for row in result.stdout.decode().splitlines() if "> build/program.c" in row]
            self.assertIn('--file "examples/hello.slop"' + expected, line)
            self.assertNotIn("/environment", line)
            self.assertEqual("--root" in line, bool(extra))

    def test_damaged_inputs_fail_before_compiling_or_running_the_seed(self):
        self.build.mkdir()
        # Catch both reuse of a stale seed and any attempt to invoke CC.
        seed = self.build / "seed"
        seed.write_text("#!/bin/sh\n: > build/invoked\nexit 1\n")
        seed.chmod(0o755)
        for name in (SNAPSHOT, CORE, "bootstrap/runtime.h"):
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

    def test_upgrade_from_a_compiler_without_bitwise_operations(self):
        # The previous compiler accepted the probe with a union and a shared
        # arm, but rejected the operators in the new revision code.
        old = self.work / "old-compiler"
        old.write_text("""#!/bin/sh
case $(cat) in
    *'+%'*|*')|1'*) echo 'compile 0 1 unsupported operator' >&2; exit 1 ;;
esac
cat bootstrap/snapshot/slopc.c
""")
        old.chmod(0o755)
        self.make("selfhost", f"SLOPC={old}")
        self.assertTrue((self.build / "seed").is_file())
        self.assertEqual((self.build / "stage3.c").read_bytes(), (self.work / SNAPSHOT).read_bytes())

    def test_failed_control_or_partial_probe_is_not_an_upgrade(self):
        # Never turn a broken compiler into a successful seed rebuild.
        for message, status, partial in (("syntax 0 1 old syntax", 1, ""),
                                         ("compile 8 12 invalid type", 1, "partial"),
                                         ("system failure", 1, ""),
                                         ("syntax 0 1 old syntax", 2, "")):
            with self.subTest(message=message, status=status):
                tool = self.work / "bad-compiler"
                tool.write_text(f"""#!/bin/sh
cat > /dev/null
echo '{message}' >&2
printf '%s' '{partial}'
exit {status}
""")
                tool.chmod(0o755)
                self.make("selfhost", f"SLOPC={tool}", error=message)
                self.assertFalse((self.build / "seed").exists())
                self.assertFalse((self.build / "slopc").exists())

    def test_recreate_pinned_files_from_compatible_sources(self):
        self.make("build/seed")
        expected = self.pinned()
        shutil.rmtree(self.work / "bootstrap/snapshot")
        # Only this route builds an intermediate with the old C interface.
        shutil.copytree(ROOT / "bootstrap/legacy", self.work / "bootstrap/legacy")
        self.make("build/previous", "SLOPC=build/seed")
        self.assertNotIn(b"ids.push(NodeId(d))", (self.build / "previous.slop").read_bytes())
        self.assertNotIn(b"type CompilerState", (self.build / "previous.slop").read_bytes())
        shutil.rmtree(self.work / "bootstrap/legacy")
        (self.build / "seed").unlink()
        # The intermediate cannot emit --core. Its successor needs a working
        # header to start, but must reproduce the original bytes from Slop.
        (self.work / CORE).write_bytes(expected[CORE] + b"/* older header */\n")
        self.make("refresh-seed", "SLOPC=build/previous")
        self.assertEqual(self.pinned(), expected)
        self.make("verify-seed")

    def test_live_core_edits_require_refresh_and_the_new_header_must_compile(self):
        expected = self.pinned()
        source = self.work / "std/core.slop"
        core = source.read_bytes()
        source.write_bytes(core.replace(b"empty decimal number", b"missing digits"))
        self.make("verify-seed", error="bootstrap/core.h is out of date")
        self.assertEqual(self.pinned(), expected)
        self.make("refresh-seed", "SLOPC=build/seed")
        updated = self.pinned()
        self.assertEqual(updated[SNAPSHOT], expected[SNAPSHOT])
        self.assertIn(b"missing digits", updated[CORE])
        self.assertNotEqual(updated[MANIFEST], expected[MANIFEST])
        self.make("verify-seed")

        # Reject both a bad Slop program and valid Slop that breaks C callers
        # of ascii_eq in byte_search.h. Neither may replace the working seed.
        for old, new, error in (
            (b"core_require(s.len!=0,", b"core_require(s.len,", "type mismatch"),
            (b"ascii_eq(a b:Bytes)", b"ascii_eq(a b:Bytes,extra:Bool)", "sl_ascii_eq"),
        ):
            with self.subTest(error=error):
                source.write_bytes(core.replace(old, new))
                self.make("refresh-seed", "SLOPC=build/seed", error=error)
                self.assertEqual(self.pinned(), updated)

    def test_refresh_requires_agreement_on_the_header_itself(self):
        self.make("build/seed")
        expected = self.pinned()

        def insert_first_line(path, function, statement):
            path = self.work / path
            source = path.read_text()
            start = source.index("\n", source.index("fn " + function + "(")) + 1
            path.write_text(source[:start] + statement + "\n" + source[start:])

        # Both live compilers emit the same slopc.c. Only the second uses
        # the changed join_bytes to write the comment at the top of core.h.
        insert_first_line("compiler/host_core.slop", "emit_core",
                          r' write(join_bytes("// marker", "\n"))')
        insert_first_line("std/core.slop", "join_bytes",
                          r' if a=="// marker" then { return "// changed\n" } else ()')
        self.make("refresh-seed", "SLOPC=build/seed", error="live compilers disagree on bootstrap/core.h")
        self.assertEqual(self.pinned(), expected)

    def test_failed_manifest_install_or_digest_preserves_all_outputs(self):
        self.make("build/seed")
        expected = self.pinned()
        with (self.work / "compiler/compile.slop").open("a") as stream:
            stream.write("\nfn edited()->usize = 7\n")
        source = self.work / "std/core.slop"
        source.write_bytes(source.read_bytes().replace(b"empty decimal number", b"missing digits"))
        tools = Path(self.env["PATH"])
        # Fail the last rename after both generated files have changed.
        move = tools / "mv"
        real = shlex.quote(os.readlink(move))  # Newer Ubuntu tools refuse to run under another name.
        move.unlink()
        move.write_text(f"""#!/bin/sh
for destination do :; done
if [ "$destination" = "{MANIFEST}" ]; then
    echo 'manifest install failed' >&2
    exit 1
fi
exec {real} "$@"
""")
        move.chmod(0o755)
        self.make("refresh-seed", "SLOPC=build/seed", error="manifest install failed")
        self.assertEqual(self.pinned(), expected)
        self.assertFalse(list((self.work / "bootstrap").glob(".refresh.*")))

        for name in ("shasum", "sha256sum"):
            (tools / name).unlink(missing_ok=True)
        self.make("refresh-seed", "SLOPC=build/seed", error="shasum")
        self.assertEqual(self.pinned(), expected)

    def test_bootstrap_accepts_live_edits_that_verify_seed_rejects(self):
        source = self.work / "compiler/compile.slop"
        helper = b"\nfn bootstrap_probe()->usize = 1\n"
        source.write_bytes(source.read_bytes() + helper)
        pinned = self.pinned()
        self.make("bootstrap")
        installed = self.build / "slopc"
        original = installed.read_bytes()
        self.make("verify-seed", error="bootstrap snapshot is out of date")
        self.assertEqual(self.pinned(), pinned)

        # A compiler source error after checksum validation must leave slopc usable.
        source.write_bytes(source.read_bytes() + helper)
        self.make("bootstrap", error="duplicate function")
        self.assertEqual(installed.read_bytes(), original)
        self.assertTrue(os.access(installed, os.X_OK))


if __name__ == "__main__":
    unittest.main()
