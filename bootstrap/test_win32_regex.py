"""The patterns that Windows uses, checked against fixed answers and glibc."""

from pathlib import Path
import platform
import subprocess
import tempfile
import unittest

from bootstrap.program_test import ROOT

FIXED = r'''
#include <pthread.h>
#include <stdio.h>
#include "win32_regex.h"
int main(int argc, char **argv) {
    if (argc == 5 && !strcmp(argv[1], "glob")) return !slop_glob(argv[2], argv[3], atoi(argv[4]));
    SlopRegexT re;
    SlopReMatch hit[10];
    int error = slop_re_compile(&re, argv[1], argc > 3 ? SLOP_RE_ICASE : 0);
    if (error) { printf("%s", slop_re_message(error)); return 0; }
    error = slop_re_exec(&re, argv[2], 0, strlen(argv[2]), 10, hit, 0);
    for (size_t i = 0; !error && i <= re.re_nsub; ++i) printf("%s%td-%td", i ? " " : "", hit[i].rm_so, hit[i].rm_eo);
    if (error) printf("none");
    slop_re_free(&re);
}
'''

# Random patterns get the same answer from both libraries. Leave out the forms
# on which glibc contradicts itself or takes minutes: empty alternatives, word
# edges inside a repeat and ranges that ignore case.
COMPARE = r'''
#define _GNU_SOURCE
#include <fnmatch.h>
#include <pthread.h>
#include <regex.h>
#include <stdio.h>
#include "win32_regex.h"
static uint64_t state;
static unsigned rnd(unsigned n) {
    state ^= state << 13; state ^= state >> 7; state ^= state << 17;
    return (unsigned)((state >> 11) % n);
}
static const char *const SYNTAX[] = {
    "a", "b", "ab", "A", "_", "-", "1", ".", "*", "+", "?", "|", "(", ")", "()", "{2}", "{1,2}", "{,2}", "{2,}", "{0}",
    "{", "}", "{1", "{,}", "{2,1}", "{x}", "[ab]", "[^a]", "[a-c]", "[", "]", "[]a]", "[^]a]", "[a-]", "[--b]", "[c-a]",
    "[[:alpha:]]", "[[:bad:]]", "[[:digit:]_]", "[[.a.]]", "[[=a=]b]", "[[.ab.]]", "[[.a.]-c]", "[[:alpha:]-z]",
    "[a", "[^", "[[:alpha:", "\\", "\\.", "\\w", "\\S", "\\1", "\\2", "\\n", "{1\\,2}", "^", "$", "\x80", "[\x80\xff]"};
static const char *const GLOB[] = {
    "a", "b", "/", "*", "?", "[ab]", "[!a]", "[^a]", "[a-b]", "[", "]", "[]a]", "\\*", "[[:alpha:]]", "[\\]]", "[a/b]",
    "A", "[A-Z]", "-", "[b-a]", ".", "**", "[[:digit:]]", "[a\\-c]"};
static size_t add(char *out, const char *s) { memcpy(out, s, strlen(s)); return strlen(s); }
static size_t tree(char *out, int depth) {
    size_t n = 0;
    for (unsigned i = 1 + rnd(3); i--;) {
        unsigned k = rnd(12);
        if (k < 5 || (depth <= 0 && k < 9)) out[n++] = "abc"[rnd(3)];
        else if (k < 9) {
            out[n++] = '(';
            n += tree(out + n, depth - 1);
            if (rnd(2)) { out[n++] = '|'; n += tree(out + n, depth - 1); }
            out[n++] = ')';
        } else n += add(out + n, k == 9 ? "." : k == 10 ? "[ab]" : "[^b]");
        static const char *const repeat[] = {"*", "+", "?", "{2}", "{1,2}", "{0,2}", "{2,}"};
        if (rnd(3) == 0) n += add(out + n, repeat[rnd(7)]);
    }
    return n;
}
int main(int argc, char **argv) {
    (void)argc;
    state = strtoull(argv[1], NULL, 10) * 0x9E3779B97F4A7C15ull + 1;
    bool syntax = !strcmp(argv[2], "syntax");
    size_t bad = 0, accepted = 0, matched = 0, groups = 0;
    for (long left = atol(argv[3]); left--;) {
        char pattern[512], text[16];
        size_t n = 0;
        if (!strcmp(argv[2], "glob")) {
            for (unsigned i = rnd(6); i--;) n += add(pattern + n, GLOB[rnd(sizeof GLOB / sizeof *GLOB)]);
            pattern[n] = 0;
            unsigned m = rnd(7);
            for (unsigned i = 0; i < m; ++i) text[i] = "abc/]-[*A."[rnd(10)];
            text[m] = 0;
            for (int f = 0; f < 4; ++f) {
                bool want = !fnmatch(pattern, text, (f & 1 ? FNM_PATHNAME : 0) | (f & 2 ? FNM_CASEFOLD : 0));
                accepted += want;
                if (want != slop_glob(pattern, text, f) && ++bad < 9) printf("glob %s on %s, flags %d\n", pattern, text, f);
            }
            continue;
        }
        if (syntax) for (unsigned i = 1 + rnd(6); i--;) n += add(pattern + n, SYNTAX[rnd(sizeof SYNTAX / sizeof *SYNTAX)]);
        else do n = tree(pattern, 2); while (n > 50);
        pattern[n] = 0;
        bool fold = !syntax && rnd(4) == 0;
        regex_t a;
        SlopRegexT b;
        int x = regcomp(&a, pattern, REG_EXTENDED | (fold ? REG_ICASE : 0));
        int y = slop_re_compile(&b, pattern, fold ? SLOP_RE_ICASE : 0);
        if (!x != !y && ++bad < 9) printf("compile %s: %d and %d\n", pattern, x, y);
        if (!x && !y && !syntax) {
            ++accepted;
            for (int j = 0; j < 4; ++j) {
                unsigned m = rnd(9), from = rnd(2) ? rnd(m + 1) : 0;
                for (unsigned i = 0; i < m; ++i) text[i] = "aabbcA "[rnd(7)];
                regmatch_t g[16] = {{(regoff_t)from, (regoff_t)m}};
                SlopReMatch o[16];
                int p = regexec(&a, text, 16, g, REG_STARTEND), q = slop_re_exec(&b, text, from, m, 16, o, 0);
                if (!p && !q) ++matched;
                bool same = p == q && (p || (g[0].rm_so == o[0].rm_so && g[0].rm_eo == o[0].rm_eo));
                for (size_t i = 1; same && !p && i < 16 && i <= a.re_nsub; ++i)
                    if (g[i].rm_so != o[i].rm_so || g[i].rm_eo != o[i].rm_eo) { ++groups; break; }
                if (!same && ++bad < 9) printf("match %s on %.*s from %u, fold %d\n", pattern, (int)m, text, from, fold);
            }
        } else accepted += !x;
        if (!x) regfree(&a);
        if (!y) slop_re_free(&b);
    }
    printf("%zu %zu %zu\n", accepted, matched, groups);
    return bad != 0;
}
'''


class WindowsRegexTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))

    def build(self, source, name):
        exe = self.work / name
        result = subprocess.run(
            ["cc", "-std=c11", "-O1", "-g", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
             "-I", str(ROOT / "bootstrap"), "-pthread", "-x", "c", "-", "-o", str(exe)],
            input=source, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return exe

    def test_fixed_answers(self):
        exe = self.build(FIXED, "fixed")
        rows = [
            ("a|ab|abc", "xabcd", "1-4"), ("(a|ab)(c|bcd)", "abcd", "0-4 0-1 1-4"),
            ("(a*)(ab)*b*", "aabb", "0-4 0-2 -1--1"), ("x*", "aaa", "0-0"), ("^b", "ab", "none"),
            ("(foo|bar) +([0-9]{2,3})", "a bar  1234", "2-10 2-5 7-10"), ("[[:upper:]]+", "abCDe", "2-4"),
            (r"\bcat\b", "a cat!", "2-5"), (r"(.)(.)\2\1", "xabbay", "1-5 1-2 2-3"), ("[]-]+", "a]-]b", "1-4"),
            ("(", "", "Unmatched ( or \\("), ("a{2,1}", "", "Invalid content of \\{\\}"),
            ("[z-a]", "", "Invalid range end"), ("[a", "", "Unmatched [, [^, [:, [., or [="), ("a\\", "", "Trailing backslash")]
        for pattern, text, expected in rows:
            with self.subTest(pattern=pattern):
                result = subprocess.run([exe, pattern, text], capture_output=True, text=True, timeout=30)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, expected, ""))
        folded = subprocess.run([exe, "STRASSE|ab", "xAB", "i"], capture_output=True, text=True, timeout=30)
        self.assertEqual(folded.stdout, "1-3")
        for pattern, text, flags, expected in [
                ("*.c", "a/b.c", 0, True), ("*.c", "a/b.c", 1, False), ("[!a]?", "bc", 0, True),
                ("[a-c]*", "Bx", 0, False), ("[a-c]*", "Bx", 2, True), (r"\*", "*", 0, True), ("[a", "[a", 0, True)]:
            with self.subTest(glob=pattern, flags=flags):
                result = subprocess.run([exe, "glob", pattern, text, str(flags)], capture_output=True, timeout=30)
                self.assertEqual((result.returncode, result.stderr), (0 if expected else 1, b""))

    def test_nested_repeats_take_linear_time(self):
        exe = self.build(FIXED, "slow")
        text = "a"*20000 + "b"
        for pattern in ("(a*)*c", "(a|a)*c", "(a|aa)+$"):
            with self.subTest(pattern=pattern):
                result = subprocess.run([exe, pattern, text], capture_output=True, text=True, timeout=30)
                self.assertEqual((result.stdout, result.stderr), ("none", ""))

    # Other C libraries have their own extensions, so only compare with glibc.
    if platform.libc_ver()[0] == "glibc":
        def test_random_patterns_match_glibc(self):
            exe = self.build(COMPARE, "compare")
            for mode, count in (("tree", 20000), ("syntax", 30000), ("glob", 200000)):
                for seed in (1, 2):
                    with self.subTest(mode=mode, seed=seed):
                        result = subprocess.run([exe, str(seed), mode, str(count)], capture_output=True, text=True, timeout=120)
                        self.assertEqual((result.returncode, result.stderr), (0, ""), result.stdout)
                        accepted, matched, groups = map(int, result.stdout.split())
                        self.assertGreater(accepted, count//10)
                        # Both pick the same match. Within it, a repeat of an empty part has
                        # several valid groups, and glibc picks one by its own internals.
                        self.assertLessEqual(groups, matched//2000)


if __name__ == "__main__":
    unittest.main()
