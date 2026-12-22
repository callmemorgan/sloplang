"""Local counterexamples come from checked answers and never authorize a build."""

import json
import shlex
import sys
import unittest
from unittest.mock import patch

from lab import (certificates, integer_kernel as kernel, local_witness,
                 test_policy as policy, test_verified as builds, verified)
from lab.test_slice_contracts import unpack


class LocalWitness(unittest.TestCase):
    call = policy.ProofPolicy.call
    script = builds.VerifiedBuild.script

    def setUp(self):
        builds.VerifiedBuild.setUp(self)
        self.env["PYTHON"] = self.script("plain", 'exec '+shlex.quote(sys.executable)+' -I -S "$@"')
        self.output.write_bytes(b"previous")

    def denied(self, source, code="postcondition", *, library="f"):
        self.source.write_text(source)
        command = ["certify", self.source, "--no-z3", "--json", "-o", self.output]
        if library:
            command.extend(["--library", library])
        result = self.call(*command, status=1)
        self.assertEqual(self.output.read_bytes(), b"previous")
        self.assertFalse(result.stdout)
        issue = json.loads(result.stderr)
        self.assertEqual(issue["code"], code, issue)
        return issue

    def test_bad_caller_and_both_ends_of_machine_arithmetic(self):
        issue = self.denied(builds.INCREMENT.replace("41", "255"), "precondition", library=None)
        self.assertEqual((issue["witness"], issue["arguments"]), ("input", {"n": 255}))
        text = self.call("check", self.source, "--no-z3", status=1)
        self.assertIn(b"add_one(n=255)", text.stderr)
        for ty, op, limit, bad in (("u8", "+", 255, 256), ("i8", "-", -128, -129)):
            issue = self.denied(f"fn f(x:{ty})->{ty} ensures out==x = x{op}1", "out_of_range")
            self.assertEqual((issue["inputs"], issue["outcome"]), ({"x":limit}, {"value":bad}))

    def test_contract_witness_and_actual_helper_are_distinct(self):
        body = """fn helper(x:u8)->u8 ensures out<=x = x
fn main()->usize ensures out==0 = if helper(4)==4 then 0 else 1
"""
        error = self.denied(body, library=None)
        self.assertEqual(error["witness"], "contract")
        self.assertEqual(error["replay"]["status"], "not_reproduced")
        detail = error["replay"]["difference"]
        self.assertEqual(detail["arguments"], {"x":4})
        self.assertLess(detail["allowed"]["out"], 4)
        self.assertEqual(detail["computed"], {"out":4})
        wrong = self.denied(builds.INCREMENT.replace("==42", "==40"), library=None)
        self.assertEqual(wrong["replay"]["status"], "reproduced")
        self.assertEqual(wrong["outcome"], {"out":1})

    def test_only_active_payloads_are_displayed(self):
        source = """fn wrap(x:u8)->Result[u8,u8] = Ok(x)
fn f(x:u8)->Bool ensures out = match wrap(x) { Ok(n) => true, Err(e) => false }
"""
        replay = self.denied(source)["replay"]
        self.assertEqual(replay["status"], "not_reproduced")
        self.assertEqual(list(replay["difference"]["allowed"]["out"]), ["Err"])
        self.assertEqual(list(replay["difference"]["computed"]["out"]), ["Ok"])
        source = (builds.EXAMPLES/"reading.slop").read_text().replace("n >= 100 then High else Normal\n}",
                                                                     "n > 100 then High else Normal\n}")
        issue = self.denied(source, library="alert")
        self.assertEqual((issue["inputs"], issue["outcome"]), ({"r":{"Sample":100}}, {"out":"Normal"}))
        source = (builds.EXAMPLES/"optional.slop").read_text()
        source = source.replace("\n= if xs.len == 0 then None else Some(xs[0])", "\n= None")
        issue = self.denied(source, library="first")
        self.assertEqual(issue["outcome"], {"out":"None"})
        self.assertGreater(issue["inputs"]["xs"]["len"], 0)

    def test_checked_slice_and_byte_assignments_reproduce_the_result(self):
        issue = self.denied("fn f(in xs:[usize])->usize requires xs.len>=2 && xs[0]==1 "
                            "ensures out==xs[0] = xs[xs[0]]")
        cells = unpack(issue["inputs"]["xs"])
        self.assertEqual(cells[0], 1)
        self.assertNotEqual(cells[0], cells[1])
        self.assertEqual(issue["outcome"], {"out":cells[1]})
        issue = self.denied("fn f(x:Bytes)->Bool ensures out==contains(x,98) = contains(x,97)")
        data = unpack(issue["inputs"]["x"])
        self.assertEqual(issue["outcome"]["out"], 97 in data)
        self.assertNotEqual(97 in data, 98 in data)
        issue = self.denied("fn f(x:Bytes)->Bytes ensures out==x = if x.len>0 then x[1..x.len] else x")
        data = unpack(issue["inputs"]["x"])
        self.assertTrue(data)
        self.assertEqual(unpack(issue["outcome"]["out"]), data[1:])

    def test_skipped_calls_and_induction_states_have_different_meanings(self):
        reader = (builds.ROOT/"apps/ts/utf8.slop").read_text()
        issue = self.denied(reader.replace("c<160", "c<=160", 1), library="char_at")
        start = issue["inputs"]["i"]
        data = bytes(unpack(issue["inputs"]["s"]))[start:]
        self.assertEqual(data[:2], b"\xe0\xa0")
        self.assertEqual(len(data[:3].decode()), 1)
        self.assertEqual(issue["outcome"]["out"], {"code":65533, "size":1})
        self.assertEqual(issue["replay"]["status"], "reproduced")
        issue = self.denied(reader.replace("i=i+1", "i=i", 1), "loop_decrease", library="char_at")
        self.assertEqual(issue["witness"], "induction")
        self.assertIn("i", issue["loop_heads"][0]["values"])
        self.assertEqual(issue["outcome"]["before"], issue["outcome"]["after"])
        self.assertNotIn("replay", issue)

    def test_huge_arrays_are_described_without_materializing_them(self):
        size = 2**63
        cells = local_witness.Cells(42).store(-1, 7).store(size-1, 99)
        self.assertEqual(cells.describe(0, size), {"len":size, "default":42, "items":[[size-1,99]]})
        runs = local_witness.Cells(1, ((size//2, 3),))
        self.assertEqual(runs.describe(0, size), {"len":size, "symbolic":True})
        self.assertEqual(cells.at(size), 42)
        self.assertEqual(cells.describe(-1, 0), {"len":0, "default":0, "items":[]})
        issue = self.denied("fn f(s:Bytes)->usize requires s.len==usize.max && s[0]==4 "
                            "ensures out==4 = widen(s[s.len-1])")
        view = issue["inputs"]["s"]
        self.assertIn(view["len"], (2**32-1, 2**64-1))
        at = dict(view["items"])
        self.assertEqual(at.get(0, view["default"]), 4)
        last = at.get(view["len"]-1, view["default"])
        self.assertNotEqual(last, 4)
        self.assertEqual(issue["outcome"], {"out":last})

    def test_optional_display_cannot_change_a_verdict_or_invoke_search_on_replay(self):
        self.source.write_text(policy.BAD)
        cmd = verified.command_for(builds.COMPILER, builds.ROOT, self.source)
        evidence = certificates.Evidence(no_z3=True)
        with patch.object(local_witness, "assignment", side_effect=kernel.Unsupported("display limit")):
            with self.assertRaises(verified.Failure) as error:
                verified.prove_unit(cmd, evidence=evidence)
        self.assertEqual(error.exception.fields["code"], "postcondition")
        self.assertNotIn("inputs", error.exception.fields)
        saved = certificates.Evidence(evidence.serialize())
        with patch.object(local_witness, "assignment", side_effect=AssertionError("unexpected search")):
            with self.assertRaises(verified.Failure) as error:
                verified.prove_unit(cmd, evidence=saved)
        self.assertEqual(error.exception.fields["code"], "postcondition")
