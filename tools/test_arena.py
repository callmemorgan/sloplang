"""Exercise the arena audit with the native parser and real name resolution."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tools import check_arena


COMPILER = check_arena.default_compiler().resolve()


class ArenaTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def write(self, path, source):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(source.encode())
        return file

    def audit(self, source, **options):
        return check_arena.audit([self.write("main.slop", source)], root=self.root, compiler=COMPILER, **options)

    @staticmethod
    def paths(findings):
        return [[site.name for site in finding.calls] for finding in findings]

    def cli(self, *args):
        return subprocess.run([sys.executable, "-I", "-S", check_arena.__file__, "--root", self.root, *args],
                              env={**os.environ, "SLOPC": str(COMPILER)}, cwd=self.root,
                              text=True, capture_output=True, timeout=20)

    def test_scoped_snapshots_and_handle_updates(self):
        source = """fn run(t:Strings,b:Buffer,v:Words,m:WordMap)->Unit = {
 let mut bytes=byte_vec()
 let mut xs=Vec[usize]()
 for i in 0..4 {
  xs.push(i)
  vec_extend(mut bytes,"x")
  word_push(v,i)
  buf_append(b,"x")
  text_append(b,t,i)
  text_set(t,i,"new")
  map_put(m,"key",i)
  map_add(m,map_key(m,0),1)
  // let s=buf_bytes(b)
  print_line("text_get(t,i)")
  scratch { text_set(t,i,buf_bytes(b)) }
 }
}
"""
        self.assertEqual(self.audit(source), [])
        before = source.replace("scratch { text_set(t,i,buf_bytes(b)) }", "text_set(t,i,buf_bytes(b))")
        hit, = self.audit(before)
        self.assertEqual(hit.loop, check_arena.Site("main.slop", 4, 2, "run"))
        self.assertEqual(hit.calls, (check_arena.Site("main.slop", 15, 16, "buf_bytes"),))

    def test_outer_scratch_and_nearest_loop(self):
        source = """fn snap(t:Strings)->Bytes = text_get(t,0)
fn safe(t:Strings)->Unit = { scratch { print_line(snap(t)) } }
fn example(t:Strings)->Unit = {
 scratch {
  for i in 0..3 {
   safe(t)
   scratch {
    print_line(snap(t))
    for j in 0..3 { print_line(snap(t)) }
   }
  }
 }
}
"""
        hit, = self.audit(source)
        self.assertEqual(hit.loop.line, 9)
        self.assertEqual(self.paths([hit]), [["snap", "text_get"]])
        self.assertEqual([s.line for s in hit.calls], [9, 1])

    def test_range_bounds_once_while_test_and_measure_repeat(self):
        source = """fn size()->usize = number_text(4).len
fn example()->Unit = {
 for i in 0..size() {}
 while size()>0 decreases size() { print_num(1) }
 for j in 0..8 { for i in 0..size() {} }
}
"""
        rows = self.audit(source, all_calls=True)
        self.assertEqual([r.loop.line for r in rows], [4, 4, 5])
        self.assertEqual(self.paths(rows), [["size", "number_text"]] * 3)
        self.assertEqual(rows[-1].loop.column, 2)

    def test_exit_only_paths_and_conditional_continue(self):
        rows = self.audit("""fn example(ok:Bool)->Bytes = {
 for i in 0..10 {
  if ok { return number_text(i) }
  if i==5 {
   print_line(number_text(i))
   break
  }
 }
 for j in 0..8 {
  if ok then { print_line(number_text(j))
   continue } else ()
  break
 }
 ""
}
""")
        self.assertEqual([hit.loop.line for hit in rows], [9])
        self.assertEqual(rows[0].calls[0].line, 10)

    def test_literal_one_pass_body_belongs_to_outer_loop(self):
        rows = self.audit("""fn example()->Unit = {
 for i in 1..2 { print_line(number_text(i)) }
 for j in 0..3 {
  for k in 0..0 { print_line(number_text(k)) }
  while false decreases 1 { let b=buffer() }
  for n in 0..1 { let t=word_map() }
 }
}
""", all_calls=True)
        self.assertEqual(self.paths(rows), [["word_map"]])
        self.assertEqual(rows[0].loop.line, 3)

    def test_return_inside_helper_can_still_grow_callers_arena(self):
        rows = self.audit("""fn once()->Bytes = {
 for i in 0..8 { return number_text(i) }
 ""
}
fn run()->Unit = { for i in 0..8 { print_line(once()) } }
""")
        self.assertEqual([hit.loop.name for hit in rows], ["run"])
        self.assertEqual(self.paths(rows), [["once", "number_text"]])

    def test_generic_pipe_imports_and_names_in_separate_modules(self):
        self.write("a.slop", """pub fn relay[T](t:T,s:Bytes)->Bytes = render(s)
fn render(s:Bytes)->Bytes = join_bytes(s,"!")
""")
        self.write("b.slop", """pub fn saved(s:Bytes)->Bytes = render(s)
fn render(s:Bytes)->Bytes = s
""")
        rows = self.audit("""use a.{relay}
use b.{saved}
fn main()->Unit = {
 for i in 0..5 { print_line(saved("keep")) }
 for i in 0..5 { i |> relay[usize]("x") |> print_line }
}
""")
        self.assertEqual(self.paths(rows), [["relay", "render", "join_bytes"]])
        self.assertEqual([s.file for s in rows[0].calls], ["main.slop", "a.slop", "a.slop"])

    def test_shortest_witness_and_recursive_group(self):
        source = """fn walk(n:usize)->Bytes = if n==0 then "" else visit(n-1)
fn visit(n:usize)->Bytes = if n==0 then number_text(n) else walk(n-1)
fn run()->Unit = {
 for i in 0..10 {
  print_line(walk(i))
  print_line(join_bytes("a","b"))
 }
}
"""
        self.assertEqual(self.paths(self.audit(source)), [["join_bytes"]])
        both = self.audit(source, all_calls=True)
        self.assertEqual(self.paths(both), [["walk", "visit", "number_text"], ["join_bytes"]])
        self.assertEqual([finding.sites for finding in both], [2, 2])
        self.assertEqual(self.audit(source.replace("number_text(n)", '""').replace('join_bytes("a","b")', '""')), [])

    def test_callback_name_and_proof_only_nodes_are_not_builtin_calls(self):
        self.assertEqual(self.audit("""type F = fn(usize)->Bytes !{}
fn use_it(number_text:F)->Unit
  requires number_text(1).len>0
= {
 for i in 0..4 invariant join_bytes("a","b").len>0 {
  ghost msg=join_bytes("ab","c")
  prove msg.len==3
  print_line(number_text(i))
 }
}
"""), [])

    def test_compiler_unit_keeps_file_offsets_and_reject_paths(self):
        self.write("compiler/tokenizer.slop", """fn fail()->Unit = {
 err_line(number_text(1))
 reject()
}
""")
        self.write("compiler/other.slop", """fn diagnostic()->Unit = fail()
fn copy(b:Buffer)->Bytes = buf_bytes(b)
""")
        file = self.write("compiler/main.slop", """fn run(b:Buffer)->Unit = {
 for i in 0..3 { if i==2 { diagnostic() } }
 for j in 0..3 { print_line(copy(b)) }
}
""")
        hit, = check_arena.audit([file], root=self.root, compiler=COMPILER)
        self.assertEqual(hit.loop, check_arena.Site("compiler/main.slop", 3, 2, "run"))
        self.assertEqual(hit.calls[-1], check_arena.Site("compiler/other.slop", 2, 28, "buf_bytes"))
        self.write("compiler/other.slop", "fn invalid(\n")
        failed = self.cli("compiler")
        self.assertEqual(failed.returncode, 2)
        self.assertIn("compiler/other.slop:", failed.stderr)

    def test_cli_is_advisory_and_keeps_full_machine_output(self):
        loops = ' for i in 0..9 { print_line(number_text(i)) }\n'
        self.write("apps/demo.slop", "fn demo()->Unit = {\n" + loops * 12 + "}\n")
        text = self.cli("apps")
        self.assertEqual((text.returncode, text.stderr), (0, ""))
        self.assertEqual(text.stdout.count("loop in demo"), 10)
        self.assertIn("10 of 12", text.stdout)
        rows = json.loads(self.cli("--json", "apps").stdout)
        self.assertEqual(len(rows), 12)
        self.assertEqual(rows[0]["loop"], {"file": "apps/demo.slop", "line": 2, "column": 2, "name": "demo"})
        self.assertEqual(rows[0]["calls"][0]["name"], "number_text")
        self.assertEqual(self.cli("--all", "apps").stdout.count("loop in demo"), 12)

    def test_invalid_input_is_an_error_instead_of_a_clean_audit(self):
        self.write("bad.slop", "fn broken(\n")
        for path in ("bad.slop", "missing.slop"):
            with self.subTest(path=path):
                result = self.cli("--json", path)
                self.assertEqual((result.returncode, result.stdout), (2, ""))
                self.assertIn(path, result.stderr)
                self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
