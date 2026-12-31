"""Exercise multiplication in the source and in linked scalar exports."""

from itertools import product
import json
import shutil
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import z3

from lab import (certificates, codeproof, integer_kernel as k, integer_search, linked_integer,
                 product_kernel, replay_terms as rt, test_byte_contracts as binary,
                 test_linked_proof as linked, test_variable_arithmetic as examples,
                 test_verified as builds, test_wasm_proof as fixtures, verified, wasm_proof, x86_proof)
from tools import certify


AREA = builds.EXAMPLES/"area.slop"
SCALE = builds.EXAMPLES/"scale.slop"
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
    def test_ordered_products_use_the_sign_of_the_shared_factor(self):
        a, b, c, width, low = rt.Ints("a b c width low")
        for constraints in ([a <= b, b <= c, width >= 0, a*width > c*width],
                            [a <= b, b <= c, width <= 0, a*width < c*width],
                            [a <= b, b < c, low >= 0, low <= width, a*width > c*width],
                            [a <= b, b <= c, a >= 0, a*a > c*a]):
            raw = rt.encode(constraints)
            proof = integer_search.refutation(product_kernel.Problem(raw, k.Budget()), k.Budget())
            self.assertEqual(proof[0], "ordered")
            problem = product_kernel.Problem(raw, k.Budget())
            problem.refute(proof, k.Budget())
            for bad in (proof[1], ["ordered"], ["ordered", []], ["ordered", proof[1], 1]):
                with self.assertRaises(k.Invalid):
                    problem.refute(bad, k.Budget())
            with self.assertRaises(k.Unsupported):
                problem.ordered_products([{1: 1}], k.Budget(0))

    def test_gaps_add_along_a_chain_before_multiplication(self):
        a, b, c, w = rt.Ints("a b c w")
        for comparison, sign, wrong in (
                (a <= b+1, w >= 0, a*w > c*w),
                (a+1 <= b, w >= 0, a*w+2*w > c*w),
                (a+1 <= b, w <= 0, a*w+2*w < c*w),
                (a <= b, w > 0, a*w >= c*w),
                (a <= b, w < 0, a*w <= c*w)):
            nodes = rt.encode([comparison, b < c, sign, wrong])
            steps = integer_search.refutation(product_kernel.Problem(nodes, k.Budget()), k.Budget())
            product_kernel.Problem(nodes, k.Budget()).refute(steps, k.Budget())
        # The sign of w alone does not justify a strict comparison.
        nodes = rt.encode([a < b, b < c, w >= 0, a*w == c*w])
        result = integer_search.evidence(nodes, k.Budget())
        k.evaluate(nodes, result["witness"])

    def test_product_witness_preserves_an_independent_fallback(self):
        x, y, fallback = rt.Ints("x y fallback")
        for sign in (1, -1):
            raw = rt.encode([sign*(x*y) >= 37, sign*(x*y) <= 40, y == sign*3, fallback == 7])
            problem = product_kernel.Problem(raw, k.Budget())
            symbols = {raw[i][1]: var for i, var in problem.symbols.items()}
            result, = problem.products.values()
            # The relaxation allows a product of magnitude 37. With the
            # other factor fixed at ±3, the real product must be ±39.
            numbers = {symbols["x"]: 2, symbols["y"]: sign*3, symbols["fallback"]: 7, result: sign*37}
            start = [numbers[i] for i in problem.symbols.values()]
            self.assertFalse(k.matches(raw, start))
            values = next(integer_search.adjust_factors(raw, problem, start, numbers, k.Budget()))
            self.assertEqual(dict(zip(symbols, values, strict=True)), {"x": 13, "y": sign*3, "fallback": 7})
            k.evaluate(raw, values)

    def test_order_proof_needs_a_complete_chain_and_a_known_sign(self):
        a, b, c, w = rt.Ints("a b c w")
        order = [a <= b, b <= c, w >= 0, a*w > c*w]
        problem = product_kernel.Problem(rt.encode(order), k.Budget())
        steps = integer_search.refutation(problem, k.Budget())
        # Each modified question has a witness. No previous order step
        # may supply the missing premise or reverse the inequality.
        for term, replacement, witness in ((0, a <= b+1, (1, 0, 0, 1)), (1, b <= c+1, (1, 1, 0, 1)),
                                           (2, w >= -1, (0, 1, 1, -1)), (2, w <= 0, (0, 1, 1, -1)),
                                           (0, a+b <= 0, (1, -1, 0, 1)), (1, b <= 2*c, (2, 2, 1, 1))):
            facts = order.copy()
            facts[term] = replacement
            nodes = rt.encode(facts)
            candidate = product_kernel.Problem(nodes, k.Budget())
            values = dict(zip("abcw", witness, strict=True))
            k.evaluate(nodes, [values[nodes[i][1]] for i in candidate.symbols])
            with self.assertRaises(k.Invalid):
                candidate.refute(steps, k.Budget())
            self.assertIsNotNone(next(integer_search.assignments(candidate, k.Budget()), None))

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

    def test_byte_offsets_are_checked_with_a_saved_order_step(self):
        source = (builds.EXAMPLES / "byte_window.slop").read_text()
        for target in ("native", WASI):
            with self.subTest(target=target):
                self.both(source, target)
                doc = json.loads(self.proof.read_bytes())
                row = next(q for q in doc["questions"] if q.get("refutation", [])[:1] == ["ordered"])
                with patch.object(integer_search, "refutation", side_effect=AssertionError("replay searched")):
                    certify.certify(self.source, compiler=builds.COMPILER, target=target, recheck=self.proof)
                row["refutation"] = row["refutation"][1]
                self.proof.write_text(json.dumps(doc))
                with self.assertRaises(verified.Failure) as refused:
                    certify.certify(self.source, compiler=builds.COMPILER, target=target, recheck=self.proof)
                self.assertEqual(refused.exception.fields["code"], "certificate_invalid")

    def check_offset_fallback(self, kind, bits, *proof):
        # Only the overflow case changes. A reversed or too-long range
        # must still give the fallback in both versions.
        source = builds.EXAMPLES/"byte_window.slop"
        args = ("--export", "offset_or")
        self.check(kind, source, *args, *proof, "-o", self.output)
        changed = source.read_text().replace("else fallback)", "else (if first<=last<=count then 0 else fallback))")
        self.source.write_text(changed.replace("Err(e) => fallback", "Err(e) => 0"))
        issue = self.error(kind, self.source, *args, "--no-z3", "--recheck", self.output, expected="code_mismatch")
        data = issue["inputs"]
        self.assertEqual(issue["witness"], "executable")
        self.assertLessEqual(data["first"], data["last"])
        self.assertLessEqual(data["last"], data["count"])
        self.assertGreaterEqual(data["count"]*data["width"], 1 << bits)
        self.assertNotEqual(data["fallback"], 0)
        self.assertEqual(issue["outcome"], {"out": data["fallback"]})

    @unittest.skipUnless(linked.NATIVE, "native code proof required")
    def test_native_offset_fallback_on_overflow(self):
        source = builds.EXAMPLES/"byte_window.slop"
        if json.loads(self.call("check", source, "--no-z3", "--json").stdout)["usize_bits"] == 64:
            self.check_offset_fallback("lib", 64, "--no-z3")

    @unittest.skipUnless(binary.ZIG, "Zig required")
    def test_wasm_offset_fallback_on_overflow(self):
        self.env["ZIG"] = binary.ZIG
        self.check_offset_fallback("wasm", 32, "--proof", builds.EXAMPLES/"byte_window-wasm.proof")

    def test_factor_sign_is_local_to_the_selected_branch(self):
        source = """pub fn scaled(a b c w:i8)->i32 !{}
  requires a<=b<=c
  ensures (if w<0 then out>=c*w else out<=c*w)
= i32(a)*i32(w)
fn main()->usize !{} ensures out==0 = 0
"""
        self.both(source)
        self.source.write_text(source.replace("out>=c*w", "out<=c*w"))
        with self.assertRaises(verified.Failure) as refused:
            certify.certify(self.source, compiler=builds.COMPILER, output=self.proof, no_z3=True)
        issue = refused.exception.fields
        self.assertEqual(issue["code"], "postcondition")
        data = issue["inputs"]
        self.assertLess(data["w"], 0)
        self.assertGreater(data["a"]*data["w"], data["c"]*data["w"])

    def test_a_missing_upper_bound_has_a_real_product_witness(self):
        original = (builds.EXAMPLES / "byte_window.slop").read_text()
        for target, local in product(("native", WASI), (False, True)):
            with self.subTest(target=target, no_z3=local):
                self.source.write_text(original)
                width = certify.certify(self.source, compiler=builds.COMPILER, target=target, output=self.proof,
                                        no_z3=local)["usize_bits"]
                self.source.write_text(original.replace("first<=last<=count", "first<last", 1))
                with self.assertRaises(verified.Failure) as error:
                    certify.certify(self.source, compiler=builds.COMPILER, target=target, output=self.proof,
                                    no_z3=local)
                issue = error.exception.fields
                self.assertEqual(issue["code"], "out_of_range")
                values = issue["inputs"]
                self.assertLess(values["first"], values["last"])
                total = values["first"]*values["width"]
                self.assertEqual(total, issue["outcome"]["value"])
                self.assertGreater(total, values["count"]*values["width"])
                self.assertLess(values["count"]*values["width"], 1 << width)
                self.assertGreaterEqual(total, 1 << width)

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

    @unittest.skipUnless(linked.NATIVE, "native code proof required")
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

    def test_u64_guard_catches_an_off_by_one_in_the_finished_module(self):
        # Return zero if rate is zero. Otherwise saturate when
        # n > (u64.max - rate) / rate + 1.
        args = ("wasm", SCALE, "--export", "capped", "--proof", SCALE.with_name("scale-wasm.proof"),
                "--recheck", self.output)
        for add, op in ((1, 0x56), (0, 0x56), (2, 0x56), (1, 0x5a), (1, 0x55)):
            body = bytes.fromhex("02 40 20 01 50 45 0d 00 42 00 0f 0b 42 7f 20 01 20 00 7e "
                                 "20 00 20 01 42 7f 85 20 01 80 42") + bytes([add, 0x7c, op, 0x1b])
            self.output.write_bytes(fixtures.module(body, name="capped", inputs=(64,64), result=64))
            if (add, op) == (1, 0x56):
                self.check(*args)
            else:
                failure = self.error(*args, expected="code_mismatch")
                actual = failure["outcome"]["out"]
                n, rate = (failure["inputs"][k] for k in ("n", "rate"))
                self.assertNotEqual(actual, min(n*rate, 2**64-1))

    def test_signed_machine_division_in_an_unsigned_overflow_guard(self):
        # Widen each byte before idiv. Saturate when x > trunc(255/y).
        # Changing jg to jge makes 1*254 return 255. The exact limit
        # 1*255 alone cannot distinguish the two implementations.
        self.source.write_text(policies("u8"))
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source)
        code = bytes.fromhex("40 84 f6 74 1b 31 d2 44 0f b6 c6 b8 ff 00 00 00 "
                             "40 0f b6 cf 41 f7 f8 39 c1 b8 ff 00 00 00 7f 08 "
                             "89 f0 0f af c7 0f b6 c0 c3")
        for local in (True, False):
            spec = codeproof.profile(verified.build_unit(command, no_z3=local)[2], ["sat"])
            x86_proof.Machine(codeproof.Obligation(spec, "sat"), code).verify()
            for at, byte in ((3, 0x75), (12, 253), (26, 254), (30, 0x7d)):
                wrong = code[:at]+bytes([byte])+code[at+1:]
                with self.assertRaises(verified.Failure) as err:
                    x86_proof.Machine(codeproof.Obligation(spec, "sat"), wrong).verify()
                issue = err.exception.fields
                self.assertEqual(issue["code"], "code_mismatch", issue)
                x, y = issue["inputs"]["x"], issue["inputs"]["y"]
                if at == 3:
                    self.assertEqual(y, 0)
                else:
                    self.assertNotEqual(issue["outcome"]["out"], min(x*y, 255))

    def test_two_unsigned_bounds_in_a_single_wasm_comparison(self):
        self.source.write_text("""pub fn fits(x y:u64)->Bool !{}
  ensures out==(x<=4294967295 && y<=4294967295)
= x<=4294967295 && y<=4294967295
"""+fixtures.STATUS)
        cmd = verified.command_for(builds.COMPILER, builds.ROOT, self.source, target=WASI)
        for local in (True, False):
            spec = codeproof.profile(verified.build_unit(cmd, no_z3=local)[2], ["fits"])
            # Exercise both operand orders and both strictness choices.
            for op in (0x54, 0x56, 0x58, 0x5a):
                for width in (31, 32, 33):
                    limit = (1 << width) - int(op >= 0x58)
                    const = b"\x42"+fixtures.uleb(limit)
                    word = bytes.fromhex("20 00 20 01 84")
                    parts = word+const if op in (0x54, 0x58) else const+word
                    raw = fixtures.module(parts+bytes([op]), name="fits", inputs=(64, 64))
                    if width == 32:
                        wasm_proof.validate(raw, spec)
                    else:
                        with self.assertRaises(verified.Failure) as err:
                            wasm_proof.validate(raw, spec)
                        issue = err.exception.fields
                        self.assertEqual(issue["code"], "code_mismatch", issue)
                        x, y = issue["abi_inputs"]
                        self.assertNotEqual(max(x, y) < 2**32, issue["outcome"]["out"])

    def check_unsigned_products(self, command):
        types = ("u8", "u16", "u32", "u64", "usize")
        self.source.write_text("".join(f"""pub fn sat_{ty}(x y:{ty})->{ty} !{{}}
  ensures out==(if x*y>{ty}.max then {ty}.max else x*y)
= x *| y
""" for ty in types)+"""pub fn area(w h:u64)->u64 !{}
  ensures out==(if w<=4294967295 && h<=4294967295 then w*h else 0)
= if w<=4294967295 && h<=4294967295 then w*h else 0
"""+fixtures.STATUS)
        args = [command, self.source, "--export", "area"]
        for ty in types:
            args.extend(("--export", "sat_"+ty))
        # Compare both checkers on the same linked bytes.
        proof = self.check(*args, "--no-z3", "-o", self.output)
        with patch.object(self, "env", dict(self.env, PYTHON=sys.executable)):
            report = json.loads(self.call(*args, "--recheck", self.output, "--json").stdout)
        self.assertEqual(proof["functions"], report["executable_proof"]["functions"])

    @unittest.skipUnless(linked.NATIVE, "native code proof required")
    def test_native_unsigned_products_at_every_width(self):
        if json.loads(self.call("check", AREA, "--no-z3", "--json").stdout)["usize_bits"] == 32:
            self.error("lib", AREA, "--export", "area", "--no-z3", "-o", self.output, expected="code_profile")
            self.assertFalse(self.output.exists())
            return
        for cc in ("cc", "clang"):
            if shutil.which(cc):
                with self.subTest(cc=cc):
                    self.env["CC"] = cc
                    self.check_unsigned_products("lib")

    @unittest.skipUnless(binary.ZIG, "Zig required")
    def test_wasm_unsigned_products_at_every_width(self):
        self.env["ZIG"] = binary.ZIG
        self.check_unsigned_products("wasm")

    def check_scale(self, kind, target):
        args = (kind, SCALE, "--export", "capped", "--export", "scale_or", "--export", "low", "--export", "fits")
        saved = SCALE.with_name("scale-"+target+".proof")
        proof = self.check(*args, "--proof", saved, "-o", self.output)
        self.assertEqual(proof, self.check(*args, "--no-z3", "--recheck", self.output))
        # Exercise the ordinary solver on the same bytes as well.
        env = dict(self.env, PYTHON=sys.executable)
        with patch.object(self, "env", env):
            report = json.loads(self.call(*args, "--recheck", self.output, "--json").stdout)
        self.assertEqual(report["executable_proof"]["functions"], proof["functions"])

    @unittest.skipUnless(linked.NATIVE, "native code proof required")
    def test_native_low_product_and_overflow_paths(self):
        report = json.loads(self.call("check", SCALE, "--no-z3", "--json").stdout)
        if report["usize_bits"] == 64:
            self.check_scale("lib", "native")
        else:
            self.error("lib", SCALE, "--export", "capped", "--proof", SCALE.with_name("scale-native.proof"),
                       "-o", self.output, expected="certificate_context")

    @unittest.skipUnless(binary.ZIG, "Zig required")
    def test_standalone_u64_exports_link_without_wide_multiply_helpers(self):
        self.env["ZIG"] = binary.ZIG
        self.check_scale("wasm", "wasm")
        if binary.NODE:
            subprocess.run([binary.NODE, "-e", """
const assert = require('node:assert/strict')
const module_ = new WebAssembly.Module(require('node:fs').readFileSync(process.argv[1]))
assert.deepEqual(WebAssembly.Module.imports(module_), [])
const f = new WebAssembly.Instance(module_).exports
f._start()
const max = (1n<<64n)-1n
const word = n => BigInt.asUintN(64,n)
for (let i=0n; i<=64n; ++i) {
    for (const b of [word((1n<<i)-1n),word(1n<<i),word((1n<<i)+1n)]) {
        const edge = b ? max/b : max
        for (const a of [0n,1n,max,edge-1n,edge,word(edge+1n)]) {
            const expected = a*b
            assert.equal(f.fits(a,b),Number(expected<=max))
            assert.equal(word(f.capped(a,b)),expected>max?max:expected)
            assert.equal(word(f.low(a,b)),word(expected))
            for (const other of [0n,7n,max])
                assert.equal(word(f.scale_or(a,b,other)),expected>max?other:expected)
        }
    }
}
""", self.output], timeout=20, check=True)
