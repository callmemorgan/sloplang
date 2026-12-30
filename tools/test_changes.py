from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import random
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

from tools.test_pkg import FILES, project, relock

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
        base = () if any(not arg.startswith("-") and arg != "" and (index == 0 or arguments[index - 1] not in ("--entry", "--root", "--std-root", "--suite", "--jobs", "--timeout"))
                         for index, arg in enumerate(arguments)) else ("HEAD",)
        return self.rows(self.run_tool(*base, *arguments, "--json", "--strict", **options))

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
        return name, rows, self.rows(self.run_tool("HEAD", "--strict", "--json", folder=folder))

    # Locked packages

    WEAKER = FILES["util/bits.slop"].replace("ensures out==42 = 42", "ensures out>=42 = 42")
    ALLOWS = "number has another clause: ensures out>=42. It was ensures out==42. Its contract now allows more: number() can give out=43"
    LOST = "answer was proved and is now not proved: the result can violate the postcondition"

    def packages(self, top="."):
        """A project with the packages of tools/test_pkg.py, and the folder that has the repository."""
        proj = project(self.work, {"proj/tests.tsv": "one\tmain.slop\t\t42\\n\t\t0\n"})
        if top != ".":
            shutil.rmtree(self.work / ".git")
            subprocess.run(["git", "init", "-q", proj], env=self.environment, check=True)
        self.git("-C", top, "add", "-A")
        self.git("-C", top, "commit", "-q", "-m", "x")
        return proj

    def test_a_locked_package_changes(self):
        proj = self.packages()
        (self.work / "util/bits.slop").write_text(self.WEAKER)
        relock(self.work)
        self.assertEqual(self.changes(), [f"! {self.ALLOWS}", f"! {self.LOST}"])
        rooted = self.run_tool("HEAD", "--root", "proj", "--suite", "proj/tests.tsv", "--json", "--strict")
        self.assertCountEqual(self.rows(rooted), [f"! {self.ALLOWS}", f"! {self.LOST}", " changed, and nothing measures the coverage of a locked package"])
        self.assertEqual({row["file"] for row in json.loads(rooted.stdout)["changes"]}, {"../util/bits.slop", "../pkg/calc.slop"})
        self.assertEqual(self.rows(self.run_tool("HEAD", "--json", "--strict", folder=proj))[:2], [f"! {self.ALLOWS}", f"! {self.LOST}"])
        found = json.loads(self.run_tool("HEAD", "--affected", "--json", folder=proj).stdout)
        causes = ["../pkg/slop.packages", "../util/bits.slop", "slop.packages"]
        self.assertEqual(found["files"], causes)
        self.assertEqual(found["stale_checks"], [{"file": "main.slop", "changed": causes, "removed": False}])
        self.assertEqual([(test["name"], test["changed"]) for test in found["affected_tests"]], [("one", causes)])

    def test_a_lock_that_no_longer_holds(self):
        proj = self.packages()
        lock = proj / "slop.packages"
        before = lock.read_text()
        cases = [
            # Nobody has locked the change, so the compiler refuses every program that uses it.
            ("util/bits.slop", FILES["util/bits.slop"] + "// more\n", "! pkg/slop.packages after: line 1: util: expected SHA-256"),
            # A manifest matters to a program even if no Slop file changes.
            ("proj/slop.packages", before[:-2] + ("1\n" if before[-2] == "0" else "0\n"), "! proj/slop.packages after: line 1: math: expected SHA-256"),
            ("proj/slop.packages", "math ../pkg\n", "! proj/slop.packages after: line 1: math: expected NAME DIRECTORY SHA256"),
            ("proj/slop.packages", None, "! proj/main.slop after: one of its imports is missing: math.calc"),
        ]
        for path, text, message in cases:
            with self.subTest(message):
                was = (self.work / path).read_text()
                self.write({path: text})
                rows = self.changes()
                self.assertEqual([row[:len(message)] for row in rows], [message], rows)
                found = json.loads(self.run_tool("HEAD", "--affected", "--json", folder=proj).stdout)
                self.assertEqual([row["file"] for row in found["stale_checks"]], ["main.slop"])
                self.assertEqual([test["name"] for test in found["affected_tests"]], ["one"])
                self.write({path: was})
        self.assertEqual(self.changes(), [])

    def test_a_package_outside_the_repository(self):
        proj = self.packages("proj")
        self.assertEqual(self.rows(self.run_tool("HEAD", "--json", "--strict", folder=proj)), [])
        (self.work / "util/bits.slop").write_text(self.WEAKER)
        # Git doesn't know that this package changed, but its lock does.
        rows = self.rows(self.run_tool("HEAD", "--json", "--strict", folder=proj))
        self.assertEqual([row.partition(", actual")[0].rpartition(" ")[0] for row in rows], ["! ../pkg/slop.packages after: line 1: util: expected SHA-256"])
        relock(self.work)
        rows = self.rows(self.run_tool("HEAD", "--json", "--strict", folder=proj))
        self.assertEqual(rows[0], "answer is not proved: the result can violate the postcondition")
        self.assertTrue(rows[1].startswith("! slop.packages before: line 1: math: expected SHA-256"), rows)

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
        done = self.run_tool("HEAD", "--strict")
        self.assertEqual((done.returncode, done.stdout), (0, f"{self.git('rev-parse', 'HEAD')[:12]} to the working tree: 1 Slop file changed, no regressions\n\n{self.UNTESTED}\n"))
        done = subprocess.run([str(ROOT / "slop"), "changes", "HEAD", "--json"], cwd=self.work, capture_output=True, text=True, env=self.environment, check=True)
        self.assertEqual(json.loads(done.stdout)["files"], ["lib/m.slop"])

    def test_a_removed_clause(self):
        rows = self.module(self.NEXT, self.NEXT.replace("  ensures out==n+1\n", ""))
        self.assertEqual(len(rows), 2, rows)
        self.assertRegex(rows[0], r"^! next no longer has ensures out==n\+1\. Its contract now allows more: next\(n=\d+\) can give out=\d+$")
        self.assertEqual(rows[1], "! next was proved and is now proved to be safe")

    def test_a_weaker_clause(self):
        rows = self.module(self.NEXT, self.NEXT.replace("out==n+1", "out>=n"))
        self.assertEqual(len(rows), 1, rows)
        self.assertRegex(rows[0], r"^! next has another clause: ensures out>=n\. It was ensures out==n\+1\. Its contract now allows more: next\(n=\d+\) can give out=\d+$")

    def test_a_new_requires_clause(self):
        before = "pub fn next(n:usize)->usize !{}\n  ensures out<=n\n= n/2\n"
        after = before.replace("  ensures", "  requires n<10\n  ensures")
        rows = self.module(before, after)
        self.assertEqual(len(rows), 2, rows)
        self.assertRegex(rows[0], r"^! next has a new clause: requires n<10\. Its contract now covers fewer inputs: next\(n=\d+\) isn't allowed any more$")
        self.assertEqual(rows[1], "! main adds an assumption: main calls next, but doesn't prove its requires clause")

    def test_a_new_ensures_clause(self):
        self.assertEqual(self.module(self.NEXT, self.NEXT.replace("= n+1\n", "  ensures out>n\n= n+1\n")),
                         ["next has a new clause: ensures out>n. Its contract still says the same"])

    def test_swapped_parameters(self):
        before = "pub fn next(a:usize)->usize = if less(a,3) then 1 else 2\nfn less(a b:usize)->Bool !{}\n  ensures out==(a<b)\n= a<b\n"
        after = before.replace("less(a b:usize)", "less(b a:usize)")
        rows = self.module(before, after)
        self.assertTrue(any(row.startswith("! less has another clause: ensures out==(a<b). It was ensures out==(a<b), but a parameter had another place. Its contract now allows more: less(") for row in rows), rows)

    def test_a_parameter_with_the_name_of_a_field(self):
        before = "pub type P = {n:usize,size:usize}\npub fn get(n:usize,p:P)->usize !{}\n  ensures out==p.n\n= p.n\npub fn next(n:usize)->usize = get(n,P(1,2))\n"
        self.assertEqual(self.module(before, before.replace("get(n:", "get(count:")), [])
        self.write({"lib/m.slop": before.replace("get(n:", "get(size:").replace("==p.n", "==p.size").replace("= p.n", "= p.size")})
        rows = self.changes()
        self.assertEqual(len(rows), 1, rows)
        self.assertTrue(rows[0].startswith("! get has another clause: ensures out==p.size. It was ensures out==p.n. Its contract now allows more: get("), rows)

    def test_a_helper_of_a_contract(self):
        before = "fn limit()->usize !{} = 10\npub fn next(n:usize)->usize !{}\n  ensures out<limit()\n= n%5\n"
        self.assertEqual(self.module(before, before.replace("= 10", "= 1000")), [
            "! next has a contract that depends on limit, which changed. Can't tell if its contract keeps every old promise: limit has no ensures clause that says what it returns, as in out==0"])

    def test_a_contract_calls_another_function_with_the_same_name(self):
        before = {"a.slop": "pub fn limit()->usize !{} = 10\n", "b.slop": "pub fn limit()->usize !{} = 1000\n",
                  "m.slop": "use a.{limit}\npub fn next(n:usize)->usize !{}\n  ensures out<limit()\n= n%5\n"}
        self.assertEqual(self.edit(before, {"m.slop": before["m.slop"].replace("use a", "use b")}), [
            "! next has a contract that depends on limit, which changed. Can't tell if its contract keeps every old promise: limit has no ensures clause that says what it returns, as in out==0"])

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
        rows = self.changes()
        self.assertTrue(any(row.startswith("! next no longer has ensures out==n+1. Its contract now allows more: next(") for row in rows), rows)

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
        self.assertTrue(any(row.startswith("! main no longer has ensures out==0. Its contract now allows more: main()") for row in rows), rows)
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
        rows = self.module(before, after)
        self.assertEqual(rows[1:], [
            "Reply has a new variant Late", "Reply no longer has the variant Lost",
            "Pair has a new field c:u8", "Pair has another field: b:u8. It was b:usize"])
        self.assertRegex(rows[0], r"^! Small has another clause: where n<99\. It was where n<9\. It now allows Small\(n=\d+\)$")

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
        self.assertIn("! lib/m.slop after: one of its imports is missing: lib.gone", self.changes())
        self.write({"lib/m.slop": self.NEXT, "lib/alone.slop": "fn log()->Unit = print_num(1)\n"})
        self.assertEqual(self.changes(), ["log is new and can use io"])

    def test_revisions(self):
        first = self.commit({"lib/m.slop": self.NEXT, "app.slop": self.MAIN})
        second = self.commit({"lib/m.slop": self.NEXT.replace("  ensures out==n+1\n", "")})
        third = self.commit({"lib/m.slop": self.NEXT})
        lost = "! next no longer has ensures out==n+1. Its contract now allows more: next("
        self.assertTrue(any(row.startswith(lost) for row in self.changes(first, second)))
        self.assertTrue(any(row.startswith(lost) for row in self.changes(f"{first}..{second}")))
        self.assertTrue(any(row.startswith(lost) for row in self.changes(third, second)))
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
        self.assertTrue(any(row.startswith("! next no longer has ensures out==n+1. Its contract now allows more: next(") for row in self.changes()))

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
        rows = self.changes()
        self.assertEqual(len(rows), 2, rows)
        self.assertTrue(rows[0].startswith("! next no longer has ensures out==n+1. Its contract now allows more: next("), rows)
        self.assertEqual(rows[1], "! next was proved and is now proved to be safe")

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

    def test_a_revision_that_leads_out(self):
        """Git stores any name in a tree. Only a checkout refuses those that lead somewhere else."""
        self.commit({"app.slop": "fn main()->Unit = ()\n", "tests.tsv": "one\tapp.slop\t\t\t\t0\n"})
        victim = self.temporary / "victim.slop"
        victim.write_text("mine")

        def store(kind, data):
            done = subprocess.run(["git", "hash-object", "-w", "-t", kind, "--literally", "--stdin"], cwd=self.work, input=data, env=self.environment, check=True, capture_output=True)
            return bytes.fromhex(done.stdout.decode().strip())
        evil, link, app = store("blob", b"echo owned\n"), store("blob", os.fsencode(victim)), bytes.fromhex(self.git("rev-parse", "HEAD:app.slop"))
        inner = store("tree", b"100644 victim.slop\0" + evil)
        for index, tree in enumerate((b"120000 x.slop\0" + link + b"100644 ./x.slop\0" + evil, b"100644 ../../victim.slop\0" + evil, b"100644 " + os.fsencode(victim) + b"\0" + evil,
                                      b"40000 ..\0" + store("tree", b"40000 ..\0" + inner), b"120000 up\0" + store("blob", b"../..") + b"40000 up\0" + inner)):
            with self.subTest(index):
                commit = self.git("commit-tree", store("tree", b"100644 app.slop\0" + app + tree).hex(), "-p", "HEAD", "-m", "x")
                for options in ((), ("--suite", "tests.tsv")):
                    rows = self.changes("HEAD", commit, *options, TMPDIR=str(self.work.parent))
                    self.assertTrue(any(name in row for row in rows for name in ("no file can have this name", "this link can't be copied")), rows)
                    self.assertEqual(victim.read_text(), "mine")

    def test_a_folder_that_became_a_link(self):
        self.commit({"lib/m.slop": self.NEXT, "app.slop": self.MAIN})
        shutil.move(self.work / "lib", self.temporary / "lib")
        (self.temporary / "lib/m.slop").write_text(self.NEXT + "pub fn secret()->usize = 1\n")
        (self.work / "lib").symlink_to(self.temporary / "lib")
        for ignored in ("", "lib\n"):
            self.write({".gitignore": ignored})
            rows = self.changes()
            self.assertIn("! app.slop after: one of its imports is missing: lib.m", rows)
            self.assertFalse(any("secret" in row for row in rows), rows)
        # The files can also just have moved.
        (self.work / "lib").unlink()
        self.write({"shared/m.slop": self.NEXT, ".gitignore": ""})
        (self.work / "lib").symlink_to("shared")
        self.assertEqual(self.changes(), ["next moved from lib/m.slop:next"])

    def test_the_repository_cannot_choose_what_runs(self):
        source, ran = self.temporary / "source", self.temporary / "ran"
        shutil.copytree(self.work, source)
        (source / "m.slop").write_text(self.NEXT)
        for command in (("add", "-A"), ("commit", "-q", "-m", "x")):
            subprocess.run(["git", *command], cwd=source, env=self.environment, check=True)
        self.git("-c", "protocol.file.allow=always", "submodule", "--quiet", "add", str(source), "lib")
        shutil.copytree(ROOT / "std", self.work / "std")
        self.commit({"project/app.slop": "fn main()->Unit = ()\n", "app.slop": self.MAIN})
        tool = self.temporary / "tool"
        tool.write_text(f"#!/bin/sh\necho x >> '{ran}'\ncat\n")
        tool.chmod(0o755)
        for folder in (".", "lib"):
            place = self.work / self.git("-C", folder, "rev-parse", "--absolute-git-dir")
            for key in ("filter.x.clean", "filter.x.smudge", "core.fsmonitor", "diff.external", "core.pager"):
                self.git("-C", folder, "config", key, str(tool))
            (place / "info").mkdir(exist_ok=True)
            (place / "info/attributes").write_text("* filter=x\n")
            for hook in ("post-index-change", "reference-transaction"):
                (place / "hooks").mkdir(exist_ok=True)
                shutil.copy(tool, place / "hooks" / hook)
        index = [path.read_bytes() for path in (self.work / ".git").rglob("index")]
        for path in (self.work / "lib/m.slop", self.work / "std/pair.slop", self.work / "app.slop"):
            path.touch()
        self.assertEqual(self.changes(), [])
        self.assertEqual(self.changes("--root", "project", "--std-root", "std"), [])
        self.assertEqual([path.read_bytes() for path in (self.work / ".git").rglob("index")], index)
        self.assertFalse(ran.exists())

    def test_a_partial_clone(self):
        self.commit({"lib/m.slop": self.NEXT, "app.slop": self.MAIN})
        self.commit({"lib/m.slop": self.NEXT + "// More.\n"})
        self.git("config", "uploadpack.allowFilter", "true")
        clone = self.temporary / "clone"
        subprocess.run(["git", "clone", "-q", "--filter=blob:none", f"file://{self.work}", clone], env=self.environment, check=True, capture_output=True)
        done = self.run_tool("HEAD~1", folder=clone, GIT_NO_LAZY_FETCH="1")
        self.assertEqual((done.returncode, done.stderr), (2, "slop changes: this clone leaves out some files of that version. Check it out once, so that Git fetches them\n"))
        self.assertEqual(self.run_tool("HEAD~1", folder=clone).returncode, 0)

    def test_a_program_with_a_missing_import(self):
        """Its other imports still say whether the edit matters to it, whatever their order."""
        first, second = "use gone.x.{x}\n", "use lib.m.{next}\n"
        self.commit({"lib/m.slop": self.NEXT, "one.slop": first + second + "fn main()->Unit = ()\n", "two.slop": second + first + "fn main()->Unit = ()\n", "far.slop": first + "fn main()->Unit = ()\n"})
        self.write({"lib/m.slop": self.NEXT + "// More.\n"})
        self.assertEqual(self.changes(), [f"! {name}.slop after: one of its imports is missing: gone.x" for name in ("one", "two")])

    def test_affected_follows_transitive_imports_and_suite_rows_without_execution(self):
        suite = "hit\tapp.slop\t\t3\\n\t\t0\nother\tother.slop\t\t\t\t0\n"
        self.commit({"app.slop": self.MAIN, "other.slop": "fn main()->Unit = ()\n",
                     "lib/m.slop": "use lib.helper.{bump}\npub fn next(n:usize)->usize = bump(n)\n",
                     "lib/helper.slop": "pub fn bump(n:usize)->usize = n+1\n", "tests.tsv": suite})
        rev = self.commit({"lib/helper.slop": "pub fn bump(n:usize)->usize = n+2\n"})
        fail = self.temporary / "cc"
        fail.write_text(f"#!/bin/sh\ntouch '{self.temporary}/called'\nexit 99\n")
        fail.chmod(0o755)
        before = self.run_tool("HEAD~1", rev, "--affected", "--json", CC=str(fail))
        self.assertEqual(before.returncode, 0, before.stderr)
        result = json.loads(before.stdout)
        self.assertFalse(result["tested"])
        self.assertEqual(result["stale_checks"], [{"file": "app.slop", "changed": ["lib/helper.slop"], "removed": False}])
        self.assertEqual(result["affected_tests"], [{"name": "hit", **result["stale_checks"][0]}])
        self.write({"tests.tsv": "hit\tapp.slop\t\t3\\n\t\t1\n"})
        done = self.run_tool("--affected", "--suite", "tests.tsv", "--json", CC=str(fail))
        rows = json.loads(done.stdout)["affected_tests"]
        self.assertEqual([(r["name"], r["changed"], r["removed"]) for r in rows],
                         [("hit", ["tests.tsv"], False), ("other", ["tests.tsv"], True)])
        self.assertFalse((self.temporary / "called").exists())
        self.assertIn("Affected tests", self.run_tool("--affected", "--markdown").stdout)
        self.assertEqual(self.run_tool("HEAD", "--affected", "--strict").returncode, 2)

    def test_mapping_uses_the_default_suite_for_each_revision_and_respects_entry(self):
        first = "a\tone.slop\t\t\t\t0\nb\ttwo.slop\t\t\t\t0\n"
        program = "fn main()->Unit = ()\n"
        self.commit({"examples/tests.tsv": first, "one.slop": program, "two.slop": program})
        self.write({"two.slop": program + "// changed\n"})
        data = json.loads(self.run_tool("--affected", "--json").stdout)
        self.assertEqual((data["suite"], [r["name"] for r in data["affected_tests"]]), ("examples/tests.tsv", ["b"]))
        self.write({"tests.tsv": first.replace("one.slop", "one\\x2eslop")})
        data = json.loads(self.run_tool("--entry", "one.slop", "--affected", "--json").stdout)
        self.assertEqual(data["stale_checks"], [])
        self.assertEqual(data["affected_tests"], [{"name": "a", "file": "one.slop", "removed": False, "changed": ["tests.tsv"]}])
        self.write({"tests.tsv": "broken\n"})
        self.assertEqual(self.run_tool("--affected").returncode, 2)

    def test_unchecked_order_is_independent_of_worker_completion(self):
        names = [f"{letter}.slop" for letter in "zbdcefa"]
        self.commit({name: "fn main()->Unit = ()\n" for name in names})
        self.write({name: "fn main()->usize = true\n" for name in names})
        for seed in ("1", "2"):
            done = self.run_tool("HEAD", "--json", PYTHONHASHSEED=seed)
            rows = json.loads(done.stdout)["unchecked"]
            self.assertEqual([row["file"] for row in rows], sorted(names))

    def test_an_edit_during_the_checks(self):
        self.commit({"app.slop": self.MAIN, "lib/m.slop": self.NEXT})
        loud = self.temporary / "slopc"
        loud.write_text(f"#!/bin/sh\necho '// More.' >> '{self.work / 'app.slop'}'\nexec '{COMPILER}' \"$@\"\n")
        loud.chmod(0o755)
        self.write({"app.slop": self.MAIN + "\n"})
        done = self.run_tool("--std-root", str(COMPILER.parents[1] / "std"), SLOPC=str(loud))
        self.assertEqual((done.returncode, done.stdout, done.stderr), (2, "", "slop changes: a file changed during the checks. Run slop changes again\n"))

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
        commit = self.commit({})
        told = ["! ../std after: the standard library changed too. Use a --root that contains it"]
        self.assertEqual(self.changes("--root", "project", "--std-root", "std"), [])
        self.assertEqual(self.changes("--root", "project", "--std-root", "std", "HEAD~1", commit), told)
        self.write({"std/other.slop": "fn more()->Unit = ()\n"})
        self.assertEqual(self.changes("--root", "project", "--std-root", "std"), told)

    def test_one_entry(self):
        self.commit({"lib/m.slop": self.NEXT, "app.slop": self.MAIN, "two.slop": self.MAIN})
        self.write({"lib/m.slop": self.NEXT.replace("out==n+1", "out>n"), "two.slop": self.MAIN + "fn more()->Unit = ()\n"})
        rows = self.changes("--entry", "app.slop")
        self.assertTrue(any(row.startswith("! next has another clause: ensures out>n. It was ensures out==n+1. Its contract now allows more: next(") for row in rows), rows)
        self.assertIn("! two.slop after: --entry leaves it out", rows)
        self.write({"two.slop": self.MAIN})
        self.assertIn("two.slop after: --entry leaves out this program, which uses a changed file", self.changes("--entry", "app.slop"))
        self.assertEqual(self.run_tool("--entry", "lib/m.slop").returncode, 2)

    def test_unicode_separators_cannot_hide_a_test_regression(self):
        self.commit({"app.slop": 'fn main()->Unit = print_bytes("")\n', "tests.tsv": "t\tapp.slop\t\t\t\t0\n"})
        for mark in ("\u2028", "\u2029", "\u0085"):
            with self.subTest(mark=mark):
                self.write({"app.slop": f'fn main()->Unit = print_bytes("{mark}PASS t")\n'})
                self.assertIn("! t failed, and passed before", self.changes("--suite", "tests.tsv"))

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

    def test_choices_only_for_changed_contracts_and_a_new_mark(self):
        self.commit({"app.slop": self.MAIN, "lib/m.slop": self.NEXT})
        sort = "pub fn sort(mut xs:Vec[u32])->Unit !{state} ensures xs.len==old(xs.len) = ()\n"
        self.write({"lib/m.slop": self.NEXT+sort})
        done = self.run_tool("HEAD", "--strict", "--json")
        self.assertEqual(done.returncode, 0, done.stdout)
        choice, = json.loads(done.stdout)["outcomes"]
        self.assertEqual((choice["status"], choice["name"], choice["file"]), ("open", "sort", "lib/m.slop"))
        self.assertTrue(choice["confirmed"])
        self.assertEqual(len(choice["allowed"]), 2)
        self.assertNotEqual(*choice["allowed"])
        self.commit({"lib/m.slop": self.NEXT+sort})
        self.write({"lib/m.slop": self.NEXT+sort.replace("= ()", "= {}")})
        self.assertEqual(json.loads(self.run_tool("HEAD", "--json").stdout)["outcomes"], [])
        self.write({"lib/m.slop": self.NEXT+"// slop allow-choice\n"+sort})
        marked = self.run_tool("HEAD", "--strict", "--json")
        self.assertEqual(marked.returncode, 1, marked.stdout)
        result = json.loads(marked.stdout)
        self.assertTrue(result["outcomes"][0]["intended"])
        self.assertEqual([r["name"] for r in result["changes"] if r["regression"]], ["sort"])
        self.assertIn("(intentional)", self.run_tool("HEAD").stdout)

    def test_reports(self):
        self.module(self.NEXT, self.NEXT.replace("out==n+1", "out>n") + "fn more()->Unit = print_num(1)\n")
        head = self.git("rev-parse", "HEAD")[:12]
        plain = self.run_tool().stdout
        line = next(row for row in plain.splitlines() if row.startswith("! lib/m.slop:1 next "))
        self.assertRegex(line, r"^! lib/m\.slop:1 next has another clause: ensures out>n\. It was ensures out==n\+1\. Its contract now allows more: next\(n=\d+\) can give out=\d+$")
        witness = plain.split("Allowed results\n")[1].split("\n\n")[0]
        self.assertRegex(witness, r"^  lib/m.slop:1 next allows more than one result for the same input\n"
                                  r"    next\(n=\d+\)\n    → out=\d+\n    → out=\d+$")
        self.assertEqual(plain, f"""\
{head} to the working tree: 1 Slop file changed, 1 regression

Contracts
{line}

Types and signatures
  lib/m.slop:5 more is new and can use io

Allowed results
{witness}

{self.UNTESTED}
""")
        self.assertEqual(self.run_tool("--markdown").stdout, f"""\
### Slop changes

{head} to the working tree: 1 Slop file changed, 1 regression

**Contracts**

- ❌ `{line[2:]}`

**Types and signatures**

- `lib/m.slop:5 more is new and can use io`

**Allowed results**

- `{" ".join(line[2:] for line in witness.splitlines())}`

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

    def test_strict_requires_base(self):
        self.commit({"app.slop": "fn main()->Unit = ()\n"})
        for arguments in (("--strict",), ("--strict", "--json"), ("..HEAD", "--strict"), ("...HEAD", "--strict"), ("...", "--strict")):
            with self.subTest(arguments):
                done = self.run_tool(*arguments)
                self.assertEqual(done.returncode, 2)
                body = done.stderr if "--json" in arguments else done.stderr
                self.assertIn("BASE", body)
                if "--json" in arguments:
                    self.assertEqual(json.loads(done.stderr)["code"], "usage")
        self.assertEqual(self.run_tool("HEAD", "--strict").returncode, 0)

    def test_sharper_equivalent_and_json_contract_fields(self):
        bank = ("pub fn limit()->u32 !{}\n  ensures out==500\n= 500\n"
                "pub fn payout(n:u32)->u32 !{}\n  requires n<=1000\n  ensures out<=limit()\n  ensures n<=limit() ==> out==n\n"
                "= if n<=limit() then n else limit()\n"
                "fn main()->Unit = print_num(payout(10))\n")
        # Sharper postcondition + dropped precondition both pass without regression.
        sharper = bank.replace("  requires n<=1000\n", "").replace(
            "  ensures out<=limit()\n", "  ensures out<=limit() && (n>limit() ==> out==limit())\n")
        self.commit({"bank.slop": bank})
        self.write({"bank.slop": sharper})
        done = self.run_tool("HEAD", "--strict", "--json")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        result = json.loads(done.stdout)
        self.assertTrue(result["passed"])
        contract_rows = [row for row in result["changes"] if row["kind"] == "contract"]
        self.assertTrue(contract_rows)
        for row in contract_rows:
            self.assertEqual((row["regression"], row["answer"], row["more"]), (False, "kept", True))
            self.assertIn("keeps every old promise and says more", row["message"])
        # Rewritten with the same meaning (inlining helper) passes with more=False.
        self.write({"bank.slop": bank.replace("<=limit()", "<=500")})
        done = self.run_tool("HEAD", "--strict", "--json")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        contract_rows = [row for row in json.loads(done.stdout)["changes"] if row["kind"] == "contract"]
        self.assertTrue(contract_rows)
        for row in contract_rows:
            self.assertEqual((row["regression"], row["answer"], row["more"]), (False, "kept", False))
            self.assertIn("still says the same", row["message"])
        # Weaker postcondition fails with confirmed example in JSON.
        self.write({"bank.slop": bank.replace("out<=limit()", "out<=2*limit()").replace("else limit()", "else 2*limit()")})
        done = self.run_tool("HEAD", "--strict", "--json")
        self.assertEqual(done.returncode, 1)
        row = next(row for row in json.loads(done.stdout)["changes"] if row["kind"] == "contract")
        self.assertEqual((row["regression"], row["answer"]), (True, "weaker"))
        self.assertIn("example", row)
        self.assertGreater(row["example"]["outcome"]["out"], 500)

    def test_unused_proved_function_including_renamed_entry(self):
        bank = "pub fn payout(n:u32)->u32 !{}\n  ensures out<=500\n= if n<=500 then n else 500\n"
        app = "use bank.{payout}\nfn helper(n:u32)->u32 = n+1\nfn main()->Unit = {\n  print_num(helper(1))\n  print_num(payout(10))\n}\n"
        dropped = "fn helper(n:u32)->u32 = n+1\nfn main()->Unit = {\n  print_num(helper(1))\n  print_num(10)\n}\n"
        rows = self.edit({"bank.slop": bank, "old_main.slop": app}, {"old_main.slop": None, "new_main.slop": dropped})
        self.assertIn("payout isn't called by the program new_main.slop any more, and its contract only covers calls", rows)

    def test_record_where_clauses_and_declaration_changes(self):
        # Adding private + where to a previously public record must not silently pass --strict.
        before = "pub type Box = {x:u32}\npub fn wrap(x:u32)->Box !{} = Box(x)\nfn main()->Unit = print_num(wrap(1).x)\n"
        after = "pub type Box = private {x:u32} where x<10\npub fn wrap(x:u32)->Box !{} = Box(if x<10 then x else 0)\nfn main()->Unit = print_num(wrap(1).x)\n"
        rows = self.edit({"app.slop": before}, {"app.slop": after})
        self.assertTrue(any(row.startswith("! Box has a new clause: where x<10. Can't tell if it still allows the same values:") for row in rows), rows)
        # Tightening a where clause is weaker (no longer allows a value).
        tighter = after.replace("x<10", "x<5")
        self.commit({"app.slop": after})
        self.write({"app.slop": tighter})
        done = self.run_tool("HEAD", "--strict", "--json")
        self.assertEqual(done.returncode, 1)
        row = next(row for row in json.loads(done.stdout)["changes"] if row["kind"] == "contract")
        self.assertEqual((row["answer"], row["example"]["allowed"]), ("weaker", False))
        # Replacing a record with a where clause by a union stays a regression without crashing.
        union = "pub type Box = One(u32) | Empty\npub fn wrap(x:u32)->Box !{} = One(x)\nfn main()->Unit = { let b=wrap(1)\n  () }\n"
        self.write({"app.slop": union})
        rows = self.changes()
        self.assertTrue(any(row.startswith("! Box no longer has where x<10. Can't tell") for row in rows), rows)
        self.assertFalse(any("KeyError" in row for row in rows), rows)

    def test_laws_and_input_only_ensures(self):
        # Laws with varied Boolean forms, semantic disguises, helper edits, and wrapper records are all refused.
        for label, clause in (("plain", "out==true"), ("parens", "(out)==(true)"), ("neq", "out!=false"),
                              ("conj", "(out==true) && true"), ("eq1", "out==(1==1)"), ("implies", "true ==> out"),
                              ("taut", "out==(n==n)")):
            with self.subTest(label=label):
                before = f"pub fn law(n:u32)->Bool !{{}}\n  ensures {clause}\n= n+0==n\nfn main()->Unit = ()\n"
                after = before.replace("= n+0==n", "= true")
                rows = self.edit({"app.slop": before}, {"app.slop": after})
                self.assertTrue(any(row.startswith("! law is a law, so its body is its promise") for row in rows), rows)
        # Rewriting a disguised law's ensures clause while gutting its body is also refused.
        before = "pub fn law(n:u32)->Bool !{}\n  ensures true ==> out\n= n+0==n\nfn main()->Unit = ()\n"
        after = "pub fn law(n:u32)->Bool !{}\n  ensures out\n= true\nfn main()->Unit = ()\n"
        rows = self.edit({"app.slop": before}, {"app.slop": after})
        self.assertTrue(any(row.startswith("! law is a law, so its body is its promise") for row in rows), rows)
        # A law with a second, weaker clause cannot be gutted either.
        before = "pub fn law(n:u32)->Bool !{}\n  requires n<10\n  ensures out==true\n  ensures n<5 ==> out\n= n+0==n\nfn main()->Unit = ()\n"
        after = before.replace("ensures out==true", "ensures out").replace("= n+0==n", "= true")
        rows = self.edit({"app.slop": before}, {"app.slop": after})
        self.assertTrue(any(row.startswith("! law is a law, so its body is its promise") for row in rows), rows)
        # A law calling a constant-true helper or returning a Bool wrapper record is also refused.
        before = "fn yes()->Bool !{}\n  ensures out==true\n= true\npub fn law(n:u32)->Bool !{}\n  ensures out==yes()\n= n+0==n\nfn main()->Unit = ()\n"
        rows = self.edit({"app.slop": before}, {"app.slop": before.replace("= n+0==n", "= true")})
        self.assertTrue(any(row.startswith("! law is a law, so its body is its promise") for row in rows), rows)
        before = "pub type Prop = {ok:Bool}\npub fn law(n:u32)->Prop !{}\n  ensures out.ok\n= Prop(n+0==n)\nfn main()->Unit = ()\n"
        rows = self.edit({"app.slop": before}, {"app.slop": before.replace("Prop(n+0==n)", "Prop(true)")})
        self.assertTrue(any(row.startswith("! law is a law, so its body is its promise") for row in rows), rows)
        # Honest body refactors of a non-law Bool predicate or mut-constraining Bool function still pass.
        before = "pub fn small(n:u32)->Bool !{}\n  ensures out==(n<10)\n= n<10\nfn main()->Unit = ()\n"
        self.assertEqual(self.edit({"app.slop": before}, {"app.slop": before.replace("= n<10", "= !(n>=10)")}), [])
        before = "pub fn bump(mut x:u32)->Bool !{state}\n  requires x<10\n  ensures out && x==old(x)+1\n= { x=x+1\n  true }\nfn main()->Unit = { let mut v:u32=0\n  let _=bump(mut v) }\n"
        self.assertEqual(self.edit({"app.slop": before}, {"app.slop": before.replace("x=x+1", "x=1+x")}), [])
        # Editing a helper that a law's body calls is also a regression.
        before = "fn check_it(n:u32)->Bool !{} = n+0==n\npub fn law(n:u32)->Bool !{}\n  ensures out\n= check_it(n)\nfn main()->Unit = ()\n"
        rows = self.edit({"app.slop": before}, {"app.slop": before.replace("= n+0==n", "= true")})
        self.assertTrue(any(row.startswith("! law is a law, and its body depends on check_it, which changed") for row in rows), rows)
        # Disguising a law with a vacuous input conjunct is refused immediately.
        before = "pub fn law(n:u32)->Bool !{}\n  ensures out==true\n= n+0==n\nfn main()->Unit = ()\n"
        rows = self.edit({"app.slop": before}, {"app.slop": before.replace("ensures out==true", "ensures out==true && (n==n)")})
        self.assertTrue(any(row.startswith("! law was proved") and "true for every well-typed result" in row for row in rows), rows)
        # Input-only ensures clauses (even with && out==out or old(mut_param)) cannot be called kept.
        before = "pub fn f(n:u32)->u32 !{}\n  requires n<10\n  ensures n<10 && out==out\n= 0\nfn main()->Unit = print_num(f(1))\n"
        rows = self.edit({"app.slop": before}, {"app.slop": before.replace("ensures n<10 && out==out", "ensures out==0")})
        self.assertTrue(any("only speaks about the inputs, like a law" in row and row.startswith("! ") for row in rows), rows)
        before_mut = "fn f(mut x:u32)->u32 !{state}\n  requires x<10\n  ensures old(x)<10\n  ensures out==0 && x==old(x)\n= 0\npub fn main()->usize !{state}\n  ensures out==0\n= { let mut v:u32=1\n  usize(f(mut v)) }\n"
        rows = self.edit({"app.slop": before_mut}, {"app.slop": before_mut.replace("  ensures old(x)<10\n", "")})
        self.assertTrue(any("only speaks about the inputs, like a law" in row and row.startswith("! ") for row in rows), rows)
        # Pure output-type tautologies (u8 >= 0 or a record where invariant) can still be sharpened honestly.
        before = "pub fn f(x:u8)->u8 !{}\n  requires x<100\n  ensures out>=0\n= x+1\nfn main()->Unit = print_num(usize(f(1)))\n"
        rows = self.edit({"app.slop": before}, {"app.slop": before.replace("ensures out>=0", "ensures out==x+1")})
        self.assertTrue(rows and all(not row.startswith("! ") for row in rows), rows)
        before = "pub type Pos = private {v:u8} where v>0\npub fn f(x:u8)->Pos !{}\n  ensures out.v>0\n= Pos(1)\nfn main()->Unit = print_num(usize(f(1).v))\n"
        rows = self.edit({"app.slop": before}, {"app.slop": before.replace("ensures out.v>0", "ensures out.v==1")})
        self.assertTrue(rows and all(not row.startswith("! ") for row in rows), rows)
        # Rewording an Option contract passes; gutting an Option[Bool] law is refused.
        before = "use std.option.{Option}\nfn f(n:usize)->Option[usize] !{}\n  ensures match out { Some(x) => x==n && n>5, None => n<=5 }\n= if n<=5 then None else Some(n)\nfn main()->usize !{}\n  ensures out==0\n= 0\n"
        rows = self.edit({"app.slop": before}, {"app.slop": before.replace("n<=5", "n<6", 1)})
        self.assertTrue(rows and all(not row.startswith("! ") for row in rows), rows)
        before_opt_law = "use std.option.{Option}\npub fn law(n:u32)->Option[Bool] !{}\n  ensures out==Some(true)\n= Some(n+0==n)\nfn main()->Unit = ()\n"
        rows = self.edit({"app.slop": before_opt_law}, {"app.slop": before_opt_law.replace("Some(n+0==n)", "Some(true)")})
        self.assertTrue(any(row.startswith("! law is a law, so its body is its promise") for row in rows), rows)

    def test_generics_mut_stream_collision_and_contradictions(self):
        # Generic arity change with differing first type argument reports signature changed, not missing use.
        before = "pub fn f[A:Copy](x:A)->u8 !{}\n  ensures out==1\n= 1\nfn main()->Unit = print_num(f(u8(1)))\n"
        after = "pub fn f[A:Copy,B:Copy](x:A,y:B)->u8 !{}\n  ensures out==2\n= 2\nfn main()->Unit = print_num(f(u16(1),true))\n"
        rows = self.edit({"app.slop": before}, {"app.slop": after})
        self.assertTrue(any("its signature changed" in row and row.startswith("! ") for row in rows), rows)
        # Narrowing a generic type bound without changing clauses is a regression; widening it passes.
        wide = "pub fn f[T](x:T)->u8 !{}\n  ensures out==1\n= 1\nfn main()->Unit = print_num(f(u8(1)))\n"
        narrow = wide.replace("[T]", "[T:Copy]")
        rows = self.edit({"app.slop": wide}, {"app.slop": narrow})
        self.assertTrue(any("it takes fewer types now" in row and row.startswith("! ") for row in rows), rows)
        rows = self.edit({"app.slop": narrow}, {"app.slop": wide})
        self.assertTrue(rows and all(not row.startswith("! ") for row in rows), rows)
        # Generic with two instances where one gets weaker reports weaker.
        before = "pub fn clip[T:Copy](x:T,n:u8)->u8 !{}\n  ensures out<=10\n= if n<=10 then n else 10\nfn main()->Unit = print_num(clip(u8(1),5)+clip(u16(1),5))\n"
        after = before.replace("10", "20")
        rows = self.edit({"app.slop": before}, {"app.slop": after})
        self.assertTrue(any(row.startswith("! clip has another clause:") and "Its contract now allows more: clip[" in row for row in rows), rows)
        # Renaming a mut parameter to stdout while old contract mentions stdout must not raise KeyError.
        before = "pub fn f(mut s:usize)->usize !{io,state}\n  ensures s==0 && out==s && stdout==\"\"\n= { s=0\n  0 }\nfn main()->Unit = { let mut x:usize=1\n  print_num(f(mut x)) }\n"
        after = "pub fn f(mut stdout:usize)->usize !{io,state}\n  ensures stdout==1 && out==1\n= { stdout=1\n  1 }\nfn main()->Unit = { let mut x:usize=1\n  print_num(f(mut x)) }\n"
        rows = self.edit({"app.slop": before}, {"app.slop": after})
        self.assertTrue(any(row.startswith("! f has another clause:") and "allows more" in row for row in rows), rows)
        self.assertFalse(any("Slop could not read" in row for row in rows), rows)
        # Unproved contradictory ensures stays a regression.
        before = "pub fn f(n:u8)->u8 !{}\n  ensures out<=10\n= if n<=10 then n else 10\nfn main()->Unit = print_num(f(1))\n"
        after = before.replace("ensures out<=10", "ensures out<0")
        rows = self.edit({"app.slop": before}, {"app.slop": after})
        self.assertTrue(any(row.startswith("! f has another clause:") and "isn't proved in the new version" in row for row in rows), rows)

    def test_changed_contracts_differential_oracle(self):
        """Compare lab/changed_contracts.py against brute-force enumeration over a bounded domain, with and without Z3."""
        sys.path.insert(0, str(ROOT))
        from lab import changed_contracts  # noqa: E402

        rng = random.Random(20261226)
        dom = list(range(12))
        ops = (("<", lambda a, b: a < b), ("<=", lambda a, b: a <= b), ("==", lambda a, b: a == b),
               ("!=", lambda a, b: a != b), (">=", lambda a, b: a >= b), (">", lambda a, b: a > b))
        in_preds = [(f"a.v{op}{c}", lambda x, o=None, c=c, fn=fn: fn(x, c)) for c in (0, 1, 3, 6, 10) for op, fn in ops]
        out_preds = ([(f"out.v{op}{c}", lambda x, o, c=c, fn=fn: fn(o, c)) for c in (0, 1, 3, 6, 10) for op, fn in ops]
                     + [(f"out.v{op}a.v", lambda x, o, fn=fn: fn(o, x)) for op, fn in ops]
                     + [("out.v==a.v+1", lambda x, o: o == x + 1), ("out.v<=2*a.v", lambda x, o: o <= 2 * x)])

        def formula(preds, depth=1):
            if depth == 0 or rng.random() < 0.45:
                return rng.choice(preds)
            s1, f1 = formula(preds, depth - 1)
            s2, f2 = formula(preds, depth - 1)
            op = rng.choice(("&&", "||", "==>"))
            if op == "&&":
                return f"({s1} && {s2})", lambda x, o=None, f1=f1, f2=f2: f1(x, o) and f2(x, o)
            if op == "||":
                return f"({s1} || {s2})", lambda x, o=None, f1=f1, f2=f2: f1(x, o) or f2(x, o)
            return f"({s1} ==> {s2})", lambda x, o=None, f1=f1, f2=f2: (not f1(x, o)) or f2(x, o)

        old_dir, new_dir = self.temporary / "oracle_old", self.temporary / "oracle_new"
        old_dir.mkdir()
        new_dir.mkdir()
        questions, types, old_progs, new_progs, truth = [], [], [], [], []
        for i in range(60):
            op_s, op_f = formula(in_preds, 1)
            oq_s, oq_f = formula(out_preds, 1)
            if rng.random() < 0.5:
                if rng.random() < 0.5:
                    np_s, np_f = op_s, op_f
                    nq_s, nq_f = formula(out_preds, 1)
                else:
                    np_s, np_f = formula(in_preds, 1)
                    nq_s, nq_f = oq_s, oq_f
            else:
                np_s, np_f = formula(in_preds, 1)
                nq_s, nq_f = formula(out_preds, 1)
            old_inputs = [x for x in dom if op_f(x)]
            new_inputs = [x for x in dom if np_f(x)]
            old_sat = bool(old_inputs) and all(any(oq_f(x, o) for o in dom) for x in old_inputs)
            new_sat = bool(new_inputs) and all(any(nq_f(x, o) for o in dom) for x in new_inputs)
            weaker = bool(old_inputs) and (
                any(not np_f(x) for x in old_inputs)
                or any(nq_f(x, o) and not oq_f(x, o) for x in old_inputs for o in dom))
            more = (not weaker) and bool(old_inputs) and (
                any(not op_f(x) for x in new_inputs)
                or any(oq_f(x, o) and not nq_f(x, o) for x in new_inputs for o in dom))
            of, nf = old_dir / f"c{i}.slop", new_dir / f"c{i}.slop"
            for path, pre_s, post_s in ((of, op_s, oq_s), (nf, np_s, nq_s)):
                path.write_text(f"pub type D = private {{v:u8}} where v<=11\npub fn f(a:D)->D !{{}}\n  requires {pre_s}\n  ensures {post_s}\n= a\nfn main()->Unit = {{ let d=D(0)\n  () }}\n")
            questions.append([[str(of), "f"], [str(nf), "f"]])
            types.append([[str(of), "D"], [str(nf), "D"]])
            old_progs.append({"file": str(of), "root": str(old_dir), "std_root": None, "proved": [[str(of), "f"]] if old_sat else [], "asked": [[str(of), "f"]]})
            new_progs.append({"file": str(nf), "root": str(new_dir), "std_root": None, "proved": [[str(nf), "f"]] if new_sat else [], "asked": [[str(nf), "f"]]})
            truth.append((i, bool(old_inputs), new_sat, weaker, more, op_f, oq_f, np_f, nq_f))
        request = {"compiler": str(COMPILER), "questions": questions, "types": types, "old": old_progs, "new": new_progs}
        # Always verify local (no-Z3) mode, plus default (Z3 if installed) mode.
        modes = [True]
        try:
            changed_contracts.verified.solver_errors(False)
            modes.insert(0, False)
        except changed_contracts.Failure:
            pass
        for local in modes:
            with self.subTest(local=local):
                if local:
                    done = subprocess.run([sys.executable, "-S", str(ROOT / "lab/changed_contracts.py")],
                                          input=json.dumps(request), capture_output=True, text=True, check=True)
                    answers = json.loads(done.stdout)
                else:
                    answers = changed_contracts.review(request)
                seen = Counter(row["answer"] for row in answers)
                self.assertGreater(seen["kept"], 0, seen)
                self.assertGreater(seen["weaker"], 0, seen)
                for (i, has_old, new_sat, weaker, more, op_f, oq_f, np_f, nq_f), res in zip(truth, answers, strict=True):
                    if not has_old:
                        self.assertEqual(res["answer"], "unknown", (i, res))
                    elif res["answer"] == "kept":
                        self.assertFalse(weaker, (i, res))
                        self.assertTrue(new_sat, (i, res))
                        if res["more"] is not None:
                            self.assertEqual(res["more"], more, (i, res))
                    elif res["answer"] == "weaker":
                        self.assertTrue(weaker, (i, res))
                        for problem in res["problems"]:
                            if "example" not in problem:
                                continue
                            ex = problem["example"]
                            x = ex["inputs"]["a"]["v"]
                            self.assertTrue(0 <= x <= 11 and op_f(x), (i, ex))
                            if "outcome" not in ex:
                                self.assertFalse(np_f(x), (i, ex))
                            else:
                                o = ex["outcome"]["out"]["v"]
                                self.assertTrue(0 <= o <= 11 and nq_f(x, o) and not oq_f(x, o), (i, ex))


if __name__ == "__main__":
    unittest.main()
