"""Exercise generic declarations across modules, source edits and the native index."""

import json
import os
import sys
import unittest

from bootstrap import test_file_recheck
from bootstrap.test_modules import FILE, MAIN, ROOT, ModuleChecks


LIB = """pub type Pair[A,B] = {left:A,right:B}
pub type Option[T] = Some(T) | None
pub fn identity[T](x:T)->T = keep[T](x)
fn keep[T](x:T)->T = x
"""


class GenericModuleChecks:
    # Share the file fixtures without running the ordinary module corpus twice.
    setUp = ModuleChecks.setUp
    write = ModuleChecks.write
    invoke = ModuleChecks.invoke
    build_program = ModuleChecks.build_program
    check_program = ModuleChecks.check_program
    check_error = ModuleChecks.check_error

    def test_imported_constructors_and_private_helper_scope(self):
        self.write("lib.slop", LIB)
        self.write("main.slop", """use lib.{Pair,Option,identity}
fn keep(x:usize)->usize = x+1
fn show(v:Option[Pair[usize,Bytes]])->Unit = match v {
  Some(p) => { print_num(keep(p.left))
               print_line(p.right) },
  None => print_line("empty")
}
fn main()->Unit = {
  let p = Pair[usize,Bytes](identity[usize](41),"ok")
  let v = Some(identity[Pair[usize,Bytes]](p))
  show(v)
  show(None)
}
""")
        self.check_program(b"42\nok\nempty\n", *FILE)

    def test_module_identity_of_both_the_generic_and_its_argument(self):
        self.write("lib.slop", LIB)
        for name, value in (("a", 10), ("b", 11)):
            self.write(f"{name}.slop", f"""use lib.{{Option,identity}}
pub type Slot[T] = {{value:T}}
pub type Id = {{n:usize}}
pub fn make_{name}()->Slot[usize] = Slot[usize]({value})
pub fn read_{name}(s:Slot[usize])->usize = s.value
pub fn tag_{name}()->Option[Id] = Some(identity[Id](Id({value})))
pub fn get_{name}(v:Option[Id])->usize = match v {{ Some(x) => x.n, None => 0 }}
""")
        source = """use a.{make_a,read_a,tag_a,get_a}
use b.{make_b,read_b,tag_b,get_b}
fn main()->Unit = print_num(read_a(make_a())+read_b(make_b())+get_a(tag_a())+get_b(tag_b()))
"""
        self.write("main.slop", source)
        self.check_program(b"42\n", *FILE)
        for call in ("make_a()", "tag_a()"):
            with self.subTest(call=call):
                path = self.write("main.slop", source.replace(call, call.replace("_a", "_b")))
                self.assertIn(os.fsencode(path), self.invoke(*FILE, status=1))

    def test_visibility_and_collisions_include_generic_constructors(self):
        self.write("lib.slop", LIB + "pub fn empty()->Option[usize] = None\n")
        self.write("other.slop", "pub type Reply[T] = Some(T) | Missing\n")
        self.write("mid.slop", "use lib.{identity}\npub fn run()->usize = identity[usize](1)\n")
        for source in (
            "use lib.{keep}\n" + MAIN,
            "use lib.{Some}\n" + MAIN,
            "use mid.{identity}\n" + MAIN,
            "use lib.{Option}\nuse other.{Reply}\n" + MAIN,
            "use lib.{Option}\nfn None()->usize = 0\n" + MAIN,
            "use lib.{Pair}\ntype Pair[T] = {x:T}\n" + MAIN,
            "use lib.{identity}\nfn identity[T](v:T)->T = v\n" + MAIN,
            "use lib.{identity}\nfn main()->usize = keep[usize](1)",
            "use lib.{identity}\nfn main()->Unit = { let v = Some(identity[usize](1)) }",
            "use lib.{identity,empty}\n"
            "fn main()->Unit = { let v = identity[Option[usize]](empty()) }",
        ):
            with self.subTest(source=source):
                path = self.write("main.slop", source)
                self.assertIn(os.fsencode(path), self.invoke(*FILE, status=1))

    def test_canonical_module_alias_preserves_identity_and_rejects_duplicates(self):
        lib = self.write("lib.slop", LIB + "pub fn get()->Option[usize] = Some(42)\n")
        try:
            (self.root / "alias.slop").symlink_to(lib)
        except (OSError, NotImplementedError) as error:
            self.skipTest(str(error))
        self.write("main.slop", """use lib.{Option}
use alias.{get,identity}
fn main()->Unit = match identity[Option[usize]](get()) {
  Some(x) => print_num(x), None => ()
}
""")
        self.check_program(b"42\n", *FILE)
        for name in ("Option", "identity"):
            with self.subTest(name=name):
                self.write("main.slop", f"use lib.{{{name}}}\nuse alias.{{{name}}}\n" + MAIN)
                self.assertIn(b"duplicate", self.invoke(*FILE, status=1))

    def test_public_declarations_cannot_expose_private_types(self):
        self.write("main.slop", "use lib.{identity}\n" + MAIN)
        for declaration in (
            "pub type Record[T] = {field:Hidden[T]}",
            "pub type Reply[T] = Wrap(Option[Hidden[T]])",
            "pub fn read[T](x:Pair[T,Hidden[usize]])->T = x.left",
            "pub fn leak[T](x:T)->Hidden[T] = Hidden[T](x)",
            "pub fn load()->Option[Secret] = None",
        ):
            with self.subTest(declaration=declaration):
                path = self.write("lib.slop", LIB + "type Hidden[T] = {x:T}\n"
                                  "type Secret = {x:usize}\n" + declaration)
                error = self.invoke(*FILE, status=1)
                self.assertIn(os.fsencode(path), error)
                self.assertIn(b"private", error)

    def test_specialization_errors_point_to_the_original_file_and_bytes(self):
        lib = self.write("lib.slop", "// 茶\r\npub fn bad[T](x:T)->T = false\r\n")
        self.write("main.slop", "use lib.{bad}\nfn main()->usize = bad[usize](1)\n")
        self.check_error(lib, "compile", b"false")
        self.write("lib.slop", LIB)
        entry = self.write("main.slop", "// 🐉\r\nuse lib.{identity}\r\n"
                           "fn main()->usize = identity[usize](false)\r\n")
        self.check_error(entry, "compile", b"false")


class PythonGenericModuleTests(GenericModuleChecks, unittest.TestCase):
    compiler = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]
    native = False


class NativeGenericModuleTests(GenericModuleChecks, unittest.TestCase):
    compiler = [test_file_recheck.SLOPC]
    native = True

    def test_index_has_one_row_per_emitted_instance_with_original_spans(self):
        lib = self.write("lib.slop", LIB + "pub fn unused[T](x:T)->T = x\n")
        entry = self.write("main.slop", """use lib.{identity}
fn number()->usize = identity[usize](1)+identity[usize](2)
fn main()->Unit = {
  print_num(number())
  print_line(identity[Bytes]("ok"))
}
""")
        rows = json.loads(self.invoke("--index", *FILE))
        generated = self.invoke(*FILE)
        instances = {"identity": set(), "keep": set()}
        self.assertCountEqual([r["name"] for r in rows],
                              ["main", "number", "identity", "identity", "keep", "keep"])
        last = 0
        for row in sorted(rows, key=lambda r: r["c_start"]):
            name = row["name"]
            path = lib if name in instances else entry
            self.assertEqual(row["file"], str(path))
            declaration = path.read_bytes()[row["start"]:row["end"]]
            self.assertTrue(declaration.startswith(f"fn {name}".encode()), row)
            start, end = row["c_start"], row["c_end"]
            self.assertTrue(last <= start < end <= len(generated), row)
            self.assertIn(b"{", generated[start:end])
            last = end
            if name in instances:
                self.assertTrue(row["specialization"])
                instances[name].add(json.dumps(row["specialization"], sort_keys=True))
            else:
                self.assertNotIn("specialization", row)
        for name, specializations in instances.items():
            self.assertEqual(len(specializations), 2, name)
            self.assertEqual(specializations, {
                json.dumps(f"lib.slop.{name}[{ty}]") for ty in ("Bytes", "usize")
            })


class GenericFileSessionTests(unittest.TestCase):
    setUp = test_file_recheck.FileRecheckTests.setUp
    start = test_file_recheck.FileRecheckTests.start
    finish = test_file_recheck.FileRecheckTests.finish
    exchange = test_file_recheck.FileRecheckTests.exchange
    run_c = test_file_recheck.FileRecheckTests.run_c

    def check(self, source, output):
        fresh, line = self.exchange(source, 0)
        self.assertEqual(fresh.stderr, b"")
        self.assertEqual(json.loads(line)["bytes"], len(fresh.stdout))
        generated = self.child.stdout.read(len(fresh.stdout))
        self.assertTrue(generated == fresh.stdout, "session C differs from clean build")
        self.run_c(generated, output)
        return json.loads(line)

    def reject(self, source, path):
        fresh, line = self.exchange(source, 1)
        self.assertEqual(fresh.stdout, b"")
        self.assertEqual(line, fresh.stderr)
        self.assertEqual(json.loads(line)["file"], str(path))

    def test_changed_opaque_layout_rechecks_copy(self):
        api = self.root / "api.slop"
        start = "pub type Private = opaque {field:Bytes}\n"
        api.write_text(start)
        source = b"""use api.{Private}
type Checked[T:Copy] = {value:T}
type Wrap = {x:Checked[Private]}
fn main()->Unit = print_num(42)
"""
        self.start()
        self.check(source, b"42\n")
        api.write_text(start.replace("Bytes", "Buffer"))
        self.reject(source, self.entry)
        self.check(source.replace(b":Copy", b""), b"42\n")
        self.reject(source, self.entry)
        api.write_text(start)
        self.check(source, b"42\n")

    def test_pure_constructors_remain_pure_on_replay(self):
        source = b"""type Box[T] = {x:T}
fn make()->Box[usize] !{} = Box(42)
fn explicit()->Box[usize] !{} = Box[usize](43)
fn main()->Unit = print_num(make().x+explicit().x)
"""
        self.start()
        self.check(source, b"85\n")
        self.check(source, b"85\n")
        self.check(source.replace(b"42", b"41"), b"84\n")

    def test_reuse_keeps_unrelated_ordinary_helpers(self):
        source = b"""fn id[T](x:T)->T = x
fn stable()->usize = 40
fn main()->Unit = print_num(stable()+id(2))
"""
        self.start()
        self.check(source, b"42\n")
        reply = self.check(source.replace(b"id(2)", b'id("x").len'), b"41\n")
        self.assertEqual((reply["specializations"], reply["reused"]), (1, 1))
        reply = self.check(source.replace(b"id(2)", b"0"), b"40\n")
        self.assertEqual(reply.get("specializations", 0), 0)
        self.assertEqual(reply["reused"], 1)

    def test_shifted_type_arguments_and_recovery_after_failed_frames(self):
        (self.root / "lib.slop").write_text(LIB)
        base = b"""use lib.{Pair,Option,identity}
fn seed()->usize = 1
fn get(v:Option[Pair[usize,Bytes]])->usize = match v {
  Some(p) => p.left+p.right.len, None => 0
}
fn main()->Unit = {
  let pair = Pair[usize,Bytes](seed(),"ok")
  print_num(get(identity[Option[Pair[usize,Bytes]]](Some(pair))))
}
"""
        shifted = base.replace(b"= 1", b"= { let n = identity[usize](39)\n n+1 }")
        self.start()
        self.reject(base.replace(b"Some(pair)", b"Some(false)"), self.entry)
        self.check(base, b"3\n")
        self.check(shifted, b"42\n")
        self.reject(shifted.replace(b"identity[usize]", b"identity[Bool]"), self.entry)
        self.reject(shifted.replace(b"Bytes]]]", b"Bytes]]"), self.entry)
        self.check(shifted.replace(b"Some(pair)", b"None"), b"0\n")
        self.check(base, b"3\n")

    def test_changed_import_and_edited_generic_body_in_dependency(self):
        for name, value, chosen in (("a", 1, "x"), ("b", 2, "y")):
            (self.root / f"{name}.slop").write_text(
                f"pub fn {name}()->usize = {value}\npub fn pick[T](x y:T)->T = {chosen}\n")
        base = (b"use a.{a}\nuse b.{b}\nuse a.{pick}\n"
                b"fn main()->Unit = print_num(pick[usize](a(),b()))\n")
        other = base.replace(b"a.{pick}", b"b.{pick}")
        self.start()
        self.check(base, b"1\n")
        first = self.root / "a.slop"
        original = first.read_bytes()
        first.write_bytes(original.replace(b"= x", b"= y"))
        reply = self.check(base, b"2\n")
        self.assertEqual((reply["specializations"], reply["reused"]), (1, 2))
        first.write_bytes(original)
        self.check(other, b"2\n")
        lib = self.root / "b.slop"
        source = lib.read_bytes()
        lib.write_bytes(source.replace(b"= y", b"= false"))
        self.reject(other, lib)
        lib.write_bytes(source.replace(b"= y", b"= x"))
        self.check(other, b"1\n")
        lib.write_bytes(source)
        self.check(other, b"2\n")
        self.check(base, b"1\n")


if __name__ == "__main__":
    unittest.main()
