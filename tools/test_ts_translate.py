"""Translated Go programs print what Go prints."""

import contextlib
import math
import os
import pathlib
import re
import select
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

from tools.ts import compare_build, compare_bundle, compare_tsc, race, translate

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = ROOT / "tools/ts/translate"


MISSING = """package main

import (
	"encoding/json"
	"fmt"
	"os"
	"reflect"
	"unsafe"
)

type fail struct{}

func name(m reflect.Method) string { return m.Name }

// valid has a recover for a type. That makes the translator look for panics everywhere.
func valid(s string) (ok bool) {
	defer func() { _, ok = recover().(fail) }()
	if s == "" {
		panic(fail{})
	}
	return json.Valid([]byte(s))
}

func main() {
	fmt.Println("first", valid(""))
	if len(os.Args) > 1 {
		fmt.Println("second")
		fmt.Println(len(os.Args) > 5 && reflect.DeepEqual(os.Args, os.Environ()))
		fmt.Println("never")
	}
	if len(os.Args) > 5 {
		fmt.Println(name(reflect.Method{}))
	}
	if len(os.Args) > 6 {
		file, err := os.Create("later")
		fmt.Println(file.Name(), err)
	}
	if len(os.Args) > 7 {
		one := [2]float32{1, 2}
		fmt.Println(*(*uint32)(unsafe.Pointer(&one[0])), *(*[2]uint32)(unsafe.Pointer(&one)))
	}
	fmt.Println("last")
}
"""


# The library's tzdata needs something at once, and png needs it only to read a whole picture.
STARTS = """package main

import (
	"bytes"
	"fmt"
	"image"
	_ "image/png"
	"log"
	"os"
	_ "time/tzdata"
)

func main() {
	log.New(os.Stdout, "", log.Lshortfile).Print("started") // Go would name this line.
	_, name, err := image.DecodeConfig(bytes.NewReader([]byte("\\x89PNG\\r\\n\\x1a\\n")))
	fmt.Println(name, err)
}
"""

TALKS = """package main

import (
	"bufio"
	"fmt"
	"os"
)

func reason() string {
	fmt.Print("second ")
	return "third"
}

func main() {
	if len(os.Args) > 2 {
		fmt.Print("lost")
		fmt.Fprintln(os.Stderr, os.WriteFile(os.Args[1], []byte("kept"), 0o666))
		return
	}
	if len(os.Args) > 1 {
		fmt.Print("first ")
		panic(reason())
	}
	fmt.Print("name? ")
	name, _ := bufio.NewReader(os.Stdin).ReadString('\\n')
	fmt.Print("hi ", name)
	println("careful")
	fmt.Print("more? ")
	more, err := os.Stdin.Read(make([]byte, 100000))
	at, _ := os.Stdin.Seek(0, 1)
	fmt.Println("bye", more, err, at)
	fmt.Fprintln(os.Stderr, os.WriteFile("./shared", nil, 0o664), os.WriteFile("shared", nil, 0o664),
		os.WriteFile("reused", nil, 0o600), os.Remove("./reused"), os.Mkdir("reused", 0o755))
}
"""

LEAVES = """package main

import (
	"fmt"
	"os"
)

func leave(code int) {
	defer func() { println(recover().(string)) }()
	os.Exit(code)
}

func reason() string {
	fmt.Print("second ")
	return "third"
}

func main() {
	if len(os.Args) > 2 {
		defer fmt.Print("too late")
		fmt.Print("first ")
		os.Exit(3)
	}
	if len(os.Args) > 1 {
		fmt.Print("first ")
		panic(reason())
	}
	leave(3)
	println("went on")
}
"""


def new_enough():
    if not shutil.which("go"):
        return False
    found = re.search(r"go(\d+)\.(\d+)", subprocess.run(["go", "env", "GOVERSION"], capture_output=True, text=True,
                                                        env={**os.environ, "GOTOOLCHAIN": "local"}).stdout)
    return bool(found) and (int(found[1]), int(found[2])) >= (1, 27)


def by_heading(output):
    """Split what a program prints at lines like `# map keys`, so that a failure names what went wrong."""
    return dict(part.partition("\n")[::2] for part in f"start\n{output.decode()}".split("\n# "))


@unittest.skipUnless(new_enough(), "needs Go 1.27")
class TranslateTests(unittest.TestCase):
    def check(self, name, module=SOURCE, package=None):
        package = package or f"./testdata/{name}"
        args = ["--portable"] if name == "library" and sys.platform == "darwin" else []
        variables = {**os.environ, "SLOP_EMPTY": ""}
        with tempfile.TemporaryDirectory() as temp:
            built = pathlib.Path(temp) / name
            report = translate.translate(module, package, built, heap=1 << 26, cflags=["-O0"])
            self.assertIn(" 0 problems", report)
            self.assertIn("Verified std.bounds.fits_range", report)
            self.assertIn("std.offsets", report)
            self.assertIn("Other modules use --no-verify", report)
            got = subprocess.run([built, *args], capture_output=True, timeout=60, env=variables, preexec_fn=translate.deep_stack)
        want = subprocess.run(["go", "run", package, *args], cwd=module, capture_output=True, check=True, env=variables)
        self.assertEqual(got.stderr, want.stderr)
        self.assertEqual(got.returncode, 0)
        self.assertGreater(len(want.stdout), 200)
        got, want = by_heading(got.stdout), by_heading(want.stdout)
        self.assertEqual(list(got), list(want))
        for name in want:
            with self.subTest(name):
                if name == "exp log pow" and sys.platform == "darwin":
                    # Go's ARM64 math routines and libSystem can differ by one ulp.
                    for a, b in zip(got[name].split(), want[name].split(), strict=True):
                        self.assertAlmostEqual(float(a), float(b), delta=math.ulp(float(b)))
                else:
                    self.assertEqual(got[name], want[name])

    def test_language(self):
        self.check("basics")

    def test_library(self):
        self.check("library")

    def test_bytes(self):
        """Bytes sit eight to a word, and copies can start anywhere in one."""
        self.check("bytes")

    def test_wholes(self):
        """Arrays, structs and values in interfaces are copied and compared by what they hold."""
        self.check("whole")

    def test_order(self):
        """Calls run once and in Go's order, and each round of a loop has its own variables. Names, types,
        errors and numbers that once went wrong are here too."""
        self.check("order")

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
        inner = "[0 1 2] true" if sys.platform == "linux" else "[  ] false"
        self.assertEqual(got.stdout.splitlines(), [
            "order true 3 40 2 0a|41 2 1ab|42 2 2abb", "40 1 true", "none true 0 ", "empty true 2 |", "panic false 3 ||",
            "print false 1 ", "write false 1 ", "true", f"nested true 2 {inner} 0|[  ] false 10", "again true 2 ab|abab", "true 400000 3"])

    @unittest.skipUnless(sys.platform == "linux", "copies can only share memory on Linux")
    def test_shared(self):
        """Copies build one result together, and a failed one leaves nothing behind."""
        with tempfile.TemporaryDirectory() as temp:
            built = pathlib.Path(temp) / "shared"
            translate.translate(SOURCE / "testdata/shared", ".", built, heap=1 << 27, cflags=["-O1"])
            for turn in range(3):
                got = subprocess.run([built], cwd=temp, capture_output=True, text=True, timeout=60, preexec_fn=translate.deep_stack)
                self.assertEqual((got.returncode, got.stderr), (0, ""))
                first = "first true 16740 true 1 1 [0]"
                self.assertEqual(got.stdout.splitlines(), [
                    *(f"copy {i} after a new text 100" for i in range(4)), "before true 120",
                    first, first, "panics false true", "prints false true", "reads outside false true",
                    "fills the heap false true", first, "again true 2511 true 1 1 [0]", first,
                    "no log false", "numbers true 2000 true", "nested false",
                    "fails false false true", "many true 999000"])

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
        """A program without room stops with a clear message, and so does one that Go would stop."""
        with tempfile.TemporaryDirectory() as temp:
            built = pathlib.Path(temp) / "limits"
            result = subprocess.run([sys.executable, "-I", "-S", translate.__file__, SOURCE, "./testdata/limits",
                                     "-o", built, "--heap", str(1 << 20), "--stack", "50000", "--cflags=-O0"],
                                    capture_output=True, text=True, timeout=90)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Verified std.bounds.fits_range", result.stdout)
            self.assertIn("std.offsets", result.stdout)
            for args, why in ((["deep"], "stack overflow"), ([], "translated heap exhausted. Rebuild with a larger --heap"),
                              (["nil"], "nil pointer to an array"), (["index"], "index out of range"), (["empty"], "index out of range"),
                              (["inside"], "unsafe pointer into the middle of a word"),
                              (["compare"], "an interface holds a type that has no =="),
                              (["key"], "an interface holds a type that has no =="),
                              (["shift"], "negative shift amount"), (["text"], "unsafe.String: len out of range"),
                              (["target"], "errors: *target must be interface or implement error"),
                              (["unlock"], "sync: unlock of unlocked mutex"), (["reader"], "sync: RUnlock of unlocked RWMutex"),
                              (["writer"], "sync: Unlock of unlocked RWMutex"), (["done"], "sync: negative WaitGroup counter"),
                              (["panic"], "Slop runtime error: panic"), (["start"], "Slop runtime error: panic"),
                              (["go"], "Slop runtime error: panic"), (["words"], "nobody listens"), (["exit"], "")):
                with self.subTest(args=args):
                    done = subprocess.run([built, *args], capture_output=True, text=True, timeout=60, preexec_fn=translate.deep_stack)
                    self.assertEqual((done.returncode, done.stdout), (2 if why else 255, ""))
                    self.assertIn(why, done.stderr)
            done = subprocess.run([built, "reuse"], capture_output=True, text=True, timeout=60, preexec_fn=translate.deep_stack)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "yes\n", ""))

    @contextlib.contextmanager
    def small(self, program):
        """Translate a program of one file. Gives the translator's report and the path of the result."""
        with tempfile.TemporaryDirectory() as temp:
            temp = pathlib.Path(temp)
            (temp / "go.mod").write_text("module trial\n\ngo 1.27\n")
            (temp / "main.go").write_text(program)
            yield translate.translate(temp, ".", temp / "trial", heap=1 << 20, cflags=["-O0"]), temp / "trial"

    def with_problems(self, program):
        """Run a program that needs something the translator lacks, without and with an argument."""
        with self.small(program) as (report, trial):
            return report, *(subprocess.run([trial, *args], capture_output=True, text=True, timeout=60, preexec_fn=translate.deep_stack)
                             for args in ([], ["more"]))

    def test_untranslated(self):
        """Code that can't be translated is reported, and only stops a program that gets there."""
        report, fine, stopped = self.with_problems(MISSING)
        self.assertEqual((fine.returncode, fine.stdout, fine.stderr), (0, "first true\nlast\n", ""))
        self.assertEqual((stopped.returncode, stopped.stdout), (2, "first true\nsecond\n"))
        self.assertIn("untranslated code at main.go:28", stopped.stderr)
        self.assertIn(" 7 problems", report)
        for line in ("main.go:28:35: no reflect.DeepEqual", "main.go:32:20: no such type", "main.go:13:6: no such type", "main.go:35:16: no os.Create", "encoding/json.Valid",
                     "main.go:40:26: the bits of a float32", "main.go:40:66: the bits of a float32"):
            self.assertIn(line, report)

    def test_left_out(self):
        """A package of Go's library starts without an init function that would stop the program."""
        report, ran, _ = self.with_problems(STARTS)
        self.assertEqual((ran.returncode, ran.stdout, ran.stderr), (0, "???:0: started\npng unexpected EOF\n", ""))
        self.assertIn("time/tzdata starts without this init function", report)
        self.assertNotIn("png starts without", report)

    def test_conversation(self):
        """A question shows up before the program waits for the answer, and its output stays in order."""
        with self.small(TALKS) as (_, trial):
            talk = subprocess.Popen([trial], cwd=trial.parent, umask=0o022, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, preexec_fn=translate.deep_stack)
            try:
                self.assertTrue(select.select([talk.stdout], [], [], 30)[0], "nothing to read")
                self.assertEqual(os.read(talk.stdout.fileno(), 100), b"name? ")
                talk.stdin.write(b"Ada\n")
                talk.stdin.flush()
                heard = b""
                while not heard.endswith(b"more? "):
                    self.assertTrue(select.select([talk.stdout], [], [], 30)[0], heard)
                    heard += os.read(talk.stdout.fileno(), 100)
                self.assertEqual(heard, b"hi Ada\ncareful\nmore? ")
                self.assertEqual(talk.communicate(b"five\n", timeout=60)[0], b"bye 5 <nil> 0\n<nil> <nil> <nil> <nil> <nil>\n")
                self.assertEqual(talk.returncode, 0)
            finally:
                talk.kill()
            # Files get their permissions when the program ends.
            self.assertEqual([(trial.parent / name).stat().st_mode & 0o777 for name in ("shared", "reused")], [0o644, 0o755])
            # A file fills all the room there is, even without a name, like a shell's <<EOF. The first 4096 bytes went to the bufio.Reader.
            with tempfile.TemporaryFile() as answers:
                answers.write(b"Ada\n" + bytes(200000))
                answers.seek(0)
                done = subprocess.run([trial], cwd=trial.parent, stdin=answers, capture_output=True, timeout=60, preexec_fn=translate.deep_stack)
            self.assertEqual(done.stdout, b"name? hi Ada\nmore? bye 100000 <nil> 104096\n")
            # Darwin duplicates the open descriptor. Linux reopens and truncates it.
            with open(trial.parent / "log", "ab+") as log:
                log.write(b"lost ")
                log.flush()
                done = subprocess.run([trial, "/dev/stdout", "write"], stdout=log, stderr=subprocess.PIPE, timeout=60, preexec_fn=translate.deep_stack)
                log.seek(0)
                expected = b"lost lostkept" if sys.platform == "darwin" else b"kept"
                self.assertEqual((log.read(), done.stderr), (expected, b"<nil>\n"))
            self.panics_in_order(trial)

    def test_exit(self):
        """Nothing recovers from os.Exit. In main it gives any status, and elsewhere it stops the program."""
        with self.small(LEAVES) as (_, trial):
            done = subprocess.run([trial], capture_output=True, text=True, timeout=60, preexec_fn=translate.deep_stack)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (2, "", "Slop runtime error: os.Exit only works in main\n"))
            self.panics_in_order(trial)
            done = subprocess.run([trial, "in", "main"], capture_output=True, text=True, timeout=60, preexec_fn=translate.deep_stack)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (3, "first ", ""))

    def panics_in_order(self, trial):
        """The reason for a panic comes after everything that was printed before it. A program with a recover takes another way there."""
        done = subprocess.run([trial, "panic"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60, preexec_fn=translate.deep_stack)
        self.assertEqual((done.returncode, done.stdout), (2, "first second Slop runtime error: third\n"))

    def test_names(self):
        """A Go function never takes the name of one that Slop provides."""
        provided = re.search(r"\nfn prelude\(.*?\n}\n", (ROOT / "compiler/compile.slop").read_text(), re.S)[0]
        names = {name for line in re.findall(r'\b(?:service|native)\(.*,"([\w ]+)"\)', provided) for name in line.split()}
        self.assertGreater(len(names), 100)
        used = re.findall(r"^use [\w.]+\.\{(.*)\}$", (SOURCE / "runtime.slop").read_text(), re.M)
        self.assertGreater(len(used), 3)
        names.update(name for line in used for name in line.split(","))
        avoided = " ".join(re.findall(r"const (?:reservedWords|primitives) = `(.*?)`", (SOURCE / "ctx.go").read_text(), re.S))
        self.assertEqual(names - set(avoided.split()), set())


class FrameTests(unittest.TestCase):
    def test_a_frame_that_could_skip_the_reserve_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            temp = pathlib.Path(temp)
            with self.assertRaisesRegex(ValueError, "did not report its stack frames"):
                translate.check_frames(temp)
            for size, kind, why in ((262144, "static", None), (262145, "static", "frame of f takes 262145 bytes"),
                                    (64, "dynamic,bounded", None), (64, "dynamic", "frame of f takes 64 bytes .dynamic.")):
                (temp / "one.su").write_text(f"one.c:1:main\t8\tstatic\none.c:2:f\t{size}\t{kind}\n")
                if why:
                    with self.assertRaisesRegex(ValueError, why):
                        translate.check_frames(temp)
                else:
                    translate.check_frames(temp)
                    self.assertEqual(list(temp.iterdir()), [])


@unittest.skipUnless(shutil.which("patch"), "needs patch")
class PatchTests(unittest.TestCase):
    CHANGE = "Why it changes.\n\n--- a/x/one.go\n+++ b/x/one.go\n@@ -1,3 +1,3 @@\n package x\n \n-var n = 1\n+var n = 2\n"

    def test_a_patch_changes_only_the_copy(self):
        with tempfile.TemporaryDirectory() as temp:
            temp = pathlib.Path(temp)
            (temp / "source/x").mkdir(parents=True)
            source, change = temp / "source/x/one.go", temp / "change.patch"
            source.write_text("package x\n\nvar n = 1\n")
            change.write_text(self.CHANGE)
            copy = translate.patched(temp / "source", change, temp / "copy")
            self.assertEqual((copy / "x/one.go").read_text(), "package x\n\nvar n = 2\n")
            self.assertEqual(source.read_text(), "package x\n\nvar n = 1\n")
            # A line near the change differs, so the patch was made for another version.
            source.write_text("package y\n\nvar n = 1\n")
            with self.assertRaisesRegex(ValueError, "change.patch doesn't fit this source.*--unpatched"):
                translate.patched(temp / "source", change, temp / "other")

    def test_each_patch_names_files_in_the_source_only(self):
        for patch in set(translate.PATCHES.values()):
            changed = re.findall(r"^\+\+\+ (\S+)", patch.read_text(), re.M)
            self.assertGreater(len(changed), 0)
            for name in changed:
                with self.subTest(patch=patch.name, name=name):
                    self.assertRegex(name, r"^b/internal/[a-z_/]+\.go$")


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
                memory = ["--memory"] if sys.platform == "linux" else []
                done = subprocess.run(["python3", race.__file__, "--runs=2", *memory, f"--tool=one=HOW=x {temp}/quick",
                                       f"--tool=two={temp}/{other}", temp], capture_output=True, text=True)
                self.assertEqual((done.returncode, done.stderr), (bad, ""))
                self.assertEqual(done.stdout.count("two disagrees with one"), bad)
                rows = {line.split()[0]: line.split() for line in done.stdout.splitlines()[-2:]}
                self.assertEqual(list(rows), ["one", "two"])
                if other == "slow":
                    self.assertGreaterEqual(float(rows["two"][2][:-1]), 0.2)


if __name__ == "__main__":
    unittest.main()
