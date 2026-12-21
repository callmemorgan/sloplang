"""Structural Copy checks at explicit and inferred specializations."""

from itertools import product
import unittest

from bootstrap import test_iter


BASIC = """use std.arithmetic.{Overflow}
use std.option.{Option}
type Box[T:Copy] = {value:T}
type Message[T:Copy] = Skip | Take(T)
type Endo[T:Copy] = fn(T)->T !{}
type Pair[A:Copy,B:Copy] = {left:A,right:B}

fn twice[T:Copy](x:T,f:Endo[T])->T = f(f(x))
fn dup[T:Copy](x:T)->Pair[T,T] = Pair(x,x)
fn label[T:Copy](x:T)->Message[Box[T]] = Take(Box(x))
fn main()->Unit = {
 let msg=label("plain")
 match msg { Skip=>(),Take(b)=>print_line(b.value) }
 let value=twice(u32(40),|n| n+1)
 print_num(value)
 let pair=dup(value +? 7)
 match pair.left { Ok(n)=>print_num(n),Err(e)=>() }
 let saved:Option[Bytes]=Some("text")
 match dup(saved).right { Some(s)=>print_line(s),None=>() }
}
"""
FORWARD = """type Slot[T:Copy] = {v:T}
type Holder = {s:Slot[Later]}
type Later = {inner:Leaf}
type Leaf = {n:usize}
fn id[T:Copy](x:T)->T = x
fn main()->Unit = {
 let h=Holder(Slot(Later(Leaf(42))))
 print_num(id(h).s.v.inner.n)
}
"""
NESTED = """type Stash[T] = {value:T}
type Handle = {raw:Buffer}
type Hidden = opaque {entry:Stash[Handle]}
type Item = Empty | Full(Hidden)
fn count[T:Copy](x:T)->usize = 1
fn read(x:Item)->usize = count(x)
fn main()->Unit = ()
"""


class CopyBounds(unittest.TestCase):
    compile = test_iter.Iteration.compile
    traced = test_iter.Iteration.traced
    run_checked = test_iter.Iteration.run_checked

    def bound(self, source, actual, callee, span, expected="T:Copy"):
        error = self.compile(source, status=1)
        self.assertEqual(error["code"], "copy_bound", error)
        self.assertEqual(error["expected"], expected)
        self.assertEqual(error["actual"], actual)
        self.assertEqual(error["callee"], callee)
        self.assertEqual(source[error["start"]:error["end"]], span)

    def test_functions_records_tags_and_callback_aliases(self):
        self.assertEqual(self.run_checked(self.traced(BASIC), 0), ["plain", "42", "49", "text"])

    def test_copy_is_contextual_and_has_no_runtime_dictionary(self):
        source = """type Copy = {name:Bytes}
fn id[T:Copy](x:T)->T = x
fn main()->Unit = print_line(id(Copy("ok")).name)
"""
        self.assertEqual(self.run_checked(self.traced(source), 0), ["ok"])
        self.assertEqual(self.compile(source), self.compile(source.replace(":Copy]", "]")))

    def test_forward_reference_resolved_after_headers(self):
        self.assertEqual(self.run_checked(self.traced(FORWARD), 0), ["42"])
        bad = FORWARD.split("fn id")[0].replace("n:usize", "n:Buffer") + "fn main()->Unit = ()"
        self.bound(bad, "report.slop.Later", "report.slop.Slot", "Later")

    def test_opaque_nested_handle_under_a_variant(self):
        self.bound(NESTED, "report.slop.Item", "report.slop.count", "x")
        self.compile(NESTED.replace("raw:Buffer", "raw:Bytes"))

    def test_nested_payloads_in_all_64_orders(self):
        shapes = ("{{v:{t},n:usize}}", "Some{i}({t}) | Empty{i}",
                  "{{v:Result[usize,{t}]}}", "{{v:Box[{t}]}}")
        for wrappers in product(shapes, repeat=3):
            with self.subTest(wrappers=wrappers):
                source = """type Cell[T:Copy] = {value:T}
type Box[T] = {value:T}
type Earlier = {inside:Cell[Layer2]}
"""
                t = "Bytes"
                for i, shape in enumerate(wrappers):
                    source += f"type Layer{i} = {shape.format(i=i, t=t)}\n"
                    t = f"Layer{i}"
                source += "fn main()->Unit = ()"
                self.compile(source)
                self.bound(source.replace("Bytes", "Buffer"), "report.slop.Layer2",
                           "report.slop.Cell", "Layer2")

    def test_bound_reports_inferred_and_explicit_owners(self):
        source = """fn id[T:Copy](x:T)->T = x
fn main()->Unit = {
 let xs=Vec[u32]()
 let q=id(xs)
}
"""
        self.bound(source, "Vec[u32]", "report.slop.id", "xs")
        self.bound(source.replace("id(xs)", "id[Vec[u32]](xs)"),
                   "Vec[u32]", "report.slop.id", "Vec[u32]")

    def test_alias_unused_parameter_and_result(self):
        for declaration, actual in (
                ("type Alias[T:Copy] = fn(T)->T !{}", "Buffer"),
                ("type Alias[T:Copy] = Empty | Full(usize)", "Buffer"),
                ("type Alias[T:Copy] = {n:usize}", "Vec[u8]"),
                ("type Alias[T:Copy] = {x:T}", "Result[usize,Buffer]")):
            with self.subTest(declaration=declaration):
                source = declaration + f"\nfn read(x:Alias[{actual}])->Unit = ()\nfn main()->Unit = ()"
                self.bound(source, actual, "report.slop.Alias", actual)

    def test_bound_on_second_argument_of_an_instantiated_record(self):
        source = """type Slot[A,B:Copy] = {n:A,v:B}
type Outer[T] = {s:Slot[usize,T]}
fn read(x:Outer[Buffer])->Unit = ()
fn main()->Unit = ()
"""
        self.bound(source, "Buffer", "report.slop.Slot", "T", "B:Copy")

    def test_standard_consumers_check_element_layouts(self):
        for module, function, args in (("vec", "first", "xs"), ("stream", "collect", "xs,|x| true")):
            with self.subTest(function=function):
                source = f"""use std.{module}.{{{function}}}
type Hidden = opaque {{inner:Buffer}}
fn read(in xs:Vec[Hidden])->Unit = {{ let a={function}({args}) }}
fn main()->Unit = ()
"""
                self.bound(source, "report.slop.Hidden", f"std/{module}.slop.{function}", "xs")

    def test_no_user_defined_bounds_or_compound_constraints(self):
        for bound in ("Missing", "Copy+Copy", "Copy[u8]"):
            source = f"fn bad[T:{bound}](x:T)->T = x\nfn main()->Unit = ()"
            self.assertIn("only the Copy constraint", self.compile(source, status=1)["message"])
