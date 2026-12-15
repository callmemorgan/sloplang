"""Offline campaign tests. The real runner receives synthetic observations."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from random import Random
import tempfile
import unittest
from unittest.mock import patch

from . import campaign, run
from .report import compact
from .releases import RELEASES


def digest(value):
    return sha256(value.encode()).hexdigest()


def report(seed=1, *, blood_ns=100, fault=None, trials=7, extra_speed=False, suite="primary"):
    seeds = {"small": seed, "holdout": seed + 1, "large": seed + 2}
    config = dict(tools=list(run.TOOLS), sandbox=True, scale=1.0, target=run.TARGET,
                  trials=trials, warmups=2, drain=run.DRAIN, coverage_only=False, seed=seed, seeds=seeds)
    config.update(run.suite_flags(campaign.selected(suite, extra_speed)))
    binaries = {"b" + name: release[2] for name, release in RELEASES.items()}
    binaries.update({"s" + name: digest(name) for name in run.TOOLS})
    counts = {}

    def fake(case, path, cwd, *, capture):
        status = {("jq", "malformed"): 5, ("grep", "no-match"): 1}.get((case.tool, case.name), 0)
        item = dict(status=status, stdout_bytes=0 if status else 3, stderr_bytes=10 if status == 5 else 0)
        side = "blood" if path.name.startswith("b") else "slop"
        key = (case, side, cwd.name, capture)
        attempt = counts.get(key, 0)
        counts[key] = attempt + 1
        item.update(stdout_sha256=digest("" if status else "ok\n"),
                    stderr_sha256=digest("oops\n" if status == 5 else ""))
        if capture:
            phase = cwd.name if cwd.name != "large" else ("before" if attempt == 0 else "after")
        else:
            item["ns"] = blood_ns if side == "blood" else 100
            phase = attempt - config["warmups"]
        if fault:
            fault(item, case, side, phase)
        return item

    with patch.object(run, "observation", fake):
        traces = run.measure(Path("bin"), Path("data"), config)
    overall = run.score(traces)
    return dict(configuration=config, binary_sha256=binaries, traces=traces,
                machine=dict(system="Linux", kernel="7", arch="x86_64", logical_cpus=12,
                             generator_python="3.14", cpu="Test"),
                started_utc="2026-12-12T10:20:31+00:00",
                versions={name: release[0] for name, release in RELEASES.items()},
                source_sha256={name: run.digest(run.HERE / name) for name in run.suite_files(config)},
                fixture_sha256={k: digest(str(v)) for k, v in seeds.items()},
                overall=overall, meets_target=run.verdict(overall, config),
                families={t: run.score([s for s in traces if s["tool"] == t]) for t in run.TOOLS})


class CampaignTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.valid = report()
        self.first = self.save(self.valid)

    def save(self, data, name="raw.json"):
        path = self.tmp / name
        path.write_text(json.dumps(data))
        return path

    def rejects(self, edit):
        data = deepcopy(self.valid)
        edit(data)
        with self.assertRaises(ValueError):
            campaign.combine([self.save(data, "changed.json")])

    def test_all_seeds_must_pass_even_if_median_and_pool_pass(self):
        second = self.save(report(4, blood_ns=65), "seed4.json")
        third = self.save(report(7, blood_ns=70), "seed7.json")
        fourth = self.save(report(10, blood_ns=110), "seed10.json")
        result = campaign.combine([third, self.first, second, fourth], [1, 4, 7, 10])
        self.assertEqual(result, campaign.combine([self.first, second, third, fourth], [10, 7, 4, 1]))
        self.assertFalse(result["meets_target"])
        self.assertEqual(result["worst_seed"], 4)
        self.assertGreater(result["pooled"]["matched_geomean"], .7)
        self.assertGreater(result["pooled"]["speed_coverage"], .7)
        self.assertEqual(result["tasks"]["grep/literal"], {"passed": 4, "fast": 3, "median_ratio": .85})
        self.assertEqual((result["common_passed"], result["common_fast"]), (50, 0))
        self.assertEqual([len(r["misses"]) for r in result["runs"]], [0, 25, 0, 0])
        self.assertEqual(result["expected_seeds"], [1, 4, 7, 10])
        self.assertTrue(campaign.combine([third])["meets_target"])
        with self.assertRaisesRegex(ValueError, "expected seeds"):
            campaign.combine([self.first, third], [1, 4, 7])

    def test_replay_failed_phases_including_partial_samples(self):
        def faults(item, case, side, phase):
            if side != "slop":
                return
            if (case.name, phase) in (("literal", "small"), ("matching-files", "holdout"),
                                      ("line-counts", "before"), ("zstd", "after")):
                item["stdout_sha256"] = digest("no\n")
            if (case.name, phase) in (("list-files", -1), ("default", 2)):
                item.clear()
                item["error"] = "timeout"
            if case.name == "unrestricted" and phase == 1:
                item["stdout_bytes"] = 5
            if case.name == "malformed":
                item["stderr_sha256"] = digest("none\n")

        other = self.save(report(8, fault=faults), "faults.json")
        result = campaign.combine([self.first, other])
        self.assertTrue(result["meets_target"])
        bad = result["runs"][1]
        self.assertEqual(bad["overall"]["fast"], 18)
        self.assertEqual(len(bad["misses"]), 8)
        self.assertEqual((result["common_passed"], result["common_fast"]), (42, 18))
        for key, count in [("grep/literal", 0), ("grep/zstd", 7), ("fd/default", 2), ("fd/unrestricted", 1)]:
            self.assertEqual(len(bad["samples"][key]), count)
            self.assertEqual(result["tasks"][key]["median_ratio"], .5)
        self.assertEqual(bad["misses"]["jq/malformed"]["reason"], "small stderr mismatch")
        self.assertEqual(bad["misses"]["fd/default"]["reason"], "run 2 slop timeout")
        self.assertEqual(result["pooled"]["matched"], 43)

    def test_ratio_of_medians_respects_order_and_excludes_warmups(self):
        def jitter(item, case, side, phase):
            if case.name == "literal" and isinstance(phase, int):
                values = ([20, 20, 60, 80, 100, 110, 150] if side == "blood"
                          else [30, 30, 50, 100, 500, 500, 600])
                item["ns"] = values[phase] if phase >= 0 else 100_000

        mixed = self.save(report(fault=jitter))
        one = campaign.combine([mixed])
        self.assertEqual(one["tasks"]["grep/literal"]["median_ratio"], .8)
        self.assertEqual(len(one["runs"][0]["samples"]["grep/literal"]), 7)
        self.assertEqual(compact(one)["commands"]["grep/literal"]["median_ns"], [[80, 100]])
        self.assertIsNone(one["expected_seeds"])

    def test_same_size_failure_on_second_side_retains_the_first_and_replays_as_zero(self):
        first = Random(31).randrange(2)
        for index in (-2, -1, 3, 6):
            culprit = campaign.SIDES[(first + index + 1) % 2]

            def transient(item, case, side, phase):
                if case.name == "literal" and side == culprit and phase == index:
                    item["stdout_sha256"] = digest("no\n")

            raw = report(31, fault=transient)
            trace = raw["traces"][0]
            log = trace["observations"]
            self.assertEqual(len(log), 2 * (index + 3))
            self.assertEqual(log[-2]["result"]["stdout_sha256"], digest("ok\n"))
            self.assertEqual(log[-1]["result"]["stdout_sha256"], digest("no\n"))
            self.assertEqual(trace["failure"], f"run {index} {culprit} stdout mismatch")
            result = campaign.combine([self.save(raw, "transient.json")])
            self.assertEqual(result["runs"][0]["ratios"]["grep/literal"], 0)
            self.assertEqual(len(result["runs"][0]["samples"]["grep/literal"]), max(0, index))
            self.assertEqual(compact(result)["commands"]["grep/literal"]["median_ns"], [None])
            # Missing or forged evidence must fail even for a task already scored zero.
            for alter in (lambda rows: rows.pop(-2),
                          lambda rows: rows.append(rows[-1]),
                          lambda rows: rows[-1]["result"].update(stdout_sha256=digest("ok\n"))):
                modified = json.loads(json.dumps(trace))
                alter(modified["observations"])
                with self.assertRaises(ValueError):
                    campaign.validate_trace(run.CASES[0], modified, raw["configuration"], first)

    def test_reject_missing_tampered_or_unpaired_observations(self):
        config = self.valid["configuration"]
        first = Random(config["seed"]).randrange(2)
        trace = json.loads(json.dumps(self.valid["traces"][0]))
        self.assertEqual(len(trace["observations"]), 18)
        for alter in (
            lambda rows: rows.pop(0),
            lambda rows: rows.pop(),
            lambda rows: rows.append(rows[-1]),
            lambda rows: rows[0].update(index=0),
            lambda rows: rows[1].update(side=rows[0]["side"]),
            lambda rows: rows[1]["result"].update(ns=run.TIMEOUT * 1_000_000_000 + 1),
            lambda rows: rows[2]["result"].update(stdout_sha256=digest("no\n")),
            lambda rows: rows[3]["result"].pop("stderr_sha256"),
            lambda rows: rows[4]["result"].update(ns=1234),
            lambda rows: rows[5]["result"].update(stderr_sha256=digest("unexpected")),
            lambda rows: rows[6]["result"].update(status=1),
            lambda rows: rows[7]["result"].update(stdout_sha256=digest("no\n")),
            lambda rows: rows[-1]["result"].update(stdout_bytes=4),
        ):
            damaged = deepcopy(trace)
            alter(damaged["observations"])
            with self.assertRaises(ValueError):
                campaign.validate_trace(run.CASES[0], damaged, config, first)
        self.rejects(lambda d: d["traces"][0].pop("observations"))
        self.rejects(lambda d: d["traces"][5]["observations"].append(trace["observations"][0]))

    def test_failed_checks_cannot_be_hidden_or_turned_into_samples(self):
        def stop(item, case, side, phase):
            if case.timed and phase == 2 and side == "slop":
                item.clear()
                item["error"] = "timeout"

        bad = report(fault=stop)
        missed = campaign.combine([self.save(bad)])
        self.assertFalse(missed["meets_target"])
        self.assertIsNone(missed["pooled"]["matched_geomean"])
        self.assertEqual(missed["pooled"]["timed"], 25)
        self.assertEqual(len(missed["runs"][0]["misses"]), 25)
        for change in (dict(speed=1.0), dict(failure="run 0 slop timeout"),
                       dict(samples=[]), dict(correct=True)):
            changed = deepcopy(bad)
            changed["traces"][0].update(change)
            with self.assertRaises(ValueError):
                campaign.combine([self.save(changed)])

    def test_disjoint_inputs_and_same_machine_binaries_and_protocol(self):
        for seed in (1, 2, 3, -5):
            with self.subTest(seed=seed), self.assertRaisesRegex(ValueError, "overlapping"):
                campaign.combine([self.first, self.save(report(seed), "second.json")])
        for seed, key, change in [
            (5, "machine", {"logical_cpus": 4}), (8, "binary_sha256", {"sgrep": digest("changed")}),
            (9, "fixture_sha256", {"holdout": self.valid["fixture_sha256"]["large"]}),
            (14, "configuration", {"warmups": 3}),
        ]:
            other = report(seed)
            other[key].update(change)
            with self.subTest(key=key), self.assertRaises(ValueError):
                campaign.combine([self.first, self.save(other, "next.json")])
        even = self.save(report(10, trials=8), "even.json")
        self.assertTrue(campaign.combine([even])["meets_target"])
        with self.assertRaisesRegex(ValueError, "incompatible"):
            campaign.combine([self.first, even])

    def test_reject_bad_provenance_or_diagnostic_runs(self):
        for key, value in [
            ("trials", 5), ("warmups", 1), ("trials", True), ("seed", True), ("target", .4),
            ("scale", .5), ("drain", "null"), ("drain", "pipe/splice"), ("coverage_only", True), ("sandbox", False),
            ("tools", list(run.TOOLS) + ["fd"]), ("tools", ["grep"]), ("seeds", {}),
        ]:
            with self.subTest(key=key):
                self.rejects(lambda d: d["configuration"].update({key: value}))
        for field, key in (("binary_sha256", "bgrep"), ("versions", "jq"), ("source_sha256", "fixtures.py")):
            self.rejects(lambda d: d[field].update({key: digest("other")}))
        self.rejects(lambda d: d["binary_sha256"].pop("sawk"))
        self.rejects(lambda d: d["binary_sha256"].update(sfd=d["binary_sha256"]["bfd"]))
        self.rejects(lambda d: d.update(started_utc="not a date"))

    def test_reject_missing_repeated_and_rewritten_tasks_or_checks(self):
        self.rejects(lambda d: d["traces"].pop())
        self.rejects(lambda d: d["traces"].__setitem__(2, d["traces"][0]))
        for change in (dict(name="new"), dict(timed=False), dict(args=[]), dict(normalization="exact"),
                       dict(correct=1), dict(failure="timeout"), dict(checks={})):
            self.rejects(lambda d: d["traces"][0].update(change))
        for change in (dict(stdout_sha256=digest("bad")), dict(stdout_bytes=0), dict(status=1),
                       dict(stderr_bytes=-1), dict(stdout_bytes=2), dict(stdout_sha256="bad")):
            self.rejects(lambda d: d["traces"][0]["checks"]["after"]["slop"].update(change))
        self.rejects(lambda d: d["traces"][39]["checks"]["holdout"]["slop"].update(stderr_sha256=digest("bad")))
        self.rejects(lambda d: d["traces"][39]["checks"]["small"]["slop"].update(
            stderr_bytes=5, stderr_sha256=digest("")))
        self.rejects(lambda d: d["traces"][5]["samples"].append(d["traces"][0]["samples"][0]))

    def test_reject_tampered_summaries_and_timings(self):
        for field, value in (("passed", 49), ("coverage", .9), ("matched_geomean", 2), ("timed", 15)):
            self.rejects(lambda d: d["overall"].update({field: value}))
        self.rejects(lambda d: d["families"]["awk"].update(fast=4))
        self.rejects(lambda d: d.update(meets_target=False))
        for field in ("blood_ns", "slop_ns", "blood_mad_ns", "slop_mad_ns", "speed"):
            self.rejects(lambda d: d["traces"][0].update({field: .01}))
        self.rejects(lambda d: d["traces"][0]["samples"].pop())
        for value in (-1, 0, 10.0, True, None, float("nan"), float("inf"), 2**65):
            self.rejects(lambda d: d["traces"][0]["samples"][0].update(slop_ns=value))
        self.rejects(lambda d: d["traces"][0]["samples"][0].update(
            first=d["traces"][0]["samples"][1]["first"]))

    def test_cli_preserves_raw_samples_and_exit_codes(self):
        output = self.tmp / "summary.json"
        stdout = StringIO()
        with redirect_stdout(stdout):
            self.assertEqual(campaign.main(["--json", str(output), str(self.first)]), 0)
        self.assertIn("CLI target met", stdout.getvalue())
        data = json.loads(output.read_bytes())
        self.assertEqual(data["suite"], "primary")
        self.assertNotIn("supplemental_meets_target", data)
        self.assertEqual(data["families"]["fd"]["timed"], 5)
        self.assertNotIn(str(self.tmp), output.read_text())
        self.assertNotIn('"checks"', output.read_text())
        self.assertLess(output.stat().st_size, self.first.stat().st_size // 2)
        self.assertEqual(data["runs"][0]["report_sha256"], sha256(self.first.read_bytes()).hexdigest())
        for key, row in zip(campaign.TASKS, self.valid["traces"]):
            if row["timed"]:
                recovered = [dict(zip(data["sample_columns"], sample)) for sample in data["runs"][0]["samples"][key]]
                self.assertEqual(recovered, row["samples"])
        with redirect_stdout(StringIO()):
            self.assertEqual(campaign.main([str(self.save(report(4, blood_ns=40)))]), 1)
        alias = self.tmp / "alias.json"
        alias.hardlink_to(self.first)
        before = self.first.read_bytes()
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
            campaign.main([str(self.first), "--json", str(alias)])
        self.assertEqual(error.exception.code, 2)
        self.assertEqual(self.first.read_bytes(), before)
        self.first.write_bytes(b'{"traces":[],' + before[1:])
        with self.assertRaisesRegex(ValueError, "duplicate JSON"):
            campaign.combine([self.first])

    def test_supplemental_campaign_is_separate_and_all_tasks_are_timed(self):
        earlier = self.save(report(13, blood_ns=70, extra_speed=True), "earlier.json")
        later = self.save(report(17, blood_ns=90, extra_speed=True), "later.json")
        output = self.tmp / "extra.json"
        command = ["--extra-speed", "--expect-seeds", "13,17", "--json", str(output), str(later), str(earlier)]
        text = StringIO()
        with redirect_stdout(text):
            self.assertEqual(campaign.main(command), 0)
        self.assertIn("Supplemental speed diagnostics only", text.getvalue())
        self.assertNotIn("CLI target", text.getvalue())
        data = json.loads(output.read_bytes())
        self.assertEqual(data["suite"], "extra-speed")
        self.assertEqual(data["expected_seeds"], [13, 17])
        self.assertEqual(data["source_sha256"]["extra.py"], run.digest(run.HERE / "extra.py"))
        self.assertIsNone(data["meets_target"])
        self.assertTrue(data["supplemental_meets_target"])
        self.assertEqual(data["common_fast"], 50)
        self.assertEqual(data["pooled"]["timed"], 100)
        self.assertEqual(data["median_fast"], 50)
        self.assertAlmostEqual(data["median_ratio"], .8)
        for family in data["families"].values():
            self.assertEqual((family["timed"], family["common_fast"], family["median_fast"]), (10, 10, 10))
            self.assertEqual(family["pooled"]["matched"], 20)
            self.assertAlmostEqual(family["median_ratio"], .8)
        for seed, expected in zip(data["runs"], [.7, .9]):
            self.assertIsNone(seed["meets_target"])
            self.assertTrue(seed["supplemental_meets_target"])
            self.assertEqual(len(seed["samples"]), 50)
            self.assertTrue(all(len(values) == 7 for values in seed["samples"].values()))
            self.assertEqual(seed["ratios"], dict.fromkeys(data["tasks"], expected))
        self.assertEqual(set(data["tasks"]), set(campaign.manifest(True)))
        self.assertTrue(set(data["tasks"]).isdisjoint(campaign.TASKS))
        self.assertEqual(data, campaign.combine([earlier, later], [17, 13], extra_speed=True))

    def test_supplemental_gate_misses_and_zero_failures(self):
        from .extra import EXTRA

        healthy = self.save(report(5, extra_speed=True), "healthy.json")
        for variant, n in (("coverage", 16), ("speed", 16), ("mean", 15)):
            def fault(item, case, side, phase):
                if case.name not in selected:
                    return
                if variant == "coverage" and side == "slop" and phase == "small":
                    item["stdout_sha256"] = digest("bad")
                if phase in range(7) and side == "blood":
                    item["ns"] = 1 if variant == "mean" else 65

            selected = {c.name for c in EXTRA[:n]}
            missed = self.save(report(9, extra_speed=True, fault=fault), "missed.json")
            result = campaign.combine([healthy, missed], extra_speed=True)
            self.assertIsNone(result["meets_target"])
            self.assertFalse(result["supplemental_meets_target"])
            self.assertTrue(result["runs"][0]["supplemental_meets_target"])
            self.assertFalse(result["runs"][1]["supplemental_meets_target"])
            self.assertEqual(result["worst_seed"], 9)
            self.assertEqual(result["common_fast"], 50 - n)
            self.assertEqual(len(result["runs"][1]["misses"]), n)
            if variant == "coverage":
                self.assertEqual(result["common_passed"], 34)
                self.assertEqual(result["families"]["grep"]["median_ratio"], .5)
                self.assertEqual(result["families"]["grep"]["median_fast"], 0)
            elif variant == "speed":
                self.assertGreater(result["runs"][1]["overall"]["matched_geomean"], .7)
            else:
                self.assertEqual(result["runs"][1]["overall"]["speed_coverage"], .7)
                self.assertLess(result["runs"][1]["overall"]["matched_geomean"], .7)
            with redirect_stdout(StringIO()):
                self.assertEqual(campaign.main(["--extra-speed", str(missed)]), 1)

    def test_timed_diagnostics_replay_only_the_explicit_suite(self):
        suites = {"field-speed": 50, "variants": 30, "independent": 35,
                  "validation": 40, "confirmation": 30}
        paths = {name: self.save(report(suite=name), name + ".json") for name in suites}
        for suite, count in suites.items():
            with self.subTest(suite=suite):
                raw = paths[suite]
                slow = self.save(report(7, suite=suite, blood_ns=69), "slow.json")
                output = self.tmp / "compact.json"
                text = StringIO()
                with redirect_stdout(text):
                    self.assertEqual(campaign.main(["--" + suite, str(raw), str(slow), "--expect-seeds",
                                                    "1,7", "--json", str(output)]), 1)
                self.assertNotIn("CLI target", text.getvalue())
                compact = json.loads(output.read_bytes())
                self.assertEqual(compact["suite"], suite)
                self.assertIsNone(compact["meets_target"])
                self.assertFalse(compact["supplemental_meets_target"])
                self.assertEqual([r["supplemental_meets_target"] for r in compact["runs"]], [True, False])
                self.assertTrue(all(r["meets_target"] is None for r in compact["runs"]))
                self.assertEqual((compact["common_passed"], compact["common_fast"]), (count, 0))
                self.assertEqual(compact["pooled"]["timed"], count * 2)
                self.assertTrue(all(len(r["samples"]) == count for r in compact["runs"]))
                self.assertEqual(set(compact["tasks"]), set(campaign.manifest(suite=suite)))
                for other in ("primary", *run.DIAGNOSTICS):
                    if other != suite:
                        with self.assertRaises(ValueError):
                            campaign.combine([raw], suite=other)

    def test_diagnostic_identity_and_command_checks_prevent_relabelling(self):
        for suite in ("field-speed", "variants", "independent", "validation", "confirmation"):
            original = report(suite=suite)
            for edit in (
                lambda r: r.update(meets_target=True),
                lambda r: r["configuration"].update(coverage_only=True),
                lambda r: r["configuration"].update(extra=True),
                lambda r: r["traces"][0].update(args=["other"]),
                lambda r: r["source_sha256"].pop(run.suite_files(r["configuration"])[-1]),
                lambda r: r["traces"][0]["samples"].pop(),
            ):
                candidate = deepcopy(original)
                edit(candidate)
                with self.subTest(suite=suite), self.assertRaises(ValueError):
                    campaign.combine([self.save(candidate, "damaged.json")], suite=suite)

    def test_reject_mixing_suites_or_malformed_extra_runs(self):
        extra = report(4, extra_speed=True)
        path = self.save(extra, "extra.json")
        for files, flag in (([path], False), ([self.first], True),
                            ([self.first, path], False), ([path, self.first], True)):
            with self.assertRaises(ValueError):
                campaign.combine(files, extra_speed=flag)
        for options in ([], ["--extra"], ["--extra-speed", "--expect-seeds", "4,7"]):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exc:
                campaign.main([*options, str(path)])
            self.assertEqual(exc.exception.code, 2)
        for edit in (
            lambda r: r["configuration"].update(extra=1),
            lambda r: r["configuration"].update(sandbox=False),
            lambda r: r["configuration"].update(coverage_only=True),
            lambda r: r["source_sha256"].pop("extra.py"),
            lambda r: r["source_sha256"].update({"extra.py": digest("other")}),
            lambda r: r.update(meets_target=True),
            lambda r: r["traces"][0].update(timed=False),
            lambda r: r["traces"][0].update(samples=[]),
            lambda r: r["traces"][0].update(self.valid["traces"][0]),
        ):
            damaged = deepcopy(extra)
            edit(damaged)
            with self.assertRaises(ValueError):
                campaign.combine([self.save(damaged, "bad.json")], extra_speed=True)


if __name__ == "__main__":
    unittest.main()
