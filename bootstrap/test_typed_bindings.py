"""Exercise annotated local bindings through the native parser, checker and emitter."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from bootstrap.test_integers import SLOPC, native
from tools.focus import declarations

OPTION = "type Option[T] = None | Some(T)\n"
IDENTITY = "fn identity[T](x:T)->T = x\n"
MAIN = "fn main()->Unit = {\n"


class TypedBindingTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def compile(self, source, *flags):
        return subprocess.run([SLOPC, "--json", *flags], input=source.encode(), cwd=self.work,
                              capture_output=True, timeout=10, check=False)

    def run_program(self, source, expected, *flags):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        exe = self.work / "program"
        native(result.stdout, exe)
        run = subprocess.run([exe], input=b"", cwd=self.work, capture_output=True, timeout=10, check=False)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stderr, b"")
        self.assertEqual(run.stdout, expected)

    def reject(self, source, *flags, code=None, span=None):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, b"")
        issue = json.loads(result.stderr)
        self.assertEqual(issue["category"], "syntax" if code == "syntax" else "compile", issue)
        if code:
            self.assertEqual(issue["code"], code, issue)
        if span:
            start = source.encode().rindex(span.encode())
            self.assertEqual((issue["start"], issue["end"]), (start, start + len(span.encode())), issue)
        return issue

    def test_tree_keeps_inferred_bindings_and_assignments_unchanged(self):
        source = (MAIN + """let n = 1
let mut b:u8 = 2
let mut x = n
x = n
let y:Option[Vec[T]] = None
}""").encode()
        fn, = declarations(SLOPC, source)
        items = fn.children[-1].children
        self.assertEqual([(n.kind, [child.text(source) for child in n.children]) for n in items], [
            ("bind", ["n", "1"]),
            ("typed_mutable", ["b", "u8", "2"]),
            ("mutable", ["x", "n"]),
            ("assign", ["x", "n"]),
            ("typed_bind", ["y", "Option[Vec[T]]", "None"]),
        ])
        self.assertEqual(items[-1].children[1].kind, "type_apply")
        for bad in ("let x: = 1", "let mut x:i8 1", "let x:Box[] = 1", "x:i8 = 1"):
            with self.subTest(bad=bad):
                self.reject(MAIN + bad + "\n}", code="syntax")

    def test_numeric_context_reaches_arithmetic_calls_branches_and_mutation(self):
        self.run_program(IDENTITY + """
fn add(mut x:i16)->Unit = { x = x+1 }
fn main()->Unit = {
  let byte:u8 = 255
  let mut delta:i16 = identity(-32768)
  add(mut delta)
  delta = delta+2
  let signed:i64 = -9223372036854775808
  let wide:u64 = if true then 18446744073709551615 else 0
  let mut real_value:f64 = -3.5
  real_value = real_value*2.0
  let result:i32 = 1-3*4
  print_num(byte)
  print_num(delta)
  print_num(signed)
  print_num(wide)
  print_line(real_text(real_value))
  print_num(result)
}
""", b"255\n-32765\n-9223372036854775808\n18446744073709551615\n-7\n-11\n")

    def test_annotations_drive_constructors_and_generic_result_inference(self):
        self.run_program(OPTION + IDENTITY + """
fn empty[T]()->Option[T] = None
fn load(ok:Bool)->Result[i8,Bytes] = if ok then Ok(-7) else Err("failed")
fn get(ok:Bool)->Result[i8,Bytes] = {
  let item:Result[i8,Bytes] = Ok(load(ok)?)
  let n:i8 = item?
  Ok(n+1)
}
fn main()->Unit = {
  let q:Option[Bytes] = None
  let mut other:Option[Bytes] = empty()
  other = Some("ready")
  let nested:Option[Option[i16]] = Some(identity(None))
  match q { Some(s) => print_line(s), None => print_line("empty") }
  match other { Some(s) => print_line(s), None => () }
  match get(true) { Ok(x) => print_num(x), Err(e) => print_line(e) }
  match get(false) { Ok(x) => print_num(x), Err(e) => print_line(e) }
}
""", b"empty\nready\n-6\nfailed\n")

    def test_view_diagnostic_retains_the_owner_element_type_and_access_mode(self):
        issue = self.reject(MAIN + "let v=Vec[i8]()\nlet w:ByteView=v.view()\n}",
                            code="type_mismatch", span="v.view()")
        self.assertEqual((issue["expected"], issue["actual"]), ("ByteView", "view Vec[i8]"))

    def test_try_infers_success_from_the_binding_and_error_from_the_caller(self):
        self.run_program(OPTION + """
type Box[T] = {xs:Vec[T]}
fn fresh[T,E]()->Result[Box[T],E] = Ok(Box(Vec[T]()))
fn missing[T,E]()->Result[Option[T],E] = Ok(None)
fn count()->Result[usize,Bytes] = {
  let mut box:Box[i8] = fresh()?
  box.xs.push(-128)
  let v:Option[usize] = missing()?
  print_num(box.xs[0])
  match v { Some(n) => Ok(n), None => Ok(box.xs.len) }
}
fn main()->Unit = match count() { Ok(n) => print_num(n), Err(e) => print_line(e) }
""", b"-128\n1\n")
        # An explicit instantiation still sets both arguments independently.
        prefix = OPTION + """
fn missing[T,E]()->Result[Option[T],E] = Ok(None)
fn test()->Result[usize,Bytes] = {
  let v:Option[i32] = """
        suffix = """
  Ok(0)
}
fn main()->Unit = ()"""
        self.reject(prefix + "missing[i64,Bytes]()?" + suffix, code="type_mismatch")
        self.reject(prefix + "missing[i32,Bool]()?" + suffix, code="error_type")
        self.reject(prefix.replace(":Option[i32] =", " =") + "missing()?" + suffix,
                    code="generic_inference")

    def test_local_annotations_resolve_in_the_defining_module_and_specialization(self):
        (self.work / "lib.slop").write_text("pub " + OPTION + """
pub type Entry = {n:i16}
type Box[T] = {value:T}
pub fn copy[T](x:T)->T = {
  let local:Box[T] = Box(x)
  let y:T = local.value
  y
}
""")
        entry = self.work / "main.slop"
        entry.write_text("""use lib.{Option,Entry,copy}
type Box = {value:Bool}
fn main()->Unit = {
  let first:Entry = Entry(-1234)
  let row:Option[Entry] = Some(copy(first))
  let other:Option[Bytes] = copy(None)
  match row { Some(e) => print_num(e.n), None => () }
  match other { Some(s) => print_line(s), None => print_line("missing") }
}
""")
        self.run_program("", b"-1234\nmissing\n", "--file", entry)
        entry.write_text(entry.read_text().replace("let other:Option[Bytes]", "let other:Hidden"))
        issue = self.reject("", "--file", entry)
        self.assertEqual(Path(issue["file"]), entry)
        self.assertEqual(entry.read_bytes()[issue["start"]:issue["end"]], b"Hidden")

    def test_annotation_never_converts_a_typed_value(self):
        for expected, expression, actual in (
            ("usize", "n", "u8"),
            ("i8", "n", "u8"),
            ("u64", "identity[u32](1)", "u32"),
            ("f64", "1", "usize"),
            ("i16", "1.0", "f64"),
            ("Option[Bytes]", "None[usize]()", "Option[usize]"),
            ("Vec[i16]", "Vec[u16]()", "Vec[u16]"),
        ):
            with self.subTest(expected=expected, expression=expression):
                source = ("// π\r\n" + OPTION + IDENTITY + MAIN + "let n:u8 = 4\n"
                          + f"let mut x:{expected} = {expression}\n}}")
                issue = self.reject(source, code="type_mismatch", span=expression)
                self.assertEqual((issue["expected"], issue["actual"]), (expected, actual))
        self.reject(MAIN + "let mut x:i32 = 1\nx = i16(5)\n}", code="type_mismatch", span="i16(5)")
        self.reject("""fn bad()->Result[Bytes,Bytes] = {
  let x:i32 = other()?
  Ok("ok")
}
fn other()->Result[i8,Bytes] = Ok(1)
fn main()->Unit = ()""", code="type_mismatch", span="other()?")

    def test_literal_limits_use_the_annotated_type_and_target(self):
        for t, literal in (("i8", "-129"), ("u8", "256"), ("u16", "-1"), ("i32", "2147483648"),
                           ("u64", "18446744073709551616"), ("usize", "4294967296")):
            with self.subTest(t=t, literal=literal):
                flags = ("--target", "wasm32-wasi") if t == "usize" else ()
                issue = self.reject(MAIN + f"let x:{t} = {literal}\n}}", *flags, span=literal)
                self.assertEqual(issue["message"], "integer literal out of range")

    def test_annotated_owners_can_move_and_lend_within_a_block(self):
        self.run_program("""
fn fresh[T]()->Vec[T] = Vec[T]()
fn main()->Unit = {
  let original:Vec[i16] = fresh()
  let mut xs:Vec[i16] = move(original)
  xs.push(-3)
  let data = byte_vec()
  let mut bytes:ByteVec = move(data)
  vec_extend(mut bytes,"ok")
  {
    let v:ByteView = vec_view(bytes)
    print_view(v)
  }
  vec_clear(mut bytes)
  let saved = move(xs)
  print_num(saved[0])
}
""", b"ok-3\n")

    def test_annotations_preserve_owner_and_view_restrictions(self):
        owner = MAIN + "let mut data:ByteVec = byte_vec()\n"
        view = owner + "let v:ByteView = vec_view(data)\n"
        for prefix, body, code in (
            (owner, "let copy:ByteVec = data", None),
            (owner, "let mut v:ByteView = vec_view(data)", None),
            (owner, "let copy:ByteVec = move(data)\nvec_clear(mut data)", "use_after_move"),
            (owner, "{ let copy:ByteVec = move(data) }", None),
            (owner, "data = byte_vec()", None),
            (view, "let copy:ByteView = v", None),
            (view, "let copy:ByteVec = move(data)\nprint_view(v)", "live_view"),
            (view, "vec_push(mut data,1)\nprint_view(v)", "live_view"),
            (MAIN + "let xs:Vec[i8] = Vec[i8]()\n", "let ys:Vec[i8] = xs", None),
            (MAIN + "let xs:Vec[i8] = Vec[i8]()\n", "xs.push(2)", None),
        ):
            with self.subTest(body=body):
                self.reject(prefix + body + "\n}", code=code)
        for body in ("let copy:ByteVec = move(data)", "vec_push(mut data,1)"):
            with self.subTest(after_last_read=body):
                result = self.compile(view + "print_view(v)\n" + body + "\n}")
                self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.reject("fn bad(in xs:Vec[i8])->Unit = { let ys:Vec[i8] = move(xs) }\nfn main()->Unit = ()")

    def test_scopes_effects_and_unsupported_types(self):
        for body in (
            "let v:i16 = v", "let v:u8 = 1\nv = 2", "let x = true\n{ let x:u8 = 1 }",
            "{ let x:usize = 1 }\nprint_num(x)", "let x:Unit = print_num(0)",
            "let x:Missing = false", "let x:Option = None", "let x:Option[Unit] = None",
            "let v:Result[ByteVec,Bytes] = Ok(byte_vec())",
            'let mut saved:Bytes = ""\nscratch { let tmp:Bytes = number_text(1)\nsaved = tmp }',
        ):
            with self.subTest(body=body):
                self.reject(OPTION + MAIN + body + "\n}")
        self.reject("fn f(x:u8)->Unit = { let x:u8 = 2 }\nfn main()->Unit = ()", span="x")
        self.reject("fn main()->Unit !{} = { let x:Bytes = number_text(1) }", code="missing_effect")
        self.reject("type F = fn(u8)->u8 !{}\nfn f(x:u8)->u8 !{} = x\n" + MAIN + "let cb:F = f\n}")


if __name__ == "__main__":
    unittest.main()
