"""Disposable, private records shared by worktrees on the same host.

Only trust the owner. Checksums catch damage, not a forged verdict.
See design/shared-cache.md for the inputs and the publication protocol.
"""

import ctypes
import hashlib
import os
import re
import shutil
import stat
import struct
import sys
from contextlib import suppress
from importlib.util import cache_from_source, find_spec
from pathlib import Path

VERDICT = struct.Struct(">IB")  # obligation count, vacuous postcondition
KERNEL = Path(__file__).absolute().parents[1] / "build" / ("slop-verify.exe" if os.name == "nt" else "slop-verify")


def identity(meta):
    return meta.st_dev, meta.st_ino, meta.st_ctime_ns, meta.st_mtime_ns, meta.st_size


def verifier():
    """Track the native verifier, Python source rules and Z3 bindings across an update."""
    # A list of the modules in use would go stale. Take all but the tests.
    solver = find_spec("z3")
    folders = [os.path.dirname(__file__), *(solver and solver.submodule_search_locations or ())]
    files = {}
    try:
        if not KERNEL.is_file() or not os.access(KERNEL, os.X_OK):
            return None
        files[str(KERNEL)] = identity(KERNEL.stat())
        for folder in folders:
            with os.scandir(folder) as entries:
                for item in sorted(entries, key=lambda entry: entry.name):
                    if item.name.endswith(".py") and not item.name.startswith((".", "test_")):
                        files[item.path] = identity(item.stat())
        return files
    except OSError:
        return None


# A running verifier keeps the modules it has loaded after an update and
# takes any others from the new version. Record the files before Python
# reads them. Compare them again before trusting or saving a result.
LOADED = verifier()

if __package__:
    from .shared_cache import BlobStore, HEADER, LOCK, cache_directory, fingerprint
else:
    from shared_cache import BlobStore, HEADER, LOCK, cache_directory, fingerprint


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
    import mmap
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


def solver_build(store=None, z3=None):
    # The Python bindings can load a different shared library from the one
    # in their package. Pin the actual local build without reading its many
    # megabytes on each hit. If its identity is unclear, bypass the cache.
    if z3 is None:
        import z3
    version = z3.get_full_version()
    if sys.platform == "darwin":
        path, device, inode, boot = darwin_solver_image()
        mapping = None
    elif sys.platform.startswith("linux"):
        path, device, inode, boot, mapping = linux_solver_image()
    else:
        raise OSError("cannot identify the loaded Z3 image on this host")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        meta = os.fstat(fd)
        if (not stat.S_ISREG(meta.st_mode) or not meta.st_size or meta.st_ino != inode or
                (meta.st_dev != device and (mapping is None or not mapping_matches(stream, *mapping)))):
            raise OSError("Z3 image changed")
        # Separate venvs can install identical libraries at different inodes.
        # Memoize the bytes' digest only for this boot and unchanged open image.
        key = fingerprint("image-sha256", boot, identity(meta))
        value = None
        if store:
            with suppress(ValueError):
                value = store.read("solver", key, 32)
        if value is None:
            value = hashlib.file_digest(stream, "sha256").digest()
            if identity(os.fstat(fd)) != identity(meta):
                raise OSError("Z3 image changed")
            if store:
                store.publish([("solver", key, value)])
    return version, value.hex()


def profile(compiler, program, solver, store, target):
    """Inputs common to all functions, including record layout in field order."""
    z3 = program.ops

    exe = shutil.which(compiler)
    if not exe or not solver:
        raise OSError("expected an identifiable compiler and a Z3 proof")
    if LOADED is None or z3.__file__ not in LOADED:
        raise OSError("cannot identify the verifier")
    with open(exe, "rb") as stream:
        compiler_digest = hashlib.file_digest(stream, "sha256").hexdigest()
    implementation = []
    for path in LOADED:
        with open(path, "rb") as stream:
            meta = os.fstat(stream.fileno())
            if path.endswith(".py") and stale_bytecode(path, meta):
                raise OSError("Python may be running an older verifier")
            # Avoid allocating a large file_digest buffer for every small module.
            digest = (hashlib.sha256(stream.read()) if meta.st_size <= 256*1024
                      else hashlib.file_digest(stream, "sha256"))
            implementation.append((*path.rsplit(os.sep, 2)[-2:], digest.hexdigest()))
    if not unchanged():
        raise OSError("the verifier changed after it was loaded")
    verifier_digest = fingerprint("verifier", implementation, sys.version, sys.flags.optimize)
    # Bind both levels of reuse to the same tools and program-wide proof rules.
    data = program.data
    # Solver experiments and linked-code analysis may run without a
    # certificate. Neither can seed a default source verification.
    mode = "native" if program.evidence is not None and program.evidence.transient else "solver"
    shared = fingerprint("proof-environment", compiler_digest, verifier_digest, mode, solver_build(store, z3),
                         solver, sorted((k, v) for k, v in os.environ.items() if k.startswith("Z3_")),
                         target, sys.platform, os.uname().machine, data["proof_ir"], data["usize_bits"],
                         program.frame_budget, program.storage, program.typed_slices, program.writable_slices,
                         program.byte_terms, program.specialized, "count_byte" in program.called_names,
                         program.output.expand, bool(program.definitions), data["target"] is None)
    # Individual function records also describe the surrounding declarations
    # by their current module numbers. A module record renumbers its imports.
    layouts = [(name, record.file, record.private, term(record.node, program.sources[record.file]))
               for name, record in program.layouts.items()]
    unit = fingerprint("proof-context", shared, len(program.sources), layouts, sorted(set(program.recursive.values())),
                       sorted(program.unused), program.types.cache_key(), program.output.cache_key(),
                       program.static.cache_key(), sorted(program.dispatchers), sorted(program.supervisors),
                       program.results, program.options, program.visible_option,
                       [(name, list(cases.items())) for name, cases in program.unions.items()], program.visible_unions,
                       [(name, term(node, b"")) for name, node in program.markers.items()])
    return shared, unit


QUALIFIED = re.compile(r"((?:0V)*)([0-9]+)_([a-zA-Z_]\w*)")
INSTANCE = re.compile(r"(?:0V)*(0G[0-9]+)")


def module_keys(program, shared):
    """Key a library by its resolved declarations and the modules they depend on.

    Each file numbers its own imports in order of first reference. Retain the
    edges as well as the file digests, so two paths to the same type cannot
    turn into two distinct types with identical declarations. The compiler's
    whole import_graph contains absolute paths and the unrelated entry file.
    """
    # A callback can dispatch back into the importer. Keep the full unit
    # keys for closed provider sets and parallel worker plans.
    if program.static.types or program.parallel:
        return
    members = {}
    for name, fn in program.functions.items():
        if name not in program.definitions and name not in program.static.expressions:
            members.setdefault(fn.file, []).append(name)
    # A checked public library can seed the store before its first importer.
    library = ("main" not in program.functions and not program.data.get("edits")
               and any(program.functions[n].public for n in members.get(0, ())))
    if not library and len(program.sources) == 1:
        return

    sources = [hashlib.sha256(source).hexdigest() for source in program.sources]
    items = [[] for _ in sources]
    instances = {name: item.file for group in (program.functions, program.types.instances)
                 for name, item in group.items() if item.template}
    for item in program.data["definitions"]:
        items[item["file"]].append(item)

    def describe(file):
        numbers = {file: 0}

        def relative(token):
            # Concrete function and data instances keep their generated
            # names. Include the file that defines each referenced instance.
            if instances and (instance := INSTANCE.fullmatch(token)) and instance[1] in instances:
                numbers.setdefault(instances[instance[1]], len(numbers))
            match = QUALIFIED.fullmatch(token)
            if not match:
                return token
            prefix, index, base = match.groups()
            number = int(index)
            if number >= len(sources):
                raise ValueError("unknown module in proof input")
            return prefix, numbers.setdefault(number, len(numbers)), base

        def node(raw):
            kind, start, end, ty, text, *args = raw
            return [kind, start, end, relative(ty), relative(text), *(node(child) for child in args)]

        def declaration(item):
            details = {k: v for k, v in item.items() if k not in ("node", "file")}
            if "template" in item:
                details["template"] = relative(item["template"])
                details["substitution"] = [(p, relative(ty), label) for p, ty, label in item["substitution"]]
            return details, node(item["node"])

        scope = [(label, relative(ty)) for label, ty in program.types.visible[file].items()]
        declarations = [declaration(item) for item in items[file]]
        rules = [(relative(n), n in program.check_slots, n in program.unused,
                  program.output.used[n], program.output.writes[n],
                  [relative(other) for other in program.recursive.get(n, ())])
                 for n in members.get(file, ())]
        # An unused function import can leave no qualified name in the
        # exported tree. Bind all other imports if an edge may be missing.
        # Extra matches in comments or strings only make reuse stricter.
        if len(re.findall(rb"\buse\b", program.sources[file])) > len(numbers) - 1:
            for index in range(1, len(sources)):
                numbers.setdefault(index, len(numbers))
        # Result and Option have no concrete declaration in the proof tree.
        payloads = [[(k, [relative(t) for t in fields]) for k, fields in table.items()]
                    for table in (program.results, program.options)]
        digest = fingerprint("module-input", sources[file], scope, declarations, payloads, rules)
        return digest, tuple(numbers)[1:]

    descriptions = {}
    for file, names in members.items():
        if file == 0 and not library:
            continue
        order = [file]
        numbers = {file: 0}
        graph = []
        for current in order:
            if current not in descriptions:
                descriptions[current] = describe(current)
            digest, imports = descriptions[current]
            for other in imports:
                if other not in numbers:
                    numbers[other] = len(order)
                    order.append(other)
            graph.append((digest, [numbers[other] for other in imports]))
        # An edit within this file can still reuse unchanged function
        # records. Never let that fallback omit a transitive dependency.
        dependencies = fingerprint("module-imports", graph[0][1], graph[1:])
        yield file, fingerprint("module-proof", shared, graph[0][0], dependencies), names, dependencies


def verdict(fn, payload):
    obligations, vacuous = VERDICT.unpack(payload)
    if obligations < len(fn.post) or vacuous > 1 or (vacuous and not fn.post):
        raise ValueError("invalid verdict")
    return obligations, bool(vacuous)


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
        self.names = []
        self.modules = []
        self.saved = {}
        self.dependencies = {}
        self.reason = "unavailable"
        self.enabled = self.stored = False
        if not solver or "import_graph" not in program.data:
            return
        try:
            self.store = BlobStore(Path(self.directory).absolute())
            shared, self.context = profile(self.compiler, program, solver, self.store, self.target)
            self.reason = "empty"
            for file, key, names, dependencies in module_keys(program, shared):
                if file:
                    self.dependencies[file] = dependencies
                try:
                    # The live tree determines the exact size and order. Check
                    # every verdict before accepting any part of a module.
                    size = VERDICT.size
                    payload = self.store.read("module", key, len(names) * size)
                    if payload is not None:
                        rows = {n: verdict(program.functions[n], payload[i*size:(i+1)*size])
                                for i, n in enumerate(names)}
                        self.saved.update(rows)
                        continue
                except ValueError:
                    self.reason = "corrupt"
                self.modules.append((key, names))
            self.keys(program)
        except (OSError, ValueError, OverflowError, RecursionError):
            self.close()
            self.reason = "unavailable"
            return
        self.enabled = True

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
        # Preserve fine-grained reuse while editing the same program. An
        # importer with different code must use the complete library record.
        if self.dependencies:
            self.importer = fingerprint("importer", [(self.interfaces[n], self.bodies[n])
                                                     for n, fn in program.functions.items() if not fn.file])
        # A recursive proof can use another member's induction hypothesis.
        # Bind the entire group to one simultaneous proof, including every
        # member's outgoing assumptions. Never mix two versions of a cycle.
        self.groups = {}
        for group in set(program.recursive.values()):
            members = [self.key(program, name, program.runtime_calls[name]) for name in sorted(group)]
            self.groups.update(dict.fromkeys(group, fingerprint("induction", members)))

    def key(self, program, name, calls):
        file = program.functions[name].file
        return fingerprint("proof", self.context, self.interfaces[name], self.bodies[name],
                           [self.interfaces[d] for d in calls],
                           [self.interfaces[site.text] for site in program.equations.sites[name]],
                           name in program.check_slots, self.groups.get(name),
                           self.importer if file in self.dependencies else None, self.dependencies.get(file))

    def lookup(self, program, fn, calls):
        key = None
        saved = None
        # Rebuild checked expressions and the facts learned from recursive definitions.
        if self.enabled and fn.symbol not in program.static.expressions and fn.symbol not in program.definitions:
            if fn.symbol in self.saved:
                saved = fn.report(program, *self.saved[fn.symbol])
            else:
                key = self.key(program, fn.symbol, calls)
                try:
                    payload = self.store.read("proof", key, VERDICT.size)
                    if payload is not None:
                        saved = fn.report(program, *verdict(fn, payload))
                except ValueError:
                    self.reason = "corrupt"
                except OSError:
                    self.enabled = False
                    self.reason = "unavailable"
            if saved is not None and self.reason == "empty":
                self.reason = "functions"
        self.names.append(fn.symbol)
        self.entries.append((key, saved is not None))
        return saved

    def publish(self, reports):
        # Only reached after the final source revision check, when all
        # functions have passed. Failed edits cannot displace a valid proof.
        if not self.enabled:
            return
        pending = [("proof", key, VERDICT.pack(report["obligations"], "warning" in report))
                   for (key, hit), report in zip(self.entries, reports, strict=True) if key and not hit]
        if self.modules:
            # Proof order can change with the importer. Store in declaration
            # order, using only the counts and warning bits from this run.
            rows = {n: VERDICT.pack(r["obligations"], "warning" in r)
                    for n, r in zip(self.names, reports, strict=True)}
            pending.extend(("module", key, b"".join(rows[n] for n in names)) for key, names in self.modules)
        if pending and unchanged():
            try:
                self.store.publish(pending)
                self.stored = True
            except OSError:
                pass

    def stats(self, reports, *, local=False):
        # A complete local retry discarded even the initial cache hits.
        entries = [(None, False)] * len(reports) if local else self.entries
        reused = sum(hit for _, hit in entries)
        checked = len(reports) - reused
        state = ("bypass" if local or not self.enabled else "hit" if not checked else
                 "partial" if reused else "miss")
        return {"cache": state, "reason": "local_search" if local else self.reason, "checked": checked, "reused": reused,
                "stored": not local and self.stored,
                "functions": [{"file": row["file"], "name": row["name"], "reused": hit}
                              for (_, hit), row in zip(entries, reports, strict=True)]}
