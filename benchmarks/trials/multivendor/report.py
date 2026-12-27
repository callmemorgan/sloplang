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
DRAWS = 10000

INK, SOFT, GRID, SURFACE = "#191919", "#666666", "#e4e4e4", "#ffffff"
COLORS = {
    "slop": "#257de0",
    "rust": "#f47230",
    "go": "#f2a600",
    "python": "#00b894",
    "bend": "#c2478f",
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

    slop_short = (tools.get("slop_commit") or frozen_b.get("slop", ""))[:8]
    rust_ver = _extract_version(tools.get("rustc", ""), r"rustc\s+([0-9.]+)")
    go_ver = _extract_version(tools.get("go", ""), r"go([0-9.]+)")
    py_ver = _extract_version(tools.get("python", ""), r"Python\s+([0-9.]+)")
    bend_ver = _extract_version(frozen_b.get("bend", ""), r"bend\s+([0-9.]+)")

    shapes = [
        _svg_text(60, 64, f"Cold-start blind trials with OpenAI Codex {model}", 34, weight=700),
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
        right_x, right_room = 808, 340
        max_val = max(
            (row["output"][1][1] if row["output"][1] else row["output"][0])
            for row in data["languages"].values()
        )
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
            shapes.append(_svg_text(right_x + right_room + 18, mid + 6, num(mean_val, span), 17))
            if show_ratio and lang != "slop" and lang in data["ratios"]:
                rv, _ = data["ratios"][lang]
                if rv is not None:
                    shapes.append(_svg_text(1460, mid + 6, f"{rv:.2f}x", 17, SOFT, anchor="end", weight=500))

        if extra_notes:
            note_y = top + len(langs) * step + 18
            left_note, right_note = extra_notes
            shapes.append(_svg_text(60, note_y, left_note, 15, SOFT))
            shapes.append(_svg_text(720, note_y, right_note, 15, SOFT))

    # Band 1: Arm A Program
    draw_arm_a_band(
        "program",
        132,
        168,
        "Arm A — Program: solve rate",
        "28 tasks, 0 tools, up to 5 attempts (pale = solved on retries)",
        "Arm A — Program: output tokens",
        "Mean per task (with thinking and retries); whisker = 95% CI",
    )

    # Band 2: Arm A Reading
    draw_arm_a_band(
        "reading",
        396,
        432,
        "Arm A — Reading: solve rate",
        "30 tasks, 0 tools, single attempt",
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
        "36 tasks, 0 tools, up to 5 attempts. Verus and Dafny not installed locally.",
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
    low = min(140.0, min(all_b_tokens) * 0.8)
    high = max(2800.0, max(all_b_tokens) * 1.25)

    def place_log(val):
        return plot_left + (plot_right - plot_left) * log(val / low) / log(high / low)

    ticks = [t for t in (150, 200, 300, 500, 1000, 2000, 3000, 5000) if low <= t <= high]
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
    invalid_b = sum(bool(r.get("invalid")) for r in data_b["trials"])
    audit_b = sum(len(r.get("audit") or []) for r in data_b["trials"])
    shapes.append(
        _svg_text(
            60,
            1156,
            f"Output tokens include thinking and failed attempts. Arm A: {total_arm_a} conversations, {total_tools_a} tool calls. "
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_pack_a = sub.add_parser("pack-a", help="pack raw Arm A directory to .jsonl.xz")
    p_pack_a.add_argument("raw_dir", type=Path)
    p_pack_a.add_argument("out_xz", type=Path)

    p_pack_b = sub.add_parser("pack-b", help="scrub and copy Arm B JSON to results/")
    p_pack_b.add_argument("raw_json", type=Path)
    p_pack_b.add_argument("out_json", type=Path)

    p_show = sub.add_parser("show", help="print Markdown tables from packed results")
    p_show.add_argument("--arm-a", type=Path)
    p_show.add_argument("--arm-b", type=Path)

    p_draw = sub.add_parser("draw", help="render SVG (and optional PNG) graphic from packed results")
    p_draw.add_argument("--arm-a", type=Path, default=RESULTS / "arm_a_gpt-6.3-astra.jsonl.xz")
    p_draw.add_argument("--arm-b", type=Path, default=RESULTS / "arm_b_gpt-6.3-astra.json")
    p_draw.add_argument("--svg", type=Path, default=GRAPHIC)
    p_draw.add_argument("--png", type=Path, default=GRAPHIC.with_suffix(".png"))

    args = parser.parse_args(argv)
    if args.cmd == "pack-a":
        header, rows = pack_arm_a(args.raw_dir, args.out_xz)
        print(f"Packed {len(rows)} Arm A conversations into {args.out_xz}")
    elif args.cmd == "pack-b":
        data = scrub_arm_b(args.raw_json, args.out_json)
        print(f"Scrubbed {len(data['trials'])} Arm B trials into {args.out_json}")
    elif args.cmd == "show":
        if args.arm_a:
            _, rows = load_arm_a(args.arm_a)
            print(format_arm_a_markdown(summarize_arm_a(rows)))
        if args.arm_b:
            data = json.loads(args.arm_b.read_text(encoding="utf-8"))
            print(format_arm_b_markdown(summarize_arm_b(data), data["frozen"]["model"]))
    elif args.cmd == "draw":
        header_a, rows_a = load_arm_a(args.arm_a)
        data_b = json.loads(args.arm_b.read_text(encoding="utf-8"))
        args.svg.parent.mkdir(parents=True, exist_ok=True)
        args.svg.write_text(draw_svg(header_a, rows_a, data_b), encoding="utf-8")
        if args.png:
            subprocess.run(["rsvg-convert", "--zoom=2", "-o", str(args.png), str(args.svg)], check=True)
        print(f"Wrote {args.svg} and {args.png}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
