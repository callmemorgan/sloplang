"""Check ownership, field loans and cleanup in ordinary native Slop records."""

import json
import os
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path

from bootstrap.sources import compiler_path
from bootstrap.test_compiler import ROOT
from bootstrap.test_ownership import ALLOC, FREE
from bootstrap.test_scratch import ENTER, LEAVE

SLOPC = compiler_path()
MAIN = "fn main()->Unit = ()\n"
TABLE = "type Table = {ids:Vec[usize],name:Bytes}\n"
FACTORIES = TABLE + """
fn single(n:usize)->Vec[usize] = {
  let mut ids = Vec[usize]()
  ids.push(n)
  move(ids)
}
fn table(n:usize)->Table = Table(single(n),"rows")
fn text(s:Bytes)->ByteVec = {
  let mut v = byte_vec()
  vec_extend(mut v,s)
  move(v)
}
"""
LOANS = """
fn size(in self:Table)->usize !{} = self.ids.len
fn add(mut t:Table,n:usize)->Unit !{alloc,state} = t.ids.push(n)
fn first[T](in xs:Vec[T])->T !{} = xs[0]
fn append[T](mut xs:Vec[T],x:T)->Unit !{alloc,state} = xs.push(x)
"""
PAIR = "type Pair = {id:Vec[usize],ids:Vec[usize],data:ByteVec}\n"
INDEX = """
type Index = {ids:Vec[usize],entries:WordMap,label:ByteVec}
type Box[T] = {value:T}
fn index(m:WordMap)->Index = Index(Vec[usize](),m,byte_vec())
fn add(mut t:Index,key:Bytes,n:usize)->Unit = {
  t.ids.push(n)
  vec_extend(mut t.label,key)
  map_put(t.entries,key,n)
}
"""


class NativeRecordOwnerTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def compile(self, source, *flags):
        return subprocess.run([SLOPC, "--json", *flags], cwd=self.work, input=source.encode(),
                              capture_output=True, timeout=10, check=False)

    def generate(self, source, *flags):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        self.assertTrue(result.stdout)
        return result.stdout

    def build(self, source, *flags):
        code = self.generate(source, *flags)
        exe = self.work / "program"
        cc = shlex.split(os.environ.get("CC", "cc"))
        subprocess.run([*cc, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic",
                        "-pthread", "-DSLOP_VEC_TRACE", "-DSLOP_SCRATCH_TRACE",
                        "-I", ROOT / "bootstrap", "-x", "c", "-", "-lm", "-o", exe],
                       input=code, check=True, timeout=60)
        return exe

    def check(self, source, output, trace, *flags):
        exe = self.build(source, *flags)
        run = subprocess.run([exe], cwd=self.work, input=b"", capture_output=True, timeout=10, check=False)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, output)
        self.assertEqual(run.stderr, trace)

    def reject(self, prefix, bad, suffix="", *, code=None):
        result = self.compile(prefix + bad + suffix)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, b"")
        issue = json.loads(result.stderr)
        self.assertEqual(issue["category"], "compile", issue)
        self.assertTrue(issue["message"].strip(), issue)
        if code:
            self.assertEqual(issue["code"], code, issue)
        # A failure in a declaration or setup must not count as a rejection.
        self.assertGreaterEqual(issue["start"], len(prefix.encode()), issue)
        self.assertLess(issue["start"], issue["end"], issue)
        self.assertLessEqual(issue["end"], len((prefix + bad).encode()), issue)
        return issue

    def reject_cases(self, prefix, cases, suffix="\n}", *, code=None):
        for case in cases:
            with self.subTest(case=case):
                self.reject(prefix, case, suffix, code=code)

    def reject_before_last_read(self, prefix, read, cases):
        """Each case must fail before a read of a live view, and compile after it."""
        self.reject_cases(prefix, cases, f"\n{read}\n}}", code="live_view")
        for case in cases:
            with self.subTest(after_last_read=case):
                self.generate(f"{prefix}{read}\n{case}\n}}")

    def test_fresh_and_moved_fields_reborrow_and_write_back_after_growth(self):
        self.check(FACTORIES + LOANS + """
fn fill(mut self:Table)->Unit !{alloc,state} = {
  for i in 1..4097 {
    if i==4096 then { return append(mut self.ids,i) } else ()
    self.ids.push(i)
  }
}
fn main()->Unit !{alloc,state,io} = {
  let empty = Table(Vec[usize](),"empty")
  print_num(size(empty))
  let ids = single(0)
  let mut t = Table(move(ids),"rows")
  fill(mut t)
  print_num(size(t))
  print_num(t.ids.pop())
  t.ids.set(0,99)
  print_num(first(t.ids))
  t.ids.clear()
  add(mut t,7)
  let frozen = move(t)
  print_line(frozen.name)
  print_num(frozen.ids[0])
}
""", b"0\n4097\n4096\n99\nrows\n7\n", ALLOC + FREE)

    def test_sibling_fields_are_disjoint_while_views_and_loans_are_live(self):
        self.check(FACTORIES + PAIR + """
fn copy(in a:Vec[usize],mut b:Vec[usize])->Unit = b.push(a[0])
fn write_both(mut a b:Vec[usize])->Unit = {
  a.push(b[0])
  b.push(a[0])
}
fn saved()->Bytes = {
  let bytes = text("alpha")
  let mut p = Pair(single(3),single(5),move(bytes))
  {
    let w = p.id.view()
    let label = vec_view(p.data)
    copy(p.id,mut p.ids)
    p.ids.push(p.id[0])
    print_num(w[0]+p.ids[1]+p.ids[2])
    print_view(label)
  }
  let snapshot = vec_bytes(p.data)
  vec_clear(mut p.data)
  vec_extend(mut p.data,"beta")
  vec_push(mut p.data,33)
  print_line(vec_bytes(p.data))
  write_both(mut p.id,mut p.ids)
  print_num(p.id[1]+p.ids[3])
  snapshot
}
fn main()->Unit = {
  print_line(saved())
  err_line("returned")
}
""", b"9\nalphabeta!\n8\nalpha\n", ALLOC * 3 + FREE * 3 + b"returned\n")

    def test_byte_field_methods_and_builtins_share_one_buffer(self):
        self.check("""
type Packet = {data:ByteVec}
fn finish(mut bytes:ByteVec)->Unit = vec_push(mut bytes,33)
fn packet()->Packet = {
  let mut p = Packet(byte_vec())
  p.data.push(255)
  vec_extend(mut p.data,"bc")
  {
    let w = p.data.view()
    print_num(w.len)
    print_num(widen(w[0]))
  }
  p.data.set(0,65)
  write_byte(p.data.pop())
  print_num(p.data.len)
  print_line(vec_bytes(p.data))
  p.data.clear()
  finish(mut p.data)
  return move(p)
}
fn main()->Unit = {
  let p = packet()
  err_line("caller")
  write_byte(p.data[0])
  print_num(vec_len(p.data))
}
""", b"3\n255\nc2\nAb\n!1\n", ALLOC + b"caller\n" + FREE)

    def test_nested_records_return_only_the_selected_owner(self):
        self.check("type Sheet = {items:Table,data:ByteVec}\n" + FACTORIES + LOANS + """
fn choose(early:Bool)->Sheet = {
  let unused = table(100)
  let t = table(7)
  let mut s = Sheet(move(t),text("page"))
  if early then { return move(s) } else ()
  s.items.ids.push(11)
  move(s)
}
fn run(early:Bool)->Unit = {
  let mut s = choose(early)
  err_line("caller")
  {
    let w = s.items.ids.view()
    vec_push(mut s.data,33)
    print_num(w[w.len-1])
    print_num(size(s.items))
  }
  add(mut s.items,42)
  print_num(s.items.ids[s.items.ids.len-1])
  print_line(vec_bytes(s.data))
}
fn main()->Unit = {
  run(true)
  run(false)
}
""", b"7\n1\n42\npage!\n11\n2\n42\npage!\n",
                   (ALLOC * 3 + FREE + b"caller\n" + FREE * 2) * 2)

    def test_continue_break_and_return_drop_fields_before_scratch_exit(self):
        jump = ENTER + ALLOC * 2 + FREE * 2 + LEAVE
        normal = ENTER + ALLOC * 2 + b"body\n" + FREE * 2 + LEAVE
        self.check(FACTORIES + """
type Local = {ids:Vec[usize],label:ByteVec}
fn run(early:Bool)->usize = {
  let root = table(7)
  for i in 0..4 {
    scratch {
      let t = Local(single(i),text(number_text(i)))
      let w = t.ids.view()
      if i==0 then { continue } else ()
      if early then { return root.ids[0]+w[0] } else ()
      if i==2 then { break } else ()
      print_line(vec_bytes(t.label))
      err_line("body")
    }
  }
  err_line("tail")
  root.ids[0]
}
fn main()->Unit = {
  print_num(run(true))
  err_line("between")
  print_num(run(false))
}
""", b"8\n1\n7\n", ALLOC + jump * 2 + FREE + b"between\n" +
                   ALLOC + jump + normal + jump + b"tail\n" + FREE)

    def test_try_releases_partially_initialized_fields_in_source_order(self):
        # The first ? follows a fresh owner. The second also follows a move.
        first = ALLOC * 2 + b"1\n"
        second = first + ALLOC + b"2\n"
        self.check(FACTORIES + """
type Bundle = {items:Table,data:ByteVec,ids:Vec[usize],name:Bytes}
fn label(step stop:usize)->Result[Bytes,Bytes] = {
  err_line(number_text(step))
  if step==stop then Err("stopped") else Ok("ok")
}
fn make(stop:usize)->Result[Bundle,Bytes] = {
  let ids = single(2)
  Ok(Bundle(Table(single(1),label(1,stop)?),text("ex"),move(ids),label(2,stop)?))
}
fn relay(stop:usize)->Result[Bundle,Bytes] = {
  let b = make(stop)?
  Ok(move(b))
}
fn run(stop:usize)->Unit = {
  match relay(stop) {
    Ok(b) => {
      print_num(b.items.ids[0]+b.ids[0])
      print_line(vec_bytes(b.data))
      print_line(b.name)
      err_line("inside")
    },
    Err(msg) => print_line(msg)
  }
  err_line("done")
}
fn main()->Unit = {
  run(1)
  run(2)
  run(0)
}
""", b"stopped\nstopped\n3\nex\nok\n", first + FREE * 2 + b"done\n" +
                   second + FREE * 3 + b"done\n" + second + b"inside\n" + FREE * 3 + b"done\n")

    def test_field_and_view_access_check_logical_bounds(self):
        exe = self.build(FACTORIES + PAIR + """
fn main(in input:[u8])->Unit = {
  let mut t = Pair(Vec[usize](),single(1),text("a"))
  let end = t.ids.len
  if input.len==0 then print_num(t.ids[end])
  else if input.len==1 then {
    let w = t.ids.view()
    print_num(w[w.len])
  } else if input.len==2 then t.ids.set(end,0)
  else if input.len==3 then {
    t.ids.clear()
    print_num(t.ids.pop())
  } else if input.len==4 then write_byte(t.data[end])
  else if input.len==5 then {
    let w = t.data.view()
    write_byte(w[w.len])
  } else if input.len==6 then t.data.set(end,0)
  else {
    t.data.clear()
    write_byte(t.data.pop())
  }
}
""")
        for i, case in enumerate(("index", "view", "set", "pop") * 2):
            with self.subTest(field="ids" if i < 4 else "data", case=case):
                run = subprocess.run([exe], input=b"x" * i, capture_output=True, timeout=10, check=False)
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertEqual(run.stdout, b"")
                self.assertIn(b"pop from empty vector" if case == "pop" else b"index out of range",
                              run.stderr)

    def test_imported_generic_records_distinguish_nominal_element_types(self):
        (self.work / "rows.slop").write_text("""
pub type Rows[T] = {ids:Vec[T],name:Bytes}
pub fn empty[T](name:Bytes)->Rows[T] = Rows[T](Vec[T](),name)
pub fn put[T](mut t:Rows[T],x:T)->Unit = t.ids.push(x)
pub fn get[T](in t:Rows[T])->T = t.ids[0]
""")
        entry = self.work / "main.slop"
        source = """use rows.{Rows,empty,put,get}
type Id = {raw:usize}
type Offset = {raw:usize}
fn read(in t:Rows[Id])->usize = get(t).raw
fn main()->Unit = {
  let mut a = empty[Id]("ids")
  let mut b = empty[Offset]("offsets")
  put(mut a,Id(10))
  put(mut b,Offset(32))
  let saved = move(a)
  print_line(saved.name)
  print_num(read(saved)+get(b).raw)
}
"""
        entry.write_text(source)
        self.check("", b"ids\n42\n", ALLOC * 2 + FREE * 2, "--file", entry)
        entry.write_text(source.replace("read(saved)", "read(b)"))
        result = self.compile("", "--file", entry)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, b"")
        issue = json.loads(result.stderr)
        self.assertEqual(issue["code"], "argument_type", issue)
        self.assertEqual(Path(issue["file"]), entry)
        self.assertEqual(entry.read_bytes()[issue["start"]:issue["end"]], b"b")
        self.assertIn("Id", issue["expected"])
        self.assertIn("Offset", issue["actual"])

    def test_field_construction_consumes_explicit_moves_once(self):
        prefix = FACTORIES + PAIR + """
fn main()->Unit = {
  let mut ids = single(4)
  let data = byte_vec()
"""
        self.reject_cases(prefix, (
            'let t = Table(ids,"bad")', 'let t = Table(move(data),"bad")',
            'let t = Pair(single(1),single(2),data)',
            'if true then { let t = Table(move(ids),"bad") } else ()',
            'for i in 0..1 { let t = Table(move(ids),"bad") }',
        ))
        self.reject_cases(prefix + 'let t = Table(move(ids),"ok")\n', (
            "print_num(ids.len)", "ids.clear()", "let next = move(ids)",
        ), code="use_after_move")
        self.reject_cases(prefix, (
            "let p = Pair(move(ids),move(ids),move(data))",
            "let t = Table(move(ids),number_text(ids.len))",
        ), code="use_after_move")
        self.reject_before_last_read(prefix + "let w = ids.view()\n", "print_num(w[0])",
                                     ('let t = Table(move(ids),"bad")',))

    def test_mismatched_fields_report_exact_types_and_byte_offsets(self):
        prefix = "// π\r\n" + TABLE + "fn main()->Unit = { let t = Table("
        for expr, actual in (("Vec[u8]()", "Vec[u8]"), ("byte_vec()", "ByteVec")):
            with self.subTest(expr=expr):
                issue = self.reject(prefix, expr, ',"bad") }', code="type_mismatch")
                self.assertEqual((issue["expected"], issue["actual"]), ("Vec[usize]", actual))
                self.assertEqual((issue["start"], issue["end"]),
                                 (len(prefix.encode()), len((prefix + expr).encode())))

    def test_generic_inference_cannot_copy_or_reuse_owned_fields(self):
        prefix = FACTORIES + """
type Rows[T] = {items:Vec[T]}
fn main()->Unit = {
  let t = table(1)
  let xs = single(2)
"""
        for constructor in ("Rows", "Rows[usize]"):
            with self.subTest(constructor=constructor):
                self.reject_cases(prefix, (f"let r = {constructor}(xs)", f"let r = {constructor}(t.ids)"))
                moved = prefix + f"let r = {constructor}(move(xs))\n"
                self.generate(moved + "print_num(r.items[0])\n}")
                self.reject(moved, "print_num(xs.len)", "\n}", code="use_after_move")
                self.reject(moved + "let saved = move(r)\n", "let x = r.items.len", "\n}",
                            code="use_after_move")

    def test_owned_results_require_consumption_and_immutable_match_bindings(self):
        prefix = FACTORIES + LOANS + "fn load()->Result[Table,Bytes] = Ok(table(2))\n"
        self.reject_cases(prefix + "fn main()->Unit = {\n", ("let r = load()", "let mut r = load()"))
        head = prefix + "fn main()->Unit = match load() { Ok(t) => { "
        tail = " }, Err(e) => () }"
        self.generate(head + "print_num(size(t))" + tail)
        for statement in ("let copy = t", "let x = move(t)", "t.ids.clear()", "add(mut t,1)"):
            with self.subTest(statement=statement):
                self.reject(head, statement, tail)

    def test_whole_move_invalidates_every_path_even_in_dead_code(self):
        prefix = FACTORIES + LOANS + """
fn main()->Unit = {
  let mut t = table(7)
  let frozen = move(t)
"""
        self.reject_cases(prefix, (
            "let other = move(t)", "print_line(t.name)", "print_num(t.ids.len)",
            "let x = t.ids[0]", "let w = t.ids.view()", "t.ids.clear()",
            "let x = first(t.ids)", "append(mut t.ids,0)", "print_num(size(t))",
            "add(mut t,2)", "if false then t.ids.push(1) else ()",
        ), code="use_after_move")
        self.reject(FACTORIES + MAIN + "fn bad()->Table = { let t = table(1)\nreturn move(t)\n",
                    "let x = t.ids[0]", "\ntable(0) }", code="use_after_move")

    def test_returned_blocks_and_match_arms_transfer_outer_owners(self):
        head = FACTORIES + MAIN + "fn load()->Result[Table,Bytes] = Ok(table(1))\n"
        prefix = head + "fn bad()->Table = {\nlet t:Table = table(2)\nreturn "
        for expr in (
            "{ move(t) }",
            "match load() { Ok(row) => move(row), Err(e) => move(t) }",
            "match load() { Ok(row) => { return move(t) }, Err(e) => move(t) }",
        ):
            with self.subTest(expr=expr):
                self.reject(prefix + expr + "\n", "print_num(t.ids.len)", "\ntable(0) }",
                            code="use_after_move")
        for expr in (
            "{ let t:Table = table(2)\nmove(t) }",
            "match load() { Ok(t) => move(t), Err(e) => { let t = table(3)\nmove(t) } }",
        ):
            with self.subTest(expr=expr):
                self.generate(head + "fn good()->Table = {\nreturn " + expr +
                              "\nlet t = table(4)\nprint_num(t.ids.len)\nmove(t) }")

    def test_returning_from_one_arm_keeps_the_other_path_live(self):
        self.check(FACTORIES + """
fn load(ok:Bool)->Result[Table,Bytes] = {
  if ok then { return Ok(table(1)) } else ()
  Err("empty")
}
fn choose(ok:Bool)->Table = {
  let t = table(2)
  match load(ok) {
    Ok(row) => { return { move(t) } },
    Err(e) => print_num(t.ids[0])
  }
  move(t)
}
fn main()->Unit = {
  let a = choose(true)
  let b = choose(false)
  print_num(a.ids[0]+b.ids[0])
}
""", b"2\n4\n", ALLOC * 2 + FREE + ALLOC + FREE * 2)

    def test_no_implicit_copy_partial_move_rebind_or_temporary_loan(self):
        prefix = FACTORIES + LOANS + """
type Box[T] = {value:T}
fn identity[T](x:T)->T = x
fn main()->Unit = {
  let mut t = table(3)
"""
        self.reject_cases(prefix, (
            "let copy = t", "let copy = t.ids", "let copy = move(t.ids)",
            "let copy = if true then t else t", "let copy = identity(t)",
            "let copy = identity(move(t))", "let box = Box(t)", "let box = Box(move(t))\nprint_num(t.ids.len)",
            "t = table(0)", "t.ids = Vec[usize]()", "t.ids.set(0,false)",
            "let copy = table(1).ids", "let n = table(1).name", "let n = size(table(1))",
            "let n = size(move(t))", "add(t,0)", "let n = size(mut t)",
            "if true then { let copy = move(t) } else ()",
        ))
        for body in ("t", "return t"):
            with self.subTest(body=body):
                self.reject(FACTORIES + MAIN + "fn bad()->Table = { let t = table(0)\n", body, "\n}")

    def test_immutable_owners_and_both_parameter_modes_protect_storage(self):
        prefix = FACTORIES + LOANS
        writes = ("t.ids.push(1)", "t.ids.clear()", "t.ids.set(0,1)", "let x = t.ids.pop()",
                  "add(mut t,1)", "append(mut t.ids,1)")
        self.reject_cases(prefix + "fn main()->Unit = { let t = table(1)\n", writes)
        for mode in ("in", "mut"):
            header = prefix + MAIN + f"fn bad({mode} t:Table)->Unit = {{\n"
            self.reject_cases(header, ("let x = t", "let x = move(t)", "let x = move(t.ids)",
                                       "t = table(2)"))
            if mode == "in":
                self.reject_cases(header, writes)
        self.reject(prefix + MAIN + "fn bad(in t:Table)->Table = ", "move(t)")

    def test_views_exclude_writes_and_whole_moves_until_their_last_read(self):
        prefix = FACTORIES + LOANS + "fn main()->Unit = { let mut t = table(1)\n"
        self.reject_before_last_read(prefix + "let w = t.ids.view()\nprint_num(w[0])\n", "print_num(w.len)", (
            "t.ids.push(1)", "t.ids.set(0,1)", "let x = t.ids.pop()", "t.ids.clear()",
            "append(mut t.ids,1)", "add(mut t,0)", "let frozen = move(t)",
            "if false then t.ids.clear() else ()", "{ let u = t.ids.view() }\nt.ids.clear()",
        ))
        self.reject_cases(prefix, ("let mut w = t.ids.view()", "let w = t.ids.view()\nlet copy = w"))
        self.reject_before_last_read(FACTORIES + PAIR + """
fn main()->Unit = {
  let mut p = Pair(single(1),single(2),text("a"))
  let w = vec_view(p.data)
  print_view(w)
""", "print_view(w)", ("vec_push(mut p.data,1)", "vec_clear(mut p.data)", "p.data.clear()", "let frozen = move(p)"))

    def test_overlapping_paths_conflict_in_both_orders_and_nested_calls(self):
        prefix = FACTORIES + LOANS + """
fn both(in t:Table,mut ids:Vec[usize])->Unit = ()
fn reverse(mut t:Table,in ids:Vec[usize])->Unit = ()
fn pair(mut a b:Vec[usize])->Unit = ()
fn see(in ids:Vec[usize],done:Result[Unit,Bytes])->Unit = ()
fn main()->Unit = {
  let mut t = table(0)
  let mut other = table(1)
"""
        for call in (
            "both(t,mut t.ids)", "reverse(mut t,t.ids)", "pair(mut t.ids,mut t.ids)",
            "t.ids.push(t.ids.pop())", "t.ids.set(t.ids.len-1,t.ids.pop())", "let x = t.ids[t.ids.pop()]",
            "append(mut t.ids,size(t))", "add(mut t,t.ids[0])", "see(t.ids,Ok(t.ids.clear()))",
        ):
            with self.subTest(call=call):
                # Change just one root to prove both places are valid.
                self.generate(prefix + call.replace("t.", "other.", 1) + "\n}")
                self.reject(prefix, call, "\n}", code="loan_conflict")
        self.generate(FACTORIES + LOANS + MAIN + "fn good(mut self:Table)->Unit = self.ids.push(size())")
        self.generate(prefix + "t.ids.push(t.ids[0])\n t.ids.push(first(t.ids))\n t.ids.set(t.ids.len-1,1)\n}")

    def test_nested_view_protects_the_field_and_its_ancestors(self):
        prefix = FACTORIES + LOANS + """
type Book = {a:Table,b:Table}
fn main()->Unit = {
  let mut n = Book(table(1),table(2))
  let w = n.a.ids.view()
"""
        self.generate(prefix + "add(mut n.b,1)\nn.b.ids.push(w[0])\n}")
        self.reject_before_last_read(prefix, "print_num(w[0])",
                                     ("add(mut n.a,1)", "n.a.ids.push(1)", "let x = move(n)"))

    def test_scratch_cannot_leak_bytes_through_field_loans_or_return(self):
        defs = FACTORIES + LOANS + """
type WordsList = {items:Vec[Bytes]}
fn save(mut w:WordsList)->Unit = w.items.push(number_text(1))
fn set_name(mut name:Bytes)->Unit = { name = number_text(1) }
"""
        for head, statement, tail in (
            ("fn bad(mut w:WordsList)->Unit = {", "w.items.push(number_text(1))", "}"),
            ("fn bad(mut w:WordsList)->Unit = {", "w.items.set(0,number_text(1))", "}"),
            ("fn bad(mut w:WordsList)->Unit = {", "append(mut w.items,number_text(1))", "}"),
            ("fn bad(mut w:WordsList)->Unit = {", "save(mut w)", "}"),
            ("fn bad(mut t:Table)->Unit = {", "set_name(mut t.name)", "}"),
            ("fn bad()->Table = {", "return Table(single(1),number_text(1))", "table(0) }"),
            ("fn bad()->WordsList = {", ("let mut w = WordsList(Vec[Bytes]())\n"
             "save(mut w)\nreturn move(w)"), "WordsList(Vec[Bytes]()) }"),
        ):
            with self.subTest(head=head, statement=statement):
                prefix = defs + MAIN + head + "\n"
                block = "{ " + statement + " }\n"
                self.generate(prefix + block + tail)
                issue = self.reject(prefix, "scratch " + block, tail)
                self.assertIn("scratch", issue["message"])

    def test_shared_handle_survives_move_and_reverse_drop_of_owned_fields(self):
        source = INDEX + """
fn show(in t:Index)->Unit = {
  print_num(t.ids[0])
  print_num(map_get(t.entries,vec_bytes(t.label)))
}
fn main()->Unit = {
  let kept = word_map()
  scratch {
    let mut t = index(word_map())
    t.entries = kept
    add(mut t,number_text(7),42)
    let wrapped = Box(move(t))
    let saved = move(wrapped)
    show(saved.value)
  }
  print_num(map_get(kept,"7"))
}
"""
        self.check(source, b"42\n42\n42\n", ENTER + ALLOC * 2 + FREE * 2 + LEAVE)
        body = self.generate(source).split(b"void drop_Index(", 1)[1].split(b"}", 1)[0]
        self.assertLess(body.index(b"f_label"), body.index(b"f_ids"))
        self.assertNotIn(b"f_entries", body)

    def test_scratch_drops_local_mixed_owner_before_try_and_return(self):
        self.check(INDEX + """
fn step(ok:Bool)->Result[usize,usize] = if ok then Ok(1) else Err(2)
fn run(ok:Bool)->Result[usize,usize] = {
  let mut result = 0
  scratch {
    let mut t = index(word_map())
    add(mut t,"x",3)
    let n = step(ok)?
    result = n+map_get(t.entries,"x")
  }
  Ok(result)
}
fn early()->usize = {
  scratch {
    let mut t = index(word_map())
    add(mut t,"x",7)
    return t.ids[0]
  }
  0
}
fn main()->Unit = {
  match run(true) { Ok(n) => print_num(n), Err(e) => print_num(e) }
  match run(false) { Ok(n) => print_num(n), Err(e) => print_num(e) }
  print_num(early())
}
""", b"4\n2\n7\n", (ENTER + ALLOC * 2 + FREE * 2 + LEAVE) * 3)

    def test_mixed_owner_and_handle_cannot_leave_scratch(self):
        defs = INDEX + MAIN + """
fn replace(mut t:Index)->Unit = { t.entries = word_map() }
fn local()->Result[usize,WordMap] = Err(word_map())
"""
        for head, statement, tail in (
            ("fn f()->Index", "return index(word_map())", "index(word_map())"),
            ("fn f()->Box[Index]", "let t=index(word_map())\nreturn Box(move(t))",
             "Box(index(word_map()))"),
            ("fn f()->WordMap", "let t=index(word_map())\nreturn t.entries", "word_map()"),
            ("fn f()->Result[Index,usize]", "return Ok(index(word_map()))", "Err(0)"),
            ("fn f()->Result[Index,WordMap]", "let n=local()?", "Ok(index(word_map()))"),
            ("fn f(mut b:Box[Index])->Unit", "b.value.entries=word_map()", ""),
            ("fn f(mut b:Box[Index])->Unit", "replace(mut b.value)", ""),
            ("fn f(mut b:Box[Index])->Unit", "let t=index(word_map())\nb.value.entries=t.entries", ""),
        ):
            with self.subTest(statement=statement):
                prefix = defs + head + " = {\n"
                block = "{ " + statement + " }\n"
                self.generate(prefix + block + tail + " }")
                issue = self.reject(prefix, "scratch " + block, tail + " }")
                self.assertIn("scratch", issue["message"])

    def test_mixed_records_keep_owner_and_loan_rules(self):
        defs = INDEX + MAIN
        self.reject_cases(defs + "fn f(in t:Index)->Unit = {\n",
                          ("let copy=t", "let copy=move(t)", "t.entries=word_map()"))
        self.reject(defs + "fn f(mut t:Index)->Unit = {\n", "t.label=byte_vec()", "\n}")
        self.reject(defs + "fn f(mut t:Index)->Unit = {\nlet w=t.ids.view()\n",
                    'add(mut t,"x",1)', "\nprint_num(w.len)\n}", code="live_view")
        self.reject(defs + "fn f()->Unit = {\nlet t=index(word_map())\nlet u=move(t)\n",
                    'print_num(map_get(t.entries,"x"))', "\n}", code="use_after_move")
        self.reject(defs + "type C[T:Copy]={value:T}\nfn f(in x:C[", "Index", "])->Unit=()",
                    code="copy_bound")

    def test_opaque_owner_cannot_hide_temporary_handles(self):
        (self.work / "api.slop").write_text("""
pub type Store[T] = opaque {map:WordMap,items:Vec[T]}
pub fn open()->Store[usize] = Store(word_map(),Vec[usize]())
pub fn reset(mut s:Store[usize])->Unit = { s.map=word_map() }
""")
        entry = self.work / "main.slop"
        for body, message in (("let mut s=open()\nscratch { reset(mut s) }", "scratch"),
                              ("let rows=Vec[Store[usize]]()", "resource handle")):
            with self.subTest(body=body):
                entry.write_text("use api.{Store,open,reset}\nfn main()->Unit = {\n" + body + "\n}")
                result = self.compile("", "--file", entry)
                self.assertEqual((result.returncode, result.stdout), (1, b""))
                issue = json.loads(result.stderr)
                self.assertEqual(Path(issue["file"]), entry)
                self.assertIn(message, issue["message"])

    def test_vector_and_slice_elements_cannot_hide_handles_in_owners(self):
        defs = INDEX + """
type Nested = {box:Box[Index]}
type Held[T] = {items:Vec[usize],extra:T}
type Choice = Here(WordMap) | Away
type Wrapped = {h:Buffer}
"""
        self.generate(defs + MAIN + """
type Good = {xs:Vec[Box[Held[usize]]]}
type WithMap = {item:Held[WordMap]}
type WithBuffer = {v:Vec[Table],h:Buffer}
type WithBox = {v:Box[Table],h:Buffer}
""" + TABLE)
        for item in ("Index", "Nested", "Box[Index]", "Held[Buffer]", "Held[Pattern]",
                     "Held[Wrapped]", "Held[Choice]", "Held[Result[WordMap,usize]]"):
            for before, after in (("in xs:Vec[", "]"), ("in xs:Vec[Vec[", "]]")):
                with self.subTest(item=item, mode=before):
                    issue = self.reject("fn f(" + before, item, after + ")->Unit = ()\n" + defs + MAIN)
                    self.assertIn("resource handle", issue["message"])
            for mode in ("in", "mut"):
                with self.subTest(item=item, mode=mode):
                    issue = self.reject("fn f(", f"{mode} xs:[{item}]", ")->Unit = ()\n" + defs + MAIN)
                    self.assertIn("a slice cannot hold owners", issue["message"])

    def test_unavailable_value_storage_and_parameter_modes(self):
        for declaration in (
            "fn bad(t:Table)->Unit = ()", "fn bad(mut t:Table)->Table = move(t)",
            "fn bad(in ts:Vec[Table])->Unit = ts[0].ids.clear()", "fn bad()->Result[usize,Table] = Ok(1)",
            "fn bad(x:Result[Table,Bytes])->Unit = ()", "type Action = fn(Table)->Unit !{}",
            "type Held = Hold(Table)\nfn bad(x:Held)->Unit = ()", "type Held = {v:ByteView}",
            "type Held = {v:Result[Table,Bytes]}", "type Outer = {t:Table}\ntype Held = Hold(Outer)\nfn bad(x:Held)->Unit = ()",
        ):
            with self.subTest(declaration=declaration):
                self.reject(MAIN + TABLE + "type Box[T] = {value:T}\n", declaration)

    def test_constructor_and_field_effects(self):
        for row, statement, missing in (
            ("", 'let t = Table(Vec[usize](),"x")', "alloc"),
            ("alloc", 'let mut t = Table(Vec[usize](),"x")\nt.ids.push(1)', "state"),
        ):
            with self.subTest(missing=missing):
                issue = self.reject(TABLE + f"fn main()->Unit !{{{row}}} = {{\n",
                                    statement, "\n}", code="missing_effect")
                self.assertEqual(issue["expected"], missing)
        issue = self.reject(TABLE + MAIN + "fn bad(mut t:Table)->Unit !{state} = ",
                            "t.ids.push(1)", code="missing_effect")
        self.assertEqual(issue["expected"], "alloc")


if __name__ == "__main__":
    unittest.main()
