"""Check each concrete body of a generic proof and identify failures by type."""

import json
import subprocess
import unittest

from bootstrap.test_file_input import build_c
from lab import contracts, focus_proof, test_focus_proof as focus
from lab.test_invariants import executable
from lab.test_option_contracts import BODY


EXAMPLES = focus.EXAMPLES / "contracts"
FIRST = EXAMPLES / "generic_first.slop"
NEXT = EXAMPLES / "successor.slop"
NARROW = "if x==65535 then 0 else x +% 1"
PHANTOM = """fn fits[T:Copy](x:usize)->usize
  requires x<=65536
  ensures out==x && out<=T.max
= x
fn f()->usize ensures out==65536 = fits[u32](65536)
"""
FORWARD = """fn keep[A:Copy,B:Copy](x:A,y:B)->A ensures out==x = x
fn forward[T:Copy](x:T)->T ensures out==x = keep(x,true)
fn f(x:usize)->usize ensures out==x = forward(forward(x))
"""
COPY = """fn copy[T:Copy](mut dst:T,src:T)->Unit !{state}
  ensures dst==src
= { dst=src }
fn f(x:usize)->usize !{state} ensures out==x = {
 let mut n=0
 copy(mut n,x)
 n
}
"""


class GenericContracts(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    query = focus.FocusProofTests.query
    check = focus.FocusProofTests.check

    def native(self, source, main):
        self.entry.write_text("\n".join(executable(source)) + "\n" + main)
        code = subprocess.check_output([focus.SLOPC, "--file", self.entry], timeout=10)
        exe = self.root / "generic"
        build_c(exe, code)
        return subprocess.check_output([exe], timeout=10)

    def test_generic_first_matches_the_design_and_covers_both_callers(self):
        source = FIRST.read_text()
        signature = "fn first[T:Copy](in xs:[T])->Option[T]"
        self.assertIn(signature + "\n  ensures out == (" + BODY + ")\n= " + BODY, source)
        self.assertIn(signature + "\n= " + BODY, (focus.EXAMPLES / "pipeline.slop").read_text())
        report = self.query("first", entry=FIRST)
        self.assertEqual((report["obligations"], report["calls"]), (10, 2))
        self.assertEqual(report["instances"], ["first[u16]", "first[u32]"])
        self.assertIn(b"proved first[u16], first[u32]", self.query("first", entry=FIRST, as_json=False))
        instances = [f for f in report["functions"] if "type_arguments" in f]
        self.assertEqual([f["type_arguments"] for f in instances], [{"T": "u16"}, {"T": "u32"}])
        self.assertTrue(all(f["guarantee"] == "contract" for f in report["functions"]))
        error = self.query("first", "--against", report["revision"], "--body", "Some(xs[0])",
                           entry=FIRST, expect=1)
        self.assertEqual((error["code"], error["function"], error["body"]),
                         ("out_of_bounds", "first[u16]", [5, 10]))
        self.assertEqual(error["inputs"]["xs"]["len"], 0)
        main = """fn main()->Unit = {
 let mut a=Vec[u16]()
 let mut b=Vec[u32]()
 match small(a) { None=>print_line("empty"),Some(n)=>print_num(n) }
 a.push(65535)
 b.push(4294967295)
 match small(a) { None=>(),Some(n)=>print_num(n) }
 match large(b) { None=>(),Some(n)=>print_num(n) }
}
"""
        self.assertEqual(self.native(source, main), b"empty\n65535\n4294967295\n")

    def test_a_sign_clause_counts_even_when_one_instance_is_unsigned(self):
        source = """fn copy[T:Copy](n:T)->T ensures out==n && (n<0 ==> out<0) = n
fn small(n:u8)->u8 ensures out==n = copy(n)
fn signed(n:i8)->i8 ensures out==n = copy(n)
"""
        self.entry.write_text(source)
        self.assertCountEqual(self.query("copy")["instances"], ["copy[u8]", "copy[i8]"])

    def test_the_same_edit_can_pass_one_instance_and_fail_another(self):
        source = NEXT.read_text()
        short = source.split("fn next32")[0]
        self.entry.write_text(short)
        single = self.query("next", "--body", NARROW)
        self.assertEqual(single["instances"], ["next[u16]"])
        both = self.query("next", entry=NEXT)
        self.assertEqual(both["instances"], ["next[u16]", "next[u32]"])
        bad = self.query("next", "--body", NARROW, entry=NEXT, expect=1)
        self.assertEqual((bad["code"], bad["function"]), ("postcondition", "next[u32]"))
        self.assertEqual((bad["inputs"], bad["outcome"]), ({"x": 65535}, {"out": 0}))
        driver = """fn main()->Unit = {
 print_num(next16(65535))
 print_num(next32(65535))
}
"""
        self.assertEqual(self.native(source, driver), b"0\n65536\n")
        self.assertEqual(self.native(source.replace("= x +% 1", "= " + NARROW), driver), b"0\n0\n")

    def test_no_unchecked_templates_or_self_certification(self):
        generic = FIRST.read_text().split("fn small")[0]
        self.check(generic, name="first", code="unused_generic")
        self.check(generic + "\nfn f()->usize ensures out==1 = 1", code="unused_generic")
        self.check("fn g[T](x:T)->T = x\nfn f()->usize ensures out==1 = g(1)", code="compile")
        error = self.check("fn g[T](x:T)->T ensures out==x = g(x)\n"
                           "fn f(x:usize)->usize ensures out==x = g(x)", code="recursive_call")
        self.assertEqual(error["function"], "g[usize]")
        stale = self.check(FIRST.read_text(), name="first")["revision"]
        self.entry.write_text(generic)
        self.assertEqual(self.query("first", "--against", stale, expect=1)["code"], "stale_context")
        # Proof contracts never silently enter the ordinary C backend.
        for p in (FIRST, NEXT):
            result = subprocess.run([focus.SLOPC, "--file", p], timeout=10, capture_output=True)
            self.assertEqual((result.returncode, result.stdout), (1, b""))

    def test_forwarded_multiple_parameters_and_one_body_per_specialization(self):
        info = self.check(FORWARD)
        self.assertEqual(info["calls"], 3)
        self.assertEqual([f["name"] for f in info["functions"]], ["keep[usize,Bool]", "forward[usize]", "f"])
        self.assertEqual(info["functions"][0]["type_arguments"], {"A": "usize", "B": "Bool"})
        weak = FORWARD.replace("ensures out==x = x", "ensures true = x")
        problem = self.check(weak, code="postcondition")
        self.assertEqual(problem["function"], "forward[usize]")
        self.assertEqual(problem["contract_calls"], ["keep[usize,Bool]"])
        self.assertEqual(problem["replay"]["status"], "not_reproduced")

    def test_mutation_effects_and_unwritten_state(self):
        result = self.check(COPY, name="copy")
        self.assertEqual(result["effects"], ["state"])
        self.assertEqual(result["instances"], ["copy[usize]"])
        self.assertEqual(self.query("copy", "--body", "()", expect=1)["code"], "postcondition")
        self.check(COPY.replace("!{state}", "!{}", 1), code="compile")
        self.check(COPY.replace("ensures dst==src", "requires true\n  ensures dst==src"))

    def test_imported_callee_max_uses_its_own_parameter_in_the_caller(self):
        helper = self.root / "lib.slop"
        helper.write_text("""pub fn up[T:Copy](x:T)->T
 requires x<T.max
 ensures out==x+1
= x+1
""")
        source = """use lib.{up}
fn f(x:u8)->u8 requires x<255 ensures out==x+1 = up(x)
"""
        self.check(source)
        failure = self.check(source.replace("requires x<255 ", ""), code="precondition")
        self.assertEqual((failure["callee"], failure["arguments"]), ("up[u8]", {"x": 255}))
        self.assertEqual(failure["contract_file"], str(helper))

    def test_independent_session_candidates_retain_coverage_and_diagnostics(self):
        frames = "\n".join(json.dumps({"body": x}) for x in (NARROW, "x +% 1"))
        out = subprocess.check_output([focus.LAUNCHER, "focus", "next", "--file", NEXT, "--prove", "--session"],
                                      input=frames.encode(), env=self.env, timeout=20)
        _, rejected, repaired = map(json.loads, out.splitlines())
        self.assertEqual(rejected["error"]["function"], "next[u32]")
        self.assertEqual(repaired["instances"], ["next[u16]", "next[u32]"])
        self.assertEqual((repaired["effects_before"], repaired["effect_changes"]), ([], []))

    def test_effect_changes_compare_concrete_names_not_discovery_order(self):
        self.entry.write_text(PHANTOM)
        changed = self.query("f", "--body", "fits[u64](65536)")
        self.assertEqual([(e["name"], e["before"], e["after"]) for e in changed["effect_changes"]],
                         [("fits[u32]", [], None), ("fits[u64]", None, [])])

    def test_native_type_failure_reports_the_instance_before_solving(self):
        self.entry.write_text("""fn id[T:Copy](v:T)->T ensures out==v = v
fn number(n:usize)->usize ensures out==n = id(n)
fn flag(b:Bool)->Bool ensures out==b = id(b)
""")
        args = ("id", "--body", "v+0")
        issue = self.query(*args, expect=1)
        self.assertEqual((issue["category"], issue["code"]), ("compile", "type_mismatch"))
        self.assertEqual((issue["instance"], issue["body"]), ("main.slop.id[Bool]", [2, 3]))
        self.assertIn(b"id[Bool]", self.query(*args, expect=1, as_json=False))
        self.assertEqual(self.query("id")["instances"], ["id[usize]", "id[Bool]"])

    def test_missing_or_ambiguous_specialization_data_fails_closed(self):
        data = focus_proof.native([focus.SLOPC, "--focus", "next", "--file", NEXT, "--json", "--proof-input"])
        instance = next(d for d in data["definitions"] if "template" in d)
        self.assertEqual(instance["substitution"], [["T", "u16", "u16"]])
        for invalid in ([], [["T"]], [["T", "u16", "u16"]] * 2):
            instance["substitution"] = invalid
            with self.assertRaisesRegex(ValueError, "specialization"):
                contracts.Program(data)
