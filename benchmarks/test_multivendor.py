"""Tests for the multi-vendor cold-start blind trial runner and saved results."""

import json
from pathlib import Path
import re
import tempfile
import unittest

from benchmarks.trials.multivendor import arm_a, arm_b, backends, report

HERE = Path(__file__).resolve().parent / "trials/multivendor"
RESULTS = HERE / "results"
ARM_A_SAVED = RESULTS / "arm_a_gpt-6.3-astra.jsonl.xz"
ARM_B_SAVED = RESULTS / "arm_b_gpt-6.3-astra.json"
PRIVATE = re.compile(
    r"(?<![\w.+-])[\w.+-]+@[\w-]+\.\w{2,}|/home/\w|/Users/\w|"
    r"\b(?:req|msg|org|user|sess)_[0-9A-Za-z]{16,}|"
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
)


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

        # Verify zero private paths, emails, or raw UUIDs across all multivendor files and archives.
        blobs = {
            "results/arm_a_gpt-6.3-astra.jsonl.xz": json.dumps({"header": header_a, "rows": rows_a}),
            "results/arm_b_gpt-6.3-astra.json": ARM_B_SAVED.read_text(encoding="utf-8"),
        }
        for path in HERE.rglob("*"):
            if path.is_file() and path.suffix not in (".xz", ".pyc") and "__pycache__" not in path.parts:
                blobs[str(path.relative_to(HERE))] = path.read_text(encoding="utf-8")
        leaked = {name: found for name, text in blobs.items() if (found := PRIVATE.findall(text))}
        self.assertEqual(leaked, {})


if __name__ == "__main__":
    unittest.main()
