"""Disposable, private records shared by worktrees on the same host.

Only trust the owner. Checksums catch damage, not a forged verdict.
See design/shared-cache.md for the inputs and the publication protocol.
"""

import ctypes
import hashlib
import json
import mmap
import os
import re
import secrets
import shutil
import stat
import struct
import sys
import time
from contextlib import contextmanager, suppress
from importlib.util import cache_from_source, find_spec
from pathlib import Path

SUPPORTED = sys.platform.startswith("linux") or sys.platform == "darwin"
if SUPPORTED:
    import fcntl

CACHE_FORMAT = b"SlopB01\n"
HASH_DOMAIN = "sloplang.shared.v1"
HEADER = struct.Struct(">8s32s32s")
VERDICT = struct.Struct(">IB")  # obligation count, vacuous postcondition
LOCK = ".slop-store.lock"
NAME = r"slop-(?:proof|solver|test)-[0-9a-f]{64}\.cache"
BLOB_NAME = re.compile(NAME)
TEMP_NAME = re.compile(rf"\.{NAME}\.[0-9a-f]{{20}}")


def identity(meta):
    return meta.st_dev, meta.st_ino, meta.st_ctime_ns, meta.st_mtime_ns, meta.st_size


def verifier():
    """Identify every Python file that a proof can use, including the bindings of Z3."""
    # A list of the modules in use would go stale. Take all but the tests.
    solver = find_spec("z3")
    folders = [Path(__file__).parent, *map(Path, solver and solver.submodule_search_locations or ())]
    try:
        return {path: identity(path.stat()) for folder in folders for path in sorted(folder.glob("[!.]*.py"))
                if not path.name.startswith("test_")}
    except OSError:
        return None


# A running verifier keeps the modules it has loaded after an update and
# takes any others from the new version. Record the files before Python
# reads them. Compare them again before trusting or saving a result.
LOADED = verifier()


def unchanged():
    return verifier() == LOADED


def stale_bytecode(path, meta):
    """Can Python run the bytecode of an older file in place of this one?"""
    # It compares only the size and the time in seconds, so an edit that is
    # undone within a second can leave its bytecode behind.
    try:
        with open(cache_from_source(path), "rb") as stream:
            header = stream.read(16)
            written = os.fstat(stream.fileno()).st_mtime_ns
    except OSError:
        return False
    current = struct.pack("<III", 0, int(meta.st_mtime) & 0xFFFFFFFF, meta.st_size & 0xFFFFFFFF)
    return header[4:] == current and written < meta.st_mtime_ns


def fingerprint(domain, *parts):
    """Length-prefix even the domain. JSON distinguishes types and nested lists."""
    h = hashlib.blake2s()
    for part in (HASH_DOMAIN, CACHE_FORMAT.hex(), domain, *parts):
        data = json.dumps(part, ensure_ascii=True, separators=(",", ":")).encode()
        h.update(struct.pack(">Q", len(data)))
        h.update(data)
    return h.hexdigest()


def term(node, source):
    # Program.declares also sees unused declarations outside the proof
    # tree. Record negative lookups as well as successful ones. Keep the
    # spelling comparison in Check.empty_range without storing offsets.
    extra = []
    if node.kind in ("call", "arm"):
        from .contracts import declared_names
    if node.kind == "call" and node.args:
        extra.append(node.args[0].text in declared_names(source))
    if node.kind == "arm" and len(node.args) == 3:
        extra.append(node.args[1].text in declared_names(source))
    if node.kind == "call" and len(node.args) == 4 and node.args[0].text == "all":
        _, lo, hi, _ = node.args
        extra.append(source[lo.start:lo.end] == source[hi.start:hi.end])
    return [node.kind, node.ty, node.text, *extra, *(term(child, source) for child in node.args)]


def mapping_matches(stream, device, inode):
    # On Btrfs a subvolume can have a different stat device from the
    # filesystem identifier in /proc/self/maps. Check a one-page mapping
    # of this open file in the same namespace as the loaded image.
    with mmap.mmap(stream.fileno(), 1, access=mmap.ACCESS_COPY) as probe:
        address = ctypes.addressof(ctypes.c_char.from_buffer(probe))
        for line in Path("/proc/self/maps").read_bytes().splitlines():
            bounds, _, _, dev, ino, *_ = line.split(None, 5)
            start, end = bounds.split(b"-")
            if int(start, 16) <= address < int(end, 16):
                return (dev, ino) == (device, inode)
    return False


def darwin_solver_image():
    """Match the loaded Mach-O header to the file the kernel actually mapped."""
    lib = ctypes.CDLL(None)
    try:
        name = lib._dyld_get_image_name
        header = lib._dyld_get_image_header
        count_images = lib._dyld_image_count
        proc_info = lib.proc_pidinfo
        sysctl = lib.sysctlbyname
    except AttributeError as exc:
        raise OSError("cannot inspect loaded images") from exc
    name.restype = ctypes.c_char_p
    header.restype = ctypes.c_void_p
    count = count_images()
    images = []
    for index in range(count):
        path = name(index)
        if path and re.fullmatch(rb"libz3(?:\.[0-9]+)*\.dylib", os.path.basename(path)):
            images.append((path, header(index)))
    if len(images) != 1 or count != count_images():
        raise OSError("cannot identify the loaded Z3 image")
    path, address = images[0]
    if not address or not os.path.isabs(path):
        raise OSError("missing Z3 image")
    # sys/proc_info.h, PROC_PIDREGIONPATHINFO. The 64-bit Darwin layout
    # ends proc_regioninfo with address and size, followed by vinfo_stat.
    region = ctypes.create_string_buffer(1272)
    if proc_info(os.getpid(), 8, ctypes.c_uint64(address), region, len(region)) != len(region):
        raise OSError("cannot inspect the mapped Z3 image")
    start, size, device, inode = struct.unpack_from("=80xQQI4xQ", region)
    if not start <= address < start + size or not inode:
        raise OSError("unidentified Z3 mapping")
    boot = ctypes.create_string_buffer(64)
    n = ctypes.c_size_t(len(boot))
    if sysctl(b"kern.bootsessionuuid", boot, ctypes.byref(n), None, 0) or not boot.value:
        raise OSError("cannot identify this boot")
    return path, device, inode, boot.value.decode("ascii")


def linux_solver_image():
    images = set()
    for line in Path("/proc/self/maps").read_bytes().splitlines():
        fields = line.split(None, 5)
        if len(fields) == 6 and os.path.basename(fields[-1]).startswith(b"libz3.so"):
            images.add(tuple(fields[3:]))
    if len(images) != 1:
        raise OSError("cannot identify the loaded Z3 image")
    dev, ino, path = images.pop()
    device = os.makedev(*(int(n, 16) for n in dev.split(b":")))
    return path, device, int(ino), Path("/proc/sys/kernel/random/boot_id").read_text(), (dev, ino)


def solver_build(store=None):
    # The Python bindings can load a different shared library from the one
    # in their package. Pin the actual local build without reading its many
    # megabytes on each hit. If its identity is unclear, bypass the cache.
    import z3
    version = z3.get_full_version()
    if sys.platform == "darwin":
        path, device, inode, boot = darwin_solver_image()
        mapping = None
    else:
        path, device, inode, boot, mapping = linux_solver_image()
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        meta = os.fstat(fd)
        if (not stat.S_ISREG(meta.st_mode) or not meta.st_size or meta.st_ino != inode or
                (meta.st_dev != device and (mapping is None or not mapping_matches(stream, *mapping)))):
            raise OSError("Z3 image changed")
        # Separate venvs can install identical libraries at different inodes.
        # Memoize the bytes' digest only for this boot and unchanged open image.
        key = fingerprint("image", boot, identity(meta))
        value = None
        if store:
            with suppress(ValueError):
                value = store.read("solver", key, 32)
        if value is None:
            value = hashlib.file_digest(stream, "blake2s").digest()
            if identity(os.fstat(fd)) != identity(meta):
                raise OSError("Z3 image changed")
            if store:
                store.publish([("solver", key, value)])
    return version, value.hex()


def profile(compiler, program, solver, store, target):
    """Inputs common to all functions, including record layout in field order."""
    import z3

    exe = shutil.which(compiler)
    if not exe or not solver:
        raise OSError("expected an identifiable compiler and a Z3 proof")
    if LOADED is None or Path(z3.__file__) not in LOADED:
        raise OSError("cannot identify the verifier")
    with open(exe, "rb") as stream:
        compiler_digest = hashlib.file_digest(stream, "blake2s").hexdigest()
    implementation = []
    for path in LOADED:
        with path.open("rb") as stream:
            implementation.append((path.parent.name, path.name, hashlib.file_digest(stream, "blake2s").hexdigest()))
            if stale_bytecode(path, os.fstat(stream.fileno())):
                raise OSError("Python may be running an older verifier")
    if not unchanged():
        raise OSError("the verifier changed after it was loaded")
    verifier_digest = fingerprint("verifier", implementation, sys.version, sys.flags.optimize)
    # Resolution, including missing files, happens before every lookup. The
    # native import_graph digest embeds absolute paths. Use the current
    # module ordinals and resolved symbols instead.
    layouts = [(name, record.file, record.private, term(record.node, program.sources[record.file]))
               for name, record in program.layouts.items()]
    data = program.data
    return fingerprint("proof-context", compiler_digest, verifier_digest, "z3", solver_build(store), solver,
                       sorted((k, v) for k, v in os.environ.items() if k.startswith("Z3_")),
                       target, sys.platform, os.uname().machine, data["proof_ir"], data["usize_bits"],
                       len(program.sources), layouts, sorted(set(program.recursive.values())),
                       sorted(program.unused), program.frame_budget,
                       program.types.cache_key(), program.output.cache_key(), program.static.cache_key(),
                       program.storage, program.typed_slices, program.writable_slices, program.byte_terms,
                       program.specialized, "count_byte" in program.called_names,
                       sorted(program.dispatchers), sorted(program.supervisors),
                       program.results, program.options, program.visible_option,
                       [(name, list(cases.items())) for name, cases in program.unions.items()], program.visible_unions,
                       [(name, term(node, b"")) for name, node in program.markers.items()])


def cache_directory(directory=None):
    if directory is not None:
        return Path(directory)
    if "SLOP_CACHE_DIR" in os.environ:
        path = Path(os.environ["SLOP_CACHE_DIR"])
        return path if path.is_absolute() else None
    base = Path(os.environ.get("XDG_CACHE_HOME", ""))
    if not base.is_absolute():
        base = Path(os.environ.get("HOME", "")) / ".cache"
    return base / "sloplang/v1" if base.is_absolute() else None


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
    """The only files read here have small, fixed-size payloads."""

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
        tmp = f".{name}.{secrets.token_hex(10)}"
        fd = self.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with os.fdopen(fd, "wb", closefd=False) as stream:
                stream.write(data)
            if self.check(fd, tmp).st_size != len(data):
                raise OSError("incomplete write")
            with suppress(FileNotFoundError):
                if not private_file(os.stat(name, dir_fd=self.fd, follow_symlinks=False)):
                    raise OSError("unsafe destination")
            os.replace(tmp, name, src_dir_fd=self.fd, dst_dir_fd=self.fd)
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

    def trim(self):
        cutoff = time.time() - 86400
        total = 0
        candidates = []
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
                    elif meta.st_mtime <= cutoff:
                        self.discard(item.name, meta)
        if total > self.limit:
            for _, name, cost, meta in sorted(candidates):
                with suppress(OSError):
                    if self.discard(name, meta):
                        total -= cost
                        if total <= self.limit:
                            break

    def publish(self, entries):
        with self.exclusive():
            try:
                for kind, key, payload in entries:
                    header = HEADER.pack(CACHE_FORMAT, bytes.fromhex(key), self.checksum(kind, key, payload))
                    self.replace(self.name(kind, key), header + payload)
            finally:
                self.trim()


class ProofCache:
    def __init__(self, directory, compiler):
        self.directory = directory
        self.compiler = compiler
        self.target = "native"
        self.store = None

    def __enter__(self):
        return self if self.directory is not None else None

    def __exit__(self, *exc):
        self.close()

    def close(self):
        if self.store is not None:
            self.store.close()
            self.store = None

    def prepare(self, program, solver):
        self.close()
        self.entries = []
        self.reason = "unavailable"
        self.enabled = self.stored = False
        if not solver or "import_graph" not in program.data:
            return
        try:
            self.store = BlobStore(Path(self.directory).absolute())
            self.context = profile(self.compiler, program, solver, self.store, self.target)
            self.keys(program)
        except (OSError, ValueError, OverflowError, RecursionError):
            self.close()
            return
        self.enabled = True
        self.reason = "empty"

    def keys(self, program):
        self.interfaces = {}
        self.bodies = {}
        for name, fn in program.functions.items():
            source = program.sources[fn.file]
            self.bodies[name] = fingerprint("body", term(fn.body, source))
            self.interfaces[name] = fingerprint(
                "signature", fn.file, fn.public, fn.effects, fn.template, fn.substitution,
                [term(n, source) for n in fn.node.args[:-1]],
                self.bodies[name] if (name in program.static.expressions or name in program.static.helpers
                                      or name in program.definitions) else None)
        # Equation dependencies are acyclic, even in recursive programs.
        for name in program.equations.order:
            deps = program.equations.header[name]
            if name in program.definitions:
                # The body is its meaning. That includes the functions it calls.
                deps = (*deps, *(other for other in program.runtime_calls[name] if other != name))
            if deps:
                self.interfaces[name] = fingerprint("equation", self.interfaces[name],
                                                    [self.interfaces[d] for d in deps])
        # A recursive proof can use another member's induction hypothesis.
        # Bind the entire group to one simultaneous proof, including every
        # member's outgoing assumptions. Never mix two versions of a cycle.
        self.groups = {}
        for group in set(program.recursive.values()):
            members = [self.key(program, name, program.runtime_calls[name]) for name in sorted(group)]
            self.groups.update(dict.fromkeys(group, fingerprint("induction", members)))

    def key(self, program, name, calls):
        return fingerprint("proof", self.context, self.interfaces[name], self.bodies[name],
                           [self.interfaces[d] for d in calls],
                           [self.interfaces[site.text] for site in program.equations.sites[name]],
                           name in program.check_slots, self.groups.get(name))

    def lookup(self, program, fn, calls):
        key = None
        saved = None
        # Rebuild checked expressions and the facts learned from recursive definitions.
        if self.enabled and fn.symbol not in program.static.expressions and fn.symbol not in program.definitions:
            key = self.key(program, fn.symbol, calls)
            try:
                payload = self.store.read("proof", key, VERDICT.size)
                if payload is not None:
                    obligations, vacuous = VERDICT.unpack(payload)
                    if obligations < len(fn.post) or vacuous > 1 or (vacuous and not fn.post):
                        raise ValueError("invalid verdict")
                    saved = fn.report(program, obligations, bool(vacuous))
                    if self.reason == "empty":
                        self.reason = "functions"
            except ValueError:
                self.reason = "corrupt"
            except OSError:
                self.enabled = False
                self.reason = "unavailable"
        self.entries.append((key, saved is not None))
        return saved

    def publish(self, reports):
        # Only reached after the final source revision check, when all
        # functions have passed. Failed edits cannot displace a valid proof.
        if not self.enabled:
            return
        pending = [("proof", key, VERDICT.pack(report["obligations"], "warning" in report))
                   for (key, hit), report in zip(self.entries, reports, strict=True) if key and not hit]
        if pending and unchanged():
            try:
                self.store.publish(pending)
                self.stored = True
            except OSError:
                pass

    def stats(self, reports):
        reused = sum(hit for _, hit in self.entries)
        checked = len(reports) - reused
        state = ("bypass" if not self.enabled else "hit" if not checked else
                 "partial" if reused else "miss")
        return {"cache": state, "reason": self.reason, "checked": checked, "reused": reused,
                "stored": self.stored,
                "functions": [{"file": row["file"], "name": row["name"], "reused": hit}
                              for (_, hit), row in zip(self.entries, reports, strict=True)]}
