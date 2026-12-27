"""Pluggable CLI backends running inside strict bubblewrap isolation.

Every trial gets an isolated per-conversation auth home containing only the
credential file (never user config, history, rules, or memories) and a neutral
working folder (`/answers/<id>`). No repository path is ever mounted inside the
sandbox.
"""

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import threading
import time

HOUSE = "/agent"
PLACE = "/answers"
CODEX_MOUNT = "/codex"
CODEX_BIN_MOUNT = "/opt/codex-bin"

# Disable every non-essential tool/feature in Codex. For Arm A (no tools),
# shell_tool, unified_exec, and code_mode_host are also disabled (fail-closed);
# for Arm B (sandboxed agent with `gate` relay), shell/code-mode stay enabled
# inside bwrap where only `/answers/<id>` is visible.
CODEX_BASE_DISABLED = (
    "apps",
    "multi_agent",
    "browser_use",
    "computer_use",
    "sleep_tool",
    "external_agent_memory_import",
)
CODEX_NO_TOOLS_DISABLED = (*CODEX_BASE_DISABLED, "shell_tool", "unified_exec", "code_mode_host")


class BackendError(Exception):
    """Base error for a model backend."""


class TransientError(BackendError):
    """Rate limit, network hiccup, or temporary timeout; retry without counting an attempt."""


class FatalBackendError(BackendError):
    """Missing auth, invalid model, or unrecoverable CLI error."""


@dataclass
class TurnResult:
    reply: str
    session_id: str
    tokens: dict  # per-attempt: input, cache_write, cache_read, output, thinking
    totals: dict  # cumulative thread totals (for delta accounting on resume)
    model_used: str
    wall_seconds: float
    tool_calls: list = field(default_factory=list)
    events_count: int = 0
    error_text: str = ""


@dataclass
class AgentResult:
    said: str
    session_id: str
    output_tokens: int
    thinking_tokens: int
    input_tokens: int
    cached_input_tokens: int
    turns: int
    seconds: float
    status: int
    stopped: str
    model_used: str
    tool_calls: list = field(default_factory=list)
    error: bool = False


def toml_string(text):
    """Encode an arbitrary string as a valid TOML basic string."""
    return json.dumps(text, ensure_ascii=False)


def bwrap_base(binds, work_host, work_guest, *, writable=False, env=None):
    """Build the common bubblewrap command hiding home, repo, /tmp, and /dev/shm."""
    cmd = [
        "bwrap",
        "--die-with-parent",
        "--new-session",
        "--unshare-pid",
        "--unshare-ipc",
        "--unshare-uts",
        "--hostname",
        "box",
        "--ro-bind",
        "/usr",
        "/usr",
        "--symlink",
        "usr/bin",
        "/bin",
        "--symlink",
        "usr/bin",
        "/sbin",
        "--symlink",
        "usr/lib",
        "/lib",
        "--symlink",
        "usr/lib",
        "/lib64",
        "--ro-bind",
        "/etc",
        "/etc",
        "--ro-bind-try",
        "/run/systemd/resolve",
        "/run/systemd/resolve",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
    ]
    for mode, src, dst in binds:
        cmd += [mode, str(src), str(dst)]
    cmd += [
        "--bind" if writable else "--ro-bind",
        str(work_host),
        work_guest,
        "--chdir",
        work_guest,
        "--clearenv",
    ]
    values = {
        "HOME": HOUSE,
        "PATH": "/usr/bin",
        "LANG": "C.UTF-8",
        "SHELL": "/bin/bash",
        "TMPDIR": "/tmp",
        **(env or {}),
    }
    for key, value in values.items():
        cmd += ["--setenv", key, str(value)]
    return cmd


def delta_usage(current, earlier):
    """Compute per-attempt token counts from cumulative thread totals."""
    out = {}
    for key, value in current.items():
        prev = earlier.get(key, 0) if earlier else 0
        out[key] = value - prev if value >= prev else value
    return out


def normalize_codex_usage(raw):
    """Map Codex JSONL usage fields to the canonical token dict."""
    raw = raw or {}
    return {
        "input": int(raw.get("input_tokens") or 0),
        "cache_write": int(raw.get("cache_write_input_tokens") or 0),
        "cache_read": int(raw.get("cached_input_tokens") or 0),
        "output": int(raw.get("output_tokens") or 0),
        "thinking": int(raw.get("reasoning_output_tokens") or 0),
    }


def parse_codex_jsonl(lines, requested_model):
    """Parse Codex `--json` JSONL events into reply text, thread_id, usage, and tool calls."""
    thread_id = ""
    messages = []
    final_messages = []
    usage = None
    tool_calls = []
    errors = []
    model_used = requested_model
    count = 0

    for raw_line in lines:
        line = raw_line.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        count += 1
        kind = event.get("type", "")
        if kind == "thread.started":
            thread_id = event.get("thread_id") or thread_id
            if event.get("model"):
                model_used = event["model"]
        elif kind == "turn.completed":
            if isinstance(event.get("usage"), dict):
                usage = normalize_codex_usage(event["usage"])
            if event.get("model"):
                model_used = event["model"]
        elif kind == "turn.failed":
            err = event.get("error") or {}
            msg = err.get("message") if isinstance(err, dict) else str(err)
            errors.append(msg or "turn.failed")
        elif kind == "error":
            errors.append(str(event.get("message") or event))
        elif kind == "item.completed":
            item = event.get("item") or {}
            itype = item.get("type", "")
            if itype == "agent_message":
                text = item.get("text") or ""
                if text:
                    messages.append(text)
                    if item.get("phase") == "final_answer":
                        final_messages.append(text)
            elif itype == "error":
                if item.get("severity") != "warning":
                    errors.append(str(item.get("message") or item))
            elif itype in ("command_execution", "mcp_tool_call", "file_change", "web_search", "function_call", "tool_call"):
                tool_calls.append({
                    "type": itype,
                    "command": item.get("command", ""),
                    "name": item.get("name") or item.get("tool") or itype,
                    "changes": item.get("changes", []),
                    "exit_code": item.get("exit_code"),
                })

    reply = final_messages[-1] if final_messages else (messages[-1] if messages else "")
    return {
        "thread_id": thread_id,
        "reply": reply,
        "usage": usage,
        "tool_calls": tool_calls,
        "errors": errors,
        "model_used": model_used,
        "events_count": count,
    }


def inspect_codex_session_rollout(codex_home, thread_id, copy_to=None):
    """Read resolved model name and tool calls from Codex's isolated session rollout."""
    sessions = Path(codex_home) / "sessions"
    if not sessions.is_dir():
        return None, []
    model_found = None
    calls = []
    for path in sorted(sessions.rglob("*.jsonl")):
        if thread_id and thread_id not in path.name:
            continue
        if copy_to is not None:
            try:
                shutil.copyfile(path, copy_to)
            except OSError:
                pass
        try:
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                if not line.startswith("{"):
                    continue
                row = json.loads(line)
                payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
                if not model_found:
                    for candidate in (
                        row.get("model"),
                        payload.get("model"),
                        (payload.get("info") or {}).get("model") if isinstance(payload.get("info"), dict) else None,
                    ):
                        if isinstance(candidate, str) and candidate:
                            model_found = candidate
                            break
                ptype = payload.get("type", "")
                if ptype in ("function_call", "custom_tool_call", "local_shell_call"):
                    raw_args = payload.get("arguments") or payload.get("input") or ""
                    cmd_text = ""
                    if isinstance(raw_args, str):
                        try:
                            parsed_args = json.loads(raw_args)
                            if isinstance(parsed_args, dict):
                                cmd_text = str(parsed_args.get("cmd") or parsed_args.get("command") or parsed_args.get("code") or raw_args)
                            else:
                                cmd_text = raw_args
                        except ValueError:
                            cmd_text = raw_args
                    elif isinstance(raw_args, dict):
                        cmd_text = str(raw_args.get("cmd") or raw_args.get("command") or raw_args.get("code") or raw_args)
                    calls.append({
                        "type": ptype,
                        "name": payload.get("name", ptype),
                        "command": cmd_text[:2000],
                    })
        except OSError:
            continue
    return model_found, calls


def inspect_codex_session_model(codex_home, thread_id):
    return inspect_codex_session_rollout(codex_home, thread_id)[0]


class Backend:
    name = ""

    def version(self):
        raise NotImplementedError

    def available(self):
        raise NotImplementedError

    def ask_text(self, model, effort, system_prompt, prompt, *, session=None, earlier_totals=None,
                 state_dir, work_dir, guest_name="001", timeout_s=600, stop_event=None):
        raise NotImplementedError

    def run_agent(self, model, effort, system_prompt, prompt, *, work_dir, state_dir, log_dir,
                  guest_name="01", token_limit=200_000, timeout_s=1800, stop_event=None):
        raise NotImplementedError


class CodexBackend(Backend):
    name = "codex"

    def __init__(self, binary=None, auth_file=None):
        found = binary or shutil.which("codex")
        self.binary = os.path.realpath(found) if found else ""
        self.auth_file = Path(auth_file) if auth_file else (Path.home() / ".codex/auth.json")

    def version(self):
        if not self.binary:
            raise FatalBackendError("codex binary not found")
        out = subprocess.run([self.binary, "--version"], capture_output=True, text=True, timeout=30, check=True)
        return out.stdout.strip()

    def available(self):
        if not self.binary or not Path(self.binary).is_file():
            return False, "codex binary not installed"
        if not self.auth_file.is_file():
            return False, f"codex auth file missing at {self.auth_file}"
        done = subprocess.run([self.binary, "login", "status"], capture_output=True, text=True, timeout=30, check=False)
        text = (done.stdout + done.stderr).strip()
        if done.returncode != 0 or "logged in" not in text.lower():
            return False, text or "codex not logged in"
        return True, text

    def _prepare_codex_home(self, state_dir):
        codex_home = Path(state_dir) / "codex_home"
        codex_home.mkdir(parents=True, exist_ok=True, mode=0o700)
        dst = codex_home / "auth.json"
        if not dst.exists():
            shutil.copyfile(self.auth_file, dst)
            os.chmod(dst, 0o600)
        return codex_home

    def _common_flags(self, model, effort, system_prompt, disabled_features):
        flags = [
            "-m", model,
            "--effort", effort,
            "--ignore-user-config",
            "--ignore-rules",
            "--skip-git-repo-check",
            "--web-search", "disabled",
            "--json",
            "-c", 'approval_policy="never"',
            "-c", f"developer_instructions={toml_string(system_prompt)}",
        ]
        for feature in disabled_features:
            flags += ["--disable", feature]
        return flags

    def build_arm_a_command(self, model, effort, system_prompt, *, session, codex_home, work_dir, guest_name):
        guest_work = f"{PLACE}/{guest_name}"
        binds = [
            ("--bind", codex_home, f"{HOUSE}/.codex"),
            ("--ro-bind", self.binary, CODEX_MOUNT),
        ]
        env = {"CODEX_HOME": f"{HOUSE}/.codex"}
        prefix = bwrap_base(binds, work_dir, guest_work, writable=False, env=env)
        common = self._common_flags(model, effort, system_prompt, CODEX_NO_TOOLS_DISABLED)
        if session:
            codex_args = ["exec", "resume", *common, session, "-"]
        else:
            codex_args = ["exec", "--no-read-memories", "--no-subagents", "-s", "read-only", "-C", guest_work, *common, "-"]
        return [*prefix, CODEX_MOUNT, *codex_args]

    def build_arm_b_command(self, model, effort, system_prompt, *, codex_home, work_dir, guest_name):
        guest_work = f"{PLACE}/{guest_name}"
        bin_dir = Path(self.binary).parent
        bin_name = Path(self.binary).name
        guest_bin = f"{CODEX_BIN_MOUNT}/{bin_name}"
        binds = [
            ("--bind", codex_home, f"{HOUSE}/.codex"),
            ("--ro-bind", bin_dir, CODEX_BIN_MOUNT),
        ]
        env = {"CODEX_HOME": f"{HOUSE}/.codex"}
        prefix = bwrap_base(binds, work_dir, guest_work, writable=True, env=env)
        common = self._common_flags(model, effort, system_prompt, CODEX_BASE_DISABLED)
        codex_args = [
            "exec",
            "--no-read-memories",
            "--no-subagents",
            "--dangerously-bypass-approvals-and-sandbox",
            "-C",
            guest_work,
            *common,
            "-",
        ]
        return [*prefix, guest_bin, *codex_args]

    def ask_text(self, model, effort, system_prompt, prompt, *, session=None, earlier_totals=None,
                 state_dir, work_dir, guest_name="001", timeout_s=600, stop_event=None):
        codex_home = self._prepare_codex_home(state_dir)
        cmd = self.build_arm_a_command(
            model, effort, system_prompt,
            session=session, codex_home=codex_home, work_dir=work_dir, guest_name=guest_name,
        )
        started = time.monotonic()
        child = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            start_new_session=True,
        )
        sent = prompt
        try:
            while True:
                try:
                    out, err = child.communicate(sent, timeout=0.5)
                    break
                except subprocess.TimeoutExpired:
                    sent = None
                    if stop_event and stop_event.is_set():
                        raise InterruptedError("stopped") from None
                    if time.monotonic() - started > timeout_s:
                        raise TransientError(f"codex timed out after {timeout_s}s") from None
        finally:
            if child.poll() is None:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.communicate()
        wall = round(time.monotonic() - started, 2)
        parsed = parse_codex_jsonl(out.splitlines(), model)
        err_tail = err.strip()[-500:]
        if parsed["usage"] is None or (child.returncode != 0 and not parsed["reply"]):
            combined = "; ".join(parsed["errors"]) or err_tail or f"exit {child.returncode}"
            if re.search(r"(?i)not logged in|unauthorized|invalid_api_key|authentication|model.*not found|401|403", combined):
                raise FatalBackendError(combined)
            raise TransientError(combined)
        resolved_model = inspect_codex_session_model(codex_home, parsed["thread_id"]) or parsed["model_used"]
        totals = parsed["usage"]
        own = delta_usage(totals, earlier_totals)
        return TurnResult(
            reply=parsed["reply"],
            session_id=parsed["thread_id"],
            tokens=own,
            totals=totals,
            model_used=resolved_model,
            wall_seconds=wall,
            tool_calls=parsed["tool_calls"],
            events_count=parsed["events_count"],
            error_text="; ".join(parsed["errors"]),
        )

    def run_agent(self, model, effort, system_prompt, prompt, *, work_dir, state_dir, log_dir,
                  guest_name="01", token_limit=200_000, timeout_s=1800, stop_event=None):
        codex_home = self._prepare_codex_home(state_dir)
        log_dir = Path(log_dir)
        log_dir.mkdir(parents=True, exist_ok=True)
        cmd = self.build_arm_b_command(
            model, effort, system_prompt,
            codex_home=codex_home, work_dir=work_dir, guest_name=guest_name,
        )
        started = time.monotonic()
        stopped_why = ""
        lines = []
        turns = 0
        latest_usage = normalize_codex_usage({})
        with (log_dir / f"{guest_name}.stream").open("w", encoding="utf-8") as stream, \
             (log_dir / f"{guest_name}.err").open("w", encoding="utf-8") as err_file:
            child = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=err_file,
                text=True,
                encoding="utf-8",
                errors="replace",
                start_new_session=True,
            )
            assert child.stdin is not None and child.stdout is not None
            child.stdin.write(prompt)
            child.stdin.close()

            def watchdog():
                while child.poll() is None:
                    if stop_event and stop_event.is_set():
                        try:
                            os.killpg(child.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                        return
                    if time.monotonic() - started > timeout_s:
                        try:
                            os.killpg(child.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                        return
                    time.sleep(0.5)

            watcher = threading.Thread(target=watchdog, daemon=True)
            watcher.start()
            try:
                for line in child.stdout:
                    stream.write(line)
                    stream.flush()
                    lines.append(line)
                    if line.startswith("{"):
                        try:
                            ev = json.loads(line)
                        except ValueError:
                            continue
                        if ev.get("type") == "turn.completed":
                            turns += 1
                            if isinstance(ev.get("usage"), dict):
                                latest_usage = normalize_codex_usage(ev["usage"])
                                if latest_usage["output"] > token_limit:
                                    stopped_why = f"stopped after {latest_usage['output']} output tokens"
                                    try:
                                        os.killpg(child.pid, signal.SIGKILL)
                                    except ProcessLookupError:
                                        pass
                                    break
            finally:
                status = child.wait()
                watcher.join(timeout=2)

        wall = round(time.monotonic() - started, 1)
        if not stopped_why and wall >= timeout_s and status != 0:
            stopped_why = f"stopped after {timeout_s} seconds"
        parsed = parse_codex_jsonl(lines, model)
        if parsed["usage"] is not None:
            latest_usage = parsed["usage"]
        rollout_model, rollout_calls = inspect_codex_session_rollout(
            codex_home, parsed["thread_id"], copy_to=log_dir / f"{guest_name}.rollout.jsonl"
        )
        resolved_model = rollout_model or parsed["model_used"]
        tool_calls = rollout_calls or parsed["tool_calls"]
        has_error = bool(parsed["errors"]) or (status != 0 and not stopped_why)
        return AgentResult(
            said=parsed["reply"],
            session_id=parsed["thread_id"],
            output_tokens=latest_usage["output"],
            thinking_tokens=latest_usage["thinking"],
            input_tokens=latest_usage["input"],
            cached_input_tokens=latest_usage["cache_read"],
            turns=turns,
            seconds=wall,
            status=status,
            stopped=stopped_why,
            model_used=resolved_model,
            tool_calls=tool_calls,
            error=has_error,
        )


class AgyBackend(Backend):
    """Pluggable Antigravity (`agy`) CLI backend (requires local `agy login`)."""
    name = "agy"

    def __init__(self, binary=None):
        found = binary or shutil.which("agy")
        self.binary = os.path.realpath(found) if found else ""

    def version(self):
        if not self.binary:
            raise FatalBackendError("agy binary not found")
        out = subprocess.run([self.binary, "--version"], capture_output=True, text=True, timeout=30, check=True)
        return out.stdout.strip()

    def available(self):
        if not self.binary:
            return False, "agy binary not installed"
        done = subprocess.run([self.binary, "models"], capture_output=True, text=True, timeout=30, check=False)
        text = (done.stdout + done.stderr).strip()
        if done.returncode != 0 or "please sign in" in text.lower():
            return False, text or "agy not signed in"
        return True, "agy signed in"


class GrokBackend(Backend):
    """Pluggable Grok (`grok`) CLI backend (requires local `grok login`)."""
    name = "grok"

    def __init__(self, binary=None):
        found = binary or shutil.which("grok")
        self.binary = os.path.realpath(found) if found else ""

    def version(self):
        if not self.binary:
            raise FatalBackendError("grok binary not found")
        out = subprocess.run([self.binary, "--version"], capture_output=True, text=True, timeout=30, check=True)
        return out.stdout.strip()

    def available(self):
        if not self.binary:
            return False, "grok binary not installed"
        done = subprocess.run([self.binary, "models"], capture_output=True, text=True, timeout=30, check=False)
        text = (done.stdout + done.stderr).strip()
        if done.returncode != 0 or "not authenticated" in text.lower():
            return False, text or "grok not authenticated"
        return True, "grok signed in"


BACKENDS = {
    "codex": CodexBackend,
    "agy": AgyBackend,
    "grok": GrokBackend,
}


def get_backend(name):
    if name not in BACKENDS:
        raise FatalBackendError(f"unknown backend {name!r}; choose from {', '.join(sorted(BACKENDS))}")
    return BACKENDS[name]()
