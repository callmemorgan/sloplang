"""Inline callback inference, capture lifetimes and local return paths."""

import json
import subprocess
import unittest

from bootstrap.sources import compiler_path
from bootstrap.test_callbacks import CallbackChecks
from bootstrap.test_file_input import ROOT, build_c


STEP = """type Step = fn(usize)->usize !{}
fn apply(x:usize,f:Step)->usize = f(x)
fn inc(x:usize)->usize = x+1
"""
SWITCH = STEP + """fn forward(x:usize,f:Step)->usize = apply(x,f)
fn read(x:usize)->usize = forward(x,inc)
fn add(offset:usize)->usize = apply(3,|x| x+offset)
fn main()->Unit = print_num(read(add(7)))
"""
RECURSIVE = STEP + """fn later(n:usize,f:Step)->usize = f(series(n-1))
fn series(n:usize)->usize = if n==0 then 0 else later(n,|x| n+x)
fn pair(f g:Step)->usize = f(g(0))
fn main()->Unit = {
  let scale=5
  let bias=3
  print_num(series(20))
  print_num(pair(|x| x*scale,|y| y+bias))
  print_num(apply(2,|a| apply(3,|b| a*b+scale)))
  print_num(apply(8,inc))
}
"""
EXITS = """type Checked = fn(usize)->Result[usize,usize] !{alloc,state}
fn run(n:usize,f:Checked)->Result[usize,usize] = f(n)
fn checked(x:usize)->Result[usize,usize] = if x==0 then Err(77) else Ok(x)
fn show(n limit:usize)->Unit = {
  match run(n,|x| {
    let mut scratchpad=Vec[usize]()
    scratchpad.push(x)
    let y=checked(x)?
    if y>=limit { return Err(99) }
    Ok(scratchpad[0])
  }) { Ok(ok)=>print_num(ok), Err(code)=>print_num(code) }
}
fn main()->Unit = {
  show(0,7)
  show(3,7)
  show(9,7)
}
"""


class LambdaTests(unittest.TestCase):
    compiler = [compiler_path()]
    setUp = CallbackChecks.setUp
    compile = CallbackChecks.compile
    generated = CallbackChecks.generated
    check = CallbackChecks.check

    def reject(self, source, *, code=None, message=None, token=None, flags=()):
        result = self.compile(source, *flags, "--json")
        self.assertEqual((result.returncode, result.stdout[:60]), (1, b""), result.stderr[:300])
        diagnostic = json.loads(result.stderr)
        if code:
            self.assertEqual(diagnostic["code"], code, diagnostic)
        if message:
            self.assertIn(message, diagnostic["message"])
        if token:
            data = (self.work / diagnostic["file"]).read_bytes() if flags else source.encode()
            self.assertEqual(data[diagnostic["start"]:diagnostic["end"]], token.encode())
        return diagnostic

    def test_inline_and_named_providers_share_one_nominal_type(self):
        self.check(SWITCH, b"11\n")
        self.check(RECURSIVE, b"210\n15\n11\n9\n")
        generated = self.generated(RECURSIVE)
        self.assertIn(b"const void *scope", generated)
        self.assertNotIn(b"malloc(", generated)
        self.assertNotIn(b"calloc(", generated)
        self.assertNotIn(b"slop_vec_append(", generated)

    def test_capture_free_keeps_the_function_pointer_representation(self):
        src = SWITCH.replace("x+offset", "x+1")
        self.check(src, b"5\n")
        code = self.generated(src)
        self.assertIn(b"(*ty_Step)(size_t);", code)
        self.assertNotIn(b"adapt_", code)
        self.assertNotIn(b"const void *scope", code)

    def test_zero_arguments_and_boolean_or(self):
        source = """type Read = fn()->usize !{}
fn read(f:Read)->usize = f()
fn plain()->usize = 6
fn main()->Unit = {
  let base=7
  if true || false { print_num(read(|| base+1)) }
  print_num(read(|| 2))
  print_num(read(plain))
}
"""
        self.check(source, b"8\n2\n6\n")
        self.check(source.replace("base+1", "1"), b"1\n2\n6\n")
        self.reject(source.replace("|| 2", "|x| 2"), message="parameter count")
        self.reject(SWITCH.replace("|x| x+offset", "|| offset"), message="parameter count")

    def test_effect_order_and_unused_lambda(self):
        source = """type Sink = fn(usize)->Unit !{io}
fn visit(a b:Sink)->Unit = {
  a(2)
  b(3)
}
fn ignore(a:Sink)->usize = 1
fn pure()->usize !{} = ignore(|i| print_num(i))
fn main()->Unit = {
  let factor=4
  visit(|x| print_num(x*factor),|x| print_num(x+factor))
  print_num(pure())
}
"""
        self.check(source, b"8\n7\n1\n")
        self.reject(source.replace("visit(a b:Sink)->Unit", "visit(a b:Sink)->Unit !{}"),
                    code="missing_effect")
        effect = "|x| { print_num(x)\n x+offset }"
        err = self.reject(SWITCH.replace("|x| x+offset", effect), code="callback_effect", token=effect)
        self.assertEqual((err["callee"], err["actual"]), ("lambda", "io"))
        self.assertEqual(err["via"], ["lambda", "print_num"])

    def test_inference_for_map_and_fold(self):
        entry = self.work / "map.slop"
        entry.write_text("""use std.option.{map,Option,unwrap_or}
use std.iter.{try_fold}
type Row = {duration:usize}
fn reduce(in rows:Vec[Row],minimum:usize)->Result[usize,usize] !{} =
 rows |> try_fold(|r| if r.duration>=minimum then Some(r.duration) else None,0,
                  |n x index| if x>usize_max()-n then Err(index) else Ok(n+x))
fn main()->Unit = {
  let offset=2
  let scaled=map(Some(5),|x| x*offset)
  let wide=map(scaled,|value| value>8)
  if unwrap_or(wide,false) { print_num(unwrap_or(scaled,0)) }
  let mut rows=Vec[Row]()
  rows.push(Row(2))
  rows.push(Row(3))
  rows.push(Row(8))
  match reduce(rows,3) { Ok(n)=>print_num(n), Err(code)=>print_num(code) }
}
""")
        self.check("", b"10\n11\n", "--file", entry)
        entry.write_text(entry.read_text().replace("Some(5)", "None"))
        self.reject("", flags=("--file", entry), code="generic_inference")

    def test_generic_body_and_contextual_union_constructors(self):
        source = """type Map[A,B] = fn(A)->B !{}
fn convert[A,B](x:A,f:Map[A,B])->B = f(x)
fn replace[T](x y:T)->T = convert(x,|v| y)
type Flag = On | Off
fn choose(x:Flag,base:usize)->usize = convert(x,|f| match f { On=>base,Off=>0 })
fn main()->Unit = {
  if replace(false,true) { print_num(replace(2,3)) }
  print_num(choose(On,7))
  print_num(choose(Off,8))
}
"""
        self.check(source, b"3\n7\n0\n")
        self.reject(source.replace("=>base", "=>true"), code="type_mismatch")

    def test_callback_early_return_and_question_mark_drop_local_storage_only(self):
        self.check(EXITS, b"77\n3\n99\n")
        exe = self.work / "trace"
        build_c(exe, b"#define SLOP_VEC_TRACE\n" + self.generated(EXITS))
        result = subprocess.run([exe], capture_output=True, check=True, timeout=10)
        self.assertEqual(result.stderr.splitlines(), [b"vec alloc", b"vec free"]*3)
        self.reject(EXITS.replace("let y=checked(x)?", "break\n    let y=x"), message="outside loop")

    def test_cannot_store_return_or_select_a_callback_value(self):
        self.reject(STEP + "fn main()->Unit = { let local=|x| x+1 }")
        self.reject(STEP + "fn main()->Step = |x| x+1")
        self.reject(STEP + "fn main()->usize = apply(0,if true then inc else |x| x)")
        self.reject(STEP + "fn main()->usize = apply(0,|x y| x+y)", message="parameter count")
        self.reject(STEP + "fn main()->usize = apply(0,|x| unknown)", message="unknown local")
        self.reject(STEP + "fn main()->usize = apply(0,|x| true)", code="type_mismatch")
        self.reject(STEP + "fn bad(x:usize)->usize = apply(1,|x| x)\nfn main()->Unit = ()",
                    message="hides an active binding")

    def test_only_immutable_plain_values_can_cross_the_boundary(self):
        cases = [
            ("let mut n=1", "n+i", "n"),
            ("let rows=Vec[usize]()", "rows.len+i", "rows"),
            ("let rows=Vec[usize]()\n let view=rows.view()", "view.len+i", "view"),
            ("let handles=words(1)", "word_get(handles,0)+i", "handles"),
            ("let value=Outer(Inner(words(1)))", "word_get(value.item.handle,0)+i", "value"),
        ]
        extra = "type Inner = {handle:Words}\ntype Outer = {item:Inner}\n"
        for binding, expr, token in cases:
            source = STEP + extra + "fn main()->usize = {\n " + binding + "\n apply(0,|i| " + expr + ")\n}"
            with self.subTest(expr=expr):
                self.reject(source, code="lambda_capture", token=token)
        self.reject(STEP + "fn bad(op:Step)->usize = apply(1,|x| op(x))\nfn main()->Unit = ()",
                    code="lambda_capture", token="op")
        self.reject(STEP + "fn bad(in v:Vec[usize])->usize = apply(1,|x| v.len+x)\nfn main()->Unit = ()",
                    code="lambda_capture", token="v")

    def test_a_caller_range_cannot_mark_the_lifted_body(self):
        # The lambda must start with fresh arithmetic and bounds facts.
        source = """type Read = fn()->usize !{}
fn read(f:Read)->usize = f()
fn show(s:Bytes)->Unit = {
 for i in 0..s.len {
  print_num(read(|| widen(s[i])+i+1))
 }
}
fn main()->Unit = show("ab")
"""
        self.check(source, b"98\n100\n")
        generated = self.generated(source)
        self.assertNotIn(b"SL_AT_PROVEN(", generated)
        self.assertNotIn(b"SL_NEXT_PROVEN(", generated)
        self.assertIn(b"at(v_s, v_i)", generated)

    def test_capture_keeps_module_privacy_and_can_read_a_validated_record(self):
        lib = self.work / "lib.slop"
        lib.write_text("""pub type Box = opaque {n:usize}
pub fn make()->Box = Box(37)
pub fn read(b:Box)->usize = b.n
""")
        entry = self.work / "main.slop"
        source = "use lib.{Box,make,read}\n" + STEP + """fn main()->Unit = {
 let config=make()
 print_num(apply(5,|x| x+read(config)))
}
"""
        entry.write_text(source)
        self.check("", b"42\n", "--file", entry)
        entry.write_text(source.replace("read(config)", "config.n"))
        self.reject("", flags=("--file", entry), code="opaque_field", token="n")
