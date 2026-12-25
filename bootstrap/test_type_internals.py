"""Exercise the compiler's type identities, node annotations and storage modes."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from bootstrap.test_host import CC, SLOPC
from tools.diagnostics import Diagnostic, native
from tools.focus import ROOT, Program, variants


class TypeInternalsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.program = Program.load(compiler=SLOPC)
        cls.unions = {d.children[0].text(cls.program.data): d
                      for d in cls.program.declarations if d.kind == "tags"}

    def execute(self, code, expected):
        exe = Path(self.enterContext(tempfile.TemporaryDirectory())) / "probe"
        subprocess.run([*CC, "-x", "c", "-", "-lm", "-o", exe], input=code,
                       cwd=ROOT, check=True, timeout=60)
        run = subprocess.run([exe], input=b"", capture_output=True, timeout=10, check=False)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, expected)

    def probe(self, body):
        # Replace only the request body in memory. All helpers and tables are real.
        code = self.program.check("run_request", '{\n' + body + '\n print_line("ok")\n}')
        self.execute(code, b"ok\n")

    def test_type_identity_includes_both_family_and_key(self):
        fixed, keyed = [], []
        for name, case in variants(self.unions["Type"], self.program.data):
            (fixed if len(case.children) == 1 else keyed).append(name)
        # Give every payload family the same key, then vary just that key.
        body = "let mut forms=Vec[Type]()\nlet mut other=Vec[Type]()\n"
        for name in keyed:
            body += f'forms.push({name}("0Vusize"))\nother.push({name}("0VBytes"))\n'
        body += "".join(f"forms.push({name})\n" for name in fixed)
        self.probe(body + """
 for i in 0..forms.len {
  let a=forms[i]
  let info=type_info(a)
  ensure(info.key==type_key(a) && info.native==c_type(a),"type metadata")
  for j in 0..forms.len {
   ensure((type_code(a)==type_code(forms[j]))==(i==j),"type code collision")
   ensure(same_form(a,forms[j])==(i==j),"type family collision")
   ensure(same_type(a,forms[j])==(i==j),"type identity collision")
  }
  if i<other.len then {
   let b=other[i]
   ensure(type_code(a)==type_code(b) && same_form(a,b) && !same_type(a,b),"payload identity")
   ensure(type_key(a)=="0Vusize" && type_key(b)=="0VBytes","lost type key")
  } else ensure(same_type(parse_type(type_key(a)),a),"builtin round trip")
 }
 ensure(same_type(parse_type("0G1"),TInstance("0G1")),"generic key")
 ensure(same_type(parse_type("0R1"),TResult("0R1")),"result key")
 ensure(same_type(parse_type("0Vusize"),TVector("0Vusize")),"vector key")
 ensure(same_type(parse_type("0_Vector"),TNamed("0_Vector")),"module key")
 ensure(!same_type(TNamed("usize"),TUsize),"builtin alias")
 ensure(same_type(TNamed(join_bytes("Ro","w")),TNamed("Row")),"key contents")
 let owner=TVector("0Vusize")
 ensure(c_type(owner)==c_type(TVectorLoan("0Vusize")),"loan representation")
 ensure(c_type(owner)!=c_type(TVectorView("0Vusize")),"view representation")
 ensure(c_type(owner)!=c_type(TSliceLoan("0Vusize")),"slice representation")
 ensure(same_type(read_type(TParserMut),TParserIn),"parser read")
 ensure(same_type(read_type(TCompilerMut),TCompilerIn),"compiler read")
 ensure(same_type(read_type(TByteSlot),TByteVec),"byte slot")
 ensure(same_type(read_type(TByteLoan),TByteVec),"byte loan")
 ensure(same_type(read_type(TVectorLoan("0Vusize")),TVector("0Vusize")),"vector loan")
 ensure(same_type(read_type(TVectorView("0Vusize")),TVectorView("0Vusize")),"vector view")
 ensure(same_type(read_type(TSliceLoan("0Vusize")),TVectorView("0Vusize")),"writable slice")
 ensure(same_type(read_type(TRecordLoan("Row")),TNamed("Row")),"record loan")
 ensure(same_type(read_type(TRecordLoan("0G1")),TInstance("0G1")),"generic record loan")
""")

    def test_primitive_masks_do_not_leak_between_signatures(self):
        self.probe("""
 self.signature_ids=word_map()
 prelude()
 // Grouped and adjacent declarations with identical parameter types.
 ensure(builtin_effects("arg")==8 && builtin_effects("stdin_chunk")==517,"input")
 ensure(builtin_effects("number_text")==516 && builtin_effects("error_text")==516,"formatting")
 ensure(builtin_effects("buf_clear")==544 && builtin_effects("buf_write")==545,"buffer")
 ensure(builtin_effects("mapping_error")==0 && has_effect(service_mask("mapping_error"),1024),"target")
 ensure(has_effect(service_mask("pcre_bytes_compile"),1024) && !has_effect(service_mask("regex_compile"),1024),"regex")
 library_services()
 ensure(return_type("proc_capture")==TUnknown && return_type("file_replace_sync")==TUnknown,"hidden")
 ensure(builtin_effects(library_key("proc_capture"))==805 && builtin_effects(library_key("proc_capture_for"))==821,"command")
 ensure(builtin_effects(library_key("proc_batch"))==885 && has_effect(service_mask(library_key("proc_batch")),1024),"batch")
 ensure(builtin_effects(library_key("proc_capture_in"))==821 && builtin_effects(library_key("proc_batch_in"))==885,"child directories")
 ensure(builtin_effects(library_key("file_replace_sync"))==519 && has_effect(service_mask(library_key("file_replace_sync")),1024),"durable file")
 ensure(builtin_effects(library_key("file_walk_status"))==550 && has_effect(service_mask(library_key("file_walk_status")),1024),"file walk result")
 // A familiar prefix cannot supply permissions for an unclassified name.
 declare("word_extra","Unit",false)
 ensure(builtin_effects("word_extra")==1023 && builtin_effects("tree_unknown")==1023,"unknown")
""")

    def test_each_node_holds_exactly_one_fact(self):
        roles = {"constructor": "EmptyConstructor", "generic_case": "GenericCase",
                 "result_case": "ResultCall", "vector_new": "VectorCall",
                 "owning_record": "OwningRecord"}
        facts = ["NoFact", "HasType", "NumberFact", *roles.values()]
        self.assertCountEqual(facts, (k for k, t in self.program.constructors.items()
                                      if t == "NodeFact"))
        body = """
 parse_source("fn main()->Unit = ()")
 let id=root()
 ensure(is_fact(id,NoFact),"new node")
 let mut names=Vec[Bytes]()
 let mut facts=Vec[NodeFact]()
"""
        for name, role in roles.items():
            body += f'names.push("{name}")\nfacts.push({role})\n'
        self.probe(body + """
 facts.push(NoFact)
 facts.push(HasType(TUnknown))
 facts.push(NumberFact(0))
 for i in 0..facts.len {
  set_fact(id,facts[i])
  for j in 0..facts.len {
   ensure(is_fact(id,facts[j])==(i==j),"fact collision")
  }
 }
 for i in 0..names.len {
  let name=names[i]
  let t=parse_type(name)
  ensure(same_type(t,TNamed(name)),name)
  annotate(id,t)
  ensure(is_fact(id,HasType(t)) && same_type(inferred_type(id),t) && !is_fact(id,facts[i]),name)
  note_number(id,0)
  ensure(is_fact(id,NumberFact(0)) && same_type(inferred_type(id),TUnknown),"zero fact")
  note_number(id,42)
  ensure(number_of(id)==42,"numeric payload")
  set_fact(id,facts[i])
  ensure(number_of(id)==0 && same_type(inferred_type(id),TUnknown),name)
 }
""")

    def test_compiler_tables_reject_raw_bytes(self):
        for statement, expected in (
            ('self.nodes[0].fact="constructor"', "NodeFact"),
            ('self.locals[0].ty="usize"', "Type"),
            ('self.signatures[0].result="Unit"', "Type"),
            ('self.parameters.push("Bool")', "Type"),
            ('self.arguments.push("Bytes")', "Type"),
            ('set_fact(0,"generic_case")', "NodeFact"),
            ('annotate(0,"result_case")', "Type"),
        ):
            with self.subTest(statement=statement):
                probe = f"\nfn probe(mut self:Compiler)->Unit = {{ {statement} }}"
                data = self.program.data + probe.encode()
                with self.assertRaises(Diagnostic) as error:
                    native(SLOPC, data, "--compiler")
                issue = error.exception.fields
                self.assertGreaterEqual(issue["start"], len(self.program.data), issue)
                self.assertEqual((issue["expected"], issue["actual"]), (expected, "Bytes"))

    def test_type_and_fact_dispatches_are_independently_exhaustive(self):
        source = self.program.data
        for name, missing in (
            ("type_code", "TVectorLoan"), ("type_info", "TVectorView"),
            ("fact_code", "NumberFact"), ("inferred_type", "OwningRecord"),
            ("number_of", "HasType"), ("plain_call", "VectorCall"),
        ):
            with self.subTest(function=name):
                # Remove one match arm using parser offsets, including its separator.
                body = self.program.functions[name].children[-1]
                arms = body.children[1:]
                labels = [arm.children[0].text(source) for arm in arms]
                i = labels.index(missing)
                start, end = (arms[i - 1].end, arms[i].end) if i else (arms[0].start, arms[1].start)
                with self.assertRaises(Diagnostic) as error:
                    native(SLOPC, source[:start] + source[end:], "--compiler")
                issue = error.exception.fields
                self.assertEqual(issue["code"], "missing_case", issue)
                self.assertEqual(issue["missing"], missing)

    def test_former_markers_are_ordinary_source_types(self):
        self.execute(native(SLOPC, b"""
type constructor = Empty | Count(usize)
type generic_case = {n:usize}
type result_case = {n:usize}
type vector_new = {n:usize}
type owning_record = {xs:Vec[vector_new]}
type Option[T] = Some(T) | None
fn step(x:constructor)->Option[generic_case] = match x {
 Empty => None, Count(n) => Some(generic_case(n+1))
}
fn load(x:Option[generic_case])->Result[result_case,Bytes] = match x {
 Some(v) => Ok(result_case(v.n+1)), None => Err("empty")
}
fn main()->Unit = {
 let mut table=owning_record(Vec[vector_new]())
 match load(step(Empty)) { Ok(x) => (), Err(e) => print_line(e) }
 match load(step(Count(40))) { Ok(x) => table.xs.push(vector_new(x.n)), Err(e) => () }
 print_num(table.xs[0].n)
}
"""), b"empty\n42\n")

    def test_vector_views_and_parameter_loans_keep_distinct_access(self):
        prefix = b"""
fn read(in xs:Vec[usize])->usize = xs[0]
fn append(mut xs:Vec[usize],n:usize)->Unit = xs.push(n)
fn main()->Unit = {
 let mut xs=Vec[usize]()
 let mut other=Vec[usize]()
 xs.push(42)
 {
  let view=xs.view()
  print_num(view[0])
"""
        tail = b"\n }\n append(mut xs,read(other))\n print_num(xs[1])\n}"
        during = b"append(mut other,read(xs))\nprint_num(view[0])"
        self.execute(native(SLOPC, prefix + during + tail), b"42\n42\n42\n")
        self.execute(native(SLOPC, prefix + during + b"\nappend(mut xs,0)" + tail), b"42\n42\n0\n")
        for statement, code, span in (
            (b"print_num(read(view))", "compile", b"view"),
            (b"let stolen=move(view)", "compile", b"view"),
            (b"append(mut xs,0)\nprint_num(view[0])", "live_view", b"mut xs"),
            (b"let stolen=move(xs)\nprint_num(view[0])", "live_view", b"move(xs)"),
            (b"append(mut other,read(other))", "loan_conflict", b"other"),
        ):
            with self.subTest(statement=statement):
                data = prefix + statement + tail
                with self.assertRaises(Diagnostic) as error:
                    native(SLOPC, data)
                issue = error.exception.fields
                self.assertEqual(issue["code"], code, issue)
                self.assertEqual(issue["start"], len(prefix) + statement.rindex(span), issue)
                self.assertEqual(data[issue["start"]:issue["end"]], span)


if __name__ == "__main__":
    unittest.main()
