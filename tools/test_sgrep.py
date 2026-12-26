"""Exercise Slop's search CLI on independently constructed files and pipes."""

import errno
import gzip
import os
from pathlib import Path
import re
import resource
import select
import socket
import subprocess
import tempfile
import sys
import unittest

from tools.app_test import AppTests


class GrepTests(AppTests):
    name = "grep"

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def invoke(self, *args, data=b"", status=0, limit=None):
        # A limit is a resource and how much of it the search may use.
        cap = None
        if limit and not (sys.platform == "darwin" and limit[0] == resource.RLIMIT_AS):
            def cap():
                resource.setrlimit(limit[0], (limit[1], limit[1]))
        proc = subprocess.run([self.exe, *args], cwd=self.root, input=data,
                              capture_output=True, timeout=60 if limit else 10, preexec_fn=cap)
        self.assertEqual(proc.returncode, status, (args, proc.stderr, proc.stdout[:100]))
        if status != 2:
            self.assertEqual(proc.stderr, b"")
        return proc.stdout

    def require_feature(self, *args, data, unavailable):
        # Probe the actual binary, which may target a different libc or
        # architecture from the Python interpreter running these tests.
        proc = subprocess.run([self.exe, *args], cwd=self.root, input=data,
                              capture_output=True, timeout=10)
        if proc.returncode == 2 and proc.stderr == unavailable + b"\n":
            self.skipTest(unavailable.decode())
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, b"ok\n", b""))

    def require_pcre(self):
        self.require_feature("-P", "ok", data=b"ok\n", unavailable=b"sgrep: PCRE2 unavailable")

    def require_gzip(self):
        self.require_feature("-z", "ok", data=gzip.compress(b"ok\n"),
                             unavailable=b"Slop runtime error: gzip decoder unavailable")

    def test_pipe_and_explicit_standard_input(self):
        data = b"ERR.code!\nerrXcode\npre_err.code\nerr.code-tail"
        self.assertEqual(self.invoke("-Fwin", "err.code", data=data), b"1:ERR.code!\n4:err.code-tail\n")
        self.assertEqual(self.invoke("-H", "--", "-tail", "-", data=data), b"<stdin>:err.code-tail\n")
        self.assertEqual(self.invoke("-v", "err", data=data), b"ERR.code!\n")
        self.assertEqual(self.invoke("-x", "foo", data=b"foo\nfoo bar\nfoo"), b"foo\nfoo\n")

    def test_named_pipes_and_devices_are_searched_like_standard_input(self):
        data = b"foo\nb\nfoo c\n"
        self.assertEqual(self.invoke("-n", "foo", "/dev/stdin", data=data), b"1:foo\n3:foo c\n")
        self.assertEqual(self.invoke("foo", "/dev/null", status=1), b"")
        # A shell passes <(command) as a link to an open pipe.
        for args, status, expected in ((("foo",), 0, b"foo\nfoo c\n"), (("-c", "foo"), 0, b"2\n"),
                                       (("-m1", "foo"), 0, b"foo\n"), (("-l", "foo"), 0, None),
                                       (("--files",), 0, None), (("-q", "foo"), 0, b""), (("nope",), 1, b"")):
            with self.subTest(args=args):
                reader, writer = os.pipe()
                try:
                    with os.fdopen(writer, "wb") as pipe:
                        pipe.write(data)
                    path = f"/dev/fd/{reader}"
                    run = subprocess.run([self.exe, *args, path], cwd=self.root, pass_fds=[reader],
                                         input=b"", capture_output=True, timeout=5)
                finally:
                    os.close(reader)
                listed = path.encode() + b"\n"
                self.assertEqual((run.returncode, run.stdout, run.stderr),
                                 (status, listed if expected is None else expected, b""))
        # A walk never opens a pipe, which could block.
        self.write("d/reg", b"foo\n")
        os.mkfifo(self.root / "d/pipe")
        self.assertEqual(self.invoke("foo", "d"), b"d/reg:foo\n")
        self.assertEqual(self.invoke("--files", "d"), b"d/reg\n")
        with socket.socket(socket.AF_UNIX) as sock:
            sock.bind(str(self.root / "sock"))
            error = b"sgrep: sock: " + os.fsencode(os.strerror(errno.EOPNOTSUPP if sys.platform == "darwin" else errno.ENXIO)) + b"\n"
            for flags, err in (((), error), (("--no-messages",), b"")):
                run = subprocess.run([self.exe, *flags, "foo", "d/reg", "sock"], cwd=self.root,
                                     input=b"", capture_output=True, timeout=5)
                self.assertEqual((run.returncode, run.stdout, run.stderr), (2, b"d/reg:foo\n", err))

    def test_reading_an_open_pipe_stops_once_the_answer_is_known(self):
        text = b"no\nneed 1\nno\nneed 2\nrest"
        notice = b'binary file matches (found "\\0" byte around offset 3)\n'
        for data, args, status, expected in (
            (text, ("-m1", "need"), 0, b"need 1\n"), (text, ("-nm2", "need"), 0, b"2:need 1\n4:need 2\n"),
            (text, ("-bm1", "-v", "need"), 0, b"0:no\n"), (text, ("-m0", "need"), 1, b""),
            (text, ("-q", "need"), 0, b""), (text, ("-l", "need"), 0, None),
            (text, ("--files-without-match", "need"), 1, b""), (text, ("-lC1", "need"), 0, None),
            (b"no\n\0need\nrest", ("need",), 0, notice), (b"no\n\0need\nrest", ("-q", "need"), 0, b""),
            (b"no\n\0need\nrest", ("-m1", "need"), 0, notice),
        ):
            with self.subTest(args=args, data=data):
                reader, writer = os.pipe()
                try:
                    os.write(writer, data)
                    for path, name in (("-", b"<stdin>"), (f"/dev/fd/{reader}", f"/dev/fd/{reader}".encode())):
                        # The reader before this one left nothing in the pipe.
                        if path != "-":
                            os.write(writer, data)
                        run = subprocess.run([self.exe, *args, path], cwd=self.root, stdin=reader,
                                             pass_fds=[reader], capture_output=True, timeout=10)
                        self.assertEqual((run.returncode, run.stdout, run.stderr),
                                         (status, name + b"\n" if expected is None else expected, b""))
                finally:
                    os.close(reader)
                    os.close(writer)

    def test_unreadable_standard_input_does_not_stop_the_search(self):
        self.write("hit", b"needle\n")
        error = b"sgrep: <stdin>: " + os.fsencode(os.strerror(errno.EISDIR)) + b"\n"
        fd = os.open(self.root, os.O_RDONLY)
        try:
            for args, status, expected in ((("needle",), 2, b"hit:needle\n"), (("-c", "needle"), 2, b"hit:1\n"),
                                           (("-C1", "needle"), 2, b"hit:needle\n"), (("-q", "needle"), 0, b""),
                                           (("--files-without-match", "nope"), 2, b"hit\n")):
                with self.subTest(args=args):
                    run = subprocess.run([self.exe, *args, "-", "hit"], cwd=self.root, stdin=fd,
                                         capture_output=True, timeout=5)
                    self.assertEqual((run.returncode, run.stdout, run.stderr), (status, expected, error))
            run = subprocess.run([self.exe, "--no-messages", "--json", "needle", "-", "hit"], cwd=self.root,
                                 stdin=fd, capture_output=True, timeout=5)
        finally:
            os.close(fd)
        self.assertEqual((run.returncode, run.stderr, run.stdout.count(b'"type":"match"')), (2, b"", 1))

    def test_later_exclusive_switch_replaces_the_earlier_one(self):
        for args, data, expected in (
            (("-xw", "ab"), b"ab\nx ab\nab-\nabc\n", b"ab\nx ab\nab-\n"),
            (("-wx", "ab"), b"ab\nx ab\nab-\nabc\n", b"ab\n"),
            (("-a", "--binary", "foo"), b"foo\0bar\n", b'binary file matches (found "\\0" byte around offset 3)\n'),
            (("-a", "-uuu", "foo"), b"foo\0bar\n", b'binary file matches (found "\\0" byte around offset 3)\n'),
            (("--binary", "-a", "foo"), b"foo\0bar\n", b"foo\0bar\n"),
            (("-uuu", "-a", "foo"), b"foo\0bar\n", b"foo\0bar\n"),
            (("--null-data", "--crlf", "-c", "foo"), b"x\r\nfoo\r\nfoo", b"2\r\n"),
            (("--null-data", "--crlf", "-x", "foo"), b"x\r\nfoo\r\nfoo", b"foo\r\nfoo\r\n"),
            (("--crlf", "--null-data", "-c", "foo"), b"x\r\nfoo\r\nfoo", b"1\0"),
        ):
            with self.subTest(args=args):
                self.assertEqual(self.invoke(*args, data=data), expected)

    def test_explicit_context_overrides_both_directions_default(self):
        data = b"a\nb\nc\nd\nx\n1\n2\n3\n4\n"
        for opts in (("-A1", "-C3"), ("-C3", "-A1"), ("-C2", "-A1", "-C3")):
            self.assertEqual(self.invoke(*opts, "x", data=data), b"b\nc\nd\nx\n1\n")
        self.assertEqual(self.invoke("-B0", "-C2", "x", data=data), b"x\n1\n2\n")
        self.assertEqual(self.invoke("-A1", "--passthru", "-C2", "x", data=data), b"c\nd\nx\n1\n2\n")

    def test_oversized_flags_are_usage_errors(self):
        self.write("tree/ok", b"x\n")
        self.assertEqual(self.invoke("-d65534", "--files", "tree"), b"tree/ok\n")
        result = subprocess.run([self.exe, "-d65535", "--files", "tree"], cwd=self.root,
                                capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout), (2, b""))
        self.assertIn(b"65534", result.stderr)
        for key in ("-m", "-d", "-M", "-j", "-A", "-B", "-C", "--max-filesize"):
            result = subprocess.run([self.exe, key, "9" * 100, "x"], cwd=self.root, input=b"",
                                    capture_output=True, timeout=5)
            self.assertEqual((result.returncode, result.stdout), (2, b""), key)
            self.assertTrue(result.stderr.startswith(b"sgrep: invalid"), result.stderr)

    def test_line_buffering_reports_more_than_one_batch_before_eof(self):
        # A reader that waits for the next 64 KiB would deadlock a writer
        # waiting for its second response. Keep the input open between reads.
        command = [self.exe, "--block-buffered", "--line-buffered", "-nbF", "cat"]
        with subprocess.Popen(command, cwd=self.root, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                for chunk, line in [(b"cat\nskip\nc", b"1:0:cat\n"),
                                    (b"at2\n", b"3:9:cat2\n"),
                                    (b"cat3\nca", b"4:14:cat3\n")]:
                    proc.stdin.write(chunk)
                    proc.stdin.flush()
                    self.assertTrue(select.select([proc.stdout], [], [], 5)[0], line)
                    self.assertEqual(os.read(proc.stdout.fileno(), 4096), line)
                self.assertEqual(proc.communicate(b"t4", timeout=5), (b"5:19:cat4\n", b""))
                self.assertEqual(proc.returncode, 0)
            finally:
                if proc.poll() is None:
                    proc.kill()
        self.assertEqual(self.invoke("--line-buffered", "--block-buffered", "cat",
                                     data=b"cat\nignore\ncat2"), b"cat\ncat2\n")

    def test_line_buffering_handles_stream_read_errors(self):
        fd = os.open(self.root, os.O_RDONLY)
        try:
            proc = subprocess.run([self.exe, "--line-buffered", "cat", "-"],
                                  cwd=self.root, stdin=fd, capture_output=True, timeout=5)
        finally:
            os.close(fd)
        self.assertEqual((proc.returncode, proc.stdout), (2, b""))
        self.assertIn(b"sgrep: ", proc.stderr)

    def test_explicit_input_encodings_follow_the_same_rules_for_files_and_pipes(self):
        for encoding, raw, text in [
            ("cp1252", b"caf\xe9 \x80", "café €"),
            ("latin-1", b"caf\xe9", "café"),
            ("latin-1", "\ufeffcafé 🦕".encode(), "café 🦕"),
            ("utf16be", "dog 🦕".encode("utf-16be"), "dog 🦕"),
            ("utf16le", b"a\x00\x00\xd8b\x00\xff", "a�b�"),
            ("UTF-8", b"a\xf0\x9f\x98b", "a�b"),
            ("none", b"\xef\xbb\xbfcat", "\ufeffcat"),
        ]:
            with self.subTest(encoding=encoding):
                self.write("input", raw)
                args = ["-F", "--encoding", encoding, text]
                expected = text.encode() + b"\n"
                self.assertEqual(self.invoke(*args, data=raw), expected)
                self.assertEqual(self.invoke(*args, "input"), expected)
                self.assertEqual(self.invoke(*args, "--mmap", "input"), expected)
        self.assertEqual(self.invoke("-Elatin1", "--no-encoding", "-F", "caf",
                                     data=b"caf\xe9\n"), b"caf\xe9\n")
        self.assertEqual(self.invoke("-E", "bad-mode", "cat", data=b"cat", status=2), b"")

    def test_parallel_walk_decodes_each_file_independently(self):
        self.write("mix/a", "cat 🦕".encode("utf-16"))
        self.write("mix/b", b"\xef\xbb\xbfcat 2")
        self.write("mix/c", b"cat 3\n")
        expected = "mix/a:cat 🦕\nmix/b:cat 2\nmix/c:cat 3\n".encode()
        for jobs in ("1", "4"):
            self.assertEqual(self.invoke("-F", "-j", jobs, "--sort", "path", "cat", "mix"),
                             expected)

    def test_ignore_sources_can_be_disabled_individually(self):
        for name in ("dot", "rg", "vcs", "exclude", "extra", "BASE", "shown"):
            self.write("project/" + name, b"cat\n")
        self.write("project/.ignore", b"dot\n")
        self.write("project/.rgignore", b"rg\n")
        self.write("project/.gitignore", b"vcs\n")
        self.write("project/.git/info/exclude", b"exclude\n")
        self.write("rules", b"extra\nbase")

        def visible(*args):
            output = self.invoke("--one-file-system", "--sort", "path", "--files",
                                 *args, "project")
            return [row.removeprefix("project/") for row in output.decode().splitlines()]

        basic = ["BASE", "extra", "shown"]
        self.assertEqual(visible(), basic)
        self.assertEqual(visible("--no-ignore-dot"), sorted(basic + ["dot", "rg"]))
        self.assertEqual(visible("--no-ignore-exclude"), sorted(basic + ["exclude"]))
        self.assertEqual(visible("--ignore-file", "rules"), ["BASE", "shown"])
        self.assertEqual(visible("--ignore-file", "rules", "--no-ignore-files"), basic)
        self.assertEqual(visible("--ignore-file", "rules", "--ignore-file-case-insensitive"),
                         ["shown"])
        self.assertEqual(self.invoke("--ignore-file", "missing", "--files", "project", status=2),
                         b"")

    def test_git_requirement_honors_last_switch(self):
        self.write("src/.gitignore", b"skip\n")
        self.write("src/skip", b"cat\n")
        self.write("src/show", b"cat\n")
        args = ["--files", "--sort", "path", "--no-require-git"]
        self.assertEqual(self.invoke(*args, "src"), b"src/show\n")
        self.assertEqual(self.invoke(*args, "--require-git", "src"), b"src/show\nsrc/skip\n")

    def test_counted_ranges_use_original_record_boundaries(self):
        # Compare a different text domain against a simple record-at-a-time
        # oracle. Include long ranges, adjacent hits and failed prefixes.
        rows = [b"sku=aa5; sku=bb7;", b"sku=c4;", b"sku=abcd3;", b"sku=bb!;",
                b"tagNNN/ end", b"tagNZ/ tagX/ end", b"sku=zz7",
                b"sku=aa0; tagK/ sku=rr2;", b"sku=" + b"a" * 127 + b"/",
                b"sku=" + b"a" * 128 + b"/", b"sku=" + b"a" * 129 + b"/"]
        for delim in (b"\n", b"\0"):
            src = delim.join(rows)
            flags = [] if delim == b"\n" else ["--null-data"]
            self.write("records", src)
            for term in (b"sku=[a-z]{2}[0-9];", b"tag[A-Z]+/", b"sku=[a-z]{128}/"):
                expected = [row for row in rows if re.search(term, row)]
                with self.subTest(term=term, delim=delim):
                    self.assertEqual(self.invoke(*flags, "-c", term, "records"),
                                     str(len(expected)).encode() + delim)
                    self.assertEqual(self.invoke(*flags, "-m1", "-c", term, "records"), b"1" + delim)
                    self.assertEqual(self.invoke(*flags, term, "records"), delim.join(expected) + delim)

    def test_binary_detection_preserves_explicit_counts_and_tree_exclusions(self):
        self.write("inputs/plain", b"needle\nneedle\n")
        self.write("inputs/binary", b"\0needle\nNEEDLE\nmissing")
        self.assertEqual(self.invoke("-ic", "needle", "inputs/binary"), b"2\n")
        self.assertEqual(self.invoke("-ic", "needle", "inputs"), b"inputs/plain:2\n")
        self.assertEqual(self.invoke("-iac", "--sort", "path", "needle", "inputs"),
                         b"inputs/binary:2\ninputs/plain:2\n")
        # An inverted walk drops a file with a NUL in its first 64 KiB. It
        # prints the lines before a later one, like an ordinary search.
        self.write("early/log", (b"line\n" * 13108)[:65535] + b"\0\n")
        self.write("late/log", b"line\n" * 13107 + b"x\0\n")
        notice = (b"late/log: WARNING: stopped searching binary file after match "
                  b'(found "\\0" byte around offset 65536)\n')
        for flags in ((), ("-F",), ("-i",), ("-U",)):
            with self.subTest(flags=flags):
                self.assertEqual(self.invoke("-v", *flags, "zzz", "early", status=1), b"")
                self.assertEqual(self.invoke("-v", *flags, "zzz", "late"), b"late/log:line\n" * 13107 + notice)
                self.assertEqual(self.invoke("-v", *flags, "line", "late", status=1), b"")
        self.write("late/log", b"HIT\n" + b"line\n" * 13107 + b"\0\n")
        # Both alternatives fold case, so -l takes the literal set path.
        self.assertEqual(self.invoke("-vil", "-e", "hit", "-e", "zzz", "late"), b"late/log\n")
        self.assertEqual(self.invoke("-vq", "hit", "late"), b"")
        self.assertEqual(self.invoke("-vl", "zzz", "early", status=1), b"")

    def test_folded_search_falls_back_on_high_bytes_at_chunk_boundaries(self):
        self.require_pcre()
        for padding in (30, 31, 32, 33, 65534, 65535, 65536, 65537):
            text = b"." * padding + b"\n" + "Kite\nKITE\nextra\nkite".encode()
            self.write("wind", text)
            with self.subTest(padding=padding):
                self.assertEqual(self.invoke("-i", "kite", "wind"), "Kite\nKITE\nkite\n".encode())
                self.assertEqual(self.invoke("-ic", "kite", "wind"), b"3\n")

    def test_large_file_reduction_preserves_record_order_counts_and_long_lines(self):
        # Distinct row numbers expose chunk reordering. Some records cross
        # both the 256 KiB split point and an entire following chunk.
        blocks = [f"event {i} sku={i%100:02d}.".encode() + b"x" * (701 if i != 800 else 600000)
                  for i in range(6001)]
        data = b"\n".join(blocks)
        self.assertGreater(len(data), 4 << 20)
        self.write("log", data)
        chosen = [s for i, s in enumerate(blocks) if i % 100 < 10]
        expr = r"sku=0[0-9]\."
        for j in ("1", "2", "4", "0"):
            with self.subTest(jobs=j):
                self.assertEqual(self.invoke("--mmap", "-j", j, expr, "log"),
                                 b"\n".join(chosen) + b"\n")
                self.assertEqual(self.invoke("--mmap", "-j", j, "-cH", expr, "log"),
                                 b"log:" + str(len(chosen)).encode() + b"\n")
        for flags in (("-cv",), ("--count-matches",), ("-m2",), ("-C1",),
                      ("-nbo",), ("-r", "kept"), ("--color=always",)):
            with self.subTest(flags=flags):
                expect = self.invoke("-j1", *flags, expr, "log")
                self.assertEqual(self.invoke("-j3", *flags, expr, "log"), expect)

    def test_large_mapped_fold_handles_nul_separators_and_unicode(self):
        self.require_pcre()
        rows = [b"." * 733] * 6000
        for i in range(7, 6000, 37):
            rows[i] = ("Kit " + str(i)).encode()
        self.write("events", b"\0".join(rows))
        expected = b"".join(row + b"\0" for row in rows[7::37])
        self.assertEqual(self.invoke("-j4", "-i", "--null-data", "kit", "events"), expected)
        self.assertEqual(self.invoke("-j4", "-ic", "--null-data", "kit", "events"),
                         str(len(rows[7::37])).encode() + b"\0")
        self.assertEqual(self.invoke("-j4", "-i", "kit", "events"),
                         self.invoke("-j1", "-i", "kit", "events"))

    def test_filename_probe_uses_only_complete_records_and_recovers_late_hits(self):
        filler = b"miss\n" * 15000
        self.write("files/early", b"hit\n" + filler)
        self.write("files/late", filler + b"hit")
        # Both prefixes end with 'hit' at byte 65536, but the following
        # byte determines whether the entire line matches.
        split = b"x" * 65532 + b"\nhit"
        self.write("files/near", split + b"_MORE\n")
        self.write("files/alone", split + b"\n")
        self.write("files/binary", b"hit\n" + filler + b"\0tail")
        self.write("files/wide", ("gap\n" * 9000 + "hit\n").encode("utf-16"))
        self.write("files/miss", filler)
        yes = b"files/alone\nfiles/binary\nfiles/early\nfiles/late\nfiles/wide\n"
        for jobs in ("1", "4"):
            flags = ("-j", jobs, "--sort", "path", "-x")
            self.assertEqual(self.invoke(*flags, "-l", "hit", "files"), yes)
            self.assertEqual(self.invoke(*flags, "--files-without-match", "hit", "files"),
                             b"files/miss\nfiles/near\n")
        self.assertEqual(self.invoke("-xl", "--no-mmap", "hit", "files/alone"), b"files/alone\n")
        self.assertEqual(self.invoke("-xl", "hit", "files/near", status=1), b"")
        self.assertEqual(self.invoke("-xl", "--no-mmap", "hit", "files/late"), b"files/late\n")

    def test_probed_files_are_released_one_by_one(self):
        self.write("a", b"needle\n" + b"x" * 70000)
        names = ["a"] * 9000
        for args, status, expected in (("-l", 0, b"a\n"), ("-m1", 0, b"a:needle\n"),
                                       ("--files-without-match", 1, b"")):
            with self.subTest(args=args):
                self.assertEqual(self.invoke(args, "needle", *names, status=status,
                                             limit=(resource.RLIMIT_AS, 300 << 20)), expected * len(names))

    def test_filename_probe_with_many_terms_preserves_case_and_file_order(self):
        self.write("words", b"\n".join([b"bird%d" % i for i in range(20)]) + b"\nsandpiper\n")
        self.write("birds/one", b"Sandpiper\n" + b"pipit\n" * 13000)
        self.write("birds/two", b"pipit\n" * 13000 + b"birD19")
        self.write("birds/no", b"pipit\n" * 13000)
        self.assertEqual(self.invoke("--sort", "path", "-lF", "-f", "words", "birds",
                                     status=1), b"")
        self.assertEqual(self.invoke("--sort", "path", "-ilF", "-f", "words", "birds"),
                         b"birds/one\nbirds/two\n")

    def test_counts_occurrences_and_offsets(self):
        self.write("a", "☁ dog dog\ncat\ndog".encode())
        self.assertEqual(self.invoke("-c", "dog", "a"), b"2\n")
        self.assertEqual(self.invoke("--count-matches", "dog", "a"), b"3\n")
        self.assertEqual(self.invoke("--column", "-bo", "dog", "a"), b"1:5:4:dog\n1:9:8:dog\n3:1:16:dog\n")
        self.assertEqual(self.invoke("--include-zero", "-c", "deer", "a", status=1), b"0\n")
        self.assertEqual(self.invoke("-q", "cat", "a"), b"")
        self.assertEqual(self.invoke("-q", "dog", "a", "-m0", status=1), b"")

    def test_expression_sources_and_zero_width_progress(self):
        data = b"abc\ndef\nghi"
        self.write("patterns", b"abc\r\nghi")
        self.write("empty", b"")
        self.assertEqual(self.invoke("-f", "patterns", data=data), b"abc\nghi\n")
        self.assertEqual(self.invoke("-f", "empty", data=data, status=1), b"")
        self.assertEqual(self.invoke("-e", "^a", "-e", "i$", data=data), b"abc\nghi\n")
        self.assertEqual(self.invoke("-on", "^", data=data), b"1:\n2:\n3:\n")
        self.assertEqual(self.invoke("-on", "^$", data=b"x\n\ny\n"), b"2:\n")
        # Short options accept one equals sign before an attached value.
        self.assertEqual(self.invoke("-A=1", "-ne=def", data=data), b"2:def\n3-ghi\n")
        self.assertEqual(self.invoke("-r==X", "-m=1", "b", data=data), b"a=Xc\n")
        self.assertEqual(self.invoke("-e==b", data=b"a=b\nb\n"), b"a=b\n")

    def test_empty_match_at_the_unterminated_end_shows_its_line(self):
        data = b"ab\n  foo"
        for args, expected in ((("-n",), b"1:\n2:  foo\n"), (("-nb", "--column"), b"1:3:2:\n2:3:  foo\n"),
                               (("-r", "X"), b"X\n  foo\n"), (("-n", "--trim", "-m2"), b"1:\n2:foo\n"),
                               (("-nM3",), b"1:\n2:[Omitted long matching line]\n"), (("-c",), b"2\n")):
            with self.subTest(args=args):
                self.assertEqual(self.invoke("-o", *args, "$", data=data), expected)
        self.assertEqual(self.invoke("--vimgrep", "x*$", data=data), b"<stdin>:1:3:ab\n<stdin>:2:  foo\n")
        self.assertEqual(self.invoke("--vimgrep", "foo|$", data=b"foo"), b"<stdin>:1:1:foo\n")
        for flags, expected in ((("--count-matches",), b"1\n"), (("-o",), b"foo\n"), (("-oq",), b""),
                                (("-U", "-on"), b"1:foo\n"), (("-o", "--crlf"), b"foo\r\n")):
            with self.subTest(flags=flags):
                self.assertEqual(self.invoke(*flags, "$", data=b"foo"), expected)
        self.assertEqual(self.invoke("-o", "$", data=b"", status=1), b"")

    def test_context_overlap_and_limits(self):
        data = b"before\nhit\nnear\nhit\nafter\n...\n...\n\nhit"
        expected = b"1-before\n2:hit\n3-near\n4:hit\n5-after\n--\n8-\n9:hit\n"
        self.assertEqual(self.invoke("-nC1", "hit", data=data), expected)
        self.assertEqual(self.invoke("-m", "1", "-nA2", "hit", data=data), b"2:hit\n3-near\n4:hit\n")

    def test_bounded_read_needs_complete_matching_and_context_lines(self):
        long_line = b"p" * 70_000
        self.write("log", b"before\nhit\n" + long_line + b"\nhit\n")
        self.assertEqual(self.invoke("-nB1", "-m1", "hit", "log"), b"1-before\n2:hit\n")
        self.assertEqual(self.invoke("-nA1", "-m1", "hit", "log"), b"2:hit\n3-" + long_line + b"\n")
        self.write("tail", long_line + b"\nhit")
        self.assertEqual(self.invoke("-nm1", "hit$", "tail"), b"2:hit\n")

    def test_stream_boundaries_keep_fragments_unicode_and_byte_positions(self):
        first = b"skip\n" + b"x" * (65535 - len(b"skip\n"))
        body = first + "αβ".encode() + b" ok\n"
        data = body + b"x" * 140_000 + b"\nok"
        expected = (b"2:5:[Omitted long matching line]\n"
                    + f"4:{len(data) - 2}:ok\n".encode())
        self.assertEqual(self.invoke("-nbM9", "ok", data=data), expected)
        self.assertEqual(self.invoke("-bn", "ok", data=b"z" * 65535 + b"\nok\n"), b"2:65536:ok\n")
        self.assertEqual(self.invoke("-n", "yes", data=b"yes\n" + b"no\n" * 23_000 + b"\0no\n"),
                         b'1:yes\nbinary file matches (found "\\0" byte around offset 69004)\n')

    def test_binary_line_endings_and_null_records(self):
        self.write("dir/bin", b"foo\0bar\0foo")
        self.assertEqual(self.invoke("foo", "dir", status=1), b"")
        self.assertEqual(self.invoke("-x", "bar", "dir/bin"),
                         b'binary file matches (found "\\0" byte around offset 3)\n')
        self.assertEqual(self.invoke("-a", "foo", "dir/bin"), b"foo\0bar\0foo\n")
        self.assertEqual(self.invoke("--null-data", "-n", "foo", "dir/bin"), b"1:foo\x003:foo\0")
        self.assertEqual(self.invoke("--crlf", "-x", "foo", data=b"foo\r\nfoo\nfoo"), b"foo\r\nfoo\nfoo\r\n")
        self.assertEqual(self.invoke("-b", "foo", data=b"\xef\xbb\xbffoo\n"), b"0:foo\n")

    def test_directory_rules_and_explicit_files(self):
        (self.root / "src/.git").mkdir(parents=True)
        self.write("src/.gitignore", b"build/\n")
        self.write("src/.rgignore", b"excluded.rs\n")
        for name in ("a.rs", "b.txt", "build/a.rs", "sub/x.rs", ".hidden.rs", "excluded.rs"):
            self.write("src/" + name, b"match\n")
        args = ("--files", "--sort", "path")
        self.assertEqual(self.invoke(*args, "src"), b"src/a.rs\nsrc/b.txt\nsrc/sub/x.rs\n")
        self.assertEqual(self.invoke(*args, "-g", "*.rs", "-g", "!sub", "src"),
                         b"src/.hidden.rs\nsrc/a.rs\nsrc/excluded.rs\n")
        self.assertEqual(self.invoke(*args, "-d1", "src"), b"src/a.rs\nsrc/b.txt\n")
        self.assertEqual(self.invoke(*args, "-0", "-g", "src/*/x.rs", "src"), b"src/sub/x.rs\0")
        self.assertEqual(self.invoke("-g", "*.txt", "match", "src/excluded.rs"), b"match\n")
        self.assertEqual(self.invoke("--sort", "path", "-n", "match", "src"),
                         b"src/a.rs:1:match\nsrc/b.txt:1:match\nsrc/sub/x.rs:1:match\n")

    def test_inherited_ignore_and_double_star(self):
        self.write("src/.rgignore", b"*.bak\n")
        self.write("src/code/task.bak", b"work")
        self.write("src/code/work.rs", b"work")
        self.write("src/code/lib/table.rs", b"work")
        args = ("--files", "--sort", "path")
        expected = b"src/code/lib/table.rs\nsrc/code/work.rs\n"
        self.assertEqual(self.invoke(*args, "src/code"), expected)
        self.assertEqual(self.invoke(*args, "--no-ignore-parent", "src/code"),
                         b"src/code/lib/table.rs\nsrc/code/task.bak\nsrc/code/work.rs\n")
        self.assertEqual(self.invoke(*args, "-g", "src/code/**/*.rs", "src"), expected)
        self.assertEqual(self.invoke(*args, "-g", "src/code/*.rs", "src"), b"src/code/work.rs\n")

    def test_alternatives_share_a_line(self):
        data = b"left right\nother\nright\nleft\nleft left\n"
        self.assertEqual(self.invoke("-c", "left|right", data=data), b"4\n")
        self.assertEqual(self.invoke("--count-matches", "-e", "left", "-e", "right", data=data), b"6\n")
        self.assertEqual(self.invoke("-o", "left|right", data=data),
                         b"left\nright\nright\nleft\nleft\nleft\n")
        self.assertEqual(self.invoke("-v", "left|right", data=data), b"other\n")

    def test_required_literals_and_case_folded_groups_preserve_matches(self):
        data = b"first\ncat-3 CAT-91 bat-x Bat-4\nnone\ncar:2\nother\n"
        self.assertEqual(self.invoke("-ion", "(cat|bat)-[0-9]+", data=data),
                         b"2:cat-3\n2:CAT-91\n2:Bat-4\n")
        self.assertEqual(self.invoke("-in", "(car|truck):[0-9]+|other", data=data),
                         b"4:car:2\n5:other\n")
        self.assertEqual(self.invoke("-n", "(ab|cd)[0-9]* suffix", data=b"\n\ncd suffix\nab3 suffix\n"),
                         b"3:cd suffix\n4:ab3 suffix\n")
        self.assertEqual(self.invoke("-on", "abc{0,2}", data=b"ab\nabc\nabcc"), b"1:ab\n2:abc\n3:abcc\n")
        self.assertEqual(self.invoke("-n", "foo[0-9]*|bar", data=b"bar\nfoo"), b"1:bar\n2:foo\n")
        self.assertEqual(self.invoke("-o", "a|abc", data=b"abc ab"), b"a\na\n")

    def test_parallel_groups_and_multiple_roots(self):
        expected = set()
        for i in range(80):
            path = f"root/{i:03}"
            data = f"row {i}\nrow {i} end\n".encode()
            self.write(path, data)
            expected.add((f"{path}:row {i}".encode(), f"{path}:row {i} end".encode()))
        rows = self.invoke("-j4", "row", "root").splitlines()
        self.assertEqual(len(rows), len(expected) * 2)
        self.assertEqual(set(zip(rows[::2], rows[1::2])), expected)
        self.assertEqual(self.invoke("-l0", "row", "root/010", "root/000"), b"root/010\0root/000\0")
        self.assertEqual(self.invoke("row", "root/000"), b"row 0\nrow 0 end\n")
        self.assertEqual(self.invoke("-c", "row", "root/000", "root/001"), b"root/000:2\nroot/001:2\n")

    def test_compressed_and_unpacked_inputs(self):
        self.require_gzip()
        self.write("data/a.gz", gzip.compress(b"needle one\n") + gzip.compress(b"needle two\n"))
        self.write("data/b", b"needle three\n")
        self.assertEqual(self.invoke("-z", "--sort", "path", "needle", "data"),
                         b"data/a.gz:needle one\ndata/a.gz:needle two\ndata/b:needle three\n")
        self.assertEqual(self.invoke("-zno", "-r", "$1", "needle (.+)", "data/a.gz"),
                         b"1:one\n2:two\n")

    def test_uncompressed_passthrough_in_zip_mode(self):
        self.assertEqual(self.invoke("-z", "needle", data=b"needle\nother\n"), b"needle\n")

    def test_filtered_parallel_archives_preserve_lines_and_sort_order(self):
        self.require_gzip()
        # A rejected file must not be opened by a decoder. Each selected
        # file has two independent members with context spanning the join.
        self.write("archive/rejected.gz", b"\x1f\x8btruncated")
        expected = []
        for i in range(72):
            path = f"archive/{i % 6}/job-{i:02}.gz"
            self.write(path, gzip.compress(f"start {i}\n".encode())
                       + gzip.compress(f"finish {i}\n".encode()))
            expected.append(f"{path}-1-start {i}\n{path}:2:finish {i}\n")
        flags = ("-z", "--sort", "path", "-g", "job-*.gz", "-nB1",
                 "--context-separator", "==", "finish", "archive")
        result = "==\n".join(sorted(expected)).encode()
        self.assertEqual(self.invoke("-j4", *flags), result)
        self.assertEqual(self.invoke("-j1", *flags), result)
        self.assertEqual(self.invoke("-z", "finish", "archive/rejected.gz", status=2), b"")

    def test_capture_replacements_and_multiple_matches(self):
        data = b"row=21 region=west\nrow=7\nrow=42 region=east\nfoo\n"
        expr = r"row=([0-9]+)( region=([a-z]+))?"
        expected = (b"1:west:21 row=21 region=west $ 21z \n2::7 row=7 $ 7z \n"
                    b"3:east:42 row=42 region=east $ 42z \n")
        self.assertEqual(self.invoke("-no", "-r", "$3:$1 $0 $$ ${1}z $9", expr, data=data), expected)
        self.assertEqual(self.invoke("--column", "-bo", "-r", "X", "cat", data=b"cat dog cat\n"),
                         b"1:1:0:X\n1:7:6:X\n")
        self.assertEqual(self.invoke("-x", "--replace=$1", "(foo)", data=data), b"foo\n")
        self.assertEqual(self.invoke("-r", "", "(col)?or", data=b"color or orange\n"), b"  ange\n")
        self.assertEqual(self.invoke("-r", "!", "^", data=b"a\nb\n"), b"!a\n!b\n")

    def test_named_captures_in_replacements(self):
        self.require_pcre()
        data = b"key=val\nab=c\n"
        pair = r"(?P<k>\w+)=(?<v>\w+)"
        for template, expected in (("$v/$k", b"val/key\nc/ab\n"), ("${v}_$v_$1", b"val_key\nc_ab\n"),
                                   ("$$v$kx$none", b"$v\n$v\n"), ("${v", b"${v\n${v\n")):
            for flags in ((), ("-w",), ("-x",), ("-U",), ("-P",)):
                with self.subTest(template=template, flags=flags):
                    self.assertEqual(self.invoke(*flags, "-r", template, pair, data=data), expected)
        # Groups count across every pattern, not only the one that matched.
        self.assertEqual(self.invoke("-o", "-r", "$v<$k>", "-e", r"(z)|[(](q)|\((q)|(?<k>ke)(?:y)", "-e", "=(?<v>.)",
                                     data=data), b"<ke>\nv<>\nc<>\n")
        self.assertEqual(self.invoke("-r", "$v", "((((((((((?<v>k))))))))))ey", data=data), b"k=val\n")
        self.assertEqual(self.invoke("-Fr", "$k", "(?<k>x)", data=b"(?<k>x)\n"), b"\n")
        for expr in (r"\Q(\E?(k)(?'v'e)", "(?#(a)(k)(?<v>e)", "(?(?=k)(k)|(a))(?<v>e)", "(?<=(k))(?<v>e)"):
            with self.subTest(expr=expr):
                self.assertEqual(self.invoke("-Por", "$v", expr, data=data), b"e\n")
        # The scan does not number these like PCRE2. A plain number still works.
        for expr in ("(?|(k)|(a))(?<v>.)", "(?n)(k)(?<v>.)", "(?x)(k)(?<v>.) # (a)"):
            with self.subTest(expr=expr):
                self.assertEqual(self.invoke("-Pr", "$v", expr, data=data, status=2), b"")
        self.assertEqual(self.invoke("-or", "$v", "(?x)(k) # (a)\n(?<v>.) # (b)", data=data), b"e\n")
        self.assertEqual(self.invoke("-Por", "$1", "(?|(k)|(a))(?<v>.)", data=data), b"k\na\na\n")

    def test_passthru_matches_and_context_are_distinct(self):
        data = b"preface\n[tag.1] TAG.1\nsubtag.1\n"
        self.assertEqual(self.invoke("-nFiw", "--passthru", "-r", "ok", "tag.1", data=data),
                         b"1-preface\n2:[ok] ok\n3-subtag.1\n")
        self.assertEqual(self.invoke("--passthru", "absent", data=data, status=1), data)
        self.assertEqual(self.invoke("--passthru", "-m1", "-r", "X", "tag", data=data),
                         b"preface\n[X.1] TAG.1\nsubtag.1\n")
        self.assertEqual(self.invoke("-n", "--passthru", "-v", "tag", data=data),
                         b"1:preface\n2-[tag.1] TAG.1\n3-subtag.1\n")

    def test_context_separator_and_column_limits(self):
        data = b"zero\ncat\ntext\ntext\ntext\ncat\nend\n"
        before, after = b"1-zero\n2:cat\n3-text\n", b"5-text\n6:cat\n7-end\n"
        self.assertEqual(self.invoke("-nC1", "--context-separator", "::", "cat", data=data),
                         before + b"::\n" + after)
        self.assertEqual(self.invoke("-nC1", "--no-context-separator", "cat", data=data), before + after)
        # The width test includes a real terminator. A preview does not split UTF-8.
        data = "ok\nabc\nabcd\nαβγδε\nabcd".encode()
        self.assertEqual(self.invoke("-nv", "-M4", "--max-columns-preview", "ok", data=data),
                         ("2:abc\n3:abcd [... omitted end of long line]\n"
                          "4:αβγδ [... omitted end of long line]\n5:abcd\n").encode())
        self.assertEqual(self.invoke("-M4", "-A1", "abcd", data=data),
                         b"[Omitted long matching line]\n[Omitted long context line]\nabcd\n")

    def test_custom_types_globs_and_walked_file_sizes(self):
        self.write("src/a.rs", b"a" * 1024)
        self.write("src/b.rs", b"b" * 1025)
        self.write("src/c.tpl", b"nothing")
        self.write("src/Buildfile", b"nothing")
        self.write("src/empty", b"")
        args = ("--files", "--sort", "path")
        self.assertEqual(self.invoke(*args, "-t", "tpl", "--type-add", "tpl:Buildfile",
                                     "--type-add=tpl:*.tpl", "-t", "rust", "--max-filesize", "1K", "src"),
                         b"src/Buildfile\nsrc/a.rs\nsrc/c.tpl\n")
        self.assertEqual(self.invoke(*args, "--type-clear", "rust", "--type-add", "rust:*.tpl",
                                     "-trust", "src"), b"src/c.tpl\n")
        self.assertEqual(self.invoke(*args, "--max-filesize=0", "src"), b"src/empty\n")
        self.assertEqual(self.invoke(*args, "--max-filesize", "1", "src/b.rs"), b"src/b.rs\n")
        self.assertEqual(self.invoke(*args, "-t", "rust", "-T", "rust", "src", status=1), b"")
        self.assertEqual(self.invoke("-T", "rust", "-t", "rust", "nothing", "src", status=1), b"")
        self.assertEqual(self.invoke("--files-without-match", "-0", "--max-filesize", "1k",
                                     "--iglob", "*.RS", "absent", "src"), b"src/a.rs\0")
        self.assertEqual(self.invoke("--max-filesize", "1", "a", "src/a.rs"), b"a" * 1024 + b"\n")

    def test_brace_globs_keep_order_and_case_in_workers_and_tree_walks(self):
        for name in ("a.rs", "b.toml", "c.RS", "other.c", "!keep", "z.{a,b}", "lib/a.rs"):
            self.write("src/" + name, b"needle\n")
        for jobs in ("-j1", "-j4"):
            for mode in (("--files",), ("-l", "needle")):
                args = (jobs, "--sort", "path", *mode)
                self.assertEqual(self.invoke(*args, "-g", "*.{rs,toml}", "src"),
                                 b"src/a.rs\nsrc/b.toml\nsrc/lib/a.rs\n")
                self.assertEqual(self.invoke(*args, "--iglob", "{a,b,c}.{rs,{toml,h}}",
                                             "-g", "!{lib,c.RS}", "src"), b"src/a.rs\nsrc/b.toml\n")
                self.assertEqual(self.invoke(*args, "-g", "*.rs", "-g", "!*.rs", "-g", "*.{rs,cpp}",
                                             "src"), b"src/a.rs\nsrc/lib/a.rs\n")
                self.assertEqual(self.invoke(*args, "-g", r"{!keep,z.\{a\,b\}}", "src"),
                                 b"src/!keep\nsrc/z.{a,b}\n")
                self.assertEqual(self.invoke(*args, "-g", "{src,more}/{a,b}.{[r]s,toml}", "src"),
                                 b"src/a.rs\nsrc/b.toml\n")
        for bad in ("{a,b}" * 32, "unclosed{a,b"):
            self.invoke("--files", "-g", bad, "src", status=2)

    def test_folded_glob_ranges_keep_the_characters_between_the_cases(self):
        for name in ("a_b", "ab", "aZb", "a[b", "a~b", "a7b"):
            self.write(name, b"x\n")
        for glob, expected in (("a[A-z]b", b"aZb\na[b\na_b\n"), ("a[!A-z]b", b"a7b\na~b\n"),
                               ("a[_-~]b", b"aZb\na_b\na~b\n"), ("{a[0-_]b,x}", b"a7b\naZb\na[b\na_b\n")):
            with self.subTest(glob=glob):
                self.assertEqual(self.invoke("--files", "--sort", "path", "--iglob", glob), expected)
        self.assertEqual(self.invoke("--files", "--sort", "path", "-g", "a[_-~]b"), b"a_b\na~b\n")

    def test_sorted_worker_output_with_combined_suffix_filters(self):
        self.write("src/b.RS", b"warn\n")
        self.write("src/c.rs", b"warn 3\nfail\n")
        self.write("src/a.rs", b"warn 1\nfail\n")
        self.write("src/d.tpl", b"fail\n")
        flags = ("--sort", "path", "-j4", "--iglob", "*.RS", "-g", "*.tpl")
        expected = b"src/a.rs:1:warn 1\nsrc/b.RS:1:warn\nsrc/c.rs:1:warn 3\nsrc/d.tpl:1:fail\n"
        self.assertEqual(self.invoke(*flags, "-m1", "-n", "warn|fail", "src"), expected)
        self.assertEqual(self.invoke(*flags, "-t", "rust", "-m1", "-n", "warn|fail", "src"), expected)
        self.assertEqual(self.invoke("--sort", "path", "-t", "rust", "-g", "!c.rs", "-l", "warn", "src"),
                         b"src/a.rs\n")
        self.assertEqual(self.invoke(*flags, "--max-filesize", "5", "--files-without-match", "error", "src"),
                         b"src/b.RS\nsrc/d.tpl\n")

    def test_basename_rules_apply_before_reading_and_keep_explicit_roots(self):
        for name in ("a/check", "b/pre-a.end", "b/pre-.end", "C/pre-b.END",
                     "a/notcheck", "C/pre-b.end.bak", "a/c/check"):
            self.write("work/" + name, b"before\nhot!\nafter\n")
        flags = ("--sort", "path", "-j4")
        self.assertEqual(self.invoke(*flags, "-cwg", "check", "hot", "work"),
                         b"work/a/c/check:1\nwork/a/check:1\n")
        self.assertEqual(self.invoke(*flags, "--files", "--iglob", "PRE-*.END", "work"),
                         b"work/C/pre-b.END\nwork/b/pre-.end\nwork/b/pre-a.end\n")
        self.assertEqual(self.invoke(*flags, "-g", "pre-*.end", "-B1", "-A1", "hot", "work"),
                         b"work/b/pre-.end-before\nwork/b/pre-.end:hot!\nwork/b/pre-.end-after\n"
                         b"--\nwork/b/pre-a.end-before\nwork/b/pre-a.end:hot!\nwork/b/pre-a.end-after\n")
        self.assertEqual(self.invoke(*flags, "-g", "different", "hot", "work/a/check"), b"hot!\n")
        self.write("overlap/abc", b"x\n")
        self.write("overlap/abbc", b"y\n")
        self.assertEqual(self.invoke(*flags, "--files", "-g", "ab*bc", "overlap"), b"overlap/abbc\n")

    def test_short_lists_in_globs_agree_in_workers_and_tree_walks(self):
        for name in ("a.c", "a.h", "a.C", "a.cc", "a.[ch]", "a-c", "b.c", "Makefile", "makefile", "x/a.h"):
            self.write("src/" + name, b"needle\n")
        for globs, expected in ((("-g", "*.[ch]"), "a.c a.h b.c x/a.h"), (("--iglob", "[ab].[c]"), "a.C a.c b.c"),
                                (("-g", "[Mm]akefile"), "Makefile makefile"), (("-g", "a[.-]c"), "a-c a.c"),
                                (("-g", "*.[ch]", "-g", "![a]*"), "b.c"), (("-g", "a.[[]ch]"), "a.[ch]"),
                                (("-g", "*.[!ch]"), "a.C"), (("-g", "*.[a-d]"), "a.c b.c")):
            for walk in ((), ("--max-depth", "9")):
                with self.subTest(globs=globs, walk=walk):
                    self.assertEqual(self.invoke("--sort", "path", "-l", *walk, *globs, "needle", "src").decode(),
                                     "".join(f"src/{name}\n" for name in expected.split()))

    def test_files_that_no_rule_selects_are_not_read(self):
        self.write("a.c", b"int needle;\n")
        big = self.write("data/0.txt", b"x" * (8 << 20))
        for i in range(1, 100):
            os.link(big, big.with_name(f"{i}.txt"))
        # Every worker reserves address space, so use one.
        for args, expected in ((("-tc",), b"./a.c:int needle;\n"), (("-g", "*.[ch]"), b"./a.c:int needle;\n"),
                               (("-c", "-tc"), b"./a.c:1\n"), (("-q", "-tc"), b""),
                               (("--max-depth=3", "-tc"), b"./a.c:int needle;\n"),
                               (("--heading",), b"./a.c\nint needle;\n"), (("-c", "--max-depth=3"), b"./a.c:1\n")):
            with self.subTest(args=args):
                self.assertEqual(self.invoke("-j1", *args, "needle", ".", limit=(resource.RLIMIT_AS, 300 << 20)),
                                 expected)

    def test_multiple_glob_parts_and_excluded_directories(self):
        for name in ("report-blue-a.log", "report-red-a.log", "ReportBlue.LOG",
                     "archive/report-blue-a.log", "live/report-blue-warn.log"):
            self.write("src/" + name, b"error\n")
        flags = ("--sort", "path", "--iglob", "report*BLUE*.log", "-g", "!arch*")
        expected = b"src/ReportBlue.LOG\nsrc/live/report-blue-warn.log\nsrc/report-blue-a.log\n"
        self.assertEqual(self.invoke(*flags, "--files", "src"), expected)
        self.assertEqual(self.invoke(*flags, "-l", "error", "src"), expected)
        self.assertEqual(self.invoke(*flags, "-g", "!*warn*", "-l", "error", "src"),
                         b"src/ReportBlue.LOG\nsrc/report-blue-a.log\n")
        self.assertEqual(self.invoke(*flags, "--files", "src/archive/report-blue-a.log"),
                         b"src/archive/report-blue-a.log\n")

    def test_directory_globs_match_at_any_depth_and_the_last_rule_wins(self):
        for name in ("Makefile", "build/a.o", "lib/lib", "src/build/b.o", "src/lib/c.c"):
            self.write(name, b"x\n")
        for globs, expected in (
            (["!build/"], ["Makefile", "lib/lib", "src/lib/c.c"]),
            (["!BUILD/"], ["Makefile", "build/a.o", "lib/lib", "src/build/b.o", "src/lib/c.c"]),
            (["!*/"], ["Makefile"]),
            (["*/"], []),
            (["!lib/"], ["Makefile", "build/a.o", "src/build/b.o"]),
            (["lib"], ["lib/lib"]),
            (["!Makefile/"], ["Makefile", "build/a.o", "lib/lib", "src/build/b.o", "src/lib/c.c"]),
            (["!/build/"], ["Makefile", "lib/lib", "src/build/b.o", "src/lib/c.c"]),
            (["!src/build/"], ["Makefile", "build/a.o", "lib/lib", "src/lib/c.c"]),
            (["!{build,lib}/", "lib/"], []),
            (["!src", "*"], ["Makefile", "build/a.o", "lib/lib", "src/build/b.o", "src/lib/c.c"]),
            (["*", "!src"], ["Makefile", "build/a.o", "lib/lib"]),
            (["!src", "*.c"], []),
            (["!src/", "*", "!b*/"], ["Makefile", "lib/lib", "src/lib/c.c"]),
        ):
            args = [arg for glob in globs for arg in ("-g", glob)]
            for mode in (("--files",), ("-l", "x"), ("--sort", "path", "-l", "x")):
                with self.subTest(globs=globs, mode=mode):
                    found = self.invoke(*mode, *args, ".", status=0 if expected else 1)
                    self.assertEqual(sorted(found.decode().splitlines()), ["./" + name for name in expected])

    def test_globs_with_a_slash_start_at_the_working_directory(self):
        for name in ("src/a.ts", "src/gen/g.ts", "web/src/s.ts", "web/w.ts"):
            self.write(name, b"TODO\n")
        root = str(self.root.resolve())
        src, web = ["src/a.ts", "src/gen/g.ts"], ["web/src/s.ts", "web/w.ts"]
        for cwd, operand, glob, expected in (
            (".", "", "src/**", src), (".", "", "/src/*.ts", src[:1]), (".", "/", "src/*.ts", src[:1]),
            (".", "/src", "!src/gen/**", src[:1]), (".", "", "!/src/", web), (".", "", "**/src/*.ts", ["src/a.ts", web[0]]),
            (".", "", root + "/src/*.ts", []), ("web", "", "/w.ts", web[1:]), ("web", "", "src/*.ts", web[:1]),
            ("web", "/src", "src/*.ts", []), ("web", "/web/../src", "../src/*.ts", ["web/../src/a.ts"]),
            ("/", "", root + "/src/*.ts", src[:1]), ("/", "", root[1:] + "/src/**", src),
        ):
            for mode in (("--files",), ("-l", "TODO")):
                with self.subTest(cwd=cwd, operand=operand, glob=glob, mode=mode):
                    run = subprocess.run([self.exe, "--sort", "path", *mode, root + operand, "-g", glob], cwd=self.root / cwd,
                                         stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
                    self.assertEqual((run.returncode, run.stdout.decode(), run.stderr),
                                     (0 if expected else 1, "".join(f"{root}/{name}\n" for name in expected), b""))

    def test_the_end_of_a_name_can_rule_a_glob_out(self):
        names = ("a.O", "a.o", "a]b", "ab", "b*", "sub/out/x.o", "sub/xout", "xé", "é")
        for name in names:
            self.write("d/" + name, b"x\n")
        for glob, expected in (
            ("*.o", ["a.o", "sub/out/x.o"]), ("d/**/x.o", ["sub/out/x.o"]), ("d/**/out/*", ["sub/out/x.o"]),
            ("d/sub/?out", ["sub/xout"]), ("[a-z]\\*", ["b*"]), ("?]b", ["a]b"]), ("*\\]b", ["a]b"]), ("a?b", ["a]b"]),
            ("d/*[é]", ["xé", "é"]), ("?é", ["xé"]), ("d/sub/**", ["sub/out/x.o", "sub/xout"]), ("d/{ab,**/xou?}", ["ab", "sub/xout"]),
        ):
            with self.subTest(glob=glob):
                rest = [name for name in names if name not in expected]
                self.assertEqual(self.invoke("--files", "--sort", "path", "-g", glob, "d").decode().splitlines(),
                                 ["d/" + name for name in expected])
                self.assertEqual(self.invoke("--files", "--sort", "path", "-g", "!" + glob, "d").decode().splitlines(),
                                 ["d/" + name for name in rest])
        self.assertEqual(self.invoke("--files", "--sort", "path", "--iglob", "D/?.O", "d"), b"d/a.O\nd/a.o\n")

    def test_many_globs_do_not_match_every_name_in_full(self):
        for i in range(10000):
            self.write(f"d/a_file_{i}.txt", b"")
        globs = [arg for i in range(3000) for arg in ("-g", f"!*_[0-9]{i}.tmp", "-g", f"!*[a-z]_*_?{i}.o")]
        found = self.invoke("--files", "-g", "!*[1-9].txt", *globs, "d", limit=(resource.RLIMIT_CPU, 2))
        self.assertEqual(sorted(found.split()), sorted(b"d/a_file_%d.txt" % i for i in range(0, 10000, 10)))

    def test_quiet_search_finds_a_match_in_any_file_and_reports_every_failure(self):
        for i in range(300):
            self.write(f"d/{i % 7}/{i}.c", b"nothing %d;\n" % i)
        for i in range(0, 300, 11):
            with self.subTest(i=i):
                self.assertEqual(self.invoke("-q", f"nothing {i};", "d"), b"")
        for args, status in ((("nope", "d"), 1), (("nothing", "d"), 0), (("-v", "nothing", "d"), 1), (("-tc", "g 7;", "d"), 0),
                             (("-Tc", "g 7;", "d"), 1), (("--files-without-match", "nothing", "d"), 1),
                             (("--files-without-match", "g 7;", "d"), 0), (("-g", "[!7]*", "g 7;", "d"), 1),
                             (("--max-filesize", "5", "g 7;", "d"), 1), (("nope", "d/0/0.c", "d/0/7.c"), 1),
                             (("g 7;", "d/0/0.c", "d/0/7.c"), 0), (("--heading", "-C1", "g 7;", "d/1", "d/0"), 0)):
            with self.subTest(args=args):
                self.assertEqual(self.invoke("-q", *args, status=status), b"")
        blocked = [self.root / "d/0/0.c", self.root / "d/1/1.c", self.root / "d/2"]
        for path in blocked:
            path.chmod(0)
        self.addCleanup(blocked[2].chmod, 0o700)
        if os.access(blocked[0], os.R_OK):
            self.skipTest("this account can read files with mode 000")
        run = subprocess.run([self.exe, "-q", "nope", "d"], cwd=self.root, capture_output=True, timeout=10)
        self.assertEqual((run.returncode, run.stdout, sorted(run.stderr.decode().splitlines())),
                         (2, b"", [f"sgrep: d/{name}: {os.strerror(errno.EACCES)}" for name in ("0/0.c", "1/1.c", "2")]))
        run = subprocess.run([self.exe, "-q", "nothing", "d"], cwd=self.root, capture_output=True, timeout=10)
        self.assertEqual((run.returncode, run.stdout), (0, b""))

    def test_quiet_search_stops_soon_after_a_match(self):
        big = self.write("d/0", b"needle\n" + b"x" * (8 << 20))
        for i in range(1, 4000):
            os.link(big, big.with_name(str(i)))
        for args in ((), ("-j1",), ("--max-depth", "3")):
            with self.subTest(args=args):
                self.assertEqual(self.invoke("-q", *args, "needle", "d", limit=(resource.RLIMIT_CPU, 2)), b"")

    def test_searches_work_from_a_deleted_directory(self):
        self.write("d/src/f", b"x\n")
        for args, expected in ((("x",), "x\n"), (("x", "-g", "src/*"), "x\n"), (("-l", "x", f"{self.root}/d"), "{}/d/src/f\n"),
                               (("--files", "-g", "**/src/*", f"{self.root}/d"), "{}/d/src/f\n")):
            with self.subTest(args=args):
                (self.root / "gone").mkdir()
                run = subprocess.run(["sh", "-c", 'rmdir ../gone && exec "$0" "$@"', self.exe, *args], cwd=self.root / "gone",
                                     input=b"x\n", capture_output=True, timeout=10)
                self.assertEqual((run.returncode, run.stdout.decode(), run.stderr), (0, expected.format(self.root), b""))

    def test_a_glob_for_everything_overrides_hidden_and_ignored_directories(self):
        (self.root / ".git").mkdir()
        self.write(".gitignore", b"node_modules/\n")
        self.write("rules", b"web\n")
        for name in (".env", ".github/ci.yml", "node_modules/left/i.js", "src/a.css", "src/a.js", "web/w.js"):
            self.write(name, b"TODO\n")
        everything = [".env", ".github/ci.yml", "node_modules/left/i.js", "src/a.css", "src/a.js", "web/w.js"]
        for globs, expected in (
            (("*",), everything), (("**",), everything), (("**/*",), everything), (("/**",), everything),
            (("{*,x}", "!.github"), everything[:1] + everything[2:]), (("!*.css", "*"), everything),
            (("*", "!*.css"), [name for name in everything if name != "src/a.css"]),
            (("*", "!web/"), everything[:-1]), (("*.js",), ["src/a.js", "web/w.js"]), (("/*",), [".env"]),
        ):
            for flags in ((), ("-tcss",), ("-j1",), ("--sort", "path", "--max-depth", "9")):
                with self.subTest(globs=globs, flags=flags):
                    found = self.invoke("-l", *flags, *(arg for glob in globs for arg in ("-g", glob)), "TODO", ".")
                    self.assertEqual(sorted(found.decode().splitlines()), ["./" + name for name in expected])
        self.assertEqual(self.invoke("--ignore-file", "rules", "-g", "*", "-c", "TODO", "."  # nothing is left out
                                     ).count(b":1\n"), len(everything))
        self.assertEqual(self.invoke("--ignore-file", "rules", "-g", "*.js", "-l", "TODO", "."), b"./src/a.js\n")

    def test_filters_that_leave_no_file_to_search_are_reported(self):
        self.write("src/deep/er/b.md", b"TODO\n")
        self.write("src/a.ts", b"TODO\n")
        self.write(".hidden/only", b"TODO\n")
        self.write("src/none", b"")
        problem = b"sgrep: no files were searched. A filter or an ignore rule may have excluded them all.\n"
        none = ("-g", "source/**")
        for cwd, args, expected in (
            (".", ("TODO", *none), 2), (".", ("TODO", "-tpy"), 2), (".", ("TODO", "--max-depth", "1"), 2),
            (".", ("-q", "TODO", *none), 2), (".", ("-l", "TODO", *none), 2), (".", ("-vc", "TODO", *none), 2),
            (".", ("--files-without-match", "TODO", *none), 2), (".", ("--sort", "path", "TODO", *none), 2),
            (".hidden/..", ("TODO", "-g", "!src"), 2),
            (".", ("NOPE", "-g", "*.md", "--max-depth", "3"), 2), (".", ("NOPE", "-g", "*.md", "--max-depth", "4"), 1),
            # A search that opened a file is an ordinary miss, however deep that file is.
            (".", ("NOPE",), 1), (".", ("NOPE", "-g", "*.md"), 1), (".", ("TODO", "--max-filesize", "1"), 1),
            # Naming a path, listing files and asking for no match are no searches gone wrong.
            (".", ("TODO", ".", *none), 1), (".", ("TODO", "src", *none), 1), (".", ("--files", *none), 1),
            (".", ("-m0", "TODO", *none), 1), (".", ("-f", "src/none", *none), 1),
        ):
            for quiet in ((), ("--no-messages",)):
                with self.subTest(args=args, quiet=quiet):
                    run = subprocess.run([self.exe, *quiet, *args], cwd=self.root / cwd, stdin=subprocess.DEVNULL,
                                         capture_output=True, timeout=10)
                    self.assertEqual((run.returncode, run.stdout, run.stderr),
                                     (expected, b"", problem if expected == 2 and not quiet else b""))
        run = subprocess.run([self.exe, "--json", "TODO", *none], cwd=self.root, stdin=subprocess.DEVNULL,
                             capture_output=True, timeout=10)
        self.assertEqual((run.returncode, run.stderr, run.stdout.count(b'"searches":0,')), (2, problem, 1))
        self.assertEqual(self.invoke("TODO", *none, data=b"no\n", status=1), b"")

    def test_case_folded_literal_alternatives_and_line_boundaries(self):
        data = b"Alpine\nBERRY RED\nquiet\nred pepper\nother\n"
        args = ("-i", "-e", "alPine", "-e", "berry red", "-e", "other")
        self.assertEqual(self.invoke("-c", *args, data=data), b"3\n")
        self.assertEqual(self.invoke("-v", *args, data=data), b"quiet\nred pepper\n")
        self.assertEqual(self.invoke("-io", "alpine|berry red|red|other", data=data),
                         b"Alpine\nBERRY RED\nred\nother\n")
        self.assertEqual(self.invoke("-il", "red quiet|other alpine", data=data, status=1), b"")
        self.assertEqual(self.invoke("-iFol", "alpine|other", data=data, status=1), b"")
        self.assertEqual(self.invoke("-iwo", "red|pep", data=data), b"RED\nred\n")
        self.assertEqual(self.invoke("-ilo", "other|alpine", data=b"\0alpine\n"), b"<stdin>\n")

    def test_folded_set_searches_complete_records_in_files_and_pipes(self):
        self.require_pcre()
        # A later alternative can occur first. Hits on the same record
        # count once, and a hit at the start may leave other terms unseen.
        rows = [b"x" * 65533 + b"PEAR", b"apple APPLES pear", b"miss", b"apple",
                "Kite".encode(), b"APPLE", b"Pear", b"z" * 71000 + b"GRAPE"]
        keep = [1, 2, 4, 5, 6, 7, 8]
        for sep, flags in ((b"\n", ()), (b"\0", ("--null-data",))):
            data = sep.join(rows)
            self.write("fruit", data)
            numbered = [str(n).encode() + b":" + rows[n - 1] + sep for n in keep]
            for pats in (("-i", "-e", "apple", "-e", "pear", "-e", "kite", "-e", "grape"),
                         ("-S", "apple|pear|kite|grape|plum|apples|mango|fig")):
                with self.subTest(sep=sep, pats=pats):
                    for paths in ((), ("fruit",)):
                        self.assertEqual(self.invoke("-n", *flags, *pats, *paths, data=data),
                                         b"".join(numbered))
                        self.assertEqual(self.invoke("-nm6", *flags, *pats, *paths, data=data),
                                         b"".join(numbered[:6]))
                    self.assertEqual(self.invoke("-c", *flags, *pats, "fruit"), b"7" + sep)
                    self.assertEqual(self.invoke("-vc", *flags, *pats, "fruit"), b"1" + sep)
        self.assertEqual(self.invoke("-Fin", "-e", "a|B", "-e", "p.ear", data=b"pear\na\nA|b\np.EAR"),
                         b"3:A|b\n4:p.EAR\n")

    def test_mixed_utf8_file_lists_preserve_unicode_folding_and_word_boundaries(self):
        self.require_pcre()
        self.write("logs/.hidden", "Key listed\n".encode())
        self.write("logs/empty", b"")
        self.write("logs/messages", "café\nBLOCKED comment\n".encode())
        self.write("logs/blob", b"\0blocked")
        self.write("logs/different", "wordé\n".encode())
        flags = ("--sort", "path", "--hidden", "-i")
        self.assertEqual(self.invoke(*flags, "-l", "key|blocked|waiting", "logs"),
                         b"logs/.hidden\nlogs/messages\n")
        self.assertEqual(self.invoke(*flags, "--files-without-match", "key|blocked|waiting", "logs"),
                         b"logs/different\nlogs/empty\n")
        self.assertEqual(self.invoke(*flags, "-l", "key", "logs"), b"logs/.hidden\n")
        self.assertEqual(self.invoke(*flags, "-lw", "word", "logs", status=1), b"")

    def test_unicode_word_boundaries_need_a_complete_neighbor(self):
        self.require_pcre()
        data = b"let\x80\n\x80let\nlet\xc3\n\xff let \xff\nlet\xef\xbf\xbd\nlet\xff let\n"
        expected = b"4:\xff let \xff\n5:let\xef\xbf\xbd\n6:let\xff let\n"
        tree = "|".join(["let"] + [f"term{i}" for i in range(60)])
        for pattern in ("let", "let|abc", "l[e]t", tree):
            with self.subTest(pattern=pattern):
                self.assertEqual(self.invoke("-wn", pattern, data=data), expected)
                self.assertEqual(self.invoke("-wic", pattern, data=data), b"3\n")
                self.assertEqual(self.invoke("-wo", pattern, data=data), b"let\n" * 3)
                self.assertEqual(self.invoke("-w", "--no-unicode", pattern, data=data), data)
                self.assertEqual(self.invoke("-Pw", pattern, data=data), data)

    def test_folded_lines_isolate_unicode_records_even_across_blocks(self):
        self.require_pcre()
        pad = b"only\n" * 13107
        # A Unicode fold at byte 65535, a mixed line without a hit, and an
        # unterminated line longer than one search block.
        first = "Key one\n".encode()
        second = b"KEY and key\n"
        last = b"z" * 70000 + " Key final".encode()
        self.write("mixed", pad + first + second + "naïve\n".encode() + b"kEy\n" + last)
        self.assertEqual(self.invoke("-i", "key", "mixed"), first + second + b"kEy\n" + last + b"\n")
        self.assertEqual(self.invoke("-im2", "key", "mixed"), first + second)
        self.assertEqual(self.invoke("-ic", "key", "mixed"), b"4\n")
        self.assertEqual(self.invoke("-icv", "key", "mixed"), b"13108\n")
        self.assertEqual(self.invoke("-iwn", "key", "mixed"),
                         b"13108:" + first + b"13109:" + second + b"13111:kEy\n13112:" + last + b"\n")
        self.assertEqual(self.invoke("-inm2", "--field-match-separator", "::", "key", "mixed"),
                         b"13108::" + first + b"13109::" + second)
        self.write("records", b"skip\0" + "Key\0".encode() + b"KEY\0skip")
        self.assertEqual(self.invoke("--null-data", "-i", "key", "records"), "Key\0KEY\0".encode())

    def test_default_regex_shorthand_hex_and_end_anchor(self):
        data = b"node-12 one\nno number\nd D 423\nX\n"
        self.assertEqual(self.invoke("-on", r"\d+", data=data), b"1:12\n3:423\n")
        self.assertEqual(self.invoke("-on", r"\D+", data=b"42_3d\nD7"), b"1:_\n1:d\n2:D\n")
        self.assertEqual(self.invoke("-n", r"\w+-\d{2} \S+\z", data=data), b"1:node-12 one\n")
        for pattern in (r"\x6eode", r"\x{6e}ode", r"\u006eode", r"\u{6e}ode"):
            with self.subTest(pattern=pattern):
                self.assertEqual(self.invoke("-on", pattern, data=data), b"1:node\n")
        self.assertEqual(self.invoke("-F", r"\d", data=b"d\n3\n\\d\n"), b"\\d\n")
        self.assertEqual(self.invoke("-Son", r"abc\D+", data=b"ABC-2\nabcZ\n"), b"1:ABC-\n2:abcZ\n")

    def test_default_regex_unavailable_is_not_a_silent_literal(self):
        for pattern in (r"\q", r"(ab)\1", r"\xQ1", r"\u{D800}", r"\U00110000", r"(?<=a)b"):
            with self.subTest(pattern=pattern):
                self.assertEqual(self.invoke(pattern, data=b"q\nabab\nab\n", status=2), b"")
        probe = subprocess.run([self.exe, "-P", "ok"], cwd=self.root, input=b"ok\n",
                               capture_output=True, timeout=10)
        if probe.returncode == 2 and probe.stderr == b"sgrep: PCRE2 unavailable\n":
            for args in (("-i", "café"), (r"\p{L}",), ("(?i)abc",), (r"\d",)):
                with self.subTest(args=args):
                    self.assertEqual(self.invoke(*args, data="café ABC ٣\n".encode(), status=2), b"")
        else:
            self.assertEqual((probe.returncode, probe.stderr), (0, b""))

    def test_default_regex_unicode_and_scoped_flags(self):
        self.require_pcre()
        data = "João 1\nJOÃO ٤\njoão 9\n".encode()
        self.assertEqual(self.invoke("-i", "JOÃO", data=data), data)
        self.assertEqual(self.invoke("-Fin", "é", data="café\nCAFÉ\n".encode()), "1:café\n2:CAFÉ\n".encode())
        self.assertEqual(self.invoke("-S", "ÄÖ", data="ÄÖ\näö\n".encode()), "ÄÖ\n".encode())
        self.assertEqual(self.invoke("-i", "k", data="K\nK\nk\n".encode()), "K\nK\nk\n".encode())
        self.assertEqual(self.invoke("-w", "x", data="xé\nx\n".encode()), b"x\n")
        self.assertEqual(self.invoke("-o", r"\p{L}+", data=data), "João\nJOÃO\njoão\n".encode())
        self.assertEqual(self.invoke("-o", r"\p{Letter}+", data=data), "João\nJOÃO\njoão\n".encode())
        self.assertEqual(self.invoke("-So", r"\p{Lu}+", data=data), "J\nJOÃO\n".encode())
        self.assertEqual(self.invoke("-So", r"\u{C9}", data="éÉ\n".encode()), "É\n".encode())
        self.assertEqual(self.invoke("-So", "(?P<Key>foo)", data=b"FOO\n"), b"FOO\n")
        self.assertEqual(self.invoke("-o", r"\d+", data=data), "1\n٤\n9\n".encode())
        self.assertEqual(self.invoke("-o", "[[:digit:]]+", data=data), b"1\n9\n")
        self.assertEqual(self.invoke("-o", r"(?i)(?:foo|bar)", data=b"FOO bar\n"), b"FOO\nbar\n")
        self.assertEqual(self.invoke("-e", "(?i)foo", "-e", "bar", data=b"FOO\nBAR\nbar\n"),
                         b"FOO\nbar\n")
        self.assertEqual(self.invoke("--engine", "auto", "-o", r"(?<=x)y", data=b"xy\n"), b"y\n")

    def test_mandatory_text_skips_preserve_context(self):
        data = b"head\nbefore\nFirst\nsecond\nlater\nunused\nunused\nbefore\nFIRST\nlast\n"
        self.assertEqual(self.invoke("-inC1", "first", data=data),
                         b"2-before\n3:First\n4-second\n--\n8-before\n9:FIRST\n10-last\n")
        self.assertEqual(self.invoke("-im1", "-A1", "first", data=data), b"First\nsecond\n")
        self.assertEqual(self.invoke("--count-matches", "-iw", "cat", data=b"cat CAT\ncat_2 Cat\n"),
                         b"3\n")

    def test_context_between_files_has_no_extra_separators(self):
        self.write("notes/1", b"hit\nb\n")
        self.write("notes/2", b"skip\n")
        self.write("notes/3", b"hit\nd\n")
        args = ("--sort", "path", "-j3", "-A1")
        first, last = b"notes/1:hit\nnotes/1-b\n", b"notes/3:hit\nnotes/3-d\n"
        self.assertEqual(self.invoke(*args, "--context-separator", "***", "hit", "notes"),
                         first + b"***\n" + last)
        self.assertEqual(self.invoke(*args, "--no-context-separator", "hit", "notes"), first + last)
        self.assertEqual(self.invoke(*args, "-c", "hit", "notes"), b"notes/1:1\nnotes/3:1\n")

    def test_mapping_and_copying_agree_for_explicit_files_and_symlinks(self):
        data = b"prefix\n" * 12_000 + b"key=123\nkey=456"
        original = self.write("src/big.log", data)
        (self.root / "link.log").symlink_to(original)
        for path in ("src/big.log", "link.log"):
            for mode in ("--mmap", "--no-mmap"):
                with self.subTest(path=path, mode=mode):
                    self.assertEqual(self.invoke(mode, "-n", r"key=[0-9]{3}", path),
                                     b"12001:key=123\n12002:key=456\n")

    def test_plain_class_counts_across_blocks_and_records(self):
        # Exercise every position of the delimiter in a 64-byte block,
        # adjacent delimiters, matches on both sides of a block boundary,
        # long misses and an unfinished final record.
        rows = [b"x" * (63 + i % 2) + (b"a" if i % 3 else b".") for i in range(128)]
        rows += [b"", b"b" * 193, b"", b"." * 256, b"a" + b"." * 190 + b"e", b"xy", b""] * 13
        rows += [b"\xffqq", b"..o"]
        for delim, flags in [(b"\n", ()), (b"\0", ("--null-data",))]:
            data = delim.join(rows)
            for chars in (b"a", b"aeiou", b"0123456789abcdef", b"0123456789abcdefg"):
                expr = "[" + chars.decode() + "]"
                hits = [i for i, row in enumerate(rows, 1) if any(c in chars for c in row)]
                with self.subTest(expr=expr, delim=delim):
                    self.assertEqual(self.invoke("-c", *flags, expr, data=data), str(len(hits)).encode() + delim)
                    self.assertEqual(self.invoke("-vc", *flags, expr, data=data), str(len(rows) - len(hits)).encode() + delim)
                    self.assertEqual(self.invoke("-cm2", *flags, expr, data=data), b"2" + delim)
                    self.assertEqual(self.invoke("-n", *flags, expr, data=data),
                                     b"".join(str(i).encode() + b":" + rows[i-1] + delim for i in hits))
            self.assertEqual(self.invoke("-vc", *flags, "[ab]", data=delim * 128), b"128" + delim)
        self.assertEqual(self.invoke("-c", "[a-z]", data=b"b\nx\nz\n1\n"), b"3\n")
        self.assertEqual(self.invoke("-c", r"[a\t]", data=b"t\n\t\na\n"), b"2\n")

    def test_numbered_matches_near_the_end_of_long_records(self):
        rows = [b"." * size + b"hit" for size in (*range(150), 4096, 70001)]
        for delim, flags in [(b"\n", ()), (b"\0", ("--null-data",))]:
            data = (delim + b"miss" + delim).join(rows)
            expected = b"".join(str(i*2+1).encode() + b":" + row + delim for i, row in enumerate(rows))
            self.assertEqual(self.invoke("-n", *flags, "hit", data=data), expected)
            self.assertEqual(self.invoke("-n", *flags, "hi[t]", data=data), expected)

    def test_fixed_class_before_a_required_literal(self):
        data = b"-12-34\n2024-01-02 2025-02-03\n1234-56\n-78\n12021-09-30"
        expr = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
        self.assertEqual(self.invoke("-n", expr, data=data), b"2:2024-01-02 2025-02-03\n5:12021-09-30\n")
        self.assertEqual(self.invoke("-o", expr, data=data), b"2024-01-02\n2025-02-03\n2021-09-30\n")
        self.assertEqual(self.invoke("-c", expr, data=data), b"2\n")
        self.assertEqual(self.invoke("-on", "[ab]{2}word", data=b"word\nbaawordabword"), b"2:aaword\n2:abword\n")
        self.assertEqual(self.invoke("-o", "[a]{2}a", data=b"aaaaaa"), b"aaa\naaa\n")
        self.assertEqual(self.invoke("-o", r"id_[a.]+\.", data=b"id_a.. id_a."), b"id_a..\nid_a.\n")

    def test_character_classes_and_shared_prefixes(self):
        data = b"aaab42; aab7; aab19;\naab012;\naab7;\n"
        self.assertEqual(self.invoke("-o", r"aab[0-9]{2};", data=data), b"aab42;\naab19;\n")
        self.assertEqual(self.invoke("-c", r"aab[0-9]+;", data=data), b"3\n")
        self.assertEqual(self.invoke("-cv", r"aab[0-9]{2};", data=data), b"2\n")
        # The engine has to backtrack when a following literal is also
        # a member of the repeated class.
        self.assertEqual(self.invoke("-o", r"aab[0-9]+2;", data=data), b"aab42;\naab012;\n")
        self.assertEqual(self.invoke("-o", r"id_[a-zA-Z0-9_]+\(", data=b"id_A7_( id_x("),
                         b"id_A7_(\nid_x(\n")

    def test_long_runs_are_not_scanned_again_for_every_start(self):
        run = b"ab" * 400000
        for args, data, status, expected in (
            (("-c", "a[a-z]+0"), run, 1, b""), (("-vc", "a[a-z]+0"), run, 0, b"1\n"),
            (("-c", "b[ab]+0[ab0]+N"), run + b"0" + run, 1, b""),
            (("-ob", "a[ab]+0[c]+N"), run + b"0" + run + b"0cN", 0, b"800001:" + run + b"0cN\n"),
        ):
            with self.subTest(args=args):
                self.assertEqual(self.invoke(*args, data=data + b"\n", status=status,
                                             limit=(resource.RLIMIT_CPU, 5)), expected)
        # A later start can match although an earlier one failed after the same run.
        self.assertEqual(self.invoke("-ob", "a[ab]+0[ab]+c", data=b"aab0ab0abc ab0b1 aab0bc\n"),
                         b"4:ab0abc\n17:aab0bc\n")
        self.assertEqual(self.invoke("-ob", "a[ab]+c[abc]+d", data=b"aabac1 abcabcad aabc1acbd abd\n"),
                         b"7:abcabcad\n")

    def test_fixed_ranges_preserve_overlapping_starts_and_record_counts(self):
        expr = r"aa[A-C]{2}word[0-9]{2}"
        data = b"aaaABword12 aaCCword34\naaADword56\naaAAword5\n6\naaCBword78"
        self.assertEqual(self.invoke("-c", expr, data=data), b"2\n")
        self.assertEqual(self.invoke("-cv", expr, data=data), b"3\n")
        self.assertEqual(self.invoke("-co", expr, data=data), b"3\n")
        self.assertEqual(self.invoke("-o", expr, data=data), b"aaABword12\naaCCword34\naaCBword78\n")
        self.assertEqual(self.invoke("-om1", expr, data=data), b"aaABword12\naaCCword34\n")
        self.assertEqual(self.invoke("--null-data", "-o", expr, data=data.replace(b"\n", b"\0")),
                         b"aaABword12\0aaCCword34\0aaCBword78\0")

    def test_literal_sets_skip_only_unmatched_lines(self):
        data = b"warm up\nwarn and wait\npause\nrestart\nwarning\n"
        args = ("-e", "warn", "-e", "wait", "-e", "restart")
        self.assertEqual(self.invoke("-c", *args, data=data), b"3\n")
        self.assertEqual(self.invoke("-cv", *args, data=data), b"2\n")
        self.assertEqual(self.invoke("--count-matches", *args, data=data), b"4\n")
        self.assertEqual(self.invoke("warn|wait|restart", data=data), b"warn and wait\nrestart\nwarning\n")
        self.assertEqual(self.invoke("-c", "warn|restart|pause", data=data), b"4\n")
        self.assertEqual(self.invoke("-n", "-e", "warn", "-e", "restart", "-e", "pause",
                                     data=data), b"2:warn and wait\n3:pause\n4:restart\n5:warning\n")

    def test_thousands_of_literal_patterns(self):
        ids = [f"id{i:06}" for i in range(5000)]
        self.write("ids", "\n".join(ids).encode())
        data = b"x id000999 y\nother\nid004999id000000\nid00500\nID000004z id000004z"
        lines = data.split(b"\n")
        for flags in ((), ("-F",), ("-U",)):
            with self.subTest(flags=flags):
                self.assertEqual(self.invoke(*flags, "-n", "-f", "ids", data=data),
                                 b"1:" + lines[0] + b"\n3:" + lines[2] + b"\n5:" + lines[4] + b"\n")
        self.assertEqual(self.invoke("-Fob", "-f", "ids", data=data),
                         b"2:id000999\n19:id004999\n27:id000000\n54:id000004\n")
        self.assertEqual(self.invoke("-Fio", "-r", "<$0$1>", "-f", "ids", data=lines[4]), b"<ID000004>\n<id000004>\n")
        self.assertEqual(self.invoke("-Fwo", "-f", "ids", data=data), b"id000999\n")
        self.assertEqual(self.invoke("-Fxn", "-f", "ids", data=b"id000001\n id000001\nid000001 \n"), b"1:id000001\n")
        self.assertEqual(self.invoke("-Fvc", "-f", "ids", data=data), b"2\n")
        self.assertEqual(self.invoke("|".join(ids[3000:]) + r"|a\|b", data=b"a|b\na\nid002999\n"), b"a|b\n")
        self.write("tree/a", data)
        self.write("tree/b", b"none\n" * 20000 + b"id000001\n")
        self.assertEqual(self.invoke("--sort", "path", "-cFf", "ids", "tree"), b"tree/a:3\ntree/b:1\n")
        self.assertEqual(self.invoke("--sort", "path", "-lFf", "ids", "tree"), b"tree/a\ntree/b\n")

    def test_large_literal_sets_keep_the_order_and_boundaries_of_alternation(self):
        self.require_pcre()
        filler = [f"-{i:04}" for i in range(3000)]
        cases = (
            # The first term written wins at one position, not the longest.
            (("-Fo",), ["ab", "abc", "bcd", "b"], "abcd xbcd\n", "ab\nbcd\n"),
            (("-Fo",), ["abc", "ab", "a"], "abcabxa\n", "abc\nab\na\n"),
            (("-Fwo",), ["ab", "abc", "é"], "abc ab_ éab é aé\n", "abc\né\n"),
            (("-Fio",), ["ks", "mask"], "KS \u212a\u017f MA\u017fK\n", "KS\n\u212a\u017f\nMA\u017fK\n"),
            (("-Fio", "--no-unicode"), ["ks", "é"], "KS \u212a\u017f éÉ\n", "KS\né\n"),
            (("-Fo",), ["é", "東"], "É東é\n", "東\né\n"),
            # A blank line in the file matches at every other position.
            (("-Fo",), ["ab", "", "b"], "abb\n", "ab\n\n"),
            (("-Fxn",), ["", "ab"], "a\n\nab\n", "2:\n3:ab\n"),
        )
        for flags, terms, data, expected in cases:
            with self.subTest(flags=flags, terms=terms):
                self.write("terms", "\n".join(filler + terms + ["zz"]).encode())
                self.assertEqual(self.invoke(*flags, "-f", "terms", data=data.encode()).decode(), expected)
        self.assertEqual(self.invoke("-UFo", "-e", "b\nc", *(x for i in filler for x in ("-e", i)),
                                     data=b"a\nb\nc\n"), b"b\nc\n")
        # Only the regex engine has the full case folding tables.
        self.write("terms", "\n".join(f"É{i}" for i in range(12000)).encode())
        self.write("patterns", "\n".join(f"x.y{i}" for i in range(12000)).encode())
        for args, message in ((("-iFf", "terms"), b"too many or too large patterns"),
                              (("-if", "patterns"), b"too many or too large patterns"),
                              (("-P", r"\x{110000}"), b"character code point")):
            proc = subprocess.run([self.exe, *args], cwd=self.root, input=b"x\n", capture_output=True, timeout=10)
            self.assertEqual((proc.returncode, proc.stdout), (2, b""))
            self.assertIn(message, proc.stderr)

    def test_pcre_lookarounds_backreference_and_utf8(self):
        self.require_pcre()
        data = "α id=459; id=13x id=7;\n".encode()
        self.assertEqual(self.invoke("-Pob", r"(?<=id=)\d+(?=;)", data=data), b"6:459\n21:7\n")
        self.assertEqual(self.invoke("-Po", r"(?<=id=)\d+|fallback", data=b"fallback id=3"),
                         b"fallback\n3\n")
        self.assertEqual(self.invoke("--engine=pcre2", "-o", r"(\w+) \1", data="été été test\n".encode()),
                         "été été\n".encode())
        self.assertEqual(self.invoke("-P", "-r", "$1", "(?<=x)(a)", data=b"xa\n"), b"xa\n")

    def test_literal_guards_preserve_inner_spans_and_reusable_boundaries(self):
        self.require_pcre()
        data = "é tag:xx; done tag:af; done tag:9; done\ntag:2; wrong\ntag:abc; done".encode()
        expr = r"(?<=tag:)[0-9a-f]+(?=; done)"
        expected = b"".join(str(data.index(x)).encode() + b":" + x + b"\n"
                            for x in (b"af", b"9", b"abc"))
        self.assertEqual(self.invoke("-Pob", expr, data=data), expected)
        self.assertEqual(self.invoke("-Poc", expr, data=data), b"3\n")
        self.assertEqual(self.invoke("-Pc", expr, data=data), b"2\n")
        self.assertEqual(self.invoke("-Pno", expr, data=data), b"1:af\n1:9\n3:abc\n")
        self.assertEqual(self.invoke("-Pob", "(?<=a)[a](?=a)", data=b"aaaaa"),
                         b"1:a\n2:a\n3:a\n")
        self.assertEqual(self.invoke("-P", "-r", "<$0>", "(?<=x)[A-Z]{2}(?=!)",
                                     data=b"xAB! xCD!"), b"x<AB>! x<CD>!\n")
        # Greedy runs may need to give a byte back to the lookahead.
        self.assertEqual(self.invoke("-Po", "(?<=x)[a-z]+(?=z)", data=b"xazz"), b"az\n")
        self.assertEqual(self.invoke("-Po", "-r", "$1", "(?<=x)([a-z]+)(?=z)",
                                     data=b"xazz"), b"az\n")

    def test_bad_patterns_use_cli_diagnostics(self):
        for args in (("[",), ("[z-a]",), ("-U", "[z-a]"), ("-P", "["), ("a\nb",), ("-v", "a\nb"), ("-F", "a\nb"),
                     ("-Fx", "a\n"), ("-Fe", "a", "-e", "\n"), (r"a\nb",)):
            with self.subTest(args=args):
                proc = subprocess.run([self.exe, *args], cwd=self.root, input=b"unread\n",
                                      capture_output=True, timeout=10)
                self.assertEqual((proc.returncode, proc.stdout), (2, b""))
                self.assertTrue(proc.stderr.startswith(b"sgrep: "), proc.stderr)
                self.assertTrue(proc.stderr[7:].strip())
                self.assertNotIn(b"Slop runtime error", proc.stderr)

    def test_multiline_spans_include_final_line_and_context(self):
        self.require_pcre()
        data = b"first\nSTART 1\n  END ok\nafter\nSTART 2\n  END all\nlast"
        expr = r"START (\d+)\n +END (\w+)"
        self.assertEqual(self.invoke("-Uc", expr, data=data), b"2\n")
        self.assertEqual(self.invoke("-Un", "-m1", "-A1", expr, data=data),
                         b"2:START 1\n3:  END ok\n4-after\n")
        self.assertEqual(self.invoke("-Unv", expr, data=data), b"1:first\n4:after\n7:last\n")
        self.assertEqual(self.invoke("-Uno", expr, data=data), b"2:START 1\n3:  END ok\n5:START 2\n6:  END all\n")
        self.assertEqual(self.invoke("-Un", "-r", "$2-$1", expr, data=data), b"2:ok-1\n5:all-2\n")
        self.assertEqual(self.invoke("-Un", "-r", "<$0>", expr, data=data),
                         b"2:<START 1\n3:  END ok>\n5:<START 2\n6:  END all>\n")
        self.assertEqual(self.invoke("-Uc", "--multiline-dotall", "START.*END", data=data), b"1\n")
        self.assertEqual(self.invoke("-Uc", r"\w+", data=b"one two\nthree"), b"2\n")
        self.assertEqual(self.invoke("-Uc", r"[^\n ]+", data=b"one two\nthree"), b"2\n")
        self.assertEqual(self.invoke("-Uc", "[[:space:]]+", data=b"a b c\n"), b"3\n")

    def test_multiline_anchors_and_newlines_in_records(self):
        self.require_pcre()
        data = b"#!x\nx\n#!x"
        self.assertEqual(self.invoke("-Un", r"\A#!", data=data), b"1:#!x\n")
        self.assertEqual(self.invoke("-Un", "^#!", data=data), b"1:#!x\n3:#!x\n")
        self.assertEqual(self.invoke("-Uno", r"x\z", data=data), b"3:x\n")
        self.assertEqual(self.invoke("-Uvn", r"x\z", data=data), b"1:#!x\n2:x\n")
        self.assertEqual(self.invoke("-n", r"\A#!", data=data), b"1:#!x\n3:#!x\n")
        # Only a literal newline needs -U. A class can name one and match others.
        self.assertEqual(self.invoke("-n", "[^\n]+", data=b"a\nb\n"), b"1:a\n2:b\n")
        self.assertEqual(self.invoke("-n", "[a\n]+", data=b"a\nb\n"), b"1:a\n")
        # A record can hold a newline. PCRE2 accepts one that never matches.
        for expr in ("x\nx", r"x\nx"):
            with self.subTest(expr=expr):
                self.assertEqual(self.invoke("--null-data", expr, data=b"x\nx\0x x\0"), b"x\nx\0")
                self.assertEqual(self.invoke("-U", expr, data=data), b"#!x\nx\n")
                self.assertEqual(self.invoke("--engine=auto", expr, data=data, status=1), b"")
                self.assertEqual(self.invoke("-Pc", "--include-zero", expr, data=data, status=1), b"0\n")

    def test_multiline_selects_a_line_by_an_empty_match_after_a_line_break(self):
        self.require_pcre()
        data = b"a\n\n\n\nb\n\n\nc\n"
        blank, every = b"2:\n3:\n4:\n6:\n7:\n", b"1:a\n2:\n3:\n4:\n5:b\n6:\n7:\n8:c\n"
        for args, expected in (
            ((r"^\s*$",), blank), ((r"^\s*",), every), (("-v", r"^\s*$"), b"1:a\n5:b\n8:c\n"),
            (("-vo", r"^\s*$"), b"1:a\n5:b\n8:c\n"), (("-vc", r"^\s*$"), b"3\n"), ((r"a\n|$",), every),
            (("-C1", r"^\s*$"), b"1-a\n2:\n3:\n4:\n5-b\n6:\n7:\n8-c\n"),
            (("-b", r"^\s*$"), b"2:2:\n3:3:\n4:4:\n6:7:\n7:8:\n"),
            # It is no match of its own, so nothing replaces it. The line still appears.
            (("-c", r"^\s*$"), b"2\n"), (("-IN", "-r", "X", r"^\s*"), b"Xa\nXb\nXc\n"),
            (("-IN", "-M9", "-r", "X", r"^\s*"), b"Xa\nXb\nXc\n"), (("-IN", "-r", "X", r"^\n+|b"), b"XX\nX\n"),
        ):
            with self.subTest(args=args):
                self.assertEqual(self.invoke("-Un", *args, data=data), expected)
        self.assertEqual(self.invoke("-Uno", r"^\s*c?", data=data), b"8:c\n")
        self.assertEqual(self.invoke("-Uvn", r"^\s*$", data=b"a\r\n\r\n\r\nb"), b"1:a\r\n4:b\n")

    def test_multiline_selects_an_unterminated_line_by_an_empty_match_at_its_end(self):
        self.require_pcre()
        for args, status, expected in (
            ((r"\s*$",), 0, b"1:a\n2:b\n"), ((r"\s*\z",), 0, b"2:b\n"), ((r"\z",), 0, b"2:b\n"),
            (("-v", r"\s*$"), 1, b""), (("-v", r"\s*\z"), 0, b"1:a\n"), (("-v", r"\z"), 0, b"1:a\n"),
            (("-c", r"\s*$"), 0, b"1\n"), (("-c", r"\z"), 0, b"1\n"), (("-vc", r"\z"), 0, b"1\n"),
            (("-l", r"\z"), 0, b"<stdin>\n"), (("-q", r"\z"), 0, b""), (("--files-without-match", r"\z"), 1, b""),
            (("-m1", r"\s*$"), 0, b"1:a\n"), (("-B1", r"\z"), 0, b"1-a\n2:b\n"), (("-A1", r"\z"), 0, b"2:b\n"),
            # It is no match of its own. Unless the line before matches too, the whole line stands in for it.
            (("-o", r"\s*$"), 0, b""), (("-o", r"\z"), 0, b"2:b\n"), (("--vimgrep", "-I", r"\z"), 0, b"2:b\n"),
            (("--vimgrep", "-I", r"\s*$"), 0, b"1:2:a\n"), (("-r", "X", r"\s*$"), 0, b"1:aX\n2:b\n"),
            (("-r", "X", "-M9", r"\s*$"), 0, b"1:aX\n2:b\n"), (("-r", "X", r"a\n|\z"), 0, b"1:Xb\n"),
        ):
            with self.subTest(args=args):
                self.assertEqual(self.invoke("-Un", *args, data=b"a\nb", status=status), expected)
        for args, expected in (
            (("-o",), b"1:a\n4:d\n"), (("-c",), b"2\n"), (("--vimgrep", "-I"), b"1:1:a\n4:d\n"), (("-om1",), b"1:a\n"),
            (("-o", "-A1"), b"1:a\n2-b\n--\n4:d\n"), (("-o", "-A3"), b"1:a\n2-b\n3-c\n4:d\n"), (("-cm1",), b"1\n"),
        ):
            with self.subTest(args=args):
                self.assertEqual(self.invoke("-Un", *args, r"a|\z", data=b"a\nb\nc\nd"), expected)
        # An empty match selects line 2 here, so the last line is not on its own.
        self.assertEqual(self.invoke("-Uc", r"\s*$", data=b"\n\nb"), b"1\n")
        self.assertEqual(self.invoke("-Uno", r"\s*$", data=b"\n\nb"), b"")
        self.assertEqual(self.invoke("-Un", r"\z", data=b"a\nb\n", status=1), b"")
        self.assertEqual(self.invoke("-Un", r"\s*$", data=b"a\nb\n"), b"1:a\n2:b\n")

    def test_multiline_counts_lines_unless_a_match_can_cross_them(self):
        self.require_pcre()
        data = b"foo foo\nfoo foo\nfoo\n"
        for expr in ("foo", "(?:foo)", "(?i)FOO", "(?i:FOO)", "(?s)foo", "(?m)foo", "(?x) foo", "(?x)[ f] oo", "(?-i:foo)",
                     "(?-m)foo", "(?P<n>foo)", "(?<n>foo)", r"\x66oo", r"\u{66}oo", r"\U00000066oo", r"\p{L}oo",
                     r"\pLoo", "(?s:x|)foo.?", "(?s)(?-s)foo.?", "(?s)(?-s:foo.)?foo", r"(?x)foo # .\n", "(?x)\nfoo # .\n",
                     "^foo|foo"):
            with self.subTest(expr=expr):
                self.assertEqual(self.invoke("-Uc", expr, data=data), b"3\n")
                self.assertEqual(self.invoke("-Um2", expr, data=data), b"foo foo\nfoo foo\n")
        self.assertEqual(self.invoke("-Uc", "--multiline-dotall", "(?-s:foo.)|foo", data=data), b"3\n")
        # Each of these can match a line break or sees all of the input at once.
        for expr in (r"foo\x0A?", r"foo\u{a}?", r"foo\U0000000A?", r"foo\p{Cc}?", r"foo\P{L}?", "foo(?s:.)?",
                     "(?s)foo.?", "(?s:foo.?)", "(?s)(?-s)(?s:foo.)?", "foo(?-m:$)|foo", "(?x)foo[ ^b]?",
                     "(?x)foo(?-x:\n)?", "(?x)foo\\\n?"):
            with self.subTest(expr=expr):
                self.assertEqual(self.invoke("-Uc", expr, data=data), b"5\n")
        # Brackets in a comment are not a class.
        self.assertEqual(self.invoke("-Un", "(?x)foo|bar # [", data=data), b"1:foo foo\n2:foo foo\n3:foo\n")
        self.assertEqual(self.invoke("-Uno", "(?x)[ ]x]", data=b"a]\n"), b"1:]\n")
        self.assertEqual(self.invoke("-Ur", "", "(?i)foo", data=b"foo"), b"\n")

    def test_multiline_searches_ahead_for_a_rare_match(self):
        self.require_pcre()
        self.write("blank", b"\n" * 10_000_000 + b"Hit")
        self.assertEqual(self.invoke("-Uc", "(?i)hit", *["blank"] * 10, limit=(resource.RLIMIT_CPU, 1)),
                         b"blank:1\n" * 10)
        # Rare and frequent matches, malformed lines, and a match that the first block cuts in two.
        lines = [b"\xc3\xa9"[:i % 50] + b"Hit" * (i % 97 in (40, *range(75, 97))) + b"x" * (i % 60) for i in range(4000)]
        self.write("log", b"\n" * 16 + b"x" * 16383 + b"Hit\n" + b"\n".join(lines))
        for args in ("hit",), ("-v", "hit"), ("--passthru", "hit"), ("-A20", "hit"), ("^hit",), ("hit$",):
            with self.subTest(args=args):
                args = (*args[:-1], "(?i)" + args[-1], "log")
                self.assertEqual(self.invoke("-Un", *args), self.invoke("-n", *args))
        # Only an empty match at its end selects the last line.
        self.write("end", b"\n" * 40 + b"abc")
        self.assertEqual(self.invoke("-Un", r"\b{end}", "end"), b"41:abc\n")
        # PCRE2 would give up on the first line if it saw that a colon follows.
        self.assertEqual(self.invoke("-Uc", "(?i)(x+)+:", data=(b"x" * 40 + b"\n") * 100 + b"x:\n"), b"1\n")

    def test_multiline_matches_cross_nul_ended_records(self):
        self.require_pcre()
        data = b"A=1\0B=2\0C=3\0"
        for expr in (r"A=1\x00B=2", r"(?i)\p{L}=1\x{0}b", r"\p{L}=1.B", r"[\x00]B", r"1\SB", r"1\p{Cc}B"):
            with self.subTest(expr=expr):
                self.assertEqual(self.invoke("-U", "--null-data", expr, data=data), b"A=1\0B=2\0")
                self.assertEqual(self.invoke("-Uv", "--null-data", expr, data=data), b"C=3\0")
        # The pattern can hold the byte itself.
        for text, *flags in (b"1\0B",), (b"1\\\0B",), (b"1\0B", "-F"):
            with self.subTest(text=text, flags=flags):
                self.write("patterns", text + b"\n")
                self.assertEqual(self.invoke("-Uc", "--null-data", *flags, "-f", "patterns", data=data), b"1\0")
        # As in ripgrep, ^ then matches after a newline, but not after a NUL.
        self.assertEqual(self.invoke("-U", "--null-data", "^[BC]=.", data=b"A=1\0B=2\0\nC=3\0"), b"\nC=3\0")
        self.assertEqual(self.invoke("-Uc", "--null-data", r"(?i)\x61", data=b"a A\0a\0"), b"2\0")

    def test_multiline_finds_a_match_across_lines_in_a_binary_file(self):
        self.require_pcre()
        data = b"\0hdr\nfoo\nbar\n"
        self.write("dir/bin", data)
        notice = b'binary file matches (found "\\0" byte around offset 0)\n'
        for args, status, expected in (
            ((), 0, notice), (("-no",), 0, notice), (("-v",), 0, notice), (("-l",), 0, b"dir/bin\n"), (("-q",), 0, b""),
            (("--files-without-match",), 1, b""), (("-c",), 0, b"1\n"), (("-a",), 0, b"foo\nbar\n"),
            (("--binary", "-H"), 0, b"dir/bin: " + notice),
        ):
            with self.subTest(args=args):
                self.assertEqual(self.invoke("-U", *args, r"foo\nbar", "dir/bin", status=status), expected)
        self.assertEqual(self.invoke("-U", "--binary", r"foo\nbar", "dir"), b"dir/bin: " + notice)
        self.assertEqual(self.invoke("-U", r"foo\nbar", "dir", status=1), b"")
        self.assertEqual(self.invoke("-U", r"foo\nbar", data=data), notice)
        self.assertEqual(self.invoke("-U", r"bar\nfoo", data=data, status=1), b"")

    def test_multiline_limit_finishes_its_last_line(self):
        self.require_pcre()
        data = b"foo foo\nfoo\n"
        for args, expected in (
            (("-r", "X"), b"XX\n"), (("-o",), b"foo \nfoo\n"), (("-c",), b"2\n"), (("--count-matches",), b"2\n"),
            (("--vimgrep", "-I"), b"1:1:foo foo\n1:5:foo foo\n"), (("-r", "X", "-M9"), b"XX\n"),
            (("--vimgrep", "-Ir", "X"), b"1:1:XX\n1:2:XX\n"), (("-n",), b"1:foo foo\n"),
        ):
            with self.subTest(args=args):
                self.assertEqual(self.invoke("-Um1", *args, r"foo\s?", data=data), expected)
        for limit, count in ((1, 2), (2, 2), (3, 4), (4, 4), (5, 5), (6, 5)):
            with self.subTest(limit=limit):
                self.assertEqual(self.invoke("-Uc", f"-m{limit}", r"foo\s?", data=b"foo foo\nfoo foo\nfoo"),
                                 b"%d\n" % count)
        self.assertEqual(self.invoke("-Ucm1", r"foo|\n", data=data), b"3\n")
        # The first match ends on the last selected line.
        for args, expected in (("-o", b"cat\nmouse\ncat\n"), ("-c", b"2\n"), ("-rX", b"X X\n"),
                               ("--color=always", b"[cat]\n[mouse] [cat]\n")):
            with self.subTest(args=args):
                found = self.invoke("-Um1", args, r"cat\nmouse|cat", data=b"cat\nmouse cat\ncat\n")
                found = found.replace(b"\x1b[0m\x1b[1m\x1b[31m", b"[").replace(b"\x1b[0m", b"]")
                self.assertEqual(found, expected)
        # A match that goes on past the last selected line stays out.
        data = b"x cat\nmouse cat\nmouse cat\nmouse!\n"
        self.assertEqual(self.invoke("-Unm1", r"cat\nmouse", data=data), b"1:x cat\n2:mouse cat\n")
        self.assertEqual(self.invoke("-Ucm1", r"cat\nmouse", data=data), b"1\n")

    def test_multiline_caret_matches_after_the_final_newline(self):
        self.require_pcre()
        for expr in (r"o\n^", r"foo\n^$", r"o\n(^|x)", r"o\n^*", r"(?i)O\n^", r"o\n(?-m)(?m:^)",
                     r"o\n(?:(?-m)x|(?m)^)", "o\n^", "o[^x]^", "(?s)o.^", r"x|o\n^", r"(?x)o\n ^ # x"):
            with self.subTest(expr=expr):
                self.assertEqual(self.invoke("-Un", expr, data=b"foo\n"), b"1:foo\n")
        data = b"foo\n\nbar\n\n"
        self.assertEqual(self.invoke("-Un", r"\n^$", data=data), b"1:foo\n3:bar\n4:\n")
        self.assertEqual(self.invoke("-Ur", "X", r"\n^", data=data), b"fooXXbarXX\n")
        self.assertEqual(self.invoke("-Uno", "^$", data=b"foo\n", status=1), b"")
        for args in ((r"o\n(?-m:^)",), (r"(?-m)o\n^",), (r"o(?-m:$)",), ("-P", r"o\n^")):
            with self.subTest(args=args):
                self.invoke("-U", *args, data=b"foo\n", status=1)
        self.invoke("-U", r"(?x) (^|x) \z", data=b"foo\nbar", status=1)
        # Whether another record follows decides nothing about the end of this one.
        for expr in ("^$", "(?i)^$", "[x]*^$"):
            with self.subTest(expr=expr):
                self.invoke("-U", "--null-data", expr, data=b"c\n\0", status=1)
        self.assertEqual(self.invoke("-U", "--null-data", r"c\n^", data=b"c\n\0c\n"), b"c\n\0c\n\0")

    def test_multiline_vimgrep_rows_show_the_replacement(self):
        self.require_pcre()
        data = b"xa\nby a\nb\nc\na\nb"
        for replacement, expected in (
            ("Q", b"<stdin>:1:2:xQy Q\n<stdin>:1:5:xQy Q\n<stdin>:5:1:Q\n"),
            ("<$0>", b"<stdin>:1:2:x<a\n<stdin>:2:5:b>y <a\n<stdin>:5:1:<a\n"),
            ("p\nq", b"<stdin>:1:2:xp\n<stdin>:2:4:qy p\n<stdin>:5:1:p\n"),
            ("\nq", b"<stdin>:1:2:x\n<stdin>:2:4:qy \n<stdin>:5:1:\n"),
            ("", b"<stdin>:1:2:xy \n<stdin>:1:4:xy \n"),
        ):
            with self.subTest(replacement=replacement):
                self.assertEqual(self.invoke("-U", "--vimgrep", "-r", replacement, r"a\nb", data=data), expected)
        self.assertEqual(self.invoke("-U", "--vimgrep", "-b", "-r", "<$0>", r"a\nb", data=data),
                         b"<stdin>:1:2:0:x<a\n<stdin>:2:5:4:b>y <a\n<stdin>:5:1:12:<a\n")
        self.assertEqual(self.invoke("-U", "--vimgrep", "-M4", "-r", "Q", r"a\nb", data=data),
                         b"<stdin>:1:2:[Omitted long line with 2 matches]\n"
                         b"<stdin>:1:5:[Omitted long line with 2 matches]\n<stdin>:5:1:Q\n")
        self.assertEqual(self.invoke("-U", "--vimgrep", "-r", "Q", r"a\n", data=b"a\na\nb\n"),
                         b"<stdin>:1:1:QQ\n<stdin>:1:2:QQ\n")

    def test_long_vimgrep_rows_are_measured_once(self):
        data = b"ab " * 20000
        omitted = b"[Omitted long line with 20000 matches]"
        for args, row, step in (
            (("-M9",), omitted, 3), (("-M9", "--max-columns-preview"), b"ab ab ab  [... 19997 more matches]", 3),
            (("-M9", "-r", "x"), omitted, 1), (("-M9", "-r", "x", "--max-columns-preview"),
                                             b"xxxxxxxxx [... 19991 more matches]", 1),
            (("-M9", "-U", "-r", "x"), omitted, 1),
        ):
            with self.subTest(args=args):
                if "-U" in args:
                    self.require_pcre()
                self.assertEqual(self.invoke("--vimgrep", "-I", *args, "ab ", data=data,
                                             limit=(resource.RLIMIT_CPU, 5)),
                                 b"".join(b"1:%d:%b\n" % (i * step + 1, row) for i in range(20000)))

    def test_file_failures_keep_the_path_and_partial_output(self):
        missing = os.fsencode(os.strerror(errno.ENOENT))
        for args in (("-f", "missing", "-"), ("needle", "missing"), ("-l", "needle", "missing")):
            run = subprocess.run([self.exe, *args], cwd=self.root, input=b"", capture_output=True, timeout=5)
            self.assertEqual((run.returncode, run.stdout, run.stderr),
                             (2, b"", b"sgrep: missing: " + missing + b"\n"))
        self.write("d/found.txt", b"needle\n")
        self.assertEqual(self.invoke("-f", "-", "d/found.txt", data=b"needle\r\n"), b"needle\n")
        (self.root / "d/broken.txt").symlink_to("absent")
        for i in range(40):
            self.write(f"d/other-{i}.txt", b"hay\n")
        for flags in ((), ("-l",), ("-g", "*.txt"), ("--sort", "path"), ("--no-messages",)):
            with self.subTest(flags=flags):
                run = subprocess.run([self.exe, "-L", "-j8", *flags, "needle", "d"], cwd=self.root,
                                     input=b"", capture_output=True, timeout=5)
                out = b"d/found.txt\n" if "-l" in flags else b"d/found.txt:needle\n"
                err = b"" if "--no-messages" in flags else b"sgrep: d/broken.txt: " + missing + b"\n"
                self.assertEqual((run.returncode, run.stdout, run.stderr), (2, out, err))

    @unittest.skipIf(sys.platform == "darwin", "needs an enforced address-space limit")
    def test_a_file_too_large_for_memory_does_not_end_the_search(self):
        self.write("a", b"foo a\n")
        self.write("z", b"foo z\n")
        os.truncate(self.write("m", b""), 190 << 20)
        rows, cap = (b"a:foo a\n", b"z:foo z\n"), (resource.RLIMIT_AS, 160 << 20)

        def search(*args):
            run = subprocess.run([self.exe, "-j2", *args], cwd=self.root, stdin=subprocess.DEVNULL,
                                 capture_output=True, timeout=60,
                                 preexec_fn=lambda: resource.setrlimit(cap[0], (cap[1], cap[1])))
            return run.returncode, run.stdout, run.stderr
        error = f"sgrep: %s: {os.strerror(errno.ENOMEM)}\n"
        for args in ((), ("-d3",), ("--line-buffered",), ("--type-add", "x:?", "-tx"), ("--sortr=path",)):
            with self.subTest(args=args):
                found = b"".join(rows[::-1] if "--sortr=path" in args else rows)
                self.assertEqual(search("--sort=path", *args, "foo"), (2, found, (error % "m").encode()))
        for args in (("--sort=path", "--stats", "foo"), ("--stats", "foo", "a", "m", "z")):
            with self.subTest(args=args):
                status, out, err = search(*args)
                self.assertEqual((status, err), (2, (error % "m").encode()))
                self.assertTrue(out.startswith(b"".join(rows) + b"\n2 matches\n"), out)
        status, out, err = search("--json", "foo")
        self.assertEqual((status, err, out.count(b'"type":"match"')), (2, (error % "m").encode(), 2))
        # A quiet search tries this name first. After the failure it goes through
        # the files again until one matches, so their order decides what it reports.
        (self.root / "m").rename(self.root / "@")
        self.assertEqual(search("-q", "--sort=path", "foo"), (0, b"", (error % "@").encode()))

    def test_a_listed_file_can_become_a_pipe(self):
        # The output of m fills the pipe, so the search waits while its neighbours change.
        long = b"foo\n" * 300000
        for args, first, last in ((("--sort=path", "-d3"), "a", "z"), (("--sort=path", "--stats"), "a", "z"),
                                  (("--sort=path", "--json"), "a", "z"), (("--sortr=path",), "z", "a")):
            with self.subTest(args=args), tempfile.TemporaryDirectory(dir=self.root) as tmp:
                for name, data in ((first, b"foo\n"), ("m", long), (last, b"foo\n")):
                    self.write(f"{tmp}/{name}", data)
                with subprocess.Popen([self.exe, *args, "foo", "."], cwd=tmp, stdin=subprocess.DEVNULL, bufsize=0,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE) as run:
                    head = run.stdout.read(1)
                    os.mkfifo(f"{tmp}/pipe")
                    os.rename(f"{tmp}/pipe", f"{tmp}/{last}")
                    try:
                        out, err = run.communicate(timeout=10)
                    except subprocess.TimeoutExpired:
                        run.kill()
                        raise
                self.assertEqual((run.returncode, err),
                                 (2, f"sgrep: ./{last}: {os.strerror(errno.EINVAL)}\n".encode()))
                if args[-1] in ("-d3", "--sortr=path"):
                    self.assertEqual(head + out, f"./{first}:foo\n".encode() + b"./m:foo\n" * 300000)

    def test_a_walk_leaves_out_the_file_that_receives_the_output(self):
        if not os.path.exists("/proc/self/fd/1"):
            self.skipTest("this system does not name the open standard output")
        self.write("s/a", b"foo\nb\n")
        (self.root / "link").symlink_to("s")
        top = os.path.realpath(self.root / "s")

        def search(*args):
            log = self.write("s/log", b"foo old\n")
            with log.open("ab") as out:
                run = subprocess.run([self.exe, *args], cwd=self.root / "s", stdin=subprocess.DEVNULL,
                                     stdout=out, stderr=subprocess.PIPE, timeout=10)
            self.assertEqual((run.returncode, run.stderr), (0, b""))
            return log.read_bytes().removeprefix(b"foo old\n")
        for root, shown in ((".", "./"), ("../s//", "../s/"), ("../link", "../link/"), (top, top + "/")):
            for args in ((), ("-d9",), ("--sort=path",), ("--sortr=path",)):
                with self.subTest(root=root, args=args):
                    self.assertEqual(search(*args, "foo", root), shown.encode() + b"a:foo\n")
        self.assertEqual(search("foo"), b"a:foo\n")
        self.assertEqual(search("-nA1", "foo"), b"a:1:foo\na-2-b\n")
        self.assertEqual(search("--files-without-match", "none"), b"a\n")
        self.assertEqual(search("--json", "foo").count(b'"type":"match"'), 1)
        self.assertIn(b"\n1 files searched\n", search("--stats", "foo"))
        # A name on the command line still counts, and a listing reads nothing.
        self.assertEqual(search("-H", "old", "log"), b"log:foo old\n")
        self.assertEqual(search("--sort=path", "--files"), b"a\nlog\n")

    def test_excluded_links_that_lead_nowhere_are_no_failures(self):
        self.write("d/a.c", b"foo\n")
        self.write("d/sub/b.c", b"foo\n")
        for name, target in (("d/dead.txt", "absent"), ("d/self.txt", "self.txt"), ("d/.dead", "absent"),
                             ("d/sub/dead.txt", "absent")):
            (self.root / name).symlink_to(target)
        missing, loop = (os.fsencode(os.strerror(e)) for e in (errno.ENOENT, errno.ELOOP))
        dead = [b"d/dead.txt: " + missing, b"d/self.txt: " + loop, b"d/sub/dead.txt: " + missing]

        def problems(*args):
            run = subprocess.run([self.exe, "-L", "--sort=path", *args], cwd=self.root,
                                 input=b"", capture_output=True, timeout=10)
            files = "--files" in args
            self.assertEqual(run.stdout, b"d/a.c\nd/sub/b.c\n" if files else b"d/a.c:foo\nd/sub/b.c:foo\n")
            self.assertEqual(run.returncode, 2 if run.stderr else 0)
            return [line.removeprefix(b"sgrep: ") for line in run.stderr.splitlines()]
        parallel = ("foo",), ("--max-filesize=1K", "foo")
        for walk in (*parallel, ("-d9", "foo"), ("--ignore-file-case-insensitive", "foo"), ("--files",)):
            for flags in (("-tc",), ("-Ttxt",), ("-g*.c",), ("-g!*.txt",), ("-g", "d/**/*.c")):
                with self.subTest(walk=walk, flags=flags):
                    self.assertEqual(problems(*flags, *walk, "d"), [])
            with self.subTest(walk=walk):
                found = problems(*walk, "d")
                # A parallel search names only one failure.
                self.assertEqual(found, [e for e in dead if e in found] if walk in parallel else dead)
                self.assertTrue(found)
        # A directory can hold selected files, so a type or glob does not hide its failure.
        for name in ("d/dead.txt", "d/self.txt", "d/sub/dead.txt"):
            (self.root / name).unlink()
        (self.root / "d/sub/up").symlink_to("..")
        for walk in (("foo",), ("-d9", "foo"), ("--files",)):
            for flags in ((), ("-tc",), ("-g*.c",)):
                with self.subTest(walk=walk, flags=flags):
                    self.assertEqual(problems(*flags, *walk, "d"), [b"d/sub/up: " + loop])
        # Filters never exclude a path that is named.
        for walk in ("foo", "--files"):
            with self.subTest(walk=walk):
                run = subprocess.run([self.exe, "-L", "-tc", walk, "d/.dead"], cwd=self.root,
                                     input=b"", capture_output=True, timeout=5)
                self.assertEqual((run.returncode, run.stderr), (2, b"sgrep: d/.dead: " + missing + b"\n"))
        if os.geteuid():
            # Without a kind, an entry may be a directory.
            (self.root / "d/sub/deep").mkdir()
            (self.root / "d/sub").chmod(0o444)
            self.addCleanup((self.root / "d/sub").chmod, 0o755)
            run = subprocess.run([self.exe, "-L", "--files", "--max-filesize=1K", "-tc", "d"], cwd=self.root,
                                 input=b"", capture_output=True, timeout=5)
            self.assertEqual((run.returncode, run.stdout), (2, b"d/a.c\n"))
            self.assertIn(b"sgrep: d/sub/deep: " + os.fsencode(os.strerror(errno.EACCES)), run.stderr)

    def test_unreadable_file_and_inherited_ignore_file(self):
        self.write("d/sub/hit", b"x\n")
        for name in ("d/sub/blocked", "d/sub/.ignore", "d/.ignore", "d/.git/info/exclude"):
            blocked = self.write(name, b"")
            blocked.chmod(0)
            if os.access(blocked, os.R_OK):
                self.skipTest("this account can read files with mode 000")
            run = subprocess.run([self.exe, "x", "d/sub"], cwd=self.root,
                                 input=b"", capture_output=True, timeout=5)
            shown = name if name.startswith("d/sub/") else str(blocked)
            error = f"sgrep: {shown}: {os.strerror(errno.EACCES)}\n"
            self.assertEqual((run.returncode, run.stdout, run.stderr), (2, b"d/sub/hit:x\n", os.fsencode(error)))
            blocked.unlink()

    def test_every_mode_reports_an_unreadable_ignore_file(self):
        self.write("d/sub/hit", b"x\n")
        self.write("d/sub/extra.log", b"x\n")
        blocked = self.write("d/sub/.ignore", b"*.log\n")
        blocked.chmod(0)
        if os.access(blocked, os.R_OK):
            self.skipTest("this account can read files with mode 000")
        error = f"sgrep: d/sub/.ignore: {os.strerror(errno.EACCES)}\n".encode()
        lines = b"d/sub/extra.log:x\nd/sub/hit:x\n"
        for args, status, out in (
                (("--sort=path", "x"), 2, lines), (("--sort=path", "--max-depth=3", "x"), 2, lines),
                (("--sort=path", "--ignore-file-case-insensitive", "x"), 2, lines),
                (("--sort=path", "--line-buffered", "x"), 2, lines),
                (("--sort=path", "--stats", "x"), 2, lines), (("--json", "nope"), 2, b""),
                (("--sortr=path", "x"), 2, b"d/sub/hit:x\nd/sub/extra.log:x\n"),
                (("--sort=path", "--files"), 2, b"d/sub/extra.log\nd/sub/hit\n"),
                (("-q", "nope"), 2, b""), (("-q", "x"), 0, b""), (("-q", "--max-depth=3", "x"), 0, b"")):
            for quiet in ((), ("--no-messages",)):
                with self.subTest(args=args, quiet=quiet):
                    run = subprocess.run([self.exe, *quiet, *args, "d"], cwd=self.root,
                                         input=b"", capture_output=True, timeout=5)
                    shown = run.stdout
                    if "--stats" in args or "--json" in args:
                        # Totals follow the results.
                        self.assertTrue(shown.startswith(out), shown)
                        shown = out
                    self.assertEqual((run.returncode, shown, run.stderr), (status, out, b"" if quiet else error))
        # Now it is also a file to search, which fails for the same reason.
        for args in ((), ("--json",), ("--stats",), ("--sortr=path",), ("--max-depth=3",), ("--line-buffered",),
                     ("--ignore-file-case-insensitive",), ("-q",), ("-q", "--max-depth=3")):
            with self.subTest(args=args):
                run = subprocess.run([self.exe, "--hidden", *args, "nope", "d"], cwd=self.root,
                                     input=b"", capture_output=True, timeout=5)
                self.assertEqual((run.returncode, run.stderr), (2, error))
        blocked.chmod(0o600)
        self.assertEqual(self.invoke("--files", "d"), b"d/sub/hit\n")

    @unittest.skipUnless(os.geteuid(), "root can search any directory")
    def test_every_mode_reports_an_ignore_file_out_of_reach(self):
        self.write("d/.git/info/exclude", b"private\n")
        self.write("d/private", b"x\n")
        self.write("d/sub/.ignore", b"*.log\n")
        self.write("d/sub/a.log", b"x\n")
        denied = ": " + os.strerror(errno.EACCES)
        modes = (("--files",), ("--files", "--sortr=path"), ("-d9", "x"), ("--json", "x"), ("--stats", "x"),
                 ("--sort=path", "x"), ("-q", "nope"))
        for name, mode, unread, calls in (("d/sub", 0o444, "d/sub/.ignore", modes[:2]),
                                          ("d/.git/info", 0o600, "d/.git/info/exclude", modes)):
            path = self.root / name
            path.chmod(mode)
            self.addCleanup(path.chmod, 0o755)
            for args in calls:
                with self.subTest(name=name, args=args):
                    run = subprocess.run([self.exe, *args, "d"], cwd=self.root,
                                         input=b"", capture_output=True, timeout=5)
                    self.assertEqual((run.returncode, run.stderr), (2, f"sgrep: {unread}{denied}\n".encode()))
            # The rule file and the other file of this folder each fail once.
            if name == "d/sub":
                for args in (("-d9",), ("--sortr=path",), ("--max-filesize=9", "--stats"), ("--json",)):
                    with self.subTest(name=name, args=args):
                        run = subprocess.run([self.exe, "--hidden", *args, "x", name], cwd=self.root,
                                             input=b"", capture_output=True, timeout=5)
                        self.assertEqual((run.returncode, sorted(run.stderr.decode().splitlines())),
                                         (2, [f"sgrep: d/sub/{leaf}{denied}" for leaf in (".ignore", "a.log")]))
            path.chmod(0o755)
        # The owner of a closed repository need not have any rules.
        (self.root / "d/.git").chmod(0)
        self.addCleanup((self.root / "d/.git").chmod, 0o755)
        self.assertEqual(self.invoke("--sort=path", "x", "d"), b"d/private:x\n")
        self.assertEqual(self.invoke("x", "d/sub", status=1), b"")

    @unittest.skipUnless(os.access("/proc/self/pagemap", os.R_OK), "needs Linux procfs")
    def test_a_file_without_an_end_is_an_error(self):
        # Its size is 0, but it covers the whole address space of this process.
        path = f"/proc/{os.getpid()}/pagemap"
        error = f"sgrep: {path}: {os.strerror(errno.EFBIG)}\n"
        for option in ("--no-mmap", "--mmap"):
            with self.subTest(option=option):
                run = subprocess.run([self.exe, option, "needle", path], capture_output=True, timeout=30,
                                     preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30)))
                self.assertEqual((run.returncode, run.stdout, run.stderr), (2, b"", error.encode()))

    def test_only_selected_files_can_fail_to_open(self):
        self.write("d/a.c", b"x\n")
        for name in ("d/b.txt", "d/no.c"):
            blocked = self.write(name, b"x\n")
            blocked.chmod(0)
            if os.access(blocked, os.R_OK):
                self.skipTest("this account can read files with mode 000")
        error = f"sgrep: d/no.c: {os.strerror(errno.EACCES)}\n".encode()
        for args in (("-tc",), ("-g", "*.[ch]"), ("-tc", "--max-depth=2"), ("-tc", "--sortr=path")):
            with self.subTest(args=args):
                run = subprocess.run([self.exe, *args, "x", "d"], cwd=self.root,
                                     input=b"", capture_output=True, timeout=5)
                self.assertEqual((run.returncode, run.stdout, run.stderr), (2, b"d/a.c:x\n", error))
                self.assertEqual(self.invoke(*args, "-g", "!no.c", "x", "d"), b"d/a.c:x\n")

    def test_input_errors(self):
        for args in ((), ("--bogus",), ("-m", "x", "test"), ("[",), ("--sort", "bogus", "x"),
                     ("literal", "missing"), ("--files", "missing"), ("--type-add", "empty:", "x"),
                     ("--files", "--type-add", "x"), ("--max-filesize", "3KiB", "x"),
                     ("--max-filesize", "18446744073709551615G", "x"), ("--engine", "fake", "x")):
            with self.subTest(args=args):
                self.assertEqual(self.invoke(*args, status=2), b"")


class MovedLogTests(AppTests):
    """A large file is read by a worker first. Here it moves away just after that."""

    name = "grep"

    @classmethod
    def translate(cls, compiler, source):
        first = b'#include "runtime.h"\n'
        code = super().translate(compiler, source)
        assert code.count(first) == 1
        # Workers use openat, so the second open is the one that follows them.
        return code.replace(first, first + b"""
#include <fcntl.h>
static void before_open(const char *path) {
    static int opened;
    if (!strcmp(path, "logs/app.log") && ++opened == 2) rename(path, "app.log.1");
}
#define open(path, ...) (before_open(path), open(path, __VA_ARGS__))
""")

    def test_a_large_file_that_moves_away_is_an_error(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ("logs", "kept"):
            (root / name).mkdir()
        log = root / "logs/app.log"
        log.write_bytes(b"needle\n")
        os.truncate(log, 64 << 20)
        os.link(log, root / "kept/app.log")
        error = f"sgrep: logs/app.log: {os.strerror(errno.ENOENT)}\n".encode()
        for args, count in (("-d1", b""), ("--sortr=path", b""), ("--stats", b"\n%d files searched\n"),
                            ("--json", b'"searches":%d,')):
            with self.subTest(args=args):
                def search(folder):
                    run = subprocess.run([self.exe, "-a", args, "needle", folder], cwd=root, capture_output=True,
                                         stdin=subprocess.DEVNULL, timeout=30)
                    return run.returncode, run.stdout, run.stderr
                status, out, err = search("kept")
                self.assertEqual((status, err), (0, b""))
                self.assertIn(count % 1 if count else b"kept/app.log:needle\n", out)
                status, out, err = search("logs")
                self.assertEqual((status, err), (2, error))
                if count:
                    self.assertIn(count % 0, out)
                else:
                    self.assertEqual(out, b"")
                (root / "app.log.1").rename(log)


class NarrowGrepTests(AppTests):
    """A 32-bit size cannot count these inputs. The search has to go on anyway."""

    name = "grep"
    cppflags = ("-m32",)

    @classmethod
    def setUpClass(cls):
        try:
            super().setUpClass()
        except subprocess.CalledProcessError as error:
            raise unittest.SkipTest("this C compiler cannot link a 32-bit program") from error

    def test_a_pipe_can_carry_more_than_4_gib(self):
        script = 'yes "$1" | head -c 4300M; echo needle'
        with subprocess.Popen(["sh", "-c", script, "sh", "x" * 4095], stdout=subprocess.PIPE) as pipe:
            run = subprocess.run([self.exe, "-n", "needle"], stdin=pipe.stdout, capture_output=True, timeout=300)
            pipe.stdout.close()
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, b"1100801:needle\n", b""))

    def test_totals_stop_at_the_largest_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "big").write_bytes(b"a" * (1 << 22))
            (root / "last").write_bytes(b"needle\n")
            run = subprocess.run([self.exe, "--stats", "needle", *["big"] * 1030, "last"], cwd=root,
                                 capture_output=True, timeout=300)
        self.assertEqual((run.returncode, run.stderr), (0, b""))
        self.assertTrue(run.stdout.startswith(b"last:needle\n"), run.stdout[:200])
        self.assertIn(b"\n4294967295 bytes searched\n", run.stdout)
