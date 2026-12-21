"""Check the successor selector and run both C expansions near SIZE_MAX."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from lab import prove_successor as successor
from lab.test_prove_bounds import CC, build
from tools.focus import declarations


@unittest.skipUnless(successor.DEFAULT_COMPILER.is_file(), "run make check to build slopc")
class SuccessorProof(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = successor.compiler_source().encode()
        cls.functions = {fn.children[0].text(cls.source): fn
                         for fn in declarations(successor.DEFAULT_COMPILER, cls.source)
                         if fn.kind == "function"}

    def mutate(self, name, old, new):
        fn = self.functions[name]
        text = fn.text(self.source).replace("\r\n", "\n")
        self.assertEqual(text.count(old), 1)
        return self.source[:fn.start] + text.replace(old, new).encode() + self.source[fn.end:]

    def test_both_orders_and_widths(self):
        result = subprocess.check_output([sys.executable, "-m", "lab.prove_successor",
                                          "--compiler", "build/slopc"], cwd=successor.ROOT)
        report = json.loads(result)
        self.assertEqual(report["compiler_source_sha256"], sha256(self.source).hexdigest())
        self.assertEqual(report["proved"], "mark_successors")
        self.assertEqual(set(report["checks"]), {"32", "64"})
        for bits, check in report["checks"].items():
            self.assertEqual(check["usize_max"], 2**int(bits) - 1)
            for goal in ("exact emission in either order", "strict upper bound",
                         "i+1 fits usize", "1+i fits usize"):
                self.assertIn(goal, check["goals"])

    def test_equivalent_rules(self):
        successor.verify(self.mutate("mark_next_pair", 'is_kind(cursor,KVariable) && spelling(cursor,0)==index',
                                     '!(!is_kind(cursor,KVariable) || spelling(cursor,0)!=index)'))
        successor.verify(self.mutate("proven_next", "marked_one(child(id,0)) || marked_one(child(id,1))",
                                     "marked_one(child(id,1)) || marked_one(child(id,0))"))

    def test_selection_and_hook_mutations(self):
        for name, old, new, reason in (
            ("mark_next_pair", "spelling(cursor,0)==index", "true", "mark only the direct pair counterexample"),
            ("mark_next_pair", 'is_kind(one,KNumber)', "true", "operand shape before reading"),
            ("mark_next_pair", 'spelling(one,0)=="1"', "true", "mark only the direct pair"),
            ("mark_next_pair", 'spelling(one,0)=="1"', 'spelling(one,0)=="2"', "unsupported successor predicate"),
            ("mark_next_pair", "note_number(child(one,0),1)", "note_number(one,1)", "unsupported successor marker"),
            ("mark_next_body", "right,left,index", "left,right,index", "unsupported successor traversal"),
            ("mark_successors", "3..arity", "2..arity", "unsupported successor body roots"),
            ("marked_one", "==1", "!=1", "exact emission in either order"),
            ("proven_next", "||", "&&", "exact emission in either order"),
            ("locate_exits", 'k==KRangeLoop { mark_successors', 'k==KLoop { mark_successors',
             "unsupported successor hook"),
            ("locate_exits", "0..arity(id)", "1..arity(id)", "unsupported successor hook"),
            ("locate_exits", "nested,fn_id", "nested,id", "unsupported successor hook"),
            ("locate_exits", "k==KLambda", "k==KAdd", "unsupported successor hook"),
            ("inspect", "locate_exits(body,0,id)", "locate_exits(body,0,body)", "unsupported function traversal"),
            ("check_as", 'let byte=want==TU8', 'note_number(child(id,0),1)\n let byte=want==TU8',
             "review extra numeric annotations"),
            ("check_literal", "annotate(id,t)", "note_number(child(id,0),1)\n annotate(id,t)",
             "review extra numeric annotations"),
            ("check_as", "check_literal(id,t,false)", "check_literal(id,t,true)", "integer literal"),
            ("write_expr", "emit_integer_literal(id,false)", "emit_integer_literal(id,true)", "integer literal"),
            ("write_expr", 'inferred_type(id)!=TUsize', 'inferred_type(id)==TUsize', "arithmetic dispatch"),
            ("emit_integer_literal", "decimal(s)", 'decimal("2")', "positive usize literal"),
            ("emit_equality", "a.tag != b.tag", "a.tag == b.tag", "structural equality emitter"),
            ("same_kind", "a==b", "a==a", "NodeKind equality"),
            ("parse_kind", '"number" then KNumber', '"number" then KNumberToken', "parse_kind spelling"),
            ("check_stmt", "k==KTypedMutable", "k==KTypedBind", "review assignment"),
            ("check_stmt", 'bind(child(id,0),TUsize,false,false)',
             'bind(child(id,0),TUsize,true,false)', "unsupported range setup"),
            ("write_expr", "SL_NEXT_PROVEN($0, $1)", "SL_NEXT_PROVEN($1, $1)", "unsupported addition emitter"),
            ("write_expr", "sub($0, $1)", "SL_NEXT_PROVEN($0,$1)", "unexpected use of the successor macro"),
            ("emit_loop", "v_$0 < stop", "v_$0 <= stop", "strict upper bound counterexample"),
            ("check_place", "!writable(name)", "false", "review mutable loans"),
            ("check_stmt", 'named_call(value,"baseline")', "true", "review assignment"),
            ("check_state_field", 't==TCompilerMut', 't==TCompilerIn', "state write permission"),
            ("writable", "].writable", "].writable==false", "local table lookup"),
            ("number_of", "HasType(t) => 0", "HasType(t) => 1", "numeric marker storage"),
            ("inferred_type", "NumberFact(n) => TUnknown", "NumberFact(n) => TUsize", "numeric marker storage"),
            ("same_type", "a==b", "same_form(a,b)", "type projections or equality"),
            ("parse_type", '"usize" then TUsize', '"usize" then TU8', "parse_type spelling"),
            ("note_number", "NumberFact(value)", "NumberFact(1)", "numeric marker storage"),
        ):
            with self.subTest(name=name, old=old), self.assertRaisesRegex(ValueError, reason):
                successor.verify(self.mutate(name, old, new))

    def test_missing_witness_unknown_or_changed_macro(self):
        for status, reason in ((successor.z3.unsat, "maximum witness"), (successor.z3.unknown, "unknown")):
            with (patch.object(successor.z3.Solver, "check", return_value=status),
                  self.assertRaisesRegex(ValueError, reason)):
                successor.verify(self.source)
        data = (successor.ROOT / "bootstrap/runtime.h").read_bytes()
        with (patch.object(Path, "read_bytes", return_value=data.replace(b"((a) + (b))", b"((a) - (b))")),
              self.assertRaisesRegex(ValueError, "changed successor helpers")):
            successor.check_runtime()
        with (patch.object(Path, "read_bytes", return_value=data + b"\nstatic inline size_t add("),
              self.assertRaisesRegex(ValueError, "duplicate")):
            successor.check_runtime()

    def test_index_cannot_be_lent_for_mutation(self):
        with self.assertRaisesRegex(ValueError, "cannot borrow an immutable place"):
            successor.native(successor.DEFAULT_COMPILER, b"""
fn change(mut n:usize)->Unit = { n=usize_max() }
fn main()->Unit = {
 for i in 0..2 {
  change(mut i)
  print_num(i+1)
 }
}
""")

    def test_state_values_are_not_range_indices(self):
        data = self.source + b"""
fn proof_next(mut self:Compiler)->Unit = {
 for i in 0..self.stack.len {
  self.last_end=i
  print_num(i+1)
  print_num(1+self.last_end)
  print_num(self.stack[i].raw+1)
 }
}
"""
        code = successor.native(successor.DEFAULT_COMPILER, data, "--compiler").rsplit(b"sl_proof_next(", 1)[1]
        self.assertEqual(code.count(b"SL_NEXT_PROVEN("), 1)
        self.assertIn(b"SL_NEXT_PROVEN(v_i, ((size_t)1))", code)
        self.assertEqual(code.count(b"add("), 2)

    def test_typed_addition_and_conversions_keep_their_checks(self):
        code = successor.native(successor.DEFAULT_COMPILER, b"""
fn main()->Unit = {
 for i in 0..3 {
  let direct:usize=i+1
  let other:u16=u16(i)+1
  let j:usize=i
  print_num(direct)
  print_num(other)
  print_num(j+1)
  print_num(usize(i)+1)
  print_num(i+usize(1))
 }
}
""")
        self.assertEqual(code.count(b"SL_NEXT_PROVEN("), 1)
        self.assertIn(b"SL_NEXT_PROVEN(v_i, ((size_t)1))", code)
        self.assertEqual(code.count(b"add("), 4)
        self.assertIn(b"slop_int_u16_add(", code)

    @unittest.skipUnless(shutil.which(CC), "no C11 compiler")
    def test_maximum_successor_and_checked_compiler(self):
        program = b"""
fn each(lo hi:usize)->Unit = {
 for i in lo..hi {
  print_num(i+1)
  print_num(1+i)
  print_num(i+01)
  let alias=i
  print_num(alias+1)
  for j in i..i+1 {
   print_num(i+1)
   print_num(1+j)
  }
 }
}
fn main()->Unit = {
 let top=usize_max()
 print_num(top)
 each(0,3)
 each(4,2)
 each(top,top)
 each(top-2,top)
}
"""
        code = successor.native(successor.DEFAULT_COMPILER, program)
        self.assertEqual(code.count(b"SL_NEXT_PROVEN("), 5)
        self.assertIn(b"SL_NEXT_PROVEN(v_i, ((size_t)1))", code)
        self.assertIn(b"SL_NEXT_PROVEN(((size_t)1), v_i)", code)
        self.assertIn(b"add(v_i, ((size_t)1))", code)  # The spelling 01.
        self.assertIn(b"add(v_alias, ((size_t)1))", code)
        with tempfile.TemporaryDirectory() as tmp:
            compiler = successor.native(successor.DEFAULT_COMPILER, self.source, "--compiler")
            self.assertRegex(compiler, rb"SL_NEXT_PROVEN\(v_\w+, \(\(size_t\)1\)\)")
            checked = build(compiler, tmp, True)
            self.assertEqual(successor.native(checked, program), code)
            for keep in (True, False):
                output = subprocess.check_output([build(code, tmp, keep)], timeout=5)
                top, *values = map(int, output.splitlines())
                self.assertIn(top, (2**32 - 1, 2**64 - 1))
                self.assertEqual(values, [n for n in (1, 2, 3, top - 1, top) for _ in range(6)])

    @unittest.skipUnless(shutil.which(CC), "no C11 compiler")
    def test_other_additions_still_signal_overflow(self):
        code = successor.native(successor.DEFAULT_COMPILER, b"""
fn main(in src:[u8])->Unit = {
 let top=usize_max()
 if src.len==0 then print_num(top+1)
 else if src.len==1 then { for i in top-1..top { print_num(i+2) } }
 else if src.len==2 then { for i in top-1..top { print_num(i+1+1) } }
 else if src.len==3 then { for i in top-1..top { print_num(1+(1+i)) } }
 else if src.len==4 then { for i in top+1..0 { print_num(i) } }
 else if src.len==5 then { for i in 0..top+1 { print_num(i) } }
 else if src.len==6 then {
  let mut j=top
  while j>0 decreases j {
   print_num(j+1)
   j=j-1
  }
 } else { for i in 0..1 { print_num(1+top) } }
}
""")
        self.assertEqual(code.count(b"SL_NEXT_PROVEN("), 2)  # Only the two inner successors.
        self.assertEqual(code.count(b"add("), 8)
        with tempfile.TemporaryDirectory() as tmp:
            for keep in (False, True):
                exe = build(code, tmp, keep)
                for count in range(8):
                    result = subprocess.run([exe], input=b"x" * count, capture_output=True, timeout=5, check=False)
                    self.assertEqual((result.returncode, result.stdout, result.stderr),
                                     (2, b"", b"Slop runtime error: addition overflow\n"))


if __name__ == "__main__":
    unittest.main()
