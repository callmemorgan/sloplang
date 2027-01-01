"""Check independent function-body edits against one fixed native baseline.

Target the compiler by default, or pass --file along with optional --root and --std-root.
Use --json for one request per line. Include name, revision from tools.focus and
either body or replace (a pair of strings). No source files are written.
Use --benchmark to compare one new edit per function against fresh processes.
"""

import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import selectors
import signal
from statistics import median
import subprocess
import sys
from time import monotonic, perf_counter_ns, sleep

from .diagnostics import Diagnostic, locate, native
from .focus import AmbiguousEdit, Program, replace_once
from .impact import control_body, index


class SessionError(RuntimeError):
    """The native stream cannot safely serve another request."""


@dataclass(frozen=True, slots=True)
class Reply:
    output: bytes
    reused: int
    checked: int
    session_ns: int
    specializations: int = 0
    lambdas: int = 0


def _header(line, size, files=None):
    meta = json.loads(line)
    if isinstance(meta, dict):
        counts = {"bytes", "checked", "reused"}
        if (counts <= meta.keys() <= counts | {"specializations", "lambdas"}
                and all(type(n) is int and n >= 0 for n in meta.values()) and meta["bytes"]):
            return meta
        if (isinstance(meta.get("category"), str) and isinstance(meta.get("message"), str)
                and type(meta.get("start")) is int and type(meta.get("end")) is int
                and 0 <= meta["start"] <= meta["end"]
                and counts.isdisjoint(meta)
                and {"specializations", "lambdas", "body", "file_span", "function"}.isdisjoint(meta)):
            if files is None:
                if "file" not in meta and meta["end"] <= size:
                    return meta
            else:
                # Never open a path supplied by the child. A dependency's
                # offsets can lie well past the end of the edited entry.
                path = meta.get("file")
                if os.name == "nt" and isinstance(path, str):
                    path = meta["file"] = os.path.normpath(path)
                if isinstance(path, str) and path in files and meta["end"] <= len(files[path]):
                    mapped = locate(meta, path, files[path], files[path])
                    if all(type(meta.get(k)) is int and meta[k] == mapped[k] for k in ("line", "column")):
                        return mapped
    raise SessionError("invalid session response")


class WindowsPipes:
    """Windows select() only accepts sockets. A timer bounds blocked writes too."""

    def __init__(self, process, timeout):
        import ctypes
        from ctypes import wintypes
        import threading
        self.timer = threading.Timer(timeout, process.kill)
        self.peek = ctypes.WinDLL("kernel32", use_last_error=True).PeekNamedPipe
        self.peek.argtypes = (wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, wintypes.LPVOID,
                              ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID)
        self.pipes = {}

    def __enter__(self):
        self.timer.start()
        return self

    def __exit__(self, *args):
        self.timer.cancel()
        self.timer.join()

    def register(self, stream, mask):
        self.pipes[stream] = selectors.SelectorKey(stream, stream.fileno(), mask, None)

    def unregister(self, stream):
        del self.pipes[stream]

    def select(self, timeout):
        import ctypes
        from ctypes import wintypes
        import msvcrt
        available = wintypes.DWORD()
        until = monotonic() + timeout
        while monotonic() < until:
            ready = []
            for key in self.pipes.values():
                # A broken pipe also needs a read to report EOF.
                if (key.events == selectors.EVENT_WRITE or
                        not self.peek(msvcrt.get_osfhandle(key.fd), None, 0, None, ctypes.byref(available), None)
                        or available.value):
                    ready.append((key, key.events))
            if ready:
                return ready
            sleep(.001)
        return []


def _exchange(process, data, timeout, files=None):
    """One deadline covers a partial write, the JSON header and the exact C payload."""
    start = perf_counter_ns()
    deadline = monotonic() + timeout
    pending = memoryview(f"{len(data)}\n".encode() + data)
    buf, meta = bytearray(), None
    with (WindowsPipes(process, timeout) if os.name == "nt" else selectors.DefaultSelector()) as events:
        events.register(process.stdin, selectors.EVENT_WRITE)
        events.register(process.stdout, selectors.EVENT_READ)
        events.register(process.stderr, selectors.EVENT_READ)
        while True:
            remaining = deadline - monotonic()
            if remaining <= 0 or not (ready := events.select(remaining)):
                raise SessionError("native session timed out")
            for key, _ in ready:
                stream = key.fileobj
                try:
                    if stream is process.stdin:
                        pending = pending[os.write(key.fd, pending):]
                        if not pending:
                            events.unregister(stream)
                        continue
                    chunk = os.read(key.fd, 65536)
                except BlockingIOError:
                    continue
                if stream is process.stderr:
                    if chunk:
                        raise SessionError(chunk[:512].decode(errors="replace").strip())
                    events.unregister(stream)
                elif not chunk:
                    raise SessionError("unexpected EOF in native response")
                else:
                    buf.extend(chunk)
            if meta is None:
                end = buf.find(b"\n")
                if end < 0:
                    continue
                if pending:
                    raise SessionError("native reply preceded the complete request")
                meta = _header(buf[:end], len(data), files)
                del buf[:end + 1]
            expected = meta.get("bytes", 0)
            if len(buf) > expected:
                raise SessionError("unexpected data after native response")
            if len(buf) == expected:
                if not expected:
                    raise Diagnostic(meta)
                return Reply(bytes(buf), meta["reused"], meta["checked"], perf_counter_ns() - start,
                             meta.get("specializations", 0), meta.get("lambdas", 0))


class Session:
    """A Focus checker. Successful edits never replace the baseline."""

    def __init__(self, program, timeout=10):
        if program.file is None:
            flags = ["--compiler"]
            self.command = [program.compiler, *flags, "--session"]
        else:
            flags = ["--file", program.entry_input, "--root", program.root_path, "--overlay-stdin"]
            if program.std_path is not None:
                flags += ["--std-root", program.std_path]
            self.command = [program.compiler, "--session", *flags]
        if program.flags != flags:
            raise ValueError("unsupported Focus flags")
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("expected a positive finite timeout")
        self.program = program
        self.timeout = timeout
        self.process = None

    def __enter__(self):
        if self.process is not None:
            raise SessionError("session already running")
        p = self.program
        if not p.functions:
            raise ValueError("no functions to recheck")
        anchor = next(iter(p.functions))
        revision = p.revision(anchor)
        p.require_current(anchor, revision)
        try:
            try:
                self._start()
            finally:
                p.require_current(anchor, revision)
            return self
        except BaseException:
            self.close(abort=True)
            raise

    def _start(self):
        p = self.program
        # Count private functions too, once per canonical dependency. Focus
        # keeps every import alias separately for its revision checks.
        self.dependencies = {str(m.path): m.data for m in p.modules.values() if m.path != p.entry_path}
        self.has_generic_functions = any(p.function_templates.values())
        self.fixed = sum(not generic for generic in p.function_templates.values())
        self.total = 0  # No definitions are eligible for reuse on the first frame.
        if os.name == "nt":
            from tools.win_job import Popen
        else:
            Popen = subprocess.Popen
        self.process = Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, bufsize=0, start_new_session=os.name != "nt")
        if os.name != "nt":
            for stream in (self.process.stdin, self.process.stdout, self.process.stderr):
                os.set_blocking(stream.fileno(), False)
        self.baseline = self._compile(p.data)
        self.total = self.baseline.checked

    def _compile(self, data):
        if self.process is None:
            raise SessionError("session is closed")
        try:
            entry = self.program.unit
            files = None if entry is None else {**self.dependencies, entry: data}
            reply = _exchange(self.process, data, self.timeout, files)
            # A body edit can add or remove specializations, including those
            # emitted from private generic functions in imported modules. The
            # compiler also turns each inline lambda into a function of its own.
            if (reply.reused > self.total or (reply.specializations and not self.has_generic_functions)
                    or reply.reused + reply.checked != self.fixed + reply.specializations + reply.lambdas):
                raise SessionError("invalid native function counts")
            return reply
        except Diagnostic:
            raise  # A rejected source is a complete, recoverable frame.
        except (OSError, ValueError, OverflowError, RecursionError, SessionError) as error:
            self.close(abort=True)
            raise SessionError(str(error)) from error

    def check(self, name, body, against):
        if not isinstance(against, str) or not against:
            raise ValueError("a revision is required")
        if not isinstance(name, str) or not isinstance(body, str):
            raise ValueError("expected a function name and body text")
        return self.program._check(name, body, against, self._compile)

    def close(self, *, abort=False):
        child, self.process = self.process, None
        if child is None:
            return
        try:
            if not abort:
                try:
                    output, error = child.communicate(timeout=self.timeout)
                except subprocess.TimeoutExpired:
                    raise SessionError("native session failed to stop") from None
                if child.returncode or error or output:
                    raise SessionError(f"unexpected session shutdown (exit {child.returncode})")
        finally:
            if child.returncode is None:
                try:
                    if os.name == "nt":
                        child.kill()
                    else:
                        os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                except PermissionError:
                    # Darwin can return EPERM for an already exited child.
                    if child.poll() is None:
                        raise
                child.wait()
            if os.name == "nt":
                child.close_job()
            for stream in (child.stdin, child.stdout, child.stderr):
                stream.close()

    def __exit__(self, exc_type, exc, traceback):
        self.close(abort=exc_type is not None)


def response(session, line):
    """Report recoverable input and source errors without desynchronizing the stream."""
    try:
        request = json.loads(line)
        if (not isinstance(request, dict)
                or request.keys() not in ({"name", "revision", "body"}, {"name", "revision", "replace"})
                or not all(isinstance(request[key], str) for key in ("name", "revision"))):
            raise ValueError("expected name, revision and either body or replace")
        name, revision = request["name"], request["revision"]
        if "replace" in request:
            p = session.program
            p.require_current(name, revision)
            try:
                body = replace_once(p.body(name), request["replace"])
            except AmbiguousEdit:
                p.require_current(name, revision)
                raise
        else:
            body = request["body"]
        reply = session.check(name, body, revision)
        result = {"ok": True, "name": name, "revision": revision,
                  "checked": reply.checked, "reused": reply.reused, "bytes": len(reply.output)}
        if session.has_generic_functions:
            result["specializations"] = reply.specializations
        if reply.lambdas:
            result["lambdas"] = reply.lambdas
        return result
    except Diagnostic as error:
        return {"ok": False, **error.fields}
    except AmbiguousEdit as error:
        return {"ok": False, "code": "ambiguous_text", "message": str(error),
                "ranges": error.ranges, "more": error.more, "revision": revision}
    except (ValueError, RecursionError) as error:
        code = "stale_context" if str(error) == "stale context" else "invalid_request"
        return {"ok": False, "code": code, "message": str(error)}


def benchmark(program, timeout=10):
    """Alternate order to compare the two Focus paths on the same distinct edits."""
    rows = []
    with Session(program, timeout) as session:
        anchor = next(iter(program.functions))
        revision = program.revision(anchor)
        try:
            original = native(program.compiler, program.data, *program.flags)
        finally:
            program.require_current(anchor, revision)
        if session.baseline.output != original:
            raise ValueError("initial build differs from a clean compiler process")
        base = index(program, program.data, original) if session.has_generic_functions else {}
        if base and sum(map(len, base.values())) != session.total:
            raise ValueError("definition index disagrees with session count")
        # A type used only inside a body can add a layout after the native
        # reuse decision. Keep the one-check guarantee for non-generic compilers.
        single = program.file is None and not any(node.generics for node in program.declarations)
        seen = {sha256(session.baseline.output).digest()}
        count = len(program.functions)
        for i, name in enumerate(program.names()):
            body = control_body(program, name)
            revision = program.revision(name)
            if body == program.body(name):
                raise ValueError(f"unchanged control for {name}")
            methods = [("full_focus", program.check), ("incremental_focus", session.check)]
            times, outputs = {}, {}
            for label, method in (reversed(methods) if i % 2 else methods):
                start = perf_counter_ns()
                outputs[label] = method(name, body, revision)
                times[label] = perf_counter_ns() - start
            reply = outputs["incremental_focus"]
            if reply.output != outputs["full_focus"]:
                raise ValueError(f"clean C differs for {name}")
            digest = sha256(reply.output).digest()
            expected = len(base[program.unit, name]) if base else 1
            if expected and digest in seen:
                raise ValueError(f"repeated C output for {name}")
            if not expected and reply.output != original:
                raise ValueError(f"unused template {name} changed C")
            seen.add(digest)
            if (reply.checked < expected or reply.checked + reply.reused != session.total
                    or (single and reply.checked != 1)):
                raise ValueError(f"unexpected reuse for {name}")
            rows.append({"name": name, "checked": reply.checked, "reused": reply.reused,
                         "ns": {**times, "session": reply.session_ns}})
    scope = ("Compiler sources only." if program.file is None else
             "Edits target the entry file. Counts include all imported functions.")
    if session.has_generic_functions:
        scope += " Counts include each emitted specialization and exclude unused templates."
    return {
        "scope": scope + " Both Focus paths check revisions and isolate the body with --spans.",
        "control": "One new inert branch per function. Independent edits use the same initial snapshot.",
        "timing": "Session time includes frame I/O and C output. Startup is excluded from edit medians.",
        "snapshot_sha256": program.snapshot.hex(), "functions": count, "total_functions": session.total,
        "clean_matches": len(rows),
        "changed_c": len(seen) - 1, "baseline_ns": session.baseline.session_ns,
        "median_ns": {key: median(row["ns"][key] for row in rows) for key in rows[0]["ns"]},
        "rows": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler")
    parser.add_argument("--file", type=Path, help="ordinary Slop entry file (default: compiler sources)")
    parser.add_argument("--root", type=Path, help="module root (default: entry file's directory)")
    parser.add_argument("--std-root", type=Path, help="trusted std directory")
    parser.add_argument("--timeout", type=float, default=10, help="seconds per native session frame")
    parser.add_argument("--benchmark", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if not args.benchmark and not args.json:
        parser.error("use --json for requests or --benchmark for the edit benchmark")
    try:
        program = Program.load(args.file, args.compiler, args.root, args.std_root)
        if args.benchmark:
            result = benchmark(program, args.timeout)
            if args.json:
                print(json.dumps(result, separators=(",", ":")))
            else:
                for key in ("scope", "control", "timing"):
                    print(result[key])
                n = result["functions"]
                if args.file is None and all(r["checked"] == 1 and r["reused"] == n-1 for r in result["rows"]):
                    print(f"{n} distinct edits matched clean C. Each checked 1 function and reused {n-1}.")
                else:
                    total = result["total_functions"]
                    used = [r["reused"] for r in result["rows"]]
                    source = "clean overlay C" if args.file is not None else "clean C"
                    print(f"{n} distinct edits matched {source}. "
                          f"Reuse ranged from {min(used)} to {max(used)} of {total} functions.")
                for key, ns in result["median_ns"].items():
                    print(f"Median {key.replace('_', ' ')} {ns/1e6:.3f} ms")
        else:
            with Session(program, args.timeout) as session:
                for line in sys.stdin.buffer:
                    print(json.dumps(response(session, line), separators=(",", ":")), flush=True)
    except (OSError, ValueError, SessionError) as error:
        fields = {"error": str(error)}
        if isinstance(error, Diagnostic):
            fields.update(error.fields)
        print(json.dumps(fields) if args.json else str(error), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
