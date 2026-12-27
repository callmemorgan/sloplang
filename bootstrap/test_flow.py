"""Exercise loop measures and early exits in both Slop compilers, including jumps across match arms."""

from itertools import product
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from bootstrap.program_test import PYTHON_COMPILER, ROOT
from bootstrap.sources import compiler_path
from bootstrap.test_compiler import SCANNER, build_native


class FlowChecks:
    def compile(self, source, *flags):
        return subprocess.run([*self.compiler, *flags], input=source.encode(),
                              capture_output=True, timeout=10)

    def execute(self, source, *, status=0):
        compiled = self.compile(source)
        self.assertEqual(compiled.returncode, 0, compiled.stderr)
        self.assertEqual(compiled.stderr, b"")
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "flow"
            build_native(compiled.stdout, exe)
            result = subprocess.run([exe], input=b"", capture_output=True, timeout=5)
        self.assertEqual(result.returncode, status, result.stderr)
        if not status:
            self.assertEqual(result.stderr, b"")
        return result

    def reject(self, source, *flags):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse(result.stdout)
        self.assertRegex(result.stderr, rb"^(syntax|compile) \d+ \d+ .+")

    def test_return_preserves_order_and_skips_tail(self):
        result = self.execute("""
fn tick(n:usize)->usize = {
  print_num(n)
  n
}
fn pack(a b:usize)->usize = a*10+b
fn choose(early:Bool)->usize = {
  if early then { return pack(tick(1),tick(2)) } else ()
  return tick(3)
}
fn notify(skip:Bool)->Unit = {
  if skip then { return () } else ()
  print_num(4)
}
fn main()->Unit = {
  print_num(choose(true))
  print_num(choose(false))
  notify(true)
  notify(false)
}
""")
        self.assertEqual(result.stdout, b"1\n2\n12\n3\n3\n4\n")

    def test_return_from_statement_and_tail_matches(self):
        # A return inside a statement arm still targets the enclosing function.
        result = self.execute("""
type Reply = Found(usize) | Missing
type Count = {value:usize}
fn size(r:Reply)->Count = {
  match r {
    Found(n) => { return Count(n) },
    Missing => ()
  }
  Count(0)
}
fn byte(r:Reply)->u8 = match r {
  Found(n) => { return 255 },
  Missing => 0
}
fn main()->usize = {
  print_num(size(Found(42)).value)
  print_num(size(Missing).value)
  print_num(widen(byte(Found(7))))
  return 259
}
""", status=3)
        self.assertEqual(result.stderr, b"")
        self.assertEqual(result.stdout, b"42\n0\n255\n")

    def test_return_operand_has_its_own_block_scope(self):
        # Even unreachable statements are checked. Reuse of a name after
        # the block must work without emitting duplicate C declarations.
        result = self.execute("""
fn answer()->usize = {
  return {
    let n = 42
    n
  }
  let n = 99
  n
}
fn show(ok:Bool)->Unit = {
  return if ok then print_num(answer()) else ()
}
fn main()->Unit = {
  show(true)
  show(false)
}
""")
        self.assertEqual(result.stdout, b"42\n")
        self.reject("fn main()->usize = { return { let n=7\nn }\nn }")

    def test_match_jumps_target_the_nearest_loop(self):
        # In C, a plain break here would exit only the switch.
        result = self.execute("""
type Action = Skip | Stop | Keep(usize)
fn action(i:usize)->Action = if i==1 then Skip else if i==3 then Stop else Keep(i)
fn bound(n:usize)->usize = {
  print_num(n)
  n
}
fn main()->Unit = {
  for row in 0..2 {
    for i in bound(0)..bound(5) {
      match action(i) {
        Skip => { continue },
        Stop => { break },
        Keep(v) => print_num(10+v)
      }
      print_num(20+i)
    }
    print_num(30+row)
  }
}
""")
        inner = b"0\n5\n10\n20\n12\n22\n"
        self.assertEqual(result.stdout, inner + b"30\n" + inner + b"31\n")

    def test_continue_guard_and_measure_order(self):
        result = self.execute("""
fn guard(i:usize)->Bool = {
  print_num(100+i)
  i<3
}
fn measure(i:usize)->usize = {
  print_num(200+i)
  3-i
}
fn main()->Unit = {
  let mut i = 0
  while guard(i) decreases measure(i) {
    i = i+1
    if i==1 then { continue } else ()
    print_num(300+i)
  }
}
""")
        self.assertEqual(result.stdout.splitlines(), [
            b"100", b"200", b"201",
            b"101", b"201", b"302", b"202",
            b"102", b"202", b"303", b"203",
            b"103",
        ] if self.compiler[0] == sys.executable else [
            b"100", b"200", b"101", b"201", b"302", b"102", b"202", b"303", b"103",
        ])

    def test_continue_cannot_bypass_progress_check(self):
        # The false next guard also keeps a broken implementation finite.
        result = self.execute("""
type Event = Again
fn main()->Unit = {
  let mut left = 2
  while left>0 decreases 1 {
    left = left-1
    match Again { Again => { continue } }
  }
  print_num(99)
}
""", status=2)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"loop measure did not decrease", result.stderr)

    def test_break_and_return_skip_progress_check(self):
        result = self.execute("""
type Event = Stop
fn first(done:Bool)->usize = {
  while true decreases 0 {
    for n in 0..3 {
      if n==0 then { continue } else ()
      break
    }
    if done then { return 42 } else ()
    match Stop { Stop => { break } }
    print_num(99)
  }
  7
}
fn main()->Unit = {
  print_num(first(true))
  print_num(first(false))
}
""")
        self.assertEqual(result.stdout, b"42\n7\n")

    def test_a_measure_has_to_fall_but_not_below_zero(self):
        walk = """
fn walk(n from step:usize)->Unit = {
  let mut i = from
  while i!=n decreases n-i {
    print_num(i)
    i = if step==9 then i-1 else i+step
  }
  print_num(i)
}
"""
        for call, status, out, error in (("4,0,2", 0, b"0\n2\n4\n", b""), ("5,5,0", 0, b"5\n", b""),
                                         ("5,0,2", 2, b"0\n2\n4\n", b"subtraction underflow"),
                                         ("5,3,0", 2, b"3\n", b"loop measure did not decrease"),
                                         ("5,3,9", 2, b"3\n", b"loop measure did not decrease"),
                                         ("2,3,1", 2, b"", b"subtraction underflow")):
            with self.subTest(call=call):
                result = self.execute(walk + f"fn main()->Unit = walk({call})\n", status=status)
                self.assertEqual(result.stdout, out)
                self.assertIn(error, result.stderr)

    def test_a_measure_with_observable_calls(self):
        result = self.execute("""
fn show(n:usize)->usize = {
  print_num(n)
  n
}
fn main()->Unit = {
  let mut i = 0
  while i<2 decreases 2-show(i) { i = i+1 }
  while i>0 decreases show(7)-show(7-i) { i = i-1 }
}
""")
        # The frozen Python compiler samples again at the end of each pass.
        samples = (0, 1, 1, 2, 7, 5, 7, 6, 7, 6, 7, 7) if self.compiler[0] == sys.executable else (0, 1, 7, 5, 7, 6)
        self.assertEqual(result.stdout.split(), [b"%d" % n for n in samples])

    def test_a_sum_is_no_distance(self):
        result = self.execute("""
fn main()->Unit = {
  let n = 3
  let mut i = 2
  while i>0 decreases n+i { i = i-1 }
  print_num(i)
  while i<2 decreases n+i { i = i+1 }
}
""", status=2)
        self.assertEqual(result.stdout, b"0\n")
        self.assertIn(b"loop measure did not decrease", result.stderr)

    def test_a_loop_can_lower_its_limit(self):
        result = self.execute("""
fn lower(mut n:usize)->Unit = { n = n-1 }
fn main()->Unit = {
  let mut n = 5
  while n>3 decreases n-1 { n = n-1 }
  print_num(n)
  while n>1 decreases n-0 { lower(mut n) }
  print_num(n)
}
""")
        self.assertEqual(result.stdout, b"3\n1\n")

    def test_reject_bad_return_operands_and_jump_targets(self):
        for source in (
            "fn main()->Unit = { return }",
            "fn main()->Unit = { return 1 }",
            "fn main()->usize = { return () }",
            "fn main()->usize = { if true then { return false } else ()\n0 }",
            "fn main()->usize = { return 3\nfalse }",
            "fn bad()->u8 = { return 256 }\nfn main()->Unit = ()",
            "type T = A\nfn main()->usize = { match A { A => { return () } }\n0 }",
            "fn main()->Unit = { break }",
            "fn main()->Unit = { if true then { continue } else () }",
            "type T = A\nfn main()->Unit = match A { A => { break } }",
            "fn main()->Unit = { for i in 0..2 {}\ncontinue }",
            "fn main()->Unit = { while false decreases 0 { break 1 } }",
            "fn main()->Unit = { for i in 0..2 { continue true } }",
        ):
            with self.subTest(source=source):
                self.reject(source)

    def test_reject_jumps_in_compiler_mode(self):
        for statement in ("return ()", "for i in 0..2 { break }",
                          "while false decreases 1 { continue }"):
            with self.subTest(statement=statement):
                self.reject(SCANNER + "fn compile(mut self:Compiler)->Unit = { "
                            + statement + " }", "--compiler")


class NativeFlowTests(FlowChecks, unittest.TestCase):
    compiler = [compiler_path()]

    def test_final_pass_can_wrap_a_remainder_or_leave_the_measure_undefined(self):
        result = self.execute("""
fn main()->Unit = {
  for n in 0..33 {
    let mut bits=Vec[u8]()
    for j in 0..n { bits.push(1) }
    while bits.len%8!=0 decreases 8-bits.len%8 {
      bits.push(0)
      continue
    }
    print_num(bits.len)
  }
  let mut i=0
  while i<2 decreases usize_max()-i { i=i+1 }
  while i<3 decreases 2-i { i=i+1 }
  while i<3 decreases 2-i { print_num(0) }
  print_num(i)
}
""")
        self.assertEqual(list(map(int, result.stdout.split())), [8*((n+7)//8) for n in range(33)] + [3])

    def test_only_a_fixed_limit_compares_indices(self):
        def compared(limit, body="()", index="i"):
            """Does the C compare indices instead of measures?"""
            result = self.compile(f"""
type Row = {{src:Bytes,end:usize}}
type Table = {{rows:Vec[usize],name:usize}}
fn raise(mut n:usize)->Unit = {{ n = n+1 }}
fn fill(mut v:Vec[usize])->Unit = {{ v.push(1) }}
fn f(self:Bytes,s:Bytes,in xs:[usize],n:usize)->Unit = {{
  let mut m = n
  let mut v = Vec[usize]()
  fill(mut v)
  let mut r = Row(s,n)
  let mut t = Table(Vec[usize](),n)
  fill(mut t.rows)
  let mut i = 0
  while i<n decreases {limit}-{index} {{
    {body}
    i = i+1
  }}
}}
fn main()->Unit = {{
  let v = Vec[usize]()
  f(arg(0),arg(0),v,0)
}}
""")
            self.assertEqual((result.returncode, result.stderr), (0, b""))
            # A proved step toward a fixed limit needs no runtime comparison.
            forms = (result.stdout.count(b"progress(") + result.stdout.count(b"SL_PROGRESS_PROVEN(")
                     + result.stdout.count(b"SL_RISE_PROVEN("), result.stdout.count(b" < previous, "))
            self.assertIn(forms, ((1, 0), (0, 1)))
            return forms == (1, 0)
        for limit in ("9", "n", "m", "s.len", "self.len", "xs.len", "v.len", "r.end", "r.src.len", "t.name", "t.rows.len",
                      "(n+1)", "(s.len-1+m)"):
            with self.subTest(limit=limit):
                self.assertTrue(compared(limit))
        for limit in ("n*2", "xs[0]", "usize(1)", "(if n>3 then 3 else n)"):
            with self.subTest(limit=limit):
                self.assertFalse(compared(limit))
        for index in ("(i+0)", "usize(i)", "r.end", "(if i>3 then 3 else i)", "0"):
            with self.subTest(index=index):
                self.assertFalse(compared("n", index=index))
        for body in ("m = 3", "raise(mut m)", "if n>3 { m = 3 }", "for j in 0..n { m = j }"):
            with self.subTest(body=body):
                self.assertFalse(compared("m", body))
                self.assertFalse(compared("(m+1)", body))
                self.assertFalse(compared("(1+m)", body))
                self.assertTrue(compared("n", body))
        # Any method that could write counts, even one that keeps the length.
        for body in ("v.push(1)", "let last = v.pop()", "v.clear()", "v.set(0,1)", "fill(mut v)", "if n>3 { v.clear() }"):
            with self.subTest(body=body):
                self.assertFalse(compared("v.len", body))
        for limit, body in (("r.end", "raise(mut r.end)"), ("r.src.len", "r = Row(s,3)"), ("r.src.len", "raise(mut r.end)"),
                            ("t.name", "raise(mut t.name)"), ("(r.src.len-1)", "r = Row(s,3)"),
                            ("t.rows.len", "t.rows.push(1)"), ("t.rows.len", "let last = t.rows.pop()"),
                            ("t.rows.len", "fill(mut t.rows)"), ("(1+t.rows.len)", "if n>3 { t.rows.clear() }")):
            with self.subTest(limit=limit, body=body):
                self.assertFalse(compared(limit, body))

    def test_a_call_in_the_compiler_can_write_self_without_naming_it(self):
        loop = "{ let mut i=0\nwhile i<self.n decreases self.n-i { i=i+1 } }"
        result = self.compile(SCANNER + "type CompilerState = {n:usize}\nfn compile(mut self:Compiler)->Unit = " + loop, "--compiler")
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertNotIn(b"progress(", result.stdout)

    def test_a_loop_cannot_chase_its_limit(self):
        # Each limit rises faster than its index, so the measure never falls.
        source = """
type Row = {src:Bytes,end:usize}
type Table = {rows:Vec[usize],name:usize}
fn raise(mut n:usize)->Unit = { n = n+2 }
fn chase(which:usize,s:Bytes)->Unit = {
  let mut i = 0
  let mut m = 1
  let mut r = Row(s[0..1],1)
  let mut v = Vec[usize]()
  let mut t = Table(Vec[usize](),0)
  v.push(0)
  t.rows.push(0)
  if which==1 { while i<9 decreases m-i { raise(mut m)
    i = i+1 } }
  if which==2 { while i<9 decreases (1+m)-i { m = m+2
    i = i+1 } }
  if which==3 { while i<9 decreases r.end-i { raise(mut r.end)
    i = i+1 } }
  if which==4 { while i<9 decreases r.src.len-i { r = Row(s[0..r.src.len+2],1)
    i = i+1 } }
  if which==5 { while i<9 decreases v.len-i { v.push(1)
    v.push(1)
    i = i+1 } }
  if which==6 { while i<9 decreases t.rows.len-i { t.rows.push(1)
    t.rows.push(1)
    i = i+1 } }
  if which==7 { while i<9 decreases m+i { i = i+1 } }
}
fn main()->Unit = chase(arg(0).len,"some text that is long enough")
"""
        compiled = self.compile(source)
        self.assertEqual((compiled.returncode, compiled.stderr), (0, b""))
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "chase"
            build_native(compiled.stdout, exe)
            for which in range(1, 8):
                with self.subTest(which=which):
                    result = subprocess.run([exe, "x" * which], capture_output=True, timeout=5)
                    self.assertEqual(result.returncode, 2)
                    self.assertIn(b"loop measure did not decrease", result.stderr)

    def test_a_vector_can_shrink_in_a_loop(self):
        result = self.execute("""
fn main()->Unit = {
  let mut v = Vec[usize]()
  for i in 0..9 { v.push(i) }
  while v.len>4 decreases v.len-1 { let last = v.pop() }
  print_num(v.len)
  while v.len>0 decreases v.len-0 { v.clear() }
  print_num(v.len)
}
""")
        self.assertEqual(result.stdout, b"4\n0\n")

    def test_comparing_indices_gives_the_same_answer_as_comparing_measures(self):
        source = b"""#include "runtime.h"
int main(int argc, char **argv) {
    size_t limit = strtoull(argv[1], NULL, 10), before = strtoull(argv[2], NULL, 10);
    for (int i = 3; i < argc; i++) {
        progress(limit, limit - before, strtoull(argv[i], NULL, 10));
        puts(argv[i]);
        fflush(stdout);
    }
    return 0;
}
"""
        top = sys.maxsize * 2 + 1
        numbers = 0, 1, 2, 3, top // 2, top - 2, top - 1, top
        for cc in filter(shutil.which, ("cc", "clang")):
            with tempfile.TemporaryDirectory() as tmp:
                exe = Path(tmp) / "progress"
                subprocess.run([cc, "-std=c11", "-O2", "-Wall", "-Wno-unused", "-Ibootstrap", "-x", "c", "-", "-o", exe],
                               cwd=ROOT, input=source, check=True, timeout=60)
                for limit, before in product(numbers, repeat=2):
                    if before > limit:
                        continue
                    fine = [now for now in numbers if now <= limit and limit-now < limit-before]
                    ran = subprocess.run([exe, *map(str, (limit, before, *fine))], capture_output=True, timeout=5)
                    self.assertEqual((ran.returncode, ran.stdout.split()), (0, [b"%d" % now for now in fine]))
                    for now in set(numbers).difference(fine):
                        ran = subprocess.run([exe, *map(str, (limit, before, now))], capture_output=True, timeout=5)
                        reason = b"subtraction underflow" if now > limit else b"loop measure did not decrease"
                        self.assertEqual((ran.returncode, ran.stdout), (2, b""), (limit, before, now))
                        self.assertIn(reason, ran.stderr)


class PythonFlowTests(FlowChecks, unittest.TestCase):
    compiler = PYTHON_COMPILER


if __name__ == "__main__":
    unittest.main()
