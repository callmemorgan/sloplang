"""Exercise the native streaming parser and every command without xsv."""
import collections
import contextlib
import csv
import fcntl
import io
import os
from pathlib import Path
import random
import select
import subprocess
import tempfile
import termios
import time

from tools.app_test import AppTests
from tools.test_tree_library import narrow_compiler


def encode(rows):
    f = io.StringIO(newline="")
    csv.writer(f).writerows(rows)
    return f.getvalue().encode()


def decode(data):
    return list(csv.reader(io.StringIO(data.decode(), newline=""), strict=True))


def read_slowly(data, delim=44):
    """Read one byte at a time. Return the records and the first problem, if any."""
    rows, row, cell = [], [], bytearray()
    state = "start"  # Or "plain", "quoted" and "closed", which follows a closing quote.
    for c in data:
        if state == "quoted":
            if c == 34:
                state = "closed"
            else:
                cell.append(c)
        elif c == 34:
            if state == "plain":
                return rows, b"quote in unquoted field"
            if state == "closed":
                cell.append(c)
            state = "quoted"
        elif c == delim or c in b"\r\n":
            if c == delim or row or cell or state != "start":
                row.append(bytes(cell))
                cell.clear()
            if c != delim and row:
                rows.append(row)
                if len(row) != len(rows[0]):
                    return rows[:-1], b"expected"
                row = []
            state = "start"
        elif state == "closed":
            return rows, b"unexpected byte after closing quote"
        else:
            cell.append(c)
            state = "plain"
    if state == "quoted":
        return rows, b"unterminated quoted field"
    if row or cell or state != "start":
        rows.append([*row, bytes(cell)])
        if len(rows[-1]) != len(rows[0]):
            return rows[:-1], b"expected"
    return rows, None


class CsvTests(AppTests):
    name = "csv"

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def invoke(self, *args, data=b"", error=None, partial=b""):
        p = subprocess.run([self.exe, *args], cwd=self.root, input=data,
                           capture_output=True, timeout=15)
        if error is None:
            self.assertEqual((p.returncode, p.stderr), (0, b""), args)
            return p.stdout
        self.assertEqual((p.returncode, p.stdout), (2, partial), args)
        self.assertTrue(p.stderr.startswith(b"scsv: ") or p.stderr.startswith(b"usage:"), p.stderr)
        self.assertIn(error, p.stderr)
        self.assertNotIn(b"Slop runtime error", p.stderr)

    def in_two_reads(self, args, first, rest):
        with subprocess.Popen([self.exe, *args], bufsize=0, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
            try:
                # The program can stop at a problem in the first part.
                with contextlib.suppress(BrokenPipeError):
                    p.stdin.write(first)
                end = time.monotonic() + 5
                while first and p.poll() is None and time.monotonic() < end:
                    # Once the pipe is empty, the program has read the first part.
                    if fcntl.ioctl(p.stdin, termios.FIONREAD, bytes(4)) == bytes(4):
                        break
                out, err = p.communicate(rest, timeout=15)
                return p.returncode, out, err
            finally:
                if p.poll() is None:
                    p.kill()

    def test_count_headers_and_bom(self):
        data = b'\xef\xbb\xbfid,"last, first",title\r\n1,x,"a\nb"\n\r2,,3\r3,,"""hello"""'
        self.assertEqual(self.invoke("count", data=data), b"3\n")
        self.assertEqual(self.invoke("count", "-n", "-", data=data), b"4\n")
        self.assertEqual(self.invoke("headers", data=data), b"1   id\n2   last, first\n3   title\n")
        self.assertEqual(self.invoke("headers", "-j", data=data), b"id\nlast, first\ntitle\n")
        for s in (b"", b"\n\r\n\r", b"\xef\xbb\xbf", b"a,b\n"):
            self.assertEqual(self.invoke("count", data=s), b"0\n")
        self.assertEqual(self.invoke("count", "-n", data=b'\n""\r\nx\n\n'), b"2\n")
        self.assertEqual(self.invoke("select", "1", data=b'a\n""\nx\n'), b'a\n""\nx\n')

    def test_bom_in_two_reads(self):
        for first, rest in ((b"\xef", b"\xbb\xbfa\n"), (b"\xef\xbb\xbf", b"a\n")):
            with self.subTest(first=first):
                self.assertEqual(self.in_two_reads(["count", "-n"], first, rest), (0, b"1\n", b""))
                self.assertEqual(self.in_two_reads(["headers", "-j"], first, rest), (0, b"a\n", b""))

    def test_selection_order_ranges_names_and_raw_bytes(self):
        data = b'k,tag,"a,b","a""b",x,5\n1,2,3,4,\xff\x00,6'
        for spec, expected in (
                ("2-1,tag,5-", b"tag,k,tag,x,5\n2,1,2,\xff\x00,6\n"),
                ("-2", b"k,tag\n1,2\n"), ("!tag,3-5", b"k,5\n1,6\n"),
                ('"5","a,b","a""b"', b'5,"a,b","a""b"\n6,3,4\n'),
                ("1,1", b"k,k\n1,1\n")):
            self.assertEqual(self.invoke("select", spec, data=data), expected)
        self.assertEqual(self.invoke("select", '""', data=b",b\nx,y\n"), b'""\nx\n')
        self.assertEqual(self.invoke("select", "2", data=b"a,a\nx,y"), b"a\ny\n")
        self.invoke("select", "a", data=b"a,a\nx,y", error=b"ambiguous column")
        self.invoke("select", "-n", "a", data=data, error=b"unknown column")

    def test_delimiters_and_dash_paths(self):
        data = b'who\twhen\twhat\n"a;b"\t"then"\t"very\tlong"\n'
        (self.root / "-data").write_bytes(data)
        self.assertEqual(self.invoke("select", r"-d\t", "-D;", "who,what", "--", "-data"),
                         b'who;what\n"a;b";very\tlong\n')
        self.assertEqual(self.invoke("select", "--delimiter=\\t", "--output-delimiter=\\t",
                                     "3-", data=data), b'what\n"very\tlong"\n')

    def test_block_boundaries_and_unterminated_final_record(self):
        for offset in (65535, 65536, 65537, 131071):
            for end in (b'""b"\r\n', b'\r\nb",x\r\n', b'",x\r\n', b'"\r\n'):
                prefix = b'id,v,z\n1,"' if end.endswith(b',x\r\n') else b'id,v\n1,"'
                data = prefix + b"x" * (offset - len(prefix)) + end
                data += b"2,last" + (b",a" if b",z" in prefix else b"")
                expected = [[v, i] for i, v, *_ in decode(data)]
                with self.subTest(offset=offset, end=end):
                    self.assertEqual(decode(self.invoke("select", "v,id", data=data)), expected)
        for pad in (65534, 65535):
            data = b"x" * pad + b"\r\nnext"
            self.assertEqual(self.invoke("count", "-n", data=data), b"2\n")

    def test_against_a_reader_that_takes_one_byte_at_a_time(self):
        # The program compares 64 bytes at once. Put the bytes that matter around each border.
        rng = random.Random(64)
        parts = [b'"', b'"', b",", b",", b"\n", b"\r", b"\r\n", b"x", b'""', b'"a,b"', b'"\n"', b"\x00", b"\xa2", b"\x8a"]
        for case in range(600):
            border = rng.choice((64, 64, 128, 192, 65536))
            head = rng.choice((b"", b"x,y\n", b'"q",', b'"'))
            data = head + b"x" * (border - len(head) - rng.randrange(8))
            data += b"".join(rng.choices(parts, k=rng.randrange(1, 9)))
            if rng.random() < .5:
                data += rng.choice((b"x", b"x,y\n", b'"')) * rng.randrange(1, 70)
            rows, problem = read_slowly(data)
            cut = 0
            if case % 2:  # End the first read after a byte that matters.
                cut = rng.choice([i for i, c in enumerate(data, 1) if c in b'",\r\n'] or [border])
            with self.subTest(case=case, data=data[-160:], cut=cut):
                # Rows in front of a problem still arrive.
                code, out, err = self.in_two_reads(["select", "-n", "1-"], data[:cut], data[cut:])
                self.assertEqual((code, read_slowly(out)), (2 if problem else 0, (rows, None)), err)
                message = b"record %d: %s" % (len(rows) + 1, problem or b"")
                self.assertIn(message if problem else b"", err)
                code, out, err = self.in_two_reads(["headers", "-j"], data[:cut], data[cut:])
                if rows or not problem:
                    self.assertEqual((code, out, err), (0, b"".join(cell + b"\n" for row in rows[:1] for cell in row), b""))
                else:
                    self.assertEqual((code, out), (2, b""))
                    self.assertIn(message, err)
                if not problem:
                    self.assertEqual(self.invoke("count", "-n", data=data), b"%d\n" % len(rows))

    def test_jumping_between_quoted_fields_across_reads(self):
        first = b'"' + b'q' * 100 + b'""tail"'
        second = b'"' + b'x,' * 65 + b'\r\ny"'
        row = first + b',' + second + b',end\r\n'
        # A read can end on either side of an escaped quote, the delimiter
        # between quoted fields, the following plain field or a line end.
        for i, byte in enumerate(row):
            if byte not in b'"\r\n' and row[i-1] != 34:
                continue
            for cut in (i, i+1):
                with self.subTest(cut=cut):
                    code, out, err = self.in_two_reads(["select", "-n", "1-"], row[:cut], row[cut:])
                    self.assertEqual((code, read_slowly(out), err), (0, read_slowly(row), b""))
        # A run of line ends still has to finish the pending record.
        result = self.in_two_reads(["select", "-n", "1-"], b'first', b'\n' * 128 + b'last')
        self.assertEqual(result, (0, b"first\nlast\n", b""))

    def test_64_bytes_can_hold_nothing_but_field_ends(self):
        for n in (63, 64, 65, 200):
            for before in (0, 1, 40):
                data = b"\n" * before + b"," * n + b"\n" * n + b"a" + b"," * n + b"\r" * n + b"\n"
                with self.subTest(n=n, before=before):
                    got = self.invoke("select", "-n", "1-", data=data)
                    self.assertEqual(got, b"," * n + b"\na" + b"," * n + b"\n")

    def test_pipe_returns_complete_records_before_eof(self):
        with subprocess.Popen([self.exe, "select", "2"], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
            try:
                for part, expected in ((b'\xef', None), (b'\xbb\xbfid,key\n1,"hello\n', b"key\n"),
                                       (b'world"\r', b'"hello\nworld"\n'), (b'\n2,last\n', b"last\n")):
                    p.stdin.write(part)
                    p.stdin.flush()
                    if expected:
                        self.assertTrue(select.select([p.stdout], [], [], 3)[0])
                        self.assertEqual(os.read(p.stdout.fileno(), 128), expected)
                self.assertEqual(p.communicate(timeout=5), (b"", b""))
                self.assertEqual(p.returncode, 0)
            finally:
                if p.poll() is None:
                    p.kill()

    def test_random_records_and_counts_against_python(self):
        rng = random.Random(8)
        values = ["", " ", 'a,b', 'a"b', '""\n', "αβ", "🦊", "\x00", "z", "a\rb", "x\r\ny"]
        rows = [[str(i), rng.choice(values), rng.choice(values)] for i in range(12000)]
        data = encode([["id", "b", "a"], *rows])
        self.assertEqual(decode(self.invoke("select", "a,b", data=data)),
                         [["a", "b"], *[[a, b] for _, b, a in rows]])
        result = decode(self.invoke("frequency", "-s", "a,b", data=data))
        want = [["field", "value", "count"]]
        for field, k in (("a", 2), ("b", 1)):
            counts = collections.Counter(row[k] for row in rows)
            for value in sorted(counts, key=lambda a: (-counts[a], a)):
                want.append([field, value, str(counts[value])])
        self.assertEqual(result, want)

    def test_frequency_options(self):
        data = b"a;1\nb;3\na;2\n;1\n"
        self.assertEqual(self.invoke("freq", "-n", "-d;", "-D;", "--no-nulls", "-l1", data=data),
                         b"field;value;count\n1;a;2\n2;1;2\n")
        self.assertEqual(self.invoke("frequency", "-n", "-d;", "-s1", "-a", "--limit=0", data=data),
                         b"field,value,count\n1,,1\n1,b,1\n1,a,2\n")
        self.assertEqual(self.invoke("frequency", data=b"id\n"), b"field,value,count\n")

    def test_join_both_input_orders_and_duplicate_keys(self):
        left = b"id,amount\n1,7\n1,9\n2,0\n,5\n"
        right = b'key,name\n1,A\n,none\n3,C\n1,"B,C"\n'
        (self.root / "a").write_bytes(left)
        (self.root / "b").write_bytes(right)
        joined = (b'id,amount,key,name\n1,7,1,A\n1,7,1,"B,C"\n1,9,1,A\n1,9,1,"B,C"\n')
        self.assertEqual(self.invoke("join", "id", "-", "key", "b", data=left), joined)
        self.assertEqual(self.invoke("join", "--left", "id", "a", "key", "b"),
                         joined + b"2,0,,\n,5,,\n")
        self.assertEqual(self.invoke("join", "--nulls", "id", "a", "key", "-", data=right),
                         joined + b",5,,none\n")
        self.invoke("join", "id", "-", "key", "-", error=b"one join input")
        self.invoke("join", "id", "a", "key,name", "b", error=b"differ in width")

    def test_join_composite_keys_and_no_headers(self):
        left = [['a,b', 'c'], ['a', 'b,c'], ['ab', 'c'], ['a', 'bc'], ['a', 'bc\n']]
        right = [[y, x, str(i)] for i, (x, y) in enumerate(left)]
        (self.root / "b").write_bytes(encode(right))
        actual = self.invoke("join", "-n", "1,2", "-", "2,1", "b", data=encode(left))
        self.assertEqual(decode(actual), [a + b for a, b in zip(left, right)])
        (self.root / "b").write_bytes(b"id,name\n")
        self.assertEqual(self.invoke("join", "--left", "id", "-", "id", "b", data=b"id,x\n7,a"),
                         b"id,x,id,name\n7,a,,\n")

    def test_errors_keep_completed_records_and_locate_logical_row(self):
        for tail, detail in ((b'a,"open', b"unterminated"), (b'a,b"', b"quote in unquoted"),
                             (b'a,"b"x', b"unexpected byte after closing quote"), (b"a", b"expected 2 fields")):
            data = b'h,k\n"a\nb",c\n' + tail
            self.invoke("select", "k", data=data, error=b"record 3: " + detail, partial=b"k\nc\n")
            self.invoke("count", data=data, error=b"record 3: " + detail)
        self.invoke("count", "missing", error=b"missing")
        self.invoke("count", ".", error=b"scsv: .:")
        for col in ("0", "3", "2-3", "9" * 100, "foo", "2,", ",2", '""x', '"', '"a""', "!1-2"):
            self.invoke("select", col, data=b"a,b\n", error=b"record 1")

    def test_usage(self):
        for args in [(), ("bad",), ("count", "--bad"), ("count", "x", "y"), ("select",),
                     ("count", "-d", "xx"), ("count", "-d", '"'), ("count", "-d", ""),
                     ("count", "-d", ";", "-d", ","), ("frequency", "-l", "9"*42),
                     ("frequency", "-l"), ("headers", "-n"), ("join", "a")]:
            self.invoke(*args, error=b"")
        self.assertIn(b"usage:", self.invoke("--help"))
        self.assertIn(b"scsv", self.invoke("--version"))


class NarrowCsvTests(CsvTests):
    """The reader works with 64-bit numbers. That has to fit a program with a 32-bit usize too."""

    cppflags = ("-m32",)

    @classmethod
    def setUpClass(cls):
        narrow_compiler()
        super().setUpClass()
