"""Check published numbers without requiring an installed reference tool."""

from contextlib import redirect_stdout
from io import StringIO
import random
import unittest

from . import campaign, run, saved


class SavedScores(unittest.TestCase):
    def test_original_seven_suites_keep_their_own_build_and_results(self):
        reports = saved.read("pre-input.json")
        cases = timed = fast = wins = 0
        for group in ("extended", "validation", "confirmation"):
            report = reports[group]
            self.assertEqual(report["configuration"]["drain"], run.DRAIN)
            for key in ("source", "binary_sha256"):
                self.assertEqual(report["inputs"][key], reports["extended"]["inputs"][key])
            for name, (_, _, _, passed) in saved.workloads(
                    report, validation=group == "validation", confirmation=group == "confirmation"):
                self.assertTrue(passed)
                summary = report["suites"][name]
                cases += summary["common_passed"]
                fast += summary["common_fast"]
                timed += sum("median_ns" in entry for entry in summary["commands"].values())
                wins += sum(all(pair and pair[0] > pair[1] for pair in entry["median_ns"])
                            for entry in summary["commands"].values() if "median_ns" in entry)
        self.assertEqual((cases, timed, fast, wins), (285, 260, 259, 193))

    def test_longer_diagnostic_does_not_replace_the_recorded_miss(self):
        records = saved.read("word-boundaries.json")
        full = saved.read("pre-input.json")["extended"]
        suite = full["suites"]["variants"]
        seed = 246881
        key = "grep/word-boundaries"
        trial, = (r for r in suite["runs"] if r["seed"] == seed)
        self.assertEqual(records["original"]["report_sha256"], trial["report_sha256"])
        cases = campaign.manifest(suite="variants")
        for label, count in (("original", 7), ("diagnostic", 21)):
            item = records[label]
            cfg = item["configuration"]
            self.assertEqual(cfg["seed"], seed)
            self.assertEqual(cfg["trials"], count)
            self.assertEqual(cfg["drain"], run.DRAIN)
            self.assertTrue(cfg["sandbox"])
            self.assertEqual(item["machine"], full["machine"])
            self.assertEqual(item["fixture_sha256"], trial["fixture_sha256"])
            for binary in ("sgrep", "bgrep"):
                self.assertEqual(item["binary_sha256"][binary], full["inputs"]["binary_sha256"][binary])
            self.assertEqual(item["trace"]["checks"], records["original"]["trace"]["checks"])
            rng = random.Random(seed)
            order = {k: rng.randrange(2) for k, c in cases.items() if c.tool in cfg["tools"]}
            row = campaign.validate_trace(cases[key], item["trace"], cfg, order[key])
            self.assertTrue(row["correct"])
            if label == "original":
                self.assertEqual(row["speed"], trial["misses"][key]["speed"])
                self.assertLess(row["speed"], run.TARGET)
            else:
                self.assertGreater(row["speed"], run.TARGET)

    def test_faster_means_beat_blood_every_time(self):
        commands = {"win": {"median_ns": [[132, 100], [101, 100]]},
                    "tie": {"median_ns": [[132, 100], [100, 100]]},
                    "slow": {"median_ns": [[99, 100], [132, 100]]},
                    "failed": {"median_ns": [[132, 100], None]}, "untimed": {"matched": 2}}
        self.assertEqual(saved.faster(commands), "1/4")
        for pair, expected in (([132, 100], "Slop faster"), ([100, 100], "tie"),
                               ([70, 100], "Blood faster"), ([69, 100], "below goal")):
            self.assertIn(expected, saved.timing_line(1, True, pair))
        self.assertIn("1.320x", saved.timing_line(1, True, [132000000, 100000000]))

    def test_inspect_matching_and_failed_times_by_name(self):
        key = "jq/stations-needing-visit"
        with redirect_stdout(StringIO()) as names:
            saved.display(list_cases=True)
        self.assertIn(key, names.getvalue().splitlines())
        with redirect_stdout(StringIO()) as output:
            saved.display(case=key)
        text = output.getvalue()
        self.assertIn("Blind confirmation", text)
        self.assertIn("Retest confirmation", text)
        self.assertEqual(text.count("did not match"), 3)
        self.assertEqual(text.count("710063"), 2)
        with self.assertRaisesRegex(LookupError, "Unknown workflow"):
            saved.display(case="unknown/case")

    def test_single_seed_attempts_keep_the_original_speed_miss(self):
        scores = saved.first_scores(saved.read("first-runs.json"))
        for name, correct in (("extra", 28), ("field", 48)):
            self.assertEqual(scores[name]["passed"], correct)
            self.assertEqual(scores[name]["timed"], 0)
        port = scores["independent"]
        self.assertEqual((port["passed"], port["fast"], port["timed"]), (30, 22, 35))
        self.assertLess(port["speed_coverage"], .70)
        self.assertGreater(port["matched_geomean"], .70)

    def test_early_pairs_must_support_the_speed_summary(self):
        for change in ("paired", "order", "median", "incomplete", "count"):
            with self.subTest(change=change), self.assertRaises(ValueError):
                report = saved.read("first-runs.json")
                port = report["runs"]["independent"]
                cmd = next(r for r in port["commands"].values() if r["matched"])
                if change == "paired":
                    cmd["paired_ns"][0][2] = 0
                elif change == "order":
                    cmd["paired_ns"][0][0] = cmd["paired_ns"][1][0]
                elif change == "median":
                    cmd["median_ns"][0] += 1
                elif change == "incomplete":
                    del report["runs"]["extra"]
                else:
                    port["overall"]["fast"] += 1
                saved.first_scores(report)

    def test_memory_probe_sizes_builds_samples_and_medians(self):
        binaries = saved.read("options-current.json")["binary_sha256"]
        self.assertEqual(len(saved.memory_rows(saved.read("memory.json"), binaries)), 6)
        for change in ("build", "size", "missing", "empty", "negative", "median"):
            with self.subTest(change=change), self.assertRaises(ValueError):
                report = saved.read("memory.json")
                row = report["rows"][0]
                if change == "build":
                    report["binary_sha256"]["slop"]["grep"] = "0" * 64
                elif change == "size":
                    row["input_bytes"] -= 1
                elif change == "missing":
                    report["rows"].pop()
                elif change == "empty":
                    row["rss_kib"]["slop"].clear()
                elif change == "negative":
                    row["rss_kib"]["slop"][0] = -1
                else:
                    row["median_kib"]["slop"] += 1
                saved.memory_rows(report, binaries)

    def test_first_validation_and_retest_are_independent(self):
        first = saved.read("validation-first.json")
        retest = saved.read("validation-current.json")
        self.assertNotEqual(first["inputs"]["binary_sha256"]["sgrep"],
                            retest["inputs"]["binary_sha256"]["sgrep"])
        _, original = next(saved.workloads(first, True))
        self.assertEqual(original[:2], ("37/40", "33/40"))
        self.assertAlmostEqual(original[2], 1.075323, places=6)
        with redirect_stdout(StringIO()) as output:
            saved.display()
        self.assertIn("Blind confirmation", output.getvalue())
        self.assertIn("Retest confirmation", output.getvalue())
        self.assertIn("Blind validation", output.getvalue())
        self.assertIn("Retest validation", output.getvalue())

    def test_first_confirmation_matches_and_speed_are_counted_separately(self):
        report = saved.read("confirmation-first.json")
        _, first = next(saved.workloads(report, confirmation=True))
        self.assertEqual(first[:2], ("28/30", "25/30"))
        self.assertAlmostEqual(first[2], 1.3245434, places=6)
        self.assertTrue(first[3])

    def test_failed_case_cannot_gain_a_timing(self):
        report = saved.read("validation-first.json")
        summary = report["suites"]["validation"]
        failed = next(c for c in summary["commands"].values() if c["matched"] == 0)
        failed["median_ns"][0] = [100, 1]
        with self.assertRaises(ValueError):
            list(saved.workloads(report, True))

    def test_timing_columns_and_counts_are_checked(self):
        for field in ("columns", "count", "denominator", "missing_seed", "missing_time"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                report = saved.read("validation-current.json")
                suite = report["suites"]["validation"]
                if field == "columns":
                    report["median_ns_columns"].reverse()
                elif field == "count":
                    suite["common_fast"] -= 1
                elif field == "denominator":
                    suite["commands"].popitem()
                elif field == "missing_seed":
                    suite["runs"].pop()
                else:
                    next(iter(suite["commands"].values()))["median_ns"].pop()
                list(saved.workloads(report, True))

    def test_unobservable_options_are_not_dropped_or_credited(self):
        report = saved.read("options-current.json")
        totals = saved.option_counts(report)
        self.assertEqual((totals["listed"], totals["observed"]), (189, 166))
        grep = report["tools"]["grep"]["options"]
        key = next(key for key, row in grep.items() if "unobserved" in row)
        grep[key]["matched"] = True
        with self.assertRaises(ValueError):
            saved.option_counts(report)
        del grep[key]
        with self.assertRaises(ValueError):
            saved.option_counts(report)

    def test_option_control_and_probe_both_need_a_matching_observation(self):
        for phase in ("option", "control"):
            report = saved.read("options-current.json")
            report["tools"]["grep"]["options"]["--regexp"][phase]["stdout_sha256"] = "0"*64
            with self.subTest(phase=phase), self.assertRaises(ValueError):
                saved.option_counts(report)
