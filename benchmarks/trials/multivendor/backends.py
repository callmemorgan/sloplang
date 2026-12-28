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
AGY_BIN_MOUNT = "/opt/agy-bin"
GROK_BIN_MOUNT = "/opt/grok-bin"

# Credential-only filenames copied into isolated per-conversation homes.
# Never copy user configs, rules, skills, memories, histories, or sockets.
AGY_AUTH_FILES = (
    "oauth_creds.json",
    "google_accounts.json",
    "auth.json",
    "credentials.json",
    "token.json",
)
GROK_AUTH_FILES = (
    "auth.json",
    "credentials.json",
    "oauth.json",
    "token.json",
)

# Built-in Grok CLI tools to remove for zero-tool Arm A vs sandboxed Arm B.
GROK_BASE_DISALLOWED = (
    "ask_user_question",
    "send_feedback",
    "image_gen",
    "image_edit",
    "image_to_video",
    "reference_to_video",
    "scheduler_create",
    "scheduler_delete",
    "scheduler_list",
    "monitor",
    "workflow",
    "enter_plan_mode",
    "exit_plan_mode",
)
GROK_NO_TOOLS_DISALLOWED = (
    *GROK_BASE_DISALLOWED,
    "kill_command_or_subagent",
    "get_command_or_subagent_output",
    "run_terminal_command",
    "read_file",
    "write",
    "search_replace",
    "list_dir",
    "grep",
    "glob",
    "todo_write",
    "search_tool",
    "use_tool",
)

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


def normalize_stream_usage(raw):
    """Map common JSON/stream-json usage dicts (agy/grok) to canonical token counts."""
    raw = raw or {}
    input_toks = int(
        raw.get("input_tokens")
        or raw.get("inputTokens")
        or raw.get("prompt_tokens")
        or raw.get("promptTokenCount")
        or 0
    )
    cache_write = int(
        raw.get("cache_write_input_tokens")
        or raw.get("cacheWriteTokens")
        or raw.get("cache_creation_input_tokens")
        or 0
    )
    cache_read = int(
        raw.get("cached_input_tokens")
        or raw.get("cacheReadTokens")
        or raw.get("cache_read_input_tokens")
        or raw.get("cachedContentTokenCount")
        or 0
    )
    output_toks = int(
        raw.get("output_tokens")
        or raw.get("outputTokens")
        or raw.get("completion_tokens")
        or raw.get("candidatesTokenCount")
        or 0
    )
    thinking_toks = int(
        raw.get("thinking_tokens")
        or raw.get("reasoning_output_tokens")
        or raw.get("reasoning_tokens")
        or raw.get("reasoningTokens")
        or raw.get("thoughtsTokenCount")
        or 0
    )
    return {
        "input": input_toks,
        "cache_write": cache_write,
        "cache_read": cache_read,
        "output": output_toks,
        "thinking": thinking_toks,
    }


def _extract_content_text(content):
    """Extract concatenated text from a string or content-block list."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                btype = block.get("type", "")
                if btype in ("text", "output_text", "") and isinstance(block.get("text"), str):
                    parts.append(block["text"])
        return "".join(parts)
    return ""


def _parse_vendor_stream_json(lines, requested_model):
    """Parse NDJSON / JSON output emitted by `agy --output-format stream-json` or `grok --output-format stream-json`."""
    session_id = ""
    messages = []
    deltas = []
    final_result = ""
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

        for key in ("conversation_id", "conversationId", "session_id", "sessionId", "thread_id"):
            if isinstance(event.get(key), str) and event[key]:
                session_id = event[key]
                break
        if isinstance(event.get("model"), str) and event["model"]:
            model_used = event["model"]

        kind = str(event.get("type") or event.get("event") or "")
        if isinstance(event.get("usage"), dict):
            usage = normalize_stream_usage(event["usage"])
        elif isinstance(event.get("usageMetadata"), dict):
            usage = normalize_stream_usage(event["usageMetadata"])

        if kind in ("error", "turn.failed", "result.error") or event.get("is_error") is True:
            err = event.get("error") or event.get("message") or event.get("result") or event
            if isinstance(err, dict):
                err = err.get("message") or json.dumps(err, ensure_ascii=False)
            errors.append(str(err))
            continue

        if kind == "result":
            res_text = event.get("result")
            if isinstance(res_text, str) and res_text:
                final_result = res_text
            elif isinstance(res_text, dict):
                text = _extract_content_text(res_text.get("content") or res_text.get("text"))
                if text:
                    final_result = text
        elif kind in ("assistant", "message", "assistant_message", "response"):
            msg = event.get("message") if isinstance(event.get("message"), dict) else event
            if isinstance(msg.get("model"), str) and msg["model"]:
                model_used = msg["model"]
            if isinstance(msg.get("usage"), dict):
                usage = normalize_stream_usage(msg["usage"])
            content = msg.get("content")
            if isinstance(content, list):
                for block in content:
                    if isinstance(block, dict) and block.get("type") in ("tool_use", "tool_call", "function_call"):
                        inp = block.get("input") or block.get("arguments") or {}
                        cmd = inp.get("command") or inp.get("cmd") or "" if isinstance(inp, dict) else str(inp)
                        tool_calls.append({
                            "type": block.get("type", "tool_use"),
                            "name": block.get("name") or block.get("tool") or "tool",
                            "command": str(cmd)[:2000],
                        })
            text = _extract_content_text(content if content is not None else msg.get("text"))
            if text:
                messages.append(text)
        elif kind in ("content_block_delta", "text_delta", "delta"):
            delta = event.get("delta") if isinstance(event.get("delta"), dict) else event
            if isinstance(delta.get("text"), str):
                deltas.append(delta["text"])
        elif kind in ("tool_use", "tool_call", "function_call", "command_execution"):
            if event.get("subtype") == "started":
                continue
            nested = event.get("tool_call") if isinstance(event.get("tool_call"), dict) else None
            if nested:
                for tool_key, body in nested.items():
                    if not isinstance(body, dict):
                        continue
                    args = body.get("args") if isinstance(body.get("args"), dict) else {}
                    cmd = args.get("command") or args.get("cmd") or ""
                    changes = []
                    lower_key = tool_key.lower()
                    is_mutating = any(tok in lower_key for tok in ("write", "edit", "replace", "delete", "patch", "apply"))
                    if is_mutating:
                        for pkey in ("path", "file_path", "filePath", "target_file"):
                            if isinstance(args.get(pkey), str) and args[pkey]:
                                changes.append({"path": args[pkey]})
                    name = tool_key
                    if tool_key == "function":
                        fn_name = body.get("name") or ""
                        res = body.get("result") if isinstance(body.get("result"), dict) else {}
                        succ = res.get("success") if isinstance(res.get("success"), dict) else {}
                        if isinstance(succ.get("name"), str) and succ["name"]:
                            name = succ["name"]
                        elif isinstance(fn_name, str) and fn_name:
                            name = fn_name
                        if not cmd and isinstance(succ.get("input"), str):
                            cmd = succ["input"]
                        raw_fn_args = body.get("arguments")
                        if isinstance(raw_fn_args, str) and raw_fn_args.startswith("{"):
                            try:
                                fn_args = json.loads(raw_fn_args)
                            except ValueError:
                                fn_args = {}
                            if isinstance(fn_args, dict) and any(
                                tok in str(name).lower() for tok in ("write", "edit", "replace", "delete", "patch")
                            ):
                                for pkey in ("path", "file_path", "filePath", "target_file"):
                                    if isinstance(fn_args.get(pkey), str) and fn_args[pkey]:
                                        changes.append({"path": fn_args[pkey]})
                    tool_calls.append({
                        "type": tool_key,
                        "name": name,
                        "command": str(cmd)[:2000],
                        "changes": changes,
                    })
            else:
                inp = event.get("input") or event.get("arguments") or {}
                cmd = event.get("command") or (inp.get("command") or inp.get("cmd") if isinstance(inp, dict) else "") or ""
                tool_calls.append({
                    "type": kind,
                    "name": event.get("name") or event.get("tool") or kind,
                    "command": str(cmd)[:2000],
                    "changes": [],
                })
        elif not kind and isinstance(event.get("response"), str):
            messages.append(event["response"])

    reply = messages[-1] if messages else (final_result or "".join(deltas))
    return {
        "session_id": session_id,
        "reply": reply,
        "usage": usage,
        "tool_calls": tool_calls,
        "errors": errors,
        "model_used": model_used,
        "events_count": count,
    }


def parse_agy_stream_json(lines, requested_model):
    """Parse `agy --output-format stream-json` NDJSON lines."""
    return _parse_vendor_stream_json(lines, requested_model)


def parse_grok_stream_json(lines, requested_model):
    """Parse `grok --output-format stream-json` NDJSON lines."""
    return _parse_vendor_stream_json(lines, requested_model)


def _copy_auth_files(src_dirs, dst_dir, allowed_names):
    """Copy ONLY known credential files into an isolated sandbox home (fail-closed)."""
    dst_dir = Path(dst_dir)
    dst_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    copied = []
    for src_dir in src_dirs:
        src_path = Path(src_dir)
        if not src_path.is_dir():
            continue
        for fname in allowed_names:
            cand = src_path / fname
            if cand.is_file():
                target = dst_dir / fname
                shutil.copyfile(cand, target)
                os.chmod(target, 0o600)
                copied.append(target)
    return copied


def _run_bwrap_text_turn(cmd, stdin_text, *, timeout_s, stop_event, parser, requested_model, earlier_totals, label,
                         cumulative_usage=True):
    """Execute one isolated non-interactive CLI turn inside bwrap with clean timeouts."""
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
    sent = stdin_text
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
                    raise TransientError(f"{label} timed out after {timeout_s}s") from None
    finally:
        if child.poll() is None:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.communicate()
    wall = round(time.monotonic() - started, 2)
    parsed = parser(out.splitlines(), requested_model)
    err_tail = err.strip()[-500:]
    if parsed["usage"] is None or (child.returncode != 0 and not parsed["reply"]):
        combined = "; ".join(parsed["errors"]) or err_tail or f"exit {child.returncode}"
        if re.search(
            r"(?i)please sign in|not logged in|not authenticated|unauthorized|invalid_api_key|authentication|model.*not found|401|403",
            combined,
        ):
            raise FatalBackendError(combined)
        raise TransientError(combined)
    totals = parsed["usage"]
    own = delta_usage(totals, earlier_totals) if cumulative_usage else dict(totals)
    return TurnResult(
        reply=parsed["reply"],
        session_id=parsed["session_id"],
        tokens=own,
        totals=totals if cumulative_usage else None,
        model_used=parsed["model_used"],
        wall_seconds=wall,
        tool_calls=parsed["tool_calls"],
        events_count=parsed["events_count"],
        error_text="; ".join(parsed["errors"]),
    )


def _run_bwrap_agent_session(cmd, stdin_text, *, log_dir, guest_name, token_limit, timeout_s, stop_event, parser, requested_model):
    """Execute one isolated multi-turn agent run inside bwrap with token and wall-time caps."""
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    stopped_why = ""
    lines = []
    turns = 0
    latest_usage = normalize_stream_usage({})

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
        if stdin_text:
            child.stdin.write(stdin_text)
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
                    if isinstance(ev, dict):
                        if ev.get("type") in ("assistant", "message", "turn.completed", "result"):
                            turns += 1
                        raw_u = ev.get("usage") or (ev.get("message") or {}).get("usage") if isinstance(ev.get("message"), dict) else ev.get("usage")
                        if isinstance(raw_u, dict):
                            latest_usage = normalize_stream_usage(raw_u)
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
    parsed = parser(lines, requested_model)
    if parsed["usage"] is not None:
        latest_usage = parsed["usage"]
    has_error = bool(parsed["errors"]) or (status != 0 and not stopped_why)
    return AgentResult(
        said=parsed["reply"],
        session_id=parsed["session_id"],
        output_tokens=latest_usage["output"],
        thinking_tokens=latest_usage["thinking"],
        input_tokens=latest_usage["input"],
        cached_input_tokens=latest_usage["cache_read"],
        turns=turns,
        seconds=wall,
        status=status,
        stopped=stopped_why,
        model_used=parsed["model_used"],
        tool_calls=parsed["tool_calls"],
        error=has_error,
    )


class AgyBackend(Backend):
    """Pluggable Antigravity (`agy`) CLI backend inside bubblewrap (requires local `agy login`)."""
    name = "agy"

    def __init__(self, binary=None, auth_dir=None):
        found = binary or shutil.which("agy")
        self.binary = os.path.realpath(found) if found else ""
        self.auth_dir = Path(auth_dir) if auth_dir else None

    def _auth_sources(self):
        if self.auth_dir is not None:
            return [self.auth_dir]
        return [Path.home() / ".gemini", Path.home() / ".config/agy"]

    def version(self):
        if not self.binary:
            raise FatalBackendError("agy binary not found")
        out = subprocess.run([self.binary, "--version"], capture_output=True, text=True, timeout=30, check=True)
        return out.stdout.strip()

    def available(self):
        if not self.binary or not Path(self.binary).is_file():
            return False, "agy binary not installed"
        done = subprocess.run([self.binary, "login", "--status"], capture_output=True, text=True, timeout=30, check=False)
        text = (done.stdout + done.stderr).strip()
        if done.returncode == 0 and "not signed in" not in text.lower() and "please sign in" not in text.lower():
            return True, text or "agy signed in"
        probe = subprocess.run([self.binary, "models"], capture_output=True, text=True, timeout=30, check=False)
        probe_text = (probe.stdout + probe.stderr).strip()
        if probe.returncode != 0 or "please sign in" in probe_text.lower() or "not signed in" in probe_text.lower():
            return False, probe_text or text or "agy not signed in"
        return True, "agy signed in"

    def _prepare_agy_home(self, state_dir):
        agy_home = Path(state_dir) / "agy_home"
        copied = []
        copied += _copy_auth_files(self._auth_sources(), agy_home / ".gemini", AGY_AUTH_FILES)
        copied += _copy_auth_files(self._auth_sources(), agy_home / ".config/agy", AGY_AUTH_FILES)
        if not copied:
            raise FatalBackendError("agy credentials not found; run `agy login` first")
        return agy_home

    def build_arm_a_command(self, model, effort, system_prompt, *, session, agy_home, work_dir, guest_name):
        guest_work = f"{PLACE}/{guest_name}"
        bin_dir = Path(self.binary).parent
        guest_bin = f"{AGY_BIN_MOUNT}/{Path(self.binary).name}"
        binds = [
            ("--bind", agy_home, HOUSE),
            ("--ro-bind", bin_dir, AGY_BIN_MOUNT),
        ]
        prefix = bwrap_base(binds, work_dir, guest_work, writable=False, env={"XDG_CONFIG_HOME": f"{HOUSE}/.config"})
        agy_args = [
            "--no-server",
            "--disable-slash-commands",
            "--model", model,
            "--effort", effort,
            "--output-format", "stream-json",
            "--print",
        ]
        if session:
            agy_args += ["--conversation", session]
        return [*prefix, guest_bin, *agy_args]

    def build_arm_b_command(self, model, effort, system_prompt, *, agy_home, work_dir, guest_name):
        guest_work = f"{PLACE}/{guest_name}"
        bin_dir = Path(self.binary).parent
        guest_bin = f"{AGY_BIN_MOUNT}/{Path(self.binary).name}"
        binds = [
            ("--bind", agy_home, HOUSE),
            ("--ro-bind", bin_dir, AGY_BIN_MOUNT),
        ]
        prefix = bwrap_base(binds, work_dir, guest_work, writable=True, env={"XDG_CONFIG_HOME": f"{HOUSE}/.config"})
        agy_args = [
            "--no-server",
            "--disable-slash-commands",
            "--mode", "auto",
            "--dangerously-skip-permissions",
            "--model", model,
            "--effort", effort,
            "--output-format", "stream-json",
            "--print",
        ]
        return [*prefix, guest_bin, *agy_args]

    def ask_text(self, model, effort, system_prompt, prompt, *, session=None, earlier_totals=None,
                 state_dir, work_dir, guest_name="001", timeout_s=600, stop_event=None):
        agy_home = self._prepare_agy_home(state_dir)
        cmd = self.build_arm_a_command(
            model, effort, system_prompt,
            session=session, agy_home=agy_home, work_dir=work_dir, guest_name=guest_name,
        )
        framed = prompt if session else f"{system_prompt}\n\n{prompt}"
        return _run_bwrap_text_turn(
            cmd, framed,
            timeout_s=timeout_s,
            stop_event=stop_event,
            parser=parse_agy_stream_json,
            requested_model=model,
            earlier_totals=earlier_totals,
            label="agy",
        )

    def run_agent(self, model, effort, system_prompt, prompt, *, work_dir, state_dir, log_dir,
                  guest_name="01", token_limit=200_000, timeout_s=1800, stop_event=None):
        agy_home = self._prepare_agy_home(state_dir)
        cmd = self.build_arm_b_command(
            model, effort, system_prompt,
            agy_home=agy_home, work_dir=work_dir, guest_name=guest_name,
        )
        framed = f"{system_prompt}\n\n{prompt}"
        return _run_bwrap_agent_session(
            cmd, framed,
            log_dir=log_dir,
            guest_name=guest_name,
            token_limit=token_limit,
            timeout_s=timeout_s,
            stop_event=stop_event,
            parser=parse_agy_stream_json,
            requested_model=model,
        )


class GrokBackend(Backend):
    """Pluggable Grok (`grok`) CLI backend inside bubblewrap (requires local `grok login`)."""
    name = "grok"

    def __init__(self, binary=None, auth_dir=None):
        found = binary or shutil.which("grok")
        self.binary = os.path.realpath(found) if found else ""
        self.auth_dir = Path(auth_dir) if auth_dir else (Path.home() / ".grok")

    def version(self):
        if not self.binary:
            raise FatalBackendError("grok binary not found")
        out = subprocess.run([self.binary, "--version"], capture_output=True, text=True, timeout=30, check=True)
        return out.stdout.strip()

    def available(self):
        if not self.binary or not Path(self.binary).is_file():
            return False, "grok binary not installed"
        done = subprocess.run([self.binary, "models"], capture_output=True, text=True, timeout=30, check=False)
        text = (done.stdout + done.stderr).strip()
        if done.returncode != 0 or "not authenticated" in text.lower():
            return False, text or "grok not authenticated"
        return True, "grok signed in"

    def _prepare_grok_home(self, state_dir):
        grok_home = Path(state_dir) / "grok_home"
        copied = _copy_auth_files([self.auth_dir], grok_home / ".grok", GROK_AUTH_FILES)
        if not copied:
            raise FatalBackendError(f"grok credentials not found in {self.auth_dir}; run `grok login` first")
        return grok_home

    def _common_flags(self, model, effort, system_prompt):
        return [
            "-m", model,
            "--reasoning-effort", effort,
            "--no-memory",
            "--no-plan",
            "--no-subagents",
            "--disable-web-search",
            "--leader-socket", "/tmp/grok-isolated.sock",
            "--system-prompt-override", system_prompt,
            "--output-format", "stream-json",
        ]

    def build_arm_a_command(self, model, effort, system_prompt, *, session, grok_home, work_dir, guest_name):
        guest_work = f"{PLACE}/{guest_name}"
        bin_dir = Path(self.binary).parent
        guest_bin = f"{GROK_BIN_MOUNT}/{Path(self.binary).name}"
        binds = [
            ("--bind", grok_home / ".grok", f"{HOUSE}/.grok"),
            ("--ro-bind", bin_dir, GROK_BIN_MOUNT),
        ]
        prefix = bwrap_base(binds, work_dir, guest_work, writable=False)
        grok_args = [
            *self._common_flags(model, effort, system_prompt),
            "--disallowed-tools", ",".join(GROK_NO_TOOLS_DISALLOWED),
            "--deny", "*",
            "--permission-mode", "dontAsk",
            "--cwd", guest_work,
            "-p",
        ]
        if session:
            grok_args = ["--resume", session, *grok_args]
        return [*prefix, guest_bin, *grok_args]

    def build_arm_b_command(self, model, effort, system_prompt, *, grok_home, work_dir, guest_name):
        guest_work = f"{PLACE}/{guest_name}"
        bin_dir = Path(self.binary).parent
        guest_bin = f"{GROK_BIN_MOUNT}/{Path(self.binary).name}"
        binds = [
            ("--bind", grok_home / ".grok", f"{HOUSE}/.grok"),
            ("--ro-bind", bin_dir, GROK_BIN_MOUNT),
        ]
        prefix = bwrap_base(binds, work_dir, guest_work, writable=True)
        grok_args = [
            *self._common_flags(model, effort, system_prompt),
            "--disallowed-tools", ",".join(GROK_BASE_DISALLOWED),
            "--permission-mode", "bypassPermissions",
            "--cwd", guest_work,
            "-p",
        ]
        return [*prefix, guest_bin, *grok_args]

    def ask_text(self, model, effort, system_prompt, prompt, *, session=None, earlier_totals=None,
                 state_dir, work_dir, guest_name="001", timeout_s=600, stop_event=None):
        grok_home = self._prepare_grok_home(state_dir)
        cmd = self.build_arm_a_command(
            model, effort, system_prompt,
            session=session, grok_home=grok_home, work_dir=work_dir, guest_name=guest_name,
        )
        return _run_bwrap_text_turn(
            cmd, prompt,
            timeout_s=timeout_s,
            stop_event=stop_event,
            parser=parse_grok_stream_json,
            requested_model=model,
            earlier_totals=earlier_totals,
            label="grok",
            cumulative_usage=False,
        )

    def run_agent(self, model, effort, system_prompt, prompt, *, work_dir, state_dir, log_dir,
                  guest_name="01", token_limit=200_000, timeout_s=1800, stop_event=None):
        grok_home = self._prepare_grok_home(state_dir)
        cmd = self.build_arm_b_command(
            model, effort, system_prompt,
            grok_home=grok_home, work_dir=work_dir, guest_name=guest_name,
        )
        return _run_bwrap_agent_session(
            cmd, prompt,
            log_dir=log_dir,
            guest_name=guest_name,
            token_limit=token_limit,
            timeout_s=timeout_s,
            stop_event=stop_event,
            parser=parse_grok_stream_json,
            requested_model=model,
        )


BACKENDS = {
    "codex": CodexBackend,
    "agy": AgyBackend,
    "grok": GrokBackend,
}


def get_backend(name):
    if name not in BACKENDS:
        raise FatalBackendError(f"unknown backend {name!r}; choose from {', '.join(sorted(BACKENDS))}")
    return BACKENDS[name]()
