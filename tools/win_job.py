"""Keep a Windows subprocess and its descendants in one kill-on-close job."""

import ctypes as c
from ctypes.wintypes import DWORD, HANDLE
import subprocess
import threading


class Limits(c.Structure):
    """JOBOBJECT_EXTENDED_LIMIT_INFORMATION, including the basic limits and I/O counters."""

    _fields_ = [
        ("process_time", c.c_longlong), ("job_time", c.c_longlong), ("flags", DWORD),
        ("min_working_set", c.c_size_t), ("max_working_set", c.c_size_t), ("active_processes", DWORD),
        ("affinity", c.c_size_t), ("priority", DWORD), ("scheduling", DWORD),
        ("io", c.c_ulonglong * 6),
        ("process_memory", c.c_size_t), ("job_memory", c.c_size_t),
        ("peak_process_memory", c.c_size_t), ("peak_job_memory", c.c_size_t),
    ]


class Counters(c.Structure):
    """PROCESS_MEMORY_COUNTERS reports the peak commit charge in bytes."""

    _fields_ = [
        ("size", DWORD), ("faults", DWORD),
        ("peak_working_set", c.c_size_t), ("working_set", c.c_size_t),
        ("pool", c.c_size_t * 4), ("commit", c.c_size_t), ("peak_commit", c.c_size_t),
    ]


kernel = c.WinDLL("kernel32", use_last_error=True)
kernel.CreateJobObjectW.restype = kernel.CreateIoCompletionPort.restype = HANDLE
kernel.CreateJobObjectW.argtypes = c.c_void_p, c.c_wchar_p
kernel.CreateIoCompletionPort.argtypes = HANDLE, HANDLE, c.c_size_t, DWORD
kernel.SetInformationJobObject.argtypes = HANDLE, DWORD, c.c_void_p, DWORD
kernel.AssignProcessToJobObject.argtypes = HANDLE, HANDLE
kernel.TerminateJobObject.argtypes = HANDLE, DWORD
kernel.CloseHandle.argtypes = (HANDLE,)
kernel.GetQueuedCompletionStatus.argtypes = HANDLE, c.POINTER(DWORD), c.POINTER(HANDLE), c.POINTER(HANDLE), DWORD
kernel.K32GetProcessMemoryInfo.argtypes = HANDLE, c.POINTER(Counters), DWORD
kernel.GetProcessTimes.argtypes = (HANDLE,) + (c.POINTER(c.c_longlong),) * 4
resume = c.WinDLL("ntdll").NtResumeProcess
resume.argtypes = (HANDLE,)

CREATE_SUSPENDED = 4
PROCESS_TIME, PROCESS_MEMORY, KILL_ON_CLOSE = 2, 0x100, 0x2000
COMPLETION_PORT, EXTENDED_LIMITS = 7, 9
END_PROCESS_TIME, PROCESS_MEMORY_LIMIT = 2, 9
TICKS = 10_000_000  # 100 ns intervals per second


def checked(result):
    if not result:
        raise c.WinError(c.get_last_error())
    return result


def peak(handle):
    info = Counters()
    checked(kernel.K32GetProcessMemoryInfo(handle, c.byref(info), c.sizeof(info)))
    return info.peak_commit


class Popen(subprocess.Popen):
    """Start suspended so no child code runs outside the job. Close it even after normal exit."""

    def __init__(self, args, *, seconds=None, memory=None, creationflags=0, **options):
        self.lock = threading.RLock()
        self.seconds, self.memory = seconds, memory
        self.exceeded = self.port = None
        self.job = checked(kernel.CreateJobObjectW(None, None))
        try:
            limits = Limits(flags=KILL_ON_CLOSE)
            if seconds is not None:
                limits.flags |= PROCESS_TIME
                limits.process_time = seconds * TICKS
            if memory is not None:
                limits.flags |= PROCESS_MEMORY
                limits.process_memory = memory << 20
            checked(kernel.SetInformationJobObject(self.job, EXTENDED_LIMITS, c.byref(limits), c.sizeof(limits)))
            if seconds is not None or memory is not None:
                # Notifications from descendants explain e.g. a compiler that died during a check.
                self.port = checked(kernel.CreateIoCompletionPort(HANDLE(-1), None, 0, 1))
                association = (HANDLE * 2)(1, self.port)
                checked(kernel.SetInformationJobObject(self.job, COMPLETION_PORT, association, c.sizeof(association)))
            super().__init__(args, creationflags=creationflags | CREATE_SUSPENDED, **options)
            try:
                checked(kernel.AssignProcessToJobObject(self.job, int(self._handle)))
                # Popen closes the primary thread handle. Resume by the process handle it owns.
                if resume(int(self._handle)) < 0:
                    raise OSError("could not start the process in its Windows job")
            except BaseException:
                super().terminate()
                super().__exit__(None, None, None)
                raise
        except BaseException:
            self.close_job()
            raise

    def cpu_seconds(self):
        start, end, system, user = (c.c_longlong() for _ in range(4))
        checked(kernel.GetProcessTimes(int(self._handle), c.byref(start), c.byref(end), c.byref(system), c.byref(user)))
        return (system.value + user.value) / TICKS

    def limit(self):
        """Return a limit reached anywhere in the job. The OS enforces both even between calls."""
        with self.lock:
            if self.exceeded or not self.port:
                return self.exceeded
            message, key, pid = DWORD(), HANDLE(), HANDLE()
            while kernel.GetQueuedCompletionStatus(self.port, c.byref(message), c.byref(key), c.byref(pid), 0):
                if message.value in (END_PROCESS_TIME, PROCESS_MEMORY_LIMIT):
                    self.exceeded = "seconds" if message.value == END_PROCESS_TIME else "memory"
                    return self.exceeded
            if c.get_last_error() != 258:  # WAIT_TIMEOUT
                raise c.WinError(c.get_last_error())
            # Also check the worker directly. The CPU job limit counts only user mode.
            if self.seconds is not None and self.cpu_seconds() >= self.seconds:
                self.exceeded = "seconds"
            if self.memory is not None and self.poll() is None:
                try:
                    if peak(int(self._handle)) > self.memory << 20:
                        self.exceeded = "memory"
                except OSError:
                    if self.poll() is None:  # The worker may have exited since poll().
                        raise
            return self.exceeded

    def terminate(self):
        with self.lock:
            if self.job:
                checked(kernel.TerminateJobObject(self.job, 1))

    kill = terminate

    def close_job(self):
        with self.lock:
            if self.job:
                kernel.CloseHandle(self.job)
                self.job = None
            if self.port:
                kernel.CloseHandle(self.port)
                self.port = None

    def __exit__(self, *args):
        self.close_job()
        super().__exit__(*args)
