"""Check division proofs against actual signs, trap paths and instruction changes."""

from fractions import Fraction
from itertools import product
import json
import unittest
from unittest.mock import patch

import z3

from lab import (certificates, codeproof, contracts, division_kernel, integer_kernel as k,
                 integer_search, integer_terms, linked_integer, prove_integers, replay_terms as rt,
                 test_byte_contracts as binary, test_code_division as guards,
                 test_linked_proof as linked, test_variable_arithmetic as examples,
                 test_verified as builds, verified)
from tools import certify


WASI = "wasm32-wasi"
MAIN = "\nfn main()->usize ensures out==0 = 0\n"


class DivisionRules(unittest.TestCase):
    def test_the_sign_is_part_of_the_quotient_expression(self):
        x, d = z3.Ints("x d")
        q, r = contracts.truncating_division(z3, x, d)
        u, v = rt.Ints("x d")
        quotient, remainder = contracts.truncating_division(rt, u, v)
        self.assertEqual(integer_terms.encode([q*d+r == x])[0], rt.encode([quotient*v+remainder == u]))
        magnitude = z3.Abs(x)/z3.Abs(d)
        for wrong in (z3.If((x < 0) != (d < 0), magnitude, -magnitude),
                      z3.If((x < 0) == (d < 0), magnitude, magnitude)):
            self.assertNotIn("quot", [row[0] for row in integer_terms.encode([wrong == x])[0]])

    def test_each_generated_clause_follows_from_mathematical_division(self):
        # Include both quotients, a remainder and an independent product
        # so that mixed operations and the overflow guard are exercised.
        # Leave the input variables unbounded and the final claim true.
        nodes = [("Int", "n"), ("Int", "d"), ("Int", "x"), ("div", 0, 1),
                 ("mod", 0, 1), ("quot", 0, 1), ("*", 1, 2), ("-", 0, 1),
                 ("div", 7, 1), ("mod", 7, 1), ("neg", 1), ("div", 0, 10),
                 ("mod", 0, 10), ("bool", True)]
        problem = division_kernel.InstructionProblem(nodes, k.Budget())
        ctx = z3.Context()
        n, d, x, q, r = z3.Ints("n d x q r", ctx)
        # Out of domain, even an arbitrary quotient must remain possible.
        facts = [z3.Implies(d != 0, prove_integers.truncation(n, d, q, r))]
        values = {0: 1, **dict(zip(problem.symbols.values(), (n, d, x), strict=True))}
        for (signed, dividend, divisor), (quotient, remainder) in problem.divisions.items():
            var, = quotient
            if signed:
                values[var] = q
                continue
            # Let the two divisions choose their results independently.
            # The rules must establish the relationship from their definitions.
            value = sum(values[i]*w for i, w in dividend)
            whole, rest = z3.Ints(f"whole{var} rest{var}", ctx)
            den = sum(values[i]*w for i, w in divisor)
            facts.append(z3.Implies(den > 0, z3.And(value == whole*den+rest, rest >= 0, rest < den)))
            rem, = remainder
            values[var], values[rem] = whole, rest
        for (a, b), var in problem.products.items():
            values[var] = values[a]*values[b]
        atoms = {1: z3.BoolVal(True, ctx)}
        for atom, form in problem.bounds.items():
            atoms[atom] = sum(values[i]*w for i, w in form.items()) <= 0
        for clause in problem.clauses:
            rule = z3.Or(*(atoms[i] if i > 0 else z3.Not(atoms[-i]) for i in clause))
            # Eliminate the shared dividend before nonlinear search.
            solver = z3.Then("simplify", "propagate-values", "solve-eqs", "smt", ctx=ctx).solver()
            solver.set(rlimit=400_000, random_seed=0)
            solver.add(*facts, z3.Not(rule))
            self.assertEqual(solver.check(), z3.unsat, rule)

    def test_every_small_nonzero_divisor_preserves_the_actual_assignment(self):
        x, d = rt.Ints("x d")
        q, r = contracts.truncating_division(rt, x, d)
        for n, divisor in product(range(-5, 6), repeat=2):
            if not divisor:
                continue
            expected = int(Fraction(n, divisor))
            facts = [x == n, d == divisor, q == expected, r == n-expected*divisor]
            if divisor > 0:
                whole, rest = divmod(n, divisor)
                facts.extend((x/d == whole, x%d == rest, (x*d <= x) == (x <= x/d)))
            nodes = rt.encode(facts)
            k.evaluate(nodes, [n, divisor])
            problem = division_kernel.Problem(nodes, k.Budget())
            self.assertIsNotNone(next(integer_search.assignments(problem, k.Budget()), None))
            with self.assertRaises(k.Invalid):
                problem.refute([], k.Budget())

    def test_signed_product_limits_reverse_only_for_the_right_signs(self):
        a, d, x = rt.Ints("a d x")
        q = rt.trunc_div(a, d)
        for numerator, denominator, comparison, bound in (
                (a >= 0, d > 0, x <= q, x*d <= a),
                (a >= 0, d < 0, x >= q, x*d <= a),
                (a < 0, d > 0, x >= q, x*d >= a),
                (a < 0, d < 0, x <= q, x*d >= a)):
            # Neither the signs of x nor word-size bounds are assumptions.
            nodes = rt.encode([numerator, denominator, comparison != bound])
            proof = integer_search.refutation(division_kernel.InstructionProblem(nodes, k.Budget()), k.Budget())
            division_kernel.InstructionProblem(nodes, k.Budget()).refute(proof, k.Budget())
        # With d=0 even a quotient inconsistent with the product must stay
        # possible in the relaxation. The trap check is a separate obligation.
        for n, wrong in ((1, -1), (-1, 1)):
            nodes = rt.encode([a == n, d == 0, x == 0, q == wrong, x*d == 0])
            problem = division_kernel.InstructionProblem(nodes, k.Budget())
            self.assertIsNotNone(next(integer_search.assignments(problem, k.Budget()), None))

    def test_no_value_for_an_undefined_division_can_justify_a_witness(self):
        d = rt.Int("d")
        for term in (rt.IntVal(7)/d, rt.IntVal(7)%d, rt.trunc_div(7, d)):
            with self.assertRaises(k.Unsupported):
                k.value_of(rt.encode_value(term), [0])
            for n in (-5, 0, 5):
                claim = term == n
                for test in (claim, rt.Not(claim), rt.If(d == 0, claim, True)):
                    self.assertFalse(k.matches(rt.encode([test]), [0]))
                for test in (rt.Or(d == 0, claim), rt.Implies(d != 0, claim),
                             rt.If(d == 0, True, claim), rt.Not(rt.And(claim, d != 0))):
                    k.evaluate(rt.encode([test]), [0])
                # Neither a signed nor an unsigned quotient is constrained
                # by the division rules when d is zero.
                problem = division_kernel.Problem(rt.encode([d == 0, claim]), k.Budget())
                self.assertIsNotNone(next(integer_search.assignments(problem, k.Budget()), None))


class ReplayGuards(guards.DivisionGuards, unittest.TestCase):
    def spec(self, bits=32):
        self.source.write_text(guards.arithmetic(bits))
        cmd = verified.command_for(builds.COMPILER, builds.ROOT, self.source, target=WASI)
        return codeproof.profile(verified.build_unit(cmd, no_z3=True)[2], guards.NAMES)

    def test_operand_substitution_must_prove_equality_on_its_path(self):
        proof = codeproof.Obligation(self.spec(64), "ratio")
        n = proof.inputs["n"]
        low = proof.raw[0] % 2**32
        self.assertTrue(linked_integer.operand(proof, low, n < 2**32).eq(n))
        self.assertTrue(linked_integer.operand(proof, low, n <= 2**32).eq(low))
        self.assertTrue(proof.operand(low).eq(low))
        with patch.object(integer_search, "refutation", return_value=[]):
            self.assertTrue(linked_integer.operand(proof, low, n <= 2**32).eq(low))


class DivisionCertificates(unittest.TestCase):
    setUp = linked.LinkedEvidence.setUp
    call = linked.LinkedEvidence.call
    script = linked.LinkedEvidence.script
    check = linked.LinkedEvidence.check
    error = linked.LinkedEvidence.error

    def both(self, body, target="native"):
        self.source.write_text(body+MAIN)
        expected = None
        for local in (True, False):
            result = certify.certify(self.source, compiler=builds.COMPILER, target=target,
                                     output=self.proof, no_z3=local)
            self.assertEqual(result["certificate"]["format"], certificates.DIVISION_FORMAT)
            rows = json.loads(self.proof.read_bytes())["questions"]
            questions = [(q["question"], "witness" in q) for q in rows]
            if expected is not None:
                self.assertEqual(questions, expected)
            expected = questions
        return result

    def test_all_widths_reconstruct_the_dividend_with_a_bounded_remainder(self):
        for ty, target in product(examples.INTEGERS, ("native", WASI)):
            with self.subTest(ty=ty, target=target):
                result = self.both(examples.pair(ty), target)
                bits = result["usize_bits"] if ty.endswith("size") else int(ty[1:])
                if ty.startswith("i"):
                    for op in ("/", "%"):
                        body = f"fn f(x d:{ty})->{ty} requires d!=0 ensures true = x{op}d"
                        self.source.write_text(body+MAIN)
                        with self.assertRaises(verified.Failure) as caught:
                            certify.certify(self.source, compiler=builds.COMPILER, target=target,
                                            output=self.proof, no_z3=True)
                        error = caught.exception.fields
                        self.assertEqual(error["code"], "out_of_range")
                        self.assertEqual(error["inputs"], {"x": -(1 << (bits-1)), "d": -1})

    def test_guards_in_contracts_and_arbitrary_cells(self):
        self.both("fn f(x y:u8)->u8 requires y==0 || x<=255/y ensures out==x*y = x*y")
        self.both("fn f(in s:[i32],n:i32)->i32 requires s.len>0 requires s[0]>0 "
                  "ensures out==trunc_div(n,s[0]) = n/s[0]")
        self.both("fn f(x:Bytes)->u8 ensures out==0 && all(0,x.len,|i| x[i]==0 || 0/x[i]==out) = 0")
        for condition, diagnostic in (("x<=255/y || y==0", "zero_divisor"),
                                      ("y!=0", "out_of_range")):
            self.source.write_text(f"fn f(x y:u8)->u8 requires {condition} ensures out==x*y = x*y"+MAIN)
            self.error("check", self.source, "--no-z3", expected=diagnostic)

    def test_positive_measure_decreases_only_above_a_unit_divisor(self):
        body = """fn f(x y:usize)->usize requires y>1 ensures out==0 = {
 let mut n=x
 while n>0 invariant n<=x decreases n { n=n/y }
 n
}"""
        self.both(body, WASI)
        self.source.write_text(body.replace("y>1", "y>0")+MAIN)
        issue = self.error("check", self.source, "--no-z3", expected="loop_decrease")
        self.assertEqual(issue["inputs"]["y"], 1)
        self.assertEqual(issue["outcome"]["before"], issue["outcome"]["after"])

    def test_nested_result_and_corrupt_refutation(self):
        source = builds.EXAMPLES/"split.slop"
        proof = source.with_name("split-wasm.proof")
        opts = dict(target=WASI, compiler=builds.COMPILER)
        with patch.object(integer_search, "refutation", side_effect=AssertionError):
            report = certify.certify(source, recheck=proof, **opts)
            self.assertEqual(report["certificate"]["solver_queries"], 0)
        doc = json.loads(proof.read_bytes())
        row = max(doc["questions"], key=lambda q: len(str(q.get("refutation", []))))
        row["refutation"] = []
        self.proof.write_bytes(certificates.packed(doc))
        with self.assertRaises(verified.Failure) as caught:
            certify.certify(source, recheck=self.proof, **opts)
        self.assertEqual(caught.exception.fields["code"], "certificate_invalid")

    def compare(self, command, saved, *flags):
        args = (command, guards.DIVIDE, "--export", "divide_or", *flags)
        original = self.check(*args, "--proof", guards.DIVIDE.with_name(saved), "-o", self.output)
        self.assertEqual(original, self.check(*args, "--no-z3", "--recheck", self.output))
        self.source.write_text(guards.DIVIDE.read_text().replace("then fallback", "then 7"))
        result = self.error(command, self.source, "--export", "divide_or", "--no-z3",
                            "--recheck", self.output, expected="code_mismatch")
        case = result["inputs"]
        self.assertTrue(case["d"] == 0 or (case["n"], case["d"]) == (-2**31, -1))
        self.assertNotEqual(case["fallback"], 7)

    @unittest.skipUnless(binary.ZIG, "Zig required")
    def test_saved_wasm_contract_and_changed_fallback(self):
        self.compare("wasm", "divide_or-wasm.proof", "--zig", binary.ZIG)

    @unittest.skipUnless(linked.NATIVE, "native code proof required")
    def test_saved_native_contract_and_changed_fallback(self):
        report = json.loads(self.call("check", guards.DIVIDE, "--no-z3", "--json").stdout)
        if report["usize_bits"] == 32:
            self.error("lib", guards.DIVIDE, "--export", "divide_or", "--no-z3",
                       "-o", self.output, expected="code_profile")
            return
        self.compare("lib", "divide_or-native.proof")
