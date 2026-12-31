"""Definedness and machine ranges for products and variable divisors."""

import json
import subprocess
import unittest
from unittest.mock import patch

import z3

from bootstrap.program_test import build_c
from lab import contracts, native_proof, test_byte_contracts as binary, test_focus_proof as focus
from lab import test_induction as induction, test_signed_contracts as signed


AREA = (binary.EXAMPLES / "area.slop").read_text()
SPLIT = (binary.EXAMPLES / "split.slop").read_text()
INTEGERS = ("u8", "u16", "u32", "u64", "usize", *signed.SIGNED)


def pair(ty):
    guard = f"d!=0 && !(x=={ty}.min && d== -1)" if ty in signed.SIGNED else "d>0"
    sign = " ensures out.r==0 || ((out.r<0)==(x<0))" if ty in signed.SIGNED else ""
    return f"""type Pair = {{q:{ty},r:{ty}}}
fn f(x d:{ty})->Pair requires {guard}
 ensures out.q*d+out.r==x
 ensures if d>0 then -d<out.r<d else d<out.r< -d{sign}
= Pair(x/d,x%d)
"""


class VariableArithmetic(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    query = focus.FocusProofTests.query
    check = focus.FocusProofTests.check
    cli = binary.ByteContracts.cli
    verify = induction.InductionTests.verify
    export = signed.SignedContracts.export

    def test_every_product_policy_at_both_widths(self):
        for ty in INTEGERS:
            lo, hi = ty+".min", ty+".max"
            valid = f"{lo}<=x*y<={hi}"
            exact = f"requires {valid} ensures out==x*y"
            sat = f"ensures out==(if x*y<{lo} then {lo} else if x*y>{hi} then {hi} else x*y)"
            wrap = f"ensures out=={lo}+(x*y-{lo})%({hi}-{lo}+1)"
            checked = f"ensures match out {{ Ok(n)=>n==x*y, Err(e)=>!({valid}) }}"
            for op, spec, result in (("*", exact, ty), ("*%", wrap, ty), ("*|", sat, ty),
                                     ("*?", checked, f"Result[{ty},Overflow]")):
                text = signed.MARKER + f"fn f(x y:{ty})->{result} {spec} = x {op} y"
                data = self.export(text)
                for bits in (32, 64):
                    with self.subTest(ty=ty, op=op, bits=bits):
                        report = contracts.Program(dict(data, usize_bits=bits)).verify()
                        self.assertEqual(report["solver"]["logic"], "QF_NIA")
                        self.assertEqual(report["functions"][0]["guarantee"], "contract")
            with self.assertRaises(contracts.Rejected) as issue:
                contracts.Program(self.export(f"fn f(x y:{ty})->{ty} ensures true = x*y")).verify()
            failure = issue.exception.diagnostic
            self.assertEqual(failure["code"], "out_of_range")
            inputs = failure["inputs"]
            self.assertEqual(failure["outcome"]["value"], inputs["x"]*inputs["y"])

    def test_division_identity_and_remainder_range_in_every_type(self):
        for ty in INTEGERS:
            data = self.export(pair(ty))
            for bits in (32, 64):
                with self.subTest(ty=ty, bits=bits):
                    report = contracts.Program(dict(data, usize_bits=bits)).verify()
                    self.assertEqual(report["solver"]["logic"], "QF_NIA")
                    self.assertEqual(report["functions"][0]["guarantee"], "contract")

    def test_both_minimum_traps_and_zero_have_precise_witnesses(self):
        native_bits = self.export("fn f()->usize ensures out==0 = 0")["usize_bits"]
        for ty in signed.SIGNED:
            for op in ("/", "%"):
                expr = f"fn f(x y:{ty})->{ty} requires y!=0 ensures true = x{op}y"
                problem = self.check(expr, code="out_of_range")
                limit = 1 << ((native_bits if ty == "isize" else int(ty[1:]))-1)
                self.assertEqual(problem["inputs"], {"x": -limit, "y": -1})
                self.assertIn(limit, problem["outcome"].values())
                problem = self.check(expr.replace(" requires y!=0", ""), code="zero_divisor")
                self.assertEqual((problem["inputs"]["y"], problem["outcome"]), (0, {"divisor":0}))

    def test_clauses_require_total_arithmetic_before_substitution(self):
        guarded = "fn f(x y:u8)->u8 requires y==0 || x<=255/y ensures out==x*y = x*y"
        self.check(guarded)
        self.check(guarded.replace("y==0 || x<=255/y", "x<=255/y || y==0"), code="zero_divisor")
        source = "fn f(x y:u8)->u8 requires y>0 requires x/y>0 ensures out==x%y = x%y"
        self.check(source)
        self.check(source.replace("y>0 requires x/y>0", "x/y>0 requires y>0"), code="zero_divisor")
        self.check("fn f(x y:i32)->i32 requires y!=0 ensures out==x/y = x/y", code="negative_divisor")
        self.check("fn f(x:u8)->u8 ensures out>0 && 0/out==0 = 1")
        self.check("fn f(x:u8)->u8 ensures 0/out==0 && out>0 = 1", code="zero_divisor")
        record = """type R = private {a:u8,b:u8} where b!=0 && a/b<2
fn f(r:R)->u8 ensures out<2 = r.a/r.b
"""
        self.check(record)
        self.check(record.replace("b!=0 && ", ""), code="zero_divisor")
        self.check("fn f(x y:u8)->u8 ensures y!=0 ==> out==x/y = if y==0 then 0 else x/y")

    def test_control_flow_loop_heads_and_arbitrary_cells(self):
        src = "fn f(x y:u8)->u8 ensures out==0 = if y==0 then 0 else 0/y"
        self.check(src)
        error = self.check(src.replace("0/y", "0/(y-1)"), code="zero_divisor")
        self.assertEqual(error["inputs"]["y"], 1)
        loop = """fn f(n:usize)->usize requires n<=256 ensures out==0 = {
 let mut acc=0
 for i in 0..n invariant acc==0 && (i==0 || acc/i==0) {
  acc=acc/(i+1)
 }
 acc
}
"""
        report = self.check(loop)
        self.assertEqual(report["solver"]["logic"], "QF_NIA")
        self.check(loop.replace("acc/(i+1)", "acc/i"), code="zero_divisor")
        self.check(loop.replace("i==0 || ", ""), code="zero_divisor")
        text = "fn f(x:Bytes)->u8 ensures out==0 && all(0,x.len,|i| x[i]==0 || 0/x[i]==out) = 0"
        self.assertEqual(self.check(text)["solver"]["logic"], "AUFNIA")
        self.check(text.replace("x[i]==0 || ", ""), code="zero_divisor")
        first = """fn f(in xs:[u32],n:u32)->u32 requires xs.len>0 requires xs[0]>0
 ensures out==n/xs[0] = n/xs[0]"""
        self.assertEqual(self.check(first)["solver"]["logic"], "QF_AUFNIA")

    def test_a_propagated_error_skips_only_later_operands(self):
        source = signed.MARKER + """fn f(x y:u8)->Result[u8,Overflow]
  ensures match out {
    Err(e)=>x<1,
    Ok(value)=>x>=1 && value==x-1+y/x
  }
= if x==0 then Err(Overflow) else Ok((x-1)+y/x)
"""
        # The sum is always in range for these byte inputs. The first
        # form guards explicitly, the second propagates the early error.
        self.check(source)
        self.check(source.replace("if x==0 then Err(Overflow) else Ok((x-1)+y/x)", "Ok((x-?1)?+y/x)"))
        error = self.check(source.replace("if x==0 then Err(Overflow) else Ok((x-1)+y/x)",
                                          "Ok(y/x+(x-?1)?)"), code="zero_divisor")
        self.assertEqual(error["inputs"]["x"], 0)

    def test_calls_old_operands_and_a_witness_at_the_divisor(self):
        source = """fn shrink(mut n:usize,d:usize)->Unit requires d>0
  ensures n==old(n)/d = { n=n/d }
fn f(x y:usize)->usize ensures out==(if y==0 then x else x/y) = {
  let mut v=x
  if y>0 { shrink(mut v,y) }
  v
}
"""
        self.check(source)
        issue = self.check(source.replace("if y>0", "if y>=0"), code="precondition")
        self.assertEqual(issue["arguments"]["d"], 0)
        guarded = "fn f(x y:u8)->u8 ensures out==1 = x/(x-y)"
        self.check(guarded, code="out_of_range")
        wrong = self.check(guarded.replace(" ensures", " requires x>=y ensures"), code="zero_divisor")
        self.assertEqual(wrong["inputs"]["x"], wrong["inputs"]["y"])

    def test_literal_factors_stay_linear_and_unsupported_solve_stops(self):
        source = "fn f(x:u8)->u16 ensures out==2*x = 2*u16(x)"
        self.assertEqual(self.check(source)["solver"]["logic"], "QF_LIA")
        with patch.object(z3.Solver, "check", return_value=z3.unknown):
            self.verify(AREA, "unknown")

    def test_native_division_and_products_on_every_byte_pair(self):
        source = SPLIT.replace("i32", "i8").replace("2147483648", "128")
        source = source.replace("fn main(", """fn wrap(x y:i8)->i8
 ensures out== -128 + (x*y+128)%256 = x *% y
fn sat(x y:i8)->i8
 ensures out==(if x*y< -128 then -128 else if x*y>127 then 127 else x*y) = x *| y
fn main(""")
        code, _ = self.verify(source)
        exe = self.root/"pairs"
        build_c(exe, b"#define main slop_entry\n" + code + b"""
#undef main
int main(void) {
    for (int a=-128;a<=127;a++) for (int b=-128;b<=127;b++) {
        ty_0R0 value=sl_0_split(a,b);
        if (!b || (a==-128 && b==-1)) {
            if (value.tag!=2 || value.data.p_Err.tag!=(!b ? 1 : 2)) return 1;
        } else if (value.tag!=1 || value.data.p_Ok.f_quotient!=a/b ||
                   value.data.p_Ok.f_remainder!=a%b) return 2;
        int raw=a*b;
        int wrapped=((raw+128+65536)%256)-128;
        int clamped=raw>127 ? 127 : raw< -128 ? -128 : raw;
        if (sl_0_wrap(a,b)!=wrapped || sl_0_sat(a,b)!=clamped) return 3;
    }
    return 0;
}
""")
        subprocess.run([exe], timeout=10, check=True)

    def test_real_examples_and_bad_repairs_with_a_warm_proof_cache(self):
        cache = self.root/"cache"
        self.verify(SPLIT, cache=cache)
        proof = self.verify(SPLIT, cache=cache)[1]
        self.assertIn(proof["reuse"]["cache"], ("hit", "bypass"))
        for src, expected in ((SPLIT.replace("if d==0", "if d==1"), "zero_divisor"),
                              (SPLIT.replace("n== -2147483648", "n== -2147483647"), "out_of_range"),
                              (SPLIT.replace("n%d))", "n/d))"), "postcondition")):
            issue = self.verify(src, expected, cache=cache)
            self.assertEqual(issue["function"], "split")
        problem = self.verify(AREA.replace("u64(w)*u64(h)", "u64(w*h)"), "out_of_range")
        w, h = problem["inputs"]["w"], problem["inputs"]["h"]
        self.assertGreater(w*h, 2**32-1)

    def linked_area(self, name, *options):
        self.entry.write_text(AREA)
        report = self.cli(name, self.entry, "--export", "area", "--json", "-o", self.root/name, *options)
        proof = json.loads(report.stdout)["executable_proof"]
        self.assertEqual(proof["functions"][-1]["name"], "area")

    @unittest.skipUnless(native_proof.supported(64), "native code proof required")
    def test_native_product(self):
        self.linked_area("lib")

    @unittest.skipUnless(binary.ZIG, "Zig required")
    def test_webassembly_product(self):
        self.linked_area("wasm", "--zig", binary.ZIG)
