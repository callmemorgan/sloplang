"""Exercise affine vectors, views and scope exits in both compilers.

The frozen Python compiler still protects the owner of a view until its block ends.
"""

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest

from bootstrap.test_compiler import ROOT, SCANNER


ALLOC = b"vec alloc\n"
FREE = b"vec free\n"
OWNER = "let mut v = byte_vec()\n"
VIEW = OWNER + "let w = vec_view(v)\n"
WRITES = [
    "vec_clear(mut v)",
    "vec_push(mut v,1)",
    'vec_extend(mut v,"")',
    "let x = move(v)",
    "{ let other = vec_view(v) }\nvec_clear(mut v)",
    "if false then vec_push(mut v,1) else ()",
    "for i in 0..1 { vec_clear(mut v) }",
]
# How a function can return an owner that was viewed before
RETURNS = [("ByteVec", "move(v)", "fresh()"), ("Result[ByteVec,Bytes]", "Ok(move(v))", "produce(true)")]
VIEWED_RETURNS = [f"fn f()->{result} = {{ let v = fresh()\nlet w = vec_view(v)\nprint_view(w)\n{body} }}"
                  for result, tail, fallback in RETURNS
                  for body in (tail, f"return {tail}", f"if true then {{ return {tail} }} else ()\n{fallback}")]

FACTORIES = """
fn fresh()->ByteVec !{alloc} = byte_vec()
fn make(s:Bytes)->ByteVec !{alloc,state} = {
  let mut v = fresh()
  vec_extend(mut v,s)
  move(v)
}
fn produce(ok:Bool)->Result[ByteVec,Bytes] = {
  if !ok then { return Err("empty") } else ()
  Ok(make("x"))
}
"""

READS = """
fn main()->Unit !{alloc,state,io} = {
  let empty = byte_vec()
  let mut v = move(empty)
  vec_push(mut v,65)
  vec_extend(mut v,"bc")
  vec_push(mut v,0)
  vec_push(mut v,255)
  print_view(vec_view(v))
  print_bytes(view_bytes(vec_view(v)))
  {
    let w = vec_view(v)
    let other = vec_view(v)
    for i in 0..w.len { write_byte(w[i]) }
    print_view(other)
    print_num(vec_len(v))
  }
  let frozen = move(v)
  let mut grown = move(frozen)
  vec_clear(mut grown)
  for i in 0..4097 { vec_push(mut grown,narrow(i%256)) }
  print_num(vec_len(grown))
}
"""


class OwnershipChecks:
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.exe = self.work / "program"

    def compile(self, source, *flags):
        return subprocess.run([*self.compiler, *flags], cwd=self.work, input=source.encode(),
                              capture_output=True, timeout=10)

    def check(self, source, output, trace=None, *flags, data=b"", status=0, error=b""):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        cc = shlex.split(os.environ.get("CC", "cc"))
        defines = [] if trace is None else ["-DSLOP_VEC_TRACE"]
        subprocess.run([*cc, "-std=c11", "-O2", "-pthread", "-I", ROOT / "bootstrap", *defines,
                        "-x", "c", "-", "-o", self.exe], cwd=self.work,
                       input=result.stdout, check=True, timeout=60)
        run = subprocess.run([self.exe], cwd=self.work, input=data, capture_output=True, timeout=10)
        self.assertEqual(run.returncode, status, run.stderr)
        self.assertEqual(run.stdout, output)
        if error:
            self.assertIn(error, run.stderr)
        else:
            self.assertEqual(run.stderr, trace or b"")

    def reject(self, source, *flags, reason=None):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertRegex(result.stderr, rb"(syntax|compile) \d+ \d+ .+")
        self.assertNotIn(b"Traceback", result.stderr)
        if reason:
            self.assertIn(reason, result.stderr)

    def reject_statements(self, prefix, cases):
        for case in cases:
            with self.subTest(case=case):
                self.reject("fn main()->Unit = {\n" + prefix + case + "\n}")

    def test_growth_clear_move_chain_and_views(self):
        expected = b"Abc\x00\xff" * 4 + b"5\n4097\n"
        self.check(READS, expected, ALLOC + FREE)
        self.check(READS, expected)

    def test_unallocated_vectors_are_silent(self):
        self.check("""
fn main()->Unit = {
  let mut v = byte_vec()
  vec_extend(mut v,"")
  vec_clear(mut v)
  let x = move((v))
  let w = vec_view(x)
  print_num((w).len)
  print_bytes(view_bytes(w))
  print_view(w)
  print_bytes(vec_bytes(x))
}
""", b"0\n", b"")

    def test_snapshots_survive_mutation_and_owner_drop(self):
        data = bytes(range(256)) * 9
        self.check("""
fn main(in data:[u8])->Unit = {
  let mut saved = ""
  let mut copy = ""
  {
    let mut v = byte_vec()
    vec_extend(mut v,data)
    saved = vec_bytes(v)
    {
      let w = vec_view(v)
      copy = view_bytes(w)
    }
    vec_extend(mut v,saved)
    print_num(vec_len(v))
    vec_clear(mut v)
    vec_extend(mut v,"overwritten")
  }
  err_line("outside")
  print_bytes(saved)
  print_bytes(copy)
}
""", f"{2*len(data)}\n".encode() + data * 2, ALLOC + FREE + b"outside\n", data=data)

    def test_return_and_tail_evaluate_before_dropping_owners(self):
        self.check("""
type Path = Early | Tail
fn choose(path:Path)->Bytes = {
  let mut outer = byte_vec()
  vec_extend(mut outer,"outer")
  match path {
    Early => {
      let mut inner = byte_vec()
      vec_extend(mut inner,vec_bytes(outer))
      vec_push(mut inner,33)
      let w = vec_view(inner)
      return view_bytes(w)
    },
    Tail => vec_bytes(outer)
  }
}
fn main()->usize = {
  let first = choose(Early)
  err_line("between")
  print_line(choose(Tail))
  print_line(first)
  let mut v = byte_vec()
  vec_extend(mut v,"end")
  vec_len(v)
}
""", b"outer\nouter!\n", ALLOC * 2 + FREE * 2 + b"between\n" + (ALLOC + FREE) * 2,
                   status=3)

    def test_cleanup_on_unit_return_and_fallthrough(self):
        self.check("""
fn emit(early:Bool)->Unit = {
  let mut v = byte_vec()
  vec_extend(mut v,"ok")
  if early then { return print_view(vec_view(v)) } else ()
  print_num(vec_len(v))
}
fn main()->Unit = {
  emit(true)
  err_line("returned")
  emit(false)
  err_line("finished")
}
""", b"ok2\n", ALLOC + FREE + b"returned\n" + ALLOC + FREE + b"finished\n")

    def test_return_operand_block_can_create_and_move_its_own_vector(self):
        self.check("""
fn copied()->Bytes = {
  let mut v = byte_vec()
  vec_extend(mut v,"data")
  return {
    let mut dst = byte_vec()
    vec_extend(mut dst,vec_bytes(v))
    let x = move(dst)
    let w = vec_view(x)
    view_bytes(w)
  }
}
fn main()->Unit = {
  let saved = copied()
  err_line("returned")
  print_line(saved)
}
""", b"data\n", ALLOC * 2 + FREE * 2 + b"returned\n")

    def test_nested_loop_jumps_drop_only_exited_scopes(self):
        # The markers distinguish per-iteration drops from deferred cleanup.
        self.check("""
type Jump = Next | Stop
fn main()->Unit = {
  let mut root = byte_vec()
  vec_push(mut root,88)
  for row in 0..3 {
    let mut letter = byte_vec()
    vec_push(mut letter,narrow(65+row))
    let mut i = 0
    while i<3 decreases 3-i {
      let mut digit = byte_vec()
      vec_push(mut digit,narrow(48+i))
      let owner = move(digit)
      print_view(vec_view(owner))
      i = i+1
      match if i==1 then Next else Stop {
        Next => { continue },
        Stop => { break }
      }
    }
    print_view(vec_view(letter))
    err_line("row")
    if row==0 then { continue } else { break }
  }
  print_view(vec_view(root))
  err_line("end")
}
""", b"01A01BX", ALLOC + (ALLOC + (ALLOC + FREE) * 2 + b"row\n" + FREE) * 2 + b"end\n" + FREE)

    def test_result_paths_inside_loop_and_match(self):
        complete = ALLOC * 2 + b"body\n" + FREE + b"tail\n" + FREE
        early = ALLOC * 2 + FREE * 2
        self.check("""
type Action = Complete | Leave | Fail | Propagate
fn gate(fail:Bool)->Result[Unit,Bytes] = if fail then Err("gate") else Ok()
fn run(action:Action)->Result[Bytes,Bytes] = {
  let mut outer = byte_vec()
  vec_extend(mut outer,"outer")
  for i in 0..1 {
    let mut tmp = byte_vec()
    vec_extend(mut tmp,"inner")
    let owner = move(tmp)
    let w = vec_view(owner)
    match action {
      Complete => gate(false)?,
      Leave => { return Ok(view_bytes(w)) },
      Fail => { return Err(view_bytes(w)) },
      Propagate => gate(true)?
    }
    err_line("body")
  }
  err_line("tail")
  Ok(vec_bytes(outer))
}
fn show(action:Action)->Unit = {
  match run(action) {
    Ok(s) => print_line(s),
    Err(e) => { print_bytes("!")
                print_line(e) }
  }
  err_line("caller")
}
fn main()->Unit = {
  show(Complete)
  show(Leave)
  show(Fail)
  show(Propagate)
}
""", b"outer\ninner\n!inner\n!gate\n", complete + b"caller\n" + (early + b"caller\n") * 3)

    def test_fallible_measure_after_continue(self):
        self.check("""
fn measure(i:usize)->Result[usize,Bytes] = {
  err_line("measure")
  if i==0 then Ok(1) else Err("after")
}
fn run()->Result[Unit,Bytes] = {
  let mut outer = byte_vec()
  vec_push(mut outer,1)
  let mut i = 0
  while i==0 decreases measure(i)? {
    let mut inner = byte_vec()
    vec_push(mut inner,2)
    i = i+1
    continue
  }
  Ok()
}
fn main()->Unit = match run() { Ok => (), Err(e) => print_line(e) }
""", b"after\n", ALLOC + b"measure\n" + ALLOC + FREE + b"measure\n" + FREE)

    def test_fallible_argument_and_mutation_of_an_unrelated_owner(self):
        self.check("""
fn suffix(ok:Bool)->Result[Bytes,Bytes] = if ok then Ok("!") else Err("failed")
fn run(ok:Bool)->Result[Bytes,Bytes] = {
  let mut src = byte_vec()
  vec_push(mut src,65)
  let w = vec_view(src)
  let mut dst = byte_vec()
  vec_push(mut dst,w[0])
  vec_extend(mut dst,view_bytes(w))
  vec_extend(mut dst,suffix(ok)?)
  Ok(vec_bytes(dst))
}
fn main()->Unit = {
  match run(true) { Ok(s) => print_line(s), Err(e) => () }
  match run(false) { Ok(s) => (), Err(e) => print_line(e) }
}
""", b"AA!\nfailed\n", (ALLOC * 2 + FREE * 2) * 2)

    def test_view_bounds_are_checked(self):
        self.check("""
fn main()->Unit = {
  let mut v = byte_vec()
  vec_push(mut v,1)
  let w = vec_view(v)
  write_byte(w[w.len])
}
""", b"", status=2, error=b"index out of range")

    def test_private_owner_in_imported_function(self):
        (self.work / "lib.slop").write_text("""
pub fn copied(s:Bytes)->Bytes = {
  let mut v = byte_vec()
  vec_extend(mut v,s)
  let x = move(v)
  let w = vec_view(x)
  view_bytes(w)
}
""")
        (self.work / "main.slop").write_text("""
use lib.{copied}
fn main()->Unit = print_line(copied("shared"))
""")
        self.check("", b"shared\n", ALLOC + FREE, "--file", "main.slop")

    def test_effects_and_parallel_workers(self):
        self.check("""
fn main()->Unit !{alloc} = {
  let original = byte_vec()
  let v = move(original)
  let w = vec_view(v)
  let size = vec_len(v)
  let a = vec_bytes(v)
  let b = view_bytes(w)
}
""", b"", b"")
        for effects, body in [
            ("", ""),
            ("alloc", "vec_push(mut v,65)"),
            ("alloc", 'vec_extend(mut v,"x")'),
            ("alloc", "vec_clear(mut v)"),
            ("alloc", "print_view(vec_view(v))"),
        ]:
            with self.subTest(effects=effects, body=body):
                self.reject(f"fn main()->Unit !{{{effects}}} = {{\n{OWNER}{body}\n}}",
                            reason=b"missing effect")
        (self.work / "files").mkdir()
        (self.work / "files" / "item").write_bytes(b"abc")
        visitor = """
fn visit(c:usize,p data:Bytes)->usize = {
  let v = byte_vec()
  vec_len(v)+data.len
}
fn main()->Unit = print_num(sum_files("files",0,1,0,visit))
"""
        self.check(visitor, b"3\n", b"")
        self.reject(visitor.replace("byte_vec()", "buffer()").replace("vec_len", "buf_size"),
                    reason=b"visitor")

    def test_returned_owner_is_released_only_by_its_caller(self):
        self.check(FACTORIES + """
fn forward()->ByteVec = make("a")
fn choose(early:Bool)->ByteVec = {
  let v = forward()
  if early then { return move(v) } else ()
  {
    let w = vec_view(v)
    print_num(w.len)
  }
  move(v)
}
fn main()->Unit = {
  {
    let mut x = choose(true)
    err_line("first")
    vec_push(mut x,33)
    print_view(vec_view(x))
  }
  let y = choose(false)
  print_view(vec_view(y))
  err_line("second")
}
""", b"a!1\na", ALLOC + b"first\n" + FREE + ALLOC + b"second\n" + FREE)

    def test_owned_results_transfer_through_nested_returns_and_try(self):
        # Only the selected vector reaches the caller. A failed ? also
        # releases the caller's scratch vector before the outer match.
        success = ALLOC * 4 + FREE * 2 + b"bound\n" + FREE * 2 + b"caller\n"
        failure = ALLOC * 4 + FREE * 4 + b"caller\n"
        self.check(FACTORIES + """
type Path = Send | Fail | Finish
type Problem = {code:usize}
fn choose(path:Path)->Result[ByteVec,Problem] = {
  let mut v = make("a")
  for i in 0..1 {
    let middle = make("middle")
    while true decreases 1 {
      let inner = make("inner")
      match path {
        Send => { return Ok(move(v)) },
        Fail => { return Err(Problem(7)) },
        Finish => { break }
      }
    }
  }
  vec_push(mut v,43)
  Ok(move(v))
}
fn forward(path:Path)->Result[ByteVec,Problem] = choose(path)
fn wrap(path:Path)->Result[ByteVec,Problem] = Ok(forward(path)?)
fn read(path:Path)->Result[Bytes,Problem] = {
  let scratch = make("scratch")
  let mut data = wrap(path)?
  err_line("bound")
  vec_push(mut data,33)
  Ok(vec_bytes(data))
}
fn show(path:Path)->Unit = {
  match read(path) { Ok(s) => print_line(s), Err(e) => print_num(e.code) }
  err_line("caller")
}
fn main()->Unit = {
  show(Send)
  show(Fail)
  show(Finish)
}
""", b"a!\n7\na+!\n", success + failure + success)

    def test_ok_binding_can_move_at_a_return_boundary(self):
        self.check(FACTORIES + """
fn unwrap_owner(ok:Bool)->ByteVec = match produce(ok) { Ok(v) => move(v), Err(e) => make(e) }
fn relay(ok:Bool)->Result[ByteVec,Bytes] = match produce(ok) {
  Ok(v) => Ok(move(v)),
  Err(e) => Err(e)
}
fn main()->Unit = {
  { let v = unwrap_owner(true)
    print_line(vec_bytes(v)) }
  { let v = unwrap_owner(false)
    print_line(vec_bytes(v)) }
  match relay(true) {
    Ok(v) => { print_view(vec_view(v))
               err_line("inside") },
    Err(e) => ()
  }
  err_line("outside")
  match relay(false) { Ok(v) => (), Err(e) => print_line(e) }
}
""", b"x\nempty\nxempty\n", (ALLOC + FREE) * 2 + ALLOC + b"inside\n" + FREE + b"outside\n")

    def test_ok_binding_drops_on_loop_jumps_return_and_error(self):
        iteration = ALLOC * 2 + FREE * 2
        self.check(FACTORIES + """
fn fail()->Result[Unit,Bytes] = Err("stop")
fn read(stop:Bool)->Result[Bytes,Bytes] = {
  match produce(true) {
    Ok(v) => {
      let w = vec_view(v)
      if stop then fail()? else ()
      return Ok(view_bytes(w))
    },
    Err(e) => { return Err(e) }
  }
  Err("unreachable")
}
fn main()->Unit = {
  let root = make("root")
  for i in 0..4 {
    match produce(true) {
      Ok(v) => {
        let scratch = make("scratch")
        print_view(vec_view(v))
        if i==0 then { continue } else ()
        if i==2 then { break } else ()
      },
      Err(e) => ()
    }
    err_line("iteration")
  }
  err_line("after")
  match read(true) { Ok(s) => (), Err(e) => print_line(e) }
  match read(false) { Ok(s) => print_line(s), Err(e) => () }
  print_view(vec_view(root))
}
""", b"xxxstop\nx\nroot", ALLOC + iteration * 2 + b"iteration\n" + iteration +
                   b"after\n" + (ALLOC + FREE) * 2 + FREE)

    def test_owned_and_ordinary_result_constructors_coexist(self):
        self.check("""
type Result = Ok(Bytes) | Err(usize)
fn empty()->Result[ByteVec,Bytes] = Ok(byte_vec())
fn fault()->Result[ByteVec,Bytes] = Err("fault")
fn size()->Result[usize,Bytes] = {
  let data = empty()?
  Ok(vec_len(data))
}
fn main()->Unit = {
  let plain = Ok("plain")
  match plain { Ok(s) => print_line(s), Err(n) => () }
  match size() { Ok(n) => print_num(n), Err(e) => () }
  match fault() { Ok(v) => (), Err(e) => print_line(e) }
}
""", b"plain\n0\nfault\n", b"")

    def test_imported_factory_transfers_an_owner_with_a_nominal_error(self):
        (self.work / "lib.slop").write_text("""
pub type Problem = {code:usize}
pub fn create()->ByteVec = {
  let mut v = byte_vec()
  vec_extend(mut v,"module")
  move(v)
}
pub fn load()->Result[ByteVec,Problem] = Ok(create())
""")
        (self.work / "main.slop").write_text("""
use lib.{load,Problem}
fn forward()->Result[ByteVec,Problem] = load()
fn main()->Unit = {
  match forward() { Ok(v) => print_view(vec_view(v)), Err(e) => print_num(e.code) }
  err_line("released")
}
""")
        self.check("", b"module", ALLOC + FREE + b"released\n", "--file", "main.slop")

    def test_owner_returns_require_a_factory_or_explicit_transfer(self):
        for decl in (
            "fn f()->ByteVec = { let v = fresh()\nv }",
            "fn f()->ByteVec = { let v = fresh()\nreturn v }",
            "fn f()->ByteVec = if true then fresh() else fresh()",
            "fn f()->ByteVec = move(fresh())",
            "fn f()->ByteVec = produce(true)?",
            "fn f()->Result[ByteVec,Bytes] = { let v = fresh()\nOk(v) }",
            "fn f()->Result[ByteVec,Bytes] = Ok()",
            "fn f()->Result[ByteVec,Bytes] = Ok(fresh(),fresh())",
            "fn f()->Result[ByteVec,Bytes] = Ok(move(fresh()))",
            "fn f()->Result[ByteVec,Bytes] = Ok(if true then fresh() else fresh())",
            "fn f()->Result[ByteVec,Bytes] = if true then Ok(fresh()) else produce(true)",
            "fn f()->Result[ByteVec,Bytes] = if true then produce(true) else produce(false)",
            "fn f()->Result[ByteVec,usize] = Ok(produce(true)?)",
            "fn f()->Result[ByteVec,usize] = produce(true)",
        ):
            with self.subTest(decl=decl):
                self.reject(FACTORIES + "fn main()->Unit = ()\n" + decl)
        self.reject(SCANNER + "fn compile(mut self:Compiler)->Unit = ()\n"
                    "fn f()->ByteVec = byte_vec()", "--compiler")

    def test_cannot_transfer_a_viewed_or_already_moved_owner(self):
        for result, tail, fallback in RETURNS:
            early = "if true then { return " + tail + " } else ()\n"
            for previous, bodies in (
                ("let w = vec_view(v)", ("let x = move(v)\nprint_view(w)\n" + tail.replace("(v)", "(x)"),
                                         early + "print_view(w)\n" + fallback)),
                ("let x = move(v)", (tail, "return " + tail, early + fallback)),
            ):
                for body in bodies:
                    with self.subTest(result=result, previous=previous, body=body):
                        self.reject(FACTORIES + "fn main()->Unit = ()\n"
                                    f"fn f()->{result} = {{ let v = fresh()\n{previous}\n{body} }}",
                                    reason=b"live" if "view" in previous else b"move")
        self.reject(FACTORIES + """
fn f()->Result[ByteVec,Bytes] = {
  let v = fresh()
  if true then Ok(move(v)) else Err("no")
}
fn main()->Unit = ()
""")

    def test_owned_results_require_direct_consumption(self):
        for stmt in (
            "let whole = produce(true)",
            "let mut whole = produce(true)",
            "let n = vec_len(fresh())",
            "let w = vec_view(fresh())",
            "let s = vec_bytes(produce(true)?)",
            "let n = vec_len(produce(true)?)",
            "let w = vec_view(produce(true)?)",
            "let v = (if true then produce(true) else produce(false))?",
            "match (if true then produce(true) else produce(false)) { Ok(v) => (), Err(e) => () }",
            "let v = produce(true)?\nlet x = move(v)\nprint_num(vec_len(v))",
        ):
            with self.subTest(stmt=stmt):
                self.reject(FACTORIES + "fn main()->Unit = ()\n"
                            "fn f()->Result[Unit,Bytes] = {\n" + stmt + "\nOk()\n}")

    def test_ok_pattern_is_immutable_and_cannot_lend_a_move_to_a_local(self):
        for stmt in ("let x = v", "let x = move(v)", "vec_push(mut v,1)", "v = fresh()"):
            with self.subTest(stmt=stmt):
                self.reject(FACTORIES + "fn main()->Unit = match produce(true) {\n"
                            "  Ok(v) => { " + stmt + " }, Err(e) => ()\n}")
        self.reject(FACTORIES + """
fn bad()->Result[ByteVec,Bytes] = match produce(true) {
  Ok(v) => { let w = vec_view(v)
             if true then { return Ok(move(v)) } else ()
             print_view(w)
             Err("no") },
  Err(e) => Err(e)
}
fn main()->Unit = ()
""", reason=b"live")

    def test_storage_and_by_value_formals_cannot_contain_owners_or_views(self):
        for typ in ("ByteVec", "ByteView"):
            for decl in (
                f"type {typ} = Empty",
                f"type {typ} = {{n:usize}}",
                f"type Item = Wrap({typ})",
                f"type Item = Wrap(Result[usize,{typ}])",
                f"fn f(x:{typ})->Unit = ()",
            ):
                with self.subTest(decl=decl):
                    self.reject("fn main()->Unit = ()\n" + decl)
        for decl in (
            "type Holder = {data:ByteView}",
            "fn f(mut x:ByteView)->Unit = ()",
            "fn f(in x:ByteView)->Unit = ()",
            "fn f()->Result[ByteView,Bytes] = Err(\"x\")",
            "fn f()->Result[usize,ByteVec] = Ok(1)",
            "fn f()->Result[ByteVec,ByteVec] = Ok(byte_vec())",
            "fn f()->Result[ByteVec,ByteView] = Ok(byte_vec())",
            "fn f()->Result[Result[ByteVec,Bytes],usize] = Err(1)",
            "fn f()->Result[usize,Result[ByteVec,Bytes]] = Ok(1)",
            "type Box = {data:Result[ByteVec,Bytes]}",
            "type Item = Wrap(Result[ByteVec,Bytes])",
            "fn f(x:Result[ByteVec,Bytes])->Unit = ()",
            "fn f(mut x:Result[ByteVec,Bytes])->Unit = ()",
            "fn f(in x:Result[ByteVec,Bytes])->Unit = ()",
            "fn f()->ByteView = { let v = byte_vec()\nvec_view(v) }",
            "fn f()->Bytes = { let v = byte_vec()\nlet w = vec_view(v)\nw }",
            "fn byte_vec()->usize = 1",
            "type Alias = vec_view(usize)",
        ):
            with self.subTest(decl=decl):
                self.reject("fn main()->Unit = ()\n" + decl)
        self.reject(SCANNER + "fn compile(mut self:Compiler)->Unit = { let v = byte_vec() }",
                    "--compiler")

    def test_owner_requires_an_explicit_binding_and_move(self):
        self.reject_statements(OWNER, [
            "let x = v",
            "let mut x = v",
            "let x = if true then v else v",
            "let x = if true then byte_vec() else byte_vec()",
            "v = byte_vec()",
            "let x = byte_vec()\nv = x",
            "let x = byte_vec()\nv = move(x)",
            "let x = move(byte_vec())",
            "let x = move(mut v)",
            "let x = move(1)",
            "let x = move(v,v)",
            "let x = move()",
            "let x = byte_vec(1)",
            "let x = vec_view()",
            "let x = vec_view(v,v)",
            "let n = 0\nlet x = move(n)",
            "let x = vec_len(byte_vec())",
            "let x = vec_len(move(v))",
            "let x = vec_len(if true then v else v)",
            "let x = vec_view(byte_vec())",
            "let x = vec_view(move(v))",
            "let x = vec_view(if true then v else v)",
            "let x = v.len",
            "let x = v[0]",
            "let same = v==v",
            "print_bytes(v)",
            "print_view(v)",
            "let x = vec_len(buffer())",
        ])

    def test_mutation_requires_a_writable_exclusive_argument(self):
        self.reject_statements(OWNER, [
            "vec_clear(v)",
            "vec_clear(mut v,1)",
            "vec_push(mut v)",
            "vec_push(v,65)",
            'vec_extend(v,"x")',
            "let x = vec_len(mut v)",
            "let x = vec_view(mut v)",
            "vec_push(mut v,256)",
            "vec_push(mut v,true)",
            "vec_extend(mut v,v)",
            "vec_extend(mut v,vec_bytes(v))",
            "vec_extend(mut v,view_bytes(vec_view(v)))",
            "vec_push(mut v,narrow(vec_len(v)))",
            "vec_push(mut v,if false then narrow(vec_len(v)) else 0)",
            'let b = buffer()\nvec_extend(mut b,"x")',
        ])
        self.reject_statements("let v = byte_vec()\n", [
            "vec_push(mut v,65)", 'vec_extend(mut v,"x")', "vec_clear(mut v)",
        ])

    def test_moved_bindings_stay_unavailable_even_in_dead_code(self):
        self.reject_statements(OWNER + "let x = move(v)\n", [
            "let y = move(v)",
            "let n = vec_len(v)",
            "vec_clear(mut v)",
            "vec_push(mut v,1)",
            "let w = vec_view(v)",
            "print_bytes(vec_bytes(v))",
            "if false then print_num(vec_len(v)) else ()",
            "for i in 0..0 { vec_clear(mut v) }",
            "return ()\nprint_num(vec_len(v))",
        ])

    def test_outer_binding_cannot_move_inside_a_branch_or_loop(self):
        self.reject_statements(OWNER, [
            "{ let x = move(v) }",
            "return { let x = move(v)\nprint_num(vec_len(x)) }",
            "if true then { let x = move(v) } else ()",
            "for i in 0..1 { let x = move(v) }",
            "while false decreases 0 { let x = move(v) }",
        ])
        self.reject("type Choice = Take | Skip\nfn main()->Unit = {\n" + OWNER +
                    "match Take { Take => { let x = move(v) }, Skip => () }\n}")

    def test_views_are_not_aliased_or_implicitly_copied(self):
        self.reject_statements(OWNER, [
            "let mut w = vec_view(v)",
            "let w = if true then vec_view(v) else vec_view(v)",
            "let n = vec_view(v).len",
            "let b = vec_view(v)[0]",
            "let mut s = \"\"\ns = vec_view(v)",
            "print_bytes(vec_view(v))",
            "print_view(if true then vec_view(v) else vec_view(v))",
            "{ let w = vec_view(v) }\nprint_view(w)",
        ])
        self.reject_statements(VIEW, [
            "let copy = w",
            "let copy = move(w)",
            "w = vec_view(v)",
            "let bytes = w[0..1]",
            "let n = vec_len(w)",
            "let n = w.missing",
            "let b = w[false]",
            "w[0] = 1",
            "print_bytes(w)",
            "print_view(if false then w else w)",
            "print_view(view_bytes(w))",
            "let mut dst = byte_vec()\nvec_extend(mut dst,w)",
        ])

    def test_no_write_before_the_last_read_of_a_view(self):
        self.reject_statements(VIEW + "print_view(w)\n", [write + "\nprint_view(w)" for write in WRITES])


class NativeOwnershipTests(OwnershipChecks, unittest.TestCase):
    compiler = [ROOT / "build/slopc"]

    def test_the_borrow_ends_at_the_last_read(self):
        for source in (*("fn main()->Unit = {\n" + VIEW + "print_view(w)\n" + write + "\n}" for write in WRITES),
                       *(FACTORIES + "fn main()->Unit = ()\n" + function for function in VIEWED_RETURNS)):
            with self.subTest(source=source):
                result = self.compile(source)
                self.assertEqual((result.returncode, result.stderr), (0, b""))

    def test_ownership_diagnostics_point_to_the_conflicting_access(self):
        for statement, code, span in [
            ("let x = move(v)\nprint_num(vec_len(v))", "use_after_move", b"v"),
            ("let w = vec_view(v)\nvec_clear(mut v)\nprint_view(w)", "live_view", b"mut v"),
            ("let w = vec_view(v)\nlet x = move(v)\nprint_view(w)", "live_view", b"move(v)"),
            ("vec_extend(mut v,vec_bytes(v))", "loan_conflict", b"v"),
        ]:
            with self.subTest(statement=statement):
                source = "// 🐉\r\nfn main()->Unit = {\n" + OWNER + statement + "\n}"
                result = self.compile(source, "--json")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout, b"")
                issue = json.loads(result.stderr)
                self.assertEqual((issue["code"], issue["actual"]), (code, "v"))
                start = source.encode().rindex(span)
                self.assertEqual((issue["start"], issue["end"]), (start, start + len(span)))

    def test_wasi_accepts_vectors_and_views(self):
        result = self.compile(FACTORIES + READS, "--target", "wasm32-wasi")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"SLOP_WASM_TARGET", result.stdout)


class PythonOwnershipTests(OwnershipChecks, unittest.TestCase):
    compiler = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]

    def test_the_borrow_ends_with_its_block(self):
        self.reject_statements(VIEW + "print_view(w)\n", WRITES)
        for function in VIEWED_RETURNS:
            with self.subTest(function=function):
                self.reject(FACTORIES + "fn main()->Unit = ()\n" + function, reason=b"live")

    def test_frozen_compiler_rejects_owner_fields(self):
        self.reject("fn main()->Unit = ()\ntype Holder = {data:ByteVec}")


if __name__ == "__main__":
    unittest.main()
