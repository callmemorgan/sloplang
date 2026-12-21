"""Offline series sequencing, persistence and input identity checks."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from . import report as export
from . import run, series
from .releases import RELEASES
from .test_campaign import digest, report


class InventoryTests(unittest.TestCase):
    def test_hidden_files_do_not_change_source_identity(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ("compiler/one.slop", "apps/tool.slop", "std/core.slop", "bootstrap/host.h"):
            path = root / name
            path.parent.mkdir()
            path.write_bytes(b"source")
        original = series.sources(root)
        (root / "compiler/._parser.slop").write_bytes(b"junk")
        (root / "compiler/.#lock.slop").symlink_to("missing")
        (root / "apps/.save").mkdir()
        (root / "apps/.save/tool.slop").write_bytes(b"copy")
        self.assertEqual(series.sources(root), original)


class SeriesTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.apps, self.refs = self.root / "apps", self.root / "refs"
        self.events = []
        self.enterContext(redirect_stdout(StringIO()))
        self.source = self.enterContext(patch.object(series, "sources", return_value={"commands": "original"}))
        self.enterContext(patch.object(run, "digest", side_effect=self.file_hash))
        self.runner = self.enterContext(patch.object(run, "run", side_effect=self.fake_run))

    def file_hash(self, path):
        if path.parent == self.refs:
            return RELEASES[path.name[1:]][2]
        if path.parent == self.apps:
            return digest(path.name[1:])
        return digest(path.name)

    def fake_run(self, args):
        suite = run.selected_suite(args)
        self.events.append((args.seed, suite))
        self.assertFalse(args.no_sandbox or args.coverage_only)
        self.assertEqual(args.tools, list(run.TOOLS))
        self.assertEqual((args.warmups, args.trials, args.scale), (2, 7, 1))

        def fail_first(item, case, side, phase):
            if side == "slop" and phase == "small":
                item["stdout_sha256"] = digest("mismatch")

        fault = fail_first if suite == "variants" and args.seed == series.SEEDS[0] else None
        return report(args.seed, suite=suite, fault=fault)

    def test_default_series_preserves_two_suite_order_and_compact_files(self):
        self.assertTrue(series.measure(self.root, self.apps, self.refs))
        self.assertEqual(series.SEEDS, (24017, 55787, 246881, 529919, 874381))
        pair = ("primary", "extra-speed")
        expected = [(seed, suite) for i, seed in enumerate(series.SEEDS)
                    for suite in (pair if i % 2 == 0 else reversed(pair))]
        self.assertEqual(self.events, expected)
        manifest = json.loads((self.root / "inputs.json").read_text())
        self.assertEqual(manifest["suites"], list(pair))
        self.assertNotIn("field.py", manifest["suite_sha256"])
        self.assertEqual(len(list(self.root.glob("*.json"))), 13)
        self.assertTrue(json.loads((self.root / "primary.json").read_text())["meets_target"])
        self.assertIsNone(json.loads((self.root / "extra-speed.json").read_text())["meets_target"])
        (self.root / "primary.json").unlink()
        primary = export.replay(self.root)["suites"]["primary"]
        self.assertTrue(primary["all_seeds_met_thresholds"])
        self.assertEqual(primary["commands"]["grep/literal"]["median_ns"], [[100, 100]] * 5)
        self.assertEqual(primary["commands"]["grep/no-match"], {"matched": 5})
        with self.assertRaisesRegex(ValueError, "suite list"):
            export.replay(self.root, extended=True)
        manifest["binary_sha256"]["sgrep"] = digest("different program")
        (self.root / "inputs.json").write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "executables"):
            export.replay(self.root)

    def test_replay_rejects_different_inputs_on_the_same_seed(self):
        series.measure(self.root, self.apps, self.refs)
        path = self.root / f"extra-speed-{series.SEEDS[0]}.json"
        changed = json.loads(path.read_bytes())
        changed["fixture_sha256"]["holdout"] = digest("changed fixture")
        path.write_text(json.dumps(changed))
        with self.assertRaisesRegex(ValueError, "fixture digests"):
            export.replay(self.root)

    def test_extended_runs_every_seed_after_a_miss_and_keeps_failures(self):
        directory = self.root / "reports"
        with patch.object(series.releases, "verify"):
            status = series.main(["--extended", "--app-dir", str(self.apps), "--reference-dir", str(self.refs),
                                  "--directory", str(directory)])
        self.assertEqual(status, 1)
        suites = ("primary", "extra-speed", "field-speed", "variants", "independent")
        self.assertEqual(self.events, [(seed, s) for i, seed in enumerate(series.SEEDS)
                                       for s in suites[i:] + suites[:i]])
        self.assertEqual(len(list(directory.glob("*.json"))), 31)
        for suite, timed in zip(suites, (25, 50, 50, 30, 35)):
            compact = json.loads((directory / f"{suite}.json").read_text())
            self.assertEqual(compact["suite"], suite)
            self.assertEqual(compact["expected_seeds"], list(series.SEEDS))
            self.assertEqual(compact["pooled"]["timed"], 5 * timed)
            if suite == "primary":
                self.assertTrue(compact["meets_target"])
            else:
                self.assertIsNone(compact["meets_target"])
                self.assertEqual(compact["supplemental_meets_target"], suite != "variants")
            self.assertEqual(compact["common_fast"], 0 if suite == "variants" else timed)
        raw = json.loads((directory / f"variants-{series.SEEDS[0]}.json").read_text())
        self.assertTrue(all(t["failure"] == "small stdout mismatch" for t in raw["traces"]))
        self.assertTrue(all(t["speed"] == 0 for t in raw["traces"]))
        compact = json.loads((directory / "variants.json").read_text())
        self.assertEqual(compact["common_passed"], 0)
        self.assertEqual(len(compact["runs"][0]["misses"]), 30)
        self.assertEqual(compact["pooled"]["matched"], 4 * 30)
        replayed = export.replay(directory, extended=True)["suites"]["variants"]
        self.assertFalse(replayed["all_seeds_met_thresholds"])
        self.assertEqual(replayed["runs"][0]["misses"], compact["runs"][0]["misses"])
        self.assertEqual(replayed["commands"]["grep/caseless-logs"],
                         {"matched": 4, "at_speed": 4, "median_ns": [None] + [[100, 100]] * 4})

    def test_reject_changed_binaries_suite_and_implementation(self):
        for change, message in (("binary_sha256", "executable"), ("source_sha256", "suite sources"),
                                ("project", "project sources")):
            def changed(args):
                raw = self.fake_run(args)
                if change == "project":
                    self.source.return_value = {"commands": "changed"}
                else:
                    name = "sgrep" if change == "binary_sha256" else "run.py"
                    raw[change][name] = digest("changed")
                return raw

            directory = self.root / change
            directory.mkdir()
            self.runner.side_effect = changed
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, message):
                series.measure(directory, self.apps, self.refs)
            self.assertFalse((directory / "primary.json").exists())

    def test_separate_release_validation_uses_only_its_three_reserved_seeds(self):
        self.assertTrue(series.measure(self.root, self.apps, self.refs, validation=True))
        self.assertEqual(self.events, [(n, "validation") for n in (205641, 834551, 947321)])
        result = export.replay(self.root, validation=True)
        self.assertEqual(list(result["suites"]), ["validation"])
        report = result["suites"]["validation"]
        self.assertEqual((report["common_passed"], report["common_fast"]), (40, 40))
        self.assertTrue(all(len(entry["median_ns"]) == 3 for entry in report["commands"].values()))
        with self.assertRaisesRegex(ValueError, "suite list"):
            export.replay(self.root)

    def test_independent_confirmation_never_merges_with_earlier_validation(self):
        self.assertTrue(series.measure(self.root, self.apps, self.refs, confirmation=True))
        self.assertEqual(self.events, [(n, "confirmation") for n in (710063, 810433, 910921)])
        result = export.replay(self.root, confirmation=True)
        self.assertEqual(list(result["suites"]), ["confirmation"])
        summary = result["suites"]["confirmation"]
        self.assertEqual((summary["common_passed"], summary["common_fast"]), (30, 30))
        self.assertTrue(all(len(entry["median_ns"]) == 3 for entry in summary["commands"].values()))
        with self.assertRaisesRegex(ValueError, "suite list"):
            export.replay(self.root, validation=True)
        with self.assertRaisesRegex(ValueError, "choose one"):
            series.roster(False, True, True)
