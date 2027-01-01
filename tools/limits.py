"""Run a job in a process of its own that has to finish within limits.

The job and the programs it starts share a process group or a Windows job
object. Every process gets its own allowance of processor time and memory.
The parent also watches the clock, which covers the whole group.
"""

from contextlib import suppress
import errno
import math
import os
from pathlib import Path
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback

if os.name != "nt":
    import resource


SECONDS = 300  # processor time
MEMORY = 1024  # MiB of addresses
# On a busy computer the clock can run 8 times as long as the check itself. That alone should not end it.
CLOCK = 12
MOST = 10**9
# How the child exits. A finished job adds its own status from 0 to 2, so a stray exit(0) never looks like an answer.
STOPPED, NO_MEMORY, NO_TIME, DONE = 70, 71, 72, 80
INTERRUPTS = (signal.SIGINT, signal.SIGTERM) if os.name == "nt" else (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)


class Exceeded(Exception):
    """A limit ended the job. The kind is memory, seconds or clock."""

    def __init__(self, kind):
        self.kind = kind
        super().__init__(kind)


class Stopped(Exception):
    """The child ended without an answer, and no limit explains why."""


def cause(error):
    """Tell whether a limit led to this error, here or in a program that the job ran."""
    while error is not None:
        if isinstance(error, MemoryError) or getattr(error, "errno", None) == errno.ENOMEM:
            return "memory"
        if isinstance(error, subprocess.CalledProcessError):
            if os.name != "nt" and error.returncode == -signal.SIGXCPU:
                return "seconds"
            if error.stderr == b"bootstrap failure: out of memory\n":
                return "memory"
        error = error.__cause__ or error.__context__
    return None


def restrict(kind, most, spare=0):
    """Limit this process and each program that it starts. A stricter limit from outside stays."""
    soft, hard = (new if old == resource.RLIM_INFINITY else min(new, old)
                  for new, old in zip((most, most+spare), resource.getrlimit(kind)))
    # Only the soft limit has a signal of its own. At the hard one the system just kills, and ulimit -t sets both.
    resource.setrlimit(kind, (min(soft, max(1, hard-1)) if spare else soft, hard))


def outside(kind):
    """The limit that this process already had, in seconds or MiB. A shell sets one with ulimit."""
    if os.name == "nt":
        return math.inf
    number, shift = {"seconds": (resource.RLIMIT_CPU, 0), "memory": (resource.RLIMIT_AS, 20)}[kind]
    found = resource.getrlimit(number)[0]
    return math.inf if found == resource.RLIM_INFINITY else found >> shift


def tell(group, number):
    """Send a signal to a whole group. If all of it has ended, macOS can answer with PermissionError."""
    with suppress(ProcessLookupError, PermissionError):
        os.killpg(group, number)


def follow(lifeline, folder):
    """The other end closes when the parent is gone, even if someone killed it."""
    os.read(lifeline, 1)
    shutil.rmtree(folder, ignore_errors=True)
    os.killpg(0, signal.SIGKILL)


def bug(error):
    """Describe an error that nobody expected in one line. A hostile file can have chosen some of the words."""
    places = traceback.extract_tb(error.__traceback__, limit=-4)
    return f"{ascii(error)[:500]} at {', '.join(f'{Path(place.filename).name}:{place.lineno}' for place in places)}"


def work(job, folder, answer, lifeline=None, seconds=None, memory=None):
    """Do the job as the child, then leave. The status counts only after every word has been sent."""
    status = STOPPED
    try:
        if os.name == "nt":
            # The parent assigned the job and connected both streams before resuming us.
            for stream in (sys.stdout, sys.stderr):
                stream.reconfigure(encoding="utf-8", newline="\n")
        else:
            for number in (*INTERRUPTS, signal.SIGXCPU):
                if number == signal.SIGXCPU or signal.getsignal(number) != signal.SIG_IGN:
                    signal.signal(number, signal.SIG_DFL)
            signal.pthread_sigmask(signal.SIG_UNBLOCK, [signal.SIGXCPU])
            # The system hangs up on a paused group when its parent dies. This process still has to clean up then.
            signal.signal(signal.SIGHUP, signal.SIG_IGN)
            os.setpgid(0, 0)
            threading.Thread(target=follow, args=(lifeline, folder), daemon=True).start()
            # A process that runs out of time would leave a core file.
            restrict(resource.RLIMIT_CORE, 0)
            restrict(resource.RLIMIT_CPU, seconds, 5)
            try:
                restrict(resource.RLIMIT_AS, memory << 20)
            except (OSError, ValueError):
                # macOS has this limit in name only and can refuse to set it.
                if sys.platform.startswith("linux"):
                    raise
            sys.stdout, sys.stderr = (open(answer, "w", encoding=stream.encoding, errors=stream.errors, closefd=False)
                                      for stream in (sys.stdout, sys.stderr))
        done = job(folder)
        sys.stdout.flush()
        sys.stderr.flush()
        status = DONE+done
    except BaseException as error:
        status = {"memory": NO_MEMORY, "seconds": NO_TIME}.get(cause(error), STOPPED)
        if status == STOPPED:
            os.write(answer, f"\n{bug(error)}".encode())
    finally:
        os._exit(status)


def collect(answer, child, seconds, memory):
    """Read what the child prints until it exits. No other process holds the other end."""
    deadline = time.monotonic() + CLOCK*seconds
    parts, size = [], 0

    def pause(*_):
        # The child is not in the terminal's foreground group. Stop and continue it along with this process.
        nonlocal deadline
        tell(child, signal.SIGSTOP)
        # The system wakes the child when this process dies, but only if the whole child has stopped by then.
        if hasattr(os, "waitid"):  # Python on macOS has it since 3.13.
            os.waitid(os.P_PID, child, os.WSTOPPED | os.WEXITED | os.WNOWAIT)
        started = time.monotonic()
        # Unlike SIGSTOP, the usual signal does nothing where no shell could continue this process.
        signal.signal(signal.SIGTSTP, signal.SIG_DFL)
        os.kill(os.getpid(), signal.SIGTSTP)
        signal.signal(signal.SIGTSTP, pause)
        deadline += time.monotonic()-started
        tell(child, signal.SIGCONT)
    if signal.getsignal(signal.SIGTSTP) == signal.SIG_DFL:
        signal.signal(signal.SIGTSTP, pause)
    while True:
        # A pause can move the deadline. A signal that arrives just before the wait does not end it.
        while not select.select([answer], [], [], min(1, max(0, deadline-time.monotonic())))[0]:
            if time.monotonic() >= deadline:
                raise Exceeded("clock")
        part = os.read(answer, 1 << 16)
        if not part:
            return parts
        parts.append(part)
        size += len(part)
        if size > memory << 20:
            raise Exceeded("memory")


def run(job, seconds=SECONDS, memory=MEMORY):
    """Return the status of job(folder) and what it printed. The folder is empty, private and temporary."""
    handlers = {number: signal.getsignal(number) for number in (*INTERRUPTS, signal.SIGTSTP, signal.SIGCHLD)}
    try:
        # A program that ignores this signal passes that on, and then the system forgets how the child ended.
        signal.signal(signal.SIGCHLD, signal.SIG_DFL)
        with tempfile.TemporaryDirectory(prefix=".slop-verify-") as folder:
            (answer, sent), (lifeline, held) = os.pipe(), os.pipe()
            child = os.fork()
            if not child:
                os.close(answer)
                os.close(held)
                work(job, folder, sent, lifeline, seconds, memory)
            try:
                os.close(sent)
                os.close(lifeline)
                with suppress(OSError):  # Whichever process gets here first makes the group.
                    os.setpgid(child, child)
                parts = collect(answer, child, seconds, memory)
            finally:
                # A second Ctrl-C must not interrupt the cleanup.
                for number in (*INTERRUPTS, signal.SIGTSTP):
                    signal.signal(number, signal.SIG_IGN)
                tell(child, signal.SIGKILL)
                status = os.waitstatus_to_exitcode(os.waitpid(child, 0)[1])
                os.close(answer)
                os.close(held)
    finally:
        for number, handler in handlers.items():
            signal.signal(number, handler)
    return answer_for(status, parts)


def run_windows(command, seconds, memory):
    """Capture the worker's answer while enforcing the same wall and output limits as collect()."""
    from tools.win_job import Popen

    parts, failed = [], []
    deadline = time.monotonic() + CLOCK * seconds
    with Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
               seconds=seconds, memory=memory, bufsize=0) as child:
        # select() on Windows cannot wait on a pipe. Only this thread blocks on I/O.
        def read():
            size = 0
            try:
                while part := child.stdout.read(1 << 16):
                    size += len(part)
                    if size > memory << 20:
                        raise Exceeded("memory")
                    parts.append(part)
            except BaseException as error:
                failed.append(Exceeded("memory") if isinstance(error, MemoryError) else error)
                child.terminate()

        reader = threading.Thread(target=read)
        reader.start()
        try:
            while True:
                status = child.poll()
                if reason := child.limit():
                    raise Exceeded(reason)
                if time.monotonic() >= deadline:
                    raise Exceeded("clock")
                if status is not None:
                    break
                with suppress(subprocess.TimeoutExpired):
                    child.wait(timeout=0.05)
        finally:
            # Closing the job also ends any descendants that still hold the pipe.
            child.close_job()
            reader.join()
        if failed:
            raise failed[0]
        return answer_for(child.returncode, parts)


def answer_for(status, parts):
    if status == NO_TIME or os.name != "nt" and status == -signal.SIGXCPU:
        raise Exceeded("seconds")
    if status == NO_MEMORY:
        raise Exceeded("memory")
    if not DONE <= status <= DONE+2:
        found = b"".join(parts).rpartition(b"\n")[2].decode(errors="replace") if status == STOPPED else ""
        raise Stopped(found or (f"signal {-status}" if status < 0 else f"exit status {status}"))
    return status-DONE, parts


def peak():
    """The most memory that this process has used, in MiB."""
    if os.name == "nt":
        from tools.win_job import peak as windows_peak
        return windows_peak(-1) >> 20  # GetCurrentProcess pseudo-handle
    with suppress(OSError):
        # On Linux, getrusage also counts the program that started this one.
        if found := re.search(r"VmHWM:\s*(\d+)", Path("/proc/self/status").read_text()):
            return int(found[1]) >> 10
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss >> (20 if sys.platform == "darwin" else 10)


class Meter:
    """Measure what a job uses in this process, to compare it with the limits that a reader gets.

    Memory from earlier work counts if the process still holds it, so the
    result can be too high. The memory of slopc is missing.
    """

    def __init__(self):
        # Linux can lower an earlier peak to what the process holds now.
        if sys.platform.startswith("linux"):
            with suppress(OSError):
                Path("/proc/self/clear_refs").write_text("5")
        self.before = os.times()

    def warnings(self):
        """Readers can have a slower computer, so speak up at half of a default."""
        spent = [now-then for now, then in zip(os.times(), self.before)]
        seconds = round(max(spent[0]+spent[1], spent[2]+spent[3]))
        memory = peak()
        return [f"{what}. ./slop verify gives up at {most} by default, so readers may need {flag}"
                for used, most, what, flag in (
                    (seconds, SECONDS, f"Checking this library took {seconds} seconds of processor time",
                     "--max-seconds"),
                    (memory, MEMORY, f"The build held up to {memory} MiB of memory while it checked this library",
                     "--max-memory")) if used > most/2]
