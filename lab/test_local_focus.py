"""Check proposed Focus edits in memory with no solver or proof cache."""

import json
import shlex
import sys
import unittest
from unittest.mock import patch

from lab import certificates, focus_proof, test_focus_proof as focus, test_proof_session as session, verified


class LocalFocus(unittest.TestCase):
    query = focus.FocusProofTests.query
    batch = session.ProofSession.batch

    def setUp(self):
        session.ProofSession.setUp(self)
        python = self.root/"no packages"
        python.write_text("#!/bin/sh\nexec "+shlex.quote(sys.executable)+' -I -S "$@"\n')
        python.chmod(0o755)
        self.env["PYTHON"] = str(python)

    def test_session_restarts_search_for_each_edit_and_matches_one_shot(self):
        options = ("--no-z3", *session.IMPORT)
        frames = [session.BODY, {"body":"status>=500"}, {"body":"status*status>=500"},
                  {"body":"--no-z3"}, session.BODY]
        view, good, bad, nonlinear, invalid, again = self.batch(
            b"".join(json.dumps(item).encode()+b"\n" for item in frames), *options)
        self.assertEqual(good, again)
        self.assertEqual(good["checked_functions"], 4)
        self.assertNotIn("solver", good)
        info = good["certificate"]
        self.assertEqual((info["scope"], info["replayed"], info["solver_queries"]), ("focus", True, 0))
        self.assertEqual(bad["error"]["inputs"], {"status":600})
        self.assertTrue(bad["error"]["outcome"]["out"])
        self.assertEqual(nonlinear["error"]["code"], "out_of_range")
        status = nonlinear["error"]["inputs"]["status"]
        self.assertEqual(nonlinear["error"]["outcome"]["value"], status*status)
        self.assertGreater(status*status, 2**32-1)
        self.assertIn("error", invalid)
        one = self.query("selected", *options, "--body", session.FIX, "--against", view["revision"])
        self.assertEqual(focus_proof.session_result(one), good)
        self.assertEqual(self.entry.read_bytes(), self.report)
        self.helper.write_bytes(self.helper.read_bytes() + b"\n")
        stale = self.query("selected", *options, "--against", view["revision"], expect=1)
        self.assertEqual(stale["code"], "stale_context")

    def test_patch_and_body_stdin_each_use_one_snapshot(self):
        old = b"status>=500 && status<600"
        body = b"status<600 && status>=500"
        expected = self.report.replace(old, body)
        opts = ("--no-z3", "--preview")
        revision = self.query("selected", proof=False)["revision"]
        for flags, data in [(("--body", "-"), body),
                            (("--range", "0", str(len(old)), body, "--against", revision), b""),
                            (("--patch",), json.dumps([old.decode(), body.decode()]).encode()),
                            (("--replace", old, body), b"")]:
            with self.subTest(flags=flags):
                self.assertEqual(self.query("selected", *opts, *flags, data=data, as_json=False), expected)
                self.assertEqual(self.entry.read_bytes(), self.report)
        rejected = self.query("selected", *opts, "--body", "-", data=b"false", as_json=False, expect=1)
        self.assertIn(b"selected(status=", rejected)
        self.assertNotIn(b"fn duration", rejected)

    def test_replacement_is_confined_to_the_body_even_when_it_repeats_the_contract(self):
        self.entry.write_text("fn f(x:u8)->Bool ensures out==(x==7) = x==7\n")
        issue = self.query("f", "--no-z3", "--replace", "x==7", "x==8", expect=1)
        self.assertEqual(issue["code"], "postcondition")
        self.assertEqual(issue["goal"], "ensures out==(x==7)")
        x = issue["inputs"]["x"]
        self.assertEqual(issue["outcome"]["out"], x == 8)
        self.assertNotEqual(issue["outcome"]["out"], x == 7)
        self.assertEqual(self.entry.read_text().count("x==7"), 2)

    def test_a_type_error_can_be_repaired_and_an_import_can_invalidate_replay(self):
        self.entry.write_text("fn f(x:u32)->u32 ensures out==x = false\n")
        _, good = self.batch(b'{"body":"x"}', "--no-z3", "--details", name="f")
        self.assertEqual(good["proved"], "f")
        self.assertIsNone(good["effects_before"])
        self.assertEqual(len(good["functions"]), 1)
        self.assertIn("false", self.entry.read_text())
        self.entry.write_bytes(self.report)
        original = focus_proof.replay_proposal

        def changed(program, result):
            original(program, result)
            self.helper.write_bytes(self.helper.read_bytes()+b"\n")

        with patch.object(focus_proof, "replay_proposal", side_effect=changed):
            with self.assertRaises(verified.Failure) as caught:
                focus_proof.verify(focus.SLOPC, focus.ROOT, "selected", ["--file", self.entry, *session.IMPORT],
                                   ["--body", session.FIX], no_z3=True)
        self.assertEqual(caught.exception.fields["code"], "stale_context")

    def test_focus_answers_cannot_be_used_as_build_evidence(self):
        self.entry.write_bytes((session.HERE/"increment.slop").read_bytes())
        captured = []
        serialize = certificates.Evidence.serialize

        def save(proof):
            captured.append(serialize(proof))
            return captured[-1]

        with patch.object(certificates.Evidence, "serialize", save):
            result, _ = focus_proof.verify(focus.SLOPC, focus.ROOT, "main", ["--file", self.entry], [],
                                           no_z3=True)
        self.assertTrue(result["body_checked"])
        data, = captured
        command = verified.command_for(focus.SLOPC, focus.ROOT, self.entry)
        with self.assertRaises(verified.Failure) as refused:
            verified.prove_unit(command, evidence=certificates.Evidence(data))
        self.assertEqual(refused.exception.fields["code"], "certificate_context")
        doc = json.loads(data)
        self.assertTrue(doc["unit"]["focus"])
        doc["questions"].pop()
        with patch.object(certificates.Evidence, "serialize", return_value=certificates.packed(doc)):
            with self.assertRaises(verified.Failure) as failed:
                focus_proof.verify(focus.SLOPC, focus.ROOT, "main", ["--file", self.entry], [], no_z3=True)
        self.assertEqual(failed.exception.fields["code"], "certificate_invalid")

    def test_weak_contracts_are_reported_and_cache_or_opt_out_flags_cannot_mix(self):
        self.entry.write_text("fn f(x:u8)->u8 ensures out<=255 = x\npub fn h()->usize = 3\n")
        _, good = self.batch(b'{"body":"x"}', "--no-z3", name="f")
        self.assertEqual(len(good["safety_only"]), 2)
        for flags in (("--cache-dir", self.root/"proofs"), ("--no-z3",), ("--no-verify",),
                      ("--emit-c", "--body", "x"), ("--proof", self.root/"claim")):
            with self.subTest(flags=flags):
                error = self.query("f", "--no-z3", *flags, expect=2)
                self.assertEqual(error["code"], "usage")
        self.assertFalse((self.root/"proofs").exists())
        # A flag-shaped edit is source text. It cannot select a proof provider.
        error = self.query("f", "--body", "--no-z3", expect=2)
        self.assertEqual(error["code"], "proof_dependencies")
        self.assertIn("--no-z3", error["message"])
