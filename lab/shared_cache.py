"""Private, bounded records for source proofs, solver identities and pure tests.

Only trust the owner. Checksums catch damage, not a forged verdict.
See design/shared-cache.md for the inputs and the publication protocol.
"""

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import sys
import time
from contextlib import contextmanager, suppress

SUPPORTED = sys.platform.startswith("linux") or sys.platform == "darwin"
if SUPPORTED:
    import fcntl

CACHE_VERSION = "v2"
CACHE_FORMAT = b"SlopB01\n"
HASH_DOMAIN = f"sloplang.shared.{CACHE_VERSION}"
HEADER = struct.Struct(">8s32s32s")
LOCK = ".slop-store.lock"
NAME = r"slop-(?:proof|module|solver|test)-[0-9a-f]{64}\.cache"
BLOB_NAME = re.compile(NAME)
TEMP_NAME = re.compile(rf"\.{NAME}\.[0-9a-f]{{20}}")
USAGE = "user.sloplang.usage"


def identity(meta):
    return meta.st_dev, meta.st_ino, meta.st_ctime_ns, meta.st_mtime_ns, meta.st_size


def fingerprint(domain, *parts):
    """Length-prefix even the domain. JSON distinguishes types and nested lists."""
    h = hashlib.blake2s()
    for part in (HASH_DOMAIN, CACHE_FORMAT.hex(), domain, *parts):
        data = json.dumps(part, ensure_ascii=True, separators=(",", ":")).encode()
        h.update(struct.pack(">Q", len(data)))
        h.update(data)
    return h.hexdigest()


def cache_directory(directory=None):
    if directory is not None:
        return Path(directory)
    if "SLOP_CACHE_DIR" in os.environ:
        path = Path(os.environ["SLOP_CACHE_DIR"])
        return path if path.is_absolute() else None
    if not SUPPORTED:
        return None
    base = Path(os.environ.get("XDG_CACHE_HOME", ""))
    if not base.is_absolute():
        base = Path(os.environ.get("HOME", "")) / ".cache"
    return base / "sloplang" / CACHE_VERSION if base.is_absolute() else None


def private(meta):
    return meta.st_uid == os.geteuid() and not meta.st_mode & 0o077


def private_file(meta):
    return stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1 and private(meta)


def check_directory(fd):
    meta = os.fstat(fd)
    if (meta.st_uid not in (0, os.geteuid()) or
            meta.st_mode & 0o022 and not meta.st_mode & stat.S_ISVTX):
        raise OSError("unsafe cache parent")
    try:
        os.stat(".git", dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return
    raise OSError("cache in a checkout")


def open_directory(path):
    # No resolve()/open() race and no mkdir through a symlink, even if
    # only an ancestor of the configured path is a link.
    if not path.is_absolute() or ".." in path.parts or ".git" in path.parts:
        raise OSError("expected a cache outside a checkout")
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    fd = os.open("/", flags)
    try:
        check_directory(fd)
        for part in path.parts[1:]:
            with suppress(FileExistsError):
                os.mkdir(part, mode=0o700, dir_fd=fd)
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
            check_directory(fd)
        if not private(os.fstat(fd)):
            raise OSError("expected a private directory")
        return fd
    except BaseException:
        os.close(fd)
        raise


class BlobStore:
    """The caller determines the exact payload size before opening a record."""

    def __init__(self, path):
        self.fd = self.guard = None
        self.limit = int(float(os.environ.get("SLOP_CACHE_MAX_GB", "1")) * (1 << 30))
        if not SUPPORTED or self.limit <= 0:
            raise OSError("cache disabled")
        self.fd = open_directory(path)
        try:
            try:
                self.guard = self.open(LOCK, os.O_RDWR | os.O_CREAT)
            except FileNotFoundError:
                # Concurrent creators on APFS can see ENOENT after another
                # writer wins. Open only an existing, checked lock on retry.
                if sys.platform != "darwin":
                    raise
                self.guard = self.open(LOCK, os.O_RDWR)
        except BaseException:
            self.close()
            raise

    def close(self):
        for fd in (self.guard, self.fd):
            if fd is not None:
                os.close(fd)
        self.guard = self.fd = None

    def open(self, name, flags=os.O_RDONLY):
        fd = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=self.fd)
        try:
            self.check(fd, name)
            return fd
        except BaseException:
            os.close(fd)
            raise

    def check(self, fd, name):
        meta = os.fstat(fd)
        if not private_file(meta) or not os.path.samestat(meta, os.stat(name, dir_fd=self.fd, follow_symlinks=False)):
            raise OSError("expected a private regular file")
        return meta

    @contextmanager
    def exclusive(self):
        # Never sleep on another writer's solver or on a stranded lock.
        deadline = time.monotonic() + 0.25
        while True:
            self.check(self.guard, LOCK)
            try:
                fcntl.flock(self.guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.005)
        try:
            self.check(self.guard, LOCK)
            yield
        finally:
            fcntl.flock(self.guard, fcntl.LOCK_UN)

    @staticmethod
    def name(kind, key):
        name = f"slop-{kind}-{key}.cache"
        if not BLOB_NAME.fullmatch(name):
            raise ValueError("invalid cache key")
        return name

    @staticmethod
    def checksum(kind, key, payload):
        return bytes.fromhex(fingerprint("record", kind, key, payload.hex()))

    def read(self, kind, key, size):
        name = self.name(kind, key)
        try:
            fd = self.open(name)
        except FileNotFoundError:
            return None
        with os.fdopen(fd, "rb") as stream:
            length = HEADER.size + size
            if os.fstat(fd).st_size != length:
                raise ValueError("wrong record size")
            data = stream.read(length + 1)
            if len(data) != length:
                raise ValueError("incomplete record")
            magic, saved, checksum = HEADER.unpack_from(data)
            payload = data[HEADER.size:]
            if magic != CACHE_FORMAT or saved.hex() != key or checksum != self.checksum(kind, key, payload):
                raise ValueError("corrupt record")
            self.check(fd, name)
            with suppress(OSError):
                os.utime(fd)
            return payload

    def replace(self, name, data):
        tmp = f".{name}.{os.urandom(10).hex()}"
        fd = self.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with os.fdopen(fd, "wb", closefd=False) as stream:
                stream.write(data)
            meta = self.check(fd, tmp)
            if meta.st_size != len(data):
                raise OSError("incomplete write")
            with suppress(FileNotFoundError):
                if not private_file(os.stat(name, dir_fd=self.fd, follow_symlinks=False)):
                    raise OSError("unsafe destination")
            os.replace(tmp, name, src_dir_fd=self.fd, dst_dir_fd=self.fd)
            return max(meta.st_size, meta.st_blocks * 512, meta.st_blksize)
        finally:
            with suppress(OSError):
                self.check(fd, tmp)
                os.unlink(tmp, dir_fd=self.fd)
            os.close(fd)

    def discard(self, name, meta):
        fd = self.open(name)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if identity(self.check(fd, name)) == identity(meta):
                os.unlink(name, dir_fd=self.fd)
                return True
            return False
        finally:
            os.close(fd)

    def usage(self):
        """An upper bound for eviction only. Never use it to answer a lookup."""
        if hasattr(os, "getxattr"):
            with suppress(OSError, ValueError, TypeError):
                data = os.getxattr(self.guard, USAGE)
                if len(data) == 40:
                    size = int.from_bytes(data[:8], "big")
                    if data[8:].hex() == fingerprint("usage", identity(os.fstat(self.fd)), size):
                        return size
        return None

    def remember(self, size):
        # A crash or a directory edit by another implementation invalidates
        # the hint. Filesystems without user attributes keep the full scan.
        if hasattr(os, "setxattr"):
            with suppress(OSError, OverflowError, TypeError):
                key = fingerprint("usage", identity(os.fstat(self.fd)), size)
                os.setxattr(self.guard, USAGE, size.to_bytes(8, "big") + bytes.fromhex(key))

    def trim(self):
        cutoff = time.time() - 86400
        total = 0
        candidates = []
        temporary = False
        # On Btrfs, rewind the directory fd to see the blobs just published.
        os.lseek(self.fd, 0, os.SEEK_SET)
        with os.scandir(self.fd) as items:
            for item in items:
                blob = BLOB_NAME.fullmatch(item.name)
                if not blob and not TEMP_NAME.fullmatch(item.name):
                    continue
                with suppress(OSError):
                    meta = item.stat(follow_symlinks=False)
                    if not private_file(meta):
                        continue
                    if blob:
                        cost = max(meta.st_size, meta.st_blocks * 512)
                        total += cost
                        candidates.append((meta.st_mtime_ns, item.name, cost, meta))
                    else:
                        temporary = True
                        if meta.st_mtime <= cutoff:
                            self.discard(item.name, meta)
        if total > self.limit:
            for _, name, cost, meta in sorted(candidates):
                with suppress(OSError):
                    if self.discard(name, meta):
                        total -= cost
                        if total <= self.limit:
                            break
        if not temporary:
            self.remember(total)

    def publish(self, entries):
        with self.exclusive():
            total = self.usage()
            try:
                for kind, key, payload in entries:
                    header = HEADER.pack(CACHE_FORMAT, bytes.fromhex(key), self.checksum(kind, key, payload))
                    size = self.replace(self.name(kind, key), header + payload)
                    if total is not None:
                        # Count replacements twice. This can only bring the
                        # next scan forward. Evict from a fresh listing.
                        total += size
            except BaseException:
                self.trim()
                raise
            if total is None or total > self.limit:
                self.trim()
            else:
                self.remember(total)
