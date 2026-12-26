"""Exact output bytes for grep's styled, delimited, and decoded records."""

import os
from pathlib import Path
import socket
import subprocess
import tempfile
import sys

from tools.app_test import AppTests


RESET = b"\x1b[0m"
PATH = RESET + b"\x1b[35m"
LINE = RESET + b"\x1b[32m"
HIT = RESET + b"\x1b[1m\x1b[31m"


def hit(text):
    return HIT + text + RESET


def number(n):
    return LINE + str(n).encode() + RESET


class GrepStyleTests(AppTests):
    name = "grep"

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "a").mkdir()
        (self.root / "a/b").write_bytes(b"before\n catcat!\nafter\n")

    def invoke(self, *args, data=b"", status=0):
        proc = subprocess.run([self.exe, *args], cwd=self.root, input=data,
                              capture_output=True, timeout=10)
        self.assertEqual(proc.returncode, status, (args, proc.stderr, proc.stdout[:100]))
        if status != 2:
            self.assertEqual(proc.stderr, b"")
        return proc.stdout

    def require_multiline_engine(self):
        # Probe the compiled target. A static musl build can lack PCRE2
        # even when the host Python installation can load it.
        probe = subprocess.run([self.exe, "-P", "ok"], cwd=self.root, input=b"ok\n",
                               capture_output=True, timeout=5)
        if (probe.returncode, probe.stdout, probe.stderr) == (2, b"", b"sgrep: PCRE2 unavailable\n"):
            self.skipTest("multiline expressions need PCRE2 on the target")
        self.assertEqual((probe.returncode, probe.stdout, probe.stderr), (0, b"ok\n", b""))

    def test_fields_and_path_have_distinct_escaping_rules(self):
        self.assertEqual(self.invoke("-HnbC1", "--column", "--field-context-separator", " ... ",
                                     "--field-match-separator", "::", "--path-separator", r"\x7c",
                                     "cat", "a/b"),
                         b"a|b ... 1 ... 0 ... before\na|b::2::2::7:: catcat!\na|b ... 3 ... 16 ... after\n")
        for sep, raw in (("", b""), ("·", "·".encode()), (r"\t\x7C", b"\t|"), (r"\\t\0", b"\\t\0"),
                         (r"\xfF\r\n", b"\xff\r\n"), (r"\q\x4\x{41}\xg", rb"\q\x4\x{41}\xg"), ("a\\", b"a\\")):
            with self.subTest(separator=sep):
                self.assertEqual(self.invoke("-Hnb", "--field-match-separator", sep, "cat", data=b"cat"),
                                 raw.join([b"<stdin>", b"1", b"0", b"cat\n"]))
                self.assertEqual(self.invoke("-nB1", "--field-context-separator", sep, "cat", data=b"x\ncat"),
                                 b"1" + raw + b"x\n2:cat\n")
                self.assertEqual(self.invoke("-A1", "--context-separator", sep, "cat", data=b"cat\n1\n2\ncat"),
                                 b"cat\n1\n" + raw + b"\ncat\n")
        self.assertEqual(self.invoke("-Hc", "--field-match-separator", "!", "cat", "a/b"), b"a/b:1\n")
        self.assertEqual(self.invoke("--files", "--path-separator", r"\t", "a"), b"a\tb\n")
        self.assertEqual(self.invoke("-0l", "--path-separator", r"\0", "cat", "a"), b"a\0b\0")
        for sep in ("..", "·", r"\q", r"\x80"):
            with self.subTest(separator=sep):
                self.assertEqual(self.invoke("--path-separator", sep, "--files", "a", status=2), b"")

    def test_heading_and_color_precedence(self):
        heading = PATH + b"a/b" + RESET + b"\n"
        body = number(2) + b": " + hit(b"catcat") + b"!\n"
        self.assertEqual(self.invoke("--pretty", "-H", "cat", "a/b"), heading + body)
        self.assertEqual(self.invoke("--color=never", "-pH", "cat", "a/b"), heading + body)
        self.assertEqual(self.invoke("-pH", "--color=never", "cat", "a/b"), b"a/b\n2: catcat!\n")
        self.assertEqual(self.invoke("--color=auto", "-Hn", "cat", "a/b"), b"a/b:2: catcat!\n")

    def test_headings_separate_the_files_of_a_walk(self):
        (self.root / "a/c").write_bytes(b"none\n")
        (self.root / "a/d").write_bytes(b"cat\n1\n2\n3\n4\ncat\n")
        # The second form reads one file at a time.
        for walk in ((), ("--max-depth=9",)):
            for args, expected in (
                ((), b"a/b\n catcat!\n\na/d\ncat\ncat\n"), (("-n",), b"a/b\n2: catcat!\n\na/d\n1:cat\n6:cat\n"),
                (("-A1",), b"a/b\n catcat!\nafter\n\na/d\ncat\n1\n--\ncat\n"), (("-l",), b"a/b\na/d\n"),
                (("-c",), b"a/b:1\na/d:2\n"), (("--vimgrep",), b"a/b:2:2: catcat!\na/b:2:5: catcat!\n"
                                                             b"a/d:1:1:cat\na/d:6:1:cat\n"),
            ):
                with self.subTest(args=args, walk=walk):
                    self.assertEqual(self.invoke("--sort", "path", "--heading", *walk, *args, "cat", "a"), expected)

    def test_headings_separate_files_that_passthru_prints_without_a_match(self):
        for name in "xyz":
            (self.root / "a" / name).write_bytes(name.encode() + b"\n")
        (self.root / "a/empty").write_bytes(b"")
        (self.root / "a/b").unlink()
        rows = [f"a/{name}\n{name}\n".encode() for name in "xyz"]
        for expr, status in (("none", 1), ("y", 0)):
            for args in (("a",), ("-d5", "a"), ("--line-buffered", "a"), ("a/empty", "a/x", "a/y", "a/z")):
                with self.subTest(expr=expr, args=args):
                    self.assertEqual(self.invoke("--sort=path", "--heading", "--passthru", expr, *args, status=status),
                                     b"\n".join(rows))
            self.assertEqual(self.invoke("--sortr=path", "--heading", "--passthru", expr, "a", status=status),
                             b"\n".join(rows[::-1]))
            out = self.invoke("--sort=path", "--heading", "--passthru", "--stats", expr, "a", status=status)
            self.assertTrue(out.startswith(b"\n".join(rows) + b"\n"), out)

    def test_null_after_path_only_and_colors_per_field(self):
        prefix = PATH + b"a/b" + RESET + b"\0" + number(2)
        fields = [prefix, RESET + b"2" + RESET, RESET + b"7" + RESET, b" " + hit(b"catcat") + b"!\n"]
        self.assertEqual(self.invoke("-H0nb", "--column", "--color=ansi", "--field-match-separator",
                                     "::", "cat", "a/b"), b"::".join(fields))

    def test_colored_occurrences_replacements_and_inverted_context(self):
        path = PATH + b"a/b" + RESET
        prefix = path + b":" + number(2) + b":"
        self.assertEqual(self.invoke("--color=always", "--vimgrep", "cat", "a/b"),
                         prefix + RESET + b"2" + RESET + b": " + hit(b"cat") + b"cat!\n" +
                         prefix + RESET + b"5" + RESET + b": cat" + hit(b"cat") + b"!\n")
        self.assertEqual(self.invoke("--color=always", "-HvnC1", "cat", "a/b"),
                         path + b":" + number(1) + b":before\n" +
                         path + b"-" + number(2) + b"- " + hit(b"catcat") + b"!\n" +
                         path + b":" + number(3) + b":after\n")
        for replacement, expected in (("[$0]", hit(b"[cat][cat]")), ("", b"")):
            self.assertEqual(self.invoke("--color=always", "-r", replacement, "cat", data=b" catcat!"),
                             b" " + expected + b"!\n")
        self.assertEqual(self.invoke("--color=always", "-o", "cat", data=b"catcat"),
                         (hit(b"cat") + b"\n") * 2)
        self.assertEqual(self.invoke("--color=always", "^", data=b"x\n"), b"x\n")
        # Only the current match is highlighted, and an empty one is not.
        self.assertEqual(self.invoke("--color=always", "--vimgrep", "-Ir", "<$1>", "(a)|b", data=b"xaba\n"),
                         b"".join(number(1) + b":" + RESET + b"%d" % column + RESET + b":" + row + b"\n"
                                  for column, row in ((2, b"x" + hit(b"<a>") + b"<><a>"),
                                                      (5, b"x<a>" + hit(b"<>") + b"<a>"),
                                                      (7, b"x<a><>" + hit(b"<a>")))))
        self.assertEqual(self.invoke("--color=always", "--vimgrep", "-Ir", "$1", "(a)|b", data=b"xab\n"),
                         number(1) + b":" + RESET + b"2" + RESET + b":x" + hit(b"a") + b"\n" +
                         number(1) + b":" + RESET + b"3" + RESET + b":xa\n")

    def test_trim_removes_every_kind_of_ascii_space(self):
        data = b" \t\v\f\rfoo \v\n\v \f\n\x1f \xc2\xa0foo\n"
        self.assertEqual(self.invoke("--trim", "foo", data=data), b"foo \v\n\x1f \xc2\xa0foo\n")
        self.assertEqual(self.invoke("--trim", "-n", "--passthru", "1", data=data, status=1),
                         b"1-foo \v\n2-\n3-\x1f \xc2\xa0foo\n")
        self.assertEqual(self.invoke("--trim", "-r", "X", "foo", data=b"\v\ffoo\n"), b"X\n")
        self.assertEqual(self.invoke("--trim", "--null-data", "foo", data=b"\n\v foo\0\n\0"), b"foo\0")
        # Bytes that end a record stay, even where a replacement adds them.
        for flags, expected in (((), b"\nX\nb \nX\n"), (("-U",), b"\nX\nb \nX\n"), (("-o",), b"\nX\n\nX\n"),
                                (("--null-data",), b"X\nb \nX\n\0")):
            with self.subTest(flags=flags):
                self.assertEqual(self.invoke("--trim", *flags, "-r", "\nX", "foo", data=b" \vfoo\nb foo\n"), expected)
        self.assertEqual(self.invoke("--trim", "--crlf", "foo", data=b"\v\r foo\r\n"), b"\r foo\r\n")

    def test_long_line_preview_and_omitted_counts(self):
        data = b"  catcat!\n"
        self.assertEqual(self.invoke("--color=always", "-M5", "--max-columns-preview", "cat", data=data),
                         b"  " + hit(b"cat") + b" [... 1 more match]\n")
        self.assertEqual(self.invoke("-M1", "cat", data=data), b"[Omitted long matching line]\n")
        # A stray byte counts as one character. An empty match does not cut one in half.
        self.assertEqual(self.invoke("-M8", "--max-columns-preview", "a", data=b"abcde\xa9\xc3\xa9\xa9\xa9xyz\n"),
                         b"abcde\xa9\xc3\xa9\xa9 [... omitted end of long line]\n")
        rows = self.invoke("--no-unicode", "--color=always", "--vimgrep", "-IM1", "--max-columns-preview",
                           "", data=b"\xc3\xa9a\n").splitlines()
        self.assertEqual([row.split(b" ")[0] for row in rows],
                         [number(1) + b":" + RESET + b"%d" % n + RESET + b":\xc3\xa9" for n in range(1, 5)])
        for opt in ("--color=always", "--stats"):
            self.assertEqual(self.invoke(opt, "-M1", "cat", data=data).splitlines()[0],
                             b"[Omitted long line with 2 matches]")

    def test_multiline_highlights_close_before_each_line_break(self):
        self.require_multiline_engine()
        data = b"x cat\nmouse cat\nmouse!\n"
        self.assertEqual(self.invoke("-U", "--color=always", r"cat\nmouse", data=data),
                         b"x " + hit(b"cat") + b"\n" + hit(b"mouse") + b" " +
                         hit(b"cat") + b"\n" + hit(b"mouse") + b"!\n")
        self.assertEqual(self.invoke("-Um1", "--color=always", r"cat\nmouse", data=data),
                         b"x " + hit(b"cat") + b"\n" + hit(b"mouse") + b" cat\n")

    def test_multiline_width_applies_to_each_replacement_row(self):
        self.require_multiline_engine()
        data = b"cat\nmouse\n"
        args = ("-U", "-r", "[$0]", r"cat\nmouse")
        omitted = b"[Omitted long line with 1 matches]\n"
        self.assertEqual(self.invoke("-M1", *args, data=data), omitted * 2)
        self.assertEqual(self.invoke("-nbM5", *args, data=data), b"1:0:[cat\n2:5:" + omitted)
        self.assertEqual(self.invoke("-onbM5", *args, data=data),
                         b"1:0:[cat\n2:0:[Omitted long matching line]\n")
        self.assertEqual(self.invoke("--vimgrep", "-IM4", *args, data=data), b"1:1:[cat\n")
        self.assertEqual(self.invoke("--trim", "--vimgrep", "-IU", "-r", "\v[$0]", r"cat\nmouse", data=data),
                         b"1:1:[cat\n")
        colored = number(1) + b":" + RESET + b"%d" + RESET + b":%b\n"
        self.assertEqual(self.invoke("--color=always", "--vimgrep", "-IU", "-r", "X", r"cat\n", data=b"a cat\ncat\n."),
                         colored % (3, b"a " + hit(b"X") + b"X") + colored % (4, b"a X" + hit(b"X")))

    def test_wide_preview_preserves_replacement_offsets_and_colors(self):
        self.require_multiline_engine()
        data = b"x cat\nmouse cat\nmouse!\n"
        self.assertEqual(self.invoke("-U", "-M3", "--color=always", "--max-columns-preview",
                                     "-r", "[$0]", r"cat\nmouse", data=data),
                         b"x " + hit(b"[") + b" [... 0 more matches]\n" +
                         hit(b"mou") + b" [... 1 more match]\n" +
                         hit(b"mou") + b" [... 0 more matches]\n")
        for options in ((), ("-o",), ("-m1",)):
            with self.subTest(options=options):
                args = ("-Unb", "--column", "--color=always", *options, "-r", "$2\n\n$1", r"(cat)\n(mouse)")
                self.assertEqual(self.invoke("-M80", "--max-columns-preview", *args, data=data),
                                 self.invoke(*args, data=data))

    def test_hyperlinks_hold_the_encoded_absolute_path(self):
        opts = ("--hyperlink-format", "default", "--color=always")
        top = os.fsencode(os.path.realpath(self.root))

        def link(target, label):
            return b"\x1b]8;;file://" + target + b"\x1b\\" + PATH + label + RESET + b"\x1b]8;;\x1b\\"
        inner = link(top + b"/a/b", b"a/b")
        self.assertEqual(self.invoke(*opts, "--files", "a"), inner + b"\n")
        self.assertEqual(self.invoke(*opts, "-Hc", "cat", "a/b"), inner + b":1\n")
        self.assertEqual(self.invoke(*opts, "-l", "cat", "."), link(top + b"/a/b", b"./a/b") + b"\n")
        self.assertEqual(self.invoke(*opts, "-l", "cat", top + b"/a"), link(top + b"/a/b", top + b"/a/b") + b"\n")
        # The separator is for display only.
        self.assertEqual(self.invoke(*opts, "--path-separator", "|", "-l", "cat", "a"),
                         link(top + b"/a/b", b"a|b") + b"\n")
        for name, target in ((b"50% #1?.txt", b"50%25%20%231%3F.txt"), (b"\x1b\x07\xc2\x9c", b"%1B%07%C2%9C"),
                             (("漢~-_".encode(), b"%E6%BC%A2~-_") if sys.platform == "darwin" else (b"\xff~-_", b"%FF~-_"))):
            with self.subTest(name=name):
                (self.root / os.fsdecode(name)).write_bytes(b"cat\n")
                self.assertEqual(self.invoke(*opts, "-l", "cat", name), link(top + b"/" + target, name) + b"\n")
        self.assertEqual(self.invoke(*opts, "-l", "cat", data=b"cat"), PATH + b"<stdin>" + RESET + b"\n")
        self.assertEqual(self.invoke(*opts, "--color=never", "-l", "cat", "a/b"), b"a/b\n")
        self.assertEqual(self.invoke(*opts, "--hyperlink-format=none", "-l", "cat", "a/b"),
                         PATH + b"a/b" + RESET + b"\n")
        # An editor's own format needs a line and a column.
        self.assertEqual(self.invoke("--hyperlink-format=vscode", "cat", "a", status=2), b"")

    def test_marked_stream_decodes_once_and_offsets_count_utf8_bytes(self):
        text = "\ufeffcat\n😸\ncat"
        for mark, encoding in ((b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be"),
                               (b"\xef\xbb\xbf", "utf-8")):
            with self.subTest(encoding=encoding):
                data = mark + text.encode(encoding)
                self.assertEqual(self.invoke("-nb", "cat", data=data),
                                 b"1:0:\xef\xbb\xbfcat\n3:12:cat\n")
        for tail in (b"\xef", b"\xef\xbb", b"\xfe", b"\xff"):
            self.assertEqual(self.invoke("-Fa", "cat", data=tail + b"cat\n"), tail + b"cat\n")

    def test_split_encoding_marks(self):
        # Packet boundaries force short reads without relying on timing a pipe.
        if not hasattr(socket, "SOCK_SEQPACKET"):
            self.skipTest("no sequenced packet sockets")
        for mark, encoding in ((b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be"),
                               (b"\xef\xbb\xbf", "utf-8")):
            try:
                reader, writer = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
            except OSError as error:
                self.skipTest(str(error))
            with self.subTest(encoding=encoding), reader:
                with writer:
                    for byte in mark:
                        writer.sendall(bytes([byte]))
                    writer.sendall("cat\n".encode(encoding))
                proc = subprocess.run([self.exe, "cat", "-"], cwd=self.root, stdin=reader,
                                      capture_output=True, timeout=10)
                self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, b"cat\n", b""))

    def test_final_nul_terminates_one_binary_record(self):
        self.assertEqual(self.invoke("-v", "cat", data=b"cat\0cat\0", status=1), b"")
        self.assertEqual(self.invoke("-v", "cat", data=b"cat\0cat\0\n"),
                         b'binary file matches (found "\\0" byte around offset 3)\n')
