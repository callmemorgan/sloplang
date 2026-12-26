"""Run the native editor with no Python, C compiler or other tools on PATH."""

import hashlib
import json
import os
import select
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from bootstrap.sources import compiler_path, compiler_source
from tools.focus import ROOT, Program

SLOPC = compiler_path()
LAUNCHER = ROOT / "slop"
REPLY = ROOT / "examples/reply.slop"


class NativeFocusTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="native focus "))).resolve()
        self.entry = self.work / "main.slop"
        self.env = {"SLOPC": str(SLOPC), "PATH": "/missing", "PYTHON": "/missing", "CC": "/missing"}

    def invoke(self, *args, data=b"", status=0, raw=False):
        result = subprocess.run([*([SLOPC] if raw else [LAUNCHER, "focus"]), *args], input=data,
                                cwd=self.work, capture_output=True, timeout=20, env=self.env, check=False)
        self.assertEqual(result.returncode, status, (args[:3], result.stderr[:800]))
        self.assertFalse(result.stdout if status else result.stderr)
        return result.stderr if status else result.stdout

    def query(self, *args, **kwargs):
        return json.loads(self.invoke(*args, "--json", **kwargs))

    def test_symbol_inventory_uses_original_spans_and_aggregates_callers(self):
        source = b"""pub type Choice = Empty | Full(usize)
type Sink = fn(usize)->usize !{}
fn apply(f:Sink,n:usize)->usize = f(n)
fn inc(n:usize)->usize !{} = n+1
fn same[T](x:T)->T = x
fn idle[T](x:T)->T = x
fn unwrap(c:Choice)->usize = match c { Empty => 0, Full(n) => n }
fn main()->Unit = {
  print_num(apply(inc,unwrap(Full(same(3)))))
  print_num(unwrap(same(Empty)))
}
"""
        self.entry.write_text("fn dummy()->Unit = ()\n")
        args = ("--symbols", "--file", self.entry, "--overlay-stdin")
        plain = self.query(*args, raw=True, data=source)
        self.assertEqual((plain["version"], plain["bytes"], plain["effects"]), (1, len(source), None))
        doc = self.query(*args, "--checked", raw=True, data=source)
        self.assertEqual(doc["symbols"], plain["symbols"])
        self.assertEqual(doc["effects"]["same"], [])
        self.assertEqual(doc["effects"]["main"], ["io"])
        self.assertNotIn("idle", doc["effects"])
        entries = {s["name"]: s for s in doc["symbols"]}
        for key in ("same", "apply", "Choice", "inc", "unwrap"):
            self.assertEqual(entries[key]["callers"], ["main"], key)
        self.assertTrue(entries["Choice"]["public"])
        for s in doc["symbols"]:
            self.assertLessEqual(s["header_end"], s["end"])
            self.assertIn(s["name"].encode(), source[s["start"]:s["header_end"]])
        self.assertEqual(self.entry.read_text(), "fn dummy()->Unit = ()\n")

    def test_symbol_mode_uses_a_separate_output_format(self):
        for flags in [("--index",), ("--focus", "demo"), ("--session",), ("--tree",),
                      ("--target", "native"), ("--cache-dir", "."), ("--symbols",), ("--callers",)]:
            self.assertIn(b"usage: slopc", self.invoke("--symbols", *flags, raw=True, status=2))
        for code in (b"fn demo()->Unit=()\nfn demo()->Unit=()", b"type X=A|B\ntype X=C|D"):
            self.assertIn("duplicate", self.query("--symbols", data=code, raw=True, status=1)["message"])
        self.assertEqual(self.query("--symbols", raw=True, data=b"fn draft()->Unit=unknown()")
                         ["symbols"][0]["name"], "draft")
        self.invoke("--symbols", "--checked", raw=True, data=b"fn main()->Unit=unknown()", status=1)

    def test_live_compiler_without_tools_or_stale_combined_file(self):
        clean = self.invoke("--compiler", raw=True, data=compiler_source().encode())
        for name in ("check_call", "collect_templates", "parse", "focus_edit"):
            result = self.query(name, "--compact")
            self.assertEqual(result["version"], 1)
            self.assertFalse(result["checked"])
            content = Path(result["file"]).read_bytes()
            lo, hi = result["declaration"]
            begin, end = result["body"]
            self.assertEqual(hi, end)
            self.assertTrue(result["context"].endswith(content[lo:hi].decode() + "\n"))
            self.assertEqual(self.invoke(name, "--body", "-", "--against", result["revision"],
                                         "--emit-c", data=content[begin:end]), clean)
        issue = self.query("check_call", "--replace", "ChildIndex(i+1)", "ByteOffset(i+1)", status=1)
        self.assertEqual((issue["code"], issue["function"], issue["expected"], issue["actual"]),
                         ("argument_type", "check_call", "ChildIndex", "ByteOffset"))
        self.assertEqual(Path(issue["file"]), ROOT / "compiler/check.slop")
        start, stop = issue["file_span"]
        self.assertEqual(Path(issue["file"]).read_bytes()[:start].count(b"\n")+1, issue["line"])
        self.assertEqual(stop-start, len("ByteOffset(i+1)"))

    def test_project_uses_live_files_and_stale_keys_detect_file_set_changes(self):
        src = self.work / "compiler"
        src.mkdir()
        (self.work / "build").mkdir()
        (self.work / "build/compiler.slop").write_text("broken combined file")
        (src / "tokenizer.slop").write_text(
            "type Token = Eof(usize)\nfn next_token(src:Bytes,i:usize)->Token = Eof(i)\n")
        (src / "parser.slop").write_text('fn parse(mut self:Parser)->Unit = finish(mark(),"file")\n')
        (src / "driver.slop").write_text('fn compile(mut self:Compiler)->Unit = write("ok")\n')
        args = "--project", self.work, "--focus", "compile"
        first = self.query(*args, "--checked", raw=True)
        self.assertEqual(first["file"], str(src / "driver.slop"))
        self.assertIsNone(first["instances"][0]["effects"])
        (src / "._driver.slop").write_bytes(b"\xff")
        (src / ".#driver.slop").symlink_to(src / "missing.slop")
        self.assertEqual(self.query(*args, "--checked", raw=True), first)
        extra = src / "extra.slop"
        extra.write_text('fn extra()->Unit = ()\n')
        command = *args, "--against", first["revision"], "--body", 'write("ok")'
        self.assertEqual(self.query(*command, raw=True, status=1)["code"], "stale_context")
        extra.unlink()
        self.assertTrue(self.query(*command, raw=True)["body_checked"])
        self.assertEqual(self.query(*args, raw=True)["revision"], first["revision"])
        (src / "parser.slop").rename(src / "lost.slop")
        self.assertEqual(self.query(*command, raw=True, status=1)["code"], "source_read")

    def test_views_match_reference_including_transitive_imports(self):
        for file, name in [(REPLY, "show"), (ROOT / "examples/first_line.slop", "first_line"),
                           (ROOT / "examples/generics.slop", "main"),
                           (ROOT / "examples/generics.slop", "map"),
                           (ROOT / "std/core.slop", "core_fold_ascii")]:
            with self.subTest(name=name):
                p = Program.load(file, compiler=SLOPC, root=ROOT)
                args = name, "--file", file, "--root", ROOT
                self.assertEqual(self.invoke(*args).decode(), p.context(name))
                self.assertEqual(self.invoke(*args, "--compact").decode(), p.context(name, compact=True))
                direct = p.callers(name)
                self.assertEqual(self.invoke(*args, "--callers").decode().splitlines(), list(direct))
                self.assertEqual(self.invoke(*args, "--with-callers").decode(), p.group_context([name, *direct]))
        self.assertEqual(self.invoke("core_fold_ascii", "--file", ROOT / "std/core.slop",
                                     "--replace", "c>=65", "c>=65", "--emit-c"),
                         (ROOT / "bootstrap/core.h").read_bytes())

    def test_equation_helpers_belong_to_the_view_only(self):
        entry = ROOT / "examples/contracts/pages.slop"
        p = Program.load(entry, compiler=SLOPC)
        for name in ("pages", "main"):
            args = name, "--file", entry
            view = self.query(*args)
            self.assertEqual(view["context"], p.context(name))
            self.assertEqual(view["context"], self.invoke(*args, "--compact").decode())
            self.assertIn("use offsets.{last_byte,page_of}", view["context"])
            self.assertIn("requires length>0", view["context"])
            self.assertIn("ensures out==offset/4096", view["context"])
            self.assertNotIn("= offset/4096", view["context"])
        self.assertEqual(self.invoke("pages", "--file", entry, "--with-callers").decode(),
                         p.group_context(["pages", "main"]))
        for name in ("last_byte", "page_of"):
            self.assertEqual(p.callers(name), ())
            self.assertEqual(self.invoke(name, "--file", entry, "--callers"), b"")
            self.assertEqual(self.query(name, "--file", entry, "--callers", "--transitive")["sites"], [])

    def test_follow_proof_interfaces_under_their_own_imports(self):
        leaves = self.work / "leaves.slop"
        leaves.write_text("""pub fn cap(n:u8)->Bool ensures out==(n<10) = n<10
pub fn unused(n:u8)->Bool ensures out==(n<12) = n<12
""")
        parent = self.work / "bounds.slop"
        parent.write_text("""use leaves.{cap,unused}
fn secret(n:u8)->Bool ensures out==(n<11) = n<11
pub fn inside(n:u8)->Bool ensures out==cap(n) = n<10
pub fn bound(n:u8)->Bool ensures out==(inside(n) && secret(n)) = n<10
""")
        self.entry.write_text("""use bounds.{bound,inside}
fn cap(n:u8)->Bool ensures out==(n<4) = n<4
fn secret(n:u8)->Bool ensures out==(n<3) = n<3
fn f(n:u8)->Bool ensures out==bound(n) = n<10
fn main()->Unit = ()
""")
        p = Program.load(self.entry, compiler=SLOPC)
        for name in ("f", "bound"):
            args = name, "--file", self.entry
            text = self.invoke(*args).decode()
            self.assertEqual(text, p.context(name))
            self.assertEqual(text, p.context(name, compact=True))
            self.assertIn("use leaves.{cap}\n", text)
            self.assertIn("use bounds.{bound}\n", text)
            self.assertIn("fn inside(", text)
            self.assertIn("out==(n<10)", text)
            for excluded in ("fn secret(", "n<3", "n<4", "unused", "n<11"):
                self.assertNotIn(excluded, text)
        before = self.query("f", "--file", self.entry)
        leaves.write_text(leaves.read_text().replace("n<10", "n<9"))
        self.assertIn("out==(n<9)", self.invoke("f", "--file", self.entry).decode())
        stale = self.query("f", "--file", self.entry, "--against", before["revision"], "--body", "n<9", status=1)
        self.assertEqual(stale["code"], "stale_context")

    def test_local_proof_calls_dont_escape_a_hidden_body(self):
        self.entry.write_text("""fn step(n:u8)->u8 requires n<255 ensures out==n+1 = n+1
fn fits(i n:usize)->Bool ensures out==(i<=n) = i<=n
fn enough(n:u8)->Bool ensures out==(n>0) = n>0
fn f(n:u8)->u8 requires n<255 ensures out==n = {
 ghost succ=step(n)
 prove enough(succ)
 let mut i=0
 while i<3 invariant fits(i,3) decreases 3-i { i=i+1 }
 n
}
fn main()->usize = if f(1)==1 then 0 else 1
""")
        args = "--file", self.entry
        p = Program.load(self.entry, compiler=SLOPC)
        f = self.invoke("f", *args).decode()
        main = self.invoke("main", *args).decode()
        self.assertEqual(f, p.context("f"))
        self.assertEqual(main, p.context("main"))
        entries = self.query("--symbols", *args, raw=True)["symbols"]
        for name in ("step", "fits", "enough"):
            self.assertEqual(f.count(f"fn {name}("), 1)
            self.assertNotIn(f"fn {name}(", main)
            self.assertEqual(self.invoke(name, *args, "--callers"), b"")
            self.assertEqual(next(s for s in entries if s["name"] == name)["callers"], [])

    def test_a_contract_shows_what_a_recursive_function_means(self):
        """Its body says that, unless an equation in ensures does."""
        self.entry.write_text("""fn step(a b:usize)->usize ensures out==a+b = a+b
fn ones(n:usize)->usize ensures out<=n decreases n = if n==0 then 0 else step(ones(n/2),n%2)
fn same(n:usize)->usize ensures out==n decreases n = if n==0 then 0 else same(n-1)+1
fn count(n:usize)->usize ensures out==ones(n) = n
fn copy(n:usize)->usize ensures out==same(n) = n
fn loose(n:usize)->usize = ones(n)
fn main()->usize = count(copy(1))
""")
        lines = self.entry.read_text().splitlines()
        p = Program.load(self.entry, compiler=SLOPC)
        for name, shown in (("count", [lines[1], lines[0].removesuffix(" = a+b"), lines[3]]),
                            ("copy", [lines[2].split(" = ")[0], lines[4]]),
                            ("loose", [lines[1].split(" = ")[0], lines[5]])):
            for flags in ((), ("--compact",)):
                text = self.invoke(name, "--file", self.entry, *flags).decode()
                self.assertEqual(text, p.context(name))
                self.assertEqual(text.splitlines(), shown)

    def test_cyclic_draft_contracts_and_logical_operators(self):
        self.entry.write_text("""fn decimal(x:u8)->u8 = x
fn other[T](x:T)->T = x
fn f(n:u8)->u8 requires g(n)>0 ensures decimal(out)==decimal(other(n)) = n
fn g(n:u8)->u8 ensures out==f(n) = n
fn main()->u8 = f(1)
""")
        p = Program.load(self.entry, compiler=SLOPC)
        for name in ("main", "f", "g"):
            text = self.invoke(name, "--file", self.entry).decode()
            self.assertEqual(text, p.context(name))
            self.assertEqual(text.count("fn f("), 1)
            self.assertEqual(text.count("fn g("), 1)
            self.assertNotIn("fn decimal(", text)
            self.assertNotIn("fn other", text)

    def test_copy_bound_is_not_a_reference_to_an_unrelated_record(self):
        self.entry.write_text("""type Copy = {value:usize}
fn id[T:Copy](x:T)->T = x
fn make(x:Copy)->Copy = id(x)
fn main()->usize = make(Copy(42)).value
""")
        program = Program.load(self.entry, compiler=SLOPC)
        for name in ("id", "make"):
            found = self.invoke(name, "--file", self.entry).decode()
            self.assertEqual(found, program.context(name))
            self.assertEqual("type Copy =" in found, name == "make")
        instance, = self.query("id", "--file", self.entry, "--checked")["instances"]
        self.assertEqual(instance["effects"], [])

    def test_scope_callback_labels_and_unknown_names(self):
        self.entry.write_text("""type Choice = A | B | Value(usize)
type Sink = fn(usize)->Unit !{io}
fn emit(n:usize)->Unit = print_num(n)
fn relay(self:usize,f:Sink)->Unit = f(self)
fn use_callback(self:usize)->Unit = relay(emit)
fn local(emit:Sink,A:usize)->Unit = relay(A,emit)
fn choose(v:Choice)->Choice = match v { A | B => B, Value(a) => Value(a) }
fn before()->Choice = { let A=A
 A }
fn after()->Choice = { for A in 0..2 { print_num(A) }
 A }
fn main()->Unit = broken()
""")
        p = Program.load(self.entry, compiler=SLOPC)
        for name in (*p.names(), "A", "B", "Value"):
            with self.subTest(name=name):
                args = name, "--file", self.entry
                self.assertEqual(self.invoke(*args, "--callers").decode().splitlines(), list(p.callers(name)))
                self.assertEqual(self.invoke(*args, "--with-callers").decode(),
                                 p.group_context([name, *p.callers(name)]))
        self.assertEqual(self.invoke("emit", "--file", self.entry, "--callers"), b"use_callback\n")
        self.assertEqual(self.invoke("A", "--file", self.entry, "--callers"), b"before\nafter\n")
        self.assertIn(b"? broken\n", self.invoke("main", "--file", self.entry))
        self.assertEqual(self.query("broken", "--file", self.entry, status=1)["code"], "unknown_function")
        issue = self.query("emit", "--file", self.entry, "--checked", status=1)
        self.assertEqual((issue["message"], issue["function"]), ("unknown function broken", "main"))

    def test_compact_maps_only_the_relevant_fields_and_variants(self):
        model = self.work / "model.slop"
        model.write_bytes(b"pub type Code=Ok | E1 | Offline | Busy | Denied | TimedOut | Pending | Withdrawn | E9 | E10 | E11\r\n"
                          b"pub type Data={first:usize,second:usize,third:usize,fourth:usize,fifth:usize,sixth:usize,total:usize,last:usize}\n")
        self.entry.write_text("""use model.{Data,Code}
fn parse(s:Data)->Code = if s.last>0 then Ok else E1
fn main()->Unit = ()
""")
        args = "parse", "--file", self.entry
        view = self.query(*args, "--compact")
        self.assertIn("cases omitted", view["context"])
        self.assertIn("fields omitted", view["context"])
        self.assertIn("last:usize", view["context"])
        self.assertEqual(view["revision"], self.query(*args)["revision"])
        self.assertEqual(view["context"], Program.load(self.entry, SLOPC).context("parse", compact=True))
        self.invoke(*args, "--body", "E9", "--against", view["revision"])
        model.write_bytes(model.read_bytes().replace(b"E9", b"EX"))
        self.assertEqual(view["context"], self.query(*args, "--compact")["context"])
        err = self.query(*args, "--replace", "s", "v", "--against", view["revision"], status=1)
        self.assertEqual(err["code"], "stale_context")
        self.assertNotIn("ranges", err)
        self.entry.write_text("use model.{Code}\nfn f(x:Code)->Code = match x { Ok => Ok }\nfn main()->Unit=()")
        self.assertIn(b"E11", self.invoke("f", "--file", self.entry, "--compact"))
        self.assertEqual(self.query("f", "--file", self.entry, "--checked", status=1)["code"], "missing_case")

    def test_facts_come_from_the_checked_program(self):
        overlap = ROOT / "examples/overlap.slop"
        result = self.query("count", "--file", overlap, "--checked")
        self.assertTrue(result["checked"])
        instance, = result["instances"]
        self.assertEqual((instance["result"], instance["effects"]), ("usize", []))
        binding, call = instance["bindings_and_calls"]
        self.assertEqual((binding["name"], binding["type"]), ("hits", "usize"))
        self.assertEqual((call["callee"], call["type"], call["implicit_self"]), ("starts_with", "Bool", True))
        offset = str(call["span"][0])
        point = self.query("count", "--file", overlap, "--at", offset)
        self.assertEqual(point["revision"], result["revision"])
        self.assertNotIn("context", point)
        self.assertEqual(point["instances"][0]["expression"], call)
        self.assertIn(b"implicit self", self.invoke("count", "--file", overlap, "--at", offset))
        self.assertEqual(self.query("count", "--file", overlap, "--at", "9999", status=1)["code"], "invalid_range")
        main = self.query("main", "--file", overlap, "--checked")
        self.assertEqual(main["instances"][0]["effects"], ["io"])
        self.assertFalse(main["instances"][0]["bindings_and_calls"][0]["implicit_self"])

    def test_callback_effects_at_calls_and_forwarded_bounds(self):
        path = ROOT / "examples/accumulate.slop"
        for name, provider, effects in [("sum", "add", []), ("collect", "append", ["alloc", "state"])]:
            with self.subTest(name=name):
                instance, = self.query(name, "--file", path, "--at", "0")["instances"]
                call = instance["expression"]
                self.assertEqual((instance["effects"], call["callee_effects"]), (effects, effects))
                self.assertEqual(call["callback_arguments"], [
                    {"parameter": "step", "provider": "accumulate.slop." + provider,
                     "forwarded": False, "invoked": True, "bound": ["alloc", "state"],
                     "effects": effects}])
        self.assertIn(b"callee effects []", self.invoke("sum", "--file", path, "--at", "1"))
        self.entry.write_text("""type Read = fn()->usize !{clock}
fn choose(x:usize,a b:Read)->usize = a()+x
fn relay(a b:Read)->usize = choose(0,b,a)
fn now()->usize = monotonic_ms()
fn nil()->usize = 0
fn main()->usize = choose(now(),nil,now)
""")
        relay, = self.query("relay", "--file", self.entry, "--checked")["instances"]
        call, = relay["bindings_and_calls"]
        self.assertEqual(call["callee_effects"], ["clock"])
        self.assertEqual([(arg["provider"], arg["invoked"], arg["forwarded"])
                          for arg in call["callback_arguments"]], [("b", True, True), ("a", False, True)])
        main, = self.query("main", "--file", self.entry, "--at", "0")["instances"]
        # Evaluating now() costs clock even though the callback now is ignored.
        self.assertEqual(main["effects"], ["clock"])
        self.assertEqual(main["expression"]["callee_effects"], [])

    def test_slice_bounds_and_lifetime_are_body_relative(self):
        path = ROOT / "examples/pipeline.slop"
        q = ("main", "--file", path)
        info = self.query(*q, "--at", "0")
        body = path.read_bytes()[slice(*info["body"])]
        expr = self.query(*q, "--at", str(body.index(b"..")))["instances"][0]["expression"]
        self.assertEqual((expr["kind"], expr["type"], expr["source"], expr["element_type"]),
                         ("slice", "view Vec[u32]", "xs", "u32"))
        self.assertEqual(body[slice(*expr["lower"])], b"1")
        self.assertEqual(body[slice(*expr["upper"])], b"xs.len")
        self.assertEqual(body[slice(*expr["span"])], b"xs[1..xs.len]")
        issue = self.query(*q, "--replace", "show(window)", "xs.push(2)", status=1)
        self.assertEqual((issue["code"], issue["owner"], issue["view"]), ("live_view", "xs", "window"))
        self.assertIn("body", issue)

    def test_filter_and_consumer_keep_source_spans_and_callback_effects(self):
        path = ROOT / "examples/stream.slop"
        src = path.read_bytes()
        q = ("at_least", "--file", path)
        a, b = self.query(*q, "--at", "0")["body"]
        body = src[a:b]
        stage = self.query(*q, "--at", str(body.index(b"filter")))["instances"][0]["expression"]
        self.assertEqual((stage["kind"], stage["type"], stage["consumer"]),
                         ("filter", "scoped Producer[u32]", "collect"))
        self.assertTrue(stage["piped"])
        self.assertEqual(body[slice(*stage["span"])], b"xs |> filter(|x| x>=limit)")
        info = self.query(*q, "--at", str(body.index(b"collect")))["instances"][0]["expression"]
        self.assertEqual(info["type"], "Vec[u32]")
        self.assertIn("alloc", info["callee_effects"])
        provider, = info["callback_arguments"]
        self.assertEqual(provider["captures"], [{"name": "limit", "type": "u32"}])
        self.assertEqual(provider["effects"], [])
        self.assertTrue(provider["invoked"])
        self.assertNotIn(b"0S_filter", self.invoke(*q, "--checked", "--json"))

    def test_case_preview_rechecks_copy_on_forward_references(self):
        source = """type Reply = Ok | Empty
type Hidden = {raw:Buffer}
type Slot[T:Copy] = {value:T}
type Record = {reply:Slot[Reply]}
fn show(r:Reply)->usize = match r { Ok=>1,Empty=>0 }
fn main()->Unit = print_num(show(Ok))
"""
        self.entry.write_text(source)
        args = ("Reply", "--file", self.entry, "--add-case")
        issue = self.query(*args, "Full(Hidden)", "--bind", "v", "--arm", "0", status=1)
        self.assertEqual((issue["code"], issue["actual"]), ("copy_bound", "main.slop.Reply"))
        change = self.query(*args, "Full(usize)", "--bind", "v", "--arm", "v")
        self.assertEqual([e["text"] for e in change["edits"]], [" | Full(usize)", ", Full(v) => v"])
        self.assertEqual(self.entry.read_text(), source)

    def test_filter_case_preview_compares_the_unexpanded_tree(self):
        from bootstrap.test_streams import PREVIEW

        self.entry.write_text(PREVIEW)
        q = ("Reply", "--file", self.entry)
        match, = self.query(*q, "--matches")["matches"]
        self.assertEqual((match["function"], match["site"]), ("main", 1))
        data = self.query(*q, "--add-case", "Pause", "--arm", "false")
        self.assertEqual([e["text"] for e in data["edits"]], [" | Pause", ", Pause => false"])
        self.assertEqual(self.entry.read_text(), PREVIEW)

    def test_row_errors_keep_the_cause_and_both_callback_bounds(self):
        path = ROOT / "examples/row_error.slop"
        row, = self.query("sum_even", "--file", path, "--checked")["instances"]
        expected = "Result[u32,std/stream.slop.RowError[std/arithmetic.slop.Overflow]]"
        self.assertEqual((row["result"], row["effects"]), (expected, []))
        call = row["bindings_and_calls"][-1]
        self.assertEqual((call["type"], call["callee_effects"]), (expected, []))
        self.assertTrue(call["piped"])
        args = call["callback_arguments"]
        self.assertEqual([(p["parameter"], p["effects"]) for p in args], [("keep", []), ("step", [])])
        for arg in args:
            self.assertEqual(arg["bound"], ["io", "alloc", "state"])

    def test_match_operand_preview_matches_a_clean_build_and_preserves_effects(self):
        entry = ROOT / "examples/adjust.slop"
        original = entry.read_bytes()
        target = ("adjust", "--file", entry)
        before = self.query(*target)
        replacement = b"(match reading { None => 0, Some(n) => n }) +? bias"
        generated = self.invoke(*target, "--against", before["revision"], "--body", replacement.decode(), "--emit-c")
        start, end = before["body"]
        self.entry.write_bytes(original[:start] + replacement + original[end:])
        self.assertEqual(generated, self.invoke("--file", self.entry, raw=True))
        view, = self.query("adjust", "--file", self.entry, "--at", "1")["instances"]
        expr = view["expression"]
        self.assertEqual((view["effects"], expr["kind"], expr["type"]), ([], "match", "i16"))
        self.assertEqual(replacement[slice(*expr["span"])], b"match reading { None => 0, Some(n) => n }")
        self.assertEqual(entry.read_bytes(), original)

    def test_arithmetic_reports_operand_width_and_result_before_error_mapping(self):
        path = ROOT / "examples/sum_even.slop"
        start, end = self.query("sum_even", "--file", path, "--at", "0")["body"]
        body = path.read_bytes()[start:end]
        for offset in (body.index(b"+?"), body.index(b"+?") + 1):
            data = self.query("sum_even", "--file", path, "--at", str(offset))
            expr = data["instances"][0]["expression"]
            self.assertEqual((expr["kind"], expr["operator"], expr["operand_type"]), ("binary", "+?", "u32"))
            self.assertEqual(expr["type"], "Result[u32,std/arithmetic.slop.Overflow]")
            self.assertEqual(body[slice(*expr["span"])], b"sum +? x")
            self.assertEqual(data["instances"][0]["result"], "Result[u32,sum_even.slop.At]")

    def test_lambda_source_slots_effects_and_capture_types(self):
        path = ROOT / "examples/threshold.slop"
        source = path.read_bytes()
        info = self.query("slow", "--file", path, "--at", "8")
        start, end = info["body"]
        body = source[start:end]
        pick, step = info["instances"][0]["expression"]["callback_arguments"]
        self.assertEqual((pick["provider"], pick["effects"], step["captures"]), ("lambda", [], []))
        self.assertEqual(pick["captures"], [{"name": "minimum", "type": "usize"}])
        for target, kind in [(b"|r|", "lambda"), (b"server", "call"), (b"|total", "lambda")]:
            data = self.query("slow", "--file", path, "--at", str(body.index(target)))
            expr = data["instances"][0]["expression"]
            self.assertEqual(expr["kind"], kind)
            self.assertTrue(body[slice(*expr["span"])].startswith(target))
        self.assertEqual(self.invoke("server", "--file", path, "--callers"), b"slow\n")
        symbols = json.loads(self.invoke("--symbols", "--checked", "--file", path, "--json", raw=True))
        self.assertNotIn("lambda", symbols["effects"])
        self.assertFalse(any(k.startswith("0L") for k in symbols["effects"]))

    def test_lambda_match_case_preview_and_parameter_scope(self):
        self.entry.write_text("""type Reply = Start | Stop
type Ord = fn(Reply)->usize !{}
fn run(x:Reply,f:Ord)->usize = f(x)
fn main()->Unit = {
 let n=4
 print_num(run(Start,|answer| match answer { Start=>n,Stop=>0 }))
}
""")
        q = ("Reply", "--file", self.entry)
        match, = self.query(*q, "--matches")["matches"]
        self.assertEqual((match["function"], match["site"]), ("main", 1))
        change = self.query(*q, "--add-case", "Pause", "--arm", "3")
        self.assertEqual([e["text"] for e in change["edits"]], [" | Pause", ", Pause => 3"])
        self.assertEqual(self.entry.read_text().count("Pause"), 0)
        self.entry.write_text("""type Hidden = Foo | Bar
type Step = fn(usize)->usize !{}
fn apply(f:Step)->usize = f(3)
fn main()->usize = apply(|Foo| Foo+2)
""")
        context = self.invoke("main", "--file", self.entry).decode()
        self.assertNotIn("Hidden", context)
        self.assertEqual(context, Program.load(self.entry, compiler=SLOPC).context("main"))

    def test_pipeline_call_context_spans_and_forwarding(self):
        report = ROOT / "examples/report.slop"
        query = "sum", "--file", report
        program = Program.load(report, compiler=SLOPC)
        self.assertEqual(self.invoke(*query).decode(), program.context("sum"))
        self.assertEqual(self.invoke("duration", "--file", report, "--callers"),
                         b"sum\ndurations\nreport\n")
        facts = self.query(*query, "--at", "8")
        call = facts["instances"][0]["expression"]
        self.assertTrue(call["piped"])
        self.assertEqual(call["callee_effects"], [])
        self.assertEqual([arg["parameter"] for arg in call["callback_arguments"]], ["pick", "step"])
        original = "rows |> try_fold(duration,0,add)"
        self.assertEqual(call["span"], [0, len(original)])
        self.assertIn(b"first argument from pipe", self.invoke(*query, "--at", "8"))
        left = self.query(*query, "--at", "0")["instances"][0]["expression"]
        self.assertEqual(left["span"], [0, 4])
        direct = "try_fold(rows,duration,0,add)"
        self.assertEqual(self.invoke(*query, "--body", original, "--emit-c"),
                         self.invoke(*query, "--body", direct, "--emit-c"))
        bad = self.query(*query, "--body", original.replace("0", "false"), status=1)
        self.assertIn("body", bad)

    def test_imported_opaque_record_shows_the_interface_only(self):
        from bootstrap.test_private_records import CLIENT, OPAQUE

        api = self.work / "api.slop"
        api.write_text(OPAQUE)
        self.entry.write_text(CLIENT + "fn main()->Unit = { let mut s=open[usize]()\n insert(mut s,1) }\n")
        program = Program.load(self.entry, compiler=SLOPC)
        for compact in (False, True):
            flags = ["--compact"] if compact else []
            shown = self.invoke("main", "--file", self.entry, *flags).decode()
            self.assertEqual(shown, program.context("main", compact=compact))
            self.assertIn("pub type Store[T] = opaque {...}", shown)
            self.assertNotIn("root:Root", shown)
        self.assertIn(b"root:Root", self.invoke("read", "--file", api))

    def test_per_specialization_and_unchecked_templates(self):
        self.entry.write_text("""fn keep[T](x:T)->T = x
fn never[T](x:T)->T = x+true
fn main()->Unit = {
 print_num(keep(1))
 print_line(keep("str"))
}
""")
        both = self.query("keep", "--file", self.entry, "--at", "0")
        self.assertEqual({(i["result"], i["expression"]["type"]) for i in both["instances"]},
                         {("usize", "usize"), ("Bytes", "Bytes")})
        self.assertEqual(self.query("never", "--file", self.entry, "--checked")["instances"], [])
        self.assertIn(b"No checked instance", self.invoke("never", "--file", self.entry, "--at", "0"))
        self.assertTrue(self.query("keep", "--file", self.entry, "--body", "x")["body_checked"])
        self.assertFalse(self.query("never", "--file", self.entry, "--body", "x+false")["body_checked"])
        self.assertIn(b"parsed only", self.invoke("never", "--file", self.entry, "--body", "x+false"))
        source = ROOT / "examples/generics.slop"
        item, = self.query("map", "--root", ROOT, "--file", source, "--checked")["instances"]
        self.assertEqual(item["result"], "std/option.slop.Option[Bytes]")
        self.assertIn("Transform[", item["bindings_and_calls"][0]["callback"])
        error = self.query("map", "--file", source, "--root", ROOT, "--body", "None", status=1)
        self.assertEqual(error["code"], "not_editable")

    def test_unique_ambiguous_and_utf8_range_edits(self):
        source = 'pub // é\r\nfn main()->Unit = (print_line("🦕 aaaaaaaaaaaa"))\r\n'
        self.entry.write_bytes(source.encode())
        args = "main", "--file", self.entry
        info = self.query(*args)
        start, end = info["body"]
        body = source.encode()[start:end]
        self.assertEqual(body, '(print_line("🦕 aaaaaaaaaaaa"))'.encode())
        self.assertEqual(info["declaration"][0], 0)
        ambiguity = self.query(*args, "--replace", "aa", "x", status=1)
        offset = body.index(b"aa")
        self.assertEqual(ambiguity["ranges"], [[offset+i, offset+i+2] for i in range(8)])
        self.assertTrue(ambiguity["more"])
        self.assertEqual(ambiguity["revision"], info["revision"])
        request = (*args, "--range", str(offset), str(offset+2), "é")
        self.assertEqual(self.query(*request, status=1)["code"], "revision_required")
        against = "--against", info["revision"]
        self.assertEqual(self.invoke(*request, *against, "--emit-c"),
                         self.invoke("--file", self.entry, "--overlay-stdin", raw=True,
                                     data=source.replace("aa", "é", 1).encode()))
        split = body.index("🦕".encode())+1
        for lo, hi in ((-1, 0), (split, split), (1, split), (2, 1), (0, end), (0, 2**65)):
            with self.subTest(lo=lo, hi=hi):
                err = self.query(*args, "--range", str(lo), str(hi), "", *against, status=1)
                self.assertEqual(err["code"], "invalid_range")
        self.assertEqual(self.entry.read_bytes(), source.encode())

    def test_patch_protocol_escapes_and_invalid_input(self):
        source = 'fn main()->Unit = print_line("🦕 \\"hello\\"")\n'
        self.entry.write_text(source)
        args = "main", "--file", self.entry
        old = '🦕 \\"hello\\"'
        new = '☀ / \\"a\\"'
        self.assertEqual(self.invoke(*args, "--patch", "--emit-c", data=json.dumps([old, new]).encode()),
                         self.invoke("--file", self.entry, "--overlay-stdin", raw=True,
                                     data=source.replace(old, new).encode()))
        self.assertEqual(self.invoke(*args, "--patch", data=b' [ "hello" , "x\\/y" ] \r\n'), b"checked main\n")
        for case in (b"", b"{}", b'["x","y"]extra', b'["x",0]', b'["x","y",3]', b'["x"]',
                     b'["x","\\q"]', b'["\xff","x"]', b'["x","\n"]', b'["x","\\u12"]',
                     b'["x","\\udc00"]', b'["x","\\ud800"]', b'["x","\\ud800\\u0041"]'):
            with self.subTest(case=case):
                self.assertEqual(self.query(*args, "--patch", status=1, data=case)["code"], "invalid_patch")
        self.assertEqual(self.entry.read_text(), source)

    def test_sibling_interface_and_import_boundary(self):
        self.entry.write_text("fn a()->usize = 1 fn main()->usize = a()")
        for body in ("2 fn extra()->Unit = ()", "2 //", "2 fn main()->usize = 3 //", "requires false = 2",
                     "2 use missing.{name}"):
            with self.subTest(body=body):
                issue = self.query("a", "--file", self.entry, "--body", body, "--emit-c", status=1)
                self.assertIn(issue["category"], ("focus", "syntax"))
                self.assertNotEqual(issue["code"], "module_not_found")
        self.entry.write_text("fn a(b:Bool)->Bool = b\r\nfn main()->Unit = print_num(a(1))")
        err = self.query("a", "--file", self.entry, "--body", "-", data=b"false", status=1)
        self.assertEqual((err["function"], err["line"]), ("main", 2))
        self.assertNotIn("body", err)

    def test_replacement_diagnostic_keeps_original_and_bytes(self):
        for gap in ("", "\r\n"):
            self.entry.write_bytes(f"// π\r\nfn f()->Unit=(){gap}fn main()->Unit=f()".encode())
            for body in ('print_line("🐉"', "{\r\n ()", '("done"'):
                issue = self.query("f", "--file", self.entry, "--body", body, status=1)
                offset = len(body.encode())
                self.assertEqual(issue["body"], [offset, offset])
                self.assertEqual(issue["line"], 2+body.count("\n"))
                self.assertEqual(issue["function"], "f")
                self.assertEqual(issue["original"]["start"], issue["end"]+len(gap))
        self.assertEqual(self.query("letter", "--body", 'contains("abc",true)', status=1)["body"], [15, 19])

    def test_revision_binds_compiler_function_root_and_file(self):
        self.entry.write_text("fn a()->usize = 1\nfn main()->usize = a()")
        args = "a", "--file", self.entry
        revision = self.query(*args)["revision"]
        self.assertEqual(self.query(*args, "--root", self.work)["revision"], revision)
        copy = self.work / "other.slop"
        copy.write_bytes(self.entry.read_bytes())
        for target in (("main", "--file", self.entry), ("a", "--file", copy),
                       (*args, "--root", self.work.parent), (*args, "--target", "wasm32-wasi")):
            with self.subTest(target=target):
                issue = self.query(*target, "--against", revision, "--body", "0", status=1)
                self.assertEqual(issue["code"], "stale_context")
        binary = self.work / "compiler"
        shutil.copy(SLOPC, binary)
        self.env["SLOPC"] = str(binary)
        self.assertEqual(self.query(*args)["revision"], revision)
        with binary.open("ab") as stream:
            stream.write(b"binary changed")
        err = self.query(*args, "--against", revision, "--body", "0", status=1)
        self.assertEqual(err["code"], "stale_context")

    def test_import_aliases_and_root_boundaries(self):
        # Swap two edges after both destination files are already reachable.
        for name in ("left", "right"):
            (self.work / f"{name}.slop").write_text(
                f"pub fn {name}()->Unit=()\npub fn a()->Unit=()\npub fn b()->Unit=()\n")
        for n, dest in enumerate(("left", "right")):
            (self.work / f"alias{n}.slop").symlink_to(dest+".slop")
        self.entry.write_text("use left.{left}\nuse right.{right}\nuse alias0.{a}\nuse alias1.{b}\nfn main()->usize = 1")
        args = "main", "--file", self.entry
        first = self.query(*args, "--checked")["revision"]
        for n, dest in enumerate(("right", "left")):
            link = self.work / f"alias{n}.slop"
            link.unlink()
            link.symlink_to(dest+".slop")
        self.assertNotEqual(self.query(*args, "--checked")["revision"], first)
        err = self.query(*args, "--against", first, "--body", "0", status=1)
        self.assertEqual(err["code"], "stale_context")
        self.entry.write_text("use link.{X}\nfn main()->Unit = ()")
        (self.work / "link.slop").symlink_to(REPLY)
        self.assertEqual(self.query(*args, status=1)["code"], "module_outside_root")

    def test_dependency_changed_while_waiting_for_a_body(self):
        dep = self.work / "lib.slop"
        dep.write_text("pub fn n()->usize = 1")
        self.entry.write_text("use lib.{n}\nfn main()->usize = n()")
        args = "main", "--file", self.entry, "--json"
        revision = json.loads(self.invoke(*args))["revision"]
        # A full pipe is writable only after Focus starts reading the edit.
        # This puts the change after its initial revision check without a sleep.
        reader, writer = os.pipe()
        with os.fdopen(reader, "rb") as incoming, os.fdopen(writer, "wb", buffering=0) as outgoing:
            os.set_blocking(writer, False)
            with self.assertRaises(BlockingIOError):
                while True:
                    os.write(writer, b" " * 4096)
            with subprocess.Popen([LAUNCHER, "focus", *args, "--against", revision, "--body", "-"],
                                  stdin=incoming, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  env=self.env, cwd=self.work) as proc:
                try:
                    self.assertTrue(select.select([], [writer], [], 20)[1], "body request never arrived")
                    dep.write_text("pub fn n()->usize = 2")
                    self.assertEqual(outgoing.write(b"n()"), 3)
                    outgoing.close()
                    stdout, stderr = proc.communicate(timeout=20)
                finally:
                    if proc.poll() is None:
                        proc.kill()
                self.assertEqual((proc.returncode, stdout), (1, b""))
                self.assertEqual(json.loads(stderr)["code"], "stale_context")

    def test_unknown_imports_worker_signatures_and_module_errors(self):
        args = "main", "--file", self.entry
        (self.work / "lib.slop").write_text("pub fn run()->usize=2\nfn secret()->usize=0")
        (self.work / "other.slop").write_text("use lib.{run}\npub fn valid()->usize=run()")
        self.entry.write_text("use lib.{secret}\nuse other.{run}\nfn main()->usize=secret()+run()")
        self.assertEqual(self.invoke(*args), b"? run\n? secret\nfn main()->usize=secret()+run()\n")
        self.assertEqual(self.query(*args, "--checked", status=1)["category"], "compile")
        self.entry.write_text("""fn count(x:usize,b:Bytes,i:usize)->usize = b.len
fn main()->usize = sum_chunks("ab",10,2,0,count)
""")
        view = self.invoke(*args, "--checked")
        self.assertEqual(view.decode(), Program.load(self.entry, SLOPC).context("main"))
        self.assertIn(b"sum_chunks(Bytes,u8,usize,", view)
        # Native queries always go through the real module loader.
        source = b"use lib.{run}\nfn main()->usize=run()"
        self.entry.write_bytes(b"fn first()->Unit=()\n" + source)
        self.assertEqual(self.query(*args, status=1)["code"], "use_order")
        issue = self.query("--focus", "main", raw=True, data=source, status=1)
        self.assertEqual(issue["code"], "use_requires_file")

    def test_import_sort_compares_path_components(self):
        (self.work / "model").mkdir()
        (self.work / "model.slop").write_text("pub fn a()->usize=1")
        (self.work / "model/sub.slop").write_text("pub fn b()->usize=2")
        self.entry.write_text("use model.{a}\nuse model.sub.{b}\nfn main()->usize=a()+b()")
        text = self.invoke("main", "--file", self.entry, "--checked").decode()
        self.assertTrue(text.startswith("// model/sub.slop\n"))
        self.assertEqual(text, Program.load(self.entry, SLOPC).context("main"))

    def test_matches_report_all_affected_sites_across_files_without_emitting(self):
        model = self.work / "model.slop"
        model.write_bytes(b"pub type Reply=Ok | Pending | Busy\r\n")
        other = self.work / "other.slop"
        other.write_text("type Reply=Ok | Pending\npub fn private_check(r:usize)->Unit=()\n"
                         "fn other(x:Reply)->Unit=match x { Ok | Pending => () }")
        lib = self.work / "lib.slop"
        lib.write_bytes(b"use model.{Reply}\r\npub fn show(x:Reply)->Unit=match x { Ok | Busy | Pending => () }\r\n")
        self.entry.write_text("""use model.{Reply}
use lib.{show}
use other.{private_check}
fn nested(x:Reply)->Unit=match x {
 Ok => match x { Pending => (), Ok | Busy => () }, Pending | Busy => show(x)
}
fn main()->Unit = nested(Ok)
""")
        args = "Reply", "--file", self.entry, "--matches"
        rows = self.query(*args)["matches"]
        self.assertEqual(len(rows), 3)
        self.assertEqual({row["function"] for row in rows}, {"main.slop.nested", "lib.slop.show"})
        for row in rows:
            start, end = row["file_span"]
            expression = Path(row["file"]).read_bytes()[start:end]
            self.assertTrue(expression.startswith(b"match x"))
            self.assertEqual(row["missing"], [])
            if Path(row["file"]) == lib:
                self.assertEqual((row["line"], row["column"]), (2, 28))
        model.write_bytes(model.read_bytes().replace(b"Busy", b"Busy | Cancelled | TimedOut"))
        issue = self.query(*args, status=1)
        self.assertEqual(issue["code"], "missing_case")
        self.assertEqual([r["missing"] for r in issue["matches"]], [["Cancelled", "TimedOut"]]*3)
        self.assertEqual(self.invoke(*args, status=1).count(b"missing Cancelled, TimedOut"), 3)
        self.invoke(*args, "--emit-c", status=2)
        self.invoke(*args, "--body", "()", status=2)
        plain = self.query("--file", self.entry, raw=True, status=1)
        self.assertEqual(plain["code"], "missing_case")
        self.assertNotIn("matches", plain)
        self.assertEqual(self.query("main", "--file", self.entry, "--body", "()", "--emit-c",
                                    status=1)["code"], "missing_case")

    def test_matches_use_generics_and_report_independent_errors(self):
        args = "--file", self.entry, "--matches"
        code = """type Pick[T] = Some(T) | None
fn take[T](x:Pick[T],fallback:T)->T = match x { Some(v) => v, None => fallback }
fn never[T](x:Pick[T])->T = match x { Some(v) => v }
fn message(x:Result[usize,Bytes])->Unit = match x { Ok(n) => print_num(n), Err(e) => print_line(e) }
fn main()->Unit = {
 print_num(take(Some(0),1))
 print_line(take(Some("hi"),""))
}
"""
        self.entry.write_text(code)
        rows = self.query("Pick", *args)["matches"]
        self.assertEqual({r["type"] for r in rows}, {"main.slop.Pick[usize]", "main.slop.Pick[Bytes]"})
        self.assertEqual(len({tuple(r["file_span"]) for r in rows}), 1)
        self.assertEqual(self.query("Result", *args)["matches"][0]["type"], "Result[usize,Bytes]")
        self.assertEqual(self.query("take", *args, status=1)["code"], "not_union")
        self.entry.write_text(code.replace(" | None", " | None | Gone"))
        self.assertEqual([m["missing"] for m in self.query("Pick", *args, status=1)["matches"]], [["Gone"]]*2)
        other = self.query("Result", *args, status=1)
        self.assertEqual(other["code"], "missing_case")
        self.assertNotIn("matches", other)
        self.entry.write_text(code.replace(", Err(e) => print_line(e)", ""))
        self.assertEqual(self.query("Result", *args, status=1)["matches"][0]["missing"], ["Err"])
        self.entry.write_text(code.replace("None => fallback", "Some(q) => q"))
        self.assertEqual(self.query("Pick", *args, status=1)["message"], "duplicate match arm")

    def test_new_compiler_syntax_kind_reports_every_missing_arm_before_emission(self):
        current = self.query("NodeKind", "--matches")["matches"]
        sites = {row["function"] for row in current}
        self.assertTrue({"check_as", "write_expr", "kind_name"} <= sites)
        self.assertTrue(all(not row["missing"] and Path(row["file"]).parent == ROOT / "compiler"
                            for row in current))
        source = compiler_source().encode()
        self.assertEqual(source.count(b"type NodeKind ="), 1)
        candidate = source.replace(b"type NodeKind =", b"type NodeKind = KFuture |")
        issue = self.query("--compiler", "--focus", "NodeKind", "--matches",
                           raw=True, data=candidate, status=1)
        self.assertEqual(issue["code"], "missing_case")
        self.assertCountEqual((r["function"] for r in issue["matches"]), (r["function"] for r in current))
        self.assertTrue(all(r["missing"] == ["KFuture"] for r in issue["matches"]))
        # The ordinary compiler must still reject at the first missing arm.
        error = self.query("--compiler", raw=True, data=candidate, status=1)
        self.assertEqual((error["code"], error["missing"]), ("missing_case", "KFuture"))
        self.assertNotIn("matches", error)

    def test_stdin_revisions_have_independent_digest_vectors(self):
        # Frame the raw bytes independently, including the compiler image. The
        # last block of a digest gets every possible length.
        self.env["SLOP_FOCUS_EXE"] = str(SLOPC)
        compiler = SLOPC.read_bytes()
        for n in (*range(66), 4096):
            code = b"fn main()->Unit = () //" + b"x"*n
            digest = hashlib.blake2s(b"slop-focus-v1\n")
            for item in (compiler, b"program", b"native", b"main", b"", b"0", code):
                digest.update(f"{len(item)}:".encode()+item)
            info = self.query("--focus", "main", raw=True, data=code)
            self.assertEqual(info["revision"], digest.hexdigest())
            self.assertEqual(info["context"], "fn main()->Unit = ()\n")

    def test_no_mixing_modes_or_reading_stdin_twice(self):
        for options in (("--session",), ("--tree",), ("--index",), ("--spans",),
                        ("--callers", "--with-callers"), ("--callers", "--compact"),
                        ("--at", "0", "--body", "0"), ("--emit-c",), ("--against", "stale"),
                        ("--replace", "a"), ("--patch",), ("--body", "-"), ("--checked", "--checked")):
            with self.subTest(options=options):
                err = self.invoke("--focus", "main", *options, raw=True, status=2)
                self.assertIn(b"usage:", err)
        for flag in ("--callers", "--patch", "--emit-c", "--compact", "--checked"):
            self.invoke(flag, raw=True, status=2)
