import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
COMPILER = Path(shutil.which(os.environ.get("SLOPC", str(ROOT / "build/slopc")))).resolve()
MATH = "// Twice a number.\npub fn double(x:usize)->usize = x+x\npub fn half(x:usize)->usize = x/2\n"
MAIN = "use lib.math.{double,half}\ntype Reply = Yes(usize) | No\nfn pick(r:Reply)->usize = match r {\n  Yes(n) => double(n),\n  No => half(1)\n}\nfn main()->Unit = print_num(pick(Yes(2)))\n"
DOUBLE, PICK = ("lib/math.slop\n  2: pub fn double(x:usize)->usize", "main.slop:3-6 ")


class FocusNamesTests(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.outside = Path(folder.name).resolve()
        self.work = self.outside / "project"
        self.write({"lib/math.slop": MATH, "main.slop": MAIN, "tests.tsv": "four\tmain.slop\t\t4\\n\t\t0\n"})

    def write(self, files):
        for name, text in files.items():
            path = self.work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    def run_tool(self, *arguments, folder=None, **env):
        return subprocess.run([ROOT / "slop", "focus", *arguments], cwd=folder or self.work, capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL,
                              env={**os.environ, "SLOPC": str(COMPILER), "PYTHON": sys.executable, **env})

    def focus(self, *arguments, **more):
        done = self.run_tool(*arguments, **more)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout

    def problem(self, code, *arguments, **more):
        done = self.run_tool(*arguments, **more)
        self.assertEqual((done.returncode, done.stdout), (code, ""))
        return done.stderr

    def test_names_from_anywhere(self):
        text = self.focus("pick", "lib.math.half")
        self.assertIn(PICK, text)
        self.assertIn("lib/math.slop:3-3 ", text)
        self.assertIn("What these use:\nmain.slop\n  2: type Reply = Yes(usize) | No\n" + DOUBLE, text)
        self.assertIn("Also in main.slop:\n  use lib.math.{double,half}\n", text)
        self.assertEqual(self.focus("pick"), self.focus("main.slop.pick"))
        self.assertIn("Used by:\n  main.slop:7:4: main calls it", self.focus("pick", "--callers"))
        self.assertNotIn("Also in", self.focus("pick", "--no-context"))
        self.assertIn("The tests reach all of its branches.", self.focus("double", "--suite", "tests.tsv"))
        self.assertIn("No test reaches:\n  5:3 No (never matched)", self.focus("pick", "--suite", "tests.tsv"))
        self.assertIn("nope: nothing in this project or the standard library declares nope", self.focus("pick", "nope"))
        found = json.loads(self.focus("pick", "double", "--json"))
        self.assertEqual([(row["name"], row["file"]) for row in found["symbols"]], [("pick", "main.slop"), ("double", "lib/math.slop")])

    def test_signature_preview_keeps_contracts_and_checks_callers(self):
        path = self.work / "main.slop"
        before = b"// x\r\npub fn f(n:u8)->u8 !{}\r\n  ensures out==n\r\n= n\r\nfn main()->Unit = print_num(widen(f(2)))\r\n"
        path.write_bytes(before)
        options = ("f", "--file", "main.slop", "--no-verify", "--signature")
        proposed = "fn f(n:u8)->u8"
        result = json.loads(self.focus(*options, proposed, "--json"))
        edit, = result["edits"]
        after = before.replace(b" !{}", b"")
        self.assertEqual(before[:edit["start"]] + edit["text"].encode() + before[edit["end"]:], after)
        self.assertEqual(self.focus(*options, proposed, "--preview"), after.decode().replace("\r\n", "\n"))
        for signature in ("fn f(n:u8)->Bool", "fn f(n m:u8)->u8", "fn g(n:u8)->u8",
                          "fn f(n:u8)->u8 = 0\nfn extra(n:u8)->u8", "fn f(n:u8)->u8 ensures out==0"):
            self.problem(1, *options, signature, "--save")
            self.assertEqual(path.read_bytes(), before)
        path.chmod(0o640)
        self.focus(*options, proposed, "--against", result["revision"], "--save")
        self.assertEqual(path.read_bytes(), after)
        self.assertEqual(path.stat().st_mode & 0o777, 0o640)

    def test_save_rechecks_revision_and_never_writes_a_failed_edit(self):
        path = self.work / "main.slop"
        args = ("pick", "--file", "main.slop")
        key = json.loads(self.focus(*args, "--json"))["revision"]
        self.write({"lib/math.slop": MATH + "// changed\n"})
        stale = self.problem(1, *args, "--against", key, "--body", "1", "--save", "--json")
        self.assertEqual(json.loads(stale)["code"], "stale_context")
        self.problem(1, *args, "--body", "false", "--save")
        self.problem(2, *args, "--body", "1", "--save", "--preview")
        self.assertEqual(path.read_text(), MAIN)
        data = json.loads(self.focus(*args, "--replace", "half(1)", "42", "--save", "--json"))
        self.assertEqual(data["saved"], [str(path)])
        self.assertEqual(path.read_text(), MAIN.replace("half(1)", "42"))
        self.assertFalse(list(self.work.glob(".slop-focus-*")))

    def test_library_signature_does_not_add_main_or_save_an_unchecked_body(self):
        path = self.work / "lib/math.slop"
        args = ("half", "--file", str(path), "--signature", "fn half(x:usize)->usize !{}")
        self.focus(*args, "--save")
        self.assertEqual(path.read_text(), MATH.replace("half(x:usize)->usize", "half(x:usize)->usize !{}"))
        generic = "pub fn f[T:Copy](x:T)->T = x\n"
        path.write_text(generic)
        args = ("f", "--file", str(path), "--signature", "fn f[T:Copy](x:T)->usize")
        self.assertFalse(json.loads(self.focus(*args, "--json"))["body_checked"])
        self.problem(1, *args, "--save")
        self.assertEqual(path.read_text(), generic)

    def test_dependency_changed_after_preview_cancels_save(self):
        compiler = self.outside / "compiler"
        compiler.write_text(f'''#!/bin/sh
"{COMPILER}" "$@" || exit $?
case "$*" in *--preview*) echo "// changed" >> lib/math.slop ;; esac
''')
        compiler.chmod(0o755)
        message = self.problem(1, "pick", "--file", "main.slop", "--body", "0", "--save", "--json", SLOPC=str(compiler))
        self.assertEqual(json.loads(message)["code"], "stale_context")
        self.assertEqual((self.work / "main.slop").read_text(), MAIN)
        self.assertFalse(list(self.work.glob(".slop-focus-*")))

    def test_save_only_after_a_successful_proof(self):
        path = self.work / "main.slop"
        source = "fn f(n:u8)->u8 ensures out==n = n\nfn main()->Unit = ()\n"
        path.write_text(source)
        args = ("f", "--file", "main.slop", "--prove", "--save", "--body")
        self.problem(1, *args, "0")
        self.assertEqual(path.read_text(), source)
        self.focus(*args, "n+0")
        self.assertEqual(path.read_text(), source.replace("= n\n", "= n+0\n"))

    def test_save_forwards_proof_cache_stats_and_outcomes(self):
        path = self.work / "main.slop"
        path.write_text("fn f(n:u8)->u8 ensures out==n = n\nfn main()->Unit = ()\n")
        cache = self.outside / "proof cache"
        args = ("f", "--file", path, "--body", "n+0", "--prove", "--cache-dir", cache, "--cache-stats", "--save")
        done = self.run_tool(*args, "--outcomes", "--json", SLOP_CACHE_MAX_GB="1")
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout)
        self.assertEqual(result["saved"], [str(path)])
        self.assertEqual(result["outcomes"][0]["status"], "unique")
        self.assertIn("= n+0\n", path.read_text())
        stats = json.loads(done.stderr)
        self.assertEqual(stats["checked"], 2)
        self.assertTrue(stats["stored"], stats)
        self.assertTrue(cache.is_dir())
        again = self.run_tool(*args, SLOP_CACHE_MAX_GB="1")
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("Saved", again.stdout)
        self.assertEqual(json.loads(again.stderr)["reused"], 2)

    def test_save_rejects_incompatible_proof_options_before_reading_source(self):
        for flags, message in (
            (("--add-case", "New", "--prove"), "--add-case cannot be combined with --prove"),
            (("--body", "0", "--prove", "--outcomes"), "--outcomes requires --json"),
            (("--body", "0", "--cache-dir", "cache"), "require --prove"),
            (("--body", "0", "--cache-stats"), "require --prove"),
        ):
            with self.subTest(flags=flags):
                error = self.problem(2, "f", "--file", "missing.slop", "--save", *flags)
                self.assertIn(message, error)

    def test_save_multi_file_case_and_refuse_linked_files(self):
        source = "use model.{Choice}\nfn pick(c:Choice)->usize = match c { One => 1 }\nfn main()->Unit = print_num(pick(One))\n"
        self.write({"model.slop": "pub type Choice = One\n", "main.slop": source})
        args = ("Choice", "--file", "main.slop", "--add-case", "Two", "--arm", "2", "--save")
        linked = self.work / "linked"
        linked.hardlink_to(self.work / "model.slop")
        self.problem(1, *args)
        self.assertEqual((self.work / "main.slop").read_text(), source)
        self.assertEqual(linked.read_text(), "pub type Choice = One\n")
        linked.unlink()
        result = json.loads(self.focus(*args, "--json"))
        self.assertEqual([Path(p).name for p in result["saved"]], ["main.slop", "model.slop"])
        self.assertIn("Two => 2", (self.work / "main.slop").read_text())
        self.assertIn("One | Two", (self.work / "model.slop").read_text())

    def test_folders(self):
        lib = self.work / "lib"
        self.assertIn("math.slop:3-3 ", self.focus("half", folder=lib))
        self.assertIn("nothing in this project", self.problem(1, "Reply", folder=lib))
        self.assertIn(PICK, self.focus("pick", "--root", "..", folder=lib))
        self.assertIn(PICK, self.focus("pick", "half", "--root", "..", "--file", "../main.slop", folder=lib))
        self.assertIn("lib/math.slop:3-3 ", self.focus("half", "double", "--file", "math.slop"))
        self.assertIn("is outside the root", self.problem(1, "pick", "half", "--file", "../main.slop", "--root", ".", folder=lib))
        # Like the compiler, find the project of a file that's somewhere else.
        text = self.focus("pick", "half", "--file", "../main.slop", folder=lib)
        self.assertIn(PICK, text)
        self.assertIn("nothing in main.slop declares half", text)
        # The path of a compiler starts in the current folder too.
        os.symlink(ROOT, self.work / "slop")
        self.assertIn("main calls it", self.focus("pick", "--root", "..", "--callers", folder=lib, SLOPC="../slop/build/slopc"))
        self.assertIn("--root needs a folder", self.problem(2, "pick", "--root", "nowhere"))

    def test_the_compiler_does_the_rest(self):
        """One name with a file, any other option, and names of the compiler itself."""
        nothing = {"PYTHON": "/nowhere/python"}
        self.assertIn("fn pick", self.focus("pick", "--file", "main.slop", **nothing))
        self.assertIn("main", self.run_tool("pick", "--file", "main.slop", "--callers", **nothing).stdout)
        self.assertIn("fn check_op", self.focus("check_op", folder=ROOT, **nothing))
        self.assertIn("fn check_op", self.focus("check_op", folder=ROOT / "tools", **nothing))
        (self.outside / "empty").mkdir()
        self.assertIn("fn check_op", self.focus("check_op", folder=self.outside / "empty"))
        self.assertIn("fn check_op", self.focus("check_op", folder=self.outside / "empty", **nothing))
        self.assertIn("nothing in this project", self.problem(1, "check_op"))
        self.assertIn("Python", self.problem(2, "pick", "half", **nothing))
        self.assertIn("apps/json/eval.slop:", self.focus("json.eval.extent", "--root", ".", folder=ROOT))
        self.assertEqual(self.run_tool("pick", "double", "--at", "3").returncode, 2)
        # A compiler can be somewhere without a library.
        shutil.copy(COMPILER, self.outside / "slopc")
        self.assertIn("fn check_op", self.focus("check_op", folder=self.outside / "empty", SLOPC=str(self.outside / "slopc")))
        self.assertIn(PICK, self.focus("pick", SLOPC=str(self.outside / "slopc")))

    def test_callers_that_are_hard_to_find(self):
        # A parameter or a field on the same line can have the name of the function.
        self.write({"lib/view.slop": "pub type View = {ofs:usize,len:usize}\npub fn ofs(v:View)->usize = v.ofs\npub fn twice(v:View)->usize = ofs(v)+ofs(v)\n"})
        self.assertRegex(self.focus("ofs", "--callers"), r"Used by:\n  .*twice calls it at 3:31, 3:38\n")
        # A file that can't be read might use it, so it's named right there.
        self.write({"broken.slop": "use lib.gone.{x}\nuse lib.view.{twice,View}\nfn main()->Unit = print_num(twice(View(1,2)))\n"})
        text = self.focus("twice", "--callers")
        self.assertIn("Nothing that could be read uses it.\nNot searched: broken.slop (", text)
        self.assertNotIn("Nothing uses it.", text)
        self.assertIn("lib.gone", text.partition("Not searched")[2].partition("\n")[0])

    def test_the_order_of_options(self):
        nothing = {"PYTHON": "/nowhere/python"}
        want = self.focus("pick", "--file", "main.slop", "--root", ".", **nothing)
        for order in (("--file", "main.slop", "pick", "--root", "."), ("--root", ".", "--file", "main.slop", "pick")):
            self.assertEqual(self.focus(*order, **nothing), want)
        self.assertIn(PICK, self.focus("--callers", "pick", "half"))
        self.assertIn(PICK, self.focus("--callers", "pick"))
        for wrong in ((), ("--callers",), ("--file", "main.slop"), ("--at", "3", "--file", "main.slop", "pick")):
            # An agent pays for every word of the full help.
            self.assertRegex(self.problem(2, *wrong, **nothing), r"^slop: Write the name of a function or type\b.*\n$")
        # One file isn't the whole project.
        done = self.run_tool("double", "--file", "lib/math.slop", "--callers")
        self.assertEqual((done.returncode, done.stderr), (0, "slop focus: this only lists callers in that file, and other files mention double too. For the whole project, run slop refs FILE --symbol double --callers\n"))
        self.assertEqual(self.run_tool("double", "--file", "lib/math.slop", "--callers", "--json").stderr, "")
        self.assertEqual(self.run_tool("pick", "--file", "main.slop", "--callers").stderr, "")
        # In a repository, also from somewhere else, but not in its hidden folders.
        self.write({".git": "", "more/one.slop": "// pick\n", "more/two.slop": "fn lone()->Unit = ()\n", ".hidden/two.slop": "// lone\n"})
        self.assertIn("other files mention pick too", self.run_tool("pick", "--file", str(self.work / "main.slop"), "--callers", folder=self.outside).stderr)
        self.assertEqual(self.run_tool("lone", "--file", "more/two.slop", "--callers").stderr, "")

    def test_a_folder_that_is_too_large(self):
        """Such as a home folder. Looking for a project there would take long."""
        code = f"import sys; sys.path.insert(0, {str(ROOT / 'tools')!r}); import focus_names; focus_names.MANY = 3; sys.argv[0] = 'focus'; sys.exit(focus_names.main())"

        def run(*arguments):
            # The launcher sets this for one name alone.
            alone = {} if arguments else {"SLOP_FOCUS_ELSE": "yes"}
            return subprocess.run([sys.executable, "-c", code, *(arguments or ["check_op"])], cwd=self.work, capture_output=True, text=True, check=False, env={**os.environ, "SLOPC": str(COMPILER), **alone})
        self.assertIn("nothing in this project", run().stderr)
        self.write({f"more{index}/x.txt": "" for index in range(4)})
        done = run()
        self.assertIn("too large to be one project", done.stderr)
        self.assertIn("fn check_op", done.stdout)
        done = run("pick", "double")
        self.assertEqual((done.returncode, done.stderr), (2, "slop focus: this folder is too large to be one project. Choose one with --root\n"))
        self.assertIn(PICK, run("pick", "double", "--root", ".").stdout)
        self.assertIn("math.slop:3-3 ", run("half", "double", "--file", "lib/math.slop").stdout)
        # A repository is a project whatever its size.
        (self.work / ".git").mkdir()
        self.assertIn("nothing in this project", run().stderr)

    def test_the_variable_only_remembers(self):
        """SLOP_FOCUS_SEEN stays set for a whole session, so it mustn't change what a command does."""
        seen, nothing = {"SLOP_FOCUS_SEEN": str(self.outside / "seen")}, {"PYTHON": "/nowhere/python"}
        (self.outside / "empty").mkdir()
        for arguments, folder, more in ((["check_op", "--compact"], ROOT, {}), (["check_op"], self.outside / "empty", {}), (["pick", "--file", "main.slop"], self.work, nothing),
                                        (["pick", "--file", "main.slop", "--json"], self.work, {}), (["pick", "--file", "../main.slop"], self.work / "lib", {}), (["pick", "double"], self.work, {})):
            self.assertEqual(self.focus(*arguments, folder=folder, **seen, **more), self.focus(*arguments, folder=folder))
        done = self.run_tool("pick", SLOP_FOCUS_SEEN="nowhere/seen")
        self.assertEqual((done.returncode, done.stdout), (0, self.focus("pick")))
        self.assertEqual(done.stderr, "slop focus: SLOP_FOCUS_SEEN doesn't work, so this shows everything. nowhere/seen: No such file or directory\n")

    def test_seen(self):
        seen = self.outside / "seen"
        first = self.focus("pick", "--seen", seen)
        self.assertEqual(first, self.focus("pick"))
        text = self.focus("pick", "--seen", seen)
        self.assertIn("Also uses Reply, double, half, with signatures as shown before.", text)
        self.assertIn("\nAlso in main.slop: nothing new.", text)
        self.assertEqual(self.focus("pick", "--seen", seen, "--include-seen"), first)
        self.assertEqual(self.focus("pick", SLOP_FOCUS_SEEN=str(seen)), text)
        # What changed is worth showing again, and so is everything of another project.
        self.write({"lib/math.slop": MATH.replace("double(x:usize)", "double(n:usize)")})
        text = self.focus("pick", "--seen", seen)
        self.assertIn(DOUBLE.replace("x:", "n:"), text)
        self.assertIn("Also uses Reply, half, with signatures as shown before.", text)
        shutil.copytree(self.work, self.outside / "copy")
        self.assertNotIn("as shown before", self.focus("pick", "--seen", seen, folder=self.outside / "copy"))
        # Objects have everything, and say nothing about what a person has read.
        before = seen.read_bytes()
        self.assertEqual(len(json.loads(self.focus("pick", "--seen", seen, "--json"))["symbols"][0]["context"]), 3)
        self.problem(1, "nope", "--seen", seen)
        self.assertEqual(seen.read_bytes(), before)

    def test_seen_with_odd_names(self):
        """An import can have several lines, and the name of a file can have any bytes."""
        self.write({"main.slop": MAIN.replace("{double,", "{double,\n  ")})
        odd = ("café\n.slop" if sys.platform == "darwin" else os.fsdecode(b"caf\xe9\n.slop"))
        self.write({odd: "type Cup = {n:usize}\nfn cup(c:Cup)->usize = c.n\n"})
        seen = self.outside / "seen"
        for name in ("pick", "cup"):
            for count in range(2):
                done = subprocess.run([ROOT / "slop", "focus", name, "--seen", seen], cwd=self.work, capture_output=True, check=False, env={**os.environ, "SLOPC": str(COMPILER), "PYTHON": sys.executable})
                self.assertEqual((done.returncode, done.stderr, b"with signatures as shown before" in done.stdout), (0, b"", count == 1))
        self.assertIn("nothing in this project", self.problem(1, "\udcff"))

    def test_seen_never_overwrites_something_else(self):
        for name, text in (("notes.txt", "mine"), ("main.slop", MAIN), ("list.json", "[]"), ("other.json", '{"about":"slop focus has shown these","seen":[1]}')):
            self.write({name: text})
            self.assertIn(f"{name} isn't a file that slop focus made", self.problem(2, "pick", "--seen", name))
            self.assertEqual((self.work / name).read_text(), text)
        # A full disk can cut the tool's own file short.
        self.focus("pick", "--seen", "seen.json")
        whole = (self.work / "seen.json").read_text()
        for size in (len(whole) - 3, 45, 5):
            self.write({"seen.json": whole[:size]})
            self.assertNotIn("as shown before", self.focus("pick", "--seen", "seen.json"))
        self.assertIn("Also uses Reply", self.focus("pick", "--seen", "seen.json"))
        (self.work / "binary").write_bytes(b"\xff\0")
        os.mkfifo(self.work / "pipe")
        for name in ("binary", "pipe", "/dev/null"):
            self.assertIn(f"{name} isn't a file that slop focus made", self.problem(2, "pick", "--seen", name))
        self.assertIn("nowhere/seen: No such file or directory", self.problem(1, "pick", "--seen", "nowhere/seen"))

    def test_two_commands_at_once(self):
        seen = self.outside / "seen"
        self.write({f"m{index}.slop": f"pub type T{index} = {{n:usize}}\npub fn f{index}(t:T{index})->usize = t.n\n" for index in range(6)})
        running = [subprocess.Popen([ROOT / "slop", "focus", f"f{index}", "--seen", seen], cwd=self.work, stdout=subprocess.DEVNULL, env={**os.environ, "SLOPC": str(COMPILER), "PYTHON": sys.executable}) for index in range(6)]
        self.assertEqual([process.wait(60) for process in running], [0] * 6)
        for index in range(6):
            self.assertIn(f"Also uses T{index}, with signatures as shown before.", self.focus(f"f{index}", "--seen", seen))

    def test_an_answer_that_nobody_got(self):
        """After a write that fails, the next command shows everything."""
        seen = self.outside / "seen"
        if os.path.exists("/dev/full"):
            with open("/dev/full", "w") as full:
                done = subprocess.run([ROOT / "slop", "focus", "pick", "--seen", seen], cwd=self.work, stdout=full, stderr=subprocess.PIPE, text=True, env={**os.environ, "SLOPC": str(COMPILER), "PYTHON": sys.executable})
            self.assertEqual((done.returncode, done.stderr), (1, "slop focus: No space left on device\n"))
            self.assertNotIn("as shown before", self.focus("pick", "--seen", seen))


if __name__ == "__main__":
    unittest.main()
