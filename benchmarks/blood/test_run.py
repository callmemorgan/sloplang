"""The comparison protocol is testable without a network or Blood binaries."""

from contextlib import redirect_stderr
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from . import run
from .cases import CASES, Case
from .extra import EXTRA


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()

    def test_manifest_has_equal_family_weights(self):
        self.assertEqual(len(run.TOOLS), 5)
        self.assertEqual(len({(c.tool, c.name) for c in CASES}), 50)
        for tool in run.TOOLS:
            cases = [c for c in CASES if c.tool == tool]
            self.assertEqual(len(cases), 10)
            self.assertEqual(sum(c.timed for c in cases), 5)

    def test_extra_suite_is_separate_and_never_changes_the_base_score(self):
        self.assertEqual(len(EXTRA), 50)
        self.assertEqual(len({(c.tool, c.name) for c in (*CASES, *EXTRA)}), 100)
        for tool in run.TOOLS:
            self.assertEqual(sum(c.tool == tool for c in EXTRA), 10)
        config = dict(seed=42, tools=run.TOOLS, extra=True, trials=7, warmups=2, scale=1)
        with patch.object(run, "benchmark", side_effect=lambda case, *_: case):
            for only in (True, False):
                config["coverage_only"] = only
                actual = run.measure(None, None, config)
                self.assertEqual([c.args for c in actual], [c.args for c in EXTRA])
                self.assertTrue(all(c.timed != only for c in actual))
                self.assertIsNone(run.verdict({}, config))
        self.assertFalse(any(c.timed for c in EXTRA))

    def test_cli_keeps_coverage_and_speed_modes_distinct(self):
        for option, name, count, timed in (
            ("extra", "extra", 50, False), ("field", "field", 50, False),
            ("extra-speed", "extra", 50, True), ("field-speed", "field", 50, True),
            ("variants", "variants", 30, True), ("independent", "independent", 35, True),
            ("validation", "validation", 40, True), ("confirmation", "confirmation", 30, True),
        ):
            with self.subTest(option=option), patch.object(run, "run") as runner, patch.object(run, "summarize"):
                runner.return_value = {"meets_target": None, "configuration": {"coverage_only": False}}
                self.assertEqual(run.main(["--" + option]), 0)
                config = run.configuration(runner.call_args.args[0])
                self.assertEqual(run.diagnostic(config), name)
                self.assertEqual(config["coverage_only"], not timed)
                self.assertEqual("large" in config["seeds"], timed)
                self.assertEqual((config["trials"], config["warmups"]), (7, 2))
                self.assertTrue(config["sandbox"])
                self.assertIsNone(run.verdict({}, config))
                cases = run.commands(config)
                self.assertEqual(len({(c.tool, c.name) for c in cases}), count)
                self.assertTrue(all(c.timed == timed for c in cases))
                self.assertEqual([sum(c.tool == tool for c in cases) for tool in run.TOOLS],
                                 [count // 5] * 5)
                self.assertIn(name + ".py", run.suite_files(config))
        for flags in (["--coverage-only", "--variants"], ["--coverage-only", "--field-speed"],
                      ["--field", "--field-speed"], ["--extra-speed", "--independent"]):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exc:
                run.main(flags)
            self.assertEqual(exc.exception.code, 2)

    def test_independent_scale_is_bounded_before_any_fixture_or_binary_work(self):
        args = SimpleNamespace(independent=True, tools=list(run.TOOLS), coverage_only=False,
                               trials=7, warmups=2, seed=1, scale=1.01, no_sandbox=False)
        err = StringIO()
        with patch.object(run.platform, "system", side_effect=AssertionError("started a run")):
            with self.assertRaisesRegex(ValueError, "--independent requires"):
                run.run(args)
            with redirect_stderr(err), self.assertRaises(SystemExit) as exc:
                run.main(["--independent", "--scale", "1.01"])
        self.assertEqual(exc.exception.code, 2)
        self.assertIn("--independent requires", err.getvalue())
        args.independent = False
        self.assertEqual(run.configuration(args)["scale"], 1.01)

    def test_generator_and_read_only_mounts_follow_the_selected_suite(self):
        isolated = SimpleNamespace(generate=object())
        independent = {run.__package__ + "." + name + "_fixtures": isolated for name in run.SEPARATE_DATA}
        with patch.dict(sys.modules, independent):
            for suite in ("primary", *run.DIAGNOSTICS):
                config = run.suite_flags(suite)
                expected = isolated.generate if suite in run.SEPARATE_DATA else run.generate
                self.assertIs(run.generator(config), expected)
        files = run.suite_files({"independent": True})
        self.assertIn("independent_fixtures.py", files)
        self.assertNotIn("field.py", files)
        with patch.object(run, "sandbox", return_value=["bwrap", "--unshare-all"]), \
             patch.object(run.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout=b"[]")) as launch:
            run.isolated(self.root / "bin", self.root / "inputs", {"independent": True})
            cmd = launch.call_args.args[0]
        self.assertEqual(cmd[:2], ["bwrap", "--unshare-all"])
        self.assertNotIn("--bind", cmd)
        mounts = {cmd[i + 2] for i, item in enumerate(cmd) if item == "--ro-bind"}
        self.assertEqual(mounts, {"/bin", "/data", *("/suite/benchmarks/blood/" + f for f in files)})

    @unittest.skipIf(sys.platform == "darwin", "requires Linux memfd_create and splice")
    def test_large_stdin_can_overlap_output_and_close_early(self):
        content = bytes(range(256)) * 4096
        (self.root / "input").write_bytes(content)
        for early in (True, False):
            code = ("import sys; sys.stdout.buffer.write(b'x'*250000); "
                    "sys.stdout.buffer.flush(); " +
                    ("sys.stdin.close()" if early else
                     "assert sys.stdin.buffer.read() == bytes(range(256))*4096"))
            case = Case("awk", "pipe", ("-I", "-c", code), stdin="input")
            result = run.observation(case, sys.executable, self.root, capture=True, timeout=5)
            self.assertEqual(result.get("status"), 0, result)
            self.assertEqual(result["stdout_bytes"], 250000)

    def test_unordered_comparison_preserves_record_content_and_count(self):
        for sep, mode in [(b"\0", "nul"), (b"\n", "lines")]:
            values = [b"b", b"", b"x\r", b"a", b"a"]
            original = sep.join(values) + sep
            reordered = sep.join(reversed(values)) + sep
            self.assertEqual(run.normalized(original, mode), run.normalized(reordered, mode))
            self.assertNotEqual(run.normalized(original, "exact"), reordered)
            for change in [original[:-1], original.replace(b"\r", b""), original[:-2], original + sep]:
                self.assertNotEqual(run.normalized(original, mode), run.normalized(change, mode))
        with self.assertRaises(KeyError):
            run.normalized(b"", "strip")

    def test_grep_walk_order_can_change_but_match_order_cannot(self):
        first = b"repo/one file.rs:fn z() {\n"
        second = b"repo/one file.rs:fn a(x:Bytes) {\n"
        other = b"repo/two.rs:fn f() {\n"

        def search(data):
            return run.normalized(data, "lines", tool="grep")

        expected = search(first + second + other)
        self.assertEqual(search(first + other + second), expected)
        self.assertEqual(search(other + first + second), expected)
        self.assertNotEqual(search(second + first + other), expected)
        self.assertNotEqual(search(first + second + second + other), expected)
        self.assertNotEqual(search(first + second + other[:-1]), expected)
        self.assertEqual(run.normalized(other + first, "exact", tool="grep"), other + first)

    @unittest.skipIf(sys.platform == "darwin", "requires Linux memfd_create and splice")
    def test_negative_case_compares_diagnostics_except_the_program_prefix(self):
        for name in ("small", "holdout"):
            (self.root / name).mkdir()
        for name in ("bjq", "sjq"):
            (self.root / name).symlink_to(sys.executable)
        message = b"parse error: invalid JSON\n"

        def compare(candidate):
            messages = {"bjq": b"bjq: " + message, "sjq": candidate}
            code = ("import os,sys; name=os.path.basename(sys.executable); "
                    f"sys.stderr.buffer.write({messages!r}[name]); sys.exit(5)")
            case = Case("jq", "malformed", ("-I", "-S", "-B", "-c", code))
            return run.benchmark(case, self.root, self.root, 0, 1, 0, True)

        good = compare(b"sjq: " + message)
        self.assertTrue(good["correct"], good)
        self.assertEqual(good["checks"]["small"]["slop"]["stderr_bytes"], len(message) + 5)
        empty = compare(b"sjq: ")
        self.assertEqual(empty["failure"], "small slop unexpected stderr")
        for bad in (b"sjq: input file missing\n", b"bjq: " + message,
                    b"sjq: " + message.rstrip(), b"sjq: " + message + b"warning\n"):
            with self.subTest(stderr=bad):
                row = compare(bad)
                self.assertFalse(row["correct"])
                self.assertEqual(row["failure"], "small stderr mismatch")

    def test_validate_checks_negative_cases_and_rejects_empty_agreement(self):
        for case in CASES:
            negative = case.name in ("no-match", "malformed")
            status = 5 if case.name == "malformed" else 1 if negative else 0
            valid = dict(status=status, stdout_bytes=int(not negative), stderr_bytes=int(status == 5))
            self.assertIsNone(run.validate(case, valid))
            for key in valid:
                bad = {**valid, key: int(not valid[key])}
                self.assertTrue(run.validate(case, bad))
            self.assertTrue(run.validate(case, {"error": "timeout"}))

    def test_digest_tracks_logical_inputs_and_link_relationships(self):
        def tree(root):
            root.mkdir()
            (root / "file").write_bytes(b"contents")
            (root / "alias").hardlink_to(root / "file")
            (root / "link").symlink_to("file")
            return run.fixture_digest(root)

        left, right = self.root / "a", self.root / "b"
        expected = tree(left)
        self.assertEqual(tree(right), expected)
        (right / "alias").unlink()
        (right / "alias").write_bytes(b"contents")
        self.assertNotEqual(run.fixture_digest(right), expected)
        (left / "link").unlink()
        (left / "link").symlink_to("alias")
        self.assertNotEqual(run.fixture_digest(left), expected)

    @unittest.skipUnless(hasattr(os, "memfd_create") and hasattr(os, "splice"), "requires Linux pipes")
    def test_capture_and_timed_runs_both_drain_pipes(self):
        (self.root / "input").write_bytes(b"hello")
        code = ("import sys; data=sys.stdin.buffer.read(); "
                "assert sys.stdout.buffer.write(data*20000)==100000; "
                "sys.stderr.write('warning'); sys.exit(3)")
        case = Case("grep", "probe", ("-I", "-c", code), stdin="input")
        for capture in (True, False):
            result = run.observation(case, sys.executable, self.root, capture=capture)
            self.assertEqual(result["status"], 3)
            self.assertEqual(result["stdout_bytes"], 100000)
            self.assertEqual(result["stderr_bytes"], 7)
            self.assertEqual("ns" in result, not capture)
            self.assertEqual(result["stdout_sha256"], sha256(b"hello" * 20000).hexdigest())
            self.assertEqual(result["stderr_sha256"], sha256(b"warning").hexdigest())
            too_large = run.observation(case, sys.executable, self.root, capture=capture, limit=4096)
            self.assertEqual(too_large["error"], "output limit")

    @unittest.skipIf(sys.platform == "darwin", "requires Linux memfd_create and splice")
    def test_timeout_also_bounds_a_process_that_closes_its_pipes(self):
        case = Case("fd", "blocked", ("-I", "-c", "import os,time;os.close(1);os.close(2);time.sleep(10)"))
        for capture in (True, False):
            result = run.observation(case, sys.executable, self.root, capture=capture, timeout=.1)
            self.assertEqual(result["error"], "timeout")

    @unittest.skipIf(sys.platform == "darwin", "requires Linux memfd_create and splice")
    def test_transient_same_length_corruption_in_a_real_pipe(self):
        for label in ("small", "holdout", "large"):
            (self.root / label).mkdir()
        for name in ("bgrep", "sgrep"):
            (self.root / name).symlink_to(sys.executable)
        # The small checks and the large check plus warmup all pass. The
        # candidate changes one byte only on its first measured invocation.
        code = """import os, stat, sys
assert stat.S_ISFIFO(os.fstat(1).st_mode)
bad = False
if os.path.basename(sys.executable) == 'sgrep':
    with open('calls', 'ab') as f:
        bad = f.tell() == 2
        f.write(b'x')
print('bogus' if bad else 'valid')
"""
        case = Case("grep", "transient", ("-I", "-S", "-B", "-c", code), timed=True)
        row = run.benchmark(case, self.root, self.root, 0, 3, 1, False)
        self.assertEqual(row["failure"], "run 0 slop stdout mismatch")
        self.assertEqual((row["correct"], row["speed"], row["samples"]), (False, 0, []))
        expected = row["checks"]["before"]["slop"]
        bad = row["observations"][-1]["result"]
        self.assertEqual(bad["stdout_bytes"], expected["stdout_bytes"])
        self.assertEqual(bad["stdout_sha256"], sha256(b"bogus\n").hexdigest())
        self.assertEqual(run.observation(case, self.root / "sgrep", self.root / "large", capture=True), expected)

    @unittest.skipIf(sys.platform == "darwin", "requires Linux memfd_create and splice")
    def test_timed_normalization_and_hashing_start_after_the_clock_stops(self):
        case = Case("grep", "ordered", ("-I", "-S", "-c", r"print('z:1\na:2\nz:0')"), True, "lines")
        clock = run.perf_counter_ns
        events = []

        def tracked(fn):
            def check(*args, **kwargs):
                events.append(tick.call_count)
                return fn(*args, **kwargs)
            return check

        with (patch.object(run, "perf_counter_ns", wraps=clock) as tick,
              patch.object(run, "normalized", tracked(run.normalized)),
              patch.object(run.hashlib, "sha256", tracked(sha256))):
            result = run.observation(case, sys.executable, self.root, capture=False)
        self.assertEqual(events, [tick.call_count] * 3)
        self.assertEqual(result["stdout_sha256"], sha256(b"a:2\nz:1\nz:0\n").hexdigest())
        self.assertGreater(result["ns"], 0)

    @unittest.skipUnless(shutil.which("bwrap") and run.PYTHON.is_file(), "requires Linux bubblewrap")
    def test_anonymous_capture_works_with_read_only_input_mounts(self):
        cmd = run.sandbox()
        for file in run.suite_files({}):
            cmd += ["--ro-bind", run.HERE / file, "/suite/benchmarks/blood/" + file]
        script = """import sys, json, os
from pathlib import Path
sys.path.insert(0, '/suite')
from benchmarks.blood.run import observation
from benchmarks.blood.cases import Case
assert os.statvfs('/data').f_flag & os.ST_RDONLY
case = Case("fd", "probe", ("-I", "-S", "-c", "print('probe')"))
print(json.dumps(observation(case, sys.executable, Path('/data'), capture=False)))
"""
        cmd += ["--ro-bind", self.root, "/data", "--chdir", "/data", run.PYTHON, "-I", "-S", "-B", "-c", script]
        result = subprocess.run(cmd, capture_output=True, timeout=5)
        if result.stderr.startswith(b"bwrap:") and b"namespace" in result.stderr:
            self.skipTest("bubblewrap namespaces unavailable")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["stdout_sha256"], sha256(b"probe\n").hexdigest())
        self.assertFalse(list(self.root.iterdir()))

    def trial(self, fault=None, coverage_only=False):
        streamed = []

        def fake(case, path, cwd, *, capture):
            item = dict(status=0, stdout_bytes=32, stderr_bytes=0,
                        stdout_sha256=sha256(b"x" * 32).hexdigest(), stderr_sha256=run.EMPTY_SHA256)
            if not capture:
                item["ns"] = 70 if path.name == "bgrep" else 100
                streamed.append(path.name)
            if fault:
                fault(item, path.name, cwd.name, len(streamed))
            return item

        with patch.object(run, "observation", side_effect=fake):
            row = run.benchmark(CASES[0], self.root, self.root, 0, 3, 1, coverage_only)
        return row, streamed

    def test_paired_trials_exclude_warmups_and_check_twice(self):
        row, order = self.trial()
        self.assertTrue(row["correct"])
        self.assertEqual(row["speed"], .7)
        self.assertEqual(row["blood_mad_ns"], 0)
        self.assertEqual(order, ["sgrep", "bgrep", "bgrep", "sgrep"] * 2)
        self.assertEqual([o["index"] for o in row["observations"]], [-1, -1, 0, 0, 1, 1, 2, 2])
        self.assertEqual([o["side"] for o in row["observations"]], ["slop", "blood", "blood", "slop"] * 2)
        self.assertEqual([i["first"] for i in row["samples"]], ["blood", "slop", "blood"])
        self.assertEqual(list(row["checks"]), ["small", "holdout", "before", "after"])
        row, order = self.trial(coverage_only=True)
        self.assertFalse(order)
        self.assertFalse(row["observations"])
        self.assertEqual(list(row["checks"]), ["small", "holdout"])
        self.assertIsNone(row["speed"])

    def test_no_speed_credit_for_mismatch_before_during_or_after_timing(self):
        for when in ("holdout", "before", "warmup", "trial", "after", "drift"):
            def change(item, name, fixture, runs):
                if name == "sgrep" and when == "holdout" and fixture == "holdout":
                    item["status"] = 1
                if fixture != "large":
                    return
                if "ns" in item:
                    if (when, runs) in (("warmup", 1), ("trial", 4)):
                        item["stdout_bytes"] = 2
                elif (when == "before" and runs == 0 and name == "sgrep"
                      or when == "after" and runs > 0 and name == "sgrep"
                      or when == "drift" and runs > 0):
                    item["stdout_sha256"] = "different"

            with self.subTest(when=when):
                row, _ = self.trial(change)
                self.assertFalse(row["correct"])
                self.assertEqual(row["speed"], 0)
                self.assertIn("failure", row)

    def test_equal_length_transient_on_either_side_stops_at_first_bad_observation(self):
        for pos in range(1, 9):
            def corrupt(item, name, fixture, runs):
                if "ns" in item and runs == pos:
                    item["stdout_sha256"] = sha256(b"y" * 32).hexdigest()

            with self.subTest(position=pos):
                row, order = self.trial(corrupt)
                index = (pos - 1) // 2 - 1
                side = "blood" if order[-1] == "bgrep" else "slop"
                self.assertEqual(row["failure"], f"run {index} {side} stdout mismatch")
                self.assertEqual(len(row["observations"]), pos)
                self.assertEqual(len(row["samples"]), max(index, 0))
                self.assertEqual(row["speed"], 0)

    def test_repeated_negative_case_checks_stderr_content_and_size(self):
        case = Case("jq", "malformed", (), timed=True)
        before = dict(status=5, stdout_bytes=0, stdout_sha256=run.EMPTY_SHA256, stderr_bytes=5,
                      stderr_sha256=sha256(b"err!\n").hexdigest())
        self.assertIsNone(run.check_repeat(case, dict(before, ns=10), before))
        for change in (dict(status=0), dict(stderr_bytes=6), dict(stderr_sha256=sha256(b"bad!\n").hexdigest())):
            self.assertTrue(run.check_repeat(case, dict(before, ns=10, **change), before))

    def test_independent_gates_and_diagnostic_scope(self):
        def results(fast, slow, functional):
            return run.score([{"correct": x != 0, "speed": x}
                              for x in [1.] * fast + [.5] * slow + [0.] * (25-fast-slow) + [None] * functional]
                             + [{"correct": False, "speed": None}] * (25-functional))

        config = dict(tools=list(run.TOOLS), coverage_only=False, trials=7, warmups=2, scale=1, drain=run.DRAIN)
        boundary = results(18, 0, 17)
        self.assertEqual(boundary["coverage"], .7)
        self.assertEqual(boundary["speed_coverage"], .72)
        self.assertEqual(boundary["matched"], 18)
        self.assertTrue(run.verdict(boundary, config))
        for miss in (results(18, 0, 16), results(17, 8, 25), {**boundary, "matched_geomean": .69}):
            self.assertFalse(run.verdict(miss, config))
        for change in ({"tools": ["grep"]}, {"trials": 3}, {"warmups": 0}, {"scale": .9},
                       {"coverage_only": True}, {"sandbox": False}, {"extra": True}, {"drain": "pipe/splice"}):
            self.assertIsNone(run.verdict(boundary, {**config, **change}))

    def test_sandbox_failure_never_retries_unconfined(self):
        with patch.object(run.shutil, "which", return_value=None), patch.object(run, "measure") as unsafe:
            with self.assertRaisesRegex(RuntimeError, "sandbox requires"):
                run.isolated(self.root, self.root, {})
            unsafe.assert_not_called()


if __name__ == "__main__":
    unittest.main()
