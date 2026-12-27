"""Check byte counts against complete inputs, even for nonvacuity questions."""

from itertools import product
import json
import shlex
import subprocess
import sys
import unittest
from unittest.mock import patch

import z3

from lab import (certificates, integer_kernel as k, local_ranges, local_witness,
                 range_kernel as rk, replay_terms as rt, test_module_contracts as modules,
                 test_policy as policy, test_verified as builds, verified)
from lab.test_slice_contracts import unpack
from tools import certify


WASI = "wasm32-wasi"
TREES = builds.EXAMPLES/"trees.slop"
SAVED = TREES.with_name("trees-wasm.proof")
COUNTER = (builds.EXAMPLES/"parallel_count.slop").read_text().split("\nfn lines")[0]
SPLIT = COUNTER+"""fn total(in s:[u8],i:usize)->usize
 requires i<=s.len
 ensures out==count_byte(s,10)
= count(10,s[0..i],0)+count(10,s[i..s.len],i)
fn main(in s:[u8])->usize !{io,alloc}
 ensures out==count_byte(s,10)
= total(s,s.len/2)
"""
QUANTIFIED = """fn main(in s:[u8])->usize !{io,alloc}
 ensures out==0 && all(0,s.len,|i| count_byte(s[i..i+1],s[i])==1)
= 0
"""


class CountKernel(unittest.TestCase):
    def test_breakpoints_and_replacements_on_both_sides_of_zero(self):
        source = rt.Array("source", "Int", "Int")
        changed = rt.Store(rt.Store(source, -1, 7), 3, 0)
        index = rt.Int("index")
        computed = rt.Lambda(index, rt.If(index < -1, 0, 7))
        for variant, byte, end in product(range(4), (0, 1, 7), range(-6, 7)):
            data = (source, changed, computed, rt.If(rt.Bool("take"), changed, source))[variant]
            cells = local_witness.Cells(0, ((-4, 1), (-2, 0), (0, 7), (5, 1)))
            inputs = {("Array", "source"): cells, ("Bool", "take"): True}
            want = []
            lo, hi = sorted((0, end))
            for i in range(lo, hi):
                value = cells.at(i)
                if variant in (1, 3):
                    value = {-1: 7, 3: 0}.get(i, value)
                if variant == 2:
                    value = 0 if i < -1 else 7
                want.append(value)
            count = rt.prefix(data, byte, rt.IntVal(end)-1+1)
            expected = want.count(byte) * (-1 if end < 0 else 1)
            self.assertEqual(local_witness.Model(inputs, k.Budget()).eval(count).as_long(), expected)
            nodes = rt.encode([count == expected])
            array = [cells.default, list(map(list, cells.changes))]
            values = [array if name[0] == "Array" else True for name in rk.inputs(nodes)]
            ground = rk.Ground(nodes, k.Budget(), values=values)
            self.assertIs(k.value_of(ground.nodes[:ground.root+1], []), False)
        with self.assertRaises(k.Unsupported):
            rk.Ground(rt.encode([rt.prefix(computed, 0, 2**64) == 0]), k.Budget(), values=[])

    def test_invalid_witness_and_unsupported_span_are_rejected(self):
        data = rt.Array("a", "Int", "Int")
        claim = rt.encode([rt.prefix(data, 97, 2) == 2])
        proof, _ = local_ranges.search(claim, k.Budget(), values=[[97, []]])
        rk.check(claim, proof, k.Budget(), witness=True)
        proof["values"] = [[97, [[1, 98]]]]
        with self.assertRaises(k.Invalid):
            rk.check(claim, proof, k.Budget(), witness=True)
        impossible = rt.encode([rt.prefix(data, 97, 2) > 2])
        result = local_ranges.evidence(impossible, k.Budget())["refutation"]
        rk.check(impossible, result, k.Budget(), witness=False)
        for bad in (None, True, 0, -1, 9, []):
            with self.assertRaises(k.Invalid):
                rk.check(impossible, dict(result, count_span=bad), k.Budget(), witness=False)

    def test_short_search_cannot_discharge_a_claim(self):
        # No witness exists in the small sample. A million matching
        # bytes are represented by just a default value.
        data = rt.Array("src", "Int", "Int")
        end = rt.Int("n")
        raw = rt.encode([end == 2**20, rt.prefix(data, 97, end) == end])
        self.assertIsNone(local_ranges.short_prefixes(raw, k.Budget(), 4))
        proof = local_ranges.evidence(raw, k.Budget())["witness"]
        rk.check(raw, proof, k.Budget(), witness=True)
        self.assertIn([97, []], proof["values"])

    def test_quantified_count_depends_on_the_bound_index(self):
        i = rt.Int("i")
        data = rt.Array("s", "Int", "Int")
        rule = rt.ForAll(i, rt.Implies(rt.And(0 <= i, i <= 5), rt.prefix(data, 9, i) == i))
        nodes = rt.encode([rule])
        proof, _ = local_ranges.search(nodes, k.Budget(), values=[[9, []]])
        rk.check(nodes, proof, k.Budget(), witness=True)
        proof["values"] = [[9, [[3, 10], [4, 9]]]]
        with self.assertRaises(k.Invalid):
            rk.check(nodes, proof, k.Budget(), witness=True)


class CountCertificates(unittest.TestCase):
    call = policy.ProofPolicy.call
    script = builds.VerifiedBuild.script

    def setUp(self):
        builds.VerifiedBuild.setUp(self)
        self.env["PYTHON"] = self.script("bare", 'exec '+shlex.quote(sys.executable)+' -I -S "$@"')
        self.proof = self.work/"count proof"

    def test_writers_replay_across_modules_and_check_the_same_bindings(self):
        for target in ("native", WASI):
            expected = None
            for local in (True, False):
                made = certify.certify(TREES, compiler=builds.COMPILER, output=self.proof,
                                       no_z3=local, target=target)
                self.assertEqual(made["certificate"]["format"], certificates.COUNT_FORMAT)
                # WASI additionally bounds the initial rank at each public
                # entry (tree, pair) and in main's call to tree.
                bounds = 3 if target == WASI else 0
                self.assertEqual(made["obligations"], 47 + bounds)
                self.assertEqual(made["certificate"]["questions"], 57 + bounds)
                self.assertEqual(made.get("requires_sufficient_stack", False), target == "native")
                self.assertEqual(len(made["modules"]), 3)
                doc = json.loads(self.proof.read_bytes())
                questions = [(row["question"], "witness" in row) for row in doc["questions"]]
                if expected is not None:
                    self.assertEqual(questions, expected)
                expected = questions
                result = self.call("certify", TREES, "--target", target, "--recheck", self.proof, "--json")
                self.assertEqual(json.loads(result.stdout)["functions"], made["functions"])
        with patch.object(z3, "SolverFor", side_effect=AssertionError("solver")), \
                patch.object(local_ranges, "search", side_effect=AssertionError("search")):
            replay = certify.certify(TREES, compiler=builds.COMPILER, target=WASI, recheck=SAVED)
        self.assertEqual(replay["certificate"]["solver_queries"], 0)
        self.assertEqual(replay["frames_per_group"], 128)

    def test_abstract_count_cannot_make_a_vacuous_contract_look_restrictive(self):
        for condition in ('s.len!=2 || s[0]!=97 || s[1]!=97 || count_byte(s,97)==2',
                          's.len!=5 || s!="aaaaa" || count_byte(s,97)==5',
                          's.len!=2 || count_byte(s,97)+count_byte(s,98)<=2',
                          'count_byte(s,10)<=s.len'):
            self.source.write_text(f"fn main(in s:[u8])->usize !{{io,alloc}} ensures out==0 || {condition} = 0\n")
            cmd = verified.command_for(builds.COMPILER, builds.ROOT, self.source)
            with self.assertRaises(verified.Failure) as caught:
                verified.prove_unit(cmd)
            self.assertEqual(caught.exception.fields["code"], "vacuous_postcondition")
            for local in (True, False):
                self.proof.write_bytes(b"prior")
                with self.assertRaises(verified.Failure) as caught:
                    certify.certify(self.source, compiler=builds.COMPILER, output=self.proof, no_z3=local)
                self.assertEqual(caught.exception.fields["code"], "vacuous_postcondition")
                self.assertEqual(self.proof.read_bytes(), b"prior")

    def test_a_restrictive_result_cannot_hide_an_unconstrained_output(self):
        stream = """fn main(in s:[u8])->usize !{io,alloc}
 ensures out==0
 ensures stdout=="" || s.len!=2 || s[0]!=97 || s[1]!=97 || count_byte(s,97)==2
= {
 print_bytes("")
 0
}
"""
        slot = """pub fn loose(in s:[u8],mut slot:usize)->usize !{state}
 ensures out==0
 ensures slot==old(slot) || s.len!=2 || s[0]!=97 || s[1]!=97 || count_byte(s,97)==2
= 0
fn main()->Unit = ()
"""
        for source, code, field, name in ((stream, "vacuous_output", "stream", "stdout"),
                                          (slot, "vacuous_postcondition", "output", "slot")):
            self.source.write_text(source)
            cmd = verified.command_for(builds.COMPILER, builds.ROOT, self.source)
            for evidence in (None, certificates.Evidence(), certificates.Evidence(no_z3=True)):
                with self.assertRaises(verified.Failure) as caught:
                    verified.prove_unit(cmd, evidence=evidence)
                self.assertEqual(caught.exception.fields["code"], code)
                self.assertEqual(caught.exception.fields[field], name)

    def test_split_ranges_concatenation_and_a_bound_variable(self):
        joined = COUNTER+"""fn main(in s:[u8])->usize !{io,alloc}
 ensures out+1==count_byte(concat("A",s),65)
= count(65,s,0)
"""
        for body in (SPLIT, joined, QUANTIFIED):
            self.source.write_text(body)
            cmd = verified.command_for(builds.COMPILER, builds.ROOT, self.source)
            original = verified.prove_unit(cmd)[1]
            for local in (True, False):
                checked = certify.certify(self.source, compiler=builds.COMPILER, output=self.proof, no_z3=local)
                self.assertEqual(checked["functions"], original["functions"])
        self.source.write_text(QUANTIFIED.replace("==1", "==0"))
        failed = self.call("check", self.source, "--no-z3", "--json", status=1)
        self.assertEqual(json.loads(failed.stderr)["code"], "postcondition")

    def test_tree_edits_preserve_the_old_binary_and_report_a_counterexample(self):
        self.source.write_text(modules.TREES)
        tree, pair = self.work/"tree_reader.slop", self.work/"pair_reader.slop"
        args = ("build", self.source, "--no-z3", "--json", "-o", self.output)
        tree.write_text(modules.TREE)
        pair.write_text(modules.PAIR)
        self.call(*args)
        for text, count in ((b"x", 1), (b"(x,(x,x))", 3), (b"(x-x)", 0), (b"(x,)", 0), (b"x\n", 0)):
            self.assertEqual(subprocess.run([self.output], input=text, timeout=10).returncode, count)
        old = self.output.read_bytes()
        self.env["CC"] = self.script("forbidden", "touch invoked; exit 73")
        for path, before, after, code in (
            (tree, "next=at+1", "next=at", "recursive_decrease"),
            (tree, "if leaves>0", "if leaves>=0", "postcondition"),
            (pair, "left+right", "left+right+1", "postcondition"),
            (pair, "next==src.len || src[next]!=44", "src[next]!=44", "out_of_bounds"),
            (pair, "src[next]!=41", "src[next]!=33", "postcondition"),
            (pair, "src[next]!=44", "src[next]!=45", "postcondition"),
        ):
            previous = path.read_text()
            path.write_text(previous.replace(before, after))
            failed = self.call(*args, status=1)
            error = json.loads(failed.stderr)
            self.assertEqual(error["code"], code)
            if error.get("contract_calls"):
                self.assertEqual(error["witness"], "contract")
                self.assertEqual(error["replay"]["status"], "unknown")
            else:
                self.assertEqual(error["witness"], "input")
            if after == "src[next]!=45":
                data = bytes(unpack(error["inputs"]["src"]))
                self.assertIn(b"-", data[error["inputs"]["at"]:error["outcome"]["at"]])
            self.assertEqual(self.output.read_bytes(), old)
            self.assertFalse((self.work/"invoked").exists())
            path.write_text(previous)
