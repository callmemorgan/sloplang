"""Local and supplied ignore rules through both compilers and the POSIX runtime."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from bootstrap.test_file_input import ROOT, build_c


HIDE_SORT = 1 | 32
LOCAL = HIDE_SORT | 2 | 64
READ = 8
NO_VCS = 256
DIRS_ONLY = 2048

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


class RuleChecks:
    @classmethod
    def setUpClass(cls):
        cls.exe = Path(cls.enterClassContext(tempfile.TemporaryDirectory())) / "rules"
        code = subprocess.check_output(cls.compiler, input=PROGRAM.encode(), cwd=cls.exe.parent, timeout=10)
        build_c(cls.exe, code)

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def put(self, name, data=b"x"):
        path = self.work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def scan(self, root="tree", flags=LOCAL, policy=0, rules=b"", cap=4, jobs=4):
        result = subprocess.run([self.exe, root, str(flags), str(jobs), str(cap), str(policy)],
                                cwd=self.work, input=rules, capture_output=True, timeout=10)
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
            self.assertEqual(list(records), sorted(records, key=os.fsencode))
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
    compiler = [ROOT / "build/slopc"]

    def test_wasi_rejects_rule_scan(self):
        source = b'fn main()->Unit = { let t = scan_tree_rules(".",8,1,4,0,"") }'
        result = subprocess.run([*self.compiler, "--target", "wasm32-wasi"],
                                input=source, cwd=self.work, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse(result.stdout)
        self.assertIn(b"unavailable on wasm32-wasi", result.stderr)


class PythonRuleTests(RuleChecks, unittest.TestCase):
    compiler = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]
