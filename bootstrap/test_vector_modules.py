"""Exercise Vec[T] across imports, native indexes and in-memory source edits."""

import shutil
import unittest
from unittest.mock import patch

from bootstrap import test_file_recheck, test_generic_modules
from bootstrap.sources import compiler_path
from tools import impact, recheck
from tools.focus import Diagnostic, Program, native


SLOPC = compiler_path()


class NativeVectorModuleTests(unittest.TestCase):
    setUp = test_file_recheck.FileRecheckTests.setUp
    start = test_file_recheck.FileRecheckTests.start
    finish = test_file_recheck.FileRecheckTests.finish
    exchange = test_file_recheck.FileRecheckTests.exchange
    reject = test_file_recheck.FileRecheckTests.reject
    run_c = test_file_recheck.FileRecheckTests.run_c
    check = test_generic_modules.GenericFileSessionTests.check

    def test_standard_helpers_copy_extend_and_handle_missing_indices(self):
        (self.root / "std").mkdir()
        for file in ("option.slop", "vec.slop"):
            shutil.copyfile(test_file_recheck.ROOT / "std" / file, self.root / "std" / file)
        source = b"""use std.option.{Option,unwrap_or}
use std.vec.{get,first,last,copy,extend}

fn main()->Unit = {
  let mut a = Vec[usize]()
  print_num(unwrap_or(first(a),10))
  print_num(unwrap_or(last(a),11))
  print_num(unwrap_or(get(a,0),12))
  for i in 0..130 { a.push(i) }
  let mut x = copy(a)
  extend(mut x,a)
  a.set(0,42)
  print_num(unwrap_or(first(x),13))
  print_num(unwrap_or(last(x),14))
  print_num(unwrap_or(get(x,130),15))
  print_num(unwrap_or(get(x,260),16))
  print_num(unwrap_or(get(x,usize_max()),17))
  print_num(x.len)
  print_num(a[0])
}
"""
        self.enterContext(patch.object(test_file_recheck, "SLOPC", SLOPC))
        self.start()
        self.check(source, b"10\n11\n12\n0\n129\n0\n16\n17\n260\n42\n")
        self.reject(source.replace(b"\n}", b"\n  extend(mut x,x)\n}"), "loan_conflict", b"x")

    def test_change_vector_loans_to_views_and_edit_bounds(self):
        self.start()
        original = b"""fn read(in data:Vec[u16])->u16 = data[0]
fn main()->Unit = {
 let mut xs=Vec[u16]()
 xs.push(11)
 xs.push(42)
 print_num(read(xs))
}
"""
        view = original.replace(b"Vec[u16]", b"[u16]", 1)
        section = view.replace(b"read(xs)", b"read(xs[1..2])")
        for s in (original, view, section, view, original):
            self.check(s, b"42\n" if s == section else b"11\n")
        self.reject(section.replace(b"in data:[u16]", b"in data:[u32]").replace(
            b"->u16", b"->u32"), "argument_type", b"xs[1..2]")

    def test_unchanged_constructors_after_an_earlier_body_adds_a_type(self):
        (self.root / "model.slop").write_text("""pub type Id = {n:usize}
pub type Box[T] = {item:T}
pub type Unused = {flag:Bool}
""")
        self.entry.write_text("""use model.{Box,Id,Unused}
fn seed()->usize = 1
fn empty()->Vec[usize] !{alloc} = Vec[usize]()
fn count()->usize !{alloc} = {
  let xs = Vec[Box[Id]]()
  let frozen = move(xs)
  frozen.len
}
fn main()->Unit = {
  let mut values = empty()
  values.push(seed()+count())
  print_num(values[0])
}
""")
        p = Program.load(self.entry, compiler=SLOPC, root=self.root)
        # The only reference to the imported types is inside a constructor.
        context = p.context("count")
        for line in ("use model.{Box,Id}", "pub type Box[T]", "pub type Id =",
                     "Vec[T]()->Vec[T]", "move(Vec[T])->Vec[T]"):
            self.assertIn(line, context)
        self.assertNotIn("Unused", context)
        self.assertNotIn("? Vec", context)
        self.assertEqual(p.callers("Vec"), ("empty", "count"))

        shifted = "{ let xs = Vec[Box[Bytes]]()\n xs.len+42 }"
        with recheck.Session(p) as session:
            for body in ("1", shifted):
                reply = session.check("seed", body, p.revision("seed"))
                self.assertEqual(reply.output, p.check("seed", body))
                self.assertGreater(reply.reused, 0)
            self.run_c(reply.output, b"42\n")
            for body, code, span in (
                ("Vec[Box[Id]]()", "type_mismatch", "Vec[Box[Id]]()"),
                ("{ let mut xs = Vec[usize]()\n xs.push(2)\n move(xs) }", "missing_effect", "push"),
            ):
                with self.assertRaises(Diagnostic) as clean:
                    p.check("empty", body)
                with self.assertRaises(Diagnostic) as cached:
                    session.check("empty", body, p.revision("empty"))
                error = cached.exception.fields
                self.assertEqual(error, clean.exception.fields)
                self.assertEqual(error["code"], code)
                self.assertEqual(body.encode()[slice(*error["body"])], span.encode())
            restored = session.check("seed", "1", p.revision("seed"))
            self.assertEqual(restored.output, session.baseline.output)
        self.assertEqual(self.entry.read_bytes(), p.data)

    def write_modules(self):
        (self.root / "ops.slop").write_text("""// π
pub fn append[T](mut xs:Vec[T],v:T)->Unit = xs.push(v)
pub fn pick[T](in xs:Vec[T])->T = xs[0]
""")
        for name, n in (("a", 20), ("b", 22)):
            (self.root / f"{name}.slop").write_text(f"""use ops.{{append,pick}}
pub type Id = {{n:usize}}
pub fn make_{name}()->Vec[Id] = {{
  let mut xs = Vec[Id]()
  append(mut xs,Id({n}))
  append(mut xs,Id({n+1}))
  move(xs)
}}
pub fn read_{name}(in xs:Vec[Id])->usize = pick(xs).n
""")
        self.entry.write_text("""use a.{Id,make_a,read_a}
use b.{make_b,read_b}
fn main()->Unit = {
  let x = choose()
  let y = make_b()
  print_num(read_a(x)+read_b(y))
}
fn choose()->Vec[Id] = make_a()
""")

    def test_index_distinguishes_same_named_vector_elements(self):
        self.write_modules()
        p = Program.load(self.entry, compiler=SLOPC, root=self.root)
        generated = native(SLOPC, p.data, *p.flags)
        rows = impact.index(p, p.data, generated)
        self.assertEqual(rows[p.unit, "main"][None]["effects"], ["io", "alloc", "state"])
        ops = self.root / "ops.slop"
        for name, effects in (("append", ["alloc", "state"]), ("pick", [])):
            instances = rows[str(ops), name]
            self.assertCountEqual(instances, [f"ops.slop.{name}[{m}.slop.Id]" for m in ("a", "b")])
            declaration = p.modules[ops].public[name]
            for row in instances.values():
                self.assertEqual((row["start"], row["end"]), (declaration.start, declaration.end))
                self.assertIn(b"{", generated[row["c_start"]:row["c_end"]])
                self.assertEqual(row["effects"], effects)

    def test_owner_mismatch_and_changed_import_recover_in_one_session(self):
        self.write_modules()
        source = self.entry.read_bytes()
        ops = self.root / "ops.slop"
        original = ops.read_bytes()
        self.enterContext(patch.object(test_file_recheck, "SLOPC", SLOPC))
        self.start()
        self.assertEqual(self.check(source, b"42\n")["specializations"], 4)
        error = self.reject(source.replace(b"make_a()", b"make_b()"), "type_mismatch", b"make_b()")
        self.assertEqual((error["expected"], error["actual"]), ("Vec[a.slop.Id]", "Vec[b.slop.Id]"))
        ops.write_bytes(original + b"type Hidden = {n:usize}\n"
                        b"pub fn count(in xs:Vec[Hidden])->usize = xs.len\n")
        self.assertIn("private", self.reject(source, "compile", b"Hidden", ops)["message"])
        ops.write_bytes(original.replace(b"xs[0]", b"false"))
        self.reject(source, "type_mismatch", b"false", ops)
        ops.write_bytes(original.replace(b"xs[0]", b"xs[1]"))
        self.check(source, b"44\n")
        ops.write_bytes(original)
        self.check(source, b"42\n")


if __name__ == "__main__":
    unittest.main()
