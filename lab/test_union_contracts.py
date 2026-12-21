"""Contracts for finite user-defined tagged unions and active payloads."""

from itertools import permutations
import subprocess
import unittest

from bootstrap.test_file_input import build_c
from lab import contracts, focus_proof, test_focus_proof as focus
from lab.test_invariants import executable


READING = focus.EXAMPLES / "contracts/reading.slop"
SIGNAL = "type Signal = Waiting | Offline | Level(i16)\n"
SPEC = "match x { Waiting | Offline=>out==0, Level(n)=>out==n }"


class UnionContracts(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    query = focus.FocusProofTests.query
    check = focus.FocusProofTests.check

    def export(self, source):
        self.entry.write_text(source)
        return focus_proof.native([focus.SLOPC, "--focus", "f", "--file", self.entry,
                                   "--json", "--proof-input"])

    def test_threshold_counterexample_and_callee_replay(self):
        proof = self.query("alert", entry=READING)
        self.assertEqual((proof["obligations"], proof["calls"]), (2, 1))
        self.assertTrue(all(f["guarantee"] == "contract" for f in proof["functions"]))
        wrong = self.query("classify", "--replace", "n >= 100", "n > 100", entry=READING, expect=1)
        self.assertEqual((wrong["code"], wrong["inputs"], wrong["outcome"]),
                         ("postcondition", {"r": {"Sample": 100}}, {"out": "Normal"}))
        alert = self.query("alert", "--replace", "High => true", "High => false", entry=READING, expect=1)
        self.assertEqual(alert["contract_calls"], ["classify"])
        self.assertEqual(alert["replay"]["status"], "reproduced")
        self.assertGreaterEqual(alert["inputs"]["r"]["Sample"], 100)

    def test_all_signed_readings_against_native_execution(self):
        body = "\n".join(executable(READING.read_text()))
        self.entry.write_text(body + """
fn show(r:Reading)->Unit = {
 write_byte(match classify(r) { Unknown=>0, Low=>1, Normal=>2, High=>3 })
 write_byte(if alert(r) then 1 else 0)
}
fn main()->Unit = {
 show(Missing)
 show(Offline)
 for i in 0..65536 { show(Sample(i16(i32(i)-32768))) }
}
""")
        code = subprocess.check_output([focus.SLOPC, "--file", self.entry], timeout=10)
        exe = self.root / "readings"
        build_c(exe, code)
        expected = bytes(4) + b"".join(bytes([1 if i < 0 else 2 if i < 100 else 3, i >= 100])
                                       for i in range(-32768, 32768))
        self.assertTrue(subprocess.check_output([exe], timeout=10) == expected)

    def test_constructor_comparison_nesting_and_inactive_slots(self):
        self.check(SIGNAL + """type Wrap = Zero | Data(Signal)
fn f(x:i16)->Wrap ensures Data(Level(x))==out = Data(Level(x))
""")
        self.check(SIGNAL + """type Option[T] = None | Some(T)
fn f(x:Signal)->Option[Signal] ensures out==Some(x) = Some(x)
""")
        self.check(SIGNAL + """fn f(x:Signal)->Bool
 ensures out==(match x { Level(n)=>n==4, Offline | Waiting=>false })
= x==Level(4)
""")
        self.check(SIGNAL + "fn f(x:Signal)->Signal ensures out==x && x==out = x")
        self.check(SIGNAL + "fn f()->Signal ensures out!=Offline = Waiting()")
        issue = self.check(SIGNAL + """type Wrap = Zero | Data(Signal)
fn f(x:Wrap)->Wrap ensures out==x = match x {
  Zero=>Zero, Data(s)=>Data(match s { Level(n)=>Level(n +% 1), Waiting | Offline=>s })
}
""", code="postcondition")
        n = issue["inputs"]["x"]["Data"]["Level"]
        self.assertEqual(issue["outcome"]["out"]["Data"], {"Level": (n+32769) % 65536-32768})
        self.assertEqual(self.check(SIGNAL + "fn f()->Signal ensures out==Offline = Waiting",
                                    code="postcondition")["outcome"], {"out": "Waiting"})

    def test_record_payload_invariant_and_nested_result_error(self):
        source = """type Sample = private {n:i16} where n >= 0
type Reading = Offline | Measured(Sample)
fn f(r:Reading)->i16
 ensures out>=0
= match r { Offline=>0, Measured(s)=>s.n }
"""
        self.check(source)
        self.check(source + "\nfn bad()->Reading = Measured(Sample(-1))", code="record_invariant")
        checked = SIGNAL + """fn choose(x:Signal)->Result[i16,Signal]
 ensures match out { Ok(n)=>x==Level(n), Err(e)=>e==x && (x==Waiting || x==Offline) }
= match x { Waiting | Offline=>Err(x), Level(n)=>Ok(n) }
fn f(x:Signal)->Result[i16,Signal]
 ensures match out { Ok(n)=>x==Level(n), Err(e)=>e==x && (x==Waiting || x==Offline) }
= Ok(choose(x)?)
"""
        self.check(checked)
        wrong = self.check(checked.replace("Err(x)", "Err(Waiting)"), code="postcondition")
        self.assertEqual((wrong["inputs"], wrong["outcome"]), ({"x": "Offline"}, {"out": {"Err": "Waiting"}}))

    def test_equality_on_typed_payloads_ignores_all_inactive_fields(self):
        source = """type Point = {x:i8,y:i8}
type Reply = Pending | Done(Result[Point,Bool])
fn f(r:Reply)->Reply
 ensures out==r
= match r {
 Pending=>Pending,
 Done(v)=>match v { Ok(p)=>Done(Ok(Point(p.x,p.y))), Err(b)=>Done(Err(b)) }
}
"""
        self.check(source)
        for old, new, active in (("p.y)", "p.y +% 1)", "Ok"), ("Err(b))", "Err(!b))", "Err")):
            issue = self.check(source.replace(old, new), code="postcondition")
            before = issue["inputs"]["r"]["Done"]
            after = issue["outcome"]["out"]["Done"]
            self.assertEqual((list(before), list(after)), ([active], [active]))
            self.assertNotEqual(before, after)

    def test_ordinary_ok_and_err_do_not_turn_into_builtin_results(self):
        self.check("""type Reply = Ok(u32) | Err(u32) | Pending
fn f(r:Reply)->Reply
 ensures out==r
= match r { Ok(v)=>Ok(v), Err(e)=>Err(e), Pending=>Pending }
""")

    def test_mutation_in_shared_arm_runs_its_call_once(self):
        source = SIGNAL + """fn reset(mut n:i16)->Unit !{state} ensures n==0 = { n=0 }
fn f(x:Signal,mut n:i16)->Unit !{state}
 ensures match x { Offline | Waiting=>n==0, Level(v)=>n==v }
= { match x { Waiting | Offline=>reset(mut n), Level(v)=>{ n=v } } }
"""
        self.assertEqual(self.check(source)["calls"], 1)
        error = self.check(source.replace("n=v }", "n=0 }"), code="postcondition")
        self.assertNotEqual(error["inputs"]["x"]["Level"], 0)
        self.assertEqual(error["witness"], "input")

    def test_case_order_does_not_change_the_result(self):
        for arms in permutations(("Waiting=>0", "Offline=>0", "Level(value)=>value")):
            source = SIGNAL + f"fn f(x:Signal)->i16 ensures {SPEC} = match x {{ {','.join(arms)} }}"
            self.check(source)
            self.check(source.replace("Level(value)=>value", "Level(value)=>0"), code="postcondition")

    def test_patterns_must_be_disjoint_complete_and_well_typed(self):
        for arms in ("Waiting=>true,Level(n)=>true", "Waiting | Waiting | Offline=>true, Level(n)=>true",
                     "Waiting | Offline | Level=>true", "Waiting | Offline=>true,Level=>true",
                     "Waiting(n)=>true,Offline=>true,Level(n)=>true", "Bad | Offline=>true,Level(n)=>true",
                     "Waiting | Offline=>true,Level(x)=>true"):
            with self.subTest(arms=arms):
                self.check(SIGNAL + f"fn f(x:Signal)->Signal ensures match x {{ {arms} }} = x", code="union_pattern")
        for text, code in (("Level(true)", "expected_integer"), ("Level()", "contract_type"),
                           ("Level(1,2)", "contract_type"), ("Waiting(1)", "contract_type")):
            self.check(SIGNAL + f"fn f(x:Signal)->Signal ensures out=={text} = x", code=code)
        self.check(SIGNAL + "type Other = Unrelated\nfn f(x:Signal)->Signal ensures out==Unrelated = x",
                   code="contract_type")
        self.check("type Pick = Fast | Slow(f64)\nfn f(x:Pick)->Bool ensures out = true",
                   code="unsupported_proof")

    def test_identical_labels_need_the_defining_module_in_scope(self):
        for mod in ("left", "right"):
            (self.root / f"{mod}.slop").write_text(f"""pub type Status = Idle | Code(u16)
pub type Box{mod} = {{item:Status}}
pub fn make{mod}(n:u16)->Box{mod}
 ensures out.item==Code(n)
= Box{mod}(Code(n))
pub fn read{mod}(b:Box{mod})->u16
 ensures match b.item {{ Idle=>out==0, Code(n)=>out==n }}
= match b.item {{ Idle=>0, Code(n)=>n }}
""")
        imports = "use left.{Boxleft,makeleft,readleft}\nuse right.{Boxright,makeright,readright,Status}\n"
        self.check(imports + "fn f(n:u16)->u16 ensures out==n = readleft(makeleft(n))")
        self.check(imports + "fn f(b:Boxleft)->u16 ensures match b.item { Idle=>true, Code(n)=>true } = 0",
                   code="union_scope")
        self.check(imports + "fn f(b:Boxleft)->Bool ensures out==(b.item==Idle) = false", code="contract_type")
        self.check(imports + "fn f(b:Boxright)->u16 ensures match b.item { Idle=>out==0, Code(n)=>out==n } = readright(b)")

    def test_incomplete_callee_contract_can_give_an_unreachable_witness(self):
        source = SIGNAL + """fn g(x:Signal)->Signal ensures true = x
fn f(x:Signal)->Signal ensures out==x = g(x)
"""
        error = self.check(source, code="postcondition")
        self.assertEqual(error["replay"]["status"], "not_reproduced")
        self.assertEqual(error["replay"]["difference"]["computed"], {"out": error["inputs"]["x"]})
        self.assertEqual(error["replay"]["difference"]["allowed"], error["outcome"])

    def test_payloads_guard_slice_reads_and_generic_callers(self):
        source = """type Query = First | Last | At(usize)
fn same[T:Copy](x:T)->T ensures out==x = x
fn f(q:Query,in xs:[i16])->i16
 requires match q { First | Last=>xs.len>0, At(i)=>i<xs.len }
 ensures match q { First=>out==xs[0], Last=>out==xs[xs.len-1], At(i)=>out==xs[i] }
= match same(q) { First=>xs[0], Last=>xs[xs.len-1], At(i)=>xs[i] }
"""
        result = self.check(source)
        self.assertEqual(result["calls"], 1)
        bad = self.check(source.replace("At(i)=>xs[i]", "At(i)=>xs[i+1]"), code="out_of_bounds")
        self.assertEqual(bad["inputs"]["q"]["At"] + 1, bad["inputs"]["xs"]["len"])
        self.assertEqual(bad["replay"]["status"], "reproduced")
        self.check(source.replace("At(i)=>i<xs.len", "At(i)=>i<=xs.len"), code="contract_bounds")

    def test_recursive_union_reports_the_declaration(self):
        source = "type Chain = End | Next(Chain)\nfn f(c:Chain)->Bool ensures out = true"
        error = self.check(source, code="recursive_union")
        self.assertEqual((error["function"], error["line"]), ("Chain", 1))

    def test_reject_invalid_exported_layouts(self):
        source = SIGNAL + "fn f(x:Signal)->Signal ensures out==x = x"
        data = self.export(source)
        self.assertEqual(data["modules"][0]["unions"], ["0_Signal"])
        node = data["definitions"][0]["node"]
        node[7][5][4] = node[6][5][4]
        with self.assertRaisesRegex(ValueError, "invalid union layout"):
            contracts.Program(data)
        data = self.export(source)
        data["modules"][0]["unions"].append("9_Signal")
        with self.assertRaisesRegex(ValueError, "missing or conflicting union"):
            contracts.Program(data)


if __name__ == "__main__":
    unittest.main()
