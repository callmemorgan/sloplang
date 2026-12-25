"""Exercise ordinary ByteVec parameter loans in both Slop compilers."""

import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest

from bootstrap.test_compiler import ROOT, SCANNER
from bootstrap.test_ownership import ALLOC, FREE


MAIN = "fn main()->Unit = ()\n"
MAKE = """
fn make(s:Bytes)->ByteVec = {
  let mut v = byte_vec()
  vec_extend(mut v,s)
  move(v)
}
"""
LENGTH = "fn length(in data:ByteVec)->usize !{} = vec_len(data)\n"
PUSH = "fn push(mut data:ByteVec,c:u8)->Unit !{state,alloc} = vec_push(mut data,c)\n"
WRITERS = [(head, call) for head in ("fn main()->Unit = {\n let mut x = byte_vec()\n",
                                     MAIN + "fn f(mut x:ByteVec)->Unit = {\n")
           for call in ("push(mut x,1)", "if false then push(mut x,1) else ()", "scratch { push(mut x,1) }")]


class OwnerParamChecks:
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def compile(self, source, *flags):
        return subprocess.run([*self.compiler, *flags], cwd=self.work, input=source.encode(),
                              capture_output=True, timeout=10)

    def generate(self, source, *flags):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        self.assertTrue(result.stdout)
        return result.stdout

    def check(self, source, output, trace, *flags):
        code = self.generate(source, *flags)
        exe = self.work / "program"
        cc = shlex.split(os.environ.get("CC", "cc"))
        subprocess.run([*cc, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic",
                        "-pthread", "-DSLOP_VEC_TRACE", "-DSLOP_SCRATCH_TRACE",
                        "-I", ROOT / "bootstrap", "-x", "c", "-", "-lm", "-o", exe],
                       cwd=self.work, input=code, check=True, timeout=60)
        run = subprocess.run([exe], cwd=self.work, input=b"", capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, output)
        self.assertEqual(run.stderr, trace)
        return code

    def reject(self, source, *flags, reason=None):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertRegex(result.stderr, rb"(syntax|compile|module) \d+ \d+ .+")
        self.assertNotIn(b"Traceback", result.stderr)
        if reason:
            self.assertRegex(result.stderr, reason)

    def test_growth_reborrows_and_writeback_after_returning_a_writer(self):
        # The final byte crosses a capacity boundary inside the return call.
        # With ASan, a stale copy of the owner's old pointer fails on use.
        code = self.check(LENGTH + PUSH + """
fn fill(mut dst:ByteVec,n:usize)->Unit !{alloc,state} = {
  for i in 0..n {
    if i==n-1 then { return push(mut dst,33) } else ()
    push(mut dst,narrow(i%256))
  }
}
fn relay(mut dst:ByteVec)->Unit = {
  fill(mut dst,4097)
  print_num(length(dst))
}
fn main()->Unit !{io,alloc,state} = {
  let mut v = byte_vec()
  relay(mut v)
  err_line("back")
  print_view(vec_view(v))
}
""", b"4097\n" + bytes(range(256))*16 + b"!", ALLOC + b"back\n" + FREE)
        self.assertRegex(code, rb"size_t sl_length\(\s*ByteVec\s+\w+")
        self.assertRegex(code, rb"void sl_push\(\s*ByteVec\s*\*")

    def test_shared_aliases_and_snapshots_survive_mutation_and_move(self):
        self.check(MAKE + LENGTH + """
fn sum(in a b:ByteVec)->usize !{} = length(a)+length(b)
fn snapshot(in data:ByteVec)->Bytes !{alloc} = {
  let view = vec_view(data)
  return view_bytes(view)
}
fn copy(in source:ByteVec,mut dst:ByteVec)->Unit = {
  let saved = snapshot(source)
  vec_clear(mut dst)
  vec_extend(mut dst,saved)
}
fn main()->Unit = {
  let mut a = make("alpha")
  let mut b = make("beta")
  let saved = vec_bytes(b)
  {
    let w = vec_view(a)
    print_num(sum(a,a))
    copy(a,mut b)
    print_view(w)
  }
  vec_clear(mut a)
  let frozen = move(b)
  print_line(snapshot(frozen))
  print_line(saved)
}
""", b"10\nalphaalpha\nbeta\n", ALLOC*2 + FREE*2)

    def test_explicit_mut_receiver_implicit_read_and_finished_reads(self):
        self.check(MAKE + """
fn size(in self:ByteVec)->usize !{} = vec_len(self)
fn twice(in self:ByteVec)->usize !{} = size()+size(self)
fn append_size(n:usize,mut dst:ByteVec)->Unit = vec_push(mut dst,narrow(48+n))
fn extend(text:Bytes,mut dst:ByteVec)->Unit = vec_extend(mut dst,text)
fn put(mut self:ByteVec,c:u8)->Unit = vec_push(mut self,c)
fn copy(in self:ByteVec,mut dst:ByteVec)->Unit = vec_extend(mut dst,vec_bytes(self))
fn mix(mut self other:ByteVec)->Unit = {
  append_size(size(),mut self)
  append_size(vec_len(self),mut self)
  put(mut self,33)
  copy(mut other)
  extend(view_bytes(vec_view(other)),mut other)
  print_num(twice())
}
fn main()->Unit = {
  let mut a = make("ab")
  let mut b = byte_vec()
  mix(mut a,mut b)
  print_line(vec_bytes(a))
  print_line(vec_bytes(b))
}
""", b"10\nab23!\nab23!ab23!\n", ALLOC*2 + FREE*2)

    def test_loops_and_scratch_only_drop_locally_owned_storage(self):
        iteration = b"scratch enter\n" + ALLOC + FREE + b"scratch leave\n"
        self.check(MAKE + """
fn append(mut target:ByteVec,in src:ByteVec)->Unit = vec_extend(mut target,vec_bytes(src))
fn run(mut target:ByteVec)->Unit = {
  let mut i = 0
  while i<8 decreases 8-i {
    i = i+1
    scratch {
      let tmp = make(number_text(i))
      if i==2 then { continue } else ()
      if i==4 then { break } else ()
      append(mut target,tmp)
    }
  }
}
fn main()->Unit = {
  let mut dst = make("prefix")
  run(mut dst)
  print_line(vec_bytes(dst))
  err_line("done")
}
""", b"prefix13\n", ALLOC + iteration*4 + b"done\n" + FREE)

    def test_return_an_independent_owner_and_read_immutable_match_payloads(self):
        self.check(MAKE + PUSH + LENGTH + """
fn duplicate(in src:ByteVec)->ByteVec = make(vec_bytes(src))
fn suffix(ok:Bool)->Result[u8,Bytes] = if ok then Ok(33) else Err("stop")
fn finish(in src:ByteVec,ok:Bool)->Result[ByteVec,Bytes] = {
  let mut dst = duplicate(src)
  push(mut dst,suffix(ok)?)
  Ok(move(dst))
}
fn run(in src:ByteVec,ok:Bool)->Unit = {
  match finish(src,ok) {
    Ok(v) => { print_num(length(v))
               print_line(vec_bytes(v)) },
    Err(e) => print_line(e)
  }
  err_line("arm done")
}
fn main()->Unit = {
  let stable = make("abc")
  run(stable,false)
  run(stable,true)
  print_line(vec_bytes(stable))
}
""", b"stop\n4\nabc!\nabc\n", ALLOC + (ALLOC + FREE + b"arm done\n")*2 + FREE)

    def test_imported_loans_keep_their_modes(self):
        (self.work / "lib.slop").write_text("pub " + LENGTH + "pub " + PUSH)
        entry = self.work / "main.slop"
        source = """use lib.{length,push}
fn main()->Unit = {
  let mut v = byte_vec()
  push(mut v,65)
  print_num(length(v))
}
"""
        entry.write_text(source)
        self.check("", b"1\n", ALLOC + FREE, "--file", entry)
        for bad in (source.replace("push(mut v", "push(v"), source.replace("let mut v", "let v"),
                    source.replace("length(v)", "length(mut v)")):
            entry.write_text(bad)
            self.reject("", "--file", entry)

    def test_only_named_owners_can_be_lent(self):
        prefix = MAKE + LENGTH + PUSH + """
fn main()->Unit = {
  let mut v = make("abc")
  let fixed = make("def")
"""
        for expression in (
            "length(byte_vec())", 'length(make("tmp"))', "length(move(v))", "length(mut v)",
            "length(vec_view(v))", "length(if true then v else v)", "length(vec_bytes(v))",
        ):
            with self.subTest(expression=expression):
                self.reject(prefix + f"print_num({expression})\n}}")
        for statement in (
            "push(v,1)", "push(mut fixed,1)", "push(mut v.data,1)",
            "let w = vec_view(v)\nprint_num(length(w))",
            "let w = vec_view(v)\nprint_line(vec_bytes(w))",
            "let x = move(v)\nprint_num(length(v))",
            "let x = move(v)\npush(mut v,1)",
        ):
            with self.subTest(statement=statement):
                self.reject(prefix + statement + "\n}")
        self.reject(MAIN + LENGTH + """
fn fresh()->Result[ByteVec,usize] = Ok(byte_vec())
fn bad()->Result[usize,usize] = Ok(length(fresh()?))
""")
        self.reject(PUSH + """
fn fresh()->Result[ByteVec,usize] = Ok(byte_vec())
fn main()->Unit = match fresh() { Ok(v) => push(mut v,1), Err(n) => () }
""")

    def test_forbidden_mutation_rebinding_and_moves_in_both_parameter_modes(self):
        for mode in ("in", "mut"):
            statements = [
                "let y = x", "let y = move(x)", "x = byte_vec()", "let y = byte_vec()\nx = move(y)",
                "if false then { let y = move(x) } else ()",
                "for i in 0..1 { let y = move(x) }", "scratch { let y = move(x) }",
                "let view = vec_view(x)\nprint_line(vec_bytes(view))",
            ]
            if mode == "in":
                statements += ["vec_push(mut x,1)", "push(mut x,1)", "vec_clear(mut x)"]
            for statement in statements:
                with self.subTest(mode=mode, statement=statement):
                    self.reject(PUSH + MAIN + f"fn bad({mode} x:ByteVec)->Unit = {{\n{statement}\n}}")

    def test_read_loans_cannot_escape_through_owner_returns(self):
        for result, value, fallback in (
            ("ByteVec", "move(x)", "byte_vec()"),
            ("Result[ByteVec,usize]", "Ok(move(x))", "Err(7)"),
        ):
            for body in (
                value, f"{{ {value} }}", f"{{ return {value} }}", f"{{ return {{ {value} }} }}",
                f"{{ if true then {{ return {value} }} else ()\n {fallback} }}",
                f"{{ for i in 0..1 {{ return {value} }}\n {fallback} }}",
            ):
                with self.subTest(result=result, body=body):
                    source = MAIN + f"fn bad(in x:ByteVec)->{result} = {body}"
                    # A fresh owner in exactly this position is a valid control.
                    self.generate(source.replace("move(x)", "byte_vec()"))
                    self.reject(source)
        for result, body in (("ByteVec", "x"), ("Result[ByteVec,usize]", "Ok(x)"),
                             ("ByteView", "vec_view(x)"), ("Bytes", "vec_view(x)"),
                             ("Bytes", "{ let w = vec_view(x)\n return w }")):
            with self.subTest(result=result, body=body):
                self.reject(MAIN + f"fn bad(in x:ByteVec)->{result} = {body}")

    def test_shared_and_exclusive_arguments_conflict_in_both_orders(self):
        prefix = LENGTH + """
fn dual(in src:ByteVec,mut dst:ByteVec)->Unit = ()
fn reverse(mut dst:ByteVec,in src:ByteVec)->Unit = ()
fn many(in a b:ByteVec,mut c:ByteVec)->Unit = ()
fn pair(mut a b:ByteVec)->Unit = ()
fn resize(mut a:ByteVec,n:usize)->Unit = ()
fn main()->Unit = {
  let mut x = byte_vec()
  let mut y = byte_vec()
"""
        for call in (
            "dual(x,mut x)", "reverse(mut x,x)", "pair(mut x,mut x)",
            "many(x,y,mut x)", "many(x,y,mut y)", "resize(mut x,length(x))",
            "resize(mut x,if false then vec_len(x) else 0)",
        ):
            with self.subTest(call=call):
                self.reject(prefix + call + "\n}", reason=b"overlap|conflict")

    def test_implicit_receiver_cannot_hide_an_alias_or_upgrade_a_read(self):
        prefix = MAIN + """
fn size(in self:ByteVec)->usize = vec_len(self)
fn dup(in self:ByteVec,mut dst:ByteVec)->Unit = ()
fn set(mut self:ByteVec,n:usize)->Unit = ()
"""
        for call in ("dup(mut self)", "dup(self,mut self)", "set(mut self,size())",
                     "vec_push(mut self,narrow(size()))"):
            with self.subTest(call=call):
                self.reject(prefix + "fn bad(mut self:ByteVec)->Unit = " + call,
                            reason=b"overlap|conflict")
        self.reject(prefix + "fn bad(mut self:ByteVec)->Unit = set(1)")
        self.reject(prefix + "fn bad(in self:ByteVec)->Unit = set(mut self,1)")

    def test_shared_loan_is_live_during_nested_result_constructor_writes(self):
        prefix = MAKE + """
fn see(in self:ByteVec,c:Result[Unit,usize])->Unit = print_num(vec_len(self))
fn relay(r:Result[Unit,usize])->Result[Unit,usize] = r
fn clear_other(mut self other:ByteVec)->Unit = see(Ok(vec_clear(mut other)))
fn main()->Unit = {
  let mut x = make("abc")
  let mut y = byte_vec()
"""
        self.check(prefix + """
  see(x,Ok(vec_push(mut y,2)))
  see(x,if false then Ok(vec_clear(mut y)) else Ok())
  see(x,relay(Ok(vec_push(mut y,3))))
  print_num(vec_len(y))
  clear_other(mut x,mut y)
  print_num(vec_len(y))
}
""", b"3\n3\n3\n2\n3\n0\n", ALLOC*2 + FREE*2)
        for call in (
            "see(x,Ok(vec_push(mut x,2)))",
            "see(x,if false then Ok(vec_clear(mut x)) else Ok())",
            'see(x,relay(Ok(vec_extend(mut x,"!"))))',
        ):
            with self.subTest(call=call):
                self.reject(prefix + call + "\n}", reason=b"overlap|conflict")
        self.reject(prefix.replace("vec_clear(mut other)", "vec_clear(mut self)") + "}\n",
                    reason=b"overlap|conflict")

    def test_a_live_view_excludes_user_writers_until_its_last_read(self):
        for head, call in WRITERS:
            with self.subTest(head=head, call=call):
                self.reject(PUSH + head + "let w = vec_view(x)\nprint_view(w)\n" + call + "\nprint_view(w)\n}",
                            reason=b"live")

    def test_effect_rows_storage_callbacks_workers_and_compiler_mode(self):
        self.reject(MAIN + "fn idle(mut x:ByteVec)->Unit !{} = ()", reason=b"missing effect")
        self.reject(MAIN + PUSH.replace("state,alloc", "state"), reason=b"missing effect")
        self.reject(MAIN + "fn bad(in x:ByteVec)->Bytes !{} = vec_bytes(x)", reason=b"missing effect")
        for declaration in (
            "type Handler = fn(ByteVec)->Unit !{}",
            "type Handler = fn(in x:ByteVec)->Unit !{}",
            "type Handler = fn(mut x:ByteVec)->Unit !{state}",
            "type Box = Held(ByteView)",
            "fn bad(x:ByteVec)->Unit = ()", "fn bad(in x:ByteView)->Unit = ()",
        ):
            with self.subTest(declaration=declaration):
                self.reject(MAIN + declaration)
        self.reject("""
fn visit(in v:ByteVec,p data:Bytes)->usize = vec_len(v)
fn main()->usize = { let v = byte_vec()
  sum_files(".",0,1,v,visit) }
""")
        for mode in ("in", "mut"):
            self.reject(SCANNER + "fn compile(mut self:Compiler)->Unit = ()\n"
                        + f"fn helper({mode} x:ByteVec)->Unit = ()", "--compiler")


class NativeOwnerParamTests(OwnerParamChecks, unittest.TestCase):
    compiler = [ROOT / "build/slopc"]

    def test_user_writers_can_run_after_the_last_read_of_a_view(self):
        for head, call in WRITERS:
            with self.subTest(head=head, call=call):
                self.generate(PUSH + head + "let w = vec_view(x)\nprint_view(w)\n" + call + "\n}")


class PythonOwnerParamTests(OwnerParamChecks, unittest.TestCase):
    compiler = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]

    def test_the_reference_compiler_only_returns_unit_with_a_writable_parameter(self):
        self.reject(MAIN + "fn bad(mut x:ByteVec)->usize = vec_len(x)")

    def test_the_reference_compiler_protects_the_owner_of_a_view_until_block_exit(self):
        for head, call in WRITERS:
            with self.subTest(head=head, call=call):
                self.reject(PUSH + head + "let w = vec_view(x)\nprint_view(w)\n" + call + "\n}", reason=b"live")

    def test_frozen_compiler_rejects_owner_fields(self):
        self.reject("fn main()->Unit = ()\ntype Box = {owner:ByteVec}")


if __name__ == "__main__":
    unittest.main()
