"""Keep Focus tied to parsed declarations and native, in-memory edits."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools.focus import Diagnostic, Program, ROOT
from tools.impact import Impact


class RecordFocusTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve() / "src"

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())
        return path

    def test_nested_fields_signatures_and_constructors(self):
        program = Program.load(self.write("main.slop", """pub type Frame = {edge:Edge,again:Edge}
pub type Edge = {id:NodeId,state:State}
pub type NodeId = {value:usize}
pub type State = Idle | Busy
type Unused = {NodeId:usize}
fn shadow(NodeId:usize)->usize = NodeId
fn field(u:Unused)->usize = u.NodeId
pub fn make()->Frame = {
  let e = Edge(NodeId(5),Idle)
  Frame(e,e)
}
pub fn index(f:Frame)->usize = f.edge.id.value
fn main()->usize = make().edge.id.value
"""))
        program.check("main", "index(make())")
        self.assertEqual(program.callers("NodeId"), ("make",))
        self.assertEqual(program.callers("Edge"), ("make",))
        for names in [("main",), ("index",), ("Frame",), ("NodeId", "make", "main", "make")]:
            context = program.group_context(names)
            for name in ("Frame", "Edge", "NodeId", "State"):
                self.assertEqual(context.count(f"pub type {name} ="), 1)
            self.assertNotIn("Unused", context)
            self.assertNotIn("? ", context)
        self.assertIn("pub fn make()->Frame\n", program.context("main"))
        self.assertEqual(program.context("NodeId"), "pub type NodeId = {value:usize}\n")
        self.assertNotIn("type NodeId", program.context("field"))
        self.assertNotIn("type NodeId", program.context("shadow"))
        with self.assertRaises(Diagnostic) as error:
            program.check("main", "NodeId(true).value")
        self.assertEqual(error.exception.fields["body"], [7, 11])

    def test_constructor_alone_and_cycles_in_unchecked_source(self):
        program = Program.load(self.write("main.slop", """type Id = {len:usize}
type A = {b:B}
type B = {a:A}
fn incomplete(a:A)->A = a
fn main()->usize = Id(7).len
"""))
        self.assertEqual(program.context("main"), "type Id = {len:usize}\nfn main()->usize = Id(7).len\n")
        context = program.context("incomplete")
        for name in ("A", "B"):
            self.assertEqual(context.count(f"type {name} ="), 1)
        self.assertNotIn("type Id", context)

    def test_public_keyword_offsets_and_edit_boundaries(self):
        source = ("pub type Id = {value:usize}\r\npub // 🐉\r\nfn f()->usize = 1 pub\r\n"
                  "fn g()->usize = f()\r\nfn main()->usize = g()")
        program = Program.load(self.write("main.slop", source))
        record, f, g, _ = program.declarations
        for node, prefix in [(record, b"type Id"), (f, b"fn f"), (g, b"fn g")]:
            self.assertEqual(node.start, program.data.index(prefix))
        self.assertIn("pub // 🐉\r\nfn f()->usize\n", program.context("g"))
        with self.assertRaisesRegex(ValueError, "declarations changed"):
            program.check("f", "2 //")  # Hide only the next pub.
        with self.assertRaisesRegex(ValueError, "declarations changed"):
            program.check("g", "2 pub")  # Export a sibling.
        with self.assertRaises(Diagnostic) as error:
            program.check("f", "Id(2")
        self.assertEqual(error.exception.fields["body"], [4, 4])

    def test_module_overlay_cli_and_transitive_revisions(self):
        model = self.write("model/id.slop", "pub type Id = {value:usize}\n")
        factory = self.write("lib/factory.slop", """use model.id.{Id}
pub fn make(x:usize)->Id = Id(x)
""")
        entry = self.write("app/main.slop", """use lib // .ignored
 .factory.{make}
fn main()->usize = make(1).value
""")
        originals = {path: path.read_bytes() for path in (entry, factory, model)}
        program = Program.load(entry, root=self.root)
        self.assertEqual(program.context("main"), """// lib/factory.slop
use model.id.{Id}
pub fn make(x:usize)->Id
// model/id.slop
pub type Id = {value:usize}
// app/main.slop
""" + entry.read_text())
        self.assertEqual(program.callers("make"), ("main",))
        revision = program.revision("main")
        args = [sys.executable, "-m", "tools.focus", "main", "--file", entry, "--root", self.root,
                "--json", "--replace", "1", "42", "--against", revision]
        result = json.loads(subprocess.check_output(args, cwd=ROOT))
        self.assertEqual(result, {"checked": "main", "revision": revision})
        with self.assertRaises(Diagnostic) as error:
            program.check("main", "make(true).value", revision)
        self.assertEqual(error.exception.fields["body"], [5, 9])
        self.assertEqual(error.exception.fields["file"], str(entry))
        self.assertEqual(originals, {path: path.read_bytes() for path in originals})
        model.write_bytes(originals[model] + b"// changed\n")
        reloaded = Program.load(entry, root=self.root)
        self.assertNotEqual(reloaded.revision("main"), revision)
        for snapshot in (program, reloaded):
            with self.assertRaisesRegex(ValueError, "stale"):
                snapshot.check("main", "make(2).value", revision)

    def test_public_imports_in_examples(self):
        first = Program.load(ROOT / "examples/first_line.slop", root=ROOT).context("first_line")
        self.assertIn("// compiler/positions.slop\n", first)
        for name in ("FileId", "ByteOffset", "Span"):
            self.assertEqual(first.count(f"pub type {name} ="), 1)
        outline = Program.load(ROOT / "tools/outline.slop", root=ROOT).context("outline")
        self.assertIn("// compiler/tokenizer.slop\npub type Token = Name(usize)", outline)
        self.assertIn("pub fn next_token(src:Bytes,i:usize)->Token\n", outline)
        self.assertNotIn("scan(", outline)

    def test_imported_constructors_calls_patterns_and_shadowing(self):
        self.write("lib.slop", """pub type State = Ready | Busy(usize)
pub type Job = {state:State}
pub type Unused = {other:Bool}
pub fn make()->Job = Job(Ready)
""")
        program = Program.load(self.write("main.slop", """use lib.{State,Job,Unused,make}
fn shadow(Ready:usize)->usize = Ready
fn local()->Unit = { let Ready = Ready }
fn explicit()->Job = Job(Busy(1))
fn bare()->State = Ready
fn count(s:State)->usize = match s { Ready => 0, Busy(ready) => ready }
fn main()->usize = count(make().state)
"""))
        program.check("main", program.body("main"))
        self.assertEqual(program.callers("Ready"), ("local", "bare"))
        self.assertEqual(program.callers("Busy"), ("explicit",))
        self.assertEqual(program.callers("Job"), ("explicit",))
        self.assertNotIn("State", program.context("shadow"))
        self.assertIn("pub type State = Ready | Busy(usize)", program.context("local"))
        self.assertNotIn("pub type Job", program.context("count"))
        group = program.group_context(("Ready", "main", "explicit", "count"))
        for symbol in ("pub type State", "pub type Job", "pub fn make()->Job\n"):
            self.assertEqual(group.count(symbol), 1)
        self.assertNotIn("Unused", group)
        self.assertNotIn("Job(Ready)", group)

    def test_origin_of_same_named_transitive_types(self):
        for side in ("left", "right"):
            self.write(f"{side}/model.slop", f"pub type Id = {{{side}:usize}}\npub type Other = Never")
            self.write(f"{side}/factory.slop", f"""use {side}.model.{{Id,Other}}
fn helper()->usize = 1
pub fn make_{side}()->Id = Id(helper())
""")
        program = Program.load(self.write("main.slop", """use left.factory.{make_left}
use right.factory.{make_right}
fn main()->usize = make_left().left + make_right().right + make_left().left
"""))
        program.check("main", program.body("main"))
        context = program.context("main")
        for side in ("left", "right"):
            self.assertIn(f"// {side}/model.slop\npub type Id = {{{side}:usize}}", context)
            self.assertEqual(context.count(f"use {side}.model.{{Id}}\npub fn make_{side}()->Id\n"), 1)
        for name in ("Id", "helper", "Other", "Never"):
            with self.assertRaisesRegex(ValueError, "unknown function"):
                program.callers(name)
        self.assertNotIn("helper", context)
        self.assertNotIn("Other", context)

    def test_shared_parameter_and_result_types_appear_once(self):
        self.write("model.slop", "pub type Id = {raw:usize}\npub type Ref = {id:Id}")
        self.write("reader.slop", "use model.{Ref}\npub fn read(r:Ref)->usize = r.id.raw")
        self.write("maker.slop", "use model.{Id,Ref}\npub fn make()->Ref = Ref(Id(3))")
        program = Program.load(self.write("main.slop", """use reader.{read}
use maker.{make}
fn main()->usize = read(make())
"""))
        program.check("main", program.body("main"))
        for name in ("read", "main"):
            context = program.context(name)
            for part in ("// model.slop", "pub type Id =", "pub type Ref =", "pub fn read("):
                self.assertEqual(context.count(part), 1)
        self.assertNotIn("make", program.context("read"))
        self.assertNotIn("r.id.raw", program.context("main"))

    def test_private_declarations_and_reexports_stay_unresolved(self):
        self.write("lib.slop", "pub fn run()->usize = 2\nfn secret()->usize = 7")
        self.write("wrapper.slop", "use lib.{run}\npub fn call()->usize = run()")
        program = Program.load(self.write("main.slop", """use lib.{secret}
use wrapper.{run}
fn main()->usize = secret()+run()
"""))
        self.assertEqual(program.context("main"), "? run\n? secret\nfn main()->usize = secret()+run()\n")
        with self.assertRaises(Diagnostic):
            program.check("main", "0")

    def test_file_visibility_is_checked_without_imports(self):
        entry = self.write("main.slop", """type Id = {raw:usize}
pub fn make()->Id = Id(1)
fn main()->Unit = print_num(make().raw)
""")
        with self.assertRaisesRegex(Diagnostic, "private type in public declaration") as failure:
            Program.load(entry).check("main", "print_num(12)")
        self.assertEqual(failure.exception.fields["function"], "make")
        self.assertNotIn("body", failure.exception.fields)

    def test_dependency_errors_never_belong_to_the_edit(self):
        entry = self.write("main.slop", "use lib.{value}\nfn main()->usize = value()\n")
        first = entry.read_bytes().index(b"value()")
        for pos in (first, 200):
            library = self.write("lib.slop", "pub fn value()->usize = ".ljust(pos) + "true\n")
            with self.assertRaises(Diagnostic) as failure:
                Program.load(entry).check("main", "value()+4")
            fields = failure.exception.fields
            self.assertEqual((fields["file"], fields["file_span"]), (str(library), [pos, pos + 4]))
            self.assertNotIn("function", fields)
            self.assertNotIn("body", fields)

    def test_import_failures_keep_native_locations(self):
        entry = self.write("main.slop", "use lib.{f}\nfn main()->usize = f()")
        for source, category, filename in [
            (None, "module", "main.slop"),
            ("use lib.{f}\npub fn f()->usize = 1", "module", "lib.slop"),
            ("pub fn f()->usize = ]", "syntax", "lib.slop"),
        ]:
            if source is not None:
                self.write("lib.slop", source)
            with self.assertRaises(Diagnostic) as failure:
                Program.load(entry)
            fields = failure.exception.fields
            self.assertEqual((fields["category"], fields["file"]), (category, str(self.root / filename)))
            self.assertNotIn("body", fields)

    def test_compiler_stdin_does_not_follow_imports(self):
        source = "use missing.{f}\nfn main()->usize = f()\n"
        with patch("tools.focus.compiler_source", return_value=source):
            program = Program.load()
            self.assertEqual(program.context("main"), source)
            with self.assertRaises(Diagnostic) as failure:
                program.check("main", "0")
        self.assertEqual(failure.exception.fields["code"], "use_requires_file")
        with self.assertRaisesRegex(ValueError, "--root requires --file"):
            Program.load(root=self.root)

    def test_symlink_paths_affect_revisions_and_stay_in_root(self):
        entry = self.write("main.slop", "use lib.{f}\nfn main()->usize = f()")
        link = self.root / "lib.slop"
        first, second, outside = [self.write(name, "pub fn f()->usize = 1")
                                  for name in ("a.slop", "b.slop", "../other.slop")]
        link.symlink_to(first)
        program = Program.load(entry)
        revision = program.revision("main")
        link.unlink()
        link.symlink_to(second)
        self.assertNotEqual(Program.load(entry).revision("main"), revision)
        with self.assertRaisesRegex(ValueError, "stale"):
            program.check("main", "2", revision)
        link.unlink()
        link.symlink_to(outside)
        with self.assertRaises(Diagnostic) as failure:
            Program.load(entry)
        self.assertEqual(failure.exception.fields["file"], str(entry))
        self.assertEqual(failure.exception.fields["code"], "module_outside_root")

    def test_results_follow_nested_sum_and_record_members_and_calls_under_try(self):
        entry = self.write("main.slop", """type Value = {n:usize}
type Data = Used(Value) | Empty
type Envelope = Carry(Data)
type Fault = Failure(usize)
type Slot = {response:Result[Envelope, Fault]}
type Step = Stage(Result[Slot,Fault]) | Done
type Unused = Skip
fn fetch(n:usize)->Result[Result[Step,Fault],Fault] = Ok(Ok(Done))
fn relay(n:usize)->Result[Step,Fault] = Ok(fetch(n)??)
fn main()->Unit = { let r = relay(1) }
""")
        program = Program.load(entry)
        for target in ("Step", "relay", "main"):
            context = program.context(target)
            for name in ("Step", "Slot", "Envelope", "Data", "Value", "Fault"):
                self.assertEqual(context.count(f"type {name} ="), 1, (target, name))
            self.assertNotIn("Unused", context)
            self.assertNotIn("? Ok", context)
        self.assertEqual(program.callers("fetch"), ("relay",))
        self.assertNotIn("fn fetch(", program.context("main"))
        result = Impact(program).report("relay", ["fetch(n)", "fetch(n+1)"], indexed=True)
        self.assertEqual(result["calls"], ["fetch"])
        self.assertEqual(result["after"]["calls"], ["fetch"])
        self.assertTrue(result["clean_match"])
        with self.assertRaises(Diagnostic) as rejected:
            program.check("relay", "Ok(n?)")
        self.assertEqual(rejected.exception.fields["code"], "expected_result")
        entry.write_text(entry.read_text().replace("| Empty", "| Empty | Extra"))
        updated = Impact(Program.load(entry)).report("relay")
        self.assertNotEqual(updated["interfaces_sha256"], result["interfaces_sha256"])

    def test_bare_result_and_builtin_application_have_separate_dependencies(self):
        entry = self.write("main.slop", """type Result = Legacy(usize)
fn plain(x:Result)->Result = x
fn applied(r:Result[usize,Bytes])->Result[usize,Bytes] = r
fn both(r:Result[Result,Bytes])->Result[Result,Bytes] = r
fn main()->Unit = { let x = both(Ok(plain(Legacy(7)))) }
""")
        program = Program.load(entry)
        program.check("main", program.body("main"))
        before = Impact(program)
        self.assertNotIn("type Result =", program.context("applied"))
        for name in ("plain", "both"):
            self.assertEqual(program.context(name).count("type Result ="), 1)
        entry.write_text(entry.read_text().replace("Legacy(usize)", "Legacy(usize) | Empty"))
        after = Impact(Program.load(entry))
        for name in ("plain", "both", "applied"):
            a, b = before.graph.describe(name), after.graph.describe(name)
            self.assertEqual(a["interfaces_sha256"] != b["interfaces_sha256"], name != "applied")

    def test_imported_result_arguments_use_the_defining_module(self):
        model = self.write("model.slop", """pub type Value = {n:usize}
pub type Fault = Failure(Value)
pub type Inner = Present(Value)
pub type Envelope = Carry(Result[Inner,Fault])
pub type Result = Ordinary(usize)
pub type Extra = Unrelated
""")
        self.write("lib.slop", """use model.{Result,Envelope,Fault,Extra}
pub fn fetch(f:Fault)->Result[ Result[Envelope, // nested
 Fault],Fault] = Err(f)
pub fn plain()->Result = Ordinary(2)
""")
        entry = self.write("main.slop", """use lib.{fetch,plain}
use model.{Result,Envelope,Fault}
fn relay(f:Fault)->Result[Envelope,Fault] = Ok(fetch(f)??)
fn previous()->Result = plain()
fn main()->Unit = ()
""")
        program = Program.load(entry)
        program.check("relay", program.body("relay"), program.revision("relay"))
        for target in ("fetch", "relay"):
            context = program.context(target)
            for name in ("Value", "Fault", "Inner", "Envelope"):
                self.assertEqual(context.count(f"pub type {name} ="), 1)
            self.assertIn("use model.{Envelope,Fault}", context)
            self.assertIn("Result[ Result[Envelope, // nested", context)
            for unused in ("type Result =", "Extra", "? Ok", "= Err(f)"):
                self.assertNotIn(unused, context)
        self.assertIn("pub type Result = Ordinary(usize)", program.context("previous"))
        before = Impact(program).report("fetch")
        self.assertEqual(before["direct_callers"], ["relay"])
        model.write_text(model.read_text().replace("Present(Value)", "Present(Value) | Missing"))
        after = Impact(Program.load(entry)).report("fetch")
        self.assertNotEqual(before["interfaces_sha256"], after["interfaces_sha256"])

    def test_visible_result_case_names_keep_real_calls_and_possible_collisions(self):
        self.write("lib.slop", "pub type Reply = Ok(Bytes) | Err(usize)")
        program = Program.load(self.write("main.slop", """use lib.{Reply}
fn good()->Reply = Ok("real")
fn bad()->Reply = Err(5)
fn choose(b:Bool)->Result[usize,Bytes] = if b then Ok(7) else Err("built in")
fn main()->Unit = ()
"""))
        program.check("choose", program.body("choose"))
        for case, caller in (("Ok", "good"), ("Err", "bad")):
            self.assertEqual(program.callers(case), (caller, "choose"))
            self.assertIn("pub type Reply =", program.context(caller))
            info = Impact(program).report(case)
            self.assertIn("built-in Result", info["scope"])
            self.assertIn(caller, info["direct_callers"])

    def test_visible_case_functions_stay_in_focus_but_do_not_decide_effects(self):
        program = Program.load(self.write("main.slop", """fn Ok(n:usize)->usize = { print_num(n)
  n }
fn Err(n:usize)->usize = n
fn ordinary()->usize = Ok(1)+Err(2)
fn choose(b:Bool)->Result[usize,usize] !{} = if b then Ok(3) else Err(4)
fn main()->Unit = ()
"""))
        for case in ("Ok", "Err"):
            self.assertIn(f"fn {case}(n:usize)->usize", program.context("ordinary"))
            self.assertIn("ordinary", program.callers(case))
        # Effect inference comes from native resolution, regardless of the
        # conservative call list produced by the syntactic query.
        info = Impact(program).report("choose", ["3", "5"], indexed=True)
        self.assertEqual(info["after"]["effects"], {"choose": []})
