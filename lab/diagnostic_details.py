"""Format compiler details for the verifier and command-line tools."""


def details(d):
    """The types, effects or cases behind a message. One with a second sentence names them itself."""
    return explanation(d) + "".join(f"\n  {d[key]}" for key in ("signature", "source_line") if d.get(key))


def explanation(d):
    told = ". " in d["message"]
    if d.get("via"):
        label = "" if told else f" {d['expected'] if d['code'] == 'missing_effect' else d['actual']}"
        return f"{label} ({' -> '.join(d['via'])}{' -> ...' if d.get('via_truncated') else ''})"
    if "missing" in d:
        return f" (missing {', '.join(d.get('missing_cases', [d['missing']]))})"
    if d.get("code") == "use_after_move" and d.get("actual"):
        return f" of '{d['actual']}'"
    if d.get("code") in ("loan_conflict", "compile") and d.get("actual") and not d.get("expected") and not told:
        return f" ('{d['actual']}')"
    if d.get("code") == "lambda_capture" and d.get("callee"):
        return f" ('{d['callee']}')"
    if told or "actual" not in d or "expected" not in d:
        return ""
    who = ""
    if "argument" in d:
        who = f"argument {d['argument']} of {d['callee']}, "
    elif "receiver" in d:
        who = f"{d['receiver']} for {d['callee']}, "
    return f" ({who}expected {d['expected']}, got {d['actual']})"
