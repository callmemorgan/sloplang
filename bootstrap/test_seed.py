"""Focused checks of stage zero, independent of the self-hosted compiler."""

from pathlib import Path
import subprocess
import tempfile
import unittest

from bootstrap.parse import front_end_source
from bootstrap.seed import PARSER, SOURCE, emit_c


class SeedTests(unittest.TestCase):
    def test_receiver_requires_both_declarations(self):
        source = SOURCE.read_text()
        c = emit_c(PARSER.parse(source + """
fn implicit(self:usize)->usize = method()
fn override(self:usize)->usize = method(7)
fn method(self:usize)->usize = self
fn primitive(self:Bytes,b:u8)->Bool = contains(b)
"""))
        self.assertIn("sl_method(v_self)", c)
        self.assertIn("sl_method(((size_t)7))", c)
        self.assertIn("sl_contains(v_self, v_b)", c)
        for extra in [
            "fn plain(x:usize)->usize = x fn f(self:usize)->usize = plain()",
            "fn method(self:usize)->usize = self fn f(x:usize)->usize = method()",
            "fn f(self:usize)->Unit = print_num()",
            # Compiler builtins are inactive here. A same-named user function
            # without a receiver must not inherit one from the compiler mode.
            "fn tag(x:usize)->usize = x fn f(self:usize)->usize = tag()",
        ]:
            with self.subTest(extra=extra), self.assertRaisesRegex(ValueError, "wrong number"):
                emit_c(PARSER.parse(source + "\n" + extra))

    def test_exclusive_context(self):
        source = front_end_source()
        for params in ("mut p:Parser,in q:Parser", "in c:Compiler,mut p:Parser",
                       "mut c:Compiler,mut p:Parser", "mut c:Compiler,in d:Compiler"):
            with self.subTest(params=params), self.assertRaisesRegex(ValueError, "mutable context"):
                emit_c(PARSER.parse(source + f"\nfn bad({params})->Unit = ()"), parser=True)

    def test_eager_order_and_lazy_guards(self):
        # The scanner driver calls next_token once on empty stdin.
        source = """
type Token = Eof(usize)
fn tick(n:usize)->usize = { print_num(n) n }
fn pick(a b:usize)->usize = a+b
fn next_token(in src:[u8],i:usize)->Token = {
  for j in pick(tick(1),tick(2))..tick(3) {}
  let text = "xyz"
  print_line(text[tick(0)..tick(2)])
  if tick(4) < tick(5) then print_num(tick(6) + tick(7)) else ()
  if false && pick(tick(8),tick(9)) == 0 then print_num(10) else ()
  let mut n = 0
  while pick(tick(n),tick(20)) < 22 decreases 1-tick(n) {
    n = n+1
  }
  print_num(if true then 11 else pick(tick(12),tick(13)))
  Eof(i+src.len)
}
"""
        c = emit_c(PARSER.parse(source))
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "seed"
            for flag in ("-O0", "-O2"):
                with self.subTest(flag=flag):
                    subprocess.run(["cc", "-std=c11", flag, "-x", "c", "-", "-o", exe],
                                   input=c.encode(), check=True)
                    result = subprocess.run([exe], input=b"", capture_output=True,
                                            timeout=5, check=True)
                    self.assertEqual(result.stdout.splitlines(), [
                        b"1", b"2", b"3", b"0", b"2", b"xy", b"4", b"5", b"6", b"7", b"13",
                        b"0", b"20", b"0", b"1", b"20", b"1", b"2", b"20", b"11", b"Eof 0",
                    ])
