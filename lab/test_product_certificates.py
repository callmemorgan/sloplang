"""Exercise multiplication in the source and in linked scalar exports."""

from itertools import product
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import z3

from lab import (certificates, integer_kernel as k, integer_search, linked_integer,
                 product_kernel, replay_terms as rt, test_byte_contracts as binary,
                 test_linked_proof as linked, test_variable_arithmetic as examples,
                 test_verified as builds, test_wasm_proof as fixtures, verified, wasm_proof)
from tools import certify


AREA = builds.EXAMPLES/"area.slop"
WASI = "wasm32-wasi"
SAVED = AREA.with_name("area-wasm.proof")
NATIVE = AREA.with_name("area-native.proof")
BRANCH = """pub fn f(n:u16)->u16 ensures out==(if n<=255 then n*n else 0)
= if n<=255 then n*n else 0
fn main()->usize ensures out==0 = 0
"""


def policies(ty):
    lo, hi = ty+".min", ty+".max"
    valid = f"{lo}<=x*y<={hi}"
    return f"""use std.arithmetic.{{Overflow}}
pub fn mult(x y:{ty})->{ty} !{{}}
 requires {valid}
 ensures out==x*y
= x*y
pub fn sat(x y:{ty})->{ty} !{{}}
 ensures out==(if x*y<{lo} then {lo} else if x*y>{hi} then {hi} else x*y)
= x *| y
pub fn wrap(x y:{ty})->{ty} !{{}}
 ensures out=={lo}+(x*y-{lo})%({hi}-{lo}+1)
= x *% y
pub fn try_mul(x y:{ty})->Result[{ty},Overflow] !{{}}
 ensures match out {{ Ok(n)=>n==x*y, Err(e)=>!({valid}) }}
= x *? y
fn main()->usize ensures out==0 = if mult(3,7)==21 then 0 else 1
"""


class ProductRules(unittest.TestCase):
    def test_selector_bounds_and_product_branches_preserve_each_assignment(self):
        x, y = rt.Ints("x y")
        a = rt.If(x < 4, x, x-8)
        b = rt.If(y < 4, y, y-8)
        for i, j in product(range(8), repeat=2):
            m, n = (v if v < 4 else v-8 for v in (i, j))
            raw = rt.encode([0 <= x, x < 8, 0 <= y, y < 8, x == i, y == j,
                             a*b == m*n, a*a == m*m, (a-b)*(a+b) == m*m-n*n,
                             (x*y) % 8 == (a*b) % 8])
            p = product_kernel.Problem(raw, k.Budget())
            self.assertIsNotNone(next(integer_search.assignments(p, k.Budget()), None))
            k.evaluate(raw, [i, j])
            with self.assertRaises(k.Invalid):
                p.refute([], k.Budget())

    def test_mask_of_a_square_cannot_apply_to_a_product_of_different_inputs(self):
        for ops in (rt, z3):
            x, y = ops.Int("x"), ops.Int("y")
            proof = SimpleNamespace(ops=ops)
            for term, expected in ((x*x, lambda a,b: a*a), (x*y, lambda a,b: a*b)):
                for mask in (0, 2, 5, 13, 29, 53, 253, 65533):
                    operands = (term % 2**32, ops.IntVal(mask))
                    for order in (operands, operands[::-1]):
                        result = wasm_proof.binary(proof, 7, 32, *order, ops.BoolVal(True))
                        for i, j in product(range(8), repeat=2):
                            if ops is rt:
                                got = linked_integer.value(result, {"x":i,"y":j})
                            else:
                                got = z3.simplify(z3.substitute(result, (x,z3.IntVal(i)), (y,z3.IntVal(j)))).as_long()
                            self.assertEqual(got, expected(i,j) & mask)


class ProductCertificates(unittest.TestCase):
    setUp = linked.LinkedEvidence.setUp
    call = linked.LinkedEvidence.call
    script = linked.LinkedEvidence.script
    check = linked.LinkedEvidence.check
    error = linked.LinkedEvidence.error

    def both(self, body, target="native"):
        self.source.write_text(body)
        expected = None
        for local in (True, False):
            result = certify.certify(self.source, compiler=builds.COMPILER, target=target, output=self.proof,
                                     no_z3=local)
            self.assertEqual(result["certificate"]["format"], certificates.PRODUCT_FORMAT)
            doc = json.loads(self.proof.read_bytes())
            questions = [(q["question"], "witness" in q) for q in doc["questions"]]
            if expected is not None:
                self.assertEqual(questions, expected)
            expected = questions
        return result

    def test_all_machine_widths_and_overflow_policies(self):
        for ty, target in product(examples.INTEGERS, ("native", WASI)):
            with self.subTest(ty=ty, target=target):
                body = policies(ty)
                info = self.both(body, target)
                bits = info["usize_bits"] if ty.endswith("size") else int(ty[1:])
                bad = "\n".join(s for s in body.splitlines() if "requires" not in s)
                self.source.write_text(bad)
                previous = self.proof.read_bytes()
                with self.assertRaises(verified.Failure) as denied:
                    certify.certify(self.source, compiler=builds.COMPILER, target=target, output=self.proof,
                                    no_z3=True)
                problem = denied.exception.fields
                self.assertEqual(problem["code"], "out_of_range")
                self.assertEqual(problem["outcome"]["value"], problem["inputs"]["x"]*problem["inputs"]["y"])
                lo = -(1 << (bits-1)) if ty.startswith("i") else 0
                self.assertFalse(lo <= problem["outcome"]["value"] < lo+2**bits)
                self.assertEqual(previous, self.proof.read_bytes())

    def test_cells_invariants_and_distributed_products(self):
        for helper in (
            "fn f(in s:[u8],i:usize)->u32 requires i<s.len ensures out==s[0]*s[i] = u32(s[0])*u32(s[i])",
            "fn f(in s:[u16],i:usize)->u32 requires i<s.len ensures out==s[0]*s[i] = u32(s[0])*u32(s[i])",
            "fn f(x y:u16)->u64 ensures out==(x+y)*(x+y)-x*x-y*y = 2*u64(x)*u64(y)",
            "fn f(x y:i16)->i32 requires x==y ensures out==x*x = i32(x)*i32(y)",
            "fn f(x:u16)->u64 ensures out==x*x*x = u64(x)*u64(x)*u64(x)",
            "fn f(i j w h:u16)->usize requires i<h && j<w ensures out==i*w+j && out<h*w = usize(i)*usize(w)+usize(j)",
            """fn f(n:u16)->u32 ensures out==n*n = {
 let mut k:u32=0
 let mut sq:u32=0
 while k<u32(n) invariant k<=n && sq==k*k decreases usize(n)-usize(k) {
    sq=sq+2*k+1
    k=k+1
 }
 sq
}""",
        ):
            self.both(helper+"\nfn main()->usize ensures out==0 = 0\n", WASI)

    def test_witness_must_evaluate_the_real_product_and_replay_needs_no_search(self):
        with patch.object(integer_search, "refutation", side_effect=AssertionError("search")), \
                patch.object(z3, "SolverFor", side_effect=AssertionError("solver")):
            report = certify.certify(AREA, compiler=builds.COMPILER, recheck=SAVED, target=WASI)
        self.assertEqual(report["certificate"]["solver_queries"], 0)
        for i, answer in ((1, {"witness":[3,4,12]}), (4, {"refutation":[]})):
            doc = json.loads(SAVED.read_bytes())
            row = doc["questions"][i]
            doc["questions"][i] = dict(answer, question=row["question"])
            self.proof.write_bytes(certificates.packed(doc))
            self.error("certify", AREA, "--target", WASI, "--recheck", self.proof,
                       expected="certificate_invalid")

    def test_changed_multiply_and_changed_mask_are_rejected_without_running_the_module(self):
        self.env["ZIG"] = "/missing"
        args = ("wasm", AREA, "--proof", SAVED, "--export", "area", "--recheck", self.output)
        for op in (0x7e, 0x7c, 0x7d):
            body = bytes.fromhex("20 00 ad 20 01 ad")+bytes([op])
            self.output.write_bytes(fixtures.module(body, name="area", inputs=(32,32), result=64))
            if op == 0x7e:
                self.check(*args)
            else:
                error = self.error(*args, expected="code_mismatch")
                w, h = error["abi_inputs"]
                self.assertNotEqual(error["outcome"]["out"], w*h)
        self.source.write_text(BRANCH)
        args = ("wasm", self.source, "--no-z3", "--export", "f", "--recheck", self.output)
        # Compute n*n and keep the low 16 bits, or return 0 if the
        # next byte of the original argument is nonzero.
        body = bytes.fromhex("41 00 20 00 20 00 6c 41 fd ff 03 71 20 00 41 80 fe 03 71 1b")
        for bit in (0, 2, 1, 4, 8):
            raw = body[:8]+bytes([body[8]^bit])+body[9:]
            self.output.write_bytes(fixtures.module(raw, name="f"))
            if bit in (0, 2):
                self.check(*args)
            else:
                error = self.error(*args, expected="code_mismatch")
                n = error["inputs"]["n"]
                self.assertNotEqual(error["outcome"]["out"], n*n if n<=255 else 0)

    @unittest.skipUnless(linked.NATIVE, "Linux x86-64 required")
    def test_native_product_with_a_saved_or_fresh_proof(self):
        args = ("lib", AREA, "--export", "area")
        report = json.loads(self.call("check", AREA, "--no-z3", "--json").stdout)
        if report["usize_bits"] == 32:
            # A 64-bit host can also be testing the 32-bit compiler.
            self.error(*args, "--proof", NATIVE, "-o", self.output, expected="certificate_context")
            self.error(*args, "--no-z3", "-o", self.output, expected="code_profile")
            self.assertFalse(self.output.exists())
            return
        original = self.check(*args, "--proof", NATIVE, "-o", self.output)
        self.assertEqual(original["functions"][0]["parameter_types"], ["u32", "u32"])
        self.assertEqual(original, self.check(*args, "--no-z3", "--recheck", self.output))

    @unittest.skipUnless(binary.ZIG, "Zig required")
    def test_wasm_product_with_a_saved_or_fresh_proof(self):
        args = ("wasm", AREA, "--export", "area", "--zig", binary.ZIG)
        original = self.check(*args, "--proof", SAVED, "-o", self.output)
        self.assertEqual(original, self.check(*args, "--no-z3", "--recheck", self.output))
