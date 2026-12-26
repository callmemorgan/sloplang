"""Map one native Slop error back to a source file and an optional edit."""

import json
import os
from pathlib import Path
import subprocess

from bootstrap.sources import HERE, compiler_files


def details(d):
    """The types, effects or cases behind a message. One with a second sentence names them itself."""
    told = ". " in d["message"]
    if d.get("via"):
        label = "" if told else f" {d['expected'] if d['code'] == 'missing_effect' else d['actual']}"
        return f"{label} ({' -> '.join(d['via'])}{' -> ...' if d.get('via_truncated') else ''})"
    if "missing" in d:
        return f" (missing {d['missing']})"
    if told or "actual" not in d or "expected" not in d:
        return ""
    who = ""
    if "argument" in d:
        who = f"argument {d['argument']} of {d['callee']}, "
    elif "receiver" in d:
        who = f"{d['receiver']} for {d['callee']}, "
    return f" ({who}expected {d['expected']}, got {d['actual']})"


class Diagnostic(ValueError):
    def __init__(self, fields):
        self.fields = fields
        where = fields["category"]
        lo, hi = fields["start"], fields["end"]
        if "body" in fields:
            where += " body"
            lo, hi = fields["body"]
        super().__init__(f"{where} {lo} {hi} {fields['message']}")

    def explain(self):
        d = self.fields
        prefix = f"{d['file']}:{d['line']}:{d['column']} " if "file" in d else ""
        if d["category"] == "syntax" and "expected" in d:
            text = prefix + d["message"]
            if "body" in d:
                text += f" at body byte {d['body'][0]}"
            return text
        text = prefix + str(self)
        if d.get("code") == "live_view" and d.get("related"):
            lines = [text]
            for note in d["related"]:
                path = note.get("file", "<stdin>")
                lines.append(f"{path}:{note['line']}:{note['column']}: {note['message']}")
            if d.get("help"):
                lines.append(d["help"])
            return "\n".join(lines)
        return text + details(d)


def native(compiler, data, *flags):
    setting = os.environ.get("SLOP_COMPILER_TIMEOUT") or "60"
    try:
        timeout = float(setting)
        # poll(2) takes a signed 32-bit count of milliseconds.
        if not 0 < timeout <= 2_147_483:
            raise ValueError
    except ValueError:
        raise ValueError("SLOP_COMPILER_TIMEOUT must be positive and at most 2147483 seconds") from None
    try:
        result = subprocess.run([compiler, *flags, "--json"], input=data, capture_output=True,
                                timeout=timeout)
    except subprocess.TimeoutExpired:
        # A stalled compiler cannot supply a source location or an edit.
        raise ValueError(f"slopc timed out after {timeout:g} seconds") from None
    if result.returncode == 0:
        return result.stdout
    # Usage errors, runtime failures and external tool failures are never
    # accepted as source diagnostics.
    if result.returncode == 1:
        try:
            info = json.loads(result.stderr)
        except (UnicodeError, json.JSONDecodeError):
            info = None
        if (isinstance(info, dict) and "category" in info and "message" in info
                and isinstance(info.get("start"), int) and isinstance(info.get("end"), int)
                and 0 <= info["start"] <= info["end"]):
            # A dependency's offsets are relative to its own source. They can
            # exceed the length of the entry file supplied on stdin.
            if "--file" in flags and isinstance(info.get("file"), str):
                info["file_span"] = [info["start"], info["end"]]
                entry = Path(flags[flags.index("--file") + 1])
                if info["end"] > len(data) and Path(info["file"]) != entry.resolve():
                    raise Diagnostic(info)
            if info["end"] <= len(data):
                raise Diagnostic(info)
    raise ValueError(result.stderr.decode(errors="replace").strip() or f"slopc exited {result.returncode}")


def locate(info, file, before, data, anchor=None):
    """Keep unit offsets. Add file-relative bytes and one-based line and byte column."""
    lo, hi = info["start"], info["end"]
    base = 0
    if file is None:
        # A compiler input concatenates files. Never attribute bytes to a
        # different source revision if the checkout changed during checking.
        pieces = [(p, p.read_bytes()) for p in compiler_files()]
        if b"".join(text for _, text in pieces) != before:
            return info
        for path, text in pieces:
            end = base + len(text)
            if anchor is not None and base <= anchor < end:
                end += len(data) - len(before)
                anchor = None
            if lo < end or lo == end == len(data):
                if hi > end:
                    return info
                file = path.relative_to(HERE.parent)
                break
            base = end
        else:
            return info
    prefix = data[base:lo]
    line = prefix.count(b"\n") + prefix.count(b"\r") - prefix.count(b"\r\n") + 1
    col = len(prefix) - max(prefix.rfind(b"\n"), prefix.rfind(b"\r"))
    return {**info, "file": str(Path(file)), "file_span": [lo - base, hi - base],
            "line": line, "column": col}


def edit_error(error, program, candidate, name, fn, span, updated):
    """An isolated parse can relocate a syntax failure, never validate an edit."""
    file = error.fields.get("file", program.file)
    if "file" in error.fields and Path(file) != Path(program.file).resolve():
        return error
    first, end = span
    prefix = None
    if "file" in error.fields and not program.modules:
        # Keep the standalone Focus spelling when no imports need disambiguation.
        prefix = f"{Path(file).relative_to(program.root)}."
        file = program.file
    info = locate(error.fields, file, program.data, candidate, fn.declaration_start)
    if prefix:
        for key in ("callee", "expected", "actual", "missing"):
            if key in info:
                info[key] = info[key].removeprefix(prefix)
    if info["category"] == "syntax" and info["start"] >= end and info["end"] > end:
        # A missing delimiter often puts the parser on the next declaration.
        # Only use its isolated diagnostic if it fails exactly at this EOF.
        unit = candidate[fn.declaration_start:end]
        try:
            native(program.compiler, unit, "--tree")
        except Diagnostic as local:
            d = local.fields
            if d["category"] == "syntax" and d["start"] == d["end"] == len(unit):
                boundary = {**d, "start": end, "end": end, "original": info}
                info = locate(boundary, file, program.data, candidate, fn.declaration_start)
    lo, hi = info["start"], info["end"]
    if first <= lo <= hi <= end:
        info.update(function=name, body=[lo - first, hi - first])
        for note in info.get("related", ()):
            if note.get("file") == error.fields.get("file") and first <= note["start"] <= note["end"] <= end:
                note.update(function=name, body=[note["start"] - first, note["end"] - first])
    elif updated:
        for item in updated:
            if item.kind == "function" and item.declaration_start <= lo <= hi <= item.end:
                info["function"] = item.children[0].text(candidate)
                break
    return Diagnostic(info)
