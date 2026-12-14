"""Run trusted benchmark commands with POSIX pipe and time limits."""

from contextlib import suppress
import os
from select import PIPE_BUF
import selectors
import signal
import subprocess
from time import monotonic


class ProcessLimit(RuntimeError):
    """A benchmark command exceeded its timeout or output limit."""


def _communicate(process, data, timeout, limit):
    deadline = monotonic() + timeout
    stdout, stderr = bytearray(), bytearray()
    with selectors.DefaultSelector() as pipes:
        pipes.register(process.stdout, selectors.EVENT_READ, stdout)
        pipes.register(process.stderr, selectors.EVENT_READ, stderr)
        if data:
            data = memoryview(data)
            pipes.register(process.stdin, selectors.EVENT_WRITE)
        else:
            process.stdin.close()

        while pipes.get_map():
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(process.args, timeout)
            for key, _ in pipes.select(remaining):
                if key.fileobj is process.stdin:
                    # Writes up to PIPE_BUF bytes won't block on a writable pipe.
                    try:
                        written = os.write(key.fd, data[:PIPE_BUF])
                    except BrokenPipeError:
                        pass
                    else:
                        data = data[written:]
                        if data:
                            continue
                else:
                    output = key.data
                    room = limit - len(output)
                    chunk = os.read(key.fd, min(65536, room + 1))
                    if len(chunk) > room:
                        stream = "stdout" if key.fileobj is process.stdout else "stderr"
                        raise ProcessLimit(f"{stream} output limit of {limit} bytes exceeded")
                    if chunk:
                        output.extend(chunk)
                        continue
                pipes.unregister(key.fileobj)
                key.fileobj.close()

    status = process.wait(timeout=deadline - monotonic())
    return subprocess.CompletedProcess(process.args, status, bytes(stdout), bytes(stderr))


def run(command, *, cwd, data=b"", timeout=5, limit=1024 * 1024):
    """Return binary output and exit status, limiting stdout and stderr separately."""
    with subprocess.Popen(command, cwd=cwd, start_new_session=True, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
        try:
            return _communicate(process, data, timeout, limit)
        except subprocess.TimeoutExpired:
            raise ProcessLimit(f"timeout after {timeout}s") from None
        finally:
            # A tool can exit with children still running, even if those
            # children closed the pipes. Only target this run's private group.
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
