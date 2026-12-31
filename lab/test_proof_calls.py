"""Checked equations in specifications, including imports and transitive reuse."""

from copy import deepcopy
import shutil
import unittest
from unittest.mock import patch

import z3

from lab import (contracts, focus_proof, native_proof, proof_calls, test_byte_contracts as binary,
                 test_focus_proof as focus, test_induction as induction, test_verified as builds, verified)
from tools import certify, library, wasm


PAGES = builds.EXAMPLES/"pages.slop"
NEXT = """fn step(x:u8)->u8 !{} requires x<255 ensures out==x+1 = x+1
"""
PREDICATE = """fn small(x:u8)->Bool !{} ensures out==(x<10) = x<10
"""
CHAIN = PREDICATE+"""fn middle(n:u8)->Bool ensures out==small(n) = small(n)
fn consumer(y:u8)->Bool ensures out==(y<10) = middle(y)
fn main()->Unit = ()
"""


class ProofCalls(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    query = focus.FocusProofTests.query
    check = focus.FocusProofTests.check
    verify = induction.InductionTests.verify

    def test_equations_are_checked_before_use_and_never_run(self):
        source = """fn f(x:u8)->Bool ensures out==small(x) = {
 ghost saved=small(x)
 prove small(x)==saved
 x<10
}
""" + PREDICATE + "fn main()->Unit = ()"
        code, report = self.verify(source)
        self.assertEqual(report["calls"], 0)
        by_name = {f["name"]: f for f in report["functions"]}
        calls = by_name["f"]["proof_calls"]
        self.assertEqual([source[c["start"]:c["end"]] for c in calls], ["small(x)"]*3)
        self.assertTrue(all(c["callee"]=="small" and c["file"]==str(self.entry) for c in calls))
        self.assertIn(b"3 proof calls", self.query("f", as_json=False))
        raw, _ = self.verify("fn f(x:u8)->Bool ensures out==(x<10) = { x<10 }\n"+
                             PREDICATE+"fn main()->Unit = ()")
        self.assertEqual(code, raw)
        wrong = source.replace("= x<10", "= x<9")
        failure = self.check(wrong, code="postcondition")
        self.assertEqual((failure["function"], failure["inputs"]), ("small", {"x": 9}))

    def test_argument_types_ranges_and_preconditions(self):
        source = NEXT+"""fn f(n:u8)->u8 ensures out==(if n<255 then step(n) else 0)
= if n<255 then n+1 else 0
"""
        self.check(source)
        error = self.check(source.replace("if n<255 then step(n) else 0", "step(n)"), code="precondition")
        self.assertEqual((error["inputs"], error["arguments"], error["callee"], error["goal"]),
                         ({"n": 255}, {"x": 255}, "step", "requires x<255"))
        for arg, code in (("", "contract_type"), ("true", "expected_integer"),
                          ("n,1", "contract_type"), ("n-1", "contract_range"),
                          ("n+2", "contract_range"), ("n+1", "precondition")):
            with self.subTest(arg=arg):
                self.check(source.replace("step(n)", "step("+arg+")"), code=code)
        self.check("fn invert(x:Bool)->Bool ensures !x==out = !x\n"
                   "fn f(b:Bool)->Bool ensures out==invert(b) = !b")
        self.check("fn invert(x:Bool)->Bool ensures out== !x = !x\n"
                   "fn f()->Bool ensures out==invert(1) = true", code="expected_bool")

    def test_an_argument_can_depend_on_a_range(self):
        # Evaluating this argument for one failing case still leaves the range to decide.
        source = """fn big(n:u8)->Bool ensures out==(n>9) = n>9
fn f(in xs:[u8],h:usize)->Bool requires h<100
  ensures big(if all(0,xs.len,|i| (i*2+h)%6!=1) then 99 else 300) = true
"""
        self.entry.write_text(source)
        for flags in ((), ("--no-z3",)):
            error = self.query("f", *flags, expect=1)
            self.assertEqual((error["code"], error["outcome"]), ("contract_range", {"n": 300}), error)
            xs, h = (error["inputs"][name] for name in ("xs", "h"))
            self.assertTrue(any((i*2+h) % 6 == 1 for i in range(xs["len"])), error)
        # A Boolean argument has to show the right answer for these inputs too.
        for claim, holds in (("i<h", True), ("i+h!=9", False)):
            self.entry.write_text(f"""fn big(b:Bool,n:u8)->Bool requires n<9 ensures out==b = b
fn f(in xs:[u8],h:usize)->Bool requires h==8 && xs.len==4
  ensures big(all(0,xs.len,|i| {claim}),9) = true
""")
            for flags in ((), ("--no-z3",)):
                error = self.query("f", *flags, expect=1)
                self.assertEqual((error["code"], error["arguments"]), ("precondition", {"b": holds, "n": 9}), error)

    def test_a_range_that_an_argument_repeats_is_decided_once(self):
        # A nested call can use its argument twice. That doubles the paths to a range, not the ranges.
        i, term = z3.Int("i"), z3.BoolVal(True)
        for k in range(12):
            above, beyond = (z3.ForAll(i, z3.Implies(i > k, i > limit)) for limit in (k, k+1))
            term = z3.If(above, z3.Or(term, beyond), z3.And(term, beyond))
        with patch.object(z3, "Solver", wraps=z3.Solver) as solver:
            self.assertTrue(z3.is_true(contracts.settled(z3, term)))
        self.assertEqual(solver.call_count, 24)

    def test_long_chains_of_products_get_an_answer(self):
        # Without names Z3 multiplies the steps out and never comes back.
        steps = "".join(f" let a{i+1}=a{i}*%a{i}+%1\n" for i in range(25))
        source = "fn f(x:u32)->u32 ensures {} = {{\n let a0=x\n"+steps+" {}\n}}"
        self.check(source.format("out<100", "a25%100"))
        error = self.check(source.format("out==7", "a25"), code="postcondition")
        n = error["inputs"]["x"]
        for _ in range(25):
            n = (n*n+1) % 2**32
        self.assertEqual(error["outcome"], {"out": n})
        # The remainder of a name can be 5. That says nothing about the product.
        self.check(source.format("out!=5", "a25"), code="unknown")

    def test_guarded_domain_in_a_specification_is_not_the_caller_domain(self):
        source = NEXT+"""fn f(x:u8)->u8 requires x<255 && step(x)>0 ensures out==step(x) = x+1"""
        self.check(source)
        self.check(source.replace("x<255 && step(x)>0", "step(x)>0 && x<255"), code="precondition")
        self.check(NEXT+"fn f()->u8 ensures out==1 = { if false { prove step(255)==2 }\n 1 }")
        # An equation is checked over arbitrary possible outputs, even if
        # this particular implementation never returns the invalid value.
        self.check(NEXT+"fn f()->u8 ensures step(out)==2 = 1", code="precondition")
        self.check(NEXT+"fn f()->u8 ensures out<255 && step(out)==2 = 1")

    def test_ghost_scope_quantifiers_loops_and_old(self):
        source = NEXT+"""fn f(mut x:u8)->Unit requires x<255 ensures x==step(old(x)) = {
 ghost saved=step(x)
 x=x+1
 prove x==saved
}"""
        self.check(source)
        self.check(source.replace("prove x==saved", "prove x==step(x)"), code="precondition")
        quantified = NEXT+"""fn f(n:u8)->u8 ensures all(0,n,|i| step(i)<=out) && out==n = n"""
        self.check(quantified)
        self.check(quantified.replace("all(0,n,", "all(0,n+1,"), code="precondition")
        loop = """fn fits(i n:usize)->Bool ensures out==(i<=n) = i<=n
fn f(n:usize)->usize ensures out==n = {
 let mut i=0
 while i<n invariant fits(i,n) decreases n-i { i=i+1 }
 i
}"""
        self.check(loop)
        self.check(loop.replace("fits(i,n)", "fits(i+1,n)"), code="invariant_entry")
        self.check(loop.replace("fits(i,n)", "fits(i,n+1)"), code="contract_range")

    def test_no_weak_impure_or_ambiguous_definitions(self):
        use = "\nfn f(x:u8)->u8 ensures out==other(x) = x"
        for helper, code in [
            ("fn other(x:u8)->u8 = x", "missing_equation"),
            ("fn other(x:u8)->u8 ensures out>=x = x", "missing_equation"),
            ("fn other(x:u8)->u8 ensures out==out = x", "missing_equation"),
            ("fn other(x:u8)->u8 ensures out==out+0 = x", "missing_equation"),
            ("fn other(mut x:u8)->Unit ensures x==old(x) = ()", "unsupported_proof"),
            ('fn other(x:u8)->u8 !{io} ensures out==x ensures stdout=="a" = { print_bytes("a")\n x }',
             "unsupported_proof"),
            ("fn other(x:u8)->Unit ensures x==x = ()", "unsupported_proof"),
        ]:
            with self.subTest(helper=helper):
                self.check(helper+use, code=code)
        self.check("fn other(x:u8)->u8 ensures x==out ensures out>=x = x"+use)

    def test_imported_operators_in_contracts_and_record_rules(self):
        (self.root / "helpers.slop").write_text("pub fn contains[T:Copy](s:Bytes,c:T)->Bool ensures out==true = true\n")
        for use in ("helpers. {contains}", "helpers.// comment\n { contains }"):
            with self.subTest(use=use):
                self.check(f'use {use}\nfn f(s:Bytes)->Bool ensures !contains("b",97) && out = contains("b",u8(97))',
                           code="operator_shadow")
        (self.root / "helpers.slop").write_text("pub fn contains(s:Bytes,c:u8)->Bool ensures out==true = true\n")
        self.check("""use helpers. {contains}
type R = private {n:u8} where !contains("ab",n)
fn f(n:u8)->u8 requires n==99 ensures out==n = { let r=R(n)
 r.n }""", code="operator_shadow")

    def test_no_declaration_can_look_like_a_contract_operator(self):
        # Rounds up, although the contract of pages means the operator, which rounds down.
        up = "pub fn trunc_div(n d:u8)->u8 ensures out==(if n==0 then 0 else 1) = if n==0 then 0 else 1\n"
        pages = "fn f(n:u8)->u8 ensures out==trunc_div(n,255) = n/255\n"
        # Spaces, comments and line breaks can surround any part of an import.
        uses = ("round.{lower,trunc_div}", "round. {trunc_div}", "round .{trunc_div}",
                "round\n .\n {lower,\n trunc_div}", "// {lower}\n round // {lower}\r.\n{ trunc_div }")
        for source in (up+pages, pages+up.replace("pub ", ""), *(f"use {use}\n{pages}" for use in uses)):
            (self.root/"round.slop").write_text(up+"pub fn lower(n:u8)->u8 = n\n")
            with self.subTest(source=source):
                error = self.check(source, code="operator_shadow")
                self.assertIn("trunc_div is a built-in operator", error["message"])
                self.assertEqual(source[error["start"]:error["end"]], "trunc_div(n,255)")
        # A number can end right where the next declaration starts, and a word can end in fn.
        for before in ("fn zero()->u8 = 0", "fn myfn()->u8 = 0\nfn zero(my0fn:u8)->u8 = my0fn\n"):
            with self.subTest(before=before):
                self.check(before+up.replace("pub ", "")+pages, code="operator_shadow")
                self.check(before+"type trunc_div = {n:u8,d:u8}\n"+pages, code="operator_shadow")
        for name, claim in (("trunc_rem", "out==trunc_rem(n,1)"), ("byte", 'n!=65 || byte(n)=="A"'),
                            ("decimal", 'n!=7 || decimal(n)=="7"'), ("concat", 'concat("a","b")=="ab"'),
                            ("all", "all(0,n,|i| i<n)")):
            with self.subTest(name=name):
                source = f"fn f(n:u8)->u8 ensures {claim} = 0\n"
                self.check(source)
                self.check(f"fn {name}(n:u8)->u8 = n\n"+source, code="operator_shadow")
        # Where a constructor cannot stand, a type or a case of that name does not turn into the operator either.
        for kind in ("trunc_div = {n:u8,d:u8}", "trunc_div = Up | Down", "Pair = trunc_div(u8) | Other"):
            with self.subTest(kind=kind):
                self.check(f"type {kind}\n"+pages, code="operator_shadow")
        for call, claim in (("contains", 'contains("ab",97)'), ("starts_with", 'starts_with("ab",0,"a")'), ("widen", "widen(n)==n"),
                            ("is_ascii", 'is_ascii("a")'), ("ascii_eq", 'ascii_eq("a","A")')):
            with self.subTest(call=call):
                source = f"fn f(n:u8)->u8 ensures {claim} = n\n"
                self.check(source)
                # A claim cannot follow a generic function, and a case of that name builds a value.
                own = f"fn {call}[T:Copy](x:T)->T ensures out==x = x\nfn g(n:u8)->u8 ensures out==n = {call}(n)\n"
                self.check(own+source, code="operator_shadow")
                self.entry.write_text(f"type Pair = {call}(u8) | Other\n"+source)
                self.assertIn(self.query("f", expect=1)["code"], ("contract_type", "expected_integer"))
        self.check("fn trailing_zeros[T:Copy](n:T)->T ensures out==n = n\n"
                   "fn g(n:u8)->u8 = trailing_zeros(n)\nfn f()->Unit ensures trailing_zeros(u64(1))==0 = ()",
                   code="operator_shadow")
        never = "fn contains(a:Bytes,b:u8)->Bool ensures out==false = false\n"
        self.check(never+'fn f()->Bool ensures out==contains("a",97) ensures !out = contains("a",97)\n')
        self.check(never+'fn f()->Bool ensures contains("a",97) = true\n', code="postcondition")
        self.check(never+'fn f()->Bool ensures out = contains("a",97)\n', code="postcondition")
        self.check('fn count_byte(a:Bytes,b:u8)->usize ensures out==3 = 3\nfn f()->Unit ensures count_byte("a",97)==1 = ()\n',
                   code="operator_shadow")
        self.check("type byte = {n:u8}\nfn f(n:u8)->u8 ensures out==n = { prove byte(n)!=byte(300)\n n }\n")
        # The name is fine if no contract beside it uses the operator, and so is mentioning it.
        (self.root/"round.slop").write_text("pub fn round(n:u8)->u8 ensures out==trunc_div(n,1) = n\n")
        self.check(up+"fn f(n:u8)->u8 ensures out==n = n\n")
        self.check("use round.{round}\n"+up+"fn f(n:u8)->u8 ensures out==round(n) = n\n")
        self.check('// Like fn trunc_div, but use round.{trunc_div} elsewhere.\n'+pages+
                   'fn text()->Bytes = "fn trunc_div(n:u8)->u8"\n')

    def test_cycles_through_specs_and_implementations_are_rejected(self):
        for g in ("ensures out==f(x) = x", "ensures out==x = f(x)",
                  "ensures out==x = { prove x==f(x)\n x }"):
            with self.subTest(g=g):
                error = self.check("fn f(x:u8)->u8 ensures out==g(x) = x\nfn g(x:u8)->u8 "+g,
                                   code="unsupported_proof")
                self.assertCountEqual(error["cycle"], ("f", "g"))
        issue = self.check("fn f(x:u8)->u8 ensures out==f(x) = x", code="unsupported_proof")
        self.assertEqual(issue["cycle"], ["f"])

    def test_cached_equations_follow_transitive_interface_changes(self):
        cache = self.root/"cache"
        self.verify(CHAIN, cache=cache)
        _, report = self.verify("\n"+CHAIN, cache=cache)
        self.assertIn(report["reuse"]["cache"], ("hit", "bypass"))
        # Only the innermost predicate changes. Both its body and promise
        # still agree. The outer caller must prove its own contract again.
        other = CHAIN.replace(PREDICATE, PREDICATE.replace("<10", "<9"))
        issue = self.verify(other, "postcondition", cache=cache)
        self.assertEqual((issue["function"], issue["inputs"]), ("consumer", {"y": 9}))
        # A change to just the implementation invalidates its own proof.
        _, report = self.verify(CHAIN.replace("= x<10", "= x<=9"), cache=cache)
        if report["reuse"]["cache"] != "bypass":
            self.assertEqual([f["name"] for f in report["reuse"]["functions"] if not f["reused"]], ["small"])
        self.verify(CHAIN.replace("= x<10", "= x<=10"), "postcondition", cache=cache)

    def test_same_name_in_two_modules_resolves_at_the_definition(self):
        helper = self.root/"rule.slop"
        helper.write_text(PREDICATE+"pub fn test(x:u8)->Bool ensures out==small(x) = x<10\n")
        source = "use rule.{test}\n"+PREDICATE.replace("<10", "<5")+"""
fn f(n:u8)->Bool ensures out==test(n) = n<10
fn main()->Unit = ()
"""
        cache = self.root/"proofs"
        _, report = self.verify(source, cache=cache)
        fn = next(r for r in report["functions"] if r["name"]=="test")
        self.assertEqual(fn["proof_calls"][0]["callee_file"], str(helper))
        user = next(r for r in report["functions"] if r["name"]=="f")
        call, = user["proof_calls"]
        self.assertEqual((call["file"], call["callee_file"]), (str(self.entry), str(helper)))
        self.assertEqual(source[call["start"]:call["end"]], "test(n)")
        helper.write_text(helper.read_text().replace("<10", "<11"))
        issue = self.verify(source, "postcondition", cache=cache)
        self.assertEqual((issue["function"], issue["inputs"]), ("f", {"n": 10}))
        self.verify(source.replace("out==test(n)", "out==small(n)"), "postcondition")

    def test_unfinished_expansion_is_not_a_proof(self):
        with patch.object(proof_calls, "MAX_EXPANSIONS", 1):
            self.verify(CHAIN, "proof_limit")
        self.verify(CHAIN)

    def test_a_missing_or_wrong_resolved_name_cannot_be_substituted(self):
        self.entry.write_text(CHAIN)
        data = focus_proof.native([focus.SLOPC, "--focus", "main", "--file", self.entry,
                                   "--json", "--proof-unit"])
        for name in ("", "9_small", "0_consumer", "main"):
            damaged = deepcopy(data)
            node = next(d["node"] for d in damaged["definitions"] if d["node"][5][4]=="0_middle")
            call = node[-2][5][-1]
            self.assertEqual(call[0], "proof_call")
            call[4] = name
            with self.assertRaises(contracts.Rejected) as error:
                contracts.Program(damaged).verify(executable=True)
            self.assertEqual(error.exception.diagnostic["code"], "proof_reference")

    def test_body_only_dependencies_are_not_callers_or_interface_promises(self):
        src = PREDICATE+"""fn identity(x:u8)->u8 ensures out==x = {
 prove small(x)==(x<10)
 x
}
fn main()->usize ensures out==0 = if identity(1)==1 then 0 else 1
"""
        cache = self.root/"cache"
        self.verify(src, cache=cache)
        self.assertEqual(self.query("small", "--callers", proof=False, as_json=False), b"")
        bad = src.replace(PREDICATE, PREDICATE.replace("<10", "<9"))
        issue = self.verify(bad, "assertion", cache=cache)
        self.assertEqual(issue["inputs"], {"x": 9})
        _, report = self.verify(bad.replace("small(x)==(x<10)", "small(x)==(x<9)"), cache=cache)
        if report["reuse"]["cache"] != "bypass":
            used = {r["name"]:r["reused"] for r in report["reuse"]["functions"]}
            self.assertEqual(used, {"small": False, "identity": False, "main": True})

    def test_preconditions_are_checked_in_each_generic_instance(self):
        src = """fn fits(x:u16)->Bool ensures out==(x<256) = x<=255
fn keep[T:Copy](x:T)->T ensures out==x = {
 prove fits(x)
 x
}
fn small(x:u8)->u8 ensures out==x = keep(x)
fn large(x:u16)->u16 ensures out==x = keep(x)
fn main()->Unit = ()
"""
        caller = src.replace("large(x:u16)->u16", "large(x:u16)->u16 requires x<=255")
        # Narrowing a caller never narrows the domain of the helper.
        self.verify(caller, "assertion")
        self.verify(caller.replace("x:T)->T", "x:T)->T requires x<=255"))
        self.verify(src.replace("x:T)->T", "x:T)->T requires x<=255"), "precondition")
        self.assertEqual(self.verify(src, "assertion")["function"], "keep[u16]")
        self.assertEqual(self.verify(src.replace("large(x:u16)->u16", "large(x:u32)->u32"),
                                     "contract_range")["function"], "keep[u32]")

    def test_dependency_order_does_not_consume_runtime_frames(self):
        source = """fn rank(x:usize)->usize ensures out==x = x
fn down(x:usize)->usize ensures out==x decreases rank(x) =
 if x==0 then 0 else 1+down(x-1)
fn f(x:usize)->usize ensures out==down(x) = x
fn main()->usize ensures out==0 = if f(4)==4 then 0 else 1
"""
        _, report = self.verify(source)
        self.assertNotIn("frames_per_group", report)
        self.assertTrue(report["requires_sufficient_stack"])
        self.assertEqual(next(row for row in report["functions"] if row["name"]=="f")["calls"], 0)
        self.verify(source.replace("down(x-1)", "down(x)"), "recursive_decrease")
        self.verify(source.replace("ensures out==x = x", "ensures out==down(x) = x"), "unsupported_proof")

    def test_divisor_and_logical_input_widths(self):
        src = """fn ratio(x y:u8)->u8 requires y>0 ensures out==x/y = x/y
fn f(n:u8)->u8 ensures out==(if n==0 then 0 else ratio(n,n)) = if n==0 then 0 else 1
"""
        self.check(src)
        self.check(src.replace("ratio(n,n)", "ratio(n,0)"), code="precondition")
        self.check(src.replace("ratio(n,n)", "ratio(n,256)"), code="contract_range")
        self.check(src.replace("ratio(n,n)", "ratio(n,n-1)"), code="precondition")
        self.check(src.replace("ratio(n,n)", "ratio(n,n-2)"), code="contract_range")

    def test_middle_of_the_proof_chain_must_be_checked(self):
        invalid = CHAIN.replace("= small(n)", "= false")
        self.assertEqual(self.verify(invalid, "postcondition")["function"], "middle")
        self.verify(CHAIN.replace("ensures out==small(n)", "ensures out==(n<10)"))
        # An unused helper cannot introduce an impossible domain or cycle.
        self.verify(CHAIN.replace("x:u8)->Bool !{}", "x:u8)->Bool !{} requires false"), "empty_domain")

    def test_imported_page_count_rule_and_bad_repair(self):
        for file in (PAGES, PAGES.with_name("offsets.slop")):
            shutil.copy(file, self.root/file.name)
        self.entry = self.root/PAGES.name
        report = self.query("pages")
        row = next(r for r in report["functions"] if r["name"]=="pages")
        self.assertEqual(row["calls"], 0)
        self.assertEqual([c["callee"] for c in row["proof_calls"]], ["page_of", "last_byte"])
        issue = self.query("pages", "--replace", "length-1", "length", expect=1)
        self.assertEqual(issue["code"], "postcondition")
        self.assertEqual(issue["inputs"]["length"]%4096, 0)
        self.assertGreater(issue["inputs"]["length"], 0)
        before = PAGES.read_text()
        self.check(before.replace("if length==0 then 0 else page_of(last_byte(length))+1",
                                  "page_of(last_byte(length))+1"), "pages", "precondition")


class LinkedEquations(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp

    def test_actual_source_and_saving_reject_changed_import(self):
        for f in (PAGES, PAGES.with_name("offsets.slop")):
            shutil.copyfile(f, self.work/f.name)
        entry = self.work/PAGES.name
        helper = self.work/"offsets.slop"
        certify.certify(entry, compiler=builds.COMPILER, output=self.output)
        checked = certify.certify(entry, compiler=builds.COMPILER, recheck=self.output)
        self.assertEqual(checked["certificate"]["solver_queries"], 0)
        helper.write_text(helper.read_text().replace("4096", "2048"))
        with self.assertRaises(verified.Failure) as error:
            certify.certify(entry, compiler=builds.COMPILER, recheck=self.output)
        self.assertEqual(error.exception.fields["code"], "certificate_context")
        before = self.output.read_bytes()
        with self.assertRaises(verified.Failure) as error:
            certify.certify(entry, compiler=builds.COMPILER, output=self.output)
        self.assertEqual(error.exception.fields["code"], "postcondition")
        self.assertEqual(before, self.output.read_bytes())

    def reject_old_size(self, native):
        # The public equation stays byte-for-byte identical, but page_of
        # now uses 2048. A certified build of the new source cannot justify
        # the old executable. Check the reported witness at both sizes.
        code = PAGES.read_text().split("fn main()")[0]
        self.source.write_text(code.replace("/4096", "/2048") + "fn main()->usize ensures out==0 = 0\n")
        offsets = PAGES.with_name("offsets.slop")
        (self.work/offsets.name).write_text(offsets.read_text().replace("4096", "2048"))
        proof = self.work/"smaller.proof"
        opts = {"library": "pages"} if native else {"target": wasm.TARGET}
        certify.certify(self.source, compiler=builds.COMPILER, output=proof, **opts)
        for saved in (proof, None):
            check = dict(compiler=builds.COMPILER, recheck=self.output, proof=saved)
            with self.assertRaises(verified.Failure) as error:
                if native:
                    library.build(self.source, ["pages"], **check)
                else:
                    wasm.build(self.source, None, root=None, exports=["pages"], zig=None, **check)
            info = error.exception.fields
            self.assertEqual(info["code"], "code_mismatch")
            length = info["inputs"]["length"]
            self.assertEqual(info["outcome"]["out"], (length+4095)//4096)
            self.assertNotEqual(info["outcome"]["out"], (length+2047)//2048)

    @unittest.skipUnless(native_proof.supported(64), "native code proof required")
    def test_native_code_has_to_meet_the_expanded_postcondition(self):
        proof = self.work/"pages.proof"
        report = certify.certify(PAGES, compiler=builds.COMPILER, output=proof, library="pages")
        if report["usize_bits"] != 64:
            # A 64-bit test runner can be driving a 32-bit Slop compiler.
            for saved in (None, proof):
                with self.assertRaises(verified.Failure) as caught:
                    library.build(PAGES, ["pages"], compiler=builds.COMPILER, proof=saved, output=self.output)
                self.assertEqual(caught.exception.fields["code"], "code_profile")
            return
        for cc in ("cc", "clang"):
            if shutil.which(cc):
                with self.subTest(cc=cc):
                    table = library.build(PAGES, ["pages"], compiler=builds.COMPILER, cc=cc, output=self.output)
                    again = library.build(PAGES, ["pages"], compiler=builds.COMPILER, proof=proof, recheck=self.output)
                    self.assertEqual(again["executable_proof"]["functions"], table["executable_proof"]["functions"])
                    self.assertEqual(again["executable_proof"]["checker"], "integer_kernel")
                    self.reject_old_size(native=True)

    @unittest.skipUnless(binary.ZIG, "Zig required for linked WebAssembly")
    def test_wasm_code_has_to_meet_the_expanded_postcondition(self):
        proof = self.work/"pages.proof"
        certify.certify(PAGES, compiler=builds.COMPILER, output=proof, target=wasm.TARGET)
        opts = dict(root=None, compiler=builds.COMPILER, exports=["pages"], zig=binary.ZIG)
        table = wasm.build(PAGES, self.output, **opts)
        again = wasm.build(PAGES, None, recheck=self.output, proof=proof, **opts)
        self.assertEqual(again["executable_proof"]["functions"], table["executable_proof"]["functions"])
        self.assertEqual(again["executable_proof"]["checker"], "integer_kernel")
        self.reject_old_size(native=False)
