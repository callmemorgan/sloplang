"""Put a library's sources and source proof inside its own WebAssembly file.

A custom section named slop.evidence follows the code, and engines skip it.
It holds one JSON document. Everything in that document is untrusted. This
module only recovers names and bytes that are safe to write to an empty
directory. It never says whether the library is correct.
"""

from base64 import b64decode, b64encode
from dataclasses import dataclass
import json
from pathlib import Path
import re

from . import certificates, codeproof, wasm_binary
from .focus_proof import Failure


FORMAT = "slop-bundle-1"
COMPOSITION = "slop-composition-1"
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

    @property
    def format(self):
        return FORMAT if self.component is None else COMPOSITION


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
    if type(doc) is not dict or doc.get("format") not in (FORMAT, COMPOSITION):
        refuse(f"expected evidence in the {FORMAT} or {COMPOSITION} format", "bundle_version")
    fields = {"certificate", "entry", "exports", "format", "modules", "target"}
    component = None
    if doc["format"] == COMPOSITION:
        fields.add("component")
        encoded = doc.get("component")
        if type(encoded) is not str or not encoded:
            refuse("expected a certified component")
        try:
            component = b64decode(encoded, validate=True)
        except ValueError as exc:
            raise Failure("bundle_format", "cannot read the carried component") from exc
        if b64encode(component).decode() != encoded:
            refuse("the component is not in its canonical form")
    if set(doc) != fields:
        refuse("unknown or missing field in the evidence")
    if doc["target"] != TARGET or type(doc["certificate"]) is not dict:
        refuse(f"expected a source certificate for {TARGET}")
    names, rows = doc["exports"], doc["modules"]
    if (type(names) is not list or not 0 < len(names) <= codeproof.MAX_EXPORTS or
            any(type(name) is not str or len(name) > MAX_NAME for name in names) or len(set(names)) != len(names)):
        refuse("expected a bounded list of distinct export names")
    for name in names:
        codeproof.check_export_name(name)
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
    return Bundle(tuple(names), tuple(modules), certificates.packed(doc["certificate"]) + b"\n", component)


def encode(exports, modules, certificate, *, component=None):
    """The same library gives the same bytes. No date, version or local path is recorded."""
    data = certificates.packed({
        "format": FORMAT if component is None else COMPOSITION,
        **({} if component is None else {"component": b64encode(component).decode()}),
        "target": TARGET, "entry": modules[0].path, "exports": list(exports),
        "modules": [{"path": m.path, "role": m.role, "source": m.source.decode()} for m in modules],
        "certificate": certificates.parse(certificate)})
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


def collect(program, root, std_root):
    """Name each checked module as an import would. The compiler has resolved every path."""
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
