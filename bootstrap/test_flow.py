"""Exercise early exits in both Slop compilers, including jumps across match arms."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from bootstrap.test_compiler import ROOT, SCANNER, build_native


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

    def test_continue_runs_measure_before_retesting_guard(self):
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
        ])

    def test_continue_cannot_bypass_progress_check(self):
        # The false next guard also keeps a broken implementation finite.
        result = self.execute("""
type Event = Again
fn main()->Unit = {
  let mut active = true
  while active decreases 1 {
    active = false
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
    compiler = [ROOT / "build/slopc"]


class PythonFlowTests(FlowChecks, unittest.TestCase):
    compiler = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]


if __name__ == "__main__":
    unittest.main()
