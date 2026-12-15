"""Exercise quota.sh with isolated client doubles. No user accounts or network."""

from pathlib import Path
import fcntl
import json
import os
import select
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from tools import quota


ROOT = Path(__file__).resolve().parent.parent
FUTURE = "2099-01-01T00:00:00Z"
RESET = 4070908800
PRIVATE = "sensitive-value-never-show"


class QuotaTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.home / "python3").symlink_to(sys.executable)
        self.env = {"PATH": str(self.home), "HOME": str(self.home)}

    def install(self, name, body):
        path = self.home / name
        path.write_text("#!/usr/bin/env python3\nimport sys, json, time\n" + body)
        path.chmod(0o700)

    def run_tool(self, *args, status=0):
        result = subprocess.run([ROOT / "quota.sh", *args], env=self.env, cwd=self.home,
                                text=True, capture_output=True, timeout=8)
        self.assertEqual(result.returncode, status, result)
        self.assertNotIn(PRIVATE, result.stdout + result.stderr)
        if status != 2:
            self.assertFalse(result.stderr)
        return result.stdout

    def results(self, *args, status=0):
        return json.loads(self.run_tool("--json", *args, status=status))["providers"]

    def test_missing_clients_and_selection(self):
        result = self.results()
        self.assertEqual([p["provider"] for p in result], list(quota.PROVIDERS))
        self.assertTrue(all(p["status"] == "unknown" and p["windows"] == [] for p in result))
        self.assertEqual(self.results("muse", "muse", "agy"), [result[3], result[2]])
        self.assertIn("unknown", self.run_tool("kimi", "--strict", status=1))
        self.run_tool("not-a-provider", status=2)
        self.run_tool("--probe", "codex", status=2)
        for value in ["0", "-1", "inf", "nan", "121"]:
            self.run_tool("--timeout", value, status=2)

    def test_codex_handshake_windows_and_explicit_permission(self):
        self.install("codex", f"""
assert sys.argv[1:] == ['app-server', '--stdio']
assert json.loads(input())['method'] == 'initialize'
print(json.dumps({{'id':1,'result':{{}}}}), flush=True)
assert json.loads(input())['method'] == 'initialized'
assert json.loads(input())['method'] == 'account/rateLimits/read'
print(json.dumps({{'method':'status', 'params':{{'accountId':'{PRIVATE}'}}}}))
print(json.dumps({{'id':3,'result':{{'wrong':1}}}}))
row = {{'usedPercent':25,'windowDurationMins':300,'resetsAt':{RESET}}}
base = {{'primary':row,'secondary':dict(row,windowDurationMins=10080,usedPercent=3)}}
result = {{'rateLimits':base,'rateLimitsByLimitId':{{'codex':base,'{PRIVATE}':{{'primary':row}}}},
          'ordinaryUsageAllowed':False,'accountId':'{PRIVATE}'}}
print(json.dumps({{'id':2,'result':result}}),flush=True)
""")
        provider, = self.results("codex", "--strict", status=1)
        self.assertEqual(provider["status"], "blocked")
        self.assertEqual([w["window"] for w in provider["windows"]], ["5h", "7d", "5h"])
        self.assertEqual([w["remaining_percent"] for w in provider["windows"]], [75, 97, 75])
        self.assertEqual(provider["windows"][2]["resets_at"], FUTURE)
        self.assertIn("blocked", self.run_tool("codex"))

    def test_codex_legacy_bucket_and_spend_caps(self):
        cap = {"limit": "10.00", "remainingPercent": 4, "resetsAt": RESET}
        base = {"primary": {"usedPercent": 97, "windowDurationMins": 10080},
                "secondary": None, "individualLimit": cap}
        with patch.object(quota, "codex_limits", return_value={"rateLimits": base}):
            weekly, spend = quota.codex()["windows"]
            self.assertEqual((weekly["window"], weekly["remaining_percent"]), ("7d", 3))
            self.assertEqual((spend["window"], spend["remaining_percent"]), ("spend", 4))
            cap.update(limit="unlimited", remainingPercent=100)
            self.assertEqual(quota.codex()["windows"], [weekly])
        with patch.object(quota, "codex_limits", return_value={"rateLimits": {}, "ordinaryUsageAllowed":False}):
            self.assertEqual(quota.probe("codex")["status"], "blocked")

    def test_remaining_fraction_and_model_labels(self):
        self.install("agy", f"""
assert sys.argv[1:] == ['usage','--json']
groups = [{{'name':'Gemini Models', 'buckets':[{{'window':'weekly','remaining_fraction':.6}}]}},
          {{'name':'Claude and GPT models', 'buckets':[{{'window':'5h','remaining_fraction':0,
                                                       'reset_time':'2098-12-31T16:00:00-08:00'}}]}}]
print(json.dumps({{'conversation_id':'{PRIVATE}', 'status':'SUCCESS',
                  'command':{{'name':'usage','data':{{'groups':groups}}}}}}))
""")
        provider, = self.results("agy")
        self.assertEqual(provider["status"], "limited")
        a, b = provider["windows"]
        self.assertEqual((a["pool"], a["remaining_percent"], a["resets_at"]), ("Gemini", 60, None))
        self.assertEqual((b["pool"], b["remaining_percent"], b["resets_at"]), ("Claude/GPT", 0, FUTURE))

    def test_go_usage_only_and_millisecond_reset(self):
        self.install("opencode", f"""
assert sys.argv[1:] == ['api','GET','/api/experimental/usage/limits']
row = {{'percent':40,'resetsAt':{RESET*1000},'limited':False}}
print(json.dumps({{'data':{{'workspace':'{PRIVATE}', 'go':{{'rolling':row,'weekly':row,
                'monthly':dict(row,percent=100,limited=True)}}}}}}))
""")
        provider, = self.results("opencode", "--strict", status=1)
        short, week, month = provider["windows"]
        self.assertEqual(short["remaining_percent"], 60)
        self.assertEqual(week["resets_at"], FUTURE)
        self.assertEqual(month["status"], "limited")

    def test_muse_observation_and_missing_allowance(self):
        self.install("muse", f"""
assert sys.argv[1:] == ['usage','--json']
row = {{'usedPercent': 2,'resetsAtMs': {RESET*1000}}}
print(json.dumps({{'schemaVersion':1, 'allowance':{{'asOfMs':int(time.time()*1000),
                'window':row, 'weekly':dict(row, usedPercent=105)}}}}))
""")
        provider, = self.results("muse")
        current, week = provider["windows"]
        self.assertEqual((current["remaining_percent"], week["remaining_percent"]), (98, 0))
        self.assertTrue(current["observed_at"].endswith("Z"))
        self.assertEqual(week["used_percent"], 105)
        self.install("muse", f"""print(json.dumps({{'schemaVersion':1, 'allowance':None, 'hint':'{PRIVATE}'}}))""")
        self.assertEqual(self.results("muse")[0]["status"], "unknown")
        self.install("muse", f"""print(json.dumps({{'schemaVersion':1, 'allowance':None,
                    'reason':'server_sent_no_usage', 'hint':'{PRIVATE}'}}))""")
        result, = self.results("muse", "--strict", status=1)
        self.assertIn("no usage data", result["note"])
        self.assertFalse(result["windows"])

    def test_claude_profile_stale_cache_and_live_model(self):
        cache = {"accountUuid": PRIVATE, "fetchedAtMs": int(time.time()*1000),
                 "utilization": {"five_hour": None, "seven_day": {"utilization": 81,
                                 "utilization_precise": 80.9, "resets_at": FUTURE}}}
        path = self.home / ".claude.json"

        def save():
            path.write_text(json.dumps({"oauthAccount": {"accountUuid": PRIVATE}, "cachedUsageUtilization": cache}))

        save()
        self.install("claude-statusline", f"""
assert sys.argv[1:] == ['quota']
print("cache: Opus 10% used (resets 2099-01-01 00:00)")
print("profile: {PRIVATE}")
print("live: Fable 9% used (resets 2099-01-01 00:00)")
""")
        provider, = self.results("claude", "--strict", status=1)
        self.assertEqual(provider["status"], "partial")
        self.assertEqual(provider["missing_shared_windows"], ["5h"])
        general, fable = provider["windows"]
        self.assertEqual(fable["remaining_percent"], 91)
        self.assertEqual(general["remaining_percent"], 19.1)
        self.assertIn("as of", self.run_tool("claude"))
        self.assertIn("partial", self.run_tool("claude"))
        cache["fetchedAtMs"] -= 3_600_000
        save()
        stale, = self.results("claude", "--strict", status=1)
        self.assertEqual(stale["status"], "stale")
        self.assertIsNone(stale["windows"][0]["remaining_percent"])
        self.assertIn("stale", self.run_tool("claude"))
        cache["accountUuid"] = "another"
        save()
        partial, = self.results("claude", "--strict", status=1)
        self.assertEqual(len(partial["windows"]), 1)
        self.assertEqual(partial["missing_shared_windows"], ["5h", "7d"])
        cache["accountUuid"] = PRIVATE
        save()
        self.env["CLAUDE_CONFIG_DIR"] = str(self.home / "different")
        self.assertEqual(len(self.results("claude")[0]["windows"]), 1)

    def test_claude_bad_window_keeps_independent_readings(self):
        window = {"utilization": 0, "resets_at": FUTURE}
        usage = {"five_hour": window, "seven_day": {"utilization": 40, "resets_at": FUTURE}}
        cache = {"accountUuid": PRIVATE, "fetchedAtMs": int(time.time()*1000), "utilization": usage}
        path = self.home / ".claude.json"
        for short, state in ((window, "reported"), (dict(window, resets_at=None), "partial"),
                             (dict(window, utilization=True), "partial"),
                             (dict(window, resets_at="2000-01-01T00:00:00Z"), "stale")):
            with self.subTest(state=state):
                usage["five_hour"] = short
                path.write_text(json.dumps({"oauthAccount": {"accountUuid": PRIVATE}, "cachedUsageUtilization": cache}))
                stat = path.stat()
                provider, = self.results("claude", "--strict", status=int(state != "reported"))
                self.assertEqual(path.stat().st_mtime_ns, stat.st_mtime_ns)
                self.assertEqual(provider["status"], state)
                self.assertEqual(provider["windows"][-1]["remaining_percent"], 60)

    def test_kimi_loopback_only_without_redirects(self):
        ready = {"origin": "http://127.0.0.1:49152", "token": "X"*43}
        with patch.object(quota.http.client, "HTTPConnection") as http:
            for origin in ["http://localhost:1234", "http://127.0.0.1:1234@bad.host",
                           "http://127.0.0.1:1", "https://host.invalid:443", "http://127.0.0.1:77777"]:
                with self.assertRaises(ValueError):
                    quota.kimi_usage(dict(ready, origin=origin))
            with self.assertRaises(ValueError):
                quota.kimi_usage(dict(ready, token="X"*43 + "\r\n"))
            http.assert_not_called()
            response = http.return_value.getresponse.return_value
            response.status = 301
            with self.assertRaises(quota.Unavailable):
                quota.kimi_usage(ready)
            http.assert_called_once_with("127.0.0.1", 49152, timeout=8)
            http.return_value.request.assert_called_once_with(
                "GET", "/api/v1/oauth/usage", headers={"Authorization": "Bearer " + "X"*43, "Accept": "application/json"})
            http.return_value.close.assert_called_once()

    def test_kimi_windows(self):
        response = {"kind":"ok", "quota":{"usages":{"limit5h":{"usedRatio":.4},
                    "limit7d":{"usedRatio":.15,"resetAt":FUTURE}}}}
        with patch.object(quota.subprocess, "Popen") as process, patch.object(quota, "kimi_usage", return_value=response):
            p = process.return_value.__enter__.return_value
            p.stdout.readline.return_value = b"{}"
            rows = quota.kimi()["windows"]
            self.assertEqual([r["remaining_percent"] for r in rows], [60, 85])
            self.assertEqual(rows[1]["resets_at"], FUTURE)
            p.terminate.assert_called_once()

    def test_bad_data_and_timeouts_do_not_hide_other_results(self):
        self.install("muse", "import signal; signal.pause()")
        self.install("agy", f"print('{PRIVATE}'); print('{PRIVATE}', file=sys.stderr)")
        self.install("opencode", "print('X' * 1100000)")
        window = {"utilization": 13, "resets_at": FUTURE}
        cache = {"accountUuid": PRIVATE, "fetchedAtMs": int(time.time()*1000),
                 "utilization": {"five_hour": window, "seven_day": window}}
        (self.home / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": PRIVATE},
                                                          "cachedUsageUtilization": cache}))
        results = self.results("muse", "agy", "opencode", "--timeout", "1.25", "claude", "--strict", status=1)
        self.assertEqual([r["status"] for r in results], ["unknown"]*3 + ["reported"])
        self.assertIn("timed out", results[0]["note"])
        self.assertIn("unrecognized", results[1]["note"])
        self.assertIn("unrecognized", results[2]["note"])
        self.assertEqual(results[3]["windows"][0]["remaining_percent"], 87)

    def install_forking_client(self, wait):
        self.install("muse", f"""
import fcntl, os, signal
lease = open(os.path.join(os.environ["HOME"], "lease"), "a")
fcntl.flock(lease, fcntl.LOCK_EX)
if os.fork() == 0:
    for fd in (0, 1, 2):
        os.close(fd)
    signal.alarm(10)
    signal.pause()
if os.path.exists(os.path.join(os.environ['HOME'], "started")):
    with open(os.path.join(os.environ['HOME'], "started"), "w") as pipe:
        pipe.write("ready")
if {wait}:
    signal.pause()
print(json.dumps({{"schemaVersion":1,"allowance":None}}))
""")

    def check_lease_released(self):
        with (self.home / "lease").open() as lease:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)

    @unittest.skipUnless(hasattr(os, "fork"), "process groups require POSIX")
    def test_cleanup_after_success_and_timeout(self):
        for wait in (False, True):
            with self.subTest(wait=wait):
                (self.home / "lease").unlink(missing_ok=True)
                self.install_forking_client(wait)
                result, = self.results("muse", "--timeout", "1.25")
                self.assertIn("timed out" if wait else "allowance", result["note"])
                self.check_lease_released()

    @unittest.skipUnless(hasattr(os, "fork"), "process groups require POSIX")
    def test_cleanup_after_interruption(self):
        self.install_forking_client(True)
        pipe = self.home / "started"
        os.mkfifo(pipe)
        fd = os.open(pipe, os.O_RDWR | os.O_NONBLOCK)
        self.addCleanup(os.close, fd)
        with subprocess.Popen([ROOT / "quota.sh", "muse"], env=self.env, cwd=self.home,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                self.assertTrue(select.select([fd], [], [], 4)[0])
                self.assertEqual(os.read(fd, 50), b"ready")
            finally:
                proc.terminate()
            out, err = proc.communicate(timeout=3)
            self.assertEqual((proc.returncode, out, err), (130, b"", b""))
        self.check_lease_released()

    def test_invalid_quantities(self):
        self.assertEqual([quota.percentage(v) for v in (None, 0, .01, 99.96, 100)],
                         ["?", "0.0%", "<0.1%", ">99.9%", "100.0%"])
        for value in [True, "0", float("inf"), float("nan"), -1, 101]:
            with self.assertRaises(ValueError):
                quota.number(value, 100)
        self.assertEqual(quota.meter("fake", "7d", 0, 1)["status"], "stale")
        with self.assertRaises(ValueError):
            quota.data(b'{"remaining": 2, "remaining": 3}')


if __name__ == "__main__":
    unittest.main()
