"""Exercise the exact character reader imported by the TypeScript scanner."""

import json
import unittest

from lab import test_focus_proof as focus, verified
from lab.test_slice_contracts import unpack
from tools import certify


READER = focus.ROOT/"apps/ts/utf8.slop"


class ReaderProof(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    query = focus.FocusProofTests.query

    def test_contract_distinguishes_all_widths_and_special_leads(self):
        for before, after in (("Char(b,1)", "Char(b,0)"), ("b<194", "b<193"), ("b>244", "b>243"),
                              ("b%32*64", "b%32*63"), ("b%16*4096", "b%16*2048"),
                              ("b%8*262144", "b%8*131072"), ("low6(e),4", "low6(e),3"),
                              ("c<160", "c<159"), ("c>=160", "c>=161"),
                              ("c<144", "c<145"), ("c>=144", "c>=145"),
                              ("let e=at(s,i+3)", "let e=at(s,i+2)")):
            with self.subTest(before=before):
                issue = self.query("char_at", "--replace", before, after, entry=READER, expect=1)
                self.assertEqual(issue["code"], "postcondition")
                raw = bytes(unpack(issue["inputs"]["s"]))[issue["inputs"]["i"]:]
                first = raw.decode(errors="replace")[:1]
                expected = ord(first) if first else 0
                width = len(first.encode()) if first and raw.startswith(first.encode()) else 1
                self.assertNotEqual(issue["outcome"]["out"], {"code": expected, "size": width})

    def test_line_breaks_include_both_unicode_separators_and_require_all_bytes(self):
        for fn, before, after in (("wide_break", "==169", "==170"),
                                  ("wide_break", "(at(s,i+2)==168 || at(s,i+2)==169)", "true"),
                                  ("wide_break", "at(s,i+1)==128", "at(s,i+1)==129"),
                                  ("line_break", "c==10 || c==13", "c==10"),
                                  ("line_break", "c==226", "c==225")):
            issue = self.query(fn, "--replace", before, after, entry=READER, expect=1)
            self.assertEqual(issue["code"], "postcondition")
            raw = bytes(unpack(issue["inputs"]["s"]))[issue["inputs"]["i"]:]
            markers = ("\u2028".encode(), "\u2029".encode())
            if fn == "line_break":
                markers += (b"\r", b"\n")
            self.assertNotEqual(raw.startswith(markers), issue["outcome"]["out"])

    def test_first_break_has_to_advance_and_preserve_the_skipped_prefix(self):
        for old, new, code in (("i=i+1", "i=i", "loop_decrease"),
                               ("i=i+1", "i=i+2", "out_of_range"),
                               ("let mut i=from", "let mut i=0", "invariant_entry"),
                               ("!line_break(s,i)", "at(s,i)!=10", "invariant_step"),
                               ("!line_break(s,i)", "false", "postcondition"),
                               ("return from", "return s.len", "postcondition")):
            issue = self.query("first_break", "--replace", old, new, entry=READER, expect=1)
            self.assertEqual(issue["code"], code, issue)
            if code == "loop_decrease":
                self.assertEqual(issue["outcome"]["before"], issue["outcome"]["after"])

    def test_lookahead_needs_the_earlier_continuation_guards(self):
        for before, after in (("let c=at(s,i+1)", "let c=at(s,i+2)"), ("if !tail(d) ||", "if false ||")):
            issue = self.query("char_at", "--replace", before, after, entry=READER, expect=1)
            self.assertEqual(issue["code"], "out_of_range")
            self.assertIn(issue["outcome"]["value"], (2**32, 2**64))

    def test_each_comment_and_marker_step_must_consume_the_right_bytes(self):
        cases = (("after_one", "return i+1", "return s.len", "postcondition"),
                 ("after_one", "j+2 else j", "j+1 else j", "postcondition"),
                 ("after_one", "first_break(s,i+2)", "s.len", "postcondition"),
                 ("after_one", "first_break(s,0)", "s.len", "postcondition"),
                 ("after_one", "skip_conflict(s,i)", "s.len", "postcondition"),
                 ("after_one", "i+wide_gap(s,i)", "s.len", "postcondition"),
                 ("skip_trivia", "i=next", "i=s.len", "assertion"),
                 ("skip_trivia", "i=next", "i=i", "assertion"),
                 ("skip_trivia", "next==i", "next!=i", "assertion"),
                 ("block_stop", "!closer(s,i)", "true", "invariant_step"),
                 ("wide_gap", "w.size else 0", "w.size else 1", "postcondition"),
                 ("skip_conflict", "!marker_change(s,i,c)", "true", "invariant_step"),
                 ("conflict", "0..7", "0..6", "postcondition"),
                 ("conflict", "s.len-i<8", "i+7>=s.len", "out_of_range"))
        bits = self.query("conflict", entry=READER)["usize_bits"]
        for fn, old, new, code in cases:
            with self.subTest(fn=fn, old=old, new=new):
                issue = self.query(fn, "--replace", old, new, entry=READER, expect=1)
                self.assertEqual(issue["code"], code, issue)
                if code == "out_of_range":
                    self.assertGreaterEqual(issue["outcome"]["value"], 2**bits)
                    self.assertEqual(issue["outcome"]["value"], issue["inputs"]["i"]+7)
                elif code == "assertion":
                    outcome = issue["outcome"]
                    self.assertFalse(outcome["i"]==outcome["next"] and outcome["i"]>outcome["start"])

    def test_a_saved_refutation_needs_every_resolution_and_valid_read_pairs(self):
        proof = self.root/"reader.proof"
        bits = self.query("skip_trivia", entry=READER)["usize_bits"]
        original = READER.with_name(f"utf8-{bits}.proof")
        for kind in ("resolve", "pairs"):
            doc = json.loads(original.read_bytes())
            rows = [q["refutation"] for q in doc["questions"] if "refutation" in q]
            if kind == "resolve":
                trace = next(r["steps"] for r in rows if r["steps"][:1]==["resolve"])
                trace[-1][-1] *= -1
            else:
                pairs = next(r["pairs"] for r in rows if r.get("pairs"))
                pairs[0][0] = -1
            proof.write_text(json.dumps(doc))
            with self.assertRaises(verified.Failure) as fail:
                certify.certify(READER, compiler=focus.SLOPC, recheck=proof, library="char_at")
            self.assertEqual(fail.exception.fields["code"], "certificate_invalid")

    def test_search_produces_checked_evidence_for_both_widths(self):
        for target in ("native","wasm32-wasi"):
            proof = self.root/(target+".proof")
            opts = dict(compiler=focus.SLOPC, library="char_at", target=target)
            original = certify.certify(READER, output=proof, **opts)
            replay = certify.certify(READER, recheck=proof, **opts)
            self.assertEqual(original["functions"], replay["functions"])
            self.assertEqual(replay["certificate"]["solver_queries"], 0)
            self.assertGreater(replay["obligations"], 300)
            # Leave the source and question fingerprints untouched. Remove
            # one branch of an actual proof after conflict learning.
            doc = json.loads(proof.read_bytes())
            split = next(q["refutation"]["steps"] for q in doc["questions"]
                         if q.get("refutation", {}).get("conflicts") and q["refutation"]["steps"])
            self.assertIs(type(split[0]), int)
            split.pop()
            proof.write_text(json.dumps(doc))
            with self.assertRaises(verified.Failure) as exc:
                certify.certify(READER, recheck=proof, **opts)
            self.assertEqual(exc.exception.fields["code"], "certificate_invalid")
