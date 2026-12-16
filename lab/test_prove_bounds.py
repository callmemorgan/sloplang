"""Source mutations and native comparisons for immutable, bounded byte reads."""

from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from lab import prove_bounds as bounds


CC = os.environ.get("CC", "cc")


def build(code, directory, keep):
    exe = Path(directory) / ("checked" if keep else "optimized")
    flags = ["-DSLOP_KEEP_CHECKS"] if keep else []
    subprocess.run([CC, "-std=c11", "-Ibootstrap", *flags, "-x", "c", "-", "-o", exe],
                   cwd=bounds.ROOT, input=code, check=True, timeout=60)
    return exe


@unittest.skipUnless(bounds.DEFAULT_COMPILER.is_file(), "run make check to build slopc")
class RangeProof(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = bounds.compiler_source().encode()
        cls.functions = {fn.children[0].text(cls.source): fn
                         for fn in bounds.declarations(bounds.DEFAULT_COMPILER, cls.source)
                         if fn.kind == "function"}

    def mutate(self, name, old, new):
        fn = self.functions[name]
        text = fn.text(self.source).replace("\r\n", "\n")
        self.assertEqual(text.count(old), 1)
        return self.source[:fn.start] + text.replace(old, new).encode() + self.source[fn.end:]

    def test_proof_report(self):
        proc = subprocess.run([sys.executable, "-m", "lab.prove_bounds", "--compiler", "build/slopc"],
                              cwd=bounds.ROOT, capture_output=True, check=True)
        report = json.loads(proc.stdout)
        self.assertEqual(report["proved"], ["mark_range", "mark_guarded"])
        self.assertEqual(report["supporting_loops"], ["find_local", "rewind_locals"])
        self.assertEqual(report["compiler_source_sha256"], sha256(self.source).hexdigest())
        self.assertEqual(report["slopc_sha256"], sha256(bounds.DEFAULT_COMPILER.read_bytes()).hexdigest())
        self.assertTrue(report["assumes"] and report["unproved"])
        self.assertEqual(set(report["checks"]), {"32", "64"})
        for width, check in report["checks"].items():
            self.assertEqual(check["usize_max"], 2**int(width) - 1)
            for goal in ("exact immutable range read", "increment fits usize", "inductive invariant",
                         "empty and reversed ranges skip the body", "elided index in bounds",
                         "exact immutable guarded read", "guarded index in bounds",
                         "empty input and end position skip the guarded read",
                         "local lookup index in bounds", "zero means no binding",
                         "most recent matching binding", "rewind restores the saved count"):
                self.assertIn(goal, check["goals"])

    def test_equivalent_predicates(self):
        data = self.mutate("mark_range", 'local_type(src)=="Bytes" && !writable(src)',
                           '!(writable(src) || local_type(src)!="Bytes")')
        data = "// ✓\n".encode() + data + b"\nfn unrelated()->Bool = true\n"
        data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        self.assertEqual(bounds.verify(data)["compiler_source_sha256"], sha256(data).hexdigest())
        bounds.verify(self.mutate("mark_guarded", 'local_type(index)=="usize" && !writable(index)',
                                  '!(writable(index) || local_type(index)!="usize")'))
        bounds.verify(self.mutate("mark_guarded", 'k=="branch" && op==">="', 'op==">=" && k=="branch"'))

    def test_guard_selection_mutations(self):
        for old, new, reason in (
            ('tag(test)=="compare"', "true", "child shape before inspection"),
            ("arity(test)==3", "true", "child shape before inspection"),
            ('tag(child(test,0))=="variable"', "true", "guard operands have names"),
            ('tag(child(test,2))=="length"', "true", "child shape before inspection"),
            ('spelling(child(test,2),1)=="len"', "true", "exact immutable guarded read"),
            ('op=="<"', 'op=="<="', "exact immutable guarded read"),
            ('op==">=" && (', 'op==">" && (', "exact immutable guarded read"),
            ('k=="both"', 'k=="either"', "exact immutable guarded read"),
            ('k=="either"', 'k=="both"', "exact immutable guarded read"),
            ('local_type(index)=="usize"', "true", "exact immutable guarded read"),
            ('local_type(src)=="Bytes"', "true", "exact immutable guarded read"),
            ("!writable(index)", "true", "exact immutable guarded read"),
            ("!writable(src)", "true", "exact immutable guarded read"),
            ('k=="branch" && op==">="', 'op==">="', "only a branch has an else child"),
            ('k=="branch" && op==">="', 'k=="branch" && op=="<"', "guarded index in bounds counterexample"),
            ("then 2 else 1", "then 1 else 2", "unsupported mark_guarded traversal"),
            ("child(id,arm)", "child(id,0)", "unsupported mark_guarded traversal"),
            ("child(id,arm),src,index", "child(id,arm),index,src", "unsupported mark_guarded traversal"),
        ):
            with self.subTest(old=old, new=new), self.assertRaisesRegex(ValueError, reason):
                bounds.verify(self.mutate("mark_guarded", old, new))

    def test_guard_context_and_lowering_mutations(self):
        for name, old, new, reason in (
            ("check_stmt", "mark_guarded(id)", "mark_guarded(child(id,1))", "unsupported guarded read hook"),
            ("check_as", "mark_guarded(id)", "()", "unexpected callers"),
            ("check_op", "mark_guarded(id)", "mark_guarded(first)", "unsupported guarded read hook"),
            ("check_local", "let ty=local_type", "note_number(child(id,0),1)\n let ty=local_type",
             "review extra numeric annotations"),
            ("spelling", "child(id,index)", "child(id,0)", "review spelling lookup"),
            ("check_call", "mutable_arg(decl,i+skip)", "false", "review mutable argument"),
            ("check_place", "!writable(name)", "false", "review mutable loans"),
            ("inspect", ",slot,i==0", ",false,i==0", "review writable parameter"),
            ("operation", "($0$1$2)", "($2$1$0)", "guard lowering"),
            ("field_format", "v_$0.len", "(v_$0.len+1)", "guard lowering"),
            ("render", "operand(id,0)", "operand(id,1)", "guard test slot"),
            ("write_stmt", r"if $? {\n$1", r"if $? {\n$2", "guard lowering"),
            ("write_expr", "($0 ? $1 : $2)", "($0 ? $2 : $1)", "guard lowering"),
            ("write_expr", "($0 && $1)", "($0 & $1)", "guard lowering"),
            ("write_expr", "($0 || $1)", "($0 && $1)", "guard lowering"),
            ("write_expr", "sub($0, $1)", "SL_AT_PROVEN($0,$1)", "unexpected use"),
            ("prepare", "prepare_choice(id,k)", 'prepare_choice(id,"both")', "guard lowering"),
            ("prepare_choice", r"if $? {\n", r"if (!$0) {\n", "fallible guard lowering"),
            ("prepare_choice", "choose_value(id,1)", "choose_value(id,2)", "fallible guard lowering"),
            ("choose_value", "child(id,index)", "child(id,1)", "fallible arm lowering"),
            ("lower", "needs_temp(id,i)", "true", "review eager evaluation"),
            ("needs_temp", 'k=="slice"', 'k=="branch"', "review eager evaluation"),
            ("needs_temp", 'k=="method"', 'k=="both"', "review eager evaluation"),
        ):
            with self.subTest(name=name, old=old), self.assertRaisesRegex(ValueError, reason):
                bounds.verify(self.mutate(name, old, new))

    def test_selection_and_lowering_mutations(self):
        for name, old, new, reason in (
            ("mark_range", "!writable(src)", "true", "exact immutable range read counterexample"),
            ("mark_range", 'local_type(src)=="Bytes"', "true", "exact immutable range read"),
            ("mark_range", 'tag(stop)=="length"', "true", "child shape before inspection"),
            ("mark_range", "3..arity(id)", "1..arity(id)", "unsupported mark_range traversal"),
            ("mark_range_reads", "spelling(id,0)==src", "true", "exact immutable range read"),
            ("mark_range_reads", 'tag(child(id,1))=="variable"', "true", "child shape before inspection"),
            ("mark_range_reads", "spelling(child(id,1),0)==index", "false", "empty marking domain"),
            ("mark_range_reads", "spelling(child(id,1),0)==index", "true", "exact immutable range read"),
            ("mark_range_reads", "note_number(child(id,0),1)", "note_number(id,1)",
             "unsupported mark_range_reads"),
            ("bind", 'local_type(name)==""', "true", "review shadowing"),
            ("check_stmt", "need(writable(name)", "need(true", "review assignment"),
            ("check_stmt", 'bind(target,ty,k=="mutable",false)', "bind(target,ty,false,false)",
             "review assignment"),
            ("check_stmt", 'bind(child(id,0),"usize",false,false)',
             'bind(child(id,0),"usize",true,false)', "unsupported range setup"),
            ("write_expr", "number_of(child(id,0))==1", "number_of(child(id,0))!=1", "only marked reads"),
            ("emit_loop", "v_$0 < stop", "v_$0 <= stop", "empty and reversed ranges"),
            ("emit_loop", "++v_$0", "--v_$0", "unsupported range template"),
        ):
            with self.subTest(name=name, new=new), self.assertRaisesRegex(ValueError, reason):
                bounds.verify(self.mutate(name, old, new))

    def test_host_tables_and_state_writes(self):
        for name, old, new, reason in (
            ("host_services", '"baseline"', '"baseline writable"', "prelude shadows"),
            ("push_local", "name ty:Bytes", "ty name:Bytes", "local table lookup"),
            ("push_local", "name,ty,can_write", "name,ty,false", "local table lookup"),
            ("find_local", "].name!=name", "].name==name", "local table lookup"),
            ("find_local", "i-1].name", "i].name", "local table lookup"),
            ("find_local", "i=i-1", "i=i-2", "local table lookup"),
            ("local_type", "].ty", "].name", "local table lookup"),
            ("writable", "i>0 &&", "i>0 ||", "local table lookup"),
            ("rewind_locals", "len>count", "len>=count", "local scope rewind"),
            ("store_node", 'false,false,"",0,0', 'false,false,"",1,0', "initial numeric markers"),
            ("clone_tree", 'node.sealed,"",0,0', 'node.sealed,"",1,0', "initial numeric markers"),
            ("note", ".number=0", ".number=1", "numeric marker storage"),
            ("note_number", "n value:usize", "value n:usize", "numeric marker storage"),
            ("number_of", "self.nodes[n].number", "self.nodes[n].count", "numeric marker storage"),
            ("check_stmt", 'k=="bind" && hosted()', 'k=="mutable" && hosted()', "review assignment"),
            ("check_stmt", "then check_store(id)", "then ()", "compiler state stores"),
            ("check_store", "check_state_field(place,true)", "check_state_field(place,false)", "state stores"),
            ("check_store", "check_table(child(slot,0),true)", "check_table(child(slot,0),false)", "state stores"),
            ("check_table", "check_state_field(n,writing)", "check_state_field(n,false)", "state write permission"),
            ("check_state_field", "!writing", "true", "state write permission"),
            ("state_type", "hosted()", "compiler_mode()", "context fields"),
            ("hosted", '"baseline"', '"other"', "context fields"),
            ("context_type", 't=="in Parser"', 't=="Bytes"', "context fields"),
            ("write_expr", "SL_VEC_AT($T, $0, ($1))", "at($0, $1)", "guard lowering"),
        ):
            with self.subTest(name=name, new=new), self.assertRaisesRegex(ValueError, reason):
                bounds.verify(self.mutate(name, old, new))

    def test_state_fields_and_slots_are_not_local_byte_ranges(self):
        # Only the local snapshot is stable after the state field changes.
        data = self.source + b"""
fn proof_ranges(mut self:Compiler)->Unit = {
 let s=self.input
 for i in 0..s.len {
  self.input=""
  write_byte(s[i])
 }
 for i in 0..self.input.len { write_byte(s[i]) }
 let j=0
 if j<self.input.len then write_byte(s[j]) else ()
 for i in 0..self.stack.len { print_num(self.stack[i]) }
}
"""
        code = bounds.native(bounds.DEFAULT_COMPILER, data, "--compiler").rsplit(b"sl_proof_ranges(", 1)[1]
        self.assertEqual(code.count(b"SL_AT_PROVEN("), 1)
        self.assertIn(b"SL_AT_PROVEN(v_s, v_i)", code)
        self.assertIn(b"at(v_s, v_i)", code)
        self.assertIn(b"at(v_s, v_j)", code)
        self.assertIn(b"SL_VEC_AT(size_t, v_self->f_stack, (v_i))", code)

    def test_baseline_and_local_writes_are_rejected(self):
        for stmt, reason in (
            ("let mut prior=baseline()", "cannot bind Unit or a loan"),
            ('let prior=baseline()\n prior.input=""', "read-only compiler context"),
            ("let prior=baseline()\n prior.nodes[0].number=0", "read-only compiler context"),
            ("let s=self.input\n s[0]=0", "fields and slices are read-only"),
        ):
            probe = f"\nfn probe_state(mut self:Compiler)->Unit = {{\n {stmt}\n}}\n"
            with self.subTest(stmt=stmt), self.assertRaisesRegex(ValueError, reason):
                bounds.native(bounds.DEFAULT_COMPILER, self.source + probe.encode(), "--compiler")

    def test_inconclusive_or_untrusted(self):
        with patch.object(bounds.z3.Solver, "check", return_value=bounds.z3.unknown):
            with self.assertRaisesRegex(ValueError, "unknown"):
                bounds.verify(self.source)
        with patch.object(bounds.z3.Solver, "check", return_value=bounds.z3.unsat):
            with self.assertRaisesRegex(ValueError, "empty marking domain"):
                bounds.verify(self.source)
            with self.assertRaisesRegex(ValueError, "unreachable local lookup path"):
                bounds.Proof(64).bindings()
        with self.assertRaisesRegex(ValueError, "unsupported selection predicate"):
            bounds.verify(self.mutate("mark_range", "!writable(src)", "true || has_self(src)"))
        with self.assertRaisesRegex(ValueError, "compile "):
            bounds.verify(self.source + b"\nfn unrelated()->Bool = 0\n")
        runtime = (bounds.ROOT / "bootstrap/runtime.h").read_bytes()
        with patch.object(Path, "read_bytes", return_value=runtime.replace(b"data[(i)]", b"data[(i)+1]")):
            with self.assertRaisesRegex(ValueError, "changed byte access"):
                bounds.check_runtime()

    def test_only_matching_reads_are_marked(self):
        code = bounds.native(bounds.DEFAULT_COMPILER, b"""
type Limit = {len:usize}
fn main(in s:[u8])->Unit = {
 let t=s
 let n=Limit(s.len)
 let mut m=s
 for i in 0..s.len {
  let j=i
  write_byte(s[i])
  write_byte(s[j])
  write_byte(t[i])
  write_byte(s[i+1])
  for k in 1..t.len {
   write_byte(s[i])
   write_byte(t[k])
   write_byte(t[i])
   write_byte(s[k])
  }
 }
 for i in 0..m.len { write_byte(m[i]) }
 for i in 0..n.len { write_byte(s[i]) }
 for i in s.len..0 { write_byte(s[i]) }
 for i in 0..s.len+1 { write_byte(s[i]) }
 let i=0
 write_byte(s[i])
}
""")
        self.assertEqual(code.count(b"SL_AT_PROVEN("), 3)
        self.assertEqual(code.count(b"SL_AT_PROVEN(v_s, v_i)"), 2)
        self.assertEqual(code.count(b"SL_AT_PROVEN(v_t, v_k)"), 1)
        self.assertEqual(code.count(b"at(v_"), 10)

    def test_rebinding_and_shadowing_are_rejected(self):
        for stmt, reason in (
            ("i=1", "immutable binding"), ('s=""', "immutable binding"),
            ("let i=0", "duplicate local"), ('let s=""', "duplicate local"),
            ("for i in 0..2 { write_byte(s[i]) }", "duplicate local"),
            ("match Item(0) { Item(i) => write_byte(s[i]) }", "duplicate local"),
        ):
            data = 'type Value = Item(usize)\nfn main(in s:[u8])->Unit = { for i in 0..s.len {\n'
            data += stmt + "\nwrite_byte(s[i])\n} }\n"
            with self.subTest(stmt=stmt), self.assertRaisesRegex(ValueError, reason):
                bounds.native(bounds.DEFAULT_COMPILER, data.encode())

    def test_writable_parameters_never_receive_a_marker(self):
        # Writable Bytes slots may be rebound. The slice form may instead
        # be rejected as an unsupported parameter mode.
        for param in ("mut s:Bytes", "mut s:[u8]"):
            data = f"fn sweep({param})->Unit = {{ for i in 0..s.len {{ write_byte(s[i]) }} }}\n"
            try:
                code = bounds.native(bounds.DEFAULT_COMPILER, data.encode() + b"fn main()->Unit = ()")
            except ValueError as error:
                self.assertEqual(param, "mut s:[u8]")
                self.assertIn("unsupported parameter type or mode", str(error))
            else:
                self.assertNotIn(b"SL_AT_PROVEN(", code)
                self.assertIn(b"at(v_s, v_i)", code)

    @unittest.skipUnless(shutil.which(CC), "no C11 compiler")
    def test_native_empty_reversed_and_varying_ranges(self):
        code = bounds.native(bounds.DEFAULT_COMPILER, b"""
fn fold(s:Bytes,lo:usize)->usize = {
 let mut total=0
 for i in lo..s.len {
  if i==1 then { continue } else ()
  if i==11 then { break } else ()
  total=total+widen(s[i])
 }
 total
}
fn main(in s:[u8])->Unit = {
 print_num(fold(s,0))
 print_num(fold(s,3))
 print_num(fold(s,s.len))
 print_num(fold(s,usize_max()))
 for i in 0..s.len { write_byte(s[i]) }
}
""")
        self.assertEqual(code.count(b"SL_AT_PROVEN(v_s, v_i)"), 2)
        with tempfile.TemporaryDirectory() as tmp:
            variants = [build(code, tmp, keep) for keep in (False, True)]
            for data in (b"", b"x", b"abc", bytes(range(256)), b"a" * 4097):
                total = sum(c for i, c in enumerate(data[:11]) if i != 1)
                expected = f"{total}\n{sum(data[3:11])}\n0\n0\n".encode() + data
                for exe in variants:
                    self.assertEqual(subprocess.check_output([exe], input=data, timeout=5), expected)

    @unittest.skipUnless(shutil.which(CC), "no C11 compiler")
    def test_native_failures_still_fire(self):
        code = bounds.native(bounds.DEFAULT_COMPILER, b"""
fn main(in src:[u8])->Unit = {
 let s="a"
 let t=""
 let mut m=s
 if src.len==0 then {
  for i in 0..m.len {
   m=""
   write_byte(m[i])
  }
 } else if src.len==1 then {
  for i in 0..s.len { write_byte(s[i+1]) }
 } else if src.len==2 then {
  for i in 0..s.len { write_byte(t[i]) }
 } else {
  for i in 1..s.len+1 { write_byte(s[i]) }
 }
}
""")
        self.assertNotIn(b"SL_AT_PROVEN(", code)
        with tempfile.TemporaryDirectory() as tmp:
            for keep in (False, True):
                exe = build(code, tmp, keep)
                for count in range(4):
                    proc = subprocess.run([exe], input=b"x" * count, capture_output=True, timeout=5)
                    self.assertEqual((proc.returncode, proc.stdout, proc.stderr),
                                     (2, b"", b"bootstrap failure: index out of range\n"))

    @unittest.skipUnless(shutil.which(CC), "no C11 compiler")
    def test_self_host_with_and_without_checks(self):
        code = bounds.native(bounds.DEFAULT_COMPILER, self.source, "--compiler")
        # Require actual range reads in the compiler, excluding its template.
        self.assertRegex(code, rb"SL_AT_PROVEN\(v_\w+, v_\w+\)")
        with tempfile.TemporaryDirectory() as tmp:
            for keep in (False, True):
                exe = build(code, tmp, keep)
                rebuilt = subprocess.check_output([exe, "--compiler"], input=self.source, timeout=30)
                self.assertEqual(sha256(rebuilt).digest(), sha256(code).digest())


if __name__ == "__main__":
    unittest.main()
