from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
COMPILER = Path(shutil.which(os.environ.get("SLOPC", str(ROOT / "build/slopc")))).resolve()
QUIET = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
         "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}


class ChangesTests(unittest.TestCase):
    """The proofs here work with Z3 and without it."""

    maxDiff = None
    NEXT = "pub fn next(n:usize)->usize !{}\n  requires n<100\n  ensures out==n+1\n= n+1\n"
    UNTESTED = "Tests and coverage weren't compared. Add --suite FILE to include them."
    MAIN = "use lib.m.{next}\nfn main()->Unit = print_num(next(2))\n"

    def setUp(self):
        self.temporary = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="slop changes "))).resolve()
        self.work = self.temporary / "repo"
        self.work.mkdir()
        self.environment = {**os.environ, **QUIET, "SLOPC": str(COMPILER), "PYTHON": sys.executable}
        self.git("init", "-q")

    def git(self, *command):
        return subprocess.run(["git", *command], cwd=self.work, env=self.environment, check=True, capture_output=True, text=True).stdout.strip()

    def write(self, files):
        for path, source in files.items():
            target = self.work / path
            if source is None:
                target.unlink()
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(source)

    def commit(self, files):
        self.write(files)
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "x")
        return self.git("rev-parse", "HEAD")

    def run_tool(self, *arguments, folder=None, **environment):
        return subprocess.run([sys.executable, str(ROOT / "tools/changes.py"), *arguments], cwd=folder or self.work, capture_output=True, text=True,
                              env={**self.environment, **environment}, check=False)

    def changes(self, *arguments, **options):
        """The rows, with a ! before each regression, then what wasn't checked."""
        return self.rows(self.run_tool(*arguments, "--json", "--strict", **options))

    def rows(self, done):
        self.assertIn(done.returncode, (0, 1), done.stderr)
        result = json.loads(done.stdout)
        self.assertEqual(done.returncode, int(not result["passed"]))
        self.assertEqual(result["regressions"], sum(row["regression"] for row in result["changes"]))
        rows = [("! " if row["regression"] else "") + f"{row['name']} {row['message']}" for row in result["changes"]]
        return rows + [("! " if row["blocks"] else "") + f"{row['file']} {row['version']}: {row['message']}" for row in result["unchecked"]]

    def edit(self, before, after, *arguments):
        self.commit(before)
        self.write(after)
        return self.changes(*arguments)

    def case(self, case):
        """Make a repository for a case from changes_cases.txt, and compare its two versions."""
        name, *lines = case.split("\n")
        files, rows, at = {"---": {}, "+++": {}}, [], None
        for line in lines:
            mark, _, path = line.partition(" ")
            if mark in files:
                at = files[mark], path.removesuffix(" deleted")
                files[mark][at[1]] = None if path.endswith(" deleted") else ""
            elif at is None:
                rows.append(line)
            else:
                at[0][at[1]] += line.replace("<CR>", "\r") + "\n"
        folder = self.temporary / name
        folder.mkdir()
        for index, version in enumerate(files.values()):
            for path, source in version.items():
                target = folder / path
                target.parent.mkdir(parents=True, exist_ok=True)
                if source is None:
                    target.unlink()
                else:
                    target.write_bytes(source.encode())
            for command in () if index else (("init", "-q"), ("add", "-A"), ("commit", "-q", "-m", "x")):
                subprocess.run(["git", *command], cwd=folder, env=self.environment, check=True)
        return name, rows, self.rows(self.run_tool("--strict", "--json", folder=folder))

    def test_every_case(self):
        cases = (ROOT / "tools/changes_cases.txt").read_text().rstrip().split("\n## ")[1:]
        self.assertGreater(len(cases), 50)
        with ThreadPoolExecutor(4) as pool:
            for name, wanted, rows in pool.map(self.case, (case.rstrip("\n") for case in cases)):
                with self.subTest(name):
                    starts = [line[2:] for line in wanted if line.startswith("> ")]
                    missing = [start for start in starts if not any(row.startswith(start) for row in rows)]
                    self.assertEqual(missing, [], rows)
                    if "only" in wanted:
                        self.assertEqual(len(rows), len(starts), rows)

    def module(self, before, after, *arguments):
        """Change lib/m.slop, which has a next that app.slop calls."""
        return self.edit({"lib/m.slop": before, "app.slop": self.MAIN}, {"lib/m.slop": after}, *arguments)

    def test_nothing_that_matters(self):
        spelled = "// It adds one.\npub fn next(count:usize)->usize !{}\n  requires count<100\n  ensures out == count + 1\n= count+1\n"
        self.assertEqual(self.module(self.NEXT, spelled), [])
        done = self.run_tool("--strict")
        self.assertEqual((done.returncode, done.stdout), (0, f"{self.git('rev-parse', 'HEAD')[:12]} to the working tree: 1 Slop file changed, no regressions\n\n{self.UNTESTED}\n"))
        done = subprocess.run([str(ROOT / "slop"), "changes", "HEAD", "--json"], cwd=self.work, capture_output=True, text=True, env=self.environment, check=True)
        self.assertEqual(json.loads(done.stdout)["files"], ["lib/m.slop"])

    def test_a_removed_clause(self):
        self.assertEqual(self.module(self.NEXT, self.NEXT.replace("  ensures out==n+1\n", "")), [
            "! next no longer has ensures out==n+1", "! next was proved and is now proved to be safe"])

    def test_a_weaker_clause(self):
        self.assertEqual(self.module(self.NEXT, self.NEXT.replace("out==n+1", "out>=n")), ["! next has another clause: ensures out>=n. It was ensures out==n+1"])

    def test_a_new_requires_clause(self):
        before = "pub fn next(n:usize)->usize !{}\n  ensures out<=n\n= n/2\n"
        after = before.replace("  ensures", "  requires n<10\n  ensures")
        self.assertEqual(self.module(before, after), ["! next has a new clause: requires n<10. Its contract now covers fewer inputs",
                                                       "! main adds an assumption: main calls next, but doesn't prove its requires clause"])

    def test_a_new_ensures_clause(self):
        self.assertEqual(self.module(self.NEXT, self.NEXT.replace("= n+1\n", "  ensures out>n\n= n+1\n")), ["next has a new clause: ensures out>n"])

    def test_swapped_parameters(self):
        before = "pub fn next(a:usize)->usize = if less(a,3) then 1 else 2\nfn less(a b:usize)->Bool !{}\n  ensures out==(a<b)\n= a<b\n"
        after = before.replace("less(a b:usize)", "less(b a:usize)")
        self.assertIn("! less has another clause: ensures out==(a<b). It was ensures out==(a<b), but a parameter had another place", self.module(before, after))

    def test_a_parameter_with_the_name_of_a_field(self):
        before = "pub type P = {n:usize,size:usize}\npub fn get(n:usize,p:P)->usize !{}\n  ensures out==p.n\n= p.n\npub fn next(n:usize)->usize = get(n,P(1,2))\n"
        self.assertEqual(self.module(before, before.replace("get(n:", "get(count:")), [])
        self.write({"lib/m.slop": before.replace("get(n:", "get(size:").replace("==p.n", "==p.size").replace("= p.n", "= p.size")})
        self.assertEqual(self.changes(), ["! get has another clause: ensures out==p.size. It was ensures out==p.n"])

    def test_a_helper_of_a_contract(self):
        before = "fn limit()->usize !{} = 10\npub fn next(n:usize)->usize !{}\n  ensures out<limit()\n= n%5\n"
        self.assertEqual(self.module(before, before.replace("= 10", "= 1000")), ["! next has a contract that depends on limit, which changed"])

    def test_a_contract_calls_another_function_with_the_same_name(self):
        before = {"a.slop": "pub fn limit()->usize !{} = 10\n", "b.slop": "pub fn limit()->usize !{} = 1000\n",
                  "m.slop": "use a.{limit}\npub fn next(n:usize)->usize !{}\n  ensures out<limit()\n= n%5\n"}
        self.assertEqual(self.edit(before, {"m.slop": before["m.slop"].replace("use a", "use b")}), ["! next has a contract that depends on limit, which changed"])

    def test_effects_of_a_callee(self):
        before = "fn log(n:usize)->usize = n\npub fn next(n:usize)->usize = log(n)\n"
        after = before.replace("->usize = n\n", "->usize = { print_num(n)\n  n }\n")
        self.assertEqual(self.module(before, after), ["! log can now use io", "! next can now use io, because of what it calls"])
        self.write({"lib/m.slop": before})
        self.commit({"lib/m.slop": after})
        self.write({"lib/m.slop": before})
        self.assertEqual(self.changes(), ["log can no longer use io", "next can no longer use io"])

    def test_effects_of_a_renamed_function(self):
        before = "fn log(n:usize)->usize = n\npub fn next(n:usize)->usize = { print_num(n)\n  log(n) }\n"
        after = "fn show(n:usize)->usize = { print_num(n)\n  n }\npub fn next(n:usize)->usize = { print_num(n)\n  show(n) }\n"
        self.assertEqual(self.module(before, after), ["! show can now use io", "show takes the place of log"])

    def test_effects_of_a_callback_type(self):
        before = "pub type Step = fn(usize)->usize !{}\nfn apply(f:Step,n:usize)->usize = f(n)\nfn one(n:usize)->usize = n\npub fn next(n:usize)->usize = apply(one,n)\n"
        rows = self.module(before, before.replace("!{}", "!{io}"))
        self.assertEqual(rows[:2], ["! Step allows functions that use io", "! apply can now use io, because of what it calls"])

    def test_effects_that_nothing_shows(self):
        before = "pub fn next(n:usize)->usize = n\npub fn log[T:Copy](x:T,n:usize)->T = x\n"
        after = before.replace("= x\n", "= { print_num(n)\n  x }\n")
        self.assertEqual(self.module(before, after), ["! lib/m.slop after: no program uses log, so nothing checked its effects and its proof"])

    def test_a_moved_function(self):
        before = {"lib/m.slop": self.NEXT, "app.slop": self.MAIN}
        after = {"lib/m.slop": None, "lib/n.slop": self.NEXT, "app.slop": self.MAIN.replace("lib.m", "lib.n")}
        self.assertEqual(self.edit(before, after), ["next moved from lib/m.slop:next"])
        self.write({"lib/n.slop": self.NEXT.replace("  ensures out==n+1\n", "")})
        self.assertIn("! next no longer has ensures out==n+1", self.changes())

    def test_a_removed_function(self):
        extra = self.NEXT.replace("next", "after")
        self.assertEqual(self.module(self.NEXT + extra + "fn former()->Unit = ()\n", self.NEXT),
                         ["! after was removed, with its contract: requires n<100; ensures out==n+1", "former was removed"])

    def test_a_proof_that_no_longer_works(self):
        self.assertEqual(self.module(self.NEXT, self.NEXT.replace("= n+1\n", "= n+2\n"))[0][:43], "! next was proved and is now known to fail:")
        after = self.NEXT.replace("= n+1\n", "= { print_num(n)\n  n+1 }\n").replace("!{}", "!{io}")
        self.write({"lib/m.slop": after})
        rows = self.changes()
        self.assertIn("! next can now use io", rows)
        self.assertTrue(any(row.startswith("! next was proved and is now not proved: ") for row in rows), rows)

    def test_a_proof_of_the_whole_program(self):
        before = {"app.slop": self.NEXT.removeprefix("pub ") + "fn main()->usize !{}\n  ensures out==0\n= if next(2)==3 then 0 else 1\n"}
        after = {"app.slop": before["app.slop"].replace("  ensures out==0\n", "") + "fn other(n:usize)->usize !{} = 10/n\n"}
        rows = self.edit(before, after)
        self.assertIn("! main no longer has ensures out==0", rows)
        self.assertTrue(any(row.startswith("! main isn't proved as a whole program any more: ") for row in rows), rows)

    def test_a_program_that_no_longer_runs_a_function(self):
        # The proof in the old program is gone, also if the file has no main now.
        before = {"app.slop": self.NEXT + "fn main()->Unit = print_num(next(2))\n"}
        rows = self.edit(before, {"app.slop": self.NEXT.replace("= n+1\n", "= n+2\n")})
        self.assertTrue(any(row.startswith("! next was proved and is now known to fail") for row in rows), rows)

    def test_a_program_that_is_deleted(self):
        # The library didn't change, and it's still proved.
        self.assertEqual(self.edit({"lib/m.slop": self.NEXT, "app.slop": self.MAIN}, {"app.slop": None}), ["main was removed"])
        self.commit({})
        self.write({"app.slop": self.MAIN})
        self.assertEqual(self.changes(), ["main adds an assumption: main calls next, but doesn't prove its requires clause", "main is new and can use io"])

    def test_types(self):
        before = "pub type Reply = Sent(usize) | Lost\npub type Small = private {n:usize} where n<9\npub type Pair = {a:usize,b:usize}\n" + self.NEXT
        after = before.replace("| Lost", "| Late").replace("n<9", "n<99").replace("b:usize}", "b:u8,c:u8}")
        self.assertEqual(self.module(before, after), [
            "! Small has another clause: where n<99. It was where n<9", "Reply has a new variant Late", "Reply no longer has the variant Lost",
            "Pair has a new field c:u8", "Pair has another field: b:u8. It was b:usize"])

    def test_signatures(self):
        before = self.NEXT + "pub fn fill(in xs:[usize])->usize = xs.len\nfn hidden()->Unit = ()\n"
        after = before.replace("in xs", "mut xs").replace("fn hidden", "pub fn hidden")
        self.assertEqual(self.module(before, after), [
            "! fill can now use state", "fill has a new signature: fill(mut xs:[usize])->usize. It was fill(in xs:[usize])->usize", "hidden is public now"])

    def test_code_that_does_not_compile(self):
        self.assertEqual(self.module(self.NEXT, self.NEXT + "fn bad()->usize = true\n")[-1][:27], "! lib/m.slop after: line 5:")
        self.write({"lib/m.slop": self.NEXT + "fn bad(\n"})
        self.assertTrue(any(row.startswith("! lib/m.slop after: line 6: expected") for row in self.changes()), self.changes())
        self.write({"lib/m.slop": "use lib.gone.{x}\n" + self.NEXT})
        self.assertIn("! lib/m.slop after: one of its imports is missing", self.changes())
        self.write({"lib/m.slop": self.NEXT, "lib/alone.slop": "fn log()->Unit = print_num(1)\n"})
        self.assertIn("! lib/alone.slop after: no program and no other file can use it", self.changes())

    def test_revisions(self):
        first = self.commit({"lib/m.slop": self.NEXT, "app.slop": self.MAIN})
        second = self.commit({"lib/m.slop": self.NEXT.replace("  ensures out==n+1\n", "")})
        third = self.commit({"lib/m.slop": self.NEXT})
        lost = "! next no longer has ensures out==n+1"
        self.assertIn(lost, self.changes(first, second))
        self.assertIn(lost, self.changes(f"{first}..{second}"))
        self.assertIn(lost, self.changes(third, second))
        self.assertEqual(self.changes(f"{first}..{third}"), [])
        self.assertEqual(self.changes(first), [])
        # Three dots compare with the commit where the branches split.
        self.git("checkout", "-q", "-b", "side", first)
        side = self.commit({"other.slop": "fn main()->Unit = ()\n"})
        self.assertEqual(self.changes(f"{second}...{side}"), ["main is new"])
        result = json.loads(self.run_tool(first, second, "--json").stdout)
        self.assertEqual((result["base"], result["head"], result["files"]), (first, second, ["lib/m.slop"]))

    def test_git_cannot_hide_a_file(self):
        self.commit({"lib/m.slop": self.NEXT, "app.slop": self.MAIN, ".gitattributes": "*.slop -diff export-ignore binary\n"})
        self.git("update-index", "--assume-unchanged", "lib/m.slop")
        self.write({"lib/m.slop": self.NEXT.replace("  ensures out==n+1\n", "")})
        self.assertIn("! next no longer has ensures out==n+1", self.changes())

    def test_links(self):
        weak = self.NEXT.replace("  ensures out==n+1\n", "")
        self.write({"one/m.slop": self.NEXT, "two/m.slop": weak})
        (self.work / "lib").symlink_to("one")
        self.commit({"app.slop": self.MAIN})
        (self.work / "lib").unlink()
        (self.work / "lib").symlink_to("two")
        self.assertIn("! lib after: this link leads to another folder now", self.changes())
        # A link to a file adds nothing to what that file does.
        (self.work / "lib").unlink()
        (self.work / "lib").mkdir()
        (self.work / "lib/m.slop").symlink_to("../one/m.slop")
        self.commit({})
        self.write({"one/m.slop": self.NEXT + "// More.\n"})
        self.assertEqual(self.changes(), [])
        self.write({"one/m.slop": weak})
        self.assertEqual(self.changes(), ["! next no longer has ensures out==n+1", "! next was proved and is now proved to be safe"])

    def test_submodules(self):
        source = self.temporary / "source"
        shutil.copytree(self.work, source)
        (source / "m.slop").write_text(self.NEXT)
        for command in (("add", "-A"), ("commit", "-q", "-m", "x")):
            subprocess.run(["git", *command], cwd=source, env=self.environment, check=True)
        self.git("-c", "protocol.file.allow=always", "submodule", "--quiet", "add", str(source), "lib")
        first = self.commit({"app.slop": self.MAIN})
        self.assertEqual(self.changes(), [])
        self.write({"lib/m.slop": self.NEXT.replace("  ensures out==n+1\n", "")})
        told = ["! lib after: this Git submodule changed, and its files aren't compared"]
        self.assertEqual(self.changes(), told)
        self.git("-C", "lib", "commit", "-q", "-a", "-m", "y")
        self.assertEqual(self.changes(), told)
        self.assertEqual(self.changes(first, self.commit({})), told)

    def test_a_sparse_checkout(self):
        self.commit({"lib/m.slop": self.NEXT, "app.slop": self.MAIN, "two/x.slop": self.NEXT})
        self.git("sparse-checkout", "set", "lib")
        self.assertFalse((self.work / "two").exists())
        self.assertEqual(self.changes(), [])

    def test_a_library_outside_the_root(self):
        shutil.copytree(ROOT / "std", self.work / "std")
        self.commit({"project/app.slop": "use std.pair.{Pair}\nfn main()->Unit = ()\n"})
        self.write({"std/pair.slop": (self.work / "std/pair.slop").read_text() + "fn more()->Unit = ()\n"})
        self.assertEqual(self.changes("--root", "project", "--std-root", "std"), ["! ../std after: the standard library changed too. Use a --root that contains it"])
        self.assertEqual(self.changes("--std-root", "std"), ["more is new"])

    def test_one_entry(self):
        self.commit({"lib/m.slop": self.NEXT, "app.slop": self.MAIN, "two.slop": self.MAIN})
        self.write({"lib/m.slop": self.NEXT.replace("out==n+1", "out>n"), "two.slop": self.MAIN + "fn more()->Unit = ()\n"})
        rows = self.changes("--entry", "app.slop")
        self.assertIn("! next has another clause: ensures out>n. It was ensures out==n+1", rows)
        self.assertIn("! two.slop after: --entry leaves it out", rows)
        self.write({"two.slop": self.MAIN})
        self.assertIn("two.slop after: --entry leaves out this program, which uses a changed file", self.changes("--entry", "app.slop"))
        self.assertEqual(self.run_tool("--entry", "lib/m.slop").returncode, 2)

    def test_tests_and_coverage(self):
        program = "fn main()->Unit = print_num(if argc()>1 then 7 else 8)\n"
        suite = "t\tapp.slop\t\t8\\n\t\t0\n"
        self.commit({"app.slop": program, "tests.tsv": suite + "u\tapp.slop\t\t8\\n\t\t0\n"})
        self.write({"app.slop": program.replace("then 7", "then 9"), "tests.tsv": suite})
        rows = self.changes("--suite", "tests.tsv")
        self.assertEqual(rows[0], "! u was removed")
        self.assertTrue(any("never true in a test" in row for row in rows), rows)
        self.write({"app.slop": program.replace("else 8", "else 5")})
        self.assertIn("! t failed, and passed before", self.changes("--suite", "tests.tsv"))
        self.write({"tests.tsv": suite.replace("8", "5"), "other.slop": "fn main()->Unit = ()\n"})
        rows = self.changes("--suite", "tests.tsv")
        self.assertIn("t isn't the same test any more. Its program, input or expected result is different", rows)
        self.assertIn(" changed, and no test in the suite runs a program that uses it", rows)

    def test_reports(self):
        self.module(self.NEXT, self.NEXT.replace("out==n+1", "out>n") + "fn more()->Unit = print_num(1)\n")
        head = self.git("rev-parse", "HEAD")[:12]
        self.assertEqual(self.run_tool().stdout, f"""\
{head} to the working tree: 1 Slop file changed, 1 regression

Contracts
! lib/m.slop:1 next has another clause: ensures out>n. It was ensures out==n+1

Types and signatures
  lib/m.slop:5 more is new and can use io

{self.UNTESTED}
""")
        self.assertEqual(self.run_tool("--markdown").stdout, f"""\
### Slop changes

{head} to the working tree: 1 Slop file changed, 1 regression

**Contracts**

- ❌ `lib/m.slop:1 next has another clause: ensures out>n. It was ensures out==n+1`

**Types and signatures**

- `lib/m.slop:5 more is new and can use io`

{self.UNTESTED}
""")

    def test_errors(self):
        self.commit({"app.slop": "fn main()->Unit = ()\n"})
        for arguments, message in ((("nope",), "nope is not a Git revision"), (("HEAD..HEAD", "HEAD"), "write BASE..HEAD or BASE HEAD, not both"),
                                   (("",), "an empty name is not a Git revision"), (("HEAD", ""), "an empty name is not a Git revision"),
                                   (("--root", ".."), "is outside the repository"), (("--root", "lbi"), "--root needs a folder, and lbi is not one")):
            done = self.run_tool(*arguments)
            self.assertEqual((done.returncode, done.stdout), (2, ""))
            self.assertIn(message, done.stderr)
        done = self.run_tool(folder=self.temporary)
        self.assertEqual(done.returncode, 2)
        self.assertIn("slop changes: this needs a Git repository with files. fatal: not a git repository", done.stderr)
        self.git("checkout", "-q", "--orphan", "other")
        # With the same message, both commits would be the same one if they're made in the same second.
        self.git("commit", "-q", "-m", "other")
        self.assertIn("have no commit in common", self.run_tool("master...other").stderr + self.run_tool("main...other").stderr)

    def test_it_changes_nothing_and_leaves_nothing(self):
        self.commit({"lib/m.slop": self.NEXT, "app.slop": self.MAIN})
        self.write({"lib/m.slop": self.NEXT + "fn more()->Unit = ()\n"})
        scratch = self.temporary / "scratch"
        scratch.mkdir()
        before = {path: path.read_bytes() for path in self.work.rglob("*") if path.is_file()}
        self.assertEqual(self.run_tool(TMPDIR=str(scratch)).returncode, 0)
        self.assertEqual({path: path.read_bytes() for path in self.work.rglob("*") if path.is_file()}, before)
        self.assertEqual(list(scratch.iterdir()), [])
        # The copies can be inside the project.
        inside = self.work / "tmp"
        inside.mkdir()
        self.assertEqual(self.changes(TMPDIR=str(inside)), ["more is new"])
        inside.rmdir()
        process = subprocess.Popen([sys.executable, str(ROOT / "tools/changes.py")], cwd=self.work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   env={**self.environment, "TMPDIR": str(scratch)})
        deadline = time.monotonic() + 30
        while not list(scratch.iterdir()) and process.poll() is None and time.monotonic() < deadline:
            time.sleep(.01)
        process.terminate()
        self.assertIn(process.wait(60), (0, 128 + signal.SIGTERM))
        self.assertEqual(list(scratch.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
