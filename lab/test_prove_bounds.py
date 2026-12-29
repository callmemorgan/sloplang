"""Source mutations and native comparisons for immutable, bounded byte reads."""

import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from bootstrap.program_test import CC
from lab import prove_bounds as bounds
from lab.compiler_test import CompilerEdits
from lab.proof_kinds import cases


def build(code, directory, keep):
    exe = Path(directory) / ("checked" if keep else "optimized")
    flags = ["-DSLOP_KEEP_CHECKS"] if keep else []
    subprocess.run([*CC, "-std=c11", "-Ibootstrap", *flags, "-x", "c", "-", "-o", exe],
                   cwd=bounds.ROOT, input=code, check=True, timeout=60)
    return exe


class MatchCases(unittest.TestCase):
    # Exercise the proof reader independently of the native checker's own
    # rejection of duplicate labels, missing cases and shared payloads.
    def dispatch(self, *arms):
        subject = ("variable", "f")
        return cases(("match", subject, *arms), "test", subject, {"A": None, "B": None, "C": "usize"})

    def test_shared_nullary_arms(self):
        zero, payload = ("number", "0"), ("variable", "n")
        grouped = ("arm", ("alternatives", "A", "B"), zero)
        single = ("arm", "C", "n", payload)
        self.assertEqual(self.dispatch(grouped, single), {
            "A": (None, zero), "B": (None, zero), "C": (payload, payload),
        })
        for arms in (
            (("arm", ("alternatives", "A"), zero), ("arm", "B", zero), single),
            (("arm", ("alternatives", "A", "B", "A"), zero), single),
            (("arm", ("alternatives", "A", "B", "D"), zero), single),
            (("arm", ("alternatives", "A", "B", "C"), zero),),
            (("arm", ("alternatives", "A", "B"), "n", zero), single),
            (grouped, ("arm", "A", zero), single),
            (grouped, ("arm", "C", zero)),
            (grouped,),
        ):
            with self.subTest(arms=arms), self.assertRaises(ValueError):
                self.dispatch(*arms)


@unittest.skipUnless(bounds.DEFAULT_COMPILER.is_file(), "run make check to build slopc")
class RangeProof(CompilerEdits, unittest.TestCase):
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
                         "only a branch with an else child can visit it", "no negative guard traversal without else",
                         "empty input and end position skip the guarded read",
                         "local lookup index in bounds", "zero means no binding",
                         "most recent matching binding", "rewind restores the saved count",
                         "inference checks only match arms", "inference visits every arm",
                         "inference never repeats an arm"):
                self.assertIn(goal, check["goals"])

    def test_equivalent_predicates(self):
        data = self.mutate("mark_range", 'binding_type(src)==TBytes && !writable(src)',
                           '!(writable(src) || binding_type(src)!=TBytes)')
        data = "// ✓\n".encode() + data + b"\nfn unrelated()->Bool = true\n"
        data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        self.assertEqual(bounds.verify(data)["compiler_source_sha256"], sha256(data).hexdigest())
        bounds.verify(self.mutate("mark_guarded", 'binding_type(index)==TUsize && !writable(index)',
                                  '!(writable(index) || binding_type(index)!=TUsize)'))
        bounds.verify(self.mutate("mark_guarded", 'k==KBranch && op==">="', 'op==">=" && k==KBranch'))

    def test_node_kind_equivalence_and_mutations(self):
        # Constructor order can change. Equality must still compare the tags
        # assigned by that declaration, never a fixed ordinal.
        changed = self.source.replace(b"KBorrowMut | KIndex | KSlice", b"KBorrowMut | KSlice | KIndex", 1)
        self.assertNotEqual(changed, self.source)
        bounds.verify(changed)
        for name, old, new, reason in (
            ("digits", "0123456789", "0123456788", "decimal tag emission"),
            ("emit_sum", "digits(i,10,1)", "digits(1,10,1)", "union constructor tags"),
            ("same_kind", "a==b", "a==a", "NodeKind equality"),
            ("same_kind", "a==b", "a!=b", "NodeKind equality"),
            ("is_kind", "node_kind(n)", "KIndex", "NodeKind equality"),
            ("proof_only", "KProve", "KCall", "proof-only kinds"),
            ("proof_only", "KGhost", "KBind", "proof-only kinds"),
            ("parse_kind", '"prove" then KProve', '"prove" then KCall', "parse_kind spelling"),
            ("parse_kind", '"index" then KIndex', '"index" then KSlice', "parse_kind spelling"),
            ("parse_kind", '"alternatives" then KAlternatives', '"alternatives" then KArm', "parse_kind spelling"),
            ("parse_kind", "name.len==5", "name.len==11", "parse_kind spelling or length"),
            ("parse_kind", '"slice" then KSlice', '"index" then KSlice', "parse_kind spelling"),
            ("parse_kind", '"both" then KBoth else KInvalid', '"both" then KBoth else KBranch',
             "parse_kind spelling guard or fallback"),
            ("kind_name", 'KIndex => "index"', 'KIndex => "slice"', "NodeKind spellings"),
            ("store_node", "kind==KInvalid", "kind==KNumber", "syntax event decoding"),
            ("store_node", '"private_record"', '"index"', "syntax event decoding"),
            ("store_node", '"static_callback"', '"callback"', "syntax event decoding"),
            ("store_node", "then KCallback", "then KRecord", "syntax event decoding"),
            ("store_node", "then KRecord", "then KIndex", "syntax event decoding"),
            ("store_node", ".restricted=true", ".restricted=false", "syntax event decoding"),
            ("store_node", "then KCall else", "then KIndex else", "syntax event decoding"),
            ("pipe_arguments", "count>=2", "count>=1", "pipe argument order"),
            ("pipe_arguments", "set(first,site)", "set(first,input)", "pipe argument order"),
            ("clone_tree", "node.restricted,NoFact", "false,NoFact", "constructor visibility"),
            ("clone_tree", "node.hidden,node.restricted", "false,node.restricted", "constructor visibility"),
            ("node_kind", "self.nodes[n].kind", "self.nodes[0].kind", "stored NodeKind"),
            ("append_node", "kind==KPublic", "kind==KIndex", "public syntax event"),
            ("append_node", "SyntaxNode(kind,", "SyntaxNode(KIndex,", "node kind storage"),
            ("clone_tree", "SyntaxNode(node.kind,", "SyntaxNode(KNumber,", "node kind storage"),
            ("lambda_body", "SyntaxNode(node.kind,", "SyntaxNode(KNumber,", "node kind storage"),
            ("lambda_body", "NodeId(item+offset)", "NodeId(item)", "lambda body copy"),
            ("lambda_body", "NoFact,0,node.link", "node.fact,0,node.link", "initial numeric markers"),
            ("lambda_parameter", "header_node(KValues,", "header_node(KIndex,", "synthetic header kind"),
            ("infer_result", "header_node(KTypeApply,", "header_node(KIndex,", "synthetic header kind"),
            ("bind_lambda", ".kind=KVariable", ".kind=KNumber", "lambda provider"),
            ("restore_lambda", ".count=count", ".count=1", "lambda provider"),
            ("fuse_filter", "NodeId(keep)", "NodeId(source)", "scoped filter"),
            ("fuse_filter", "2..count", "1..count", "scoped filter"),
            ("fuse_filter", "is_kind(id,KCall)", "is_kind(id,KIndex)", "scoped filter"),
            ("fuse_filter", "first=ChildOffset(first)", "first=ChildOffset(0)", "scoped filter"),
            ("restore_filters", ".count=count-1", ".count=count", "scoped filter"),
        ):
            with self.subTest(name=name, new=new), self.assertRaisesRegex(ValueError, reason):
                bounds.verify(self.mutate(name, old, new))

    def test_type_equality_and_fact_mutations(self):
        # Type equality depends on distinct variants and on the complete
        # key of any payload, even when two variants share a C layout.
        bounds.verify(self.mutate("type_code", "TBytes => 3", "TBytes => 70"))
        for name, old, new, reason in (
            ("type_code", "TBytes => 3", "TBytes => 04", "duplicate Type code"),
            ("type_info", '"usize","size_t"', '"usize","uint8_t"', "type_info key or C type"),
            ("type_info", 'TVector(key) => TypeInfo(key,"SlopVec")', 'TVector(key) => TypeInfo("","SlopVec")', "type_info key or C type"),
            ("same_type", "a==b", "same_form(a,b)", "type projections or equality"),
            ("same_type", "a==b", "type_key(a)==type_key(b)", "type projections or equality"),
            ("same_form", "type_code(b)", "type_code(a)", "type projections or equality"),
            ("type_key", ".key", ".native", "type projections or equality"),
            ("parse_type", '"Bytes" then TBytes', '"Bytes" then TUsize', "parse_type spelling"),
            ("parse_type", "key.len==5", "key.len==14", "parse_type spelling or length"),
            ("parse_type", "then TUnknown", "then TBytes", "parse_type spelling guard or fallback"),
            ("named_type", "then TVector(key)", "then TNamed(key)", "named type decoding"),
            ("type_at", "text(node)", "text(0)", "named type decoding"),
            ("declare", "parse_type(result)", "parse_type(name)", "prelude type conversion"),
            ("param_type", "&& staged_file(t)", "&& true", "parameter type conversion"),
            ("loan_type", "aggregate_owner(t)", "false", "writable parameter bindings"),
            ("param_type", "then TBytes", "then TByteView", "parameter type conversion"),
            ("param_type", '=="u8"', '!="u8"', "parameter type conversion"),
            ("slice_type", "TVectorView(", "TVector(", "parameter type conversion"),
            ("param_type", "then writable_slice(t)", "then slice_type(t)", "parameter type conversion"),
            ("writable_slice", "TSliceLoan(type_key(view))", "TBytes", "parameter type conversion"),
            ("slice_loan", "TSliceLoan(", "TVectorView(", "slice_loan type test"),
            ("vector", "TVector(", "TVectorLoan(", "vector type test"),
            ("read_type", "then TCompilerIn", "then TCompilerMut", "context or loan read type"),
            ("read_type", "then TVectorView(type_key(ty))", "then TBytes", "context or loan read type"),
            ("loan_type", "TRecordLoan(type_key(t))", "TBytes", "writable parameter bindings"),
            ("inspect", "loan_type(t)", "t", "writable parameter bindings"),
            ("takes_parameter", "is_kind(g,KValues)", "true", "writable parameter bindings"),
            ("union_result", "owner_result(t)", "true", "ownership of named results"),
            ("swap_remove", '=="swap_remove"', '=="set"', "swap removal dispatch"),
            ("is_fact", "==fact_code(f)", "!=fact_code(f)", "NodeFact equality"),
            ("fact_code", "NoFact => 0", "NoFact => 2", "duplicate NodeFact code"),
            ("node_fact", "self.nodes[n]", "self.nodes[0]", "numeric marker storage"),
            ("set_fact", "self.nodes[n].fact=fact", "self.nodes[0].fact=fact", "numeric marker storage"),
            ("inferred_type", "HasType(t) => t", "HasType(t) => TUsize", "numeric marker storage"),
            ("number_of", "NoFact => 0", "NoFact => 1", "numeric marker storage"),
            ("append_node", ".outer=ByteOffset(start)", ".fact=NumberFact(start)", "direct numeric marker"),
            ("check_local", "EmptyConstructor", "node_fact(id)", "direct numeric marker"),
            ("check_local", "let ty=binding_type", "set_fact(child(id,0),NumberFact(1))\n let ty=binding_type",
             "direct numeric marker"),
        ):
            with self.subTest(name=name, old=old), self.assertRaisesRegex(ValueError, reason):
                bounds.verify(self.mutate(name, old, new))

    def test_structural_equality_and_scalar_dispatch_mutations(self):
        for name, old, new, reason in (
            ("emit_sum", "arity(v)==2", "false", "union constructor tags"),
            ("variant_name", "spelling(child(d,i),0)", "spelling(child(d,1),0)", "union payload lookup"),
            ("member_type", "arity(child(d,i))==1", "arity(child(d,i))==2", "union payload lookup"),
            ("layout_end", "else arity(d)", "else arity(d)-1", "union layout bound"),
            ("emit_equality", "layout_end(d)", "layout_end(d)-1", "structural equality emitter"),
            ("emit_equality", "a.tag != b.tag", "a.tag == b.tag", "structural equality emitter"),
            ("emit_equality", "default: return true", "default: return false", "structural equality emitter"),
            ("emit_equality", "digits(i,10,1)", "digits(1,10,1)", "structural equality emitter"),
            ("emit_equality", "variant_name(d,i)", "variant_name(d,1)", "structural equality emitter"),
            ("emit_equality", 'write("equal(")', 'write("!equal(")', "structural equality emitter"),
            ("scalar", "t==TUsize", "t==TU8", "scalar comparison dispatch"),
            ("scalar", "t==TBytes", "true", "scalar comparison dispatch"),
            ("nominal_name", "!scalar(t)", "scalar(t)", "scalar comparison dispatch"),
            ("type_id", "if nominal_name(t)", "if true", "scalar comparison dispatch"),
            ("write_expr", "type_id(t)==0", "type_id(t)!=0", "comparison lowering"),
            ("write_expr", 'spelling(id,1)=="=="', 'spelling(id,1)=="!="', "comparison lowering"),
            ("write_expr", 'render(id,"($0, $2))")', 'render(id,"($0, $0))")', "comparison lowering"),
        ):
            with self.subTest(name=name, old=old), self.assertRaisesRegex(ValueError, reason):
                bounds.verify(self.mutate(name, old, new))

    def test_shared_labels_and_body_mutations(self):
        # Grouping and ordering can change without altering a case's body.
        bounds.verify(self.mutate("check_as", "KBoth | KEither", "KEither | KBoth"))
        bounds.verify(self.mutate("write_expr", "KLength | KField", "KLength => render(id,field_format(id,false)), KField"))
        for name, old, new, reason in (
            ("check_as", "KAdd | KSub | KBoth |", "KBoth => check_op(id,KEither,want), KAdd | KSub |",
             "unsupported guarded read hook"),
            ("write_expr", "KLength | KField", "KLength => render(id,field_format(id,true)), KField", "guard lowering"),
            ("arm_label", "child(pattern,i)", "child(pattern,0)", "match label lookup"),
            ("label_count", "arity(pattern)", "1", "match label lookup"),
            ("match_cases", "variant_name(d,i),i", "variant_name(d,i),1", "match label lookup"),
            ("claim_case", "map_put(cases,name,0)", "map_put(cases,name,index)", "match label lookup"),
            ("check_match", "note_number(label,index)", "note_number(pattern,index)", "match label annotation"),
            ("check_match", "count>1", "count>2", "match label annotation"),
            ("check_match", "payload==TUnit,label", "true,label", "match label annotation"),
            ("emit_match", "0..label_count(pattern)", "1..label_count(pattern)", "match label emission"),
            ("emit_match", "number_of(arm_label(pattern,j))", "number_of(pattern)", "match label emission"),
            ("arm_body", "child(arm,arity(arm)-1)", "child(arm,1)", "match label emission"),
            ("leading_arm", "ArmOrder(i,rank)", "ArmOrder(i+1,rank)", "match inference order"),
            ("check_match", "i<=first", "i<first", "checked match subject or traversal"),
            ("check_match", "check_local_arm(arm,output,transfer)", "check_local_arm(arm,TUnknown,transfer)", "checked match"),
            ("check_match", "transfer=local_owner(subject)", "transfer=true", "checked match"),
            ("check_match", "lent=borrowed_subject(value)", "lent=false", "checked match"),
            ("check_match", "if lent then loan_type(payload)", "if false then loan_type(payload)", "match label annotation"),
            ("borrowed_subject", "!is_fact(child(value,0),GenericCase)", "true", "borrowed match subject"),
            ("check_local_arm", "check_init(tail,false,want)", "check_init(tail,true,want)", "local match checking"),
            ("emit_match", " && !borrowed_subject(value)", "", "match label emission"),
            ("emit_match", " && member_type(d,number_of(pattern))!=TUnit", "", "match label emission"),
            # Only a record pattern may leave the pinned path, and only for its own checker and emitter.
            ("check_match", "record_pattern(id)!=0", "true", "record pattern dispatch"),
            ("check_match", "check_unpack(id,result,local)", "check_unpack(id,result,true)", "record pattern dispatch"),
            ("emit_match", "record_pattern(id)!=0", "record_pattern(id)==0", "record pattern dispatch"),
            ("emit_match", "emit_unpack(id,result)", "emit_unpack(id,TUnit)", "record pattern dispatch"),
            ("check_local_arm", "statements_of(body,0", "statements_of(body,1", "local match checking"),
            ("arm_tail", "arity(body)-1", "0", "match arm tail"),
            ("arm_exit", "k==KBreak", "k==KBlock", "match arm exits"),
            ("emit_local_arm", "prepared(tail)", "prepared(body)", "local match emission"),
            ("emit_local_arm", 'render(target,"$i = ")', 'render(tail,"$i = ")', "local match emission"),
            ("emit_match", 'write("subject_")', 'write("other_")', "match label emission"),
            ("emit_match", "emit_local_arm(arm,id)", "emit_local_arm(arm,arm)", "match label emission"),
            ("emit_match", "function_body(arm_body(arm)", "function_body(child(arm,1)", "match label emission"),
        ):
            with self.subTest(name=name, old=old), self.assertRaisesRegex(ValueError, reason):
                bounds.verify(self.mutate(name, old, new))

    def test_index_parameter_order(self):
        for name, old, new in (
            ("append_node", "start end count:usize", "start count end:usize"),
            ("child", "n i:usize", "i n:usize"),
            ("match_cases", "id d:usize", "d id:usize"),
            ("arm_label", "pattern i:usize", "i pattern:usize"),
            ("member_type", "d i:usize", "i d:usize"),
            ("digits", "n base width:usize", "base n width:usize"),
        ):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "index parameter order in " + name):
                bounds.verify(self.mutate(name, old, new))

    def test_guard_selection_mutations(self):
        for old, new, reason in (
            ('is_kind(test,KCompare)', "true", "child shape before inspection"),
            ("arity(test)==3", "true", "child shape before inspection"),
            ('is_kind(child(test,0),KVariable)', "true", "guard operands have names"),
            ('is_kind(child(test,2),KLength)', "true", "child shape before inspection"),
            ('spelling(child(test,2),1)=="len"', "true", "exact immutable guarded read"),
            ('op=="<"', 'op=="<="', "exact immutable guarded read"),
            ('op==">=" && (', 'op==">" && (', "exact immutable guarded read"),
            ('k==KBoth', 'k==KEither', "exact immutable guarded read"),
            ('k==KEither', 'k==KBoth', "exact immutable guarded read"),
            ('binding_type(index)==TUsize', "true", "exact immutable guarded read"),
            ('binding_type(src)==TBytes', "true", "exact immutable guarded read"),
            ("!writable(index)", "true", "exact immutable guarded read"),
            ("!writable(src)", "true", "exact immutable guarded read"),
            ("arity(id)==3", "true", "only a branch with an else child"),
            ("arity(id)==3", "arity(test)==3", "only a branch with an else child"),
            ("arity(id)==3", "false", "exact immutable guarded read"),
            ('k==KBranch && op==">="', 'op==">="', "only a branch with an else child"),
            ('k==KBranch && op==">="', 'false', "guarded index in bounds counterexample"),
            ("then 2 else 1", "then 1 else 2", "unsupported mark_guarded traversal"),
            ("child(id,arm)", "child(id,0)", "unsupported mark_guarded traversal"),
            ("child(id,arm),src,index", "child(id,arm),index,src", "unsupported mark_guarded traversal"),
        ):
            with self.subTest(old=old, new=new), self.assertRaisesRegex(ValueError, reason):
                bounds.verify(self.mutate("mark_guarded", old, new))
        # Falling back to the first child avoids a missing-child access,
        # but must still fail because the negative test gives it no bound.
        data = self.mutate("mark_guarded", "arity(id)==3", "true")
        data = data.replace(b'k==KBranch && op==">="', b'k==KBranch && arity(id)==3 && op==">="')
        with self.assertRaisesRegex(ValueError, "no negative guard traversal without else"):
            bounds.verify(data)

    def test_guard_context_and_lowering_mutations(self):
        for name, old, new, reason in (
            ("check_stmt", "mark_guarded(id)", "mark_guarded(child(id,1))", "unsupported guarded read hook"),
            ("check_stmt", "arity(id)==3", "arity(id)==2", "unsupported guarded read hook"),
            ("check_stmt", "{ check_stmt(child(id,2)) }", "{ check_stmt(child(id,2)) } else { check_stmt(child(id,2)) }",
             "unsupported guarded read hook"),
            ("check_as", "arity(id)==3", "true", "unsupported guarded read hook"),
            ("check_as", "mark_guarded(id)", "()", "unexpected callers"),
            ("check_op", "mark_guarded(id)", "mark_guarded(first)", "unsupported guarded read hook"),
            ("check_local", "let ty=binding_type", "note_number(child(id,0),1)\n let ty=binding_type",
             "review extra numeric annotations"),
            ("spelling", "child(id,index)", "child(id,0)", "review spelling lookup"),
            ("check_call", "mutable_arg(decl,i+skip)", "false", "review mutable argument"),
            ("check_place", "!writable(name)", "false", "review mutable loans"),
            ("check_place", "if indexed then child(id,0)", "if indexed then child(id,1)", "review mutable loans"),
            ("check_place", "need(vector(t)", "need(t==TBytes || vector(t)", "review mutable loans"),
            ("lent_slot", "is_kind(id,KSlotIndex)", "is_kind(id,KSlice)", "review indexed loans"),
            ("check_call", "slice_loan(t)", "vector_view(t)", "review mutable argument"),
            ("check_slice_loan", "check_place(place,TUnknown,name,index)", "check(place,TUnknown)", "review writable slice"),
            ("check_slice_loan", "t==TByteVec || slice_loan(t)", "t==TBytes || slice_loan(t)", "review writable slice"),
            ("lent_range", "is_kind(id,KSlice)", "is_kind(id,KIndex)", "review writable slice"),
            ("writable_group", "is_kind(g,KExclusiveSlice)", "is_kind(g,KBorrowed)", "review writable parameter modes"),
            ("check_stmt", "!changing || !staged_type(ty)", "true", "review assignment"),
            ("inspect", ",slot,i==0", ",false,i==0", "review writable parameter"),
            ("check_as", "check_op(id,k,want)", "check_op(id,KEither,want)",
             "unsupported guarded read hook"),
            ("write_expr", "let k=node_kind(id)", "let k=KBoth", "expression kind"),
            ("arithmetic_op", "k==KMinus", "k==KBoth", "arithmetic dispatch"),
            ("write_expr", "field_format(id,true)", "field_format(id,false)", "guard lowering"),
            ("write_expr", "field_format(id,false)", "field_format(id,true)", "guard lowering"),
            ("write_expr", "emit_vector_read(id)", "emit_vector_read(child(id,0))", "unsupported index emitter"),
            ("check_op", "k==KCompare", "k==KBoth", "unsupported guarded read hook"),
            ("operation", "k==KBinary", "k==KCompare", "guard lowering"),
            ("check_as", "check_match(id,want,true)", "check_match(id,want,false)", "guard lowering"),
            ("needs_steps", "is_kind(id,KMatch)", "is_kind(id,KBranch)", "guard lowering"),
            ("needs_steps", "inferred_type(id)!=TUnknown", "inferred_type(id)==TUnknown", "guard lowering"),
            ("needs_steps", "needs_steps(child(id,i))", "needs_steps(child(id,0))", "guard lowering"),
            ("needs_steps", " || lent_slot(id)", "", "guard lowering"),
            ("prepare", "write_path(child(id,0))", "write_path(child(id,1))", "guard lowering"),
            ("prepare", "k==KTry", "k==KEither", "guard lowering"),
            ("prepare", "k==KMatch", "k==KBranch", "guard lowering"),
            ("prepare", "emit_match(id,TUnit)", "emit_match(child(id,0),TUnit)", "guard lowering"),
            ("operation", "($0$1$2)", "($2$1$0)", "guard lowering"),
            ("field_format", "v_$0.len", "(v_$0.len+1)", "guard lowering"),
            ("render", "operand(id,0)", "operand(id,1)", "guard test slot"),
            ("write_stmt", "arity(id)==2", "arity(id)==3", "guard lowering"),
            ("write_stmt", r"if $? {\n$1}\n", r"if $? {\n$2}\n", "guard lowering"),
            ("write_stmt", r"if $? {\n$1} else", r"if $? {\n$2} else", "guard lowering"),
            ("write_expr", "($0 ? $1 : $2)", "($0 ? $2 : $1)", "guard lowering"),
            ("write_expr", "($0 && $1)", "($0 & $1)", "guard lowering"),
            ("write_expr", "($0 || $1)", "($0 && $1)", "guard lowering"),
            ("write_expr", "sub($0, $1)", "SL_AT_PROVEN($0,$1)", "unexpected use"),
            ("prepare", "prepare_choice(id,k)", 'prepare_choice(id,KBoth)', "guard lowering"),
            ("prepare_choice", r"if $? {\n", r"if (!$0) {\n", "fallible guard lowering"),
            ("prepare_choice", "choose_value(id,1)", "choose_value(id,2)", "fallible guard lowering"),
            ("choose_value", "child(id,index)", "child(id,1)", "fallible arm lowering"),
            ("lower", "needs_temp(id,i)", "true", "review eager evaluation"),
            ("needs_temp", "k==KCall || k==KSlice", "k==KCall || k==KBranch", "review eager evaluation"),
            ("needs_temp", "k==KSlotIndex || k==KSlice", "k==KSlotIndex || k==KBranch", "review eager evaluation"),
            ("needs_temp", "|| t==KSlice", "|| t==KNumber", "review eager evaluation"),
            ("needs_temp", 'k==KMethod', 'k==KBoth', "review eager evaluation"),
            ("needs_temp", "k==KSlotIndex", "k==KEither", "review eager evaluation"),
            ("needs_temp", "|| parent", "|| k==KBoth", "review eager evaluation"),
            ("slot_method", "mutating_method(id)", "is_kind(id,KBranch)", "review eager evaluation"),
            ("mutating_method", "is_kind(id,KMethod)", "is_kind(id,KEither)", "review eager evaluation"),
        ):
            with self.subTest(name=name, old=old), self.assertRaisesRegex(ValueError, reason):
                bounds.verify(self.mutate(name, old, new))

    def test_selection_and_lowering_mutations(self):
        for name, old, new, reason in (
            ("mark_range", "!writable(src)", "true", "exact immutable range read counterexample"),
            ("mark_range", 'binding_type(src)==TBytes', "true", "exact immutable range read"),
            ("mark_range", 'is_kind(stop,KLength)', "true", "child shape before inspection"),
            ("mark_range", "3..arity(id)", "1..arity(id)", "unsupported mark_range traversal"),
            ("mark_range_reads", "spelling(id,0)==src", "true", "exact immutable range read"),
            ("mark_range_reads", 'is_kind(child(id,1),KVariable)', "true", "child shape before inspection"),
            ("mark_range_reads", "spelling(child(id,1),0)==index", "false", "empty marking domain"),
            ("mark_range_reads", "spelling(child(id,1),0)==index", "true", "exact immutable range read"),
            ("mark_range_reads", "note_number(child(id,0),1)", "note_number(id,1)",
             "unsupported mark_range_reads"),
            ("bind", 'binding_type(name)==TUnknown', "true", "review shadowing"),
            ("bind", "callback_binding(id)", "write(name)", "review shadowing"),
            ("callback_binding", "let n=text(site)", "let n=text(site)\n write(n)", "review stored function names"),
            ("callback_binding", 'n!="old"', 'n!="out"', "review stored function names"),
            ("callback_binding", ' need(n!="old"', ' write(n)\n need(n!="old"', "review stored function names"),
            ("supplies_callback", "callback_id(want)!=0", "callback_id(want)==0", "review callback values"),
            ("initializer", "arity(id)-1", "arity(id)-2", "typed binding or initializer"),
            ("typed_binding", "KTypedMutable", "KMutable", "typed binding or initializer"),
            ("is_binding", "typed_binding(k)", "false", "typed binding or initializer"),
            ("check_stmt", "k==KTypedMutable", "k==KTypedBind", "review assignment"),
            ("check_stmt", "want=type_at(ref)", 'want=TUnknown', "review assignment"),
            ("check_stmt", "check_init(value,changing,want)", 'check_init(value,changing,TUnknown)', "review assignment"),
            ("check_stmt", "initializer(id)", "child(id,1)", "review assignment"),
            ("statement_start", "after_invariants(id,3)", "after_invariants(id,4)", "loop body boundary"),
            ("after_invariants", "KInvariant", "KAssign", "loop body boundary"),
            ("after_invariants", "i=i+1", "i=i+2", "loop body boundary"),
            ("check_stmt", "statement_start(id)", "statement_start(id)+1", "unsupported range setup"),
            ("render", "statement_start(id)", "statement_start(id)+1", "loop statement or measure slot"),
            ("render", "after_invariants(id,1)", "after_invariants(id,2)", "loop statement or measure slot"),
            ("check_stmt", "need(writable(name)", "need(true", "review assignment"),
            ("check_stmt", 'bind(target,ty,changing,false)', "bind(target,ty,false,false)",
             "review assignment"),
            ("check_stmt", 'bind(child(id,0),TUsize,false,false)',
             'bind(child(id,0),TUsize,true,false)', "unsupported range setup"),
            ("write_expr", "number_of(child(id,0))==1", "number_of(child(id,0))!=1", "only marked reads"),
            ("emit_loop", "v_$0 < stop", "v_$0 <= stop", "empty and reversed ranges"),
            ("emit_loop", "++v_$0", "--v_$0", "unsupported range template"),
        ):
            with self.subTest(name=name, new=new), self.assertRaisesRegex(ValueError, reason):
                bounds.verify(self.mutate(name, old, new))

    def test_source_shape_errors_remain_machine_readable(self):
        for error in (IndexError, TypeError, AttributeError):
            with (self.subTest(error=error), patch.object(sys, "argv", ["prove_bounds"]),
                  patch.object(bounds, "verify", side_effect=error("unexpected node shape")),
                  patch.object(sys, "stderr", new_callable=io.StringIO) as errors):
                self.assertEqual(bounds.main(), 1)
                self.assertEqual(json.loads(errors.getvalue()), {"error": "unexpected node shape"})

    def test_unreviewed_node_table_mutations(self):
        for statement in ("let n=self.nodes.pop()", "self.nodes=Vec[SyntaxNode]()",
                          "let n=self.nodes[1]\n self.nodes.push(n)"):
            source = self.source + f"\nfn change(mut self:Compiler)->Unit = {{ {statement} }}\n".encode()
            with self.subTest(statement=statement):
                bounds.native(bounds.DEFAULT_COMPILER, source, "--compiler")
                with self.assertRaisesRegex(ValueError, "syntax node"):
                    bounds.host_functions(bounds.DEFAULT_COMPILER, source)
        # The parser currently accepts only projected slot writes. Exercise
        # the shape of a future whole-slot store independently of that guard.
        table = ("field", "self", "nodes")
        dst = ("slot_index", table, ("variable", "dst"))
        src = ("slot_index", table, ("variable", "src"))
        with self.assertRaisesRegex(ValueError, "whole syntax node write"):
            bounds.check_node_table_use(("store", dst, src))
        with self.assertRaisesRegex(ValueError, "nested syntax node write"):
            bounds.check_node_table_use(("store", ("project", ("project", dst, "first"), "raw"), bounds.ZERO))
        with self.assertRaisesRegex(ValueError, "syntax node table loan"):
            bounds.check_node_table_use(("borrow_mut", "self", "nodes"))

    def test_host_tables_and_state_writes(self):
        for name, old, new, reason in (
            ("host_services", '"baseline"', '"baseline writable"', "prelude shadows"),
            ("bind_local", "name,ty,can_write", '"",ty,can_write', "local table lookup"),
            ("bind_local", "name,ty,can_write", "name,ty,false", "local table lookup"),
            ("find_local", "].name!=name", "].name==name", "local table lookup"),
            ("find_local", "i-1].name", "i].name", "local table lookup"),
            ("find_local", "i=i-1", "i=i-2", "local table lookup"),
            ("binding_type", "i-1].ty", "i].ty", "local table lookup"),
            ("writable", "i>0 &&", "i>0 ||", "local table lookup"),
            ("rewind_locals", "len>count", "len>=count", "local scope rewind"),
            ("arity", "self.nodes[n].count", "self.nodes[n].height", "child count or lookup"),
            ("child", "first.raw+i", "first.raw+1", "child count or lookup"),
            ("append_node", "ChildOffset(first),count,height", "ChildOffset(first),height,count", "child count or lookup"),
            ("clone_tree", "ChildOffset(start),self.children.len-start", "ChildOffset(start),node.height", "child count or lookup"),
            ("append_declaration", "self.nodes[program].count", "self.nodes[d].count", "child interval write"),
            ("append_node", 'span.start,false,false,false,NoFact,0', 'span.start,false,false,false,NumberFact(1),0', "initial numeric markers"),
            ("clone_tree", 'node.restricted,NoFact,0', 'node.restricted,NumberFact(1),0', "initial numeric markers"),
            ("annotate", "HasType(t)", "NumberFact(1)", "numeric marker storage"),
            ("note_number", "n value:usize", "value n:usize", "numeric marker storage"),
            ("number_of", "NumberFact(v) => v", "NumberFact(v) => 1", "numeric marker storage"),
            ("check_stmt", 'k==KBind && hosted()', 'k==KMutable && hosted()', "review assignment"),
            ("check_store", "if compiler_mode()", "if false", "compiler state stores"),
            ("check_field_store", "check_store_path(place,id)", "()", "field store permission"),
            ("check_store_path", "!writable(text(id))", "false", "field store path"),
            ("check_store_path", "field_access(d,child(id,1),true)", "field_access(d,child(id,1),false)", "field store path"),
            ("check_store_path", "vector(inferred_type(base))", "true", "field store path"),
            ("check_stmt", "then check_store(id)", "then ()", "compiler state stores"),
            ("check_state_store", "check_state_field(place,true)", "check_state_field(place,false)", "state stores"),
            ("check_state_store", "check_table(child(slot,0),true)", "check_table(child(slot,0),false)", "state stores"),
            ("check_table", "check_state_field(n,writing)", "check_state_field(n,false)", "state write permission"),
            ("check_state_field", "!writing", "true", "state write permission"),
            ("state_type", "hosted()", "compiler_mode()", "context fields"),
            ("hosted", '"baseline"', '"other"', "context fields"),
            ("context_type", 't==TParserIn', 't==TBytes', "context fields"),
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
 for i in 0..self.stack.len { print_num(self.stack[i].raw) }
}
"""
        code = bounds.native(bounds.DEFAULT_COMPILER, data, "--compiler").rsplit(b"sl_proof_ranges(", 1)[1]
        self.assertEqual(code.count(b"SL_AT_PROVEN("), 1)
        self.assertIn(b"SL_AT_PROVEN(v_s, v_i)", code)
        self.assertIn(b"at(v_s, v_i)", code)
        self.assertIn(b"at(v_s, v_j)", code)
        self.assertIn(b"SL_VEC_AT(ty_NodeId, v_self->f_stack, (v_i))", code)

    def test_baseline_and_local_writes_are_rejected(self):
        for stmt, reason in (
            ("let mut prior=baseline()", "cannot bind Unit or a loan"),
            ('let prior=baseline()\n prior.input=""', "read-only compiler context"),
            ("let prior=baseline()\n prior.nodes[0].fact=NoFact", "read-only compiler context"),
            ("let s=self.input\n s[0]=0", "fields and slices are read-only"),
        ):
            probe = f"\nfn probe_state(mut self:Compiler)->Unit = {{\n {stmt}\n}}\n"
            with self.subTest(stmt=stmt), self.assertRaisesRegex(ValueError, reason):
                bounds.native(bounds.DEFAULT_COMPILER, self.source + probe.encode(), "--compiler")

    def test_inconclusive_or_untrusted(self):
        with (patch.object(bounds.z3.Solver, "check", return_value=bounds.z3.unknown),
              self.assertRaisesRegex(ValueError, "unknown")):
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
        with (patch.object(Path, "read_bytes", return_value=runtime.replace(b"data[(i)]", b"data[(i)+1]")),
              self.assertRaisesRegex(ValueError, "changed byte access")):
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

    def test_typed_guards_exclude_writable_and_non_byte_bindings(self):
        code = bounds.native(bounds.DEFAULT_COMPILER, b"""
fn main(in src:[u8])->Unit = {
 let s:Bytes=src
 let i:usize=0
 let mut m:Bytes=src
 let mut j:usize=0
 let nums:Vec[u8]=Vec[u8]()
 for k in 0..s.len { write_byte(s[k]) }
 for k in 0..m.len { write_byte(m[k]) }
 for k in 0..nums.len { write_byte(nums[k]) }
 if i<s.len then write_byte(s[i]) else ()
 if j<s.len then write_byte(s[j]) else ()
 if i<m.len then write_byte(m[i]) else ()
}
""")
        self.assertEqual(code.count(b"SL_AT_PROVEN("), 2)
        self.assertIn(b"SL_AT_PROVEN(v_s, v_k)", code)
        self.assertIn(b"SL_AT_PROVEN(v_s, v_i)", code)
        for read in (b"at(v_m, v_k)", b"at(v_s, v_j)", b"at(v_m, v_i)", b"SL_VEC_AT(uint8_t, v_nums,"):
            self.assertIn(read, code)

    @unittest.skipUnless(shutil.which(CC[0]), "no C11 compiler")
    def test_guard_with_and_without_else(self):
        code = bounds.native(bounds.DEFAULT_COMPILER, b"""
fn main(in s:[u8])->Unit = {
 let i=0
 if i<s.len { write_byte(s[i]) }
 if i>=s.len { print_line("empty") } else { write_byte(s[i]) }
 if i>=s.len { write_byte(s[i]) }
}
""")
        self.assertEqual(code.count(b"SL_AT_PROVEN(v_s, v_i)"), 2)
        self.assertEqual(code.count(b"at(v_s, v_i)"), 1)
        with tempfile.TemporaryDirectory() as tmp:
            for keep in (False, True):
                exe = build(code, tmp, keep)
                self.assertEqual(subprocess.check_output([exe], input=b"xy", timeout=5), b"xx")
                result = subprocess.run([exe], input=b"", capture_output=True, timeout=5, check=False)
                self.assertEqual((result.returncode, result.stdout, result.stderr),
                                 (2, b"empty\n", b"Slop runtime error: index out of range\n"))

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
        # Writable Bytes slots may be rebound. A writable slice keeps its
        # length, but its reads belong to vectors and stay checked too.
        for param, read in (("mut s:Bytes", b"at(v_s, v_i)"),
                            ("mut s:[u8]", b"SL_VEC_AT(uint8_t, v_s, (v_i))")):
            data = f"fn sweep({param})->Unit = {{ for i in 0..s.len {{ write_byte(s[i]) }} }}\n"
            code = bounds.native(bounds.DEFAULT_COMPILER, data.encode() + b"fn main()->Unit = ()")
            self.assertNotIn(b"SL_AT_PROVEN(", code)
            self.assertIn(read, code)

    @unittest.skipUnless(shutil.which(CC[0]), "no C11 compiler")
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

    @unittest.skipUnless(shutil.which(CC[0]), "no C11 compiler")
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
                    proc = subprocess.run([exe], input=b"x" * count, capture_output=True, timeout=5, check=False)
                    self.assertEqual((proc.returncode, proc.stdout, proc.stderr),
                                     (2, b"", b"Slop runtime error: index out of range\n"))

    @unittest.skipUnless(shutil.which(CC[0]), "no C11 compiler")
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
