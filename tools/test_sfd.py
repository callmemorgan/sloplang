"""Check the native Slop finder on local trees. No external finder is needed."""

import calendar
import datetime
import errno
import hashlib
import os
from pathlib import Path
import resource
import struct
import subprocess
import tempfile
import time
import sys
import unittest

from tools.app_test import AppTests
from tools.test_tree_library import narrow_compiler, sparse


def git_index(records, version=2, width=20, extension=b""):
    """Produce DIRC fixtures in memory, without Git or a working tree."""
    data = bytearray(b"DIRC" + struct.pack(">II", version, len(records)))
    previous = b""
    for name, mode, stage in records:
        name = os.fsencode(name)
        flags = min(len(name), 4095) | (stage << 12)
        if version == 3:
            flags |= 0x4000
        item = struct.pack(">10I", 0, 0, 0, 0, 0, 0, mode, 0, 0, 0)
        item += b"\xaa" * width + struct.pack(">H", flags)
        if version == 3:
            item += b"\x40\x00"
        if version == 4:
            common = 0
            while common < min(len(name), len(previous)) and previous[common] == name[common]:
                common += 1
            drop = len(previous) - common
            encoded = [drop & 127]
            while drop >= 128:
                drop = (drop >> 7) - 1
                encoded.append((drop & 127) | 128)
            item += bytes(reversed(encoded)) + name[common:] + b"\0"
        else:
            item += name + b"\0"
            item += b"\0" * (-len(item) % 8)
        previous = name
        data.extend(item)
    data.extend(extension)
    return bytes(data) + (hashlib.sha1(data) if width == 20 else hashlib.sha256(data)).digest()


class FinderCase(AppTests):
    name = "fd"

    def setUp(self):
        self.cwd = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.cwd / "tree"
        self.root.mkdir()
        self.env = os.environ.copy()
        for key in ("TERM", "NO_COLOR", "CLICOLOR", "CLICOLOR_FORCE", "FORCE_COLOR"):
            self.env.pop(key, None)

    def put(self, name, data=b""):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)
        return path

    def run_finder(self, *args, status=0, error=False, env=None):
        proc = subprocess.run([self.exe, *args], cwd=self.cwd, input=b"", capture_output=True,
                              env=self.env | (env or {}), timeout=10)
        self.assertEqual(proc.returncode, status, (args, proc.stderr))
        self.assertEqual(bool(proc.stderr), error, (args, proc.stderr))
        return proc.stdout

    def check_lines(self, expected, *args):
        data = self.run_finder(*args)
        self.assertEqual(data.endswith(b"\n"), bool(expected))
        self.assertCountEqual(data.splitlines(), [os.fsencode(s) for s in expected])

    def check_names(self, names, table, *flags):
        for name in names:
            self.put(name)
        for pattern, expected in table:
            with self.subTest(pattern=pattern, flags=flags):
                found = self.run_finder("-0", *flags, pattern, "tree").split(b"\0")
                self.assertCountEqual(found, [b"", *(os.fsencode("tree/" + name) for name in expected)])

    def check_problems(self, table):
        for pattern, reason in table:
            with self.subTest(pattern=pattern):
                proc = subprocess.run([self.exe, pattern, "absent"], cwd=self.cwd, capture_output=True, timeout=5)
                self.assertEqual((proc.returncode, proc.stdout), (2, b""))
                self.assertEqual(proc.stderr.decode(),
                                 f"sfd: invalid regular expression: '{pattern}': {reason}\n")

    ACCENTED = "x" * 100 + "é" + "x" * 99 + "."

    # fd finds the same names. An ERE can express all of these.
    ESCAPES = (
        (r"^[\w.-]+\.txt$", ["foo.txt"]), (r"a[\]]b", ["a]b"]), (r"a\tb", ["a\tb"]),
        (r"[[:alpha:]\d]7", ["a7b"]), (r"^[^\s\w]", ["-x"]), (r"a\x5db", ["a]b"]),
        (r"^\Ab\z", ["b"]), (r"don\'t", ["don't"]), (r"\n", ["new\nline", "end\n"]),
        (r"^new.[\w]+$", ["new\nline"]), (r"^en[\w]$", ["end"]), (r"[^\t\n\w]b$", ["a]b", r"a\b"]),
        (r"^(?:[\w])\d(?P<Any>[\w])$", ["a7b"]), (r"^([\w]+\s?)*7", ["a7b"]),
        # A backtracking engine gives up on the two longest names here.
        (r"^(\w+\s?)*$", ["a7b", "atb", "b", "end", "aab", "a\tb", "new\nline", "end\n"]),
    )
    RANGES = (
        ("^[0-z]+$", ["a_b", "ab", "README", "a[b"]), ("^[.-z]+$", ["a_b", "ab", "README", "a[b"]),
        ("^a[a-~]b$", []), ("^[_-z]+$", ["a_b", "ab", "README"]), (r"^[^A-z\s]+$", ["7~"]),
        (r"(?i)^[\w][A-_]", ["a_b", "ab", "README", "a[b"]),
    )
    NAMES = ("foo.txt", "a]b", "b.log", "b", "a\tb", "a7b", "atb", "aab", "-x", "don't", r"a\b",
             "new\nline", "end", "end\n", "x" * 200 + ".", ACCENTED)

    def check_stray_parentheses(self):
        # A literal ) needs an escape or a class.
        self.check_problems([(pattern, "unmatched closing parenthesis")
                             for pattern in ("a)", ")", ")a(", "a|b)", "(a))", "(?:a))", r"\w)", "(?i)a)")])
        table = [(pattern, ["a)", "(a)"]) for pattern in (r"a\)", "a[)]", "a[^(a]", r"(a)\)$", "(?P<n>a)[])]")]
        self.check_names(("a)", "(a)", "b"), [*table, ("()", ["a)", "(a)", "b"])])
        self.check_names([], [("a)", ["a)", "(a)"])], "-F")

    WIDE_NAMES = ("a", "ab", "é", "éa", "É", "日", "日本", "x日", "naïve.txt", "café")

    def check_whole_characters(self):
        one = ["a", "é", "É", "日"]
        self.check_names(self.WIDE_NAMES, [
            ("^caf.$", ["café"]), ("^na.ve", ["naïve.txt"]), ("^na.-", []), ("^.$", one), ("^.{2}$", ["ab", "éa", "日本", "x日"]),
            ("^[^a]$", one[1:]), ("^[^-a]$", one[1:]), ("^[^]a-]$", one[1:]), ("^[^[:upper:]b-]$", one), (r"^\D$", one),
            ("^x[^.].?$", ["x日"]), ("b[^]-a]*$", ["ab"]),
            # A repeat takes a whole letter too, not its last byte.
            ("^é?a$", ["a", "éa"]), ("^日?本?$", ["日", "日本"]), ("^é*ab?$", ["a", "ab", "éa"]),
            (r"^é?[\x61]$", ["a", "éa"]), ("^x?日{1}$", ["日", "x日"]), ("^(日|本)+$", ["日", "日本"])], "-s")
        self.check_lines(["tree/x\x1b[1;32m日\x1b[0m"], "-calways", ".$", "--and", "^x[^a]$", "tree")
        # A backtracking engine gives up on these.
        name = "éq" + "x" * 200
        self.check_names([name], [("(.*.*)*q", [name]), ("(.?){30}q", [name])])


class PortableFinderTests(FinderCase):
    cppflags = ("-DSLOP_NO_PCRE2",)

    def test_whole_characters_without_pcre(self):
        self.check_whole_characters()

    def test_folded_ranges_without_pcre(self):
        self.check_names(("a_b", "ab", "README", "a[b", "7~"), self.RANGES)

    def test_stray_parentheses_without_pcre(self):
        self.check_stray_parentheses()

    def test_escapes_without_pcre(self):
        self.check_names(self.NAMES, self.ESCAPES)
        self.check_names([], [(pattern, ["a]b", "b", "a\tb", r"a\b"]) for pattern in (r"\bb$", r"\<b$")])
        self.check_problems([("a+?", "PCRE2 is required for lazy quantifiers"),
                             (r"[a\-z]", "PCRE2 is required for this class escape"),
                             (r"\p{L}", "PCRE2 is required for this escape")])


class NarrowFinderTests(FinderCase):
    cppflags = ("-m32",)

    @classmethod
    def setUpClass(cls):
        narrow_compiler()
        super().setUpClass()

    def test_sizes_beyond_usize(self):
        self.put("small", b"x")
        sparse(self.root / "big", 5 << 30)
        both, big, small = ["tree/big", "tree/small"], ["tree/big"], ["tree/small"]
        for expected, *args in [(both, "--one-file-system"), (both, "--changed-within=1d"), (both, "-S+1b"),
                                (big, "-S+1g"), (small, "-S-1g"), (small, "-S-4294967295b")]:
            with self.subTest(args=args):
                self.check_lines(expected, *args, ".", "tree")


class FinderTests(FinderCase):
    def test_color_first_match_options_and_nul(self):
        self.put("pkg/DocDoc.txt")
        raw = b"tree/pkg/DocDoc.txt"
        hit = b"tree/pkg/\x1b[1;32mDoc\x1b[0mDoc.txt"
        for flags in (("-calways",), ("-c", "always"), ("--color=always",),
                      ("--color", "never", "--color", "always")):
            self.assertEqual(self.run_finder(*flags, "doc", "tree"), hit + b"\n")
        self.assertEqual(self.run_finder("-calways", "-0", "--and", "txt", "doc", "tree"), hit + b"\0")
        self.assertEqual(self.run_finder("-calways", "-g", "*.txt", "tree"),
                         b"tree/pkg/\x1b[1;32mDocDoc.txt\x1b[0m\n")
        self.assertEqual(self.run_finder("-calways", "-F", ".", "tree"),
                         b"tree/pkg/DocDoc\x1b[1;32m.\x1b[0mtxt\n")
        self.assertEqual(self.run_finder("-calways", "-q", "doc", "tree"), b"")
        for flags in (("-cnever", "doc"), ("-calways", "-cauto", "doc"), ("-calways", "^"),
                      ("-calways", "--and", "txt", ""), ("-calways", "-e", "txt", "")):
            self.assertEqual(self.run_finder("-tf", *flags, "tree"), raw + b"\n")
        for flags in (("-c",), ("-c=always",), ("--color", "sometimes"), ("--color=",)):
            self.assertEqual(self.run_finder(*flags, status=2, error=True), b"")

    def test_color_is_independent_of_kind_and_tracks_deleted_paths(self):
        self.put("Item.txt").chmod(0o755)
        (self.root / "Item").mkdir()
        (self.root / "Item-link").symlink_to("Item.txt")
        os.mkfifo(self.root / "Item-pipe")
        self.check_lines(["tree/\x1b[1;32mItem\x1b[0m" + suffix for suffix in (".txt", "/", "-link", "-pipe")],
                         "-calways", "Item", "tree")
        self.put(".git/index", git_index([("docs/Item-old.txt", 0o100644, 0)]))
        self.assertEqual(self.run_finder("--tracked", "-calways", "Item", "tree"),
                         b"tree/docs/\x1b[1;32mItem\x1b[0m-old.txt\n")

    def test_full_path_color_only_on_visible_matches(self):
        self.put("package/source.txt")
        self.assertEqual(self.run_finder("-calways", "-p", "package/source", "./tree"),
                         b"./tree/\x1b[1;32mpackage/source\x1b[0m.txt\n")
        self.assertEqual(self.run_finder("-calways", "-C", "tree", "-0", "-p", "package/source"),
                         b"./\x1b[1;32mpackage/source\x1b[0m.txt\0")
        hidden = os.fsencode(self.root / "package")
        self.check_lines(["tree/package/", "tree/package/source.txt"], "-calways", "-Fp", hidden, "tree")
        visible = b"\x1b[1;32m" + hidden + b"\x1b[0m/"
        self.check_lines([visible, visible + b"source.txt"], "-calways", "-Fpa", hidden, "tree")
        self.assertEqual(self.run_finder("-calways", "-gp", "**/source.*", "tree"),
                         b"tree/package/source.txt\n")

    def test_color_preserves_path_bytes(self):
        self.put("école")
        self.assertEqual(self.run_finder("-calways", "^.", "tree"), "tree/\x1b[1;32mé\x1b[0mcole\n".encode())
        marker = "漢".encode() if sys.platform == "darwin" else b"\xff"
        self.put(os.fsdecode(b"bad" + marker + b"\n.txt"))
        self.assertEqual(self.run_finder("-calways", "-0", "bad", "tree"),
                         b"tree/\x1b[1;32mbad\x1b[0m" + marker + b"\n.txt\0")

    def test_color_environment_on_pipes(self):
        self.put("sun")
        plain = b"tree/sun\n"
        green = b"tree/\x1b[1;32msun\x1b[0m\n"
        for env in ({}, {"TERM": "xterm"}, {"FORCE_COLOR": "0"}, {"CLICOLOR_FORCE": ""},
                    {"NO_COLOR": "0", "FORCE_COLOR": "1"}):
            self.assertEqual(self.run_finder("sun", "tree", env=env), plain)
        for env in ({"FORCE_COLOR": "1"}, {"CLICOLOR_FORCE": "1", "TERM": "dumb"},
                    {"CLICOLOR": "0", "FORCE_COLOR": "2"}):
            self.assertEqual(self.run_finder("-cauto", "sun", "tree", env=env), green)
            self.assertEqual(self.run_finder("-cnever", "sun", "tree", env=env), plain)
        self.assertEqual(self.run_finder("-calways", "sun", "tree", env={"NO_COLOR": "1"}), green)

    @unittest.skipUnless(hasattr(os, "openpty"), "requires a pseudo-terminal")
    def test_auto_color_on_terminals(self):
        import tty
        self.put("sun")
        plain = b"tree/sun\n"
        green = b"tree/\x1b[1;32msun\x1b[0m\n"
        for env, flags, expected in (
            ({}, [], green), ({"TERM": "dumb"}, [], plain), ({"CLICOLOR": "0"}, ["-cauto"], plain),
            ({"NO_COLOR": ""}, ["--color=auto"], green), ({"NO_COLOR": "1"}, [], plain),
            ({"CLICOLOR_FORCE": "1"}, ["-cnever"], plain),
        ):
            with self.subTest(env=env, flags=flags):
                master, slave = os.openpty()
                try:
                    tty.setraw(slave)
                    os.set_blocking(master, False)
                    proc = subprocess.run([self.exe, *flags, "sun", "tree"], cwd=self.cwd, input=b"",
                                          stdout=slave, stderr=subprocess.PIPE, env=self.env | env, timeout=10)
                    self.assertEqual((proc.returncode, proc.stderr), (0, b""))
                    self.assertEqual(os.read(master, 4096), expected)
                finally:
                    os.close(slave)
                    os.close(master)

    def test_names_globs_and_fixed_strings(self):
        self.put("src/ABC7.RS")
        self.put("src/test.rs")
        self.put("src/photo.JpG")
        self.put("src/[Data] résumé.txt")
        self.put("README")
        self.check_lines(["tree/src/ABC7.RS"], r"[0-9]\.rs$", "tree")
        self.check_lines(["tree/src/ABC7.RS"], r"(?i)abc\d\.rs$", "tree")
        self.check_lines(["tree/src/ABC7.RS"], r"(?<number>[0-9])\.(?:rs|txt)$", "tree")
        self.check_lines([], "-s", r"[0-9]\.rs$", "tree")
        self.check_lines(["tree/src/ABC7.RS", "tree/src/test.rs"], "-e", ".rs", "", "tree")
        self.check_lines(["tree/src/photo.JpG"], "-HIe", "jpg", "", "tree")
        self.check_lines(["tree/src/[Data] résumé.txt"], "-Fi", "[data]", "tree")
        self.check_lines(["tree/src/ABC7.RS", "tree/src/test.rs", "tree/src/photo.JpG"],
                         "-g", "*.{rs,jpg}", "tree")
        self.check_lines(["tree/src/test.rs"], "--and", "^t", "--and", "st", r"\.rs$", "tree")

    def require_pcre(self):
        proc = subprocess.run([self.exe, "x+?", "tree"], cwd=self.cwd, capture_output=True, timeout=5)
        if b"PCRE2 is required" in proc.stderr:
            self.skipTest("PCRE2 unavailable")

    def test_escapes_and_classes_keep_their_regex_meaning(self):
        self.check_names(self.NAMES, self.ESCAPES)
        nested = "nested classes and the class operators && -- ~~ are unsupported (escape a literal [ & - or ~)"
        self.check_problems([(r"\q", "unsupported escape in default syntax"), ("[a[bc]]", nested),
                             ("[a&&b]", nested), ("[^[]", nested), (r"\x4", "incomplete character escape")])

    def test_folded_ranges_keep_the_characters_between_the_cases(self):
        names = ("a_b", "ab", "README", "a[b", "7~")
        self.check_names(names, self.RANGES)
        self.check_names([], [("[ -_]*", names), ("a[A-z]b", ["a_b", "a[b"]), ("?[!A-z]", ["7~"]),
                              ("[^0-z]*", []), ("{[_-z],x}*", ["a_b", "ab", "README", "a[b"])], "-g")
        self.check_names([], [("a[Z-_]b", ["a_b", "a[b"])], "-g", "-s")

    def test_stray_parentheses_are_errors(self):
        self.check_stray_parentheses()
        self.require_pcre()
        # In (?x) a comment can hold one.
        self.check_names([], [("(?x)a #)", ["a)", "(a)"])])

    def test_script_names_leave_out_shared_punctuation(self):
        self.require_pcre()
        self.check_names(["你。.txt", "a。b.txt"], [
            (r"\p{Han}", ["你。.txt"]), (r"^[^\p{Han}]*$", ["a。b.txt"]), (r"\p{scx=Han}", ["你。.txt", "a。b.txt"])])

    def test_inline_flags_in_the_pattern(self):
        self.require_pcre()
        self.check_names(["ab", "aB", "a b", "a\nb"], [
            ("(?x)a b", ["ab"]), ("(?x) a b # c", ["ab"]), ("(?x)a[ b]$", ["ab"]), ("(?x: a )b", ["ab"]),
            ("a(?i)b", ["ab", "aB"]), ("a(?i:b)", ["ab", "aB"]), ("(?s-i)a.b", ["a b", "a\nb"]),
            ("(?m)^b", ["a\nb"]), ("(?:a)b", ["ab"])], "-s")
        for flags in ("?-", "?q", "?"):
            with self.subTest(flags=flags):
                self.assertEqual(self.run_finder(f"({flags})a", status=2, error=True), b"")

    def test_verbose_patterns_keep_escaped_blanks_and_ignore_the_others(self):
        self.require_pcre()
        self.check_names(["ab", "a\tb", "a b", "x"], [
            (r"(?x)a\tb", ["a\tb"]), (r"(?x) a [\t] b", ["a\tb"]), (r"(?x)a[ \t]b", ["a\tb"]), ("(?x)a[ b]+?$", ["ab"])])

    def test_a_comment_in_a_verbose_pattern_does_not_affect_smart_case(self):
        self.require_pcre()
        both = ["foo", "FOO"]
        self.check_names(both, [
            ("(?x)foo # Bar", both), (r"(?x)foo # \x41 [ ( ) Z", both), ("(?x: foo # B\n)", both), ("(?x)(foo # B\n) # C", both),
            ("(?U)foo", both), ("(?Ux:foo # Bar\n)", both), ("(?x-U)foo # Bar", both), ("(?U:foo)|Q", ["foo"]),
            ("(?x)foo # b\n|Q", ["foo"]), (r"(?x)foo|\#Q", ["foo"]), ("(?x:foo)|#Q", ["foo"]), ("(?x)foo|(?-x:#Q)", ["foo"])])

    def test_verbose_comments_in_character_classes(self):
        self.require_pcre()
        names = ["a", "A", "b", "B", "#", "]"]
        self.check_names(names, [
            ("(?x)[a # B ] (?i) \\q\n b]", names[:4]), ("(?x)[ # X\n ]b]", ["b", "B", "]"]),
            ("(?x)[a # B\n\\#]", ["a", "A", "#"]), ("(?x:[a # A\n b])|#Q", ["a", "b"])])
        self.assertEqual(self.run_finder("(?x)[a#]", "tree", status=2, error=True), b"")

    def test_lazy_repeats_and_unicode_classes(self):
        self.require_pcre()
        self.check_names(self.NAMES, [
            ("^a+?b", ["aab"]), ("^a??b", ["b", "b.log"]), ("^a{1,2}?b$", ["aab"]),
            (r"^\w[\w]*?\.", ["foo.txt", "b.log", *self.NAMES[-2:]]), (r"^en.+?$", ["end", "end\n"]),
            (r"[\\]b", [r"a\b"]), (r"a[\-\]\\]b", ["a]b", r"a\b"]), (r"[^\W\d]7", ["a7b"]),
            (r"\b{start}line", ["new\nline"]), (r"^\p{L}+$", ["atb", "b", "end", "aab"]),
            (r"^([\w-]+?\s?)*$", ["a7b", "atb", "b", "end", "aab", "a\tb", "new\nline", "end\n", "-x"])])
        # The part to color can come after a start that takes too many steps.
        self.check_lines([f"tree/{self.ACCENTED[:100]}\x1b[1;32m{self.ACCENTED[100:]}\x1b[0m"],
                         "-calways", r"^(\w+\s?)*$|é\w+\.$", "--and", "é", "tree")
        self.check_names(["é7", "ÉA.md", "日本.md"], [
            (r"^\w7$", ["é7"]), (r"^[\w]7$", ["é7"]), (r"^\w\w\.md$", ["ÉA.md", "日本.md"]),
            (r"é\w\.md$", ["ÉA.md"]), (r"\w\.md$", ["ÉA.md", "日本.md"])])
        self.check_lines(["tree/\x1b[1;32mé7\x1b[0m"], "-calways", r"[\w]7", "--and", "^[^a]", "tree")
        self.check_lines(["tree/\x1b[1;32mfoo.t\x1b[0mxt"], "-calways", "f.+?t", "tree")
        self.check_problems([("a+?(", "missing closing parenthesis"),
                             (r"[\w](?=a)", "assertions and backreferences are unsupported")])

    def test_whole_characters(self):
        self.check_whole_characters()

    def test_letters_outside_ascii_in_patterns(self):
        self.require_pcre()
        self.check_names(self.WIDE_NAMES, [("^[é日]$", ["é", "日"]), ("^[^é]$", ["a", "É", "日"]), ("^[à-ü]$", ["é"])], "-s")
        self.check_names([], [("^é", ["é", "É", "éa"]), ("^(x|é).?$", ["é", "É", "éa", "x日"]), ("^[é]$", ["é", "É"])], "-i")
        # PCRE2 gives up on the last name, which is not valid UTF-8.
        if sys.platform != "darwin":
            name = os.fsdecode(b"\xc3\xa9" * 60 + b"\xff.")
            self.check_names([name], [("(é|.)*[xy]$", []), (r"^\wé{9}", [name])])
        self.check_problems([("(é.{0,200}){0,200}", "regular expression too complex")])

    def test_translated_patterns_agree_on_case_paths_and_color(self):
        self.put(".git/index", git_index([(name, 0o100644, 0) for name in ("sub/XFOO.txt", "sub/xfoo.txt")]))
        for mode in ((), ("--tracked",)):
            lower, both = ["sub/xfoo.txt"], ["sub/XFOO.txt", "sub/xfoo.txt"]
            self.check_names(both, [
                # A class name is no uppercase literal, but an escaped letter is.
                (r"[\w]foo", both), (r"[[:upper:]\d]foo", both), (r"\x66oo", both), (r"^x\x46", []),
                (r"\x58F", both[:1]), (r"[\x41-\x5a]foo", []), (r"(?i)\x46oo", both), (r"[\w]FOO", both[:1])], *mode)
            self.check_names([], [(r"[\w]foo", lower), (r"\x66oo\.txt$", lower)], *mode, "-s")
            self.check_names([], [(r"[\w]foo", both), ("txt$", both)], *mode, "--and", r"^[\w.]+$")
            self.check_names([], [("txt", both[:1]), ("foo", []), (r"(?i)[\w]foo", both[:1])], *mode, "--and", r"\x46")
            self.check_names([], [(r"/[\w]+/[x]\w+\.txt$", both), (r"e/[\w]+/", both), (r"sub\x2f[\w]", both),
                                  (r"^[\w]", [])], *mode, "-p", "-e", "txt")
        self.check_lines(["tree/sub/x\x1b[1;32mfoo.txt\x1b[0m", "tree/sub/X\x1b[1;32mFOO.txt\x1b[0m"],
                         "-calways", r"[\x66]oo\.\w+$", "tree")

    def test_invalid_regex_fails_before_opening_any_root(self):
        self.put("match.txt")
        missing = "unopened-root-42"
        for args, culprit in (
            (("[", missing), b"'['"),
            (("--and", "(", "match", missing, "tree"), b"--and '('"),
            (("-q", "--and", "match", "--and", "(?i)[", "", "tree", missing), b"--and '(?i)['"),
            (("--tracked", "--and", "[", "match", missing), b"--and '['"),
            (("-C", missing, "--and=[", "match", "tree"), b"--and '['"),
            (("--and", "[\ncontrol", "", "tree"), b"--and"),
        ):
            with self.subTest(args=args):
                proc = subprocess.run([self.exe, *args], cwd=self.cwd, input=b"", capture_output=True,
                                      env=self.env, timeout=10)
                self.assertEqual((proc.returncode, proc.stdout), (2, b""))
                self.assertIn(b"sfd: invalid regular expression", proc.stderr)
                self.assertIn(culprit, proc.stderr)
                self.assertNotIn(b"Slop runtime error", proc.stderr)
                self.assertNotIn(os.fsencode(missing), proc.stderr)
                self.assertEqual(len(proc.stderr.splitlines()), 1)

    def test_non_regex_patterns_keep_their_syntax_with_and(self):
        self.put("[a1.txt")
        self.put("a2.txt")
        self.check_lines(["tree/[a1.txt"], "-F", "--and", "[", ".txt", "tree")
        self.check_lines(["tree/[a1.txt"], "-g", "--and", "*1.*", "*.txt", "tree")
        self.check_lines(["tree/[a1.txt"], "--and", r"\d\.txt$", r"(?i)^\[a", "tree")

    def test_depth_directory_and_implicit_root(self):
        self.put("a/b/c")
        self.put("file")
        self.check_lines(["tree/"], "-d1")
        self.check_lines(["./tree/"], "-d", "1", "", ".")
        self.check_lines(["tree/a/b/"], "--exact-depth", "2", "-td", "", "tree")
        self.check_lines(["tree/a/b/c"], "--min-depth=3", "", "tree")
        self.check_lines([], "--max-depth", "0", "", "tree")
        self.check_lines(["tree/a/", "tree/file"], "--prune", "", "tree")
        self.check_lines(["tree/a/b/c", "tree/file"], "-tf", "", "tree")
        self.check_lines(["tree/a/b/c", "tree/a/b/c"], "-tf", "", "tree/a", "tree/a")

    def test_explicit_root_and_absolute_matching(self):
        self.put("a/b/needle")
        self.check_lines(["b/needle"], "-C", "tree/a", "-p", r"/tree/a/b/needle$")
        self.check_lines(["./b/needle"], "-Ctree/a", "-tf", "", ".")
        self.check_lines([self.root / "a/b/needle"], "-a", "-C", "tree", "needle", "a")
        self.check_lines([self.root / "a/../a/b/needle"], "-a", "needle", "./tree/a/../a")
        self.check_lines(["tree/a/b/needle"], "-gp", "**/a/*/needle", "tree")
        self.check_lines(["tree/a/b/", "tree/a/b/needle"], "-gp", "**/a/**", "tree")
        self.assertEqual(self.run_finder("a/b", status=1, error=True), b"")

    def test_multiple_path_patterns_with_pruning(self):
        for folder in ("North1", "North4", "South2"):
            for name in ("APP7.log", "app9.txt", "debug.log"):
                self.put(f"{folder}/store/{name}")
        self.put("North1/old/store/APP7.log")
        self.check_lines(["tree/North1/store/APP7.log"], "-pi", "-e", "log", "-E", "old",
                         "--and", "/app", "--and", "/store/", "/north[1-3]/", "tree")
        # An alternative ending at the basename can distinguish siblings.
        self.check_lines(["tree/South2/store/app9.txt"], "-p", "app9|/absent/", "tree/South2")
        self.put("box/other/box/tail")
        self.check_lines(["tree/box/"], "--prune", "--and", "^b", "box", "tree")
        self.assertEqual(self.run_finder("-qp", "--and", "/box/", "absent", "tree", status=1), b"")

    def test_wildcard_suffixes_and_literal_case(self):
        self.put("a/Report7.LOG")
        self.put("a/ReportB.log")
        self.put("a/Report5.cfg")
        self.check_lines(["tree/a/Report7.LOG"], "-g", "*[0-9].log", "tree")
        self.check_lines(["tree/a/ReportB.log"], "-igp", "**/a/*[!0-9].LOG", "tree")
        self.check_lines([], "-gp", "*[0-9].log", "tree")
        self.check_lines(["tree/a/Report5.cfg"], "-iF", "rEPORt5", "tree")
        self.check_lines(["tree/a/Report7.LOG"], "-iF", "REPORT7", "tree")
        self.check_lines(["tree/a/Report7.LOG"], "-p", r"/a/Report7\.LOG$", "tree")

    def test_glob_prefix_before_size_preserves_ranges_case_and_links(self):
        for name in ("Log-A4.CSV", "log-c7.csv", "log-d5.csv", "log-a3.csv"):
            self.put("deep/nested/" + name, b"text")
        self.put("deep/nested/log-b6.csv", b"too long")
        (self.root / "alias").symlink_to("deep/nested")
        (self.root / "log-a6.csv").symlink_to("deep/nested/log-c7.csv")
        for workers in ("-j1", "-j4"):
            opts = (workers, "-tf", "-S", "-4b", "-g")
            self.check_lines(["tree/deep/nested/log-c7.csv"], *opts, "-s", "log-[a-c][4-8].csv", "tree")
            self.check_lines(["tree/alias/Log-A4.CSV", "tree/alias/log-c7.csv"],
                             *opts, "-i", "LOG-[A-C][4-8].csv", "tree/alias")
            expected = ["tree/log-a6.csv"] + [
                f"tree/{root}/{name}" for root in ("alias", "deep/nested") for name in ("Log-A4.CSV", "log-c7.csv")
            ]
            self.check_lines(expected, *opts, "-iL", "log-[a-c][4-8].csv", "tree")
            self.check_lines(expected, *opts, "-iL", "--show-errors", "log-[a-c][4-8].csv", "tree")

    def test_multiple_brace_groups_in_globs_and_exclusions(self):
        for name in ("src/a.c.in", "src/a.c.out", "lib/b.h.out", "lib/!keep", "other/a.py.in"):
            self.put(name, b"x")
        for jobs in ("-j1", "-j4"):
            args = (jobs, "-tf", "-S1b")
            self.check_lines(["tree/src/a.c.in", "tree/src/a.c.out", "tree/lib/b.h.out"],
                             *args, "-g", "*.{c,h}.{in,{t,out}}", "tree")
            self.check_lines(["tree/src/a.c.out", "tree/lib/b.h.out"], *args,
                             "-pg", "**/{src,lib}/{a,b}.{c,h}.out", "tree")
            self.check_lines(["tree/other/a.py.in"], *args, "-E", "{src,lib}/{a,b}.*",
                             "-E", "{!keep,other.txt}", "", "tree")
        for mode in ("-g", "-E"):
            self.run_finder(mode, "{a,b}" * 32, status=2, error=True)

    def test_glob_prefix_keeps_escapes_alternatives_and_complex_classes(self):
        for name in ("log-a7.csv", "log-d8.csv", "log-e9.csv", "log-[0].csv", "écho.csv", "other.csv"):
            self.put("nested/" + name, b"x")
        for glob, expected in (
            ("log-?[7-8].csv", ["log-a7.csv", "log-d8.csv"]),
            ("log-[!a-c][89].csv", ["log-d8.csv", "log-e9.csv"]),
            (r"log-\[0\].csv", ["log-[0].csv"]),
            ("{écho,other}.csv", ["écho.csv", "other.csv"]),
            ("é*.csv", ["écho.csv"]),
        ):
            with self.subTest(glob=glob):
                self.check_lines(["tree/nested/" + name for name in expected], "-S1b", "-g", glob, "tree")
        self.check_lines(["tree/nested/log-d8.csv"], "-S1b", "-pg", "**/log-[b-d]?.csv", "tree")
        self.assertEqual(self.run_finder("-S1b", "-g", "other*.csv", "missing", status=1, error=True), b"")

    def test_non_ascii_fixed_strings_keep_literal_metacharacters(self):
        self.put(r"résumé[1].*\E.txt")
        self.put("résumé1.unsafe")
        self.check_lines([r"tree/résumé[1].*\E.txt"], "-Fi", r"résumé[1].*\E", "tree")
        self.check_lines([], "-Fs", r"RÉSUMÉ[1].*\E", "tree")
        if sys.platform != "darwin":
            self.put(os.fsdecode(b"item-\xff.TXT"))
            self.assertEqual(self.run_finder("-Fi", b"\xff.txt", "tree"), b"tree/item-\xff.TXT\n")

    def test_optional_unicode_literal_folding_and_highlight(self):
        # A statically linked build without PCRE2 retains its byte matcher.
        self.put("µ")
        self.put("μ")
        if self.run_finder("-Fi", "µ", "tree") == "tree/µ\n".encode():
            self.skipTest("Unicode folding unavailable in this build")
        self.check_lines(["tree/µ", "tree/μ"], "-Fi", "µ", "tree")
        self.put("directory/RÉSUMÉ[1].txt")
        self.put("directory/résumé1.txt")
        self.check_lines(["tree/directory/RÉSUMÉ[1].txt"], "-Fi", "résumé[1]", "tree")
        self.check_lines(["tree/directory/RÉSUMÉ[1].txt"], "-Fi", "--and", "résumé", "[1]", "tree")
        self.put("Knot")
        self.assertEqual(self.run_finder("-calways", "Knot", "tree"), b"tree/\x1b[1;32mKnot\x1b[0m\n")

    def test_nul_records_preserve_name_bytes(self):
        path = ("tree/path [漢]\nwith spaces.rs".encode() if sys.platform == "darwin" else b"tree/path [\xff]\nwith spaces.rs")
        self.put(os.fsdecode(path[5:]))
        self.assertEqual(self.run_finder("-0", "-g", "*.rs"), b"./" + path + b"\0")
        self.assertEqual(self.run_finder("-0", "-tf", "", "tree"), path + b"\0")
        self.assertEqual(self.run_finder("-0", "-tf", "--strip-cwd-prefix"), path + b"\0")
        self.put("-leading-dash")
        self.assertEqual(self.run_finder("-Ctree", "--", "-leading"), b"./-leading-dash\n")

    def test_many_exclusions_do_not_match_every_name_in_full(self):
        for i in range(10000):
            self.put(f"a_file_{i}.txt")
        rules = [arg for i in range(3000) for arg in ("-E", f"*_[0-9]{i}.tmp", "-E", f"*[a-z]_*_?{i}.o")]
        before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime
        found = self.run_finder(*rules, "-E", "*[1-9].txt", ".", "tree")
        self.assertLess(resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime - before, 2)
        self.assertCountEqual(found.split(), [b"tree/a_file_%d.txt" % i for i in range(0, 10000, 10)])

    def test_the_end_of_a_name_can_rule_an_exclusion_out(self):
        names = {"a.O", "a.o", "a]b", "ab", "b*", "é", "sub/out/x.o", "sub/xout", "xé"}
        for name in names:
            self.put(name)
        for rule, hidden in (
            ("*.o", {"a.o", "sub/out/x.o"}), ("sub/**/x.o", {"sub/out/x.o"}), ("**/out/*", {"sub/out/x.o"}),
            ("sub/?out", {"sub/xout"}), (r"[a-z]\*", {"b*"}), ("?]b", {"a]b"}), (r"*\]b", {"a]b"}), ("a?b", {"a]b"}),
            ("*[é]", {"é", "xé"}), ("?é", {"xé"}), ("out/", {"sub/out/x.o"}), ("/sub/**", {"sub/out/x.o", "sub/xout"}),
            ("{ab,**/xou?}", {"ab", "sub/xout"}),
        ):
            with self.subTest(rule=rule):
                self.check_lines(["tree/" + name for name in names - hidden], "-tf", "-E", rule, ".", "tree")

    def test_ignore_files_hidden_and_pruning(self):
        (self.root / ".git").mkdir()
        self.put(".gitignore", b"archive/\n*.bak\n")
        self.put(".ignore", b"scratch/\n")
        self.put(".fdignore", b"*.obj\n")
        for name in ["archive/x", "scratch/x", ".private/x", "x.bak", "x.obj", "x.rs"]:
            self.put(name)
        self.check_lines(["tree/x.rs"], "-tf", "", "tree")
        self.check_lines(["tree/x.rs", "tree/archive/x", "tree/x.bak"], "--no-ignore-vcs", "-tf", "", "tree")
        self.check_lines(["tree/archive/x", "tree/scratch/x", "tree/x.bak", "tree/x.obj", "tree/x.rs"],
                         "-I", "-tf", "", "tree")
        self.check_lines(["tree/scratch/x"], "-I", "-E", "archive", "^x$", "tree")
        self.check_lines(["tree/.private/x", "tree/scratch/x", "tree/archive/x"], "-u", "^x$", "tree")
        self.check_lines(["tree/x.rs"], "-Itf", "-E", "*", "-E", "!*.rs", "", "tree")
        self.check_lines([], "-Itf", "-E", "*", "-E", "!*.rs", "-E", "*", "", "tree")

    def test_ignore_rules_can_include_hidden_names(self):
        for name in ("a", ".env", ".github/wf/ci.yml", ".github/.cache", "sub/.env", "sub/b"):
            self.put(name)
        self.put(".gitignore", b".*\n!.gitignore\n!.github\n")
        self.check_lines(["tree/a", "tree/sub/", "tree/sub/b"], "", "tree")
        (self.root / ".git").mkdir()
        shown = ["tree/a", "tree/sub/", "tree/sub/b", "tree/.github/", "tree/.github/wf/",
                 "tree/.github/wf/ci.yml", "tree/.gitignore"]
        for flags in (("-j1",), ("-j4",), ("-L",)):
            self.check_lines(shown, *flags, "", "tree")
        self.check_lines(["tree/.github/wf/ci.yml"], "-S0b", "-e", "yml", "", "tree")
        self.check_lines(["tree/.github/"], "--prune", "github", "tree")
        self.check_lines(shown[:3], "--no-ignore-vcs", "", "tree")
        self.check_lines(shown[:3], "-I", "", "tree")
        self.put("sub/.fdignore", b"!.env\n")
        self.check_lines(["tree/sub/.env"], "env", "tree")
        self.put(".ignore", b".github\n")
        self.check_lines(shown[:3] + ["tree/sub/.env", "tree/.gitignore"], "", "tree")

    def test_nested_repository_and_ancestor_rules(self):
        (self.root / ".git").mkdir()
        self.put(".gitignore", b"*.tmp\n")
        self.put(".ignore", b"*.bin\n")
        self.put(".fdignore", b"*.obj\n")
        for folder in ("lib", "nested"):
            for suffix in ("tmp", "bin", "obj", "txt"):
                self.put(f"{folder}/item.{suffix}")
        (self.root / "nested/.git").mkdir()
        self.check_lines(["tree/lib/item.txt"], "-tf", "", "tree/lib")
        # A repository boundary resets only the .gitignore rules.
        self.check_lines(["tree/nested/item.txt", "tree/nested/item.tmp"], "-tf", "", "tree/nested")
        self.check_lines(["tree/lib/item.txt", "tree/nested/item.txt", "tree/nested/item.tmp"],
                         "-tf", "", "tree")

    def test_local_excludes_and_recursive_ignore(self):
        self.put(".git/info/exclude", b"local.txt\n")
        self.put(".gitignore", b"src/**/debug.log\n")
        self.put("local.txt")
        self.put("src/debug.log")
        self.put("src/a/b/debug.log")
        self.put("src/a/b/report.log")
        self.put("other/debug.log")
        self.check_lines(["tree/src/a/b/report.log", "tree/other/debug.log"], "-tf", "", "tree")

    def test_file_types_and_intersected_byte_ranges(self):
        self.put("exec", b"abc").chmod(0o755)
        self.put("data", b"test")
        self.put("empty")
        self.put("only-hidden/.keep")
        (self.root / "vacant").mkdir()
        self.put("large", b"." * 1024)
        self.check_lines(["tree/exec"], "--type", "executable", "", "tree")
        self.check_lines(["tree/empty", "tree/vacant/"], "-te", "", "tree")
        self.check_lines(["tree/empty"], "-tf", "-te", "", "tree")
        self.check_lines(["tree/vacant/"], "-td", "-te", "--exact-depth=1", "", "tree")
        self.check_lines(["tree/exec", "tree/data"], "-S+3b", "--size=-4b", "", "tree")
        self.check_lines(["tree/large"], "-S", "+1ki", "", "tree")
        self.check_lines([], "-S+5b", "-S-4b", "", "tree")

    def test_links_following_and_dangling_targets(self):
        self.put("src/file", b"data").chmod(0o755)
        (self.root / "alias").symlink_to("src")
        (self.root / "link").symlink_to("src/file")
        (self.root / "missing").symlink_to("absent")
        self.check_lines(["tree/alias", "tree/link", "tree/missing"], "-tl", "", "tree")
        self.check_lines(["tree/link"], "-tl", "-S", "8b", "", "tree")
        self.check_lines(["tree/missing"], "-L", "-tl", "", "tree")
        self.check_lines(["tree/src/file", "tree/alias/file", "tree/link"], "-Ltf", "", "tree")
        self.check_lines(["tree/alias/file"], "-tf", "", "tree/alias")

    def test_followed_links_that_fail_are_errors_unless_the_target_is_missing(self):
        self.put("file")
        for name, target in (("missing", "absent"), ("self", "self"), ("below", "file/x")):
            (self.root / name).symlink_to(target)
        self.check_lines(["tree/missing", "tree/self", "tree/below"], "-tl", "", "tree")
        proc = subprocess.run([self.exe, "-L", "-tl", "--show-errors", "", "tree"], cwd=self.cwd,
                              env=self.env, capture_output=True, timeout=5)
        self.assertEqual((proc.returncode, proc.stdout), (0, b"tree/missing\n"))
        self.assertCountEqual(proc.stderr.decode().splitlines(),
                              [f"sfd: tree/{name}: {os.strerror(code)}"
                               for name, code in (("self", errno.ELOOP), ("below", errno.ENOTDIR))])

    @unittest.skipUnless(os.geteuid(), "root can list any directory")
    def test_unreadable_directories_are_listed_and_reported(self):
        for name in ("ok/file", "locked/file", "private/file", "outer/inner/file"):
            self.put(name, b"x")
        (self.root / "alias").symlink_to("locked")
        (self.root / "ok/up").symlink_to("..")
        for name, mode in (("locked", 0), ("private", 0o311), ("outer", 0o444)):
            self.addCleanup((self.root / name).chmod, 0o755)
            (self.root / name).chmod(mode)
        dirs = ["tree/locked/", "tree/private/", "tree/ok/", "tree/outer/", "tree/outer/inner/"]
        denied = os.strerror(errno.EACCES)
        for jobs in ("-j1", "-j4"):
            self.check_lines(dirs + ["tree/ok/file", "tree/ok/up", "tree/alias"], jobs, "", "tree")
            self.check_lines(dirs, jobs, "-td", "", "tree")
            self.check_lines(["tree/locked/"], jobs, "-td", "--and", "ed$", "^lock", "tree")
            self.check_lines(["tree/locked/"], jobs, "--exact-depth=1", "--changed-within=1d", "-g", "lock*", "tree")
            self.check_lines(dirs[1:], jobs, "-td", "-E", "locked/", "", "tree")
            self.check_lines([], jobs, "-te", "", "tree")
            # Followed links to a closed directory or an ancestor are only errors.
            self.check_lines(dirs + ["tree/ok/file"], jobs, "-L", "", "tree")
            self.check_lines(dirs + ["tree/ok/file", "tree/ok/up", "tree/alias"], jobs, "--one-file-system", "", "tree")
            for query, hits in ((("locked",), ["tree/locked/"]), (("--and", "z", "e"), [])):
                with self.subTest(jobs=jobs, query=query):
                    proc = subprocess.run([self.exe, jobs, "--show-errors", *query, "tree"], cwd=self.cwd,
                                          env=self.env, capture_output=True, timeout=5)
                    self.assertEqual((proc.returncode, proc.stdout.decode().splitlines()), (0, hits))
                    self.assertCountEqual(proc.stderr.decode().splitlines(),
                                          [f"sfd: {path}: {denied}" for path in
                                           ("tree/locked", "tree/private", "tree/outer/inner")])
        self.assertEqual(self.run_finder("-q", "locked", "tree"), b"")

    @unittest.skipUnless(os.geteuid(), "root can search any directory")
    def test_directory_rules_apply_when_stat_fails(self):
        outer = self.root / "outer"
        for name in ("inner", "skip", ".on", ".off"):
            (outer / name).mkdir(parents=True)
        self.put(".ignore", b"skip/\n!.on/\n")
        self.addCleanup(outer.chmod, 0o755)
        outer.chmod(0o444)
        for flags in ((), ("-L",), ("--one-file-system",)):
            self.check_lines(["tree/outer/", "tree/outer/inner/", "tree/outer/.on/"], *flags, "", "tree")

    def test_changed_at_a_strict_utc_boundary(self):
        epoch = 1_577_836_800_000_000_000  # 2020-01-01 UTC
        for name, offset in (("early", -1), ("at", 0), ("late", 1)):
            os.utime(self.put(name), ns=(epoch + offset, epoch + offset))
        self.check_lines(["tree/early"], "--changed-before", "2020-01-01", "", "tree")
        self.check_lines(["tree/late"], "--changed-within=2020-01-01T01:00:00+01:00", "", "tree")
        self.check_lines(["tree/at"], "--changed-before", "2020-01-01T00:00:00.000000001Z",
                         "--changed-within", "2019-12-31T23:59:59.999999999z", "", "tree")
        self.check_lines(["tree/early"], "--changed-before", "2019-12-31 16:00-0800", "", "tree")
        self.check_lines([], "--changed-before", "2020-02-29", "--changed-within", "2020-03-01",
                         "", "tree")

    def test_relative_and_malformed_times(self):
        now = time.time()
        for name, age in (("recent", 3600), ("old", 5 * 86400)):
            os.utime(self.put(name), (now - age, now - age))
        for cutoff in ("2h", "2 hours", "1h30min", "3 days", "120m", "10000s"):
            self.check_lines(["tree/recent"], "--changed-within", cutoff, "", "tree")
        self.check_lines(["tree/old"], "--changed-before", "3d", "--changed-within", "1w", "", "tree")
        self.check_lines(["tree/old"], "--changed-before", "1mo", "--changed-before", "1d", "", "tree")
        for invalid in ("", "1", "yesterday", "2d?", "1.5h", "2020-04-31", "2019-02-29",
                        "2000-02-29T01:30:60", "2020-01-01T00:00:00+24:01", "9" * 100 + "y"):
            with self.subTest(invalid=invalid):
                self.assertEqual(self.run_finder("--changed-before", invalid, status=1, error=True), b"")
        self.assertEqual(self.run_finder("--changed-within", status=2, error=True), b"")

    def test_months_and_years_follow_the_calendar(self):
        now = datetime.datetime.now(datetime.timezone.utc)
        for text, months in (("1mo", 1), ("3 months", 3), ("11mos", 11), ("1y", 12), ("4years", 48),
                             ("1y 13months", 25), ("30yrs", 360)):
            index = now.year * 12 + now.month - 1 - months
            year, month = index // 12, index % 12 + 1
            day = min(now.day, calendar.monthrange(year, month)[1])
            cutoff = now.replace(year=year, month=month, day=day).timestamp()
            for name, offset in (("before", -600), ("after", 600)):
                os.utime(self.put(name), (cutoff + offset,) * 2)
            with self.subTest(text=text):
                self.check_lines(["tree/after"], "--changed-within", text, "", "tree")
                self.check_lines(["tree/before"], "--changed-before", text, "", "tree")
        for text in ("2100y", "99999months", "9" * 18 + "y"):
            self.assertEqual(self.run_finder("--changed-within", text, status=1, error=True), b"")

    def test_pre_epoch_file_seconds_are_clamped(self):
        os.utime(self.put("old"), (-30, -30))
        # The runtime represents file seconds as an unsigned, saturating usize.
        self.check_lines([], "--changed-before", "1970-01-01", "", "tree")
        self.check_lines(["tree/old"], "--changed-before", "1970-01-01T00:00:01Z", "", "tree")
        # A file from before 1970 has no fraction of a second either.
        os.utime(self.root / "old", ns=(-29_750_000_000,) * 2)
        self.put(".git/index", git_index([("old", 0o100644, 0)]))
        for mode in ((), ("--tracked",)):
            with self.subTest(mode=mode):
                self.check_lines([], *mode, "--changed-within", "1970-01-01", "", "tree")
                self.check_lines(["tree/old"], *mode, "--changed-before", "1970-01-01T00:00:00.1Z", "", "tree")

    def test_tracked_uses_the_index_and_preserves_unmerged_entries(self):
        self.put("src/untracked.txt")
        self.put(".gitignore", b"src/\n")
        records = [(".hidden/file", 0o100644, 0), ("deleted", 0o100644, 0),
                   ("link", 0o120000, 0), ("module", 0o160000, 0),
                   ("src/old.txt", 0o100644, 0), ("src/same.txt", 0o100644, 1),
                   ("src/same.txt", 0o100644, 2)]
        self.put(".git/index", git_index(records))
        self.check_lines(["tree/deleted", "tree/link", "tree/module/", "tree/src/old.txt",
                          "tree/src/same.txt", "tree/src/same.txt"], "--tracked", "", "tree")
        self.check_lines(["tree/.hidden/file"], "--tracked", "-H", "file", "tree")
        self.check_lines(["tree/module/"], "--tracked", "-td", "", "tree")
        self.check_lines(["tree/link"], "--tracked", "-tl", "", "tree")
        self.check_lines(["tree/src/same.txt"] * 2, "--tracked", "--and", "^s", "-e", "txt",
                         "--exact-depth", "2", "", "tree")
        self.check_lines([], "--tracked", "-E", "src/", "-e", "txt", "", "tree")
        self.assertEqual(self.run_finder("--tracked", "-C", "tree/src", "-0", "old"), b"./old.txt\0")
        (self.cwd / "alias").symlink_to("tree/src")
        self.check_lines(["alias/old.txt"], "--tracked", "old", "alias")
        self.check_lines([self.root / "src/old.txt"], "--tracked", "-a", "-C", "alias", "old")

    def test_smart_case_uses_literals_across_all_patterns(self):
        names = ["XFOO", "xfoo", "lowerUPPER", "lowerupper", "LOWERUPPER", "LOWERupper"]
        for name in names:
            self.put(name)
        self.put(".git/index", git_index([(name, 0o100644, 0) for name in names]))
        for mode in ((), ("--tracked",)):
            for expr in (r"\S+foo", r"\Dfoo", r"(?P<Upper>[a-z])foo"):
                self.check_lines(["tree/XFOO", "tree/xfoo"], *mode, expr, "tree")
            self.check_lines(["tree/lowerUPPER"], *mode, "lower", "--and", "UPPER", "tree")
            self.check_lines(["tree/lowerUPPER"], *mode, "UPPER", "--and", "lower", "tree")
            self.check_lines(["tree/lowerUPPER", "tree/LOWERUPPER"], *mode, "(?i)lower", "--and", "UPPER", "tree")
            self.check_lines(["tree/" + name for name in names[2:]], *mode, "-i", "lower", "--and", "UPPER", "tree")
            self.check_lines(["tree/lowerUPPER"], *mode, "-F", "lower", "--and", "UPPER", "tree")
        self.put(r"\Sfoo")
        self.put(r"\sFOO")
        self.check_lines([r"tree/\Sfoo"], r"\\Sfoo", "tree")
        self.check_lines([r"tree/\Sfoo"], "-F", r"\Sfoo", "tree")

    def test_tracked_real_metadata_is_optional(self):
        self.put("bin/tool", b"ABC").chmod(0o755)
        self.put("empty")
        os.utime(self.root / "empty", (123456, 123456))
        self.put(".git/index", git_index([("bin/tool", 0o100644, 0), ("empty", 0o100644, 0),
                                          ("gone", 0o100755, 0)]))
        self.check_lines(["tree/bin/tool"], "--tracked", "-tx", "", "tree")
        self.check_lines(["tree/empty"], "--tracked", "-te", "", "tree")
        self.check_lines(["tree/bin/tool"], "--tracked", "-S", "3b", "", "tree")
        self.check_lines(["tree/empty"], "--tracked", "--changed-before", "2000-01-01", "", "tree")

    @unittest.skipUnless(os.geteuid(), "root can search any directory")
    def test_tracked_files_that_cannot_be_inspected_are_reported(self):
        for name in ("src/a", "src/b.c", "lib/c", "module/d"):
            self.put(name, b"data")
        self.put(".git/index", git_index([("gone", 0o100644, 0), ("lib/c", 0o100644, 0), ("lib/c/d", 0o100644, 0),
                                          ("module", 0o160000, 0), ("src/a", 0o100644, 0), ("src/b.c", 0o100644, 0)]))
        for name, mode in (("src", 0o600), ("module", 0)):
            self.addCleanup((self.root / name).chmod, 0o755)
            (self.root / name).chmod(mode)
        for args, shown, unseen in (
                (("-S+1b",), ["lib/c"], ["src/a", "src/b.c"]), (("-tx",), [], ["src/a", "src/b.c"]),
                (("--changed-within=9d", "-tf"), ["lib/c"], ["src/a", "src/b.c"]),
                (("-S+1b", "-E*.c"), ["lib/c"], ["src/a"]), (("-S+1b", "--and", "c$"), ["lib/c"], ["src/b.c"]),
                (("-te",), [], ["module", "src/a", "src/b.c"]),
                (("-tf",), ["gone", "lib/c", "lib/c/d", "src/a", "src/b.c"], [])):
            with self.subTest(args=args):
                self.check_lines(["tree/" + name for name in shown], "--tracked", *args, ".", "tree")
                proc = subprocess.run([self.exe, "--tracked", "--show-errors", *args, ".", "tree"], cwd=self.cwd,
                                      env=self.env, capture_output=True, timeout=5)
                self.assertEqual((proc.returncode, proc.stdout.decode().splitlines()),
                                 (0, ["tree/" + name for name in shown]))
                self.assertEqual(proc.stderr.decode().splitlines(),
                                 [f"sfd: tree/{name}: {os.strerror(errno.EACCES)}" for name in unseen])

    def test_gitdir_and_index_encodings(self):
        self.put(".git", b"gitdir: ../metadata\n")
        meta = self.cwd / "metadata"
        meta.mkdir()
        records = [(b"code/a" + b"x" * 150, 0o100644, 0), (b"code/b\n\xff", 0o100644, 0)]
        for version in (2, 3, 4):
            for width in (20, 32):
                with self.subTest(version=version, width=width):
                    data = git_index(records, version, width, b"TREE\x00\x00\x00\x01x")
                    (meta / "index").write_bytes(data)
                    output = self.run_finder("--tracked", "-0", "", "tree")
                    self.assertEqual(output, b"".join(b"tree/" + row[0] + b"\0" for row in records))

    def test_linked_git_metadata_still_requires_regular_files(self):
        repo = self.cwd / "metadata"
        repo.mkdir()
        (self.root / ".git").symlink_to("../metadata")
        (repo / "index").symlink_to("../saved-index")
        saved = self.cwd / "saved-index"
        saved.write_bytes(git_index([("found", 0o100644, 0)]))
        self.check_lines(["tree/found"], "--tracked", "", "tree")
        (self.root / ".git").unlink()
        (self.cwd / "marker").write_bytes(b"gitdir: ../metadata\n")
        (self.root / ".git").symlink_to("../marker")
        self.check_lines(["tree/found"], "--tracked", "", "tree")
        saved.unlink()
        self.assertEqual(self.run_finder("--tracked", "", "tree", status=1, error=True), b"")
        os.mkfifo(saved)
        self.assertEqual(self.run_finder("--tracked", "", "tree", status=1, error=True), b"")

    def test_corrupt_extension_reports_the_layout_that_got_further(self):
        for version in (2, 3, 4):
            for width in (20, 32):
                with self.subTest(version=version, width=width):
                    data = git_index([("hello.txt", 0o100644, 0)], version, width, b"TREE")
                    self.put(".git/index", data)
                    proc = subprocess.run([self.exe, "--tracked", "", "tree"], cwd=self.cwd,
                                          capture_output=True, timeout=5)
                    self.assertEqual((proc.returncode, proc.stdout), (1, b""))
                    self.assertEqual(proc.stderr, b"sfd: tree: truncated Git extension\n")

    def test_tracked_rejects_unsafe_or_truncated_indexes_without_partial_output(self):
        self.assertEqual(self.run_finder("--tracked", "", "tree", status=1, error=True), b"")
        (self.root / ".git").mkdir()
        self.check_lines([], "--tracked", "", "tree")
        valid = [("a", 0o100644, 0), ("b", 0o100644, 0)]
        plain = git_index(valid)
        extended = git_index(valid, 3)
        compressed = git_index(valid, 4)
        broken = [b"", b"DIRC", b"DIRC" + struct.pack(">II", 2, 0xFFFFFFFF) + b"\0" * 20,
                  plain[:-1], git_index(valid, extension=b"link\0\0\0\0"),
                  plain[:72] + b"\x0f\xff" + plain[74:],
                  extended[:74] + b"\x80" + extended[75:],
                  compressed[:74] + b"\xff" + compressed[75:]]
        for bad_name in ("../file", "/absolute", "a//b", ".git/config", "a/./b"):
            broken.append(git_index([valid[0], (bad_name, 0o100644, 0)]))
        for n, data in enumerate(broken):
            with self.subTest(n=n):
                self.put(".git/index", data)
                self.assertEqual(self.run_finder("--tracked", "-H", "", "tree", status=1, error=True), b"")
        (self.root / ".git/index").unlink()
        os.mkfifo(self.root / ".git/index")
        self.assertEqual(self.run_finder("--tracked", "", "tree", status=1, error=True), b"")

    def test_directory_filters_preserve_exceptions_and_physical_emptiness(self):
        self.put("drop-cache/target/file")
        self.put("drop-keep/target/file")
        self.put("app/drop-one/target/file")
        self.put("app/deep/target/file")
        self.put("app/target/.hidden")
        (self.root / "app/vacant").mkdir()
        expected = ["tree/app/deep/target/", "tree/app/target/"]
        for workers in ("-j1", "-j4"):
            self.check_lines(expected, workers, "-td", "-E", "drop-*", "target", "tree")
            self.check_lines(expected + ["tree/drop-keep/target/"], workers, "-td", "-E", "drop-*/",
                             "-E", "!drop-keep/", "target", "tree")
            self.check_lines(expected + ["tree/app/drop-one/target/"], workers, "-td", "-E",
                             "/drop-*", "target", "tree")
            self.check_lines(["tree/app/vacant/"], workers, "-td", "-te", "-E", "drop-*", "", "tree")

    def test_extension_and_metadata_filters_preserve_control_files_and_links(self):
        (self.root / ".git").mkdir()
        self.put(".gitignore", b"cache/\n")
        self.put(".fdignore", b"skip.dat\n")
        self.put(".ignore", b"*.tmp\n")
        self.put("cache/hit.txt", b"1")
        self.put("src/skip.dat", b"2")
        self.put("src/no.tmp", b"3")
        self.put("src/too-large.txt", b"12345")
        os.utime(self.put("src/a.TXT", b"12"), (123456, 123456))
        self.put("src/b.dat", b"123")
        (self.root / "mirror").symlink_to("src")
        (self.root / "linked.txt").symlink_to("src/a.TXT")
        options = ("-tf", "-S", "-3b", "-e", "txt", "-e", "DAT", "-e", "tmp", ".", "tree")
        for workers in ("-j1", "-j4"):
            self.check_lines(["tree/src/a.TXT", "tree/src/b.dat"], workers, *options)
            self.check_lines(["tree/src/a.TXT", "tree/src/b.dat", "tree/mirror/a.TXT",
                              "tree/mirror/b.dat", "tree/linked.txt"], workers, "-L", *options)
            self.check_lines(["tree/linked.txt"], workers, "-tl", "-S", "9b", "-e", "txt", "", "tree")
            self.check_lines(["tree/mirror/a.TXT"], workers, "-e", "txt", "--changed-before",
                             "2000-01-01", "", "tree/mirror")
            fast = self.run_finder(workers, "-L", *options)
            checked = self.run_finder(workers, "-L", "--show-errors", *options)
            self.assertCountEqual(fast.splitlines(), checked.splitlines())

    def test_dash_prefix_uses_first_displayed_component(self):
        names = ["-folder/file", "-top", "safe/-file"]
        for name in names:
            self.put(name)
        self.put(".git/index", git_index([(name, 0o100644, 0) for name in names]))
        expected = ["./-folder/file", "./-top", "safe/-file"]
        for mode in ((), ("--tracked",)):
            args = (*mode, "-C", "tree", "-tf")
            self.check_lines(expected, *args)
            zero = self.run_finder(*args, "-0", "--strip-cwd-prefix")
            self.assertCountEqual(zero.split(b"\0"), [os.fsencode(s) for s in expected] + [b""])
            self.check_lines(["tree/" + name for name in names], *mode, "-tf", "", "tree")
        self.check_lines(["./-folder/file"], "-C", "tree", "--", "file", "-folder")

    def test_pattern_and_base_diagnostics(self):
        self.put("sub/file")
        for args, expected in [(("file", "--and", "f", "--and", "sub/file"), b"--full-path"),
                               (("-C", "missing", "file"), b"sfd: missing:")]:
            proc = subprocess.run([self.exe, *args], cwd=self.cwd, capture_output=True, timeout=5)
            self.assertEqual((proc.returncode, proc.stdout), (1, b""))
            self.assertIn(expected, proc.stderr)
        self.check_lines(["tree/sub/file"], "-p", "file", "--and", "sub/file")

    def test_oversized_flags_are_usage_errors(self):
        self.put("ok")
        self.check_lines(["tree/ok"], "-d65534", "ok")
        for key in ("-d", "--exact-depth"):
            proc = subprocess.run([self.exe, key, "65535"], cwd=self.cwd, capture_output=True, timeout=5)
            self.assertEqual((proc.returncode, proc.stdout), (2, b""))
            self.assertIn(b"65534", proc.stderr)
        huge = "9" * 100
        for key in ("-d", "--min-depth", "--exact-depth", "-j", "--max-results", "-S"):
            value = "+99999999999t" if key == "-S" else huge
            proc = subprocess.run([self.exe, key, value], cwd=self.cwd, capture_output=True, timeout=5)
            self.assertEqual((proc.returncode, proc.stdout), (2, b""), key)
            self.assertTrue(proc.stderr.startswith(b"sfd: invalid option"), proc.stderr)

    def test_status_limit_and_errors(self):
        for i in range(5):
            self.put(f"a/{i}.txt")
        self.assertEqual(self.run_finder("-q", "txt", "tree"), b"")
        self.assertEqual(self.run_finder("-q", "absent", "tree", status=1), b"")
        self.assertEqual(self.run_finder("absent", "tree"), b"")
        self.assertEqual(len(self.run_finder("--max-results=3", "-tf").splitlines()), 3)
        self.assertEqual(len(self.run_finder("-1", "-tf").splitlines()), 1)
        self.assertEqual(self.run_finder("", "missing", status=1, error=True), b"")
        for args in [("-e",), ("-e", "-d1"), ("-t", "bad"), ("-S", "3"),
                     ("-d", "1", "--exact-depth", "2"), ("--unknown",), ("[",)]:
            with self.subTest(args=args):
                self.assertEqual(self.run_finder(*args, status=2, error=True), b"")


if __name__ == "__main__":
    unittest.main()
