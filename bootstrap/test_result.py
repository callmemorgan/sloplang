"""Check Result construction, matching and early error returns in both compilers."""

import errno
import subprocess
import sys
import unittest

from bootstrap.program_test import PYTHON_COMPILER, Programs, ROOT, build_c
from bootstrap.test_compiler import SCANNER


MAIN = "fn main()->Unit = ()\n"
FILE = ("--file", "main.slop")
PROJECT_OVERLAY = ("--root", ROOT, "--file", ROOT / "examples/read_sizes.slop", "--overlay-stdin")
SPAN_CHAIN = """
use compiler.positions.{ByteOffset,FileId,Span}
use std.io.{FileError,read}

fn valid_length(file:FileId,data:Bytes)->Result[usize,Span] = {
  let start = utf8_error(data)
  if start<data.len then Err(Span(file,ByteOffset(start),ByteOffset(start+1)))
  else Ok(data.len)
}
fn nonempty(file:FileId,data:Bytes)->Result[Bool,Span] = {
  let n = valid_length(file,data)?
  Ok(n>0)
}
fn label(file:FileId,data:Bytes)->Result[Bytes,Span] = {
  let present = nonempty(file,data)?
  Ok(if present then data else "empty")
}
fn emit(file:FileId,data:Bytes)->Result[Unit,Span] = {
  print_line(label(file,data)?)
  Ok()
}
fn process(file:FileId,path:Bytes)->Unit = match read(path) {
  Err(e) => {
    print_line(e.path)
    print_num(e.code)
  },
  Ok(data) => match emit(file,data) {
    Ok => (),
    Err(span) => {
      print_num(span.file.raw)
      print_num(span.start.raw)
      print_num(span.end.raw)
    }
  }
}
fn main()->Unit = {
  process(FileId(11),"missing")
  process(FileId(23),"malformed")
  process(FileId(37),"valid")
}
"""
SHOW = """
fn show(r:Result[usize,usize])->Unit = match r {
  Ok(n) => { print_bytes("=")
             print_num(n) },
  Err(e) => { print_bytes("!")
              print_num(e) }
}
"""
TRACE = SHOW + """
fn tick(n:usize)->usize = {
  write_num(n)
  n
}
fn step(n stop:usize)->Result[usize,usize] =
  if tick(n)==stop then Err(90+n) else Ok(n)
"""


class ResultChecks(Programs):
    def check(self, source, expected, *flags, error=None):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        exe = self.work / "program"
        build_c(exe, result.stdout)
        run = subprocess.run([exe], cwd=self.work, input=b"", capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 2 if error else 0, run.stderr)
        if error:
            self.assertIn(error, run.stderr)
        else:
            self.assertEqual(run.stderr, b"")
        self.assertEqual(run.stdout, expected)

    def test_contextual_constructors_and_byte_inference(self):
        self.check("""
fn byte(flag:Bool)->Result[u8,Bytes] = {
  if flag then { return Ok(255) } else ()
  Err("empty")
}
fn display(r:Result[u8,Bytes])->Unit = match r {
  Err(e) => print_line(e), Ok(n) => print_num(widen(n))
}
fn main()->Unit = {
  let mut v = byte(true)
  display(v)
  v = Err("bad")
  display(v)
  v = Ok(42)
  display(v)
  let a = if true then Ok(1) else byte(false)
  let b = if false then byte(true) else Err("missing")
  display(a)
  display(b)
  display(if true then Ok(2) else Err("unused"))
}
""", b"255\nbad\n42\n1\nmissing\n2\n")

    def test_user_result_and_variants_coexist_with_builtin(self):
        self.check("""
type Result = Ok(Bytes) | Err(usize)
fn plain(r:Result)->Unit = match r { Ok(s) => print_line(s), Err(n) => print_num(n) }
fn typed(r:Result[usize,Bytes])->Unit = match r { Ok(n) => print_num(n), Err(s) => print_line(s) }
fn main()->Unit = {
  let r = Ok("plain")
  plain(r)
  plain(Err(1))
  typed(Ok(2))
  typed(Err("typed"))
}
""", b"plain\n1\n2\ntyped\n")

    def test_constructor_priority_does_not_inherit_function_effects(self):
        self.check(SHOW + """
fn Ok(n:u8)->u8 = { print_num(100+widen(n))
  n }
fn Err(n:usize)->usize = { print_num(200+n)
  n }
fn choose(ok:Bool)->Result[usize,usize] !{} = if ok then Ok(3) else Err(4)
fn main()->Unit = {
  let x = if true then Ok(1) else 0
  let y = Err(2)
  show(choose(true))
  show(choose(false))
  show(if true then Ok(5) else choose(false))
}
""", b"101\n202\n=3\n!4\n=5\n")
        self.reject("""
fn Ok(n:usize)->usize = n
fn other()->Result[usize,usize] = Ok(3)
fn main()->Unit = { let r = if true then Ok(1) else other() }
""")

    def test_result_return_type_does_not_shadow_a_user_function(self):
        self.check(SHOW + """
fn return_type()->Result[usize,usize] = Ok(7)
fn run()->Result[usize,usize] = Ok(return_type()?)
fn main()->Unit = show(run())
""", b"=7\n")

    def test_function_named_ok_can_itself_return_a_result(self):
        self.check(SHOW + """
fn Ok(n:usize)->Result[usize,usize] = Err(n+1)
fn main()->Unit = {
  let r = Ok(7)
  show(r)
  show(Ok(7))
}
""", b"!8\n=7\n")
        self.reject("fn Ok()->Result[usize,usize] = Err(9)\nfn main()->Unit = { let r = Ok }")

    def test_unit_success_and_statement_propagation(self):
        self.check(SHOW + """
fn action(n:usize)->Result[Unit,usize] = {
  write_num(n)
  if n==0 then Ok() else if n==1 then Ok(()) else Err(n+90)
}
fn work(n:usize)->Result[usize,usize] = {
  action(0)?
  if true then action(n)? else action(8)?
  action(1)?
  Ok(7)
}
fn main()->Unit = {
  match action(0) { Ok => print_line("done"), Err(e) => print_num(e) }
  show(work(1))
  show(work(2))
}
""", b"0done\n011=7\n02!92\n")

    def test_unit_constructor_keeps_calls_and_early_returns(self):
        self.check("""
fn action(ok:Bool)->Result[Unit,Bytes] = {
  print_num(1)
  if ok then Ok(print_num(2)) else Err("stop")
}
fn run(ok:Bool)->Result[Unit,Bytes] = Ok(action(ok)?)
fn display(r:Result[Unit,Bytes])->Unit = match r { Ok => print_line("done"), Err(e) => print_line(e) }
fn main()->Unit = {
  display(run(true))
  display(run(false))
}
""", b"1\n2\ndone\n1\nstop\n")
        self.reject(MAIN + "fn f()->Result[Unit,Bytes] = { let mut x = 1\nOk({ x = 2 }) }")

    def test_nested_results_and_nominal_error_payloads(self):
        self.check("""
type Problem = Fault(Notice) | Unknown
type Notice = {code:usize}
type Slot = {value:Result[usize,Problem]}
fn trial(n:usize)->Result[Result[Slot,Problem],Problem] = {
  print_num(n)
  if n==1 then Err(Fault(Notice(11))) else
  if n==2 then Ok(Err(Fault(Notice(22)))) else
  Ok(Ok(Slot(if n==3 then Err(Fault(Notice(33))) else Ok(n))))
}
fn check(n:usize)->Result[Bool,Problem] = Ok(trial(n)??.value?==4)
fn main()->Unit = {
  for i in 1..5 {
    match check(i) {
      Ok(ok) => print_num(if ok then 44 else 0),
      Err(p) => match p { Fault(detail) => print_num(detail.code), Unknown => () }
    }
  }
}
""", b"1\n11\n2\n22\n3\n33\n4\n44\n")

    def test_nested_error_type_and_resource_payloads(self):
        self.check("""
type Output = Ready(Result[Buffer,Words])
fn size(o:Output)->Result[usize,Words] = match o {
  Ready(r) => {
    let b = r?
    buf_append(b,"abc")
    Ok(buf_size(b))
  }
}
fn bad()->Result[usize,Result[Unit,Bytes]] = Err(Err("inner"))
fn propagate()->Result[Bool,Result[Unit,Bytes]] = Ok(bad()?==0)
fn main()->Unit = {
  match size(Ready(Ok(buffer()))) { Ok(n) => print_num(n), Err(e) => () }
  match size(Ready(Err(words(7)))) { Ok(n) => (), Err(e) => print_num(word_len(e)) }
  match propagate() {
    Ok(v) => (),
    Err(inner) => match inner { Ok => (), Err(text) => print_line(text) }
  }
}
""", b"3\n7\ninner\n")

    def test_eager_operands_run_once_in_source_order(self):
        self.check(TRACE + """
fn pack(a b c:usize)->usize = {
  print_bytes(":")
  a*100+b*10+c
}
fn run(stop:usize)->Result[usize,usize] = {
  return Ok(pack(tick(1),step(2,stop)?+tick(3),step(4,stop)?)+tick(5))
}
fn main()->Unit = {
  show(run(0))
  show(run(2))
  show(run(4))
}
""", b"1234:5=159\n12!92\n1234!94\n")

    def test_branches_boolean_operators_and_match_arms_are_lazy(self):
        self.check(TRACE + """
fn pick(stop:usize)->Result[usize,usize] = {
  let skip = false && step(8,8)?==8
  let take = true || step(9,9)?==9
  let x = if take && !skip then step(1,stop)? else step(7,7)?
  if step(2,stop)?==2 && step(3,stop)?==3 then { return Ok(x) } else ()
  Ok(0)
}
fn choose(stop:usize)->Result[usize,usize] = match pick(stop) {
  Ok(n) => Ok(n+step(4,stop)?),
  Err(e) => Err(e+step(5,stop)?)
}
fn main()->Unit = {
  show(choose(0))
  show(choose(2))
  show(choose(4))
}
""", b"1234=5\n125!97\n1234!94\n")

    def test_try_in_match_subject_and_assignment(self):
        self.check(TRACE + """
type Command = Next(usize) | Stop
fn command(stop:usize)->Result[Command,usize] = Ok(Next(step(1,stop)?+1))
fn run(stop:usize)->Result[usize,usize] = {
  let mut total = 0
  match command(stop)? {
    Next(n) => { total = step(n,stop)? },
    Stop => ()
  }
  Ok(total)
}
fn main()->Unit = {
  show(run(0))
  show(run(1))
  show(run(2))
}
""", b"12=2\n1!91\n12!92\n")

    def test_range_bounds_indexes_and_slices(self):
        self.check(TRACE + """
fn run(s:Bytes,stop:usize)->Result[usize,usize] = {
  let mut total = 0
  for i in step(1,stop)?..step(3,stop)? {
    total = total+widen(s[step(i,stop)?])
  }
  print_line(s[step(0,stop)?..step(2,stop)?])
  Ok(total)
}
fn main()->Unit = {
  show(run("abc",4))
  show(run("abc",3))
  show(run("abc",2))
  show(run("abc",0))
}
""", b"131202ab\n=197\n13!93\n1312!92\n13120!90\n")

    def test_loop_guard_and_measure_before_and_after_continue(self):
        self.check(SHOW + """
fn guard(i stop:usize)->Result[Bool,usize] = {
  print_bytes("g")
  write_num(i)
  if stop==10+i then Err(stop) else Ok(i<2)
}
fn measure(i stop:usize)->Result[usize,usize] = {
  print_bytes("m")
  write_num(i)
  if stop==20+i then Err(stop) else Ok(2-i)
}
fn run(stop:usize)->Result[usize,usize] = {
  let mut i = 0
  while guard(i,stop)? decreases measure(i,stop)? {
    i = i+1
    if i==1 then { continue } else ()
    print_bytes("b")
  }
  Ok(i)
}
fn main()->Unit = {
  show(run(0))
  show(run(10))
  show(run(20))
  show(run(21))
  show(run(11))
  show(run(22))
}
""", b"g0m0m1g1m1bm2g2=2\ng0!10\ng0m0!20\ng0m0m1!21\ng0m0m1g1!11\ng0m0m1g1m1bm2!22\n"
            if self.compiler[0] == sys.executable else b"g0m0g1m1bg2=2\ng0!10\ng0m0!20\ng0m0g1m1!21\ng0m0g1!11\ng0m0g1m1bg2=2\n")

    def test_successful_try_does_not_bypass_progress_check(self):
        self.check(SHOW + """
fn constant()->Result[usize,usize] = Ok(1)
fn run()->Result[usize,usize] = {
  let mut left = 2
  while left>0 decreases constant()? {
    left = left-1
    continue
  }
  Ok(1)
}
fn main()->Unit = show(run())
""", b"", error=b"loop measure did not decrease")

    def test_fallible_branch_condition_uses_one_pair_of_parentheses(self):
        source = SHOW + """
fn ok(n:usize)->Result[usize,usize] = Ok(n)
fn run(n:usize)->Result[usize,usize] = {
  let result = if n==0 then ok(7)? else ok(9)?
  Ok(result)
}
fn main()->Unit = show(run(0))
"""
        self.check(source, b"=7\n")
        # Clang -Wparentheses-equality diagnoses if ((a == b)).
        self.assertNotRegex(self.compile(source).stdout, rb"if \(\(v_n\s*==")

    def test_exact_span_survives_three_try_frames_and_processing_continues(self):
        # The four-byte dinosaur and CRLF put the invalid byte at [6,7).
        (self.work / "malformed").write_bytes("🦕\r\n".encode() + b"\xfftail")
        (self.work / "valid").write_bytes(b"ready")
        expected = f"missing\n{errno.ENOENT}\n23\n6\n7\nready\n".encode()
        self.check(SPAN_CHAIN, expected, *PROJECT_OVERLAY)

    def test_try_rejects_a_distinct_error_with_the_same_span_fields(self):
        source = SPAN_CHAIN.replace("Result[Unit,Span]", "Result[Unit,OtherSpan]")
        source += "type OtherSpan = {file:FileId,start:ByteOffset,end:ByteOffset}\n"
        self.reject(source, *PROJECT_OVERLAY, reason=b"error type")

    def test_bad_pattern_is_recoverable_and_does_not_poison_following_reads(self):
        self.check(r"""
use std.regex.{pattern}
use std.pcre.{perl_pattern}
fn accepts(expr:Bytes,perl:Bool)->Result[Bool,Bytes] !{alloc} = {
  let compiled = if perl then perl_pattern(expr,true)? else pattern(expr,true)?
  Ok(regex_test(compiled,"STAR"))
}
fn show(expr:Bytes,perl:Bool)->Unit !{io,alloc} = match accepts(expr,perl) {
  Ok(hit) => print_line(if hit then "yes" else "no"),
  Err(reason) => print_line(if reason.len>0 then "error" else "empty error")
}
fn main()->Unit = {
  show("[",false)
  show("[",true)
  show("^star$",false)
  show("moon",false)
  if pcre_available() then {
    match accepts("^st.r$",true) {
      Ok(hit) => if hit then () else print_line("unexpected miss"),
      Err(reason) => print_line(reason)
    }
  } else ()
}
""", b"error\nerror\nyes\nno\n", *PROJECT_OVERLAY)

    def test_validating_a_pattern_requires_allocation(self):
        for name in ("regex_error", "pcre_error"):
            self.reject(f'fn validate()->Bytes !{{}} = {name}("s",false)\n' + MAIN,
                        reason=b"effect")

    def test_shared_result_identity_across_files_and_spellings(self):
        (self.work / "model.slop").write_text("""
pub type Value = {n:usize}
pub type Fault = {code:usize}
pub type Result = Ok(Bytes) | Err(usize)
""")
        (self.work / "source.slop").write_text("""
use model.{Value,Fault,Result}
pub fn fetch(ok:Bool)->Result[ Value, // same type despite trivia
 Fault ] = if ok then Ok(Value(7)) else Err(Fault(9))
pub fn ordinary()->Result = Ok("plain")
""")
        (self.work / "reader.slop").write_text("""
use model.{Value,Fault}
pub type Reply = Found(Result[Value,Fault])
pub fn read(r:Reply)->Result[usize, Fault] = match r {
  Found(v) => Ok(v?.n)
}
""")
        (self.work / "main.slop").write_text("""
use model.{Result,Fault}
use source.{fetch,ordinary}
use reader.{Reply,read}
fn display(v:Result[usize,Fault])->Unit = match v {
  Ok(n) => print_num(n), Err(e) => print_num(e.code)
}
fn main()->Unit = {
  match ordinary() { Ok(s) => print_line(s), Err(n) => () }
  display(read(Found(fetch(true))))
  display(read(Found(fetch(false))))
}
""")
        self.check("", b"plain\n7\n9\n", *FILE)

    def test_same_spelling_different_error_identity_across_files(self):
        for name in ("a", "b"):
            (self.work / f"{name}.slop").write_text(f"""
pub type Fault = {{code:usize}}
pub fn read_{name}()->Result[usize,Fault] = Err(Fault(7))
""")
        entry = self.work / "main.slop"
        for body in ("read_b()", "Ok(read_b()?)"):
            with self.subTest(body=body):
                entry.write_text("use a.{Fault}\nuse b.{read_b}\n"
                                 f"fn bad()->Result[usize,Fault] = {body}\n" + MAIN)
                self.reject("", *FILE)

    def test_private_types_cannot_escape_through_public_payloads(self):
        (self.work / "main.slop").write_text("use lib.{run}\n" + MAIN)
        for decl in (
            "pub type Wrapper = Hold(Hidden)",
            "pub type Wrapper = Hold(Result[usize,Hidden])",
            "pub type Wrapper = {x:Result[Hidden,usize]}",
            "pub fn export(x:Result[Hidden,usize])->Unit = ()",
            "pub fn export()->Result[usize,Result[Unit,Hidden]] = Ok(1)",
        ):
            with self.subTest(decl=decl):
                (self.work / "lib.slop").write_text(
                    "type Hidden = {n:usize}\npub fn run()->Unit = ()\n" + decl)
                self.reject("", *FILE, reason=b"private")

    def test_try_preserves_effect_and_worker_checks(self):
        source = """
fn action()->Result[Unit,Bytes] = {
  err_line("unsafe")
  Ok()
}
fn relay()->Result[usize,Bytes] = {
  if false then action()? else ()
  Ok(1)
}
"""
        self.reject(source + "fn f()->Result[usize,Bytes] !{} = Ok(relay()?)\n" + MAIN,
                    reason=b"missing effect")
        self.reject(source + """
fn visit(c:usize,p data:Bytes)->usize = match relay() { Ok(n) => n, Err(e) => 0 }
fn main()->usize = sum_files(".",0,2,0,visit)
""", reason=b"visitor")

    def test_visitor_can_share_pattern_inside_result_and_union(self):
        files = self.work / "files"
        files.mkdir()
        (files / "a").write_bytes(b"match")
        (files / "b").write_bytes(b"skip")
        self.check("""
type Filter = Defined(Result[Pattern,Bytes]) | Off
fn visit(c:Filter,path data:Bytes)->usize !{} = match c {
  Defined(r) => match r { Ok(p) => if regex_test(p,data) then 1 else 0, Err(e) => 0 },
  Off => 0
}
fn main()->Unit !{fs,parallel,io,alloc} = {
  let filter = Defined(Ok(regex_compile("^match",false)))
  print_num(sum_files("files",0,2,filter,visit))
}
""", b"1\n")

    def test_visitor_rejects_mutable_payloads_even_in_unused_arms(self):
        for payload in ("Buffer", "Result[Words,Bytes]", "Result[usize,WordMap]",
                        "Result[Unit,Result[PathTree,Bytes]]"):
            with self.subTest(payload=payload):
                self.reject(f"""
type Context = {{item:Choice}}
type Choice = Hidden({payload}) | Empty
fn visit(c:Context,path data:Bytes)->usize = 0
fn main()->usize = sum_files(".",0,2,Context(Empty),visit)
""", reason=b"mutable")

    def test_invalid_types_and_layout_cycles(self):
        for bad in (
            "type A = Loop(A)",
            "type A = X(B)\ntype B = Y(A)",
            "type A = X(B)\ntype B = {x:A}",
            "type A = X(Result[usize,A])",
            "type A = {x:Result[A,Bytes]}",
            "type A = X(Result[Result[B,Bytes],Bool])\ntype B = {x:A}",
            "type A = X(Unit)",
            "type A = X(Result[usize,Unit])",
            "type A = {x:Result[Unknown,Bytes]}",
            "type A = {x:Result[usize,Missing]}",
            "fn f(x:Result)->Unit = ()",
            "fn f(x:Result[usize])->Unit = ()",
            "fn f(x:Result[usize,Bool,u8])->Unit = ()",
            "fn f(x:Result[usize,Unit])->Unit = ()",
            "fn f(x:Maybe[usize,Bytes])->Unit = ()",
            "fn f(x:Result[Result[usize,Unit],Bytes])->Unit = ()",
        ):
            with self.subTest(bad=bad):
                self.reject(MAIN + bad)
        self.reject("fn main()->Result[Unit,Bytes] = Ok()")
        self.reject(SCANNER + "fn compile(mut self:Compiler)->Unit = ()\n"
                    "fn f(x:Result[usize,Bytes])->Unit = ()", "--compiler")

    def test_invalid_constructors_conversions_and_propagation(self):
        types = "type A = {n:usize}\ntype B = {n:usize}\n"
        for bad in (
            "fn f()->Unit = { let x = Ok(1) }",
            'fn f()->Unit = { let x = Err("ambiguous") }',
            "fn f()->Unit = { let x = if true then Ok(1) else Err(2) }",
            "fn f()->Result[usize,Bytes] = Ok()",
            "fn f()->Result[usize,Bytes] = Ok(())",
            "fn f()->Result[usize,Bytes] = Ok(1,2)",
            "fn f()->Result[usize,Bytes] = Err()",
            "fn f()->Result[usize,Bytes] = Err(1)",
            "fn f()->Result[usize,Bytes] = 1",
            "fn f()->Result[usize,Bytes] = Result[usize,Bytes](1)",
            "fn f()->Result[u8,Bytes] = Ok(256)",
            "fn f()->Result[Unit,Bytes] = Ok(1)",
            "fn f(x:Result[usize,A])->Result[usize,B] = x",
            "fn f(x:Result[usize,A])->Result[usize,B] = Ok(x?)",
            "fn f(x:Result[A,usize])->Result[B,usize] = Ok(x?)",
            "fn f(x:Result[usize,A])->Result[usize,A] = Ok(x??)",
            "fn f(x:Result[usize,A])->usize = x?",
            "fn f(x:usize)->Result[usize,A] = Ok(x?)",
            "fn f(x:Result[Unit,A])->Result[usize,A] = { let n = x?\nOk(1) }",
            "fn f(x:Result[usize,A])->Result[usize,A] = { x?\nOk(1) }",
            "type Result = Ok(usize) | Err(A)\nfn f(r:Result)->Result[usize,A] = Ok(r?)",
            "fn f(x:Result[usize,A],y:Result[usize,B])->Bool = x==y",
        ):
            with self.subTest(bad=bad):
                self.reject(MAIN + types + bad)

    def test_match_requires_each_arm_once_and_exact_binders(self):
        for payload, arms in (
            ("usize", "Ok(n) => n"),
            ("usize", "Err(e) => 0"),
            ("usize", "Ok(n) => n, Ok(m) => m"),
            ("usize", "Ok(n) => n, Err(e) => 0, Err(e) => 1"),
            ("usize", "Ok(n) => n, Other(e) => 0"),
            ("usize", "Ok => 1, Err(e) => 0"),
            ("usize", "Ok(n) => n, Err => 0"),
            ("usize", "Ok(n) => n, Err(e) => n"),
            ("usize", "Ok(n) => n, Err(e) => e"),
            ("Unit", "Ok(n) => 1, Err(e) => 0"),
        ):
            with self.subTest(payload=payload, arms=arms):
                self.reject(MAIN + f"fn f(x:Result[{payload},Bytes])->usize = match x {{ {arms} }}")


class NativeResultTests(ResultChecks, unittest.TestCase):
    def test_an_underscore_skips_a_unit_payload(self):
        self.check("""
fn step(n:usize)->Result[Unit,Bytes] = if n==0 then Err("zero") else Ok(())
fn both(n:usize)->usize = match step(n) {
  Ok(_) => match step(n-1) { Ok(_) => 2, Err(e) => 1 },
  Err(_) => 0
}
fn main()->Unit = {
  for i in 0..3 { print_num(both(i)) }
  let tail=match step(1) { Ok(_) => 7, Err(e) => e.len }
  print_num(tail)
  match step(0) { Err(e) => print_line(e), Ok(_) => () }
}
""", b"0\n1\n2\n7\nzero\n")

    def test_no_other_name_or_case_can_stand_for_unit(self):
        union = "type Signal = Red | Go(usize)\n"
        for source in (
                "fn f(x:Result[Unit,Bytes])->usize = match x { Ok(unit) => 1, Err(e) => 0 }",
                "fn f(x:Result[Unit,Bytes])->usize = match x { Ok(_,_) => 1, Err(e) => 0 }",
                "fn f(x:Result[Unit,Bytes])->Unit = match x { Ok(_) => print_num(_), Err(e) => () }",
                "fn f(x:Signal)->usize = match x { Red(_) => 1, Go(n) => n }"):
            with self.subTest(source=source):
                self.reject(MAIN + union + source)


class PythonResultTests(ResultChecks, unittest.TestCase):
    compiler = PYTHON_COMPILER

    def test_frozen_compiler_predates_result_equality(self):
        self.reject(MAIN + "type A = {n:usize}\nfn f(x:Result[usize,A])->Bool = x==x")


if __name__ == "__main__":
    unittest.main()
