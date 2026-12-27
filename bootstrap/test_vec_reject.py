"""Check native Vec type, ownership, loan and scratch diagnostics."""

import json
import os
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parent.parent
SLOPC = os.environ.get("SLOPC", ROOT / "build/slopc")
MAIN = "fn main()->Unit = ()\n"
TYPES = "type NodeId = {raw:usize}\ntype Offset = {raw:usize}\n"
NEW = "let mut ids = Vec[NodeId]()\n"
IDS = NEW + "ids.push(NodeId(1))\n"
VIEW = IDS + "let w = ids.view()\n"
HELPERS = """
fn append[T](mut xs:Vec[T],x:T)->Unit = xs.push(x)
fn first[T](in xs:Vec[T])->T = xs[0]
"""
LOAD = 'fn load()->Result[Vec[NodeId],Bytes] = Ok(Vec[NodeId]())\n'


class NativeVecRejectionTests(unittest.TestCase):
    def compile(self, source):
        return subprocess.run([SLOPC, "--json"], input=source.encode(),
                              capture_output=True, timeout=10)

    def control(self, source):
        result = self.compile(source)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        self.assertTrue(result.stdout)

    def reject(self, prefix, bad, suffix="", *, code=None):
        result = self.compile(prefix + bad + suffix)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, b"")
        issue = json.loads(result.stderr)
        self.assertEqual(issue["category"], "compile", issue)
        self.assertTrue(issue["message"].strip(), issue)
        if code:
            self.assertEqual(issue["code"], code, issue)
        # A diagnostic in the setup must not satisfy a negative test.
        self.assertGreaterEqual(issue["start"], len(prefix.encode()), issue)
        self.assertLess(issue["start"], issue["end"], issue)
        self.assertLessEqual(issue["end"], len((prefix + bad).encode()), issue)
        return issue

    def reject_statements(self, setup, cases, declarations="", suffix="\n}", *, code=None):
        prefix = TYPES + declarations + "fn main()->Unit = {\n" + setup
        for statement in cases:
            with self.subTest(statement=statement):
                self.reject(prefix, statement, suffix, code=code)

    def test_element_type_keeps_nominal_identity(self):
        declarations = HELPERS + """
fn offset(x:Offset)->Unit = ()
fn read(in xs:Vec[Offset])->Unit = ()
fn write(mut xs:Vec[Offset])->Unit = ()
"""
        self.reject_statements(IDS, (
            "ids.push(Offset(2))", "ids.set(0,Offset(2))", "ids.push(2)",
            "offset(ids[0])", "offset(ids.pop())", "offset(first(ids))",
            "read(ids)", "write(mut ids)", "append(mut ids,Offset(2))",
            "append[Offset](mut ids,Offset(2))", "let x = first[Offset](ids)",
        ), declarations)
        self.reject_statements(VIEW, ("offset(w[0])",), declarations)
        error = self.reject(TYPES + declarations + "fn main()->Unit = {\n" + IDS,
                            "read(ids)", "\n}", code="argument_type")
        self.assertEqual((error["expected"], error["actual"]), ("Vec[Offset]", "Vec[NodeId]"))
        self.reject_statements("let mut boxes = Vec[Box[NodeId]]()\n", (
            "boxes.push(Box(Offset(1)))", "boxes.set(0,Box[Offset](Offset(2)))",
        ), "type Box[T] = {item:T}\n")

    def test_each_specialization_checks_its_own_element_type(self):
        prefix = TYPES + "fn add[T](mut xs:Vec[T])->Unit = "
        body = "xs.push(NodeId(1))"
        main = "\nfn main()->Unit = {\n" + NEW + "add(mut ids)\n"
        self.control(prefix + body + main + "}")
        self.reject(prefix, body, main + "let mut other = Vec[Offset]()\nadd(mut other)\n}")

    def test_indices_widths_and_method_signatures(self):
        self.reject_statements("", ("let xs = Vec()", "let xs = Vec[NodeId](1)"))
        self.reject_statements(IDS, (
            "let x = ids[false]", "ids.set(NodeId(0),NodeId(2))",
            "ids.push()", "ids.push(NodeId(2),NodeId(3))", "ids.set(0)",
            "ids.clear(0)", "let x = ids.pop(0)", "let w = ids.view(0)",
            "ids[0] = NodeId(2)", "ids.len = 0", "ids.unknown()",
        ))
        self.reject_statements("let mut xs = Vec[u8]()\n", (
            "xs.push(256)", "xs.set(0,256)", "xs.push(false)", "let n = xs.len\nxs.push(n)",
        ))

    def test_owners_cannot_be_copied_rebound_or_hidden_in_values(self):
        self.reject_statements(IDS, (
            "let copy = ids", "let mut copy = ids", "ids = Vec[NodeId]()",
            "let other = Vec[NodeId]()\nids = move(other)",
            "let x = if true then ids else ids", "let x = move(Vec[NodeId]())",
            "let x = identity(ids)", "let x = identity(move(ids))",
            "let box = Box(ids)", "let box = Box(move(ids))\nprint_num(ids.len)", "if true then { let x = move(ids) } else ()",
            "for i in 0..1 { let x = move(ids) }",
        ), "fn identity[T](x:T)->T = x\ntype Box[T] = {x:T}\n")

    def test_move_invalidates_all_later_accesses(self):
        self.reject_statements(IDS + "let saved = move(ids)\n", (
            "let x = move(ids)", "let n = ids.len", "let x = ids[0]",
            "let w = ids.view()", "ids.push(NodeId(2))", "ids.set(0,NodeId(2))",
            "let x = ids.pop()", "ids.clear()", "let x = first(ids)",
            "append(mut ids,NodeId(2))", "if false then ids.clear() else ()",
        ), HELPERS, code="use_after_move")
        self.reject(TYPES + MAIN + "fn bad()->Vec[NodeId] = {\n" + IDS + "return move(ids)\n",
                    "let n = ids.len", "\nVec[NodeId]() }", code="use_after_move")

    def test_views_cannot_be_copied_mutated_or_exported(self):
        self.reject_statements(IDS, ("let mut w = ids.view()",))
        self.reject_statements(VIEW, (
            "let copy = w", "let copy = move(w)", "let copy = identity(w)",
            "let box = Box(w)", "let n = w[false]", "w[0] = NodeId(2)",
            "w.push(NodeId(2))", "w.set(0,NodeId(2))", "w.clear()",
            "let x = w.pop()", "let x = first(w)", "append(mut w,NodeId(2))",
        ), HELPERS + "fn identity[T](x:T)->T = x\ntype Box[T] = {x:T}\n")
        self.reject(TYPES + MAIN + "fn leak(in ids:Vec[NodeId])->NodeId = {\n"
                    "let w = ids.view()\n", "return w", "\n}")

    def test_view_blocks_writes_and_transfer_until_its_last_read(self):
        statements = (
            "ids.push(NodeId(2))", "ids.set(0,NodeId(2))", "let x = ids.pop()",
            "ids.clear()", "let other = move(ids)", "append(mut ids,NodeId(2))",
            "if false then ids.clear() else ()", "{ let inner = ids.view() }\nids.clear()",
        )
        read = "let n = w.len\n"
        self.reject_statements(VIEW + read, statements, HELPERS, "\nlet last = w[0]\n}", code="live_view")
        for statement in statements:
            with self.subTest(after_last_read=statement):
                self.control(TYPES + HELPERS + "fn main()->Unit = {\n" + VIEW + read + statement + "\n}")
        # The result reads the view after the move, so all of it is protected.
        prefix = TYPES + MAIN + """type Sized = {ids:Vec[NodeId],n:usize}
fn f()->Result[Sized,Bytes] = {
""" + VIEW
        self.reject(prefix, "Ok(Sized(move(ids),w.len))", "\n}", code="live_view")
        self.control(prefix + read + "Ok(Sized(move(ids),n))\n}")
        self.control(TYPES + MAIN + "fn f()->Result[Vec[NodeId],Bytes] = {\n" + VIEW + "Ok(move(ids))\n}")

    def test_mutation_requires_an_exclusive_loan(self):
        self.reject_statements("let ids = Vec[NodeId]()\n", (
            "ids.push(NodeId(1))", "ids.clear()", "ids.set(0,NodeId(1))",
            "let x = ids.pop()", "append(mut ids,NodeId(1))",
        ), HELPERS)
        self.reject_statements(IDS, (
            "append(ids,NodeId(2))", "let x = first(mut ids)",
            "let x = first(move(ids))", "let x = first(Vec[NodeId]())",
        ), HELPERS)
        for mode in ("in", "mut"):
            header = TYPES + MAIN + HELPERS + f"fn bad({mode} ids:Vec[NodeId])->Unit = {{\n"
            cases = ["let x = ids", "let x = move(ids)", "ids = Vec[NodeId]()"]
            if mode == "in":
                cases += ["ids.clear()", "ids.push(NodeId(1))", "append(mut ids,NodeId(1))"]
            for statement in cases:
                with self.subTest(mode=mode, statement=statement):
                    self.reject(header, statement, "\n}")
        self.reject(TYPES + MAIN + "fn bad(in ids:Vec[NodeId])->Vec[NodeId] = ", "move(ids)")

    def test_earlier_arguments_protect_owners_during_later_arguments(self):
        declarations = HELPERS + """
fn both[T](in a:Vec[T],mut b:Vec[T])->Unit = ()
fn reverse[T](mut a:Vec[T],in b:Vec[T])->Unit = ()
fn pair[T](mut a b:Vec[T])->Unit = ()
fn watch(in xs:Vec[NodeId],x:NodeId)->Unit = ()
fn observe(in xs:Vec[NodeId],r:Result[Unit,usize])->Unit = ()
"""
        prefix = TYPES + declarations + "fn main()->Unit = {\n" + IDS + """
let mut other = Vec[NodeId]()
other.push(NodeId(0))
other.push(NodeId(1))
"""
        for read in ("ids.push(ids[0])", "ids.push(first(ids))", "ids.set(ids.len-1,NodeId(2))",
                     "ids.set(0,if false then ids[0] else NodeId(1))"):
            self.control(prefix + read + "\n}")
        for call in (
            "both(ids,mut ids)", "reverse(mut ids,ids)", "pair(mut ids,mut ids)",
            "ids.push(ids.pop())", "ids.set(ids.len-1,ids.pop())",
            "let x = ids[ids.pop().raw]", "let x = ids[if true then 0 else ids.pop().raw]",
            "append(mut ids,first(ids))", "watch(ids,ids.pop())",
            "observe(ids,Ok(ids.clear()))",
            "observe(ids,if false then Ok(ids.push(NodeId(2))) else Ok())",
        ):
            with self.subTest(call=call):
                self.control(prefix + call.replace("ids", "other", 1) + "\n}")
                self.reject(prefix, call, "\n}", code="loan_conflict")

    def test_implicit_receiver_cannot_hide_an_alias(self):
        prefix = TYPES + MAIN + """
fn size(in self:Vec[NodeId])->usize = self.len
fn see(in self:Vec[NodeId],x:NodeId)->Unit = ()
fn bad(mut self other:Vec[NodeId])->Unit = """
        self.control(prefix + "self.set(size(),NodeId(1))")
        for body in ("see(self.pop())", "self.set(size(),self.pop())"):
            with self.subTest(body=body):
                self.control(prefix + body.replace("self", "other", 1))
                self.reject(prefix, body, code="loan_conflict")

    def test_return_and_try_preserve_the_exact_owner_type(self):
        prefix = TYPES + MAIN + LOAD + """
fn offsets()->Vec[Offset] = Vec[Offset]()
fn other()->Result[Vec[Offset],Bytes] = Ok(offsets())
"""
        for result, body in (
            ("Vec[NodeId]", "Vec[Offset]()"), ("Vec[NodeId]", "offsets()"),
            ("Vec[NodeId]", "{ let xs = offsets()\nmove(xs) }"),
            ("Vec[NodeId]", "{ let xs = Vec[NodeId]()\nxs }"),
            ("Vec[u8]", "{ let xs = byte_vec()\nmove(xs) }"),
            ("ByteVec", "{ let xs = Vec[u8]()\nmove(xs) }"),
            ("Result[Vec[NodeId],Bytes]", "Ok(Vec[Offset]())"),
            ("Result[Vec[NodeId],Bytes]", "{ let xs = offsets()\nOk(move(xs)) }"),
            ("Result[Vec[NodeId],Bytes]", "other()"),
            ("Result[Vec[NodeId],Bytes]", "Ok(other()?)"),
            ("Result[Vec[NodeId],usize]", "Ok(load()?)"),
            ("Result[Vec[NodeId],Bytes]", "{ let xs = load()?\nOk(xs) }"),
            ("Result[Vec[NodeId],Bytes]", "{ let xs = load()?\nlet y = move(xs)\nOk(move(xs)) }"),
        ):
            with self.subTest(result=result, body=body):
                self.reject(prefix + f"fn bad()->{result} = ", body)

    def test_generic_factory_diagnostics_name_both_owner_types(self):
        prefix = TYPES + MAIN + """
fn fresh[T]()->Vec[T] = Vec[T]()
fn wrap[T]()->Result[Vec[T],Bytes] = Ok(fresh[T]())
fn bad()->Result[Vec[NodeId],Bytes] = """
        for body, expected in (
            ("Ok(fresh[Offset]())", "Vec[NodeId]"),
            ("Ok(wrap[Offset]()?)", "Vec[NodeId]"),
            ("wrap[Offset]()", "Result[Vec[NodeId],Bytes]"),
        ):
            with self.subTest(body=body):
                self.control(prefix + body.replace("Offset", "NodeId"))
                issue = self.reject(prefix, body, code="type_mismatch")
                self.assertEqual(issue["expected"], expected)
                self.assertEqual(issue["actual"], expected.replace("NodeId", "Offset"))

    def test_owned_results_require_direct_consumption(self):
        self.reject_statements("", ("let r = load()", "let mut r = load()"), LOAD)
        for statement in ("let copy = ids", "let moved = move(ids)", "ids.clear()"):
            with self.subTest(statement=statement):
                self.reject(TYPES + LOAD + "fn main()->Unit = match load() { Ok(ids) => { ",
                            statement, " }, Err(e) => () }")

    def test_invalid_elements_and_owner_storage(self):
        prefix = TYPES + MAIN + "type Step = fn(usize)->usize !{}\ntype Box[T] = {x:T}\n"
        for element in ("Unit", "ByteView", "Buffer", "Step", "Vec[ByteView]",
                        "Result[Vec[NodeId],Bytes]", "Result[ByteVec,Bytes]",
                        "Box[Vec[Buffer]]", "Missing", "NodeId,Offset"):
            with self.subTest(element=element):
                self.reject(prefix + "fn bad()->Unit = { let xs = ", f"Vec[{element}]()", " }")
                self.reject(prefix, f"fn bad(in xs:Vec[{element}])->Unit = ()")
        for declaration in (
            "type Vec = Empty", "type Vec[T] = {item:T}",
            "fn bad(xs:Vec[NodeId])->Unit = ()",
            "fn bad(mut xs:Vec[NodeId])->Vec[NodeId] = move(xs)",
            "fn bad(in xs:Vec)->Unit = ()",
            "type Owner = {xs:Vec[NodeId],view:ByteView}", "type Item = Held(Vec[NodeId])\nfn bad(x:Item)->Unit = ()",
            "type Owner[T] = {xs:Vec[T],view:ByteView}", "fn bad[T](xs:Vec[T])->Unit = ()",
            "type Action = fn(Vec[NodeId])->Unit !{}",
            "type Wrapper = {result:Result[Vec[NodeId],Bytes]}",
            "fn bad()->Result[usize,Vec[NodeId]] = Ok(1)",
            "fn bad(x:Result[Vec[NodeId],Bytes])->Unit = ()",
            "fn bad()->Result[Result[Vec[NodeId],Bytes],usize] = Err(1)",
        ):
            with self.subTest(declaration=declaration):
                self.reject(prefix, declaration)

    def test_alloc_and_state_effects_reach_callers(self):
        for row, body, missing in (
            ("", NEW, "alloc"),
            ("alloc", IDS, "state"),
            ("alloc", NEW + "ids.set(0,NodeId(1))", "state"),
            ("alloc", NEW + "ids.clear()", "state"),
            ("alloc", NEW + "let x = ids.pop()", "state"),
        ):
            with self.subTest(body=body):
                issue = self.reject(TYPES + f"fn main()->Unit !{{{row}}} = {{\n", body, "\n}",
                                    code="missing_effect")
                self.assertEqual(issue.get("expected"), missing, issue)
        for body in ("ids.push(NodeId(1))", "append(mut ids,NodeId(1))"):
            with self.subTest(body=body):
                issue = self.reject(TYPES + MAIN + HELPERS +
                                    "fn bad(mut ids:Vec[NodeId])->Unit !{state} = ", body,
                                    code="missing_effect")
                self.assertEqual(issue.get("expected"), "alloc", issue)

    def test_hidden_resource_handles_cannot_enter_vector_storage(self):
        defs = "type Box[T] = {value:T}\ntype State = HasBuffer(Buffer) | Empty\n"
        for t in ("Words", "FileMapping", "Buffer", "Pattern", "State", "Box[State]",
                  "Box[Pattern]", "Box[Result[Bytes,Buffer]]", "Result[Box[Words],usize]"):
            with self.subTest(t=t):
                self.reject(defs + "fn main()->Unit = { let xs = ", f"Vec[{t}]()", " }")
        self.reject(MAIN + "fn read(in xs:", "Vec[Later]",
                    ")->usize = xs.len\ntype Later = {inner:Box[Buffer]}\n" + defs)

    def test_scratch_bytes_cannot_escape_through_an_outer_vector(self):
        prefix = HELPERS + """
type Box[T] = {value:T}
fn save(mut xs:Vec[Bytes])->Unit = xs.push(join_bytes("a","b"))
fn main()->Unit = {
"""
        for setup, statement in (
            ('let mut xs = Vec[Bytes]()', 'xs.push(join_bytes("a","b"))'),
            ('let mut xs = Vec[Bytes]()\nxs.push("old")', 'xs.set(0,number_text(1))'),
            ('let mut xs = Vec[Bytes]()', 'save(mut xs)'),
            ('let mut xs = Vec[Bytes]()', 'append(mut xs,number_text(2))'),
            ('let mut xs = Vec[Box[Bytes]]()', 'xs.push(Box(number_text(3)))'),
            ('let mut xs = Vec[Result[usize,Bytes]]()', 'xs.push(Err(number_text(4)))'),
        ):
            with self.subTest(statement=statement):
                head = prefix + setup + "\n"
                # Replacing an ordinary block with scratch is the only change.
                self.control(head + "{ " + statement + " }\n}")
                self.reject(head, "scratch { " + statement + " }", "\n}")

    def test_scratch_checks_parameters_nested_scopes_and_owner_returns(self):
        for head, block, tail in (
            ("fn bad(mut xs:Vec[Bytes])->Unit = {", "xs.push(number_text(1))", "}"),
            ("fn bad()->Unit = { scratch { let mut xs = Vec[Bytes]()",
             "append(mut xs,number_text(2))", "} }"),
            ("fn bad()->Vec[Bytes] = {", "let mut xs = Vec[Bytes]()\n"
             "xs.push(number_text(3))\nreturn move(xs)", "Vec[Bytes]() }"),
            ("fn bad()->Result[Vec[Bytes],usize] = {", "let mut xs = Vec[Bytes]()\n"
             "xs.push(number_text(4))\nreturn Ok(move(xs))", "Err(1) }"),
            (TYPES + LOAD + "fn bad()->Result[usize,Bytes] = {", "let xs = load()?", "Ok(0) }"),
        ):
            with self.subTest(head=head):
                prefix = MAIN + HELPERS + head + "\n"
                body = "{ " + block + " }\n"
                self.control(prefix + body + tail)
                self.reject(prefix, "scratch " + body, tail)


if __name__ == "__main__":
    unittest.main()
