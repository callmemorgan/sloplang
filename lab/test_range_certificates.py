"""An independently checked instance is necessary for every quantified claim."""

from copy import deepcopy
from itertools import product
import json
import shlex
import sys
import unittest
from unittest.mock import patch

import z3

from lab import (certificates, contracts, instances, integer_kernel as k, integer_search, integer_terms, local_ranges, range_kernel as rk,
                 range_search, replay_terms as rt, second_tries, test_policy as policy, test_verified as builds, verified)
from tools import certify


TARGET = "wasm32-wasi"
MAXIMUM = builds.EXAMPLES / "max_index.slop"
SAVED = MAXIMUM.with_name("max_index-wasm.proof")


def array(ops):
    return ops.Array("a", ops.IntSort(), ops.IntSort())


def proof(ground):
    return {"instances": ground.actions, "steps": integer_search.refutation(ground.problem(), k.Budget())}


class RangeRules(unittest.TestCase):
    def test_solver_and_standalone_scopes_agree(self):
        def formulas(ops):
            a = array(ops)
            i, j, n = map(ops.Int, ("i", "j", "n"))
            flag = ops.Bool("flag")
            same = a[i] <= a[j]
            pair = ops.ForAll(j, ops.Implies(ops.And(i<=j, j<n), same))
            claim = ops.ForAll(i, ops.Implies(ops.And(0<=i, i<n), pair))
            # Reuse the same term both inside and outside each binder.
            return [flag==claim, flag!=claim, pair, same, ops.ForAll(i, ops.ForAll(i, same)),
                    ops.If(claim, n, 0) >= 0, a[0] == a[i]]

        raw, variables = integer_terms.encode(formulas(z3), ranges=True)
        self.assertEqual(raw, rt.encode(formulas(rt)))
        self.assertEqual(list(variables), list(rk.inputs(raw)))
        self.assertIn(("bound", 0), raw)
        self.assertIn(("bound", 1), raw)
        self.assertIn(("Int", "i"), raw)
        self.assertIn(("Int", "j"), raw)
        with self.assertRaises(k.Unsupported):
            integer_terms.encode(formulas(z3))

    def test_selected_read_pairs_cannot_equate_unrelated_cells(self):
        x, y = rt.Int("x"), rt.Int("y")
        a = array(rt)
        b = rt.Array("b", rt.IntSort(), rt.IntSort())
        raw = rt.encode([x==y, a[x]!=a[y], b[x]==0])
        g = rk.Ground(raw, k.Budget())
        i, j, other = [idx for idx, n in enumerate(g.nodes) if n[0] == "read"]
        good = [[i, j]]
        steps = integer_search.refutation(g.problem(good), k.Budget())
        doc = {"instances": [], "pairs": good, "steps": steps}
        rk.check(raw, doc, k.Budget(), witness=False)
        for bad in (None, [], [[j,i]], [[i,i]], [[i,other]], [[False,j]], [[i,len(g.nodes)]],
                    [[0,j]], [[-1,j]], [i,j], [[i,j],[i,j]], [[i,j,other]]):
            with self.subTest(pairs=bad), self.assertRaises(k.Invalid):
                rk.check(raw, dict(doc,pairs=bad), k.Budget(), witness=False)
        # The same pair must be harmless at distinct indices.
        distinct = rk.Ground(rt.encode([x!=y, a[x]!=a[y], b[x]==0]), k.Budget())
        with self.assertRaises(k.Invalid):
            distinct.problem(good).refute(steps, k.Budget())
        # A satisfiable witness must fix the entire array, even if the
        # proof contains no explicit pairs at all.
        yes = rt.encode([a[x]==0])
        fixed = [[0,[]] if sort == "Array" else 0 for sort, _ in rk.inputs(yes)]
        g = rk.Ground(yes, k.Budget(), values=fixed)
        witness = dict(proof(g), values=fixed)
        rk.check(yes, witness, k.Budget(), witness=True)
        with self.assertRaises(k.Invalid):
            rk.check(yes, dict(witness, pairs=[]), k.Budget(), witness=True)

    def test_refutation_uses_only_necessary_pairs_in_a_large_slice(self):
        a = array(rt)
        positions = [rt.Int(f"x{i}") for i in range(90)]
        facts = [a[i]>=0 for i in positions]
        i, j = positions[0], positions[-1]
        raw = rt.encode([*facts, i==j, a[i]!=a[j]])
        with self.assertRaises(k.Unsupported):
            rk.Ground(raw, k.Budget()).problem()
        for doc in (range_search.evidence(raw, {}, None, lambda: None),
                    local_ranges.evidence(raw, k.Budget())["refutation"]):
            self.assertLess(len(doc["pairs"]), 90)
            self.assertGreater(len(doc["pairs"]), 0)
            rk.check(raw, doc, k.Budget(), witness=False)
            with self.assertRaises(k.Invalid):
                rk.check(raw, dict(doc, pairs=[]), k.Budget(), witness=False)

    def test_range_rules_cannot_be_bypassed_in_a_scalar_checker(self):
        i = rt.Int("i")
        for q in (rt.ForAll(i, i==i), rt.ForAll(i, rt.BoolVal(True)), array(rt)[0]==1):
            raw = rt.encode([q])
            with self.assertRaises(k.Unsupported):
                k.Problem(raw)
            with self.assertRaises(k.Unsupported):
                k.matches(raw, [])

    def test_independent_counterexamples_even_for_the_same_nested_claim(self):
        # For each i, not every j differs from i. The failures for i=0
        # and i=1 require distinct j values. Reusing one j is unsound.
        i, j = rt.Int("i"), rt.Int("j")
        raw = rt.encode([rt.ForAll(i, rt.Not(rt.ForAll(j, i!=j)))])
        g = rk.Ground(raw, k.Budget())
        q, = g.claims
        g.instance([q, "int", 0])
        g.instance([q, "int", 1])
        _, a, b = g.claims
        g.instance([a])
        g.instance([b])
        self.assertNotEqual(g.fresh[a], g.fresh[b])
        self.assertIsNotNone(next(integer_search.assignments(g.problem(), k.Budget()), None))
        with self.assertRaises(k.Invalid):
            g.problem().refute([], k.Budget())
        for bad in ([a], [b], [q, "int", 1]):
            with self.assertRaises(k.Invalid):
                g.instance(bad)

    def test_a_fresh_index_belongs_to_its_claim_even_if_a_step_is_repeated(self):
        i = rt.Int("i")
        g = rk.Ground(rt.encode([rt.Not(rt.ForAll(i, i == 0)), rt.Not(rt.ForAll(i, i != 0))]), k.Budget())
        a, b = g.claims
        g.instance([a])
        g.seen.clear()  # The check for repeated steps must not be what keeps the two apart.
        g.instance([a])
        g.instance([b])
        self.assertNotEqual(g.fresh[a], g.fresh[b])

    def test_an_index_needs_its_binder_even_if_no_step_reads_it(self):
        raw = [("bound", 1), ("int", 0), ("=", 0, 1), ("forall", 2), ("bool", False), ("and", 3, 4)]
        with self.assertRaises(k.Invalid):
            rk.check(raw, {"instances": [], "steps": []}, k.Budget(), witness=False)
        rk.check([("bound", 0), *raw[1:]], {"instances": [], "steps": []}, k.Budget(), witness=False)

    def test_ground_questions_have_the_shape_that_nobody_checks_again(self):
        i, x, data = rt.Int("i"), rt.Int("x"), array(rt)
        test = rt.Bool("p")
        computed = rt.If(test, rt.Store(data, x, 7), rt.Lambda(i, rt.If(i < x, data[i], 0)))
        raw = rt.encode([rt.ForAll(i, rt.Implies(i < x, computed[i] != 0)), rt.Not(rt.ForAll(i, data[i] == i)),
                         rt.prefix(computed, 7, x+1) > rt.prefix(rt.K("Int", 1), 7, 3), data[x] / 2 == data[1]])
        for fixed, span in ((None, 0), (None, 2), ([1, True, [0, [[2, 7]]]], 0)):
            g = rk.Ground(raw, k.Budget(), values=fixed, count_span=span)
            for q in list(g.claims):
                g.instance([q])
                g.instance([q, "int", 3])
            lowered = g.lower()
            self.assertIs(k.well_formed(lowered), lowered)
            # Only the kernel's own names are numbers. Everything else has to pass.
            k.well_formed([(op, str(args[0])) if op in ("Int", "Bool") else (op, *args) for op, *args in lowered])

    def test_search_finds_a_counterexample_with_a_negated_inner_range(self):
        # For each i in [-1,1), some j in [0,1) satisfies i>=j. This
        # fails for -1. Generating more witnesses at 0 cannot prove it.
        i, j = z3.Ints("i j")
        inner = z3.ForAll(j, z3.Implies(z3.And(0<=j, j<1), i<j))
        claim = z3.ForAll(i, z3.Implies(z3.And(-1<=i, i<1), z3.Not(inner)))
        for witness in (False, True):
            raw, variables = integer_terms.encode([z3.Not(claim) if witness else claim], ranges=True)
            queries = []
            doc = range_search.evidence(raw, variables, z3.Model() if witness else None,
                                        lambda: queries.append(None))
            self.assertLess(len(queries), 20)
            rk.check(raw, doc, k.Budget(), witness=witness)
            other, _ = integer_terms.encode([claim if witness else z3.Not(claim)], ranges=True)
            with self.assertRaises(k.Invalid):
                rk.check(other, doc, k.Budget(), witness=witness)

    def test_nested_universals_instantiate_in_order(self):
        a = array(rt)
        i, j, x, y = map(rt.Int, "ijxy")
        sorted_pair = rt.ForAll(i, rt.ForAll(j, rt.Implies(i<=j, a[i]<=a[j])))
        raw = rt.encode([sorted_pair, x<=y, a[x]>a[y]])
        g = rk.Ground(raw, k.Budget())
        q, = g.claims
        g.instance([q, g.ids["Int","x"]])
        _, inner = g.claims
        g.instance([inner, g.ids["Int","y"]])
        cert = proof(g)
        rk.check(raw, cert, k.Budget(), witness=False)
        for actions in ([], cert["instances"][:1], cert["instances"][::-1],
                        [[q, g.ids["Int","y"]], [inner, g.ids["Int","x"]]]):
            with self.assertRaises(k.Invalid):
                rk.check(raw, dict(cert, instances=actions), k.Budget(), witness=False)

    def test_one_unseen_exception_in_a_huge_range_invalidates_a_witness(self):
        i, n = rt.Int("i"), rt.Int("n")
        raw = rt.encode([rt.ForAll(i, rt.Implies(rt.And(i>=0, i<n), array(rt)[i]>=42))])
        values = [2**63, [42, []]]
        g = rk.Ground(raw, k.Budget(), values=values)
        q, = g.claims
        g.instance([q])
        doc = dict(proof(g), values=values)
        rk.check(raw, doc, k.Budget(), witness=True)
        for pos in (0, 1, 1024, 2**63-1):
            changed = [2**63, [42, [[pos,41],[pos+1,42]]]]
            with self.assertRaises(k.Invalid):
                rk.check(raw, dict(doc, values=changed), k.Budget(), witness=True)
        # A few good samples give no evidence about the rest of a range.
        with self.assertRaises(k.Invalid):
            rk.check(raw, dict(doc, instances=[[q,"int",0],[q,"int",1]]), k.Budget(), witness=True)

    def test_local_search_checks_the_entire_range_with_no_solver(self):
        a, i, n = array(rt), rt.Int("i"), rt.Int("n")
        size = 2**63
        claim = rt.ForAll(i, rt.Implies(rt.And(i>=0, i<n), a[i]>=42))
        original = rt.encode([n==size, claim])
        row = local_ranges.evidence(original, k.Budget())
        rk.check(original, row["witness"], k.Budget(), witness=True)
        for at in (0, 1, 1048576, size-1):
            raw = rt.encode([n==size, claim, a[at]==41])
            doc = local_ranges.evidence(raw, k.Budget())
            rk.check(raw, doc["refutation"], k.Budget(), witness=False)
            replacement = [size, [42, [[at, 41], [at+1, 42]]]]
            damaged = dict(row["witness"], values=replacement)
            with self.assertRaises(k.Invalid):
                rk.check(original, damaged, k.Budget(), witness=True)
        # An exception exactly at the exclusive end is allowed.
        raw = rt.encode([n==size, claim, a[size]==41])
        doc = local_ranges.evidence(raw, k.Budget())
        rk.check(raw, doc["witness"], k.Budget(), witness=True)

    def test_declared_intervals_define_every_integer_including_negative_positions(self):
        a, i = array(rt), rt.Int("i")
        raw = rt.encode([rt.ForAll(i, a[i] == rt.If(i < -1, 3, rt.If(i < 4, 7, 8)))])
        values = [[3, [[-1,7],[4,8]]]]
        g = rk.Ground(raw, k.Budget(), values=values)
        q, = g.claims
        g.instance([q])
        doc = dict(proof(g), values=values)
        rk.check(raw, doc, k.Budget(), witness=True)
        for wrong in ([], None, [None], [3], [[3,{}]], [[True,[]]], [[3,[[False,7]]]],
                      [[3,[[4,8],[-1,7]]]], [[3,[[4,8],[4,9]]]], [[3,[[1,2,3]]]],
                      [[3,[[4,2**k.MAX_BITS]]]], [[3,[[j,7] for j in range(rk.MAX_CELLS+1)]]]):
            with self.assertRaises(k.Invalid):
                rk.check(raw, dict(doc, values=wrong), k.Budget(), witness=True)

    def test_bad_steps_and_exhausted_limits_cannot_establish_an_answer(self):
        i = rt.Int("i")
        raw = rt.encode([rt.ForAll(i, i!=42)])
        g = rk.Ground(raw, k.Budget())
        q, = g.claims
        g.instance([q, "int", 42])
        doc = proof(g)
        rk.check(raw, doc, k.Budget(), witness=False)
        for action in (None, [], [q,"int",0], [q, "int", True], [True], [0], [q], [q,q], [q,False],
                       [q,-1], [q,2**40], [q,[]], [q,{}], [q,0,0], [q,"int",2**k.MAX_BITS]):
            with self.subTest(action=action), self.assertRaises(k.Invalid):
                rk.check(raw, dict(doc, instances=[action]), k.Budget(), witness=False)
        with self.assertRaises(k.Invalid):
            rk.check(raw, dict(doc, values=[]), k.Budget(), witness=False)
        with self.assertRaises(k.Invalid):
            rk.check(raw, doc, k.Budget(1), witness=False)
        with patch.object(rk, "MAX_INSTANCES", 0), self.assertRaises(k.Unsupported):
            rk.check(raw, doc, k.Budget(), witness=False)
        with patch.object(rk, "MAX_BINDERS", 0), self.assertRaises(k.Unsupported):
            rk.check(raw, doc, k.Budget(), witness=False)

    def test_boolean_splits_after_learning_need_both_branches(self):
        # No unit clauses. Each possible assignment falsifies one clause.
        for width in range(1, 6):
            atoms = [z3.Bool(f"b{i}") for i in range(width)]
            clauses = [z3.Or(*(atom if bit else z3.Not(atom) for atom,bit in zip(atoms, bits)))
                       for bits in product((0,1), repeat=width)]
            raw, _ = integer_terms.encode(clauses)
            problem = k.Problem(raw)
            steps = range_search.boolean_refutation(problem, k.Budget())
            problem.refute(steps, k.Budget())
            if width > 1:
                self.assertTrue(steps)
                with self.assertRaises(k.Invalid):
                    problem.refute(steps[:2], k.Budget())
                with self.assertRaises(k.Unsupported):
                    range_search.boolean_refutation(problem, k.Budget(1))
            # No proof may be manufactured for a satisfiable clause set.
            raw, _ = integer_terms.encode(clauses[1:])
            with self.assertRaises(k.Unsupported):
                range_search.boolean_refutation(k.Problem(raw), k.Budget())

    def test_explicit_small_domains_match_the_checked_assignment(self):
        a, i = array(rt), rt.Int("i")
        examined = 0
        for lo, hi in product(range(-1,3), repeat=2):
            expr = rt.ForAll(i, rt.Implies(rt.And(lo<=i, i<hi), a[i]!=i))
            for vals in product(range(-1,2), repeat=3):
                data = [vals[0], [[0,vals[1]],[1,vals[2]]]]
                yes = all(vals[x+1]!=x for x in range(lo,hi))
                raw = rt.encode([expr if yes else rt.Not(expr)])
                g = rk.Ground(raw, k.Budget(), values=[data])
                q, = g.claims
                if yes:
                    g.instance([q])
                else:
                    g.instance([q,"int",next(x for x in range(lo,hi) if vals[x+1]==x)])
                good = dict(proof(g), values=[data])
                rk.check(raw, good, k.Budget(), witness=True)
                wrong = rt.encode([rt.Not(expr) if yes else expr])
                with self.assertRaises(k.Invalid):
                    rk.check(wrong, good, k.Budget(), witness=True)
                # Require the local search to give the same answer as direct
                # evaluation for the three observed cells and every interval.
                observed = rt.encode([a[-1]==vals[0], a[0]==vals[1], a[1]==vals[2], expr])
                doc = local_ranges.evidence(observed, k.Budget())
                self.assertEqual("witness" in doc, yes)
                rk.check(observed, doc["witness" if yes else "refutation"], k.Budget(), witness=yes)
                examined += 1
        self.assertEqual(examined, 432)


class RangeCertificates(unittest.TestCase):
    setUp = builds.VerifiedBuild.setUp
    script = builds.VerifiedBuild.script
    call = policy.ProofPolicy.call

    def certify(self, name="f", target="native", *, replay=False):
        dest = {"recheck": self.output} if replay else {"output": self.output}
        return certify.certify(self.source, compiler=builds.COMPILER, library=name, target=target, **dest)

    def both(self, *args):
        made = self.certify(*args)
        with patch.object(z3, "SolverFor", side_effect=AssertionError("solver")), \
                patch.object(range_search, "evidence", side_effect=AssertionError("search")), \
                patch.object(integer_search, "refutation", side_effect=AssertionError("search")):
            replayed = self.certify(*args, replay=True)
        self.assertEqual(made["functions"], replayed["functions"])
        self.assertNotIn("solver", replayed)
        self.assertEqual(made["certificate"]["format"], certificates.RANGE_FORMAT)
        self.assertGreater(made["certificate"]["instance_queries"], 0)
        self.assertEqual(made["certificate"]["solver_queries"],
                         made["certificate"]["questions"] + made["certificate"]["instance_queries"] +
                         made["certificate"]["clause_queries"] + made["certificate"]["case_queries"])
        self.assertEqual(replayed["certificate"]["solver_queries"], 0)
        self.assertEqual(replayed["certificate"]["instance_queries"], 0)
        self.assertEqual(replayed["certificate"]["case_queries"], 0)
        return replayed

    def denied(self, code, *args, replay=False):
        with self.assertRaises(verified.Failure) as failed:
            self.certify(*args, replay=replay)
        self.assertEqual(failed.exception.fields["code"], code, failed.exception.fields)
        return failed.exception.fields

    def test_saved_proof_replays_without_solver_and_tie_breaking_matters(self):
        self.source.write_bytes(MAXIMUM.read_bytes())
        self.env["PYTHON"] = self.script("bare", 'exec '+shlex.quote(sys.executable)+' -I -S "$@"')
        args = ("certify", self.source, "--library", "max_index", "--target", TARGET,
                "--recheck", SAVED, "--json")
        result = json.loads(self.call(*args).stdout)
        self.assertEqual(result["certificate"]["solver_queries"], 0)
        self.assertEqual(result["obligations"], 18)
        self.assertNotIn("executable_proof", result)
        self.both("max_index", TARGET)
        good = self.output.read_bytes()
        self.source.write_text(self.source.read_text().replace("xs[i]>xs[best]", "xs[i]>=xs[best]"))
        self.denied("certificate_context", "max_index", TARGET, replay=True)
        failure = self.denied("invariant_step", "max_index", TARGET)
        self.assertEqual(failure["function"], "max_index")
        self.assertEqual(self.output.read_bytes(), good)

    def test_local_proofs_cover_bytes_and_ranges_and_need_every_derived_conflict(self):
        self.env["PYTHON"] = self.script("plain", 'exec '+shlex.quote(sys.executable)+' -I -S "$@"')
        for name in ("max_index", "accept", "pairs", "header", "lower_bound", "peek"):
            options = ["--library", name] if name == "max_index" else []
            source = builds.EXAMPLES/(name+".slop")
            for target in ("native", TARGET):
                with self.subTest(name=name, target=target):
                    args = ["certify", source, "--target", target, "--json", *options]
                    created = json.loads(self.call(*args, "--no-z3", "-o", self.output).stdout)
                    info = created["certificate"]
                    self.assertEqual(info["generator"], "local_ranges")
                    self.assertEqual(info["solver_queries"], 0)
                    checked = json.loads(self.call(*args, "--recheck", self.output).stdout)
                    self.assertEqual(checked["functions"], created["functions"])
                    self.assertEqual(checked["certificate"]["sha256"], info["sha256"])
                    if name == "header":
                        doc = json.loads(self.output.read_bytes())
                        proof = doc["questions"][-1]["refutation"]
                        self.assertEqual(proof["steps"][0], "resolve")
                        self.assertTrue(proof["conflicts"])
                        proof["conflicts"][0][1].clear()
                        self.output.write_text(json.dumps(doc))
                        failure = self.call(*args, "--recheck", self.output, status=1)
                        self.assertEqual(json.loads(failure.stderr)["code"], "certificate_invalid")

    def test_invalid_quantified_claim_and_failed_search_cannot_replace_an_existing_proof(self):
        opts = dict(compiler=builds.COMPILER, library="max_index", output=self.output, no_z3=True)
        good = MAXIMUM.read_text()
        self.source.write_text(good)
        certify.certify(self.source, **opts)
        original = self.output.read_bytes()
        self.source.write_text(good.replace("xs[i]>xs[best]", "xs[i]>=xs[best]"))
        with self.assertRaises(verified.Failure) as failure:
            certify.certify(self.source, **opts)
        self.assertEqual(failure.exception.fields["code"], "invariant_step")
        self.assertEqual(self.output.read_bytes(), original)
        self.source.write_text(good)
        with patch.object(local_ranges, "evidence", return_value={"refutation": {"steps": [], "instances": []}}):
            with self.assertRaises(verified.Failure) as invalid:
                certify.certify(self.source, **opts)
        self.assertEqual(invalid.exception.fields["code"], "certificate_open")
        self.assertEqual(self.output.read_bytes(), original)

    def test_binary_search_over_a_typed_slice_with_a_proved_lemma(self):
        # Isolate the generic range proof from the byte model and its literals.
        path = builds.EXAMPLES / "lower_bound.slop"
        body = path.read_text().split("fn main")[0].replace("u8", "u32")
        self.source.write_text(body)
        (self.work / "halves.slop").write_bytes(path.with_name("halves.slop").read_bytes())
        for target in ("native", TARGET):
            checked = self.both("lower_bound", target)
            self.assertEqual(len(checked["functions"]), 2)
            self.assertGreaterEqual(checked["obligations"], 25)

    def test_nested_bounds_including_empty_ranges_and_symbolic_indices(self):
        for source in (
             "fn f(n:usize)->usize ensures out==n && all(0,n,|i| all(i,n,|j| i<=j && j<out)) = n",
             "fn f(n:usize)->usize requires !all(0,n,|i| i!=1000000) ensures out>1000000 = n",
             """fn f(in xs:[u16],n:usize)->usize
 requires n<=xs.len
 ensures out==n && all(0,n,|i| i<out && xs[i]==xs[0..n][i]) = n""",
             """fn f(in xs:[i32],j:usize)->i32
 requires xs.len>1000000 && j==1000000
 requires all(0,xs.len,|i| xs[i]<0) && xs[j]== -2
 ensures out<0
= xs[j]""",
             """fn f(in xs:[u16])->Bool
 ensures out==all(0,xs.len,|i| xs[i]==0)
= {
 for j in 0..xs.len invariant all(0,j,|i| xs[i]==0) {
   if xs[j]!=0 { return false }
 }
 true
}"""):
            with self.subTest(source=source):
                self.source.write_text(source+"\n")
                self.both()

    def test_invalid_and_empty_claims_are_rejected(self):
        for code, source in (
            ("postcondition", "fn f(n:usize)->usize ensures out==n && all(0,n,|i| i+2<=n) = n"),
            ("postcondition", "fn f(n:usize)->usize ensures out==n && all(0,n,|i| all(i,n,|j| i<j)) = n"),
            ("postcondition", "fn f(in xs:[u16])->Bool ensures out==(!all(0,xs.len,|i| xs[i]!=3)) = false"),
            ("empty_domain", """fn f(in xs:[u16])->u16
 requires xs.len>1 && all(0,xs.len,|i| xs[i]<10) && xs[0]==10
 ensures out<10
= xs[0]""")):
            with self.subTest(code=code, source=source):
                self.source.write_text(source+"\n")
                self.denied(code)
                self.assertFalse(self.output.exists())

    def test_independent_replay_precedes_publication_of_a_proof(self):
        self.source.write_text("fn f(n:usize)->usize requires !all(0,n,|i| i!=1000000) ensures out>1000000 = n\n")
        self.output.write_bytes(b"previous")
        with patch.object(rt, "encode", return_value=[("bool", True)]):
            self.denied("certificate_invalid")
        with patch.object(certificates, "MAX_QUESTIONS", 4):
            self.denied("certificate_open")
        self.assertEqual(self.output.read_bytes(), b"previous")
        self.assertFalse(list(self.work.glob(".slop-cert-*")))

    def test_bad_witness_and_edited_instances_leave_hashes_intact(self):
        self.source.write_bytes(MAXIMUM.read_bytes())
        doc = json.loads(SAVED.read_bytes())
        args = ("max_index", TARGET)
        for field in ("values", "instances", "steps"):
            bad = deepcopy(doc)
            kind = "witness" if field == "values" else "refutation"
            row = next(r[kind] for r in bad["questions"] if r.get(kind, {}).get(field))
            if field == "instances":
                row[field][0][0] = -1
            else:
                row[field] = []
            self.output.write_bytes(certificates.packed(bad))
            self.denied("certificate_invalid", *args, replay=True)

    def test_an_open_postcondition_can_be_proved_on_every_return_path(self):
        # The certificate must still settle the original, unsplit claim.
        body = "\n".join(f"  if s.len=={i} {{ return {i} }}" for i in range(10))
        source = ("pub fn f(s:Bytes)->usize !{}\n"
                  "  ensures out==(if s.len<10 then s.len else 10)\n= {\n"+body+"\n  10\n}\n")
        self.source.write_text(source)
        checked = self.certify()
        original = json.loads(self.output.read_bytes())
        prove = contracts.Check.prove
        calls = []
        unknown = {0}

        def retry(check, condition, site, code, *args, **kwargs):
            if code != "postcondition" or check.program.replaying:
                return prove(check, condition, site, code, *args, **kwargs)
            solve = check.solver.check
            calls.clear()

            def answer(*query):
                calls.append(len(query))
                return z3.unknown if len(calls)-1 in unknown else solve(*query)

            with patch.object(check.solver, "check", answer), patch.object(instances, "impossible", return_value=False):
                return prove(check, condition, site, code, *args, **kwargs)

        with patch.object(contracts.Check, "prove", retry):
            made = self.certify()
            self.assertEqual(calls, [1]+[2]*9)
            self.assertEqual(made["certificate"]["case_queries"], 9)
            self.assertEqual(made["functions"], checked["functions"])
            saved = json.loads(self.output.read_bytes())
            self.assertEqual([q["question"] for q in original["questions"]],
                             [q["question"] for q in saved["questions"]])
            replayed = self.certify(replay=True)
            self.assertEqual(replayed["certificate"]["solver_queries"], 0)
            prior = self.output.read_bytes()
            # An unknown on a guard or the final complement still blocks.
            for unresolved in (1, 4, 9):
                unknown.add(unresolved)
                with patch.object(second_tries, "WAYS", ()):
                    self.denied("unknown")
                self.assertEqual(self.output.read_bytes(), prior)
                unknown.remove(unresolved)
            # Cover an early return, a return past the split limit, and
            # the regular fallthrough. Each can be the only bad case.
            for old, new in (("return 2", "return 7"), ("return 9", "return 7"), ("  10\n", "  7\n")):
                self.source.write_text(source.replace(old, new))
                self.denied("postcondition")
                self.assertEqual(self.output.read_bytes(), prior)

    def test_a_local_witness_can_be_saved_and_replayed_in_the_range_format(self):
        self.source.write_text("pub fn f(in xs:[u32])->Bool !{}\n"
                               " ensures out==all(0,xs.len,|i| xs[i]==0)\n"
                               "= { for i in 0..xs.len invariant all(0,i,|j| xs[j]==0) {\n"
                               " if xs[i]!=0 { return false }\n }\n true\n}")
        possible = contracts.Check.possible

        def local(check, *args, **options):
            with patch.object(z3.Solver, "check", return_value=z3.unknown):
                return possible(check, *args, **options)

        with patch.object(contracts.Check, "possible", local), patch.object(
                certificates, "answer", wraps=certificates.answer) as search:
            self.both()
            search.assert_called_once()

    def test_bounded_diagnostic_search_can_only_reject(self):
        prove = contracts.Check.prove

        def undecided(check, condition, site, code, *args, **kwargs):
            if code != "invariant_step":
                return prove(check, condition, site, code, *args, **kwargs)
            first = [z3.unknown]
            solve = check.solver.check

            def answer(*query):
                return first.pop() if first else solve(*query)

            with patch.object(check.solver, "check", answer), patch.object(instances, "impossible", return_value=False):
                return prove(check, condition, site, code, *args, **kwargs)

        with patch.object(contracts.Check, "prove", undecided), patch.object(second_tries, "WAYS", ()):
            self.source.write_bytes(MAXIMUM.read_bytes())
            self.denied("unknown", "max_index", TARGET)
            self.source.write_text(self.source.read_text().replace("xs[i]>xs[best]", "xs[i]>=xs[best]"))
            self.denied("invariant_step", "max_index", TARGET)
        self.assertFalse(self.output.exists())

    def test_recording_a_rejected_example_cannot_hide_the_original_error(self):
        self.source.write_text("fn f(n:usize)->usize ensures out==n && all(0,n,|i| i>0) = n\n")
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source, subject="f")
        recorded = certificates.Evidence()
        original = recorded.record

        def fail_on_violation(*args, **kwargs):
            if kwargs.get("failure"):
                with patch.object(range_search, "evidence", side_effect=k.Unsupported("no witness")):
                    return original(*args, **kwargs)
            return original(*args, **kwargs)

        with patch.object(recorded, "record", fail_on_violation), self.assertRaises(verified.Failure) as failed:
            verified.prove_unit(command, library=True, evidence=recorded)
        self.assertEqual(failed.exception.fields["code"], "postcondition")
        with self.assertRaises(verified.Failure):
            recorded.serialize()

    def test_no_trust_in_a_false_statement_or_fake_search_result(self):
        self.source.write_text("fn f(n:usize)->usize ensures out==n && all(0,n,|i| i>0) = n\n")
        command = verified.command_for(builds.COMPILER, builds.ROOT, self.source, subject="f")
        recorded = certificates.Evidence()
        with self.assertRaises(verified.Failure) as failed:
            verified.prove_unit(command, library=True, evidence=recorded)
        self.assertEqual(failed.exception.fields["code"], "postcondition")
        self.output.write_bytes(recorded.serialize())
        self.denied("postcondition", replay=True)
        final = recorded.questions[-1]
        final["refutation"] = final.pop("witness")
        del final["refutation"]["values"]
        self.output.write_bytes(recorded.serialize())
        self.denied("certificate_invalid", replay=True)
        with patch.object(range_search, "evidence", return_value={"instances": [], "steps": []}):
            self.denied("certificate_open")
