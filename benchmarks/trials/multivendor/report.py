#!/usr/bin/env python3
"""Pack raw multi-vendor trial results (scrubbing private fields) and compute summary tables.

Uses the exact same bootstrap resampling (`DRAWS=10000`, `seed=1`) and exact
95% bound for 0%/100% rates as `benchmarks/trials/runner/report.py`, keeping
Arm A (`benchmarks/trials/`), Arm B (`benchmarks/bend/trials/`), and the
earlier Claude baseline rounds strictly separate.
"""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import lzma
from math import log
from pathlib import Path
import random
import re
import subprocess
import sys
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
GRAPHIC = ROOT / "assets/trials-multivendor.svg"
V030_GRAPHIC = ROOT / "assets/trials-multivendor-v030.svg"
DRAWS = 10000

INK, SOFT, GRID, SURFACE = "#191919", "#666666", "#e4e4e4", "#ffffff"
COLORS = {
    "slop": "#257de0",
    "rust": "#f47230",
    "go": "#f2a600",
    "python": "#00b894",
    "bend": "#c2478f",
    "v0.2.0": "#64748b",
    "v0.3.0": "#257de0",
}
V030_GROUPS = ("diagnostics", "owning_unions", "linear_newfile")
V030_GROUP_LABEL = {
    "diagnostics": "Diagnostics & repair",
    "owning_unions": "Owning tagged unions",
    "linear_newfile": "Linear NewFile",
    "all": "All 14 tasks combined",
}
V030_GROUP_SUB = {
    "diagnostics": "6 repair tasks (missing cases, signatures, moved owners)",
    "owning_unions": "4 from-scratch tasks (owned payloads in unions vs structs)",
    "linear_newfile": "4 tasks (2 lifecycle repairs + 2 staged-file programs)",
    "all": "14 paired tasks × 2 repeats = 28 conversations per version",
}
FONT = "Inter, 'Helvetica Neue', Arial, 'Liberation Sans', sans-serif"

LANGUAGE_LABEL = {
    "slop": "Slop",
    "rust": "Rust",
    "go": "Go",
    "python": "Python",
    "verus": "Verus",
    "dafny": "Dafny",
    "bend": "Bend",
}
VENDOR_LABEL = {
    "codex": "OpenAI Codex",
    "grok": "xAI Grok",
    "agy": "Antigravity",
}
ARM_ORDER = {
    "verified": ("slop", "verus", "dafny"),
    "program": ("slop", "rust", "go", "python"),
    "reading": ("slop", "rust", "go", "python"),
}
PRIVATE_RE = re.compile(
    r"(?<![\w.+-])[\w.+-]+@[\w-]+\.\w{2,}|/home/\w|/Users/\w|"
    r"\b(?:req|msg|org|user|sess)_[0-9A-Za-z]{16,}|"
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
)


def mean(values):
    values = list(values)
    return sum(values) / len(values) if values else float("nan")


def surprise(count):
    return 1 - 0.025 ** (1 / count)


def interval(items, figure, seed=1):
    if len(items) < 2:
        return None
    rng, found = random.Random(seed), []
    for _ in range(DRAWS):
        val = figure(rng.choices(items, k=len(items)))
        if val is not None:
            found.append(val)
    if len(found) < DRAWS * 0.975:
        return None
    found.sort()
    return found[int(len(found) * 0.025)], found[min(len(found) - 1, int(len(found) * 0.975))]


def rate_interval(items, key):
    values = {t[key] for t in items}
    if len(items) > 1 and values in ({0}, {1}):
        return (0.0, surprise(len(items))) if values == {0} else (1 - surprise(len(items)), 1.0)
    return interval(items, lambda chosen: mean(t[key] for t in chosen))


def pct(val, span=None):
    base = f"{100 * val:.0f}%"
    return base if span is None else f"{base} [{100 * span[0]:.0f}, {100 * span[1]:.0f}]"


def num(val, span=None):
    if val is None:
        return "none"
    return f"{val:,.0f}" if span is None else f"{val:,.0f} [{span[0]:,.0f}, {span[1]:,.0f}]"


def scrub_text(text):
    """Remove any accidental host path while preserving program output."""
    text = re.sub(r"/home/[^/\s'\"]+", "/path", text)
    text = re.sub(r"/Users/[^/\s'\"]+", "/path", text)
    return text


def pack_arm_a(raw_dir, out_xz):
    """Pack Arm A conversation JSONs into a clean, privacy-safe `.jsonl.xz` archive."""
    raw_dir = Path(raw_dir)
    manifest = json.loads((raw_dir / "manifest.json").read_text(encoding="utf-8"))
    rows = []
    for path in sorted(raw_dir.glob("*--*.json")):
        row = json.loads(path.read_text(encoding="utf-8"))
        if row.get("state") != "done":
            continue
        clean_attempts = []
        for att in row["attempts"]:
            clean_attempts.append({
                "number": att["number"],
                "reply": scrub_text(att["reply"]),
                "tokens": att["tokens"],
                "model_used": att.get("model_used", row["model"]),
                "tool_call_count": len(att.get("tool_calls") or []),
                "wall_seconds": att.get("wall_seconds", 0.0),
                "check": {
                    k: scrub_text(v) if isinstance(v, str) else v
                    for k, v in att["check"].items()
                },
            })
        rows.append({
            "arm": row["arm"],
            "task": row["task"],
            "language": row["language"],
            "model": row["model"],
            "backend": row.get("backend", "codex"),
            "effort": row["effort"],
            "repeat": row["repeat"],
            "solved": row["solved"],
            "solved_at": row["solved_at"],
            "tokens": row["tokens"],
            "tool_call_count": row.get("tool_call_count", 0),
            "attempts": clean_attempts,
        })
    header = {
        "format": "slop-multivendor-arm-a-v1",
        "manifest": manifest,
        "conversations": len(rows),
    }
    lines = [json.dumps(header, ensure_ascii=False)] + [json.dumps(r, ensure_ascii=False) for r in rows]
    payload = ("\n".join(lines) + "\n").encode("utf-8")
    out_xz = Path(out_xz)
    out_xz.parent.mkdir(parents=True, exist_ok=True)
    out_xz.write_bytes(lzma.compress(payload, preset=9))
    return header, rows


def load_arm_a(path_xz):
    lines = lzma.decompress(Path(path_xz).read_bytes()).decode("utf-8").splitlines()
    header = json.loads(lines[0])
    rows = [json.loads(line) for line in lines[1:]]
    return header, rows


def summarize_arm_a(rows):
    """Compute per-(arm, model, language) solve rates, token counts, and paired ratios."""
    grouped = defaultdict(lambda: defaultdict(list))
    for row in rows:
        grouped[(row["arm"], row["model"])][row["language"]].append(row)

    result = {}
    for (arm, model), by_lang in sorted(grouped.items()):
        per_lang = {}
        task_stats = {}
        for lang in ARM_ORDER[arm]:
            if lang not in by_lang:
                continue
            by_task = defaultdict(list)
            for row in by_lang[lang]:
                by_task[row["task"]].append(row)
            tmap = {}
            for task, group in by_task.items():
                tmap[task] = {
                    "first": mean(r["solved_at"] == 1 for r in group),
                    "solved": mean(r["solved"] for r in group),
                    "output": mean(r["tokens"]["output"] for r in group),
                    "thinking": mean(r["tokens"].get("thinking", 0) for r in group),
                    "attempts": mean(len(r["attempts"]) for r in group),
                    "output_if_solved": mean(r["tokens"]["output"] for r in group if r["solved"]),
                }
            task_stats[lang] = tmap
            tasks = list(tmap.values())
            first_v = mean(t["first"] for t in tasks)
            solved_v = mean(t["solved"] for t in tasks)
            output_v = mean(t["output"] for t in tasks)
            think_v = mean(t["thinking"] for t in tasks)
            per_lang[lang] = {
                "tasks": len(tasks),
                "conversations": len(by_lang[lang]),
                "first": (first_v, rate_interval(tasks, "first")),
                "solved": (solved_v, rate_interval(tasks, "solved")),
                "output": (output_v, interval(tasks, lambda cs: mean(t["output"] for t in cs))),
                "thinking": (think_v, interval(tasks, lambda cs: mean(t["thinking"] for t in cs))),
                "attempts": mean(t["attempts"] for t in tasks),
                "tool_calls": sum(r.get("tool_call_count", 0) for r in by_lang[lang]),
            }

        ratios = {}
        if "slop" in task_stats:
            for lang, tmap in task_stats.items():
                if lang == "slop":
                    continue
                shared = sorted(task_stats["slop"].keys() & tmap.keys())
                pairs = [(task_stats["slop"][t], tmap[t]) for t in shared]

                def ratio_fn(chosen):
                    denom = sum(b["output"] for _, b in chosen)
                    return sum(a["output"] for a, _ in chosen) / denom if denom else None

                ratios[lang] = (ratio_fn(pairs), interval(pairs, ratio_fn))
        result[(arm, model)] = {"languages": per_lang, "ratios": ratios}
    return result


def summarize_arm_b(payload):
    """Compute Arm B (Slop vs Bend) summary per model and language."""
    trials = payload["trials"]
    by_lang = defaultdict(list)
    for row in trials:
        if not row.get("invalid"):
            by_lang[row["language"]].append(row)
    out = {}
    for lang in ("slop", "bend"):
        rows = by_lang.get(lang, [])
        if not rows:
            continue
        accepted = [r for r in rows if r["accepted"]]
        unaccepted = [r for r in rows if not r["accepted"]]
        out[lang] = {
            "trials": len(rows),
            "accepted": len(accepted),
            "first_run_passed": sum(r["first_run_passed"] for r in rows),
            "mean_gate_runs": mean(r["gate_runs"] for r in rows),
            "total_output_tokens": sum(r["output_tokens"] for r in rows),
            "mean_output_tokens": mean(r["output_tokens"] for r in rows),
            "mean_accepted_output_tokens": mean(r["output_tokens"] for r in accepted) if accepted else None,
            "mean_unaccepted_output_tokens": mean(r["output_tokens"] for r in unaccepted) if unaccepted else None,
            "mean_thinking_tokens": mean(r.get("thinking_tokens", 0) for r in rows),
        }
    # Paired task-level token ratio (Slop / Bend) over all tasks
    by_task = defaultdict(lambda: defaultdict(list))
    for row in trials:
        if not row.get("invalid"):
            by_task[row["task"]][row["language"]].append(row["output_tokens"])
    shared = sorted(t for t, m in by_task.items() if "slop" in m and "bend" in m)
    pairs = [(mean(by_task[t]["slop"]), mean(by_task[t]["bend"])) for t in shared]

    def ratio_fn(chosen):
        denom = sum(b for _, b in chosen)
        return sum(a for a, _ in chosen) / denom if denom else None

    out["slop_vs_bend_ratio"] = (ratio_fn(pairs), interval(pairs, ratio_fn)) if pairs else (None, None)
    return out


def format_arm_a_markdown(summary):
    blocks = []
    for (arm, model), data in summary.items():
        blocks.append(f"### Arm A — {arm.capitalize()} (`{model}`)\n")
        if arm == "reading":
            header = "| Language | Tasks | Solved | Output tokens | Thinking tokens | Slop against it |"
            sep = "| --- | ---: | --- | --- | ---: | --- |"
        else:
            header = "| Language | Tasks | Solved at first attempt | Solved within five | Output tokens | Thinking tokens | Slop against it |"
            sep = "| --- | ---: | --- | --- | --- | ---: | --- |"
        rows = [header, sep]
        for lang, row in data["languages"].items():
            label = f"**{LANGUAGE_LABEL[lang]}**" if lang == "slop" else LANGUAGE_LABEL[lang]
            ratio_cell = ""
            if lang != "slop" and lang in data["ratios"]:
                rv, rspan = data["ratios"][lang]
                ratio_cell = f"{rv:.2f} [{rspan[0]:.2f}, {rspan[1]:.2f}]" if rv and rspan else (f"{rv:.2f}" if rv else "none")
            if arm == "reading":
                rows.append(
                    f"| {label} | {row['tasks']} | {pct(*row['solved'])} | {num(*row['output'])} | "
                    f"{num(row['thinking'][0])} | {ratio_cell} |"
                )
            else:
                rows.append(
                    f"| {label} | {row['tasks']} | {pct(*row['first'])} | {pct(*row['solved'])} | "
                    f"{num(*row['output'])} | {num(row['thinking'][0])} | {ratio_cell} |"
                )
        blocks.append("\n".join(rows))
    return "\n\n".join(blocks) + "\n"


def format_arm_b_markdown(summary, model):
    lines = [
        f"### Arm B — Slop vs Bend (`{model}`)\n",
        "| Language | Accepted | First gate passed | Mean gate runs | Mean output tokens (all) | Mean output tokens (accepted) | Mean output tokens (unaccepted) |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for lang in ("slop", "bend"):
        if lang not in summary:
            continue
        r = summary[lang]
        label = f"**{LANGUAGE_LABEL[lang]}**" if lang == "slop" else LANGUAGE_LABEL[lang]
        lines.append(
            f"| {label} | {r['accepted']}/{r['trials']} | {r['first_run_passed']}/{r['trials']} | "
            f"{r['mean_gate_runs']:.1f} | {num(r['mean_output_tokens'])} | "
            f"{num(r['mean_accepted_output_tokens'])} | {num(r['mean_unaccepted_output_tokens'])} |"
        )
    rv, rspan = summary["slop_vs_bend_ratio"]
    if rv is not None:
        span_txt = f" [{rspan[0]:.2f}, {rspan[1]:.2f}]" if rspan else ""
        lines.append(f"\nTask-paired Slop / Bend output-token ratio: **{rv:.2f}**{span_txt}.")
    return "\n".join(lines) + "\n"


def scrub_arm_b(raw_json, out_json):
    data = json.loads(Path(raw_json).read_text(encoding="utf-8"))
    for row in data.get("trials", []):
        row["said"] = scrub_text(row.get("said", ""))
        row["reason"] = scrub_text(row.get("reason", ""))
        for entry in row.get("gate_log", []):
            entry["message"] = scrub_text(entry.get("message", ""))
    for row in data.get("known", []):
        row["said"] = scrub_text(row.get("said", ""))
    out_json = Path(out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return data


def _svg_text(x, y, content, size=18, color=INK, anchor="start", weight=400):
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" '
        f'text-anchor="{anchor}" font-weight="{weight}">{escape(content)}</text>'
    )


def _svg_bar(x, y, width, height, color):
    if width <= 0:
        return ""
    r = min(4.0, width / 2.0, height / 2.0)
    return (
        f'<path d="M{x:.1f} {y:.1f}h{width - r:.1f}q{r:.1f} 0 {r:.1f} {r:.1f}'
        f'v{height - 2 * r:.1f}q0 {r:.1f} {-r:.1f} {r:.1f}h{r - width:.1f}z" fill="{color}"/>'
    )


def _svg_whisker(x_low, x_high, y):
    cap = 5.0
    path = (
        f"M{x_low:.1f} {y:.1f}H{x_high:.1f}"
        f"M{x_low:.1f} {y - cap:.1f}V{y + cap:.1f}"
        f"M{x_high:.1f} {y - cap:.1f}V{y + cap:.1f}"
    )
    return (
        f'<path d="{path}" stroke="{SURFACE}" stroke-width="4" stroke-linecap="round"/>'
        f'<path d="{path}" stroke="{INK}" stroke-width="1.8" stroke-linecap="round"/>'
    )


def _svg_swarm(places, gap):
    done = []
    for x in places:
        tries = (sign * step * gap for step in range(9) for sign in (1, -1))
        done.append((x, next(y for y in tries if all((x - a) ** 2 + (y - b) ** 2 >= gap ** 2 for a, b in done))))
    return [y for _, y in done]


def _extract_version(raw, pattern):
    match = re.search(pattern, raw or "")
    return match.group(1) if match else (raw or "unknown")


def draw_svg(header_a, rows_a, data_b):
    """Draw a self-contained SVG summarizing ONLY these cold-start blind trials.

    Arm A (Program, Reading, Verified Slop-only) and Arm B (Slop vs Bend) each
    keep their own band and independent axis, strictly separate from whole-source,
    language-only, editing, and earlier Claude baseline figures.
    """
    width, height = 1520, 1204
    summary_a = summarize_arm_a(rows_a)
    summary_b = summarize_arm_b(data_b)
    plan = header_a["manifest"]["plan"]
    tools = header_a["manifest"]["tools"]
    frozen_b = data_b["frozen"]
    model = plan["model"]
    effort = plan["effort"]
    backend_name = plan.get("backend", "codex")
    vendor_title = VENDOR_LABEL.get(backend_name, backend_name)

    slop_short = (tools.get("slop_commit") or frozen_b.get("slop", ""))[:8]
    rust_ver = _extract_version(tools.get("rustc", ""), r"rustc\s+([0-9.]+)")
    go_ver = _extract_version(tools.get("go", ""), r"go([0-9.]+)")
    py_ver = _extract_version(tools.get("python", ""), r"Python\s+([0-9.]+)")
    bend_ver = _extract_version(frozen_b.get("bend", ""), r"bend\s+([0-9.]+)")

    shapes = [
        _svg_text(60, 64, f"Cold-start blind trials with {vendor_title} {model}", 34, weight=700),
        _svg_text(
            60,
            98,
            f"{effort.capitalize()} effort, isolated sandbox, Slop v0.2.0. Cold-start blind trials only — "
            "separate from whole-source, language-only, editing, and earlier Claude counts.",
            18,
            SOFT,
        ),
    ]

    def band_rule(y):
        shapes.append(f'<path d="M60 {y:.1f}H{width - 60}" stroke="{GRID}"/>')

    def draw_arm_a_band(arm, y_rule, y_title, left_title, left_sub, right_title, right_sub, extra_notes=None):
        band_rule(y_rule)
        data = summary_a[(arm, model)]
        langs = list(data["languages"].keys())
        show_ratio = len(langs) > 1
        step, thick = 40, 24
        top = y_title + 48

        # Left panel: solve rates
        shapes.append(_svg_text(60, y_title, left_title, 23, weight=600))
        shapes.append(_svg_text(60, y_title + 26, left_sub, 16, SOFT))
        left_x, left_room = 148, 280
        shapes.append(f'<path d="M{left_x - 0.5} {top - 4}v{len(langs) * step}" stroke="{GRID}"/>')
        for i, lang in enumerate(langs):
            row = data["languages"][lang]
            mid = top + step * i + thick / 2.0
            first_rate = row["first"][0]
            solved_rate = row["solved"][0]
            total_tasks = row["tasks"]
            first_n = round(first_rate * total_tasks)
            solved_n = round(solved_rate * total_tasks)
            w_first = left_room * first_rate
            w_extra = left_room * max(0.0, solved_rate - first_rate)
            shapes.append(_svg_text(left_x - 12, mid + 6, LANGUAGE_LABEL[lang], 18, anchor="end", weight=600 if lang == "slop" else 400))
            if w_first > 0:
                shapes.append(_svg_bar(left_x, mid - thick / 2.0, w_first, thick, COLORS[lang]))
            if w_extra > 0.5:
                shapes.append(
                    f'<g opacity="0.32">{_svg_bar(left_x + w_first + 1.5, mid - thick / 2.0, max(1.0, w_extra - 1.5), thick, COLORS[lang])}</g>'
                )
            if arm == "reading":
                label = f"{100 * solved_rate:.0f}% ({solved_n}/{total_tasks})"
            elif solved_n > first_n:
                label = f"{100 * first_rate:.0f}% ({first_n}/{total_tasks}) · {100 * solved_rate:.0f}% ≤5"
            else:
                label = f"{100 * first_rate:.0f}% ({first_n}/{total_tasks})"
            shapes.append(_svg_text(left_x + left_room + 14, mid + 6, label, 17))

        # Right panel: output tokens + 95% bootstrap interval + Slop/lang ratio
        shapes.append(_svg_text(720, y_title, right_title, 23, weight=600))
        shapes.append(_svg_text(720, y_title + 26, right_sub, 16, SOFT))
        if show_ratio:
            shapes.append(_svg_text(1460, top - 10, "Slop ÷ lang", 15, SOFT, anchor="end"))
        right_x = 808
        max_val = max(
            (row["output"][1][1] if row["output"][1] else row["output"][0])
            for row in data["languages"].values()
        )
        right_room = 340 if max_val < 10000 else 300
        tok_font = 17 if max_val < 10000 else 15
        scale = right_room / max_val if max_val > 0 else 1.0
        shapes.append(f'<path d="M{right_x - 0.5} {top - 4}v{len(langs) * step}" stroke="{GRID}"/>')
        for i, lang in enumerate(langs):
            row = data["languages"][lang]
            mid = top + step * i + thick / 2.0
            mean_val, span = row["output"]
            shapes.append(_svg_text(right_x - 12, mid + 6, LANGUAGE_LABEL[lang], 18, anchor="end", weight=600 if lang == "slop" else 400))
            shapes.append(_svg_bar(right_x, mid - thick / 2.0, mean_val * scale, thick, COLORS[lang]))
            if span is not None:
                shapes.append(_svg_whisker(right_x + span[0] * scale, right_x + span[1] * scale, mid))
            shapes.append(_svg_text(right_x + right_room + 18, mid + 6, num(mean_val, span), tok_font))
            if show_ratio and lang != "slop" and lang in data["ratios"]:
                rv, _ = data["ratios"][lang]
                if rv is not None:
                    shapes.append(_svg_text(1460, mid + 6, f"{rv:.2f}x", 17, SOFT, anchor="end", weight=500))

        if extra_notes:
            note_y = top + len(langs) * step + 18
            left_note, right_note = extra_notes
            shapes.append(_svg_text(60, note_y, left_note, 15, SOFT))
            shapes.append(_svg_text(720, note_y, right_note, 15, SOFT))

    prog_tools = sum(r["tool_calls"] for r in summary_a[("program", model)]["languages"].values())
    read_tools = sum(r["tool_calls"] for r in summary_a[("reading", model)]["languages"].values())
    prog_sub = (
        "28 tasks, 0 tools, up to 5 attempts (pale = solved on retries)"
        if prog_tools == 0
        else "28 tasks, local tools off (see footer), up to 5 attempts (pale = retries)"
    )
    read_sub = (
        "30 tasks, 0 tools, single attempt"
        if read_tools == 0
        else "30 tasks, local tools off (see footer), single attempt"
    )

    # Band 1: Arm A Program
    draw_arm_a_band(
        "program",
        132,
        168,
        "Arm A — Program: solve rate",
        prog_sub,
        "Arm A — Program: output tokens",
        "Mean per task (with thinking and retries); whisker = 95% CI",
    )

    # Band 2: Arm A Reading
    draw_arm_a_band(
        "reading",
        396,
        432,
        "Arm A — Reading: solve rate",
        read_sub,
        "Arm A — Reading: output tokens",
        "Mean per task (with thinking); whisker = 95% CI",
    )

    # Band 3: Arm A Verified (Slop only)
    ver = summary_a[("verified", model)]["languages"]["slop"]
    ver_first_span = ver["first"][1]
    ver_solved_span = ver["solved"][1]
    ver_first_ci = f"[{100 * ver_first_span[0]:.0f}, {100 * ver_first_span[1]:.0f}]" if ver_first_span else ""
    ver_solved_ci = f"[{100 * ver_solved_span[0]:.0f}, {100 * ver_solved_span[1]:.0f}]" if ver_solved_span else ""
    draw_arm_a_band(
        "verified",
        660,
        696,
        "Arm A — Verified (Slop only): solve rate",
        f"{ver['tasks']} tasks, {ver['tool_calls']} tools, up to 5 attempts. Verus and Dafny not installed locally.",
        "Arm A — Verified (Slop only): output tokens",
        "Mean per task (with thinking and retries); whisker = 95% CI",
        extra_notes=(
            f"95% CI: {ver_first_ci} first attempt, {ver_solved_ci} within five. No Verus or Dafny claim.",
            f"{ver['thinking'][0]:,.0f} mean thinking tokens (included in output). {ver['tool_calls']} tool calls.",
        ),
    )

    # Band 4: Arm B Slop vs Bend (left = first-gate + accepted bars, right = log-scale trial dot plot)
    band_rule(840)
    shapes.append(_svg_text(60, 876, "Arm B — Slop vs Bend: gate pass rate", 23, weight=600))
    shapes.append(_svg_text(60, 902, "6 tasks × 2 tries with shell tools and external gate (pale = retries)", 16, SOFT))
    shapes.append(_svg_text(720, 876, "Arm B — Slop vs Bend: output tokens per trial", 23, weight=600))
    shapes.append(_svg_text(720, 902, "24 blind trials (each dot = 1 trial, with thinking); logarithmic scale", 16, SOFT))

    b_left_x, b_left_room, b_thick = 148, 250, 24
    b_rows_y = {"slop": 964.0, "bend": 1044.0}
    shapes.append(f'<path d="M{b_left_x - 0.5} 934v140" stroke="{GRID}"/>')
    valid_b = [r for r in data_b["trials"] if not r.get("invalid")]
    for lang in ("slop", "bend"):
        row = summary_b[lang]
        mid = b_rows_y[lang]
        trials_lang = [r["output_tokens"] for r in valid_b if r["language"] == lang]
        w_first = b_left_room * (row["first_run_passed"] / row["trials"])
        w_extra = b_left_room * ((row["accepted"] - row["first_run_passed"]) / row["trials"])
        shapes.append(_svg_text(b_left_x - 12, mid + 6, LANGUAGE_LABEL[lang], 18, anchor="end", weight=600 if lang == "slop" else 400))
        if w_first > 0:
            shapes.append(_svg_bar(b_left_x, mid - b_thick / 2.0, w_first, b_thick, COLORS[lang]))
        if w_extra > 0.5:
            shapes.append(
                f'<g opacity="0.32">{_svg_bar(b_left_x + w_first + 1.5, mid - b_thick / 2.0, max(1.0, w_extra - 1.5), b_thick, COLORS[lang])}</g>'
            )
        shapes.append(
            _svg_text(
                b_left_x + b_left_room + 14,
                mid - 1,
                f"{row['first_run_passed']}/{row['trials']} first · {row['accepted']}/{row['trials']} accepted",
                17,
            )
        )
        shapes.append(
            _svg_text(
                b_left_x + b_left_room + 14,
                mid + 20,
                f"{row['mean_gate_runs']:.1f} mean gate runs · {min(trials_lang):,}–{max(trials_lang):,} tokens",
                15,
                SOFT,
            )
        )

    rv, rspan = summary_b["slop_vs_bend_ratio"]
    ratio_str = f"{rv:.2f} [{rspan[0]:.2f}, {rspan[1]:.2f}]" if rv is not None and rspan else f"{rv:.2f}"
    shapes.append(_svg_text(60, 1106, f"Task-paired Slop ÷ Bend output-token ratio: {ratio_str}", 17, INK, weight=600))

    # Arm B dot plot (log scale)
    plot_left, plot_right = 808.0, 1446.0
    all_b_tokens = [r["output_tokens"] for r in valid_b]
    low = min(140.0, min(all_b_tokens) * 0.8) if max(all_b_tokens) <= 6000 else min(all_b_tokens) * 0.8
    high = max(2800.0, max(all_b_tokens) * 1.25)

    def place_log(val):
        return plot_left + (plot_right - plot_left) * log(val / low) / log(high / low)

    tick_candidates = (
        (150, 200, 300, 500, 1000, 2000, 3000, 5000)
        if high <= 6000
        else (1000, 2000, 5000, 10000, 20000, 50000, 100000, 200000)
    )
    ticks = [t for t in tick_candidates if low <= t <= high]
    for tick in ticks:
        tx = place_log(tick)
        shapes.append(f'<path d="M{tx:.1f} 930V1082" stroke="{GRID}"/>')
        shapes.append(_svg_text(tx, 1102, f"{tick:,}", 15, SOFT, anchor="middle"))

    for lang in ("slop", "bend"):
        cy = b_rows_y[lang]
        mine = sorted((r for r in valid_b if r["language"] == lang), key=lambda r: r["output_tokens"])
        xs = [place_log(r["output_tokens"]) for r in mine]
        offsets = _svg_swarm(xs, 12.0)
        shapes.append(_svg_text(plot_left - 12, cy + 6, LANGUAGE_LABEL[lang], 18, anchor="end", weight=600 if lang == "slop" else 400))
        for r, x, dy in zip(mine, xs, offsets):
            fill, stroke = (COLORS[lang], SURFACE) if r["accepted"] else (SURFACE, COLORS[lang])
            shapes.append(f'<circle cx="{x:.1f}" cy="{cy + dy:.1f}" r="5.5" fill="{fill}" stroke="{stroke}" stroke-width="2"/>')
        mean_tok = summary_b[lang]["mean_output_tokens"]
        mx = place_log(mean_tok)
        shapes.append(f'<path d="M{mx:.1f} {cy - 26:.1f}V{cy + 26:.1f}" stroke="{INK}" stroke-width="1.6"/>')
        shapes.append(_svg_text(mx, cy - 32, f"mean {mean_tok:,.0f}", 14, INK, anchor="middle", weight=500))

    # Footer
    band_rule(1128)
    total_arm_a = len(rows_a)
    total_tools_a = sum(r.get("tool_call_count", 0) for r in rows_a)
    convs_with_tools = sum(1 for r in rows_a if r.get("tool_call_count", 0) > 0)
    invalid_b = sum(bool(r.get("invalid")) for r in data_b["trials"])
    audit_b = sum(len(r.get("audit") or []) for r in data_b["trials"])
    tool_note = (
        f"{total_tools_a} tool calls"
        if total_tools_a == 0
        else f"0 local tools ({total_tools_a} server-side XSearch calls across {convs_with_tools} convs)"
    )
    shapes.append(
        _svg_text(
            60,
            1156,
            f"Output tokens include thinking and failed attempts. Arm A: {total_arm_a} conversations, {tool_note}. "
            f"Arm B: {len(data_b['trials'])} trials, {invalid_b} invalid, {audit_b} audit findings.",
            15,
            SOFT,
        )
    )
    shapes.append(
        _svg_text(
            60,
            1180,
            f"Slop v0.2.0 ({slop_short}), Rust {rust_ver}, Go {go_ver}, Python {py_ver}, Bend {bend_ver}. "
            "Bend checks proofs with an independent Lean kernel; Slop's gate trusts Z3.",
            15,
            SOFT,
        )
    )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'font-family="{FONT}" role="img" aria-label="Cold-start blind trials with {escape(model)}">\n'
        f'<rect width="{width}" height="{height}" fill="{SURFACE}"/>\n'
        + "\n".join(shapes)
        + "\n</svg>\n"
    )


def pack_v030(raw_dir, out_xz):
    """Pack raw v0.3.0 vs v0.2.0 ergonomics trial conversations into a scrubbed `.jsonl.xz` archive."""
    raw_dir = Path(raw_dir)
    manifest = json.loads((raw_dir / "manifest.json").read_text(encoding="utf-8"))
    rows = []
    for path in sorted(raw_dir.glob("*--*.json")):
        row = json.loads(path.read_text(encoding="utf-8"))
        if row.get("state") != "done":
            continue
        clean_attempts = []
        for att in row["attempts"]:
            clean_attempts.append({
                "number": att["number"],
                "reply": scrub_text(att["reply"]),
                "tokens": att["tokens"],
                "model_used": att.get("model_used", row["model"]),
                "tool_call_count": len(att.get("tool_calls") or []),
                "wall_seconds": att.get("wall_seconds", 0.0),
                "check": {
                    k: scrub_text(v) if isinstance(v, str) else v
                    for k, v in att["check"].items()
                },
            })
        rows.append({
            "suite": row.get("suite", "v030-ergonomics"),
            "group": row["group"],
            "kind": row["kind"],
            "task": row["task"],
            "version": row["version"],
            "slop_commit": row.get("slop_commit", ""),
            "model": row["model"],
            "backend": row.get("backend", "codex"),
            "effort": row["effort"],
            "repeat": row["repeat"],
            "starter_stage": row.get("starter_stage", ""),
            "starter_kind": row.get("starter_kind", ""),
            "solved": row["solved"],
            "solved_at": row["solved_at"],
            "tokens": row["tokens"],
            "repair_tokens": row.get("repair_tokens") or {
                k: sum(a["tokens"].get(k, 0) for a in clean_attempts[1:])
                for k in row["tokens"]
            },
            "tool_call_count": row.get("tool_call_count", 0),
            "attempts": clean_attempts,
        })
    header = {
        "format": "slop-multivendor-v030-v1",
        "manifest": manifest,
        "conversations": len(rows),
    }
    lines = [json.dumps(header, ensure_ascii=False)] + [json.dumps(r, ensure_ascii=False) for r in rows]
    payload = ("\n".join(lines) + "\n").encode("utf-8")
    out_xz = Path(out_xz)
    out_xz.parent.mkdir(parents=True, exist_ok=True)
    out_xz.write_bytes(lzma.compress(payload, preset=9))
    return header, rows


def load_v030(path_xz):
    return load_arm_a(path_xz)


def summarize_v030(rows):
    """Compute paired v0.2.0 vs v0.3.0 metrics per task group and overall."""
    groups_to_rows = {g: [r for r in rows if r["group"] == g] for g in V030_GROUPS}
    groups_to_rows["all"] = list(rows)
    out = {}
    for group_name, grows in groups_to_rows.items():
        if not grows:
            continue
        per_ver = {}
        task_stats = {}
        for ver in ("v0.2.0", "v0.3.0"):
            vrows = [r for r in grows if r["version"] == ver]
            if not vrows:
                continue
            by_task = defaultdict(list)
            for row in vrows:
                by_task[row["task"]].append(row)
            tmap = {}
            for task, group in by_task.items():
                tmap[task] = {
                    "first": mean(r["solved_at"] == 1 for r in group),
                    "solved": mean(r["solved"] for r in group),
                    "output": mean(r["tokens"]["output"] for r in group),
                    "repair": mean((r.get("repair_tokens") or {}).get("output", 0) for r in group),
                    "thinking": mean(r["tokens"].get("thinking", 0) for r in group),
                    "attempts": mean(len(r["attempts"]) for r in group),
                }
            task_stats[ver] = tmap
            tasks = list(tmap.values())
            per_ver[ver] = {
                "tasks": len(tasks),
                "conversations": len(vrows),
                "first": (mean(t["first"] for t in tasks), rate_interval(tasks, "first")),
                "solved": (mean(t["solved"] for t in tasks), rate_interval(tasks, "solved")),
                "output": (mean(t["output"] for t in tasks), interval(tasks, lambda cs: mean(t["output"] for t in cs))),
                "repair": (mean(t["repair"] for t in tasks), interval(tasks, lambda cs: mean(t["repair"] for t in cs))),
                "thinking": (mean(t["thinking"] for t in tasks), interval(tasks, lambda cs: mean(t["thinking"] for t in cs))),
                "attempts": mean(t["attempts"] for t in tasks),
                "first_count": sum(1 for r in vrows if r["solved_at"] == 1),
                "solved_count": sum(1 for r in vrows if r["solved"]),
                "tool_calls": sum(r.get("tool_call_count", 0) for r in vrows),
            }
        ratio = (None, None)
        if "v0.2.0" in task_stats and "v0.3.0" in task_stats:
            shared = sorted(task_stats["v0.2.0"].keys() & task_stats["v0.3.0"].keys())
            pairs = [(task_stats["v0.3.0"][t], task_stats["v0.2.0"][t]) for t in shared]

            def ratio_fn(chosen):
                denom = sum(b["output"] for _, b in chosen)
                return sum(a["output"] for a, _ in chosen) / denom if denom else None

            ratio = (ratio_fn(pairs), interval(pairs, ratio_fn))
        out[group_name] = {"versions": per_ver, "v030_vs_v020_ratio": ratio}
    return out


def format_v030_markdown(summary, model):
    """Format strictly separate Markdown tables for the v0.3.0 vs v0.2.0 ergonomics trial."""
    lines = [
        f"### Separate v0.3.0 vs v0.2.0 Diagnostic & Ergonomics Trial (`{model}`)\n",
        "| Task group | Version | Conversations | Solved at first attempt | Solved within five | Mean attempts | Output tokens | Repair tokens (att. 2–5) | Thinking tokens | v0.3.0 ÷ v0.2.0 |",
        "| --- | --- | ---: | --- | --- | ---: | --- | ---: | ---: | --- |",
    ]
    for group_name in (*V030_GROUPS, "all"):
        if group_name not in summary:
            continue
        data = summary[group_name]
        rv, rspan = data["v030_vs_v020_ratio"]
        ratio_txt = f"{rv:.2f} [{rspan[0]:.2f}, {rspan[1]:.2f}]" if rv is not None and rspan else (f"{rv:.2f}" if rv is not None else "none")
        for idx, ver in enumerate(("v0.2.0", "v0.3.0")):
            if ver not in data["versions"]:
                continue
            row = data["versions"][ver]
            glabel = f"**{V030_GROUP_LABEL[group_name]}**" if group_name == "all" else V030_GROUP_LABEL[group_name]
            vlabel = f"**{ver}**" if ver == "v0.3.0" else ver
            rcell = ratio_txt if ver == "v0.3.0" else ""
            lines.append(
                f"| {glabel if idx == 0 else ''} | {vlabel} | {row['conversations']} | "
                f"{pct(*row['first'])} ({row['first_count']}/{row['conversations']}) | "
                f"{pct(*row['solved'])} ({row['solved_count']}/{row['conversations']}) | "
                f"{row['attempts']:.2f} | {num(*row['output'])} | "
                f"{num(row['repair'][0])} | {num(row['thinking'][0])} | {rcell} |"
            )
    return "\n".join(lines) + "\n"


def draw_v030_svg(header, rows):
    """Draw a separate SVG comparing Slop v0.2.0 (564099c0) vs v0.3.0 (8abeb3ff) cold-start trials."""
    width, height = 1520, 1020
    summary = summarize_v030(rows)
    plan = header["manifest"]["plan"]
    tools = header["manifest"]["tools"]
    model = plan["model"]
    effort = plan["effort"]

    shapes = [
        _svg_text(60, 56, f"Slop v0.3.0 vs v0.2.0 diagnostic & ergonomics trials ({model})", 32, weight=700),
        _svg_text(
            60,
            92,
            f"{effort.capitalize()} effort, 0 tool calls, isolated sandbox. Separate paired trial — "
            "kept apart from frozen v0.2.0 Arm A/B, whole-source, and editing counts.",
            16,
            SOFT,
        ),
    ]

    # Legend cleanly placed on top right above the subtitle line
    lx = 1248
    shapes.append(_svg_bar(lx, 24, 18, 15, COLORS["v0.2.0"]))
    shapes.append(_svg_text(lx + 26, 37, "Slop v0.2.0 (564099c0)", 15, INK, weight=500))
    shapes.append(_svg_bar(lx, 48, 18, 15, COLORS["v0.3.0"]))
    shapes.append(_svg_text(lx + 26, 61, "Slop v0.3.0 (8abeb3ff)", 15, INK, weight=600))

    band_specs = [
        ("diagnostics", 124, 160),
        ("owning_unions", 324, 360),
        ("linear_newfile", 524, 560),
        ("all", 724, 760),
    ]

    for group_name, y_rule, y_title in band_specs:
        if group_name not in summary:
            continue
        shapes.append(f'<path d="M60 {y_rule:.1f}H{width - 60}" stroke="{GRID}"/>')
        data = summary[group_name]
        versions = [v for v in ("v0.2.0", "v0.3.0") if v in data["versions"]]
        step, thick = 42, 24
        top = y_title + 48

        # Left panel: solve rates (solid = first attempt, pale = within 5)
        shapes.append(_svg_text(60, y_title, f"{V030_GROUP_LABEL[group_name]} — solve rate", 22, weight=600))
        shapes.append(_svg_text(60, y_title + 25, V030_GROUP_SUB[group_name], 15, SOFT))
        left_x, left_room = 148, 250
        shapes.append(f'<path d="M{left_x - 0.5} {top - 4}v{len(versions) * step}" stroke="{GRID}"/>')
        for i, ver in enumerate(versions):
            row = data["versions"][ver]
            mid = top + step * i + thick / 2.0
            first_rate = row["first"][0]
            solved_rate = row["solved"][0]
            w_first = left_room * first_rate
            w_extra = left_room * max(0.0, solved_rate - first_rate)
            shapes.append(_svg_text(left_x - 12, mid + 6, ver, 17, anchor="end", weight=600 if ver == "v0.3.0" else 400))
            if w_first > 0:
                shapes.append(_svg_bar(left_x, mid - thick / 2.0, w_first, thick, COLORS[ver]))
            if w_extra > 0.5:
                shapes.append(
                    f'<g opacity="0.32">{_svg_bar(left_x + w_first + 1.5, mid - thick / 2.0, max(1.0, w_extra - 1.5), thick, COLORS[ver])}</g>'
                )
            if row["solved_count"] > row["first_count"]:
                label = (
                    f"{100 * first_rate:.0f}% ({row['first_count']}/{row['conversations']}) · "
                    f"{100 * solved_rate:.0f}% ≤5 ({row['attempts']:.2f} att)"
                )
            else:
                label = f"{100 * first_rate:.0f}% ({row['first_count']}/{row['conversations']}) · {row['attempts']:.2f} att"
            shapes.append(_svg_text(left_x + left_room + 14, mid + 6, label, 16))

        # Right panel: output tokens (with 95% CI whisker + repair token callout + ratio)
        shapes.append(_svg_text(720, y_title, f"{V030_GROUP_LABEL[group_name]} — output tokens", 22, weight=600))
        shapes.append(_svg_text(720, y_title + 25, "Mean per task (with thinking and retries); whisker = 95% CI", 15, SOFT))
        shapes.append(_svg_text(1460, top - 10, "v0.3.0 ÷ v0.2.0", 14, SOFT, anchor="end"))
        right_x, right_room = 808, 320
        max_val = max(
            (row["output"][1][1] if row["output"][1] else row["output"][0])
            for row in data["versions"].values()
        )
        scale = right_room / max_val if max_val > 0 else 1.0
        shapes.append(f'<path d="M{right_x - 0.5} {top - 4}v{len(versions) * step}" stroke="{GRID}"/>')
        rv, rspan = data["v030_vs_v020_ratio"]
        for i, ver in enumerate(versions):
            row = data["versions"][ver]
            mid = top + step * i + thick / 2.0
            mean_val, span = row["output"]
            rep_val = row["repair"][0]
            shapes.append(_svg_text(right_x - 12, mid + 6, ver, 17, anchor="end", weight=600 if ver == "v0.3.0" else 400))
            shapes.append(_svg_bar(right_x, mid - thick / 2.0, mean_val * scale, thick, COLORS[ver]))
            if span is not None:
                shapes.append(_svg_whisker(right_x + span[0] * scale, right_x + span[1] * scale, mid))
            tok_txt = f"{num(mean_val, span)} (rep {rep_val:,.0f})"
            shapes.append(_svg_text(right_x + right_room + 14, mid + 6, tok_txt, 15))
            if ver == "v0.3.0" and rv is not None:
                shapes.append(_svg_text(1460, mid + 6, f"{rv:.2f}x", 16, INK, anchor="end", weight=600))

    # Footer
    shapes.append(f'<path d="M60 936H{width - 60}" stroke="{GRID}"/>')
    total_convs = len(rows)
    total_tools = sum(r.get("tool_call_count", 0) for r in rows)
    shapes.append(
        _svg_text(
            60,
            966,
            f"Output tokens include thinking and failed attempts; 'rep' = mean output tokens on retry attempts 2–5. "
            f"Total: {total_convs} conversations, {total_tools} tool calls.",
            15,
            SOFT,
        )
    )
    shapes.append(
        _svg_text(
            60,
            992,
            f"Toolchains: {tools.get('slop_v020', 'slop 0.2.0')} vs {tools.get('slop_v030', 'slop 0.3.0')}; "
            f"{tools.get('cli', 'codex-cli')}. 95% bootstrap intervals over tasks (10,000 draws, seed 1).",
            15,
            SOFT,
        )
    )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'font-family="{FONT}" role="img" aria-label="Slop v0.3.0 vs v0.2.0 diagnostic and ergonomics cold-start trials">\n'
        f'<rect width="{width}" height="{height}" fill="{SURFACE}"/>\n'
        + "\n".join(shapes)
        + "\n</svg>\n"
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_pack_a = sub.add_parser("pack-a", help="pack raw Arm A directory to .jsonl.xz")
    p_pack_a.add_argument("raw_dir", type=Path)
    p_pack_a.add_argument("out_xz", type=Path)

    p_pack_b = sub.add_parser("pack-b", help="scrub and copy Arm B JSON to results/")
    p_pack_b.add_argument("raw_json", type=Path)
    p_pack_b.add_argument("out_json", type=Path)

    p_pack_v030 = sub.add_parser("pack-v030", help="pack raw v0.3.0 vs v0.2.0 trial directory to .jsonl.xz")
    p_pack_v030.add_argument("raw_dir", type=Path)
    p_pack_v030.add_argument("out_xz", type=Path)

    p_show = sub.add_parser("show", help="print Markdown tables from packed results")
    p_show.add_argument("--arm-a", type=Path)
    p_show.add_argument("--arm-b", type=Path)

    p_show_v030 = sub.add_parser("show-v030", help="print separate v0.3.0 vs v0.2.0 Markdown table")
    p_show_v030.add_argument("--v030", type=Path, default=RESULTS / "v030_ergonomics_gpt-6.3-astra.jsonl.xz")

    p_draw = sub.add_parser("draw", help="render SVG (and optional PNG) graphic from packed results")
    p_draw.add_argument("--arm-a", type=Path, default=RESULTS / "arm_a_gpt-6.3-astra.jsonl.xz")
    p_draw.add_argument("--arm-b", type=Path, default=RESULTS / "arm_b_gpt-6.3-astra.json")
    p_draw.add_argument("--svg", type=Path, default=GRAPHIC)
    p_draw.add_argument("--png", type=Path, default=GRAPHIC.with_suffix(".png"))

    p_draw_v030 = sub.add_parser("draw-v030", help="render separate v0.3.0 vs v0.2.0 SVG and PNG graphic")
    p_draw_v030.add_argument("--v030", type=Path, default=RESULTS / "v030_ergonomics_gpt-6.3-astra.jsonl.xz")
    p_draw_v030.add_argument("--svg", type=Path, default=V030_GRAPHIC)
    p_draw_v030.add_argument("--png", type=Path, default=V030_GRAPHIC.with_suffix(".png"))

    args = parser.parse_args(argv)
    if args.cmd == "pack-a":
        header, rows = pack_arm_a(args.raw_dir, args.out_xz)
        print(f"Packed {len(rows)} Arm A conversations into {args.out_xz}")
    elif args.cmd == "pack-b":
        data = scrub_arm_b(args.raw_json, args.out_json)
        print(f"Scrubbed {len(data['trials'])} Arm B trials into {args.out_json}")
    elif args.cmd == "pack-v030":
        header, rows = pack_v030(args.raw_dir, args.out_xz)
        print(f"Packed {len(rows)} v0.3.0 ergonomics conversations into {args.out_xz}")
    elif args.cmd == "show":
        if args.arm_a:
            _, rows = load_arm_a(args.arm_a)
            print(format_arm_a_markdown(summarize_arm_a(rows)))
        if args.arm_b:
            data = json.loads(args.arm_b.read_text(encoding="utf-8"))
            print(format_arm_b_markdown(summarize_arm_b(data), data["frozen"]["model"]))
    elif args.cmd == "show-v030":
        header, rows = load_v030(args.v030)
        print(format_v030_markdown(summarize_v030(rows), header["manifest"]["plan"]["model"]))
    elif args.cmd == "draw":
        header_a, rows_a = load_arm_a(args.arm_a)
        data_b = json.loads(args.arm_b.read_text(encoding="utf-8"))
        args.svg.parent.mkdir(parents=True, exist_ok=True)
        args.svg.write_text(draw_svg(header_a, rows_a, data_b), encoding="utf-8")
        if args.png:
            subprocess.run(["rsvg-convert", "--zoom=2", "-o", str(args.png), str(args.svg)], check=True)
        print(f"Wrote {args.svg} and {args.png}")
    elif args.cmd == "draw-v030":
        header, rows = load_v030(args.v030)
        args.svg.parent.mkdir(parents=True, exist_ok=True)
        args.svg.write_text(draw_v030_svg(header, rows), encoding="utf-8")
        if args.png:
            subprocess.run(["rsvg-convert", "--zoom=2", "-o", str(args.png), str(args.svg)], check=True)
        print(f"Wrote {args.svg} and {args.png}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
