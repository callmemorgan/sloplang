"""Callback aliases are type dependencies. Named arguments are value dependencies."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.focus import DEFAULT_COMPILER, Diagnostic, Program, declaration_spans, native
from tools.impact import Impact, benchmark


class CallbackFocusTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def write(self, name, text):
        path = self.root / name
        path.write_text(text)
        return path

    def test_grouped_callbacks_forwarded_parameters_and_later_declarations(self):
        p = Program.load(self.write("main.slop", """fn pair(f g:Sink)->Unit = {
  f(1)
  g(2)
}
fn forward(emit:Sink)->Unit = pair(emit,put)
fn run()->Unit = forward(put)
fn main()->Unit = run()
pub type Sink = fn(u8)->Unit !{io}
type Tick = fn()->usize !{clock}
fn tick(now:Tick)->usize = now()
fn put(n:u8)->Unit = write_byte(n)
"""))
        p.check("main", p.body("main"))
        self.assertEqual(p.callers("put"), ("forward", "run"))
        self.assertEqual(p.references("pair")[0], set())
        self.assertEqual(p.references("forward")[0], {"pair", "put"})
        self.assertEqual(p.references("tick")[0], set())
        for name in ("pair", "forward", "run", "tick"):
            self.assertNotIn("? ", p.context(name))
        self.assertEqual(p.context("Tick"), "type Tick = fn()->usize !{clock}\n")
        group = p.group_context(("forward", "run"))
        self.assertEqual(group.count("pub type Sink = fn(u8)->Unit !{io}"), 1)
        self.assertEqual(group.count("fn put(n:u8)->Unit"), 1)
        self.assertNotIn("write_byte", group)
        self.assertEqual(Impact(p).report("put")["indirect_callers"], ["main"])

    def test_only_unshadowed_names_in_callback_arguments(self):
        # Queries also run on unfinished code. A shadowing value may fail type
        # checking without becoming a dependency on its namesake function.
        p = Program.load(self.write("main.slop", """type Action = fn()->Unit !{}
type Item = Some(usize)
fn put()->Unit = ()
fn apply(self:usize,f:Action)->Unit = f()
fn via_self(self:usize)->Unit = apply(put)
fn parameter(put:usize)->Unit = apply(1,put)
fn local()->Unit = { let put=0
  apply(1,put) }
fn loop()->Unit = { for put in 0..2 { apply(1,put) } }
fn arm(x:Item)->Unit = match x { Some(put) => apply(1,put) }
fn after()->Unit = { for put in 0..2 { apply(1,put) }
  apply(1,put) }
fn main()->Unit = ()
"""))
        self.assertEqual(p.callers("put"), ("via_self", "after"))
        self.assertEqual(p.references("arm")[0], {"apply"})
        self.assertNotIn("fn put(", p.context("local"))

    def test_imported_function_uses_its_own_callback_alias(self):
        self.write("model.slop", """pub type Item = {n:usize}
pub type Issue = Bad(Item)
pub type Extra = Unused
""")
        alias = self.write("api.slop", """use model.{Item,Issue,Extra}
pub type Check = fn(Item)->Result[Item,Issue] !{}
""")
        self.write("worker.slop", """use api.{Check}
use model.{Item,Issue}
pub fn apply(x:Item,f:Check)->Result[Item,Issue] = f(x)
pub fn copy(x:Item)->Result[Item,Issue] = Ok(x)
""")
        entry = self.write("main.slop", """use model.{Item,Issue}
use worker.{apply,copy}
fn run()->Result[Item,Issue] = apply(Item(2),copy)
fn main()->Unit = { let result = run() }
""")
        p = Program.load(entry)
        p.check("run", p.body("run"))
        context = p.context("run")
        for token in ("use api.{Check}", "pub type Check = fn(Item)->Result[Item,Issue] !{}",
                      "pub type Item =", "pub type Issue =", "pub fn apply(", "pub fn copy("):
            self.assertEqual(context.count(token), 1, token)
        self.assertNotIn("Extra", context)
        self.assertNotIn("= f(x)", context)
        self.assertEqual(p.callers("copy"), ("run",))
        self.assertEqual(Program.load(self.root / "worker.slop").references("apply")[0], set())
        before = Impact(p).report("run")
        alias.write_text(alias.read_text().replace("!{}", "!{io}"))
        after = Impact(Program.load(entry)).report("run")
        self.assertNotEqual(before["interfaces_sha256"], after["interfaces_sha256"])
        with self.assertRaisesRegex(ValueError, "stale"):
            p.check("run", p.body("run"), before["revision"])

    def test_compact_spans_preserve_callback_and_reject_wrong_name_metadata(self):
        p = Program.load(self.write("main.slop", """pub // 🐉
type Read = fn(Result[usize,Bytes])->usize !{}
fn main()->Unit = ()
"""))
        spans = declaration_spans(DEFAULT_COMPILER, p.data)
        self.assertEqual(spans[0].kind, "callback")
        self.assertEqual(spans[0].definition(p.data), p.declarations[0].definition(p.data))
        self.assertEqual(spans[0].children[0].text(p.data), "Read")
        with patch("tools.focus.native", wraps=native) as driver:
            p.check("main", "()")
            self.assertEqual([call.args[2:] for call in driver.call_args_list],
                             [("--spans",), tuple(p.flags)])
        records = json.loads(native(p.compiler, p.data, "--spans"))
        records[0][5] -= 1
        with patch("tools.focus.native", return_value=json.dumps(records).encode()) as driver:
            with self.assertRaisesRegex(ValueError, "declarations changed"):
                p.check("main", "()")
            driver.assert_called_once_with(p.compiler, p.data, "--spans")

    def test_native_effect_checks_and_replacing_a_named_argument(self):
        p = Program.load(self.write("main.slop", """type Calc = fn(usize)->usize !{}
fn twice(n:usize,f:Calc)->usize = f(f(n))
fn step(n:usize)->usize = n+1
fn other(n:usize)->usize = n+2
fn noisy(n:usize)->usize = { print_num(n)
  n }
fn run()->usize = twice(1,step)
fn main()->usize = run()
"""))
        session = Impact(p)
        edit = session.report("run", ["step", "other"], indexed=True)
        self.assertEqual(edit["calls"], ["step", "twice"])
        self.assertEqual(edit["after"]["calls"], ["other", "twice"])
        self.assertEqual(edit["after"]["effects"], {"run": [], "main": []})
        self.assertTrue(edit["clean_match"])
        with self.assertRaises(Diagnostic) as rejected:
            session.report("run", ["step", "noisy"])
        self.assertEqual(rejected.exception.fields["code"], "callback_effect")
        self.assertEqual(benchmark(p)["clean_matches"], len(p.functions))

    def test_file_fold_signatures_and_visitors(self):
        p = Program.load(self.write("main.slop", """fn visit(n:usize,path data:Bytes)->usize = n
fn run()->usize = sum_files_limited(".",0,1,200,0,visit)
fn legacy()->usize = sum_files(".",0,1,0,visit)
fn joined()->usize = sum_files_joined(".",0,1," / ",0,visit)
fn keep(n:usize,path:Bytes,kind:usize)->Bool = kind==n
fn filtered()->PathTree = scan_tree_if(".",0,1,1,keep)
fn rows()->usize = walk_files(".",0,1,1024,",",0,keep,visit)
fn reduce(n:usize,chunk:Bytes,offset:usize)->usize = n+chunk.len
fn chunks()->usize = sum_chunks("ab",10,2,0,reduce)
fn enough(n:usize,p:Bytes,size:usize)->Bool = size>n
fn read_part(n:usize,p data:Bytes)->usize = data.len
fn sampled()->usize = probe_files(".",0,2,0,enough,read_part)
fn main()->usize = run()
"""))
        p.check("run", p.body("run"))
        self.assertEqual(p.callers("visit"), ("run", "legacy", "joined", "rows"))
        self.assertIn("sum_files_joined(Bytes,usize,usize,Bytes,T,fn(T,Bytes,Bytes)->usize)->usize",
                      p.context("joined"))
        self.assertIn("scan_tree_if(Bytes,usize,usize,T,fn(T,Bytes,usize)->Bool)->PathTree",
                      p.context("filtered"))
        self.assertEqual(p.callers("keep"), ("filtered", "rows"))
        self.assertEqual(p.callers("reduce"), ("chunks",))
        self.assertIn("sum_chunks(Bytes,u8,usize,T,fn(T,Bytes,usize)->usize)->usize", p.context("chunks"))
        self.assertEqual(p.references("sampled")[0], {"probe_files", "enough", "read_part"})
        self.assertEqual(p.callers("enough"), ("sampled",))
        self.assertIn("probe_files(Bytes,usize,usize,T,fn(T,Bytes,usize)->Bool,fn(T,Bytes,Bytes)->usize)->usize",
                      p.context("sampled"))
        self.assertIn("fn(T,Bytes,usize)->Bool,fn(T,Bytes,Bytes)->usize", p.context("rows"))
        self.assertEqual(p.references("rows")[0], {"keep", "visit", "walk_files"})
        self.assertIn("sum_files_limited(Bytes,usize,usize,usize,T,fn(T,Bytes,Bytes)->usize)->usize",
                      p.context("run"))
        self.assertIn("sum_files(Bytes,usize,usize,T,fn(T,Bytes,Bytes)->usize)->usize", p.context("legacy"))
        self.assertEqual(Impact(p).report("visit")["indirect_callers"], ["main"])

    def test_explicit_transfer_is_an_intrinsic_and_still_checked(self):
        p = Program.load(self.write("main.slop", """fn make()->Result[ByteVec,Bytes] = {
  let data = byte_vec()
  Ok(move(data))
}
fn relay()->Result[ByteVec,Bytes] = {
  let data = make()?
  Ok(move(data))
}
fn main()->Unit = ()
"""))
        self.assertEqual(p.callers("move"), ("make", "relay"))
        self.assertIn("move(ByteVec)->ByteVec", p.context("relay"))
        self.assertNotIn("? move", p.context("relay"))
        result = Impact(p).report("relay", ["move(data)", "move((data))"])
        self.assertTrue(result["clean_match"])
        with self.assertRaises(Diagnostic):
            p.check("relay", "{ let data = make()?\nOk(data) }")
