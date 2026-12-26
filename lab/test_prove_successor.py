"""Check the successor selector and run both C expansions near SIZE_MAX."""

import json
import random
import re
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
        self.assertEqual(report["proved"], ["mark_successors", "mark_counters", "mark_pass_counters"])
        self.assertEqual(report["pass_rule_sha256"], successor.PASS_RULE)
        self.assertEqual(set(report["checks"]), {"32", "64"})
        for bits, check in report["checks"].items():
            self.assertEqual(check["usize_max"], 2**int(bits) - 1)
            for goal in ("exact emission in either order", "strict upper bound",
                         "one increment per completed pass", "strict guard leaves room on the last pass",
                         "exit at the limit leaves room on the last pass", "helper already advanced leaves room on the last pass",
                         "i+1 fits usize", "1+i fits usize", "n+1 fits usize", "1+n fits usize"):
                self.assertIn(goal, check["goals"])

    def test_equivalent_rules(self):
        successor.verify(self.mutate("mark_next_pair", 'is_kind(cursor,KVariable) && spelling(cursor,0)==name',
                                     '!(!is_kind(cursor,KVariable) || spelling(cursor,0)!=name)'))
        successor.verify(self.mutate("proven_next", "marked_one(child(id,0)) || marked_one(child(id,1))",
                                     "marked_one(child(id,1)) || marked_one(child(id,0))"))

    def test_selection_and_hook_mutations(self):
        for name, old, new, reason in (
            ("mark_next_pair", "spelling(cursor,0)==name", "true", "mark only the direct pair counterexample"),
            ("mark_next_pair", 'is_kind(one,KNumber)', "true", "operand shape before reading"),
            ("mark_next_pair", 'spelling(one,0)=="1"', "true", "mark only the direct pair"),
            ("mark_next_pair", 'spelling(one,0)=="1"', 'spelling(one,0)=="2"', "unsupported successor predicate"),
            ("mark_next_pair", "note_number(child(one,0),1)", "note_number(one,1)", "unsupported successor marker"),
            ("mark_next", "right,left,name", "left,right,name", "unsupported successor traversal"),
            ("mark_next_body", "mark_next(id,index)", "mark_next(id,spelling(id,0))", "unsupported successor traversal"),
            ("mark_successors", "3..arity", "2..arity", "unsupported successor body roots"),
            ("marked_one", "==1", "!=1", "exact emission in either order"),
            ("proven_next", "||", "&&", "exact emission in either order"),
            ("locate_exits", 'k==KRangeLoop { mark_successors', 'k==KLoop { mark_successors',
             "unsupported successor hook"),
            ("locate_exits", "mark_counters(id,i)", "mark_counters(id,i+1)", "unsupported successor hook"),
            ("locate_exits", "is_kind(part,KRangeLoop)", "is_kind(part,KLoop)", "unsupported successor hook"),
            # Nothing else may mark an addition.
            *(("check_try", " let input=child(id,0)\n", f" let input=child(id,0)\n {name}({rest})\n",
               f"unexpected callers of {name}") for name, rest in (
                ("mark_counter", 'id,0,1,"n"'), ("mark_step", 'id,"n"'), ("note_number", "child(input,0),1"))),
            ("mark_counters", "j+1", "loop", "review the counter rule in mark_counters"),
            ("starts_at_zero", '=="usize"', '!="u8"', "review the counter rule in starts_at_zero"),
            ("zero", '"0"', '"9"', "review the counter rule in zero"),
            ("mark_counter", "==0 decreases", "<2 decreases", "review the counter rule in mark_counter"),
            ("mark_counter", "j==loop && ", "", "review the counter rule in mark_counter"),
            ("mark_counter", ",name)==1", ",name)>0", "review the counter rule in mark_counter"),
            ("writes_of", " || is_kind(id,KBorrowMut)", "", "review the counter rule in writes_of"),
            ("writes_of", "is_kind(id,KStore)", "true", "review the counter rule in writes_of"),
            ("mark_step", "k!=KLoop && ", "", "review the counter rule in mark_step"),
            ("counter_room", "!writes_name(test,cursor)", "true", "review the loop counter pass"),
            ("pass_counter", "site!=usize_max()", "true", "review the loop counter pass"),
            ("counter_site", "k==KLoop || ", "", "review the loop counter pass"),
            ("sequence", "mark_pass_counters(id,first,i)", "mark_pass_counters(id,0,i)", "review the loop counter pass"),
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

    def additions(self, body, before="", ty="usize"):
        """Compile a function. Name the counters it steps without a check and count all additions to n and m."""
        code = successor.native(successor.DEFAULT_COMPILER, f"""{before}
fn next(mut n:{ty})->{ty} = {{ n=n+9
 n }}
fn f(v:Bytes,k:usize)->Unit = {{
{body}
}}
fn main()->Unit = f(arg(0),argc())
""".encode()).split(b"\nSL_LOCAL void slop_body_f(")[1].split(b"\nSL_LOCAL ")[0]
        found = re.findall(rb"^v_([nm]) = (SL_NEXT_PROVEN|add|slop_int_\w+)\(", code, re.M)
        return "".join(name.decode() for name, op in found if op == b"SL_NEXT_PROVEN"), len(found)

    def test_a_counter_of_passes_needs_no_check(self):
        for body in ("for i in 0..v.len { if v[i]==65 { n=n+1 } }",
                     "for i in k..v.len { n=1+n }",
                     "for i in 0..v.len {\n n=n+1\n if v[i]==66 { break }\n if v[i]==67 { continue }\n if v[i]==68 { return () }\n }",
                     "print_num(n)\n let later=n+7\n for i in n..v.len {\n print_num(n+k)\n n=n+1\n print_num(n)\n }",
                     "for i in 0..v.len { match o {\n A(x) => { n=n+1 },\n B => ()\n } }",
                     "for i in 0..v.len { scratch { if i>3 then { print_num(i) } else { n=n+1 } } }"):
            for start in ("let mut n=0", "let mut n:usize=0"):
                with self.subTest(body=body, start=start):
                    self.assertEqual(self.additions(f" {start}\n let o=if k>1 then A(k) else B\n {body}",
                                                    "type Option = A(usize) | B"), ("n", 1))
        for body, found in ((" let mut n=0\n let mut m=0\n for i in 0..v.len { if v[i]>9 then { n=n+1 } else { m=m+1 } }", ("nm", 2)),
                            # Every run of the outer loop starts a new counter.
                            (" for j in 0..k {\n let mut n=0\n for i in 0..v.len { n=n+1 }\n print_num(n)\n }", ("n", 1)),
                            # Only the first loop starts at 0.
                            (" let mut n=0\n for i in 0..v.len { n=n+1 }\n for i in 0..v.len { n=n+1 }\n n=n+1", ("n", 3))):
            with self.subTest(body=body):
                self.assertEqual(self.additions(body), found)
        for before in range(3):
            for between in (15, 16, 17):
                with self.subTest(before=before, between=between):
                    body = " print_num(k)\n" * before + " let mut n=0\n" + " print_num(n)\n" * between
                    self.assertEqual(self.additions(body + " for i in 0..v.len { n=n+1 }"), ("n" * (between < 17), 1))

    def test_room_for_a_counter_on_the_last_pass(self):
        prefix = " let mut n=0\n let mut i=0\n"
        for body in ("while i<v.len decreases v.len-i { i=i+2\n n=n+1 }",
                     "while i<k && n!=9 decreases k-i { n=n+1\n i=i+1 }",
                     "while i<k decreases k-i { n=n+1\n break }",
                     "while i<k decreases k-i { if n==3 { n=n-1 } else { n=n+1 }\n i=i+1 }",
                     "while i!=k decreases k-n { if i>k || n==k { return () }\n n=n+1 }",
                     "for j in 0..k { if n==3 { n=0 } else { n=n+1 } }"):
            with self.subTest(body=body):
                self.assertEqual(self.additions(prefix + body)[0], "n")
        for body in ("while i<=k decreases k-i { n=n+1\n break }",
                     "while i<k && next(mut i)>0 decreases k-i { n=n+1\n i=i+1 }",
                     "while i<k decreases next(mut i)-i { n=n+1\n i=i+1 }",
                     "while i<k decreases k-i { n=n+1\n print_num(next(mut n))\n i=i+1 }",
                     "while i<k decreases k-i { n=n+1\n n=n+1\n i=i+1 }",
                     "while i<k decreases k-i { for j in 0..k { n=n+1 }\n i=i+1 }",
                     "while i!=k decreases k-n { if n==k { n=n+1\n return () } }",
                     "while i!=k decreases k-n { if i>k && n==k { return () }\n n=n+1 }",
                     "while i<k decreases k-i { n=n+1\n n=n-%1\n i=i+1 }",
                     "while i<k decreases k-i { n=n+1\n n=k\n i=i+1 }"):
            with self.subTest(body=body):
                self.assertEqual(self.additions(prefix + body)[0], "")

    def test_other_counters_keep_their_check(self):
        for body in ("for i in 0..v.len {\n n=n+1\n n=n+1\n }",
                     "for i in 0..v.len { if v[i]==65 then { n=n+1 } else { n=n+1 } }",
                     "for i in 0..v.len {\n n=n+1\n if v[i]==65 { n=k }\n }",
                     "for i in 0..v.len {\n n=n+1\n print_num(next(mut n))\n }",
                     "for i in 0..next(mut n) { n=n+1 }",
                     "for i in 0..v.len { for j in 0..k { n=n+1 } }",
                     "for i in 0..v.len {\n let mut j=k\n while j>0 decreases j {\n j=j-1\n n=n+1\n }\n }",
                     "print_num(next(mut n))\n for i in 0..v.len { n=n+1 }",
                     "n=k\n for i in 0..v.len { n=n+1 }",
                     "if k>1 { n=k }\n for i in 0..v.len { n=n+1 }",
                     "for j in 0..k { n=n+1\n for i in 0..v.len { n=n+1 } }",
                     "for i in 0..v.len { n=n+2 }", "for i in 0..v.len { n=n+i }", "for i in 0..v.len { n=k+1 }",
                     "for i in 0..v.len { n=n+1+i }", "for i in 0..v.len { n=n+01 }",
                     "for i in 0..v.len { n=if v[i]==65 then n+1 else n }"):
            with self.subTest(body=body):
                self.assertEqual(self.additions(f" let mut n=0\n {body}")[0], "")
        loop = "\n for i in 0..v.len { n=n+1 }"
        for start in ("let mut n=1", "let mut n=k", "let mut n=v.len-v.len", "let mut n=00", "let mut n=0+0"):
            with self.subTest(start=start):
                self.assertEqual(self.additions(f" {start}{loop}"), ("", 1))
        self.assertEqual(self.additions(f" let mut n:u8=0{loop}", ty="u8"), ("", 1))
        # The first of these loops is in a block of its own.
        self.assertEqual(self.additions(f" let mut n=0\n if k>1 {{{loop} }}{loop}"), ("", 2))

    @unittest.skipUnless(shutil.which(CC), "no C11 compiler")
    def test_counters_in_random_loops_never_pass_the_number_of_passes(self):
        rng = random.Random(32)

        def block(depth, counters, looping):
            """Write random statements. They step, set or read the counters in scope and nest up to `depth` deep."""
            lines = []
            for _ in range(rng.randint(1, 3)):
                name = f"n{next(numbers)}"
                other = rng.choice(counters or ["k"])
                kind = rng.choice(("use", "leave", "if", "while", "count", "count", "count") if depth else ("use", "leave"))
                if kind == "use" and counters:
                    lines.append(rng.choice((f"{other}={other}+1", f"{other}={rng.choice(counters)}+1", f"{other}=k",
                                             f"up(mut {other})", f"print_num({other})", f"print_num({other}+k)")))
                elif kind == "leave" and looping:
                    lines.append(f"if k%{rng.randint(2, 5)}==1 {{ {rng.choice(('break', 'continue'))} }}")
                elif kind == "if":
                    lines += [f"if k%{rng.randint(2, 4)}=={rng.randint(0, 1)} {{", *block(depth - 1, counters, looping), "}"]
                elif kind == "while":
                    lines += [f"let mut {name}=3", f"while {name}>0 decreases {name} {{", f"{name}={name}-1",
                              *block(depth - 1, counters, True), "}"]
                elif kind == "count":
                    counter = f"n{next(numbers)}"
                    step = rng.choice([f"{counter}={counter}+1"]*3 + [f"{counter}=1+{counter}", f"{counter}={counter}+2"])
                    if rng.random() < .3:
                        step = f"if k%{rng.randint(2, 4)}=={rng.randint(0, 1)} {{ {step} }}"
                    if rng.random() < .1:
                        step = f"for n{next(numbers)} in 0..{rng.randint(1, 3)} {{ {step} }}"
                    seen = rng.choice((counters, counters, [*counters, counter]))
                    before, inside, after = (block(depth - 1, names, flag) if rng.random() < .5 else []
                                             for names, flag in ((seen, looping), (seen, True), (seen, True)))
                    span = rng.choice(("0..k%7", "0..5", "3..k", f"{other}..{other}+4", f"{other}..6"))
                    lines += [f"let mut {counter}{rng.choice(('', ':usize'))}={rng.choice('00001k')}", *before,
                              f"for {name} in {span} {{",
                              *inside, step, *after, "}"]
                    counters = [*counters, counter]
            return lines or ["()"]

        numbers = iter(range(10**9))
        functions = [f"fn f{i}(k:usize)->Unit = {{\n" + "\n".join(block(3, [], False)) + "\n}\n" for i in range(200)]
        source = "fn up(mut n:usize)->Unit = { n=n+1 }\n" + "".join(functions) + "fn main()->Unit = {\n for k in 0..13 {\n"
        source += "".join(f"f{i}(k)\n" for i in range(len(functions))) + "}\n}\n"
        code = successor.native(successor.DEFAULT_COMPILER, source.encode())
        # Compare each counter without a check to the number of passes that its loop has finished.
        code = re.sub(rb"(size_t (v_n\d+) = .*;\nsize_t stop = .*;\n)", rb"\1const size_t *now = &\2, first = \2;\n", code)
        code, marked = re.subn(rb"(v_n\d+) = SL_NEXT_PROVEN\((?:\(\(size_t\)1\), )?\1(?:, \(\(size_t\)1\))?\)",
                               rb'require(\1 <= *now - first, "ahead of the loop"); \1 = \1 + 1', code)
        self.assertNotIn(b"SL_NEXT_PROVEN", code)
        checked = len(re.findall(rb"(v_n\d+) = add\((?:\(\(size_t\)1\), )?\1\b", code))
        self.assertGreater(min(marked, checked), 100)
        with tempfile.TemporaryDirectory() as tmp:
            ran = subprocess.run([build(code, tmp, False)], capture_output=True, timeout=20)
        self.assertEqual((ran.returncode, ran.stderr), (0, b""))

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
