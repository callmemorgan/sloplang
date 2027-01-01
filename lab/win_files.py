"""Open local Windows files without following reparse points."""

from contextlib import contextmanager
import ctypes
from ctypes import wintypes as w
import errno
import msvcrt
import os
from pathlib import Path
import re
import stat


kernel = ctypes.WinDLL("kernel32", use_last_error=True)
kernel.CreateFileW.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE)
kernel.CreateFileW.restype = w.HANDLE
kernel.GetFileType.argtypes = (w.HANDLE,)
kernel.GetFileInformationByHandleEx.argtypes = (w.HANDLE, w.INT, w.LPVOID, w.DWORD)
kernel.CloseHandle.argtypes = (w.HANDLE,)
kernel.ReplaceFileW.argtypes = (w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, w.DWORD, w.LPVOID, w.LPVOID)
DEVICE = re.compile(r"(?:CON|CONIN\$|CONOUT\$|PRN|AUX|NUL|(?:LPT|COM)[0-9¹²³])(?: *\..*)?", re.I)
FILE_READ_ATTRIBUTES, GENERIC_READ, GENERIC_WRITE = 0x80, 0x80000000, 0x40000000
SHARE_READ, SHARE_WRITE = 1, 2
OPEN_EXISTING, OPEN_ALWAYS = 3, 4
OPEN_REPARSE_POINT, BACKUP_SEMANTICS = 0x00200000, 0x02000000
FILE_ATTRIBUTE_TAG_INFO, FILE_TYPE_DISK = 9, 1


def component(name):
    """Reject names Windows can reinterpret as a drive, device, stream or alias."""
    return (bool(name) and not name.endswith((" ", ".")) and not DEVICE.fullmatch(name)
            and not any(ord(c) < 32 or c in ':<>?*"|/\\' for c in name))


def local(path):
    """An ordinary drive path. Refuse UNC paths and drive-relative names."""
    raw = os.fspath(path)
    drive, tail = os.path.splitdrive(raw.replace("/", "\\"))
    if (drive and (not re.fullmatch("[A-Za-z]:", drive) or not tail.startswith("\\"))
            or any(part not in ("", ".", "..") and not component(part)
                   for part in tail.split("\\"))):
        raise OSError(errno.EINVAL, "expected a local path", raw)
    absolute = Path(os.path.abspath(raw))
    if not re.fullmatch("[A-Za-z]:", absolute.drive) or not all(map(component, absolute.parts[1:])):
        raise OSError(errno.EINVAL, "invalid Windows path", raw)
    return absolute


def reparse(path):
    try:
        return bool(os.lstat(path).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    except FileNotFoundError:
        return False


def unlinked(path):
    """Reject a link anywhere in a path, even for a file that doesn't exist yet."""
    full = local(path)
    if any(reparse(part) for part in (*reversed(full.parents), full)):
        raise OSError(errno.EINVAL, "expected a path without reparse points", str(full))
    return full


def handle(path, *, folder=False, update=False):
    # FILE_FLAG_OPEN_REPARSE_POINT opens the link itself. No FILE_SHARE_DELETE,
    # so a checked component cannot be renamed away during the rest of the walk.
    flags = OPEN_REPARSE_POINT | (BACKUP_SEMANTICS if folder else 0)
    access = FILE_READ_ATTRIBUTES if folder else GENERIC_READ | (GENERIC_WRITE if update else 0)
    share = SHARE_READ | (SHARE_WRITE if folder or update else 0)
    opened = kernel.CreateFileW("\\\\?\\" + str(path), access, share, None, OPEN_ALWAYS if update else OPEN_EXISTING, flags, None)
    if opened == w.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        info = (w.DWORD * 2)()
        if not kernel.GetFileInformationByHandleEx(opened, FILE_ATTRIBUTE_TAG_INFO, info, ctypes.sizeof(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        if (kernel.GetFileType(opened) != FILE_TYPE_DISK or info[0] & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or bool(info[0] & stat.FILE_ATTRIBUTE_DIRECTORY) != folder):
            raise OSError(errno.EINVAL, "expected a regular path without reparse points", str(path))
        return opened
    except BaseException:
        kernel.CloseHandle(opened)
        raise


@contextmanager
def directory(path):
    full, pinned = local(path), []
    try:
        for part in (*reversed(full.parents), full):
            pinned.append(handle(part, folder=True))
        yield full
    finally:
        for opened in reversed(pinned):
            kernel.CloseHandle(opened)


@contextmanager
def parents(path):
    full = local(path)
    if not full.name:
        raise OSError(errno.EINVAL, "expected a file name", str(full))
    with directory(full.parent):
        yield full


def regular(path, *, update=False):
    """Return a binary fd. The caller closes it. Only Focus's --seen file uses OPEN_ALWAYS."""
    with parents(path) as full:
        opened = handle(full, update=update)
        try:
            return msvcrt.open_osfhandle(opened, os.O_BINARY | (os.O_RDWR if update else os.O_RDONLY))
        except BaseException:
            kernel.CloseHandle(opened)
            raise


def read(path, size=-1):
    with open(regular(path), "rb") as stream:
        return stream.read(size)


def replace(draft, path):
    """Keep the original file's access control list. Refuse to ignore metadata merge errors."""
    with parents(path) as full:
        draft = local(draft)
        if draft.parent != full.parent or reparse(draft) or reparse(full):
            raise OSError(errno.EINVAL, "invalid replacement", str(full))
        if not kernel.ReplaceFileW(str(full), str(draft), None, 0, None, None):
            raise ctypes.WinError(ctypes.get_last_error())
