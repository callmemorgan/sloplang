"""Check signed proof obligations against the native integer operations."""

import subprocess
import unittest

from bootstrap.test_file_input import build_c
from lab import contracts, focus_proof, test_focus_proof as focus
from lab.test_invariants import executable


EXAMPLES = focus.EXAMPLES / "contracts"
DISTANCE = EXAMPLES / "distance.slop"
DIVISION = EXAMPLES / "division.slop"
SIGNED = ("i8", "i16", "i32", "i64", "isize")
MARKER = "use std.arithmetic.{Overflow}\n"


class SignedContracts(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    query = focus.FocusProofTests.query
    check = focus.FocusProofTests.check

    def export(self, source, name="f"):
        self.entry.write_text(source)
        return focus_proof.native([focus.SLOPC, "--focus", name, "--file", self.entry,
                                   "--json", "--proof-input"])

    def native(self, source, driver):
        self.entry.write_text("\n".join(executable(source)) + "\n" + driver)
        c = subprocess.check_output([focus.SLOPC, "--file", self.entry], timeout=30)
        exe = self.root / "program"
        build_c(exe, c)
        return exe

    def test_distance_minimum_overflow_and_both_error_paths(self):
        proof = self.query("distance", entry=DISTANCE)
        self.assertEqual((proof["obligations"], proof["calls"]), (2, 1))
        error = self.query("magnitude", "--body", "if x<0 then Ok(-x) else Ok(x)", entry=DISTANCE, expect=1)
        self.assertEqual((error["code"], error["inputs"], error["outcome"]),
                         ("out_of_range", {"x": -32768}, {"value": 32768}))
        for policy, n in (("|", 32767), ("%", -32768)):
            wrong = f"if x<0 then Ok(0 -{policy} x) else Ok(x)"
            err = self.query("magnitude", "--body", wrong, entry=DISTANCE, expect=1)
            self.assertEqual((err["code"], err["inputs"], err["outcome"]),
                             ("postcondition", {"x": -32768}, {"out": {"Ok": n}}))
        bad = self.query("distance", "--body", "magnitude(a -| b)", entry=DISTANCE, expect=1)
        self.assertEqual((bad["function"], bad["replay"]["status"]), ("distance", "reproduced"))
        a, b = bad["inputs"]["a"], bad["inputs"]["b"]
        self.assertGreater(a-b, 32767)
        exe = self.native(DISTANCE.read_text(), f"""fn show(a b:i16)->Unit = match distance(a,b) {{
 Ok(n)=>print_num(n),Err(e)=>print_line("overflow")
}}
fn main()->Unit = {{
 show(-3,4)
 show(-32768,-1)
 show(-32768,0)
 show(32767,-32768)
 show({a},{b})
}}
""")
        self.assertEqual(subprocess.check_output([exe], timeout=10), b"7\n32767\noverflow\noverflow\noverflow\n")

    def test_all_signed_policies_at_both_target_widths(self):
        # Each exact result is at most one modulus away from the signed range.
        for ty in SIGNED:
            for op, rhs in (("+", "y"), ("-", "y"), ("*", "-2")):
                value = f"(x{op}{rhs})"
                lo, hi = ty + ".min", ty + ".max"
                fits = f"{lo}<={value}<={hi}"
                span = f"({hi}-{lo}+1)"
                wrap = f"if {value}<{lo} then {value}+{span} else if {value}>{hi} then {value}-{span} else {value}"
                sat = f"if {value}<{lo} then {lo} else if {value}>{hi} then {hi} else {value}"
                cases = (("?", f"Result[{ty},Overflow]", f"match out {{ Ok(n)=>n=={value},Err(e)=>!({fits}) }}"),
                         ("%", ty, f"out==({wrap})"), ("|", ty, f"out==({sat})"))
                for suffix, result, spec in cases:
                    with self.subTest(ty=ty, op=op+suffix):
                        source = MARKER + f"fn f(x y:{ty})->{result} ensures {spec} = x {op}{suffix} {rhs}"
                        data = self.export(source)
                        for width in (32, 64):
                            report = contracts.Program(dict(data, usize_bits=width)).verify()
                            self.assertEqual(report["functions"][0]["guarantee"], "contract")
                            self.assertEqual(report["obligations"], 1)

    def test_all_nonzero_signed_byte_divisors_and_every_valid_dividend(self):
        # The specification uses no division or remainder. The identity,
        # magnitude and sign of the remainder uniquely determine the pair.
        divisors = [d for d in range(-128, 128) if d]
        source = ["type Pair = {q:i8,r:i8}"]
        driver = ["""fn show(p:Pair)->Unit = {
 write_num(p.q)
 write_byte(32)
 print_num(p.r)
}
fn main()->Unit = {
 for i in 0..256 {
  let x=i8(i16(i)-128)"""]
        for j, divisor in enumerate(divisors):
            needs = " requires x>i8.min" if divisor == -1 else ""
            source.append(f"""fn pair{j}(x:i8)->Pair{needs}
 ensures out.q*{divisor}+out.r==x
 ensures -{abs(divisor)}<out.r<{abs(divisor)}
 ensures (x<0 ==> out.r<=0) && (x>=0 ==> out.r>=0)
= Pair(x / {divisor},x % {divisor})""")
            call = f"show(pair{j}(x))"
            driver.append("  if x!=-128 { " + call + " }" if divisor == -1 else "  " + call)
        driver.extend([" }", "}"])
        text = "\n".join(source)
        proof = contracts.Program(self.export(text, "pair0")).verify()
        self.assertEqual(len(proof["functions"]), 255)
        self.assertTrue(all(f["guarantee"] == "contract" for f in proof["functions"]))
        exe = self.native(text, "\n".join(driver))
        lines = iter(subprocess.check_output([exe], timeout=30).decode().splitlines())
        checked = 0
        for x in range(-128, 128):
            for d in divisors:
                if x == -128 and d == -1:
                    continue
                q = abs(x) // abs(d)
                if (x < 0) != (d < 0):
                    q = -q
                self.assertEqual(next(lines, None), f"{q} {x-q*d}", (x, d))
                checked += 1
        self.assertEqual(checked, 65279)
        self.assertIsNone(next(lines, None))

    def test_minimum_quotient_remainder_and_negation_trap(self):
        for ty in SIGNED:
            for body in ("x / -1", "x % -1", "-x"):
                with self.subTest(ty=ty, body=body):
                    data = self.export(f"fn f(x:{ty})->{ty} ensures true = {body}")
                    for bits in (32, 64):
                        with self.assertRaises(contracts.Rejected) as rejected:
                            contracts.Program(dict(data, usize_bits=bits)).verify()
                        issue = rejected.exception.diagnostic
                        width = bits if ty == "isize" else int(ty[1:])
                        lo = -(2**(width - 1))
                        self.assertEqual((issue["code"], issue["inputs"]), ("out_of_range", {"x": lo}))
                        self.assertEqual(issue["outcome"], {"quotient" if "%" in body else "value": -lo})
        for op, message in (("/", "division"), ("%", "remainder")):
            source = f"fn f(x:i8)->i8 ensures true = x {op} -1"
            exe = self.native(source, "fn main()->Unit = print_num(f(-128))")
            run = subprocess.run([exe], capture_output=True, timeout=10)
            self.assertEqual((run.returncode, run.stdout), (2, b""))
            self.assertIn(f"{message} overflow".encode(), run.stderr)
        self.check("fn f(x:i8)->i8 ensures out==0 = if x == -128 then 0 else x % -1")
        self.check("fn f()->i64 ensures out==i64.min = -9223372036854775808")

    def test_logical_floor_machine_truncation_and_operand_rules(self):
        self.query("split", entry=DIVISION)
        for d in (-128, -7, -2, 1, 2, 7, 127):
            for op, logical in (("/", "trunc_div"), ("%", "trunc_rem")):
                self.check(f"fn f(x:i8)->i8 ensures out=={logical}(x,{d}) = x {op} {d}")
        self.check("fn f()->i8 ensures out-1 == -7/3 && -out == -7%3 && out == -2 = -7/3")
        self.check("fn f()->i8 ensures out == -1 = -7%3")
        for expr in ("x/3", "x%3"):
            issue = self.check(f"fn f(x:i8)->i8 ensures out=={expr} = {expr}", code="postcondition")
            self.assertLess(issue["inputs"]["x"], 0)
        for expr in ("x/0", "x%-0", "trunc_div(x,0)", "trunc_rem(x,-0)"):
            self.check(f"fn f(x:i8)->i8 ensures out=={expr} = x", code="zero_divisor")
        for expr in ("x/-2", "x%-2"):
            self.check(f"fn f(x:i8)->i8 ensures out=={expr} = x", code="negative_divisor")
        for expr in ("trunc_rem(x,x)", "trunc_div(x,-x)"):
            self.check(f"fn f(x:i8)->i8 ensures out=={expr} = x", code="zero_divisor")
        self.check("fn f(x:i8)->i8 ensures out==x*(-x) = x", code="postcondition")

    def test_signed_conversions_and_subranges(self):
        for src, dst in (("i16", "u8"), ("u64", "i32"), ("i32", "i8"), ("isize", "usize")):
            spec = f"fn f(n:{src})->{dst} ensures out==n = {dst}(n)"
            self.check(spec, code="out_of_range")
            self.check(spec.replace(" ensures", f" requires {dst}.min<=n<={dst}.max ensures"))
        for ty in SIGNED:
            source = f"""fn f(in xs:[{ty}])->{ty}
 requires xs.len>=2
 requires xs[1]<0
 ensures out==xs[1]
= xs[1..xs.len][0]
"""
            self.check(source)
            issue = self.check(source.replace("= xs[1..xs.len][0]", "= 0"), code="postcondition")
            self.assertLess(dict(issue["inputs"]["xs"]["items"])[1], 0)

    def test_same_width_different_signedness_and_wrap_point(self):
        source = """fn next[T:Copy](x:T)->T
 ensures out==(if x==T.max then T.min else x+1)
= x +% 1
fn unsigned(x:u16)->u16 ensures out==(x+1)%65536 = next(x)
fn f(x:i16)->i16 ensures out==(if x==32767 then -32768 else x+1) = next(x)
"""
        result = self.check(source, name="next")
        self.assertEqual(set(result["instances"]), {"next[u16]", "next[i16]"})
        # A zero wrap point is correct only for the unsigned specialization.
        error = self.check(source.replace("then T.min", "then 0"), name="next", code="postcondition")
        self.assertEqual((error["function"], error["inputs"], error["outcome"]),
                         ("next[i16]", {"x": 32767}, {"out": -32768}))

    def test_generic_signed_bounds_and_first_error(self):
        self.check(MARKER + """fn negate[T:Copy](x:T)->Result[T,Overflow]
 ensures match out { Ok(v)=>v== -x, Err(e)=>x==T.min }
= 0 -? x
fn f(x:i32)->Result[i32,Overflow]
 ensures match out { Ok(v)=>v==x*2, Err(e)=>x*2<=i32.min || x*2>i32.max }
= negate((x *? -2)?)
""")
