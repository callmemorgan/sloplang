"""Contracts for finite user-defined tagged unions and active payloads."""

from itertools import permutations
import json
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

    def test_a_pattern_cannot_test_its_payload_for_a_case(self):
        # Just(Red) once stood for any Just, so a function that returns 1 for Just(Blue) had a proof.
        types = "type Color = Red | Blue\ntype Box = Just(Color) | Empty | Lost\ntype Option[T] = None | Some(T)\n"
        head = types + "fn f(b:Box)->usize"
        body = " = match b { Just(c)=>1, Empty | Lost=>0 }"
        for place, source in {
            "ensures": head + " ensures out==(match b { Just(@)=>1, Empty | Lost=>0 })" + body,
            "requires": head + " requires match b { Empty | Lost=>false, Just(@)=>true } ensures out==1" + body,
            "ghost": head + " ensures out==0 = {\n ghost g=match b { Just(@)=>1, Empty | Lost=>0 }\n prove g<=1\n 0\n}",
            "prove": head + " ensures out==0 = {\n prove match b { Just(@)=>true, Empty | Lost=>true }\n 0\n}",
            "invariant": head + """ ensures out==3 = {
 let mut n=0
 while n<3 invariant match b { Just(@)=>n<=3, Empty | Lost=>n<=3 } decreases 3-n { n=n+1 }
 n
}""",
            "all": head + " ensures all(0,1,|i| match b { Just(@)=>i==0, Empty | Lost=>i==0 }) = 0",
            "where": types + "type Kept = private {b:Box,n:u8} where match b { Just(@)=>n>0, Empty | Lost=>n==0 }\n"
                             "fn f(k:Kept)->usize ensures out==0 = 0",
            "Option": types + "fn f(b:Option[Color])->usize ensures match b { Some(@)=>out==1, None=>out==0 }"
                              " = match b { Some(c)=>1, None=>0 }",
            "Result": types + "fn f(b:Result[Color,Box])->usize ensures match b { Ok(@)=>out==1, Err(e)=>out==0 }"
                              " = match b { Ok(c)=>1, Err(e)=>0 }",
            "body": head + " ensures out<=1 = match b { Just(@)=>1, Empty | Lost=>0 }",
        }.items():
            for route in ((), ("--no-z3",)):
                with self.subTest(place=place, route=route):
                    self.entry.write_text(source.replace("@", "c"))
                    self.query("f", *route)
                    for name in ("Red", "Rde", "None", "Err"):
                        self.entry.write_text(source.replace("@", name))
                        issue = self.query("f", *route, expect=1)
                        self.assertEqual((issue["code"], *issue["file_span"]),
                                         ("payload_name", source.index("@"), source.index("@")+len(name)), issue)

    def test_check_and_sessions_refuse_a_case_in_a_payload(self):
        source = """type Color = Red | Blue
type Box = Just(Color) | Empty
fn f(b:Box)->usize ensures out==(match b { Just(Red)=>1, Empty=>0 }) = match b { Just(c)=>1, Empty=>0 }
fn main()->Unit = ()
"""
        meant = source.replace("Just(Red)=>1", "Just(x)=>match x { Red=>1, Blue=>0 }")
        right = meant.replace("Just(c)=>1", "Just(c)=>if c==Red then 1 else 0")
        for route in ((), ("--no-z3",)):
            for text, code in ((source, "payload_name"), (meant, "postcondition"), (right, None)):
                self.entry.write_text(text)
                run = subprocess.run([focus.LAUNCHER, "check", "--json", *route, self.entry], env=self.env,
                                     capture_output=True, timeout=60)
                with self.subTest(route=route, code=code):
                    self.assertEqual(run.returncode, 1 if code else 0, run.stderr)
                    if code:
                        self.assertEqual(json.loads(run.stderr)["code"], code)
            edits = [{"body": f"match b {{ Just({name})=>match c {{ Red=>1, Blue=>0 }}, Empty=>0 }}"} for name in ("Red", "c")]
            out = subprocess.check_output([focus.LAUNCHER, "focus", "f", "--file", self.entry, "--prove", "--session", *route],
                                          input="\n".join(map(json.dumps, edits)).encode(), env=self.env, timeout=60)
            _, bad, good = map(json.loads, out.splitlines())
            self.assertEqual(bad["error"]["code"], "payload_name", bad)
            self.assertNotIn("error", good)

    def test_a_case_counts_without_an_import_of_its_type(self):
        (self.root / "paint.slop").write_text("pub type Color = red | blue\npub type Box = Just(Color) | Empty\n")
        source = """use paint.{Box}
fn f(b:Box)->usize ensures match b { Just(CLAIM)=>out==1, Empty=>out==0 } = match b { Just(BODY)=>1, Empty=>0 }
"""
        for route in ((), ("--no-z3",)):
            for claim, body in (("c", "c"), ("red", "c"), ("c", "red")):
                with self.subTest(route=route, claim=claim, body=body):
                    self.entry.write_text(source.replace("CLAIM", claim).replace("BODY", body))
                    issue = self.query("f", *route, expect=0 if claim == body else 1)
                    if claim != body:
                        self.assertEqual(issue["code"], "payload_name")
        # A case in scope counts for a payload of any type.
        source = """use paint.{NAME}
type Option[T] = None | Some(T)
fn f(o:Option[usize])->Bool ensures out==(match o { Some(red)=>true, None=>false }) = match o { Some(n)=>true, None=>false }
"""
        self.entry.write_text(source.replace("NAME", "Color"))
        self.assertEqual(self.query("f", expect=1)["code"], "payload_name")
        self.entry.write_text(source.replace("NAME", "Box"))
        self.query("f")

    def test_a_payload_cannot_be_named_after_a_function_or_constant(self):
        # Some(limit) reads like a test for one value, but it stood for any Some.
        (self.root / "bounds.slop").write_text("pub fn most()->usize ensures out==9 = 9\n")
        source = """use bounds.{most}
type Option[T] = None | Some(T)
fn limit()->usize ensures out==10 = 10
fn f(o:Option[usize])->Bool ensures out==(match o { Some(CLAIM)=>true, None=>false }) = match o { Some(BODY)=>true, None=>false }
"""
        for route in ((), ("--no-z3",)):
            for claim, body in (("n", "limit"), ("limit", "n"), ("most", "n"), ("usize_max", "n")):
                with self.subTest(route=route, claim=claim, body=body):
                    self.entry.write_text(source.replace("CLAIM", claim).replace("BODY", body))
                    issue = self.query("f", *route, expect=0 if claim == "n" else 1)
                    if claim != "n":
                        self.assertEqual(issue["code"], "payload_name")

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
