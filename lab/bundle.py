"""Put a library's sources and source proof inside its own WebAssembly file.

A custom section named slop.evidence follows the code, and engines skip it.
It holds one JSON document. Everything in that document is untrusted. This
module only recovers names and bytes that are safe to write to an empty
directory. It never says whether the library is correct.
"""

from base64 import b64decode, b64encode
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re

from . import certificates, codeproof, wasm_binary, wasm_code_cert
from .focus_proof import Failure


FORMAT = "slop-bundle-1"
COMPOSITION = "slop-composition-1"
GRAPH = "slop-composition-2"
TARGET = "wasm32-wasi"
# Room for a certificate at its own limit and a few megabytes of source.
MAX_SIZE = 12 * 1024 * 1024
MAX_FILE = wasm_binary.MAX_SIZE + MAX_SIZE
MAX_MODULES = 256
MAX_PACKAGE_FILES = 4096
MANIFEST = "slop.packages"
MAX_NAME = 200
NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
# Some systems open a device for these file names, whatever their extension.
DEVICE = re.compile(r"con|prn|aux|nul|com[0-9]|lpt[0-9]", re.I)


def refuse(message, code="bundle_format"):
    raise Failure(code, message)


@dataclass(frozen=True)
class PackageFile:
    package: str
    path: str
    source: bytes


class Collected(tuple):
    """Modules from collect(), with the locked package trees they came from."""

    def __new__(cls, modules=(), packages=None, package_files=()):
        self = super().__new__(cls, modules)
        self.packages = packages
        self.package_files = tuple(package_files)
        return self


@dataclass(frozen=True)
class Module:
    path: str
    role: str
    source: bytes
    package: str = ""
    module_id: str = ""

    @property
    def file(self):
        """Give each role its own directory, so a project file can never stand in for std."""
        parts = self.path.split(".")
        if self.role == "std":
            return Path(*parts).with_suffix(".slop")
        if self.role == "package":
            return Path("packages", self.package, *parts[1:]).with_suffix(".slop")
        return Path("project", *parts).with_suffix(".slop")

    def expected_id(self):
        parts = self.path.split(".")
        if self.role == "package":
            return self.package + "/" + "/".join(parts[1:]) + ".slop"
        return "/".join(parts) + ".slop"

    def plain(self):
        """Accept only import paths that name the same file on every system."""
        if len(self.path) > MAX_NAME or self.role not in ("project", "std", "package"):
            return False
        parts = self.path.split(".")
        if self.role == "package":
            if (not self.package or self.package == "std" or not NAME.fullmatch(self.package)
                    or len(parts) < 2 or parts[0] != self.package):
                return False
            return all(NAME.fullmatch(part) and not DEVICE.fullmatch(part) for part in parts)
        if self.package:
            return False
        standard = self.role == "std"
        # In a report, a project folder named Std would pass for the standard library.
        first = parts[0] if standard else parts[0].lower()
        return ((first == "std") == standard and len(parts) > standard and
                all(NAME.fullmatch(part) and not DEVICE.fullmatch(part) for part in parts))


@dataclass(frozen=True)
class Bundle:
    exports: tuple
    modules: tuple
    certificate: bytes
    component: bytes | None = None
    components: dict | None = None
    code_sha256: str | None = None
    packages: dict | None = None
    package_files: tuple = ()
    code_certificate: dict | None = None  # what lets a small checker follow the code without a search

    @property
    def format(self):
        if self.components is not None:
            return GRAPH
        return FORMAT if self.component is None else COMPOSITION


def binary(encoded):
    if type(encoded) is not str or not encoded:
        refuse("expected a certified component")
    try:
        data = b64decode(encoded, validate=True)
    except ValueError as exc:
        raise Failure("bundle_format", "cannot read the carried component") from exc
    if b64encode(data).decode() != encoded:
        refuse("the component is not in its canonical form")
    return data


def package_digest(files, rows=()):
    """Hash a locked package tree the way the compiler frames it. The rows are those of its own manifest."""
    result = sha256()

    def frame(*values):
        for value in values:
            result.update(b"%d:" % len(value) + value)
    ordered = sorted(files, key=lambda row: tuple(part.encode() for part in row[0].split("/")))
    for rel, source in ordered:
        frame(rel.encode(), source)
    if rows:
        frame(MANIFEST.encode())
        for name, _directory, digest in sorted(rows):
            frame(name.encode(), digest.encode())
    return result.hexdigest()


def package_manifest(rows):
    """A manifest for carried packages, which are next to each other. The compiler gives it the same digest as the original."""
    return "".join(f"{name} ../{name} {digest}\n" for name, _directory, digest in sorted(rows)).encode()


def carried_rows(name, source, packages):
    """What a carried package locks. There is only one way to write that, and each lock is also one of the bundle's own."""
    try:
        rows = parse_manifest(source.decode("ascii"))
    except UnicodeDecodeError:
        rows = []
    if (not rows or package_manifest(rows) != source or len({row[0] for row in rows}) != len(rows)
            or any(packages.get(other) != digest for other, _, digest in rows)):
        refuse(f"the carried manifest of package {name} differs from the locked packages", "bundle_packages")
    return rows


def path_component(part):
    if os.name == "nt":
        from lab.win_files import component
        return component(part)
    return part not in ("", ".", "..") and "\\" not in part


def valid_package_path(path):
    if path == MANIFEST:
        return True
    if type(path) is not str or not path or len(path) > MAX_NAME * 2 or not path.endswith(".slop"):
        return False
    if "\0" in path:
        return False
    return all(map(path_component, path.split("/")))


def check_packages(packages, package_files, modules):
    if type(packages) is not dict or not 0 < len(packages) <= MAX_MODULES:
        refuse("expected a bounded table of locked packages", "bundle_packages")
    for name, digest in packages.items():
        if (type(name) is not str or name == "std" or not NAME.fullmatch(name) or not path_component(name)
                or type(digest) is not str or not re.fullmatch("[0-9a-f]{64}", digest)):
            refuse("expected package names with lowercase SHA-256 lock digests", "bundle_packages")
    if len({os.path.normcase(name) for name in packages}) != len(packages):
        refuse("two locked packages share a directory", "bundle_packages")
    if type(package_files) is not list and type(package_files) is not tuple:
        refuse("expected the locked package files", "bundle_packages")
    if len(package_files) > MAX_PACKAGE_FILES:
        refuse("too many locked package files", "bundle_limit")
    seen = set()
    by_package = {}
    for row in package_files:
        package = row.package if isinstance(row, PackageFile) else row["package"]
        path = row.path if isinstance(row, PackageFile) else row["path"]
        if package not in packages or not valid_package_path(path) or (package, os.path.normcase(path)) in seen:
            refuse("expected distinct package files inside their locked package", "bundle_packages")
        seen.add((package, os.path.normcase(path)))
        by_package.setdefault(package, []).append(row)
    for name, digest in packages.items():
        files = dict((row.path, row.source) if isinstance(row, PackageFile)
                     else (row["path"], row["source"].encode()) for row in by_package.get(name, ()))
        manifest = files.pop(MANIFEST, None)
        rows = () if manifest is None else carried_rows(name, manifest, packages)
        if package_digest(files.items(), rows) != digest:
            refuse(f"the carried files of package {name} differ from its lock digest", "package_digest")
    carried = {(row.package, row.path): row.source for row in package_files if isinstance(row, PackageFile)}
    if not carried:
        carried = {(row["package"], row["path"]): row["source"].encode() for row in package_files}
    for module in modules:
        if module.role == "project" and module.path.split(".")[0] in packages:
            refuse("a project module shares a locked package name", "bundle_packages")
        if module.role == "package":
            if module.package not in packages:
                refuse("a package module names an unlocked package", "bundle_packages")
            rel = module.module_id[len(module.package) + 1:]
            if carried.get((module.package, rel)) != module.source:
                refuse(f"{module.path} differs from the carried package tree", "bundle_packages")


def check_names(modules):
    """Every module needs a file of its own, even where names ignore case."""
    if any(not module.plain() for module in modules):
        refuse("expected plain import paths, with std reserved for the standard library", "bundle_names")
    for module in modules:
        if module.module_id and module.module_id != module.expected_id():
            refuse("a module identity differs from its import path", "bundle_names")
    if len({module.module_id for module in modules if module.module_id}) != sum(
            1 for module in modules if module.module_id):
        refuse("two modules share a module identity", "bundle_names")
    files = [module.file for module in modules]
    if len(set(files)) != len(files):
        refuse("two modules share an import path", "bundle_names")
    spelling = {}
    for file in files:
        for place in (file, *file.parents):
            # WindowsPath.__eq__ already folds case, so compare the spellings.
            text = str(place)
            if spelling.setdefault(text.lower(), text) != text:
                refuse("two import paths differ only in case", "bundle_names")


def check_exports(names):
    if (type(names) is not list or not 0 < len(names) <= codeproof.MAX_EXPORTS or
            any(type(name) is not str or len(name) > MAX_NAME for name in names) or len(set(names)) != len(names)):
        refuse("expected a bounded list of distinct export names")
    for name in names:
        codeproof.check_export_name(name)


def code_proofs(row, names):
    """The optional proofs about the linked code. This reads only their outline, and never says that they are right."""
    if "code_certificate" not in row:
        return None
    try:
        wasm_code_cert.checked_shape(row["code_certificate"], names)
    except wasm_code_cert.Invalid as exc:
        raise Failure("bundle_format", f"cannot read the code certificate. {exc}") from exc
    return row["code_certificate"]


def decode(data):
    """Read the one accepted spelling of a document, so that every byte has a meaning."""
    def unique(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            refuse("duplicate field in the evidence")
        return fields

    def inexact(_):
        refuse("expected only integers in the evidence")

    if len(data) > MAX_SIZE:
        refuse("the evidence exceeds the size limit", "bundle_limit")
    try:
        doc = json.loads(data.decode("ascii"), object_pairs_hook=unique, parse_float=inexact,
                         parse_constant=inexact)
        canonical = certificates.packed(doc) == data
    except (ValueError, RecursionError) as exc:
        raise Failure("bundle_format", "cannot read the evidence") from exc
    if not canonical:
        refuse("the evidence is not in its canonical form")
    if type(doc) is not dict or doc.get("format") not in (FORMAT, COMPOSITION, GRAPH):
        refuse(f"expected evidence in the {FORMAT}, {COMPOSITION} or {GRAPH} format", "bundle_version")
    fields = {"certificate", "entry", "exports", "format", "modules", "target"}
    component = components = None
    packages = package_files = None
    if "packages" in doc:
        fields.update(("packages", "package_files"))
        packages = doc["packages"]
    if "code_certificate" in doc:
        fields.add("code_certificate")
    if doc["format"] == COMPOSITION:
        fields.add("component")
        component = binary(doc.get("component"))
    elif doc["format"] == GRAPH:
        fields.update(("components", "code_sha256"))
        components = doc.get("components")
        if type(components) is not dict or not 2 <= len(components) < MAX_MODULES:
            refuse("expected a bounded table of certified dependencies")
    if set(doc) != fields:
        refuse("unknown or missing field in the evidence")
    if doc["target"] != TARGET or type(doc["certificate"]) is not dict:
        refuse(f"expected a source certificate for {TARGET}")
    names, rows = doc["exports"], doc["modules"]
    check_exports(names)
    proofs = code_proofs(doc, names)
    if type(rows) is not list or not 0 < len(rows) <= MAX_MODULES:
        refuse("expected a bounded list of modules")
    modules = []
    for row in rows:
        if (type(row) is not dict or not {"path", "role", "source"} <= set(row) <= {"path", "role", "source", "package", "id"}
                or any(type(value) is not str for value in row.values())):
            refuse("expected a path, a role and a source for each module")
        if (row["role"] == "package") != ("package" in row):
            refuse("expected a package name for each package module")
        try:
            modules.append(Module(row["path"], row["role"], row["source"].encode(),
                                  row.get("package", ""), row.get("id", "")))
        except UnicodeEncodeError as exc:
            raise Failure("bundle_format", "a carried source is not valid UTF-8") from exc
    check_names(modules)
    if packages is not None:
        if any(not module.module_id for module in modules):
            refuse("expected a module identity for each carried module", "bundle_packages")
        raw_files = doc["package_files"]
        if type(raw_files) is not list:
            refuse("expected the locked package files", "bundle_packages")
        package_files = []
        for row in raw_files:
            if (type(row) is not dict or set(row) != {"package", "path", "source"}
                    or any(type(value) is not str for value in row.values())):
                refuse("expected a package, a path and a source for each package file", "bundle_packages")
            try:
                package_files.append(PackageFile(row["package"], row["path"], row["source"].encode()))
            except UnicodeEncodeError as exc:
                raise Failure("bundle_format", "a carried package source is not valid UTF-8") from exc
        check_packages(packages, package_files, modules)
        package_files = tuple(package_files)
    else:
        package_files = ()
        if any(module.role == "package" for module in modules):
            refuse("a package module needs its lock digests", "bundle_packages")
    if modules[0].role != "project" or doc["entry"] != modules[0].path:
        refuse("the entry has to be the first project module")
    return Bundle(tuple(names), tuple(modules), certificates.packed(doc["certificate"]) + b"\n",
                  component, components, doc.get("code_sha256"), packages, package_files, proofs)


def module_row(module):
    row = {"path": module.path, "role": module.role, "source": module.source.decode()}
    if module.role == "package":
        row["package"] = module.package
    if module.module_id:
        row["id"] = module.module_id
    return row


def document(exports, modules, certificate, *, component=None, components=None, code_sha256=None,
             packages=None, package_files=None, code_certificate=None):
    if packages is None:
        packages = getattr(modules, "packages", None)
    if package_files is None:
        package_files = getattr(modules, "package_files", ())
    result = {
        "format": FORMAT,
        "target": TARGET, "entry": modules[0].path, "exports": list(exports),
        "modules": [module_row(m) for m in modules],
        "certificate": certificate}
    if packages is not None:
        result.update(packages=dict(packages), package_files=[
            {"package": row.package, "path": row.path, "source": row.source.decode()}
            for row in package_files])
    if components is not None:
        result.update(format=GRAPH, components=components, code_sha256=code_sha256)
    elif component is not None:
        result.update(format=COMPOSITION, component=b64encode(component).decode())
    if code_certificate is not None:
        result["code_certificate"] = code_certificate
    return result


def encode(exports, modules, certificate, **options):
    """The same library gives the same bytes. No date, version or local path is recorded."""
    data = certificates.packed(document(exports, modules, certificates.parse(certificate), **options))
    decode(data)
    return data


def attach(code, document):
    """Append the evidence after every section an engine reads."""
    def prefixed(data):
        size, n = [], len(data)
        while n > 127:
            size.append(n & 127 | 128)
            n >>= 7
        return bytes((*size, n)) + data

    return code + b"\0" + prefixed(prefixed(wasm_binary.EVIDENCE.encode()) + document)


def split(data):
    """Separate a module from its evidence, which is None when it carries none."""
    try:
        code, document = wasm_binary.split(data)
    except wasm_binary.Invalid as exc:
        raise Failure("code_format", f"cannot validate this WebAssembly module. {exc}") from exc
    if len(code) > wasm_binary.MAX_SIZE:
        refuse("module exceeds the code proof size limit", "code_format")
    if document is not None and attach(code, document) != data:
        refuse("the evidence section is not in its shortest form")
    return code, document


@dataclass(frozen=True)
class Library:
    """An artifact recovered from the file, still awaiting both proof checks."""

    code: bytes
    carried: Bundle
    size: int
    dependencies: tuple

    def record(self):
        # One copy of each source in the outer bundle. A node needs only
        # the module paths in its own compiler's order.
        row = {"code": b64encode(self.code).decode(), "exports": list(self.carried.exports),
               "modules": [m.path for m in self.carried.modules],
               "certificate": certificates.parse(self.carried.certificate)}
        if self.carried.packages is not None:
            row.update(packages=dict(self.carried.packages), package_files=[
                {"package": f.package, "path": f.path, "source": f.source.decode()}
                for f in self.carried.package_files])
        if self.carried.code_certificate is not None:
            row["code_certificate"] = self.carried.code_certificate
        return row


def library(raw):
    code, data = split(raw)
    if data is None:
        refuse("this module carries no Slop evidence. Build it with ./slop wasm "
               "--certified, or use --recheck with its sources", "bundle_missing")
    carried = decode(data)
    if carried.format == GRAPH and carried.code_sha256 != sha256(code).hexdigest():
        refuse("the linked code differs from its recorded digest", "component_digest")
    return code, carried


def links(certificate):
    """Read the direct edges. Evidence.begin checks them again against the verified artifacts."""
    if type(certificate) is not dict or type(certificate.get("unit")) is not dict:
        refuse("expected a component certificate")
    unit = certificate["unit"]
    if "component_sha256" not in unit:
        return ()
    value = unit["component_sha256"]
    keys = [value] if type(value) is str else value
    if (type(keys) is not list or not 0 < len(keys) < MAX_MODULES or
            (len(keys) == 1 and type(value) is not str) or
            any(type(k) is not str or not re.fullmatch("[0-9a-f]{64}", k) for k in keys) or
            keys != sorted(set(keys))):
        refuse("expected distinct component digests in order", "component_digest")
    return tuple(keys)


def restore(key, row, sources, direct, below, table, leaves):
    """Recreate the complete file to check its digest, including its transitive evidence."""
    paths = row["modules"]
    if (type(paths) is not list or not 0 < len(paths) < MAX_MODULES or
            any(type(p) is not str or p not in sources for p in paths) or len(set(paths)) != len(paths)):
        refuse("expected distinct module paths from the carried sources", "component_import")
    # A subset of the outer module table already passed check_names. Keep
    # references to its sources even when many branches share a large leaf.
    modules = tuple(sources[path] for path in paths)
    if modules[0].role != "project":
        refuse("a component must start with a project module")
    check_exports(row["exports"])
    code = binary(row["code"])
    if len(code) > wasm_binary.MAX_SIZE:
        refuse("module exceeds the code proof size limit", "code_format")

    proofs = row.get("code_certificate")
    packages = row.get("packages")
    package_files = ()
    if packages is not None:
        raw_files = row.get("package_files")
        if type(raw_files) is not list:
            refuse("expected the locked package files of a component", "bundle_packages")
        package_files = tuple(PackageFile(f["package"], f["path"], f["source"].encode())
                              for f in raw_files)
        check_packages(packages, package_files, modules)
    # One leaf uses the original two-library representation. Larger
    # compositions contain a flat table of precisely the reachable nodes.
    leaf = leaves[direct[0]] if len(below) == 1 else None
    components = {k: table[k] for k in below} if len(below) > 1 else None
    digest = sha256(code).hexdigest() if components else None
    doc = document(row["exports"], modules, row["certificate"], component=leaf, components=components,
                   code_sha256=digest, packages=packages, package_files=package_files, code_certificate=proofs)
    encoded = certificates.packed(doc)
    if len(encoded) > MAX_SIZE:
        refuse("the evidence exceeds the size limit", "bundle_limit")
    data = attach(code, encoded)
    if sha256(data).hexdigest() != key:
        refuse("a carried component differs from its recorded digest", "component_digest")
    code_proofs(row, row["exports"])
    if not direct:
        leaves[key] = data
    child = Bundle(tuple(row["exports"]), modules, certificates.packed(row["certificate"]) + b"\n",
                   leaf, components, digest, packages, package_files, proofs)
    return Library(code, child, len(data), direct)


def graph(raw):
    """Recover exact file identities, leaves first. Never expand a diamond into a tree."""
    code, carried = library(raw)
    nodes = {}
    needs = ()
    if carried.component is not None:
        data = carried.component
        child_code, child = library(data)
        if child.format != FORMAT:
            refuse("expected a standalone certified component", "component_boundary")
        digest = sha256(data).hexdigest()
        nodes[digest] = Library(child_code, child, len(data), ())
        needs = (digest,)
    elif carried.components is not None:
        table = carried.components
        sources = {m.path: m for m in carried.modules}
        visiting, closures, leaves = set(), {}, {}

        def visit(key):
            if key in visiting:
                refuse("cycle in the certified dependencies", "component_cycle")
            if key in closures:
                return closures[key]
            if key not in table:
                refuse("a required certified component is missing", "component_digest")
            row = table[key]
            if (type(row) is not dict or not {"code", "modules", "exports", "certificate"} <= set(row)
                    <= {"code", "modules", "exports", "certificate", "packages", "package_files", "code_certificate"}):
                refuse("expected the code, modules, exports and certificate of a component")
            visiting.add(key)
            direct = links(row["certificate"])
            below = set()
            for dep in direct:
                below.update(visit(dep))
            visiting.remove(key)
            nodes[key] = restore(key, row, sources, direct, below, table, leaves)
            closures[key] = below | {key}
            return closures[key]

        needs = links(certificates.parse(carried.certificate))
        for digest in needs:
            visit(digest)
        if nodes.keys() != table.keys():
            refuse("the library carries an unrelated component", "component_import")
    nodes[sha256(raw).hexdigest()] = Library(code, carried, len(raw), needs)
    return nodes


def parse_manifest(text):
    """Read slop.packages rows as (name, directory, digest), ignoring blanks and comments."""
    rows = []
    for line in text.splitlines():
        stripped = line.strip(" \t")
        if not stripped or stripped.startswith("#"):
            continue
        fields = stripped.split()
        if len(fields) != 3:
            refuse("expected NAME DIRECTORY SHA256 in slop.packages", "bundle_packages")
        rows.append(tuple(fields))
    return rows


def linked(path):
    if os.name == "nt":
        from lab.win_files import reparse
        return reparse(path)
    return path.is_symlink()


def source_bytes(path):
    if os.name == "nt":
        from lab.win_files import regular
        with open(regular(path), "rb") as stream:
            return stream.read()
    return path.read_bytes()


def read_manifest(folder):
    """The rows of the manifest in a folder, or None if there is none. A link can't stand in for it."""
    manifest = Path(folder) / MANIFEST
    if not linked(manifest) and not manifest.exists():
        return None
    if linked(manifest) or not manifest.is_file():
        refuse("expected a regular slop.packages manifest for the locked packages", "bundle_packages")
    try:
        rows = parse_manifest(source_bytes(manifest).decode("utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise Failure("bundle_packages", "cannot read slop.packages", 2) from exc
    if len({row[0] for row in rows}) != len(rows):
        refuse("the locked packages differ from slop.packages", "bundle_packages")
    return rows


def locate(root):
    """Follow slop.packages from the project to its packages, and from each of those to the ones that it locks. The result has the directory
    and the digest of each. The compiler has checked them, so this only has to find the same ones."""
    rows = read_manifest(root)
    if rows is None:
        refuse("expected a regular slop.packages manifest for the locked packages", "bundle_packages")
    found, waiting = {}, [(Path(root), rows)]
    while waiting:
        folder, rows = waiting.pop()
        for name, directory, digest in rows:
            sibling = directory.startswith("../")
            body = directory[3:] if sibling else directory
            parts = body.split("/")
            if not body or not all(map(path_component, parts)):
                refuse(f"expected a relative directory for package {name} in slop.packages", "bundle_packages")
            base = folder.parent if sibling else folder
            target = base.joinpath(*parts)
            if linked(target) or not target.is_dir():
                refuse(f"expected a package directory without symlinks for {name}", "bundle_packages")
            if os.name == "nt":
                from lab.win_files import directory as pinned
                with pinned(target):
                    row = target.resolve(), digest
            else:
                row = target.resolve(), digest
            if found.setdefault(name, row) != row:
                refuse(f"two manifests disagree about package {name}", "bundle_packages")
            if found[name] is row:
                if len(found) > MAX_MODULES:
                    refuse("too many locked packages", "bundle_limit")
                waiting.append((row[0], read_manifest(row[0]) or ()))
    return found


def package_dirs(root, packages):
    """Locate each locked package from the project manifest, without following links."""
    found = locate(root)
    if set(found) != set(packages):
        refuse("the locked packages differ from slop.packages", "bundle_packages")
    for name, digest in packages.items():
        if found[name][1] != digest:
            refuse(f"the lock for package {name} differs from slop.packages", "bundle_packages")
    return {name: directory for name, (directory, _) in found.items()}


def scan_package(name, directory):
    """Carry every .slop file of a locked tree and what it locks itself, refusing links and escapes."""
    directory = Path(directory)
    if linked(directory):
        refuse(f"expected a package directory without symlinks for {name}", "bundle_packages")
    files = []
    for current, dirs, names in directory.walk():
        for entry in dirs:
            if linked(current / entry):
                refuse(f"found a symlinked directory in package {name}", "bundle_packages")
        for filename in names:
            if not filename.endswith(".slop"):
                continue
            path = current / filename
            rel = path.relative_to(directory).as_posix()
            if linked(path) or not path.is_file():
                refuse(f"expected regular package sources in {name} at {rel}", "bundle_packages")
            files.append(PackageFile(name, rel, source_bytes(path)))
    files.sort(key=lambda row: tuple(part.encode() for part in row.path.split("/")))
    if rows := read_manifest(directory):
        files.append(PackageFile(name, MANIFEST, package_manifest(rows)))
    if len(files) > MAX_PACKAGE_FILES:
        refuse("too many locked package files", "bundle_limit")
    return files


def collect(program, root, std_root):
    """Name each checked module as an import would. The compiler has resolved every path."""
    root, std_root = Path(root).resolve(), Path(std_root).resolve()
    packages = program.data.get("packages")
    if not packages:
        modules = []
        for path, source in zip(map(Path, program.paths), program.sources, strict=True):
            # The entry is a project module even when it belongs to the standard library.
            standard = bool(modules) and path.is_relative_to(std_root)
            parts = path.with_suffix("").relative_to(std_root if standard else root).parts
            name = ".".join(("std", *parts) if standard else parts)
            module = Module(name, "std" if standard else "project", source)
            if path.suffix != ".slop" or any("." in part for part in parts) or not module.plain():
                raise Failure("bundle_names", f"cannot carry {path}. Import paths use letters, digits and "
                              "underscores, and only the standard library starts with std", 2)
            modules.append(module)
        return Collected(modules)
    if type(packages) is not dict:
        refuse("expected locked package digests", "bundle_packages")
    ids = [row.get("id") if type(row) is dict else None for row in program.data.get("modules", ())]
    if len(ids) != len(program.paths) or any(type(module_id) is not str for module_id in ids):
        refuse("expected a canonical module identity for each module", "bundle_packages")
    try:
        directories = package_dirs(root, packages)
    except Failure:
        if not getattr(program, "bundle_package_files", ()):
            raise
        # Only the caller's own packages are on the disk. The others came with its components.
        directories = {}
        if read_manifest(root) is not None:
            directories = {name: directory for name, (directory, digest) in locate(root).items() if packages.get(name) == digest}
    modules = []
    for (path, source), module_id in zip(zip(map(Path, program.paths), program.sources, strict=True), ids):
        if not module_id.endswith(".slop") or "\\" in module_id or "\0" in module_id:
            refuse(f"cannot carry module identity {module_id}", "bundle_packages")
        stem = module_id[:-len(".slop")]
        parts = stem.split("/")
        if parts[0] == "std" and len(parts) > 1:
            role, package, name = "std", "", ".".join(parts)
        elif parts[0] in packages:
            role, package = "package", parts[0]
            name = ".".join(parts)
        elif stem.startswith("./") or parts[0] == "std":
            raise Failure("bundle_names", f"cannot carry {path}. Import paths use letters, digits and "
                          "underscores, and only the standard library starts with std", 2)
        else:
            role, package, name = "project", "", ".".join(parts)
        module = Module(name, role, source, package, module_id)
        # The entry is a project module even when it belongs to the standard library.
        if not modules and role != "project":
            role = "project"
            module = Module(".".join(parts), "project", source, "", module_id)
            if module.module_id != module.expected_id():
                refuse("the entry module identity differs from its import path", "bundle_packages")
        if not module.plain() or module.module_id != module.expected_id():
            raise Failure("bundle_names", f"cannot carry {path}. Import paths use letters, digits and "
                          "underscores, and only the standard library starts with std", 2)
        modules.append(module)
    if modules[0].role != "project":
        refuse("the entry has to be the first project module", "bundle_packages")
    package_files = []
    stashed = getattr(program, "bundle_package_files", ())
    for name in sorted(packages):
        if name in directories:
            package_files.extend(scan_package(name, directories[name]))
        else:
            # A binary-only component build stages its locked trees in
            # memory. Their digests are checked just below.
            package_files.extend(row for row in stashed if row.package == name)
    check_packages(packages, package_files, modules)
    return Collected(modules, packages=dict(packages), package_files=tuple(package_files))


def unpack(modules, work, packages=None, package_files=()):
    """Create every file once in a new private directory. The names have passed check_names."""
    for role in ("project", "std"):
        (work/role).mkdir()
    for module in modules:
        path = work/module.file
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(module.source)
    if packages is not None:
        for row in package_files:
            path = work / "packages" / row.package / Path(row.path)
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists():
                # The imported copy was already written from the same bytes.
                if path.read_bytes() != row.source:
                    refuse("a package module differs from the carried package tree", "bundle_packages")
                continue
            with path.open("xb") as stream:
                stream.write(row.source)
        manifest = "".join(f"{name} ../packages/{name} {packages[name]}\n" for name in sorted(packages))
        with (work / "project" / MANIFEST).open("xb") as stream:
            stream.write(manifest.encode())
