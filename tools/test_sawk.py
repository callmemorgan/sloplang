"""Exercise the Slop AWK subset without a host awk or downloaded executable."""

import math
import os
from pathlib import Path
import random
import re
import select
import subprocess
import tempfile
import unittest

from tools.app_test import AppTests


# The sign of infinity minus infinity depends on the processor.
# So does whether arithmetic keeps the sign of a NaN. RISC-V drops it.
NAN = b"-nan" if math.copysign(1, math.inf - math.inf) < 0 else b"+nan"
NEGATIVE_NAN = b"-nan" if math.copysign(1, -math.nan + 0) < 0 else b"+nan"


class AwkTests(AppTests):
    name = "awk"

    def invoke(self, *args, data=b"", status=0):
        proc = subprocess.run([self.exe, *args], input=data, capture_output=True, timeout=8)
        self.assertEqual(proc.returncode, status, proc.stderr)
        if status:
            self.assertTrue(proc.stderr)
        else:
            self.assertEqual(proc.stderr, b"")
        return proc.stdout

    def test_projection_and_whitespace(self):
        data = b"a\tb   c d\n x  y\t\tz\n \t\n\nlast"
        self.assertEqual(self.invoke("{ print $2, $4 }", data=data),
                         b"b d\ny \n \n \n \n")
        self.assertEqual(self.invoke('BEGIN { OFS=":" } { print NR, NF, $NF }', data=data),
                         b"1:4:d\n2:3:z\n3:0: \t\n4:0:\n5:1:last\n")
        self.assertEqual(self.invoke('NF {print $2 "|" $1, $1}', data=data),
                         b"b|a a\ny|x x\n|last last\n")

    def test_literal_and_regex_predicates(self):
        data = b"a OK 201 foo\nb WARN 404 bar\nc ERROR 502 baz\nd ERROR 100 ok"
        self.assertEqual(self.invoke('/ (WARN|ERROR) / {print $1}', data=data), b"b\nc\nd\n")
        self.assertEqual(self.invoke('$2 == "ERROR" && $3 >= 400 { print $4 }', data=data), b"baz\n")
        self.assertEqual(self.invoke('$4 !~ /^ba[rz]$/ { print $1 }', data=data), b"a\nd\n")
        self.assertEqual(self.invoke("!/ERROR/", data=data), b"a OK 201 foo\nb WARN 404 bar\n")
        self.assertEqual(self.invoke("-v", "low=300", "$3 > low { n++ } END { print n }",
                                     data=data), b"2\n")
        self.assertEqual(self.invoke("$1>499", data=b"0500\n41\n100000000000000000000\n"),
                         b"0500\n100000000000000000000\n")

    def test_separator_and_empty_fields(self):
        self.assertEqual(self.invoke("-F,", "{ print NF, $1, $3 }", data=b",abc,def\nx,,\n\n"),
                         b"3  def\n3 x \n0  \n")
        self.assertEqual(self.invoke("-F", "[,:]+", "{ print NF, $2 }", data=b"a,,,:b::c\n"),
                         b"3 b\n")
        self.assertEqual(self.invoke("-F", "x*", "{ print NF, $2 }", data=b"axxb\nabc"),
                         b"2 b\n1 \n")
        self.assertEqual(self.invoke("-F", r"\t", "{print $2}", data=b"left\ta b\tend"),
                         b"a b\n")

    def test_columns_and_line_ends_around_64_bytes(self):
        # sawk compares 64 bytes at once. Put separators and line ends on both sides of each border.
        draw = random.Random(1)
        lines = [b"", b",", b"1,2", b","*70+b"5", b",".join(b"%d" % k for k in range(90)), b"7"*63+b",7", b"7"*64+b",7"]
        for size in (*range(61, 68), *range(125, 132), 200):
            for places in (draw.choices(range(size), k=2), draw.choices(range(size), k=6), [size-1, 0, 63]):
                line = bytearray(draw.choices(b"0123456789", k=size))
                for i in places:
                    line[min(i, size-1)] = 44
                lines.append(bytes(line))
        for end in (b"", b"\n"):
            data = b"\n".join(lines)+end
            for n in (1, 2, 3, 4, 7, 64, 65, 71):
                with self.subTest(column=n, end=end):
                    cells = [[*line.split(b","), *[b""]*n][n-1] for line in lines]
                    self.assertEqual(self.invoke("-F,", "{ print $%d }" % n, data=data),
                                     b"".join(cell+b"\n" for cell in cells))
                    total = 0.0
                    for cell in cells:
                        total += float(cell or 0)
                    program = '{ s += $%d } END { printf "%%.17g %%d %%s\\n", s, NR, $0 }' % n
                    self.assertEqual(self.invoke("-F,", program, data=data),
                                     b"%.17g %d %s\n" % (total, len(lines), lines[-1]))
                    want = sum(float(cell or 0) == 7 for cell in cells if cell)
                    self.assertEqual(self.invoke("-F,", "$%d == 7 { n++ } END { print n+0 }" % n, data=data),
                                     b"%d\n" % want)

    def test_the_last_line_of_a_sum(self):
        for data, want in ((b"1,2\n5", b"6 2 5\n"), (b"5", b"5 1 5\n"), (b"1,2\n\n", b"1 2 \n"), (b"\n", b"0 1 \n")):
            with self.subTest(data=data):
                self.assertEqual(self.invoke("-F,", "{ s += $1 } END { print s, NR, $0 }", data=data), want)

    def test_numbers_with_about_nine_digits(self):
        numbers = {b"999999999": 999999999, b"1000000000": 10**9, b"0999999999": 999999999, b"000000001": 1,
                   b"4294967295": 2**32-1, b"4294967296": 2**32, b"9007199254740993": 2.0**53,
                   b"9999999999999999999": 1e19, b"18446744073709551616": 2.0**64, b"99999999999999999999": 1e20,
                   b"12a": 12, b"a12": 0, b"": 0, b"-5": -5, b"+5": 5, b" 5": 5, b"99999999.5": 99999999.5,
                   b"1e3": 1000, b"/": 0, b":": 0, b"1/2": 1, b"9:9": 9}
        for text, value in numbers.items():
            with self.subTest(text=text):
                self.assertEqual(self.invoke("-F,", '{ s += $2 } END { printf "%.17g\\n", s }', data=b"x,"+text+b",3\n"),
                                 b"%.17g\n" % value)

    def test_simple_programs_with_every_kind_of_separator(self):
        # Such programs run in loops of their own. Blanks, a single byte and a pattern each have their own case.
        draw = random.Random(2)
        numeric = re.compile(rb"[ \t]*[-+]?(?:\d+\.?\d*|\.\d+)")

        def number(cell):
            found = numeric.match(cell)
            return float(found[0]) if found else 0.0

        def above(cell, n):
            return number(cell) > n if numeric.fullmatch(cell) else cell > b"%d" % n

        def total(rows, n, when=lambda row: True, change=lambda value: value):
            out = 0.0
            for row in rows:  # sum() would round less often than sawk does.
                out += change(number(row[n])) if when(row) else 0.0
            return out
        blanks = [b" ", b"\t", b"   ", b" \t"]
        for flag, joints, edges, split in (
                (" ", blanks, [b"", b" ", b"\t "], lambda line: line.split()),
                (",", [b","], [b""], lambda line: line.split(b",")),
                (".", [b"."], [b""], lambda line: line.split(b".")),
                ("::", [b"::"], [b""], lambda line: line.split(b"::")),
                ("[,;]", [b",", b";"], [b""], lambda line: re.split(b"[,;]", line))):
            words = [b"x", b"7", b"12", b"3.5", b"-2", b"1/2", b"7x"]+[b"y"]*(flag == " ")+[b"x y", b""]*(flag != " ")
            files = []
            for count in (30, 30, 9):  # A file can have as many lines as all files before it.
                lines = []
                for _ in range(count):
                    cells = [draw.choice(words) for _ in range(draw.randrange(7))]
                    line = b"".join(draw.choice(joints)*bool(k)+cell for k, cell in enumerate(cells))
                    lines.append(draw.choice(edges)+line+draw.choice(edges) if cells else line)
                files.append(lines)
            files[-1].append(joints[0].join([b"7", b"12", b"x", b"3"]))
            lines = sum(files, [])
            # Row k holds the whole line and then its fields. A missing field is empty.
            rows = [[line, *split(line), *[b""]*8] for line in lines]
            sums = ' END { printf "%.17g %d %d %s\\n", s, NR, FNR, $0 }'

            def ending(value):
                return b"%.17g %d %d %s\n" % (value, len(lines), len(files[-1]), lines[-1])

            def printed(*columns, when=lambda row: True):
                return b"".join(b" ".join(row[n] for n in columns)+b"\n" for row in rows if when(row))
            pair = ' END { printf "%.17g %.17g\\n", s["x"], s[7] }'
            for program, want in (
                    ('{ s += $2 }'+sums, ending(total(rows, 2))),
                    ('{ s += $0 }'+sums, ending(total(rows, 0))),
                    ('{ s += $3 * 2 }'+sums, ending(total(rows, 3, change=lambda value: value*2))),
                    ('{ s += $1 - 1 }'+sums, ending(total(rows, 1, change=lambda value: value-1))),
                    ('$3 == "x" { s += $1 }'+sums, ending(total(rows, 1, lambda row: row[3] == b"x"))),
                    ('$1 == "x" { s += $3 }'+sums, ending(total(rows, 3, lambda row: row[1] == b"x"))),
                    ('$2 == "x" { s += $0 }'+sums, ending(total(rows, 0, lambda row: row[2] == b"x"))),
                    ('/x/ { s += $2 }'+sums, ending(total(rows, 2, lambda row: b"x" in row[0]))),
                    ('$2 > 5 { s += $2 }'+sums, ending(total(rows, 2, lambda row: above(row[2], 5)))),
                    ('{ s += $2; n++ } END { printf "%.17g %d\\n", s, n }',
                     b"%.17g %d\n" % (total(rows, 2), len(rows))),
                    ('{ v = $2; s += v } END { printf "%.17g %s\\n", s, v }',
                     b"%.17g %s\n" % (total(rows, 2), rows[-1][2])),
                    ('{ s[$1] += $3 }'+pair,
                     b"%.17g %.17g\n" % tuple(total(rows, 3, lambda row: row[1] == key) for key in (b"x", b"7"))),
                    ('{ s[$3] += $1 }'+pair,
                     b"%.17g %.17g\n" % tuple(total(rows, 1, lambda row: row[3] == key) for key in (b"x", b"7"))),
                    ('{ s[$0] += $2 } END { printf "%.17g\\n", s[$0] }',
                     b"%.17g\n" % total(rows, 2, lambda row: row[0] == lines[-1])),
                    ('{ n[$2]++ } END { print n["x"]+0, n[7]+0, n[""]+0 }',
                     b"%d %d %d\n" % tuple(sum(row[2] == key for row in rows) for key in (b"x", b"7", b""))),
                    ('{ print $4 }', printed(4)), ('{ print $2, $4 }', printed(2, 4)),
                    ('{ print $3, $1 }', printed(3, 1)), ('{ print $0, $2 }', printed(0, 2)),
                    ('$2 > 5 { print $1 }', printed(1, when=lambda row: above(row[2], 5))),
                    ('$3 == ""', printed(0, when=lambda row: not row[3]))):
                with self.subTest(separator=flag, program=program), tempfile.TemporaryDirectory() as folder:
                    paths = [Path(folder)/str(k) for k in range(len(files))]
                    for path, part in zip(paths, files):
                        # The last line may have no line break, unless it is empty.
                        path.write_bytes(b"\n".join(part)+b"\n"*(not part[-1] or draw.random() < .5))
                    self.assertEqual(self.invoke("-F", flag, program, *map(str, paths)), want)

    def test_posix_field_separator_and_option_order(self):
        data = b"abtx\tend\n"
        program = '{print NF, $1, $2}'
        for flags in (("-Ft",), ("-F", "t"), ("-safe", "-Ft"), ("--safe", "-F", "t"),
                      ("--posix", "-F", r"\t")):
            with self.subTest(flags=flags):
                self.assertEqual(self.invoke(*flags, program, data=data), b"2 abtx end\n")
        for flags in (("--posix", "-Ft"), ("-F", "t", "--posix"), ("--posix", "-F", "t"),
                      ("-Ft", "-safe", "--posix", "--posix"), ("-F,", "-Ft", "--posix"),
                      ("-F", r"\164"), ("-F", r"\x74"), ("-F", r"\u0074"), ("-vFS=t",)):
            with self.subTest(flags=flags):
                self.assertEqual(self.invoke(*flags, program, data=data), b"2 ab x\tend\n")
        for flags in (("-v", "FS=:", "-Ft"), ("-Ft", "-vFS=:", "--posix")):
            self.assertEqual(self.invoke(*flags, program, data=b"x:y\n"), b"2 x y\n")
        self.assertEqual(self.invoke("-Ft", 'BEGIN {print "[" FS "]"}', "--posix"), b"[\t]\n")
        self.assertEqual(self.invoke("-F", "--posix", 'BEGIN {print FS}'), b"--posix\n")

    def test_posix_replacement_backslashes(self):
        slash = b"\\"
        replacements = [slash, slash*2, slash*2+b"q", b"&", slash+b"&", slash*2+b"&",
                        slash*3+b"&", slash*4+b"&", slash*5+b"&"]
        data = b"\n".join(replacements)+b"\n"
        traditional = [slash, slash*2, slash*2+b"q", b"Z", b"&", slash+b"Z", slash+b"&",
                       slash*3+b"Z", slash*3+b"&"]
        strict = [slash, slash, slash+b"q", b"Z", b"&", slash+b"Z", slash+b"&",
                  slash*2+b"Z", slash*2+b"&"]
        for flags, expected in [((), traditional), (("-safe",), traditional),
                                (("--posix",), strict), (("--safe", "--posix"), strict)]:
            with self.subTest(flags=flags):
                self.assertEqual(self.invoke(*flags, '{x="Z"; sub("Z",$0,x); print x}', data=data),
                                 b"\n".join(expected)+b"\n")
                self.assertEqual(self.invoke(*flags, '{x="ZZ"; gsub(/[Z]/,$0,x); print x}', data=data),
                                 b"".join(row*2+b"\n" for row in expected))

    def test_posix_literal_and_argument_escapes(self):
        # Exercise a literal replacement in a record action as well as a variable replacement.
        literal = r'{label=$0; gsub(/x/,"\\\\_",label); print label}'
        variable = 'BEGIN {x="Q"; sub(/Q/,by,x); print x}'
        for flags, slash in [((), b"\\\\"), (("--posix",), b"\\")]:
            self.assertEqual(self.invoke(*flags, literal, data=b"xox\n"), slash+b"_o"+slash+b"_\n")
            for raw in (r"\\\\", r"\134\134", r"\x5c\x5c", r"\u005c\u005c"):
                self.assertEqual(self.invoke(*flags, "-v", "by="+raw, variable), slash+b"\n")
            self.assertEqual(self.invoke(*flags, "-v", r"by=\&", variable), b"&\n")
            self.assertEqual(self.invoke(*flags, r'BEGIN {x="Q"; sub(/Q/,"\&",x); print x}'), b"Q\n")
            self.assertEqual(self.invoke(*flags, '{sub(/Q/,by); print}', r"by=\&", data=b"Q\n"),
                             b"&\n")

    def test_safe_aliases_only_allow_command_line_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            src = root / "rows"
            src.write_bytes(b"x:y\n")
            script = root / "program.awk"
            script.write_text('{ print $2 }\n')
            for flag in ("-safe", "--safe"):
                with self.subTest(flag=flag):
                    self.assertEqual(self.invoke(flag, "--posix", "-F:", "-f", script,
                                                 src, "-", data=b"a:b\n"), b"y\nb\n")
                    self.assertEqual(self.invoke(flag, 'BEGIN {getline x; print x}', src), b"x:y\n")
                    self.assertEqual(self.invoke(flag, f'BEGIN {{getline x < "{src}"}}', status=2), b"")
                    self.assertEqual(self.invoke(flag, f'BEGIN {{print "no" > "{src}"}}', status=2), b"")
                    self.assertEqual(src.read_bytes(), b"x:y\n")
            self.assertEqual(self.invoke("-safe", "--safe", "--", "{print}", src), b"x:y\n")
        help_text = self.invoke("--help")
        for flag in (b"--posix", b"-safe", b"--safe"):
            self.assertIn(flag, help_text)

    def test_option_errors_and_unsupported_aliases(self):
        for flag in ("-posix", "--posi", "--POSIX", "-P", "-Wposix", "--posix=1",
                     "-s", "-sa", "-safe=no", "--safe=true", "--sandbox"):
            with self.subTest(flag=flag):
                self.assertEqual(self.invoke(flag, "BEGIN {print 42}", status=2), b"")
        for flags in (("--posix",), ("-safe",), ("--safe", "--"), ("--posix", "-F"),
                      ("-safe", "-f"), ("--posix", "-v"), ("-safe", "-v", "bad", "{print}")):
            self.assertEqual(self.invoke(*flags, status=2), b"")

    def test_signed_and_fractional_sums(self):
        csv = b"label,cost\nz,01\na,-2.75\nb,0.05\nc,2e1\nd,3.5USD\n"
        self.assertEqual(self.invoke("-F,", "{ amount += $2 } END { print amount }", data=csv),
                         b"21.8\n")
        self.assertEqual(self.invoke("-F,", "NR>1 {s+=$2} END {print NR,s}", data=csv), b"6 21.8\n")
        self.assertEqual(self.invoke("-v", "base=10", "{base+=$1} END{print base}", data=b"2\n3"),
                         b"15\n")
        self.assertEqual(self.invoke("{s+=$3} END { print s }"), b"\n")

    def test_grouped_reductions(self):
        data = b"1 north 1.5\n2 south 2\n3 north -1\n4 south 6\n5 north 4"
        counts = self.invoke("{ freq[$2]++ } END { for (name in freq) print name, freq[name] }",
                             data=data)
        self.assertEqual(sorted(counts.splitlines()), [b"north 3", b"south 2"])
        sums = self.invoke("{cost[$2]+=$3} END {for (k in cost) {print k,cost[k]}}", data=data)
        self.assertEqual(sorted(sums.splitlines()), [b"north 4.5", b"south 8"])

    def test_replacements_and_case(self):
        data = b"line-01A99 one\nfoo23 two\n\n"
        self.assertEqual(self.invoke('{gsub(/[0-9]+/, "#", $1); print $1}', data=data),
                         b"line-#A#\nfoo#\n\n")
        self.assertEqual(self.invoke('{sub(/[0-9]+/, "[&]"); print}', data=data),
                         b"line-[01]A99 one\nfoo[23] two\n\n")
        self.assertEqual(self.invoke('{gsub(/[0-9]+/, "X"); print $1}', data=data),
                         b"line-XAX\nfooX\n\n")
        self.assertEqual(self.invoke('{sub(/^/, "ok", $4); print}', data=b"one two"),
                         b"one two  ok\n")
        self.assertEqual(self.invoke('{print toupper($2),length($1)}', data=data),
                         b"ONE 10\nTWO 5\n 0\n")

    def test_multiple_files_and_script(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first, second, script = root / "file one", root / "file two", root / "source.awk"
            script.write_text("# Count errors\n$3 >= 400 { failures++ }\nEND { print NR, failures }\n")
            first.write_bytes(b"x y 404\nz a 201")
            second.write_bytes(b"a b 503")
            self.assertEqual(self.invoke("-f", script, first, second), b"3 2\n")
            self.assertEqual(self.invoke("{print NR,FNR,$1}", first, second),
                             b"1 1 x\n2 2 z\n3 1 a\n")
            self.assertEqual(self.invoke("{print $2}", first, "-", second, data=b"b mid"),
                             b"y\na\nmid\nb\n")

    def test_buffer_boundaries_and_arbitrary_bytes(self):
        data = b"prefix\x00:middle:tail\n" * 35000 + b"\xff:last"
        self.assertEqual(self.invoke("-F:", "{print $1}", data=data),
                         b"prefix\x00\n" * 35000 + b"\xff\n")

    def test_input_chunk_boundaries_and_final_record(self):
        block = 65536
        rows = [b"p" * (block - 1), b"", b"q" * block, b"r" * (3 * block + 1), b"tail"]
        data = b"\n".join(rows)
        expected = b"1 1 65535\n2 2 0\n3 3 65536\n4 4 196609\n5 5 4\n"
        for suffix in (b"", b"\n"):
            with self.subTest(suffix=suffix):
                self.assertEqual(self.invoke("{print NR,FNR,length($0)}", data=data+suffix),
                                 expected)
                self.assertEqual(self.invoke("END {print NR,FNR,$0}", data=data+suffix),
                                 b"5 5 tail\n")
                self.assertEqual(self.invoke("{print}", data=data+suffix), data+b"\n")
        self.assertEqual(self.invoke("END {print NR,FNR,length($0)}"), b"0 0 0\n")
        self.assertEqual(self.invoke("END {print NR,FNR,length($0)}", data=b"x\n\n"), b"2 2 0\n")

    def test_range_state_and_counts_cross_input_chunks(self):
        data = b"open\n" + b"y 4\n" * 40000 + b"closed\noutside"
        self.assertEqual(self.invoke('/^open/,/^closed/ {s+=$2; n++} END{print s,n,FNR}', data=data),
                         b"160000 40002 40003\n")
        self.assertEqual(self.invoke('{a[toupper($1)]++} END {print a["Y"],a["OUTSIDE"],FNR}',
                                     data=data), b"40000 1 40003\n")
        self.assertEqual(self.invoke('FNR % 15000 == 1 {print NR, $1}', data=data),
                         b"1 open\n15001 y\n30001 y\n")

    def test_mutable_guards_and_side_effecting_keys(self):
        data = b"1\n3\n4\n6\n"
        self.assertEqual(self.invoke("-v", "min=1", "$1>=min {print $1; min+=3}", data=data),
                         b"1\n4\n")
        self.assertEqual(self.invoke('{count[i++]++} END {print i,count[0],count[3]}', data=data),
                         b"4 1 1\n")
        self.assertEqual(self.invoke('BEGIN {a[0]=0} {a[a[0]]++} END {print a[0],a[1]}', data=data), b"1 3\n")

    def test_ordered_rules_next_and_accumulators(self):
        program = """
            BEGIN { OFS="|"; print "daily" }
            NR == 1 { next }
            { if ($2 < 0) { rejects++; next } }
            !seen[$1]++ { print NR, $1 }
            { total[$1]+=$2; if ($2>high) { high=$2; owner=$1 } }
            END { print owner, high, rejects, total["pen"], total["ink"] }
        """
        data = b"item qty\npen 2\nink -3\npen 4\nink 7\nink 5"
        self.assertEqual(self.invoke(program, data=data), b"daily\n2|pen\n5|ink\nink|7|1|6|12\n")

    def test_overlapping_ranges_reopen_and_close(self):
        program = '/open/,/close/ {print "A", $1} $2==7,$2==9 {print "B", $1}'
        data = b"skip 1\nopen 3\nboth 7\nclose 8\nend 9\nskip 1\nopen-close 7\nx 9"
        self.assertEqual(self.invoke(program, data=data),
                         b"A open\nA both\nB both\nA close\nB close\nB end\n"
                         b"A open-close\nB open-close\nB x\n")

    def test_split_reuses_and_clears_arrays(self):
        program = """
            { n=split($1, parts, /[:|]+/); split($2, attrs, "=")
              print n, (3 in parts), parts[2], parts[3], attrs[2] }
        """
        data = b"A::B|C,key=17\np:q,k=\nsmall,empty"
        self.assertEqual(self.invoke("-F,", program, data=data), b"3 1 B C 17\n2 0 q  \n1 0   \n")
        self.assertEqual(self.invoke('BEGIN {n=split("a;b;", x, ";"); print n, x[1], x[3]}'),
                         b"3 a \n")
        self.assertEqual(self.invoke('BEGIN {n=split("abc", x, ""); print n, x[2]}'), b"3 b\n")

    def test_membership_delete_and_array_iteration(self):
        program = """
            $1=="remove" {delete users[$2]; next}
            {if ($2 in users) print "again", $2; else users[$2]=NR}
            END {for (u in users) print u, users[u]}
        """
        data = b"add red\nadd red\nadd blue\nremove red\nadd red\nremove blue\n"
        self.assertEqual(self.invoke(program, data=data), b"again red\nred 5\n")

    def test_counter_loops_and_integer_buckets(self):
        program = """
            { votes[int($2/4)]++ }
            END {
                for (j=0; j<=2; ++j) print j*4, votes[j]+0
                for (j=4; j>0; j-=2) { if (j%3) print j }
            }
        """
        data = b"a 0\nb 3.9\nc 8\nd 11\ne 9"
        self.assertEqual(self.invoke(program, data=data), b"0 2\n4 0\n8 3\n4\n2\n")
        # A constant step still runs on continue and uses the updated bound.
        self.assertEqual(
            self.invoke('BEGIN { limit=13; for (i=1; i<limit; i+=3) { '
                        'if (i==4) continue; limit--; n+=i } print i,n,limit }'),
            b"13 18 10\n",
        )
        self.assertEqual(self.invoke('BEGIN { for (i=0; i<10; i+=0) n++ }', status=2), b"")

    def test_arithmetic_and_formatted_output(self):
        self.assertEqual(self.invoke(r'''BEGIN { x=23; x/=2
            printf "%04d [%-5.2s] %05d %.2f %%\n", int(x), "xyz", -7, 2/3
            printf("avg=%.3f\n", (2.75 + 1)/2) }'''),
                         b"0011 [xy   ] -0007 0.67 %\navg=1.875\n")
        self.assertEqual(self.invoke("{print ($1+2)*3, -7%3, 12-2*3, $(NF-1)}", data=b"4 b c"),
                         b"18 -1 6 b\n")
        self.assertEqual(self.invoke('{if ($1 && 12/$1>3) print $1; else print "no"}',
                                     data=b"0\n3\n6"), b"no\n3\nno\n")

    def test_mutable_record_resplits_and_rebuilds(self):
        program = r'''BEGIN { OFS="|" }
            { $0=tolower($0); changes=sub(/[0-9]+/, "id", $2)
              $3=substr($3,2,2); print changes, $0, $NF, NF }
        '''
        self.assertEqual(self.invoke("-F:", program, data=b"A:F12:WXYZ\nB:ok:123"),
                         b"1|a|fid|xy|xy|3\n0|b|ok|23|23|3\n")

    def test_separator_changes_apply_to_new_input_and_dollar_zero(self):
        self.assertEqual(self.invoke('BEGIN {FS=":"; $0="a:b"; print $2} '
                                     '{FS="|"; $0="c|d"; print $2}', data=b"record\n"),
                         b"b\nd\n")
        script = '{FS=":"; print $2} END {FS=","; print $2}'
        self.assertEqual(self.invoke(script, data=b"one two\nleft:right\n"),
                         b"two\nright\nright\n")

    def test_anchored_alternatives_and_negation(self):
        data = b"red\ngreen\nredish\nothergreen\n"
        self.assertEqual(self.invoke('$1 ~ /^(red|green)$/ {print $1}', data=data),
                         b"red\ngreen\n")
        self.assertEqual(self.invoke('$1 !~ /^(red|green)$/ {print NR}', data=data),
                         b"3\n4\n")
        self.assertEqual(self.invoke('/^red|green$/ {print $1}', data=data), data)

    def test_filename_and_position_across_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / "new source"
            q = Path(directory) / "other"
            p.write_bytes(b"alpha beta\nrow two")
            q.write_bytes(b"last")
            script = 'FNR==1 { print FILENAME ":" NR, $NF } END { print NR,FNR }'
            self.assertEqual(self.invoke(script, p, q), f"{p}:1 beta\n{q}:3 last\n3 1\n".encode())
            self.assertEqual(self.invoke('{a[$1]=$NF} END{print a["alpha"],a["row"],a["last"],$0}', p, q),
                             b"beta two last last\n")
            self.assertEqual(self.invoke("END{print NR,FNR,$0}", p, p, q, p), b"7 2 row two\n")

    def test_completed_output_survives_later_failures(self):
        for program, expected in (
            ('{ print $1 } END { print 1/0 }', b"a\nb\n"),
            ('BEGIN {print "first"; printf "second "; print "third"; print "partial",1/0}',
             b"first\nsecond third\n"),
            ('function f() {print "inside"; return 1/0} BEGIN {print "partial",f()}',
             b"inside\n"),
            ('BEGIN {getline x; print x; print 1/0}', b"a 1\n"),
            ('BEGIN {print "ok"; printf "%d %d",1}', b"ok\n"),
            ('BEGIN {print "ok"; x="["; print ("text" ~ x)}', b"ok\n"),
            ('BEGIN {print "ok"; x="["; print match("a",x)}', b"ok\n"),
            ('BEGIN {print "ok"; x="["; print gsub(x,"")}', b"ok\n"),
            ('BEGIN {print "ok"; print split("a",a,"[x")}', b"ok\n"),
            ('BEGIN {print "ok"; FS="[x"}', b"ok\n"),
        ):
            with self.subTest(program=program):
                p = subprocess.run([self.exe, program], input=b"a 1\nb 2\n", capture_output=True,
                                   timeout=5)
                self.assertEqual((p.returncode, p.stdout), (2, expected))
                self.assertTrue(p.stderr.startswith(b"sawk: "), p.stderr)
                self.assertNotIn(b"at byte", p.stderr)
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        good = root / "good"
        good.write_bytes(b"good\n")
        for program in ('{print}', 'BEGIN {while (getline x) print x}'):
            self.assertEqual(self.invoke(program, good, root / "missing", status=2), b"good\n")

    def test_stdin_publishes_complete_records_before_the_next_read(self):
        for script in ('{print}', '/err/ {print}', 'BEGIN {while (getline x) print x}',
                       r'{printf "%s\n",$0}'):
            with self.subTest(script=script), subprocess.Popen(
                    [self.exe, script], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE) as proc:
                try:
                    for part, expected in ((b"err1\ner", b"err1\n"), (b"r2\nerr", b"err2\n")):
                        proc.stdin.write(part)
                        proc.stdin.flush()
                        self.assertTrue(select.select([proc.stdout], [], [], 3)[0])
                        self.assertEqual(os.read(proc.stdout.fileno(), 128), expected)
                    self.assertEqual(proc.communicate(b"3", timeout=5), (b"err3\n", b""))
                    self.assertEqual(proc.returncode, 0)
                finally:
                    if proc.poll() is None:
                        proc.kill()

    def test_nonblocking_stdin_waits_for_data_and_preserves_short_reads(self):
        for action in ("{print}", "BEGIN {while (getline x) print x}"):
            rd, wr = os.pipe()
            with self.subTest(action=action), os.fdopen(rd, "rb") as src, os.fdopen(wr, "wb", 0) as dst:
                os.set_blocking(rd, False)
                script = 'BEGIN {print "ready"} ' + action
                with subprocess.Popen([self.exe, script], stdin=src, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE) as proc:
                    try:
                        for expected in (b"ready\n", b"one\n"):
                            self.assertTrue(select.select([proc.stdout], [], [], 3)[0])
                            self.assertEqual(os.read(proc.stdout.fileno(), 128), expected)
                            self.assertFalse(select.select([proc.stdout], [], [], 0.05)[0])
                            dst.write(b"one\n" if expected == b"ready\n" else b"two")
                        dst.close()
                        self.assertEqual(proc.communicate(timeout=3), (b"two\n", b""))
                        self.assertEqual(proc.returncode, 0)
                    finally:
                        if proc.poll() is None:
                            proc.kill()

    def test_rule_breaks_and_physical_line_continuations(self):
        data = b"a b\nc d\n"
        self.assertEqual(self.invoke('/a/ # first rule\n{ print "x" }', data=data),
                         b"a b\nx\nx\n")
        self.assertEqual(self.invoke('/a/\n{ print $2 }', data=data), b"a b\nb\nd\n")
        script = Path(self.enterContext(tempfile.TemporaryDirectory())) / "script"
        for newline in ("\n", "\r\n"):
            code = '/a/ \\' + newline + '{print $1, \\' + newline + '$2, "c\\' + newline + 'd"}'
            script.write_bytes(code.encode())
            self.assertEqual(self.invoke("-f", script, data=data), b"a b cd\n")
        self.assertEqual(self.invoke('BEGIN {print 1 \\\n + 2}'), b"3\n")
        self.assertEqual(self.invoke('BEGIN\n{print 1}', status=2), b"")

    def test_call_adjacency_and_parenthesized_concatenation(self):
        program = 'BEGIN {print x (y),x (y+1),length ("abc")}'
        self.assertEqual(self.invoke("-vx=1", "-vy=2", program), b"12 13 3\n")
        fn = "function twice(x) {return 2*x} BEGIN {print "
        self.assertEqual(self.invoke(fn + "twice(2)}"), b"4\n")
        self.assertEqual(self.invoke(fn + "twice (2)}", status=2), b"")
        self.assertEqual(self.invoke("BEGIN {print absent(2)}", status=2), b"")

    def test_missing_fields_keep_their_string_comparison_after_writes(self):
        code = '{print ($5==0),($5==""),$5+0; $1=$1; print ($5==0),($5==""),$5+0}'
        self.assertEqual(self.invoke(code, data=b"a b\n"), b"0 1 0\n" * 2)
        self.assertEqual(self.invoke("$5==0 {print NR}", data=b"a b\na b c d 0\n"), b"2\n")
        self.assertEqual(self.invoke("{$1=$1} $5==0 {print NR}", data=b"a b\na b c d 0\n"), b"2\n")

    def test_regex_slash_inside_brackets_and_truncated_programs(self):
        data = b"a/b\nxyz\n]\n3\n"
        self.assertEqual(self.invoke("/[/]/ {print}", data=data), b"a/b\n")
        self.assertEqual(self.invoke("/[]/]/ {print}", data=data), b"a/b\n]\n")
        self.assertEqual(self.invoke("/[[:digit:]/]/ {print}", data=data), b"a/b\n3\n")
        for script in ("BEGIN { print 1", "BEGIN { print (1),", "function f(a,", "/[/",
                       "BEGIN {print substr(", "BEGIN{if(1){", "BEGIN {print /[z-a]/}"):
            with self.subTest(script=script):
                p = subprocess.run([self.exe, script], input=b"", capture_output=True, timeout=4)
                self.assertEqual((p.returncode, p.stdout), (2, b""))
                self.assertRegex(p.stderr, rb"^sawk: [^\n]+ at byte [0-9]+\n$")

    def test_bad_operations_stop_with_diagnostics(self):
        for script in ("BEGIN { print 7/0 }", "BEGIN { a=1; a%=0 }",
                       "BEGIN {for(i=1;i<5;i--) a++}", "BEGIN {for(i=1;i<i+1;i++) a++}",
                       'BEGIN { printf "%d %d", 1 }', 'BEGIN { printf "%z", 1 }',
                       'BEGIN { f=-1; print $f }'):
            with self.subTest(script=script):
                self.assertEqual(self.invoke(script, status=2), b"")

    def test_syntax_errors_before_input(self):
        for args in [(), ("-F",), ("-v", "oops", "{print}"), ("--csv", "{print}"),
                     ("{print $-1}",), ("{print $1048577}",), ("{print $1",),
                     ("{print ($1+)}",), ("{not_supported()}",), ("BEGIN {print ARGV[0]}",),
                     ('{print "unterminated}',), ('/unterminated',),
                     ('BEGIN {print ENVIRON["PATH"]}',), ("END {next}",),
                     ("BEGIN { x=1; x[1]=2 }",), ('{print 1.2.3}',), ('{split($1, $2)}',),
                     ("{print x++ + }",), ("BEGIN { for (i=1; i<5) print i }",), ("BEGIN { for (i in) print i }",),
                     ("{delete $1}",), ("{for(NR=1;NR<6;NR++) print NR}",),
                     ('{sub(/x/,"a",42)}',), ("{print " + "(" * 200 + "1" + ")" * 200 + "}",)]:
            with self.subTest(args=args):
                self.assertEqual(self.invoke(*args, data=b"input\n", status=2), b"")

    def test_redirects_and_record_separator_fail_explicitly(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "do not create"
            for script in (f'{{print $1 > "{path}"}}', f'{{printf "%s", $2 >> "{path}"}}',
                           '{print "message" > "/dev/stderr"}', '{print $1 | "unsupported"}',
                           'BEGIN {RS=""}', 'BEGIN {while (getline text < "missing") n++}'):
                with self.subTest(script=script):
                    p = subprocess.run([self.exe, script], input=b"a b\n", capture_output=True, timeout=3)
                    self.assertEqual(p.returncode, 2)
                    self.assertIn(b"unsupported", p.stderr)
                    self.assertFalse(p.stdout)
                    self.assertFalse(path.exists())
        self.assertEqual(self.invoke("-v", "RS=;", "{print}", status=2), b"")
        self.assertEqual(self.invoke('{print ($1>3), ">"}', data=b"4\n1\n"), b"1 >\n0 >\n")

    def test_match_position_and_length(self):
        program = r'''BEGIN { print RSTART, RLENGTH }
            { print match($0, /[0-9]+/), RSTART, RLENGTH }
            END { print match("abc", "$"), RSTART, RLENGTH }'''
        self.assertEqual(self.invoke(program, data=b"tag:435!\nnone\n5/1"),
                         b"0 0\n5 5 3\n0 0 -1\n1 1 1\n4 4 0\n")
        self.assertEqual(self.invoke('-v', 'pattern=b+', '{match($1,pattern); print RLENGTH}',
                                     data=b"abbc\nxx\n"), b"2\n-1\n")

    def test_while_nested_loops_and_jumps(self):
        program = """
            BEGIN { x=1; while (x<70) x*=2; print x }
            { for(i=1; i<=NF; i++) {
                j=0
                while(j<4) { j++; if(j==2) continue; if(j>2) break; print $i,j }
                if(i==2) next
              }
              print "short" }
        """
        self.assertEqual(self.invoke(program, data=b"a b c\nd"), b"128\na 1\nb 1\nd 1\nshort\n")
        for op in ("break", "continue"):
            self.assertEqual(self.invoke(f"BEGIN {{ {op} }}", status=2), b"")
        self.assertEqual(self.invoke('BEGIN {i=3; do {print i; i--} while(i>0)}'), b"3\n2\n1\n")

    def test_scalar_functions_and_lazy_conditional(self):
        program = """
            function join_digits(a,b) { return a*10+b }
            function safe(n) { return n ? 12/n : 0 }
            BEGIN {a=20; print join_digits(1,join_digits(2,3)),join_digits(4),a}
            {print safe($1), $1 ? $2 : "empty"}
        """
        self.assertEqual(self.invoke(program, data=b"0 nope\n4 ok\n"), b"33 40 20\n0 empty\n3 ok\n")
        for script in ("function a(x,x) {return 1}", "function b(x){return b(x)} BEGIN { print b(1) }",
                       "function c(x){return x} BEGIN {print c(1,2)}"):
            with self.subTest(script=script):
                self.assertEqual(self.invoke(script, status=2), b"")

    def test_procedure_in_program_file_reads_and_updates_globals(self):
        script = r'''function flush() {
            if (!n) return
            printf "%s %.1f\n", tag, total/n
            n=0
            total=0
        }
        $1!=tag { flush(); tag=$1 }
        { total+=$2; n++ }
        END { flush() }'''
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "averages.awk"
            path.write_text(script, encoding="ascii")
            data = b"book 3\nbook 4\npen 5\nbook 1"
            self.assertEqual(self.invoke("-f", path, data=data), b"book 3.5\npen 5.0\nbook 1.0\n")

    def test_function_parameters_are_local_and_fallthrough_returns_blank(self):
        script = '''function double(x) { x+=x; return x }
            function score(x,tmp) { if(x<0) return "bad"; tmp+=double(x); return tmp+1 }
            function note(x) { hits++; if(x) return x }
            BEGIN {
                x=13; tmp=42
                print score(2),score(4),score(-1),x,tmp
                print note(7),"[" note(0) "]",hits
            }'''
        self.assertEqual(self.invoke(script), b"5 9 bad 13 42\n7 [] 2\n")

    def test_function_return_leaves_loops_and_retains_text(self):
        script = '''function find(needle,i) {
                for(i=1;i<=NF;i++) if($i==needle) return i
                return 0
            }
            function mark(i) {
                while(i<NF) { i++; if($i~/^a/) return toupper($i) "!" }
                return "-"
            }
            function lookup(key,j) {for(j in tags) if(j==key) return tags[j]; return "?"}
            { tags[$1]=$2; print find("bb"),mark() }
            END { print lookup("bb"), lookup("cc") }'''
        self.assertEqual(self.invoke(script, data=b"aa bb cc\ndd ee ff\nbb aa"),
                         b"2 AA!\n0 -\n1 AA!\naa ?\n")

    def test_nested_function_output_precedes_outer_print(self):
        script = '''function inside(x) { print "inside",x; OFS=":"; return x+1 }
            BEGIN { print "before",inside(5),"after" }'''
        self.assertEqual(self.invoke(script), b"inside 5\nbefore:6:after\n")
        script = '''function stop(x) { if(x=="stop") exit 3 }
            function wrap(x) { stop(x); print x }
            { wrap($1) } END { print NR }'''
        proc = subprocess.run([self.exe, script], input=b"one\ntwo\nstop\nthree\n",
                              capture_output=True, timeout=3)
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (3, b"one\ntwo\n3\n", b""))

    def test_invalid_function_statements_fail_before_input(self):
        for program in ("{return 4}", "function no() { next } {no()}",
                        "function no() { break }", "function no(a) { a[1]=3; a=1 }",
                        'function no() { print 1 > "unsupported" }',
                        'function no() { getline x < "unsupported" }'):
            with self.subTest(program=program):
                self.assertEqual(self.invoke(program, data=b"input\n", status=2), b"")

    def test_literal_disjunctions_and_nonliteral_fallback(self):
        data = b"p-one-x\np-two-x\np-three-x\nother\np-twelve-x\n"
        self.assertEqual(self.invoke('/^p-(one|two|three)-x$/ {print $1}', data=data),
                         b"p-one-x\np-two-x\np-three-x\n")
        self.assertEqual(self.invoke('/two|one|three/ {print NR}', data=data), b"1\n2\n3\n")
        self.assertEqual(self.invoke('/p-(one|tw[o-z]+)-x/ {print NR}', data=data), b"1\n2\n")
        self.assertEqual(self.invoke('/p-(one|tw[a-z]+)-x/ {print NR}', data=data), b"1\n2\n5\n")

    def test_exit_runs_end_once_and_uses_requested_status(self):
        cases = [
            ('NR==2 { while (1) {print $1; exit 7} } END{print NR,$0}', 7, b"b\n2 b 4\n"),
            ('BEGIN {exit 3} END {print NR; exit} END {print "later"}', 3, b"0\n"),
            ('BEGIN {exit 2} END {exit -1}', 255, b""),
            ('{print $1; exit} END {print NR}', 0, b"a\n1\n"),
        ]
        for script, status, expected in cases:
            with self.subTest(script=script):
                p = subprocess.run([self.exe, script], input=b"a 1\nb 4\nc 9\n",
                                   capture_output=True, timeout=3)
                self.assertEqual((p.returncode, p.stdout, p.stderr), (status, expected, b""))

    def test_binary64_exponents_overflow_and_accumulation(self):
        script = """BEGIN { n=2; n^=10; print n,-2^2,2^-1,2^3^2
                          print 1e999,-1e999,1e-999,1e-10,1e20 }
                    { x=$1+0; sum+=x; amount[$2]+=x }
                    END { print sum,amount["blue"],amount["red"] }"""
        self.assertEqual(self.invoke(script, data=b"1e20 blue\n-1e20 red\n3.25 blue\n"),
                         b"1024 -4 0.5 512\n+inf -inf 0 1e-10 100000000000000000000\n"
                         b"3.25 100000000000000000000 -100000000000000000000\n")
        self.assertEqual(
            self.invoke('{s+=$1} END {print s}', data=b"1e300\n1e300\n"),
            b"2000000000000000105009520510408840497408937162216318309831708231023604915977816391572742750160895728087408887665767756353885046470720861151289584369573413965696774401853151607475660467589576180118737906469941599890162238077935281760149305485560284989158517577640113685676231338944392773730918801080320\n",
        )

    def test_printf_owned_output_and_sprintf(self):
        program = r'''BEGIN {
            print "start"
            printf "%+05d %#x %X %o %c %.3e %.4g\n", 31, 255, 27, 11, 66, 34.5, 0.00125
            print sprintf("(%s)%s", sprintf("%.2f", 2/3), "!")
        }'''
        self.assertEqual(self.invoke(program), b"start\n+0031 0xff 1B 13 B 3.450e+01 0.00125\n(0.67)!\n")
        for fmt in ("%99999999999999999999f", "%.1025g", "%q"):
            self.assertEqual(self.invoke('BEGIN {print sprintf("prefix '+fmt+'",2)}',
                                         status=2), b"")

    def test_percent_literals_do_not_consume_arguments(self):
        program = r'''BEGIN {
            printf "100%\n"
            printf "%5%|%d|%#05.2%|%%\n",42
            print sprintf("done%")
            printf "tail%"
        }'''
        self.assertEqual(self.invoke(program), b"100%\n%|42|%|%\ndone%\ntail%")

    def test_output_and_conversion_formats_are_independent(self):
        program = r'''BEGIN {
            print OFMT, CONVFMT
            OFMT="%.2f"; CONVFMT="%.3g"
            x=3.14159
            print x, (x ""), 2.0, -5
            print sprintf("%s|%.4f",x,x)
            a[x]=1
            for (k in a) print k, a[3.14], x=="3.14"
            CONVFMT="%.1f"; print x, (x ""), (x in a)
        }'''
        self.assertEqual(self.invoke(program),
                         b"%.6g %.6g\n3.14 3.14 2 -5\n3.14|3.1416\n3.14 1 1\n3.14 3.1 0\n")
        for args in (("-vOFMT=%.2f", "{print $1/$2}"), ("{print $1/$2}", "OFMT=%.2f")):
            self.assertEqual(self.invoke(*args, data=b"1 3\n5 3\n3 3\n"), b"0.33\n1.67\n1\n")
        self.assertEqual(self.invoke('BEGIN {OFMT="%+07.2f"; print 3.456, -3.456}'),
                         b"+003.46 -003.46\n")
        self.assertEqual(self.invoke('-v', 'CONVFMT=%.2f', '{ print ($1/3) "", $1 }',
                                     data=b"2.0\n"), b"0.67 2.0\n")
        self.assertEqual(self.invoke('BEGIN {OFMT="%.2f"; print 1/3, (OFMT="%.3g"), 1/7}'),
                         b"0.333 %.3g 0.143\n")

    def test_invalid_formats_and_record_variable_options_are_rejected(self):
        for name in ("OFMT", "CONVFMT"):
            for fmt in ("%s", "%d", "%g%g", "%.1025g", "%10000000f", "bad", "%"):
                self.assertEqual(self.invoke(f'BEGIN {{{name}="{fmt}"; print 1}}', status=2), b"")
        for name in ("NR", "FNR", "NF", "FILENAME", "RS"):
            arg = name + "=4"
            for args in (("-v", arg, "{print}"), ("-v" + arg, "{print}"), ("{print}", arg)):
                self.assertEqual(self.invoke(*args, data=b"no\n", status=2), b"")
        result = subprocess.run([self.exe, "-version"], capture_output=True, input=b"", timeout=5)
        self.assertEqual((result.returncode, result.stderr), (2, b"sawk: unknown option -version\n"))

    def test_for_in_keys_compare_as_strings(self):
        program = 'BEGIN { a[10]=1; a[9]=1; for (k in a) if (k<9) print k }'
        self.assertEqual(self.invoke(program), b"10\n")

    def test_composite_keys_use_the_current_subsep(self):
        program = r'''{ sum[$1,$2]+=$3 }
            END {
                print sum["east:blue"], (("east","blue") in sum)
                SUBSEP="-"
                print ("east","blue") in sum
                sum["east","blue",3]=9
                print sum["east-blue-3"], length(sum)
                delete sum["east","blue",3]
                print length(sum)
            }'''
        self.assertEqual(self.invoke("-vSUBSEP=:", program, data=b"east blue 2\neast blue 5\n"),
                         b"7 1\n0\n9 2\n1\n")
        self.assertEqual(self.invoke('BEGIN {CONVFMT="%.2f"; a[1/3,2]=5; for(k in a) print k}'),
                         b"0.33\x1c2\n")
        self.assertEqual(self.invoke('BEGIN {a[1/3, CONVFMT="%.1f", SUBSEP="-"]=1; for(k in a) print k}'),
                         b"0.3-%.1f--\n")
        for expr in ("a[1,]", "a[,2]", "(1,2)", "a[1,,2]"):
            self.assertEqual(self.invoke("BEGIN{x="+expr+"}", status=2), b"")

    def test_combined_reductions_preserve_final_scalars_and_keys(self):
        data = b"red -5 8 blue\nblue 4 6 red\nred 9 8 blue\nred 2 3 blue\n"
        self.assertEqual(self.invoke('$3>=6 {s+=$2*2; n++; seen++} END {print n,seen,s,s/n}',
                                     data=data), b"3 3 16 5.33333\n")
        self.assertEqual(self.invoke('{a[$1]+=$2; n++} END {print a["red"],a["blue"],n,length(a)}',
                                     data=data), b"6 4 4 2\n")
        self.assertEqual(self.invoke('{b=int($3/4); hist[b]++} END {print hist[0],hist[1],hist[2],b}',
                                     data=data), b"1 1 2 0\n")
        self.assertEqual(self.invoke('{n++; a[n]++} END {print n,a[1],a[4],length(a)}', data=data),
                         b"4 1 1 4\n")

    def test_projection_and_logical_guard_variations(self):
        data = b"r 21 a q\nb 4 z\ny 19 e w\nb 10 d t\n"
        self.assertEqual(self.invoke('{x=$1; print $3,x "-" $4,$2,$1,length($0)} END{print x}', data=data),
                         b"a r-q 21 r 8\nz b- 4 b 5\ne y-w 19 y 8\nd b-t 10 b 8\nb\n")
        self.assertEqual(self.invoke('NR%2==0 || NR==3 {print NR,$2,$3}', data=data),
                         b"2 4 z\n3 19 e\n4 10 d\n")
        self.assertEqual(self.invoke('$2>=10 && !seen[$1]++ {print NR,$1} END {print length(seen)}',
                                     data=data), b"1 r\n3 y\n4 b\n3\n")

    def test_lifetimes_across_chunks_and_mutable_slots(self):
        data = b"start alice\n" + b"row 1\n"*50000 + b"last bob"
        program = r'''NR==1 { user=toupper($2); names[1]=user }
            { $2=$2 "!"; saved=$0 }
            END { print user,names[1],saved,$2,FNR }'''
        self.assertEqual(self.invoke(program, data=data), b"ALICE ALICE last bob! bob! 50002\n")
        self.assertEqual(self.invoke('BEGIN {a["a"]=1; delete a["a"]; print length(a),("a" in a)}'),
                         b"0 0\n")

    def test_getline_keeps_or_replaces_the_record(self):
        script = r'''{ ok=getline more
                       print NR,FNR,ok,NF,$0,"[" more "]" }'''
        self.assertEqual(self.invoke(script, data=b"north 7\nextra\nsouth 3"),
                         b"2 2 1 2 north 7 [extra]\n3 3 0 2 south 3 [extra]\n")
        self.assertEqual(self.invoke('NR==1 {getline; print NR,NF,$2} END {print NR,$0}',
                                     data=b"first\na b c\nlast"), b"2 3 b\n3 last\n")
        self.assertEqual(self.invoke('BEGIN {n=getline x; print n,NR,length(x)}'), b"0 0 0\n")

    def test_getline_crosses_chunks_and_preserves_empty_lines(self):
        sizes = [65535, 0, 65536, 131079, 12]
        data = b"\n".join(b"t"*n for n in sizes)
        expected = b"".join(f"{i} {n}\n".encode() for i, n in enumerate(sizes, 1))
        self.assertEqual(self.invoke('BEGIN {while ((getline row)>0) print NR,length(row)}',
                                     data=data), expected)

    def test_positional_assignments_and_getline_cross_files(self):
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "words"
            second = Path(directory) / "list"
            first.write_bytes(b"a left\nb right\nc first")
            second.write_bytes(b"final,one\nother,two")
            args = ["tag=old", first, "FS=,", "tag=new", second, "tag=done"]
            script = 'BEGIN {print tag} FNR==1 {print tag,NR,$2} END {print tag,NR,FNR}'
            self.assertEqual(self.invoke(script, *args), b"\nold 1 left\nnew 4 one\ndone 5 2\n")
            script = 'NR==3 {if(getline other) print tag,NR,FNR,$2,other} {print $1}'
            self.assertEqual(self.invoke(script, *args), b"a\nb\nnew 4 1 first final,one\nc\nother\n")
            self.assertEqual(self.invoke('BEGIN {while(getline) print tag,FNR,$2}', *args),
                             b"old 1 left\nold 2 right\nold 3 first\nnew 1 one\nnew 2 two\n")
            self.assertEqual(self.invoke('END {print NF,$2}', first, 'FS=,'), b"2 first\n")
            self.assertEqual(self.invoke('BEGIN {getline v} END {print NF,$2}', first, 'FS=,'),
                             b"2 first\n")
            # A getline in END can reach FS=, while the record from before
            # exit is still current. The next rule keeps its old fields.
            self.assertEqual(self.invoke('NR==3 {exit} END {getline; print NF,$1} END {print NF,$1}',
                                         first, 'FS=,'), b"2 c\n2 c\n")
            self.assertEqual(self.invoke('BEGIN {getline x}', Path(directory)/"missing", status=2), b"")
        self.assertEqual(self.invoke('{print prefix,$2}', 'prefix=tag', 'FS=:', data=b"a:b"),
                         b"tag b\n")

    def test_per_file_counters_and_lookup_tables(self):
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "rates"
            second = Path(directory) / "items"
            first.write_bytes(b"red:2.25\nblue:1.50")
            second.write_bytes(b"c,a\nb,a\na,z\n")
            script = '''FNR==NR { rate[$1]=$2; next }
                        { if ($2=="a") paid+=rate["red"]; else paid+=rate["blue"] }
                        END { print NR,FNR,paid }'''
            self.assertEqual(self.invoke("-F:", script, first, "FS=,", second), b"5 3 6\n")
            script = 'FNR>=NR { n[$2]++; next } FNR <= 1 {print $2,n[$2]}'
            self.assertEqual(self.invoke("-F,", script, second, second), b"a 2\n")

    def test_conditional_groups_and_multiple_rules(self):
        data = b"group,amount,class\npen,2.5,x\npen,1,y\nbox,4,x\nbox,2,z\n"
        script = '''NR>1 {
            count[$1]++; amount[$1]+=$2
            if ($3=="x") { a[$1]+=$2; if ($2>3) large[$1]++ }
            else if ($3=="y") b[$1]++
            else c[$1]++
        }
        END {for (k in count) print k,count[k],amount[k],a[k],large[k]+0,b[k]+0,c[k]+0}'''
        self.assertEqual(sorted(self.invoke("-F,", script, data=data).splitlines()),
                         [b"box 2 6 4 1 0 1", b"pen 2 3.5 2.5 0 1 0"])
        script = 'NR>1 {total+=$2} NR>1 && $2>=minimum {big++} END {print total,big}'
        self.assertEqual(self.invoke("-F,", "-v", "minimum=2.5", script, data=data), b"9.5 2\n")

    def test_subsep_distinguishes_compound_keys(self):
        rows = b"ab c 2\na bc 3\nab c 5\n"
        program = r'''{ key=$1 SUBSEP $2; qty[key]+=$3 }
            END {for (k in qty) {n=split(k, fields, SUBSEP); print n,fields[1],fields[2],qty[k]}}'''
        self.assertEqual(self.invoke('BEGIN { print SUBSEP }'), b"\x1c\n")
        for args in ((), ("-v", "SUBSEP=:")):
            with self.subTest(args=args):
                out = self.invoke(*args, program, data=rows)
                self.assertEqual(sorted(out.splitlines()), [b"2 a bc 3", b"2 ab c 7"])

    def test_map_updates_inside_short_circuit_predicates(self):
        rows = b"red skip 4\nred ok 2\nred ok 6\nink ok 1\nink ok 9\n"
        script = '''$2 == "ok" && $3 > 1 && !seen[$1]++ { print NR,"[" $1 ":" $3 "]" }
                    END {print seen["red"],seen["ink"]}'''
        self.assertEqual(self.invoke(script, data=rows), b"2 [red:2]\n5 [ink:9]\n2 1\n")
        script = '''$2=="skip" || ++n[$1] {print NR}
                    END {print n["red"],n["ink"]}'''
        self.assertEqual(self.invoke(script, data=rows), b"1\n2\n3\n4\n5\n2 2\n")
        self.assertEqual(self.invoke('{a[$1]++} ! --a[$1] {print $2}', data=b"a yes\nb ok"),
                         b"yes\nok\n")

    def test_variable_map_keys_are_read_at_each_operation(self):
        script = '''BEGIN { k="cold" }
            { qty[k]+=$1; k=$2; qty[k]++; if(!(k in first)) first[k]=$1
              last[k]=$1; copy[k]=k }
            END {print qty["cold"],qty["hot"],first["hot"],last["hot"],copy["cold"]}'''
        self.assertEqual(self.invoke(script, data=b"2 hot\n3 cold\n4 hot"), b"7 5 2 4 cold\n")
        script = '''{ k=$1; tally[k]++; first[NR]=k; count[NF]+=FNR; if(k in tally) last[k]=NR }
            END {print tally[7],tally["007"],first[2],count[1],count[2],last[7],last["007"]}'''
        self.assertEqual(self.invoke(script, data=b"007 x\n7\n007\n7 x"), b"2 2 7 5 5 4 3\n")

    def test_filename_keys_and_ordered_index_updates(self):
        # Compute the field before incrementing its index in the subscript.
        self.assertEqual(self.invoke('{ a[++n]=$n } END { for (i=1; i<=n; i++) print a[i] }',
                                     data=b"a b c\nd e f\ng h i\n"), b"a b c\nd\nh\n")
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "a"
            second = Path(directory) / "b"
            first.write_bytes(b"one 9\ntwo 2\nthree 1")
            second.write_bytes(b"four 7")
            script = '''FNR==1 { paths[++n]=FILENAME }
                { amount[FILENAME]+=$2; pos[indexer++]=indexer; name[n]=$1 }
                END { for(i=1;i<=n;i++) print paths[i],amount[paths[i]],name[i]
                      print pos[0],pos[3] }'''
            expected = f"{first} 12 three\n{second} 7 four\n1 4\n".encode()
            self.assertEqual(self.invoke(script, first, second), expected)

    def test_group_order_membership_and_extrema(self):
        data = b"coal 007\nsalt 9\ncoal 6\nsalt 11\n"
        script = '''{ if (!($1 in n)) seq[++size]=$1
                      n[$1]++; score[$1]+=$2
                      if ($2 > maxval[$1]) maxval[$1]=$2 }
                    END {for (i=1;i<=size;i++) {
                        key=seq[i]; print key,n[key],score[key],maxval[key]
                    }}'''
        self.assertEqual(self.invoke(script, data=data), b"coal 2 13 007\nsalt 2 20 11\n")
        self.assertEqual(self.invoke('{q[indexer++]=$1} END {print indexer,q[0],q[1]}',
                                     data=b"first\nsecond"), b"2 first second\n")

    def test_guarded_field_edits_and_dynamic_separators(self):
        program = r'''BEGIN {FS=OFS=","}
            NR>1 && $1==label && $2!="ignore" {
                gsub(/-/,":",$2); $3=tolower($3)
                print $2,$3,sprintf("%.1f",$4*$5)
            }
            END {print NR,$2}'''
        data = b"label,name,kind,count,price\nok,a-b,Sale,2,2.75\nok,ignore,Bad,7,8\nno,c,Other,1,2\n"
        self.assertEqual(self.invoke("-v", "label=ok", program, data=data), b"a:b,sale,5.5\n4,c\n")
        program = '''BEGIN {FS=","}
            $1=="keep" && $2!="skip" {
                print NF,$2
                if (NR==1) FS="[:|]+"; else FS=";"
            }'''
        self.assertEqual(self.invoke(program, data=b"keep,first\nkeep::second\nkeep;third"),
                         b"2 first\n2 second\n2 third\n")

    def test_decimal_guards_and_short_circuit_updates(self):
        script = '''$1=="on" && ($2-$3>gap || $3-$2>gap) {print NR,$2-$3,$4}
                    ($1=="off" || $2>0) && $4!="drop" {n++}
                    END {print n}'''
        data = b"on 5.25 4 keep\noff 0 1 keep\non -4 -1 keep\non 0 2 drop\n"
        self.assertEqual(self.invoke("-v", "gap=1.25", script, data=data), b"3 -3 keep\n4 -2 drop\n2\n")

    def test_literal_substitutions_and_range_boundaries(self):
        script = r'''{label=$2; gsub(/\[|\]/,"",label); sub(/^id-/,"item:",label)
                       if ($1=="up" || $1=="down") print NR,label}'''
        data = b"up [id-one]\nnone [id-two]\ndown [id-three]\n"
        self.assertEqual(self.invoke(script, data=data), b"1 item:one\n3 item:three\n")
        script = r'''/^open / {title=$2}
                      /^open /,/^end/ {if ($1=="warn") {sub(/^warn /,""); print title,$0}}'''
        data = b"warn outside\nopen AA\nwarn too hot\nend\nwarn ignore\nopen BB\nwarn ok\n"
        self.assertEqual(self.invoke(script, data=data), b"AA too hot\nBB ok\n")
        self.assertEqual(self.invoke(r'{print match($0,/end$/),RSTART,RLENGTH}', data=b"the end\nno"),
                         b"5 5 3\n0 0 -1\n")

    def test_computed_reduce_resets_field_cache_for_end(self):
        # Bug 1: computed reduce skipped trailing non-matching rows with stale field_spans.
        for flags, prog, data, expected in (
            (("-F,",), '/keep/ { c[tolower($1)]++ } END { print "[" $1 "]", "[" $2 "]" }',
             b"keep_very_long,alpha\nx,b\n", b"[x] [b]\n"),
            (("-F,",), '/keep/ { c[tolower($1)]++ } END { print "[" $1 "]", "[" $2 "]" }',
             b"keep_very_long,alpha\n\n", b"[] []\n"),
            (("-F,",), '/keep/ { c[tolower($1)]++ } END { print NF, "[" $1 "]" }',
             b"keep_very_long,a,b,c\nx\n", b"1 [x]\n"),
            ((), '/keep/ { c[tolower($1)]++ } END { print "[" $1 "]", "[" $2 "]" }',
             b"keep_long_word  second\na\n", b"[a] []\n"),
            ((), '/keep/ { c[tolower($1)]++ } END { print "[" $1 "]", "[" $2 "]" }',
             b"   keep_long_word  second\n012345678901234567890123456789\n",
             b"[012345678901234567890123456789] []\n"),
            (("-F,",), '/keep/ { c[tolower($1)]++ } END { print "[" $1 "]", "[" $2 "]" }',
             b"keep_long,b\nx_not_long_enough,c\n", b"[x_not_long_enough] [c]\n"),
        ):
            with self.subTest(flags=flags, data=data):
                self.assertEqual(self.invoke(*flags, prog, data=data), expected)

    def test_loop_preserves_string_keys_truth_and_field_values(self):
        # Bug 2 & bonus: non-numeric array keys, static $1 keys, string array/field reads.
        for prog, data, expected in (
            ('BEGIN { s = "alice"; for (i = 1; i <= 3; i++) a[s]++; for (k in a) print k, a[k] }',
             b"", b"alice 3\n"),
            ('BEGIN { s = "01"; for (i = 1; i <= 2; i++) a[s]++; for (k in a) print k, a[k] }',
             b"", b"01 2\n"),
            ('{ for (i = 1; i <= 3; i++) a[$1]++ } END { for (k in a) print k, a[k] }',
             b"alice\n", b"alice 3\n"),
            ('BEGIN { s = "foo"; for (i = 1; i <= 2; i++) a[s] -= 3; for (k in a) print k, a[k] }',
             b"", b"foo -6\n"),
            ('BEGIN { a["alice"] = 7; a["0"] = 99; s = "alice"; for (i = 1; i <= 2; i++) sum += a[s]; print sum }',
             b"", b"14\n"),
            ('BEGIN { a["foo"] = 7; a["0"] = 99 } { for (i = 1; i <= 1; i++) x += a[$1] } END { print x }',
             b"foo\n", b"7\n"),
            ('BEGIN { for (i = 1; i <= 3; i++) { s = "k" i; if (i == 2) a[s] += 10 } for (k in a) print k, a[k] }',
             b"", b"k2 10\n"),
            ('BEGIN { s = "foo"; a[s] = 2; for (i = 1; i <= 3; i++) a[s]++; print a["foo"], a["0"] }',
             b"", b"5 \n"),
            ('{ for (i = 1; i <= 1; i++) x = $1 } END { print x }',
             b"alice\n", b"alice\n"),
            ('BEGIN { a[1] = "alice"; for (i = 1; i <= 1; i++) x = a[i]; print x }',
             b"", b"alice\n"),
        ):
            with self.subTest(prog=prog):
                self.assertEqual(self.invoke(prog, data=data), expected)

        # Bug 3: string/field AWK truthiness in if, !, &&, ||.
        for prog, data, expected in (
            ('BEGIN { for (i = 1; i <= 3; i++) { s = "a" i; if (s) c++ } print c+0 }', b"", b"3\n"),
            ('BEGIN { s = "0"; for (i = 1; i <= 2; i++) { if (s) c++ } print c+0 }', b"", b"2\n"),
            ('BEGIN { s = "0.0"; for (i = 1; i <= 1; i++) { if (s) c++ } print c+0 }', b"", b"1\n"),
            ('BEGIN { s = "abc"; for (i = 1; i <= 2; i++) { if (!s) c++ } print c+0 }', b"", b"0\n"),
            ('BEGIN { s = "abc"; for (i = 1; i <= 2; i++) { x = (s && 1); c += x } print c+0 }', b"", b"2\n"),
            ('BEGIN { s = "abc"; for (i = 1; i <= 1; i++) { x = (0 || s) } print x }', b"", b"1\n"),
            ('BEGIN { s = "abc"; for (i = 1; i <= 1; i++) { x = !!s } print x }', b"", b"1\n"),
            ('{ for (i = 1; i <= NF; i++) { if ($i) c++ } } END { print c+0 }', b"hello world 0\n", b"2\n"),
            ('{ for (i = 1; i <= 1; i++) { if ($1) c++ } } END { print c+0 }', b"abc\n", b"1\n"),
        ):
            with self.subTest(prog=prog):
                self.assertEqual(self.invoke(prog, data=data), expected)

    def test_loop_nan_bounds_and_string_initializers(self):
        # Bug 4: De Morgan inversion breaks ordered comparisons on NaN.
        for op in ("<", "<=", ">", ">="):
            with self.subTest(op=op):
                prog = f'BEGIN {{ x = 1e309 - 1e309; for (i = 1; i <= 1; i++) {{ if (!(int(x) {op} 1)) c++ }} print c+0 }}'
                self.assertEqual(self.invoke(prog), b"1\n")
        self.assertEqual(self.invoke('BEGIN { x = 1e309 - 1e309; for (i = 1; i <= 1; i++) { if (int(x) < 1 || 0) c++ } print c+0 }'), b"0\n")
        self.assertEqual(self.invoke('BEGIN { x = 1e309 - 1e309; for (i = 1; i <= 1; i++) { r = (int(x) < 1 || 0) } print r }'), b"0\n")

        # Bug 5: mutating bound expressions must not use a stale cached counter.
        self.assertEqual(self.invoke('function f() { i = 99; return 3 } BEGIN { for (i = 1; i <= f(); i++) { c++ } print c, i }'), b" 99\n")
        self.assertEqual(self.invoke('BEGIN { for (i = 1; i <= sub(/1/, "9", i) + 2; i++) c++; print c, i }'), b" 9\n")

        # Bug 6: string loop initializers keep their string form before step.
        self.assertEqual(self.invoke('BEGIN { s = "01"; for (i = s; i < 0; i++) x = 1; print i }'), b"01\n")
        self.assertEqual(self.invoke('BEGIN { s = "007"; for (i = s; i < 0; i++) n = 1; print length(i), i }'), b"3 007\n")
        self.assertEqual(self.invoke('BEGIN { for (i = "01"; i <= 1; i++) x = length(i); print x }'), b"2\n")
        self.assertEqual(self.invoke('BEGIN { s = "01"; for (i = s; i <= 1; i++) x = "a" i; print x }'), b"a01\n")
        self.assertEqual(self.invoke('{ for (i = $1; i <= 1; i++) x = length(i); print x }', data=b"01\n"), b"2\n")

    def test_group_fields_counter_collision_and_printf_extra_args(self):
        # Bug 7: counter variable also incremented in extra.counts must not use scan_group_fields.
        self.assertEqual(self.invoke('{ i++; for (i = 1; i <= NF; i++) a[$i]++ } END { print i }',
                                     data=b"x y z\nx y z\n"), b"4\n")
        self.assertEqual(self.invoke('{ ++i; for (i = 1; i <= NF; i++) a[$i]++ } END { print i }',
                                     data=b"x y\nx\n"), b"2\n")
        self.assertEqual(self.invoke('{ n++; i++; for (i = 1; i <= NF; i++) a[$i]++ } END { print n, i }',
                                     data=b"a b\na b c\n"), b"2 4\n")

        # Bug 8: unused extra printf arguments still evaluate (and report runtime errors).
        for prog in ('{ printf "%d\\n", $1, $1/$2 }', '{ printf "ok\\n", $1/$2 }'):
            with self.subTest(prog=prog):
                self.assertEqual(self.invoke(prog, data=b"10 0\n", status=2), b"")

    def test_begin_printf_flushes_before_blocking_pipe_read(self):
        with subprocess.Popen(
                [self.exe, 'BEGIN { printf "prompt> " } { print }'],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                self.assertTrue(select.select([proc.stdout], [], [], 3)[0])
                self.assertEqual(os.read(proc.stdout.fileno(), 64), b"prompt> ")
                out, err = proc.communicate(b"hello\n", timeout=5)
                self.assertEqual((proc.returncode, out, err), (0, b"hello\n", b""))
            finally:
                if proc.poll() is None:
                    proc.kill()

    def test_format_signed_edge_cases(self):
        prog = r'''BEGIN {
            printf "%d|%i|%d|%d|%d|%d|%d|%d\n", -0.0, 0.0, -0.9, 0.9, -42.7, 42.7, 1e999-1e999, 1e999
            printf "%d|%d|%d|%d\n", -1e999, -9223372036854775808, 9223372036854774784, 9223372036854775808
            printf "[%05d][%-5d][%+d][% d][%.0d][%.4d]\n", -7, 7, 7, 7, 0, -12
            printf "%d|%d|%d\n", "007", "", "abc"
        }'''
        self.assertEqual(
            self.invoke(prog),
            b"0|0|0|0|-42|42|" + NAN + b"|+inf\n"
            b"-inf|-9223372036854775808|9223372036854774784|9223372036854775808\n"
            b"[-0007][7    ][+7][ 7][][-0012]\n"
            b"7|0|0\n",
        )

    def test_prefilter_patterns_and_mode6_substitutions(self):
        data = b"a\nb\nab\nabc\nbc\nxxbc\naabc\naabbc\nabbc\n]abc\na]cd\n|abc\n(?abc\n```sh\nx ```sh\n```bash\n```\n"
        cases = [
            (r'/^a|b/ { print $0 }', b"a\nb\nab\nabc\nbc\nxxbc\naabc\naabbc\nabbc\n]abc\na]cd\n|abc\n(?abc\n```bash\n"),
            (r'/^(a|b)/ { print $0 }', b"a\nb\nab\nabc\nbc\naabc\naabbc\nabbc\na]cd\n"),
            (r'/^abc?/ { print $0 }', b"ab\nabc\nabbc\n"),
            (r'/^a*bc/ { print $0 }', b"abc\nbc\naabc\n"),
            (r'/^a+bc/ { print $0 }', b"abc\naabc\n"),
            (r'/^```(sh|bash)$/ { print $0 }', b"```sh\n```bash\n"),
            (r'/[^]]abc/ { print $0 }', b"aabc\n|abc\n(?abc\n"),
            (r'/[]ab]cd/ { print $0 }', b"a]cd\n"),
            (r'/[|]abc/ { print $0 }', b"|abc\n"),
            (r'/[(?]abc/ { print $0 }', b"(?abc\n"),
            (r'/^ab{0,2}c/ { print $0 }', b"abc\nabbc\n"),
            (r'/^ab{2}c/ { print $0 }', b"abbc\n"),
        ]
        for prog, want in cases:
            with self.subTest(prog=prog):
                self.assertEqual(self.invoke(prog, data=data), want)

        # Mode 6 (/c[^c]*$/) in sub, gsub, match, and guarded rules (with &, \&, \\, empty, no-match).
        names = b"foo.bar.py\n.hidden\ntrailing.\nnodot\na/b/c\na$b$c\na[b[c\n"
        self.assertEqual(
            self.invoke(r'{ x = $0; c = sub(/\.[^.]*$/, "", x); print c, x }', data=names),
            b"1 foo.bar\n1 \n1 trailing\n0 nodot\n0 a/b/c\n0 a$b$c\n0 a[b[c\n",
        )
        self.assertEqual(
            self.invoke(r'{ x = $0; c = gsub(/\.[^.]*$/, "[&]", x); print c, x }', data=names),
            b"1 foo.bar[.py]\n1 [.hidden]\n1 trailing[.]\n0 nodot\n0 a/b/c\n0 a$b$c\n0 a[b[c\n",
        )
        self.assertEqual(
            self.invoke(r'{ x = $0; c = sub(/\.[^.]*$/, "\\&", x); print c, x }', data=names),
            b"1 foo.bar&\n1 &\n1 trailing&\n0 nodot\n0 a/b/c\n0 a$b$c\n0 a[b[c\n",
        )
        self.assertEqual(
            self.invoke(r'{ x = $0; c = sub(/\.[^.]*$/, "\\\\&", x); print c, x }', data=names),
            b"1 foo.bar\\.py\n1 \\.hidden\n1 trailing\\.\n0 nodot\n0 a/b/c\n0 a$b$c\n0 a[b[c\n",
        )
        self.assertEqual(
            self.invoke("--posix", r'{ x = $0; c = sub(/\.[^.]*$/, "\\\\_", x); print c, x }', data=b"a.b\nc\n"),
            b"1 a\\_\n0 c\n",
        )
        self.assertEqual(
            self.invoke(r'{ m = match($0, /\.[^.]*$/); print m, RSTART, RLENGTH }', data=b"a.b.c\n.x\nnodot\n"),
            b"4 4 2\n1 1 2\n0 0 -1\n",
        )
        self.assertEqual(
            self.invoke(r'{ x = $0; c = sub(/\/[^/]*$/, "", x); print c, x }', data=b"a/b/c\nflat\n"),
            b"1 a/b\n0 flat\n",
        )
        self.assertEqual(
            self.invoke(r'/\.[^.]*$/ { print $0 }', data=b"a.b\nnodot\nc.\n"),
            b"a.b\nc.\n",
        )
        self.assertEqual(
            self.invoke(r'$0 ~ /^```/ { print NR }', data=b"x ```\n```sh\nplain\n"),
            b"2\n",
        )
        self.assertEqual(
            self.invoke(r'$0 !~ /^```/ { print NR }', data=b"x ```\n```sh\nplain\n"),
            b"1\n3\n",
        )

    def test_prefilter_range_chunks_multifile_and_guards(self):
        with tempfile.TemporaryDirectory() as directory:
            f1 = Path(directory) / "f1"
            f2 = Path(directory) / "f2"
            filler = b"plain filler line 12345 foo bar\n"
            f1.write_bytes(filler * 9000 + b"```sh\necho one\n```\n" + filler * 200 + b"```bash\necho two\n")
            f2.write_bytes(b"echo three\n```\n" + filler * 100 + b"last alpha beta")
            prog = (
                r'/^```(sh|bash)$/, /^```$/ { if ($0 !~ /^```/) { n++; print NR, FNR, $0 } } '
                r'END { print n+0, NR, FNR, $0, $1, $2, NF }'
            )
            self.assertEqual(
                self.invoke(prog, f1, f2),
                b"9002 9002 echo one\n"
                b"9205 9205 echo two\n"
                b"9206 1 echo three\n"
                b"3 9308 103 last alpha beta last alpha 3\n",
            )
            # Same-line open and close runs once and closes immediately.
            f1.write_bytes(b"skip\nopen close\nmid\n")
            self.assertEqual(
                self.invoke(r'/^open/, /close/ { n++; print NR, $0 } END { print n+0, NR, $0 }', f1),
                b"2 open close\n1 3 mid\n",
            )
            # Zero matches still leave exact NR/FNR/$0/$1/NF for END.
            f1.write_bytes(b"one two\nthree four five")
            self.assertEqual(
                self.invoke(r'/^```(sh|bash)$/, /^```$/ { n++ } END { print n+0, NR, FNR, $0, $1, $2, NF }', f1),
                b"0 2 2 three four five three four 3\n",
            )
            # Dense matches (>64 hits) trigger adaptive bailout with exact output.
            f1.write_bytes(b"```sh\necho x\n```\n" * 100)
            self.assertEqual(
                self.invoke(r'/^```(sh|bash)$/, /^```$/ { if ($0 !~ /^```/) n++ } END { print n+0, NR, $0 }', f1),
                b"100 300 ```\n",
            )
            # Field-anchored $2 ~ /^err/ must NOT skip mid-line matches as mode 2.
            f1.write_bytes(b"a err1\nb xerr2\nc err3\n")
            self.assertEqual(
                self.invoke(r'$2 ~ /^err/ { n++; print NR } END { print n+0, NR, $1 }', f1),
                b"1\n3\n2 3 c\n",
            )
            # Last matched line edits survive for END; earlier matched edits do not leak past non-match.
            f1.write_bytes(b"```sh a\nplain b\n")
            self.assertEqual(
                self.invoke(r'/^```sh/ { $1 = "Z" } END { print $1, $2, NF }', f1),
                b"plain b 2\n",
            )
            f1.write_bytes(b"plain b\n```sh a\n")
            self.assertEqual(
                self.invoke(r'/^```sh/ { $1 = "Z" } END { print $1, $2, NF }', f1),
                b"Z a 2\n",
            )
            # Range rule with non-regex end expression.
            f1.write_bytes(b"a\n```sh\nb\nc\nd\n")
            self.assertEqual(
                self.invoke(r'/^```sh/, NR == 4 { n++; print NR, $0 } END { print n+0, NR, $0 }', f1),
                b"2 ```sh\n3 b\n4 c\n3 5 d\n",
            )

    def test_split_dense_cache_delete_and_empty(self):
        long_in = b".".join(f"f{i}".encode() for i in range(1, 71)) + b"\n"
        prog = (
            r'{ n = split($0, p, "."); print n, length(p), p[1], p[64], p[70]; '
            r'delete p[2]; print (2 in p), length(p); '
            r'n2 = split("x.y", p, "."); print n2, (2 in p), (3 in p), length(p); '
            r'n3 = split("", p, "."); print n3, (1 in p), length(p) }'
        )
        self.assertEqual(
            self.invoke(prog, data=long_in),
            b"70 70 f1 f64 f70\n0 69\n2 1 0 2\n0 0 0\n",
        )
        self.assertEqual(
            self.invoke(r'{ n = split(p[2], p, "."); print n, p[1], p[2] }', data=b"a.b\n"),
            b"0  \n",
        )
        self.assertEqual(
            self.invoke(r'BEGIN { split("x.y.z", p, "."); n = split(p[2], p, "."); print n, p[1] }'),
            b"1 y\n",
        )
        self.assertEqual(
            self.invoke(r'{ n = split($0, p, /\./); print n, p[1], p[n] }', data=b"a.b.c\n"),
            b"3 a c\n",
        )

    def test_vm_semantics_nan_strings_in_and_guards(self):
        # Only the read of a[k] inserts an element. Testing k in a leaves the array alone.
        self.assertEqual(
            self.invoke(r'BEGIN { a["z"] = 1; delete a["z"] } { s = $1; v = $2 + 0; if (!(s in a)) z++ } END { print z+0, length(a), ("x" in a) }',
                        data=b"x 1\ny 2\nx 3\n"),
            b"3 0 0\n",
        )
        self.assertEqual(
            self.invoke(r'BEGIN { a["z"] = 1; delete a["z"] } { s = $1; v = $2 + 0; x = a[s] } END { print length(a), ("x" in a), ("y" in a) }',
                        data=b"x 1\ny 2\n"),
            b"2 1 1\n",
        )
        # NaN ordered comparisons must not invert via De Morgan.
        self.assertEqual(
            self.invoke(r'{ s = $1; v = ($2 == "nan") ? (1e999 - 1e999) : ($2 + 0); if (!(s in n)) { lo[s] = v; hi[s] = v } n[s]++; if (v < lo[s]) lo[s] = v; if (!(v < lo[s])) ge++; if (v > hi[s]) hi[s] = v } END { print n["a"], lo["a"], hi["a"], ge+0 }',
                        data=b"a 10\na nan\na 2\n"),
            b"3 2 10 3\n",
        )
        # String vs numeric comparisons inside VM.
        self.assertEqual(
            self.invoke(r'{ x = $1; y = $2; v = $3 + 0; if (x < y) lt++; if ("10" < "2") slt++; if (10 < "2") nslt++; if (x == y) eq++ } END { print lt+0, slt+0, nslt+0, eq+0 }',
                        data=b"10 2 1\n007 7 1\n"),
            b"0 2 2 1\n",
        )
        # Group key overwritten inside `if (s in a)` and inside `sub` RHS must not reuse stale cur_grp.
        self.assertEqual(
            self.invoke(r'{ s = $1; v = $2 + 0; if (s in a) { s = "other" }; a[s]++ } END { print a["a"]+0, a["b"]+0, a["other"]+0 }',
                        data=b"a 1\na 2\nb 3\na 4\n"),
            b"1 1 2\n",
        )
        self.assertEqual(
            self.invoke(r'{ s = $1; v = $2 + 0; a[s] = sub(/a/, "z", s) } END { print s, a["a"]+0, a["b"]+0, a["z"]+0 }',
                        data=b"a 1\nb 2\n"),
            b"b 1 0 0\n",
        )
        # Short-circuit && / || over `in` inside VM.
        self.assertEqual(
            self.invoke(r'BEGIN { b["z"] = 1; delete b["z"] } { s = $1; t = $2; v = $3 + 0; if (t == "ok" || (s in a)) a[s]++; if (t == "no" && (s in b)) b[s]++ } END { print a["k1"]+0, a["k2"]+0, length(b) }',
                        data=b"k1 ok 1\nk1 no 2\nk2 ok 3\nk2 no 4\n"),
            b"2 2 0\n",
        )
        # Division / modulo by zero inside VM flushes dirty scalars before status 2.
        for op in ("/", "%"):
            with self.subTest(op=op):
                proc = subprocess.run(
                    [self.exe, f'{{ s += $1; n++; x = $1 {op} $2 }} END {{ print s+0, n+0 }}'],
                    input=b"3 2\n5 0\n", capture_output=True, timeout=5,
                )
                self.assertEqual(proc.returncode, 2)
                self.assertEqual(proc.stdout, b"")
                self.assertTrue(proc.stderr.startswith(b"sawk: "), proc.stderr)
        # A positional assignment to CONVFMT affects keys in the next file.
        with tempfile.TemporaryDirectory() as directory:
            f1 = Path(directory) / "f1"
            f2 = Path(directory) / "f2"
            f1.write_bytes(b"1.234567\n")
            f2.write_bytes(b"2.345678\n")
            self.assertEqual(
                sorted(self.invoke(
                    r'{ s = $1; v = $1 + 0; a[v] = s } END { for (k in a) print k, a[k] }',
                    f1, "CONVFMT=%.2f", f2,
                ).splitlines()),
                [b"1.23457 1.234567", b"2.35 2.345678"],
            )
        # VM split + p[n] + toupper + mode 6 sub + printf + length + substr.
        self.assertEqual(
            self.invoke(
                r'{ n = split($0, p, "."); ext = n > 1 ? toupper(p[n]) : "NONE"; stem = $0; sub(/\.[^.]*$/, "", stem); printf "%d %s %s %d %s\n", NR, ext, stem, length(stem), substr(stem, 1, 3) }',
                data=b"foo.bar.py\nMakefile\n.env\n\na.\n",
            ),
            b"1 PY foo.bar 7 foo\n2 NONE Makefile 8 Mak\n3 ENV  0 \n4 NONE  0 \n5  a 1 a\n",
        )
        # A failing extra argument must leave no partial printf output.
        self.assertEqual(
            self.invoke(r'{ s += $1; printf "%d\n", $1, $1/$2 }', data=b"1e40 0\n", status=2),
            b"",
        )
        self.assertEqual(
            self.invoke(r'{ printf "%u\n", $1 }', data=b"1e40 0\n"),
            b"1e+40\n",
        )

    def test_vm_sub_zero_len_and_nested_side_effects(self):
        # Bug 1: Zero-length literal regexes must never use replace_literal in VM.
        self.assertEqual(
            self.invoke(
                r'{ s = $0; c1 = sub(/^/, "X", s); s2 = $0; c2 = gsub(/^/, "X", s2); '
                r's3 = $0; c3 = sub(/$/, "X", s3); s4 = $0; c4 = gsub(/$/, "X", s4); '
                r's5 = $0; c5 = sub(/^$/, "X", s5); s6 = $0; c6 = gsub(/^$/, "X", s6); '
                r's7 = $0; c7 = sub(//, "X", s7); s8 = $0; c8 = gsub(//, "X", s8); '
                r'print c1, s, c2, s2, c3, s3, c4, s4, c5, s5, c6, s6, c7, s7, c8, s8 }',
                data=b"\na\nab\n",
            ),
            b"1 X 1 X 1 X 1 X 1 X 1 X 1 X 1 X\n"
            b"1 Xa 1 Xa 1 aX 1 aX 0 a 0 a 1 Xa 2 XaX\n"
            b"1 Xab 1 Xab 1 abX 1 abX 0 ab 0 ab 1 Xab 3 XaXbX\n",
        )
        # Bug 2: sub/gsub inside if / ! / && / || / ?: with bound array group key a[s].
        self.assertEqual(
            self.invoke(
                r'{ s = $1; a[s] = 1; if (sub(/a/, "z", s)) { a[s] = 99 }; print s, a["a"]+0, a["z"]+0 }',
                data=b"a\nb\n",
            ),
            b"z 1 99\nb 1 99\n",
        )
        self.assertEqual(
            self.invoke(
                r'{ s = $1; a[s] = 1; if (!sub(/a/, "z", s)) { x = 1 }; a[s] += 10; print s, a["a"]+0, a["z"]+0 }',
                data=b"a\nb\n",
            ),
            b"z 1 10\nb 1 10\n",
        )
        self.assertEqual(
            self.invoke(
                r'{ s = $1; a[s] = 1; if (sub(/a/, "z", s) && 1) { a[s] += 10 }; a[s] += 100; print s, a["a"]+0, a["z"]+0 }',
                data=b"a\nb\n",
            ),
            b"z 1 110\nb 1 110\n",
        )
        self.assertEqual(
            self.invoke(
                r'{ s = $1; a[s] = 1; if ($2 == "y" || sub(/a/, "z", s)) { a[s] += 5 }; a[s] += 10; print s, a["a"]+0, a["z"]+0 }',
                data=b"a n\na y\n",
            ),
            b"z 1 15\na 16 15\n",
        )
        self.assertEqual(
            self.invoke(
                r'{ s = $1; a[s] = 1; x = ($2 == "y" ? sub(/a/, "z", s) : sub(/b/, "w", s)); a[s] += 10; print x, s, a["a"]+0, a["b"]+0, a["z"]+0, a["w"]+0 }',
                data=b"a y\nb n\n",
            ),
            b"1 z 1 0 10 0\n1 w 1 1 10 10\n",
        )
        # Bug 3: sub/gsub alongside live s in printf, +, ==, substr, and s = sub(/a/, "z", s).
        self.assertEqual(
            self.invoke(
                r'{ s = $1; printf "%s %d %s\n", s, sub(/a/, "z", s), s }',
                data=b"abc\nbbb\n",
            ),
            b"abc 1 zbc\nbbb 0 bbb\n",
        )
        self.assertEqual(
            self.invoke(
                r'{ s = $1; x = s + sub(/1/, "9", s); print x, s }',
                data=b"10\n20\n",
            ),
            b"11 90\n20 20\n",
        )
        self.assertEqual(
            self.invoke(
                r'{ s = $1; x = (s == sub(/1/, "9", s)); print x, s }',
                data=b"1\n2\n",
            ),
            b"1 9\n0 2\n",
        )
        self.assertEqual(
            self.invoke(
                r'{ s = $1; x = substr(s, 1, sub(/a/, "zzzz", s) + 2); print x, s }',
                data=b"abcde\nxyz\n",
            ),
            b"abc zzzzbcde\nxy xyz\n",
        )
        self.assertEqual(
            self.invoke(
                r'{ s = $1; a[s] = 1; s = sub(/a/, "z", s); a[s] += 10; print s, a["a"]+0, a["z"]+0, a["1"]+0 }',
                data=b"a\nb\n",
            ),
            b"1 1 0 10\n0 1 0 10\n",
        )
        # Direct c = sub(...) must still unbind s so later a[s] uses the updated key.
        self.assertEqual(
            self.invoke(
                r'{ s = $1; a[s] = 1; c = sub(/a/, "z", s); a[s] += 10; print c, s, a["a"]+0, a["z"]+0 }',
                data=b"a\nb\n",
            ),
            b"1 z 1 10\n0 b 1 10\n",
        )


    def test_whole_array_delete_and_forward_refs(self):
        # Global whole-array delete, never-previously-written delete, and reuse.
        self.assertEqual(
            self.invoke(
                '{ seen[$1] = 1 } END { delete seen; for (c in seen) n++; print n + 0, length(seen) }',
                data=b"a\nb\na\n",
            ),
            b"0 0\n",
        )
        self.assertEqual(self.invoke("BEGIN { delete a; print length(a) }"), b"0\n")
        self.assertEqual(
            self.invoke(
                '{ seen[$1] = 1; if (NR % 2 == 0) { tot += length(seen); delete seen } } END { print tot + length(seen) }',
                data=b"a\nb\nb\nc\nc\n",
            ),
            b"5\n",
        )
        # Forward-referenced global arrays before first indexed use.
        self.assertEqual(
            self.invoke(
                'function f() { return length(seen) } '
                'function g() { delete seen } '
                'function h() { return ("a" in seen) } '
                'function id(x) { return length(x) } '
                'function r() { return id(seen) } '
                '{ seen[$1] = 1 } '
                'END { print f(), h(), r(); g(); print f(), h(), r() }',
                data=b"a\nb\n",
            ),
            b"2 1 2\n0 0 0\n",
        )
        # Invalid deletes still fail with status 2; never-written forward arrays stay empty.
        for bad in (
            "{ delete $1 }",
            "{ delete 123 }",
            "BEGIN { x = 1; delete x }",
            "BEGIN { delete a; a = 1 }",
            "function f() {} BEGIN { delete f }",
        ):
            with self.subTest(bad=bad):
                self.assertEqual(self.invoke(bad, data=b"x\n", status=2), b"")
        self.assertEqual(
            self.invoke("function f() { return length(a) } END { for (k in a) print k; print f() }", data=b"x\n"),
            b"0\n",
        )

    def test_array_parameters_and_local_arrays(self):
        # Pass global array by reference: mutate, measure length, iterate, check in, split, delete.
        self.assertEqual(
            self.invoke(
                'function bump(a, k) { a[k] += 2 } '
                'function fwd(a, k) { bump(a, k) } '
                'function has_k(a, k) { return (k in a) } '
                'function total(a,   k, s) { for (k in a) s += a[k]; return s } '
                'function wipe(a) { delete a } '
                'function del1(a, k) { delete a[k] } '
                'function sp(text, out) { return split(text, out, ",") } '
                '{ fwd(cnt, $1) } '
                'END { print length(cnt), has_k(cnt, "a"), has_k(cnt, "z"), total(cnt); '
                '  del1(cnt, "a"); print length(cnt), total(cnt); '
                '  wipe(cnt); print length(cnt), sp("p,q,r", parts), parts[2] }',
                data=b"a\nb\na\n",
            ),
            b"2 1 0 6\n1 2\n0 3 q\n",
        )
        # Omitted local array parameter is cleared fresh on every call.
        self.assertEqual(
            self.invoke(
                'function second(s,   tmp) { split(s, tmp, ","); return length(tmp) ":" tmp[2] } '
                'BEGIN { print second("a,b,c"), second("x,y"), second("z") }',
            ),
            b"3:b 2:y 1:\n",
        )
        # Polymorphic length(x) works with arrays, strings, forwarding, and omitted args.
        self.assertEqual(
            self.invoke(
                'function lenp(x) { return length(x) } '
                'function fw(x) { return lenp(x) } '
                'BEGIN { arr[1] = 1; arr[2] = 2; print lenp(arr), lenp("hello"), lenp(), fw(arr), fw("hi") }',
            ),
            b"2 5 0 2 2\n",
        )
        # Scalar/array mismatches and mixed parameter use fail with status 2.
        for bad in (
            "function f(a) { a[1] = 1 } BEGIN { f(5) }",
            "function f(a) { a[1] = 1 } BEGIN { x = 5; f(x) }",
            "function f(x) { return x + 1 } BEGIN { a[1] = 1; f(a) }",
            "function f(a) { a[1] = 1; a = 2 }",
            "function f(a) { delete a; a = 1 }",
        ):
            with self.subTest(bad=bad):
                self.assertEqual(self.invoke(bad, status=2), b"")

    def test_getline_reaches_empty_files(self):
        # An unsuccessful read can still change FILENAME and reset FNR.
        self.assertEqual(self.invoke('BEGIN { getline; print FILENAME,FNR,NR }'), b"- 0 0\n")
        with tempfile.TemporaryDirectory() as directory:
            first, empty = Path(directory) / "first", Path(directory) / "empty"
            first.write_bytes(b"last\n")
            empty.touch()
            for read in ("getline", "getline x"):
                with self.subTest(read=read):
                    script = '{ r = %s; print r,FILENAME,FNR,NR,$0 }' % read
                    self.assertEqual(self.invoke(script, first, empty), f"0 {empty} 0 1 last\n".encode())

    def test_recursive_calls_restore_text_used_as_an_array_key(self):
        # Both a computed string and text copied from an array can cache a key.
        script = '''function f(x,n) { seen[x]++; if (n) f(a[n], n-1); print x, seen[x] }
            BEGIN { a[1]="one"; a[2]="two"; f("three" 3,2) }'''
        self.assertEqual(self.invoke(script), b"one 1\ntwo 1\nthree3 1\n")

    def test_prefilter_with_repeated_quantifiers(self):
        # Some regex libraries reject stacked quantifiers. Where accepted,
        # the constant pattern must agree with a runtime pattern even on "x".
        for pattern in ("a+{0,0}", "a+{2,}*"):
            script = 'BEGIN { re="%s"; print match("x",%s),RLENGTH }'

            def result(expr):
                p = subprocess.run([self.exe, script % (pattern, expr)], capture_output=True, timeout=5)
                self.assertIn(p.returncode, (0, 2))
                return p.returncode, p.stdout

            with self.subTest(pattern=pattern):
                self.assertEqual(result('"' + pattern + '"'), result("re"))

    def test_counted_loops_reach_arrays_through_parameters(self):
        # The caller owns the array, even when getline advances the input before the call.
        cases = (
            ('function inc(v, n,   i) { for (i = 0; i < n; i++) v[i]++ } '
             'BEGIN { %s inc(q, 3); inc(q, 2); print q[0], q[1], q[2], length(q) }', b"2 2 1 3\n"),
            ('function tot(v, n,   i, t) { for (i = 0; i < n; i++) t += v[i]; return t } '
             'BEGIN { %s q[0] = 5; q[1] = 7; print tot(q, 2) }', b"12\n"),
            ('function outer(v) { inner(v); inner(v) } '
             'function inner(w,   i) { for (i = 0; i < 3; i++) w[i]++ } '
             'BEGIN { %s outer(q); print q[0], q[2], length(q) }', b"2 2 3\n"),
            # A local array starts empty in every call, including a recursive one.
            ('function rec(n, v,   tmp, i) { if (n == 0) return 0; '
             'for (i = 0; i < n; i++) { tmp[i]++; v[i]++ } return length(tmp) + rec(n - 1, v) } '
             'BEGIN { %s print rec(4, q), q[0], q[3], length(q) }', b"10 4 1 4\n"),
            ('function mix(v,   i) { for (i = 1; i <= 3; i++) { v[i]++; g[i] += 2 } } '
             'BEGIN { %s mix(q); mix(g); print q[1], g[1], g[3], length(q), length(g) }', b"1 5 5 3 3\n"),
            # Two names for one array, so the bound falls while the loop runs.
            ('function shrink(v, w,   i) { for (i = 0; i < v[0]; i++) w[0]--; return i } '
             'BEGIN { %s q[0] = 10; print shrink(q, q), q[0] }', b"5 5\n"),
            ('function glob(v,   i) { for (i = 0; i < q[0]; i++) v[0]--; return i } '
             'BEGIN { %s q[0] = 10; print glob(q), q[0] }', b"5 5\n"),
        )
        for program, expected in cases:
            for read in ("", "getline;"):
                with self.subTest(program=program, read=read):
                    self.assertEqual(self.invoke(program % read, data=b"x\n"), expected)
        # Fields as keys. The read replaces each record with the next line.
        program = ('function count(v,   i) { for (i = 1; i <= NF; i++) v[$i]++ } '
                   '{ %s count(seen) } END { print seen["a"], seen["c"], length(seen) }')
        data = b"a b\na c\nb b\na a\n"
        self.assertEqual(self.invoke(program % "", data=data), b"4 1 3\n")
        self.assertEqual(self.invoke(program % "getline;", data=data), b"3 1 2\n")

    def test_vm_general_features_and_function_calls(self):
        # BEGIN { FS=","; OFS="\t" }, 2D composite keys, `in` non-insertion, and regex/empty FS.
        self.assertEqual(
            self.invoke(
                'BEGIN { FS=","; OFS="\\t" } '
                '{ c[$1, $2]++; if (($1, "missing") in c) bad++ } '
                'END { print bad + 0, length(c), c["a", "b"] }',
                data=b"a,b\na,b\nc,d\n",
            ),
            b"0\t2\t2\n",
        )
        self.assertEqual(
            self.invoke(
                'BEGIN { SUBSEP = ":" } { c[$1, $2]++ } END { print (("x:y") in c), c["x", "y"] }',
                data=b"x y\n",
            ),
            b"1 1\n",
        )
        # Regex FS and empty FS with NF and dynamic $(expr).
        self.assertEqual(
            self.invoke(
                '-F', '[:/ ]+',
                '{ c[$2]++; tot += NF; idx = NF; last = $(idx) } END { print tot, length(c), last }',
                data=b"a:b/c d\ne::f\n",
            ),
            b"6 2 f\n",
        )
        self.assertEqual(
            self.invoke(
                '-F', '',
                '{ tot += NF; s = s $2 } END { print tot, s }',
                data=b"ab\ncde\n",
            ),
            b"5 bd\n",
        )
        # Regex match/not-match, standalone /re/, index, match + RSTART/RLENGTH, sprintf, concat.
        self.assertEqual(
            self.invoke(
                '$1 ~ /^a/ && length($0) > 3 { n++ } '
                '$0 !~ /bad/ { ok++ } '
                'match($0, /[0-9]+/) { m = sprintf("%s:%d:%d:%d", substr($0, RSTART, RLENGTH), RSTART, RLENGTH, index($0, "b")) } '
                'END { print n+0, ok+0, m }',
                data=b"ax\nabc 42\nbad\n",
            ),
            b"1 2 42:5:2:2\n",
        )
        # Loops (for/while/do/break/continue), compound ops (*=/ /= %= ^=), ++/-- in expressions, delete.
        self.assertEqual(
            self.invoke(
                '{ for (i = 1; i <= NF; i++) { if (i == 2) continue; if (i > 4) break; n++ } '
                '  j = 0; while (j < 3) { j++; if (j == 2) continue; w += j } '
                '  d = 0; do { d++ } while (d < 2); '
                '  if (seen[$1]++ == 0) u++; '
                '  x[$1] = 2; x[$1] *= 5; x[$1] /= 2; x[$1] %= 4; x[$1] ^= 2; '
                '  if (NR == 1) delete x[$1] } '
                'END { print n+0, w+0, d+0, u+0, length(x), x["b"]+0 }',
                data=b"a b c d e\nb c\n",
            ),
            b"4 8 2 2 1 1\n",
        )
        # split with 2 args (FS), " " (whitespace), / / (literal single space regex), and /re/.
        self.assertEqual(
            self.invoke(
                '{ n1 = split($0, a, " "); n2 = split($0, b, / /); n3 = split("p:q:r", c, ":"); n4 = split("x11y2z", d, /[0-9]+/) } '
                'END { print n1, a[2], n2, b[2], n3, c[3], n4, d[2] }',
                data=b"u  v\n",
            ),
            b"2 v 3  3 r 3 y\n",
        )
        # Multi-rule ranges in VM + next + exit + FILENAME + custom OFMT.
        self.assertEqual(
            self.invoke(
                'BEGIN { OFMT = "%.2f" } '
                '/^start$/, /^end$/ { r++; if ($0 == "skip") next; print 1/3, FILENAME } '
                '/^stop$/ { exit 0 } '
                'END { print r + 0, NR }',
                data=b"x\nstart\nskip\nend\nstop\nafter\n",
            ),
            b"0.33 -\n0.33 -\n3 5\n",
        )
        # Conjunction prefilter (/^pub fn / && length($0) > 10).
        self.assertEqual(
            self.invoke(
                '/^pub fn / && length($0) > 10 { n++ } END { print n + 0 }',
                data=b"pub fn a\npub fn long_name()\nfn other_long_name()\npub fn x() {}\n",
            ),
            b"2\n",
        )
        # User functions with local param isolation, omitted args, fallthrough blank, nested calls, loop return, sub on param.
        self.assertEqual(
            self.invoke(
                'function bucket(v) { return v < 10 ? "s" : (v < 20 ? "m" : "l") } '
                'function tweak(x, y) { x = x + 100; return x ":" (y == "" ? "none" : y) } '
                'function fall(x) { if (x > 5) return x } '
                'function find(n) { for (i = 1; i <= n; i++) if (i == 2) return i * 10; return -1 } '
                'function inner(x) { x += 1; return x } '
                'function outer(x) { return inner(x) + inner(x + 10) } '
                'function norm(s) { sub(/a/, "Z", s); return s } '
                '{ a = $1 + 0; b = tweak(a); c = norm($2); '
                '  print bucket(a), a, b, "[" fall(a) "]", find(a), outer(a), c, $2 }',
                data=b"1 cat\n15 bat\n25 dog\n",
            ),
            b"s 1 101:none [] -1 14 cZt cat\nm 15 115:none [15] 20 42 bZt bat\nl 25 125:none [25] 20 62 dog dog\n",
        )
        # Loop safety checks inside VM (non-advancing counter & moving bound still fail with status 2).
        for bad in (
            "{ x = 1; for (i = 1; i < 5; i--) x++ }",
            "{ x = 1; for (i = 1; i < i + 1; i++) x++ }",
            "{ x = 1; for (i = 1e20; i < 1e21; i++) x++ }",
        ):
            with self.subTest(bad=bad):
                self.assertEqual(self.invoke(bad, data=b"a\n", status=2), b"")

    def test_review_bug_fixes(self):
        # Bug 1: nested sprintf, composite subscripts, and printf do not interleave c.args.
        self.assertEqual(
            self.invoke(
                '{ a[$1, $2] = $3; printf "%s|%s|%s|%d\\n", $1, sprintf("%s:%s", $2, a[$1, $2]), sprintf("[%s]", $3), length(a) }',
                data=b"x y 7\n",
            ),
            b"x|y:7|[7]|1\n",
        )
        self.assertEqual(
            self.invoke(
                '{ a[sprintf("%s-%d", $1, 1), sprintf("%s-%d", $2, 2)] = 9; printf "%s=%d\\n", sprintf("%s,%s", $1, $2), a["x-1", "y-2"] }',
                data=b"x y\n",
            ),
            b"x,y=9\n",
        )
        # Bug 2: live scalar register snapshotting when a later sibling mutates the scalar.
        self.assertEqual(
            self.invoke(
                'function bump() { g += 10; return g } '
                'function chg() { s = "Zbc"; return 2 } '
                '{ i = 1; x = i + i++; '
                '  g = 5; y = g + bump(); '
                '  g = 2; printf "%d %d %d\\n", g, bump(), g; '
                '  r1 = match("a", /a/); z = RSTART + match("zzb", /b/); '
                '  k = 1; a[k] = k++; b[k] += k++; '
                '  s = "abc"; w = substr(s, 1, chg()); '
                '  print x, y, r1, z, a[1], b[2], w, s }',
                data=b"go\n",
            ),
            b"2 12 12\n2 20 1 4 1 2 ab Zbc\n",
        )
        # Bug 3: RLENGTH = match(...) keeps the return value instead of overwriting it with match length.
        self.assertEqual(
            self.invoke(
                '{ RLENGTH = match("xxabcdefyy", /abcdef/); print RSTART, RLENGTH }',
                data=b"1\n",
            ),
            b"3 3\n",
        )
        # Bug 4: whole-array delete and split reject special scalar built-in variables.
        for bad in (
            "BEGIN { delete FS }",
            "BEGIN { delete OFS }",
            "BEGIN { delete ORS }",
            "BEGIN { delete OFMT }",
            "BEGIN { delete CONVFMT }",
            "BEGIN { delete SUBSEP }",
            "BEGIN { delete RSTART }",
            "BEGIN { delete RLENGTH }",
            'BEGIN { split("a,b", FS, ",") }',
            'BEGIN { split("a,b", SUBSEP, ",") }',
        ):
            with self.subTest(bad=bad):
                self.assertEqual(self.invoke(bad, status=2), b"")
        # Bug 5: scan_prefilter tests range end against the edited $0 after rhs_cond runs.
        self.assertEqual(
            self.invoke(
                '/^start/ && sub(/end/, "NO"), /end/ { print NR, $0 }',
                data=b"start end\nmiddle\nend\nafter\n",
            ),
            b"1 start NO\n2 middle\n3 end\n",
        )

    def test_m6_recursion_mutual_local_arrays_and_eval_order(self):
        # Self-recursion, nested f(f(n-1)), mutual recursion, memoization, and quicksort.
        self.assertEqual(
            self.invoke(
                'function fact(n) { return n <= 1 ? 1 : n * fact(n - 1) } '
                'function nest(n) { if (n <= 0) return 0; if (n == 1) return 1; return nest(nest(n - 1)) + 1 } '
                'function is_even(n) { return n == 0 ? 1 : is_odd(n - 1) } '
                'function is_odd(n) { return n == 0 ? 0 : is_even(n - 1) } '
                'function gcd(a, b) { return b == 0 ? a : gcd(b, a % b) } '
                'BEGIN { print fact(6), nest(4), is_even(10), is_odd(9), gcd(1071, 462) }'
            ),
            b"720 4 1 1 21\n",
        )
        # Recursive omitted local arrays are isolated per activation; explicit array arg is shared.
        self.assertEqual(
            self.invoke(
                'function rec_loc(n,   loc, r) { '
                '  loc[1] = "d" n; '
                '  if (n > 0) r = rec_loc(n - 1); '
                '  return loc[1] (r == "" ? "" : "," r) '
                '} '
                'function rec_share(n, acc) { '
                '  acc[n] = n * 10; '
                '  if (n > 0) rec_share(n - 1, acc) '
                '} '
                'BEGIN { print rec_loc(3); rec_share(3, shared); print length(shared), shared[0], shared[3] }'
            ),
            b"d3,d2,d1,d0\n4 0 30\n",
        )
        # Deep infinite recursion stops cleanly with status 2 and sawk diagnostic.
        for script in (
            "function b(x) { return b(x) } BEGIN { print b(1) }",
            "function a(x) { return b(x + 1) } function b(x) { return a(x + 1) } BEGIN { print a(0) }",
            "function f(x) { f(x) } BEGIN { f(1) }",
            "function f(n,  loc) { loc[1] = n; return f(n + 1) } BEGIN { print f(1) }",
            "BEGIN { print f(1) } function f(x) { return f(x) }",
            "function f(x) { return 1 + f(x) } BEGIN { print f(1) }",
        ):
            with self.subTest(script=script):
                p = subprocess.run([self.exe, script], input=b"", capture_output=True, timeout=5)
                self.assertEqual(p.returncode, 2)
                self.assertIn(b"function call nesting limit", p.stderr)
                self.assertEqual(p.stdout, b"")

    def test_m6_forward_calls_and_param_inference(self):
        # Forward calls including transitive array-param inference and length(x) resolution.
        self.assertEqual(
            self.invoke(
                'BEGIN { fill(data); print length(data), data[1], data[2] } '
                'function fill(x) { step1(x) } '
                'function step1(y) { step2(y) } '
                'function step2(z) { z[1] = "hi"; z[2] = "yo" }'
            ),
            b"2 hi yo\n",
        )
        # Forward call error cases.
        for bad in (
            "BEGIN { print missing(1) }",
            "BEGIN { print f(1, 2) } function f(x) { return x }",
            "BEGIN { f = 1; print f() } function f() { return 2 }",
            "BEGIN { f[1] = 1; print f() } function f() { return 2 }",
            "BEGIN { a[1] = 1; f(a) } function f(x) { return g(x) } function g(y) { return y + 1 }",
            "BEGIN { x = 1; f(x) } function f(a) { return g(a) } function g(b) { return b[1] }",
            "BEGIN { g(f) } function g(x) { return x } function f() { return 1 }",
            "-v f=1 'function f() { return 1 } BEGIN { print f() }'",
        ):
            with self.subTest(bad=bad):
                if bad.startswith("-v "):
                    self.assertEqual(self.invoke("-v", "f=1", "function f() { return 1 } BEGIN { print f() }", status=2), b"")
                else:
                    self.assertEqual(self.invoke(bad, status=2), b"")

    def test_m6_general_for_loops(self):
        # for (;;), compound conditions, arbitrary steps, continue runs step, for (i in x) vs for ((i in x); ...).
        self.assertEqual(
            self.invoke(
                'BEGIN { '
                '  i = 0; for (;;) { i++; if (i == 2) continue; if (i > 4) break; s = s i } '
                '  for (k = 1; k <= 16 && k != 8; k *= 2) p = p k "," ; '
                '  for (m = 1; m <= 5; m = m + 1) { if (m == 3) continue; q = q m } '
                '  arr[1] = 10; arr[2] = 20; '
                '  for (j = 1; j in arr; j++) tot += arr[j]; '
                '  j = 2; for ((j in arr); j > 0; j--) r = r j; '
                '  print s, p, q, tot, r '
                '}'
            ),
            b"134 1,2,4, 1245 30 21\n",
        )
        # Same general for loops inside record VM path.
        self.assertEqual(
            self.invoke(
                '{ n = split($0, tok, " "); i = 0; hits = 0; '
                '  for (;;) { i++; if (i > n) break; if (length(tok[i]) < 2) continue; hits++ } '
                '  for (j = 1; j in tok; j++) s += length(tok[j]); '
                '  print hits, s }',
                data=b"a bb ccc\n1 22\n",
            ),
            b"2 6\n1 9\n",
        )
        # Parenthesized (k in a) is allowed as general-for init; unparenthesized is rejected.
        self.assertEqual(
            self.invoke('BEGIN { a[1] = 10; for ((k in a); k; ) { print k; break } }'),
            b"",
        )
        self.assertEqual(
            self.invoke('BEGIN { a[1] = 10; for ((1 in a); !d; d = 1) print "ok" }'),
            b"ok\n",
        )
        self.assertEqual(
            self.invoke('BEGIN { a[1] = 10; for (k in a; k; ) { print k; break } }', status=2),
            b"",
        )
        # Statement keywords are rejected as expression/variable names in for clauses.
        for bad in (
            "BEGIN { a[0]=1; a[1]=1; for (i=0; i<2; delete a[i++]) print i }",
            "BEGIN { for (print 1; 0; ) x=1 }",
            "BEGIN { for (exit 0; ; ) x=1 }",
            "BEGIN { for (in=0; in<3; in++) print in }",
            "BEGIN { delete = 1 }",
            "BEGIN { print = 1 }",
        ):
            with self.subTest(bad=bad):
                self.assertEqual(self.invoke(bad, status=2), b"")
        # A counted loop can also run in BEGIN.
        self.assertEqual(
            self.invoke("BEGIN { for (i = 0; i < 100; i++) s += i % 7; print s }"),
            b"295\n",
        )

    def test_m6_vm_for_in_aliasing_fields_sub_dynre_and_revive(self):
        # VM for (k in a) + nested for-in + break/continue.
        self.assertEqual(
            self.invoke(
                '{ a[$1] = $2; tot += 0 } '
                'END { n = 0; for (k in a) { if (k == "skip") continue; n++; m = 0; for (j in a) m++; sum += m } print n, sum }',
                data=b"x 1\nskip 2\ny 3\n",
            ),
            b"2 6\n",
        )
        # Two parameters refer to the same array, and the omitted array is local.
        self.assertEqual(
            self.invoke(
                'function copy_sum(dst, src,   tmp, k) { '
                '  tmp["x"] = 1; '
                '  dst["k"] = src["k"] + 10; '
                '  for (k in src) dst[k] += 1; '
                '  return length(dst) + length(tmp) '
                '} '
                '{ a["k"] = $1 + 0; r = copy_sum(a, a); print r, a["k"] }',
                data=b"5\n7\n",
            ),
            b"2 16\n2 18\n",
        )
        # VM $0/$k writes, compound field ops, lazy split, and END sync.
        self.assertEqual(
            self.invoke(
                '{ $2 = toupper($2); $4 += 10; print NF, $0 } '
                'END { print NR, NF, $2, $4 }',
                data=b"a b c 5\np q r 1\n",
            ),
            b"4 a B c 15\n4 p Q r 11\n2 4 Q 11\n",
        )
        # VM sub/gsub in expressions and on $0, $k, a[k] (including non-match insert of a[k]).
        self.assertEqual(
            self.invoke(
                '{ by = "[" NR "]"; '
                '  c1 = gsub(/x/, by, $2); '
                '  c2 = sub(/a/, "A"); '
                '  c3 = sub(/z/, "Z", m[$1]); '
                '  print c1, c2, c3, ("missing" in m), length(m), $0 }',
                data=b"a x1x\nmissing y\n",
            ),
            b"2 1 0 0 1 A [1]1[1]\n0 0 0 1 2 missing y\n",
        )
        # VM dynamic regex (~, !~, match, sub, gsub) and invalid dynamic regex exit 2.
        self.assertEqual(
            self.invoke(
                '-v', 'pat=[0-9]+',
                '{ h = ($1 ~ pat); nh = ($1 !~ pat); pos = match($0, pat); '
                '  s = $0; sc = gsub(pat, "#", s); print h, nh, pos, RLENGTH, sc, s }',
                data=b"a12 b34\nnone\n",
            ),
            b"1 0 2 2 2 a# b#\n0 1 0 -1 0 none\n",
        )
        self.assertEqual(
            self.invoke('-v', 'pat=[bad', '{ print ($0 ~ pat) }', data=b"x\n", status=2),
            b"",
        )
        # revive_slot + delete a inside for (k in a) + exact length(a) across delete/clear/revive/split.
        self.assertEqual(
            self.invoke(
                '{ a[$1] += 1; a["k" NR] = NR; '
                '  if (NR == 2) { delete a["k1"]; a["k1"] = 99; l1 = length(a) } '
                '  if (NR == 3) { delete a; a["fresh"] = 7; l2 = length(a) } } '
                'END { print l1, l2, length(a), a["fresh"] }',
                data=b"a\nb\nc\n",
            ),
            b"4 1 1 7\n",
        )
        self.assertEqual(
            self.invoke(
                'BEGIN { '
                '  a[1]=1; a[2]=2; a[3]=3; '
                '  for (k in a) { delete a; a[1]=9; a[2]=8; a[3]=7; c++ } '
                '  print length(a), (c > 0) '
                '}'
            ),
            b"3 1\n",
        )
        # BEGIN/END VM sync (exit status from BEGIN VM block + scalar handoff).
        p = subprocess.run(
            [self.exe, 'BEGIN { for (i = 1; i <= 5; i++) s += i; print s; exit 4 } END { print s + 10 }'],
            input=b"", capture_output=True, timeout=5,
        )
        self.assertEqual((p.returncode, p.stdout, p.stderr), (4, b"15\n25\n", b""))

    def test_m7_unsupported_argv_argc_environ(self):
        cases = [
            ("BEGIN { print length(ARGV), ARGC }", "ARGV"),
            ("BEGIN { print length(ENVIRON) }", "ENVIRON"),
            ('function f(e) { return e["FOO"] } BEGIN { print f(ENVIRON) }', "ENVIRON"),
            ('BEGIN { ENVIRON["x"] = 1; print ENVIRON["FOO"] }', "ENVIRON"),
            ("BEGIN { print ARGC }", "ARGC"),
            ("BEGIN { delete ARGV }", "ARGV"),
            ('BEGIN { delete ENVIRON["x"] }', "ENVIRON"),
            ('BEGIN { print ("x" in ENVIRON) }', "ENVIRON"),
            ("BEGIN { for (k in ARGV) print k }", "ARGV"),
            ("function f(ARGC) { return ARGC }", "ARGC"),
            ("-v", "ARGV=1", "{print}", "ARGV"),
            ("-v", "ARGC=1", "{print}", "ARGC"),
            ("-v", "ENVIRON=1", "{print}", "ENVIRON"),
            ("BEGIN { print 1 }", "ARGC=1", "ARGC"),
        ]
        for *args, needle in cases:
            with self.subTest(args=args):
                p = subprocess.run([self.exe, *args], input=b"x\n", capture_output=True, timeout=5)
                self.assertEqual(p.returncode, 2)
                self.assertEqual(p.stdout, b"")
                self.assertIn(b"unsupported", p.stderr)
                self.assertIn(needle.encode(), p.stderr)

    def test_m7_expr_statements_empty_stmt_and_empty_arrays(self):
        with tempfile.TemporaryDirectory() as d:
            p1 = Path(d) / "keys.txt"
            p2 = Path(d) / "rows.txt"
            p1.write_text("b\nd\n")
            p2.write_text("a\nb\nc\nd\ne\n")
            self.assertEqual(
                self.invoke("NR == FNR { a[$1]; next } $1 in a", str(p1), str(p2)),
                b"b\nd\n",
            )
        self.assertEqual(
            self.invoke(
                'BEGIN { '
                '  print ("x" in a), length(a); '
                '  for (k in a) n++; '
                '  delete a; '
                '  missing["k"]; '
                '  print n+0, ("k" in missing), length(missing) '
                '}'
            ),
            b"0 0\n0 1 1\n",
        )
        self.assertEqual(
            self.invoke(
                'BEGIN { '
                '  for (i = 0; i < 5; i++); print i; '
                '  if (0) ; else print "e"; '
                '  if (1) print "t"; else ; print "after"; '
                '  while (j++ < 3) ; print j; '
                '  do ; while (0); print "do" '
                '}'
            ),
            b"5\ne\nt\nafter\n4\ndo\n",
        )

    def test_m7_math_rng_and_printf_star(self):
        import math
        script = (
            'BEGIN { '
            '  printf "%.15g %.15g %.15g %.15g %.15g %.15g\\n", '
            '    sqrt(2), exp(1), log(2), sin(1), cos(1), atan2(1, -1); '
            '  printf "%.15g %.15g %.15g %.15g\\n", '
            '    sin(1e20), cos(1e20), atan2(0, -1), atan2(-0.0, -1); '
            '  s1 = srand(42); s2 = srand(7); s3 = srand(42); '
            '  r1 = rand(); r2 = rand(); srand(42); r3 = rand(); r4 = rand(); '
            '  print s1, s2, s3, (r1 == r3), (r2 == r4), (r1 >= 0 && r1 < 1), (r2 >= 0 && r2 < 1); '
            '  printf "[%*d][%*d][%0*d][%*.*f][%.*d][%.*s][%*%][%d][%.*%][%d]\\n", '
            '    5, 7, -5, 7, -5, 7, 8, 2, 1.5, -2, 0, -2, "hello", 5, 9, 3, 4; '
            '  printf "%s\\n", sprintf("[%0*d][%*.*f]", 5, -7, 6, 3, 1.25) '
            '}'
        )
        out = self.invoke(script).decode().splitlines()
        vals = [float(x) for x in out[0].split()]
        refs = [math.sqrt(2), math.exp(1), math.log(2), math.sin(1), math.cos(1), math.atan2(1, -1)]
        for v, r in zip(vals, refs):
            self.assertAlmostEqual(v, r, places=14)
        vals2 = [float(x) for x in out[1].split()]
        refs2 = [math.sin(1e20), math.cos(1e20), math.atan2(0.0, -1.0), math.atan2(-0.0, -1.0)]
        for v, r in zip(vals2, refs2):
            self.assertAlmostEqual(v, r, places=13)
        self.assertEqual(out[2], "1 42 7 1 1 1 1")
        self.assertEqual(out[3], "[    7][7    ][7    ][    1.50][0][hello][%][9][%][4]")
        self.assertEqual(out[4], "[-0007][ 1.250]")
        self.assertEqual(self.invoke('BEGIN { printf "[%*%]\n" }', status=2), b"")
        self.assertEqual(self.invoke('BEGIN { OFMT="%*f"; print 1.5 }', status=2), b"")
        self.assertEqual(self.invoke('BEGIN { printf "%*d", 2000000, 1 }', status=2), b"")

    def test_m7_deep_recursion_vm(self):
        # Reading input used to select an interpreter with a smaller call limit.
        script = 'function f(n) { if (n == 0) return 7; return f(n - 1) } BEGIN { getline; print f(%d) }'
        self.assertEqual(self.invoke(script % 4095, data=b"x\n"), b"7\n")
        self.assertEqual(self.invoke(script % 4096, data=b"x\n", status=2), b"")
        # Depth 2000 self-recursion + expression sibling save/restore.
        self.assertEqual(
            self.invoke('function sum(n) { return n <= 0 ? 0 : n + sum(n - 1) } BEGIN { print sum(2000) }'),
            b"2001000\n",
        )
        # Mutual recursion depth 1000.
        self.assertEqual(
            self.invoke(
                'function ev(n) { return n == 0 ? 1 : od(n - 1) } '
                'function od(n) { return n == 0 ? 0 : ev(n - 1) } '
                'BEGIN { print ev(1000), od(1000) }'
            ),
            b"1 0\n",
        )
        # Recursive quicksort on 5000 elements via dynamic array parameter.
        self.assertEqual(
            self.invoke(
                'function qsort(a, lo, hi,   i, j, p, t) { '
                '  if (lo >= hi) return; '
                '  p = a[int((lo + hi) / 2)]; i = lo; j = hi; '
                '  while (i <= j) { '
                '    while (a[i] < p) i++; '
                '    while (a[j] > p) j--; '
                '    if (i <= j) { t = a[i]; a[i] = a[j]; a[j] = t; i++; j-- } '
                '  } '
                '  if (lo < j) qsort(a, lo, j); '
                '  if (i < hi) qsort(a, i, hi) '
                '} '
                'BEGIN { '
                '  n = 5000; '
                '  for (i = 1; i <= n; i++) a[i] = (i * 1103 + 17) % n; '
                '  qsort(a, 1, n); '
                '  ok = 1; '
                '  for (i = 2; i <= n; i++) if (a[i] < a[i - 1]) ok = 0; '
                '  print ok, a[1], a[n] '
                '}'
            ),
            b"1 0 4999\n",
        )
        # Infinite recursion cleanly exits 2 at depth 4096 without crashing.
        self.assertEqual(
            self.invoke('function boom(n) { return boom(n + 1) } BEGIN { print boom(0) }', status=2),
            b"",
        )
        # Recursive omitted local arrays and exit checks.
        self.assertEqual(
            self.invoke(
                'function loc(n,   t) { '
                '  t[n] = n; '
                '  if (n <= 1) return length(t); '
                '  return length(t) + loc(n - 1) '
                '} '
                'BEGIN { print loc(50) }'
            ),
            b"50\n",
        )
        p = subprocess.run(
            [self.exe, 'function f(n) { if (n == 0) exit 5; f(n - 1) } BEGIN { f(5) } END { print "end" }'],
            input=b"", capture_output=True, timeout=5,
        )
        self.assertEqual((p.returncode, p.stdout, p.stderr), (5, b"end\n", b""))
        # An exit during argument evaluation leaves no partial output and still runs END.
        p = subprocess.run(
            [self.exe, 'function f(n) { if (n == 0) exit 5; return f(n - 1) } '
                       'BEGIN { print "before", f(5) } END { print "done" }'],
            input=b"", capture_output=True, timeout=5,
        )
        self.assertEqual((p.returncode, p.stdout, p.stderr), (5, b"done\n", b""))

    def test_filters_before_the_machine(self):
        # Filters test the first parts of a pattern on the plain input. The
        # results must be those of testing the whole pattern for each record.
        self.assertEqual(self.invoke('!(length($0) > 2) { print NR, length($0) }', data=b"\nab\nabc\na"),
                         b"1 0\n2 2\n4 1\n")
        rows = [(i, "k%d" % (i % 7), "ERROR" if i % 5 == 0 else "info", i * 37 % 101) for i in range(1, 401)]
        data = "".join("%d %s  %s\t%d\n" % row for row in rows).encode()

        def lines(found):
            return "".join("%d\n" % row[0] for row in found).encode()

        both = [r for r in rows if r[2] == "ERROR" and r[3] > 50]
        self.assertEqual(self.invoke('$3 == "ERROR" && $4 > 50 { print $1 }', data=data), lines(both))
        self.assertEqual(self.invoke('$3 == "ERROR" && $4 > 50 { n++; s += $4 } END { print n, s }', data=data),
                         b"%d %d\n" % (len(both), sum(r[3] for r in both)))
        # The machine tests whatever is left after two filters.
        self.assertEqual(self.invoke('/ERROR/ && $4 > 50 && NR % 2 == 0 { print $1 }', data=data),
                         lines(r for r in both if r[0] % 2 == 0))
        self.assertEqual(self.invoke('!/info/ && length($2) == 2 && ($1 < 40 || $1 > 390) { print $1 }', data=data),
                         lines(r for r in rows if r[2] == "ERROR" and not 40 <= r[0] <= 390))
        # A record counts as seen only if it gets as far as that part.
        first = {}
        for r in rows:
            first.setdefault(r[1], r)
        self.assertEqual(self.invoke('!seen[$2]++ { print $1 }', data=data), lines(first.values()))
        late = {}
        for r in rows:
            if r[0] > 9:
                late.setdefault(r[1], r)
        self.assertEqual(self.invoke('$1 > 9 && !seen[$2]++ { print $1 }', data=data), lines(late.values()))
        self.assertEqual(self.invoke('!seen[$2]++ && $1 > 4 { print $1 } END { print seen["k3"] }', data=data),
                         lines(r for r in first.values() if r[0] > 4) + b"57\n")
        # The action can use the array that the filter counts in.
        self.assertEqual(self.invoke('!seen[$2]++ { if ($1 == 3) delete seen[$2]; print $1 }', data=data),
                         lines(sorted(list(first.values()) + [rows[9]])))

    def test_ranges_and_separators_with_filters(self):
        # A search for the text that starts a range skips whole lines, but not
        # while the range is open or in the next part of a long input.
        body = b"".join(b"line %d of text without a mark\n" % i for i in range(9000))
        data = (body + b"begin here\nin 1\nbegin again\nend here\n") * 3 + b"end\nbegin last\nin 2"
        self.assertEqual(self.invoke("/^begin/, /^end/ { print NR \": \" $0 }", data=data),
                         b"".join(b"%d: begin here\n%d: in 1\n%d: begin again\n%d: end here\n" %
                                  tuple(9004 * k + 9000 + j for j in range(1, 5)) for k in range(3)) +
                         b"27014: begin last\n27015: in 2\n")
        self.assertEqual(self.invoke("/begin/ && $2 == \"here\", NR % 9004 == 0 { n++ } END { print n, NR }", data=data),
                         b"12 27015\n")
        # An action can change FS for the filter that reads the next record.
        mixed = b"a b\nx:y z\nq:r s\nk,l:m n\nw,v:u t\n"
        self.assertEqual(self.invoke('$1 != "" { print $1; if (NR == 1) FS = ":"; if (NR == 3) FS = "," }', data=mixed),
                         b"a\nx\nq\nk\nw\n")
        self.assertEqual(self.invoke('$2 == "y z" || NR == 1 { FS = ":"; print NF, $1 }', data=mixed), b"2 a\n2 x\n")

    def test_blank_fields_across_blocks(self):
        # Fields are found by comparing 64 bytes at once. Try records whose
        # fields begin, end and continue at every place around a block's edge.
        rng = random.Random(64)
        lines = ["", " ", "\t \t", "x", " x", "x ", "y" * 64, "y" * 128, " " * 64 + "z", "z" + " " * 63 + "w", "z" * 63 + " w"]
        for size in range(56, 73):
            lines += ["a" * size + " b", " " * size + "b c", "a " * (size // 2) + "b", "a" * size + "\t" + "b" * size + " c "]
        for _ in range(300):
            words = ["".join(rng.choices("abc,", k=rng.choice([1, 2, 5, 30, 70]))) for _ in range(rng.randrange(12))]
            lines.append(rng.choice(["", " ", "\t "]) + "".join(w + rng.choice([" ", "\t", "  ", " " * 40]) for w in words))
        # The last record has no line end, so nothing may be read after it.
        for data in ("\n".join(lines) + "\n", "\n".join(lines + ["p  q r"])):
            fields = [re.findall(r"[^ \t]+", line) for line in data.removesuffix("\n").split("\n")]

            def at(found, n):
                return found[n - 1] if n <= len(found) else ""

            for program, show in (
                ("{ print $2 }", lambda f: at(f, 2)),
                ("{ print $1, $4 }", lambda f: at(f, 1) + " " + at(f, 4)),
                ("{ print $4, $1 }", lambda f: at(f, 4) + " " + at(f, 1)),
                ('BEGIN { OFS=":" } { print $2, $2 }', lambda f: at(f, 2) + ":" + at(f, 2)),
                ('{ print NF ":" $3 }', lambda f: "%d:%s" % (len(f), at(f, 3))),
                ("{ x = $1; y = $5; print NF, y, x, $2 }",
                 lambda f: "%d %s %s %s" % (len(f), at(f, 5), at(f, 1), at(f, 2))),
                ("{ for (i = 1; i <= NF + 1; i++) printf \"%s;\", $i; print \"\" }",
                 lambda f: "".join(w + ";" for w in f + [""])),
                ("NR % 2 { for (i = 3; i > 0; i--) printf \"%s;\", $i; print NF; next } { print $6 }", None),
            ):
                with self.subTest(program=program):
                    if show:
                        want = [show(f) for f in fields]
                    else:
                        want = [at(f, 6) if i % 2 else "".join(at(f, n) + ";" for n in (3, 2, 1)) + str(len(f))
                                for i, f in enumerate(fields)]
                    self.assertEqual(self.invoke(program, data=data.encode()).decode().split("\n"), want + [""])

    def test_arrays_that_share_keys(self):
        # Entries for one key are linked, so that the arrays need one search.
        program = (
            '{ a[$1] += $2; b[$1]++; if (!($1 in low) || $2 < low[$1]) low[$1] = $2 } '
            '$2 == 3 { delete b[$1]; delete a["none"] } '
            'END { for (k in a) { n++; if (!(k in b)) gone++; b[k] += 100 }; print n, gone; '
            'print a["p"], b["p"], low["p"], a["q"], b["q"], low["q"], length(a), length(b), length(low); '
            'delete a; print length(a), ("p" in a), ("p" in b), a["p"] + 0, length(a) }'
        )
        self.assertEqual(self.invoke(program, data=b"p 5\nq 9\np 2\nq 3\np 7\nr 3\n"),
                         b"3 2\n14 103 2 12 100 3 3 3 3\n0 0 1 0 1\n")
        # The same number or text reaches one element, however it is made.
        self.assertEqual(
            self.invoke('BEGIN { a[1] = "x"; a["1"] = a["1"] "y"; k = 0.5 + 0.5; a[k] = a[k] "z"; '
                        'a[01] = a[01] "!"; print a[1], length(a); s = "1"; print a[s], (1.0 in a), ("01" in a) }'),
            b"xyz! 1\nxyz! 1 0\n",
        )

    def test_m7_review_regressions(self):
        # B1: Pass both arrays and scalars to parameters whose use permits either.
        self.assertEqual(
            self.invoke(
                'function f(n, a, b) { if (n <= 0) return 0; return 1 + f(n - 1, a, b) } '
                'BEGIN { print f(5) }'
            ),
            b"5\n",
        )
        self.assertEqual(
            self.invoke(
                'function f(n, p, loc) { if (n <= 0) return length(loc); loc[n] = n; return f(n - 1, p, loc) } '
                'BEGIN { print f(2, 9, arr) }'
            ),
            b"2\n",
        )
        self.assertEqual(
            self.invoke(
                'function g(n, p) { if (n <= 0) return length(p); return g(n - 1, p) } '
                'BEGIN { a["x"] = 1; a["y"] = 2; print g(3, a), g(3, 42) }'
            ),
            b"2 2\n",
        )
        # B2: A nested recursive call preserves the earlier arguments to sprintf.
        self.assertEqual(
            self.invoke(
                'function r2(n) { if (n <= 0) return 0; return 1 + r2(n - 1) } '
                'function leaf1(x) { return sprintf("%d|%d|%s|%s|%s|%d", 101, 102, "AAA", "BBB", "CCC", r2(x)) } '
                'function r1(n) { if (n <= 0) return ""; return leaf1(n) } '
                'BEGIN { print r1(5) }'
            ),
            b"101|102|AAA|BBB|CCC|5\n",
        )
        # B3: exit inside a function that another function calls in an expression.
        p = subprocess.run(
            [self.exe,
             'function leaf_exit() { exit 7 } '
             'function r(n) { if (n <= 0) { y = leaf_exit(); return y } return r(n - 1) } '
             'BEGIN { r(2) } END { print "end" }'],
            input=b"", capture_output=True, timeout=5,
        )
        self.assertEqual((p.returncode, p.stdout, p.stderr), (7, b"end\n", b""))
        # A1 & A3: reject digits after * width and trailing %* / %.* specs.
        for bad_fmt in ('"%*5d"', '"%*5s"', '"%*5%"', '"%*"', '"%.*"', '"%*\\n"', '"%*\\t"'):
            with self.subTest(bad_fmt=bad_fmt):
                self.assertEqual(
                    self.invoke(f'BEGIN {{ printf {bad_fmt}, 3, 4 }}', status=2),
                    b"",
                )
        # A2: exp(709.78271289338397) remains finite (matches gawk).
        out_exp = self.invoke('BEGIN { printf "%.16e\\n", exp(709.78271289338397) }').decode().strip()
        self.assertNotIn("inf", out_exp.lower())
        self.assertAlmostEqual(float(out_exp) / 1.7976931348622732e308, 1.0, places=14)
        # A4: function ARGC/ARGV/ENVIRON rejected with unsupported error.
        for bad_fn in ("ARGC", "ARGV", "ENVIRON"):
            with self.subTest(bad_fn=bad_fn):
                p = subprocess.run([self.exe, f"function {bad_fn}() {{ return 1 }}"],
                                   input=b"", capture_output=True, timeout=5)
                self.assertEqual(p.returncode, 2)
                self.assertEqual(p.stdout, b"")
                self.assertIn(bad_fn.encode(), p.stderr)
                self.assertIn(b"unsupported", p.stderr)
        # A5: srand(-0.0) normalizes -0.0 to +0.0 on the next srand() return.
        self.assertEqual(
            self.invoke('BEGIN { srand(-0.0); printf "%g\\n", srand(1) }'),
            b"0\n",
        )

    def test_m8_nextfile_and_rejected_keywords_and_vars(self):
        # Single-file stdin nextfile (VM).
        self.assertEqual(
            self.invoke('{ print $1; nextfile } END { print NR, FNR, FILENAME, "[" $0 "]" }',
                        data=b"a\nb\nc\n"),
            b"a\n1 1 - [a]\n",
        )
        # Multi-file nextfile with record filters and the queue shared by getline.
        with tempfile.TemporaryDirectory() as d:
            f1 = Path(d) / "f1.txt"
            f2 = Path(d) / "f2.txt"
            f1.write_bytes(b"a\nb\nc\n")
            f2.write_bytes(b"d\ne\n")
            self.assertEqual(
                self.invoke(
                    '{ print FILENAME, NR, FNR, $1; if (FNR == 2) nextfile } '
                    'END { print "E", NR, FNR, FILENAME, "[" $0 "]" }',
                    str(f1), str(f2),
                ),
                f"{f1} 1 1 a\n{f1} 2 2 b\n{f2} 3 1 d\n{f2} 4 2 e\nE 4 2 {f2} [e]\n".encode(),
            )
            self.assertEqual(
                self.invoke(
                    '{ print FILENAME, NR, FNR, $1; if (FNR == 1) { r = getline x; print "G", r, x, NR, FNR; nextfile } } '
                    'END { print "E", NR, FNR, FILENAME, "[" $0 "]" }',
                    str(f1), str(f2),
                ),
                f"{f1} 1 1 a\nG 1 b 2 2\n{f2} 3 1 d\nG 1 e 4 2\nE 4 2 {f2} [d]\n".encode(),
            )
            f1.write_bytes(b"no\nhit1\nhit2\n")
            f2.write_bytes(b"x\nhit3\nhit4\n")
            self.assertEqual(
                self.invoke(
                    '/^hit/ { print FILENAME, NR, FNR, $0; nextfile } '
                    'END { print "E", NR, FNR, FILENAME }',
                    str(f1), str(f2),
                ),
                f"{f1} 2 2 hit1\n{f2} 4 2 hit3\nE 4 2 {f2}\n".encode(),
            )
        self.assertEqual(
            self.invoke('NR == 1 { print FILENAME, NR, $0; nextfile } END { print "E", NR, FNR }',
                        data=b"a\nb\nc\n"),
            b"- 1 a\nE 1 1\n",
        )
        # Rejected nextfile placements, reserved keywords, and unsupported gawk variables.
        for bad in (
            "BEGIN { nextfile }",
            "END { nextfile }",
            "function f() { nextfile } { f() }",
            "BEGIN = 1",
            "END = 1",
            "BEGINFILE { print }",
            "ENDFILE { print }",
            "func f() { return 1 }",
            "function BEGIN() { return 1 }",
            "function nextfile() { return 1 }",
            'BEGIN { IGNORECASE = 1; print ("a" ~ /A/) }',
            'BEGIN { FPAT = "[^,]+" }',
            'BEGIN { FIELDWIDTHS = "1 2" }',
            'BEGIN { print PROCINFO["version"] }',
            "BEGIN { print RT, ARGIND, ERRNO, BINMODE, LINT, PREC, ROUNDMODE, TEXTDOMAIN }",
            "BEGIN { print length(FUNCTAB), length(SYMTAB) }",
        ):
            with self.subTest(bad=bad):
                p = subprocess.run([self.exe, bad], input=b"x\n", capture_output=True, timeout=5)
                self.assertEqual((p.returncode, p.stdout), (2, b""))

    def test_m8_typed_fields_and_sub_past_nf(self):
        # Keep 53-bit numeric precision on $k with or without getline.
        self.assertEqual(
            self.invoke('{$2=$2*1.1; s+=$2} END{printf "%.2f\\n", s}', data=b"a 1234567\n"),
            b"1358023.70\n",
        )
        self.assertEqual(
            self.invoke('{getline x; $2=$1*1; s+=$2} END{printf "%.2f\\n", s}',
                        data=b"1234567.25\nign\n2\nign2\n"),
            b"1234569.25\n",
        )
        # $k prints with OFMT while $0 uses CONVFMT (set before assignment).
        self.assertEqual(
            self.invoke('BEGIN{OFMT="%.2f"; CONVFMT="%.3f"} {$2=1.23456789; print $2, "["$0"]"}',
                        data=b"a b\n"),
            b"1.23 [a 1.235]\n",
        )
        # String typing on $k / $0 after string assignment or sub/gsub.
        self.assertEqual(
            self.invoke('{$1="7"; print ($1>50), ($0>50)}', data=b"1\n"),
            b"1 1\n",
        )
        self.assertEqual(
            self.invoke('{sub(/%/,"",$1); print ($1>9), ($1>50), $1}', data=b"50%\n7%\n"),
            b"0 0 50\n0 1 7\n",
        )
        self.assertEqual(
            self.invoke('{sub(/%/,"",$0); print ($0>50), ($1>50), $0}', data=b"7%\n"),
            b"1 0 7\n",
        )
        self.assertEqual(
            self.invoke('{getline x; sub(/%/,"",$1); print ($1>9), ($1>50), $1}',
                        data=b"50%\nign\n7%\nign2\n"),
            b"0 0 50\n0 1 7\n",
        )
        self.assertEqual(
            self.invoke('{$0=1.23456789; print ($0==1.23456789), $0, $1}', data=b"a\n"),
            b"1 1.23457 1.23457\n",
        )
        # 0-match sub/gsub on $k beyond NF extends NF with strnum "" without rebuilding $0.
        self.assertEqual(
            self.invoke('{n=gsub(/z/,"",$4); print n, NF, "["$0"]", ($3==0), ($3==""), ($4==0), ($4=="")}',
                        data=b"a   b\n"),
            b"0 4 [a   b] 0 1 0 1\n",
        )
        self.assertEqual(
            self.invoke('{getline x; n=gsub(/z/,"",$4); print n, NF, "["$0"]", ($3==0), ($3==""), ($4==0), ($4=="")}',
                        data=b"a   b\nign\n"),
            b"0 4 [a   b] 0 1 0 1\n",
        )

    def test_m8_regex_normalization_split_and_newline_ws(self):
        cases = [
            (r'{gsub(/[\[\]]/,""); print}', b"[a]\n", b"a\n"),
            (r'/[\]]/', b"a]b\nc\n", b"a]b\n"),
            (r'/[\-]/', b"a-b\nc\n", b"a-b\n"),
            (r'/[\.]/', b"a.b\naxb\n", b"a.b\n"),
            (r'/[\^]/', b"a^b\na\\b\nc\n", b"a^b\n"),
            (r'/[\$]/', b"a$b\nc\n", b"a$b\n"),
            (r'/[\(\)]/', b"(a)\nb\n", b"(a)\n"),
            (r'/[\001-\037]/', b"\x01\n\x1b\nA\n", b"\x01\n\x1b\n"),
            (r'/[\d]/', b"d\n1\n\\\n", b"d\n"),
            (r'/[\w]/', b"w\na\n\\\n", b"w\n"),
            (r'/[\]-a]/', b"]\n^\n_\na\nb\n", b"]\n^\n_\na\n"),
            (r'/\x41/', b"A\nB\n", b"A\n"),
            (r'/\x2e/', b"a.b\naxb\n", b"a.b\naxb\n"),
            (r'/\101/', b"A\nB\n", b"A\n"),
            (r'/\033/', b"\x1b[31m\nplain\n", b"\x1b[31m\n"),
            (r'/^\w+$/', b"abc_1\na-b\n", b"abc_1\n"),
            (r'/a\sb/', b"a b\na\tb\nasb\n", b"a b\na\tb\n"),
            (r'/{/', b"{\na\n", b"{\n"),
            (r'/{$/', b"{\n{a\n", b"{\n"),
            (r'/\${/', b"${\na\n", b"${\n"),
            (r'/{[^}]*}/', b"{abc}\nabc\n", b"{abc}\n"),
            (r'{print gsub("{","<")}', b"{a{b}\n", b"2\n"),
            (r'{sub("^[\\t]+",""); print}', b"\tx\n\ty\n", b"x\ny\n"),
            (r'BEGIN{print split("ab",p,//)}', b"", b"2\n"),
            (r'{getline x; print split("ab",p,//)}', b"1\n2\n", b"2\n"),
            (r'BEGIN{print split("a\nb\tc",p)}', b"", b"3\n"),
            (r'BEGIN{$0="\na\nb\tc\n"; print NF, $1, $2, $3}', b"", b"3 a b c\n"),
        ]
        for prog, inp, want in cases:
            with self.subTest(prog=prog):
                self.assertEqual(self.invoke(prog, data=inp), want)

    def test_m8_printf_huge_numbers_inf_nan_and_parser(self):
        self.assertEqual(
            self.invoke(r'BEGIN{printf "%ld %lu %hd %lx %lX %lo %lf %lg\n", 5, 6, 7, 255, 255, 9, 1.5, 2.5}'),
            b"5 6 7 ff FF 11 1.500000 2.5\n",
        )
        # %x converts -1 to usize_max(). A 64-bit Python can run a 32-bit sawk.
        with self.exe.open("rb") as exe:
            hex_digits = 8 if exe.read(5) == b"\x7fELF\x01" else 16
        self.assertEqual(
            self.invoke(r'BEGIN{printf "%d %i %d %u %x %X %o %x\n", 2^63, 1e19, -1e19, 1e20, 1e20, 1e20, 1e20, -1}'),
            b"9223372036854775808 10000000000000000000 -10000000000000000000 1e+20 1e+20 1e+20 1e+20 " + b"f" * hex_digits + b"\n",
        )
        self.assertEqual(
            self.invoke(r'BEGIN{printf "%#g|%#.0f|%#.3g|%#f|%#.0e|%#G|%#g\n", 1, 2, 1.5, 3, 100000, 1e6, 0}'),
            b"1.00000|2.|1.50|3.000000|1.e+05|1.00000E+06|0.00000\n",
        )
        self.assertEqual(
            self.invoke('BEGIN{print 1e31, -1e31}'),
            b"9999999999999999635896294965248 -9999999999999999635896294965248\n",
        )
        self.assertEqual(
            self.invoke('$1 > 100 { print "GT", $1 } $1 < 10 { print "LT", $1 }',
                        data=b"+inf\n-inf\ninf\n+nan\n-nan\nnan\n"),
            b"GT +inf\nLT -inf\nGT inf\nGT nan\n",
        )
        self.assertEqual(
            self.invoke('{print $1+0, ($1>100), ($1<10), ($1==$1)}',
                        data=b"+inf\n-inf\n+nan\n-nan\ninf\nnan\n"),
            b"+inf 1 0 1\n-inf 0 1 1\n+nan 0 0 0\n" + NEGATIVE_NAN + b" 0 0 0\n0 1 0 1\n0 1 0 1\n",
        )
        self.assertEqual(self.invoke('BEGIN{print "a" !0, "b" !1}'), b"a1 b0\n")
        self.assertEqual(self.invoke('{print NR "-" ++c[$1]}', data=b"a\nb\na\n"), b"1-1\n2-1\n3-2\n")
        self.assertEqual(self.invoke('{print $-0, $-0.0}', data=b"a b\n"), b"a b a b\n")
        self.assertEqual(self.invoke('{print $-1}', data=b"a\n", status=2), b"")
        self.assertEqual(self.invoke('{print NR++}', data=b"a\n", status=2), b"")

    def test_m8_concat_memory_regression(self):
        self.assertEqual(
            self.invoke('BEGIN{for(i=0;i<16000;i++)s=s "abcdefghij"; print length(s)}'),
            b"160000\n",
        )

    def test_m8_review_regressions(self):
        # 1. Numeric filters and NaN ordering (==, !=, <=, >=, <, >).
        self.assertEqual(self.invoke("$1 == 5", data=b"+nan\n-nan\n5\n"), b"5\n")
        self.assertEqual(self.invoke("$1 != 5", data=b"+nan\n-nan\n5\n"), b"+nan\n-nan\n")
        self.assertEqual(self.invoke("$1 <= 5", data=b"+nan\n-nan\n5\n"), b"5\n")
        self.assertEqual(self.invoke("$1 >= 5", data=b"+nan\n-nan\n5\n"), b"5\n")
        # 2, 3, 4. normalize_regex bracket edge cases, escaped ranges, and NUL rejection.
        cases = [
            (r'/[\^\-]/', b"a\n-\n^\n", b"-\n^\n"),
            (r'/[\-\^]/', b"a\n-\n^\n", b"-\n^\n"),
            (r'/[\--0]/', b",\n-\n.\n/\n0\n1\n", b"-\n.\n/\n0\n"),
            (r'/[A-\]]/', b"@\nA\nB\nZ\n[\n\\\n]\n^\n-\n", b"A\nB\nZ\n[\n\\\n]\n"),
            (r'/[\]-\]]/', b"\\\n]\n^\n-\n", b"]\n"),
            (r'/[[\:]/', b"[\n:\na\n", b"[\n:\n"),
            (r'/[\[\:]/', b"[\n:\na\n", b"[\n:\n"),
            (r'/[\[\.]/', b"[\n.\na\n", b"[\n.\n"),
            (r'/[\[\=]/', b"[\n=\na\n", b"[\n=\n"),
            (r'/[^[\:]]/', b"[\n:\na\na]\n", b"a]\n"),
        ]
        for prog, inp, want in cases:
            with self.subTest(prog=prog):
                self.assertEqual(self.invoke(prog, data=inp), want)
        for bad_re in (r'/[a-\]]/', r'/[\x00]/', r'/[\000]/', r'/[\0]/', r'/[\400]/', r'/\x00/'):
            with self.subTest(bad_re=bad_re):
                self.assertEqual(self.invoke(bad_re, data=b"04x\\\n", status=2), b"")
        # 5. -v and positional assignments reject reserved keywords.
        for kw in ("BEGIN", "END", "BEGINFILE", "ENDFILE", "func", "nextfile", "if", "getline"):
            with self.subTest(kw=kw):
                self.assertEqual(self.invoke("-v", f"{kw}=1", "{print}", data=b"x\n", status=2), b"")
                self.assertEqual(self.invoke("{print}", f"{kw}=1", data=b"x\n", status=2), b"")
        # 6. printf edge cases: %010d on inf/nan, %#.0x/%#.0X on 0, %#.0o on 0, %#.4o on 1.
        self.assertEqual(
            self.invoke(r'BEGIN{printf "[%010d][%010d][%010d]\n", -log(0), log(0), 1e999-1e999}'),
            b"[      +inf][      -inf][      " + NAN + b"]\n",
        )
        self.assertEqual(
            self.invoke(r'BEGIN{printf "[%#.0x][%#.0X][%#.0o][%#.4o][%#.4o][%#o]\n", 0, 0, 0, 1, 0, 0}'),
            b"[][][0][0001][0000][0]\n",
        )
        self.assertEqual(
            self.invoke(r'BEGIN{f="[%010d][%#.0x][%#.0o][%#.4o]\n"; printf f, -log(0), 0, 0, 1}'),
            b"[      +inf][][0][0001]\n",
        )
        # 7. Lazy CONVFMT rebuild for numeric fields and dirty-record extend_fields rebuild.
        self.assertEqual(
            self.invoke('{$1+=0.25; CONVFMT="%.3f"; print $0}', data=b"0 1\n"),
            b"0.250 1\n",
        )
        self.assertEqual(
            self.invoke('{$2=$2; gsub(/z/,"",$5); print NF, "["$0"]"}', data=b"a   b\n"),
            b"5 [a b   ]\n",
        )
        self.assertEqual(
            self.invoke('{getline x; $2=$2; gsub(/z/,"",$5); print NF, "["$0"]"}',
                        data=b"a   b\nign\n"),
            b"5 [a b   ]\n",
        )
        # 8. $-x and $-(x) at runtime (x==0 yields $0; x==1 fails; literal $-1 fails at parse).
        self.assertEqual(self.invoke("{x=0; print $-x, $-(x)}", data=b"a b\n"), b"a b a b\n")
        self.assertEqual(self.invoke("{x=1; print $-x}", data=b"a b\n", status=2), b"")
        self.assertEqual(self.invoke("{getline g; x=0; print $-x, $-(x)}", data=b"a b\nign\n"), b"a b a b\n")
        self.assertEqual(self.invoke("{getline g; x=1; print $-x}", data=b"a b\nign\n", status=2), b"")

    def test_m8_sub_no_match_preserves_later_fields_and_nf(self):
        # After sub/gsub finds no match, later fields and NF must still be available.
        self.assertEqual(self.invoke('{ sub(/z/, "", $1); print $2 }', data=b"a b\n"), b"b\n")
        self.assertEqual(
            self.invoke('{ gsub(/,/, "", $1); s += $2 } END { print s }',
                        data=b"a 10\nb,c 20\nd 30\n"),
            b"60\n",
        )
        self.assertEqual(self.invoke('{ sub(/z/, "", $2); print NF, $3, $4 }',
                                     data=b"a b c d\n"), b"4 c d\n")
        self.assertEqual(self.invoke("-F,", '{ sub(/z/, "", $1); print NF, $2, $3 }',
                                     data=b"a,b,c\n"), b"3 b c\n")
        self.assertEqual(self.invoke("-F", "[:,]+", '{ sub(/z/, "", $1); print NF, $2, $3 }',
                                     data=b"a:,b:c\n"), b"3 b c\n")
        self.assertEqual(self.invoke("-F", "", '{ sub(/z/, "", $1); print NF, $2, $3 }',
                                     data=b"abc\n"), b"3 b c\n")
        # Reading $0 preserves the results of a partial or complete field split.
        self.assertEqual(self.invoke('{ n = NF; r = $0; print n, $2, $3, r }',
                                     data=b"a b c\n"), b"3 b c a b c\n")

    def test_m8b_regex_escapes_and_brackets(self):
        cases = [
            (r'/\S+/', b"   \nfoo\n", b"foo\n"),
            (r'/\W+/', b"abc\na-b\n", b"a-b\n"),
            (r'/\<bar\>/', b"foobar\nfoo bar\n", b"foo bar\n"),
            (r'/o\B/', b"fo\nfoo\n", b"foo\n"),
            (r'/\`a/', b"abc\nxa\n", b"abc\n"),
            (r"/c\'/", b"abc\ncx\n", b"abc\n"),
            (r'/a\174b/', b"a\nb\nc\na|b\n", b"a\nb\na|b\n"),
            (r'{print ($0 ~ "\\S+")}', b"   \na\n", b"0\n1\n"),
            (r'BEGIN{print ("S" ~ /[\S]/), ("a" ~ /[\S]/), ("W" ~ /[\W]/), (" " ~ /[\W]/)}', b"", b"1 0 1 0\n"),
            (r'/[a-c-]/', b"a\nc\n-\nd\n", b"a\nc\n-\n"),
            (r'/[-a-c]/', b"a\nc\n-\nd\n", b"a\nc\n-\n"),
            (r'/[a[b]/', b"a\n[\nb\nc\n", b"a\n[\nb\n"),
        ]
        for prog, inp, want in cases:
            with self.subTest(prog=prog):
                self.assertEqual(self.invoke(prog, data=inp), want)
        self.assertEqual(self.invoke("-F", r"\\W+", "{print NF, $1, $2}", data=b"a--b\n"), b"2 a b\n")
        for bad_re in (r'/[a-c-e]/', r'/[a-c--e]/', r'/[[:]]/', r'/[[:]/', r'/[[:foo]/', r'/[a[:]/'):
            with self.subTest(bad_re=bad_re):
                self.assertEqual(self.invoke(bad_re, data=b"a\n", status=2), b"")

    def test_m8b_rec0_dirty_and_ofs_convfmt(self):
        self.assertEqual(self.invoke('{$1=$1; OFS=":"; print}', data=b"a b\n"), b"a b\n")
        self.assertEqual(
            self.invoke('{$1=$1; OFS=":"; sub(/x/,"",$3); print "[" $0 "]"}', data=b"a b\n"),
            b"[a b]\n",
        )
        self.assertEqual(
            self.invoke('{$1=$1; sub(/x/,"",$3); print "[" $0 "]"}', data=b"a b\n"),
            b"[a b ]\n",
        )
        self.assertEqual(
            self.invoke('{$1=$1; print; sub(/x/,"",$3); print "[" $0 "]"}', data=b"a b\n"),
            b"a b\n[a b]\n",
        )
        self.assertEqual(
            self.invoke('{$1=1.25; OFS=":"; CONVFMT="%.3f"; print $0}', data=b"1 2\n"),
            b"1.25 2\n",
        )
        self.assertEqual(
            self.invoke('{$1=1.25; CONVFMT="%.3f"; OFS=":"; print $0}', data=b"1 2\n"),
            b"1.250 2\n",
        )
        self.assertEqual(
            self.invoke('{$1=1.25} END {CONVFMT="%.3f"; print $0}', data=b"1 2\n"),
            b"1.250 2\n",
        )
        self.assertEqual(
            self.invoke('{$1=$1} END {print "[" $0 "]"}', data=b"a   b\n"),
            b"[a b]\n",
        )

    def test_m8b_fflush_forin_snapshot_substr_values_and_printf(self):
        self.assertEqual(
            self.invoke('BEGIN{print fflush(), fflush("/dev/stdout"), fflush("")}'),
            b"0 0 0\n",
        )
        self.assertEqual(
            self.invoke('{x=fflush(); print x, $1}', data=b"hi\n"),
            b"0 hi\n",
        )
        # for (k in a) snapshots live keys before iterating, matching gawk.
        self.assertEqual(
            self.invoke('BEGIN{a["x"]=1;a["y"]=2;a["z"]=3;n=0;for(k in a){n++;delete a}print n,length(a)}'),
            b"3 0\n",
        )
        self.assertEqual(
            self.invoke('BEGIN{a["x"]=1;a["y"]=2;n=0;for(k in a){n++;a["z"]=3}print n,length(a)}'),
            b"2 3\n",
        )
        self.assertEqual(
            self.invoke('BEGIN{a["x"]=1;a["y"]=2;n=0;for(k in a){n++;if(n==1)break}print n}'),
            b"1\n",
        )
        # Nested and recursive for-in loops each keep a snapshot of their keys.
        self.assertEqual(
            self.invoke('function f(d,a,  k,c){c=0;for(k in a){c++;if(d>0)c+=f(d-1,a);delete a[k]}return c} '
                        'BEGIN{a["x"]=1;a["y"]=2;print f(1,a),length(a)}'),
            b"4 0\n",
        )
        self.assertEqual(
            self.invoke('BEGIN{a["x"]=1;a["y"]=2;b["p"]=1;b["q"]=2;t=0;'
                        'for(k in a){for(j in b){t++;delete b[j]}delete a[k]}print t,length(a),length(b)}'),
            b"2 0 0\n",
        )
        # substr handles NaN and infinity in BEGIN and record actions.
        self.assertEqual(
            self.invoke('BEGIN{print "["substr("abc",1,"+nan"+0)"]["substr("abc","+nan"+0,2)"]["substr("abc",1,"+inf"+0)"]["substr("abc","+inf"+0)"]"}'),
            b"[][ab][abc][]\n",
        )
        self.assertEqual(
            self.invoke('{print "["substr($1,1,"+nan"+0)"]["substr($1,"+nan"+0,2)"]["substr($1,1,"+inf"+0)"]["substr($1,"+inf"+0)"]"}',
                        data=b"abc\n"),
            b"[][ab][abc][]\n",
        )
        # Trailing VT (\x0b) and FF (\x0c) in numeric strings.
        self.assertEqual(
            self.invoke('BEGIN{print ("1\x0b"+0), ("1\x0c"+0), ("2.5\x0b"==2.5), ("2.5\x0c"==2.5)}'),
            b"1 1 0 0\n",
        )
        self.assertEqual(
            self.invoke('{print ($1==2.5)}', data=b"2.5\x0b\n2.5\x0c\n"),
            b"1\n1\n",
        )
        # printf ' flag and non-finite float formatting (static and dynamic).
        self.assertEqual(
            self.invoke(r'''BEGIN{printf "[%'d][%'.2f][%+f][%F][%010f][%010E][%010G]\n", 1234567, 1234.5, -log(0), -log(0), -log(0), log(0), -log(0)}'''),
            b"[1234567][1234.50][+inf][+INF][      +inf][      -INF][      +INF]\n",
        )
        self.assertEqual(
            self.invoke(r'''BEGIN{f="[%'d][%'.2f][%+f][%F][%010f][%010E][%010G]\n"; printf f, 1234567, 1234.5, -log(0), -log(0), -log(0), log(0), -log(0)}'''),
            b"[1234567][1234.50][+inf][+INF][      +inf][      -INF][      +INF]\n",
        )
        # O(N) grow_buf concat and cross-record concat.
        self.assertEqual(
            self.invoke('BEGIN{for(i=0;i<50000;i++)s=s "ab"; print length(s), (s?1:0), substr(s,1,4)}'),
            b"100000 1 abab\n",
        )
        self.assertEqual(
            self.invoke('{s=s $1} END{print length(s), s}', data=b"a\nb\nc\nd\n"),
            b"4 abcd\n",
        )

    def test_m8c_multipiece_grow_delete_printf_and_special_vars(self):
        # Multi-piece O(N) string growth and aliasing/order edge cases.
        self.assertEqual(
            self.invoke('BEGIN{for(i=0;i<20000;i++) s = s i "\\n"; print length(s)}'),
            b"108890\n",
        )
        self.assertEqual(
            self.invoke('BEGIN{for(i=0;i<20000;i++) s = s (i ","); print length(s), substr(s,1,8)}'),
            b"108890 0,1,2,3,\n",
        )
        self.assertEqual(
            self.invoke('BEGIN{for(i=0;i<20000;i++) s = s sprintf("%d,", i); print length(s), substr(s,1,8)}'),
            b"108890 0,1,2,3,\n",
        )
        self.assertEqual(
            self.invoke('BEGIN{for(i=0;i<10000;i++) a[i]="v"i; for(i=0;i<10000;i++) s = s a[i] "\\n"; print length(s), substr(s,1,9)}'),
            b"58890 v0\nv1\nv2\n\n",
        )
        self.assertEqual(
            self.invoke('BEGIN{for(i=0;i<10000;i++) s = s substr("abcdef",(i%6)+1,1) tolower("X"); print length(s), substr(s,1,8)}'),
            b"20000 axbxcxdx\n",
        )
        self.assertEqual(
            self.invoke('{s = s (s ? "," : "") $0} END{print s}', data=b"one\ntwo\nthree\n"),
            b"one,two,three\n",
        )
        self.assertEqual(
            self.invoke('{s = s "," $1} END{print s}', data=b"one\ntwo\nthree\n"),
            b",one,two,three\n",
        )
        self.assertEqual(
            self.invoke('BEGIN{s="ab"; s = s "x" s; print s}'),
            b"abxab\n",
        )
        self.assertEqual(
            self.invoke('BEGIN{s="p"; i=1; s = s i (++i); print s, i}'),
            b"p12 2\n",
        )
        self.assertEqual(
            self.invoke('BEGIN{s="a"; s = s (s = "z") "y"; print s}'),
            b"azy\n",
        )
        self.assertEqual(
            self.invoke('BEGIN{s="a"; x=1; s = s (x = 2) x; print s}'),
            b"a22\n",
        )
        self.assertEqual(
            self.invoke('BEGIN{s="a"; x=1; s = s x (x = 2); print s}'),
            b"a12\n",
        )
        self.assertEqual(
            self.invoke('BEGIN{a[1]=1; s="k"; s = s (1 in a) (2 in a); print s}'),
            b"k10\n",
        )
        self.assertEqual(
            self.invoke('BEGIN{s="a"; srand(1); r=srand(1); s="a"; s = s srand(s = "z") "y"; print (s == "a" r "y")}'),
            b"1\n",
        )
        # Deleting array entries frees value strings (single delete, sliding window, delete a).
        self.assertEqual(
            self.invoke('BEGIN{x=sprintf("%1000s",""); for(i=0;i<20000;i++){a[i]=x; delete a[i]} print "ok", length(a)}'),
            b"ok 0\n",
        )
        self.assertEqual(
            self.invoke('BEGIN{x=sprintf("%1000s",""); for(i=0;i<20000;i++){a[i]=x; delete a[i-5]} print length(a)}'),
            b"5\n",
        )
        self.assertEqual(
            self.invoke('BEGIN{x=sprintf("%1000s",""); for(i=0;i<20;i++){for(j=0;j<200;j++)a[j]=x; delete a} print length(a)}'),
            b"0\n",
        )
        # printf .0 precision for integer conversions (static and dynamic).
        fmt_prog = r'''BEGIN{
          printf "[%.0d][%.0i][%.0u][%.0o][%.0x][%.0X]\n", 0, 0, 0, 0, 0, 0
          printf "[%#.0o][%#.0x][%#.0X]\n", 0, 0, 0
          printf "[%.0d][%.0i][%.0u][%.0o][%.0x][%.0X]\n", -0.0, -0.0, -0.0, -0.0, -0.0, -0.0
          printf "[%.0d][%.0i][%.0u][%.0o][%.0x][%.0X]\n", "", "", "", "", "", ""
          printf "[%.0d][%.0i][%.0u][%.0o][%.0x][%.0X]\n", 0.5, 0.5, 0.5, 0.5, 0.5, 0.5
          printf "[%.0d][%.0i][%.0u][%.0o][%.0x][%.0X]\n", -0.5, -0.5, -0.5, -0.5, -0.5, -0.5
          printf "[%.0d][%.0i][%.0u][%.0o][%.0x][%.0X]\n", 1e-300, 1e-300, 1e-300, 1e-300, 1e-300, 1e-300
          printf "[%4.0d][%+4.0d][%4.0o][%#4.0o][%#4.0x]\n", 0, 0, 0, 0, 0
          printf "[%4.0d][%+4.0d][%4.0o][%.0d]\n", 0.5, -0.5, 0.5, 1
        }'''
        expected_fmt = (
            b"[][][][][][]\n"
            b"[0][][]\n"
            b"[][][][][][]\n"
            b"[][][][][][]\n"
            b"[0][0][0][0][0][0]\n"
            b"[0][0][0][0][0][0]\n"
            b"[0][0][0][0][0][0]\n"
            b"[    ][   +][    ][   0][    ]\n"
            b"[   0][  +0][   0][1]\n"
        )
        self.assertEqual(self.invoke(fmt_prog), expected_fmt)
        dyn_fmt_prog = r'''BEGIN{
          f1="[%.0d][%.0i][%.0u][%.0o][%.0x][%.0X]\n"
          f2="[%#.0o][%#.0x][%#.0X]\n"
          f3="[%4.0d][%+4.0d][%4.0o][%#4.0o][%#4.0x]\n"
          f4="[%4.0d][%+4.0d][%4.0o][%.0d]\n"
          printf f1, 0, 0, 0, 0, 0, 0
          printf f2, 0, 0, 0
          printf f1, -0.0, -0.0, -0.0, -0.0, -0.0, -0.0
          printf f1, "", "", "", "", "", ""
          printf f1, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5
          printf f1, -0.5, -0.5, -0.5, -0.5, -0.5, -0.5
          printf f1, 1e-300, 1e-300, 1e-300, 1e-300, 1e-300, 1e-300
          printf f3, 0, 0, 0, 0, 0
          printf f4, 0.5, -0.5, 0.5, 1
        }'''
        self.assertEqual(self.invoke(dyn_fmt_prog), expected_fmt)
        # Trailing OFS=- operand after a file must not alter pending $0 rebuild.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "f"
            path.write_text("a b\n")
            self.assertEqual(self.invoke("{$1=$1} END{print}", str(path), "OFS=-"), b"a b\n")
        # Numeric OFS/ORS/FS/SUBSEP convert to string on assignment using current CONVFMT.
        self.assertEqual(
            self.invoke('BEGIN{OFS=1/3; CONVFMT="%.2f"; print 1,2}'),
            b"10.3333332\n",
        )
        self.assertEqual(
            self.invoke('BEGIN{ORS=1/3; CONVFMT="%.2f"; print 1}'),
            b"10.333333",
        )
        self.assertEqual(
            self.invoke('BEGIN{SUBSEP=1/3; CONVFMT="%.2f"; a[1,2]=9; for(k in a) print k}'),
            b"10.3333332\n",
        )
        self.assertEqual(
            self.invoke('BEGIN{FS=1/3; CONVFMT="%.2f"} {print $1"|"$2}', data=b"a0.333333b\na0.33b\n"),
            b"a|b\na0.33b|\n",
        )


if __name__ == "__main__":
    unittest.main()
