"""Run untrusted code: bubblewrap for what it can see, a cgroup for what it can use."""
import itertools
import os
import selectors
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import config

GROUPS = Path("/sys/fs/cgroup")
MARK = "TRIALS_GROUP"
numbers = itertools.count()
running = {}
lock = threading.Lock()


class BoxError(Exception):
    """The box itself failed. Never count this against a submission."""


def enter_group():
    """Restart this program in its own cgroup, where it may create one group per box."""
    group = os.environ.get(MARK)
    if group and Path(group).is_dir():
        return
    if group is not None:
        raise BoxError(f"no cgroup at {group}")
    current = Path("/proc/self/cgroup").read_text().strip().partition("::")[2]
    if "/trials-" in current and current.endswith(".scope"):
        top = GROUPS / current.lstrip("/")
        main = top / "main"
        main.mkdir(exist_ok=True)
        (main / "cgroup.procs").write_text(str(os.getpid()))
        (top / "cgroup.subtree_control").write_text("+cpu +memory +pids")
        os.environ[MARK] = str(top)
        return
    unit = f"trials-{os.getpid()}-{time.time_ns()}"
    command = ["systemd-run", "--user", "--scope", "-q", "--unit", unit, "-p", "Delegate=yes",
               sys.executable, *sys.orig_argv[1:]]
    sys.stdout.flush()
    os.execvp(command[0], command)


@dataclass
class Run:
    kind: str       # exit, signal, time, memory, output, processes
    status: int     # exit status or signal number
    out: bytes
    err: bytes
    cpu: float
    wall: float
    peak: int

    @property
    def ok(self):
        return self.kind == "exit" and self.status == 0


SYSTEM = ["--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin", "--symlink", "usr/bin", "/sbin",
          "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib", "/lib64",
          "--ro-bind", "/etc/ld.so.cache", "/etc/ld.so.cache",
          "--proc", "/proc", "--dev", "/dev"]


def command_line(argv, *, binds=(), work=None, writable=False, tmp=None, env=None, overlay=None):
    line = ["bwrap", "--unshare-all", "--unshare-user", "--disable-userns", "--die-with-parent", "--new-session",
            "--cap-drop", "ALL", "--hostname", "box", "--clearenv", *SYSTEM]
    for source, target in binds:
        line += ["--ro-bind", str(source), target]
    if overlay:
        line += ["--overlay-src", str(overlay[0]), "--tmp-overlay", overlay[1]]
    if tmp is None:
        # A folder has no size limit, so a test run gets 64 MB of memory instead.
        line += ["--size", str(64 * config.MB), "--tmpfs", "/tmp"]
    else:
        line += ["--bind", str(tmp), "/tmp"]
    if work is not None:
        line += ["--bind" if writable else "--ro-bind", str(work), "/work", "--chdir", "/work"]
    settings = {"PATH": "/usr/bin", "HOME": "/tmp", "TMPDIR": "/tmp", "LANG": "C.UTF-8", **(env or {})}
    for name, value in settings.items():
        line += ["--setenv", name, value]
    return [*line, "--remount-ro", "/", "--", *argv]


def stop_all():
    """End every running box. Used when the user stops a run."""
    with lock:
        groups = list(running)
    for group in groups:
        try:
            (group / "cgroup.kill").write_text("1")
        except OSError:
            pass


def usage(group):
    for line in (group / "cpu.stat").read_text().splitlines():
        if line.startswith("usage_usec"):
            return int(line.split()[1]) / 1e6
    return 0.0


def starved(group):
    """Seconds in which something in the box wanted to run but had to wait for a processor, a disk or memory."""
    total = 0
    for name in ("cpu", "io", "memory"):
        for line in (group / f"{name}.pressure").read_text().splitlines():
            if line.startswith("some"):
                total += int(line.rpartition("=")[2])
    return total / 1e6


def event(group, file, name):
    for line in (group / file).read_text().splitlines():
        if line.split()[0] == name:
            return int(line.split()[1])
    return 0


def run(argv, stage, stdin=b"", **view):
    limit = config.LIMITS[stage]
    top = Path(os.environ[MARK])
    group = top / f"box-{os.getpid()}-{next(numbers)}"
    group.mkdir()
    try:
        (group / "memory.max").write_text(str(limit["memory"]))
        (group / "memory.swap.max").write_text("0")
        (group / "memory.oom.group").write_text("1")
        (group / "pids.max").write_text(str(limit["processes"]))
        (group / "cpu.max").write_text(f"{limit['cores'] * 100000} 100000")
        with lock:
            running[group] = True
        return watch(group, limit, command_line(argv, **view), stdin)
    finally:
        with lock:
            running.pop(group, None)
        clear(group)


def clear(group):
    for _ in range(200):
        try:
            if event(group, "cgroup.events", "populated"):
                (group / "cgroup.kill").write_text("1")
            else:
                group.rmdir()
                return
        except FileNotFoundError:
            return
        except OSError:
            pass
        time.sleep(0.01)
    raise BoxError(f"could not empty {group}")


def watch(group, limit, line, stdin):
    # The shell joins the group before anything else starts. A core limit of 1
    # keeps a crash away from the crash handler of the computer.
    join = 'echo $$ > "$0/cgroup.procs" || exit 97; exec prlimit --core=1:1 --fsize=2147483648 --nofile=1024 "$@"'
    source = os.memfd_create("stdin", os.MFD_CLOEXEC)
    os.write(source, stdin) if len(stdin) < 1 << 16 else write_all(source, stdin)
    os.lseek(source, 0, os.SEEK_SET)
    start = time.monotonic()
    try:
        child = subprocess.Popen(["/bin/sh", "-c", join, str(group), "nice", "-n", "10", *line], stdin=source,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    finally:
        os.close(source)
    parts = {child.stdout: bytearray(), child.stderr: bytearray()}
    kind = None
    with selectors.DefaultSelector() as wait:
        for stream in parts:
            os.set_blocking(stream.fileno(), False)
            wait.register(stream, selectors.EVENT_READ)
        while wait.get_map():
            for key, _ in wait.select(0.05):
                data = key.fileobj.read(1 << 16)
                if data:
                    parts[key.fileobj] += data
                elif data == b"":
                    wait.unregister(key.fileobj)
            if kind is None:
                passed = time.monotonic() - start
                if usage(group) > limit["cpu"] or (passed > limit["cpu"] * config.WALL and
                                                   passed - starved(group) > limit["cpu"] * config.WALL):
                    kind = "time"
                elif passed > limit["cpu"] * config.PATIENCE:
                    kind = "busy"
                elif sum(map(len, parts.values())) > config.OUTPUT_LIMIT:
                    kind = "output"
                if kind:
                    (group / "cgroup.kill").write_text("1")
    status = child.wait()
    child.stdout.close()
    child.stderr.close()
    wall = time.monotonic() - start
    cpu = usage(group)
    peak = int((group / "memory.peak").read_text())
    out, err = (bytes(parts[s][:config.OUTPUT_LIMIT]) for s in parts)
    if kind is None and event(group, "memory.events", "oom_kill"):
        kind = "memory"
    if kind == "busy":
        raise BoxError(f"this computer was too busy to finish a run within {wall:.0f} seconds")
    if status == 97 or err.startswith(b"bwrap: "):
        raise BoxError(err.decode(errors="replace")[:500] or "could not join the group")
    if kind is None:
        # bwrap reports a signal inside the box as 128 plus its number.
        if status < 0 or status > 128:
            kind, status = "signal", -status if status < 0 else status - 128
        else:
            kind = "exit"
    return Run(kind, status, out, err, cpu, wall, peak)


def write_all(fd, data):
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view):]


def folder(name):
    config.SCRATCH.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=name + "-", dir=config.SCRATCH))


def remove(path):
    shutil.rmtree(path, ignore_errors=True)


def signal_name(number):
    try:
        return signal.Signals(number).name
    except ValueError:
        return f"signal {number}"
