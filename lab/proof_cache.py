"""Private, opt-in cache of successful Focus proof checks.

One atomic snapshot per entry file. Store no solver expressions, source,
diagnostics or executable code. The checksum detects damaged data only.
Just like the native build cache, the directory must have a trusted owner.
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
from contextlib import suppress
from importlib.util import cache_from_source, find_spec
from pathlib import Path

if sys.platform.startswith("linux"):
    import fcntl

MAGIC = b"SlopP01\n"
LIMIT = 16 * 1024 * 1024
# Version, checksum over the context and rows, shared context fingerprint.
HEADER = struct.Struct(">8s32s32s")
# Function fingerprint, obligation count, vacuous postcondition.
ROW = struct.Struct(">32sIB")
TEMP_NAME = re.compile(r"\.slop-proof-[0-9a-f]{64}\.cache\.[0-9a-f]{20}")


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


def digest(value):
    return hashlib.blake2s(value).digest()


def fingerprint(*parts):
    return digest(json.dumps(parts, ensure_ascii=True, separators=(",", ":")).encode())


def term(node):
    # Offsets locate errors only. Preserve tree shape, resolved names,
    # implicit receivers, inferred types, constants and operator order.
    return [node.kind, node.ty, node.text, *map(term, node.args)]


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


def solver_build():
    # The Python bindings can load a different shared library from the one
    # in their package. Pin the actual local build without reading its many
    # megabytes on each hit. If its identity is unclear, bypass the cache.
    import z3
    version = z3.get_full_version()
    images = set()
    for line in Path("/proc/self/maps").read_bytes().splitlines():
        fields = line.split(None, 5)
        if len(fields) == 6 and os.path.basename(fields[-1]).startswith(b"libz3.so"):
            images.add(tuple(fields[3:]))
    if len(images) != 1:
        raise OSError("cannot identify the loaded Z3 image")
    dev, ino, path = images.pop()
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        meta = os.fstat(fd)
        device = os.makedev(*(int(n, 16) for n in dev.split(b":")))
        if (not stat.S_ISREG(meta.st_mode) or not meta.st_size or meta.st_ino != int(ino) or
                (meta.st_dev != device and not mapping_matches(stream, dev, ino))):
            raise OSError("Z3 image changed")
    return version, identity(meta)


def profile(compiler, program, solver):
    """Inputs common to all functions, including record layout in field order."""
    import z3
    exe = shutil.which(compiler)
    if not exe:
        raise OSError("cannot identify the compiler")
    if LOADED is None or Path(z3.__file__) not in LOADED:
        raise OSError("cannot identify the verifier")
    implementation = []
    for path in (exe, *LOADED):
        with open(path, "rb") as stream:
            implementation.append(hashlib.file_digest(stream, "blake2s").hexdigest())
            if path != exe and stale_bytecode(path, os.fstat(stream.fileno())):
                raise OSError("Python may be running an older verifier")
    if not unchanged():
        raise OSError("the verifier changed after it was loaded")
    data = program.data
    # A changed invariant can affect every consumer, even through a nested
    # field or a callee with an unchanged signature and postcondition.
    layouts = [(name, record.file, record.private, term(record.node))
               for name, record in program.layouts.items()]
    return fingerprint(implementation, sys.version, solver_build(), solver, data["proof_ir"],
                       data["usize_bits"], data["import_graph"], program.paths, layouts,
                       sorted(set(program.recursive.values())), program.frame_budget, program.types.cache_key(),
                       program.output.cache_key(), program.static.cache_key(), program.storage is not None,
                       sorted(program.dispatchers), sorted(program.supervisors),
                       program.results, program.options, program.visible_option,
                       [(name, list(cases.items())) for name, cases in program.unions.items()], program.visible_unions,
                       [(name, term(node)) for name, node in program.markers.items()])


def private(meta):
    return meta.st_uid == os.geteuid() and not meta.st_mode & 0o077


def private_file(meta):
    return stat.S_ISREG(meta.st_mode) and meta.st_nlink <= 1 and private(meta)


class ProofCache:
    def __init__(self, directory, compiler):
        self.directory = directory
        self.compiler = compiler
        self.fd = None

    def __enter__(self):
        return self if self.directory is not None else None

    def __exit__(self, *exc):
        self.close()

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def prepare(self, program, solver):
        self.close()
        self.prior = {}
        self.entries = []
        self.reason = "unavailable"
        self.enabled = self.stored = False
        if not sys.platform.startswith("linux") or "import_graph" not in program.data:
            return
        try:
            self.context = profile(self.compiler, program, solver)
            self.slot = "slop-proof-" + digest(os.fsencode(program.paths[0])).hex() + ".cache"
            path = Path(self.directory)
            path.mkdir(mode=0o700, exist_ok=True)
            self.fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            if not private(os.fstat(self.fd)):
                return
            self.load()
        except OSError:
            return
        self.enabled = True
        # A caller sees signatures, effects and contracts. The dependency
        # walk checks each implementation separately before any of its users.
        self.interfaces = {
            fn.symbol: fingerprint(fn.file, fn.public, fn.effects, fn.template, fn.substitution,
                                   list(map(term, fn.node.args[:-1])),
                                   term(fn.body) if fn.symbol in program.static.expressions else None).hex()
            for fn in program.functions.values()
        }
        # A visible equation can depend on other equations. Fold those
        # interfaces into the caller's key in dependency order. A local
        # proof in the body still belongs only to the function itself.
        for name in program.equations.order:
            deps = program.equations.header[name]
            if deps:
                self.interfaces[name] = fingerprint(self.interfaces[name], [self.interfaces[d] for d in deps]).hex()

    def load(self):
        try:
            fd = os.open(self.slot, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=self.fd)
        except FileNotFoundError:
            self.reason = "empty"
            return
        with os.fdopen(fd, "rb") as stream:
            meta = os.fstat(fd)
            if not private_file(meta):
                raise OSError("expected a private file")
            self.reason = "corrupt"
            if not HEADER.size < meta.st_size <= LIMIT or (meta.st_size - HEADER.size) % ROW.size:
                return
            data = stream.read(meta.st_size)
        if len(data) != meta.st_size:
            return
        magic, checksum, context = HEADER.unpack_from(data)
        rows = data[HEADER.size:]
        if magic != MAGIC or digest(context + rows) != checksum:
            return
        if context != self.context:
            self.reason = "context"
            return
        prior = {}
        for key, obligations, vacuous in ROW.iter_unpack(rows):
            if key in prior or vacuous > 1:
                return
            prior[key] = (obligations, bool(vacuous))
        self.prior = prior
        self.reason = "functions"

    def lookup(self, program, fn, calls):
        key = None
        if self.enabled:
            # An editor proof may have checked a partial contract. A
            # deployed function with several writable parameters needs
            # evidence that its contract constrains each one separately.
            key = fingerprint(self.interfaces[fn.symbol], term(fn.body),
                              [self.interfaces[name] for name in calls],
                              [self.interfaces[site.text] for site in program.equations.sites[fn.symbol]],
                              fn.symbol in program.check_slots)
        # An inline function supplies its expression to callers. The cache
        # stores a verdict, so rebuild the checked term on each run.
        saved = None if fn.symbol in program.static.expressions else self.prior.get(key)
        if saved and (saved[0] < len(fn.post) or (saved[1] and not fn.post)):
            saved = None
        self.entries.append((key, saved is not None))
        if saved is None:
            return None
        obligations, vacuous = saved
        return fn.report(program, obligations, vacuous)

    def publish(self, reports):
        # Only reached after the final source revision check, and only if
        # the entire dependency graph succeeded. Keep the last good file
        # on an invalid edit, a failed solver query or a short write.
        if not self.enabled or all(reused for _, reused in self.entries):
            return
        if HEADER.size + ROW.size * len(reports) > LIMIT:
            return
        rows = b"".join(ROW.pack(key, report["obligations"], "warning" in report)
                        for (key, _), report in zip(self.entries, reports, strict=True))
        header = HEADER.pack(MAGIC, digest(self.context + rows), self.context)
        try:
            if not unchanged():
                return
            self.replace(header + rows)
        except OSError:
            return
        self.stored = True

    def sweep(self):
        # Only a publisher scans the directory. A paused writer may have
        # an old mtime, so take a nonblocking lock and recheck the inode.
        cutoff = time.time() - 86400
        with os.scandir(self.fd) as items:
            for item in items:
                if not TEMP_NAME.fullmatch(item.name):
                    continue
                with suppress(OSError):
                    meta = item.stat(follow_symlinks=False)
                    if not private_file(meta) or meta.st_mtime > cutoff:
                        continue
                    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                    fd = os.open(item.name, flags, dir_fd=self.fd)
                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        locked = os.fstat(fd)
                        if (os.path.samestat(meta, locked) and private_file(locked)
                                and locked.st_nlink == 1 and locked.st_mtime <= cutoff):
                            os.unlink(item.name, dir_fd=self.fd)
                    finally:
                        os.close(fd)

    def replace(self, data):
        with suppress(OSError):
            self.sweep()
        tmp = f".{self.slot}.{secrets.token_hex(10)}"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=self.fd)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with os.fdopen(fd, "wb", closefd=False) as stream:
                stream.write(data)
            with suppress(FileNotFoundError):
                if not private_file(os.stat(self.slot, dir_fd=self.fd, follow_symlinks=False)):
                    raise OSError("expected a private file")
            os.replace(tmp, self.slot, src_dir_fd=self.fd, dst_dir_fd=self.fd)
        finally:
            os.close(fd)
            with suppress(FileNotFoundError):
                os.unlink(tmp, dir_fd=self.fd)

    def stats(self, reports):
        reused = sum(hit for _, hit in self.entries)
        checked = len(reports) - reused
        state = ("bypass" if not self.enabled else "hit" if not checked else
                 "partial" if reused else "miss")
        return {"cache": state, "reason": self.reason, "checked": checked, "reused": reused,
                "stored": self.stored,
                "functions": [{"file": row["file"], "name": row["name"], "reused": hit}
                              for (_, hit), row in zip(self.entries, reports, strict=True)]}
