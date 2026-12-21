"""Check explicit machine arithmetic and error propagation in the Focus proof profile."""

import subprocess
import unittest

from bootstrap.test_file_input import build_c
from lab import contracts, focus_proof, test_focus_proof as focus
from lab.test_invariants import executable


EXAMPLES = focus.EXAMPLES / "contracts"
MARKER = "use std.arithmetic.{Overflow}\n"


class IntegerContracts(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    query = focus.FocusProofTests.query
    check = focus.FocusProofTests.check

    def export(self, source):
        self.entry.write_text(source)
        data = focus_proof.native([focus.SLOPC, "--focus", "f", "--file", self.entry,
                                   "--json", "--proof-input"])
        return contracts.Program(data)

    def test_original_and_saturating_edit_against_native_results(self):
        entry = EXAMPLES / "charge.slop"
        checked = self.query("pair_cost", entry=entry)
        self.assertEqual((checked["obligations"], checked["calls"]), (2, 1))
        self.assertTrue(all(f["guarantee"] == "contract" for f in checked["functions"]))
        wrong = "plus(price *| 2,fee)"
        error = self.query("pair_cost", "--against", checked["revision"], "--body", wrong, entry=entry, expect=1)
        self.assertEqual((error["code"], error["replay"]["status"]), ("postcondition", "reproduced"))
        price, fee = (error["inputs"][name] for name in ("price", "fee"))
        limit = 2**32 - 1
        self.assertGreater(price*2, limit)
        self.assertEqual(fee, 0)
        self.assertEqual(error["outcome"]["out"], {"Ok": limit})
        (self.root / "checked.slop").write_text("\n".join(executable((EXAMPLES / "checked.slop").read_text())))
        base = "\n".join(executable(entry.read_text()))
        body = "plus((price *? 2)?,fee)"
        self.assertIn(body, base)
        main = f"""
fn show(x fee:u32)->Unit = match pair_cost(x,fee) {{
  Ok(n)=>print_num(n),Err(e)=>print_line("overflow")
}}
fn main()->Unit = {{
  show(2147483647,1)
  show(2147483647,2)
  show({price},{fee})
}}
"""
        for proposal, final in ((body, b"overflow\n"), (wrong, b"4294967295\n")):
            self.entry.write_text(base.replace(body, proposal) + main)
            code = subprocess.check_output([focus.SLOPC, "--file", self.entry], timeout=10)
            exe = self.root / "charge"
            build_c(exe, code)
            self.assertEqual(subprocess.check_output([exe], timeout=10), b"4294967295\noverflow\n" + final)

    def test_all_nine_policies_in_each_unsigned_width(self):
        # Compute 2*x so the mathematical result needs at most one
        # correction by 2^width, including when 2^width is not a literal.
        for ty in ("u8", "u16", "u32", "u64", "usize"):
            for op in "+-*":
                rhs = "2" if op == "*" else "y"
                value = f"(x{op}{rhs})"
                hi = ty + ".max"
                guard = f"0<={value}<={hi}"
                wrap = f"if {value}<0 then {value}+{hi}+1 else if {value}>{hi} then {value}-{hi}-1 else {value}"
                sat = f"if {value}<0 then 0 else if {value}>{hi} then {hi} else {value}"
                cases = (("?", f"Result[{ty},Overflow]", f"match out {{ Ok(n)=>n=={value}, Err(e)=>!({guard}) }}"),
                         ("%", ty, f"out==({wrap})"), ("|", ty, f"out==({sat})"))
                for mode, result, spec in cases:
                    with self.subTest(ty=ty, op=op+mode):
                        source = MARKER + f"fn f(x y:{ty})->{result} ensures {spec} = x {op}{mode} {rhs}"
                        program = self.export(source)
                        report = program.verify()
                        self.assertEqual(report["functions"][0]["guarantee"], "contract")
                        self.assertEqual(report["obligations"], 1)
                        self.assertEqual(report["solver"]["logic"], "QF_LIA")

    def test_composed_modes_for_every_byte(self):
        # The input may fail the multiplication or the final subtraction.
        # Between them, wrapping precedes saturation.
        expr = "((x*3+201)%256)"
        source = MARKER + f"""fn f(x:u8)->Result[u8,Overflow]
 ensures match out {{
   Ok(n)=>x<=85 && n==(if {expr}>235 then 255 else {expr}+20)-64,
   Err(e)=>x>85 || {expr}<44
 }}
= {{
 let y=(x*?3)? +% 201
 let z=y +| 20
 z -? 64
}}
"""
        self.check(source)
        main = """
fn main()->Unit = {
 for i in 0..256 {
  match f(u8(i)) { Ok(n)=>print_num(n), Err(e)=>print_line("E") }
 }
}
"""
        self.entry.write_text("\n".join(executable(source)) + main)
        code = subprocess.check_output([focus.SLOPC, "--file", self.entry], timeout=10)
        exe = self.root / "modes"
        build_c(exe, code)
        lines = subprocess.check_output([exe], timeout=10).decode().splitlines()
        errors, expected = set(), []
        for x in range(256):
            z = min(255, (x * 3 + 201) % 256 + 20)
            if x * 3 > 255 or z < 64:
                expected.append("E")
                errors.add(x)
            else:
                expected.append(str(z - 64))
        self.assertEqual(lines, expected)
        for wrong in ("(x*|3) +% 201", "(x*?3)? +| 201", "(x*?3)? +% 200"):
            defect = source.replace("(x*?3)? +% 201", wrong)
            error = self.check(defect, code="postcondition")
            x = error["inputs"]["x"]
            correct = {"Err": "Overflow"} if x in errors else {"Ok": int(expected[x])}
            self.assertNotEqual(error["outcome"]["out"], correct)

    def test_explicit_singleton_and_conditional_success(self):
        source = """type Overflow = Overflow
fn f(x:u8)->Result[u8,Overflow]
 ensures match out { Ok(n)=>x<255 && n==x+1, Err(e)=>x==255 }
= if x<255 then Ok(x+1) else Err(Overflow)
"""
        self.check(source)
        self.check(source.replace("Err(Overflow)", "Err(Overflow())"))
        self.check(source.replace("x<255 then", "x<254 then"), code="postcondition")

    def test_first_error_payload_can_cross_a_different_success_type(self):
        source = """fn f(a b:Result[u8,u8])->Result[Bool,u8]
 ensures match a {
   Err(x) => match out { Err(y)=>y==x, Ok(t)=>false },
   Ok(x) => match b {
     Err(y)=>match out { Err(z)=>y==z, Ok(t)=>false },
     Ok(y)=>match out { Ok(t)=>t==(x<y), Err(z)=>false }
   }
 }
= Ok(a? < b?)
"""
        self.check(source)
        error = self.check(source.replace("a? < b?", "b? > a?"), code="postcondition")
        self.assertNotEqual(error["inputs"]["a"]["Err"], error["inputs"]["b"]["Err"])
        self.assertEqual(error["outcome"]["out"], error["inputs"]["b"])

    def test_propagate_a_validated_record_before_calling_its_consumer(self):
        (self.root / "status.slop").write_bytes((EXAMPLES / "status.slop").read_bytes())
        source = """use status.{Status,parse_status,is_server_error}
fn f(code:u32)->Result[Bool,u32]
 ensures match out {
   Ok(b)=>100<=code<600 && b==(code>=500),
   Err(raw)=>raw==code && (code<100 || code>=600)
 }
= Ok(is_server_error(parse_status(code)?))
"""
        info = self.check(source)
        self.assertEqual((info["calls"], info["invariants"][0]["record"]), (3, "Status"))
        error = self.check(source.replace("100<=code<600", "100<=code<599"), code="postcondition")
        self.assertEqual((error["inputs"]["code"], error["replay"]["status"]), (599, "reproduced"))

    def test_short_circuit_and_branch_paths_do_not_propagate_skipped_errors(self):
        template = MARKER + """fn f(x:u8)->Result[Bool,Overflow]
 ensures match out { Ok(b)=>!b, Err(e)=>false }
= Ok(EXPR)
"""
        for body in ("x!=255 && (x+?1)? < x", "!(x==255 || (x+?1)? > x)",
                     "if x==0 then false else (x-?1)?>x"):
            self.check(template.replace("EXPR", body))
        error = self.check(template.replace("EXPR", "(x+?1)? < x && x!=255"), code="postcondition")
        self.assertEqual(error["inputs"], {"x": 255})
        self.assertEqual(error["outcome"], {"out": {"Err": "Overflow"}})

    def test_range_call_and_invariant_checks_observe_prior_errors(self):
        text = MARKER + """fn f(x:u8)->Result[u8,Overflow]
 ensures match out { Ok(y)=>y==x+1, Err(e)=>x==255 }
= {
 let y=(x+?1)?
 Ok(x+1)
}
"""
        self.check(text)
        bad = self.check(text.replace("Ok(x+1)", "Ok(x+2)"), code="out_of_range")
        self.assertEqual(bad["inputs"], {"x": 254})
        guarded = MARKER + """type Value = private {n:u8} where n<=255
fn copy(n:u8)->u8 requires n<=255 ensures out==n = n
fn f(x:u8)->Result[u8,Overflow]
 ensures match out { Ok(y)=>y==x+1, Err(e)=>x==255 }
= {
 let v=Value((x+?1)?)
 Ok(copy((x+?1)?))
}
"""
        self.check(guarded)
        # The first ? occurs inside the argument of the guarded call.
        self.check(guarded.replace(" let v=Value((x+?1)?)\n", ""))
        err = self.check(guarded.replace("requires n<=255", "requires n<255"), code="precondition")
        self.assertEqual(err["inputs"], {"x": 254})
        err = self.check(guarded.replace("where n<=255", "where n<255"), code="record_invariant")
        self.assertEqual(err["inputs"], {"x": 254})

    def test_inactive_call_contract_cannot_hide_a_failed_return(self):
        source = MARKER + """fn copy(n:u8)->u8 ensures out==n = n
fn f(x:u8)->Result[u8,Overflow]
 ensures match out { Ok(y)=>y==x+1, Err(e)=>false }
= Ok(copy((x+?1)?))
"""
        # Unconditionally assuming out==256 for copy would rule this input out.
        err = self.check(source, code="postcondition")
        self.assertEqual((err["witness"], err["inputs"]), ("input", {"x": 255}))
        self.assertNotIn("contract_calls", err)

    def test_bad_policies_marker_layouts_and_logical_machine_operations(self):
        for expr in ("x*?x", "x*%x", "x*|x"):
            result = "Result[u8,Overflow]" if "?" in expr else "u8"
            self.check(MARKER + f"fn f(x:u8)->{result} ensures true = {expr}", code="unsupported_proof")
        for clause in ("out==x+%1", "out==x+|1", "match x+?1 { Ok(n)=>true,Err(e)=>false }"):
            self.check(MARKER + f"fn f(x:u8)->u8 ensures {clause} = x", code="unsupported_proof")
        self.check("fn f(x:i32)->i32 ensures true = x *% x", code="unsupported_proof")
        self.check(MARKER + "fn f(x:u8)->Result[u8,Overflow] ensures true = (x+1)+?2", code="out_of_range")
        self.check("type Error = Bad\nfn f(x:u8)->Result[u8,Error] ensures true = x +? 1", code="overflow_type")
        self.check("type Overflow = Overflow(u8)\nfn f(x:u8)->Result[u8,Overflow] ensures true = x +? 1",
                   code="overflow_type")
        data = self.export(MARKER + "fn f()->u8 ensures out==0 = 0").data
        marker = next(item["node"] for item in data["definitions"] if item["node"][0] == "tags")
        marker[6][5][4] = "1_Different"
        with self.assertRaisesRegex(ValueError, "invalid Overflow"):
            contracts.Program(data)


if __name__ == "__main__":
    unittest.main()
