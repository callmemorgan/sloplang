"""Check the actual reader and position code used by the TypeScript front end."""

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

    def test_local_search_proves_the_reader_and_catches_wrong_bytes_or_nontermination(self):
        proof = self.root/"fresh.proof"
        options = dict(compiler=focus.SLOPC, library="char_at", target="wasm32-wasi")
        report = certify.certify(READER, output=proof, no_z3=True, **options)
        self.assertEqual(report["certificate"]["solver_queries"], 0)
        self.assertEqual(len(report["functions"]), 20)
        self.assertEqual(report["obligations"], 336)
        replay = certify.certify(READER, recheck=proof, **options)
        self.assertEqual(report["functions"], replay["functions"])
        saved = proof.read_bytes()
        for old, new, issue in (("c<160", "c<=160", "postcondition"), ("i=i+1", "i=i", "loop_decrease")):
            self.entry.write_text(READER.read_text().replace(old, new, 1))
            with self.assertRaises(verified.Failure) as failure:
                certify.certify(self.entry, output=proof, no_z3=True, **options)
            self.assertEqual(failure.exception.fields["code"], issue)
            self.assertEqual(proof.read_bytes(), saved)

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


POSITIONS = focus.ROOT/"apps/ts/positions.slop"


class PositionProof(unittest.TestCase):
    setUp = focus.FocusProofTests.setUp
    query = focus.FocusProofTests.query

    @classmethod
    def setUpClass(cls):
        command = verified.command_for(focus.SLOPC, focus.ROOT, READER, subject="char_at")
        if verified.native([*command, "--proof-library"])["usize_bits"] != 64:
            raise unittest.SkipTest("packed positions need 64-bit words")

    def test_all_position_functions_prove_contracts_and_replay(self):
        proof = self.root/"positions.proof"
        options = dict(compiler=focus.SLOPC, library="raw_tag")
        original = certify.certify(POSITIONS, output=proof, **options)
        self.assertEqual(len(original["functions"]), 11)
        self.assertTrue(all(f["guarantee"]=="contract" for f in original["functions"]))
        for path in proof, POSITIONS.with_suffix(".proof"):
            report = certify.certify(POSITIONS, recheck=path, **options)
            self.assertEqual(report["functions"], original["functions"])
            self.assertEqual(report["certificate"]["solver_queries"], 0)

    def test_tags_must_round_trip_and_indices_must_stay_in_their_own_record(self):
        cases = (
            ("raw_tag", "start>=4294967296", "start>4294967296", "out_of_range"),
            ("raw_tag", "end-start>=2147483648", "end-start>2147483648", "out_of_range"),
            ("raw_tag", "end<start || ", "", "out_of_range"),
            ("raw_tag", "*4294967296", "*4294967295", "postcondition"),
            ("raw_start", "%4294967296", "%4294967295", "postcondition"),
            ("raw_end", "t/8589934592", "t/8589934593", "postcondition"),
            ("stored_tag", "usize(i)*2+1", "usize(i)*2", "postcondition"),
            ("stored_tag", "i<0", "i==0", "out_of_range"),
            ("node_index", "n>=list_base() || ", "", "postcondition"),
            ("node_index", "field>=8", "field>8", "postcondition"),
            ("list_index", "id<list_base() || ", "", "out_of_range"),
            ("list_index", "field>=5", "field>5", "postcondition"),
            ("child_index", "count>words-first", "count+first>words", "out_of_range"),
            ("child_index", "i>=count", "i>count", "postcondition"),
            ("last_child", "count==0", "false", "out_of_range"),
            ("list_id", "words/5", "words/6", "postcondition"),
            ("node_id", "words/8", "words/9", "postcondition"),
        )
        for fn, old, new, code in cases:
            with self.subTest(fn=fn, old=old):
                issue = self.query(fn, "--replace", old, new, entry=POSITIONS, expect=1)
                self.assertEqual(issue["code"], code, issue)
                if old == "start>=4294967296":
                    self.assertEqual(issue["inputs"]["start"], 2**32)
                if old == "end-start>=2147483648":
                    self.assertEqual(issue["inputs"]["end"]-issue["inputs"]["start"], 2**31)
                if old == "i>=count":
                    self.assertEqual(issue["inputs"]["i"], issue["inputs"]["count"])
