"""Compare plain Slop values through the native compiler and generated C."""

import json
import os
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SLOPC = Path(os.environ.get("SLOPC", ROOT / "build/slopc")).resolve()
EXPECT = """
fn expect[T](a b:T,same:Bool,label:Bytes)->Unit !{io} = {
  let equal = a==b
  let different = a!=b
  if equal!=same || different==same then print_line(label) else ()
}
"""
TYPES = """
type Node = {raw:usize}
type Offset = {raw:usize}
type Box[T] = {item:T}
type Option[T] = Some(T) | None
"""


class ValueEqualityTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def compile(self, source):
        return subprocess.run([SLOPC, "--json"], input=source.encode(), cwd=self.work,
                              capture_output=True, timeout=10, check=False)

    def check(self, source, expected=b"", *, data=b"", harness=b""):
        result = self.compile(source)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        code = result.stdout
        if harness:
            code = b"#define main slop_user_main\n" + code + b"\n#undef main\n" + harness
        exe = self.work / "program"
        cc = shlex.split(os.environ.get("CC", "cc"))
        subprocess.run([*cc, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic",
                        "-pthread", "-I", ROOT / "bootstrap", "-x", "c", "-", "-lm", "-o", exe],
                       input=code, cwd=self.work, check=True, timeout=60)
        run = subprocess.run([exe], input=data, cwd=self.work, capture_output=True, timeout=10, check=False)
        self.assertEqual((run.returncode, run.stderr), (0, b""))
        self.assertEqual(run.stdout, expected)

    def reject(self, prefix, expression):
        result = self.compile(prefix + expression)
        self.assertEqual((result.returncode, result.stdout), (1, b""))
        issue = json.loads(result.stderr)
        self.assertEqual(issue["category"], "compile", issue)
        self.assertGreaterEqual(issue["start"], len(prefix.encode()), issue)
        self.assertLess(issue["start"], issue["end"], issue)
        self.assertLessEqual(issue["end"], len((prefix + expression).encode()), issue)
        return issue

    def test_nested_records_and_active_payloads_compare_bytes_by_content(self):
        self.check(EXPECT + """
type Packet = {ready:Bool,body:Body}
type Body = Empty | Word(Entry) | Alias(Entry) | End
type Entry = {id:Id,text:Bytes}
type Id = {value:usize}
fn main(in s:[u8])->Unit = {
  let first = Entry(Id(7),s[0..3])
  let copy = Entry(Id(7),s[3..6])
  let packet = Packet(true,Word(first))
  expect(packet,Packet(true,Word(copy)),true,"same content")
  expect(packet,Packet(false,Word(copy)),false,"first field")
  expect(packet,Packet(true,Alias(copy)),false,"different tag")
  expect(Word(first),Word(Entry(Id(8),copy.text)),false,"nested id")
  expect(Word(first),Word(Entry(Id(7),s[6..9])),false,"after NUL")
  expect(Word(first),Word(Entry(Id(7),s[0..2])),false,"length")
  expect(Alias(first),Alias(copy),true,"second payload")
  expect(End,Empty,false,"empty tags")
  expect(Empty,Empty,true,"same tag")
  expect(Empty,Word(first),false,"missing payload")
}
""", data=b"a\0\xffa\0\xffa\0\xfe")

    def test_concrete_generic_instances_and_results(self):
        self.check(EXPECT + TYPES + """
fn main()->Unit = {
  let item = Box(Some(Some(Node(7))))
  expect(item,Box(Some(Some(Node(7)))),true,"nested generic")
  expect(item,Box(Some(Some(Node(8)))),false,"inner field")
  expect(item,Box(Some(None)),false,"inner tag")
  expect(item,Box(None),false,"outer tag")
  expect(Some(Box("key")),Some(Box(join_bytes("k","ey"))),true,"second instance")
  let ok:Result[Box[Node],Bytes] = Ok(Box(Node(7)))
  let err:Result[Box[Node],Bytes] = Err("failed")
  expect(ok,Ok(Box(Node(7))),true,"success")
  expect(ok,Ok(Box(Node(8))),false,"success payload")
  expect(err,Err(join_bytes("fail","ed")),true,"error")
  expect(ok,err,false,"result tag")
  let done:Result[Unit,Bytes] = Ok()
  expect(done,Ok(()),true,"unit success")
  expect(done,Err("bad"),false,"unit and error")
  expect[Result[Unit,Bytes]](Err("bad"),Err("worse"),false,"error payload")
  if done==Ok() then () else print_line("context on left")
  if Err("failed")!=err then print_line("context on right") else ()
}
""")

    def test_both_operands_constrain_record_fields_before_none(self):
        self.check(TYPES + """
type Pair[A,B] = {left:A,right:B}
fn eq[T](a b:T)->Bool = a==b
fn main()->Unit = {
  if Pair(Some(true),None)==Pair(None,Some(1)) { print_line("forward") }
  if Pair(None,Some(1))==Pair(Some(true),None) { print_line("reverse") }
  if eq(Pair(Some(false),None),Pair(None,Some(1))) { print_line("generic") }
  if eq(Pair(None,Some(1)),Pair(Some(false),None)) { print_line("reversed call") }
  let inferred=if true then Pair(Some(1),None) else Pair(None,Some(2))
  if inferred!=Pair(Some(1),None) { print_line("value branch") }
  if !eq(Pair(Some(4),Some(1)),Pair(Some(u8(4)),Some(-1+2))) { print_line("width") }
}
""")

    def test_float_fields_follow_scalar_equality(self):
        self.check(EXPECT + """
type Reading = {value:f64}
type Sample = Missing | Found(Reading)
fn main()->Unit = {
  let zero = real(0)
  let nan = Found(Reading(real_bits(1,2146959360)))
  expect(Found(Reading(zero)),Found(Reading(-zero)),true,"signed zero")
  expect(nan,nan,false,"NaN")
}
""")

    def test_operands_run_once_in_order_and_only_when_reached(self):
        self.check("""
type Pair = {a:usize,b:usize}
type Item = Absent | Present(Pair)
fn trace(n:usize)->Pair = {
  write_num(n)
  Pair(n/3,n%2)
}
fn main()->Unit = {
  if trace(1)!=trace(2) then print_line("different") else ()
  if Present(trace(3))==Present(trace(5)) then print_line("equal") else ()
  if Absent!=Present(trace(6)) || trace(7)==trace(8) then print_line("tag") else ()
  if Absent==Present(trace(9)) && trace(10)!=trace(11) then print_line("bad") else ()
}
""", b"12different\n35equal\n6tag\n9")

    def test_record_padding_and_inactive_union_storage_are_ignored(self):
        # Force different object representations for identical Slop values.
        self.check("""
type Padded = {byte:u8,n:usize}
type Value = Small(u8) | Large(Padded) | Empty
fn same(a b:Padded)->Bool !{} = a==b
fn different(a b:Value)->Bool !{} = a!=b
fn main()->Unit = ()
""", harness=b"""
#include <string.h>
int main(void) {
    ty_Padded a, b;
    memset(&a, 0, sizeof a);
    memset(&b, 0x55, sizeof b);
    a.f_byte = b.f_byte = 3;
    a.f_n = b.f_n = 9;
    if (!sl_same(a, b)) return 1;
    ty_Value x = sl_Empty(), y = sl_Empty();
    memset(&x.data, 0, sizeof x.data);
    memset(&y.data, 0x55, sizeof y.data);
    if (sl_different(x, y)) return 2;
    x.tag = y.tag = sl_Small(0).tag;
    x.data.p_Small = y.data.p_Small = 4;
    if (sl_different(x, y)) return 3;
    y.data.p_Small = 5;
    return sl_different(x, y) ? 0 : 4;
}
""")

    def test_distinct_nominal_types_and_instantiations_do_not_mix(self):
        prefix = TYPES + "type A = Left(usize)\ntype B = Right(usize)\nfn main()->Unit = ()\n"
        for left, right in (
            ("Node", "Offset"), ("A", "B"), ("Node", "usize"),
            ("Box[Node]", "Box[Offset]"), ("Option[Node]", "Option[Offset]"),
            ("Result[usize,Node]", "Result[usize,Offset]"),
        ):
            for op in ("==", "!="):
                with self.subTest(left=left, right=right, op=op):
                    issue = self.reject(prefix + f"fn bad(a:{left},b:{right})->Bool = ", f"a{op}b")
                    self.assertEqual(issue["code"], "type_mismatch", issue)
                    self.assertEqual((issue["expected"], issue["actual"]), (left, right))

    def test_owners_and_resources_even_in_inactive_arms_are_rejected(self):
        prefix = TYPES + """
type State = Idle | Active(Buffer)
type Owner = {ids:Vec[usize]}
type Outer = {data:Owner}
fn main()->Unit = ()
"""
        for params in (
            "a b:Buffer", "a b:State", "a b:Box[State]", "a b:Option[Pattern]",
            "a b:Result[Unit,Box[Buffer]]", "in a b:Vec[usize]", "in a b:ByteVec",
            "in a b:Owner", "in a b:Outer",
        ):
            for op in ("==", "!="):
                with self.subTest(params=params, op=op):
                    self.reject(prefix + f"fn bad({params})->Bool = ", f"a{op}b")
        self.reject(prefix + "fn bad()->Bool = ", "Idle==Idle")
        self.reject(prefix + "fn bad(x:Box[Buffer])->Bool = same(x,x)\nfn same[T](a b:T)->Bool = ", "a==b")
        self.reject(prefix + "fn load()->Result[Owner,Bytes] = Ok(Owner(Vec[usize]()))\nfn bad()->Bool = ",
                    "load()!=load()")

    def test_plain_aggregates_have_no_ordering(self):
        for ty in ("Node", "Option[Node]", "Result[Unit,Bytes]"):
            for op in ("<", "<=", ">", ">="):
                with self.subTest(ty=ty, op=op):
                    self.reject(TYPES + f"fn main()->Unit = ()\nfn bad(a b:{ty})->Bool = ", f"a{op}b")


if __name__ == "__main__":
    unittest.main()
