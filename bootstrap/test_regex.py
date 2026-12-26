"""Byte search, optional PCRE2 and captures through both front ends."""

import os
from pathlib import Path
import resource
import shlex
import subprocess
import sys
import tempfile
import unittest

from bootstrap.test_file_input import EXAMPLE


ROOT = Path(__file__).resolve().parent.parent
CC = shlex.split(os.environ.get("CC", "cc"))
COMPILERS = (
    ("native", [ROOT / "build/slopc"]),
    ("python", [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]),
)
PROBE = b"""
fn endpoint(n:usize)->Unit =
  if n == usize_max() then print_line("-") else print_num(n)

fn main(in src:[u8])->Unit = {
  if arg(0)=="available" then {
    let have = pcre_available()
    if have && argc()>1 then {
      print_num(if regex_test(pcre_compile("(?<=a)b",false),"ab") then 1 else 0)
    } else ()
    print_num(if have && pcre_available() then 1 else 0)
    return ()
  } else ()
  if arg(0)=="fold" then {
    let n = parse_num(arg(1))
    let body = src[n..src.len]
    print_num(if is_ascii(body) then 1 else 0)
    print_num(find_ascii_fold(body,parse_num(arg(2)),src[0..n]))
    return ()
  } else ()
  let re = arg(1)
  let fold = arg(2)=="i"
  let p = if arg(0)=="pcre" then pcre_compile(re,fold) else regex_compile(re,fold)
  let from = parse_num(arg(3))
  print_num(if regex_found(p,src,from) then 1 else 0)
  print_num(regex_start(p,src,from))
  print_num(regex_end(p,src,from))
  for i in 4..argc() {
    let group = if arg(i)=="-" then usize_max() else parse_num(arg(i))
    endpoint(regex_capture_start(p,src,from,group))
    endpoint(regex_capture_end(p,src,from,group))
  }
}
"""


def build(c, exe, *flags):
    subprocess.run([*CC, "-std=c11", "-O2", "-pthread", "-I", ROOT / "bootstrap",
                    *flags, "-x", "c", "-", "-o", exe], cwd=exe.parent,
                   input=c, check=True, timeout=60)


class RegexTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.apps = {}
        for name, compiler in COMPILERS:
            code = subprocess.check_output(compiler, input=PROBE, cwd=cls.work, timeout=20)
            cls.apps[name] = cls.work / name
            build(code, cls.apps[name])
            if name == "native":
                cls.native_c = code

    def probe(self, engine, expr, data, offsets, start=0, fold=False):
        groups = list(offsets)
        whole = offsets[0]
        expected = [int(whole is not None), *(whole or (len(data), len(data)))]
        for group in groups:
            expected.extend(offsets[group] or ("-", "-"))
        for name, app in self.apps.items():
            args = [app, engine, expr, "i" if fold else "-", str(start), *map(str, groups)]
            result = subprocess.run(args, input=data, capture_output=True, timeout=5)
            if engine == "pcre" and result.stderr == b"Slop runtime error: PCRE2 unavailable\n":
                self.skipTest("no PCRE2-8 library for this C target")
            with self.subTest(compiler=name, engine=engine):
                self.assertEqual((result.returncode, result.stderr), (0, b""))
                self.assertEqual(result.stdout.splitlines(), [str(n).encode() for n in expected])

    def cases(self, engine):
        self.probe(engine, "(a)(b)?(c*)", b"aa", {0: (1, 2), 1: (1, 2), 2: None,
                   3: (2, 2), 4: None, "-": None}, start=1)
        self.probe(engine, "(z*)$", b"abc", {0: (3, 3), 1: (3, 3)}, start=3)
        self.probe(engine, "^(abc)", b"abcabc", {0: None, 1: None}, start=3)
        self.probe(engine, "(b+)", b"a" * 4096 + b"BB", {0: (4096, 4098), 1: (4096, 4098)},
                   start=59, fold=True)
        self.probe(engine, "(x)" * 70, b"x" * 71,
                   {0: (1, 71), 1: (1, 2), 32: (32, 33), 70: (70, 71), 71: None}, start=1)

    def test_folded_search_and_ascii(self):
        cases = (
            (b"", b"", 0), (b"\x7fABC", b"", 2), (b"abc", b"x", 3),
            (b"Ababa", b"ABA", 1), (b"a\0B", b"\0b", 0), (b"\x80A\xff", b"a\xff", 0),
            (b"x" * 32 + b"{x", b"[X", 0), (b"a" * 64 + b"\xff", b"\xff", 0),
            (b"A" * 31 + b"Bc" + b"a" * 128, b"bC", 0),
            (b"x" * 128 + b"aBc", b"ABC", 7),
            (b"\x80" + b"x" * 256, b"Z", 0), (b"x" * 128 + b"\xff", b"xX", 127),
            (b"b" + b"aB" * 70, b"Ab" * 19, 4),
            (b"X" * 4096 + b"z", b"x" * 127 + b"Z", 2),
            (b"X" * 4096, b"x" * 61 + b"z" + b"x" * 19, 0),
        )
        for name, app in self.apps.items():
            for text, word, start in cases:
                with self.subTest(compiler=name, size=len(text), word=word, start=start):
                    pos = text.lower().find(word.lower(), start)
                    expected = f"{int(text.isascii())}\n{len(text) if pos < 0 else pos}\n"
                    got = subprocess.check_output([app, "fold", str(len(word)), str(start)],
                                                  input=word + text, timeout=5)
                    self.assertEqual(got, expected.encode())
            bad = subprocess.run([app, "fold", "0", "2"], input=b"x", capture_output=True,
                                 timeout=5)
            self.assertEqual(bad.returncode, 2)
            self.assertIn(b"search offset out of range", bad.stderr)

    def test_folded_search_in_workers(self):
        source = b"""
fn visit(i:usize,path data:Bytes)->usize =
  if is_ascii(data) then find_ascii_fold(data,i,"Id") else 0
fn main()->usize = sum_files(".",0,2,0,visit)
"""
        for name, compiler in COMPILERS:
            with self.subTest(compiler=name):
                subprocess.check_output(compiler, input=source, timeout=10)
                bad = subprocess.run(compiler, input=source.replace(b"is_ascii(data)", b"pcre_available()"),
                                     capture_output=True, timeout=10)
                self.assertEqual(bad.returncode, 1)
                self.assertIn(b"visitor", bad.stderr)

    def test_posix_groups(self):
        self.cases("posix")
        for start in (0, 1, 3):
            self.probe("posix", "", b"abc", {0: (start, start), 1: None}, start=start)
        # POSIX leftmost-longest semantics.
        self.probe("posix", "(a|ab)", b"ab", {0: (0, 2), 1: (0, 2)})

    def test_std_pattern_rejects_what_would_exhaust_the_stack(self):
        # libc recurses through nested groups and through runs of parts that
        # can be empty. An interval repeats those parts.
        source = b"""
use std.regex.{pattern}
fn main(in src:[u8])->Unit = match pattern(src,false) {
  Ok(p) => print_line(if regex_test(p,arg(0)) then "match" else "miss"),
  Err(why) => print_line(why)
}
"""
        a = b"a" * 40
        # Darwin's TRE expands long optional runs and has a smaller
        # compiled-pattern limit. It also requires grouped repetitions.
        darwin = sys.platform == "darwin"
        choices = b"|".join([b"x{100}(y)?z*"] * (100 if darwin else 1000))
        classes = 1000 if darwin else 5000
        accepted = (
            (b"^a{0,200}$", a), (b"a?" * (300 if darwin else 4000), a), (b"(" * 1000 + b"a" + b")" * 1000, a),
            (b"^((a{1,9}){1,9}){1,9}$", a), (b"^((a{2}){4}){5}$" if darwin else b"^a{2}{4}{5}$", a),
            # Alternatives do not add up. sgrep wraps a long list for -x and -w.
            (choices, b"x" * 100), (b"^(" + choices + b"|a+)$", a),
            (b"(" + choices + b"|a{40})([^[:alnum:]_]|$)", a),
            # None of these characters is an operator.
            (rb"\(\*" * 5000, b"(*" * 5000), (b"[](?+*{|]" * 5000, b"(" * 5000),
            (b"[^](?+*{|]" * 5000, b"b" * 5000), (b"[[:alpha:](*{]" * classes, b"b" * classes),
        )
        # Other libraries stop at 255 copies and lack these collating forms.
        if os.sysconf("SC_RE_DUP_MAX") >= 30000:
            accepted += ((b"^a{30000}$", b"a" * 30000), (b"[[.].](]" * 5000, b"]" * 5000),
                         (b"[[=]=](]" * 5000, b"]" * 5000))
        refused = (
            b"(" * 20000 + b")" * 20000, b"()" * 30000, b"(a?){30000}", b"(){30000}",
            b"(a*){20000}", b"(a?){,30000}", b"(a?){20000,}", b"a?" * 80000,
            b"(a?){200}{200}", b"(a?){20}{20}{20}{20}", b"(a?){1000}++++",
            b"(a?" + b"|b" * 1500 + b"){40}", b"((a|b?|[(]){300}c?){300}",
            b"[]]" + b"()" * 5000, b"[^]]" + b"()" * 5000, rb"\\" + b"()" * 5000,
            b"[[:alpha:]]" + b"()" * 5000, b"((((a+)+)+)+)" + b"+" * 40,
            b"((a{30000}){30000}){30000}", b"a{30000}{30000}{30000}",
        )
        for name, compiler in COMPILERS:
            code = subprocess.check_output([*compiler, *EXAMPLE, "--overlay-stdin"], input=source,
                                           cwd=self.work, timeout=20)
            exe = self.work / f"{name}-std"
            build(code, exe)
            cases = [(*case, b"match\n") for case in accepted]
            cases += [(expr, a, b"regular expression too complex\n") for expr in refused]
            for expr, text, answer in cases:
                # Stop at the first failure. The last few expressions need
                # many gigabytes if they do reach libc.
                got = subprocess.run([exe, text], input=expr, capture_output=True, timeout=20)
                self.assertEqual((got.returncode, got.stdout, got.stderr), (0, answer, b""),
                                 (name, expr[:40], len(expr)))

    def test_folded_ranges_keep_their_other_members(self):
        # libc reads [0-z] as [0-Z] to ignore case.
        source = b"""
use std.regex.{pattern,fold_ranges}
fn main(in src:[u8])->Unit = {
  let expr = fold_ranges(src)
  print_line(expr)
  match pattern(expr,true) {
    Ok(p) => { for i in 0..argc() { print_line(if regex_test(p,arg(i)) then "match" else "miss") } },
    Err(why) => print_line("error")
  }
}
"""
        members = "/ 0 A Z [ _ ` a z { ~".split()
        cases = (
            ("^[0-z]$", "^[0-@A-Z[-`a-z]$", "0AZ[_`az"), ("^[_-z]$", "^[_-`a-z]$", "AZ_`az"),
            ("^[a-~]$", "^[a-z{-~]$", "AZaz{~"), ("^[^A-z]$", "^[^A-Z[-`a-z]$", "/0{~"),
            ("^[Z-a]$", "^[Z-Z[-`a-a]$", "AZ[_`az"), ("^[]-a]$", "^[]-`a-a]$", "A_`a"),
            # A name, an escape and a range inside one case stay as they are.
            ("^[[:digit:]a-f]$", None, "0Aa"), ("^[a-z0-9-]$", None, "0AZaz"), (r"^(\[0-z]|~)$", None, "~"),
            ("^[[.a.]-c]$", None, "Aa"),
        )
        for name, compiler in COMPILERS:
            code = subprocess.check_output([*compiler, *EXAMPLE, "--overlay-stdin"], input=source,
                                           cwd=self.work, timeout=20)
            exe = self.work / f"{name}-fold"
            build(code, exe)
            for expr, cut, found in cases:
                got = subprocess.run([exe, *members], input=expr.encode(), capture_output=True, timeout=20)
                answers = "".join("match\n" if c in found else "miss\n" for c in members)
                self.assertEqual((got.returncode, got.stdout.decode(), got.stderr),
                                 (0, f"{cut or expr}\n{answers}", b""), (name, expr))
            for expr in ("[z-a]", "[a", "[0-z"):
                got = subprocess.run([exe], input=expr.encode(), capture_output=True, timeout=20)
                self.assertTrue(got.stdout.endswith(b"\nerror\n"), (name, expr, got.stdout))

    def test_posix_work_that_could_exhaust_the_stack(self):
        # The compiler's own functions refuse the same patterns, and matching
        # has limits too. libc recurses for each back reference in a repeat.
        complicated, long = b"regular expression too complex", b"text too long for a pattern that repeats a back reference"
        text = b"ab" * 30000
        cases = [(expr, b"", complicated) for expr in (
            "(a?){30000}", "(a?){200}{200}", "((a*){200,}){200}", "a" + "^" * 60000, r"(a)\1{2000}",
            # Two references that can both match nothing go around forever,
            # even on empty input.
            r"^()(\1\1)*$", r"^()((\1)+)+$", r"(a*)(b?)((\1\2){2}|c)*")]
        words = b"one six " * (1 << 17)
        cases += [(r"([a-z]+)( \1)+", words + b"s", long), (r"([a-z]*)( \1)+", words[:1 << 19] + b"s", long)]
        for app in self.apps.values():
            for expr, data, reason in cases:
                run = subprocess.run([app, "posix", expr, "-", "0"], input=data, capture_output=True, timeout=30)
                self.assertEqual((run.returncode, run.stdout, run.stderr),
                                 (2, b"", b"Slop runtime error: " + reason + b"\n"), (app.name, expr[:20]))
        self.probe("posix", "(a|b)*$", text, {0: (0, 60000)})
        # A reference outside every repeat matches once, so any text will do.
        self.probe("posix", r"([a-z])\1", text + b"cc", {0: (60000, 60002)})
        self.probe("posix", r"([a-z]+)( \1)+", words[:-12] + b"two two two ", {0: (len(words)-12, len(words)-1)})
        self.probe("posix", r"^(a)(\1|b)*$", text[:8192], {0: (0, 8192)})
        # A longer search gets a stack of its own. This one needs 3.4 MB.
        def small_stack():
            resource.setrlimit(resource.RLIMIT_STACK, (1 << 20, 1 << 20))
        run = subprocess.run([self.apps["native"], "posix", r"^(a)(\1)*", "-", "0"], input=b"a" * 8200,
                             capture_output=True, timeout=30, preexec_fn=small_stack)
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, b"1\n0\n8200\n", b""))
        self.probe("posix", r"(['x])([^'x]|\1\1)*\1", b"= 'it''s'", {0: (2, 9)})

    def test_pcre_groups(self):
        self.cases("pcre")
        self.probe("pcre", "(a|ab)", b"ab", {0: (0, 1), 1: (0, 1)})
        self.probe("pcre", r"(?<=(X))(\w+)\1", "Xéx".encode(),
                   {0: (1, 4), 1: (0, 1), 2: (1, 3)}, fold=True)
        self.probe("pcre", "(ä)", "éÄ".encode(), {0: (2, 4), 1: (2, 4)}, start=1, fold=True)
        self.probe("pcre", r"A\K(B)", b"\0AB", {0: (2, 3), 1: (2, 3)})
        # Deep captures can exhaust PCRE2's default JIT stack. Retrying on
        # the interpreter must preserve both the match and its last group.
        self.probe("pcre", "^(a)+$", b"a" * 4096, {0: (0, 4096), 1: (4095, 4096)})
        for app in self.apps.values():
            result = subprocess.run([app, "pcre", "(", "-", "0"], input=b"", capture_output=True,
                                    timeout=5)
            self.assertEqual((result.returncode, result.stdout), (2, b""))
            self.assertIn(b"PCRE2", result.stderr)

    def test_pcre_jit_and_interpreter_agree(self):
        # PCRE2 releases differ on zero-width matches around malformed
        # UTF-8. Compare against this installation's interpreter.
        self.probe("pcre", "x", b"x", {0: (0, 1)})
        fallback = self.work / "interpreter"
        build(self.native_c, fallback, "-DSLOP_NO_PCRE2_JIT")
        for expr, data in (
            ("^", b"\x80abc"), ("$", b"a" * 63 + b"\xff"),
            (r"\B", b"\x80abc"), (r"(.+)", b"\xffok\xfe"),
            (r"(?<=(x))(\w+)", "xélan".encode()), ("(x)?$", b"a" * 513),
            # Both run out of steps at the first word.
            (r"^(?:\w+\s?)*$|(m|menu)(.)", ("é" + "x" * 60 + ". menu").encode()),
        ):
            with self.subTest(expr=expr):
                args = ["pcre", expr, "-", "0", "0", "1", "2"]
                slow = subprocess.check_output([fallback, *args], input=data, timeout=5)
                fast = subprocess.check_output([self.apps["native"], *args], input=data, timeout=5)
                self.assertEqual(fast, slow)
        # JIT and interpreted code can count steps differently. An explicit
        # limit must have exactly the same effect whether JIT is available.
        for name in ("DEPTH", "HEAP", "MATCH", "RECURSION"):
            with self.subTest(limit=name):
                args = ["pcre", f"(*LIMIT_{name}=1)^(a)+$", "-", "0", "0", "1"]
                outcomes = []
                for app in (fallback, self.apps["native"]):
                    got = subprocess.run([app, *args], input=b"aaa", capture_output=True,
                                         timeout=5)
                    outcomes.append((got.returncode, got.stdout, got.stderr))
                self.assertEqual(outcomes[0], outcomes[1])

    def test_pcre_search_that_runs_out_of_steps(self):
        # Trying every way to split a run of letters takes too many steps.
        # The start, end and groups must still follow Perl's rules.
        line = ("é" + "x" * 60 + ".").encode()
        menu = line + b" menu"
        for expr, text, start, offsets in (
            (r"^(\w+\s?)*$", line, 0, {0: None, 1: None}),
            (r"(\w+\s?)*$", line, 0, {0: (63, 63), 1: None}),
            (r"(?i)^(É?x+)+$", line[:-1] + "é".encode(), 0, {0: None, 1: None}),
            (r"(?m)^(\w+\s?)*$", line + b"\nab", 0, {0: (64, 66), 1: (64, 66)}),
            (r"^(\w+\s?)*$|(m|menu)", menu, 0, {0: (64, 65), 1: None, 2: (64, 65)}),
            (r"(\w+\s?)+[!]?$|(\.)", menu, 5, {0: (62, 63), 1: None, 2: (62, 63)}),
            (r"\B(\w+\s?)+;*(?!.)", menu, 3, {0: (65, 68), 1: (65, 68)}),
            (r"(\w+\s?)+\W$|(?<=\.)\s\b(m)(\w)*", menu, 0,
             {0: (63, 68), 1: None, 2: (64, 65), 3: (67, 68)}),
            # The x before ab is out of reach of PCRE2's own check of the text.
            (r"^(\w+\s?)*$|(?=c)(?:(?<=\bab)(c)|cd)", line + b" xabcd", 0,
             {0: (67, 69), 1: None, 2: None}),
        ):
            self.probe("pcre", expr, text, offsets, start)
        # The way out has no captures to compare, keeps the longest choice of
        # an atomic group, and refuses malformed text. A limit stays a limit.
        # Reading the rest of a long line from every start takes too long.
        for expr, text in (
            (r"^(\w+\s?)*\1$", menu), (r"^(\w+\s?)*$|(?>m|me)n", menu),
            (r"^(\w+\s?)*$|(?:m|me)?+n", menu), (r"^(\w+\s?)*$", menu + b"\xe9"),
            (r"(*LIMIT_MATCH=1000)^(\w+\s?)*$", menu),
            (r"(?=(?:\w+\s?)+$)", (b"x" * 20 + b" ") * 500 + b"."),
        ):
            for name, app in self.apps.items():
                with self.subTest(compiler=name, expr=expr, tail=text[-1:]):
                    got = subprocess.run([app, "pcre", expr, "-", "0", "0"], input=text,
                                         capture_output=True, timeout=5)
                    self.assertEqual((got.returncode, got.stdout, got.stderr),
                                     (2, b"", b"Slop runtime error: regex match failed\n"))

    def test_pcre_shared_patterns_and_private_worker_state(self):
        self.probe("pcre", "x", b"x", {0: (0, 1)})
        exe = self.work / "workers"
        build(br"""
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include <pthread.h>
#include "runtime.h"
#include "byte_search.h"
static Pattern single, many, slow;
static void *worker(void *arg) {
    uint8_t data[128];
    // All the threads find at once that this one takes too many steps.
    memset(data, 'x', sizeof data);
    data[100] = '.';
    if (sl_regex_capture_start(slow, (Bytes){data, 101}, 0, 1) != 100) abort();
    for (size_t i = 0; i < 500; ++i) {
        size_t pos = (i + *(const size_t *)arg) % 40;
        memset(data, '-', sizeof data);
        memset(data + pos, 'x', 70);
        Bytes s = {data, sizeof data};
        if (sl_regex_capture_start(single, s, 0, 1) != pos) abort();
        if (sl_regex_capture_end(many, s, 0, 70) != pos + 70) abort();
        data[pos] = '-';
        if (sl_regex_test(many, s)) abort();
        if (sl_regex_capture_start(single, s, 0, 1) != pos + 1) abort();
    }
    return NULL;
}
int main(int argc, char **argv) {
    (void)argv;
    uint8_t text[210];
    if (!sl_pcre_available()) abort();
    // An older library may lack this. The search then fails as it always did.
    if (argc > 1) slop_pcre.dfa_match = NULL;
    slow = sl_pcre_compile((Bytes){(const uint8_t *)"^(?:x+)+$|([.])", 15}, false);
    for (size_t i = 0; i < sizeof text; i += 3) memcpy(text + i, "(x)", 3);
    single = sl_pcre_compile((Bytes){text, 3}, false);
    many = sl_pcre_compile((Bytes){text, sizeof text}, false);
    pthread_t threads[4];
    size_t ids[] = {1, 11, 21, 31};
    if (argc > 1) worker(ids);
    for (size_t i = 0; i < 4; ++i)
        if (pthread_create(&threads[i], NULL, worker, ids + i)) abort();
    worker(ids);
    for (size_t i = 0; i < 4; ++i)
        if (pthread_join(threads[i], NULL)) abort();
    return 0;
}
""", exe)
        subprocess.run([exe], check=True, timeout=15)
        got = subprocess.run([exe, "old"], capture_output=True, timeout=15)
        self.assertEqual(got.returncode, 2)
        self.assertIn(b"regex match failed", got.stderr)

    def test_pcre_is_optional(self):
        for app in self.apps.values():
            probe = subprocess.run([app, "pcre", "x", "-", "0"], input=b"x",
                                   capture_output=True, timeout=5)
            expected = b"1\n" if probe.returncode == 0 else b"0\n"
            if probe.returncode:
                self.assertEqual(probe.stderr, b"Slop runtime error: PCRE2 unavailable\n")
            got = subprocess.check_output([app, "available"], input=b"", timeout=5)
            self.assertEqual(got, expected)
            got = subprocess.check_output([app, "available", "compile"], input=b"", timeout=5)
            self.assertEqual(got, b"1\n1\n" if expected == b"1\n" else b"0\n")
        exe = self.work / "posix-only"
        build(self.native_c, exe, "-DSLOP_NO_PCRE2")
        self.assertEqual(subprocess.check_output([exe, "available"], input=b"", timeout=5), b"0\n")
        got = subprocess.check_output([exe, "posix", "(a)", "-", "0", "1"], input=b"xa", timeout=5)
        self.assertEqual(got, b"1\n1\n2\n1\n2\n")
        failed = subprocess.run([exe, "pcre", "(a)", "-", "0"], input=b"a", capture_output=True,
                                timeout=5)
        self.assertEqual((failed.returncode, failed.stdout), (2, b""))
        self.assertIn(b"PCRE2 unavailable", failed.stderr)

    def test_wasi_keeps_posix_and_rejects_pcre(self):
        command = [ROOT / "build/slopc", "--target", "wasm32-wasi"]
        folded = b'fn main()->usize = if is_ascii("ab") then find_ascii_fold("ab",0,"B") else 0'
        code = subprocess.check_output(command, input=folded, timeout=5)
        self.assertIn(b"sl_find_ascii_fold", code)
        bad = subprocess.run(command, input=folded.replace(b'is_ascii("ab")', b'pcre_available()'),
                             capture_output=True, timeout=5)
        self.assertEqual((bad.returncode, bad.stdout), (1, b""))
        self.assertIn(b"wasm32-wasi", bad.stderr)
        source = b'fn main()->usize = regex_capture_start(regex_compile("(x)",false),"xy",0,1)'
        code = subprocess.check_output(command, input=source, timeout=5)
        self.assertIn(b"sl_regex_capture_start", code)
        failed = subprocess.run(command, input=source.replace(b"regex_compile", b"pcre_compile"),
                                capture_output=True, timeout=5)
        self.assertEqual((failed.returncode, failed.stdout), (1, b""))
        self.assertIn(b"wasm32-wasi", failed.stderr)

    def test_interning_and_reused_source_storage(self):
        # A program cannot observe Pattern pointers. Inspect identity here to
        # verify reuse across table growth without relying on timing or RSS.
        exe = self.work / "intern"
        build(br"""
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include "runtime.h"
#include "byte_search.h"
int main(void) {
    uint8_t bytes[32] = "(a)";
    Bytes key = {bytes, 3};
    Pattern a = sl_regex_compile(key, false);
    Pattern folded = sl_regex_compile(key, true);
    Bytes input = {bytes + 1, 1};
    if (!sl_regex_test(a, input)) return 1;
    bytes[1] = 'A';
    if (sl_regex_test(a, input) || !sl_regex_test(folded, input)) return 2;
    for (size_t i = 0; i < 1024; ++i) {
        int n = snprintf((char *)bytes, sizeof bytes, "item%zu", i);
        Bytes source = {bytes, (size_t)n};
        if (!sl_regex_test(sl_regex_compile(source, false), source)) return 3;
    }
    memcpy(bytes, "(a)", 3);
    if (a != sl_regex_compile(key, false) || folded != sl_regex_compile(key, true)) return 4;
    if (a == folded || sl_regex_capture_end(a, input, 0, 1) != 1) return 5;
    return 0;
}
""", exe)
        subprocess.run([exe], check=True, timeout=10)
