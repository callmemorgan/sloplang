"""Translated Go programs print what Go prints."""

import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

from tools.ts import compare_build, compare_bundle, compare_tsc, race, translate

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = ROOT / "tools/ts/translate"


def new_enough():
    if not shutil.which("go"):
        return False
    found = re.search(r"go(\d+)\.(\d+)", subprocess.run(["go", "env", "GOVERSION"], capture_output=True, text=True,
                                                        env={**os.environ, "GOTOOLCHAIN": "local"}).stdout)
    return bool(found) and (int(found[1]), int(found[2])) >= (1, 27)


@unittest.skipUnless(new_enough(), "needs Go 1.27")
class TranslateTests(unittest.TestCase):
    def check(self, name, module=SOURCE, package=None):
        package = package or f"./testdata/{name}"
        with tempfile.TemporaryDirectory() as temp:
            built = pathlib.Path(temp) / name
            report = translate.translate(module, package, built, heap=1 << 26, cflags=["-O0"])
            self.assertIn(" 0 problems", report)
            self.assertIn("Verified std.bounds.fits_range", report)
            self.assertIn("std.offsets", report)
            self.assertIn("Other modules use --no-verify", report)
            got = subprocess.run([built], capture_output=True, timeout=60, preexec_fn=translate.deep_stack)
        want = subprocess.run(["go", "run", package], cwd=module, capture_output=True, check=True)
        self.assertEqual(got.stderr, b"")
        self.assertEqual(got.returncode, 0)
        self.assertEqual(got.stdout.decode(), want.stdout.decode())
        self.assertGreater(len(want.stdout), 200)

    def test_language(self):
        self.check("basics")

    def test_library(self):
        self.check("library")

    def test_bytes(self):
        """Bytes sit eight to a word, and copies can start anywhere in one."""
        self.check("bytes")

    def test_panics(self):
        """Panics that a recover asks for, forward gotos and channels."""
        self.check("panics")

    def test_old_loops(self):
        """A module from before Go 1.22 shares each loop's variables."""
        self.check("old", SOURCE / "testdata/old", ".")

    def test_copies(self):
        """Work in copies of the program comes back in order or not at all."""
        with tempfile.TemporaryDirectory() as temp:
            built = pathlib.Path(temp) / "copies"
            translate.translate(SOURCE / "testdata/copies", ".", built, heap=1 << 22, cflags=["-O1"])
            got = subprocess.run([built], cwd=temp, capture_output=True, text=True, timeout=60, preexec_fn=translate.deep_stack)
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertEqual(got.stdout.splitlines(), [
            "order true 3 40 2 0a|41 2 1ab|42 2 2abb", "40 1 true", "none true 0 ", "empty true 2 |", "panic false 3 ||",
            "print false 1 ", "write false 1 ", "true", "nested false 1 ", "again true 2 ab|abab", "true 400000 3"])

    @unittest.skipUnless(shutil.which("clang") and shutil.which("llvm-profdata"), "needs Clang")
    def test_profile(self):
        """A build with counts from a first run prints the same."""
        with tempfile.TemporaryDirectory() as temp:
            built = pathlib.Path(temp) / "basics"
            with unittest.mock.patch.dict(os.environ, {"CC": "clang"}):
                translate.translate(SOURCE, "./testdata/basics", built, heap=1 << 26, cflags=["-O1"], profile=temp)
            got = subprocess.run([built], capture_output=True, timeout=60, preexec_fn=translate.deep_stack)
        want = subprocess.run(["go", "run", "./testdata/basics"], cwd=SOURCE, capture_output=True, check=True)
        self.assertEqual((got.returncode, got.stdout, got.stderr), (0, want.stdout, b""))

    def test_invalid_storage_sizes_fail_before_codegen(self):
        with tempfile.TemporaryDirectory() as temp:
            built = pathlib.Path(temp) / "basics"
            built.write_bytes(b"previous")
            for heap, stack, why in ((127, 0, "at least 128"), (128, -1, "nonnegative stack"),
                                     ((1 << 60)-1, 1, "words in total"), (128, 0, "globals need")):
                with self.subTest(heap=heap, stack=stack), self.assertRaisesRegex(SystemExit, why):
                    translate.translate(SOURCE, "./testdata/basics", built, heap=heap, stack=stack, keep=True)
                self.assertEqual(built.read_bytes(), b"previous")
                self.assertFalse(built.with_suffix(".slop").exists())

    def test_final_module_check_precedes_publication(self):
        with tempfile.TemporaryDirectory() as temp:
            built = pathlib.Path(temp) / "basics"
            outputs = (built, built.with_suffix(".slop"), built.with_suffix(".c"))
            for path in outputs:
                path.write_bytes(b"previous")
            failure = translate.verified.Failure("stale_context", "the proof changed")
            with unittest.mock.patch.object(translate.capacity, "confirm", side_effect=failure) as confirm:
                with self.assertRaisesRegex(translate.verified.Failure, "proof changed"):
                    translate.translate(SOURCE, "./testdata/basics", built, keep=True, cflags=["-O0"])
            confirm.assert_called_once()
            for path in outputs:
                self.assertEqual(path.read_bytes(), b"previous")

    def test_limits(self):
        """A full stack or heap stops the program instead of overwriting the other."""
        with tempfile.TemporaryDirectory() as temp:
            built = pathlib.Path(temp) / "limits"
            result = subprocess.run([sys.executable, "-I", "-S", translate.__file__, SOURCE, "./testdata/limits",
                                     "-o", built, "--heap", str(1 << 20), "--stack", "50000", "--cflags=-O0"],
                                    capture_output=True, text=True, timeout=90)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Verified std.bounds.fits_range", result.stdout)
            self.assertIn("std.offsets", result.stdout)
            for args, why in ((["deep"], "stack overflow"), ([], "translated heap exhausted. Rebuild with a larger --heap")):
                done = subprocess.run([built, *args], capture_output=True, text=True, timeout=60, preexec_fn=translate.deep_stack)
                self.assertEqual((done.returncode, done.stdout), (2, ""))
                self.assertIn(why, done.stderr)


class CompareTests(unittest.TestCase):
    """The comparison notices every kind of difference."""

    def differs(self, left, right, *options):
        with tempfile.TemporaryDirectory() as temp:
            temp = pathlib.Path(temp)
            tools = []
            for name, text in (("left", left), ("right", right)):
                tool = temp / name
                tool.write_text("#!/bin/sh\n" + text)
                tool.chmod(0o755)
                tools.append(str(tool))
            (temp / "a.ts").write_text("")
            done = subprocess.run(["python3", compare_tsc.__file__, *tools, temp, temp / "a.ts", *options],
                                  capture_output=True, text=True)
        return done.returncode, done.stdout

    def test_reports(self):
        same = "echo 'a.ts(1,1): error TS1: x'; exit 2\n"
        code, text = self.differs(same, same)
        self.assertEqual(code, 0)
        self.assertIn("1 of 1 the same, with 1 errors", text)
        for other, why in (("echo other; exit 2\n", "text: "), (same.replace("exit 2", "exit 0"), "exit 2 became 0")):
            code, text = self.differs(same, other)
            self.assertEqual(code, 1)
            self.assertIn(why, text)

    def test_stderr_is_compared_separately_even_when_the_exit_status_matches(self):
        same = "echo first >&2; echo second >&2; exit 2"
        self.assertEqual(self.differs(same, same)[0], 0)
        for changed in ("echo first >&2; exit 2", "echo first >&2; printf second >&2; exit 2",
                        "echo first >&2; echo other >&2; exit 2"):
            code, text = self.differs(same, changed)
            self.assertEqual(code, 1)
            self.assertIn("stderr: ", text)
            self.assertIn("second", text)
        # The joined text is the same but a diagnostic moved to stdout.
        self.assertEqual(self.differs(same, "echo first; echo second >&2; exit 2")[0], 1)

    def test_files(self):
        write = 'while [ "$1" != --outDir ]; do shift; done; mkdir -p "$2"; echo %s > "$2/a.js"\n'
        self.assertEqual(self.differs(write % 1, write % 1, "--emit")[0], 0)
        code, text = self.differs(write % 1, write % 2, "--emit")
        self.assertEqual(code, 1)
        self.assertIn("files: a.js", text)

    def test_builds(self):
        """A series of builds notices text, an exit status and a stale file."""
        good = 'date +%H:%M:%S\\ AM; echo "$PWD"; cat src/a.ts > a.js; echo "$PWD" > info\n'
        stale = '[ -e a.js ] || cat src/a.ts > a.js; date +%H:%M:%S\\ AM; echo "$PWD"; echo "$PWD" > info\n'
        for right, bad, why in ((good, 0, "13 of 13 runs the same"), (stale, 1, "differs: a.js"),
                                (good + "exit 3\n", 1, "exit 3")):
            with tempfile.TemporaryDirectory() as temp:
                temp = pathlib.Path(temp)
                (temp / "p/src").mkdir(parents=True)
                (temp / "p/src/a.ts").write_text("export {}")
                tools = []
                for name, text in (("left", good), ("right", right)):
                    tool = temp / name
                    tool.write_text("#!/bin/sh\n" + text)
                    tool.chmod(0o755)
                    tools.append(tool)
                done = subprocess.run(["python3", compare_build.__file__, *tools, temp, temp / "p", "--edit", "src/a.ts"],
                                      capture_output=True, text=True)
            self.assertEqual((done.returncode, done.stderr), (bad, ""))
            self.assertIn(why, done.stdout)

    def test_bundles(self):
        """Messages can change places, but not text, files or permissions."""
        start = 'for a in "$@"; do case $a in --outdir=*) out=${a#*=};; esac; done; mkdir -p "$out"; echo 1 > "$out/a.js"; '
        good = start + 'printf "red\\n\\nblue\\n\\nDone in 3ms\\n" >&2\n'
        moved = start + 'printf "blue\\n\\nred\\n\\nDone in 9ms\\n" >&2\n'
        for right, bad, why in ((moved, 0, "1 of 1"), (good.replace("blue", "green"), 1, "text: blue | green"),
                                (good.replace("echo 1", "echo 2"), 1, "files: a.js"),
                                (good + 'chmod 755 "$out/a.js"', 1, "files: a.js"), (good + "exit 3\n", 1, "exit 0 became 3")):
            with tempfile.TemporaryDirectory() as temp:
                temp = pathlib.Path(temp)
                (temp / "a.ts").write_text("")
                tools = []
                for name, text in (("left", good), ("right", right)):
                    tool = temp / name
                    tool.write_text("#!/bin/sh\n" + text)
                    tool.chmod(0o755)
                    tools.append(tool)
                done = subprocess.run(["python3", compare_bundle.__file__, *tools, temp / "a.ts"], capture_output=True, text=True)
            self.assertEqual((done.returncode, done.stderr), (bad, ""))
            self.assertIn(why, done.stdout)

    def test_race(self):
        """The race times every tool and notices one that finds other errors."""
        error = "echo 'a.ts(1,1): error TS1: x'; echo $HOW; exit 2"
        with tempfile.TemporaryDirectory() as temp:
            for name, text in (("quick", error), ("slow", "sleep 0.2; " + error), ("wrong", "echo 'error TS2: y'; exit 2")):
                (pathlib.Path(temp) / name).write_text("#!/bin/sh\n" + text + "\n")
                (pathlib.Path(temp) / name).chmod(0o755)
            for other, bad in (("slow", 0), ("wrong", 1)):
                done = subprocess.run(["python3", race.__file__, "--runs=2", "--memory", f"--tool=one=HOW=x {temp}/quick",
                                       f"--tool=two={temp}/{other}", temp], capture_output=True, text=True)
                self.assertEqual((done.returncode, done.stderr), (bad, ""))
                self.assertEqual(done.stdout.count("two disagrees with one"), bad)
                rows = {line.split()[0]: line.split() for line in done.stdout.splitlines()[-2:]}
                self.assertEqual(list(rows), ["one", "two"])
                if other == "slow":
                    self.assertGreaterEqual(float(rows["two"][2][:-1]), 0.2)


if __name__ == "__main__":
    unittest.main()
