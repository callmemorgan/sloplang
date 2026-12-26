"""Braced if statements can omit the do-nothing branch."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from bootstrap.test_compiler import build_native
from bootstrap.test_host import SLOPC
from tools.diagnostics import Diagnostic, native
from tools.focus import declarations


class GuardTests(unittest.TestCase):
    def execute(self, program, cases):
        code = native(SLOPC, program.encode())
        exe = Path(self.enterContext(tempfile.TemporaryDirectory())) / "guard"
        build_native(code, exe)
        for data, output in cases:
            with self.subTest(data=data):
                result = subprocess.run([exe], input=data, capture_output=True, timeout=5, check=False)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, output, b""))
        return code

    def test_condition_runs_once_and_inner_declarations_stay_local(self):
        self.execute("""
fn mark(c:Bool)->Bool = {
 print_line("checked")
 c
}
fn main(in src:[u8])->Unit = {
 if mark(src.len>0) {
  let line="inner"
  print_line(line)
 }
 let line="outer"
 print_line(line)
}
""", [(b"", b"checked\nouter\n"), (b"x", b"checked\ninner\nouter\n")])

    def test_source_spans_contain_only_written_arms(self):
        src = b'fn main()->Unit = { if true { print_line("ok") } // comment\n () }'
        block = declarations(SLOPC, src)[0].children[-1]
        guard, after = block.children
        self.assertEqual(guard.text(src), 'if true { print_line("ok") }')
        self.assertEqual([n.kind for n in guard.children], ["yes", "block"])
        self.assertEqual(after.text(src), "()")

    def test_exit_and_loop_cleanup_on_true_and_false_paths(self):
        self.execute("""
fn count(s:Bytes)->usize = {
 let mut n=0
 for i in 0..s.len {
  let mut seen=Vec[u8]()
  seen.push(s[i])
  if seen[0]==32 { continue }
  if seen[0]==33 { break }
  if seen[0]==63 { return 42 }
  n=n+1
 }
 n
}
fn main(in src:[u8])->Unit = print_num(count(src))
""", [(b"", b"0\n"), (b"a b!", b"2\n"), (b"a?b", b"42\n"), (b"!?", b"0\n")])

    def test_fallible_condition_and_nested_else(self):
        self.execute("""
fn first(s:Bytes)->Result[Bool,Bytes] =
 if s.len==0 then Err("empty") else Ok(s[0]==120)
fn show(s:Bytes)->Result[Unit,Bytes] = {
 if first(s)? {
  if s.len==1 { print_line("x") }
 } else if s.len==1 {
  print_line("letter")
 } else {
  print_line("word")
 }
 Ok()
}
fn main(in src:[u8])->Unit = match show(src) {
 Ok => (), Err(msg) => print_line(msg)
}
""", [(b"", b"empty\n"), (b"x", b"x\n"), (b"xx", b""), (b"a", b"letter\n"),
      (b"ab", b"word\n")])

    def test_bounds_optimization_never_visits_an_absent_else(self):
        code = self.execute("""
fn show(s:Bytes,i:usize)->Unit = {
 if i>=s.len { print_line("short") }
 if i<s.len { print_num(widen(s[i])) }
 if i>=s.len { print_line("end") } else { print_num(widen(s[i])) }
}
fn main(in src:[u8])->Unit = show(src,0)
""", [(b"", b"short\nend\n"), (b"Z", b"90\n90\n")])
        self.assertEqual(code.count(b"SL_AT_PROVEN("), 2)

    def test_bad_guards_fail_cleanly_before_emission(self):
        for body in (
            "if 1 { () }", "if true { 9 }", "if true { let x=1 }\nprint_num(x)",
            "let y=if false { print_num(1) }", "if true { () } else 1",
            "if true { () } else", "if true then print_line(\"bad\")",
            "let x=byte_vec()\nlet view=vec_view(x)\nif true { vec_push(mut x,1) }",
            "let v=Vec[usize]()\nif true { let w=move(v) }",
        ):
            with self.subTest(body=body), self.assertRaises(Diagnostic):
                native(SLOPC, f"fn main()->Unit = {{ {body} }}".encode())
        with self.assertRaises(Diagnostic) as ctx:
            native(SLOPC, b"fn main()->usize = if true { return 9 }")
        self.assertIn("if without else", ctx.exception.fields["message"])


if __name__ == "__main__":
    unittest.main()
