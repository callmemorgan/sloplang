"""A public record can expose its fields without exporting its constructor."""

import json
import unittest

from bootstrap.sources import compiler_path
from bootstrap.test_callbacks import CallbackChecks
from bootstrap.test_compiler import ROOT


LIB = """pub type Status = private {code:usize}
pub fn start()->Status = Status(100)
pub fn finish()->Status = Status(599)
"""
USE = "use api.{Status,start,finish}\n"


class PrivateRecords(unittest.TestCase):
    compiler = [compiler_path()]
    setUp = CallbackChecks.setUp
    compile = CallbackChecks.compile
    generated = CallbackChecks.generated
    check = CallbackChecks.check

    def files(self, api, source):
        (self.work / "api.slop").write_text(api)
        entry = self.work / "main.slop"
        entry.write_text(source)
        return "--file", entry

    def reject(self, flags, code, token, *extra):
        result = self.compile("", *flags, "--json", *extra)
        self.assertEqual((result.returncode, result.stdout), (1, b""))
        err = json.loads(result.stderr)
        self.assertEqual(err["code"], code, err)
        if "--body" in extra:
            start, end = err["body"]
            data = extra[extra.index("--body") + 1].encode()
        else:
            start, end = err["start"], err["end"]
            data = (self.work / err["file"]).read_bytes()
        self.assertEqual(data[start:end], token.encode())
        return err

    def test_read_pass_and_replace_complete_values(self):
        flags = self.files(LIB, USE + """type Box = {item:Status}
fn replace(mut slot:Status,value:Status)->Unit = { slot=value }
fn main()->Unit = {
 let mut box=Box(start())
 let copy=box.item
 replace(mut box.item,finish())
 if copy==start() { print_num(copy.code) }
 print_num(box.item.code)
}
""")
        self.check("", b"100\n599\n", *flags)
        self.generated("", *flags, "--target", "wasm32-wasi")
        self.reject(flags, "private_constructor", "Status", "--focus", "main",
                    "--body", "print_num(Status(700).code)")

    def test_construction_in_unused_or_instantiated_template(self):
        for body in ["fn main()->usize = Status(600).code",
                     "fn forge[T](x:T)->Status = Status(600)\nfn main()->usize = 0"]:
            with self.subTest(body=body):
                self.reject(self.files(LIB, USE + body), "private_constructor", "Status")
        generic = """pub type Box[T] = private {item:T}
pub fn wrap[T](v:T)->Box[T] = Box(v)
"""
        source = "use api.{Box,wrap}\nfn main()->Unit = print_num(wrap(42).item)\n"
        self.check("", b"42\n", *self.files(generic, source))
        for callee in ("Box", "Box[usize]"):
            flags = self.files(generic, source.replace("wrap(42)", callee + "(42)"))
            self.reject(flags, "private_constructor", "Box")

    def test_no_writable_paths_to_fields_on_either_side(self):
        write = "fn change(mut n:usize)->Unit = { n=600 }\n"
        for record, make, field in [("Status", "start()", "code"),
                                    ("Box", "Box(start())", "item.code")]:
            extra = "" if record == "Status" else "type Box = {item:Status}\n"
            source = USE + write + extra + f"""fn main()->Unit = {{
 let mut slot={make}
 change(mut slot.{field})
}}
"""
            self.reject(self.files(LIB, source), "private_field", "code")
        hidden = LIB + write + "fn forge(mut x:Status)->Unit = change(mut x.code)\n"
        self.reject(self.files(hidden, USE + "fn main()->Unit = ()"), "private_field", "code")
        nested = """pub type Inner = {n:usize}
pub type Box = private {item:Inner}
pub fn start()->Box = Box(Inner(7))
"""
        source = "use api.{Box,start}\n" + write + "fn forge(mut b:Box)->Unit = change(mut b.item.n)\n"
        self.reject(self.files(nested, source + "fn main()->Unit = ()"), "private_field", "item")

    def test_generic_instance_cannot_lose_field_protection(self):
        api = "pub type Box[T] = private {value:T}\n"
        source = """use api.{Box}
fn set(mut n:usize)->Unit = { n=1 }
fn change(mut b:Box[usize])->Unit = set(mut b.value)
fn main()->Unit = ()
"""
        self.reject(self.files(api, source), "private_field", "value")

    def test_reject_owners_and_interior_mutability(self):
        for ty, extra in [("Words", ""), ("ByteVec", ""), ("Vec[u32]", ""),
                          ("Holder", "type Holder = {x:Buffer}\n"),
                          ("Holder", "type Holder = Value(WordMap) | Nothing\n"),
                          ("Holder", "type Holder = {x:Vec[usize]}\n"),
                          ("Result[usize,Words]", "")]:
            with self.subTest(ty=ty, extra=extra):
                source = extra + f"type Box = private {{item:{ty}}}\nfn main()->Unit = ()\n"
                result = self.compile(source, "--json")
                self.assertEqual(result.returncode, 1)
                self.assertIn("requires plain fields", json.loads(result.stderr)["message"])
        source = "type Box[T] = private {item:T}\nfn main()->Unit = { let b=Box(words(0)) }\n"
        self.assertIn(b"requires plain fields", self.compile(source).stderr)

    def test_modifier_is_contextual_and_visible_to_tools(self):
        self.check("type Choice = private | Other\nfn main()->usize = match private {"
                   "private=>0,Other=>1}", b"")
        self.check("fn private()->usize = 0\nfn main()->usize = private()", b"")
        self.assertIn(b"private_record\n", self.generated(LIB, "--tree"))
        info = json.loads(self.generated(LIB, "--symbols", "--json"))["symbols"]
        self.assertEqual((info[0]["kind"], info[0]["public"], info[0]["private_constructor"]),
                         ("record", True, True))
        self.assertNotIn("private_constructor", info[1])
        query = self.generated("", *self.files(LIB, USE + "fn main()->usize = start().code\n"),
                               "--focus", "main", "--compact")
        self.assertIn(b"private {code:usize}", query)

    def test_checked_standard_status(self):
        source = """use std.http.{Status,parse_status,is_server_error}
fn accept(raw:u32)->usize = match parse_status(raw) {
 Ok(s) => if is_server_error(s) then 1 else 2,
 Err(n) => if n==raw then 3 else 4
}
fn main()->Unit = {
 for i in 0..65536 {
  let expected=if i<100 || i>=600 then 3 else if i>=500 then 1 else 2
  if accept(u32(i))!=expected { print_num(i) }
 }
 print_num(accept(4294967295))
}
"""
        flags = (*self.files(LIB, source), "--std-root", ROOT / "std")
        self.check("", b"3\n", *flags)
        self.reject(flags, "private_constructor", "Status", "--focus", "accept", "--body",
                    "if is_server_error(Status(raw)) then 1 else 2")
