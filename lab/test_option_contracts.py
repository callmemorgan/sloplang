"""Option identities, case handling and the first-element contract in native Focus."""

import subprocess
import unittest

from bootstrap.test_file_input import build_c
from lab import contracts, focus_proof, test_focus_proof as focus
from lab.test_invariants import executable
from lab.test_slice_contracts import unpack


EXAMPLES = focus.EXAMPLES / "contracts"
OPTIONAL = EXAMPLES / "optional.slop"
CALLER = EXAMPLES / "first_or.slop"
OPTION = "type Option[T] = None | Some(T)\n"
BODY = "if xs.len == 0 then None else Some(xs[0])"
LAST = BODY.replace("xs[0]", "xs[xs.len-1]")


class OptionContracts(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    query = focus.FocusProofTests.query
    check = focus.FocusProofTests.check

    def test_the_design_body_contract_and_standard_declaration(self):
        # The proof module contains just the standard declaration. The
        # rest of std.option has generic callbacks outside this profile.
        source = OPTIONAL.read_text()
        self.assertEqual(source.splitlines()[0], (focus.ROOT / "std/option.slop").read_text().splitlines()[0])
        self.assertIn("ensures out == (" + BODY + ")", source)
        self.assertIn("= " + BODY, (focus.EXAMPLES / "pipeline.slop").read_text())
        report = self.query("first", entry=OPTIONAL)
        self.assertEqual((report["obligations"], report["functions"][0]["guarantee"]), (3, "contract"))
        args = ("first", "--against", report["revision"], "--body")
        for body, missing in (("None", True), ("Some(0)", False)):
            with self.subTest(body=body):
                error = self.query(*args, body, entry=OPTIONAL, expect=1)
                self.assertEqual(error["code"], "postcondition")
                self.assertEqual(error["outcome"]["out"], "None" if missing else {"Some": 0})
                self.assertEqual(bool(unpack(error["inputs"]["xs"])), missing)
        self.assertEqual(self.query(*args, "Some(xs[0])", entry=OPTIONAL, expect=1)["code"], "out_of_bounds")
        bad = self.query(*args, LAST, entry=OPTIONAL, expect=1)
        self.assertEqual(bad["code"], "postcondition")
        a, b = unpack(bad["inputs"]["xs"])
        self.assertNotEqual(a, b)
        self.assertEqual(bad["outcome"]["out"], {"Some": b})

        base = "\n".join(executable(source))
        main = f"""
fn main()->Unit = {{
 let mut xs=Vec[u32]()
 print_num(first_or(xs,42))
 xs.push({a})
 xs.push({b})
 print_num(first_or(xs,42))
 print_num(first_or(xs[1..2],42))
}}
"""
        self.entry.write_text("\n".join(executable(CALLER.read_text())) + main)
        for replacement, answer in ((BODY, a), (LAST, b), ("None", 42)):
            (self.root / OPTIONAL.name).write_text(base.replace(BODY, replacement))
            c = subprocess.check_output([focus.SLOPC, "--file", self.entry], timeout=10)
            exe = self.root / "optional"
            build_c(exe, c)
            result = subprocess.check_output([exe], timeout=10)
            self.assertEqual(result, f"42\n{answer}\n{42 if replacement == 'None' else b}\n".encode())

    def test_both_replay_cases_and_a_weak_helper(self):
        ok = self.query("first_or", entry=CALLER)
        self.assertEqual((ok["obligations"], ok["calls"]), (5, 1))
        for arm, empty in (("None => 0, Some(v) => v", True), ("None => fallback, Some(v) => 0", False)):
            problem = self.query("first_or", "--body", "match first(xs) { " + arm + " }",
                                 entry=CALLER, expect=1)
            self.assertEqual(problem["replay"]["status"], "reproduced")
            self.assertEqual(problem["inputs"]["xs"]["len"] == 0, empty)
        (self.root / OPTIONAL.name).write_text(OPTIONAL.read_text().replace("out == (" + BODY + ")", "true"))
        issue = self.check(CALLER.read_text(), name="first_or", code="postcondition")
        self.assertEqual(issue["replay"]["status"], "not_reproduced")
        self.assertIn("difference", issue["replay"])

    def test_equality_ignores_inactive_slots_and_compares_active_payloads(self):
        source = OPTION + """fn f(x y:Option[Bool])->Bool
 ensures match x {
  None=>match y { None=>out, Some(b)=>!out },
  Some(a)=>match y { None=>!out, Some(b)=>out==(a==b) }
 }
= x==y
"""
        self.check(source)
        values = ["None", "Some(false)", "Some(true)"]
        calls = [f' print_num(if f({a},{b}) then 1 else 0)' for a in values for b in values]
        self.entry.write_text("\n".join([*executable(source), "fn main()->Unit = {", *calls, "}"]))
        c = subprocess.check_output([focus.SLOPC, "--file", self.entry], timeout=10)
        exe = self.root / "equal"
        build_c(exe, c)
        self.assertEqual(subprocess.check_output([exe], timeout=10),
                         b"1\n0\n0\n0\n1\n0\n0\n0\n1\n")
        self.check(source.replace("x==y", "x!=y"), code="postcondition")

    def test_nested_options_and_results(self):
        self.check(OPTION + """fn f(x:Option[Option[u32]])->u32
 ensures match x { Some(a)=>match a { Some(v)=>out==v, None=>out==1 }, None=>out==0 }
= match x { Some(a)=>match a { Some(v)=>v, None=>1 }, None=>0 }
""")
        self.check(OPTION + """fn f(x:Option[usize])->Result[Option[usize],usize]
 ensures match out { Ok(n)=>x==n, Err(e)=>false }
= Ok(x)
""")
        self.check(OPTION + """fn f(x:usize)->Option[Option[usize]]
 ensures out==Some(Some(x))
= Some(Some(x))
""")
        self.check(OPTION + """fn f(x:Option[Bool])->Bool
 ensures out==(x!=None)
= match x { None=>false, Some(v)=>true }
""")
        self.check(OPTION + """fn f(x:Option[Bool])->Option[Bool]
 ensures None==out
= None[Bool]()
""")
        issue = self.check(OPTION + """fn f()->Option[Option[usize]]
 ensures out==None
= Some(None)
""", code="postcondition")
        self.assertEqual(issue["outcome"]["out"], {"Some": "None"})

    def test_local_signed_reading_matches_the_native_body(self):
        entry = EXAMPLES / "adjust.slop"
        native = (focus.EXAMPLES / "adjust.slop").read_text()
        self.assertIn("\n".join(executable(entry.read_text())[2:]), native)
        result = self.query("adjust", entry=entry)
        self.assertEqual(result["functions"][0]["guarantee"], "contract")
        error = self.query("adjust", "--against", result["revision"], "--replace",
                           "None => 0", "None => 1", entry=entry, expect=1)
        self.assertEqual((error["code"], error["inputs"]["reading"]), ("postcondition", "None"))
        self.assertNotEqual(error["outcome"]["out"], {"Ok": error["inputs"]["bias"]})

    def test_embedded_match_in_a_checked_sum(self):
        entry = EXAMPLES / "adjust.slop"
        body = "(match reading { None => 0, Some(n) => n }) +? bias"
        result = self.query("adjust", "--body", body, entry=entry)
        self.assertEqual(result["functions"][0]["guarantee"], "contract")
        wrong = self.query("adjust", "--body", body.replace("None => 0", "None => 1"), entry=entry, expect=1)
        self.assertEqual((wrong["code"], wrong["inputs"]["reading"]), ("postcondition", "None"))

    def test_conditional_expression_writes_only_on_the_selected_path(self):
        operand = "(match x { None=>false, Some(n)=>{ saved=n\n true } })"
        for expression in ("take && P", "!take || P", "if take then P else false", "if !take then false else P"):
            with self.subTest(expression=expression):
                source = OPTION + """fn f(x:Option[u32],take:Bool)->u32 !{state}
 ensures match x { None=>out==2, Some(n)=>out==(if take then n else 2) }
= {
 let mut saved:u32=2
 let ignored=EXPR
 saved
}
""".replace("EXPR", expression.replace("P", operand))
                self.check(source)
                # An unconditional update would prove this false promise.
                wrong = self.check(source.replace("if take then n else 2", "n"), code="postcondition")
                self.assertFalse(wrong["inputs"]["take"])
                self.assertNotEqual(wrong["inputs"]["x"], "None")
                self.assertEqual(wrong["outcome"], {"out": 2})

    def test_skipped_updates_and_argument_copies_on_every_optional_byte(self):
        # Replacing the second operand with an unconditional write would
        # make the two returned fields agree on the wrong paths.
        source = OPTION + """type Seen = {before:u8,after:u8}
fn observe(x:Option[u8],take:Bool)->Seen !{state}
 ensures out.before==7
 ensures match x { None=>out.after==7, Some(n)=>out.after==(if take then n else 7) }
= {
 let mut saved:u8=7
 Seen(saved,if take then match x {
   None=>saved,
   Some(n)=>{ saved=n
    saved }
 } else saved)
}
"""
        self.check(source, name="observe")
        self.entry.write_text("\n".join(executable(source)) + """
fn show(x:Option[u8],take:Bool)->Unit = {
 let pair=observe(x,take)
 write_byte(pair.before)
 write_byte(pair.after)
}
fn main()->Unit = {
 show(None,false)
 show(None,true)
 for i in 0..256 {
   show(Some(u8(i)),false)
   show(Some(u8(i)),true)
 }
}
""")
        code = subprocess.check_output([focus.SLOPC, "--file", self.entry], timeout=10)
        exe = self.root / "observed"
        build_c(exe, code)
        expected = bytes([7]*4) + b"".join(bytes([7, 7, 7, i]) for i in range(256))
        self.assertEqual(subprocess.check_output([exe], timeout=10), expected)

    def test_mixed_operands_see_copies_and_later_writes(self):
        self.check(OPTION + """fn pair(x y:i16)->i16
 ensures out==x
= x
fn f(choice:Option[i16],base:i16)->i16 !{state}
 ensures out==base
= {
 let mut n=base
 pair(n,match choice { None=>n, Some(x)=>{ n=x
   n } })
}
""")
        self.check(OPTION + """fn f(x:Option[u32],take:Bool)->u32 !{state}
 ensures match x { None=>out==0, Some(n)=>out==(if take then n else 3) }
= {
 let mut saved:u32=0
 let choice=if take then match x { None=>0, Some(n)=>{ saved=n
  1 } } else match x { None=>2, Some(n)=>{ saved=3
  0 } }
 saved
}
""")

    def test_local_match_evaluates_selected_writes_and_propagation(self):
        source = OPTION + """fn f(mut y z:i16,x:Option[i16])->Unit !{state}
 ensures match x { None=>y==1 && z==old(y), Some(n)=>y==n && z==n }
= {
 let mut value=match x {
   None=>{ let before=y
     y=1
     before },
   Some(n)=>{ y=n
     n }
 }
 value=match x { Some(n)=>y, None=>value }
 z=value
}
"""
        self.check(source)
        wrong = self.check(source.replace("None=>value", "None=>y"), code="postcondition")
        self.assertEqual(wrong["inputs"]["x"], "None")
        self.assertNotEqual(wrong["inputs"]["y"], 1)
        self.check(OPTION + """fn validate(n:i16)->Result[i16,usize]
 ensures match out { Ok(v)=>n>=0 && v==n, Err(e)=>n<0 && e==9 }
= if n<0 then Err(9) else Ok(n)
fn f(x:Option[i16])->Result[i16,usize]
 ensures match out {
   Ok(v)=>match x { None=>v==0, Some(n)=>n>=0 && n==v },
   Err(e)=>match x { None=>false, Some(n)=>n<0 && e==9 }
 }
= {
 let n=match x { None=>0, Some(k)=>validate(k)? }
 Ok(n)
}
""")

    def test_option_in_a_record_and_a_mutable_arm(self):
        self.check(OPTION + """type Sample = {n:u16}
type Box = {x:Option[Sample]}
fn f(b:Box,mut n:u16)->Unit
 ensures match b.x { Some(p)=>n==p.n, None=>n==old(n) }
= { match b.x { None=>(),Some(v)=>{ n=v.n } } }
""")
        self.check(OPTION + """type Positive = private {v:Option[u32]}
 where match v { Some(n)=>n>0,None=>true }
fn f()->Positive ensures true = Positive(Some(0))
""", code="record_invariant")

    def test_wrong_arity_and_mixed_payload_sorts_cannot_prove(self):
        for spec, code in (
                ("match out { None=>true }", "option_pattern"),
                ("match out { None(x)=>true,Some(v)=>true }", "option_pattern"),
                ("match out { None=>true,Some=>true }", "option_pattern"),
                ("match out { Some(v)=>true,Some(w)=>false }", "option_pattern"),
                ("out==Some(true)", "expected_integer"),
                ("out==None(7)", "contract_type"),
                ("out==Some(1,2)", "contract_type"),
                ("out==x", "contract_type"),
                ("out==Some[u32](1)", "postcondition"), ("out==Some[u16](1)", "contract_type")):
            with self.subTest(spec=spec):
                self.check(OPTION + f"fn f(x:Option[u16])->Option[u32] ensures {spec} = None", code=code)
        self.check(OPTION + "fn f()->Option[u16] ensures out==Some(65536) = Some(0)", code="postcondition")

    def test_module_identity_and_invisible_constructors(self):
        # Types with identical shapes in different files remain distinct.
        for name in ("a", "b"):
            (self.root / f"{name}.slop").write_text("pub " + OPTION + f"""pub type Box{name} = {{v:Option[u32]}}
pub fn value{name}()->Option[u32] ensures out==Some(7) = Some(7)
""")
        source = """use a.{Option,Boxa,valuea}
use b.{Boxb,valueb}
fn f(x:Boxa,y:Boxb)->Bool ensures true = true
"""
        self.check(source)
        for spec, code in (("x.v==y.v", "contract_type"), ("y.v==None", "option_scope"),
                           ("match y.v { None=>true,Some(v)=>true }", "option_scope")):
            with self.subTest(spec=spec):
                self.check(source.replace("ensures true", "ensures " + spec), code=code)
        # The callee's postcondition must resolve constructors in its own module.
        self.check(source.replace("= true", "= { let n=valueb()\n true }"))

    def test_only_the_reviewed_shape_uses_the_option_representation(self):
        for declaration in ("type Option[A] = None | Some(u32)", "type Option[T] = None | Some(T) | More",
                            "type Maybe[T] = None | Some(T)", "type Option[T] = Some(T) | None",
                            "type Option[A,B] = None | Some(A)", "type Option[T] = None | Some(Result[T,T])"):
            with self.subTest(declaration=declaration):
                self.entry.write_text(declaration + "\nfn f()->usize ensures out==1 = 1")
                data = focus_proof.native([focus.SLOPC, "--focus", "f", "--file", self.entry,
                                           "--json", "--proof-input"])
                self.assertNotIn("option", data["modules"][0])
                self.assertNotIn("option_types", data)
                self.assertEqual(len(data["modules"][0]["union_templates"]), 1)
        self.check("fn unused[T](x:T)->T = x\nfn f()->usize ensures out==1 = 1", code="compile")
        self.check(OPTION + "fn f(x:usize)->Option[usize] ensures out==Some(x) = Some[usize](x)")
        self.check(OPTION + "fn f()->usize ensures out==0 = 0")

    def test_export_tracks_payloads_and_marker_identities_together(self):
        self.entry.write_text(OPTION + """type Overflow = Overflow
fn f(x:u16)->Result[Option[u16],Overflow]
 ensures match out { Ok(n)=>n==Some(x), Err(e)=>false }
= Ok(Some(x))
""")
        data = focus_proof.native([focus.SLOPC, "--focus", "f", "--file", self.entry,
                                   "--json", "--proof-input"])
        ty, = data["option_types"]
        self.assertEqual(data["option_types"][ty], ["0_Option", "u16"])
        self.assertEqual(list(data["result_types"].values()), [[ty, "0_Overflow"]])
        self.assertEqual(contracts.Program(data).verify()["proved"], "f")
        data["modules"][0]["option"] = "1_Option"
        with self.assertRaisesRegex(ValueError, "Option"):
            contracts.Program(data)
