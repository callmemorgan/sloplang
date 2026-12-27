"""Proof dependencies follow resolved calls, including across import cycles."""

import itertools
import os
import subprocess
import sys
import unittest

from lab import focus_proof, test_focus_proof as focus, test_induction as induction, verified
from tools import certify


EXAMPLES = focus.EXAMPLES / "contracts"
TREES = (EXAMPLES / "trees.slop").read_text()
TREE = (EXAMPLES / "tree_reader.slop").read_text()
PAIR = (EXAMPLES / "pair_reader.slop").read_text()
PARITY = {
    "a": """use b.{odd}
pub fn even(n:u8)->Bool requires n<128 ensures out==(n%2==0) decreases n =
 if n==0 then true else odd(n-1)
""",
    "b": """use a.{even}
pub fn odd(n:u8)->Bool requires n<128 ensures out==(n%2==1) decreases n =
 if n==0 then false else even(n-1)
""",
}
BOTH = """use a.{even}
use b.{odd}
fn main()->usize ensures out==0 = if even(126) && odd(127) then 0 else 1
"""


class ModuleContracts(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    query = focus.FocusProofTests.query
    verify = induction.InductionTests.verify
    native = induction.InductionTests.native

    def put(self, name, source):
        path = self.root / f"{name}.slop"
        path.write_text(source)
        return path

    def test_only_the_checked_count_can_advance_a_cursor(self):
        source = (EXAMPLES / "advance.slop").read_text()
        wrong = source.replace("fits_range(at,count,limit)", "fits_range(at,0,limit)")
        for target in ("native", "wasm32-wasi"):
            with self.subTest(target=target):
                _, good = self.verify(source, target=target)
                issue = self.verify(wrong, "out_of_range", target=target)
                command = verified.command_for(focus.SLOPC, focus.ROOT, self.entry, target=target)
                with self.assertRaises(verified.Failure) as failed:
                    verified.build_unit(command, no_z3=True)
                for failure in (issue, failed.exception.fields):
                    self.assertEqual(failure["code"], "out_of_range")
                    self.assertEqual(failure["contract_calls"], ["fits_range"])
                    args = failure["inputs"]
                    self.assertLessEqual(args["at"], args["limit"])
                    total = args["at"] + args["count"]
                    self.assertEqual(failure["outcome"]["value"], total)
                    self.assertGreaterEqual(total, 1 << good["usize_bits"])

    def test_recursive_group_is_the_same_from_either_side(self):
        for name, source in PARITY.items():
            self.put(name, source)
        cache = self.root / "cache"
        for source in (BOTH, BOTH.replace("use a.{even}\nuse b.{odd}", "use b.{odd}\nuse a.{even}")):
            for target, limit in (("native", None), ("wasm32-wasi", 128)):
                _, result = self.verify(source, target=target, cache=cache)
                self.assertEqual(result.get("frames_per_group"), limit)
                self.assertEqual(result.get("requires_sufficient_stack", False), target == "native")
                self.assertEqual(result["calls"], 4)
                self.assertEqual({r["name"] for r in result["functions"] if r.get("recursive")}, {"even", "odd"})
                self.assertEqual(len(result["modules"]), 3)
            self.native(source)
        for name, target in (("a", "even"), ("b", "odd")):
            report = self.query(target, entry=self.root/f"{name}.slop")
            self.assertEqual({r["name"] for r in report["functions"]}, {"even", "odd"})
            self.assertEqual(report["calls"], 2)

    def test_live_edits_cannot_reuse_a_broken_cycle(self):
        cache = self.root / "proofs"
        a, b = (self.put(n, s) for n, s in PARITY.items())
        self.verify(BOTH, cache=cache)
        _, warm = self.verify(BOTH, cache=cache)
        if warm["reuse"]["cache"] != "bypass":
            self.assertEqual(warm["reuse"]["reused"], 3)
        for before, after, code in (("even(n-1)", "even(n)", "recursive_decrease"),
                                    ("decreases n", "", "recursive_call"),
                                    ("n<128", "n<127", "precondition"),
                                    ("false", "true", "postcondition")):
            with self.subTest(code=code):
                b.write_text(PARITY["b"].replace(before, after))
                cached = self.verify(BOTH, code, cache=cache)
                cold = self.verify(BOTH, code)
                self.assertEqual(cold, cached)
                if code == "recursive_decrease":
                    self.assertEqual((cached["file"], cached["contract_file"]), (str(b), str(a)))
                    text = focus_proof.explain(cached)
                    self.assertIn(str(a), text)
                    self.assertIn(str(b), text)
                b.write_text(PARITY["b"])
                self.verify(BOTH, cache=cache)

    def test_imports_can_form_a_cycle_without_recursion(self):
        # The import graph is cyclic. The runtime graph is acyclic.
        a = self.put("a", """use b.{g}
pub fn base(x:u8)->u8 ensures out==x = x
pub fn f(x:u8)->u8 ensures out==g(x) = g(x)
""")
        b = self.put("b", """use a.{base}
pub fn g(x:u8)->u8 ensures out==base(x) = base(x)
""")
        main = "use a.{f}\nfn main()->usize ensures out==5 = usize(f(5))\n"
        cache = self.root/"proofs"
        _, report = self.verify(main, cache=cache)
        self.assertNotIn("recursion_limit", report)
        rows = {r["name"]: r for r in report["functions"]}
        self.assertEqual(rows["g"]["proof_calls"][0]["callee_file"], str(a))
        self.assertEqual(rows["f"]["proof_calls"][0]["callee_file"], str(b))
        # A legitimate change to a transitive equation invalidates main's proof.
        a.write_text(a.read_text().replace("ensures out==x = x", "ensures out==0 = 0"))
        self.assertEqual(self.verify(main, "postcondition", cache=cache)["function"], "main")

    def test_proof_cycle_through_a_body_or_an_equation_is_rejected(self):
        a = self.put("a", "use b.{g}\npub fn f(x:u8)->u8 ensures out==g(x) = x\n")
        main = "use a.{f}\nfn main()->Unit = ()\n"
        for definition in ("ensures out==x = f(x)", "ensures out==f(x) = x"):
            b = self.put("b", "use a.{f}\npub fn g(x:u8)->u8 "+definition+"\n")
            issue = self.verify(main, "unsupported_proof")
            self.assertEqual(dict(zip(issue["cycle"], issue["cycle_files"], strict=True)),
                             {"f": str(a), "g": str(b)})

    def test_certificate_binds_both_files_and_the_entry(self):
        a, b = (self.put(n, s) for n, s in PARITY.items())
        saved = self.root/"cycle.proof"
        for path, name in ((a, "even"), (b, "odd")):
            result = certify.certify(path, compiler=focus.SLOPC, library=name, output=saved)
            self.assertEqual(len(result["modules"]), 2)
            again = certify.certify(path, compiler=focus.SLOPC, library=name, recheck=saved)
            self.assertEqual(again["certificate"]["solver_queries"], 0)
        with self.assertRaises(verified.Failure) as caught:
            certify.certify(a, compiler=focus.SLOPC, library="even", recheck=saved)
        self.assertEqual(caught.exception.fields["code"], "certificate_context")
        a.write_text(PARITY["a"].replace("odd(n-1)", "odd(n)"))
        with self.assertRaises(verified.Failure) as caught:
            certify.certify(b, compiler=focus.SLOPC, library="odd", recheck=saved)
        self.assertEqual(caught.exception.fields["code"], "certificate_context")

    def test_tree_rollback_count_and_rank(self):
        tree = self.put("tree_reader", TREE)
        pair = self.put("pair_reader", PAIR)
        for target in ("native", "wasm32-wasi"):
            _, r = self.verify(TREES, target=target)
            self.assertEqual(len(r["modules"]), 3)
            self.assertEqual((r["calls"], r.get("frames_per_group")), (4, None if target == "native" else 128))
        for name, path, before, after, code in (
                ("tree", tree, "next=at+1", "next=at", "recursive_decrease"),
                ("tree", tree, "if leaves>0", "if leaves>=0", "postcondition"),
                ("pair", pair, "left+right", "left+right+1", "postcondition"),
                ("pair", pair, "next==src.len || src[next]!=44", "src[next]!=44", "out_of_bounds"),
                ("pair", pair, "src[next]!=41", "src[next]!=33", "postcondition"),
                ("pair", pair, "src[next]!=44", "src[next]!=45", "postcondition")):
            with self.subTest(name=name, before=before):
                err = self.query(name, "--replace", before, after, entry=path, expect=1)
                self.assertEqual(err["code"], code)
                if before == "if leaves>0":
                    self.assertEqual(err["outcome"]["out"], 0)
                    self.assertNotEqual(err["outcome"]["at"], err["inputs"]["at"])
                    self.assertEqual(err["goal"], "ensures out==0 ==> at==old(at)")
        self.assertEqual(tree.read_text(), TREE)
        self.assertEqual(pair.read_text(), PAIR)
        # Raising the bound by one leaves a valid source induction on the
        # native target. A WASI caller could then exhaust the guard budget.
        pair.write_text(PAIR.replace("63", "64"))
        tree.write_text(TREE.replace("63", "64"))
        self.verify(TREES.replace("63", "64"))
        issue = self.verify(TREES.replace("63", "64"), "recursion_limit", target="wasm32-wasi")
        self.assertGreaterEqual(issue["outcome"]["rank"], 128)

    def test_tree_recognizer_against_bottom_up_reduction(self):
        self.put("tree_reader", TREE)
        self.put("pair_reader", PAIR)
        self.entry.write_text(TREES)
        binary = self.root/"trees"
        result = subprocess.run([focus.LAUNCHER, "build", self.entry, "-o", binary],
                                env=dict(os.environ, SLOPC=str(focus.SLOPC), PYTHON=sys.executable),
                                capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        short = (bytes(p) for length in range(4) for p in itertools.product(b"(x,)", repeat=length))
        samples = [*short, b"(x,x)", b"((x,x),(x,x))", b"(x,)", b"x\n", b"(x,\0)", b"(x,x)x"]
        for depth in (1, 3, 15, 16):
            samples += [b"("*depth+b"x"+b",x)"*depth, b"(x,"*depth+b"x"+b")"*depth]
        for text in samples:
            reduced = text
            while b"(x,x)" in reduced:
                reduced = reduced.replace(b"(x,x)", b"x")
            want = text.count(b"x") if len(text)<=63 and reduced==b"x" else 0
            result = subprocess.run([binary], input=text, capture_output=True, timeout=5)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (want, b"", b""), text)
