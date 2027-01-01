"""Trusted tool selection and private work directories for Windows commands."""

from contextlib import contextmanager
import ctypes
from ctypes import wintypes as w
import os
from pathlib import Path
import re
import secrets
import shutil
import tempfile

from lab import win_files

ROOT = Path(__file__).resolve().parents[1]
LIBRARIES = ("-lbcrypt", "-lshell32", "-lntdll", "-ladvapi32")


def native(name):
    return str(ROOT / "build" / (name + ".exe"))


def absolute(path):
    return bool(re.match(r"^[a-zA-Z]:[\\/]", path))


def executable(name):
    """CreateProcess searches the current directory even with a clean PATH.

    Supply a complete executable name instead. PATHEXT includes scripts, so
    neither shutil.which nor a bare name is appropriate here.
    """
    name = os.fspath(name)
    if not name.lower().endswith(".exe"):
        name += ".exe"
    if absolute(name):
        paths = [Path(name)]
    elif os.path.basename(name) == name:
        paths = [Path(folder) / name for folder in os.get_exec_path() if absolute(folder)]
    else:
        paths = []
    for path in paths:
        try:
            with win_files.parents(path) as full:
                if (not absolute(os.fspath(name)) and Path.cwd() != Path.cwd().parent
                        and full.is_relative_to(Path.cwd())):
                    continue
                if not win_files.reparse(full) and full.is_file():
                    return str(full)
        except OSError:
            continue
    raise FileNotFoundError(f"Cannot find a trusted copy of {name}.")


def zig():
    if configured := os.environ.get("ZIG"):
        return executable(configured)
    try:
        return executable(ROOT / ".venv/Lib/site-packages/ziglang/zig.exe")
    except FileNotFoundError:
        return executable("zig")


def cc():
    """CC can name the Zig binary or end in the literal subcommand cc."""
    configured = os.environ.get("CC")
    if configured:
        try:
            tool = executable(configured)
        except FileNotFoundError:
            tool = executable(configured.removesuffix(" cc").strip('"'))
    else:
        tool = zig()
    return [tool, "cc", "-target", "x86_64-windows-gnu", "-std=c11", "-iquote", str(ROOT / "bootstrap"),
            "-pthread", "-D_FILE_OFFSET_BITS=64", "-fno-optimize-sibling-calls",
            "-Wframe-larger-than=262144", "-DSLOP_CHECK_FRAMES"]


@contextmanager
def workspace(parent=None):
    """Set a protected DACL at creation, including on Python before 3.13."""
    class SecurityAttributes(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("descriptor", w.LPVOID), ("inherit", w.BOOL)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    convert = advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW
    convert.argtypes = (w.LPCWSTR, w.DWORD, ctypes.POINTER(w.LPVOID), w.LPVOID)
    kernel.CreateDirectoryW.argtypes = (w.LPCWSTR, ctypes.POINTER(SecurityAttributes))
    kernel.LocalFree.argtypes = (w.LPVOID,)
    attrs = SecurityAttributes(ctypes.sizeof(SecurityAttributes), None, False)
    descriptor = w.LPVOID()
    # Pin the calling user's SID explicitly. The creator-owner placeholder
    # alone only grants rights on children that inherit the descriptor.
    token = w.HANDLE()
    advapi.OpenProcessToken.argtypes = (w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE))
    advapi.GetTokenInformation.argtypes = (w.HANDLE, w.INT, w.LPVOID, w.DWORD, ctypes.POINTER(w.DWORD))
    advapi.ConvertSidToStringSidW.argtypes = (w.LPVOID, ctypes.POINTER(w.LPWSTR))
    kernel.CloseHandle.argtypes = (w.HANDLE,)
    if not advapi.OpenProcessToken(w.HANDLE(-1), 8, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        size = w.DWORD()
        advapi.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))
        user = ctypes.create_string_buffer(size.value)
        sid = w.LPWSTR()
        if (not advapi.GetTokenInformation(token, 1, user, size, ctypes.byref(size))
                or not advapi.ConvertSidToStringSidW(w.LPVOID.from_buffer(user), ctypes.byref(sid))):
            raise ctypes.WinError(ctypes.get_last_error())
        acl = f"D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;{sid.value})"
        kernel.LocalFree(sid)
    finally:
        kernel.CloseHandle(token)
    with win_files.directory(parent or tempfile.gettempdir()) as folder:
        work = folder / (".slop-" + secrets.token_hex(16))
        if not convert(acl, 1, ctypes.byref(descriptor), None):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            attrs.descriptor = descriptor
            if not kernel.CreateDirectoryW(str(work), ctypes.byref(attrs)):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            kernel.LocalFree(descriptor)
        try:
            yield str(work)
        finally:
            shutil.rmtree(work)
