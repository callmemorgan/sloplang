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
from pathlib import Path
import re

from . import certificates, codeproof, wasm_binary
from .focus_proof import Failure


FORMAT = "slop-bundle-1"
COMPOSITION = "slop-composition-1"
GRAPH = "slop-composition-2"
TARGET = "wasm32-wasi"
# Room for a certificate at its own limit and a few megabytes of source.
MAX_SIZE = 12 * 1024 * 1024
MAX_FILE = wasm_binary.MAX_SIZE + MAX_SIZE
MAX_MODULES = 256
MAX_NAME = 200
NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
# Some systems open a device for these file names, whatever their extension.
DEVICE = re.compile(r"con|prn|aux|nul|com[0-9]|lpt[0-9]", re.I)


def refuse(message, code="bundle_format"):
    raise Failure(code, message)


@dataclass(frozen=True)
class Module:
    path: str
    role: str
    source: bytes

    @property
    def file(self):
        """Give each role its own directory, so a project file can never stand in for std."""
        parts = self.path.split(".")
        return Path(*(parts if self.role == "std" else ("project", *parts))).with_suffix(".slop")

    def plain(self):
        """Accept only import paths that name the same file on every system."""
        if len(self.path) > MAX_NAME or self.role not in ("project", "std"):
            return False
        parts, standard = self.path.split("."), self.role == "std"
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


def check_names(modules):
    """Every module needs a file of its own, even where names ignore case."""
    if any(not module.plain() for module in modules):
        refuse("expected plain import paths, with std reserved for the standard library", "bundle_names")
    files = [module.file for module in modules]
    if len(set(files)) != len(files):
        refuse("two modules share an import path", "bundle_names")
    spelling = {}
    for file in files:
        for place in (file, *file.parents):
            if spelling.setdefault(str(place).lower(), place) != place:
                refuse("two import paths differ only in case", "bundle_names")


def check_exports(names):
    if (type(names) is not list or not 0 < len(names) <= codeproof.MAX_EXPORTS or
            any(type(name) is not str or len(name) > MAX_NAME for name in names) or len(set(names)) != len(names)):
        refuse("expected a bounded list of distinct export names")
    for name in names:
        codeproof.check_export_name(name)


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
    if type(rows) is not list or not 0 < len(rows) <= MAX_MODULES:
        refuse("expected a bounded list of modules")
    modules = []
    for row in rows:
        if (type(row) is not dict or set(row) != {"path", "role", "source"} or
                any(type(value) is not str for value in row.values())):
            refuse("expected a path, a role and a source for each module")
        try:
            modules.append(Module(row["path"], row["role"], row["source"].encode()))
        except UnicodeEncodeError as exc:
            raise Failure("bundle_format", "a carried source is not valid UTF-8") from exc
    check_names(modules)
    if modules[0].role != "project" or doc["entry"] != modules[0].path:
        refuse("the entry has to be the first project module")
    return Bundle(tuple(names), tuple(modules), certificates.packed(doc["certificate"]) + b"\n",
                  component, components, doc.get("code_sha256"))


def document(exports, modules, certificate, *, component=None, components=None, code_sha256=None):
    result = {
        "format": FORMAT,
        "target": TARGET, "entry": modules[0].path, "exports": list(exports),
        "modules": [{"path": m.path, "role": m.role, "source": m.source.decode()} for m in modules],
        "certificate": certificate}
    if components is not None:
        result.update(format=GRAPH, components=components, code_sha256=code_sha256)
    elif component is not None:
        result.update(format=COMPOSITION, component=b64encode(component).decode())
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
        return {"code": b64encode(self.code).decode(), "exports": list(self.carried.exports),
                "modules": [m.path for m in self.carried.modules],
                "certificate": certificates.parse(self.carried.certificate)}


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

    # One leaf uses the original two-library representation. Larger
    # compositions contain a flat table of precisely the reachable nodes.
    leaf = leaves[direct[0]] if len(below) == 1 else None
    components = {k: table[k] for k in below} if len(below) > 1 else None
    digest = sha256(code).hexdigest() if components else None
    doc = document(row["exports"], modules, row["certificate"], component=leaf, components=components,
                   code_sha256=digest)
    encoded = certificates.packed(doc)
    if len(encoded) > MAX_SIZE:
        refuse("the evidence exceeds the size limit", "bundle_limit")
    data = attach(code, encoded)
    if sha256(data).hexdigest() != key:
        refuse("a carried component differs from its recorded digest", "component_digest")
    if not direct:
        leaves[key] = data
    child = Bundle(tuple(row["exports"]), modules, certificates.packed(row["certificate"]) + b"\n",
                   leaf, components, digest)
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
            if type(row) is not dict or set(row) != {"code", "modules", "exports", "certificate"}:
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


def collect(program, root, std_root):
    """Name each checked module as an import would. The compiler has resolved every path."""
    # The bundle has no package identities, even for packages under root.
    if "packages" in program.data:
        refuse("certified bundles do not yet support imports from slop.packages", "bundle_packages")
    root, std_root = Path(root).resolve(), Path(std_root).resolve()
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
    return modules


def unpack(modules, work):
    """Create every file once in a new private directory. The names have passed check_names."""
    for role in ("project", "std"):
        (work/role).mkdir()
    for module in modules:
        path = work/module.file
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(module.source)
