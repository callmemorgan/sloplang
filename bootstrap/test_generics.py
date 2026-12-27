"""Check user-defined generics through both Slop-to-C compilers."""

from pathlib import Path
import json
import re
import subprocess
import sys
import tempfile
import unittest

from bootstrap.test_compiler import ROOT, SCANNER, build_native


MAIN = "fn main()->Unit = ()\n"
IDENTITY = "fn identity[T](x:T)->T = x\n"
PAIR = "type Pair[A,B] = {left:A,right:B}\n"
OPTION = "type Option[T] = None | Some(T)\n"
IDS = "type NodeId = {raw:usize}\ntype Offset = {raw:usize}\n"


class GenericChecks:
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def compile(self, source, *flags):
        return subprocess.run([*self.compiler, *flags], cwd=self.work, input=source.encode(),
                              capture_output=True, timeout=10)

    def check(self, source, expected, *flags):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        exe = self.work / "program"
        build_native(result.stdout, exe)
        run = subprocess.run([exe], cwd=self.work, input=b"", capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stderr, b"")
        self.assertEqual(run.stdout, expected)
        return result.stdout

    def reject(self, source, *flags, reason=None):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertRegex(result.stderr, rb"^compile \d+ \d+ .+(?:\n  .+){0,2}\n$")
        if reason:
            self.assertIn(reason, result.stderr)

    def test_one_identity_definition_per_concrete_type(self):
        code = self.check(IDENTITY + """
fn main()->Unit = {
  let n = identity(42)
  let s = identity("hello")
  print_num(identity[usize](n))
  print_line(identity[Bytes](s))
}
""", b"42\nhello\n")
        # Count definitions, ignoring prototypes and the spelling of generated names.
        definitions = re.findall(rb"\b(size_t|Bytes)\s+\w+\s*\(\s*\1\s+\w+\s*\)\s*\{", code)
        self.assertCountEqual(definitions, [b"size_t", b"Bytes"])

    def test_forward_declarations_inferred_pairs_and_explicit_forwarding(self):
        self.check("""
fn main()->Unit = {
  let pair = Pair[usize,Bytes](1,"hello")
  let reversed = flip(pair)
  print_line(reversed.left)
  print_num(reversed.right)
  let again = flip(Pair("world",NodeId(7)))
  print_num(again.left.raw)
  print_line(again.right)
  print_num(identity[Pair[usize, Bytes]](pair).left)
}
fn flip[A,B](p:Pair[A,B])->Pair[B,A] = swap[B,A](identity(p.right),p.left)
fn swap[X,Y](x:X,y:Y)->Pair[X,Y] = Pair(x,y)
""" + PAIR + IDENTITY + IDS, b"hello\n1\n7\nworld\n1\n")

    def test_option_inference_nullary_cases_and_ordinary_match(self):
        self.check(OPTION + """
fn fallback[T](item:Option[T],other:T)->T = match item {
  Some(x) => x, None => other
}
fn empty[T]()->Option[T] = None
fn absent()->Option[usize] = empty()
fn show(item:Option[usize])->Unit = print_num(fallback(item,99))
fn main()->Unit = {
  let mut item = Some(1)
  show(item)
  item = None
  show(item)
  show(None())
  show(None[usize]())
  show(absent())
  print_line(fallback(Some("present"),"absent"))
  print_line(fallback(empty[Bytes](),"absent"))
}
""", b"1\n99\n99\n99\n99\npresent\nabsent\n")

    def test_finite_nesting_of_the_same_generic_sum(self):
        self.check(OPTION + """
fn flatten[T](item:Option[Option[T]])->Option[T] = match item {
  Some(inner) => inner, None => None
}
fn show(item:Option[Option[usize]])->Unit = match flatten(item) {
  Some(n) => print_num(n), None => print_line("empty")
}
fn main()->Unit = {
  let nested = Some(Some(7))
  show(nested)
  show(Some(None))
  show(None)
}
""", b"7\nempty\nempty\n")

    def test_contextual_payloads_and_multiple_type_parameters(self):
        self.check(IDENTITY + """
type Choice[A,B] = First(A) | Second(B)
fn choose(ok:Bool)->Choice[u8,Bytes] =
  if ok then First(identity(255)) else Second("miss")
fn display(v:Choice[u8,Bytes])->Unit = match v {
  First(b) => print_num(widen(b)), Second(s) => print_line(s)
}
fn main()->Unit = {
  display(choose(true))
  display(choose(false))
  let a = First[u8,Bytes](0)
  display(a)
  let s = "AZ"
  let i = 1
  print_num(widen(identity(s[i])))
  print_line(identity[Bytes](s[0..i]))
}
""", b"255\nmiss\n0\n90\nA\n")

    def test_partial_context_preserves_byte_width_and_implicit_self(self):
        self.check(PAIR + OPTION + IDENTITY + """
fn left[A,B](p:Pair[A,B])->A = p.left
fn first[T](a b:T)->T = a
fn missing()->Option[u8] = left(Pair(None,true))
fn byte()->u8 = 7
fn current[T](self:T)->T = self
fn show(self:usize)->Unit = {
  let n = identity(current())
  let p = Pair(current(),current())
  print_num(n)
  print_num(p.left+p.right)
}
fn main()->Unit = {
  print_num(widen(left(Pair(1,true))))
  let item = first(Some(255),Some(byte()))
  match item { Some(n) => print_num(widen(n)), None => () }
  match missing() { Some(n) => (), None => print_line("missing") }
  show(7)
}
""", b"1\n255\nmissing\n7\n14\n")

    def test_later_arguments_and_branches_supply_nested_context(self):
        self.check(OPTION + """
fn first[T](a b:T)->T = a
fn value()->Result[usize,Bool] = Ok(3)
fn show(x:Option[usize])->Unit = match x {
  Some(n) => print_num(n), None => print_line("empty")
}
fn nested(x:Option[Option[usize]])->Unit = match x {
  Some(inner) => show(inner), None => print_line("outer")
}
fn main()->Unit = {
  let a = first(Some(None),Some(Some(1)))
  let b = if false then Some(None) else Some(Some(2))
  let c = first(if true then None else None,Some(3))
  let d = if false then first(None,None) else Some(4)
  let e = first(if true then Err(true) else Err(false),value())
  nested(a)
  nested(b)
  show(c)
  show(d)
  match e { Ok(n) => print_num(n), Err(flag) => print_num(if flag then 5 else 0) }
}
""", b"empty\n2\nempty\n4\n5\n")

    def test_nested_result_and_generic_sum_propagate_the_same_error(self):
        self.check(OPTION + PAIR + IDS + """
type Entry[T] = {data:Option[Result[T,Bytes]],fallback:Bytes}
fn lift[T,E](r:Result[T,E])->Result[Option[T],E] = Ok(Some(r?))
fn read(e:Entry[Pair[NodeId,Bytes]])->Result[Option[Pair[NodeId,Bytes]],Bytes] = match e.data {
  Some(result) => lift(result), None => Ok(None)
}
fn display(e:Entry[Pair[NodeId,Bytes]])->Unit = match read(e) {
  Err(msg) => print_line(msg),
  Ok(item) => match item {
    Some(pair) => {
      print_num(pair.left.raw)
      print_line(pair.right)
    },
    None => print_line(e.fallback)
  }
}
fn main()->Unit = {
  display(Entry(Some(Ok(Pair(NodeId(7),"node"))),"unused"))
  display(Entry(Some(Err("broken")),"unused"))
  display(Entry(None,"empty"))
}
""", b"7\nnode\nbroken\nempty\n")

    def test_generic_records_hold_sums_and_keep_value_semantics(self):
        self.check(PAIR + OPTION + IDENTITY + """
type Token = Ready | Failed(Bytes)
fn main()->Unit = {
  let mut p = Pair(Ready,Some(1.25))
  let saved = identity(p)
  p = Pair(Failed("changed"),None)
  match saved.left { Ready => print_line("ready"), Failed(s) => print_line(s) }
  match saved.right {
    Some(f) => print_num(if f==1.25 then 1 else 0), None => ()
  }
  match p.left { Ready => (), Failed(s) => print_line(s) }
  if identity(true) then print_num(2) else ()
}
""", b"ready\n1\nchanged\n2\n")

    def test_same_type_recursion_reuses_each_specialization(self):
        self.check("""
fn repeat[T](x:T,n:usize)->T = if n==0 then x else repeat(x,n-1)
fn main()->Unit = {
  print_num(repeat(7,4))
  print_line(repeat[Bytes]("done",3))
}
""", b"7\ndone\n")

    def test_arguments_run_once_in_order_and_effects_reach_callers(self):
        source = PAIR + OPTION + """
fn tick(n:usize)->usize = {
  print_num(n)
  n
}
fn pick[T](a b:T)->T = {
  print_num(3)
  a
}
fn forward[T](a b:T)->T = pick[T](a,b)
fn main()->Unit !{io} = {
  let p = Pair(forward(tick(1),tick(2)),Some(tick(4)))
  print_num(p.left)
  match p.right { Some(n) => print_num(n), None => () }
}
"""
        self.check(source, b"1\n2\n3\n4\n1\n4\n")
        self.reject(source + "fn pure()->usize !{} = forward(1,2)", reason=b"effect")
        self.reject(source.replace("pick[T](a b:T)->T =", "pick[T](a b:T)->T !{} ="),
                    reason=b"effect")
        self.reject(MAIN + """
fn reserved[T](v:T)->T !{io} = v
fn pure()->usize !{} = reserved[usize](7)
""", reason=b"effect")

    def test_compiler_mode_option_of_node_id(self):
        self.check(SCANNER + OPTION + IDENTITY + """
type NodeId = {raw:usize}
fn find(hit:Bool)->Option[NodeId] = if hit then Some(NodeId(7)) else None
fn emit(mut self:Compiler,id:Option[NodeId])->Unit = match id {
  Some(node) => write(if node.raw==7 then "ok" else "bad"),
  None => write("empty")
}
fn compile(mut self:Compiler)->Unit = {
  emit(identity(find(true)))
  emit(find(false))
}
""", b"okempty", "--compiler")
        for private in ("Token", "Mark", "Compiler", "Parser"):
            with self.subTest(private=private):
                self.reject(SCANNER + OPTION + "fn compile(mut self:Compiler)->Unit = ()\n"
                            f"fn f(x:Option[{private}])->Unit = ()", "--compiler")

    def test_invalid_declarations_and_type_names(self):
        for bad in (
            "type Bad[T,T] = {x:T}",
            "type Bad[usize] = {x:usize}",
            "type Bad[T] = {x:T,x:T}",
            "type Bad[T] = {x:Unknown}",
            "type Bad[T] = A(T) | A",
            "type Bad[T] = A(T,T)",
            "fn bad[T,T](x:T)->T = x",
            "fn bad[T](x:T[usize])->T = x",
            "fn bad[T](x:Missing)->T = x",
            "fn bad[T](x:T)->Unknown = x",
            "fn bad[T](x:T)->T = x\nfn other(x:T)->T = x",
            "fn bad[T:Unknown](x:T)->T = x",
            "fn print_num[T](x:T)->Unit = ()",
            "fn identity[T](x:T)->T = x\nfn identity(x:usize)->usize = x",
        ):
            with self.subTest(bad=bad):
                self.reject(MAIN + bad)
        self.reject("fn main[T]()->Unit = ()")

    def test_invalid_unused_interfaces_do_not_hide_behind_specialization(self):
        for decl in (
            "fn bad[T](x:T,x:T)->T = x",
            "fn bad[T](a self:T)->T = a",
            "fn bad[T](mut a:T)->Unit !{} = ()",
            "fn bad[T](mut a:Buffer)->Unit = ()",
            "type Bad[T] = {value:Unit}",
            "type Bad[T] = Error(ByteView) | Success(T)",
            "type Bad[T] = {x:Bad[T]}",
            "type Bad[T] = {x:Option[Bad[T]]}",
            "type Bad[T] = {x:Result[T,Bad[T]]}",
            "type A[T] = {b:B[T]}\ntype B[U] = Missing | Found(A[U])",
            "type T[B] = {x:B}\nfn get[T](x:T[usize],y:T)->T = y",
        ):
            with self.subTest(decl=decl):
                self.reject(MAIN + OPTION + decl)

    def test_partial_context_through_an_applied_field(self):
        self.check(OPTION + PAIR + """
fn get[A,B](p:Pair[Option[A],B],fallback:A)->A =
  match p.left { Some(n) => n, None => fallback }
fn main()->Unit = {
  print_num(widen(get(Pair(Some(255),true),0)))
  print_num(widen(get(Pair(None,10),3)))
  print_line(get(Pair(Some("nested"),5),"missing"))
}
""", b"255\n3\nnested\n")

    def test_wrong_arity_and_non_generic_applications(self):
        prefix = MAIN + PAIR + OPTION + IDENTITY + IDS
        for bad in (
            "fn f(x:Option)->Unit = ()",
            "fn f(x:Pair[usize])->Unit = ()",
            "fn f(x:Option[usize,Bool])->Unit = ()",
            "fn f(x:Option[Missing])->Unit = ()",
            "fn f(x:Option[Pair[usize]])->Unit = ()",
            "fn f(x:NodeId[usize])->Unit = ()",
            "fn f()->usize = identity[usize,Bool](1)",
            "fn f()->usize = identity[Missing](1)",
            "fn f()->usize = identity[usize]()",
            "fn f()->usize = identity(1,2)",
            "fn f()->Unit = print_num[usize](1)",
            "fn f()->NodeId = NodeId[usize](1)",
            "fn f()->Option[usize] = Option[usize](1)",
            "fn f()->Option[usize] = None[usize](1)",
            "fn f()->Option[usize] = Some[usize]()",
            "fn f()->Pair[usize,Bool] = Pair[usize](1,true)",
            "fn f()->Pair[usize,Bool] = Pair(1)",
        ):
            with self.subTest(bad=bad):
                self.reject(prefix + bad)

    def test_every_specialized_function_body_is_checked(self):
        self.reject("""
fn zero[T](value:T)->T = 0
fn main()->Unit = {
  print_num(zero(1))
  print_line(zero("wrong"))
}
""")
        self.reject(MAIN + IDS + """
fn relay[T,E](r:Result[T,E])->Result[T,Offset] = Ok(r?)
fn wrong(r:Result[usize,NodeId])->Result[usize,Offset] = relay(r)
""", reason=b"error type")

    def test_incomplete_or_conflicting_inference_and_nominal_identity(self):
        prefix = MAIN + PAIR + OPTION + IDENTITY + IDS + """
fn empty[T]()->Option[T] = None
fn first[T](x y:T)->T = x
type Choice[A,B] = Left(A) | Right(B)
"""
        for bad in (
            "fn f()->Unit = { let x = None }",
            "fn f()->Unit = { let x = None() }",
            "fn f()->Unit = { let x = empty() }",
            "fn f()->Unit = { let x = Left(1) }",
            "fn f()->Unit = { let x = first(true,1) }",
            "fn f()->Unit = { let x = identity[usize](true) }",
            "fn f()->Bytes = identity[usize](1)",
            "fn f()->Option[usize] = None[Bool]()",
            "fn f()->Option[usize] = Some(true)",
            "fn f()->Pair[usize,Bool] = Pair(true,1)",
            "fn f(x:Option[NodeId])->Option[Offset] = x",
            "fn f(x:Pair[NodeId,Bytes])->Pair[Offset,Bytes] = identity(x)",
            "fn f()->NodeId = first(NodeId(1),Offset(2))",
        ):
            with self.subTest(bad=bad):
                self.reject(prefix + bad)

    def test_literal_range_is_checked_after_substitution(self):
        for bad in (
            "fn f()->u8 = identity(256)",
            "fn f()->Unit = { let x = identity[u8](256) }",
            "fn f()->Option[u8] = Some(256)",
            "fn f()->Unit = { let x = Pair[usize,u8](1,256) }",
            "fn f()->usize = identity[usize](18446744073709551616)",
        ):
            with self.subTest(bad=bad):
                self.reject(MAIN + IDENTITY + PAIR + OPTION + bad, reason=b"range")

    def test_invalid_matching_and_projection(self):
        for bad in (
            "fn f(x:Option[usize])->usize = match x { Some(n) => n }",
            "fn f(x:Option[usize])->usize = match x { Some(n) => n, None => 0, None => 1 }",
            "fn f(x:Option[usize])->usize = match x { Some => 1, None => 0 }",
            "fn f(x:Option[usize])->usize = match x { Some(n) => n, None(n) => n }",
            "fn f(x:Option[Bytes])->usize = match x { Some(n) => n, None => 0 }",
            "fn f(x:Pair[usize,Bytes])->usize = x.right",
            "fn f(x:Pair[usize,Bytes])->usize = x.missing",
        ):
            with self.subTest(bad=bad):
                self.reject(MAIN + PAIR + OPTION + bad)

    def test_byte_snapshots_can_outlive_their_owner(self):
        self.check(OPTION + IDENTITY + """
fn save(in v:ByteVec)->Option[Bytes] = Some(identity(vec_bytes(v)))
fn snapshot()->Option[Bytes] = {
  let mut v = byte_vec()
  vec_extend(mut v,"saved")
  let copy = save(v)
  vec_clear(mut v)
  copy
}
fn main()->Unit = match snapshot() {
  Some(text) => print_line(text), None => ()
}
""", b"saved\n")

    def test_inference_preserves_writable_argument_modes(self):
        source = PAIR + """
fn exchange[T](mut a b:T)->Unit !{state} = {
  let saved = a
  a = b
  b = saved
}
fn main()->Unit !{state,io} = {
  let mut p = Pair(3,4)
  exchange(mut p.left,mut p.right)
  print_num(p.left)
  print_num(p.right)
}
"""
        self.check(source, b"4\n3\n")
        self.reject(source.replace("mut p.right", "mut p.left"), reason=b"overlapping")
        self.reject(source.replace("mut p.left", "p.left"))
        for call in ("identity(mut n)", "Some(mut n)", "Pair(mut n,true)"):
            with self.subTest(call=call):
                self.reject(IDENTITY + OPTION + PAIR
                            + "fn main()->Unit = { let mut n = 1\nlet x = " + call + " }")

    def test_owners_views_and_loans_cannot_escape_through_generics(self):
        prefix = MAIN + OPTION + IDENTITY
        for payload in ("Unit", "ByteVec", "ByteView", "Result[ByteVec,Bytes]"):
            with self.subTest(payload=payload):
                self.reject(prefix + f"fn f(x:Option[{payload}])->Unit = ()")
        for bad in (
            "fn f()->Unit = { let x = identity(byte_vec()) }",
            "fn f()->Unit = { let v = byte_vec()\nlet x = Some(move(v))\nlet y=move(v) }",
            "fn f()->Unit = { let v = byte_vec()\nlet x = identity(vec_view(v)) }",
            "fn f(in v:ByteVec)->Unit = { let x = identity(v) }",
            "fn f(mut v:ByteVec)->Unit = { let x = identity[ByteVec](v) }",
            "fn f(in v:ByteVec)->Unit = { let w = vec_view(v)\nlet x = Some(w) }",
            "type Step = fn(usize)->usize !{}\nfn f(g:Step)->Unit = { let x = identity(g) }",
        ):
            with self.subTest(bad=bad):
                self.reject(prefix + bad)

    def test_recursive_layouts_and_growing_polymorphic_recursion(self):
        for bad in (
            "type Loop[T] = {item:Loop[T]}\nfn f(x:Loop[usize])->Unit = ()",
            "type Loop[T] = More(Loop[Option[T]]) | End\nfn f(x:Loop[usize])->Unit = ()",
            "type Node = {next:Option[Node]}",
            "fn grow[T](x:T)->Unit = grow(Some(x))\nfn f()->Unit = grow(1)",
            "fn grow[T](x:T)->Unit = grow[Option[T]](Some(x))\nfn f()->Unit = grow(1)",
            "fn a[T](x:T)->Unit = b(Some(x))\nfn b[T](x:T)->Unit = a(x)\nfn f()->Unit = a(1)",
        ):
            with self.subTest(bad=bad):
                self.reject(MAIN + OPTION + bad)


class NativeGenericTests(GenericChecks, unittest.TestCase):
    compiler = [ROOT / "build/slopc"]

    def test_inferred_and_explicit_nested_types_share_the_depth_budget(self):
        # Inferring Pair's first field copies Tag[A] from pick's signature.
        # Tag and Box take the last two slots in a chain of 64 instances.
        prefix = PAIR + """
type Box[T] = {x:T}
type Tag[T] = Missing | Present(Box[T])
fn pick[A,B](x:A,p:Pair[Tag[A],B])->Unit = ()
fn main()->Unit = step1(1)
"""
        for name in ("Pair", "Pair[Tag[T],Bool]"):
            for depth in (62, 63):
                with self.subTest(name=name, depth=depth):
                    steps = "".join(f"fn step{i}[T](x:T)->Unit = step{i+1}(x)\n"
                                    for i in range(1, depth))
                    source = prefix + steps + f"fn step{depth}[T](x:T)->Unit = pick(x,{name}(Missing,true))"
                    if depth == 62:
                        result = self.compile(source)
                        self.assertEqual(result.returncode, 0, result.stderr)
                    else:
                        self.reject(source, reason=b"generic specialization depth exceeded")

    def test_diagnostics_identify_the_concrete_types_and_effect_path(self):
        prefix = OPTION + IDENTITY + PAIR
        result = self.compile(prefix + MAIN + """
fn bad(a:Option[Pair[usize,Bool]])->Option[Pair[usize,Bytes]] = a
""", "--json")
        self.assertEqual((result.returncode, result.stdout), (1, b""))
        error = json.loads(result.stderr)
        self.assertEqual(error["expected"], "Option[Pair[usize,Bytes]]")
        self.assertEqual(error["actual"], "Option[Pair[usize,Bool]]")
        result = self.compile("""
fn relay[T](x:T)->T = trace(x)
fn trace[T](x:T)->T = { print_line("called")
 x }
fn main()->usize !{} = relay(10)
""", "--json")
        self.assertEqual((result.returncode, result.stdout), (1, b""))
        error = json.loads(result.stderr)
        self.assertEqual(error["via"], ["main", "relay[usize]", "trace[usize]", "print_line"])

    def test_generic_slices_cannot_store_handles(self):
        for mode in ("in x:[Buffer]", "mut x:[Buffer]"):
            with self.subTest(mode=mode):
                self.reject(MAIN + f"fn bad[T]({mode})->Unit = ()")



class PythonGenericTests(GenericChecks, unittest.TestCase):
    compiler = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]

    def test_the_reference_compiler_only_returns_unit_with_a_writable_parameter(self):
        self.reject(MAIN + "fn bad[T](mut a:T)->T = a")

    def test_frozen_compiler_rejects_copy_bounds(self):
        self.reject(MAIN + "fn bad[T:Copy](x:T)->T = x")

    def test_frozen_compiler_rejects_owner_fields(self):
        self.reject("fn main()->Unit = ()\ntype Bad[T] = {value:ByteVec}")


if __name__ == "__main__":
    unittest.main()
