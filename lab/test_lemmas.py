"""Only a completed proof may supply a lemma to another function."""

import shutil
import unittest
from unittest.mock import patch

from lab import (focus_proof, native_proof, proof_calls, test_byte_contracts as binary,
                 test_focus_proof as focus, test_induction as induction, test_verified as builds, verified)
from tools import certify, library, wasm


HALVES = builds.EXAMPLES / "halves.slop"
SEARCH = builds.EXAMPLES / "lower_bound.slop"
UPPER = builds.EXAMPLES / "upper_half.slop"
POSITIVE = """fn positive(n:u8)->Unit !{} requires n>0 ensures n>=1 = ()
"""
USE = """fn f(x:u8)->u8 ensures out==x = {
 if x>0 { prove positive(x) }
 x
}
"""
MAIN = "fn main()->usize ensures out==0 = if f(1)==1 then 0 else 1\n"


class Lemmas(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    check = focus.FocusProofTests.check
    query = focus.FocusProofTests.query
    verify = induction.InductionTests.verify

    def test_checked_before_use_and_erased_at_the_call(self):
        src = USE + POSITIVE + MAIN
        code, report = self.verify(src)
        by_name = {r["name"]: r for r in report["functions"]}
        self.assertEqual(by_name["positive"]["guarantee"], "lemma")
        self.assertNotIn("warning", by_name["positive"])
        self.assertEqual(by_name["f"]["guarantee"], "contract")
        self.assertEqual(by_name["f"]["calls"], 0)
        call, = by_name["f"]["proof_calls"]
        self.assertEqual((call["kind"], call["callee"]), ("lemma", "positive"))
        self.assertEqual(src[call["start"]:call["end"]], "positive(x)")
        self.assertEqual(self.query("positive", "--callers", proof=False, as_json=False), b"")
        self.assertIn(b"1 lemma", self.query("f", as_json=False))
        self.assertEqual(code, self.verify(src.replace("prove positive(x)", ""))[0])
        # A call outside prove is still an ordinary call, subject to the same precondition.
        _, executed = self.verify(src.replace("prove positive(x)", "positive(x)"))
        self.assertEqual(executed["calls"], report["calls"] + 1)

    def test_empty_domains_and_incorrect_claims_are_never_axioms(self):
        src = USE + POSITIVE + MAIN
        wrong = self.verify(src.replace("ensures n>=1", "ensures n>1"), "postcondition")
        self.assertEqual((wrong["function"], wrong["inputs"]), ("positive", {"n": 1}))
        self.verify(src.replace("n>0", "n>255"), "empty_domain")
        self.verify(src.replace("ensures n>=1 ", ""), "missing_contract")
        self.verify(src.replace("= ()", "= { prove n>1 }"), "assertion")
        self.verify(src.replace("= ()", "= { let y=n+1 }"), "out_of_range")
        self.verify(src.replace("= ()", "= { while true decreases 0 { () } }"), "loop_decrease")
        self.verify(src.replace("= ()", "= positive(n)"), "recursive_call")
        # Even a never-taken use still needs a verified declaration.
        self.verify(src.replace("x>0", "false").replace("n>=1", "false"), "postcondition")

    def test_call_guards_and_before_after_states(self):
        src = POSITIVE + USE
        bad = self.check(src.replace("if x>0", "if x>=0"), code="precondition")
        self.assertEqual((bad["callee"], bad["inputs"], bad["arguments"]), ("positive", {"x": 0}, {"n": 0}))
        self.check(src.replace("positive(x) }", "positive(x) }\n prove x>0"), code="assertion")
        self.check(src.replace("positive(x) }", "positive(x) }\n prove positive(x)"), code="precondition")
        self.check(src.replace("if x>0", "if false").replace("positive(x)", "positive(0)"))
        src = POSITIVE + """fn f(mut x:u8)->Unit requires x>0 ensures x==0 = {
 ghost saved=x
 x=0
 prove positive(saved)
 prove positive(old(x))
}"""
        self.check(src)
        self.check(src.replace("positive(saved)", "positive(x)"), code="precondition")
        self.check(src.replace("positive(saved)", "positive(saved)\n prove x>0"), code="assertion")

    def test_arg_types_mathematical_ranges_and_nested_applications(self):
        src = POSITIVE + USE
        for arg, code in [("x+1", "contract_range"), ("x-2", "contract_range"), ("x-1", "precondition"),
                          ("", "contract_type"), ("true", "expected_integer"), ("x,x", "contract_type")]:
            with self.subTest(arg=arg):
                self.check(src.replace("positive(x)", f"positive({arg})"), code=code)
        src = """fn gt(n:u8)->Bool ensures out==(n>0) = n>0
fn truth(y:Bool)->Unit requires y ensures y==true = ()
fn f(x:u8)->u8 ensures out==x = {
 if x>0 { prove truth(gt(x)) }
 x
}"""
        report = self.check(src)
        self.assertEqual([s["kind"] for s in report["functions"][-1]["proof_calls"]], ["lemma", "equation"])
        self.check(src.replace("gt(x)", "x"), code="expected_bool")
        self.check(src.replace("gt(x)", "gt(x-1)"), code="precondition")
        self.check(src.replace("truth(gt(x))", "gt(x-1)"), code="assertion")
        self.check(src.replace("gt(x)", "gt(x+1)"), code="contract_range")
        self.check(src.replace("gt(x)", "gt(x/(x-1))"), code="zero_divisor")

    def test_only_a_whole_statement_can_use_a_lemma(self):
        for stmt in ("ghost saved=positive(x)", "prove positive(x) && true", "prove !positive(x)",
                     "prove positive(positive(x))", "prove all(0,x,|i| positive(i))"):
            with self.subTest(stmt=stmt):
                self.check(POSITIVE+USE.replace("prove positive(x)", stmt), code="unsupported_proof")
        self.check(POSITIVE+USE.replace("out==x", "positive(x)"), code="unsupported_proof")
        self.check(POSITIVE+USE.replace("ensures out", "requires positive(x) ensures out"),
                   code="unsupported_proof")

    def test_no_effects_owners_or_mutation(self):
        for helper in ("fn positive(mut n:u8)->Unit ensures n==old(n) = ()",
                       "fn positive(in n:Vec[u8])->Unit ensures n.len>=0 = ()",
                       "fn positive(n:u8)->Unit !{state} ensures n>=0 = ()",
                       'fn positive(n:u8)->Unit !{io} ensures stdout==byte(n) = write_byte(n)',
                       'fn positive(n:u8)->Unit ensures stdout=="" = ()'):
            with self.subTest(helper=helper):
                self.check(helper+"\n"+USE, code="unsupported_proof")

    def test_proof_and_runtime_cycles(self):
        chain = """fn below(n:u8)->Unit requires n<255 ensures 1<=n+1<=255 = {
 prove positive(n+1)
}
""" + POSITIVE
        source = chain + USE.replace("if x>0 { prove positive(x)", "if x<255 { prove below(x)") + MAIN
        _, report = self.verify(source)
        self.assertEqual([r["name"] for r in report["functions"] if r["guarantee"] == "lemma"],
                         ["positive", "below"])
        self.verify(source.replace("n>=1", "n>=2"), "postcondition")
        for body in ("prove f(x)", "f(x)"):
            src = f"""fn g(x:u8)->Unit ensures false = {{ {body} }}
fn f(x:u8)->Unit ensures false = {{ prove g(x) }}
"""
            issue = self.check(src, code="unsupported_proof")
            self.assertCountEqual(issue["cycle"], ("g", "f"))
        self.check("fn f(n:u8)->Unit ensures n>0 = { prove f(n) }", code="unsupported_proof")

    def test_generic_calls_and_scope_of_old_and_local_names(self):
        src = POSITIVE + """fn keep[T:Copy](n:T)->T ensures out==n = {
 ghost saved=old(n)
 if n>0 { prove positive(saved) }
 n
}
fn main()->Unit = {
 let a:u8=10
 let b:u16=10
 let p=keep(a)
 let q=keep(b)
}
"""
        issue = self.verify(src, "contract_range")
        self.assertEqual(issue["function"], "keep[u16]")
        self.verify(src.replace("if n>0", "if n>0 && n<=255"))
        self.verify(src.replace("if n>0", "if n>0 && n<=255").replace("n>=1", "saved>=1"), "unknown_name")

    def test_erased_call_uses_the_proved_interface_and_checks_every_premise(self):
        helper = """fn law(n:u8)->Unit requires n>0 requires n<10
 ensures n>=1 ensures 2*n<=18 = ()\n"""
        src = helper+USE.replace("x>0", "x>0 && x<10").replace("positive(x)", "law(x)")+MAIN
        self.verify(src)
        self.verify(src.replace("x<10", "x<=10"), "precondition")
        self.verify(src.replace("x>0", "x>=0"), "precondition")
        self.verify(src.replace("2*n<=18", "2*n<18"), "postcondition")
        # A blocked solver or unfinished proof stops the use.
        with patch.object(proof_calls, "MAX_EXPANSIONS", 0):
            self.verify(src, "proof_limit")
        take = proof_calls.arguments

        def forget(check, site, evaluate, guard):
            check.program.equations.checked.clear()
            return take(check, site, evaluate, guard)

        with patch.object(proof_calls, "arguments", forget):
            self.verify(src, "unsupported_proof")

    def test_dependent_cache_entries_follow_a_lemmas_imports(self):
        helper = self.root / "facts.slop"
        original = """fn gate(n:u8)->Bool ensures out==(n<10) = n<10
pub fn within(n:u8)->Unit requires gate(n) ensures n<=9 = ()
"""
        src = "use facts.{within}\n"+USE.replace("positive", "within").replace("x>0", "x<10")+MAIN
        cache = self.root/"cache"
        helper.write_text(original)
        for _ in range(2):
            _, report = self.verify(src, cache=cache)
            self.assertEqual(next(r["guarantee"] for r in report["functions"] if r["name"]=="within"), "lemma")
        helper.write_text(original.replace("<10", "<9"))
        bad = self.verify(src, "precondition", cache=cache)
        self.assertEqual((bad["function"], bad["inputs"]), ("f", {"x": 9}))
        helper.write_text(original.replace("= ()", "= { prove n<9 }"))
        self.verify(src, "assertion", cache=cache)
        helper.write_text(original.replace("= ()", "= { prove n<10 }"))
        _, repaired = self.verify(src, cache=cache)
        if repaired["reuse"]["cache"] != "bypass":
            self.assertEqual([r["name"] for r in repaired["reuse"]["functions"] if not r["reused"]], ["within"])

    def test_lemma_promises_do_not_replace_output_coverage(self):
        self.verify(POSITIVE+"fn main()->usize = { prove positive(1)\n 1 }", "missing_contract")
        self.verify(POSITIVE+"fn main()->usize ensures true = { prove positive(1)\n 1 }", "vacuous_postcondition")
        self.verify(POSITIVE+"fn main()->usize ensures out==0 = { prove positive(1)\n 1 }", "postcondition")
        _, data = self.verify(POSITIVE+USE+MAIN)
        self.assertNotIn("safety_only", focus_proof.session_result(data))
        self.assertIn("1 lemma", verified.describe(data, False))

    def test_all_promises_are_guarded_and_refer_to_the_argument(self):
        # Inspect the facts added, independently of which of them the
        # solver happens to need on a particular build.
        src = POSITIVE.replace("ensures n>=1", "ensures n>=1 ensures old(n)>0")
        src += USE.replace("x>0", "x>1").replace("positive(x)", "positive(x-1)") + MAIN
        use = proof_calls.use_lemma
        inspected = []

        def observe(check, stmt, env, guard):
            start = len(check.solver.assertions())
            used = use(check, stmt, env, guard)
            if used:
                ops = check.ops
                added = list(check.solver.assertions())[start:]
                self.assertEqual(len(added), 2)
                for fact in added:
                    self.assertTrue(ops.is_implies(fact))
                    self.assertTrue(fact.arg(0).eq(guard))
                    solver = ops.Solver()
                    solver.add(fact.arg(1) != (env["x"] > 1))
                    self.assertEqual(solver.check(), ops.unsat)
                inspected.append(stmt.start)
            return used

        with patch.object(proof_calls, "use_lemma", observe):
            self.verify(src)
        self.assertEqual(inspected, [src.index("prove positive")])

    def test_standalone_lemma_and_multiple_uses(self):
        lemma = self.query("split_fits", entry=HALVES)
        self.assertEqual(lemma["functions"][0]["guarantee"], "lemma")
        for name, entry in (("lower_bound", SEARCH), ("upper_half", UPPER)):
            with self.subTest(name=name):
                result = self.query(name, entry=entry)
                users = [f for f in result["functions"] if f.get("proof_calls")]
                user, = users
                call, = user["proof_calls"]
                self.assertEqual((user["name"], call["kind"], call["callee"]), (name, "lemma", "split_fits"))
                self.assertEqual(call["callee_file"], str(HALVES))
                self.assertIn("requires n>0", self.query(name, entry=entry, proof=False)["context"])
        shutil.copyfile(HALVES, self.root / HALVES.name)
        src = UPPER.read_text()
        for target in ("native", "wasm32-wasi"):
            _, good = self.verify(src, target=target)
            invalid = self.verify(src.replace("n-n/2", "(n+1)/2"), "out_of_range", target=target)
            self.assertEqual(invalid["inputs"]["n"], 2**good["usize_bits"] - 1)
            wrong = self.verify(src.replace("n-n/2", "n/2"), "postcondition", target=target)
            self.assertEqual(wrong["inputs"]["n"] % 2, 1)

    def test_search_needs_sorted_bytes_a_strict_cut_and_progress(self):
        shutil.copyfile(HALVES, self.root / HALVES.name)
        src = SEARCH.read_text()
        for target in ("native", "wasm32-wasi"):
            self.verify(src, target=target)
            bad = self.verify(src.replace("abbc", "abac"), "precondition", target=target)
            self.assertEqual(bad["callee"], "lower_bound")
        issue = self.verify(src.replace("xs[mid]<key", "xs[mid]<=key"), "invariant_step")
        self.assertEqual(issue["witness"], "induction")
        issue = self.verify(src.replace("hi=mid", "hi=mid+1"), "loop_decrease")
        self.assertEqual(issue["outcome"]["before"], issue["outcome"]["after"])
        self.verify(src.replace("split_fits(hi-lo)", "split_fits(hi-lo-1)"), "precondition")
        self.verify(src.replace("lo+(hi-lo)/2", "(hi+lo)/2"), "out_of_range")

    def test_large_index_witness_after_an_inconclusive_search(self):
        import z3
        from lab import contracts, instances, second_tries

        shutil.copyfile(HALVES, self.root / HALVES.name)
        src = SEARCH.read_text()
        prove = contracts.Check.prove

        def interrupt_sum(check, condition, node, code, message, **kwargs):
            if check.fn.name == "lower_bound" and node.kind == "add" and code == "out_of_range":
                with (patch.object(check.solver, "check", return_value=z3.unknown),
                      patch.object(second_tries, "WAYS", ()),
                      patch.object(instances, "impossible", return_value=False)):
                    return prove(check, condition, node, code, message, **kwargs)
            return prove(check, condition, node, code, message, **kwargs)

        for target in ("native", "wasm32-wasi"):
            _, good = self.verify(src, target=target)
            with self.subTest(target=target), patch.object(contracts.Check, "prove", interrupt_sum):
                # Absence of a witness on uniform bytes must never prove
                # anything for arbitrary input, even for a sound sum.
                self.verify(src, "unknown", target=target)
                bad = self.verify(src.replace("lo+(hi-lo)/2", "(hi+lo)/2"), "out_of_range", target=target)
                lo, hi = (bad["loop_heads"][-1]["values"][k] for k in ("lo", "hi"))
                self.assertLess(lo, hi)
                self.assertLessEqual(hi, bad["inputs"]["xs"]["len"])
                self.assertEqual(lo + hi, bad["outcome"]["value"])
                self.assertGreaterEqual(lo + hi, 1 << good["usize_bits"])


class LemmaBuilds(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp

    def test_a_certificate_cannot_hide_a_changed_or_failed_lemma(self):
        shutil.copyfile(UPPER, self.source)
        helper = self.work / HALVES.name
        shutil.copyfile(HALVES, helper)
        certify.certify(self.source, compiler=builds.COMPILER, output=self.output)
        previous = self.output.read_bytes()
        helper.write_text(helper.read_text().replace("ensures n/2<n", "ensures n/2<n-1"))
        with self.assertRaises(verified.Failure) as invalid:
            certify.certify(self.source, compiler=builds.COMPILER, recheck=self.output)
        self.assertEqual(invalid.exception.fields["code"], "certificate_context")
        with self.assertRaises(verified.Failure) as false:
            certify.certify(self.source, compiler=builds.COMPILER, output=self.output)
        self.assertEqual(false.exception.fields["code"], "postcondition")
        self.assertEqual(false.exception.fields["function"], "split_fits")
        self.assertEqual(previous, self.output.read_bytes())

    @unittest.skipUnless(native_proof.supported(64), "native code proof required")
    def test_linked_integer_checks_include_the_lemma(self):
        proof = self.work/"upper.proof"
        report = certify.certify(UPPER, compiler=builds.COMPILER, output=proof, library="upper_half")
        if report["usize_bits"] != 64:
            # A 64-bit test runner can be driving a 32-bit Slop compiler.
            for saved in (None, proof):
                with self.assertRaises(verified.Failure) as caught:
                    library.build(UPPER, ["upper_half"], compiler=builds.COMPILER, proof=saved, output=self.output)
                self.assertEqual(caught.exception.fields["code"], "code_profile")
            return
        native = library.build(UPPER, ["upper_half"], compiler=builds.COMPILER, cc="cc", output=self.output)
        again = library.build(UPPER, ["upper_half"], compiler=builds.COMPILER, proof=proof, recheck=self.output)
        self.assertEqual(native["executable_proof"]["functions"], again["executable_proof"]["functions"])
        self.assertEqual(again["executable_proof"]["checker"], "integer_kernel")
        self.assertEqual(again["certificate"]["solver_queries"], 0)

    @unittest.skipUnless(binary.ZIG, "Zig required to link WebAssembly")
    def test_webassembly_checks_upper_half_with_and_without_the_solver(self):
        proof = self.work/"upper.proof"
        certify.certify(UPPER, compiler=builds.COMPILER, output=proof, target=wasm.TARGET)
        opts = dict(root=None, compiler=builds.COMPILER, exports=["upper_half"], zig=binary.ZIG)
        linked = wasm.build(UPPER, self.output, **opts)
        replay = wasm.build(UPPER, None, proof=proof, recheck=self.output, **opts)
        self.assertEqual(linked["executable_proof"]["functions"], replay["executable_proof"]["functions"])
        self.assertEqual(replay["executable_proof"]["checker"], "integer_kernel")
        self.assertEqual(replay["certificate"]["solver_queries"], 0)
