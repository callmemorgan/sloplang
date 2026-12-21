"""Check effect inference at native calls that provide or forward a callback."""

from itertools import product
import json
import random
import unittest

from bootstrap.sources import compiler_path
from bootstrap.test_callbacks import CallbackChecks
from bootstrap.test_compiler import ROOT


READERS = """type Get = fn()->usize !{io,clock}
fn nil()->usize = 0
fn tick()->usize = monotonic_ms()
fn say()->usize = { print_num(7)
  7 }
"""


class CallbackEffects(unittest.TestCase):
    compiler = [compiler_path()]
    setUp = CallbackChecks.setUp
    compile = CallbackChecks.compile
    generated = CallbackChecks.generated
    check = CallbackChecks.check

    def effects(self, source):
        return json.loads(self.generated(source, "--symbols", "--checked", "--json"))["effects"]

    def error(self, source, code="missing_effect"):
        result = self.compile(source, "--json")
        self.assertEqual((result.returncode, result.stdout), (1, b""))
        issue = json.loads(result.stderr)
        self.assertEqual(issue["code"], code, issue)
        return issue

    def test_generic_step_and_argument_costs(self):
        source = (ROOT / "examples/accumulate.slop").read_text()
        self.check(source, b"3\n5\n8\n")
        effects = self.effects(source)
        self.assertEqual(effects["sum"], [])
        for name in ("collect", "accumulate", "append"):
            self.assertEqual(effects[name], ["alloc", "state"])
        bad = source.replace("!{alloc,state} = accumulate(words", "!{alloc} = accumulate(words")
        issue = self.error(bad)
        self.assertEqual(issue["expected"], "state")
        self.assertEqual(issue["via"][-2:], ["append", "word_push"])
        self.generated(source, "--target", "wasm32-wasi")

    def test_standard_reader_uses_three_providers_of_one_type(self):
        source = """use std.io.{Reader,FileError,read,mapped}
fn run(path:Bytes,f:Reader)->Result[Bytes,FileError] = f(path)
fn identity(path:Bytes)->Result[Bytes,FileError] = Ok(path)
fn local()->Result[Bytes,FileError] !{} = run("sample",identity)
fn mapped_file()->Result[Bytes,FileError] !{fs,alloc} = run("sample",mapped)
fn regular()->Result[Bytes,FileError] = run("sample",read)
fn main()->Unit = match local() { Ok(value) => print_line(value), Err(e) => print_line(e.path) }
"""
        entry = self.work / "entry.slop"
        entry.write_text(source)
        flags = ("--file", entry, "--std-root", ROOT / "std")
        self.check("", b"sample\n", *flags)
        effects = json.loads(self.generated("", *flags, "--symbols", "--checked", "--json"))["effects"]
        self.assertEqual(effects["local"], [])
        self.assertEqual(effects["mapped_file"], ["fs", "alloc"])
        self.assertEqual(effects["regular"], ["io", "fs", "alloc", "state"])
        self.assertEqual(effects["run"], effects["regular"])

    def test_forwarded_permutation_and_implicit_receiver(self):
        source = READERS + """fn select(self:usize,a b:Get)->usize = a()+self
fn relay(self:usize,a b:Get)->usize = select(b,a)
fn main()->usize !{} = relay(0,tick,nil)
"""
        self.check(source, b"")
        self.assertEqual(self.effects(source)["relay"], ["io", "clock"])
        issue = self.error(source.replace("tick,nil", "nil,say"))
        self.assertEqual(issue["via"], ["main", "relay", "say", "print_num"])
        # A forwarded parameter has to fit every invocation of the helper.
        issue = self.error(source.replace("= select(b,a)", "!{} = select(b,a)"))
        self.assertEqual(issue["via"], ["relay", "select", "b"])

    def test_unused_argument_checked_and_evaluated(self):
        source = READERS + """fn ignore(x:usize,f:Get)->usize = x
fn main()->usize !{} = ignore(0,say)
"""
        self.check(source, b"")
        self.assertEqual(self.error(source.replace("0,say", "tick(),say"))["expected"], "clock")
        issue = self.error(source.replace("io,clock", "clock"), "callback_effect")
        self.assertEqual(issue["via"], ["say", "print_num"])
        # Blame the provider when its type forbids output even at an invoked site.
        self.error(source.replace("io,clock", "clock").replace("= x\n", "= f()\n"),
                   "callback_effect")

    def test_declared_rows_and_fixed_witness_are_preserved(self):
        source = READERS + """fn invoke(f:Get)->usize = f()
fn main()->usize !{} = invoke(nil)
"""
        for old, new, via in [
            ("= f()", "!{io,clock} = f()", ["main", "invoke"]),
            ("= 0", "!{io} = 0", ["main", "invoke", "nil"]),
            ("= f()", "= f()+say()", ["main", "invoke", "say", "print_num"]),
            ("= f()", "= f()+invoke(tick)", ["main", "invoke", "invoke", "tick", "monotonic_ms"]),
        ]:
            with self.subTest(new=new):
                self.assertEqual(self.error(source.replace(old, new))["via"], via)

    def test_calls_across_a_cycle_of_named_providers(self):
        source = READERS + """fn invoke(f:Get)->usize = f()
fn first()->usize = invoke(second)
fn second()->usize = if true then 0 else invoke(first)
fn main()->usize !{} = invoke(first)
"""
        self.check(source, b"")
        changed = source.replace("then 0", "then tick()")
        issue = self.error(changed)
        self.assertEqual(issue["via"],
                         ["main", "invoke", "first", "invoke", "second", "tick", "monotonic_ms"])

    def test_parallel_restriction_survives_pure_provider(self):
        source = READERS + """fn invoke(f:Get)->usize = f()
fn visit(n:usize,chunk:Bytes,offset:usize)->usize = invoke(nil)
fn main()->usize = sum_chunks("x",10,0,0,visit)
"""
        self.assertIn("parallel visitor", self.error(source, "compile")["message"])
        self.generated(source.replace("= invoke(nil)", "= nil()"))

    def test_recursive_graphs_against_concrete_provider_paths(self):
        # Independent oracle. At each hop choose to call one parameter or
        # recurse with the supplied tuple. Stop on a repeated concrete state.
        rng = random.Random(773)
        labels = ("io", "clock")
        effects = {"nil": set(), "say": {"io"}, "tick": {"clock"}}
        params = ("a", "b", "c")
        cases = list(product(effects, repeat=3))
        for _ in range(12):
            source = READERS
            graph = []
            for i in range(5):
                dest = rng.randrange(5)
                args = rng.choices((*params, *effects), weights=(4, 4, 4, 1, 1, 1), k=3)
                used = rng.choice((*params, "nil"))
                graph.append((dest, args, used))
                source += (f"fn hop{i}(n:usize,a b c:Get)->usize = if n==0 then {used}()"
                           f" else hop{dest}(n-1,{','.join(args)})\n")
            for j, args in enumerate(cases):
                source += f"fn probe{j}(n:usize)->usize = hop0(n,{','.join(args)})\n"
            actual = self.effects(source + "fn main()->usize = probe0(0)\n")
            for j, start in enumerate(cases):
                expected, seen = set(), set()
                node, providers = 0, start
                while (node, providers) not in seen:
                    seen.add((node, providers))
                    bindings = dict(zip(params, providers))
                    node, args, used = graph[node]
                    expected.update(effects[bindings.get(used, used)])
                    providers = tuple(bindings.get(x, x) for x in args)
                self.assertEqual(actual[f"probe{j}"], [x for x in labels if x in expected],
                                 (graph, start))
