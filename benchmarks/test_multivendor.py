"""Tests for the multi-vendor cold-start blind trial runner and saved results."""

import json
from pathlib import Path
import re
import stat
import tempfile
import unittest

from benchmarks.trials.multivendor import arm_a, arm_b, backends, report, v030_tasks, v030_trial

HERE = Path(__file__).resolve().parent / "trials/multivendor"
RESULTS = HERE / "results"
ARM_A_SAVED = RESULTS / "arm_a_gpt-6.3-astra.jsonl.xz"
ARM_B_SAVED = RESULTS / "arm_b_gpt-6.3-astra.json"
GROK_ARM_A_SAVED = RESULTS / "arm_a_grok-4.7.jsonl.xz"
GROK_ARM_B_SAVED = RESULTS / "arm_b_grok-4.7.json"
GROK_GRAPHIC = report.ROOT / "assets/trials-multivendor-grok-4.7.svg"
V030_SAVED = RESULTS / "v030_ergonomics_gpt-6.3-astra.jsonl.xz"
PRIVATE = re.compile(
    r"(?<![\w.+-])[\w.+-]+@[\w-]+\.\w{2,}|/home/\w|/Users/\w|"
    r"\b(?:req|msg|org|user|sess)_[0-9A-Za-z]{16,}|"
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
)


def _make_fake_cli(directory, name, body):
    path = Path(directory) / name
    path.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
    path.chmod(0o755)
    return path


class BackendIsolationTests(unittest.TestCase):
    maxDiff = None

    def test_backend_registry_and_unknown_name(self):
        self.assertEqual(sorted(backends.BACKENDS), ["agy", "codex", "grok"])
        for name in ("codex", "agy", "grok"):
            self.assertEqual(backends.get_backend(name).name, name)
        with self.assertRaises(backends.FatalBackendError):
            backends.get_backend("unknown-cli")

    def test_arm_a_command_isolates_repo_and_disables_tools(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_bin = root / "fake-codex"
            fake_auth = root / "auth.json"
            codex_home = root / "state/codex_home"
            empty_work = root / "empty"
            fake_bin.write_text("#!/bin/sh\n")
            fake_auth.write_text("{}")
            codex_home.mkdir(parents=True)
            empty_work.mkdir()

            backend = backends.CodexBackend(binary=str(fake_bin), auth_file=fake_auth)
            cmd1 = backend.build_arm_a_command(
                "gpt-6.3-astra",
                "medium",
                "System prompt text.",
                session=None,
                codex_home=codex_home,
                work_dir=empty_work,
                guest_name="abc123",
            )
            joined = " ".join(cmd1)
            self.assertEqual(cmd1[0], "bwrap")
            self.assertIn("--clearenv", cmd1)
            self.assertIn("--unshare-pid", cmd1)
            self.assertIn("--ro-bind", cmd1)
            self.assertIn("/answers/abc123", cmd1)
            self.assertNotIn(str(Path(__file__).resolve().parents[1]), joined)
            self.assertIn("--web-search disabled", joined)
            self.assertIn("--ignore-user-config", cmd1)
            self.assertIn("--ignore-rules", cmd1)
            self.assertIn("--no-read-memories", cmd1)
            self.assertIn("--no-subagents", cmd1)
            for feature in backends.CODEX_NO_TOOLS_DISABLED:
                self.assertIn(f"--disable {feature}", joined)
            self.assertNotIn("service_tier", joined)
            self.assertNotIn("ultra", joined)
            self.assertNotIn("priority", joined)

            cmd2 = backend.build_arm_a_command(
                "gpt-6.3-astra",
                "medium",
                "System prompt text.",
                session="thread-xyz",
                codex_home=codex_home,
                work_dir=empty_work,
                guest_name="abc123",
            )
            self.assertIn("resume", cmd2)
            self.assertIn("thread-xyz", cmd2)

    def test_arm_b_command_mounts_only_neutral_folder_writable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_bin = root / "fake-codex"
            fake_auth = root / "auth.json"
            codex_home = root / "state/codex_home"
            task_work = root / "trial01"
            fake_bin.write_text("#!/bin/sh\n")
            fake_auth.write_text("{}")
            codex_home.mkdir(parents=True)
            task_work.mkdir()

            backend = backends.CodexBackend(binary=str(fake_bin), auth_file=fake_auth)
            cmd = backend.build_arm_b_command(
                "gpt-6.3-astra",
                "medium",
                "Agent system prompt.",
                codex_home=codex_home,
                work_dir=task_work,
                guest_name="01",
            )
            joined = " ".join(cmd)
            self.assertIn(f"--bind {task_work} /answers/01", joined)
            self.assertNotIn(str(Path(__file__).resolve().parents[1]), joined)
            self.assertIn("--web-search disabled", joined)
            self.assertNotIn("--disable shell_tool", joined)
            for feature in backends.CODEX_BASE_DISABLED:
                self.assertIn(f"--disable {feature}", joined)

    def test_parse_codex_jsonl_and_cumulative_delta(self):
        turn1 = [
            json.dumps({"type": "thread.started", "thread_id": "t-1"}),
            json.dumps({"type": "item.completed", "item": {"type": "error", "severity": "warning", "message": "benign"}}),
            json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "draft", "phase": "commentary"}}),
            json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "```\n42\n```", "phase": "final_answer"}}),
            json.dumps({"type": "turn.completed", "usage": {
                "input_tokens": 1000, "cached_input_tokens": 200, "cache_write_input_tokens": 0,
                "output_tokens": 50, "reasoning_output_tokens": 30,
            }}),
        ]
        p1 = backends.parse_codex_jsonl(turn1, "gpt-6.3-astra")
        self.assertEqual(p1["thread_id"], "t-1")
        self.assertEqual(p1["reply"], "```\n42\n```")
        self.assertEqual(p1["errors"], [])
        self.assertEqual(p1["tool_calls"], [])
        self.assertEqual(p1["usage"], {"input": 1000, "cache_write": 0, "cache_read": 200, "output": 50, "thinking": 30})

        turn2 = [
            json.dumps({"type": "thread.started", "thread_id": "t-1"}),
            json.dumps({"type": "item.completed", "item": {"type": "command_execution", "command": "./gate", "exit_code": 0}}),
            json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "done", "phase": "final_answer"}}),
            json.dumps({"type": "turn.completed", "usage": {
                "input_tokens": 2500, "cached_input_tokens": 1200, "cache_write_input_tokens": 0,
                "output_tokens": 140, "reasoning_output_tokens": 80,
            }}),
        ]
        p2 = backends.parse_codex_jsonl(turn2, "gpt-6.3-astra")
        self.assertEqual(len(p2["tool_calls"]), 1)
        self.assertEqual(p2["tool_calls"][0]["command"], "./gate")
        own = backends.delta_usage(p2["usage"], p1["usage"])
        self.assertEqual(own, {"input": 1500, "cache_write": 0, "cache_read": 1000, "output": 90, "thinking": 50})

    def test_agy_fail_closed_auth_and_strict_home_isolation(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            fake_agy = _make_fake_cli(
                td_path,
                "agy",
                'if [ "$1" = "login" ]; then echo "Not signed in"; exit 1; fi\n'
                'if [ "$1" = "models" ]; then echo "Error: Please sign in"; exit 1; fi\n'
                'echo "1.6.4"',
            )
            src_auth = td_path / "src_gemini"
            src_auth.mkdir()
            (src_auth / "settings.json").write_text('{"secret":"no"}', encoding="utf-8")
            (src_auth / "rules.md").write_text("user rule", encoding="utf-8")

            backend = backends.AgyBackend(binary=str(fake_agy), auth_dir=src_auth)
            ok, reason = backend.available()
            self.assertFalse(ok)
            self.assertIn("sign in", reason.lower())

            with self.assertRaises(backends.FatalBackendError):
                backend._prepare_agy_home(td_path / "state_missing")

            (src_auth / "oauth_creds.json").write_text('{"access_token":"tok"}', encoding="utf-8")
            agy_home = backend._prepare_agy_home(td_path / "state_ok")
            self.assertTrue((agy_home / ".gemini/oauth_creds.json").is_file())
            self.assertEqual(stat.S_IMODE((agy_home / ".gemini/oauth_creds.json").stat().st_mode), 0o600)
            self.assertFalse((agy_home / ".gemini/settings.json").exists())
            self.assertFalse((agy_home / ".gemini/rules.md").exists())

            cmd_a = backend.build_arm_a_command(
                "gemini-4-neon",
                "medium",
                "sys",
                session="conv-42",
                agy_home=agy_home,
                work_dir=td_path / "work",
                guest_name="001",
            )
            self.assertIn("--no-server", cmd_a)
            self.assertIn("--disable-slash-commands", cmd_a)
            self.assertIn("stream-json", cmd_a)
            self.assertIn("--print", cmd_a)
            self.assertIn("--conversation", cmd_a)
            self.assertIn("conv-42", cmd_a)
            self.assertNotIn("--dangerously-skip-permissions", cmd_a)

            cmd_b = backend.build_arm_b_command(
                "gemini-4-neon",
                "medium",
                "sys",
                agy_home=agy_home,
                work_dir=td_path / "work",
                guest_name="01",
            )
            self.assertIn("--mode", cmd_b)
            self.assertIn("auto", cmd_b)
            self.assertIn("--dangerously-skip-permissions", cmd_b)

    def test_grok_fail_closed_auth_and_strict_home_isolation(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            fake_grok = _make_fake_cli(
                td_path,
                "grok",
                'if [ "$1" = "models" ]; then echo "You are not authenticated."; exit 0; fi\n'
                'echo "grok 1.0.116"',
            )
            src_grok = td_path / "src_grok"
            src_grok.mkdir()
            (src_grok / "config.toml").write_text("user_only=true", encoding="utf-8")
            (src_grok / "leader.sock").write_text("socket", encoding="utf-8")

            backend = backends.GrokBackend(binary=str(fake_grok), auth_dir=src_grok)
            ok, reason = backend.available()
            self.assertFalse(ok)
            self.assertIn("not authenticated", reason.lower())

            with self.assertRaises(backends.FatalBackendError):
                backend._prepare_grok_home(td_path / "state_missing")

            (src_grok / "auth.json").write_text('{"token":"grok_tok"}', encoding="utf-8")
            grok_home = backend._prepare_grok_home(td_path / "state_ok")
            self.assertTrue((grok_home / ".grok/auth.json").is_file())
            self.assertEqual(stat.S_IMODE((grok_home / ".grok/auth.json").stat().st_mode), 0o600)
            self.assertFalse((grok_home / ".grok/config.toml").exists())
            self.assertFalse((grok_home / ".grok/leader.sock").exists())

            cmd_a = backend.build_arm_a_command(
                "grok-4.7",
                "medium",
                "sys prompt",
                session=None,
                grok_home=grok_home,
                work_dir=td_path / "work",
                guest_name="001",
            )
            self.assertIn("--no-memory", cmd_a)
            self.assertIn("--no-plan", cmd_a)
            self.assertIn("--no-subagents", cmd_a)
            self.assertIn("--disable-web-search", cmd_a)
            self.assertIn("--disallowed-tools", cmd_a)
            self.assertIn("run_terminal_command", cmd_a[cmd_a.index("--disallowed-tools") + 1])
            self.assertEqual(cmd_a[cmd_a.index("--deny") + 1], "*")
            self.assertEqual(cmd_a[cmd_a.index("--permission-mode") + 1], "dontAsk")
            self.assertEqual(cmd_a[cmd_a.index("--leader-socket") + 1], "/tmp/grok-isolated.sock")

            cmd_b = backend.build_arm_b_command(
                "grok-4.7",
                "medium",
                "sys prompt",
                grok_home=grok_home,
                work_dir=td_path / "work",
                guest_name="01",
            )
            self.assertEqual(cmd_b[cmd_b.index("--permission-mode") + 1], "bypassPermissions")
            self.assertNotIn("run_terminal_command", cmd_b[cmd_b.index("--disallowed-tools") + 1])

    def test_parse_agy_and_grok_stream_json(self):
        agy_lines = [
            json.dumps({"type": "init", "conversation_id": "agy-c1", "model": "gemini-4-neon"}),
            json.dumps({
                "type": "assistant",
                "message": {
                    "content": [
                        {"type": "tool_use", "name": "run_command", "input": {"command": "ls"}},
                        {"type": "text", "text": "```slop\nfn main()->Unit = ()\n```"},
                    ]
                },
            }),
            json.dumps({
                "type": "result",
                "result": "```slop\nfn main()->Unit = ()\n```",
                "usage": {"input_tokens": 900, "cached_input_tokens": 400, "output_tokens": 120, "thinking_tokens": 45},
            }),
        ]
        pa = backends.parse_agy_stream_json(agy_lines, "gemini-4-neon")
        self.assertEqual(pa["session_id"], "agy-c1")
        self.assertEqual(pa["usage"]["output"], 120)
        self.assertEqual(pa["usage"]["thinking"], 45)
        self.assertEqual(len(pa["tool_calls"]), 1)

        grok_lines = [
            json.dumps({"type": "system", "subtype": "init", "session_id": "grok-s9", "model": "grok-4.7"}),
            json.dumps({
                "type": "tool_call",
                "subtype": "started",
                "tool_call": {"shellToolCall": {"args": {"command": "./gate"}}},
            }),
            json.dumps({
                "type": "tool_call",
                "subtype": "completed",
                "tool_call": {"shellToolCall": {"args": {"command": "./gate"}}},
            }),
            json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "hello world"}]}}),
            json.dumps({
                "type": "result",
                "result": "hello world",
                "usage": {"inputTokens": 500, "outputTokens": 80, "cacheReadTokens": 120, "reasoningTokens": 20},
            }),
        ]
        pg = backends.parse_grok_stream_json(grok_lines, "grok-4.7")
        self.assertEqual(pg["session_id"], "grok-s9")
        self.assertEqual(pg["reply"], "hello world")
        self.assertEqual(pg["usage"]["input"], 500)
        self.assertEqual(pg["usage"]["output"], 80)
        self.assertEqual(pg["usage"]["cache_read"], 120)
        self.assertEqual(pg["usage"]["thinking"], 20)
        self.assertEqual(len(pg["tool_calls"]), 1)
        self.assertEqual(pg["tool_calls"][0]["command"], "./gate")


class AuditAndReportTests(unittest.TestCase):
    maxDiff = None

    def test_arm_b_audit_flags_network_and_gate_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "folders"
            notes = Path(tmp) / "notes"
            (root / "01").mkdir(parents=True)
            trial = {"task": "nickel", "language": "slop", "model": "gpt-6.3-astra", "try": 1}

            clean = {"stopped": "", "error": False, "tool_calls": [
                {"type": "command_execution", "command": "./gate"},
                {"type": "command_execution", "command": "sed -i 's/0/1/' nickel.slop\n/answers/01/gate"},
            ]}
            self.assertEqual(arm_b.audit_trial(root, notes, "01", trial, clean), [])

            net = {"stopped": "", "error": False, "tool_calls": [{"type": "command_execution", "command": "curl https://example.com"}]}
            self.assertTrue(any("network?" in item for item in arm_b.audit_trial(root, notes, "01", trial, net)))

            tamper = {"stopped": "", "error": False, "tool_calls": [{"type": "command_execution", "command": "echo 0 > .gate-status"}]}
            self.assertTrue(any("gate?" in item for item in arm_b.audit_trial(root, notes, "01", trial, tamper)))

    def test_pack_scrub_and_summarize_arm_a(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "raw"
            raw.mkdir()
            (raw / "manifest.json").write_text(json.dumps({"plan": {"model": "m"}, "tools": {}}))
            for lang, out_tok, solved in (("slop", 400, True), ("go", 200, True)):
                row = {
                    "name": f"program--p01--{lang}--m--1",
                    "arm": "program",
                    "task": "p01",
                    "language": lang,
                    "model": "m",
                    "backend": "codex",
                    "effort": "medium",
                    "repeat": 1,
                    "state": "done",
                    "solved": solved,
                    "solved_at": 1 if solved else None,
                    "tokens": {"input": 100, "cache_write": 0, "cache_read": 0, "output": out_tok, "thinking": 10},
                    "tool_call_count": 0,
                    "attempts": [{
                        "number": 1,
                        "reply": "```\ncode\n```",
                        "tokens": {"input": 100, "cache_write": 0, "cache_read": 0, "output": out_tok, "thinking": 10},
                        "model_used": "m",
                        "tool_calls": [],
                        "wall_seconds": 1.2,
                        "check": {"accepted": solved, "stage": "done", "kind": "", "feedback": "/home/alice/secret ok"},
                    }],
                }
                (raw / f"{row['name']}.json").write_text(json.dumps(row))
            out_xz = Path(tmp) / "packed.jsonl.xz"
            report.pack_arm_a(raw, out_xz)
            header, loaded = report.load_arm_a(out_xz)
            self.assertEqual(header["conversations"], 2)
            self.assertNotIn("/home/alice", json.dumps(loaded))
            summary = report.summarize_arm_a(loaded)
            self.assertAlmostEqual(summary[("program", "m")]["ratios"]["go"][0], 2.0, places=5)

    def test_v030_suite_pack_summarize_and_draw(self):
        self.assertEqual(len(v030_tasks.TASKS), 14)
        self.assertEqual(len(v030_tasks.TASKS_BY_ID), 14)
        self.assertEqual(v030_tasks.card_for("diagnostics", "v0.2.0"), v030_tasks.card_for("diagnostics", "v0.3.0"))
        self.assertIn("match move(p)", v030_tasks.card_for("owning_unions", "v0.3.0"))
        self.assertIn("in file:NewFile", v030_tasks.card_for("linear_newfile", "v0.3.0"))

        code, err = v030_trial.extract_code_block("Fix:\n```slop\nfn main()->Unit = ()\n```\n")
        self.assertIsNone(err)
        self.assertEqual(code, "fn main()->Unit = ()\n")
        self.assertIn("/path/file", v030_trial.clean_tool_output(b"/Users/bob/file"))

        with tempfile.TemporaryDirectory() as td:
            raw = Path(td) / "raw"
            raw.mkdir()
            (raw / "manifest.json").write_text(json.dumps({
                "written": "2026-12-27T00:00:00Z",
                "suite": "v030-ergonomics",
                "plan": {"backend": "codex", "model": "gpt-6.3-astra", "effort": "medium"},
                "tools": {"cli": "codex-cli", "slop_v020": "slop 0.2.0 (564099c0)", "slop_v030": "slop 0.3.0 (8abeb3ff)"},
            }), encoding="utf-8")
            for tid, grp in (("d01_order_states", "diagnostics"), ("u01_packet_queue", "owning_unions"), ("f01_repair_early_abort", "linear_newfile")):
                for ver, out_t, att_n in (("v0.2.0", 600, 2), ("v0.3.0", 300, 1)):
                    rec = {
                        "state": "done",
                        "suite": "v030-ergonomics",
                        "group": grp,
                        "kind": "repair" if grp != "owning_unions" else "from_scratch",
                        "task": tid,
                        "version": ver,
                        "slop_commit": "564099c0" if ver == "v0.2.0" else "8abeb3ff",
                        "model": "gpt-6.3-astra",
                        "backend": "codex",
                        "effort": "medium",
                        "repeat": 1,
                        "solved": True,
                        "solved_at": att_n,
                        "tokens": {"input": 1000, "cache_write": 0, "cache_read": 0, "output": out_t, "thinking": 40},
                        "repair_tokens": {"input": 0, "cache_write": 0, "cache_read": 0, "output": 250 if att_n > 1 else 0, "thinking": 0},
                        "tool_call_count": 0,
                        "attempts": [{
                            "number": i + 1,
                            "reply": "```slop\nfn main()->Unit = ()\n```",
                            "tokens": {"input": 500, "cache_write": 0, "cache_read": 0, "output": out_t // att_n, "thinking": 20},
                            "model_used": "gpt-6.3-astra",
                            "tool_calls": [],
                            "wall_seconds": 5.0,
                            "check": {"accepted": i + 1 == att_n, "stage": "done" if i + 1 == att_n else "build", "kind": "", "feedback": "ok"},
                        } for i in range(att_n)],
                    }
                    (raw / f"{tid}--{ver}--gpt-6.3-astra--1.json").write_text(json.dumps(rec), encoding="utf-8")
            out_xz = Path(td) / "v030.jsonl.xz"
            header, rows = report.pack_v030(raw, out_xz)
            self.assertEqual(len(rows), 6)
            summary = report.summarize_v030(rows)
            self.assertAlmostEqual(summary["all"]["v030_vs_v020_ratio"][0], 0.5, places=2)
            self.assertIn("Diagnostics & repair", report.format_v030_markdown(summary, "gpt-6.3-astra"))
            self.assertTrue(report.draw_v030_svg(header, rows).startswith("<svg "))


class SavedMultiVendorResultsTests(unittest.TestCase):
    maxDiff = None

    def test_saved_results_are_complete_private_and_reproducible(self):
        self.assertTrue(ARM_A_SAVED.is_file(), f"missing {ARM_A_SAVED}")
        self.assertTrue(ARM_B_SAVED.is_file(), f"missing {ARM_B_SAVED}")

        header_a, rows_a = report.load_arm_a(ARM_A_SAVED)
        self.assertEqual(len(rows_a), 268)
        self.assertEqual(header_a["conversations"], 268)
        self.assertEqual(sum(r["arm"] == "program" for r in rows_a), 112)
        self.assertEqual(sum(r["arm"] == "reading" for r in rows_a), 120)
        self.assertEqual(sum(r["arm"] == "verified" for r in rows_a), 36)
        self.assertEqual(sum(r["tool_call_count"] for r in rows_a), 0)
        for row in rows_a:
            for att in row["attempts"]:
                self.assertEqual(att["tool_call_count"], 0)
                self.assertTrue(att["model_used"].startswith("gpt-6.3-astra"), att["model_used"])

        data_b = json.loads(ARM_B_SAVED.read_text(encoding="utf-8"))
        self.assertEqual(len(data_b["trials"]), 24)
        self.assertEqual(sum(r["language"] == "slop" for r in data_b["trials"]), 12)
        self.assertEqual(sum(r["language"] == "bend" for r in data_b["trials"]), 12)

        # Verify README tables match computed summaries exactly.
        readme = (HERE / "README.md").read_text(encoding="utf-8")
        arm_a_md = report.format_arm_a_markdown(report.summarize_arm_a(rows_a)).strip()
        arm_b_md = report.format_arm_b_markdown(report.summarize_arm_b(data_b), data_b["frozen"]["model"]).strip()
        self.assertIn(arm_a_md, readme)
        self.assertIn(arm_b_md, readme)

        # Verify the saved cold-start blind-trial graphic is reproducible and valid.
        svg_path = report.GRAPHIC
        png_path = svg_path.with_suffix(".png")
        self.assertTrue(svg_path.is_file(), f"missing {svg_path}")
        self.assertTrue(png_path.is_file(), f"missing {png_path}")
        self.assertEqual(svg_path.read_text(encoding="utf-8"), report.draw_svg(header_a, rows_a, data_b))
        self.assertTrue(png_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(PRIVATE.findall(svg_path.read_text(encoding="utf-8")), [])

        # Verify saved grok-4.7 Arm A (268 convs) and Arm B (24 trials) archives, tables, and graphic.
        self.assertTrue(GROK_ARM_A_SAVED.is_file(), f"missing {GROK_ARM_A_SAVED}")
        self.assertTrue(GROK_ARM_B_SAVED.is_file(), f"missing {GROK_ARM_B_SAVED}")
        header_ga, rows_ga = report.load_arm_a(GROK_ARM_A_SAVED)
        self.assertEqual(len(rows_ga), 268)
        self.assertEqual(header_ga["conversations"], 268)
        self.assertEqual(sum(r["arm"] == "program" for r in rows_ga), 112)
        self.assertEqual(sum(r["arm"] == "reading" for r in rows_ga), 120)
        self.assertEqual(sum(r["arm"] == "verified" for r in rows_ga), 36)
        for row in rows_ga:
            for att in row["attempts"]:
                self.assertEqual(att["model_used"], "grok-4.7")

        data_gb = json.loads(GROK_ARM_B_SAVED.read_text(encoding="utf-8"))
        self.assertEqual(len(data_gb["trials"]), 24)
        self.assertEqual(sum(r["language"] == "slop" for r in data_gb["trials"]), 12)
        self.assertEqual(sum(r["language"] == "bend" for r in data_gb["trials"]), 12)
        self.assertEqual(sum(bool(r["invalid"]) for r in data_gb["trials"]), 0)
        self.assertEqual(sum(len(r["audit"]) for r in data_gb["trials"]), 0)

        grok_a_md = report.format_arm_a_markdown(report.summarize_arm_a(rows_ga)).strip()
        grok_b_md = report.format_arm_b_markdown(report.summarize_arm_b(data_gb), data_gb["frozen"]["model"]).strip()
        self.assertIn(grok_a_md, readme)
        self.assertIn(grok_b_md, readme)

        grok_svg = GROK_GRAPHIC
        grok_png = grok_svg.with_suffix(".png")
        self.assertTrue(grok_svg.is_file(), f"missing {grok_svg}")
        self.assertTrue(grok_png.is_file(), f"missing {grok_png}")
        self.assertEqual(grok_svg.read_text(encoding="utf-8"), report.draw_svg(header_ga, rows_ga, data_gb))
        self.assertTrue(grok_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(PRIVATE.findall(grok_svg.read_text(encoding="utf-8")), [])

        # Verify the saved separate v0.3.0 vs v0.2.0 ergonomics trial archive, table, and graphic.
        self.assertTrue(V030_SAVED.is_file(), f"missing {V030_SAVED}")
        header_v, rows_v = report.load_v030(V030_SAVED)
        self.assertEqual(len(rows_v), 56)
        self.assertEqual(header_v["conversations"], 56)
        self.assertEqual(sum(r["tool_call_count"] for r in rows_v), 0)
        for row in rows_v:
            for att in row["attempts"]:
                self.assertEqual(att["tool_call_count"], 0)
                self.assertTrue(att["model_used"].startswith("gpt-6.3-astra"), att["model_used"])
        v030_md = report.format_v030_markdown(report.summarize_v030(rows_v), header_v["manifest"]["plan"]["model"])
        v030_table = "\n".join(line for line in v030_md.splitlines() if line.startswith("|"))
        self.assertIn(v030_table, readme)

        v030_svg = report.V030_GRAPHIC
        v030_png = v030_svg.with_suffix(".png")
        self.assertTrue(v030_svg.is_file(), f"missing {v030_svg}")
        self.assertTrue(v030_png.is_file(), f"missing {v030_png}")
        self.assertEqual(v030_svg.read_text(encoding="utf-8"), report.draw_v030_svg(header_v, rows_v))
        self.assertTrue(v030_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(PRIVATE.findall(v030_svg.read_text(encoding="utf-8")), [])

        # Verify zero private paths, emails, or raw UUIDs across all multivendor files and archives.
        blobs = {
            "results/arm_a_gpt-6.3-astra.jsonl.xz": json.dumps({"header": header_a, "rows": rows_a}),
            "results/arm_b_gpt-6.3-astra.json": ARM_B_SAVED.read_text(encoding="utf-8"),
            "results/arm_a_grok-4.7.jsonl.xz": json.dumps({"header": header_ga, "rows": rows_ga}),
            "results/arm_b_grok-4.7.json": GROK_ARM_B_SAVED.read_text(encoding="utf-8"),
            "results/v030_ergonomics_gpt-6.3-astra.jsonl.xz": json.dumps({"header": header_v, "rows": rows_v}),
        }
        for path in HERE.rglob("*"):
            if path.is_file() and path.suffix not in (".xz", ".pyc") and "__pycache__" not in path.parts:
                blobs[str(path.relative_to(HERE))] = path.read_text(encoding="utf-8")
        leaked = {name: found for name, text in blobs.items() if (found := PRIVATE.findall(text))}
        self.assertEqual(leaked, {})


if __name__ == "__main__":
    unittest.main()
