"""Keep saved answer sets compatible and test native repair scoring on trusted fixtures."""

import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
from unittest.mock import patch

from benchmarks import behavior, repair_pilot, repairs
from tools.focus import Program, replace_once


class RepairFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.program = Program.load()
        cls.v2 = list(repairs.tasks(cls.program, "v2"))

    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))

    def answers(self, cases):
        for key, _, _, _, _, solution in cases:
            (self.directory / f"{key}.answer").write_bytes(solution.encode())

    def replay(self, **options):
        output = StringIO()
        # Tokenization is independent of the score. Tests should work offline.
        with patch.object(repairs, "counters", return_value={"chars": len}), redirect_stdout(output):
            passed = repairs.run(answers=self.directory, **options)
        return passed, output.getvalue()


class ReplayTests(RepairFixture):
    def test_compiler_command_with_quoted_flags(self):
        with (patch.dict("os.environ", CC="my-cc '--flag=a b'"),
              patch.object(behavior, "run", return_value=CompletedProcess([], 0)) as run):
            behavior._build(self.directory, "fixture", b"")
        self.assertEqual(run.call_args.args[0][:3], ["my-cc", "--flag=a b", "-std=c11"])

    def test_native_focus_checks_the_broken_view_before_repair(self):
        name, good, bad, _ = repairs.MATCH_CASE
        original = self.program.body(name)
        broken = replace_once(original, [good, bad])
        context = replace_once(self.program.context(name), [original, broken])
        expected = self.program.check(name, original)
        self.assertEqual(repair_pilot.native_patch(self.program, name, "full", broken,
                                                    context, [bad, good]), expected)
        with self.assertRaisesRegex(ValueError, "context differs"):
            repair_pilot.native_patch(self.program, name, "full", broken,
                                      self.program.context(name), [bad, good])

    def test_compact_preserves_defect_and_answer_in_every_prompt(self):
        short = list(repairs.tasks(self.program, "v2", compact=True))
        shortened = set()
        for before, after in zip(self.v2, short, strict=True):
            key, name, mode, prompt, broken, answer = after
            with self.subTest(key=key):
                self.assertEqual(before[:3] + before[4:], (key, name, mode, broken, answer))
                self.assertIn(broken, prompt)
                if prompt != before[3]:
                    self.assertIn(mode, ("focus", "patch"))
                    self.assertIn("cases omitted", prompt)
                    self.assertLess(len(prompt), len(before[3]))
                    shortened.add(mode)
        self.assertEqual(shortened, {"focus", "patch"})
        self.answers(short)
        passed, output = self.replay(suite="v2", compact=True)
        self.assertTrue(passed, output)

    def test_original_answer_set_stays_the_default(self):
        v1 = list(repairs.tasks(self.program))
        self.assertEqual(len(v1), 15)
        self.assertEqual(len(self.v2), 18)
        self.assertEqual(v1, self.v2[:15])
        self.assertEqual([row[0] for row in v1],
                         [f"{i}-{mode}" for i in range(5) for mode in ("file", "focus", "patch")])
        self.answers(v1)
        with patch.object(behavior, "check_behavior", side_effect=AssertionError("unexpected execution")):
            passed, output = self.replay()
            self.assertTrue(passed, output)
            self.assertEqual(output.count("5/5 identical C"), 3)
            (self.directory / "4-patch.answer").write_text('["j=next","j=1+next"]')
            passed, output = self.replay()
            self.assertFalse(passed)
            self.assertIn("4/5 identical C", output)

    def test_malformed_answers_never_reach_execution(self):
        self.answers(self.v2)
        (self.directory / "0-patch.answer").write_text("not json")
        (self.directory / "1-file.answer").write_text("true")
        (self.directory / "2-focus.answer").write_text("() fn extra()->Unit = ()")
        with patch.object(behavior, "check_behavior", return_value=None) as evaluate:
            passed, output = self.replay(behavior=True, suite="v2")
        self.assertFalse(passed)
        self.assertEqual(output.count("rejected:"), 3)
        self.assertEqual(evaluate.call_count, 1)  # Only the repeated reference compiler.


class BehaviorTests(RepairFixture):
    def test_known_good_broken_and_alternate_repairs(self):
        # Every full file answer restores the original. Leave all focused
        # bodies broken, and use the alternative implementation for one patch.
        self.answers(self.v2)
        for key, _, mode, _, broken, _ in self.v2:
            if mode == "focus":
                (self.directory / f"{key}.answer").write_text(broken)
        (self.directory / "4-patch.answer").write_text('["j=next","j=1+next"]')
        passed, output = self.replay(behavior=True, suite="v2")
        self.assertFalse(passed)
        reasons = {
            "symbol": "wrong token kinds or byte ends",
            "power": "candidate parser exited 1: syntax 23 25 line 2, column 2: expected fn or type here, found |>",
            "check_call": "receiver type mismatch",
            "quoted_text": r"got b'#\nA>=?7!?\n'",
            "provide": "translate program exited 2: bootstrap failure: loop measure did not decrease",
            "check_match": r"non-exhaustive match (missing Pending)\n  fn show(reply:Reply)->Unit = match reply {' with exit 1, got exit 0",
        }
        for i, (name, *_) in enumerate(repairs.SUITES["v2"]):
            with self.subTest(name=name):
                prefix = f"{i}-focus ({name}) failed {name}:"
                failures = [line for line in output.splitlines() if line.startswith(prefix)]
                self.assertEqual(len(failures), 1, output)
                self.assertIn(reasons[name], failures[0])
        self.assertIn("6/6 behavior   6/6 identical C", output)
        self.assertIn("0/6 behavior   0/6 identical C", output)
        self.assertIn("6/6 behavior   5/6 identical C", output)
        self.assertIn("4-patch (provide) passed behavior with different C", output)

    def test_alternate_body_is_a_success_even_with_different_c(self):
        self.answers(self.v2[:15])
        (self.directory / "4-focus.answer").write_text(
            self.program.body("provide").replace("j=next+1", "j=1+next"))
        passed, output = self.replay(behavior=True)
        self.assertTrue(passed, output)
        self.assertIn("5/5 behavior   4/5 identical C", output)

    def test_stalled_prelude_has_no_partial_output(self):
        broken = replace_once(self.program.body("provide"), ["j=next+1", "j=next"])
        c = self.program.check("provide", broken)
        probes = behavior.Probes(self.directory, c, self.program)
        result = probes.translate(b"fn main()->Unit = ()")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b"")
        self.assertEqual(result.stderr, b"bootstrap failure: loop measure did not decrease\n")

    def test_superficial_fixes_still_fail(self):
        for name, before, after, expected in [
            ("provide", "j=next+1", "j=args.len", "wrong number of arguments"),
            ("symbol", "Operator(i+3)", "Punct(i+3)", "wrong token kinds"),
            ("power", 'if at("|>") then 2', 'if at("|>") then 3', "unexpected syntax tree"),
            ("power", 'if at("|>") then 2', 'if at("|>") && line_break() then 2', "candidate parser exited 1"),
            ("check_call", "same_type(expected,read_type(receiver))", "same_type(read_type(expected),read_type(receiver))",
             "receiver type mismatch (self for advance, expected mut Parser, got in Parser)"),
            ("check_call", "same_type(expected,read_type(receiver))", 'same_type(expected,TParserIn) || same_type(expected,TCompilerIn)',
             "receiver type mismatch (self for at, expected in Parser, got mut Compiler)"),
            ("quoted_text", "s[i]==63", "(s[i]>=62 && s[i]<=63)", "unchanged punctuation"),
            ("check_match", "covered!=arity(d)", "covered<4", "non-exhaustive match"),
        ]:
            with self.subTest(name=name, after=after):
                body = replace_once(self.program.body(name), [before, after])
                c = self.program.check(name, body)
                reason = behavior.check_behavior(self.program, c, [name])
                self.assertIsNotNone(reason)
                self.assertIn(expected, reason)
                if name == "check_call":
                    self.assertIn("' with exit 1, got exit 0", reason)

    def test_short_octal_escape_is_allowed_before_a_non_digit(self):
        body = replace_once(self.program.body("quoted_text"), [
            "digits(widen(s[i]),8,3)",
            "digits(widen(s[i]),8,if s[i]==63 && i+1<s.len && !digit(s[i+1]) then 2 else 3)",
        ])
        c = self.program.check("quoted_text", body)
        self.assertIsNone(behavior.check_behavior(self.program, c, ["quoted_text"]))

    def test_rejection_checks_reason_span_status_and_empty_stdout(self):
        diagnostic = b"compile 0 1 type mismatch\n"
        for status, stdout, stderr in [
            (1, b"", b"syntax 0 1 type mismatch\n"),
            (1, b"", b"compile 1 2 type mismatch\n"),
            (1, b"", b"compile 0 1 unknown local\n"),
            (1, b"partial C", diagnostic),
            (0, b"", diagnostic),
            (-11, b"", diagnostic),
        ]:
            with self.subTest(status=status, stderr=stderr), self.assertRaises(behavior.Failure):
                behavior._reject(CompletedProcess([], status, stdout, stderr),
                                 "compile", b"x", b"x", "type mismatch")

    def test_limits_are_failures(self):
        with patch.object(behavior, "run", side_effect=behavior.ProcessLimit("timeout")):
            self.assertEqual(behavior.check_behavior(self.program, b"", ["check_match"]),
                             "candidate: timeout")
