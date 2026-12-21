"""Exercise scoped, nominal callbacks through both ordinary Slop compilers."""

import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

from bootstrap.test_compiler import ROOT, SCANNER


MAIN = "fn main()->Unit = ()\n"
STEP = "type Step = fn(usize)->usize !{}\n"
APPLY = STEP + """fn apply(f:Step,n:usize)->usize = f(n)
fn inc(n:usize)->usize = n+1
"""
SINK = "type Sink = fn(u8)->Unit !{io}\n"
EACH = SINK + """fn each(src:Bytes,emit:Sink)->Unit = {
  for i in 0..src.len { emit(src[i]) }
}
fn put(c:u8)->Unit = write_byte(c)
"""
HELLO = EACH + 'fn main()->Unit !{io} = each("hi",put)\n'


class CallbackChecks:
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def compile(self, source, *flags):
        return subprocess.run([*self.compiler, *flags], cwd=self.work, input=source.encode(),
                              capture_output=True, timeout=10)

    def generated(self, source, *flags):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        self.assertTrue(result.stdout)
        return result.stdout

    def check(self, source, expected, *flags):
        code = self.generated(source, *flags)
        exe = self.work / "program"
        cc = shlex.split(os.environ.get("CC", "cc"))
        subprocess.run([*cc, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic",
                        "-Wstrict-prototypes", "-pthread", "-I", ROOT / "bootstrap",
                        "-x", "c", "-", "-o", exe], cwd=self.work, input=code,
                       check=True, timeout=60)
        run = subprocess.run([exe], cwd=self.work, input=b"", capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stderr, b"")
        self.assertEqual(run.stdout, expected)

    def reject(self, source, *flags, reason=None):
        result = self.compile(source, *flags)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertRegex(result.stderr, rb"(syntax|compile|module) \d+ \d+ .+")
        self.assertNotIn(b"Traceback", result.stderr)
        if reason:
            self.assertIn(reason, result.stderr)
        return result.stderr

    def test_recursive_forwarding_and_indirect_io(self):
        source = SINK + """
fn main()->Unit !{io} = start("abc")
fn start(src:Bytes)->Unit = send(src,(put))
fn send(src:Bytes,emit:Sink)->Unit = visit(src,emit)
fn visit(src:Bytes,emit:Sink)->Unit = {
  if src.len==0 then { return () } else ()
  emit(src[0])
  send(src[1..src.len],emit)
}
fn put(c:u8)->Unit = write_byte(c)
"""
        self.check(source, b"abc")
        for signature in ("main()", "start(src:Bytes)", "send(src:Bytes,emit:Sink)",
                          "visit(src:Bytes,emit:Sink)"):
            with self.subTest(signature=signature):
                bad = source.replace("main()->Unit !{io}", "main()->Unit")
                self.reject(bad.replace(signature + "->Unit", signature + "->Unit !{}"),
                            reason=b"missing effect")

    def test_grouped_zero_argument_callbacks_and_evaluation_order(self):
        source = """
type Source = fn()->usize !{io}
type Combine = fn(usize,usize)->usize !{}
fn run(a b:Source,merge:Combine)->usize = merge(a(),b())
fn left()->usize = { write_byte(76)
  3 }
fn right()->usize = { write_byte(82)
  7 }
fn pure()->usize !{} = 4
fn join(x y:usize)->usize = x*10+y
fn main()->Unit !{io} = {
  print_num(run(left,right,join))
  print_num(run(pure,pure,join))
}
"""
        self.check(source, b"LR37\n44\n")
        quiet = source + "fn quiet()->usize !{} = run(pure,pure,join)\n"
        if self.precise_callbacks:
            self.check(quiet, b"LR37\n44\n")
        else:
            self.reject(quiet, reason=b"missing effect")
        self.reject(source + "fn noisy()->usize !{} = run(pure,right,join)\n",
                    reason=b"missing effect")

    def test_unused_callback_still_checks_its_provider(self):
        source = SINK + """
fn ignore(emit:Sink)->Unit !{} = ()
fn main()->Unit !{} = ignore(put)
fn put(c:u8)->Unit = write_byte(c)
"""
        # Merely passing put performs no I/O. It must still fit Sink.
        self.check(source, b"")
        self.reject(source.replace("!{io}", "!{}"))
        self.reject(source.replace("= write_byte(c)", "!{io,clock} = ()"))
        self.reject(source.replace("= write_byte(c)", "= helper()")
                    + "fn helper()->Unit !{args} = ()\n")

    def test_provider_effects_reach_a_fixed_point_without_function_rows(self):
        source = APPLY + """
fn main()->Unit = print_num(apply(first,3))
fn first(n:usize)->usize = if n==0 then 0 else second(n-1)
fn second(n:usize)->usize = first(n)+inc(n)
"""
        self.check(source, b"6\n")
        # No function has a row. The callback declaration by itself must
        # trigger inference through this cycle and through the nested helper.
        self.reject(source.replace("= n+1", "= { print_num(n)\n n+1 }"))
        self.reject(source.replace("= n+1", "!{clock} = n+1"))

    def test_provider_bound_includes_calls_through_another_callback(self):
        source = """
type Source = fn()->usize !{io}
type Pure = fn()->usize !{}
fn invoke(f:Source)->usize = f()
fn constant()->usize = 3
fn provide()->usize = invoke(constant)
fn use_pure(g:Pure)->usize = g()
fn main()->Unit = print_num(use_pure(provide))
"""
        self.check(source.replace("!{io}", "!{}"), b"3\n")
        if self.precise_callbacks:
            self.check(source, b"3\n")
        else:
            self.reject(source, reason=b"callback")
        self.reject(source.replace("= 3", "!{io} = 3"), reason=b"callback")

    def test_callback_arguments_respect_an_earlier_writable_loan(self):
        source = STEP + """
fn store(mut n:usize,value:usize)->Unit = { n = value }
fn update(mut n:usize,f:Step)->Unit !{state} = {
  let value = f(n)
  store(mut n,value)
}
fn inc(n:usize)->usize = n+1
fn main()->Unit !{state,io} = {
  let mut count = 6
  update(mut count,inc)
  print_num(count)
}
"""
        self.check(source, b"7\n")
        self.reject(source.replace("store(mut n,value)", "store(mut n,f(n))"),
                    reason=b"overlapping access")

    def test_result_record_and_union_signatures(self):
        self.check("""
type Parse = fn(Sample,Policy)->Result[usize,Issue] !{}
type Report = fn(Result[usize,Issue])->Unit !{io}
type Issue = {message:Bytes}
type Sample = {n:usize}
type Policy = Allow | Deny
fn run(parse:Parse,p:Policy)->Result[usize,Issue] = Ok(parse(Sample(7),p)?+1)
fn dispatch(parse:Parse,report:Report)->Unit = {
  report(run(parse,Allow))
  report(run(parse,Deny))
}
fn check_input(x:Sample,p:Policy)->Result[usize,Issue] = match p {
  Allow => Ok(x.n), Deny => Err(Issue("denied"))
}
fn display(r:Result[usize,Issue])->Unit = match r {
  Ok(n) => print_num(n), Err(e) => print_line(e.message)
}
fn main()->Unit !{io} = dispatch(check_input,display)
""", b"8\ndenied\n")

    def test_pattern_handle_and_bool_return(self):
        self.check("""
type Test = fn(Pattern,Bytes)->Bool !{}
fn match_data(p:Pattern,s:Bytes)->Bool = regex_test(p,s)
fn count(test:Test,p:Pattern)->usize = if test(p,"abc") then 1 else 0
fn main()->Unit = print_num(count(match_data,regex_compile("b",false)))
""", b"1\n")

    def test_receiver_is_always_explicit_for_callback_calls(self):
        source = """
type Add = fn(usize,usize)->usize !{}
fn plus(self:usize,n:usize)->usize = self+n
fn invoke(self:usize,f:Add)->usize = f(self,2)
fn call(self:Add)->usize = self(5,2)
fn pass(self:Add)->usize = call(self)
fn main()->Unit = {
  print_num(invoke(3,plus))
  print_num(pass(plus))
}
"""
        self.check(source, b"5\n7\n")
        self.reject(source.replace("f(self,2)", "f(2)"))
        self.reject(source.replace("call(self)", "call()"))
        self.reject(APPLY + "fn plus(self:usize,n:usize)->usize = self+n\n"
                    "fn main()->usize = apply(plus,2)")

    def test_imported_callback_forwarding_and_same_spelling_in_two_modules(self):
        api = self.work / "api.slop"
        api.write_text("pub " + SINK + "pub fn send(f:Sink)->Unit = f(65)\n")
        other = self.work / "other.slop"
        other.write_text("pub " + SINK + "pub fn put(c:u8)->Unit = write_byte(c)\n")
        relay = self.work / "relay.slop"
        source = "use api.{Sink,send}\npub fn relay(f:Sink)->Unit = send(f)\n"
        relay.write_text(source)
        path = self.work / "main.slop"
        path.write_text("use relay.{relay}\nuse other.{put}\nfn main()->Unit !{io} = relay(put)\n")
        self.check("", b"A", "--file", path)
        # Only the declaration that supplied the type changes. Its name,
        # arity, result and effect row are identical in the second module.
        relay.write_text(source.replace("api.{Sink,send}", "api.{send}\nuse other.{Sink}"))
        self.assertIn(os.fsencode(relay), self.reject("", "--file", path))
        relay.write_text(source)
        path.write_text("use relay.{relay}\nuse other.{put}\nfn main()->Unit !{} = relay(put)\n")
        self.reject("", "--file", path, reason=b"missing effect")
        path.write_text("use relay.{relay}\nuse other.{put}\nfn main()->Unit = relay(put)\n")
        other.write_text("fn put(c:u8)->Unit = write_byte(c)\n")
        self.reject("", "--file", path)

    def test_public_callback_cannot_expose_a_private_type(self):
        api = self.work / "api.slop"
        path = self.work / "main.slop"
        path.write_text("use api.{Read}\n" + MAIN)
        for signature in ("fn(Item)->usize", "fn()->Result[usize,Item]"):
            with self.subTest(signature=signature):
                source = "type Item = {n:usize}\npub type Read = " + signature + " !{}\n"
                api.write_text("pub " + source)
                self.generated("", "--file", path)
                api.write_text(source)
                self.assertIn(os.fsencode(api), self.reject("", "--file", path, reason=b"private"))

    def test_escapes_and_nested_callback_types_are_forbidden(self):
        for declaration in (
            "type Box = {f:Step}", "type Choice = Stored(Step) | Empty",
            "type Chain = fn(Step)->usize !{}", "type Factory = fn()->Step !{}",
            "type Maybe = fn()->Result[Step,Bytes] !{}",
            "fn bad(f:Step)->Result[Step,Bytes] = Ok(f)",
            "fn bad(f:Step)->Result[usize,Step] = Err(f)",
            "fn bad(f:Step)->Step = f", "fn bad()->Step = inc",
            "fn bad(f:Step)->Unit = { let copy = f }",
            "fn bad(f:Step)->Bool = f==f",
            "fn bad(mut f:Step)->Unit = ()",
            "fn bad(f:Step)->Unit = { f = inc }",
            "fn bad()->Unit = { let saved = inc }",
        ):
            with self.subTest(declaration=declaration):
                self.reject(APPLY + MAIN + declaration)

    def test_only_identifiers_and_exact_nominal_types(self):
        for arg in ("42", "unknown", "inc(3)", "if true then inc else inc", "mut inc"):
            with self.subTest(arg=arg):
                self.reject(APPLY + f"fn main()->usize = apply({arg},3)")
        self.reject(APPLY + "fn main()->usize = { let inc = 1\napply(inc,3) }")
        self.reject(APPLY + "type Other = fn(usize)->usize !{}\n"
                    "fn relay(g:Other)->usize = apply(g,3)\n" + MAIN)
        for signature in ("()->usize = 0", "(n:u8)->usize = widen(n)",
                          "(n:usize)->u8 = narrow(n)", "(n m:usize)->usize = m"):
            with self.subTest(signature=signature):
                self.reject(APPLY + "fn main()->usize = apply(other,4)\nfn other" + signature)
        self.reject(APPLY + MAIN + "fn bad(f:Step)->usize = f(true)")
        self.reject(APPLY + MAIN + "fn bad(f:Step)->usize = f(1,2)")
        self.reject("""
type A = {n:usize}
type B = {n:usize}
type Read = fn(A)->usize !{}
fn get(x:B)->usize = x.n
fn run(f:Read)->usize = f(A(3))
fn main()->usize = run(get)
""")

    def test_builtins_constructors_and_mutable_providers_are_not_functions_here(self):
        for extra, provider, signature in (
            ("", "write_byte", "fn(u8)->Unit !{io}"),
            ("type Id = {n:usize}", "Id", "fn(usize)->Id !{}"),
            ("type Flag = On | Off", "On", "fn()->Flag !{}"),
            ("fn inc(mut n:usize)->Unit = { n = n+1 }", "inc", "fn(usize)->Unit !{state}"),
        ):
            with self.subTest(provider=provider):
                self.reject(f"{extra}\ntype F = {signature}\nfn ignore(f:F)->Unit = ()\n"
                            f"fn main()->Unit = ignore({provider})")

    def test_callback_names_do_not_shadow_functions_constructors_or_primitives(self):
        prefix = STEP + "type Flag = On | Off\ntype Id = {n:usize}\n"
        suffix = "\nfn later(n:usize)->usize = n\n" + MAIN
        for name in ("later", "On", "Id", "print_num", "Ok", "Err", "sum_files", "sum_files_limited"):
            with self.subTest(name=name):
                self.reject(prefix + f"fn bad({name}:Step)->Unit = ()" + suffix)
        self.check("fn later(n:usize)->usize = n\nfn plain(later:usize)->usize = later+1\n"
                   "fn main()->Unit = print_num(plain(later(2)))", b"3\n")

    def test_declaration_syntax_and_noncopyable_boundaries(self):
        for signature in (
            "fn(usize)->usize", "fn(usize)->usize !", "fn(usize,)->usize !{}",
            "fn(x:usize)->usize !{}", "fn(mut usize)->Unit !{}", "fn(usize usize)->usize !{}",
            "fn()->Unit !{io,io}", "fn()->Unit !{unknown}", "fn()->Unit !{io,}",
            "fn(Unit)->usize !{}", "fn(Missing)->Unit !{}", "fn()->Missing !{}",
            "fn(ByteView)->Unit !{}", "fn(ByteVec)->usize !{}", "fn()->ByteVec !{alloc}",
            "fn()->Result[ByteVec,Bytes] !{alloc}", "fn(Result[ByteVec,Bytes])->Unit !{}",
        ):
            with self.subTest(signature=signature):
                self.reject(f"type Bad = {signature}\n" + MAIN)
        self.reject(STEP + STEP + MAIN)
        self.reject(STEP + "fn Step(n:usize)->usize = n\n" + MAIN)
        self.reject(STEP + "type State = Step(usize)\n" + MAIN)
        self.reject(STEP.replace("Step", "write_byte") + MAIN)
        self.reject(SCANNER + STEP + "fn compile(mut self:Compiler)->Unit = ()", "--compiler")

    def test_parallel_visitors_cannot_invoke_callbacks_even_through_helpers(self):
        source = APPLY + """
fn compute(n:usize)->usize = apply(inc,n)
fn visit(c:usize,path data:Bytes)->usize = compute(c)
fn main()->usize = sum_files("empty",0,1,compute(0),visit)
"""
        (self.work / "empty").mkdir()
        self.check(source.replace("= compute(c)", "= inc(c)"), b"")
        self.reject(source, reason=b"visitor")
        self.reject(source.replace("compute(c)", "if false then compute(c) else c"),
                    reason=b"visitor")
        self.reject(source.replace('sum_files("empty",0,1,', 'sum_files_limited("empty",0,1,8,'),
                    reason=b"visitor")


class PythonCallbackTests(CallbackChecks, unittest.TestCase):
    precise_callbacks = False  # The frozen Python bootstrap charges the whole bound.
    compiler = [sys.executable, "-I", "-S", ROOT / "benchmarks/python/slopc.py"]


class NativeCallbackTests(CallbackChecks, unittest.TestCase):
    precise_callbacks = True
    compiler = [ROOT / "build/slopc"]

    def diagnostic(self, source, code, span, *flags):
        source = "// 🦕\r\n" + source
        result = self.compile(source, "--json", *flags)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, b"")
        error = json.loads(result.stderr)
        start = source.encode().rindex(span)
        self.assertEqual((error["code"], error["start"], error["end"]),
                         (code, start, start + len(span)))
        return error

    def test_effect_diagnostics_distinguish_caller_and_provider(self):
        caller = self.diagnostic(HELLO.replace("main()->Unit !{io}", "main()->Unit !{}"),
                                 "missing_effect", b"each")
        self.assertEqual((caller["callee"], caller["expected"]), ("each", "io"))
        provider = self.diagnostic(HELLO.replace("!{io}", "!{}", 1), "callback_effect", b"put")
        self.assertEqual((provider["callee"], provider["expected"], provider["actual"]),
                         ("put", "Sink", "io"))

    def test_callback_tree_keeps_empty_argument_lists_and_rows(self):
        source = "pub type Next = fn()->usize !{}\n" + SINK
        nodes = self.generated(source, "--tree").splitlines()
        shape = [(int(row.split()[3]), row.split()[4]) for row in nodes if row.startswith(b"N ")]
        self.assertEqual(shape, [
            (0, b"callback_args"), (0, b"effects"), (4, b"callback"), (1, b"public"),
            (1, b"callback_args"), (1, b"effects"), (4, b"callback"), (2, b"start"),
        ])

    def test_wasi_checks_even_unused_callback_rows(self):
        self.generated(HELLO, "--target", "wasm32-wasi")
        for label in ("fs", "parallel"):
            with self.subTest(label=label):
                source = f"type Work = fn()->Unit !{{io,{label}}}\n" + MAIN
                self.generated(source)
                self.diagnostic(source, "unsupported_target", label.encode(),
                                "--target", "wasm32-wasi")

    @unittest.skipUnless(shutil.which(os.environ.get("ZIG", "zig")) and shutil.which("node"),
                         "requires Zig and Node for WASI execution")
    def test_run_indirect_call_on_wasi(self):
        code = self.generated(HELLO, "--target", "wasm32-wasi")
        wasm = self.work / "program.wasm"
        subprocess.run([os.environ.get("ZIG", "zig"), "cc", "-target", "wasm32-wasi",
                        "-std=c11", "-O2", "-I", ROOT / "bootstrap", "-x", "c", "-", "-o", wasm],
                       input=code, check=True, timeout=180)
        result = subprocess.run(["node", "--no-warnings", "-e", """
const { WASI } = require("node:wasi")
const wasi = new WASI({version:"preview1", returnOnExit:true})
const mod = new WebAssembly.Module(require("node:fs").readFileSync(process.argv[1]))
const app = new WebAssembly.Instance(mod, {wasi_snapshot_preview1:wasi.wasiImport})
process.exitCode = wasi.start(app)
""", wasm], cwd=self.work, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b"hi")


if __name__ == "__main__":
    unittest.main()
