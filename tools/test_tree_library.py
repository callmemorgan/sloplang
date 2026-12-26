"""Check std.tree and std.ignore against the native traversal ABI."""

import errno
import os
import resource
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from benchmarks.test_baseline import PYTHON
from bootstrap.sources import compiler_path
from bootstrap.test_file_input import ROOT, build_c

OPTIONS = (
    ("SkipHidden", "HIDE"), ("UseIgnore", "IGNORE"), ("Metadata", "STAT"),
    ("ReadFiles", "READ"), ("UseFdIgnore", "FD_IGNORE"), ("SortPaths", "SORT"),
    ("UseRgIgnore", "RG_IGNORE"), ("FollowRoot", "FOLLOW_ROOT"), ("SkipVcs", "NO_VCS"),
    ("FollowLinks", "FOLLOW"), ("SkipHiddenDirs", "HIDE_DIRS"), ("IgnoreDirsOnly", "IGNORE_DIRS"),
    ("TargetMode", "TARGET_MODE"), ("KeepDangling", "KEEP_DANGLING"),
    ("InheritIgnore", "INHERIT"), ("OneFileSystem", "ONE_FS"),
)
IGNORE_OPTIONS = {"UseIgnore", "UseFdIgnore", "UseRgIgnore", "SkipVcs", "IgnoreDirsOnly", "InheritIgnore"}
POLICY = ("NO_DOT", "NO_EXCLUDE", "NO_REQUIRE_GIT", "IGNORE_CASE")
KINDS = (("EntryError", "ERROR"), ("File", "FILE"), ("Directory", "DIR"),
         ("Symlink", "LINK"), ("Other", "OTHER"))


def check_option(option):
    setter = "enable_ignore" if option in IGNORE_OPTIONS else "enable"
    return f"    {setter}(mut opts,{option})\n" * 2 + "    print_num(opts.flags)\n"


PROGRAM = """
use std.ignore.{IgnoreOption,enable_ignore,IgnorePolicy,ignore_flags}
use std.tree.{TreeOption,tree_options,enable,snapshot,snapshot_once,inspect_root,
              trim_slashes,EntryKind,entry_kind,tree_is,decode_kind,kind_code,is_kind,mode_kind,
              SpecialFile,is_special}

fn select(wanted:EntryKind,name:Bytes,code:usize)->Bool !{} =
  is_kind(decode_kind(code),wanted)

fn display(t:PathTree)->Unit = {
  for i in 0..tree_len(t) {
    print_bytes(tree_path(t,i))
    write_byte(9)
    write_num(kind_code(entry_kind(t,i)))
    write_byte(9)
    write_num(kind_code(mode_kind(tree_mode(t,i))))
    write_byte(9)
    write_num(tree_error(t,i))
    write_byte(9)
    write_num(if tree_is(t,i,File) then 1 else 0)
    write_byte(9)
    print_line(tree_bytes(t,i))
  }
}

fn visit(context:usize,path data:Bytes)->usize = {
  print_bytes(path)
  write_byte(9)
  print_line(data)
  1
}

fn main()->Unit = {
  let mut opts=tree_options()
  if arg(0)=="codes" then {
    print_num(opts.flags)
""" + "".join(check_option(option) for option, _ in OPTIONS) + """
    enable(mut opts,MaxDepth(0))
    print_num(opts.flags)
    enable(mut opts,MaxDepth(65534))
    print_num(opts.flags)
    enable(mut opts,MaxDepth(65535))
    print_num(opts.flags)
    enable(mut opts,MaxDepth(8))
    enable(mut opts,MaxDepth(usize_max()))
    print_num(opts.flags)
    for i in 0..16 {
      print_num(ignore_flags(IgnorePolicy(i%2==1,i/2%2==1,i/4%2==1,i/8%2==1)))
    }
""" + "".join(f"    print_num(kind_code({kind}))\n" for kind, _ in KINDS) + """
  } else if arg(0)=="special" then {
    let mode=parse_num(arg(1))
    print_num(if is_special(mode,Fifo) then 1 else 0)
    print_num(if is_special(mode,Socket) then 1 else 0)
    print_num(if is_special(mode,BlockDevice) then 1 else 0)
    print_num(if is_special(mode,CharacterDevice) then 1 else 0)
  } else if arg(0)=="trim" then print_line(trim_slashes(arg(1)))
  else if arg(0)=="root" then display(inspect_root(arg(1),FollowRoot))
  else if arg(0)=="fold" then {
    let limit=if argc()>1 then parse_num(arg(1)) else usize_max()
    let sum=sum_files_limited("tree",opts.flags,1,limit,0,visit)
    if sum==usize_max() then print_line("error") else print_num(sum)
  } else if arg(0)=="size" then {
    enable(mut opts,Metadata)
    let t=snapshot("tree",opts,3)
    for i in 1..tree_len(t) {
      write_num(kind_code(entry_kind(t,i)))
      write_byte(9)
      print_num(tree_size(t,i))
    }
  } else if arg(0)=="once" then {
    enable(mut opts,FollowLinks)
    let t=snapshot_once("tree",opts,parse_num(arg(1)))
    display(t)
    for i in 0..tree_len(t) {
      if tree_empty(t,i) then print_line(tree_path(t,i)) else print_bytes("")
    }
  } else if arg(0)=="plain" then {
    enable(mut opts,SortPaths)
    display(snapshot("tree",opts,3))
  }
  else {
    enable(mut opts,SortPaths)
    enable(mut opts,MaxDepth(1))
    enable(mut opts,SkipHidden)
    enable(mut opts,Metadata)
    enable(mut opts,ReadFiles)
    if arg(0)=="ignore" then {
      enable_ignore(mut opts,UseIgnore)
      display(snapshot("tree",opts,3))
    }
    else if arg(0)=="filter" then display(scan_tree_if("tree",opts.flags,3,File,select))
    else {
      if arg(0)=="target" then enable(mut opts,TargetMode)
      else {
        enable(mut opts,FollowLinks)
        enable(mut opts,KeepDangling)
      }
      display(snapshot("tree",opts,3))
    }
  }
}
"""


def narrow_compiler():
    """Return a C compiler for 32-bit programs, or skip where none can run."""
    cc = os.environ.get("CC", "cc") + " -m32"
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / "probe"
        try:
            subprocess.run([*shlex.split(cc), "-x", "c", "-", "-o", exe], check=True, capture_output=True,
                           input=b"#include <stdio.h>\nint main(void) { return sizeof(void *) != 4; }\n")
            subprocess.run([exe], check=True)
        except (OSError, subprocess.CalledProcessError):
            raise unittest.SkipTest("needs a 32-bit C library") from None
    return cc


def sparse(path, size):
    path.parent.mkdir(exist_ok=True)
    with path.open("wb") as stream:
        stream.truncate(size)


class TreeChecks:
    @classmethod
    def setUpClass(cls):
        work = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        (work / "std").mkdir()
        shutil.copy(ROOT / "std/tree.slop", work / "std")
        shutil.copy(ROOT / "std/ignore.slop", work / "std")
        (work / "main.slop").write_text(PROGRAM)
        code = subprocess.check_output([*cls.compiler, "--root", ".", "--file", "main.slop"],
                                       cwd=work, timeout=10)
        # Pin the numbers to the traversal and filter headers.
        values = [(name, 1 << i) for i, (_, name) in enumerate(OPTIONS)]
        values += [(name, 1 << i) for i, name in enumerate(POLICY)]
        values += [(name, i) for i, (_, name) in enumerate(KINDS)]
        values.append(("VISIT_ONCE", 1 << len(POLICY)))
        checks = "".join(f'_Static_assert(PT_{name} == {n}, "PT_{name}");\n' for name, n in values)
        cls.exe = work / "tree"
        build_c(cls.exe, code + b"\n" + checks.encode())

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def invoke(self, *args, limit=None):
        def limit_memory():
            resource.setrlimit(resource.RLIMIT_AS, (limit, limit))

        result = subprocess.run([self.exe, *args], cwd=self.work, capture_output=True, timeout=5, check=False,
                                preexec_fn=limit_memory if limit else None)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        return result.stdout.splitlines()

    def test_option_bits_are_idempotent_and_depth_replaces_the_previous_limit(self):
        masks = [(1 << i) - 1 for i in range(17)]
        masks.extend([0x1FFFF, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF])
        self.assertEqual(list(map(int, self.invoke("codes"))), masks + list(range(16)) + list(range(5)))

    def test_repository_rules_require_explicit_selection(self):
        tree = self.work / "tree"
        (tree / ".git").mkdir(parents=True)
        # A NUL spoils only its own line.
        (tree / ".gitignore").write_bytes(b"\0other.txt\nignored.txt\n")
        (tree / "ignored.txt").write_text("omitted")
        (tree / "other.txt").write_text("shown")

        def paths(mode):
            return [row.split(b"\t")[0] for row in self.invoke(mode)]

        self.assertEqual(paths("target"), [b"tree", b"tree/ignored.txt", b"tree/other.txt"])
        self.assertEqual(paths("ignore"), [b"tree", b"tree/other.txt"])

    def test_incompatible_arguments_are_rejected(self):
        for body in ("enable(mut opts,File)", 'let t=snapshot(".",4,1)', "let k=kind_code(Metadata)"):
            with self.subTest(body=body):
                source = """use std.tree.{TreeOption,EntryKind,enable,tree_options,snapshot,kind_code}
fn main()->Unit = {
  let mut opts=tree_options()
  """ + body + "\n}\n"
                (self.exe.parent / "bad.slop").write_text(source)
                result = subprocess.run([*self.compiler, "--root", ".", "--file", "bad.slop"],
                                        cwd=self.exe.parent, capture_output=True, timeout=10, check=False)
                self.assertEqual((result.returncode, result.stdout), (1, b""))
                self.assertIn(b"type mismatch", result.stderr)

    def test_special_file_modes_do_not_include_permission_bits(self):
        special = (stat.S_IFIFO, stat.S_IFSOCK, stat.S_IFBLK, stat.S_IFCHR)
        for mode in (*special, stat.S_IFREG, stat.S_IFDIR, stat.S_IFLNK):
            with self.subTest(mode=mode):
                results = self.invoke("special", str(mode | 0o6754))
                self.assertEqual(list(map(int, results)), [int(mode == expected) for expected in special])

    def test_root_probe_follows_only_the_operand_and_preserves_errors(self):
        (self.work / "d").mkdir()
        (self.work / "d/f").touch()
        (self.work / "alias").symlink_to("d")
        (self.work / "broken").symlink_to("missing")
        self.assertEqual(self.invoke("root", "alias"), [b"alias\t2\t0\t0\t0\t"])
        self.assertEqual(self.invoke("root", "broken"), [b"broken\t0\t0\t%d\t0\t" % errno.ENOENT])
        for raw, trimmed in (("", b""), ("////", b"/"), ("a//b///", b"a//b"), ("a", b"a")):
            self.assertEqual(self.invoke("trim", raw), [trimmed])

    @unittest.skipUnless(os.geteuid(), "root can list any directory")
    def test_unlisted_directory_keeps_its_type_in_the_mode(self):
        for name in ("a", "locked"):
            (self.work / "tree" / name).mkdir(parents=True)
            (self.work / "tree" / name / "f").touch()
        locked = self.work / "tree/locked"
        self.addCleanup(locked.chmod, 0o755)
        for mode in (0, 0o311):
            locked.chmod(mode)
            row = b"tree/locked\t0\t2\t%d\t0\t" % errno.EACCES
            self.assertEqual(self.invoke("root", "tree/locked"), [row])
            self.assertEqual(self.invoke("target"), [
                b"tree\t2\t2\t0\t0\t", b"tree/a\t2\t2\t0\t0\t", row])
            # Without metadata only a failure needs a mode.
            self.assertEqual(self.invoke("plain"), [
                b"tree\t2\t0\t0\t0\t", b"tree/a\t2\t0\t0\t0\t", b"tree/a/f\t1\t0\t0\t1\t", row])

    def test_a_directory_with_many_names_is_listed_under_the_first(self):
        tree = self.work / "tree"
        for i in range(24):
            (tree / f"b{i:02}").mkdir(parents=True)
            (tree / f"b{i:02}/f").write_text(str(i))
            for j in range(24):
                if i != j:
                    (tree / f"b{i:02}/l{j:02}").symlink_to(f"../b{j:02}")
        (tree / "a").symlink_to("b23")
        for i in range(150):
            (tree / f"c{i:03}").mkdir()
        (tree / "d").symlink_to("b00")
        rows, seen = [], set()

        # Resolve each step, since a lookup only follows so many links.
        def visit(name, path, above):
            kind = b"0\t2\t%d\t0\t" % errno.ELOOP if path in above else b"2\t2\t0\t0\t"
            rows.append(name + b"\t" + kind)
            if path in seen:
                return
            seen.add(path)
            for p in sorted(path.iterdir()):
                entry = name + b"/" + os.fsencode(p.name)
                if p.is_dir():
                    visit(entry, p.resolve(), above | {path})
                else:
                    rows.append(entry + b"\t1\t1\t0\t1\t")

        visit(b"tree", tree.resolve(), set())
        rows += [b"tree/c%03d" % i for i in range(150)]
        for jobs in ("1", "4", "32"):
            with self.subTest(jobs=jobs):
                self.assertEqual(self.invoke("once", jobs), rows)

    @unittest.skipUnless(os.geteuid(), "root can list any directory")
    def test_a_later_name_does_not_show_that_a_worker_was_early(self):
        # The first names are far down, so a worker lists both folders before.
        deep = self.work.joinpath("tree", *"abcdefghijkl")
        deep.mkdir(parents=True)
        for name in ("empty", "locked"):
            (self.work / "tree" / name).mkdir()
            (deep / name).symlink_to(self.work / "tree" / name)
        locked = self.work / "tree/locked"
        self.addCleanup(locked.chmod, 0o755)
        locked.chmod(0)
        first = os.fsencode(deep.relative_to(self.work))
        for _ in range(20):
            self.assertEqual(self.invoke("once", "8")[-5:], [
                first + b"/empty\t2\t2\t0\t0\t", first + b"/locked\t0\t2\t%d\t0\t" % errno.EACCES,
                b"tree/empty\t2\t2\t0\t0\t", b"tree/locked\t2\t2\t0\t0\t", first + b"/empty"])

    def test_a_link_that_leads_elsewhere_under_another_mount(self):
        # A worker finds y as x/link first. But x is also mounted at its first
        # name, far down, where the link leads nowhere.
        deep = self.work.joinpath("tree", *"abcdefghijkl")
        deep.mkdir(parents=True)
        for name in ("x", "y"):
            (self.work / "tree/m" / name).mkdir(parents=True)
        (self.work / "tree/m/x/link").symlink_to("../y")
        (self.work / "tree/m/y/f").write_text("data")
        mounted = ["unshare", "-Urm", "sh", "-c", 'mount --bind tree/m/x "$0" && exec "$@"', deep]
        try:
            subprocess.run([*mounted, "true"], cwd=self.work, check=True, capture_output=True)
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("needs an unprivileged mount namespace")
        for _ in range(20):
            rows = subprocess.check_output([*mounted, self.exe, "once", "8"], cwd=self.work, timeout=5).splitlines()
            self.assertEqual(rows[-4:], [b"tree/m\t2\t2\t0\t0\t", b"tree/m/x\t2\t2\t0\t0\t",
                                         b"tree/m/y\t2\t2\t0\t0\t", b"tree/m/y/f\t1\t1\t0\t1\t"])

    def test_kind_conversion_with_links_special_files_and_a_pure_worker(self):
        tree = self.work / "tree"
        (tree / "d").mkdir(parents=True)
        (tree / "d/deeper").touch()
        (tree / ".hidden").touch()
        (tree / "data").write_bytes(b"ok")
        (tree / "link").symlink_to("data")
        (tree / "broken").symlink_to("missing")
        os.mkfifo(tree / "pipe")
        root = b"tree\t2\t2\t0\t0\t"
        regular = b"tree/data\t1\t1\t0\t1\tok"
        self.assertEqual(self.invoke("filter"), [root, regular])
        for action, broken, link in (("target", 0, b"3\t1\t0\t0\t"), ("follow", 3, b"1\t1\t0\t1\tok")):
            with self.subTest(action=action):
                self.assertEqual(self.invoke(action), [
                    root, b"tree/broken\t3\t%d\t0\t0\t" % broken, b"tree/d\t2\t2\t0\t0\t",
                    regular, b"tree/link\t" + link, b"tree/pipe\t4\t4\t0\t0\t",
                ])


    @unittest.skipUnless(sys.platform == "linux", "needs a limit on address space")
    def test_a_file_too_large_to_read_does_not_end_the_walk(self):
        # This size is also past the largest 32-bit allocation.
        sparse(self.work / "tree/big", 3 << 30)
        for name in ("a", "z"):
            (self.work / "tree" / name).write_text(name)
        self.assertEqual(self.invoke("target", limit=1 << 30), [
            b"tree\t2\t2\t0\t0\t", b"tree/a\t1\t1\t0\t1\ta",
            b"tree/big\t0\t1\t%d\t0\t" % errno.ENOMEM, b"tree/z\t1\t1\t0\t1\tz"])
        for args, total in [(["fold"], b"error"), (["fold", "1"], b"2")]:
            self.assertCountEqual(self.invoke(*args, limit=1 << 30), [b"tree/a\ta", b"tree/z\tz", total])


class NativeTreeTests(TreeChecks, unittest.TestCase):
    compiler = (compiler_path(),)


class NarrowTreeTests(TreeChecks, unittest.TestCase):
    compiler = (compiler_path(),)

    @classmethod
    def setUpClass(cls):
        with mock.patch.dict(os.environ, CC=narrow_compiler()):
            super().setUpClass()

    def test_a_size_beyond_usize_is_not_an_error(self):
        sparse(self.work / "tree/big", 5 << 30)
        self.assertEqual(self.invoke("size"), [b"1\t%d" % (2**32 - 1)])
        self.assertEqual(self.invoke("fold", "1"), [b"0"])
        # Its bytes are still out of reach.
        self.assertEqual(self.invoke("fold"), [b"error"])
        self.assertEqual(self.invoke("target")[1:], [b"tree/big\t0\t1\t%d\t0\t" % errno.EOVERFLOW])

    def test_a_size_beyond_ptrdiff_max_fails_with_enomem_without_address_limit(self):
        # 3 GiB fits in 32-bit size_t but exceeds 32-bit PTRDIFF_MAX.
        sparse(self.work / "tree/big", 3 << 30)
        self.assertEqual(self.invoke("fold"), [b"error"])
        self.assertEqual(self.invoke("target")[1:], [b"tree/big\t0\t1\t%d\t0\t" % errno.ENOMEM])


class PythonTreeTests(TreeChecks, unittest.TestCase):
    compiler = PYTHON
