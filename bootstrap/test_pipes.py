"""A pipe builds the same checked call as writing the input first."""

import json
import re
import unittest

from bootstrap.sources import compiler_path
from bootstrap.test_callbacks import CallbackChecks


class PipeTests(unittest.TestCase):
    compiler = [compiler_path()]
    setUp = CallbackChecks.setUp
    compile = CallbackChecks.compile
    generated = CallbackChecks.generated
    check = CallbackChecks.check
    reject = CallbackChecks.reject

    def test_once_left_to_right_and_explicit_type_arguments(self):
        body = """read(65) |> join(read(66))
       |> join(read(67)) |> keep[usize] |> print_num"""
        source = """fn read(n:usize)->usize = { write_byte(u8(n))
 n }
fn join(a b:usize)->usize = a*100+b
fn keep[T](x:T)->T = x
fn main()->Unit = """ + body
        self.check(source, b"ABC656667\n")
        self.generated(source, "--target", "wasm32-wasi")
        direct = "print_num(keep[usize](join(join(read(65),read(66)),read(67))))"
        def normalized(code):
            # Temporaries are numbered by node within each function.
            for part in code.split(b"\nSL_LOCAL"):
                names = {}
                yield re.sub(rb"\bt_\d+\b", lambda m: names.setdefault(m[0], b"tmp%d" % len(names)), part)

        self.assertEqual(list(normalized(self.generated(source))),
                         list(normalized(self.generated(source.replace(body, direct)))))
        self.check(source.replace("keep[usize]", "keep()"), b"ABC656667\n")

    def test_result_propagation_skips_later_stages(self):
        source = """fn guard(n:usize)->Result[usize,usize] = {
  write_byte(65)
  if n==0 then Err(8) else Ok(n)
}
fn add(a b:usize)->usize = { write_byte(66)
  a+b }
fn next(n:usize)->Result[usize,usize] = Ok(n |> guard()? |> add(2))
fn show(n:usize)->Unit = match next(n) { Ok(k)=>print_num(k), Err(e)=>print_num(e) }
fn main()->Unit = {
  0 |> show
  5 |> show()
}
"""
        self.check(source, b"A8\nAB7\n")

    def test_implicit_receiver_and_callback_effects(self):
        source = """type Step[T] = fn(T)->T !{io}
fn apply[T](a:T,op:Step[T])->T = a |> op
fn plus(self x:usize)->usize = self+x
fn run(self x:usize)->usize !{} = x |> plus |> apply(inc)
fn inc(n:usize)->usize = n+1
fn main()->Unit = run(4,5) |> print_num
"""
        self.check(source, b"10\n")
        err = self.compile(source.replace("= n+1", "= { print_num(n)\n n+1 }"), "--json")
        self.assertEqual(err.returncode, 1)
        problem = json.loads(err.stderr)
        self.assertEqual((problem["code"], problem["expected"]), ("missing_effect", "io"))
        self.assertEqual(problem["via"][-2:], ["inc", "print_num"])

    def test_pipe_preserves_moves_and_explicit_writable_arguments(self):
        source = """type Store = {data:Vec[usize]}
fn save(n:usize,mut items:Vec[usize])->Unit = items.push(n)
fn main()->Unit = {
  let mut data=Vec[usize]()
  7 |> save(mut data)
  let store=move(data) |> Store
  print_num(store.data[0])
}
"""
        self.check(source, b"7\n")
        self.reject(source.replace("move(data)", "data"))
        self.reject(source.replace("store.data[0]", "data.len"))
        viewed = source.replace("7 |> save", "let v=data.view()\n  7 |> save")
        self.reject(viewed.replace("save(mut data)", "save(mut data)\n  print_num(v.len)"))
        self.check(viewed, b"7\n")
        self.reject(source.replace("save(mut data)", "save(data)"))

    def test_pipe_diagnostics_and_grouping(self):
        source = """fn twice(n:usize)->usize = n*2
fn main()->usize = if (1+2 |> twice)==6 then 0 else 1
"""
        self.check(source, b"")
        invalid = "1 |> 4", "1 |> twice + 4", "1 |>", "1 |> twice(1)", "1 |> twice[usize]", "1 |> missing"
        for bad in invalid:
            with self.subTest(bad=bad):
                self.reject(source.replace("1+2 |> twice", bad))
        source = source.replace("1+2 |> twice", "true |> twice")
        issue = json.loads(self.compile(source, "--json").stderr)
        self.assertEqual((issue["callee"], issue["argument"]), ("twice", 1))
        self.assertEqual(source[issue["start"]:issue["end"]], "true")
