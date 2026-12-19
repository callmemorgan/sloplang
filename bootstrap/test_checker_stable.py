"""Check checker diagnostics and parser spans that the stable review clarified."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest

from bootstrap.test_compiler import ROOT


SLOPC = Path(os.environ.get("SLOPC", ROOT / "build/slopc")).resolve()
FIELDS = """type P = {count:usize}
fn read(x:usize)->usize = x
fn bump(mut x:usize)->Unit = { x = x+1 }
"""
VISIT = "fn visit(c:usize,p data:Bytes)->usize = data.len\n"


class CheckerStableTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def compile(self, source, *flags):
        return subprocess.run([SLOPC, *flags], cwd=self.work, input=source.encode(),
                              capture_output=True, timeout=10)

    def run_program(self, source):
        result = self.compile(source)
        self.assertEqual(result.returncode, 0, result.stderr)
        exe = self.work / "program"
        cc = shlex.split(os.environ.get("CC", "cc"))
        subprocess.run([*cc, "-std=c11", "-O0", "-pthread", "-I", ROOT / "bootstrap",
                        "-x", "c", "-", "-lm", "-o", exe],
                       cwd=self.work, input=result.stdout, check=True, timeout=60)
        run = subprocess.run([exe], cwd=self.work, input=b"", capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 0, run.stderr)
        return run.stdout

    def reject(self, source, reason, *flags):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertIn(reason, result.stderr)
        return result.stderr

    def test_loop_jumps_are_resolved_before_checking(self):
        for jump in ("break", "continue"):
            with self.subTest(jump=jump):
                stderr = self.reject(f"fn main()->Unit = {{ {jump} }}\n", b"jump outside loop")
                self.assertNotIn(b"internal error", stderr)
        self.assertEqual(self.run_program("""fn main()->Unit = {
  let mut i = 0
  while i<10 decreases 10-i {
    i = i+1
    if i==2 { continue }
    if i==4 { break }
    print_num(i)
  }
}
"""), b"1\n3\n")

    def test_mut_field_path_needs_a_writable_parameter(self):
        main = "fn main()->Unit = {\n  let mut p = P(1)\n  CALL\n  print_num(p.count)\n}\n"
        for call in ("read(mut p.count)", "let n = read(mut p.count)"):
            with self.subTest(call=call):
                stderr = self.reject(FIELDS + main.replace("CALL", call),
                                     b"a mut field argument requires a writable parameter")
                self.assertNotIn(b"writable field argument", stderr)
        self.reject(FIELDS + main.replace("CALL", "read(mut p)"), b"cannot borrow mutably")
        self.assertEqual(self.run_program(FIELDS + main.replace("CALL", "bump(mut p.count)")), b"2\n")

    def test_projection_of_a_computed_value_beside_a_loan(self):
        # A computed base has no named parts. It cannot conflict with a loan.
        source = FIELDS + """type Q = {p:P}
fn make()->Q = Q(P(5))
fn add(mut x:usize,n:usize)->Unit = { x = x+n }
fn main()->Unit = {
  let mut q = make()
  add(mut q.p.count,make().p.count)
  print_num(q.p.count)
}
"""
        self.assertEqual(self.run_program(source), b"10\n")
        self.reject(source.replace("make().p.count", "q.p.count"), b"overlapping access")

    def test_walk_files_predicate_purity_names_its_fold(self):
        # Needs parallel.slop to tag walk_files predicates separately.
        impure = 'fn accept(c:usize,path:Bytes,n:usize)->Bool = { print_line("x")\n  true }\n'
        main = 'fn main()->usize = walk_files("files",0,2,64,",",0,accept,visit)\n'
        stderr = self.reject(impure + VISIT + main, b"walk_files requires a pure predicate")
        self.assertNotIn(b"scan_tree_if", stderr)
        tree = 'fn tree()->PathTree = scan_tree_if(".",0,1,0,accept)\n'
        self.reject(impure + VISIT + tree + "fn main()->Unit = ()\n", b"scan_tree_if requires a pure visitor")
        probe = 'fn main()->usize = probe_files(".",0,1,0,accept,visit)\n'
        self.reject(impure + VISIT + probe, b"probe_files requires a pure predicate")
        pure = "fn accept(c:usize,path:Bytes,n:usize)->Bool = n!=7\n"
        result = self.compile(pure + VISIT + main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"static bool visit_accept(", result.stdout)

    def test_callback_arguments_span_only_their_types(self):
        source = ("type Cb = fn(usize,Bytes)->Unit !{}\ntype E = fn()->Unit !{}\n"
                  "fn f(a:usize,b:Bytes)->Unit = ()\nfn g()->Unit = ()\nfn main()->Unit = ()\n")
        result = self.compile(source, "--tree")
        self.assertEqual(result.returncode, 0, result.stderr)
        spans = {}
        for row in result.stdout.decode().splitlines():
            event, start, end, _, name = row.split()
            if event == "N" and name in ("callback_args", "params"):
                spans.setdefault(name, []).append((int(start), int(end)))
        data = source.encode()
        self.assertEqual([data[a:b] for a, b in spans["callback_args"]], [b"usize,Bytes", b""])
        self.assertEqual([data[a:b] for a, b in spans["params"]], [b"a:usize,b:Bytes", b"", b""])


if __name__ == "__main__":
    unittest.main()
