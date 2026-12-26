"""Exercise JSON filtering without needing jq, Blood or a network connection."""
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import unittest

from tools.app_test import AppTests


class JsonCase(AppTests):
    name = "jq"

    def check(self, argv, source, expected, status=0, memory=None, seconds=None):
        def limit():
            import resource

            if memory:
                resource.setrlimit(resource.RLIMIT_AS, (memory << 20, memory << 20))
            if seconds:
                resource.setrlimit(resource.RLIMIT_CPU, (seconds, seconds))

        limited = (memory or seconds) and sys.platform.startswith("linux")
        result = subprocess.run([self.exe, *argv], input=source, capture_output=True,
                                timeout=60 if seconds else 10, preexec_fn=limit if limited else None)
        self.assertEqual(result.returncode, status, (argv, source[:120], result.stderr))
        self.assertEqual(result.stdout, expected)
        if status in (2, 3, 5):
            self.assertTrue(result.stderr)
            self.assertNotIn(b"Slop runtime error", result.stderr)
        else:
            self.assertEqual(result.stderr, b"")

    def check_matches(self, cases):
        for text, pattern, flags, expected in cases:
            with self.subTest(text=text, pattern=pattern, flags=flags):
                query = f"test({json.dumps(pattern)};{json.dumps(flags)})"
                answer = b"" if expected is None else json.dumps(expected).encode() + b"\n"
                self.check([query], json.dumps(text).encode(), answer, 5 if expected is None else 0)


class PortableJsonTests(JsonCase):
    cppflags = ("-DSLOP_NO_PCRE2",)

    def test_escapes_and_classes_without_pcre(self):
        self.check(["-c", r'map(select(test("^\\d+$")))'], b'["404","4d","add","7"]', b'["404","7"]\n')
        self.check_matches((
            ("a1", r"\d", "", True), ("add", r"\d", "", False), ("n", r"\n", "", False), ("a\nb", r"a\nb", "", True),
            ("t", r"\t", "", False), ("a\tb", r"a\tb", "", True), ("a]", r"[\]]", "", True), ("a\\b", r"[\.]", "", False),
            ("v1.2", r"^[\w.]+$", "", True), ("a b", r"^\S+\s\S+$", "", True), ("a.b", r"a\.b", "", True),
            ("a'", r"a\'", "", True), ("bab", "^(ba)", "", True), ("x]", "[^]x]", "", False),
            ("a_b", "^[A-z]+$", "i", True), ("a~b", "^[A-z]+$", "i", False), ("README", "^[a-f]", "i", False),
            ("a word b", r"\bword\b", "", True), ("a sword b", r"\bword\b", "", False), ("ab", r"a\Bb", "", True),
            ("aa", r"^(a)\1$", "", True), ("aA", r"^(a)\1$", "i", True), ("ab", r"^(.)\1$", "", False),
            ("abc", "^(?:ab|x)+c$", "", True), ("abc", "^a.*?c$", "", True), ("aab", "^a{1,2}?b", "", True),
            ("-", r"^[a\-c]$", "", True), ("b", r"^[a\-c]$", "", False), ("\\", r"^[\\]$", "", True), ("[", "^[[]$", "", True),
            ("^", r"^[\^\]]$", "", True), ("\\", r"^[\^\]]$", "", False), ("+", "^[+--]$", "", True), ("&", "^[a&&b]$", "", True),
            ("{a", "^{", "", True), ("a{,2}", "a{,2}$", "", True), ("aa", "^a{,2}$", "", False), ("\x1b", r"^\e$", "", True)))

    def test_newlines_and_nul_without_pcre(self):
        self.check_matches((
            ("a\nb", "a.b", "", False), ("a\nb", "a.b", "s", False), ("a\nb", "a.b", "m", True), ("a\nb", "a.b", "p", True),
            ("a\nb", "a$", "", False), ("a\nb", "^b", "", False), ("a\n", "^a", "", True), ("a\n", r"a\z", "", False),
            ("$\n", r"\$", "", True), ("a\n", "[$]", "", False), ("a\0b", "a.b", "", True), ("a\0b", "b", "", True),
            ("a\n", "a$", "", True), ("a\n\n", "a$", "", False), ("a\n", "(b|a$)", "p", True), ("a\n", r"a\Z", "", True),
            ("a\n", "a$", "n", True), ("\n", "^$", "", True), ("a\n", r"b$|a\z", "", None), ("a\0b", "a.b", "p", True),
            ("a\nb", "^a$|^b$", "", False), ("a\nb", r"(^|\s)b(,|$)", "", True), ("ab", "a^b|a$b", "", False),
            ("a\nb", r"(\s|^)b($|,)", "", True), ("a\nb", r"(,|(?:^|a))\nb", "", True),
            # The engine takes a newline that the pattern has matched for the edge of a line.
            ("a\nb", r"a\n^b", "", None), ("a\nb", r"\s\Ab", "", None), ("a\nb", r"a$\nb", "", None), ("a\nb", r"(a\z)\s", "", None),
            ("a\nb", ".^", "p", None), ("a\nb", r"\D(^b)", "", None), ("a\nbc", r"(^b|a\n)+c", "", None), ("a\nb", r"(^|\n){2}b", "", None),
            # A group that it repeats can lose its anchors.
            ("bb", "(^b){2}", "", None), ("baba", "(||$b)+", "n", None), ("bb", "^(|(^b))+$", "", None), ("bb", "^((^b)?|a)*$", "", None),
            ("aaa ", r"(\ba){2}", "", None),
            ("cab", "(^|c)(ab)+", "", True), ("ab", "(^a)?b{1}", "", True)))

    def test_text_that_is_not_ascii_without_pcre(self):
        self.check_matches((
            ("é foo", "foo", "", True), ("café foo", "foo$", "", True), ("é foo", "^é foo$", "", True), ("né", "é", "", True),
            ("é", "^(a|é)$", "", True), ("é7", "[0-9]$", "", True), ("é", "^[a-z]+$", "", False), ("éé", "^(é){2}$", "", True),
            ("é", "^.$", "", True), ("é", "^..$", "", False), ("é\n日", "^.{3}$", "p", True), ("é", "^[^a]$", "", True),
            ("é a", "^[^ ]+ a", "", True), ("éé", "^é{2}$", "", True), ("a", "é?a", "", True), ("é", r"^\é$", "", True),
            ("é — 7", r"^\S\s\D\s\d$", "", True), ("CAFÉ Foo", "^caf. foo$", "i", True), ("foo", "é|FOO", "i", True),
            # The engine knows no classes or cases of other characters.
            ("é", "^[é]$", "", None), ("é", r"^\w$", "", None), ("é", r"\W", "", None), ("é", "[[:alpha:]]", "", None),
            ("éa", r"\ba", "", None), ("\u00a0", r"\s", "", None), ("٣", r"\d", "", None), ("é", r"(.)\1", "", None),
            ("É", "é", "i", None), ("ß", "ss", "i", None), ("\u212a", "k", "i", None), ("\ufb03", "ffi", "i", None)))

    def test_patterns_that_need_pcre(self):
        self.check_matches([("ab", pattern, "", None) for pattern in (
            "a(?=b)", "a++", "a{1}+", "a+??", r"\p{L}", r"(a)*\1", r"(?:b|(a))\1", r"\u0061", r"a\v", r"[\D]", r"\x00", "(", ")", "[a",
            "*a", "^*", "a\\", "[a\\", "[[:a")])
        self.check_matches((("ab", "a b", "x", None),))
        for pattern, message in ((r"\p{L}", b"sjq: test: this escape needs PCRE2\n"), ("(", b"sjq: test: parentheses not balanced" if sys.platform == "darwin" else b"sjq: test: Unmatched (")):
            with self.subTest(pattern=pattern):
                result = subprocess.run([self.exe, f"test({json.dumps(pattern)})"], input=b'"a"', capture_output=True, timeout=10)
                self.assertTrue(result.stderr.startswith(message), result.stderr)


class JsonTests(JsonCase):
    def test_options_interleaved_with_filter_and_input_files(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        a, b, query = root / "a", root / "b", root / "filter.jq"
        a.write_text('{"x":1}')
        b.write_text('{"x":2}')
        query.write_text("{x, tag:$tag}")
        self.check([".x", a, "-c", b], b"", b"1\n2\n")
        self.check(["-f", query, a, "--arg", "tag", "-c", b, "-c"], b"",
                   b'{"x":1,"tag":"-c"}\n{"x":2,"tag":"-c"}\n')
        self.check(["--from-file", query, "-c", "--argjson", "tag", "2"],
                   b'{"x":0}', b'{"x":0,"tag":2}\n')
        self.check(["map(.x)", a, "-s", b, "-c"], b"", b"[1,2]\n")
        self.check(["length", a, "-s", "-", "-c", b], b"false true", b"4\n")
        self.check(["$ARGS.positional", "-nc", "--args", "1", "--jsonargs", "-2",
                    "--args", "--", "-c", "--arg"], b"", b'["1",-2,"-c","--arg"]\n')
        self.check([".", "-c", "--bad-option"], b"1", b"", 2)
        self.check(["-f", "-c"], b"", b"", 2)
        self.check(["-f", root / "missing"], b"", b"", 2)
        (root / "-c").write_text("7")
        result = subprocess.run([self.exe, ".", "--", "-c"], cwd=root, input=b"9",
                                capture_output=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"7\n", b""))

    def test_rows_release_copies_of_outer_bindings(self):
        # Each row may copy the document bound to $r, 100 KB here.
        rows = [{"n": i % 7, "pad": "x" * 80} for i in range(1000)]
        data = json.dumps({"rate": 2, "items": rows}).encode()
        doubled = [row["n"] * 2 for row in rows]
        for query, expected in (
                ("[.items[] as $x | $x.n * $r.rate]", doubled),
                ("[(.items[].n + 1) as $x | $x * $r.rate - $r.rate]", doubled),
                ("[(.items[].n + 1) | . as $x | $x * $r.rate - $r.rate]", doubled),
                (".items | sort_by(. as $x | $x.n * $r.rate) | map(.n * 2)", sorted(doubled)),
                ("isempty((.items[].n + 1) as $x | select($x > 7 * $r.rate))", True)):
            with self.subTest(query=query):
                self.check(["-c", ". as $r | " + query], data,
                           json.dumps(expected, separators=(",", ":")).encode() + b"\n", memory=96)

    def test_nested_bindings_do_not_copy_outer_values_for_each_row(self):
        rows = [{"id": f"k{i}", "n": i % 7} for i in range(12000)]
        table = {row["id"]: row["n"] + 1 for row in rows}
        data = json.dumps({"rate": 2, "rows": rows, "table": table}).encode()
        doubled = b"%d\n" % sum(row["n"] * 2 for row in rows)
        tripled = b"%d\n" % sum(row["n"] * 3 for row in rows)
        total = b"%d\n" % sum(table.values())
        for query, expected in (
                ("[. as $d | .rows[] as $r | $r.n * $d.rate] | add", doubled),
                ("[. as $d | .rows[] | .n as $n | $n * $d.rate] | add", doubled),
                (". as $d | reduce .rows[] as $r (0; . + $r.n * $d.rate)", doubled),
                (". as $d | .rows | map(. as $r | $r.n * $d.rate) | add", doubled),
                ("def f($r; $d): $r.n * $d.rate; . as $d | [.rows[] | f(.; $d)] | add", doubled),
                # Two large values from different documents, and one inside the other.
                (". as $d | (.rows | map(.n * 3)) as $m | .table as $t | "
                 "[$d.rows[] as $r | $r.n as $n | ($n * $d.rate) as $x | $x + $n] | add", tripled),
                (".table as $t | (.rows | map(.n)) as $m | [.rows[].id as $k | $t[$k]] | add", total),
                (". as $d | .rows as $rows | .table as $t | .rate as $k | "
                 "[$rows[] as $r | $t[$r.id] as $v | $v * $k - $v * ($d.rate - 1)] | add", total)):
            with self.subTest(query=query):
                self.check(["-c", query], data, expected, seconds=4)

    def test_nested_bindings_keep_their_own_documents(self):
        data = (b'{"r":[{"a":1,"b":"x","l":[1,2]},{"a":2,"b":"y","l":[]},{"a":3,"b":"z","l":[7]}],'
                b'"t":{"x":10,"y":20,"z":30},"w":[[1,2],{"k":[3]},"s"],"n":2}')
        for query, expected in (
                (". as $d | (.t | to_entries | from_entries) as $m | (.r | map(.b)) as $k | .r[] as $x | "
                 "(.n + $x.a) as $s | [$m[$x.b], $k[$x.a - 1], $s, $d.n, $x.l]",
                 b'[10,"x",3,2,[1,2]]\n[20,"y",4,2,[]]\n[30,"z",5,2,[7]]\n'),
                (".r as $a | .t as $b | .w as $c | .n as $e | .r[0] as $f | (.n | tostring) as $g | .r[1] as $h | "
                 "[$a[0].a, $b.x, $c[2], $e, $f.b, $g, $h.b]", b'[1,10,"s",2,"x","2","y"]\n'),
                ("(.n | tostring) as $a | (.t | tojson) as $b | (.r | tojson) as $c | . as $d | .n as $e | "
                 "(.w | tojson) as $f | [$a, ($b | length), ($c | length), $d.n, $e, $f]",
                 b'["2",22,74,2,2,"[[1,2],{\\"k\\":[3]},\\"s\\"]"]\n'),
                (".missing as $a | .n as $b | .nope as $c | (.n + 1) as $d | .also as $e | [$a, $b, $c, $d, $e]",
                 b"[null,2,null,3,null]\n"),
                (". as $x | .n as $x | (.n + 5) as $x | .t.y as $x | [$x] as $y | [$x, $y]", b"[20,[20]]\n"),
                # isempty() returns to the variables of an outer branch.
                (". as $d | [isempty((.r[] as $x | .w[] as $y | $x.a, $y) as $z | ($d.t | tojson) as $s | "
                 '($z | tojson) as $p | select($p == "3" and $s != "" and $d.n == 2))]', b"[false]\n"),
                ("[isempty((.r[] as $x | .w[] as $y | ($x.a | tostring) as $q | $x.a, $y, $q) as $z | .n as $m | "
                 'select($z == "4" and $m == 2))]', b"[true]\n")):
            with self.subTest(query=query):
                self.check(["-c", query], data, expected)
        # A copied variable may be nested as deeply as any other value in an array.
        self.check(["-c", '.[0] as $a | [1,2] as $b | ("x" * 3000) as $c | ("y" * 4000) as $d | '
                    "[$a == .[0], ($b | length), ($c + $d | length)]"],
                   b"[" + b"[" * 255 + b"1" + b"]" * 256, b"[true,2,7000]\n")

    def test_repeated_lookups_do_not_walk_the_container_again(self):
        count = 60000
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        table = root / "table.json"
        keys = [f"u{i}" for i in range(count)]
        table.write_text(json.dumps({key: i for i, key in enumerate(keys)}))
        rows = "".join(f'{{"id":"{key}"}}\n' for key in keys).encode()
        numbers = b"".join(b"%d\n" % i for i in range(count))
        for query in (".id as $k | $m[0][$k]", "$m[0][.id]"):
            with self.subTest(query=query):
                self.check(["--slurpfile", "m", table, query], rows, numbers, seconds=4)
        data = b'{"keys":' + json.dumps(keys).encode() + b',"table":' + table.read_bytes() + b"}"
        total = b"%d\n" % sum(range(count))
        for query, expected in ((". as $d | [.keys[] | $d.table[.]] | add", total),
                                (". as $d | .keys | map(select(. as $k | $d.table | has($k))) | length", b"%d\n" % count),
                                ("[.table[] as $i | .keys[-1 - $i] | length] | add", b"%d\n" % sum(map(len, keys)))):
            with self.subTest(query=query):
                self.check(["-c", query], data, expected, seconds=4)

    def test_repeated_lookups_find_the_same_member_every_time(self):
        # The way to find a member changes after many lookups in one container.
        for size in (63, 64, 100):
            members = [f'"k{i}":{i}' for i in range(size)] + ['"caf\\u00e9":"e"', '"k3":"last"', '"in":{"k1":"inner"}']
            table = "{" + ",".join(members) + "}"
            array = json.dumps(list(range(size)))
            keys = ["k0", "k3", "caf\u00e9", "missing", "", f"k{size - 1}"] * 40
            found = [0, "last", "e", None, None, size - 1] * 40
            places = [0, 1, -1, size - 1, size, -size, -size - 1] * 40
            items = [0, 1, size - 1, size - 1, None, 0, None] * 40
            data = f'{{"t":{table},"a":{array},"keys":{json.dumps(keys)},"places":{places}}}'.encode() * 2
            for query, expected in ((". as $d | [.keys[] | $d.t[.]]", found),
                                    ("[.keys[] as $k | .t | has($k)]", [x is not None for x in found]),
                                    ("[.keys[] as $k | .t.in.k1] | unique", ["inner"]),
                                    (". as $d | [.places[] | $d.a[.]]", items),
                                    (". as $d | [.keys[] | $d.t[.]] | [length, ($d.t | length), ($d.a | add)]",
                                     [240, size + 2, sum(range(size))])):
                with self.subTest(size=size, query=query):
                    self.check(["-c", query], data,
                               (json.dumps(expected, separators=(",", ":")).encode() + b"\n") * 2)

    def test_sorting_releases_memory_after_each_comparison(self):
        # A comparison may decode two strings or keys, or index two wide objects.
        order = [i * 7919 % 40000 for i in range(40000)]
        names = [f"caf\u00e9 {i:05}" for i in order]
        self.check(["-c", "sort | [length, .[0], .[-1]]"], json.dumps(names).encode(),
                   '[40000,"café 00000","café 39999"]\n'.encode(), memory=64)
        rows = [{"caf\u00e9": i % 5000} for i in order]
        self.check(["-c", "unique | [length, .[-1]]"], json.dumps(rows).encode(),
                   '[5000,{"café":4999}]\n'.encode(), memory=64)
        rows = [{'say "hi"': i} for i in range(1200)]
        self.check(["-c", "(.[:600] - .[600:]) | length"], json.dumps(rows).encode(), b"600\n", memory=64)
        wide = [{**{f"k{k:02}": 1 for k in range(40)}, "z": i % 1000} for i in order[:3000]]
        for query in ("unique | length", "group_by(.) | length", "([.[0]] - .), (. - .[:1]) | length",
                      "[.[] as $x | select($x == {z:1}) | 1] | length"):
            with self.subTest(query=query):
                kept = [w for w in wide if w != wide[0]]
                expected = {"([": b"0\n%d\n" % len(kept), "[.": b"0\n"}.get(query[:2], b"1000\n")
                self.check(["-c", query], json.dumps(wide).encode(), expected, memory=64)

    def test_adding_objects_drops_replaced_members(self):
        # Only the value of the accumulator counts towards the 64 MiB limit.
        for steps, size in ((70, 1000000), (5, 25000000), (3, 40000000)):
            member = f'{{last:("x" * {size})}}'
            for query in (f"reduce .[] as $i ({{}}; . + {member})", f"reduce .[] as $i ({{}}; . * {member})",
                          f"map({member}) | add"):
                with self.subTest(size=size, query=query):
                    self.check(["-c", query + " | [length, (.last | length)]"],
                               json.dumps(list(range(steps))).encode(), b"[1,%d]\n" % size)
        self.check(["-c", '[{a:1,b:("x" * 40000000)}, {c:2,"\\u0062":("y" * 40000000)}, {a:3}] | add | [keys, .a, .b[:2]]'],
                   b"null", b'[["a","b","c"],3,"yy"]\n')
        self.check(["-c", '{a:("x" * 40000000)} + {b:("x" * 40000000)}'], b"null", b"", 5)
        self.check(["-c", "reduce .[] as $i ({b:0,a:0}; . + {a:$i,c:{d:$i,e:1}} | .c += {d:[$i,1e-8+0]})"],
                   json.dumps(list(range(3000))).encode(),
                   b'{"b":0,"a":2999,"c":{"d":[2999,1e-08],"e":1}}\n')
        rows = b"[" + b",".join(b"%d" % i for i in range(70)) + b"]"
        for objects in ('[.[] | {last:("x" * 1000000)}]', '[.[] | {key:tostring, value:{last:("x" * 1000000)}}] | from_entries'):
            with self.subTest(objects=objects):
                self.check(["-c", objects + " | add | [length, (.last | length)]"], rows, b"[1,1000000]\n")
        self.check(["-c", '[.[] | [{key:tostring, value:("x" * 1000000)}] | from_entries] | add'], rows, b"", 5)

    def test_reduce_limits_each_accumulator_independently(self):
        # The sum of the intermediate lengths exceeds 64 MiB. The largest
        # object is less than 32 KiB and each key retains a small counter.
        rows = [{"k": f"key-{i % 1600}"} for i in range(6400)]
        query = 'reduce .[] as $r ({}; .[$r.k] += 1) | [length,.["key-1599"]]'
        self.check(["-c", query], json.dumps(rows).encode(), b"[1600,4]\n")

    def test_assignment_binds_more_tightly_than_default(self):
        data = b'{"a":0,"b":null} {"a":null,"b":null}'
        self.check(["-c", ".a = .b // 1"], data, b'{"a":null,"b":null}\n' * 2)
        self.check(["-c", ".a = (.b // 1)"], data, b'{"a":1,"b":null}\n' * 2)
        self.check(["-c", ".a // .b = 1"], data, b'0\n{"a":null,"b":1}\n')
        self.check(["-c", ".a += 1 // 2"], data, b'{"a":1,"b":null}\n' * 2)
        self.check(["-c", ".a |= . // 2"], data, b'{"a":0,"b":null}\n{"a":null,"b":null}\n')
        for program in (".a = .b = 3", ".a |= .b += 1", ".a //= .b = 0"):
            self.check(["-c", program], data, b"", 3)

    def test_recursive_merge_respects_insertion_order_and_decoded_keys(self):
        data = (br'{"a":{"p":1,"x":0},"z":[1],"d":0,"a":{"p":2,"x":3}}' b'\n')
        self.check(["-c", r'. * {"\u0061":{y:1,x:4},z:[2],d:null,f:{v:5}}'], data,
                   b'{"a":{"p":2,"x":4,"y":1},"z":[2],"d":null,"f":{"v":5}}\n')
        self.check(["-c", '.a *= {k:{n:true}}'], data,
                   b'{"a":{"p":2,"x":3,"k":{"n":true}},"z":[1],"d":0}\n')
        self.check(["-c", '. * {a:{b:{c:2}},e:{}} | .a.b'], b'{"a":{"b":{"d":1}}}',
                   b'{"d":1,"c":2}\n')
        self.check(["-c", ". * {}"], b"[]", b"", 5)
        full = b'{"a":' * 256 + b'0' + b'}' * 256
        self.check(["-c", ". * ."], full, full + b"\n")
        self.check(["-c", ". * ."], b'{"a":' + full + b'}', b"", 5)

    def test_paths_missing_keys_and_duplicates(self):
        rows = (b'{"a":{"x":1},"a":{"x":2}}\n{"a":{"x":4},"a":{}}\n'
                b'{"a":{"x":3},"z":{"x":99}}\n{"a":{"\\u0078":5}}\n{}\n')
        self.check(["-rS", ".a.x"], rows, b"2\nnull\n3\n5\nnull\n")
        self.check(["-c", '.["a"].x'], rows, b"2\nnull\n3\n5\nnull\n")
        self.check(["-c", ".a.x?"], b'{"a":1}{"a":null}', b"null\n")
        self.check(["-c", ".a.x"], b'{"a":[]}', b"", 5)

    def test_compact_identity_and_sorted_rendering(self):
        values = [{"a": 2, "nested": [True, None, "01\n\t", "🥝", "b\\c"]},
                  {"x": {"b": "a", "a": [{"z": 1, "c": "č"}]}, "empty": {}}, False, []]
        data = b"\n".join(json.dumps(v).encode() for v in values)
        for sort in (False, True):
            expected = b"".join(json.dumps(v, sort_keys=sort, separators=(",", ":"),
                                           ensure_ascii=False).encode() + b"\n" for v in values)
            self.check(["-cS" if sort else "-c", "."], data, expected)
        self.check(["-c", "."], b'{"x":1, "y":3,"x":9}', b'{"x":9,"y":3}\n')
        self.check(["."], b'[{},[1],null]', b'[\n  {},\n  [\n    1\n  ],\n  null\n]\n')

    def test_selection_projection_and_raw_strings(self):
        data = (b'{"days":-1,"data":{"title":"first"}}\n'
                b'{"days":0.031,"data":{"title":"x"}}\n'
                b'{"days":0.3,"data":{"title":"\\ud83e\\udd95"}}\n')
        self.check(["-c", "select(.days >= 3e-1) | {label: .data.title, days}"],
                   data, '{"label":"🦕","days":0.3}\n'.encode())
        self.check(["-j", ".data.title"], data, "firstx🦕".encode())
        self.check(["--raw-output0", "."], b'"x" "y"', b"x\0y\0")
        self.check(["--raw-output0", "."], b'"x\\u0000"', b"", 5)

    def test_grouping_sorting_and_iteration(self):
        data = b'[{"k":"b","n":[1,2]},{"k":"a","n":[3]},{"k":"b","n":[4,5]}]'
        self.check(["-c", "group_by(.k) | map({k: .[0].k, count: length})"],
                   data, b'[{"k":"a","count":1},{"k":"b","count":2}]\n')
        self.check(["-c", "sort_by(.k) | map(.n[-1])"], data, b"[3,2,5]\n")
        self.check(["-c", "unique_by(.k) | .[].n[0]"], data, b"3\n1\n")
        self.check(["-c", "[.[] | select(.k == \"b\") | .n[]]"], data, b"[1,2,4,5]\n")
        self.check(["-c", "keys"], b'{"z":1,"a":2}', b'["a","z"]\n')

    def test_null_reverse_and_supported_entry_spellings(self):
        self.check(["-c", '[reverse,has("a"),.[:1]]'], b"null", b"[[],false,null]\n")
        self.check(["-c", "from_entries"],
                   b'[{"Name":"a","Value":1},{"key":"b","value":false,"Value":4}]',
                   b'{"a":1,"b":false}\n')
        self.check(["-c", "from_entries"],
                   b'[{"key":null,"name":"a","value":1},{"key":false,"Key":"b","name":"later","Value":2},'
                   b'{"key":null,"Key":false,"name":null,"Name":"c","value":null,"Value":3},'
                   b'{"key":"","name":"later","value":4}]', b'{"a":1,"b":2,"c":null,"":4}\n')
        for row in (b'{"k":"a","v":1}', b'{"K":"a","V":2}', b'{"key":null}',
                    b'{"key":0,"name":"a"}', b'{"key":true,"Name":"a"}', b'{"key":false}'):
            self.check(["-c", "from_entries"], b"[" + row + b"]", b"", 5)

    def test_from_entries_and_slurp_files(self):
        data = b'[{"key":"x","value":1},{"name":"a","Value":2},{"Key":"x","value":3}]'
        self.check(["-c", "from_entries"], data, b'{"x":3,"a":2}\n')
        with tempfile.TemporaryDirectory() as tmp:
            files = [Path(tmp, f"file {i}.json") for i in range(2)]
            for i, path in enumerate(files):
                path.write_text(f"{i}\n{i}\n")
            self.check(["-sc", ".", *files], b"", b"[0,0,1,1]\n")
            self.check(["-s", "length", *files], b"", b"4\n")
            program = Path(tmp, "filter")
            program.write_text(".k")
            self.check(["-r", "-f", program], b'{"k":"hi"}', b"hi\n")

    def test_filter_file_with_named_filters_and_comments(self):
        with tempfile.TemporaryDirectory() as tmp:
            program = Path(tmp, "scores.jq")
            program.write_text("""# Fraction of positive scores, rounded to two places.
def fraction(n; d):
  if d == 0 then 0 else (n * 100 / d | round) / 100 end;
def positive: map(select(. > 0)) | length;
group_by(.team) | map({
  team: .[0].team,
  share: (map(.score) | fraction(positive; length))
}) # end
""")
            first, second = Path(tmp, "one.jsonl"), Path(tmp, "two.jsonl")
            first.write_bytes(b'{"team":"b","score":0}\n{"team":"a","score":2}')
            second.write_bytes(b'{"team":"a","score":0}\n{"team":"a","score":4}')
            self.check(["-sc", "-f", program, first, second], b"",
                       b'[{"team":"a","share":0.67},{"team":"b","share":0}]\n')
            second.write_bytes(b'{"team":"a","score":4} # invalid JSON')
            self.check(["-sc", "-f", program, first, second], b"", b"", 5)
            # An odd run of backslashes continues a comment. A lone CR does not end it.
            for tail, expected in ((b"\\\n + 1\n", 1), (b"\\\r\n + 1\n", 1), (b"\r + 1\n", 1),
                                   (b"\\\n + 1 \\\n + 1\n + 1\n", 2), (b"\\\\\n + 1\n", 2),
                                   (b"\r\n + 1\n", 2), (b"\\", 1)):
                with self.subTest(tail=tail):
                    program.write_bytes(b"1 # note " + tail)
                    self.check(["-n", "-f", program], b"", f"{expected}\n".encode())
        self.check(["-c", '# ignored\r\n["#", .["a#b"]] # tail'], b'{"a#b":1}', b'["#",1]\n')

    def test_filter_parameters_follow_input_and_capture_their_caller(self):
        self.check(["-c", "def twice(f): f | f; twice(.next) | .n"],
                   b'{"next":{"n":2,"next":{"n":3}}}', b"3\n")
        self.check(["-c", "def first_or(f; g): if length == 0 then g else .[0] | f end;"
                    " first_or(.n; 1/0)"], b'[{"n":4}]', b"4\n")
        self.check(["-c", "def hidden(f): 7 as $x | [f,$x];"
                    " 3 as $x | hidden(. as $z | $x+$z)"], b"5", b"[8,7]\n")
        self.check(["-c", "def scale($n): map(. * $n); scale(.[0])"],
                   b"[3,4,5]", b"[9,12,15]\n")
        self.check(["-c", "def a: 2; def b(x): a+x; def a: 4; [a,b(1)]"], b"0", b"[4,3]\n")
        self.check(["-c", "def collect(f): [f]; collect(.a,.b)"],
                   b'{"a":1,"b":2}', b"[1,2]\n")
        self.check(["-c", "def pair($n): [$n,$n]; pair(1,2)"],
                   b"null", b"[1,1]\n[2,2]\n")
        self.check(["-c", "def twice(f): map(f | f); def inc(n): . + n; twice(inc(2))"],
                   b"[1,2]", b"[5,6]\n")
        self.check(["-c", 'def keep(p): map(select(test(p;"i"))); keep("^a#")'],
                   b'["A#1","b","a#"]', b'["A#1","a#"]\n')
        self.check(["-nc", "def trueish: 1; def nullable(false_f): [false_f]; [trueish, nullable(2), null]"],
                   b"", b"[1,[2],null]\n")

    def test_invalid_filter_definitions(self):
        for query in ("# comment", "def f: .;", "def f: . f", "def f(x): x; f",
                      "def f(x): x; f(1;2)", "def f(x;): x; f(.)", "def f(x): x; f(1;)",
                      "def f(x): x; f(", "def broken: missing; .", "def f(x): x; f(missing)",
                      "def f: f; f", "def f(x): $x; f(2)", "def f: 1; f() |",
                      "def match_it(p): test(p); match_it(.pattern)"):
            with self.subTest(query=query):
                self.check(["-c", query], b"0", b"", 3)

    def test_filter_expansion_respects_output_and_work_limits(self):
        # Object members accept one output. Reject a stream instead of
        # dropping a branch or concatenating two values into invalid JSON.
        for query in ("def values: 1,2; {n:values}", "def show($n): $n; {n:show(1,2)}"):
            self.check(["-c", query], b"null", b"", 3)
        definitions = "def f0: .;" + "".join(
            f"def f{i}: f{i-1} | f{i-1};" for i in range(1, 30))
        self.check(["-c", definitions + "f29"], b"null", b"", 3)

    def test_argument_is_data_and_exit_status(self):
        title = 'a" or | .name \\n 🦕'
        src = json.dumps([{"title": "other"}, {"title": title}]).encode()
        self.check(["-r", "--arg", "title", title, ".[] | select(.title == $title) | .title"],
                   src, title.encode() + b"\n")
        self.check(["-n", "-e", "."], b"invalid", b"null\n", 1)
        self.check(["-e", "select(.ok)"], b'{"ok":false}', b"", 4)
        self.check(["-ce", "."], b"false\n0", b"false\n0\n")
        self.check(["-Rsc", "."], b"a\nb\r\n", b'"a\\nb\\r\\n"\n')
        self.check(["-e", ".x"], b'{"x":false}', b"false\n", 1)

    def test_lone_low_surrogates_become_replacement_characters(self):
        data = br'{"a":"\udc00\ud83e\udd95\udfff","b":1}'
        self.check(["-c", ".b"], data, b"1\n")
        self.check(["-c", "[.a, (.a | length), (.a | explode)]"], data,
                   '["�🦕�",3,[65533,129429,65533]]\n'.encode())
        self.check(["-r", ".a"], data, "�🦕�\n".encode())
        self.check(["-c", '."�"'], br'{"\udc00":1}', b"1\n")
        self.check(["-c", "."], br'"\ud800\u0041"', b"", 5)

    def test_invalid_json_even_in_unselected_subtrees(self):
        for invalid in (b'{"x":1,"other":[2,]}', b'{"x":1}x', b'{"x":1,"other":03}',
                        b'{"x":1,"y":"\\ud800"}', b'{"q": ["\\q"]}', b'{"a":"\xff"}',
                        b'{"x":1,"other":"\x00"}', b'{"x":2,"e":1e+}', b'{"x":true'):
            for args in (["-c", "."], ["-r", ".x"], ["-c", "select(.x == 0) | {x}"]):
                with self.subTest(invalid=invalid, args=args):
                    prefix = b'{"x":1}\n' if invalid == b'{"x":1}x' else b""
                    if args[1] == ".x" and prefix:
                        prefix = b"1\n"
                    if args[1].startswith("select"):
                        prefix = b""
                    self.check(args, invalid, prefix, 5)
        self.check(["-c", "."], b"1\n[", b"1\n", 5)

    def test_bad_options_and_filters(self):
        for query in ("bad", ".[", ".x |", "select(", ".a..b", ".[]|{x:}", "map(.x", ""):
            with self.subTest(query=query):
                self.check([query], b'{}', b"", 3)
        self.check(["--unknown", "."], b"", b"", 2)

    def test_optional_output_and_rollback(self):
        rows = b'[{"x":1},false,{"x":3}]'
        self.check(["-c", ".[] | {x: .x}"], rows, b'{"x":1}\n', 5)
        self.check(["-c", "map(.x)"], rows, b"", 5)
        self.check(["-c", "map({x: .x?})"], rows, b'[{"x":1},{"x":3}]\n')
        # Earlier results also survive when they pass through another filter.
        self.check(["-c", "(.a, .b.c) | . + 1"], b'{"a":1,"b":"x"}', b"2\n", 5)
        self.check(["-c", "(.[] | . + 1) as $v | $v"], b'[1,2,"x",4]', b"2\n3\n", 5)
        self.check(["-c", "((.[] | . + 1) as $v | $v) | [.]"], b'[1,2,"x",4]', b"[2]\n[3]\n", 5)
        self.check(["-c", "if .a then .a, .b.c else 0 end | . + 1"], b'{"a":1,"b":"x"}', b"2\n", 5)
        self.check(["-c", "[(.a, .b.c) | . + 1]"], b'{"a":1,"b":"x"}', b"", 5)
        self.check(["-c", "{a:.x,b:.x,a:.z}"], b'{"x":1,"z":2}', b'{"a":2,"b":1}\n')
        self.check(["-c", "{n: (.x | length)}"], b'{"x":-2.40}', b'{"n":2.4}\n')
        self.check(["-c", "{n: .x | length, a:.x | reverse | .[0]}"],
                   b'{"x":[1,2]}', b'{"n":2,"a":2}\n')
        self.check(["-c", "{n:.x | length | .+1, y}"], b'{"x":"ab","y":4}', b'{"n":3,"y":4}\n')
        self.check(["-c", "{n:.x as $x | $x}"], b'{"x":1}', b"", 3)
        self.check(["-c", "{x, n:length, ok:true}"], b'{"x":1,"z":2}', b'{"x":1,"n":2,"ok":true}\n')

    def test_wide_object_and_duplicate_keys(self):
        pairs = [{"key": f"x{i}", "value": i} for i in reversed(range(500))]
        obj = {x["key"]: x["value"] for x in pairs}
        text = json.dumps(obj)[:-1] + ', "x123": "changed"}'
        obj["x123"] = "changed"
        compact = json.dumps(obj, separators=(",", ":")).encode() + b"\n"
        self.check(["-c", "."], text.encode(), compact)
        self.check(["-Sc", "keys"], text.encode(),
                   json.dumps(sorted(obj), separators=(",", ":")).encode() + b"\n")
        entries = {x["key"]: x["value"] for x in pairs}
        self.check(["-Sc", "from_entries"], json.dumps(pairs).encode(),
                   json.dumps(entries, sort_keys=True, separators=(",", ":")).encode() + b"\n")

    def test_logical_operators_and_typed_arguments(self):
        data = (b'[{"kind":"b","a":4,"b":2},{"kind":"a","a":2,"b":3},'
                b'{"kind":"b","a":1,"b":1},{"kind":"c","a":0,"b":1}]')
        query = ('map(select(.kind == $settings.kind and .a > .b or .kind == $backup))'
                 ' | map(.a)')
        self.check(["-c", "--argjson", "settings", '{"kind":"b"}',
                    "--arg", "backup", "a", query], data, b"[4,2]\n")
        self.check(["-c", "map((.kind == \"a\" or .kind == \"b\") and .a >= .b)"],
                   data, b"[true,false,true,false]\n")
        self.check(["-c", "[false and .x, true or .x, . and true]"], b"3",
                   b"[false,true,true]\n")
        self.check(["-c", "[.x // .y // 1, .z // 2, .k // 3]"],
                   b'{"x":false,"y":null,"z":0,"k":""}', b'[1,0,""]\n')

    def test_json_file_and_positional_bindings_are_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = Path(tmp, "rows with spaces.json")
            rows.write_bytes(b'{"a": 1}\n[4,5]\nfalse  "abc"\n')
            message = Path(tmp, "text")
            message.write_bytes(b'line 1\n\x00$rows\n')
            self.check(["-nc", "--slurpfile", "rows", rows, "--rawfile", "message", message,
                        '{n:($rows|length),v:$rows[1][0],$message,tail:$rows[-2:]}'],
                       b"", b'{"n":4,"v":4,"message":"line 1\\n\\u0000$rows\\n","tail":[false,"abc"]}\n')
            rows.write_bytes(b"null\n[1,]")
            self.check(["-n", "--slurpfile", "rows", rows, "$rows"], b"", b"", 2)
        self.check(["-nc", "--arg", "key", "title", "--jsonargs",
                    '{$key: $ARGS.positional, $key}', "null", '{"a":"look | .x"}'],
                   b"", b'{"title":[null,{"a":"look | .x"}],"key":"title"}\n')
        self.check(["-nc", "--args", "$ARGS.positional", "1", '["x"]'],
                   b"", b'["1","[\\"x\\"]"]\n')
        for bad in ("", "null | .x", "true false", '{"n": 1,}', "NaN"):
            self.check(["-n", "--argjson", "binding", bad, "$binding"], b"", b"", 2)
        self.check(["-n", "--jsonargs", "$ARGS", "1", "false,"], b"", b"", 2)

    def test_pipeline_results_and_comma_branches(self):
        rows = b'[{"id":"d","n":4},{"id":"a","n":1},{"id":"b","n":2}]'
        query = ('map({key:.id,value:.n}) | sort_by(.value) | reverse'
                 ' | .[1:] | from_entries | {list:keys, item:.a}')
        self.check(["-c", query], rows, b'{"list":["a","b"],"item":1}\n')
        self.check(["-c", "map(.id,.n) | reverse"], rows, b'[2,"b",1,"a",4,"d"]\n')
        self.check(["-c", "[(.[-1], .[0]) | .id]"], rows, b'["b","d"]\n')
        self.check(["-c", "{first: .[0]} | .first.id"], rows, b'"d"\n')
        self.check(["-c", "[[],[],[1,2,3][1:]]"], rows, b"[[],[],[2,3]]\n")
        self.check(["-sc", ". // [42]"], b"1 false 2", b"[1,false,2]\n")

    def test_array_and_unicode_string_slices(self):
        self.check(["-c", "[.[:2], .[-3:-1], .[1:99], .[-9:1], .[4:2]]"], b"[0,1,2,3]",
                   b"[[0,1],[1,2],[1,2,3],[0],[]]\n")
        src = json.dumps("x🥝élan").encode()
        self.check(["-r", ".[1:-2]"], src, "🥝él\n".encode())
        self.check(["-c", "[.[2:2], .[3:1], .[-1:]]"], src, b'["","","n"]\n')
        self.check(["-c", ".[1:]?"], b'3 {} null "ab"', b'null\n"b"\n')

    def test_nested_interpolation_and_fallback(self):
        query = r'"[\($name)] \(.missing // "unknown \(.id)") -> \(.data)"'
        args = ["--arg", "name", "a\" | .bad"]
        data = b'{"id":6, "data":[2, {"a":3}]}'
        text = '[a" | .bad] unknown 6 -> [2,{"a":3}]'
        self.check(["-r", *args, query], data, text.encode() + b"\n")
        self.check(["-c", *args, query], data, json.dumps(text).encode() + b"\n")
        self.check(["-nr", *args, r'"$name \\($name) \($name)"'], b"",
                   b'$name \\($name) a" | .bad\n')
        self.check(["--raw-output0", r'"id=\(.id)"'], b'{"id":"a\\u0000b"}', b"", 5)

    def test_split_join_and_line_transforms(self):
        query = 'select(length > 1) | split("::") | {id:.[0], rest:(.[1:]|join("-"))}'
        self.check(["-Rc", query], b"a::b::c\n\nx\nz::::\n",
                   b'{"id":"a","rest":"b-c"}\n{"id":"z","rest":"-"}\n')
        self.check(["-c", 'split("")'], json.dumps("🙂ér").encode(),
                   '["🙂","é","r"]\n'.encode())
        self.check(["-c", 'split(",")'], b'"" ",," "a,"', b'[]\n["","",""]\n["a",""]\n')
        self.check(["-r", "--arg", "d", "+", "join($d)"],
                   b'[1,true,null,"x",false,-2]', b"1+true++x+false+-2\n")

    def test_csv_and_tsv_cells(self):
        row = [None, 23, True, 'a\t"b",\\', 'x\ny\r', ""]
        data = json.dumps(row).encode()
        self.check(["-r", "@csv"], data, b',23,true,"a\t""b"",\\","x\ny\r",""\n')
        self.check(["-r", "@tsv"], data, b'\t23\ttrue\ta\\t"b",\\\\\tx\\ny\\r\t\n')
        self.check(["-c", '[.user, (.roles | join(", ")), .active] | @csv'],
                   b'{"user":"Sam","roles":["ops","db"],"active":false}',
                   b'"\\"Sam\\",\\"ops, db\\",false"\n')
        self.check(["-r", "@csv, @tsv, map(@html)[0]"], br'["a\u0000b"]', b'"a\\0b"\na\\0b\na\\0b\n')

    def test_structural_comparison_and_order(self):
        data = b'[[2], [1,2], [1,1], [1,2], [], {"x":1,"y":2}, {"y":2,"x":1}]'
        self.check(["-c", "unique"], data, b'[[],[1,1],[1,2],[2],{"x":1,"y":2}]\n')
        self.check(["-c", "[.[0] == .[1], .[-1] == .[-2], .[2] < .[1]]"],
                   data, b"[false,true,true]\n")

    def test_reject_incomplete_filters_and_wrong_input_types(self):
        for query in (".[1:2:3]", ".[:]", ".[--1:]", ".$x", ".x.", "[.,]", "[, .]",
                      '.a and', ". == 1 == 2", "select(.x and )", "select(.x == )",
                      "split()", "join(,)", "reverse |", "$unknown", r'"\(.x"', r'"x\()"',
                      r'"x\(.x)\q"', r'"\uD800\(.x)"', "@other", '. //'):
            with self.subTest(query=query):
                self.check(["-c", query], b"null", b"", 3)
        for query, data in [('split(",")', b"{}"), ("join(2)", b"[1]"),
                            ('join("/")', b"[[]]"), ("@csv", b"[null,{}]"),
                            ("@tsv", b"null"), (".[2:]", b"3"), ("reverse", b'"hi"')]:
            self.check(["-c", query], data, b"", 5)

    def test_conditional_streams_and_lazy_branches(self):
        rows = b'[{"x":null}, {"x":"a"}, {"y":2}, {"x":"b"}]'
        query = ('map(if .x then .x elif has("y") then .y else null end)'
                 ' | map(if . then [., type] else empty end)')
        self.check(["-c", query], rows, b'[["a","string"],[2,"number"],["b","string"]]\n')
        self.check(["-c", "if . then 1,2 else .bad end | type"], b"true",
                   b'"number"\n"number"\n')
        self.check(["-c", "if false then .bad end"], b"42", b"42\n")
        for query in ("if . then .", "if true else false end", "if then else end",
                      "if true then . elif end", "if . then . else end"):
            self.check(["-c", query], b"null", b"", 3)

    def test_isempty_checks_presence_not_truthiness(self):
        self.check(["-c", "map([isempty(.),isempty(empty)])"],
                   b'[null,false,0,"",[],{}]', b"[" + b",".join([b"[false,true]"] * 6) + b"]\n")
        self.check(["-c", "map(isempty(.[]?))"], b'[[],{},[null],{"x":false},42]',
                   b"[true,true,false,false,true]\n")
        self.check(["-c", "map(isempty(.field?))"], b'[1,{},null,{"field":false}]',
                   b"[true,false,false,false]\n")
        self.check(["-ce", "isempty(.[])"], b"[] [false]", b"true\nfalse\n", 1)
        self.check(["-ce", "isempty(.[])"], b"[0] {}", b"false\ntrue\n")
        self.check(["-c", "isempty(isempty(empty))"], b"null", b"false\n")
        for query in ("isempty", "isempty()", "isempty(.;.)", "isempty(.[] |)", "isempty(unknown)"):
            with self.subTest(query=query):
                self.check([query], b"null", b"", 3)

    def test_isempty_stops_at_the_first_output_after_the_pipe(self):
        self.check(["-c", "isempty(.[] | .x)"], b'[{},0]', b"false\n")
        self.check(["-c", "isempty(.[] | .x)"], b'[0,{}]', b"", 5)
        self.check(["-c", "isempty(.[] | .x)"], b'{"a":{"x":false},"b":0}', b"false\n")
        self.check(["-c", "isempty(null, 1/0)"], b"0", b"false\n")
        self.check(["-c", "isempty((1,2,1/0) | select(. > 1))"], b"0", b"false\n")
        self.check(["-c", "isempty((1,2,1/0) | select(. > 2))"], b"0", b"", 5)
        self.check(["-c", "isempty((if . then 1,1/0 else empty end) | select(. == 1))"],
                   b"true false", b"false\ntrue\n")
        self.check(["-c", "isempty((.[] | .x) as $v | select($v))"],
                   b'[{"x":true},0] [{"x":false},0]', b"false\n", 5)
        self.check(["-c", "isempty([.[] | .x])"], b'[{},0]', b"", 5)
        self.check(["-c", "isempty(.[] + 1)"], b'[1,{}] [{},1]', b"false\n", 5)
        self.check(["-c", "isempty((.a, .b)[.k] | select(. > 2))"],
                   b'{"k":"x","a":{"x":2},"b":{"x":3}} {"k":"x","a":{"x":2}}', b"false\ntrue\n")
        self.check(["-c", "isempty(.[])"], b"[] [null] false", b"true\nfalse\n", 5)
        # A conditional or a binding before the pipe does not copy the input.
        rows = json.dumps(list(range(1000000))).encode()
        for start in ('if type=="array" then . else empty end', "(. as $x | $x)"):
            with self.subTest(start=start):
                self.check(["-c", f"isempty({start} | .[] | select(. > 9))"], rows, b"false\n", memory=112)

    def test_isempty_with_nested_collections_and_short_circuiting(self):
        schedule = (b'[{"day":"Thu","rooms":[{"times":[10,14]},{"times":[]}]},'
                    b'{"day":"Fri","rooms":[{"times":[9]}]},'
                    b'{"day":"Sat","closed":true}]')
        query = ('.[] | select(.closed or (isempty(.rooms[].times[] | select(. >= $hour)) | not))'
                 ' | {day, closed: (.closed // false)}')
        self.check(["-c", "--argjson", "hour", "12", query], schedule,
                   b'{"day":"Thu","closed":false}\n{"day":"Sat","closed":true}\n')
        self.check(["-c", "def none(f): isempty(.[] | select(f)); map(none(. > 7))"],
                   b"[[1,4],[],[8,9]]", b"[true,true,false]\n")

    def test_conversions_and_text_predicates(self):
        src = json.dumps({"b": ["A", None], "a": {"x": 2}}).encode()
        self.check(["-c", "to_entries | from_entries | tojson | fromjson"], src,
                   b'{"b":["A",null],"a":{"x":2}}\n')
        self.check(["-c", "to_entries"], b"[false]", b'[{"key":0,"value":false}]\n')
        self.check(["-r", "tostring"], b'"already text" [true, null]', b"already text\n[true,null]\n")
        self.check(["-r", "@uri"], '"café?&"'.encode(), b"caf%C3%A9%3F%26\n")
        self.check(["-r", "@html"], b'"<&\\">"', b"&lt;&amp;&quot;&gt;\n")
        msg = json.dumps(["AbÉc", "abéC", "other"]).encode()
        query = ('map(ascii_downcase | select(startswith("ab") and endswith("c")'
                 ' and contains("É")) | ascii_upcase)')
        self.check(["-c", query], msg, '["ABÉC"]\n'.encode())
        self.check(["-c", "fromjson"], b'"1 2"', b"", 5)
        self.check(["-c", "contains(1)"], b"{}", b"", 5)
        self.check(["-c", "[has(0), has(1), has(-1), contains([null])]"],
                   b"[null]", b"[true,false,false,true]\n")
        self.check(["-c", 'contains({"labels":["ou"]})'], b'{"labels":["south","west"]}', b"true\n")

    def test_computed_ordering_and_extrema(self):
        data = b'[{"v":1,"n":"ff"},{"v":0,"n":"q"},{"v":1,"n":"a"}]'
        self.check(["-c", "sort_by(.v,.n) | map(.n)"], data, b'["q","a","ff"]\n')
        self.check(["-c", "group_by(.n | length) | map(length)"], data, b"[2,1]\n")
        self.check(["-c", "[min_by(.v).n,max_by(.v).n,first.n,last.n]"], data,
                   b'["q","a","ff","a"]\n')
        self.check(["-c", "map(.v) | [min,max]"], data, b"[0,1]\n")
        self.check(["-c", "[min,max,first,last]"], b"[]", b"[null,null,null,null]\n")

    def test_bound_fields_and_slice_indices(self):
        data = b'{"not.a.path":[4,5,6,7]}'
        args = ["-c", "--arg", "key", "not.a.path",
                "--argjson", "lo", "1", "--argjson", "hi", "-1"]
        self.check([*args, ".[$key][$lo:$hi]"], data, b"[5,6]\n")
        self.check([*args, ".[$key][$hi]"], data, b"7\n")
        self.check([*args, ".[$key][:$lo]"], data, b"[4]\n")
        self.check([*args, ".[$missing]"], data, b"", 3)
        self.check([*args, ".[$key][$key:]"], data, b"", 3)

    def test_arithmetic_precedence_rounding_and_zero_divisor(self):
        self.check(["-c", "[2+3*4, (2+3)*4, -(.n + 1), .n % 4, -3.8 % 2]"],
                   b'{"n":15}', b"[14,20,-16,3,-1]\n")
        self.check(["-nc", "[0.1+0.2, 1/7, 1e-6+0, 1e3+0, 1e100+0, .5*2]"],
                   b"", b"[0.30000000000000004,0.14285714285714285,1e-06,1000,1e+100,1]\n")
        self.check(["-c", "-.value"], b'{"value":8}', b"-8\n")
        self.check(["-c", "12 / ."], b"2 0 3", b"6\n", 5)
        self.check(["-c", "1 % 0.5"], b"0", b"", 5)
        self.check(["-c", '"ab" * 1000000000'], b"0", b"", 5)

    def test_add_values_and_merge_objects(self):
        self.check(["-c", "add"], b'[] [null] [false] [null,4,2] {"x":3,"y":1}',
                   b"null\nnull\nfalse\n6\n4\n")
        self.check(["-c", "add"], b'["a","b",null,"\\n"] [[1],[ ],[3,4]]',
                   b'"ab\\n"\n[1,3,4]\n')
        self.check(["-c", "add"], b'[{"k":1,"x":1},{"y":2,"k":4}]',
                   b'{"k":4,"x":1,"y":2}\n')
        self.check(["-c", '. + {name:"changed", total:(.n*2)}'],
                   b'{"name":"first","n":7}', b'{"name":"changed","n":7,"total":14}\n')
        self.check(["-c", "[. + [5], . - [2,4]]"], b"[2,1,2,3,4]",
                   b"[[2,1,2,3,4,5],[1,3]]\n")
        self.check(["-c", '["a" + "b", "x"*3, 2*"y", "z" * -1]'],
                   b"0", b'["ab","xxx","yy",null]\n')
        self.check(["-c", "add"], b'[1,"x"]', b"", 5)

    def test_lexical_bindings_and_shadowing(self):
        rows = b'{"price":3,"units":[2,5]}'
        self.check(["-c", ".price as $base | .units[] as $k | {$k,cost:($base*$k),price}"],
                   rows, b'{"k":2,"cost":6,"price":3}\n{"k":5,"cost":15,"price":3}\n')
        self.check(["-c", "--arg", "x", "cli", "[(.price as $x | .units as $x | $x),$x]"],
                   rows, b'[[2,5],"cli"]\n')
        self.check(["-c", ".units as $v | [$v[0],$v[-1],($v|length)]"], rows, b"[2,5,2]\n")
        for query in (". as $", ". as v | .", ". as $v |", "(. as $v | .), $v"):
            self.check(["-c", query], rows, b"", 3)

    def test_reduce_uses_a_distinct_accumulator_and_element(self):
        rows = b'{"initial":11,"parts":[{"n":3},{"n":2}]}'
        self.check(["-c", "reduce .parts[] as $p (.initial; . + $p.n * 2)"], rows, b"21\n")
        self.check(["-c", ".initial as $i | reduce .parts[] as $p ([]; . + [$i + $p.n])"],
                   rows, b"[14,13]\n")
        self.check(["-c", "reduce .[] as $v (5; . - $v)"], b"[] [1,2]", b"5\n2\n")
        self.check(["-c", "reduce .[] as $v (0; . + $v)"], b'[1,"bad"]', b"", 5)
        for query in ("reduce .[] as $i (0)", "reduce .[] as i (0; .)", "reduce .[] as $i (0; )"):
            self.check(["-c", query], rows, b"", 3)

    def test_string_search_and_conversion(self):
        self.check(["-c", 'map(ltrimstr("id-") | rtrimstr("!") | tonumber)'],
                   b'["id-0007!","id-+4!", "id-.3!", " 2.00 "]', b"[7,4,0.3,2.00]\n")
        self.check(["-c", 'map(select(test("^x[0-9]+$";"i")))'],
                   b'["x12","x","X1","other"]', b'["x12","X1"]\n')
        self.check(["-c", "--arg", "pattern", "^[abc]+$", "map(test($pattern))"],
                   b'["abc","abc3"]', b"[true,false]\n")
        self.check(["-c", "explode"], json.dumps("¼🏡").encode(), b"[188,127969]\n")
        self.check(["-c", '[index("z"),index("a")]'], '"É🐉a"'.encode(), b"[null,2]\n")
        self.check(["-c", "[index(3),index([2,3]),index([])]"], b"[1,2,3]", b"[2,1,null]\n")
        self.check(["-c", '[.name, (.name | index(",")), (.name | index(1))]'], b"{}", b"[null,null,null]\n")
        for query, src in (("tonumber", b'"3x"'), ("tonumber", b'""'), ('test("x")', b"3"),
                           ("index([1])", b"null"), ("index(null)", b"null"), ('index(",")', b"1"),
                           ('test("abc";"z")', b'"abc"'), ("explode", b"{}")):
            self.check(["-c", query], src, b"", 5)

    def test_del_paths_preserve_array_indices_and_original_input(self):
        src = b'{"items":[{"secret":1,"v":7},{"v":2}],"labels":["a","b","c"],"id":1}'
        self.check(["-c", "[del(.items[].secret,.id,.labels[0],.labels[-1]),.id,.items[0].secret]"],
                   src, b'[{"items":[{"v":7},{"v":2}],"labels":["b"]},1,1]\n')
        self.check(["-c", "del(.missing)"], b'{"x":1}', b'{"x":1}\n')
        self.check(["-c", "del(.x)"], b'{"x":1} {"x":2}', b"{}\n{}\n")
        self.check(["-c", "del(.x,.y.foo)"], b'{"x":1,"y":3}', b"", 5)
        for missing in (b'{"a":1}', b'{"a":1,"items":null}'):
            self.check(["-c", "del(.items[])"], missing, b"", 5)
            self.check(["-c", "del(.items.x[])"], missing, b"", 5)
            self.check(["-c", "del(.items[]?,.items.x,.items[0].y)"], missing, missing + b"\n")

    def test_reductions_preserve_missing_keys_and_duplicates(self):
        data = b'{"v":7,"ok":true}\n{"v":3,"v":2,"ok":true}\n{"\\u0076":-1}\n{}'
        query = ('{n:length, active:(map(select(.ok and .v > 3))|length),'
                 ' stats:(map(.v)|[min,max,add]), mean:(map(.v)|add/length)}')
        self.check(["-sc", query], data, b'{"n":4,"active":1,"stats":[null,7,8],"mean":2}\n')
        self.check(["-sc", "map(.v) | [min,max,add,length]"], b"", b"[null,null,null,0]\n")
        self.check(["-c", "map(.v) | [min,max,add,length]"], b'[{"v":4}] [] [{"v":2}]',
                   b"[4,4,4,1]\n[null,null,null,0]\n[2,2,2,1]\n")
        self.check(["-sc", "map(.v) | add"], b'{"v":"a"}\n{"v":"b"}', b'"ab"\n')
        self.check(["-sc", "map(.v) | add"], b'{"v":2}\n{"v":4,"ignored":[1,]}', b"", 5)

    def test_failed_reduction_keeps_results_of_earlier_branches(self):
        rows = Path(self.enterContext(tempfile.TemporaryDirectory()), "rows")
        rows.write_bytes(b'{"v":1}\n2\n')
        for query in ("length, (map(.v)|add)", "length, (map(.v)|length)",
                      "length, (map(select(.v > 0))|length)"):
            with self.subTest(query=query):
                self.check(["-sc", query], b'{"v":1}\n2\n', b"2\n", 5)
                self.check(["-sc", query, rows], b"", b"2\n", 5)
                self.check(["-c", query], b'[{"v":1},2]', b"2\n", 5)
        self.check(["-sc", "(map(.v)|length), length"], b'{"v":1}\n2\n', b"", 5)
        self.check(["-sc", "[length, (map(.v)|length)]"], b'{"v":1}\n2\n', b"", 5)

    def test_count_stream_handles_partial_tokens_and_invalid_tails(self):
        prefix = b" " * 65534
        for source, expected in ((b"12345 true", 2), (b"1e+4 null", 2), (b'{"n":1}[]', 2),
                                 ('"🐉" false'.encode(), 2), (b'"' + b"x" * 180000 + b'"', 1)):
            self.check(["-s", "length"], prefix + source, f"{expected}\n".encode())
        for tail in (b"123x", b"1e+", b'"\xf0\xa0"', b'{"x":[1,]}', b"truefalse"):
            self.check(["-s", "length"], prefix + tail, b"", 5)
        self.check(["-s", "map(select(.ok and .v > 1)) | length"],
                   b'{"ok":true,"v":2}\n{"ok":true}\n' * 5000, b"5000\n")
        self.check(["-sc", "{rows:length,count:(map(select(.ok))|length)}"],
                   b'{"ok":true}\n{}\n' * 6500, b'{"rows":13000,"count":6500}\n')

    def test_stream_split_json_and_adjacent_documents(self):
        # Place each possible split exactly at the 64 KiB read boundary.
        row = '{"a": [\n"🐉\\"[]}", "\\u0042" ]}1e+3[2]"s"false'.encode()
        expected = '{"a":["🐉\\"[]}","B"]}\n1E+3\n[2]\n"s"\nfalse\n'.encode()
        with tempfile.TemporaryFile() as stdin:
            for split in range(1, len(row)):
                with self.subTest(split=split):
                    stdin.seek(0)
                    stdin.write(b" " * (65536 - split) + row)
                    stdin.truncate()
                    stdin.seek(0)
                    result = subprocess.run([self.exe, "-ce", "."], stdin=stdin,
                                            capture_output=True, timeout=10)
                    self.assertEqual((result.returncode, result.stdout, result.stderr),
                                     (1, expected, b""))
        self.check(["-r", ".v"], b'{"v":"' + b"x" * 250000 + b'"}{}',
                   b"x" * 250000 + b"\nnull\n")
        for tail in (b"1e+", b"12x", b"truefalse", b'"\xf0\x9f"', b'["unfinished', b'{"a":[1,]}'):
            with self.subTest(tail=tail):
                self.check(["-c", "."], b"1\n" + b" " * 65532 + tail, b"1\n", 5)

    def test_stream_raw_lines_and_mixed_inputs(self):
        src = b"\xef\xbb\xbf\n \t\r\n" + b"x" * 190000 + "🥝\nlast\0".encode()
        self.check(["-Rr", "."], src, src[3:] + b"\n")
        self.check(["-Rr", "."], b"valid\nbad\xff", b"valid\n", 5)
        self.check(["-Rj", "."], b"a\n\nb\r\nlast", b"ab\rlast")
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp, "a"), Path(tmp, "b")
            a.write_bytes(b"true")
            b.write_bytes(b"null")
            self.check(["-ce", ".", a, "-", b, "-"], b"\xef\xbb\xbf42", b"true\n42\nnull\n", 1)
            self.check(["-Rr", ".", "-", a, "-", b], b"one\ntwo", b"one\ntwo\ntrue\nnull\n")
        self.check(["-ce", "select(.keep) | .v"], b'{"keep":true,"v":false}\n' + b"{}\n" * 30000,
                   b"false\n", 1)

    def test_stream_stdin_read_failure_is_not_eof(self):
        with tempfile.TemporaryDirectory() as tmp, Path(tmp, "write-only").open("wb") as stdin:
            for args in (["."], ["-s", "length"]):
                result = subprocess.run([self.exe, *args], stdin=stdin, capture_output=True, timeout=5)
                self.assertEqual((result.returncode, result.stdout), (2, b""))
                self.assertIn(b"sjq: -:", result.stderr)

    def test_unbuffered_pipe_delivers_before_eof(self):
        cases = [
            (["-c", "."], [(b"\xef", b""), (b"\xbb", b""), (b"\xbf", b""),
                           (b'{"x":1}["a\\', b'{"x":1}\n'),
                           (b'"b",2]1e', b'["a\\"b",2]\n'), (b"+3 ", b"1E+3\n")]),
            (["-r", ".x"], [(b'{"x":"first"}{"x":"\xf0', b"first\n"),
                            (b'\x9f\x90\x89"}', "🐉\n".encode())]),
            (["-Rr", "."], [(b"first\npart", b"first\n"), (b"ial\r\n", b"partial\r\n")]),
            (["-c", ".[] | . + 1"], [(b"[2,4]", b"3\n5\n"), (b" [6]", b"7\n")]),
            (["-j", ".[]"], [(b'["a","b"]', b"ab"), (b'["c"]', b"c")]),
        ]
        for args, exchanges in cases:
            with self.subTest(args=args), subprocess.Popen(
                    [self.exe, "--unbuffered", *args], stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0) as child:
                try:
                    for block, expected in exchanges:
                        child.stdin.write(block)
                        received = bytearray()
                        while len(received) < len(expected):
                            self.assertTrue(select.select([child.stdout], [], [], 5)[0])
                            part = os.read(child.stdout.fileno(), len(expected) - len(received))
                            self.assertTrue(part)
                            received.extend(part)
                        self.assertEqual(received, expected)
                    self.assertEqual(child.communicate(timeout=5), (b"", b""))
                    self.assertEqual(child.returncode, 0)
                finally:
                    if child.poll() is None:
                        child.kill()

    @unittest.skipUnless(sys.platform.startswith("linux"), "requires Linux address-space limits")
    def test_stream_memory_does_not_grow_with_total_input(self):
        import resource

        def limit_memory():
            resource.setrlimit(resource.RLIMIT_AS, (48 << 20, 48 << 20))

        line = b'{"v":3,"text":"' + b"x" * 32768 + b'"}'
        with tempfile.TemporaryFile() as stdin:
            for _ in range(2048):
                stdin.write(line + b"\n")
            for args, expected in ((["-r", ".v"], b"3\n" * 2048),
                                   (["-R", "length"], f"{len(line)}\n".encode() * 2048),
                                   (["-s", "length, length"], b"2048\n2048\n")):
                with self.subTest(args=args):
                    stdin.seek(0)
                    result = subprocess.run([self.exe, *args], stdin=stdin, capture_output=True,
                                            timeout=20, preexec_fn=limit_memory)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout, expected)
                    self.assertEqual(result.stderr, b"")

    def test_compound_selector_respects_short_circuit_and_types(self):
        data = b'{"a":false,"x":1}\n{"a":true,"x":{"v":9}}\n{"a":true,"x":{"v":4}}'
        self.check(["-c", "--argjson", "limit", "7",
                    "select(.a and (.x.v > $limit or .x.v == 0)) | {a, big:.x.v}"],
                   data, b'{"a":true,"big":9}\n')
        self.check(["-c", "select(.a and .x.v > 2) | .a"], b'{"a":true,"x":1}', b"", 5)
        self.check(["-c", "select(.a and .b) | .a"], b'{"a":false,"other":[2,]}', b"", 5)

    def test_failed_file_inputs_have_a_distinct_exit_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            absent = Path(tmp, "missing")
            self.check(["-e", ".", absent], b"", b"", 2)
            self.check(["-s", "length", absent], b"", b"", 2)
            self.check(["-sc", "map(.x) | add", absent], b"", b"", 2)

    def test_static_projections_can_sort_once_in_either_layout(self):
        data = b'{"z":1,"a":2,"user":{"age":3},"yes":true}\n{"yes":false}'
        query = 'select(.yes and .user.age >= $cutoff) | {z,user_age:.user.age,a}'
        args = ["-S", "--argjson", "cutoff", "2"]
        self.check([*args, query], data, b'{\n  "a": 2,\n  "user_age": 3,\n  "z": 1\n}\n')
        self.check(["-c", *args, query], data, b'{"a":2,"user_age":3,"z":1}\n')
        self.check(["-cS", "{z, a}"], b'{"z":3,"a":{"z":1,"b":2}}',
                   b'{"a":{"b":2,"z":1},"z":3}\n')

    def test_bound_subscripts_and_repeated_reduction(self):
        data = b'{"field":"name","i":-1,"obj":{"name":"A"},"a":[2,4,6]}'
        self.check(["-c", ".field as $k | .i as $i | [.obj[$k],.a[$i]]"], data, b'["A",6]\n')
        self.check(["-c", "reduce .[] as $n (0; . + $n)"], json.dumps(list(range(1200))).encode(),
                   b"719400\n")
        self.check(["-c", "add"], b'{"single":1e3}', b"1E+3\n")
        self.check(["-c", '. / "--"'], b'"A--B----C"', b'["A","B","","C"]\n')

    def test_invalid_regex_and_escaped_delimiters(self):
        for query in ('test("[")', 'test("(")', 'test(")")', 'test("[z-a]")', 'test("a{4,2}")',
                      'test("(?i:[)")'):
            self.check(["-c", query], b'"x"', b"", 5)
        self.check(["-c", r'test("\\(")'], b'"abc(" "abc"', b"true\nfalse\n")
        for expr in (r'test("\\)")', 'test("[)]")', 'test("[[:alpha:])]")'):
            self.check(["-c", expr], b'")" "!"', b"true\nfalse\n")
        self.check(["-c", 'test("[^^]")'], b'"x"', b"true\n")

    def test_regex_nonempty_dotall_and_longest_flags(self):
        query = '[test("B";"in"),test("a.b";"p"),test("a.b";"m"),test("B";"l"),test("z*";"n")]'
        self.check(["-c", query], b'"a\\nb"', b"[true,true,true,false,false]\n")
        self.check(["-c", 'test("a*";"nl")'], b'"xxa" "xx" ""', b"true\nfalse\nfalse\n")
        self.check(["-c", '[test("^b"),test("a$";"p")]'], b'"a\\nb"', b"[false,false]\n")

    def test_spellings_that_pcre_reads_differently(self):
        probe = subprocess.run([self.exe, r'test("\\p{L}")'], input=b'"a"', capture_output=True, timeout=10)
        if b"needs PCRE2" in probe.stderr:
            self.skipTest("PCRE2 unavailable")
        self.check_matches((
            ("h", r"^\h$", "", True), (" ", r"\h", "", False), ("v", r"^[\v]$", "", True), ("\n", r"\v", "", False),
            ("HV", r"^\H\V$", "", True), ("x", r"\H|[\V]", "", False), (r"\h", r"^\\h$", "", True),
            ("a{,2}", "^a{,2}$", "", True), ("aa", "^a{,2}$", "", False), ("a{ 1}", "^a{ 1}$", "", True),
            ("a{1, 2}", "^a{1, 2}$", "", True), ("aa", "^a{1, 2}$", "", False), ("aa", "^a{1,2}$", "", True),
            (r"\h{,2}", r"^\Q\h{,2}\E$", "", True), ("日h", r"^\p{Han}{1,}\h$", "", True), ("A", r"^\x{41}$", "", True),
            ("a", "^[[:upper:]]$", "i", True), ("É", "^[^a[:lower:]]$", "i", False), ("1A", "^[[:digit:][:lower:]]+$", "i", True),
            ("日", "[[:upper:]]", "i", False), ("a", "[[:upper:]]", "", False), ("A", "^[^[:lower:]]$", "", True),
            ("x", "[:upper:]", "i", None), ("x", "[[:upper", "i", None)))
        self.check_matches((
            ("a", "(?i)[[:upper:]]", "", True), ("A", "(?i:[[:lower:]])", "", True), ("a", "(?i)[^[:upper:]]", "", False),
            ("A", "(?i)[[:upper:]]", "", True), ("1", "(?i)[[:upper:]]", "", False), ("a", "(?i)x|(?-i:[[:upper:]])", "", False),
            ("a", "(?-i:[[:upper:]])", "i", False), ("a", "(?i:x)|[[:upper:]]", "", False),
            ("xA", "(?-i:x)[[:lower:]]", "i", True), ("a", "(?ix) # (?-i) [\n[[:upper:]]", "", True),
            ("a", "# (?i)\n[[:upper:]]", "x", False), ("a", "(?i)[][:upper:]]", "", True),
            ("a", "(?i:(?#[)[[:upper:]])", "", True), ("a", "[(?i)[:upper:]]", "", False)))
        # A standalone Unicode property tests the original letter, even
        # with i. The bracketed POSIX class next to it still ignores case.
        self.check_matches((
            ("a", r"\p{Lu}", "i", False), ("A", r"(?i)\p{Ll}", "", False), ("a", r"(?i:\P{Lu})", "", True),
            ("a", r"\p{Lt}", "i", False), ("ǅ", r"(?i)\p{Lt}", "", True), ("A", r"\p{^Lu}", "i", False),
            ("aA", r"(?i)^[[:upper:]]\p{Lu}$", "", True), ("aa", r"(?i)^[[:upper:]]\p{Lu}$", "", False),
            ("Ax", r"(?i)\p{Lu}+X", "", True), ("aX", r"(?i)\p{Lu}+X", "", False),
            ("a", r"(?i)[a\p{Lu}]", "", True), (r"\p{Lu}", r"(?i)\Q\p{Lu}\E", "", True)))
        self.check_matches((
            ("Ⅰ", "[[:alpha:]]", "", True), ("Ⅰ", "[[:upper:]]", "", True), ("ⅰ", "[[:upper:]]", "", False),
            ("ⅰ", "(?i)[[:upper:]]", "", True), ("Ⓐ", "[[:lower:]]", "i", True), ("ⓐ", "^[^[:upper:]]$", "i", False),
            ("ᵃ", "[[:lower:]]", "", True), ("ᵃ", "[[:upper:]]", "i", False), ("ǅ", "(?i)[[:lower:]]", "", True)))

    def test_unicode_classes_in_both_pcre_versions(self):
        probe = subprocess.run([self.exe, r'test("\\p{L}")'], input=b'"a"', capture_output=True, timeout=10)
        if b"needs PCRE2" in probe.stderr:
            self.skipTest("PCRE2 unavailable")
        # jq 1.8.2 with Oniguruma 6.9.10. These include characters added
        # after Unicode 14, changed in 17 and still unassigned in 16.
        self.check_matches((
            ("\u1c89", "[[:upper:]]", "", True), ("\u1c8a", "[[:upper:]]", "i", True),
            ("\U00010d50", r"\p{Uppercase_Letter}", "", True), ("\U00010d70", r"[\p{Lu}]", "i", True),
            ("\U00031350", "[[:alpha:]]", "", True), ("\U000323b0", "[[:alpha:]]", "", False),
            ("\ua7ce", "[[:upper:]]", "", False), ("\U00016ea0", "[[:alpha:]]", "i", False),
            ("\u0295", r"\p{Ll}", "", True), ("\U0001e030", "[[:lower:]]", "", True),
            ("\U00011f50", r"\d", "", True), ("\U00011de0", "[[:digit:]]", "", False),
            ("Ⅰ", r"\w", "", True), ("Ⓐ", "[[:alnum:]]", "", True), ("\u0301", r"[\w]", "", True),
            ("²", r"\w", "", True), ("²", r"[\w]", "", False), ("\u180e", "[[:blank:]]", "", False),
            ("♥", "[[:punct:]]", "", True), ("♥", r"\p{Punct}", "", False),
            ("ⅰ", r"\p{Uppercase}", "i", False), ("ⅰ", r"[\p{Uppercase}]", "i", True),
            ("A", r"[\P{Lu}]", "i", True), ("A", r"[^\p{Lu}]", "i", False),
            ("ᾈ", r"(?i)[\p{Lt}]", "", True), ("ᾈ", "(?i)[[:upper:]]", "", False),
            ("ı", "[[:upper:]]", "i", False), ("İ", "[[:lower:]]", "i", False),
            ("K", "[[:ascii:]]", "i", True), ("K", "[[:^ascii:]]", "i", True),
            ("ſ", "(?-i:[[:ascii:]])", "i", False), ("ﬃ", "[[:upper:]]", "i", False),
            ("ß", "^[[:upper:]]$", "i", True), ("sſ", "^(?i:[[:upper:]])$", "", True),
            ("I\u0307", "^[[:upper:]]$", "i", True), ("i\u0307", "^[[:lower:]]$", "i", False),
            ("FF", "^[[:upper:]]$", "i", False), ("FF", "^[[:lower:]]$", "i", True),
            ("ffi", "^[[:lower:][:digit:]]$", "i", True), ("ff", "^[^[:upper:]]$", "i", False),
            ("ff", r"^\p{Lowercase}$", "i", False), ("ff", r"^[\p{Lowercase}]$", "i", True),
            ("^", "[[:upper:]^]", "", True), ("-", "[[:lower:]-a]", "", True),
            ("-", "[a-[:upper:]]", "", None), ("-", r"[a\-[:upper:]]", "", True),
            ("a", "(?i)[^[:upper:]0-9]", "", False), ("xİ", "(?i)^x(?-i:[[:upper:]])$", "", True),
            ("aa", r"(?i)^([\p{Lu}])\1$", "", True), ("aa", r"(?i)^(\p{Lu})\1$", "", False)))
        self.check_matches((
            ("i\u0307i\u0307", "^[[:upper:]]+$", "i", True),
            ("ff", "^[[:lower:]]*$", "i", True), ("fff", "^[[:lower:]]{2}$", "i", True)))
        # Each s can already match by itself. Trying every alternative
        # grouping into ss would exhaust the regex engine on this near miss.
        self.check(['test("^[[:upper:]]+$";"i")'], json.dumps("s" * 4096 + "!").encode(), b"false\n")
        # A large counted repeat can exceed PCRE2's compiled size limit.
        self.check_matches((
            ("x" + "é" * 200 + "x", r"^(x)[[:alpha:]]{200}\1$", "i", True),
            ("x" + "é" * 200 + "z", r"^(x)[[:alpha:]]{200}\1$", "i", False),
            ("Å" * 1000, "(?i)^[[:lower:]]{1000}$ # end", "x", True),
            ("A" * 999, r"^\w{1000}$", "", False)))

    def test_reduce_preserves_source_and_computed_number_spellings(self):
        self.check(["-c", "reduce .[] as $x (0; $x)"], b"[1e3] [1e-8]", b"1E+3\n1E-8\n")
        self.check(["-c", "reduce .[] as $x (1e3; .)"], b"[] [1]", b"1E+3\n1E+3\n")
        self.check(["-c", "reduce .[] as $x (1e-8 + 0; .)"], b"[1,2]", b"1e-08\n")
        self.check(["-c", "reduce .[] as $x (0; . + $x)"], b"[1e-8]", b"1e-08\n")
        self.check(["-c", "reduce .[] as $x (.5e-9; .)"], b"[1]", b"5E-10\n")
        self.check(["-nc", "[1e-8 + 0 // 1, null // 1e-8, .5e-9]"],
                   b"", b"[1e-08,1E-8,5E-10]\n")

    def test_arithmetic_and_decimal_spellings_survive_composition(self):
        self.check(["-nc", "[1e-8 + 0, 1e-8] | map(tostring)"], b"", b'["1e-08","1E-8"]\n')
        self.check(["-nr", '[1e-8 + 0, 1e-8] | join(" ")'], b"", b"1e-08 1E-8\n")
        self.check(["-nc", "(1e-8 + 0) as $x | 1 as $y | [$x, $y]"], b"", b"[1e-08,1]\n")
        self.check(["-c", ".x += 0.00001 | .big[0] *= 10"], b'{"x":0,"big":[1e17]}',
                   b'{"x":1e-05,"big":[1e+18]}\n')
        self.check(["-c", "[.[0]/1e8] + [1], ([[.[0]/1e8],[2]] | add), ({a:(.[0]/1e8)} | .b=1 | tojson)"],
                   b"[1e3]", b'[1e-05,1]\n[1e-05,2]\n"{\\"a\\":1e-05,\\"b\\":1}"\n')
        # Numbers copied from the source keep their own spelling next to computed ones.
        data = b'{"a":1e3, "l":[0.00000001, 1e3, 2.50], "o":{"z":1E-9}}'
        self.check(["-c", ".n = .a/1e8 | .l[1] |= .+0"], data,
                   b'{"a":1E+3,"l":[1E-8,1000,2.50],"o":{"z":1E-9},"n":1e-05}\n')
        self.check(["-c", ".l[1:] = [.a/1e8], (.l[:1] |= map(.*1) | .l)"], data,
                   b'{"a":1E+3,"l":[1E-8,1e-05],"o":{"z":1E-9}}\n[1e-08,1E+3,2.50]\n')
        self.check(["-c", ".l + [.a/1e8], .o * {y:(.a/1e8)}, (.l // 0), (.l - [2.5])"], data,
                   b'[1E-8,1E+3,2.50,1e-05]\n{"z":1E-9,"y":1e-05}\n[1E-8,1E+3,2.50]\n[1E-8,1E+3]\n')
        self.check(["-c", "[null + (.a/1e8), ([.a/1e8][0] | length)], ([.a/1e8, .a] | map(tonumber))"],
                   data, b"[1e-05,1e-05]\n[1e-05,1E+3]\n")

    def test_rounding_on_both_sides_of_zero(self):
        data = b"-2.5 -1.2 -0.2 0.1 0.5 2.5 12"
        self.check(["-c", "floor"], data, b"-3\n-2\n-1\n0\n0\n2\n12\n")
        self.check(["-c", "ceil"], data, b"-2\n-1\n-0\n1\n1\n3\n12\n")
        self.check(["-c", "round"], data, b"-3\n-1\n-0\n0\n1\n3\n12\n")
        self.check(["-c", "abs"], data, b"2.5\n1.2\n0.2\n0.1\n0.5\n2.5\n12\n")
        self.check(["-sc", "[add / length | floor, ceil]"], b"4 6 7", b"[5,6]\n")
        for query in ("floor", "ceil", "round", "abs"):
            self.check(["-c", query], b'"6"', b"", 5)
        # A sign change must not round the digits through binary64.
        self.check(["-c", "[-., abs]"], b"9007199254740993 -1.10 1e1000 -0",
                   b"[-9007199254740993,9007199254740993]\n[1.10,1.10]\n[-1E+1000,1E+1000]\n[0,-0]\n")
        self.check(["-c", "-."], b'"6"', b"", 5)

    def test_computed_fields_and_indices_use_path_input(self):
        data = (b'{"field":"a","i":0,"xs":[5,7,9],"row":{"a":4},'
                b'"list":[{"field":"b","row":{"a":1,"b":2}}]}')
        self.check(["-c", "[.row[.field], .xs[.i+1], (.xs|.[length-1])]"], data,
                   b"[4,7,9]\n")
        self.check(["-c", ".list[].row[.field]"], data, b"1\n")
        self.check(["-c", ".list[] | .row[.field]"], data, b"2\n")
        self.check(["-c", ". as $doc | .row[$doc.field]"], data, b"4\n")
        self.check(["-c", '.row[.xs]?'], data, b"")

    def test_subscript_keys_read_the_input_of_the_whole_term(self):
        data = (b'{"k":"b","q":"k","i":1,"t":{"b":7,"k":"zz","n":{"b":5,"zz":1}},"x":[10,20,30],'
                b'"l":[{"b":1,"k":"z"},{"b":2}]}')
        self.check(["-c", ".t as $x | [$x[.k], $x.n[.k], (.t)[.k], (.t|.n)[.k]]"],
                   data, b"[7,5,7,5]\n")
        self.check(["-c", '{b:4}[.k], {b:[1,2]}[.k][.i], [[1,2],[3,4]][.i][.t.n.zz]'], data, b"4\n2\n4\n")
        self.check(["-c", "(.t|.n[.k])[.q]?, ((.t)[.q] | length)"], data, b"2\n")
        self.check(["-c", "(.t,.t.n)[.k], .l[][.k]"], data, b"7\n5\n1\n2\n")
        self.check(["-c", ".l as $l | [$l[][.k]], ($l[.i][.k] | . + 1)"], data, b"[1,2]\n3\n")
        self.check(["-c", "if (.t)[.k] == 7 then (.t)[.k] + 1 else 0 end"], data, b"8\n")
        self.check(["-c", "--argjson", "names", '{"b":"Bob"}', "map($names[.])"],
                   b'["b","c"]', b'["Bob",null]\n')
        self.check(["-c", "def at(t; k): t[k]; at(.t; .k)"], data, b"7\n")
        self.check(["-c", "{b:4}[.i]"], data, b"", 5)
        self.check(["-c", "{b:4}[.i]?"], data, b"")
        for key in (b"null", b"false", b"[1]"):
            for query in (".a[.k]", ".k as $k | .a[$k]", "[.r[] | .x[.k]]", "[.k as $k | .r[] | .x[$k]]"):
                with self.subTest(key=key, query=query):
                    wrong = b'{"k":' + key + b',"r":[{"x":null,"k":' + key + b"}]}"
                    self.check(["-c", query], wrong, b"", 5)
                    self.check(["-c", query.replace("k]", "k]?")], wrong, b"[]\n" if query[0] == "[" else b"")
        self.check(["-c", ".[] as $k | null | .[$k]"], b'["q",1,-1.5,{"a":1}]', b"null\n" * 4)
        self.check(["-c", ".t as $x | $x" + "[.k]?" * 60], data, b"")
        self.check(["-c", ".t as $x | $x" + "[.k]?" * 400], data, b"", 3)

    def test_assignment_keys_read_the_input_of_their_term(self):
        data = b'{"k":"b","q":"k","t":{"b":7,"k":"z","n":{"b":5,"z":{"b":1}}},"l":[{"b":1,"k":"b"}]}'
        for query, expected in (
                ("(.t)[.k] = 1 | .t.b", b"1\n"), ("(.t|.n)[.k] |= . + 1 | .t.n.b", b"6\n"),
                ("(.t|.[.k]) = 1 | .t.z", b"1\n"), ("(.t|.n[.k])[.k] = 3 | .t.n.z", b'{"b":3}\n'),
                ("(.t|.n[.k]).b += 1 | .t.n.z", b'{"b":2}\n'), ("(.l[])[.k] = 9 | .l", b'[{"b":9,"k":"b"}]\n'),
                ("(.l[]|.[.k]) = 8 | .l", b'[{"b":8,"k":"b"}]\n'), (".l[][.q] = 0 | .l", b'[{"b":1,"k":0}]\n'),
                ("(.t.b)[.k]? = 1 | .t.b", b"7\n"), (".new[.k][.q] = 1 | .new", b'{"b":{"k":1}}\n')):
            with self.subTest(query=query):
                self.check(["-c", query], data, expected)
        # A key without a value selects nothing, so the input stays as it was.
        self.check(["-c", ".[.k?] = 1, (.[.k?] |= 2), map(.[.k?] += 3)"], b'[[0],"x"]',
                   b'[[0],"x"]\n' * 3)
        self.check(["-c", "(.t.b)[.k] = 1"], data, b"", 5)
        self.check(["-c", ".t as $x | $x[.k] = 1"], data, b"", 5)

    def test_operators_accept_several_values_on_the_left(self):
        self.check(["-c", "[.[] * 10], [.[] == 2], [.[] > 1 or .[0] == 2]"], b"[1,2] [2] []",
                   b"[10,20]\n[false,true]\n[false,true]\n[20]\n[true]\n[true]\n[]\n[]\n[]\n")
        self.check(["-c", "[.[] / add], ((1,2)*10 - .[0]), (.[] + 1 | [.])"], b"[1,3]",
                   b"[0.25,0.75]\n9\n19\n[2]\n[4]\n")
        self.check(["-c", "[.[] and true], [(if .[0] then 1,2 else 3 end) + 1]"], b"[1,null]",
                   b"[true,false]\n[2,3]\n")
        self.check(["-c", ".[0] as $k | [(.[] as $v | $v + $k) * $k]"], b"[2,5]", b"[8,14]\n")
        self.check(["-c", ".[] + 1"], b'[1,"x",3]', b"2\n", 5)
        self.check(["-c", ".[] + (.[0] | tonumber)"], b'["x"] []', b"", 5)
        self.check(["-ce", ".[] < 2"], b"[1,3]", b"true\nfalse\n", 1)
        self.check(["-c", "def f: 1,2; def g(x): [x + 1]; g(f, 3)"], b"0", b"[2,3,4]\n")
        # The right side takes a single value, and so does the left side of //.
        for query in ("10 * .[]", ".[] + .[]", "10 * (1,2)"):
            self.check(["-c", query], b"[1,2]", b"", 3)
        self.check(["-c", ".[] // 5"], b"[1,2]", b"", 5)

    def test_long_operator_chains_and_pipes(self):
        data = b'{"id":299,"a":1,"s":"x"}'
        any_id = " or ".join(f".id=={i}" for i in range(300))
        self.check(["-c", f"select({any_id}) | .id"], data + b'{"id":300}', b"299\n")
        self.check(["-c", any_id], data + b'{"id":300}', b"true\nfalse\n")
        self.check(["-c", " and ".join([".a==1"] * 300)], data, b"true\n")
        self.check(["-c", "+".join([".a"] * 600)], data, b"600\n")
        self.check(["-c", '"-" + ' + '+","+'.join([".s"] * 300)], data,
                   b'"-' + b",".join([b"x"] * 300) + b'"\n')
        self.check(["-c", ".id" + "-1" * 500 + " | [.]"], data, b"[-201]\n")
        self.check(["-c", "(.x // .a) " + "* 2 " * 60 + "/ 2" * 60 + " == 1"], data, b"true\n")
        self.check(["-c", "[" + ",".join([".a", ".id"] * 300) + "] | [length, .[-1], add]"], data,
                   b"[600,299,90000]\n")
        self.check(["-c", "(" + ",".join([".a", ".id"] * 300) + ") | select(. > 298)"], data, b"299\n" * 300)
        self.check(["-c", ".a" + "|.+1" * 550], data, b"551\n")
        self.check(["-c", "[select((.a" + "|.+1" * 500 + ") == 501) | .a]"], data, b"[1]\n")
        self.check(["-c", "isempty(" + "empty," * 500 + ".a), isempty(" + "empty," * 100 + "empty)"], data,
                   b"false\ntrue\n")
        # The left side can also have several values.
        self.check(["-c", ".[]" + "+1" * 450], b"[1,2]", b"451\n452\n")
        self.check(["-c", "[(.[]" + " + 1" * 250 + ")" + " - 1" * 250 + " == 2]"], b"[1,2]", b"[false,true]\n")
        self.check(["-c", ".[] " + "and true " * 300], b"[1,null]", b"true\nfalse\n")
        self.check(["-c", ".[] + (.[3] / 0)" + "+ 1" * 300], b"[1]", b"", 5)
        self.check(["-c", ".[]" + "+1" * 300], b'[1,"x",3]', b"301\n", 5)
        self.check(["-c", "isempty(.a" + "|.+1" * 280 + "), isempty(.a" + "|.+1" * 280 + "|empty)"], data, b"false\ntrue\n")
        self.check(["-c", ".a" + "|if . then . else 0 end" * 200 + "|.+1"], data, b"2\n")
        self.check(["-c", "isempty(.a" + "|if . then . else 0 end" * 200 + "|select(. == 0))"], data, b"true\n")
        self.check(["-c", ".a" + "|(. as $x | $x+1)" * 250], data, b"251\n")
        self.check(["-c", ".a" + "|(.,empty)" * 100], data, b"1\n")
        self.check(["-c", "del(" + ".a" * 1200 + ")"], b"{} null", b"{}\nnull\n")
        # An error in a chain still comes after the results before it.
        self.check(["-c", ".a,.id.x," + ",".join([".s"] * 300)], data, b"1\n", 5)
        # A failed update on the right side has no result.
        for query in (".[] == {}", ".[] + 1 + {} | tojson", ".[] == {} or true", "(.[], .)[{}]"):
            with self.subTest(query=query):
                self.check(["-c", query.replace("{}", "(. |= (.[] |= 1/.))")], b"[1,0]", b"", 5)
        # A filter that is too long is refused before it reads any input.
        self.check(["-c", " or ".join([".id==1"] * 700)], data, b"", 3)

    def test_filters_that_need_too_many_calls_are_refused(self):
        # A filter that is accepted can handle a value at the parser's full depth.
        arrays, objects = b"[" * 255 + b"1" + b"]" * 255, b'{"a":' * 255 + b"1" + b"}" * 255
        for data, query, accepted, refused, expected in (
                (arrays, lambda n: ".[] | " * n + "tojson | length", 100, 120, b"311\n"),
                (arrays, lambda n: "(., empty) | " * n + "tojson | length", 100, 200, b"511\n"),
                (arrays, lambda n: "((., empty) == 0) | " * n + ".", 100, 200, b"false\n"),
                (arrays, lambda n: "map(" * n + ". == ." + ")" * n, 50, 60, b"[" * 50 + b"true" + b"]" * 50 + b"\n"),
                (arrays, lambda n: "if " * n + "[.] == [.]" + " then . == . else 0 end" * n, 40, 60, b"true\n"),
                (arrays, lambda n: "isempty(" * n + "[.]" + ")" * n, 50, 60, b"false\n"),
                (arrays, lambda n: "isempty(" + "(empty, .) | " * n + "[.])", 40, 200, b"false\n"),
                (arrays, lambda n: "isempty(" + "(. as $x | $x) | " * n + "[.])", 25, 60, b"false\n"),
                (arrays, lambda n: "reduce . as $x (0; " * n + "[$x] == [$x]" + ")" * n, 40, 60, b"true\n"),
                (objects, lambda n: ".a" * n + " |= [.] | tojson | length", 200, 300, b"1533\n"),
                (arrays, lambda n: "." + "[]" * n + " = 1 | tojson | length", 100, 200, b"201\n")):
            with self.subTest(query=query(1)):
                self.check(["-c", query(accepted)], data, expected)
                self.check(["-c", query(refused)], b"{", b"", 3)
        self.check(["-c", ".x // " * 60 + ".a | tojson | length"], objects, b"1525\n")

    def test_deeply_nested_values_can_be_compared(self):
        for opening, closing, levels in (("[", "]", 255), ('{"a":', "}", 255), ('[{"a":', "}]", 127)):
            x, y = ((opening * levels + leaf + closing * levels) for leaf in "12")
            data = f'{{"x":{x},"y":{y}}}'.encode()
            for query, expected in ((".x == .y", b"false\n"), (".x < .y", b"true\n"),
                                    ("[.y,.x] | sort | [length, .[0] == .[1]]", b"[2,false]\n"),
                                    ("[.x,.y,.x] | unique | length", b"2\n"),
                                    ('select(.x != .y) | "differs"', b'"differs"\n'),
                                    ("([.x,.y] - [.x]) == [.y]", b"true\n"),
                                    ("[.x,.y] | max == .[1]", b"true\n"),
                                    ("[.x,.y] | index([[0]])", b"null\n"),
                                    (".x as $x | .y | contains($x)", b"false\n"),
                                    (".x as $x | .x | contains($x)", b"true\n")):
                with self.subTest(opening=opening, query=query):
                    self.check(["-c", query], data, expected)

    def test_one_scientific_number_does_not_slow_down_every_row(self):
        # Each row must not scan the whole document again.
        rows = b"[" + b'{"n":1,"o":{"n":2}},' * 20000 + b'{"n":1e-9,"o":null}]'
        for query, expected in (("map(.n += 1) | length", b"20001\n"), ("map(.o.n = 3) | .[-1]", b'{"n":1E-9,"o":{"n":3}}\n'),
                                (". as $d | map(if $d // 0 then 1 else 0 end) | add", b"20001\n"),
                                (". as $d | map(select($d != null)) | length", b"20001\n")):
            with self.subTest(query=query):
                self.check(["-c", query], rows, expected)

    def test_set_update_and_arithmetic_reassignment(self):
        data = b'{"v":8,"other":3}'
        self.check(["-c", ".v += .other | .other = .v | .v *= 2 | .v -= 1"], data,
                   b'{"v":21,"other":11}\n')
        self.check(["-c", ".v |= . + 1 | .other /= 2 | .v %= 5"], data,
                   b'{"v":4,"other":1.5}\n')
        self.check(["-c", ".v = . | .other //= 100"], data,
                   b'{"v":{"v":8,"other":3},"other":3}\n')
        self.check(["-c", ".x //= 2"], b'{} {"x":false} {"x":0} {"x":null}',
                   b'{"x":2}\n{"x":2}\n{"x":0}\n{"x":2}\n')
        self.check(["-c", ". = 5"], data, b"5\n")
        self.check(["-c", "[.v, (.v = 0), .v]"], data, b'[8,{"v":0,"other":3},8]\n')

    def test_select_on_the_left_of_an_assignment(self):
        data = b'[{"name":"a","v":1},{"name":"b","v":2}]'
        for query, expected in (
                ('(.[] | select(.name=="a") | .v) = 5', b'[{"name":"a","v":5},{"name":"b","v":2}]\n'),
                ('(.[] | select(.name=="a") | .v) |= . + 1', b'[{"name":"a","v":2},{"name":"b","v":2}]\n'),
                ('(.[] | select(.name=="a")).v += 10', b'[{"name":"a","v":11},{"name":"b","v":2}]\n'),
                ('map(select(.name=="a").v = 5)', b'[{"name":"a","v":5},{"name":"b","v":2}]\n'),
                ('(.[] | select(.name | startswith("b")) | .v) *= 3', b'[{"name":"a","v":1},{"name":"b","v":6}]\n'),
                ('(.[] | select(.v > 0) | select(.name != "a") | .[.name]) = 7',
                 b'[{"name":"a","v":1},{"name":"b","v":2,"b":7}]\n'),
                ('(.[] | select(.name=="a" and .v > 5) | .v) = 0', b'[{"name":"a","v":1},{"name":"b","v":2}]\n'),
                (". as $d | (.[] | select(.v == $d[1].v) | .name) = $d[0].name", b'[{"name":"a","v":1},{"name":"a","v":2}]\n'),
                ('(.[] | select(.name=="a")) |= empty', b'[{"name":"b","v":2}]\n'),
                ('(.[] | select(.name=="a") | .v) |= empty', b'[{"name":"a"},{"name":"b","v":2}]\n')):
            with self.subTest(query=query):
                self.check(["-c", query], data, expected)
        self.check(["-c", '(.cells[] | select(.type=="code") | .outputs) = []'],
                   b'{"cells":[{"type":"code","outputs":[1,2]},{"type":"text"}]}',
                   b'{"cells":[{"type":"code","outputs":[]},{"type":"text"}]}\n')
        # A parent that is missing stays missing unless select() accepts null.
        self.check(["-c", "(.a.b | select(. == 1) | .c) = 2, ((.a.b | select(. == null) | .c) = 2)"], b"{}",
                   b'{}\n{"a":{"b":{"c":2}}}\n')
        self.check(["-c", "select(.v > 5).v = 1"], b'{"v":3} {"v":6}', b'{"v":3}\n{"v":1}\n')
        self.check(["-c", '(.[] | select(.name.x) | .v) = 5'], data, b"", 5)
        self.check(["-c", '(.[] | select(.name=="a") | .name.x) = 5'], data, b"", 5)

    def test_create_nested_containers_and_keep_escaped_keys(self):
        key = 'café"\\with.dots'
        base = {"k": key, "obj": {}, "existing": 5}
        expected = dict(base, obj={key: {"a": [None, None, {"n": 5}]}})
        self.check(["-c", ".obj[.k].a[2].n += .existing"], json.dumps(base).encode(),
                   json.dumps(expected, ensure_ascii=False, separators=(",", ":")).encode() + b"\n")
        self.check(["-nc", ".x.y[1].count += 3"], b"", b'{"x":{"y":[null,{"count":3}]}}\n')
        self.check(["-c", ".[-1] = 2"], b"[1,3]", b"[1,2]\n")
        self.check(["-c", ".a.x = 2"], b'{"a":null,"a":{"b":1}}', b'{"a":{"b":1,"x":2}}\n')

    def test_dynamic_grouped_update_reduction(self):
        data = (b'[{"meta":{"category":"p"},"n":7},{"meta":{"category":"s"},"n":4},'
                b'{"meta":{"category":"p"},"n":2}]')
        query = ('reduce .[] as $row ({}; .[$row.meta.category].sum += $row.n'
                 ' | .[$row.meta.category].seen += 1'
                 ' | .[$row.meta.category].peak = ([.[$row.meta.category].peak // 0, $row.n] | max))')
        self.check(["-cS", query], data,
                   b'{"p":{"peak":7,"seen":2,"sum":9},"s":{"peak":4,"seen":1,"sum":4}}\n')
        self.check(["-c", query], b"[]", b"{}\n")

    def test_wildcard_slice_and_empty_updates(self):
        self.check(["-c", ".[] |= . + 2"], b'{"a":1,"b":3}', b'{"a":3,"b":5}\n')
        self.check(["-c", ".[] |= select(. > 2)"], b"[1,2,3,4]", b"[3,4]\n")
        self.check(["-c", ".[] |= empty"], b'[1,2] {"a":1}', b"[]\n{}\n")
        self.check(["-c", ".missing.x |= empty"], b'{"a":2}', b'{"a":2}\n')
        self.check(["-c", ".[1:3] |= reverse"], b"[1,2,3,4]", b"[1,3,2,4]\n")
        self.check(["-c", ".[-2:] = [9]"], b"[1,2,3]", b"[1,9]\n")
        self.check(["-c", ".items[].checked = true"], b'{"items":[{},{"id":2}]}',
                   b'{"items":[{"checked":true},{"id":2,"checked":true}]}\n')

    def test_optional_updates_only_skip_invalid_path_steps(self):
        self.check(["-c", ".[]? |= ."], b'[1,"a"] 2 null', b'[1,"a"]\n2\nnull\n')
        self.check(["-c", ".a? = 1"], b"[1] {} null", b'[1]\n{"a":1}\n{"a":1}\n')
        self.check(["-c", ".a[]? |= 2"], b'{} {"a":3} {"a":[1]}', b'{}\n{"a":3}\n{"a":[2]}\n')
        self.check(["-c", ".[]?.x? += 1"], b'[4,{"x":3},{}]', b'[4,{"x":4},{"x":1}]\n')
        self.check(["-c", ".[.k]? = 2"], b'{"k":"a"} {"k":0}', b'{"k":"a","a":2}\n{"k":0}\n')
        self.check(["-c", ".[1:2]? = [5]"], b"42 null [1,2]", b"42\n[5]\n[1,5]\n")
        self.check(["-c", ".[-3]? |= empty"], b"[1] null", b"[1]\nnull\n")
        self.check(["-c", ".[-3]? = 1"], b"[1]", b"", 5)
        self.check(["-c", ".a? |= (1/0)"], b"[1]", b"[1]\n")
        self.check(["-c", ".a? = (1/0)"], b"[1]", b"", 5)
        self.check(["-c", ".a?.b = 1"], b'{"a":3}', b"", 5)

    def test_update_errors_are_atomic_and_bounded(self):
        for query in (".x +=", ".x = ", ".x //=", ".x |=", ".a[.x = ]"):
            self.check(["-c", query], b"{}", b"", 3)
        for query, src in ((".x /= 0", b'{"x":2}'), (".x //= (3/0)", b'{"x":1}'),
                           (".x.a = 3", b'{"x":6}'), (".x[1] = 2", b'{"x":{}}'),
                           (".[-3] = 1", b"[1]"), (".[999999999] = true", b"[]"),
                           (".obj[.k].a = 2", b'{"obj":{},"k":null}'),
                           (".[] |= . + 1", b'[1,2,"bad"]'), (".[:1] = 2", b"[1,2]")):
            self.check(["-c", query], src, b"", 5)
        self.check(["-c", ".a += 1"], b'{"a":1}\n{"a":"bad"}', b'{"a":2}\n', 5)
