"""Source-level editing queries and native checks for generic declarations."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bootstrap.test_compiler import SCANNER
from tools import impact, recheck
from tools.focus import Diagnostic, Program


class GenericFocusTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.entry = self.root / "main.slop"

    def load(self, source):
        self.entry.write_text(source)
        return Program.load(self.entry)

    def test_compiler_option_context_keeps_the_payload_record(self):
        unit = SCANNER + """type NodeId = {value:usize}
type Option[T] = None | Some(T)
fn find(n:usize)->Option[NodeId] = if n==0 then None else Some(NodeId(n))
fn position(n:usize)->usize = match find(n) { None => 0, Some(id) => id.value }
fn compile(mut self:Compiler)->Unit = write(if position(2)==2 then "yes" else "no")
"""
        with patch("tools.focus.compiler_source", return_value=unit):
            p = Program.load()
            result = recheck.benchmark(p)
            self.assertTrue(all(row["checked"] == 1 for row in result["rows"]))
        self.assertEqual(p.callers("Some"), ("find",))
        self.assertEqual(p.callers("None"), ("find",))
        self.assertEqual(p.context("position"), """type NodeId = {value:usize}
type Option[T] = None | Some(T)
fn find(n:usize)->Option[NodeId]
fn position(n:usize)->usize = match find(n) { None => 0, Some(id) => id.value }
""")

    def test_compiler_layout_used_only_inside_a_body(self):
        unit = SCANNER + """type Box[T] = {item:T}
fn one()->usize = Box(1).item
fn compile(mut self:Compiler)->Unit = write(if one()==1 then "yes" else "no")
"""
        with patch("tools.focus.compiler_source", return_value=unit):
            result = recheck.benchmark(Program.load())
        self.assertEqual(result["clean_matches"], 4)
        self.assertTrue(all(r["checked"] + r["reused"] == 4 for r in result["rows"]))

    def test_bound_parameters_and_nested_types_in_unchecked_signatures(self):
        # These syntax queries also work on draft contracts and callback aliases.
        p = self.load("""type T = Shadow
type Result = Legacy
type Error = Failed
type Limit = Bound
type Box[T] = {item:T}
type Option[T] = None | Some(Box[T])
type Read[T] = fn(Option[T])->Result[Box[T],Error] !{}
fn apply[T:Limit](f:Read[T],v:Option[T])->Result[Box[T],Error] = f(v)
fn main()->usize = 0
""")
        context = p.context("apply")
        for name in ("Limit", "Box", "Option", "Read", "Error"):
            self.assertEqual(context.count(f"type {name}"), 1)
        for unused in ("type T =", "type Result =", "? f"):
            self.assertNotIn(unused, context)
        self.assertEqual(p.references("apply")[0], set())
        self.assertEqual(p.context("Option"), "type Box[T] = {item:T}\ntype Option[T] = None | Some(Box[T])\n")
        self.assertEqual(p.context("Some"), p.context("Option"))
        self.assertEqual(p.signatures["Some"], "Some(Box[T])->Option[T]")
        before = impact.Impact(p).graph.describe("apply")
        changed = self.load(self.entry.read_text().replace("Shadow", "Other"))
        self.assertEqual(before, impact.Impact(changed).graph.describe("apply"))

    def test_callback_arguments_keep_their_value_positions(self):
        p = self.load("""type T = fn(usize)->usize !{}
type Result = fn(usize)->usize !{}
type Callback[A] = fn(A)->A !{}
fn apply[T](x:T,f:Callback[T])->T = f(x)
fn consume(r:Result[usize,Bytes])->usize = 1
fn step(n:usize)->usize = n+1
fn right()->usize = apply[usize](1,step)
fn shadow(step:usize)->usize = apply[usize](1,step)
fn wrong()->usize = apply[usize](step,other)
fn result()->usize = consume(step)
fn swapped()->usize = apply[usize](other,step)
""")
        # A known function counts wherever its name is a value. An unknown
        # name counts only in a callback position.
        self.assertEqual(p.callers("step"), ("right", "wrong", "result", "swapped"))
        self.assertEqual(p.references("apply")[0], set())
        self.assertEqual(p.references("wrong")[0], {"apply", "step", "other"})
        self.assertEqual(p.references("swapped")[0], {"apply", "step"})
        self.assertNotIn("type T =", p.context("right"))
        self.assertNotIn("type Result =", p.context("result"))

    def test_explicit_type_arguments_are_dependencies_but_not_calls(self):
        model = self.root / "model.slop"
        model.write_text("""pub type Id = {raw:usize}
pub type Box[T] = {item:T}
pub type T = Shadow
pub type Other = Unrelated
""")
        (self.root / "lib.slop").write_text("""use model.{T}
pub fn id[T](x:T)->T = x
""")
        p = self.load("""use lib.{id}
use model.{T,Box,Id,Other}
fn explicit(x:usize)->usize = id[Box[ // 🐉
 Id]](x)
fn forward[T](x:T)->T = id[T](x)
fn inferred(n:usize)->usize = id(n)
fn lookup(id:Bytes)->u8 = id[0]
fn main()->usize = inferred(1)
""")
        self.assertEqual(p.callers("id"), ("explicit", "forward", "inferred"))
        self.assertEqual(p.callers("Box"), ())
        self.assertEqual(p.references("explicit"), ({"id"}, {"Box", "Id"}))
        self.assertEqual(p.references("forward"), ({"id"}, set()))
        self.assertNotIn("model", p.context("forward"))
        context = p.group_context(("id", *p.callers("id")))
        for item in ("use model.{Box,Id}", "pub type Box[T]", "pub type Id =", "pub fn id[T](x:T)->T\n"):
            self.assertEqual(context.count(item), 1, item)
        for unused in ("type T =", "Other", "lookup(", "? id", "use model.{T}"):
            self.assertNotIn(unused, context)
        before = impact.Impact(p).graph
        self.assertEqual(before.describe("id")["indirect_callers"], ["main"])
        model.write_text(model.read_text().replace("raw:usize", "raw:u8"))
        after = impact.Impact(Program.load(self.entry)).graph
        for target in ("explicit", "forward", "inferred"):
            key = "interfaces_sha256"
            self.assertEqual(before.describe(target)[key] != after.describe(target)[key], target == "explicit")

    def test_construct_match_and_scope_across_modules(self):
        (self.root / "model.slop").write_text("""pub type Option[T] = None | Some(T)
pub type Box[T] = {item:T}
""")
        (self.root / "lib.slop").write_text("""use model.{Option,Box}
pub fn put[T](x:T)->Option[Box[T]] = Some(Box(x))
""")
        p = self.load("""use model.{Option,Box}
use lib.{put}
fn shadow(None:usize)->usize = None
fn make()->Option[Box[usize]] = Some(Box(2))
fn empty()->Option[Box[usize]] = None
fn build()->Option[Box[usize]] = Some[Box[usize]](Box[usize](3))
fn absent()->Option[Box[usize]] = None[Box[usize]]()
fn read()->usize = match put(7) { Some(v) => v.item, None => 0 }
fn main()->usize = read()
""")
        self.assertEqual(p.callers("Some"), ("make", "build"))
        self.assertEqual(p.callers("Box"), ("make", "build"))
        self.assertEqual(p.callers("None"), ("empty", "absent"))
        self.assertEqual(p.callers("put"), ("read",))
        self.assertNotIn("Option", p.context("shadow"))
        context = p.context("read")
        for item in ("pub type Option[T]", "pub type Box[T]", "pub fn put[T]"):
            self.assertEqual(context.count(item), 1)
        self.assertNotIn("= Some(Box(x))", context)
        p.check("read", p.body("read"), p.revision("read"))
        report = impact.Impact(p).report("read", ["put(7)", "put[usize](9)"], indexed=True)
        self.assertEqual(report["after"]["calls"], ["put"])
        self.assertEqual(report["after"]["effects"], {"read": [], "main": []})

    def test_replay_all_specializations_unused_templates_and_effects(self):
        p = self.load("""pub fn id[T](x:T)->T = x
fn unused[T](x:T)->T = x
fn main()->usize = if id(true) then id[usize](5) else 0
""")
        session = impact.Impact(p)
        for hit in (False, True):
            report = session.report("id", ["x", "{ print_num(1)\n x }"], indexed=True)
            self.assertEqual(report["cache_hit"], hit)
            self.assertEqual(report["after"]["effects"], {"id": ["io"], "main": ["io"]})
        with self.assertRaisesRegex(ValueError, "declarations changed"):
            p.check("id", "x\nfn extra[T](x:T)->T = x")
        rebuilt = impact.benchmark(p)
        checked = recheck.benchmark(p)
        for result in (rebuilt, checked):
            self.assertEqual((result["functions"], result["clean_matches"], result["changed_c"]), (3, 3, 2))
        self.assertEqual([row["reused_definitions"] for row in rebuilt["rows"]], [1, 3, 2])
        self.assertEqual(checked["total_functions"], 3)
        self.assertEqual(self.entry.read_bytes(), p.data)

    def test_independent_edits_change_private_import_specializations(self):
        lib = self.root / "lib.slop"
        lib.write_text("""fn inner[T](x:T)->T = x
pub fn id[T](x:T)->T = inner(x)
pub fn zero()->usize = 0
""")
        (self.root / "alias.slop").symlink_to(lib)
        p = self.load("use lib.{id}\nuse alias.{zero}\nfn main()->usize = id(1)\n")
        revision = p.revision("main")
        with recheck.Session(p) as session:
            self.assertEqual(session.baseline.specializations, 2)
            for body, count in (("zero()", 0), ("if id(true) then id[usize](2) else 0", 4),
                                ("id[Bool](1)", None), ("id(3)", 2), ("0", 0)):
                with self.subTest(body=body):
                    if count is None:
                        with self.assertRaises(Diagnostic) as fresh:
                            p.check("main", body, revision)
                        with self.assertRaises(Diagnostic) as edit:
                            session.check("main", body, revision)
                        self.assertEqual(edit.exception.fields, fresh.exception.fields)
                        continue
                    reply = session.check("main", body, revision)
                    self.assertEqual(reply.output, p.check("main", body, revision))
                    self.assertEqual(reply.specializations, count)
                    self.assertEqual(reply.checked + reply.reused, count + 2)
            request = json.dumps(dict(name="main", revision=revision, replace=["1", "2"]))
            self.assertEqual(recheck.response(session, request)["specializations"], 2)
            lib.write_text(lib.read_text() + "// stale\n")
            self.assertEqual(recheck.response(session, request)["code"], "stale_context")
        self.assertEqual(self.entry.read_bytes(), p.data)

    def test_specialization_error_stays_in_the_dependency(self):
        lib = self.root / "lib.slop"
        lib.write_bytes(("// π\r\n" + "pub fn always[T](x:T)->T = ".ljust(200) + "true").encode())
        p = self.load("use lib.{always}\nfn main()->usize = if always(true) then 1 else 0")
        revision = p.revision("main")
        with recheck.Session(p) as session:
            for check in (p.check, session.check):
                with self.assertRaises(Diagnostic) as rejected:
                    check("main", "always[usize](1)", revision)
                fields = rejected.exception.fields
                self.assertEqual(fields["file"], str(lib))
                end = len(lib.read_bytes())
                self.assertEqual(fields["file_span"], [end - 4, end])
                self.assertNotIn("body", fields)
                self.assertNotIn("function", fields)
            self.assertEqual(session.check("main", "0", revision).output, p.check("main", "0", revision))

    def test_index_and_frame_metadata_fail_closed(self):
        p = self.load("fn id[T](x:T)->T = x\nfn main()->usize = id(1)")
        row = dict(file=str(self.entry), name="id", start=0, end=20, specialization="id[usize]",
                   c_start=0, c_end=1, effects=[])
        main = dict(file=str(self.entry), name="main", start=21, end=len(p.data),
                    c_start=2, c_end=3, effects=[])
        duplicate = dict(row, c_start=1, c_end=2)
        for rows in ([row, duplicate, main], [dict(row, specialization=[]), main],
                     [dict(row, specialization=""), main], [dict(row, name="unknown"), main],
                     [row, dict(main, specialization="main[usize]")], [row]):
            with patch("tools.impact.native", return_value=json.dumps(rows)), self.assertRaises(ValueError):
                impact.index(p, p.data, b"abc")
        for count in (-1, True, "1", None):
            with self.assertRaises(recheck.SessionError):
                recheck._header(json.dumps(dict(bytes=1, checked=2, reused=0, specializations=count)), 1)
        bad = recheck.Reply(b"x", reused=0, checked=2, session_ns=1, specializations=2)
        with patch("tools.recheck._exchange", return_value=bad), self.assertRaisesRegex(
                recheck.SessionError, "invalid native function counts"):
            with recheck.Session(p):
                self.fail("accepted inconsistent specialization counts")
