"""Exercise the native streaming parser and every command without xsv."""
import collections
import csv
import io
import os
from pathlib import Path
import random
import select
import subprocess
import tempfile

from tools.app_test import AppTests


def encode(rows):
    f = io.StringIO(newline="")
    csv.writer(f).writerows(rows)
    return f.getvalue().encode()


def decode(data):
    return list(csv.reader(io.StringIO(data.decode(), newline=""), strict=True))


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
