"""Offline checks for search event framing, byte accounting and statistics."""
import base64
import ctypes
import errno
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from tools.app_test import AppTests


class SearchReportTests(AppTests):
    name = "grep"

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def write(self, name, data):
        (self.root / os.fsdecode(name)).write_bytes(data)

    def invoke(self, *args, data=b"", status=0):
        result = subprocess.run([self.exe, *args], input=data, cwd=self.root, capture_output=True, timeout=10)
        if result.returncode == 2 and result.stderr == b"sgrep: PCRE2 unavailable\n":
            self.skipTest("PCRE2 unavailable")
        self.assertEqual(result.returncode, status, (args, result.stderr, result.stdout[:150]))
        self.assertEqual(result.stderr, b"")
        return result.stdout

    def check_elapsed(self, elapsed):
        self.assertIs(type(elapsed["secs"]), int)
        self.assertIs(type(elapsed["nanos"]), int)
        self.assertGreaterEqual(elapsed["secs"], 0)
        self.assertGreaterEqual(elapsed["nanos"], 0)
        self.assertLess(elapsed["nanos"], 1_000_000_000)
        self.assertRegex(elapsed["human"], r"^\d+\.\d{6}s$")
        self.assertAlmostEqual(float(elapsed["human"][:-1]),
                               elapsed["secs"] + elapsed["nanos"] / 1e9, delta=1e-6)

    def events(self, *args, data=b"", status=0):
        raw = self.invoke("--json", *args, data=data, status=status)
        self.assertTrue(raw.endswith(b"\n"))
        lines = raw.splitlines(keepends=True)
        docs = [json.loads(line) for line in lines]
        self.assertEqual(docs[-1]["type"], "summary")
        self.assertEqual(sum(doc["type"] == "summary" for doc in docs), 1)
        current = None
        size = total = 0
        for line, doc in zip(lines[:-1], docs[:-1]):
            kind, record = doc["type"], doc["data"]
            if kind == "begin":
                self.assertIsNone(current)
                current = record["path"]
                size = 0
            self.assertEqual(record["path"], current)
            if kind == "end":
                self.assertEqual(record["stats"]["bytes_printed"], size)
                self.check_elapsed(record["stats"]["elapsed"])
                total += size
                current = None
            else:
                self.assertIn(kind, ("begin", "match", "context"))
                size += len(line)
        self.assertIsNone(current)
        info = docs[-1]["data"]
        self.check_elapsed(info["stats"]["elapsed"])
        self.check_elapsed(info["elapsed_total"])
        self.assertEqual(info["stats"]["bytes_printed"], total)
        return docs[:-1], info["stats"]

    def stats(self, *args, data=b"", status=0):
        plain = self.invoke(*args, data=data, status=status)
        with_stats = self.invoke("--stats", *args, data=data, status=status)
        prefix, *tail = with_stats.rsplit(b"\n", 9)
        self.assertEqual(prefix, plain)
        self.assertEqual(len(tail), 9)
        self.assertEqual(tail[-1], b"")
        self.assertRegex(tail[6], rb"^\d+\.\d{6} seconds spent searching$")
        self.assertRegex(tail[7], rb"^\d+\.\d{6} seconds total$")
        names = [b"matches", b"matched lines", b"files contained matches", b"files searched",
                 b"bytes printed", b"bytes searched"]
        counts = []
        for row, label in zip(tail, names):
            number, _, name = row.partition(b" ")
            self.assertEqual(name, label)
            counts.append(int(number))
        self.assertEqual(counts[4], len(plain))
        return counts

    def test_offsets_include_utf8_and_final_unterminated_line(self):
        first = "🍐 pear pearø\n".encode()
        data = b"skip\n" + first + b"\npear"
        docs, stats = self.events("pear", data=data)
        self.assertEqual([d["type"] for d in docs], ["begin", "match", "match", "end"])
        self.assertEqual(docs[0]["data"]["path"], {"text": "<stdin>"})
        a, b = docs[1]["data"], docs[2]["data"]
        self.assertEqual((a["line_number"], a["absolute_offset"]), (2, 5))
        self.assertEqual(a["lines"], {"text": first.decode()})
        self.assertEqual(a["submatches"], [
            {"match": {"text": "pear"}, "start": 5, "end": 9},
            {"match": {"text": "pear"}, "start": 10, "end": 14},
        ])
        self.assertEqual((b["line_number"], b["absolute_offset"]), (4, 6 + len(first)))
        self.assertEqual(b["lines"], {"text": "pear"})
        self.assertIsNone(docs[3]["data"]["binary_offset"])
        self.assertEqual((stats["matched_lines"], stats["matches"], stats["bytes_searched"]),
                         (2, 3, len(data)))

    def test_mixed_files_count_empty_and_unmatched_inputs(self):
        self.write("empty", b"")
        self.write("none", b"otherwise")
        self.write('a"b', b"at at\n")
        self.write("other", b"at")
        paths = ("none", 'a"b', "empty", "other")
        docs, stats = self.events("at", *paths)
        self.assertEqual([d["data"]["path"]["text"] for d in docs if d["type"] == "begin"],
                         ['a"b', "other"])
        self.assertEqual((stats["searches"], stats["searches_with_match"]), (4, 2))
        self.assertEqual((stats["matched_lines"], stats["matches"], stats["bytes_searched"]), (2, 3, 17))
        self.assertEqual(self.stats("-nH", "at", *paths)[:4], [3, 2, 2, 4])

    def test_empty_or_no_match_still_has_summary(self):
        for data in (b"", b"dry\nwell"):
            docs, stats = self.events("water", data=data, status=1)
            self.assertEqual(docs, [])
            self.assertEqual((stats["searches"], stats["searches_with_match"]), (1, 0))
            self.assertEqual((stats["matched_lines"], stats["matches"], stats["bytes_searched"]),
                             (0, 0, len(data)))
            self.assertEqual(self.stats("water", data=data, status=1), [0, 0, 0, 1, 0, len(data)])

    def test_invalid_utf8_is_base64_per_field(self):
        path = ("sample-漢".encode() if sys.platform == "darwin" else b"sample-\xfe")
        data = b"skip\nbad \xff flag\x83\n"
        self.write(path, data)
        docs, _ = self.events("flag", path)
        hit = docs[1]["data"]
        expected = {"text": path.decode()} if sys.platform == "darwin" else {"bytes": base64.b64encode(path).decode()}
        self.assertEqual(hit["path"], expected)
        self.assertEqual(hit["lines"], {"bytes": base64.b64encode(data[5:]).decode()})
        self.assertEqual(hit["submatches"], [{"match": {"text": "flag"}, "start": 6, "end": 10}])

    def test_context_is_in_order_and_nonoverlapping(self):
        data = b"discard\nbefore\nhit\nbetween\nhit hit\nafter\ndiscard\n"
        docs, stats = self.events("-C1", "hit", data=data)
        rows = docs[1:-1]
        self.assertEqual([d["type"] for d in rows], ["context", "match", "context", "match", "context"])
        self.assertEqual([d["data"]["line_number"] for d in rows], [2, 3, 4, 5, 6])
        self.assertTrue(all(not d["data"]["submatches"] for d in rows[::2]))
        self.assertEqual((stats["matches"], stats["matched_lines"]), (3, 2))
        self.assertEqual(self.stats("-C1", "-n", "hit", data=data)[:4], [3, 2, 1, 1])

    def test_inverted_records_keep_offsets(self):
        data = b"ban\nsafe\nban twice ban\nfine"
        docs, stats = self.events("-v", "ban", data=data)
        self.assertEqual([d["data"]["line_number"] for d in docs[1:-1]], [2, 4])
        self.assertEqual([d["data"]["absolute_offset"] for d in docs[1:-1]], [4, 23])
        self.assertTrue(all(not d["data"]["submatches"] for d in docs[1:-1]))
        self.assertEqual(stats["matched_lines"], 2)

    def test_crlf_and_zero_width_matches(self):
        docs, _ = self.events("--crlf", "fold$", data=b"fold\r\nunfold\r\n")
        self.assertEqual([d["data"]["lines"]["text"] for d in docs[1:-1]], ["fold\r\n", "unfold\r\n"])
        self.assertEqual(docs[2]["data"]["absolute_offset"], 6)
        self.assertEqual(docs[2]["data"]["submatches"][0]["end"], 6)
        docs, _ = self.events("^", data=b"x\n\ny")
        self.assertEqual([d["data"]["line_number"] for d in docs[1:-1]], [1, 2, 3])
        for doc in docs[1:-1]:
            self.assertEqual(doc["data"]["submatches"], [{"match": {"text": ""}, "start": 0, "end": 0}])

    def test_plain_prefix_counts_the_renderer_output(self):
        data = b"one 23\nskip\none 45 one 9"
        self.assertEqual(self.stats("-n", "-bo", "one", data=data)[:4], [3, 2, 1, 1])
        self.assertEqual(self.stats("-r", "number=$1", "one ([0-9]+)", data=data)[:4], [3, 2, 1, 1])
        self.assertEqual(self.stats("-n", "--heading", "-H", "one", data=data)[-1], len(data))

    def test_explicit_line_number_suppression_and_replacements(self):
        docs, stats = self.events("-N", "-o", "-r", r"user=$1", r"id=([0-9]+)",
                                  data=b"id=15 + id=7\n")
        hit = docs[1]["data"]
        self.assertIsNone(hit["line_number"])
        self.assertEqual(hit["lines"], {"text": "id=15 + id=7\n"})
        self.assertEqual(hit["submatches"], [
            {"match": {"text": "id=15"}, "start": 0, "end": 5, "replacement": {"text": "user=15"}},
            {"match": {"text": "id=7"}, "start": 8, "end": 12, "replacement": {"text": "user=7"}},
        ])
        self.assertEqual((stats["matched_lines"], stats["matches"]), (1, 2))

    def test_inverted_context_reports_excluded_hits_separately(self):
        docs, stats = self.events("-vB1", "dark", data=b"dark dark\nlight\ndark\nlit\n")
        self.assertEqual([d["type"] for d in docs[1:-1]], ["context", "match", "context", "match"])
        self.assertEqual([len(d["data"]["submatches"]) for d in docs[1:-1]], [2, 0, 1, 0])
        self.assertEqual((stats["matched_lines"], stats["matches"]), (2, 0))

    def test_limit_includes_context_bytes_in_output(self):
        data = b"left\nred red\nright\nlast\n"
        docs, info = self.events("-m1", "-C1", "red", data=data)
        self.assertEqual([d["type"] for d in docs[1:-1]], ["context", "match", "context"])
        self.assertEqual((info["matches"], info["matched_lines"], info["bytes_searched"]), (2, 1, 13))
        self.assertEqual(self.stats("-m1", "-C1", "red", data=data), [2, 1, 1, 1, 19, 13])

    def test_passthru_without_hits_still_frames_context(self):
        docs, info = self.events("--passthru", "missing", data=b"day\nnight", status=1)
        self.assertEqual([d["type"] for d in docs], ["begin", "context", "context", "end"])
        self.assertEqual((info["searches"], info["searches_with_match"]), (1, 0))
        end = docs[-1]["data"]["stats"]
        self.assertEqual((end["searches"], end["searches_with_match"], end["matched_lines"]), (1, 0, 0))
        docs, info = self.events("--passthru", "day", data=b"day\nnight")
        self.assertEqual((docs[-1]["data"]["stats"]["searches_with_match"], info["searches_with_match"]), (1, 1))

    def test_binary_offsets_and_null_records(self):
        data = b"bad\x00yea\nyea\n"
        docs, info = self.events("yea", data=data)
        self.assertEqual(docs[-1]["data"]["binary_offset"], 3)
        self.assertEqual(docs[1]["data"]["lines"], {"text": "bad\x00yea\n"})
        self.assertEqual((info["bytes_searched"], info["matched_lines"]), (3, 2))
        docs, info = self.events("-a", "yea", data=data)
        self.assertIsNone(docs[-1]["data"]["binary_offset"])
        self.assertEqual(info["bytes_searched"], len(data))
        docs, info = self.events("--null-data", "yea", data=b"line\nyea\x00yea")
        self.assertEqual([d["data"]["lines"]["text"] for d in docs[1:-1]], ["line\nyea\0", "yea"])
        self.assertEqual(docs[2]["data"]["absolute_offset"], 9)
        self.assertEqual(info["matches"], 2)

    def test_multiline_spans_start_at_the_first_matching_line(self):
        data = b"skip\nbefore ax\nbz after\nnone\n"
        args = ("-U", r"ax\nbz")
        docs, stats = self.events(*args, data=data)
        self.assertEqual([d["type"] for d in docs], ["begin", "match", "end"])
        self.assertEqual(docs[1]["data"]["lines"]["text"], "before ax\nbz after\n")
        self.assertEqual(docs[1]["data"]["absolute_offset"], 5)
        self.assertEqual(docs[1]["data"]["line_number"], 2)
        self.assertEqual(docs[1]["data"]["submatches"],
                         [{"match": {"text": "ax\nbz"}, "start": 7, "end": 12}])
        self.assertEqual((stats["matched_lines"], stats["matches"]), (2, 1))
        self.assertEqual(self.stats(*args, data=data)[:4], [1, 2, 1, 1])

    def test_multiline_reports_lines_selected_by_an_empty_match(self):
        data = b"a\n\n\n\nb\n\n\nc\n"
        docs, stats = self.events("-U", r"^\s*$", data=data)
        rows = [doc["data"] for doc in docs[1:-1]]
        self.assertEqual([(row["line_number"], row["absolute_offset"], row["lines"]["text"], len(row["submatches"]))
                          for row in rows], [(2, 2, "\n\n", 1), (4, 4, "\n", 0), (6, 7, "\n", 1), (7, 8, "\n", 0)])
        self.assertEqual((stats["matched_lines"], stats["matches"]), (5, 2))
        self.assertEqual(self.stats("-U", r"^\s*$", data=data)[:2], [2, 5])
        docs, stats = self.events("-Um2", r"^\s*$", data=data)
        self.assertEqual((len(docs), stats["matched_lines"], stats["matches"]), (4, 3, 1))
        docs, stats = self.events("-U", r"^\s*", data=data)
        self.assertEqual([(doc["data"]["line_number"], len(doc["data"]["submatches"])) for doc in docs[1:-1]],
                         [(1, 1), (2, 1), (5, 0), (6, 1), (8, 0)])
        self.assertEqual((stats["matched_lines"], stats["matches"]), (8, 3))
        # A match later on such a line is reported as usual.
        docs, stats = self.events("-U", r"^\s*|b", data=b"a\n\nxb\n")
        self.assertEqual(docs[3]["data"]["submatches"], [{"match": {"text": "b"}, "start": 1, "end": 2}])
        self.assertEqual((stats["matched_lines"], stats["matches"]), (3, 3))
        docs, stats = self.events("-Uv", r"^\s*$", data=data)
        self.assertEqual([doc["data"]["line_number"] for doc in docs[1:-1]], [1, 5, 8])
        self.assertEqual((stats["matched_lines"], stats["matches"]), (3, 0))

    def test_multiline_limit_reports_every_match_on_its_last_line(self):
        for limit, rows in ((1, [2]), (2, [2]), (3, [2, 2]), (5, [2, 2, 1])):
            with self.subTest(limit=limit):
                docs, stats = self.events("-U", f"-m{limit}", r"foo\s?", data=b"foo foo\n\nfoo foo\n\nfoo\n")
                self.assertEqual([len(doc["data"]["submatches"]) for doc in docs[1:-1]], rows)
                self.assertEqual((stats["matched_lines"], stats["matches"]), (len(rows), sum(rows)))
        # A match that goes on past the last selected line stays out.
        docs, stats = self.events("-Um1", r"cat\nmouse", data=b"x cat\nmouse cat\nmouse!\n")
        self.assertEqual((docs[1]["data"]["lines"]["text"], stats["matches"]), ("x cat\nmouse cat\n", 1))
        docs, stats = self.events("-Um1", "-A1", r"foo\s?", data=b"foo foo\nbar\n")
        self.assertEqual([doc["type"] for doc in docs], ["begin", "match", "context", "end"])

    def test_multiline_reports_an_unterminated_line_selected_at_its_end(self):
        for args, rows, counts in (((r"\s*$",), [(1, "a\n", 1), (2, "b", 0)], (2, 1)),
                                   ((r"\s*\z",), [(2, "b", 0)], (1, 0)), ((r"\z",), [(2, "b", 0)], (1, 0)),
                                   (("-v", r"\s*\z"), [(1, "a\n", 0)], (1, 0))):
            with self.subTest(args=args):
                docs, stats = self.events("-U", *args, data=b"a\nb")
                self.assertEqual([(doc["data"]["line_number"], doc["data"]["lines"]["text"],
                                   len(doc["data"]["submatches"])) for doc in docs[1:-1]], rows)
                self.assertEqual((stats["matched_lines"], stats["matches"]), counts)
        self.assertEqual(self.events("-Uv", r"\s*$", data=b"a\nb", status=1)[0], [])

    def test_summary_only_modes_count_all_inputs(self):
        self.write("left", b"x x\n")
        self.write("right", b"x")
        docs, stats = self.events("-q", "x", "left", "right")
        self.assertEqual(docs, [])
        self.assertEqual((stats["searches"], stats["searches_with_match"]), (2, 2))
        self.assertEqual((stats["matched_lines"], stats["matches"], stats["bytes_printed"]), (2, 3, 0))
        self.assertEqual(self.stats("-q", "x", "left", "right"), [3, 2, 2, 2, 0, 5])
        raw = self.invoke("--stats", "-c", "x", "left")
        self.assertTrue(raw.startswith(b"1\n\n2 matches\n1 matched lines\n"))
        self.assertIn(b"\n0 bytes printed\n4 bytes searched\n", raw)

    def test_zero_limit_emits_no_report(self):
        for opt in ("--json", "--stats"):
            self.assertEqual(self.invoke(opt, "-m0", "x", data=b"x", status=1), b"")

    def test_binary_match_limit_uses_the_last_reported_offset(self):
        src = b"ok\nprefix\0ok\n"
        docs, stats = self.events("-m1", "-A1", "ok", data=src)
        self.assertEqual(stats["matched_lines"], 2)
        self.assertEqual(stats["bytes_searched"], len(src))
        self.assertEqual(docs[-1]["data"]["binary_offset"], 9)

    def test_color_sequences_are_part_of_the_written_bytes(self):
        self.assertEqual(self.stats("--color", "always", "ok", data=b"ok\n")[:2], [1, 1])

    def test_multiline_inverted_context_is_physical_lines(self):
        data = b"visible\nhide\nblock\nshown\n"
        docs, stats = self.events("-U", "-v", "-C1", r"hide\nblock", data=data)
        self.assertEqual([doc["type"] for doc in docs[1:-1]], ["match", "context", "context", "match"])
        self.assertEqual([doc["data"]["line_number"] for doc in docs[1:-1]], [1, 2, 3, 4])
        self.assertEqual((stats["matched_lines"], stats["matches"]), (2, 0))

    def test_byte_order_mark_removed_once(self):
        data = b"\xef\xbb\xbf\xef\xbb\xbfhit\n"
        docs, stats = self.events("hit", data=data)
        self.assertEqual(docs[1]["data"]["submatches"][0]["start"], 3)
        self.assertEqual(stats["bytes_searched"], len(data) - 3)


class SlowDiskTests(AppTests):
    """Every read seems to wait, so workers read the rest of a tree ahead of the search."""

    name = "grep"

    @classmethod
    def translate(cls, compiler, source):
        code = super().translate(compiler, source)
        clock = b"static unsigned long slow_clock(void) { static unsigned long ms; return ms += 2; }\n"
        return clock + code.replace(b"sl_monotonic_ms()", b"slow_clock()")

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        kinds = [b"x\npear\ny\n", b"none\n", b"pear\r\nno pear", b"\xef\xbb\xbfpear\n", b"pear\n\0pear\n", b"",
                 "pear\n".encode("utf-16"), b"\xff pear\n"]
        for i in range(9):
            (self.root / str(i)).mkdir()
        for i in range(400):
            (self.root / f"{i % 9}/{i:03}").write_bytes(kinds[i % 8])
        (self.root / "0/large").write_bytes(b"pear\n" + b"x" * (1 << 21))
        (self.root / "1/.ignore").write_bytes(b"3*\n")
        (self.root / "2/link").symlink_to("missing")
        if os.path.exists("/proc/self/pagemap"):
            (self.root / "5/endless").symlink_to("/proc/self/pagemap")
        (self.root / "6/.ignore").write_bytes(b"*\n")
        for name, mode in (("1/010", 0o600), ("4/202", 0o600), ("3", 0o700), ("6/.ignore", 0o600)):
            (self.root / name).chmod(0)
            self.addCleanup((self.root / name).chmod, mode)

    def invoke(self, *args):
        run = subprocess.run([self.exe, *args], cwd=self.root, capture_output=True, timeout=20)
        times = rb'"(secs|nanos|human)":("[^"]+"|\d+)|\n[0-9.]+ seconds'
        return run.returncode, re.sub(times, b"", run.stdout), run.stderr

    def watch(self, path):
        """The names of the files opened in a directory from now on, in one string per read."""
        libc = ctypes.CDLL(None)
        watch = libc.inotify_init1(os.O_NONBLOCK)
        self.addCleanup(os.close, watch)
        libc.inotify_add_watch(watch, os.fsencode(path), 0x20)  # IN_OPEN
        return watch

    def test_results_match_a_search_of_one_file_at_a_time(self):
        for args in ((), ("-C1",), ("-q",), ("-c",), ("-l", "-L"), ("--files-without-match",), ("--heading", "-n"),
                     ("--heading", "--passthru"), ("-m1", "-A1"), ("--binary",), ("--max-depth", "1"),
                     ("--max-filesize", "9"), ("-g", "!*7"), ("--no-messages",)):
            for order in (("--json", "--sort"), ("--stats", "--sortr"), ("--sortr",)):
                with self.subTest(args=args, order=order):
                    search = (*args, *order, "path", "pear", "0", ".")
                    self.assertEqual(self.invoke(*search), self.invoke("-j1", *search))

    @unittest.skipUnless(sys.platform == "linux", "watches files on Linux only")
    def test_only_small_selected_files_are_read_twice(self):
        watch = self.watch(self.root / "0")
        # The workers do not know the last two options, so nothing is read ahead there.
        for args, times in (((), (2, 1)), (("-j1",), (1, 1)), (("-g", "!009"), (0, 1)),
                            (("--max-filesize", "4"), (0, 0)),
                            (("-g", "!0/009"), (0, 1)), (("--no-require-git",), (1, 1))):
            # The search leaves out the file that receives its output, so only this test opens it.
            with self.subTest(args=args), open(self.root / "0/log", "wb") as log:
                subprocess.run([self.exe, "--sortr", "path", *args, "pear", "."], cwd=self.root,
                               stdout=log, stderr=subprocess.DEVNULL, timeout=20)
                opened = os.read(watch, 1 << 16)
                self.assertEqual([opened.count(name) for name in (b"009\0", b"large\0", b"log\0")], [*times, 1])

    def test_every_failure_is_named_once(self):
        if os.access(self.root / "1/010", os.R_OK):
            self.skipTest("this account can read files with mode 000")
        errors = [f"sgrep: ./{name}: {os.strerror(errno.EACCES)}" for name in ("1/010", "3", "4/202", "6/.ignore")]
        modes = (("--json",), ("--stats", "--sort", "path"), ("--sortr", "path"), ("-d2",))
        for args in (*modes, *(("--hidden", *args) for args in modes)):
            with self.subTest(args=args):
                status, _, shown = self.invoke(*args, "pear", ".")
                self.assertEqual((status, sorted(shown.decode().splitlines())), (2, errors))

    @unittest.skipUnless(sys.platform == "linux", "watches files on Linux only")
    def test_a_listed_file_can_become_a_pipe_before_or_after_it_is_read_ahead(self):
        # The output of the long file fills the pipe, so the search waits while its last file changes.
        for args in (("--sort=path", "-d3"), ("--sort=path", "--stats"), ("--sortr=path",)):
            for place in (0, 20):
                with self.subTest(args=args, place=place), tempfile.TemporaryDirectory(dir=self.root) as tmp:
                    names = sorted((f"{i:02}" for i in range(99)), reverse="--sortr=path" in args)
                    for i, name in enumerate(names):
                        Path(tmp, name).write_bytes(b"pear\n" * (300000 if i == place else 1))
                    watch = self.watch(tmp)
                    with subprocess.Popen([self.exe, *args, "pear", "."], cwd=tmp, bufsize=0,
                                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as run:
                        head = b""
                        while names[place].encode() not in head:
                            head += run.stdout.read(1) or self.fail(run.stderr.read())
                        self.assertEqual(os.read(watch, 1 << 16).count(names[-1].encode() + b"\0"), place // 20)
                        os.mkfifo(f"{tmp}/pipe")
                        os.rename(f"{tmp}/pipe", f"{tmp}/{names[-1]}")
                        try:
                            out, err = run.communicate(timeout=10)
                        except subprocess.TimeoutExpired:
                            run.kill()
                            raise
                    self.assertEqual((run.returncode, err),
                                     (2, f"sgrep: ./{names[-1]}: {os.strerror(errno.EINVAL)}\n".encode()))
                    self.assertEqual((head + out).count(b":pear\n"), 300097)
