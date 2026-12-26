"""Replay byte slices, literals and search contracts without importing the solver."""

from copy import deepcopy
from itertools import product
import json
import shlex
import sys
import subprocess
import unittest
from unittest.mock import patch

import z3

from bootstrap.test_file_input import build_c
from lab import (byte_logic, certificates, integer_kernel as k, integer_search, integer_terms,
                 range_kernel as rk, range_search, replay_terms as rt, test_byte_contracts as binary,
                 test_policy as policy, test_verified as builds, verified)
from tools import certify


WASM = "wasm32-wasi"
SEARCH = builds.EXAMPLES / "lower_bound.slop"
NEWLINE = builds.EXAMPLES / "newline.slop"
PROOF = SEARCH.with_name("lower_bound-wasm.proof")


class ByteRules(unittest.TestCase):
    def test_symbolic_read_from_a_branch_with_overwritten_cells(self):
        def facts(ops):
            cell, value = ops.Int("at"), ops.Int("x")
            ok = ops.Bool("ok")
            base = ops.Array("a", ops.IntSort(), ops.IntSort())
            data = ops.Store(ops.Store(base, 0, 17), 0, 42)
            literal = byte_logic.literal_array(ops, b"\0\xffab")
            return [ops.If(ok, data, literal)[cell]==value]

        raw, names = integer_terms.encode(facts(z3), ranges=True)
        self.assertEqual(raw, rt.encode(facts(rt)))
        self.assertEqual(list(rk.inputs(raw)),list(names))
        for ok, pos in product((True, False),range(-1,6)):
            literal = b"\0\xffab"
            value = (42 if pos==0 else 11) if ok else (literal[pos] if 0<=pos<len(literal) else 0)
            args = [ok, [11, []], pos, value]
            g = rk.Ground(raw, k.Budget(), values=args)
            g.problem().refute([], k.Budget())
            with self.assertRaises(k.Invalid):
                rk.Ground(raw, k.Budget(), values=[*args[:-1], value+1]).problem().refute([], k.Budget())

    def test_conditional_arrays_follow_bound_indices_and_exact_storage(self):
        i = rt.Int("i")
        flag = rt.Bool("flag")
        left = byte_logic.literal_array(rt, b"\x00\xff")
        right = rt.Store(left, 1, 17)
        expr = rt.If(flag, left, right)[i] == rt.If(i==1, rt.If(flag,255,17), 0)
        question = rt.encode([rt.Not(rt.ForAll(i, expr))])
        ground = rk.Ground(question, k.Budget())
        q, = ground.claims
        ground.instance([q])
        steps = integer_search.refutation(ground.problem(), k.Budget())
        rk.check(question, {"instances":ground.actions,"steps":steps}, k.Budget(), witness=False)
        a = z3.Array("a", z3.IntSort(), z3.IntSort())
        with self.assertRaises(k.Unsupported):
            integer_terms.encode([a==z3.Store(a,0,255)], ranges=True)
        with self.assertRaises(k.Unsupported):
            rt.Store(rt.Int("i"), 0, 42)
        with self.assertRaises(TypeError):
            rt.Store(left, 1, True)

    def test_arithmetic_conflicts_cannot_change_their_bound_signs(self):
        x = rt.Int("x")
        problem = k.Problem(rt.encode([rt.Or(x<=2, x>=5)]))
        # In the generated question, atom 2 means x<=2 and atom 3
        # means x>=5. Both cannot be true. Either may hold alone.
        self.assertEqual(problem.bounds, {2: {1:1,0:-2}, 3: {1:-1,0:5}})
        conflict = [[2,3], [[0,1,1]]]
        before = list(problem.clauses)
        for bad in (None, [], [[],[]], [[1,3],[]], [[2,3],[]], [[2,3],[[0,1,0]]],
                    [[-2,3],[[0,1,1]]], [[2,-3],[[0,1,1]]], [[-2,-3],[[0,1,1]]],
                    [[2,2],[]], [[2,-2],[[0,1,1]]], [[False,3],[]], [[3,4],[]]):
            with self.assertRaises(k.Invalid):
                problem.conflict(bad, k.Budget())
        self.assertEqual(problem.clauses, before)
        problem.conflict(conflict,k.Budget())
        self.assertEqual(problem.clauses[-1], (-2,-3))
        with self.assertRaises(k.Invalid):
            problem.refute([],k.Budget())
        for indices in ([], [1], [False], [0,0], [0,2,1], [0,True], [0,len(problem.clauses)], None):
            with self.assertRaises(k.Invalid):
                problem.subset(indices)

    def test_every_small_satisfiable_subset_stays_satisfiable(self):
        x = rt.Int("x")
        problem = k.Problem(rt.encode([rt.Or(x==1, x==3), x>=2]))
        # Deleting even a critical clause may lose information but
        # cannot justify rejecting this real model.
        for i in range(1, len(problem.clauses)):
            indices = [n for n in range(len(problem.clauses)) if n!=i]
            weakened = problem.subset(indices)
            self.assertIsNotNone(next(integer_search.assignments(weakened,k.Budget()), None))


class ByteCertificates(unittest.TestCase):
    call = policy.ProofPolicy.call
    script = builds.VerifiedBuild.script

    def setUp(self):
        builds.VerifiedBuild.setUp(self)
        self.env["PYTHON"] = self.script("bare", "exec "+shlex.quote(sys.executable)+' -I -S "$@"')

    def both(self, entry, *, library=None, target="native"):
        opts = {"compiler": builds.COMPILER, "library":library,"target":target}
        saved = certify.certify(entry,output=self.output,**opts)
        with patch.object(z3, "SolverFor", side_effect=AssertionError("solver")), \
                patch.object(range_search,"evidence", side_effect=AssertionError("search")):
            replay = certify.certify(entry,recheck=self.output,**opts)
        self.assertEqual(saved["functions"],replay["functions"])
        self.assertEqual(saved["certificate"]["format"],certificates.BYTE_FORMAT)
        self.assertEqual(replay["certificate"]["solver_queries"],0)
        self.assertEqual(replay["certificate"]["clause_queries"],0)
        self.assertNotIn("executable_proof",replay)
        self.assertNotIn("solver",replay)
        return saved

    def test_checked_in_binary_search_proves_three_functions_and_executes(self):
        saved = self.both(SEARCH, target=WASM)
        self.assertEqual((len(saved["functions"]),saved["obligations"]), (3,29))
        result = self.call("certify", SEARCH, "--target", WASM, "--recheck", PROOF, "--json")
        report = json.loads(result.stdout)
        self.assertEqual(report["certificate"]["questions"],34)
        self.assertEqual(report["certificate"]["solver_queries"],0)
        proof = SEARCH.with_name("lower_bound-native.proof")
        self.assertFalse(self.call("run", SEARCH, "--proof",proof).stdout)
        result = self.call("build", SEARCH, "--proof", proof, "--require-code-proof", "--json",
                           "-o", self.work/"strict", status=1)
        self.assertEqual(json.loads(result.stderr)["code"],"code_profile")

    def test_compiled_search_matches_a_scan_with_duplicates_and_every_key(self):
        cmd = verified.command_for(builds.COMPILER, builds.ROOT, SEARCH)
        code, _, _ = verified.replay_unit(cmd, SEARCH.with_name("lower_bound-native.proof"))
        # Probe all sorted two-byte inputs and a longer input containing
        # every byte four times. Include the empty and one-byte cases.
        harness = b"#define main sample_entry\n"+code+b"""
#undef main
static int check_pairs(uint8_t *items, size_t length) {
    Bytes src = {items, length};
    size_t i = 0;
    for (unsigned key = 0; key < 256; ++key) {
        while (i < length && items[i] < key) ++i;
        if (sl_0_lower_bound(src, key) != i) return 1;
    }
    return 0;
}
int main(void) {
    uint8_t items[1024];
    for (unsigned i = 0; i < sizeof items; ++i) items[i] = (uint8_t)(i/4);
    if (check_pairs(items, 0) || check_pairs(items, sizeof items)) return 1;
    for (unsigned a = 0; a < 256; ++a) {
        items[0] = a;
        if (check_pairs(items, 1)) return 1;
        for (unsigned b = a; b < 256; ++b) {
            items[1] = b;
            if (check_pairs(items, 2)) return 1;
        }
    }
    return 0;
}
"""
        build_c(self.output, harness)
        subprocess.run([self.output], timeout=30, check=True)

    @unittest.skipUnless(binary.ZIG, "Zig required to build WASI")
    def test_binary_search_wasi_build_has_a_source_proof_only(self):
        result = self.call("wasm", SEARCH, "--proof", PROOF, "--zig",binary.ZIG,
                           "--json","-o",self.output,timeout=120)
        report = json.loads(result.stdout)
        self.assertEqual(report["certificate"]["solver_queries"],0)
        self.assertNotIn("executable_proof",report)

    def test_input_is_arbitrary_bytes_even_without_the_solver(self):
        self.both(NEWLINE)
        for name, proof in ((NEWLINE, NEWLINE.with_name("newline-native.proof")),
                            (builds.EXAMPLES/"header.slop", self.work/"header.proof")):
            if not proof.exists():
                self.both(name)
                proof.write_bytes(self.output.read_bytes())
            result = self.call("build",name,"--proof",proof,"-o",self.output,"--json")
            report = json.loads(result.stdout)
            self.assertTrue(report["input"]["requires_successful_read"])
            self.assertEqual(report["certificate"]["solver_queries"],0)
            self.assertNotIn("executable_proof",report)
            for data in (b"", b"a", b"S:", b"hi", b"S:hi", b"S:hi\n", b"\xff\0\n", bytes(range(256))):
                run = subprocess.run([self.output],input=data,capture_output=True,timeout=10)
                passed = b"\n" in data if name==NEWLINE else data in (b"S:hi",b"hi")
                self.assertEqual((run.returncode,run.stdout,run.stderr), (int(not passed),b"",b""))

    def test_all_primitive_searches_and_their_assumptions(self):
        self.source.write_text("".join(binary.ByteContracts.search_functions())+"\nfn main()->Unit = ()")
        saved = self.both(self.source)
        self.assertEqual(set(saved["runtime_functions"]),byte_logic.SEARCHES)
        result = self.call("check",self.source,"--proof",self.output,"--json")
        self.assertEqual(set(json.loads(result.stdout)["runtime_functions"]),byte_logic.SEARCHES)

    def test_byte_predicates_views_and_whole_values(self):
        for expr in (
            'fn f(x:Bytes)->Bool ensures out==all(0,x.len,|i| x[i]<128) = is_ascii(x)',
            'fn f(x:Bytes)->Bool ensures out==(x=="Ab" || x=="AB" || x=="aB" || x=="ab") = ascii_eq(x,"ab")',
            'fn f()->Bool ensures !out = ascii_eq("É","é")',
            'fn f(x:Bytes)->Bool ensures out==ascii_eq(x,"content-security-policy-report-only") = '
            'ascii_eq(x,"content-security-policy-report-only")',
            'fn f(x:Bytes)->Bool ensures out==(x=="application/x-www-form-urlencoded") = x=="application/x-www-form-urlencoded"',
            'fn f(s:Bytes,t:Bytes)->Bool ensures out==(t.len<=s.len && s[0..t.len]==t) = starts_with(s,0,t)',
            'fn f(a:Bytes,b:Bytes,x:Bool)->Bytes ensures out==(if x then a else b) = if x then a else b',
            'fn f(a:Bytes,i:usize)->Bytes requires i<=a.len ensures out==a[i..a.len] = a[i..a.len]',
            'fn f(a:Bytes,b:Bytes)->Bool ensures out==(a.len==b.len && all(0,a.len,|i| a[i]==b[i])) = a==b',
        ):
            with self.subTest(expr=expr):
                self.source.write_text(expr+"\n")
                self.both(self.source,library="f")

    def test_tampering_with_clauses_and_arithmetic_conflicts_blocks_linking(self):
        src = builds.EXAMPLES/"header.slop"
        saved = self.both(src)
        self.assertGreater(saved["certificate"]["clause_queries"],0)
        doc = json.loads(self.output.read_bytes())
        index = next(i for i,r in enumerate(doc["questions"]) if r.get("refutation",{}).get("conflicts"))
        self.env["CC"] = self.script("forbidden", "touch invoked; exit 83")
        prior = self.work/"good"
        prior.write_bytes(b"previous")
        for field in ("clauses", "conflicts", "bound"):
            broken = deepcopy(doc)
            case = broken["questions"][index]["refutation"]
            if field == "bound":
                case["conflicts"][0][0][0] = 0
            else:
                case[field] = []
            self.output.write_bytes(certificates.packed(broken))
            result = self.call("build",src,"--proof",self.output,"--json","-o",prior,status=1)
            self.assertEqual(json.loads(result.stderr)["code"],"certificate_invalid")
            self.assertEqual(prior.read_bytes(),b"previous")
            self.assertFalse((self.work/"invoked").exists())

    def test_parallel_proofs_cannot_bypass_target_limits(self):
        for name in ("parallel_count","supervised_count"):
            with self.assertRaises(verified.Failure) as issue:
                self.both(builds.EXAMPLES/(name+".slop"), target=WASM)
            self.assertEqual(issue.exception.fields["code"],"unsupported_target")
