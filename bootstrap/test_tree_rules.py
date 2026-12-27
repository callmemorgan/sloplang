"""Local and supplied ignore rules through both compilers and the POSIX runtime."""

import errno
import os
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import unittest

from bootstrap.program_test import PYTHON_COMPILER, ROOT, build_c
from bootstrap.sources import compiler_path


HIDE_SORT = 1 | 32
LOCAL = HIDE_SORT | 2 | 64
READ = 8
NO_VCS = 256
DIRS_ONLY = 2048
INHERIT = 16384

PROGRAM = """
fn main(in rules:[u8])->Unit = {
  let t = scan_tree_rules(arg(0),parse_num(arg(1)),parse_num(arg(2)),
                          parse_num(arg(3)),parse_num(arg(4)),rules)
  print_bytes(rules)
  for i in 0..tree_len(t) {
    if tree_kind(t,i)==1 then {
      print_bytes(tree_path(t,i))
      write_byte(9)
      write_num(tree_size(t,i))
      write_byte(9)
      print_line(tree_bytes(t,i))
    } else ()
  }
}
"""


UNREAD = """use std.fs.{last_file_walk}
fn main()->Unit = {
  let t = scan_tree_rules(arg(0),parse_num(arg(1)),1,4,0,"")
  for i in 0..tree_len(t) {
    if tree_kind(t,i)==1 { print_line(tree_path(t,i)) }
  }
  let failure = last_file_walk()
  if failure.code!=0 {
    print_bytes(failure.path)
    print_bytes(": ")
    print_line(error_text(failure.code))
  }
}
"""


class RuleChecks:
    @classmethod
    def setUpClass(cls):
        cls.exe = Path(cls.enterClassContext(tempfile.TemporaryDirectory())) / "rules"
        code = subprocess.check_output(cls.compiler, input=PROGRAM.encode(), cwd=cls.exe.parent, timeout=10)
        build_c(cls.exe, code)

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def put(self, name, data=b"x"):
        path = self.work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def scan(self, root="tree", flags=LOCAL, policy=0, rules=b"", cap=4, jobs=4, cwd="."):
        result = subprocess.run([self.exe, root, str(flags), str(jobs), str(cap), str(policy)],
                                cwd=self.work / cwd, input=rules, capture_output=True, timeout=10)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        # The Slop caller must be able to reuse its original byte slice.
        self.assertEqual(result.stdout[:len(rules)], rules)
        records = {}
        for line in result.stdout[len(rules):].splitlines():
            name, size, content = line.split(b"\t", 2)
            path = os.fsdecode(name)
            self.assertNotIn(path, records)
            records[path] = (int(size), content)
        if flags & 32:
            self.assertEqual(list(records), sorted(records, key=lambda p: os.fsencode(p).split(b"/")))
        return records

    def test_local_rule_switches_are_independent(self):
        for name in ("dot", "rg", "vcs", "info", "ok"):
            self.put("tree/" + name)
        self.put("tree/.ignore", b"dot\n")
        self.put("tree/.rgignore", b"rg\n")
        self.put("tree/.gitignore", b"vcs\n")
        self.put("tree/.git/info/exclude", b"info\n")
        for flags, policy, extra in [(LOCAL, 0, []), (LOCAL, 1, ["dot", "rg"]),
                                     (LOCAL, 2, ["info"]), (LOCAL, 3, ["dot", "rg", "info"]),
                                     (LOCAL | NO_VCS, 4, ["vcs", "info"])]:
            with self.subTest(flags=flags, policy=policy):
                self.assertEqual(set(self.scan(flags=flags, policy=policy)),
                                 {"tree/ok"} | {"tree/" + n for n in extra})

    def test_indirect_git_directories(self):
        self.put("store/info/exclude", b"info\n")
        self.put("store/worktrees/one/commondir", b"../..\n")
        gitdir = os.fsencode(self.work / "store")
        for name, marker, kept in [
                ("worktree", b"gitdir: ../../store/worktrees/one\n", ["ok"]),
                ("module", b"gitdir: ../../store\r\n", ["ok"]),
                ("absolute", b"gitdir: " + gitdir, ["ok"]),
                ("directory", self.work / "store", ["ok"]),
                ("pointer", self.work / "tree/module/.git", ["ok"]),
                ("missing", b"gitdir: ../../nowhere\n", ["info", "ok"]),
                ("empty", b"gitdir: ", ["info", "ok"]),
                ("other", b"../../store\n", ["info", "ok"]),
                ("dangling", Path("nowhere"), ["info", "ok", "vcs"])]:
            for leaf in ("info", "ok", "vcs"):
                self.put(f"tree/{name}/{leaf}")
            self.put(f"tree/{name}/.gitignore", b"vcs\n")
            if isinstance(marker, bytes):
                self.put(f"tree/{name}/.git", marker)
            else:
                (self.work / "tree" / name / ".git").symlink_to(marker)
            expected = [f"tree/{name}/{leaf}" for leaf in kept]
            for flags in (LOCAL, LOCAL | INHERIT):
                with self.subTest(name=name, flags=flags):
                    self.assertEqual(list(self.scan(f"tree/{name}", flags)), expected)

    @unittest.skipUnless(hasattr(os, "O_PATH") and os.geteuid(), "needs O_PATH and an ordinary user")
    def test_ancestors_only_need_search_permission(self):
        self.put("tree/.git/info/exclude", b"info\n")
        self.put("tree/.gitignore", b"outer\n")
        self.put("tree/in/.gitignore", b"inner\n")
        for name in ("info", "outer", "inner", "ok"):
            self.put("tree/in/" + name)
        dirs = [self.work / name for name in ("tree/.git/info", "tree/.git", "tree")]
        for path in reversed(dirs):
            self.addCleanup(path.chmod, 0o755)
        for mode in (0o755, 0o311):
            for path in dirs:
                path.chmod(mode)
            with self.subTest(mode=oct(mode)):
                self.assertEqual(list(self.scan("tree/in", LOCAL | INHERIT)), ["tree/in/ok"])
                self.assertEqual(list(self.scan("tree/in")), ["tree/in/info", "tree/in/ok", "tree/in/outer"])

    def test_only_an_odd_run_of_backslashes_quotes_a_trailing_space(self):
        for name in ("a", "a ", "b", "b ", "c\\", "c\\ ", "d\\", "d\\ "):
            self.put("tree/" + name)
        self.put("tree/.ignore", b"a  \nb\\ \nc\\\\ \nd\\\\\\ \n")
        self.assertEqual(set(self.scan()), {"tree/" + n for n in ("a ", "b", "c\\ ", "d\\")})

    def test_repo_boundary_preserves_dot_and_explicit_rules(self):
        self.put("tree/.gitignore", b"git\n")
        self.put("tree/.ignore", b"dot\n")
        self.put("tree/nested/.git/config")
        for prefix in ("tree/", "tree/nested/"):
            for name in ("git", "dot", "extra"):
                self.put(prefix + name)
        rules = b"extra\n"
        self.assertEqual(list(self.scan(rules=rules)), ["tree/git", "tree/nested/git"])
        self.assertEqual(list(self.scan(policy=4, rules=rules)), ["tree/nested/git"])

    def test_precedence_and_case_folding(self):
        for name in ("allow.git", "allow.info", "allow.dot", "allow.rg", "deny.local",
                     "case.GIT", "case.INFO", "case.DOT", "case.RG", "case.EXTRA", "keep.extra"):
            self.put("tree/" + name)
        self.put("tree/.gitignore", b"!allow.git\ncase.git\n")
        self.put("tree/.git/info/exclude", b"!allow.info\ncase.info\n")
        self.put("tree/.ignore", b"!allow.dot\ndeny.local\ncase.dot\n")
        self.put("tree/.rgignore", b"!allow.rg\ncase.rg\n")
        rules = b"allow.*\n!deny.local\n*.extra\r\n!keep.extra"
        kept = {"tree/allow." + ext for ext in ("rg", "git", "info", "dot")} | {"tree/keep.extra"}
        self.assertEqual(set(self.scan(rules=rules, policy=8)), kept)
        self.assertEqual(set(self.scan(rules=rules)), kept | {
            "tree/case." + ext for ext in ("RG", "GIT", "INFO", "DOT", "EXTRA")})

    def test_case_folding_inside_bracket_classes(self):
        names = {"[u]", "Q", "r", "7"}
        for name in names:
            self.put("tree/" + name)
        for rule, hidden in [("[[:upper:]]", {"Q", "r"}), ("[[:lower:]]", {"Q", "r"}),
                             ("[^[:upper:]]", {"7"}), ("[7[:upper:]]", {"Q", "r", "7"}),
                             ("[P-Q]", {"Q"}), ("[[:UPPER:]]", set()),
                             ("\\[[:upper:]]", {"[u]"})]:
            with self.subTest(rule=rule):
                self.assertEqual(set(self.scan(policy=8, rules=rule.encode())),
                                 {"tree/" + n for n in names - hidden})

    def test_literal_tails_of_rules(self):
        names = {"bar", "xbar", "src/a/out", "src/a/xout", "src/out/bar", "src/a*", "src/xa*", "src/ab",
                 "x.o", "a.O", "a.ob", "o", "a]b"}
        for name in names:
            self.put("tree/build/" + name)
        for rule, hidden in [("**/bar", {"bar", "src/out/bar"}), ("**/a/**", {"src/a/out", "src/a/xout"}),
                             ("build/src/**/out", {"src/a/out", "src/out/bar"}), ("**/src/**/out/bar", {"src/out/bar"}),
                             ("a\\*", {"src/a*"}), ("[a-z]*\\*", {"src/a*", "src/xa*"}),
                             ("[xa].o", {"x.o"}), ("*[.]O", {"a.O"}), ("*]b", {"a]b"}),
                             # A tail in a parent's rule can reach above the root.
                             ("/build/x.o", {"x.o"}), ("build/**/bar", {"bar", "src/out/bar"})]:
            self.put("tree/.ignore", rule.encode())
            with self.subTest(rule=rule):
                self.assertEqual(set(self.scan(".", LOCAL | INHERIT, cwd="tree/build")),
                                 {"./" + n for n in names - hidden})
        self.put("tree/.ignore", b"X.O\n**/SRC/**/*OUT\n")
        self.assertEqual(set(self.scan(".", LOCAL | INHERIT, 8, b"/[A]*B\n", cwd="tree/build")),
                         {"./bar", "./xbar", "./src/a*", "./src/xa*", "./src/ab", "./a.O", "./o"})

    def test_many_rules_do_not_match_every_name_in_full(self):
        for i in range(5000):
            self.put(f"tree/f{i}.TXT", b"")
        # Rules apply from the last one, so every name goes through them all.
        rules = "*[1-9].txt\n" + "".join(f"name{i}\n*.gen{i}\n**/out{i}/*.o\n" for i in range(8000))
        before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime
        found = self.scan(flags=HIDE_SORT, policy=8, rules=rules.encode(), jobs=1)
        self.assertLess(resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime - before, 1)
        self.assertEqual(set(found), {f"tree/f{i}.TXT" for i in range(0, 5000, 10)})

    def test_explicit_rules_use_working_directory_even_without_local_rules(self):
        for name in ("temporary", "sub/temporary", "sub/debug.LOG", "cache/file", "ok"):
            self.put("tree/" + name)
        rules = b"# custom\n/tree/temporary\ntree/**/DEBUG.log\ncache/\n"
        for root in ("tree", "./tree", str(self.work / "tree")):
            with self.subTest(root=root):
                self.assertEqual(list(self.scan(root, HIDE_SORT, 8, rules)),
                                 [root + "/ok", root + "/sub/temporary"])
        # A positive include glob may override a leaf but cannot reopen a pruned directory.
        self.assertEqual(list(self.scan(flags=LOCAL | DIRS_ONLY, policy=8, rules=rules)),
                         ["tree/ok", "tree/sub/debug.LOG", "tree/sub/temporary", "tree/temporary"])
        # A root above the working directory does not move the anchor.
        self.put("tree/sub2/temporary")
        root = self.work.resolve() / "tree"
        rules = b"/TEMPORARY\n" + os.fsencode(root / "ok")
        names = ["cache/file", "ok", "sub/debug.LOG", "sub/temporary", "sub2/temporary", "temporary"]
        for cwd, hidden in [("tree/sub", "sub/temporary"), ("tree/sub2", "sub2/temporary"), ("/", "ok")]:
            with self.subTest(cwd=cwd):
                self.assertEqual(list(self.scan(str(root), HIDE_SORT, 8, rules, cwd=cwd)),
                                 [str(root / n) for n in names if n != hidden])

    def test_parallel_rules_and_size_limit(self):
        expected = {}
        for i in range(100):
            path = f"tree/item-{i}"
            data = b"x" * (i % 7)
            self.put(path, data)
            if i % 10 != 0:
                expected[path] = (len(data), data if len(data) <= 4 else b"")
        rules = b"item-*0\n"
        for jobs in (1, 8):
            self.assertEqual(self.scan(flags=LOCAL | READ, rules=rules, jobs=jobs), expected)
        # An explicitly selected root bypasses ignore and prefetch limits.
        self.assertEqual(self.scan("tree/item-20", LOCAL | READ, rules=rules),
                         {"tree/item-20": (6, b"xxxxxx")})

    def test_component_choices_and_malformed_lines(self):
        for name in ("src/a.rs", "lib/sub/b.MD", "lib/sub/x.py", "other/c.rs",
                     "drop.txt", "drop.bak", "first", "last", "keep"):
            self.put("tree/" + name)
        self.put("tree/.ignore", b"drop.{txt,bak}\n")
        rules = b"first\nkeep\0more\nTREE/{src,lib}/**/*.{rs,md}\nlast\n"
        self.assertEqual(list(self.scan(policy=8, rules=rules)),
                         ["tree/keep", "tree/lib/sub/x.py", "tree/other/c.rs"])

    def test_an_included_dot_name_is_not_hidden(self):
        leaves = ["a", ".e", ".h/f", ".h/.g", ".h/.in/z", "n/a", "n/.e", "n/.d/x/y", "n/m/.e", "n/m/b"]
        plain = ["a", "n/a", "n/m/b"]
        for i in range(400):
            plain.append(f"n/many/{i}")
        for name in leaves + plain:
            self.put("tree/" + name)
        for file, rules, shown in [
                (".ignore", b"!keep\n!*/a\n", []),
                (".ignore", b"!.h\n", [".h/f"]),
                (".rgignore", b"!.h/\n!/n/.d\n", [".h/f", "n/.d/x/y"]),
                (".ignore", b"!.*\n.e\n", [".h/f", ".h/.g", ".h/.in/z", "n/.d/x/y", ".ignore"]),
                (".gitignore", b"!n/**/.e\n", ["n/.e", "n/m/.e"]),
                (".ignore", b"![.]e\n!\\.h\n!?d\n", [".e", ".h/f", "n/.e", "n/.d/x/y", "n/m/.e"]),
                # Below a directory that stays hidden, no rule applies.
                (".ignore", b"!.h/.in/z\n!.d/\n", ["n/.d/x/y"]),
                # The nearest rule file is read only after the names around it.
                ("n/.ignore", b"!.*", ["n/.e", "n/.d/x/y", "n/m/.e", "n/.ignore"]),
                ("n/m/.rgignore", b"!.e\n", ["n/m/.e"])]:
            self.put("tree/" + file, rules)
            for flags, jobs in [(LOCAL, 1), (LOCAL, 4), (LOCAL | READ, 4)]:
                with self.subTest(file=file, rules=rules, flags=flags, jobs=jobs):
                    (self.work / "tree/.git").mkdir(exist_ok=True)
                    self.assertEqual(set(self.scan(flags=flags, jobs=jobs)), {"tree/" + n for n in plain + shown})
            (self.work / "tree" / file).unlink()
        # A policy that hides only directories follows the same rules.
        self.put("tree/.ignore", b"!.h\n")
        self.assertEqual(set(self.scan(flags=LOCAL - 1 + 1024)),
                         {"tree/" + n for n in plain + [".e", ".h/f", ".h/.g", "n/.e", "n/m/.e", ".ignore"]})
        # A rule for hidden names does not carry over into a nested repository.
        self.put("tree/.ignore", b"")
        self.put("tree/.gitignore", b"!.e\n")
        (self.work / "tree/n/.git").mkdir()
        self.assertEqual(set(self.scan()), {"tree/" + n for n in plain + [".e"]})

    def test_empty_and_repeated_flat_choices(self):
        for name in ("build/kept", "build-cache/kept", "build-other/kept"):
            self.put("tree/" + name)
        for stem in ("foo.a.in", "foo.a.out", "foo.b.in", "foo.b.out",
                     "foo.a.err", "foo.c.in", "foo.a.in.out"):
            self.put("tree/" + stem)
        for name in ("mid", "midpost", "premid", "premidpost", "pre", "post"):
            self.put("tree/" + name)
        rules = (b"build{,-cache}/\n"
                 b"tree/foo.{a,b}.{in,out}\n"
                 b"tree/{,pre}mid{,post}\n")
        self.assertEqual(set(self.scan(rules=rules)), {
            "tree/build-other/kept", "tree/foo.a.err", "tree/foo.c.in",
            "tree/foo.a.in.out", "tree/pre", "tree/post",
        })

    def test_escaped_literal_and_malformed_braces(self):
        names = (
            "literal{a,b}", "literala", "literalb",
            "commaa,b", "commac", "commaa", "commab",
            "closea}", "closeb", "closea",
            "open{a,b", "opena", "openb",
        )
        for name in names:
            self.put("tree/" + name)
        rules = (b"tree/literal\\{a,b}\n"
                 b"tree/comma{a\\,b,c}\n"
                 b"tree/close{a\\},b}\n"
                 b"tree/open{a,b\n")
        self.assertEqual(set(self.scan(rules=rules)), {
            "tree/literala", "tree/literalb", "tree/commaa", "tree/commab",
            "tree/closea", "tree/opena", "tree/openb",
        })

    def test_choice_matching_preserves_glob_atoms(self):
        for name in ("file7.c", "file7.h", "file7.rs", "filea.c",
                     "x.rs", "x.md", "xx.rs", "literal{", "literal}", "literalx"):
            self.put("tree/" + name)
        rules = b"tree/file[0-9].{c,h}\ntree/?.{rs,md}\ntree/literal[{}]\n"
        self.assertEqual(set(self.scan(rules=rules)), {
            "tree/file7.rs", "tree/filea.c", "tree/xx.rs", "tree/literalx",
        })

    def test_slash_in_a_bracket_class_does_not_split_the_pattern(self):
        for name in ("docs/a.md", "docs/s/b.md", "docs/keep", "docs/[x/y", "docs/[x/z", "lib/x.c", "lib/y.c"):
            self.put("tree/" + name)
        # An escaped bracket does not open a class.
        rules = (b"tree/docs/**/[^/]*.md\n"
                 b"tree/docs/**/\\[x/[y]\n"
                 b"tree/lib/[]/x].{c,h}\n")
        self.assertEqual(set(self.scan(rules=rules)), {"tree/docs/keep", "tree/docs/[x/z", "tree/lib/y.c"})

    def test_unclosed_brackets_do_not_rescan_the_line(self):
        self.put("tree/ok")
        for run in (b"[", b"[:"):
            self.put("tree/.ignore", b"x/**/" + run * 30000 + b"\n")
            for policy in (0, 8):
                with self.subTest(run=run, policy=policy):
                    self.assertEqual(list(self.scan(policy=policy)), ["tree/ok"])

    def test_many_flat_choices_share_matching_work(self):
        count = 24
        matching = ("a" * count, "b" * count, "ab" * (count // 2))
        for name in (*matching, "a" * (count - 1) + "c"):
            self.put("tree/" + name)
        rules = b"tree/" + b"{a,b}" * count + b"\n"
        self.assertEqual(set(self.scan(rules=rules)), {"tree/" + "a" * (count - 1) + "c"})

    def test_signature_and_required_effects(self):
        good = 'fn list()->PathTree !{fs,alloc,parallel} = scan_tree_rules(".",8,1,4,0,"")'
        for decl in (good, good.replace('0,""', "0"), good.replace('0,""', 'false,""'),
                     good.replace('0,""', "0,1"), good.replace("fs,", ""),
                     good.replace("alloc,", ""), good.replace(",parallel", "")):
            with self.subTest(decl=decl):
                source = (decl + "\nfn main()->Unit = ()").encode()
                result = subprocess.run(self.compiler, input=source, cwd=self.work,
                                        capture_output=True, timeout=10)
                self.assertEqual(result.returncode, int(decl != good), result.stderr)
                if decl != good:
                    self.assertFalse(result.stdout)


class NativeRuleTests(RuleChecks, unittest.TestCase):
    compiler = [compiler_path()]

    def test_wasi_rejects_rule_scan(self):
        source = b'fn main()->Unit = { let t = scan_tree_rules(".",8,1,4,0,"") }'
        result = subprocess.run([*self.compiler, "--target", "wasm32-wasi"],
                                input=source, cwd=self.work, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse(result.stdout)
        self.assertIn(b"unavailable on wasm32-wasi", result.stderr)


class UnreadRuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = Path(cls.enterClassContext(tempfile.TemporaryDirectory())) / "unread"
        source = cls.exe.with_suffix(".slop")
        source.write_text(UNREAD)
        build_c(cls.exe, subprocess.check_output([ROOT / "build/slopc", "--file", source], timeout=10))

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def put(self, name, data=b"x"):
        path = self.work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def check(self, shown, unread="", root="tree", flags=LOCAL):
        result = subprocess.run([self.exe, root, str(flags)], cwd=self.work, capture_output=True, timeout=10)
        rows = shown + ([f"{unread}: {os.strerror(errno.EACCES)}"] if unread else [])
        self.assertEqual((result.returncode, result.stdout.decode().splitlines(), result.stderr), (0, rows, b""))

    @unittest.skipUnless(os.geteuid(), "root can search any directory")
    def test_a_rule_file_out_of_reach_is_reported(self):
        self.put("tree/.git/info/exclude", b"private\n")
        self.put("tree/in/.gitignore", b"*.log\n")
        for name in ("private", "in/a.log", "in/b"):
            self.put("tree/" + name)
        log, kept, private = "tree/in/a.log", "tree/in/b", "tree/private"
        exclude, above = "/.git/info/exclude", os.path.realpath(self.work / "tree")
        for name, mode, checks in (
                ("tree/in", 0o444, (([log, kept], "tree/in/.gitignore"),
                                    ([log, kept], "tree/in/.gitignore", "tree/in"))),
                ("tree/.git/info", 0o600, (([kept, private], "tree" + exclude),
                                           ([kept], above + exclude, "tree/in", LOCAL | INHERIT),
                                           ([kept], "", "tree/in"))),
                # The owner of a closed repository need not have any rules. Git does not warn either.
                ("tree/.git", 0o600, (([kept, private],), ([kept], "", "tree/in", LOCAL | INHERIT))),
                ("tree/.git", 0, (([kept, private],), ([kept], "", "tree/in", LOCAL | INHERIT)))):
            path = self.work / name
            self.addCleanup(path.chmod, 0o755)
            path.chmod(mode)
            for args in checks:
                with self.subTest(name=name, mode=oct(mode), args=args):
                    self.check(*args)
            path.chmod(0o755)

    def test_a_missing_or_linked_rule_file_is_no_failure(self):
        self.put("tree/ok")
        self.put("rules", b"ok\n")
        git = self.work / "tree/.git"
        info = git / "info"
        for name, change in (
                ("empty repository", git.mkdir), ("empty info", info.mkdir),
                ("linked exclude", lambda: (info / "exclude").symlink_to("../../../rules")),
                ("linked info", lambda: (info.rename(git / "old"), info.symlink_to("old"))),
                ("broken info", lambda: (info.unlink(), info.symlink_to("absent"))),
                ("info is a file", lambda: (info.unlink(), info.write_bytes(b""))),
                ("pointer to nothing", lambda: (git.rename(self.work / "old"), git.write_bytes(b"gitdir: absent\n"))),
                ("no pointer", lambda: git.write_bytes(b"none\n")),
                ("broken link", lambda: (git.unlink(), git.symlink_to("absent")))):
            with self.subTest(name=name):
                change()
                self.check(["tree/ok"])

    def test_rules_are_read_or_reported_at_every_limit_on_open_files(self):
        self.put("tree/.git/info/exclude", b"private\n")
        self.put("tree/private")
        error = f"tree/.git/info/exclude: {os.strerror(errno.EMFILE)}"
        for limit in range(4, 12):
            result = subprocess.run([self.exe, "tree", str(LOCAL)], cwd=self.work, capture_output=True, timeout=10,
                                    preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_NOFILE, (limit, limit)))
            with self.subTest(limit=limit):
                self.assertIn(result.stdout.decode().splitlines(), ([], ["tree/private", error]))


class PythonRuleTests(RuleChecks, unittest.TestCase):
    compiler = PYTHON_COMPILER


class RuleRuntimeTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform.startswith("linux"), "selects between two Linux listings")
    def test_portable_listing_returns_for_included_dot_names(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ("a", ".b", ".c/d", "e/.b", "e/f"):
            (work / "tree" / name).parent.mkdir(parents=True, exist_ok=True)
            (work / "tree" / name).touch()
        exe = work / "scan"
        build_c(exe, br"""
#define _GNU_SOURCE
#include "runtime.h"
#include <dirent.h>
#include <sys/syscall.h>
#undef SYS_getdents64
#include "path_tree.h"
int main(void) {
    PathTree t = sl_scan_tree((Bytes){(const uint8_t *)"tree", 4}, PT_HIDE | PT_IGNORE | PT_SORT, 1);
    for (size_t i = 0; i < sl_tree_len(t); ++i) puts((const char *)sl_tree_path(t, i).data);
}
""")
        for rules, shown in (("", ["a", "e", "e/f"]), ("!.b\n", [".b", "a", "e", "e/.b", "e/f"]),
                             ("!.c\n", [".c", ".c/d", "a", "e", "e/f"])):
            (work / "tree/.ignore").write_text(rules)
            out = subprocess.run([exe], cwd=work, check=True, capture_output=True, timeout=10).stdout
            self.assertEqual(out.decode().split(), ["tree"] + ["tree/" + name for name in shown])
