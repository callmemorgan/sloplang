"""Compile independent programs using a compiler built by Slop itself."""

from hashlib import sha256
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

from bootstrap.sources import compiler_source, previous_source


ROOT = Path(__file__).resolve().parent.parent


def build_native(source, exe):
    subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-O2", "-Ibootstrap",
                    "-x", "c", "-", "-o", exe], cwd=ROOT, input=source, check=True,
                   timeout=60)


SCANNER = """
type Token = Eof(usize)
fn next_token(src:Bytes,i:usize)->Token = Eof(i)
fn parse(mut self:Parser)->Unit = finish(mark(),"file")
"""


class ProgramChecks:
    """One corpus shared with the independent Python compiler benchmark."""

    def execute(self, program):
        compiled = self.compile(program)
        self.assertEqual(compiled.returncode, 0, compiled.stderr)
        exe = self.work / "program"
        build_native(compiled.stdout, exe)
        return subprocess.run([exe], cwd=self.work, env=self.env, capture_output=True, timeout=5)

    def test_compiler_sums_alongside_scanner_token(self):
        result = self.compile(SCANNER + """
type Form = Direct | Implicit
fn classify(f:Form)->Reply = match f { Direct => Empty, Implicit => Found("ok") }
type Reply = Found(Bytes) | Empty
fn compile(mut self:Compiler)->Unit = {
  match classify(Implicit) { Found(s) => write(s), Empty => () }
}
""", "--compiler")
        self.assertEqual(result.returncode, 0, result.stderr)
        compiler = self.work / "sums"
        build_native(result.stdout, compiler)
        self.assertEqual(subprocess.check_output([compiler], input=b"", timeout=5), b"ok")

    def test_compiler_rejects_invalid_sums(self):
        for extra in (
            "type Token = Other(usize)",
            "type Reply = Eof",
            "type Reply = set_receiver",
            "type Reply = Found(Token)",
            "type Reply = Found(usize,usize)",
            "type Reply = A | B\nfn f()->usize = match A { A => 1 }",
            "fn f(t:Token)->usize = match t { Eof(i) => i }",
        ):
            with self.subTest(extra=extra):
                result = self.compile(SCANNER + "fn compile(mut self:Compiler)->Unit = ()\n" + extra,
                                      "--compiler")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertRegex(result.stderr, rb"^compile \d+ \d+ .+")
                if extra.endswith("Found(usize,usize)"):
                    # The separate Python compiler runs these too, with words of its own.
                    self.assertRegex(result.stderr, rb"a case holds one value|at most one payload")
                self.assertEqual(result.stdout, b"")
                self.assertNotIn(b"Traceback", result.stderr)

    def test_call_form_boundaries(self):
        # Compile the *actual* classifier as an ordinary program, via both
        # implementations. The last cases also exercise a 32-bit size_t limit.
        from tools.focus import Program

        source = Program.load(compiler=self.slopc).context("call_form")
        result = self.execute(source + """
fn show(form:CallForm)->Unit = match form {
  FullArgs => print_num(0),
  InsertSelf => print_num(1),
  BadArity => print_num(2)
}
fn main()->Unit = {
  for expected in 0..33 {
    for given in 0..33 { show(call_form(expected,given)) }
  }
  show(call_form(4294967295,4294967295))
  show(call_form(4294967295,4294967294))
  show(call_form(0,4294967295))
}
""")
        expected = [0 if n == m else 1 if n == m+1 else 2 for n in range(33) for m in range(33)]
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(list(map(int, result.stdout.splitlines())), expected + [0, 1, 2])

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

    def test_runtime_assertion_keeps_its_check_and_message(self):
        good = self.execute('fn main()->Unit !{} = assert(true,"should stay silent")')
        self.assertEqual((good.returncode, good.stdout, good.stderr), (0, b"", b""))
        failed = self.execute('fn main()->Unit = assert(false,"request exceeds capacity")')
        self.assertEqual((failed.returncode, failed.stdout), (2, b""))
        self.assertEqual(failed.stderr, b"Slop runtime error: request exceeds capacity\n")
        bad = self.compile('fn main()->Unit = assert(1,"needs a Bool")')
        self.assertNotEqual(bad.returncode, 0)
        self.assertFalse(bad.stdout)

    def test_conditions_with_and_without_comparisons(self):
        result = self.execute("""
type Value = {n:usize}
fn read(v:Value)->usize = {
  print_num(v.n)
  v.n
}
fn main()->Unit = {
  let mut i = 0
  while i==0 decreases 1-i { i = i+1 }
  if i==1 then print_num(i) else ()
  if read(Value(2))==read(Value(3)) then print_num(0) else print_num(4)
  if "yes"!="no" then print_num(5) else ()
  let valid = true
  if valid then print_num(6) else ()
}
""")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b"1\n2\n3\n4\n5\n6\n")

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
            "fn main()->usize = 18446744073709551616",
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
type Choice = First(Item) | Last
type Item = Empty | Number(usize)
fn unwrap(c:Choice)->Item = match c { First(item) => item, Last => Empty }
fn next_item()->Item = {
  print_line("once")
  Number(5)
}
fn main()->Unit = {
  let mut total = 0
  match unwrap(First(next_item())) {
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
        first_c = (ROOT / "bootstrap/snapshot/slopc.c").read_bytes()
        build_native(first_c, seed)
        # Run the two native passes away from the checkout with no tools on PATH.
        cls.env = {**os.environ, "PATH": str(cls.work)}
        cls.source = compiler_source().encode()
        stage1 = subprocess.check_output([seed, "--compiler"], cwd=cls.work,
                                         env=cls.env, input=cls.source, timeout=30)
        build_native(stage1, cls.slopc)
        cls.live_c = subprocess.check_output([cls.slopc, "--compiler"], cwd=cls.work,
                                            env=cls.env, input=cls.source, timeout=30)

    def test_rebuild_is_stable(self):
        # An older seed can emit different C. Compare two live generations.
        stage2 = self.work / "stage2"
        build_native(self.live_c, stage2)
        rebuilt = subprocess.check_output([stage2, "--compiler"], cwd=self.work,
                                          env=self.env, input=self.source, timeout=30)
        self.assertEqual(rebuilt, self.live_c)

    def test_template_vector_survives_growth_and_failed_session_edits(self):
        # Use enough declarations to force multiple reallocations. The first
        # successful compilation keeps its table until the session closes.
        from bootstrap.test_recheck import frame

        self.assertIn(b"#define SLOP_HOST 1", self.live_c)
        self.assertIn(b"slop_vec_drop(&state->f_templates)", self.live_c)
        traced = self.work / "traced-templates"
        build_native(b"#define SLOP_VEC_TRACE\n" + self.live_c, traced)
        generics = "".join(f"fn keep{i}[T](x:T)->T = x\n" for i in range(97))
        src = (SCANNER + generics +
               'fn compile(mut self:Compiler)->Unit = write(keep96(keep48(keep0("ok"))))\n').encode()
        broken = src.replace(b'keep0("ok")', b"keep0(false)")
        good = self.compile(src, "--compiler")
        self.assertEqual(good.returncode, 0, good.stderr)

        def trace_session(rejections):
            session = self.compile(frame(src) + frame(broken) * rejections + frame(src),
                                   "--compiler", "--session", compiler=traced)
            self.assertEqual(session.returncode, 0, session.stderr)
            self.assertEqual(session.stdout.count(good.stdout), 2)
            self.assertEqual(session.stdout.count(b'"code":"argument_type"'), rejections)
            trace = session.stderr.splitlines()
            live = peak = 0
            for event in trace:
                self.assertIn(event, (b"vec alloc", b"vec free"))
                live += 1 if event == b"vec alloc" else -1
                self.assertGreaterEqual(live, 0)
                peak = max(peak, live)
            self.assertEqual(live, 0)
            return peak, trace.count(b"vec alloc")

        # Final balance alone would also pass if failed edits leaked their
        # tables until process exit. The peak must stay flat across retries.
        first, allocations = trace_session(1)
        repeated, more = trace_session(64)
        self.assertGreater(allocations, 3)
        self.assertGreater(more, allocations)
        self.assertEqual(first, repeated)

    def test_reusing_c_blocks_access_to_prior_function_bodies(self):
        # Stand in for a future compiler pass that mistakenly visits a
        # cached body. Its nodes have no current annotations to consult.
        probe = self.work / "sealed"
        build_native(b"#define main slopc_main\n" + self.live_c + b"""
#undef main
int main(int argc, char **argv) {
    ty_SyntaxNode node = {.f_sealed=true};
    Compiler c = {.f_nodes={.data=&node, .len=1, .cap=1}};
    switch (argv[1][0]) {
        case 'r': (void)sl_tag(&c,0); break;
        case 'n': sl_note_number(&c,0,4); break;
        case 't': sl_annotate(&c,0,sl_TBool()); break;
        case 'f': (void)sl_node_fact(&c,0); break;
        case 'w': sl_set_receiver(&c,0,false); break;
    }
    return 0;
}
""", probe)
        for action in ("read", "number", "type", "fact", "write"):
            with self.subTest(action=action):
                result = subprocess.run([probe, action], cwd=self.work, env=self.env,
                                        capture_output=True, timeout=5)
                self.assertEqual((result.returncode, result.stdout), (2, b""))
                self.assertIn(b"unexpected access to a reused function body", result.stderr)

    def test_legacy_python_seed_converges_with_native_snapshot(self):
        # Each bridge builds its own adapter and intermediate compiler.
        source = subprocess.check_output([sys.executable, "-m", "bootstrap.compiler", "--headers"],
                                         cwd=ROOT, timeout=30)
        self.assertIn(b'#include "compiler_runtime.h"', source)
        self.assertTrue(source.endswith(b"\n"))
        seed = self.work / "seed-headers"
        build_native(source, seed)
        standalone = self.work / "legacy-seed"
        build_native(subprocess.check_output([sys.executable, "-m", "bootstrap.compiler"],
                                             cwd=ROOT, timeout=30), standalone)
        def translate(binary):
            return subprocess.check_output([binary, "--compiler"], cwd=self.work,
                                           env=self.env, input=previous_source([binary]), timeout=30)

        prior = translate(seed)
        self.assertEqual(prior, translate(standalone))
        intermediate = self.work / "legacy-intermediate"
        build_native(prior, intermediate)
        full = self.compile(self.source, "--compiler", compiler=intermediate)
        self.assertEqual(full.returncode, 0, full.stderr)
        self.assertEqual(full.stdout, self.live_c)

    def test_primitive_signatures(self):
        from bootstrap.compiler import bridge_source
        from bootstrap.seed import TYPES
        from bootstrap.sources import (BUILTINS, COMPILER, COMPILER_SERVICES, CORE, CURSOR, HOST, HOST_RECEIVERS,
                                       NATIVE_ONLY, RECEIVERS, SYSTEM)
        from tools.focus import declarations

        expected = BUILTINS | CURSOR | COMPILER
        # The archived host accepts type names as bytes. The live Slop
        # tables carry resolved types and distinguish them from node roles.
        replaced = {"type_arg", "assign_type", "note", "type_of", "result_type",
                    "arg_type", "local_type", "push_local"}
        typed = {
            "type_argument": (["in Compiler", "usize", "usize"], "Type"),
            "set_type_arg": (["mut Compiler", "usize", "usize", "Type"], "Unit"),
            "annotate": (["mut Compiler", "usize", "Type"], "Unit"),
            "inferred_type": (["in Compiler", "usize"], "Type"),
            "return_type": (["in Compiler", "Bytes"], "Type"),
            "argument_type": (["in Compiler", "Bytes", "usize"], "Type"),
            "binding_type": (["in Compiler", "Bytes"], "Type"),
            "bind_local": (["mut Compiler", "Bytes", "Type", "Bool"], "Unit"),
            "node_kind": (["in Compiler", "usize"], "NodeKind"),
            "node_fact": (["in Compiler", "usize"], "NodeFact"),
            "set_fact": (["mut Compiler", "usize", "NodeFact"], "Unit"),
            "declare_function": (["mut Compiler", "Bytes", "Type", "Bool"], "Unit"),
            "add_parameter": (["mut Compiler", "Type"], "Unit"),
        }
        self.assertTrue(replaced <= COMPILER.keys())
        live = {k: v for k, v in expected.items() if k not in replaced} | COMPILER_SERVICES | HOST | typed
        for source, routine in ((bridge_source().encode(), "prelude"), (self.source, "prelude"),
                                (self.source, "host_services"), (self.source, "core_services"),
                                (self.source, "library_services")):
            tree = declarations(self.slopc, source)
            prelude = next(fn for fn in tree if fn.children[0].text(source) == routine)
            stack = [prelude]
            found, receivers = {}, set()
            while stack:
                node = stack.pop()
                stack.extend(node.children)
                if node.kind == "call" and node.children[0].text(source) in (
                        "provide", "service", "native", "library_native", "library_service"):
                    call = node.children[0].text(source)
                    result, args, names = (json.loads(n.text(source)) for n in node.children[-3:])
                    for name in names.split():
                        if call in ("library_native", "library_service"):
                            self.assertEqual(routine, "library_services")
                            self.assertEqual(call == "library_service", name == "history_stamp")
                            self.assertEqual(json.loads(node.children[1].text(source)),
                                             "history" if name == "history_stamp" else
                                             "workers" if name.startswith("crew_") else
                                             "inspect" if name.startswith("inspect_") else
                                             "fs" if name.startswith("file_") else "process")
                        else:
                            self.assertEqual(call != "provide", source == self.source and name in (BUILTINS | CORE))
                        self.assertNotIn(name, found)
                        if args.startswith("self "):
                            receivers.add(name)
                        found[name] = (args.removeprefix("self ").split(",") if args else [], result)
            # The pinned bridge predates the system library. It only has to
            # understand the primitives used by the compiler sources.
            if routine == "library_services":
                self.assertEqual(found, NATIVE_ONLY)
                self.assertTrue(found.keys().isdisjoint(BUILTINS))
                self.assertFalse(receivers)
            elif routine == "core_services":
                self.assertEqual(found, CORE)
                self.assertFalse(receivers)
            elif routine == "host_services":
                self.assertEqual(found, HOST)
                self.assertEqual(receivers, HOST_RECEIVERS.intersection(HOST))
                slop_names = {item.children[0].text(source) for item in tree if item.kind == "function"}
                self.assertFalse(slop_names.intersection(HOST))
                self.assertFalse(slop_names.intersection(replaced))
                self.assertFalse((COMPILER.keys() - replaced | CURSOR.keys() | typed.keys()) - slop_names)
            else:
                surface = (expected | COMPILER_SERVICES if source == self.source else
                           {k: v for k, v in expected.items() if k not in SYSTEM})
                self.assertEqual(found, surface)
                self.assertEqual(receivers, RECEIVERS)

        # Check exact C function types, including constness. Ordinary calls
        # could silently convert a Bool to a usize, for instance.
        assertions = []
        c_types = TYPES | {"0Vusize": "SlopVec", "u32": "uint32_t", "u64": "uint64_t", "FileSink": "FileSink"}
        c_types.update({t: "ty_" + t for t in ("SourceRead", "NodeKind", "NodeFact", "Type")})
        # Only 64-bit Linux can save its state, and only a build that asks for it.
        saving = []
        if sys.platform == "linux" and sys.maxsize > 1 << 32:
            saving = ['-DSLOP_SAVED_STATE="STATE"', "-DSLOP_HEAP_WORDS=1048576", "-DSLOP_NUMBERED_KEYS", "-DSLOP_KEY_BASE=((uintptr_t)1<<42)"]
        for name, (params, result) in (live | {"0N_" + k: v for k, v in NATIVE_ONLY.items()}).items():
            if name.startswith("state_") and not saving:
                continue
            args = ", ".join(c_types[t] for t in params) or "void"
            assertions.append(f'_Static_assert(_Generic(&sl_{name}, {c_types[result]} (*)({args}): 1, '
                              f'default: 0), "{name}");')
        # Use an ordinary compile. Some C drivers expect a physical output
        # even with -fsyntax-only on a translation unit read from stdin.
        subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-Ibootstrap", *saving, "-x", "c",
                        "-c", "-", "-o", self.work / "signatures.o"], cwd=ROOT, check=True, timeout=30,
                       input=self.live_c + ("\n" + "\n".join(assertions) + "\n").encode())

    def test_new_call_form_requires_checker_coverage(self):
        changed = self.source.replace(b"| BadArity", b"| BadArity | Extra", 1)
        self.assertNotEqual(changed, self.source)
        result = self.compile(changed, "--compiler")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(b"non-exhaustive match", result.stderr)
        self.assertFalse(result.stdout)

    def test_compiler_rejects_swapped_identities(self):
        from tools.focus import Diagnostic, Program, replace_once

        program = Program.load(compiler=self.slopc)
        for fn, before, after, expected, actual in [
            ("check_call", "ChildIndex(i+1)", "ByteOffset(i+1)", "ChildIndex", "ByteOffset"),
            ("call_site", "child_at(node,", "child_at(ByteOffset(0),", "NodeId", "ByteOffset"),
            ("source_span", "FileId(module_of", "ByteOffset(module_of", "FileId", "ByteOffset"),
            ("source_span", "ByteOffset(source_start", "NodeId(source_start", "ByteOffset", "NodeId"),
            ("collect_templates", "ids.push(NodeId(d))", "ids.push(ChildIndex(d))", "NodeId", "ChildIndex"),
        ]:
            with self.subTest(fn=fn, before=before):
                changed = replace_once(program.body(fn), [before, after])
                with self.assertRaises(Diagnostic) as failure:
                    program.check(fn, changed, program.revision(fn))
                d = failure.exception.fields
                self.assertEqual((d["function"], d["expected"], d["actual"]), (fn, expected, actual))
                self.assertEqual(d["code"], "argument_type")

    def test_tree_height_limit(self):
        # A flat sum builds a left-associated tree. The function and file
        # wrapper bring 509 terms to the runtime's height limit of 512.
        source = "fn main()->usize = " + "+".join(["1"] * 509)
        accepted = self.compile(source)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        rejected = self.compile(source + "+1")
        self.assertEqual(rejected.returncode, 1)
        self.assertIn(b"tree depth", rejected.stderr)
        self.assertFalse(rejected.stdout)

    def test_emitter_requires_checked_call_decision(self):
        # If the checker forgets to annotate a call, the emitter must never
        # reconstruct the decision from argument counts or silently default it.
        changed = self.source.replace(b"set_receiver(id,skip==1)", b"()", 1)
        self.assertNotEqual(changed, self.source)
        result = self.compile(changed, "--compiler")
        self.assertEqual(result.returncode, 0, result.stderr)
        exe = self.work / "missing-annotation"
        build_native(result.stdout, exe)
        result = self.compile("fn main()->Unit = print_num(123)", compiler=exe)
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"unchecked call", result.stderr)
        self.assertFalse(result.stdout)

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

    def native_tree(self, name):
        work = self.work / name
        shutil.copytree(ROOT / "compiler", work / "compiler")
        shutil.copy(ROOT / "Makefile", work)
        shutil.copytree(ROOT / "bootstrap/snapshot", work / "bootstrap/snapshot")
        for pattern in ("*.c", "*.h"):
            for path in (ROOT / "bootstrap").glob(pattern):
                shutil.copy(path, work / "bootstrap")
        return work

    @staticmethod
    def rebuild_tree(work, compiler):
        # Like the cold-start tests, compare C across temporary stages without
        # optimizing every copy. The reference compiler and make check use -O2.
        env = os.environ.copy()
        env.setdefault("CFLAGS", "-O0")
        return subprocess.run(["make", "selfhost", "PYTHON=/not-installed", f"SLOPC={compiler}"],
                              cwd=work, env=env, capture_output=True, timeout=90, check=False)

    @unittest.skipUnless(shutil.which("patch"), "patch is needed to recover the previous compiler source")
    def test_native_upgrade_from_previous_compiler(self):
        # Reconstruct the published d2a9950 compiler from the frozen bridge
        # without Git, a network, or a stored executable.
        work = self.native_tree("upgrade")
        bridge = work / "bootstrap/bridge"
        shutil.copytree(ROOT / "bootstrap/bridge", bridge)
        frozen = bridge / "v4.slop"
        previous = work / "previous.slop"
        shutil.copy(frozen, previous)
        subprocess.run(["patch", "-s", "-R", previous], input=(bridge / "v4.patch").read_bytes(),
                       cwd=work, check=True, timeout=10)
        source = previous.read_bytes()
        self.assertEqual(sha256(source).hexdigest(),
                         "d93a657a31931d485ffee9dbaabaacd140f36debd1e29a181e757a72091f7807")
        build = work / "build"
        build.mkdir()
        installed = build / "slopc"
        old = self.compile(source, "--compiler")
        self.assertEqual(old.returncode, 0, old.stderr)
        build_native(old.stdout, installed)
        rejected = self.compile(self.source, "--compiler", compiler=installed)
        self.assertEqual(rejected.returncode, 1)
        # The first unsupported token is now the scanner's public export.
        self.assertIn(b"fn or type", rejected.stderr)

        before = installed.read_bytes()
        snapshot = work / "bootstrap/snapshot/slopc.c"
        original = snapshot.read_bytes()
        snapshot.write_bytes(original + b"// damaged\n")
        damaged = self.rebuild_tree(work, "build/slopc")
        self.assertNotEqual(damaged.returncode, 0)
        self.assertIn(b"checksum mismatch", damaged.stderr)
        self.assertFalse((build / "seed").exists())
        self.assertEqual(installed.read_bytes(), before)
        snapshot.write_bytes(original)
        # An interrupted earlier installation can leave a non-executable file.
        (build / "slopc.tmp").touch(mode=0o644)
        upgraded = self.rebuild_tree(work, "build/slopc")
        self.assertEqual(upgraded.returncode, 0, upgraded.stderr)
        self.assertTrue(os.access(installed, os.X_OK))
        self.assertTrue((build / "seed").is_file())
        self.assertEqual((build / "stage3.c").read_bytes(), self.live_c)

        # A live compiler error must neither retry with the seed nor
        # overwrite the known-good binary.
        before = installed.read_bytes()
        with (work / "compiler/check.slop").open("a") as out:
            out.write("\ntype CallForm = Duplicate\n")
        failed = self.rebuild_tree(work, "build/slopc")
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn(b"duplicate type", failed.stderr)
        self.assertNotIn(b"Upgrading", failed.stdout)
        self.assertEqual(installed.read_bytes(), before)

    def test_rebuild_after_emitter_change_without_python_source(self):
        # The previous compiler's C can legitimately differ from its successor's.
        # Only compare code emitted by builds that incorporate the new backend.
        work = self.native_tree("native-only")
        emitter = work / "compiler/emit.slop"
        marker = "/* changed Slop backend */"
        emitter.write_text(emitter.read_text().replace("#define SL_BYTES", marker + "#define SL_BYTES", 1))
        rebuilt = self.rebuild_tree(work, self.slopc)
        self.assertEqual(rebuilt.returncode, 0, rebuilt.stderr)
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

    def test_native_upgrade_without_diagnostic_primitive(self):
        # Reproduce the de60cbf capability boundary with a compiler that
        # already handles extra unions but lacks the new prelude entry.
        from bootstrap.compiler import BRIDGE, bridge_source

        work = self.native_tree("before-problem")
        shutil.copytree(BRIDGE.parent, work / "bootstrap/bridge")
        source = b"".join(line for line in bridge_source().encode().splitlines(keepends=True)
                          if b',"problem")' not in line)
        previous = self.compile(source, "--compiler")
        self.assertEqual(previous.returncode, 0, previous.stderr)
        exe = work / "old"
        build_native(previous.stdout, exe)
        rejected = self.compile(previous_source([exe]), "--compiler", compiler=exe)
        self.assertEqual(rejected.returncode, 1)
        self.assertIn(b"unknown function", rejected.stderr)
        upgraded = self.rebuild_tree(work, exe)
        self.assertEqual(upgraded.returncode, 0, upgraded.stderr)
        self.assertTrue((work / "build/seed").is_file())
        self.assertEqual((work / "build/stage3.c").read_bytes(), self.live_c)

    def compile(self, program, *options, compiler=None):
        source = program.encode() if isinstance(program, str) else program
        return subprocess.run([compiler or self.slopc, *options], cwd=self.work, env=self.env,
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
        self.assertIn(b"expected a name here, found the reserved keyword newkeyword", failure.stderr)
        self.assertEqual(failure.stdout, b"")


if __name__ == "__main__":
    unittest.main()
