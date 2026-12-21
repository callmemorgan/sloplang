"""Check scoped generic callbacks through both ordinary Slop compilers."""

import os
import sys
import unittest

from bootstrap.test_callbacks import CallbackChecks, MAIN, STEP
from bootstrap.test_compiler import ROOT, SCANNER
from bootstrap.test_generics import IDENTITY, IDS, OPTION


TRANSFORM = "pub type Transform[A,B] = fn(A)->B !{}\n"
APPLY = TRANSFORM + "pub fn apply[A,B](x:A,f:Transform[A,B])->B = f(x)\n"
INC = "fn inc(x:usize)->usize = x+1\n"


class GenericCallbackChecks:
    # Reuse the strict C build and execution checks without rerunning the callback corpus.
    setUp = CallbackChecks.setUp
    compile = CallbackChecks.compile
    generated = CallbackChecks.generated
    check = CallbackChecks.check
    reject = CallbackChecks.reject

    def test_provider_guides_literal_width_and_result_without_context(self):
        source = APPLY + """
fn main()->Unit = {
  let n = apply(255,number)
  let text = apply(n,label)
  let length = apply[Bytes,usize](text,count)
  print_num(n)
  print_line(text)
  print_num(length)
  print_num(apply(text,twice))
}
fn number(b:u8)->usize = widen(b)
fn label(n:usize)->Bytes = if n==255 then "byte" else "other"
fn count(text:Bytes)->usize = text.len
fn twice(text:Bytes)->usize = text.len+text.len
"""
        self.check(source, b"255\nbyte\n4\n8\n")
        self.reject(source.replace("apply(255", "apply(256"), reason=b"range")

    def test_nested_provider_signature_supplies_both_type_arguments(self):
        self.check(OPTION + """
type Read[A,B] = fn(Option[A])->Result[B,Bytes] !{}
fn run[X,Y](read:Read[X,Y])->Result[Y,Bytes] = read(None)
fn measure(item:Option[Bytes])->Result[usize,Bytes] = match item {
  Some(s) => Ok(s.len), None => Ok(42)
}
fn main()->Unit = {
  let answer = run(measure)
  match answer { Ok(n) => print_num(n), Err(s) => print_line(s) }
}
""", b"42\n")

    def test_forwarding_across_modules_preserves_declaration_identity(self):
        (self.work / "api.slop").write_text(APPLY)
        (self.work / "other.slop").write_text(TRANSFORM)
        relay = self.work / "relay.slop"
        source = """use api.{Transform,apply}
pub fn relay[X,Y](x:X,op:Transform[X,Y])->Y = {
  let y = apply(x,op)
  y
}
"""
        relay.write_text(source)
        path = self.work / "main.slop"
        path.write_text("""use relay.{relay}
fn count(s:Bytes)->usize = s.len
fn main()->Unit = print_num(relay("abc",count))
""")
        self.check("", b"3\n", "--file", path)
        relay.write_text(source.replace("api.{Transform,apply}",
                                        "api.{apply}\nuse other.{Transform}"))
        self.assertIn(os.fsencode(relay), self.reject("", "--file", path))

    def test_generic_function_with_fixed_callback(self):
        self.check(STEP + INC + """
fn choose[T](a b:T,step:Step)->T = if step(1)==2 then a else b
fn main()->Unit = {
  print_line(choose("yes","no",inc))
  print_num(choose[usize](42,0,inc))
}
""", b"yes\n42\n")

    def test_forwarding_and_invocation_have_distinct_effects(self):
        source = """
type Sink[T] = fn(T)->Unit !{io}
fn send[T](x:T,f:Sink[T])->Unit = f(x)
fn relay[T](x:T,f:Sink[T])->Unit = send[T](x,f)
fn ignore[T](f:Sink[T])->Unit !{} = ()
fn put(s:Bytes)->Unit = print_line(s)
fn quiet()->Unit !{} = ignore(put)
fn main()->Unit !{io} = relay("ok",put)
"""
        self.check(source, b"ok\n")
        self.reject(source.replace("main()->Unit !{io}", "main()->Unit !{}"),
                    reason=b"missing effect")
        self.reject(source + "fn reserve(s:Bytes)->Unit !{clock} = ()\n"
                    "fn bad()->Unit = ignore(reserve)", reason=b"callback")

    def test_provider_bound_includes_indirect_callback_invocation(self):
        source = APPLY + INC + """
type Action[T] = fn(T)->T !{io}
fn invoke[T](x:T,op:Action[T])->T = op(x)
fn indirect(x:usize)->usize = invoke(x,inc)
fn main()->Unit = print_num(apply(41,indirect))
"""
        self.check(source.replace("!{io}", "!{}"), b"42\n")
        if self.precise_callbacks:
            self.check(source, b"42\n")
        else:
            self.reject(source, reason=b"callback")
        self.reject(source.replace("= op(x)", "!{io} = op(x)"), reason=b"callback")

    def test_wrong_signature_arity_and_nominal_types(self):
        prefix = APPLY + INC + IDS + MAIN + """
fn raw(id:NodeId)->usize = id.raw
fn add(x y:usize)->usize = x+y
"""
        for bad in (
            "fn bad(f:Transform)->Unit = ()",
            "fn bad(f:Transform[usize])->Unit = ()",
            "fn bad(f:Transform[usize,usize,Bool])->Unit = ()",
            "fn bad(f:Transform[usize,usize])->usize = f(1,2)",
            "fn bad(f:Transform[usize,usize])->usize = f(true)",
            "fn bad()->usize = Transform[usize,usize](1)",
            "fn bad()->usize = apply(1,add)",
            "fn bad()->usize = apply(Offset(1),raw)",
            "fn bad()->Bytes = apply[usize,Bytes](1,inc)",
            "fn bad(f:Transform[NodeId,usize])->usize = apply(Offset(1),f)",
        ):
            with self.subTest(bad=bad):
                self.reject(prefix + bad)

    def test_callback_type_arguments_matter_even_with_identical_signatures(self):
        source = IDS + INC + """
type Read[T] = fn(usize)->usize !{}
fn use_read(f:Read[NodeId])->usize = f(1)
fn forward(op:Read[NodeId])->usize = use_read(op)
fn main()->Unit = print_num(forward(inc))
"""
        self.check(source, b"2\n")
        self.reject(source.replace("op:Read[NodeId]", "op:Read[Offset]"))

    def test_callback_cannot_hide_a_generic_callable(self):
        self.reject(STEP + INC + IDENTITY + """
fn apply(identity:Step)->usize = identity(1)
fn main()->Unit = print_num(apply(inc))
""")

    def test_concrete_providers_and_inline_callbacks(self):
        prefix = APPLY + INC + IDENTITY + MAIN + "fn bad(offset:usize)->usize = "
        for provider in ("identity", "inc(1)", "if true then inc else inc"):
            with self.subTest(provider=provider):
                self.reject(prefix + f"apply[usize,usize](1,{provider})")
        example = prefix + "apply[usize,usize](1,|x| x+offset)"
        if self.precise_callbacks:
            self.check(example, b"")
        else:
            self.reject(example)

    def test_callbacks_cannot_be_stored_nested_or_used_as_values(self):
        for bad in (
            "type Box[T] = {f:Transform[T,T]}",
            "type Choice[T] = Stored(Transform[T,T]) | Empty",
            "type Chain[T] = fn(Transform[T,T])->T !{}",
            "type Factory[T] = fn()->Transform[T,T] !{}",
            "fn bad(f:Option[Transform[usize,usize]])->Unit = ()",
            "fn bad(mut f:Transform[usize,usize])->Unit = ()",
            "fn bad(f:Transform[usize,usize])->Transform[usize,usize] = f",
            "fn bad(f:Transform[usize,usize])->Unit = { let copy = f }",
            "fn bad(f:Transform[usize,usize])->Unit = { let copy = identity(f) }",
        ):
            with self.subTest(bad=bad):
                self.reject(TRANSFORM + OPTION + IDENTITY + MAIN + bad)

    def test_unused_declarations_still_check_signature_row_and_mode(self):
        for bad in (
            "type Bad[T,T] = fn(T)->T !{}",
            "type Bad[T] = fn(T)->Missing !{}",
            "type Bad[T] = fn(ByteView)->T !{}",
            "type Bad[T] = fn(T)->ByteVec !{alloc}",
            "type Bad[T] = fn(T)->T",
            "type Bad[T] = fn(T)->T !{io,io}",
            "type Bad[T] = fn(T)->T !{unknown}",
        ):
            with self.subTest(bad=bad):
                self.reject(MAIN + bad)
        self.reject(SCANNER + TRANSFORM + "fn compile(mut self:Compiler)->Unit = ()", "--compiler")


class NativeGenericCallbackTests(GenericCallbackChecks, unittest.TestCase):
    precise_callbacks = True
    compiler = [ROOT / "build/slopc"]


class PythonGenericCallbackTests(GenericCallbackChecks, unittest.TestCase):
    precise_callbacks = False  # The frozen Python bootstrap charges the whole bound.
    compiler = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]


if __name__ == "__main__":
    unittest.main()
