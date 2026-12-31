"""Count the instructions and cycles a command spends in its own code on Linux.

An instruction count barely changes between runs, even on a busy computer.
Time and cycles do, so use this to compare builds and a clock to check that
the difference matters.
"""

import ctypes
import os
import platform
import struct
import subprocess
from time import perf_counter


# From <linux/perf_event.h>. The kernel accepts this first version of the layout.
ATTRIBUTES = struct.Struct("=IIQQQQQIIQ")
HARDWARE, CYCLES, INSTRUCTIONS = 0, 0, 1
ENABLED_TIME, RUNNING_TIME = 1 << 0, 1 << 1
DISABLED, INHERIT, NO_KERNEL, NO_HYPERVISOR, START_ON_EXEC = 1 << 0, 1 << 1, 1 << 5, 1 << 6, 1 << 12
OPEN = {"x86_64": 298, "aarch64": 241, "riscv64": 241}.get(platform.machine())


class Unavailable(RuntimeError):
    """This computer or its settings don't allow the count."""


def counter(event):
    if platform.system() != "Linux" or OPEN is None:
        raise Unavailable("counting instructions needs Linux on x86-64, ARM64 or RISC-V")
    flags = DISABLED | INHERIT | NO_KERNEL | NO_HYPERVISOR | START_ON_EXEC
    attributes = ATTRIBUTES.pack(HARDWARE, ATTRIBUTES.size, event, 0, 0, ENABLED_TIME | RUNNING_TIME, flags, 0, 0, 0)
    libc = ctypes.CDLL(None, use_errno=True)
    fd = libc.syscall(OPEN, attributes, 0, -1, -1, 0)
    if fd < 0:
        reason = os.strerror(ctypes.get_errno())
        raise Unavailable(f"cannot count instructions ({reason}). See /proc/sys/kernel/perf_event_paranoid")
    return fd


def total(fd):
    count, enabled, running = struct.unpack("=3Q", os.read(fd, 24))
    if not enabled:
        raise Unavailable("the command did not start")
    # The kernel takes turns when several tools want the processor's few counters.
    if enabled != running:
        raise Unavailable("the count covers only part of the run. Close other profilers and try again")
    return count


def measure(command):
    """Run a command, including any processes it starts.

    Return its result, instructions, cycles and seconds.
    """
    counters = []
    try:
        for event in (INSTRUCTIONS, CYCLES):
            counters.append(counter(event))
        # The new process inherits the counters. They start when it becomes the command.
        start = perf_counter()
        ran = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True)
        seconds = perf_counter() - start
        return ran, *map(total, counters), seconds
    finally:
        for fd in counters:
            os.close(fd)
