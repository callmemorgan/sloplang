"""Interactive proof sessions must keep the original revision and all checks."""

import json
import select
import subprocess
import sys
import unittest

from lab import focus_proof, test_focus_proof as focus, test_verified as builds


HERE = focus.EXAMPLES / "contracts"
IMPORT = ("--import", "http.{is_server_error}")
FIX = "is_server_error(status)"
BODY = {"body": FIX}


class ProofSession(unittest.TestCase):
    query = focus.FocusProofTests.query

    def setUp(self):
        focus.FocusProofTests.setUp(self)
        self.report = (HERE / "report.slop").read_bytes()
        self.entry.write_bytes(self.report)
        self.helper = self.root / "http.slop"
        self.helper.write_bytes((HERE / "http.slop").read_bytes())

    def batch(self, data, *options, name="selected", status=0, entry=None):
        p = subprocess.run([focus.LAUNCHER, "focus", name, "--file", entry or self.entry,
                            "--prove", "--session", *options], input=data, capture_output=True,
                           env=self.env, cwd=self.root, timeout=20)
        self.assertEqual((p.returncode, p.stderr), (status, b""))
        return [json.loads(line) for line in p.stdout.splitlines()]

    def test_session_opens_with_visible_equations_and_rechecks_the_repair(self):
        entry = HERE / "pages.slop"
        before = entry.read_bytes()
        view, bad, good = self.batch(b'{"replace":["length-1","length"]}\n'
                                     b'{"replace":["length-1","length - 1"]}\n',
                                     name="pages", entry=entry)
        self.assertFalse(view["checked"])
        self.assertIn("use offsets.{last_byte,page_of}", view["context"])
        self.assertIn("ensures out==offset/4096", view["context"])
        self.assertEqual(bad["error"]["code"], "postcondition")
        length = bad["error"]["inputs"]["length"]
        self.assertGreater(length, 0)
        self.assertEqual(length % 4096, 0)
        self.assertEqual(bad["error"]["outcome"], {"out": length // 4096 + 1})
        self.assertEqual((good["proved"], good["checked_functions"]), ("pages", 4))
        self.assertEqual(entry.read_bytes(), before)

    def test_two_proposals_keep_import_revision_and_match_fresh_checks(self):
        single = self.query("selected", *IMPORT, proof=False)
        revision = single["revision"]
        options = (*IMPORT, "--against", revision)
        lines = b'{"body":"status>=500"}' + b"\n" + json.dumps(BODY).encode() + b"\n"
        view, bad, row = self.batch(lines, *options)
        self.assertEqual(view, single)
        error = self.query("selected", *options, "--body", "status>=500", expect=1)
        self.assertEqual(error.pop("revision"), revision)
        self.assertEqual(bad, {"error": error})
        self.assertEqual(bad["error"]["inputs"], {"status": 600})
        good = self.query("selected", *options, "--body", FIX)
        self.assertEqual(row.pop("checked_functions"), 4)
        for key in ("revision", "file", "version", "functions"):
            del good[key]
        self.assertEqual(row, good)
        self.assertEqual((row["effects_before"], row["effect_changes"]), ([], []))
        # The second change addresses the original bytes, without the staged import.
        fixed = self.report
        for change in reversed(row["edits"]):
            fixed = fixed[:change["start"]] + change["text"].encode() + fixed[change["end"]:]
        self.assertEqual(fixed, b"use http.{is_server_error}\n" + self.report.replace(
            b"status>=500 && status<600", FIX.encode()))
        self.assertEqual(self.entry.read_bytes(), self.report)
        self.entry.write_bytes(fixed)
        clean = self.query("selected")
        self.assertEqual((clean["obligations"], clean["calls"]), (row["obligations"], row["calls"]))

    def test_each_edit_starts_from_the_same_file_and_cannot_escape_its_body(self):
        original = "status>=500 && status<600"
        cases = [BODY, {"replace": [original, FIX]}, {"body": "false\nfn forged()->Bool = true"},
                 {"body": "42"}, {"body": "--patch"}, {"body": FIX}]
        data = b"".join(json.dumps(case).encode() + b"\n" for case in cases)
        view, first, second, escape, invalid, literal, last = self.batch(data, *IMPORT)
        self.assertEqual(first, second)
        self.assertEqual(first, last)
        self.assertIn("error", escape)
        self.assertIn("error", invalid)
        self.assertIn("error", literal)
        self.assertEqual(self.entry.read_bytes(), self.report)
        self.assertEqual(view["revision"], self.query("selected", *IMPORT, proof=False)["revision"])

    def test_stale_session_stops_on_edits_deletions_and_unparseable_imports(self):
        for kind in ("entry", "import", "missing", "syntax"):
            with self.subTest(kind=kind):
                self.entry.write_bytes(self.report)
                self.helper.write_bytes((HERE / "http.slop").read_bytes())
                cmd = [focus.LAUNCHER, "focus", "selected", "--file", self.entry,
                       "--prove", "--session", *IMPORT]
                with subprocess.Popen(cmd, cwd=self.root, env=self.env, stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
                    try:
                        self.assertTrue(select.select([child.stdout], [], [], 10)[0])
                        view = json.loads(child.stdout.readline())
                        self.assertIn("revision", view)
                        if kind == "missing":
                            self.helper.unlink()
                        elif kind == "syntax":
                            self.helper.write_text("pub fn broken(")
                        else:
                            path = self.helper if kind == "import" else self.entry
                            path.write_bytes(path.read_bytes() + b"\n")
                        # Even queued frames cannot move on to the changed file.
                        output, err = child.communicate((json.dumps(BODY).encode() + b"\n") * 2, timeout=10)
                    finally:
                        if child.poll() is None:
                            child.kill()
                self.assertEqual((child.returncode, err), (1, b""))
                self.assertEqual(json.loads(output)["error"]["code"], "stale_context")

    def test_stale_opening_revision_and_invalid_options(self):
        self.assertEqual(self.query("selected", "--details", expect=2)["code"], "usage")
        self.assertEqual(self.query("selected", "--session", "--against", "stale", expect=1)["code"],
                         "stale_context")
        for args in (("--preview",), ("--body", "true"), ("--range", "0", "0", "true"), ("--patch",),
                     ("--replace", "x", "y"), ("--session",), ("--cache-stats",)):
            self.assertEqual(self.query("selected", "--session", *args, expect=2)["code"], "usage")
        error = self.query("is_server_error", "--session", entry=HERE / "validated.slop", expect=1)
        self.assertEqual(error["code"], "not_editable")

    def test_details_match_a_standalone_reply_including_its_revision(self):
        entry = HERE / "first.slop"
        edit = 'if xs.len==0 then Err(0) else Ok(xs[0])'
        requests = [{"body": body} for body in ("Ok(xs[0])", edit)]
        frames = b"".join(json.dumps(req).encode() + b"\n" for req in requests)
        opening, bad, good = self.batch(frames, "--details", name="first", entry=entry)
        self.assertEqual(opening, self.query("first", entry=entry, proof=False))
        self.assertEqual(bad["error"], self.query("first", "--body", "Ok(xs[0])", entry=entry, expect=1))
        self.assertEqual(good, self.query("first", "--body", edit, entry=entry))

    def test_session_framing_is_independent_of_the_terminal_encoding(self):
        self.env.update(PYTHON=builds.open_python(self.root), PYTHONIOENCODING="utf-16")
        self.entry = self.root / "café.slop"
        self.entry.write_bytes(self.report)
        opening, repair = self.batch(json.dumps(BODY).encode() + b"\n", *IMPORT)
        self.assertEqual(opening["file"], str(self.entry))
        self.assertEqual(repair["proved"], "selected")

    def test_invalid_records_do_not_consume_the_next_edit(self):
        invalid = (b"{", b"", b"null", b"[]", b"{}", b'{"body":true}', b'{"body":"\xff"}',
                   b'{"body":"\\u0000"}', b'{"body":"\\ud800"}', b'{"replace":["x"]}',
                   b'{"replace":["x",42]}', b'{"body":"x","body":"y"}', b'{"--preview":""}',
                   b'{"body":"x","file":"x"}', b'{"against":"different"}')
        _, *errors, fixed = self.batch(b"\n".join([*invalid, json.dumps(BODY).encode()]), *IMPORT)
        self.assertEqual([e["error"]["code"] for e in errors], ["invalid_request"] * len(invalid))
        self.assertEqual(fixed["proved"], "selected")
        over = b"x" * (focus_proof.FRAME_LIMIT + 1) + b"\n" + json.dumps(BODY).encode()
        _, error = self.batch(over, *IMPORT, status=2)
        self.assertEqual(error["error"]["code"], "frame_too_large")

    def test_weak_or_missing_contracts_and_effect_changes_are_visible(self):
        self.entry.write_text("""fn stateful(x:u32)->u32 !{state} ensures out<=u32.max = x
fn f(x:u32)->u32 ensures out<=u32.max = x
fn caller()->u32 = f(42)
""")
        _, row = self.batch(b'{"body":"stateful(x)"}\n', name="f")
        self.assertEqual((row["effects_before"], row["effects"]), ([], ["state"]))
        self.assertEqual([c["name"] for c in row["effect_changes"]], ["f", "caller"])
        self.assertEqual({r["name"]: r.get("warning") for r in row["safety_only"]},
                         {"stateful": "vacuous_postcondition", "f": "vacuous_postcondition", "caller": None})
        self.entry.write_text("fn f(x:u32)->u32 ensures out==x = false\n")
        _, fixed = self.batch(b'{"body":"x"}', name="f")
        self.assertIsNone(fixed["effects_before"])
        self.assertIsNone(fixed["effect_changes"])

    @unittest.skipUnless(sys.platform.startswith("linux"), "needs a private Linux proof cache")
    def test_cache_stats_and_rejected_frame_between_repeats(self):
        data = json.dumps(BODY).encode()
        _, first, error, last = self.batch(b"\n".join([data, b'{"body":"false"}', data]), *IMPORT,
                                          "--cache-dir", self.root / "cache", "--cache-stats")
        self.assertEqual(first.pop("cache_stats")["cache"], "miss")
        self.assertEqual(error["error"]["code"], "postcondition")
        self.assertEqual(last.pop("cache_stats")["cache"], "hit")
        self.assertEqual(first, last)
