"""Compile independent programs using a compiler built by Slop itself."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from bootstrap.compiler import compiler_source


ROOT = Path(__file__).resolve().parent.parent


def build_native(source, exe):
    subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-O2", "-Ibootstrap",
                    "-x", "c", "-", "-o", exe], cwd=ROOT, input=source, check=True,
                   timeout=60)


class ProgramChecks:
    """One corpus shared with the independent Python compiler benchmark."""

    def execute(self, program):
        compiled = self.compile(program)
        self.assertEqual(compiled.returncode, 0, compiled.stderr)
        exe = self.work / "program"
        build_native(compiled.stdout, exe)
        return subprocess.run([exe], cwd=self.work, env=self.env, capture_output=True, timeout=5)

    def test_forward_calls_loops_and_arithmetic(self):
        result = self.execute("""
fn main()->Unit = {
  print_num(sum_squares(5))
  print_num(combine(4,7))
}
fn sum_squares(n:usize)->usize = {
  let mut total = 0
  let mut i = 0
  while i < n decreases n-i {
    let step = i+1
    total = total+step*step
    i = step
  }
  total
}
fn combine(a b:usize)->usize = a+b*10/3%8
""")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b"55\n11\n")

    def test_bytes_escapes_and_c_trigraphs(self):
        result = self.execute(r'''
fn main()->Unit = {
  let text = "x🐉y"
  print_line(text[1..5])
  print_line("quote \" slash \\ tab\tnewline\n??/")
  print_num(text.len)
}
''')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, '🐉\nquote " slash \\ tab\tnewline\n??/\n6\n'.encode())

    def test_decimal_literals(self):
        result = self.execute("""
fn pick(ch:u8)->u8 = if 97 == ch then 255 else 0
fn main()->Unit = {
  print_num(008)
  print_num(4294967295)
  print_num(widen(pick(97)))
}
""")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b"8\n4294967295\n255\n")

    def test_branch_scope_and_short_circuit(self):
        result = self.execute("""
fn main()->usize = {
  let mut x = 0
  if empty("") then {
    let tmp = 30
    x = tmp
  } else ()
  let tmp = 7
  x+tmp
}
fn empty(in s:[u8])->Bool = s.len == 0 || s[0] == 0
""")
        self.assertEqual(result.returncode, 37, result.stderr)

    def test_invalid_input_has_no_partial_c(self):
        for program in [
            "fn main()->usize = (1+",
            "fn main()->Unit = print_line(@)",
            "fn main()->usize = 1\nfn bad()->usize = missing",
            "fn other()->usize = 0",
            "fn main(x:usize)->usize = x",
            "fn main()->usize = 0\nfn main()->usize = 1",
            "fn main()->usize = 0\nfn mul(x:usize)->usize = x",
            "fn main()->usize = true",
            "fn main()->usize = 4294967296",
            "fn main()->Unit = print_num(widen(256))",
            "fn main()->usize = if 1 then 2 else 3",
            "fn main()->usize = if true then 1 else false",
            "fn main()->usize = { let x = 0\nx = 1\nx }",
            "fn main()->usize = { let mut x = 0\nx = true\nx }",
            "fn main()->usize = { let x = 0\nlet x = 1\nx }",
            "fn main()->usize = { if true then { let x = 1 } else ()\nx }",
            "fn main()->Unit = print_num(true)",
            "fn main()->Unit = print_num(1,2)",
            "fn main()->usize = unknown(1)",
            "fn main()->usize ensures out == 5 = 0",
            "fn main()->usize = 1\nfn bad(mut p:Parser)->Unit = ()",
        ]:
            with self.subTest(program=program):
                result = self.compile(program)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertRegex(result.stderr, rb"^(syntax|lexical|compile) \d+ \d+ .+")
                self.assertEqual(result.stdout, b"")

    def test_left_to_right_evaluation(self):
        result = self.execute("""
fn tick(x:usize)->usize = {
  print_num(x)
  x
}
fn pair(x y:usize)->usize = x*10+y
fn main()->Unit = {
  print_num(tick(1)+tick(2))
  print_num(pair(tick(3),tick(4)))
  let s = "abc"
  print_line(s[tick(0)..tick(2)])
  if true || tick(9)+tick(8) > 0 then print_line("ok") else ()
}
""")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b"1\n2\n3\n3\n4\n34\n0\n2\nab\nok\n")

    def test_receiver_supplies_only_an_omitted_first_argument(self):
        result = self.execute("""
fn pair(self b:usize)->usize = self*10+b
fn digit(self:usize)->usize = pair(5)+pair(1,2)
fn echo(in self:[u8])->Unit = display()
fn display(self:Bytes)->Unit = print_line(self)
fn main()->Unit = {
  print_num(digit(4))
  echo("Slop")
}
""")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b"57\nSlop\n")

    def test_overlapping_matches(self):
        result = self.execute((ROOT / "examples/overlap.slop").read_bytes())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b"2\n")

    def test_range_orders_and_snapshots_bounds(self):
        result = self.execute("""
fn trace(n:usize)->usize = {
  print_num(n)
  n
}
fn main()->Unit = {
  let mut end = 4
  for i in trace(2)..trace(end) {
    end = 0
    for j in 0..2 { print_num(i*10+j) }
  }
  for i in 0..0 { print_num(100) }
  for i in 3..1 { print_num(200) }
  for i in 1..2 {}
  let i = 42
  print_num(i)
}
""")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b"2\n4\n20\n21\n30\n31\n42\n")

    def test_bad_receivers_and_range_scopes(self):
        for decl in [
            "fn f(x self:usize)->Unit = ()",
            "fn f()->Unit = { let self = 1 }",
            "fn f(x:usize)->Unit = print_num()",
            "fn f(self:usize)->Unit = print_num()",
            "fn pair(a b:usize)->usize = a*10+b\nfn f(self:usize)->usize = pair(5)",
            "fn pair(self b:usize)->usize = self*10+b\nfn f(x:usize)->usize = pair(5)",
            "fn pair(self b:usize)->usize = self*10+b\nfn f(self:Bool)->usize = pair(5)",
            "fn f(self:Bool)->Unit = print_num()",
            "fn f(self:usize)->usize = mul()",
            "fn f(self:usize)->usize = mul(true)",
            "fn f(self:usize)->Unit = print_line(false)",
            "fn f()->Unit = { for self in 0..1 {} }",
            "fn f()->Unit = { for i in 0..3 { i = 4 } }",
            "fn f(n:usize)->Unit = { for n in 0..n {} }",
            "fn f()->Unit = { for i in 0..1 {}\n print_num(i) }",
            "fn f()->Unit = { for i in 0..i {} }",
            "fn f()->Unit = { for i in true..1 {} }",
            "fn f()->Unit = { for i in 0..false {} }",
        ]:
            with self.subTest(decl=decl):
                result = self.compile(decl + "\nfn main()->Unit = ()")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertFalse(result.stdout)
                self.assertIn(b"compile ", result.stderr)

    def test_forward_sum_declaration_and_constructors(self):
        result = self.execute("""
fn score(r:Reply)->usize = match r {
  Pending => 0,
  Error(e) => e.len,
  Ok(n) => { let bonus = 1
             n+bonus }
}
fn main()->Unit = {
  let mut r = Pending
  print_num(score(r))
  r = reply(41)
  print_num(score(r))
  r = Error("oops")
  print_num(score(r))
  print_num(score(Pending()))
  let Pending = 7
  print_num(Pending)
}
type Reply = Ok(usize) | Error(Bytes) | Pending
fn reply(n:usize)->Reply = Ok(n)
""")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b"0\n42\n4\n0\n7\n")

    def test_nested_match_tail_and_payload_types(self):
        result = self.execute("""
type Value = Byte(u8) | Flag(Bool)
type Offset = Add(usize) | Skip
fn convert(v:Value, offset:Offset)->usize = {
  match v {
    Byte(x) => match offset { Add(n) => widen(x)+n, Skip => widen(x) },
    Flag(x) => if x then 1 else 0
  }
}
fn main()->Unit = {
  print_num(convert(Byte(255),Add(2)))
  print_num(convert(Byte(17),Skip))
  print_num(convert(Flag(true),Skip))
  print_num(convert(Flag(false),Add(9)))
}
""")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b"257\n17\n1\n0\n")

    def test_match_statement_evaluates_once_and_scopes_binders(self):
        result = self.execute("""
type Item = Empty | Number(usize)
fn next_item()->Item = {
  print_line("once")
  Number(5)
}
fn main()->Unit = {
  let mut total = 0
  match next_item() {
    Empty => print_line("unexpected"),
    Number(n) => {
      match Number(2) {
        Number(m) => { total = n+m },
        Empty => ()
      }
      print_num(n)
    }
  }
  let n = 10
  print_num(total+n)
}
""")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b"once\n5\n17\n")

    def test_invalid_sums_and_matches_have_no_partial_c(self):
        prefix = """type Item = Number(usize) | Empty
type Other = Count(usize) | Missing
fn main()->Unit = ()
"""
        for decl in [
            "type Item = First | Last",
            "type Bad = First | First",
            "type Bad = Empty | Last",
            "type Bad = First(Unknown) | Last",
            "type Bad = First(Item) | Last",
            "type Bad = First(usize,Bool) | Last",
            "fn Number(n:usize)->usize = n",
            "fn f()->Item = Number()",
            "fn f()->Item = Number(1,2)",
            "fn f()->Item = Number(true)",
            "type Small = Byte(u8) | None\nfn f()->Small = Byte(256)",
            "fn f()->Item = Empty(1)",
            "fn f()->Item = Missing",
            "fn f()->Unit = { let mut x = Empty\nx = Count(1) }",
            "fn f()->usize = match 1 { Number(n) => n, Empty => 0 }",
            "fn f(x:Item)->usize = match x { Number(n) => n }",
            "fn f(x:Item)->usize = match x { Empty => 0, Empty => 1 }",
            "fn f(x:Item)->usize = match x { Number(n) => n, Missing => 0 }",
            "fn f(x:Item)->usize = match x { Number(n) => n, _ => 0 }",
            "fn f(x:Item)->usize = match x { Number => 1, Empty => 0 }",
            "fn f(x:Item)->usize = match x { Number(n) => n, Empty(m) => 0 }",
            "fn f(x:Item)->usize = match x { Number(x) => x, Empty => 0 }",
            "fn f(x:Item)->usize = match x { Number(n) => n, Empty => n }",
            "fn f(x:Item)->usize = match x { Number(n) => n, Empty => false }",
            "fn f(x:Item)->Bool = match x { Number(n) => n, Empty => 0 }",
            "fn f(x:Item)->Unit = match x { Number(n) => { n = 1 }, Empty => () }",
            "fn f(x:Item)->Unit = { match x { Number(n) => n, Empty => 0 }\n() }",
            "fn f(x:Item)->Unit = { match x { Number(n) => (), Empty => () }\nprint_num(n) }",
        ]:
            with self.subTest(decl=decl):
                result = self.compile(prefix + decl)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertTrue(result.stderr.strip())
                self.assertEqual(result.stdout, b"")

    def test_invalid_utf8_in_strings_and_comments(self):
        for source in [b'fn main()->Unit = print_line("\xff")', b'fn main()->usize = 0 // \xc0\x80']:
            with self.subTest(source=source):
                result = self.compile(source)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(b"UTF-8", result.stderr)
                self.assertEqual(result.stdout, b"")

    def test_runtime_checks(self):
        for expr in ["0-1", "1/0", "1%0", "{ let s = \"\"\nif s[0] == 1 then 1 else 0 }",
                     "{ let mut i = 1\nwhile i > 0 decreases i { i = i }\ni }"]:
            with self.subTest(expr=expr):
                result = self.execute("fn main()->usize = " + expr)
                self.assertGreater(result.returncode, 0)
                self.assertTrue(result.stderr.strip())


class CompilerTests(ProgramChecks, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        seed = cls.work / "seed"
        cls.slopc = cls.work / "slopc"
        first_c = subprocess.check_output([sys.executable, "-m", "bootstrap.compiler"],
                                          cwd=ROOT, timeout=30)
        build_native(first_c, seed)
        # Run the two native passes away from the checkout with no tools on PATH.
        cls.env = {**os.environ, "PATH": str(cls.work)}
        cls.source = compiler_source().encode()
        cls.native_c = subprocess.check_output([seed, "--compiler"], cwd=cls.work,
                                               env=cls.env, input=cls.source, timeout=30)
        build_native(cls.native_c, cls.slopc)

    def test_rebuild_is_stable(self):
        rebuilt = subprocess.check_output([self.slopc, "--compiler"], cwd=self.work,
                                          env=self.env, input=self.source, timeout=30)
        self.assertEqual(rebuilt, self.native_c)

    def test_shared_self_cannot_write(self):
        for helper in [
            b"fn bad(in self:Parser)->Unit = advance()",
            b'fn bad(in self:Compiler)->Unit = write("x")',
        ]:
            result = subprocess.run([self.slopc, "--compiler"], input=self.source + b"\n" + helper,
                                    capture_output=True, timeout=10, cwd=self.work, env=self.env)
            self.assertEqual(result.returncode, 1)
            self.assertIn(b"receiver type mismatch", result.stderr)
            self.assertFalse(result.stdout)

    def test_implicit_self_cannot_alias_a_mutable_context(self):
        for params in ("mut self:Parser,in p:Parser", "in self:Parser,mut p:Parser"):
            helper = f"\nfn alias({params})->Unit = ()\nfn call(mut self:Parser)->Unit = alias(self)"
            result = subprocess.run([self.slopc, "--compiler"], input=self.source + helper.encode(),
                                    capture_output=True, timeout=10, cwd=self.work, env=self.env)
            self.assertEqual(result.returncode, 1)
            self.assertIn(b"single mutable context", result.stderr)
            self.assertFalse(result.stdout)

    def test_rebuild_after_emitter_change_without_python_source(self):
        # The previous compiler's C can legitimately differ from its successor's.
        # Only compare code emitted by builds that incorporate the new backend.
        work = self.work / "native-only"
        shutil.copytree(ROOT / "compiler", work / "compiler")
        shutil.copy(ROOT / "Makefile", work)
        (work / "bootstrap").mkdir()
        for pattern in ("*.c", "*.h"):
            for path in (ROOT / "bootstrap").glob(pattern):
                shutil.copy(path, work / "bootstrap")
        emitter = work / "compiler/emit.slop"
        marker = "/* changed Slop backend */"
        emitter.write_text(emitter.read_text().replace("#define SL_BYTES", marker + "#define SL_BYTES", 1))
        subprocess.run(["make", "selfhost", f"SLOPC={self.slopc}", "PYTHON=/not-installed"],
                       cwd=work, check=True, stdout=subprocess.PIPE, timeout=90)
        build = work / "build"
        # The candidate contains the marker inside a string literal. Only
        # its output actually starts the macro definition with the marker.
        prefix = ("\n" + marker + "#define SL_BYTES").encode()
        self.assertNotIn(prefix, (build / "candidate.c").read_bytes())
        self.assertIn(prefix, (build / "stage2.c").read_bytes())
        self.assertEqual((build / "stage2.c").read_bytes(), (build / "stage3.c").read_bytes())
        edited = self.compile("fn main()->Unit = ()", compiler=build / "slopc")
        self.assertEqual(edited.returncode, 0, edited.stderr)
        self.assertIn(prefix, edited.stdout)

    def compile(self, program, *, compiler=None):
        source = program.encode() if isinstance(program, str) else program
        return subprocess.run([compiler or self.slopc], cwd=self.work, env=self.env,
                              input=source, capture_output=True, timeout=10)

    def test_rebuilt_compiler_picks_up_source_changes(self):
        # Reserve a new word in a private copy of the Slop tokenizer. Only
        # the compiler rebuilt from this copy should reject it as a local.
        program = "fn main()->usize = { let newkeyword = 0\nnewkeyword }"
        self.assertEqual(self.compile(program).returncode, 0)
        edited = self.source.replace(b'"pub"', b'"newkeyword"', 1)
        self.assertNotEqual(edited, self.source)
        changed_c = subprocess.check_output([self.slopc, "--compiler"], cwd=self.work,
                                            env=self.env, input=edited, timeout=30)
        changed = self.work / "edited-slopc"
        build_native(changed_c, changed)
        failure = self.compile(program, compiler=changed)
        self.assertEqual(failure.returncode, 1)
        self.assertIn(b"identifier", failure.stderr)
        self.assertEqual(failure.stdout, b"")


if __name__ == "__main__":
    unittest.main()
