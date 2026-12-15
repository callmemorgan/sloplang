"""Check the subscription meters available to the current user's agent clients."""

import argparse
from contextlib import suppress
from datetime import datetime, timezone
import http.client
import json
import math
import os
import re
from pathlib import Path
import selectors
import signal
import subprocess
import sys
import tempfile
import time


MAX_BYTES = 1024 * 1024
MAX_AGE = 30 * 60  # Report older cache entries only as historical observations.


class Unavailable(Exception):
    """Only use constant messages. Provider output may contain private details."""


def data(raw, limit=MAX_BYTES):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError
        return obj

    if len(raw) > limit:
        raise ValueError
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    if not isinstance(obj, dict):
        raise ValueError
    return obj


def cli(*args):
    with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as p:
        raw = p.stdout.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            p.kill()
            raise ValueError
        if p.wait():
            raise Unavailable("quota command failed, check login and client version")
    return raw


def codex_limits():
    # Read the account meter over the CLI's JSON-RPC interface. No thread or turn.
    with subprocess.Popen(["codex", "app-server", "--stdio"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as p:
        def send(method, **kwargs):
            msg = {"jsonrpc": "2.0", "method": method, **kwargs}
            p.stdin.write(json.dumps(msg).encode() + b"\n")
            p.stdin.flush()

        def receive(target):
            budget = MAX_BYTES
            while budget:
                raw = p.stdout.readline(budget + 1)
                if not raw or len(raw) > budget:
                    break
                budget -= len(raw)
                frame = data(raw)
                if "method" in frame or type(frame.get("id")) is not int or frame["id"] != target:
                    continue  # notifications and unrelated replies
                if "error" in frame:
                    raise Unavailable("Codex could not read rate limits, check login")
                if not isinstance(frame.get("result"), dict):
                    break
                return frame["result"]
            raise ValueError

        try:
            send("initialize", id=1, params={"clientInfo": {"name": "quota_check", "version": "1.0"}})
            receive(1)
            send("initialized")
            send("account/rateLimits/read", id=2, params={})
            return receive(2)
        finally:
            p.terminate()


def number(value, maximum=None):
    if (type(value) not in (int, float) or not math.isfinite(value)
            or value < 0 or maximum is not None and value > maximum):
        raise ValueError
    return value


def utc(seconds):
    return datetime.fromtimestamp(number(seconds), timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def instant(value):
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError
    return stamp.timestamp()


def minutes(value, fallback):
    if value is None:
        return fallback
    if type(value) is not int or not 0 < value <= 525600:
        raise ValueError
    if value % 1440 == 0:
        return f"{value // 1440}d"
    return f"{value // 60}h" if value % 60 == 0 else f"{value}m"


def meter(pool, window, used, reset, limited=None):
    number(used)
    if limited is not None and type(limited) is not bool:
        raise ValueError
    if limited is None:
        limited = used >= 100
    at = utc(reset) if reset is not None else None
    stale = reset is not None and reset <= time.time()
    return {"pool": pool, "window": window, "used_percent": round(used, 8),
            "remaining_percent": None if stale else round(max(0, 100 - used), 8),
            "resets_at": at, "status": "stale" if stale else "limited" if limited else "reported"}


def observed(windows, epoch_ms):
    when = number(epoch_ms) / 1000
    age = time.time() - when
    if age < -60:
        raise ValueError
    for row in windows:
        row["observed_at"] = utc(when)
        if age > MAX_AGE:
            row["status"] = "stale"
            row["remaining_percent"] = None
    return windows


def codex():
    result = codex_limits()
    rows = result.get("rateLimitsByLimitId")
    if not rows:
        rows = {"codex": result["rateLimits"]}
    windows = []
    for index, (key, item) in enumerate(rows.items(), 1):
        # These identifiers are provider-owned. Never emit arbitrary server labels.
        label = {"codex": "Codex", "codex_spark": "Spark", "codex-spark": "Spark",
                 "gpt-5.3-codex-spark": "Spark"}.get(key, f"pool {index}")
        if item.get("spendControlReached") is not None and type(item["spendControlReached"]) is not bool:
            raise ValueError
        blocked = item.get("spendControlReached") is True or bool(item.get("rateLimitReachedType"))
        for slot in ("primary", "secondary"):
            row = item.get(slot)
            if row is not None:
                entry = meter(label, minutes(row.get("windowDurationMins"), slot),
                              number(row["usedPercent"], 100), row.get("resetsAt"))
                if blocked and entry["status"] == "reported":
                    entry["status"] = "blocked"
                windows.append(entry)
        cap = item.get("individualLimit")
        if cap and cap["limit"] != "unlimited":
            remaining = number(cap["remainingPercent"], 100)
            windows.append(meter(label, "spend", 100 - remaining, cap["resetsAt"],
                                 item.get("spendControlReached")))
    allowed = result.get("ordinaryUsageAllowed")
    if allowed is not None and type(allowed) is not bool:
        raise ValueError
    return {"windows": windows, "included_usage_allowed": allowed}


def agy():
    obj = data(cli("agy", "usage", "--json"))
    command = obj["command"]
    if command["name"] != "usage" or obj.get("status") != "SUCCESS":
        raise ValueError
    windows = []
    for index, group in enumerate(command["data"]["groups"], 1):
        label = {"gemini models": "Gemini", "claude and gpt models": "Claude/GPT"}.get(
            group["name"].lower(), f"pool {index}")
        for row in group["buckets"]:
            name = {"weekly": "7d", "5h": "5h", "daily": "1d", "monthly": "month"}.get(row["window"])
            if name is None:
                raise ValueError
            remaining = number(row["remaining_fraction"], 1)
            reset = row.get("reset_time")
            windows.append(meter(label, name, (1 - remaining) * 100, instant(reset) if reset else None))
    return {"windows": windows}


def muse():
    obj = data(cli("muse", "usage", "--json"))
    if type(obj.get("schemaVersion")) is not int or obj["schemaVersion"] != 1:
        raise ValueError
    allowance = obj["allowance"]
    if allowance is None:
        if obj.get("reason") == "server_sent_no_usage":
            raise Unavailable("Muse returned no usage data. The meter may appear after the first session.")
        raise Unavailable("Muse returned no subscription allowance")
    current, weekly = allowance["window"], allowance["weekly"]
    return {"windows": observed([
        meter("Muse", minutes(current.get("windowDurationMins"), "current"),
              current["usedPercent"], number(current["resetsAtMs"]) / 1000),
        meter("Muse", "7d", weekly["usedPercent"], number(weekly["resetsAtMs"]) / 1000)
    ], allowance.get("asOfMs", allowance.get("observedAtMs")))}


def opencode():
    # The Console's Go API expresses percent *used*. The local client converts
    # the API's ISO reset timestamps to epoch milliseconds.
    obj = data(cli("opencode", "api", "GET", "/api/experimental/usage/limits"))
    go = obj["data"].get("go")
    if not go:
        raise Unavailable("no OpenCode Go allowance reported")
    windows = []
    for name, window in (("rolling", "5h"), ("weekly", "7d"), ("monthly", "month")):
        row = go[name]
        windows.append(meter("Go", window, number(row["percent"], 100),
                             number(row["resetsAt"]) / 1000, row["limited"]))
    return {"windows": windows}


def claude_cache():
    profile = os.environ.get("CLAUDE_CONFIG_DIR")
    path = (Path(profile) if profile else Path.home()) / ".claude.json"
    if not path.is_file():
        return []
    # Only the active profile's usage cache. Do not open OAuth credentials,
    # transcript files or fall back to a different profile.
    limit = 8 * MAX_BYTES
    with path.open("rb") as file:
        obj = data(file.read(limit + 1), limit)
    cache = obj.get("cachedUsageUtilization") or {}
    account = (obj.get("oauthAccount") or {}).get("accountUuid")
    if not account or not isinstance(account, str) or account != cache.get("accountUuid"):
        return []
    windows = []
    for key, label, period in (("five_hour", "Shared", "5h"), ("seven_day", "Shared", "7d"),
                               ("seven_day_opus", "Opus", "7d"), ("seven_day_sonnet", "Sonnet", "7d"),
                               ("seven_day_fable", "Fable", "7d"), ("seven_day_haiku", "Haiku", "7d")):
        row = cache["utilization"].get(key)
        if not isinstance(row, dict):
            continue
        # A missing or corrupt adjacent window cannot certify that window,
        # and should not hide a different valid observation.
        try:
            used = row.get("utilization_precise")
            if used is None:
                used = row["utilization"]
            windows.append(meter(label, period, number(used, 100), instant(row["resets_at"])))
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError, OSError):
            continue
    return observed(windows, cache["fetchedAtMs"])


def claude_models():
    # This installed Claude status-line helper reports live model-specific
    # weekly meters only. Its debug/cache lines and profile paths stay private.
    raw = cli("claude-statusline", "quota").decode()
    windows = []
    for line in raw.splitlines():
        if line.startswith("live:"):
            for name, percent, stamp in re.findall(
                r"\b(Fable|Opus|Sonnet|Haiku) (\d+(?:\.\d+)?)% used \(resets (\d{4}-\d\d-\d\d \d\d:\d\d)\)", line
            ):
                windows.append(meter(name, "7d", float(percent), instant(stamp + "+00:00")))
    return windows


def claude():
    windows = {}
    for read in (claude_cache, claude_models):
        try:
            for row in read():
                windows[row["pool"], row["window"]] = row
        except (Unavailable, ValueError, TypeError, OSError, KeyError, AttributeError, OverflowError):
            continue
    if not windows:
        raise Unavailable("no Claude meters available, see Claude /usage")
    result = {"windows": list(windows.values())}
    missing = [period for period in ("5h", "7d") if ("Shared", period) not in windows]
    if missing:
        result["missing_shared_windows"] = missing
        result["note"] = f"shared {' and '.join(missing)} quota unavailable, see Claude /usage"
    return result


def kimi():
    # Use the official CLI's ephemeral authenticated loopback API. The token
    # lives in a private pipe, never in argv, environment, files or output.
    args = ["kimi", "web", "--json", "--port", "0", "--host", "127.0.0.1", "--no-open"]
    with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as p:
        try:
            ready = data(p.stdout.readline(MAX_BYTES + 1))
            result = kimi_usage(ready)
        finally:
            p.terminate()
    if result.get("kind") != "ok":
        raise Unavailable("no Kimi Code quota reported, check /usage")
    usage = result["quota"]["usages"]
    windows = []
    for key, label, duration in (("limit5h", "Kimi", "5h"), ("limit7d", "Kimi", "7d"),
                                 ("monthTotal", "Kimi", "month"), ("monthCode", "Kimi Code", "month")):
        if key in usage:
            row = usage[key]
            reset = row.get("resetAt")
            windows.append(meter(label, duration, 100 * number(row["usedRatio"], 1),
                                 instant(reset) if reset else None))
    return {"windows": windows}


def kimi_usage(ready):
    match = re.fullmatch(r"http://127\.0\.0\.1:([0-9]{1,5})", ready["origin"])
    if not match or not 1024 <= int(match[1]) <= 65535:
        raise ValueError
    if not re.fullmatch(r"[A-Za-z0-9_-]{40,100}", ready["token"]):
        raise ValueError
    # HTTPConnection ignores proxy settings and does not follow redirects.
    conn = http.client.HTTPConnection("127.0.0.1", int(match[1]), timeout=8)
    try:
        conn.request("GET", "/api/v1/oauth/usage", headers={
            "Authorization": "Bearer " + ready["token"], "Accept": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise Unavailable("Kimi quota check failed")
        return data(response.read(MAX_BYTES + 1))["data"]
    finally:
        conn.close()


PROVIDERS = {"claude": claude, "codex": codex, "agy": agy, "muse": muse,
             "opencode": opencode, "kimi": kimi}


def probe(name):
    try:
        result = {"provider": name, **PROVIDERS[name]()}
        windows = result["windows"]
        if len(windows) > 256:
            raise ValueError
        if not windows and result.get("included_usage_allowed") is not False:
            raise Unavailable("provider returned no quota windows")
        states = {row["status"] for row in windows}
        if result.get("included_usage_allowed") is False:
            state = "blocked"
            if not windows:
                result["note"] = "included usage blocked"
        elif "limited" in states or "blocked" in states:
            state = "limited"
        elif "stale" in states:
            state = "stale"
        elif result.get("missing_shared_windows"):
            state = "partial"
        else:
            state = "reported"
        return {**result, "status": state}
    except FileNotFoundError:
        note = f"{name} is not installed"
    except Unavailable as exc:
        note = str(exc)
    except OSError:
        note = "could not contact client"
    except Exception:
        # Never forward a JSON exception, traceback, stdout or stderr.
        note = "unrecognized quota response"
    return {"provider": name, "status": "unknown", "windows": [], "note": note}


def stop(child):
    # A client can exit normally and leave a descendant with closed pipes.
    # Kill this private group before reaping its leader so its ID stays ours.
    with suppress(ProcessLookupError):
        os.killpg(child.pid, signal.SIGKILL)
    child.stdout.close()
    child.wait()


def query(names, timeout):
    """Bound every provider, including stalled reads and child processes."""
    active, results = {}, {}
    with tempfile.TemporaryDirectory(prefix="slop-quota-") as work, selectors.DefaultSelector() as streams:
        try:
            for name in names:
                folder = Path(work) / name
                folder.mkdir()
                # Only the private worker receives this marker. Keep the
                # public CLI on the deadline-enforcing path in all shells.
                cmd = [sys.executable, "-I", str(Path(__file__).resolve()), "--probe"]
                env = {**os.environ, "TZ": "UTC", "NO_COLOR": "1", "_SLOP_QUOTA_PROBE": name}
                child = subprocess.Popen(cmd, cwd=folder, env=env,
                                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                         start_new_session=True)
                active[name] = (child, bytearray(), time.monotonic() + timeout)
                streams.register(child.stdout, selectors.EVENT_READ, name)
            while active:
                left = min(deadline for _, _, deadline in active.values()) - time.monotonic()
                ready = {key.data for key, _ in streams.select(max(0, left))}
                for name, (child, raw, deadline) in list(active.items()):
                    if time.monotonic() >= deadline:
                        note = "quota check timed out"
                    elif name not in ready:
                        continue
                    else:
                        chunk = os.read(child.stdout.fileno(), 65536)
                        raw.extend(chunk)
                        if chunk and len(raw) <= MAX_BYTES:
                            continue
                        note = "quota reader failed"
                        if not chunk:
                            with suppress(ValueError):
                                results[name] = data(raw)
                    streams.unregister(child.stdout)
                    stop(child)
                    del active[name]
                    results.setdefault(name, {"provider": name, "status": "unknown", "windows": [], "note": note})
        finally:
            for child, _, _ in active.values():
                stop(child)
    return [results[name] for name in names]


def percentage(value):
    if value is None:
        return "?"
    # Avoid making a nearly full/empty window look completely full/empty.
    if 0 < value < .1:
        return "<0.1%"
    if 99.9 < value < 100:
        return ">99.9%"
    return f"{value:.1f}%"


def write_table(results):
    print(f"{'Provider':10} {'Pool':12} {'Window':7} {'Left':>8}  {'Reset (UTC)':19}  Status")
    for provider in results:
        name = provider["provider"]
        for row in provider["windows"]:
            reset = row["resets_at"]
            label = reset[:19].replace("T", " ") if reset else "-"
            shown = percentage(row["remaining_percent"])
            status = row["status"]
            if provider.get("included_usage_allowed") is False and status != "stale":
                status = "blocked"
            if "observed_at" in row:
                status += " as of " + row["observed_at"][:16].replace("T", " ") + " UTC"
            print(f"{name:10} {row['pool']:12} {row['window']:7} {shown:>8}  {label:19}  {status}")
            name = ""
        if provider.get("note"):
            key = provider["status"]
            prefix = f"{key}, " if key in ("unknown", "partial") else ""
            print(f"{name:10} {prefix}{provider['note']}")


def main():
    parser = argparse.ArgumentParser(prog="quota.sh", description=__doc__, epilog=(
        "Uses signed-in local clients, with no model prompts. Claude reads its profile usage "
        "cache and optionally claude-statusline for model windows. Observations older than "
        "30 minutes are stale. OpenCode reports Go only. Kimi starts a temporary "
        "loopback-only client. This tool does not change subscriptions or enable overages."))
    parser.add_argument("providers", nargs="*", metavar="PROVIDER", help="default is all of " + ", ".join(PROVIDERS))
    parser.add_argument("--json", action="store_true", help="print sanitized, machine-readable results")
    parser.add_argument("--timeout", type=float, default=12, metavar="SECONDS",
                        help="per-provider deadline, all run concurrently (default 12)")
    parser.add_argument("--strict", action="store_true",
                        help="exit 1 for unavailable, partial, stale, blocked or limited quotas")
    args = parser.parse_intermixed_args()
    if not 0 < args.timeout <= 120:
        parser.error("timeout must be greater than 0 and at most 120")
    if any(name not in PROVIDERS for name in args.providers):
        parser.error("choose from " + ", ".join(PROVIDERS))
    names = list(dict.fromkeys(args.providers or PROVIDERS))
    results = query(names, args.timeout)
    if args.json:
        print(json.dumps({"checked_at": utc(time.time()), "providers": results}, indent=2))
    else:
        write_table(results)
    return int(args.strict and any(p["status"] != "reported" for p in results))


if __name__ == "__main__":
    provider = os.environ.pop("_SLOP_QUOTA_PROBE", None)
    if sys.argv[1:] == ["--probe"] and provider in PROVIDERS and os.getsid(0) == os.getpid():
        print(json.dumps(probe(provider)))
    else:
        signal.signal(signal.SIGTERM, signal.default_int_handler)
        try:
            sys.exit(main())
        except KeyboardInterrupt:
            sys.exit(130)
