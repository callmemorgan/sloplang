"""Regression cases for Slop grep's default, automatic and byte regex modes."""

import subprocess

from tools.app_test import AppTests


class DialectCase(AppTests):
    name = "grep"
    byte_flags = ("--no-unicode", "--no-pcre2-unicode")

    def invoke(self, *args, data, status=0):
        p = subprocess.run([self.exe, *args], capture_output=True, input=data, timeout=10)
        self.assertEqual(p.returncode, status, (args, p.stderr, p.stdout[:120]))
        if status == 2:
            self.assertEqual(p.stdout, b"")
            self.assertTrue(p.stderr.startswith(b"sgrep: "), p.stderr)
            self.assertNotIn(b"Slop runtime error", p.stderr)
        else:
            self.assertEqual(p.stderr, b"")
        return p.stdout

    def require_pcre(self):
        p = subprocess.run([self.exe, "-P", "ok"], capture_output=True, input=b"ok\n", timeout=10)
        if (p.returncode, p.stderr) == (2, b"sgrep: PCRE2 unavailable\n"):
            self.skipTest("PCRE2 unavailable")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, b"ok\n", b""))


class PortableGrepTests(DialectCase):
    cppflags = ("-DSLOP_NO_PCRE2",)

    def test_bracket_escapes_and_posix_classes(self):
        self.assertEqual(self.invoke(r'[\.]x', data=b'a\\x\nax\n.x\n'), b'.x\n')
        self.assertEqual(self.invoke(r'[^\"]+', data=b'\\\n"\nx\n'), b'\\\nx\n')
        self.assertEqual(self.invoke(r'[\]]', data=b']\n\\]\nx\n'), b']\n\\]\n')
        self.assertEqual(self.invoke("-o", r'[[:alpha:]\d]+', data=b'ab1!\n'), b'ab1\n')
        self.invoke(r'[a\-z]', data=b'b\n', status=2)
        self.invoke(r'[a\]]', data=b']\n', status=2)
        self.invoke(r'[[:alpha:]', data=b'x\n', status=2)

    def test_optional_literals_and_lazy_quantifiers(self):
        for c in "?*+}":
            with self.subTest(c=c):
                data = ("what\nwhat" + c + "\n").encode()
                self.assertEqual(self.invoke("-x", "what\\" + c + "?", data=data), data)
        for pat in (r"a*?", r"a{1,2}?", r"\\+?", r"\*??", "a++", r"\<a", r"a\b{end}"):
            self.invoke(pat, data=b'aa\n', status=2)
        self.assertEqual(self.invoke("-o", "a}+", data=b"a}}a\n"), b"a}}\n")

    def test_portable_word_match_keeps_separator_and_capture_numbers(self):
        data = b"12.x 39. 1c 2x 5\n"
        self.assertEqual(self.invoke("-wo", r"[0-9]+\.?", data=data), b"12\n39.\n5\n")
        self.assertEqual(self.invoke("-wr", "<$0:$1:$2>", r"([0-9]+)\.?", data=data),
                         b"<12:12:>.x <39.:39:> 1c 2x <5:5:>\n")
        self.assertEqual(self.invoke("-w", r"12\.$", data=b"12.x\n12.\n"), b"12.\n")
        self.assertEqual(self.invoke("-wxr", "$1", r"([0-9]+)\.?", data=b"12.\n12.x\n"), b"12\n")
        self.assertEqual(self.invoke("-wo", r"a.|a", data=b"a.b aa.b\n"), b"a\naa\n")

    def test_unfinished_classes_and_stray_parentheses_are_errors(self):
        # The guards around a word or a line must not complete them.
        for expr in ("[", "[a", "foo[", "[^", "[]", "[[:alpha:]", "a)", "a|b)", "(a)b)", "(a"):
            for flags in ((), ("-w",), ("-x",), ("-i",)):
                with self.subTest(expr=expr, flags=flags):
                    self.invoke(*flags, expr, data=b"a+b\n{x} y\nfoo b\n(a) y\n", status=2)
        self.assertEqual(self.invoke("-o", r"\)|[])]|\[", data=b"a) ]b [ c\n"), b")\n]\n[\n")

    def test_escaped_quotes_are_no_anchors(self):
        data = b"don't\nplain\n`x`\n"
        for expr, expected in ((r"don\'t", b"don't\n"), (r"\'", b"'\n"), (r"\`x", b"`x\n"), (r"[\'\`]", b"'\n`\n`\n")):
            with self.subTest(expr=expr):
                self.assertEqual(self.invoke("-o", expr, data=data), expected)

    def test_dot_matches_nul_but_no_newline(self):
        self.assertEqual(self.invoke("-ao", "a.b", data=b"a\0b\nab\n"), b"a\0b\n")
        self.invoke("--null-data", "a.b", data=b"a\nb\0", status=1)
        self.invoke("--null-data", "--multiline-dotall", "a.b", data=b"a\nb\0", status=1)
        self.assertEqual(self.invoke("--null-data", r"^.\..$", data=b"a.b\0axb\0"), b"a.b\0")

    def test_folded_ranges_keep_the_characters_between_the_cases(self):
        data = b"a[b\na_b\naZb\na~b\na7b\n"
        for expr, expected in (("a[0-z]b", b"a[b\na_b\naZb\na7b\n"), ("a[A-z]b", b"a[b\na_b\naZb\n"),
                               ("a[_-~]b", b"a_b\naZb\na~b\n"), ("a[^0-z]b", b"a~b\n"), ("[a-~][a-~]b", b"aZb\na~b\n"),
                               ("a[[:digit:]Z-a]b", b"a[b\na_b\naZb\na7b\n")):
            with self.subTest(expr=expr):
                self.assertEqual(self.invoke("-i", expr, data=data), expected)

    def test_many_literals_need_no_engine(self):
        words = "|".join(f"n{i}" for i in range(60)) + r"|n1\.5|x1|x"
        self.assertEqual(self.invoke("-o", words, data=b"n1.5 n12 X\nx10\n"), b"n1\nn1\nx1\n")
        self.assertEqual(self.invoke("-iwo", words, data=b"n1.5 N12 X\nx10\n"), b"n1\nN12\nX\n")
        self.invoke("-w", words, data="xé\n".encode(), status=2)


class GrepDialectTests(DialectCase):
    def test_the_end_of_a_null_record_is_not_before_its_last_newline(self):
        self.require_pcre()
        data = b"b\n\0b\0"
        for args, expected in (
            (("b$",), b"b\0"), (("-x", "b"), b"b\0"), (("-Fx", "b"), b"b\0"), (("-ix", "B"), b"b\0"),
            (("-xc", "b"), b"1\0"), (("-v", "b$"), b"b\n\0"), (("-w", "b$"), b"b\0"), (("--no-unicode", "b$"), b"b\0"),
            (("-o", "b$|x"), b"b\0"), (("-c", "[^\n]$"), b"1\0"), (("b$?",), data), (("[$]|b\n",), b"b\n\0"),
            # PCRE2's own syntax keeps its own rule.
            (("-P", "b$"), data), (("-Px", "b"), data),
            # With -U, ^ and $ also match at each line of a record.
            (("-U", "b$"), data), (("-Ux", "b"), data), (("-Uc", "^b"), b"2\0"),
        ):
            with self.subTest(args=args):
                self.assertEqual(self.invoke("--null-data", *args, data=data), expected)
        for args in (("^b",), ("a$",), ("-x", "b"), ("-Fx", "b")):
            with self.subTest(args=args):
                self.assertEqual(self.invoke("-U", "--null-data", *args, data=b"a\nb\n\0c\0"), b"a\nb\n\0")
                self.invoke("--null-data", *args, data=b"a\nb\n\0c\0", status=1)

    def test_byte_switches_keep_non_ascii_literals_exact(self):
        data = "naïve 東京 ٢ 3 kK Café CAFÉ\n".encode()
        for switch in self.byte_flags:
            with self.subTest(switch=switch):
                self.assertEqual(self.invoke(switch, "-io", "café", data=data), "Café\n".encode())
                self.assertEqual(self.invoke(switch, "-Fio", "CAFÉ", data=data), "CAFÉ\n".encode())
                self.assertEqual(self.invoke(switch, "-io", "K", data=data), b"k\n")
                self.assertEqual(self.invoke(switch, "-o", r"\w+", data=data), b"na\nve\n3\nk\nCaf\nCAF\n")
                self.assertEqual(self.invoke(switch, "-o", r"\d+", data=data), b"3\n")
                self.assertEqual(self.invoke(switch, "-wo", "dog", data="dogé dog_\n".encode()), b"dog\n")

    def test_byte_offsets_include_continuation_and_invalid_bytes(self):
        raw = b"\x80x\xff \xc3\xa9\n"
        expected = b"0:\x80\n1:x\n2:\xff\n3: \n4:\xc3\n5:\xa9\n"
        for switch in self.byte_flags:
            with self.subTest(switch=switch):
                self.assertEqual(self.invoke(switch, "-bo", ".", data=raw), expected)
                self.assertEqual(self.invoke(switch, "-bo", r"\xFF", data=raw), b"2:\xff\n")
                self.assertEqual(self.invoke(switch, "-o", r"\xC3\xA9", data=raw), b"\xc3\xa9\n")
                self.assertEqual(self.invoke(switch, "-o", r"[\xA9]", data=raw), b"\xa9\n")

    def test_unicode_classes_in_byte_mode_are_diagnosed(self):
        for expr in (r"\p{Letter}", r"\P{N}", r"[\pL]", "[é]", r"[\u00E9]"):
            with self.subTest(expr=expr):
                self.invoke("--no-unicode", expr, data="éx\n".encode(), status=2)
        self.assertEqual(self.invoke("--no-unicode", "-F", r"\p{L}", data=b"\\p{L}\n"), b"\\p{L}\n")

    def test_syntax_that_pcre_reads_differently_is_rejected(self):
        self.require_pcre()
        data = b"aaa\na-1\nb\nz]\n&]\n"
        for expr in ("[a-z&&[^aeiou]]", "[a-c--b]+", "[a~~b]", "[a[bc]]", "[[ab]c]", "[&&a]", "[--c]",
                     "a++a", "a?+a", "a*+a", "a{2}+a", "a+?+", "(?x)a+ +a", "(?x)a+ ?a", "(?x)a+ # b\n +a",
                     "(?x:a)#[a[b]]"):
            for flags in ((), ("-U",), ("--engine=auto",), ("--no-unicode",)):
                with self.subTest(expr=expr, flags=flags):
                    self.invoke(*flags, expr, data=data, status=2)
        # These classes have no end, so the automatic engine reads them as PCRE2 does.
        for expr, expected in (("[^[]", data), ("(?x)a[ ]?a[a]", b"aaa\n")):
            with self.subTest(expr=expr):
                self.assertEqual(self.invoke("--engine=auto", expr, data=data), expected)
                for flags in ((), ("-U",), ("--no-unicode",), ("-e", "]")):
                    self.invoke(*flags, "-e", expr, data=data, status=2)
        # A single operator byte, an escape and a literal brace stay valid.
        for expr, expected in (("[&-]", b"a-1\n&]\n"), (r"[\[&\&]", b"&]\n"), (r"[a\-\-]1", b"a-1\n"),
                               ("[[:digit:]&]", b"a-1\n&]\n"), ("(?:a+)+a", b"aaa\n"), ("a+?a", b"aaa\n")):
            with self.subTest(expr=expr):
                self.assertEqual(self.invoke(expr, data=data), expected)
        self.assertEqual(self.invoke("-o", "a}+", data=b"a}} a}\n"), b"a}}\na}\n")
        self.assertEqual(self.invoke("-o", r"\{a}+", data=b"{a}} a}\n"), b"{a}}\n")
        self.assertEqual(self.invoke("-Uo", "(?x)a # C++ [[x]] \\q\n -", data=data), b"a-\n")
        # A comment needs (?x) in its own group and may hold anything.
        self.assertEqual(self.invoke("-ow", "-e", "(?x)a # \\q\n -1 # (b", "-e", "z", data=data), b"a-1\nz\n")
        for expr, expected in ((r"(?x:a )#\<b", b"a#b\n"), (r"((?x)a )#\<b", b"a#b\n"), (r"(?x)(?-x:a #)", b"a #\n"),
                               (r"(?x)(?-x)a #", b"a #\n"), (r"(?x)(a(?-x)#)#\q", b"a#\na#\n")):
            with self.subTest(expr=expr):
                self.assertEqual(self.invoke("-o", expr, data=b"a#b a#<b a #\n"), expected)
        # PCRE2 syntax keeps its own meaning, also when auto has to switch.
        self.invoke("-P", "a++a", data=data, status=1)
        self.assertEqual(self.invoke("-Po", "[a-z&&b]", data=b"z&\n"), b"z\n&\n")
        self.assertEqual(self.invoke("--engine=auto", "-o", "[a-z&&b](?=.)", data=b"z&\n"), b"z\n")

    def test_verbose_patterns_keep_escaped_blanks_and_ignore_the_others(self):
        self.require_pcre()
        data = b"ab\na\tb\na b\na]b\na#b\n"
        tab, others = b"2:a\tb\n", b"2:a\tb\n3:a b\n5:a#b\n"
        for expr, expected in ((r"(?x)a\tb", tab), (r"(?x: a \t b )", tab), (r"(?x)a \t+ b", tab),
                               (r"(?x)a [\t] b", tab), (r"(?x)a(?-x:\t)b", tab), (r"(?x)a [\ ] b", b"3:a b\n"),
                               ("(?x)a[ b]", b"1:ab\n"), ("(?x)a[ ] ]b", b"4:a]b\n"), ("(?x)a[ ^ ] ]b", others),
                               ("(?x)a[! - $]b", b"5:a#b\n"), ("(?x)a[ [:space:] ]b", b"2:a\tb\n3:a b\n"),
                               ("(?x)(?-x:a[ ]b)", b"3:a b\n")):
            for flags in ((), ("--no-unicode",), ("-U",), ("-w",)):
                with self.subTest(expr=expr, flags=flags):
                    self.assertEqual(self.invoke("-n", *flags, expr, data=data), expected)
        for escape, text in ((r"\n", b"\n"), (r"\r", b"\r"), (r"\f", b"\f"), (r"\v", b"\v"), (r"\a", b"\a")):
            with self.subTest(escape=escape):
                wanted = b"a" + text + b"b\n"
                self.assertEqual(self.invoke("-Uo", f"(?x)a {escape} b", data=b"ab\n" + wanted), wanted)
        # PCRE2 syntax keeps a blank in a class.
        for flags in ((), ("--no-unicode",)):
            with self.subTest(flags=flags):
                self.assertEqual(self.invoke("-Pn", *flags, "(?x)a[ b]", data=data), b"1:ab\n3:a b\n")

    def test_verbose_comments_inside_classes(self):
        self.require_pcre()
        data = b"a\nA\nb\nB\n#\n]\n"
        for flags in ((), ("-U",), ("--engine=auto",), ("-U", "--no-unicode")):
            for expr, expected in (
                    ("(?x)[a # B ] (?i) \\q\n b]", b"a\nA\nb\nB\n"),
                    ("(?x)[ # C\n ]b]", b"b\nB\n]\n"),
                    ("(?x)[a # X\n\\#]", b"a\nA\n#\n"),
                    ("(?x)[a # É\n b]", b"a\nA\nb\nB\n"),
                    ("(?x)a # É\n", b"a\nA\n"),
                    ("(?x:[a # A\n b])|#Q", b"a\nb\n")):
                with self.subTest(flags=flags, expr=expr):
                    self.assertEqual(self.invoke("-S", *flags, expr, data=data), expected)
        self.invoke("(?x)[a#]", data=data, status=2)
        self.assertEqual(self.invoke("-P", "(?x)[a#]", data=data), b"a\n#\n")
        self.assertEqual(self.invoke("-U", "(?x)a[ # ]\n\\n]b", data=b"a\nb\n"), b"a\nb\n")

    def test_smart_case_looks_only_at_literals(self):
        self.require_pcre()
        # Without a literal, case counts. A class or name with an uppercase letter does not hold one.
        case_counts = ((r"\p{Ll}", b"A"), (r"\pL\p{Ll}", b"aB"), ("[[:lower:]]", b"A"), (r"\p{Ll}{1,2}", b"A"),
                       (r"(?P<x>\p{Ll})", b"A"), (r"(?x) \p{Ll} # a", b"A"), (r"\b{start}\p{Ll}", b"A"),
                       (r"(?i-s:)\p{Ll}\s*\b", b"A"), ("(?x)[ [:lower:] ]", b"A"), ("[A]x", b"ax"), (r"\x41x", b"ax"),
                       ("[:A]x", b"ax"), ("[{A]x", b"ax"), ("(?x:a )#B", b"a#b"), (r"\<\p{Ll}", b"A"))
        # An older PCRE2 doesn't fold \p{Lu} itself.
        folds = ((r"\p{Lu}x", b"AX"), (r"\pLx", b"aX"), ("[[:upper:]]x", b"ax"), ("[[:upper:]][x]", b"ax"),
                 (r"[[:upper:]]\.", b"a."), ("[[:upper:]]1", b"a1"), (r"[[:upper:]]\x20", b"a "), ("[[:upper:]][(?]", b"a?"),
                 ("[[:upper:]]é", "aé".encode()), ("(?U)[[:upper:]]+x", b"ax"), ("(?P<Key>x)", b"X"),
                 ("(?x)[[:upper:]]x # B", b"ax"), (r"(?x: [[:upper:]]\ )", b"a "), (r"(?x:x )#\p{Lu}", b"X#A"),
                 ("(?x)[ ](][[:upper:]]", b"(a"))
        for table, status in ((case_counts, 1), (folds, 0)):
            for expr, text in table:
                for flags in ((), ("--engine=auto",), ("-U",)):
                    with self.subTest(expr=expr, flags=flags):
                        self.invoke("-S", *flags, expr, data=text, status=status)
        # All patterns count together.
        self.assertEqual(self.invoke("-S", "-e", "foo", "-e", r"\p{Lu}q", data=b"AQ\nFOO\n"), b"AQ\nFOO\n")
        self.invoke("-S", "-e", "Foo", "-e", r"\p{Lu}q", data=b"AQ\nFOO\n", status=1)
        self.invoke("-S", "[[:lower]", data=b"a\n", status=2)
        # In PCRE2 syntax every uppercase letter without a backslash before it counts.
        for flag, expr, text, status in (("-P", r"\p{Lu}x", b"ax", 1), ("--engine=auto", r"(?=.)\p{Lu}x", b"ax", 1),
                                         ("-P", ".X", b"ax", 1), ("-P", r"\W?\Sx", b"aX", 0)):
            with self.subTest(flag=flag, expr=expr):
                self.invoke(flag, "-S", expr, data=text, status=status)

    def test_word_boundary_assertions(self):
        self.require_pcre()
        data = "foo bar\n<foo>\nfoobar\nbarfoo é\n\\<foo\n".encode()
        both = b"1:foo\n2:foo\n5:foo\n"
        for expr, expected in ((r"\<foo\>", both), (r"\b{start}foo\b{end}", both),
                               (r"\b{start-half}foo\b{end-half}", both),
                               (r"\<foo", b"1:foo\n2:foo\n3:foo\n5:foo\n"),
                               (r"foo\b{end}", b"1:foo\n2:foo\n4:foo\n5:foo\n"),
                               (r"\<+é\>", "4:é\n".encode()), (r"\<*foo\w", b"3:foob\n"),
                               (r"(?x)\< * foo\w", b"3:foob\n"),
                               (r"\\<foo", b"5:\\<foo\n"), ("<foo>", b"2:<foo>\n")):
            for flags in ((), ("--engine=auto",), ("-U",)):
                with self.subTest(expr=expr, flags=flags):
                    self.assertEqual(self.invoke("-no", *flags, expr, data=data), expected)
        self.assertEqual(self.invoke("--no-unicode", "-o", r"\<\w+\>", data="éa\n".encode()), b"a\n")
        self.assertEqual(self.invoke("-Pn", r"\<foo\>", data=data), b"2:<foo>\n")
        for expr in (r"\b{foo}", r"\b{Start}a", r"\b{start", r"\b{}a"):
            with self.subTest(expr=expr):
                self.invoke(expr, data=data, status=2)

    def test_script_names_leave_out_shared_punctuation(self):
        self.require_pcre()
        data = "你好,世界。\nコード「テスト」、ー\nonly 、。\nПривет ⷮ\n".encode()
        for expr, expected in ((r"\p{Han}+", "1:你好\n1:世界\n"), (r"\p{hani}+", "1:你好\n1:世界\n"),
                               (r"\p{Katakana}+", "2:コ\n2:ド\n2:テスト\n"), (r"\p{Cyrillic}+", "4:Привет\n4:ⷮ\n"),
                               (r"\p{sc=Han}+", "1:你好\n1:世界\n"), (r"[^\P{Han}你]", "1:好\n1:世\n1:界\n"),
                               (r"\p{scx=Han}+", "1:你好\n1:世界。\n2:「\n2:」、\n3:、。\n"),
                               (r"\p{Common}+", "1:,\n1:。\n2:ー\n2:「\n2:」、ー\n3: 、。\n4: \n"),
                               (r"\p{Letter}+", "1:你好\n1:世界\n2:コード\n2:テスト\n2:ー\n3:only\n4:Привет\n"),
                               (r"\p{Lu}", "4:П\n"), (r"\p{Uppercase}", "4:П\n")):
            for flags in ((), ("--engine=auto",), ("-U",)):
                with self.subTest(expr=expr, flags=flags):
                    self.assertEqual(self.invoke("-no", *flags, expr, data=data).decode(), expected)
        self.assertEqual(self.invoke("-c", r"\p{Han}", data=data), b"1\n")
        self.assertEqual(self.invoke("-Pc", r"\p{Han}", data=data), b"3\n")
        # PCRE2 also negates a property with ^. In the default syntax that is \P.
        for expr in (r"\p{^Han}", r"[\P{^Han}]"):
            self.invoke(expr, data=data, status=2)
        self.assertEqual(self.invoke("-Pc", r"^\P{^Han}", data=data), b"1\n")

    def test_auto_prefers_default_syntax_and_last_engine_wins(self):
        self.require_pcre()
        data = "café 東京 tea\n".encode()
        for flags in (("--auto-hybrid-regex",), ("-P", "--auto-hybrid-regex"),
                      ("--engine", "pcre2", "--engine", "auto"), ("-P", "--engine", "default")):
            with self.subTest(flags=flags):
                self.assertEqual(self.invoke(*flags, "-o", "[[:word:]]+", data=data), b"caf\ntea\n")
        self.assertEqual(self.invoke("--auto-hybrid-regex", "-Po", "[[:word:]]+", data=data),
                         "café\n東京\ntea\n".encode())
        self.assertEqual(self.invoke("--engine=auto", "-o", r"\w+", data=data),
                         "café\n東京\ntea\n".encode())

    def test_auto_switches_for_assertions_and_captures(self):
        self.require_pcre()
        data = "xété xtea\n".encode()
        self.assertEqual(self.invoke("--auto-hybrid-regex", "-o", "(?<=x)[[:alpha:]]+", data=data),
                         "été\ntea\n".encode())
        self.assertEqual(self.invoke("--engine=auto", "-o", r"(\w+) \1", data="été été\n".encode()),
                         "été été\n".encode())
        self.invoke("--engine=default", r"(?<=x)\w+", data=data, status=2)
        self.invoke("--auto-hybrid-regex", "[z-a]", data=data, status=2)

    def test_pcre_byte_matching_preserves_offsets_and_captures(self):
        self.require_pcre()
        data = "id=١٢ id=10\n".encode()
        for flags in (("-P", "--no-unicode"), ("--no-pcre2-unicode", "-P"),
                      ("--engine=auto", "--no-unicode")):
            with self.subTest(flags=flags):
                self.assertEqual(self.invoke(*flags, "-bo", r"(?<=id=)\d+", data=data), b"11:10\n")
                self.assertEqual(self.invoke(*flags, "-o", "-r", "<$1>", r"id=(\d+)", data=data), b"<10>\n")
                self.invoke(*flags, r"\pL", data=data, status=2)
        self.assertEqual(self.invoke("-Po", r"(?<=id=)\d+", data=data), "١٢\n10\n".encode())

    def test_byte_and_scalar_escapes_have_distinct_repetition_units(self):
        self.require_pcre()
        data = "ééÉ\n".encode() + b"\xe9\n"
        for expr in ("é+", r"\x{E9}+", r"\u00E9+", r"\U000000E9+"):
            with self.subTest(expr=expr):
                self.assertEqual(self.invoke("--no-unicode", "-o", expr, data=data), "éé\n".encode())
        self.assertEqual(self.invoke("--no-unicode", "-o", r"\xE9+", data=data), b"\xe9\n")
        self.assertEqual(self.invoke("--no-unicode", "-Uo", r"[^\n]+", data=data), data)

    def test_extended_scalar_classes_never_split_a_multibyte_character(self):
        self.require_pcre()
        data = "hé ê ñ café\n".encode()
        for engine in ("-P", "--engine=auto"):
            with self.subTest(engine=engine):
                self.assertEqual(self.invoke(engine, "--no-unicode", "-o", "[a-zé]+", data=data),
                                 "hé\ncafé\n".encode())
                self.assertEqual(self.invoke(engine, "--no-unicode", "-o", r"[\u00E9]", data=data),
                                 "é\né\n".encode())
                self.assertEqual(self.invoke(engine, "--no-unicode", "-o", r"[\xC3]", data=data),
                                 b"\xc3\n" * 4)

    def test_folded_counts_merge_alternatives_by_record(self):
        data = b"ALERT\nok\nwarn alert\nnone\nwarninG\nok\nalert"
        for exprs in (("alert|warn",), ("-e", "warn", "-e", "alert"),
                      ("-F", "-e", "ALERT", "-e", "warn", "-e", "missing")):
            with self.subTest(exprs=exprs):
                self.assertEqual(self.invoke("-ic", *exprs, data=data), b"4\n")
                self.assertEqual(self.invoke("-icv", *exprs, data=data), b"3\n")
                self.assertEqual(self.invoke("-icm2", *exprs, data=data), b"2\n")
                self.assertEqual(self.invoke("--null-data", "-ic", *exprs,
                                             data=data.replace(b"\n", b"\0")), b"4\0")
        self.assertEqual(self.invoke("-ioc", "alert|warn", data=data), b"5\n")

    def test_folded_counts_keep_matches_crossing_search_windows(self):
        expr = "nothing|alpha|bravo|charlie|bravissimo"
        for size in (510, 511, 512, 513, 65535):
            with self.subTest(size=size):
                data = b"x" * size + b"bRaVo\nbrAVISSIMO ALPHA\nx\ncharLIE"
                self.assertEqual(self.invoke("-ic", expr, data=data), b"3\n")
        self.assertEqual(self.invoke("-ic", "miss|last", data=b"LAST\n" * 10000), b"10000\n")

    def test_folded_counts_use_full_engine_for_mixed_unicode_records(self):
        self.require_pcre()
        data = "Key\nnote\nſample\nsample KEY\nok\nKey ſample".encode()
        self.assertEqual(self.invoke("-ic", "key|sample", data=data), b"4\n")
        self.assertEqual(self.invoke("-icm3", "sample|key", data=data), b"3\n")
        self.assertEqual(self.invoke("-icv", "sample|key", data=data), b"2\n")
        self.assertEqual(self.invoke("--no-unicode", "-ic", "key|sample", data=data), b"1\n")

    def test_whole_pattern_inline_modes_and_fixed_strings(self):
        self.require_pcre()
        data = "café\n".encode()
        for expr in (r"(?-u)\w+", r"(?-u:\w+)"):
            self.assertEqual(self.invoke("-o", expr, data=data), b"caf\n")
        for expr in (r"(?u)\w+", r"(?u:\w+)"):
            self.assertEqual(self.invoke("--no-unicode", "-o", expr, data=data), data)
        self.assertEqual(self.invoke("-F", "(?-u)x", data=b"x\n(?-u)x\n"), b"(?-u)x\n")
