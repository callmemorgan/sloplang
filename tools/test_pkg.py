"""slop pkg writes locks that the compiler accepts, and finds everything that it refuses."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from bootstrap.test_packages import digest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import pkg  # noqa: E402

COMPILER = Path(shutil.which(os.environ.get("SLOPC", str(ROOT / "build/slopc")))).resolve()
FILES = {
    "util/bits.slop": "pub type Bits = {n:usize,on:Bool}\n// How many bits there are.\npub fn number()->usize !{} ensures out==42 = 42\n"
                      "pub fn bits(n:usize)->Bits !{} = Bits(n,true)\n",
    "pkg/local.slop": "pub fn twice(n:usize)->usize !{} = n+%n\n",
    "pkg/calc.slop": "use util.bits.{Bits,number,bits}\nuse local.{twice}\npub type Point = {x:usize,y:u8}\n"
                     "pub fn answer()->usize !{} ensures out==42 = number()\npub fn origin()->Point !{} = Point(0,0)\n"
                     "pub fn wrapped(n:usize)->Bits !{} = bits(twice(n))\n",
    "proj/main.slop": "use math.calc.{answer}\nfn main()->Unit !{io} = print_num(answer())\n",
}


def relock(work):
    """Lock util for the package in pkg, and then that package as math for the project."""
    for folder, name, package in (("pkg", "util", "util"), ("proj", "math", "pkg")):
        (work / folder / "slop.packages").write_text(f"{name} ../{package} {digest(work / package)}\n")


def project(work, files=None):
    """A project that locks a package, which locks another one."""
    for name, text in {**FILES, **(files or {})}.items():
        path = work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    relock(work)
    return work / "proj"


class PkgTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="slop pkg "))).resolve()
        self.proj = project(self.work)
        self.lock, self.nested = self.proj / "slop.packages", self.work / "pkg/slop.packages"
        self.env = dict(os.environ, SLOPC=str(COMPILER), PYTHON=sys.executable)

    def slop(self, *args, status=0, cwd=None):
        done = subprocess.run([ROOT / "slop", *args], cwd=cwd or self.proj, env=self.env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, status, (args, done.stdout, done.stderr))
        self.assertNotIn("Traceback", done.stderr)
        if status == 0:
            return done.stdout
        self.assertEqual(done.stdout, "")
        return done.stderr

    def compiles(self):
        return self.slop("check", "--no-verify", "main.slop")

    def refused(self):
        """What the compiler and the reader say about the project, by code. They have to agree."""
        done = subprocess.run([COMPILER, "--json", "--no-verify", "--file", self.proj / "main.slop"], capture_output=True)
        found = json.loads(done.stderr)["code"] if done.returncode else None
        try:
            pkg.Locks(self.proj)
            mine = None
        except pkg.Refused as problem:
            mine = problem.code
            self.assertIn(b"slop.packages", os.fsencode(problem.file))
        self.assertEqual(mine, found)
        return found

    def test_words_match_the_compiler(self):
        source = (ROOT / "compiler/tokenizer.slop").read_text()
        body = source[source.index("fn keyword("):source.index("fn word(")]
        self.assertEqual({word.encode() for word in re.findall(r'w=="(\w+)"', body)}, pkg.KEYWORDS)

    def test_digest(self):
        for folder in ("util", "pkg"):
            self.assertEqual(self.slop("pkg", "digest", f"../{folder}"), digest(self.work / folder) + "\n")
            locks = pkg.Locks(self.proj)
            self.assertEqual({package.digest for package in locks.packages.values()}, {digest(self.work / "util"), digest(self.work / "pkg")})
        self.assertIn("without symlinks", self.slop("pkg", "digest", "../nowhere", status=1))
        self.nested.write_text("fn x\n")
        self.assertIn("identifier", self.slop("pkg", "digest", "../pkg", status=1))
        self.slop("pkg", "digest", status=2)
        self.env["SLOPC"] = "/no/such/compiler"
        self.assertIn("set SLOPC", self.slop("pkg", "digest", "../util", status=2))

    def test_lock_starts_a_manifest_and_keeps_everything_else_in_it(self):
        self.lock.unlink()
        self.assertIn("Added math ../pkg ", self.slop("pkg", "lock", "math", "../pkg/"))
        self.assertEqual(self.lock.read_text(), f"math ../pkg {digest(self.work / 'pkg')}\n")
        self.compiles()
        self.assertIn("Kept", self.slop("pkg", "lock", "math", "../pkg"))
        # Comments, order, spaces and line ends are somebody's.
        vendor = self.proj / "vendor/one"
        vendor.mkdir(parents=True)
        (vendor / "a.slop").write_text("pub fn a()->usize = 1\n")
        stale = "0" * 64
        self.lock.write_bytes(f"# Ours\r\n  math \t../old  {stale}\t\r\n\r\n# Theirs\r\nz ../z {stale}".encode())
        self.lock.chmod(0o640)
        before = self.lock.read_bytes().decode()
        done = subprocess.run([ROOT / "slop", "pkg", "lock", "math", "../pkg"], cwd=self.proj, env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("still wrong: slop.packages:5: z:", done.stderr)
        after = before.replace(f"../old  {stale}", f"../pkg  {digest(self.work / 'pkg')}")
        self.assertEqual(self.lock.read_bytes().decode(), after)
        self.assertEqual(self.lock.stat().st_mode & 0o777, 0o640)
        self.lock.write_bytes(after[:after.index("z ../z")].encode())
        self.slop("pkg", "lock", "one", "./vendor/one", "--root", self.proj, cwd=self.work)
        self.assertEqual(self.lock.read_bytes().decode(), after[:after.index("z ../z")] + f"one vendor/one {digest(vendor)}\r\n")
        self.compiles()
        self.slop("pkg", "lock", "util", "../util", "--manifest", "../pkg/slop.packages")
        self.assertEqual(sorted(os.listdir(self.proj)), ["main.slop", "slop.packages", "vendor"])

    def test_lock_changes_nothing_after_a_mistake(self):
        before = self.lock.read_bytes()
        link = self.work / "link"
        link.symlink_to(self.work / "util")
        for args, words in (
                (("std", "../util"), "identifier"), (("fn", "../util"), "identifier"), (("a-b", "../util"), "identifier"), (("", "../util"), "identifier"),
                (("other", "/tmp"), "../ and"), (("other", "../../x"), "../ and"), (("other", "../x/../util"), "../ and"), (("other", "../a b"), "without spaces"),
                (("other", "../link"), "symlinks"), (("other", "../missing"), "symlinks"), (("other", "../proj"), "project directory"),
                (("other", "../pkg"), "overlaps math"), (("other", "../util"), "overlaps util")):
            with self.subTest(args=args):
                self.assertIn(words, self.slop("pkg", "lock", *args, status=1))
                self.assertEqual(self.lock.read_bytes(), before)
        self.assertIn("slop.packages", self.slop("pkg", "lock", "util", "../util", "--manifest", "other.txt", status=2))
        self.slop("pkg", "lock", "util", "../util", "--manifest", "slop.packages", "--root", ".", status=2)
        self.slop("pkg", "lock", "util", "../util", "--root", "nowhere", status=2)
        # A source that is a link, a lock below that doesn't hold, and a cycle.
        bad = self.work / "util/bad.slop"
        bad.symlink_to(self.work / "util/bits.slop")
        self.assertIn("bad.slop", self.slop("pkg", "lock", "math", "../pkg", status=1))
        bad.unlink()
        bad.write_text("// new\n")
        error = self.slop("pkg", "lock", "math", "../pkg", status=1)
        self.assertIn(f"pkg/slop.packages:1: util: expected SHA-256", error)
        bad.unlink()
        (self.work / "util/slop.packages").write_text(f"math ../pkg {'0' * 64}\n")
        self.nested.write_text(f"util ../util {digest(self.work / 'util')}\n")
        self.assertIn("math -> util -> math", self.slop("pkg", "lock", "math", "../pkg", status=1))
        self.assertEqual(self.lock.read_bytes(), before)
        # Nothing is written through a link, or in place of one.
        saved = self.lock.rename(self.work / "saved")
        self.lock.symlink_to(saved)
        self.assertIn("without symlinks", self.slop("pkg", "lock", "util", "../util", status=1))
        self.assertTrue(self.lock.is_symlink())
        self.assertEqual(saved.read_bytes(), before)
        self.assertEqual(sorted(os.listdir(self.proj)), ["main.slop", "slop.packages"])

    def test_lock_never_overwrites_a_newer_manifest(self):
        for before, now in ((b"old\n", b"new\n"), (None, b"new\n"), (b"old\n", None)):
            with self.subTest(before=before, now=now):
                self.lock.unlink(missing_ok=True)
                if now is not None:
                    self.lock.write_bytes(now)
                if before is not None and now is None:
                    with self.assertRaises((pkg.Refused, FileNotFoundError)):
                        pkg.store(str(self.lock), before, b"mine\n")
                    self.assertFalse(self.lock.exists())
                    continue
                with self.assertRaises(pkg.Refused) as error:
                    pkg.store(str(self.lock), before, b"mine\n")
                self.assertEqual(error.exception.code, "stale")
                self.assertEqual(self.lock.read_bytes(), now)
        self.assertEqual(sorted(os.listdir(self.proj)), ["main.slop"])

    def test_check_names_every_problem_and_how_to_accept_a_change(self):
        text = self.slop("pkg", "check")
        self.assertIn("math  ../pkg\nutil  ../util  (from math)\n2 packages match their locks.\n", text)
        self.assertIn("2 packages", self.slop("pkg", "check", "proj", cwd=self.work))
        extra = self.work / "util/deep/extra.slop"
        extra.parent.mkdir()
        extra.write_text("// new\n")
        calc = self.work / "pkg/calc.slop"
        calc.write_text(calc.read_text() + "// changed\n")
        error = self.slop("pkg", "check", status=1)
        for folder, manifest in (("util", "../pkg/slop.packages:1: util"), ("pkg", "slop.packages:1: math")):
            self.assertRegex(error, rf"{re.escape(manifest)}: expected SHA-256 [0-9a-f]{{64}}, actual {digest(self.work / folder)}")
        # Follow the advice until nothing is left.
        for _ in range(3):
            first = re.search(r"^  slop (pkg lock .*)$", error, re.M)[1].split()
            self.slop(*first)
            done = subprocess.run([ROOT / "slop", "pkg", "check"], cwd=self.proj, env=self.env, capture_output=True, text=True)
            error = done.stderr
            if not done.returncode:
                break
        self.assertEqual((error, done.returncode), ("", 0))
        self.compiles()
        extra.unlink()
        self.assertIn("util: expected", self.slop("pkg", "check", status=1))
        extra.symlink_to(calc)
        self.assertIn("extra.slop", self.slop("pkg", "check", status=1))
        extra.unlink()
        shutil.rmtree(self.work / "util")
        self.assertIn("util: expected a package directory", self.slop("pkg", "check", status=1))
        self.lock.unlink()
        self.assertIn("has no slop.packages", self.slop("pkg", "check", status=2))
        self.lock.symlink_to(self.nested)
        self.assertIn("without symlinks", self.slop("pkg", "check", status=1))

    def test_the_reader_agrees_with_the_compiler(self):
        """Break a project in many ways. Both have to say the same about each."""
        self.assertIsNone(self.refused())
        good, util, pkg_digest = self.lock.read_text(), digest(self.work / "util"), digest(self.work / "pkg")
        row = f"util ../util {util}\n"
        for text, code in (
                (good + row, None), (row + good, None), (f"#\t{row}\r{good}\r\r  ", None), ("", None), ("# only\n", None),
                (good * 2, "package_name"), (good.replace("math", "std"), "package_name"), (good.replace("math", "type"), "package_name"),
                (good.replace("math", "mäth"), "package_name"), (good.replace(" ", "\x0b"), "package_name"), (good.strip() + " x", "package_manifest"),
                (good.upper().replace("MATH", "math"), "package_manifest"), ("math\n", "package_manifest"), ("math ../pkg\n", "package_manifest"),
                (good + "\0", "package_manifest"), (good.replace("../pkg", "../pkg/"), "package_path"), (good.replace("../pkg", "./pkg"), "package_path"),
                (good.replace("../pkg", "..\\pkg"), "package_path"), (good.replace("../pkg", ".."), "package_path"), (good.replace("../pkg", "../proj"), "package_conflict"),
                (good.replace("../pkg", "nowhere"), "package_root"), (good.replace("math", "main.slop"), "package_name"),
                (good.replace(pkg_digest, util), "package_digest"), (good + row.replace(util, pkg_digest), "package_conflict"),
                (good + row.replace("../util", "../pkg"), "package_conflict"), (f"{good}bits ../util {util}\n", "package_conflict"),
                (f"math ../util {util}\nutil ../pkg {pkg_digest}\n", "package_cycle")):
            with self.subTest(text=text):
                if text in ("", "# only\n"):
                    (self.proj / "main.slop").write_text("fn main()->Unit = ()\n")
                else:
                    (self.proj / "main.slop").write_text(FILES["proj/main.slop"])
                self.lock.write_bytes(text.encode())
                self.assertEqual(self.refused(), code)
        self.lock.write_bytes(b"#\xff\n" + good.encode())
        self.assertEqual(self.refused(), "package_manifest")
        self.lock.write_text(good)
        source = self.work / "util/x.slop"
        for make, code in ((lambda: source.mkdir(), None), (lambda: source.symlink_to(self.work), "package_source"), (lambda: os.mkfifo(source), "package_source"),
                           (lambda: source.write_bytes(b"\0"), "package_source"), (lambda: source.write_bytes(b""), "package_digest"),
                           (lambda: (self.work / "util/linked").symlink_to(self.work / "pkg"), None), (lambda: (self.work / "util/.hidden.slop").write_text(""), "package_digest"),
                           (lambda: (self.proj / "util").mkdir(), "package_conflict")):
            make()
            with self.subTest(code=code):
                self.assertEqual(self.refused(), code)
            if source.is_dir() and not source.is_symlink():
                source.rmdir()
            else:
                source.unlink(missing_ok=True)
        (self.work / "util/.hidden.slop").unlink()
        (self.proj / "util").rmdir()
        (self.work / "pkg/util").mkdir()
        self.assertEqual(self.refused(), "package_conflict")

    def test_help_and_completions(self):
        self.assertIn("pkg", self.slop("--help"))
        for args in (("pkg", "--help"), ("pkg", "lock", "--help"), ("pkg", "check", "--help"), ("pkg", "digest", "--help")):
            self.assertTrue(self.slop(*args).startswith("usage: slop pkg"))
        for shell in ("bash", "zsh", "fish"):
            line, = (line for line in self.slop("completions", shell).splitlines() if re.search(r"^ *pkg\)|seen_subcommand_from pkg'", line))
            for word in ("digest", "lock", "check", "--root", "--manifest"):
                self.assertIn(word, line)
        self.slop("pkg", status=2)
        self.slop("pkg", "unlock", status=2)


if __name__ == "__main__":
    unittest.main()
