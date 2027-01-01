"""Use independently checked WebAssembly libraries in another library's proof."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import tempfile

from . import bundle, codeproof, native_kernel, verified
from .focus_proof import Failure


@dataclass(frozen=True)
class Component:
    """Only constructed from a successful offline check, never from carried metadata."""

    spec: codeproof.Profile
    report: dict
    modules: tuple = ()
    packages: dict | None = None
    package_files: tuple = ()

    @property
    def interface(self):
        """The verified export signatures a caller may rely on, from the checked bundle."""
        return {name: (fn.params, fn.result, fn.effects) for name, fn in self.spec.exports.items()}

    def match(self, program, modules, indices):
        """Identify exactly the bodies already proved and all edges crossing into them.

        The compiler resolves imports from the two roots. Requiring the same
        role, import path and source for the entire closure preserves even
        private helpers used in contracts. File numbers can change.
        """
        slots = []
        for row in self.report["modules"]:
            slot = indices.get((row["role"], row["path"]))
            if slot is None or slot == 0:
                raise Failure("component_import", f"expected an import of {row['path']} from the certified component")
            slots.append(slot)
        upstream = self.spec.program
        # A callback may gain targets in the larger program. A recursive
        # group may have less stack available, and a generic function may
        # gain specializations that its standalone proof never considered.
        if program.static.types or upstream.recursive or upstream.specialized:
            raise Failure("component_boundary", "component proofs do not support callbacks, or dependencies "
                          "with recursive or generic functions")
        covered = {f.symbol for f in program.functions.values() if f.file in slots}
        expected = {f"{slots[f.file]}_{f.name}" for f in upstream.functions.values()}
        if covered != expected:
            raise Failure("component_boundary", "the imported functions differ from the certified component")
        exports = {}
        for name, fn in self.spec.exports.items():
            symbol = f"{slots[0]}_{name}"
            target = program.functions[symbol]
            if (not target.public or target.params != fn.params or target.result != fn.result
                    or target.effects != fn.effects):
                raise Failure("component_signature", f"the signature of {name} differs from its certified export")
            exports[symbol] = name
        for slot, source in zip(slots, upstream.sources, strict=True):
            if modules[slot].source != source:
                raise Failure("component_source", f"{modules[slot].path} differs from the certified source")

        return covered, exports


def bind(components, program, root, std_root):
    """Only direct exports are visible outside the union of the proved closures."""
    modules = bundle.collect(program, root, std_root)
    bundle.check_names(modules)
    indices = {(m.role, m.path): i for i, m in enumerate(modules)}
    # A proof-only reference can rely on an equation just as an executable
    # call relies on its preconditions and postconditions.
    edges = {caller: {*calls, *(site.text for site in program.equations.sites[caller])}
             for caller, calls in program.runtime_calls.items()}
    covered, exports = set(), {}
    for digest, component in components.items():
        closure, public = component.match(program, modules, indices)
        if any(edges[caller] - closure for caller in closure):
            raise Failure("component_boundary", "the component depends on its caller")
        covered.update(closure)
        exports.update({symbol: (digest, name) for symbol, name in public.items()})

    # Two branches can call the same leaf. Each of those calls was checked
    # in its own branch, and neither counts as a use by this caller.
    used = {digest: set() for digest in components}
    for caller, calls in edges.items():
        if caller not in covered:
            for target in calls & covered:
                if target not in exports:
                    name = program.functions[target].name
                    raise Failure("component_export", f"no direct component exports {name}")
                digest, name = exports[target]
                used[digest].add(name)
    for digest, names in used.items():
        if not names:
            entry = components[digest].report["entry"]
            raise Failure("component_import", f"no call uses a certified export of {entry}")
    return frozenset(covered), {digest: sorted(names) for digest, names in used.items()}


class Evidence(native_kernel.Evidence):
    """A caller certificate also pins each independent library, including its code."""

    def __init__(self, components, root, std_root, data=None, *, no_z3=False):
        super().__init__(data, no_z3=no_z3)
        self.components, self.root, self.std_root = components, root, std_root

    def begin(self, program, target, library, *, focus=False):
        if not library or target != bundle.TARGET or focus:
            raise Failure("component_boundary", "expected a WebAssembly library proof")
        digests = sorted(self.components)
        digest = digests[0] if len(digests) == 1 else digests
        if self.replaying and self.document["unit"].pop("component_sha256", None) != digest:
            raise Failure("component_digest", "the component differs from the one in the caller's proof")
        super().begin(program, target, library)
        self.document["unit"]["component_sha256"] = digest
        covered, self.used = bind(self.components, program, self.root, self.std_root)
        return covered


def _shadow(command, components, root):
    """Stage a caller root whose missing imports come only from verified components.

    A file that is present with different bytes is left alone, so match()
    still refuses it. Only gaps are filled, with the exact carried sources
    of a component that check_nodes has already verified offline.
    """
    root = Path(root).resolve()
    entry = Path(command[command.index("--file") + 1])
    manifest = root / "slop.packages"
    declared = {}
    if manifest.is_file() and not bundle.linked(manifest):
        declared = {name: digest for name, (_, digest) in bundle.locate(root).items()}
    missing = False
    for component in components.values():
        for module in component.modules:
            if module.role == "project":
                disk = root.joinpath(*module.path.split(".")).with_suffix(".slop")
                missing |= not disk.is_file()
            elif module.role == "package":
                missing |= module.package not in declared
    if not missing:
        return None
    holder = tempfile.TemporaryDirectory(prefix=".slop-component-")
    base = Path(holder.name)
    shadow = base / "root"
    shadow.mkdir()
    remap = {}

    def place(target, source, original):
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(source)
        remap[str(target)] = str(original)

    for current, dirs, names in root.walk():
        for dirname in dirs:
            if bundle.linked(current / dirname):
                raise Failure("component_import", "expected caller directories without symlinks")
        for filename in names:
            if not filename.endswith(".slop"):
                continue
            source_path = current / filename
            if bundle.linked(source_path) or not source_path.is_file():
                raise Failure("component_import", f"expected a regular caller source at {source_path}")
            rel = source_path.relative_to(root)
            if any(part in ("", ".", "..") for part in rel.parts):
                raise Failure("component_import", "a caller source escapes its root")
            place(shadow / rel, bundle.source_bytes(source_path), source_path)
    lines = []
    direct = set()
    if manifest.is_file():
        directories = bundle.package_dirs(root, declared)
        for name, _directory, digest in bundle.read_manifest(root):
            lines.append(f"{name} ../packages/{name} {digest}\n")
            direct.add(name)
        for name in declared:
            for row in bundle.scan_package(name, directories[name]):
                place(base / "packages" / name / row.path, row.source, directories[name] / row.path)
    for component in components.values():
        for row in component.package_files:
            if row.package in declared:
                continue
            target = base / "packages" / row.package / row.path
            if not target.exists():
                place(target, row.source, root.parent / "packages" / row.package / row.path)
        for module in component.modules:
            if module.role == "project":
                target = shadow.joinpath(*module.path.split(".")).with_suffix(".slop")
                if not target.exists():
                    place(target, module.source,
                          root.joinpath(*module.path.split(".")).with_suffix(".slop"))
            elif module.role == "package" and module.package not in declared:
                target = base / "packages" / module.package / Path(
                    module.module_id[len(module.package) + 1:])
                if not target.exists():
                    place(target, module.source, root.parent / "packages" / module.package / target.name)
        for name, digest in (component.packages or {}).items():
            # A module of the component can import a package that the caller only has through another one.
            if name not in direct and declared.get(name, digest) == digest:
                lines.append(f"{name} ../packages/{name} {digest}\n")
                direct.add(name)
                declared[name] = digest
    if lines:
        (shadow / "slop.packages").write_bytes("".join(lines).encode("utf-8"))
    try:
        rel_entry = entry.resolve().relative_to(root)
        staged_entry = shadow / rel_entry
    except ValueError:
        staged_entry = shadow / entry.name
        if not staged_entry.exists():
            place(staged_entry, bundle.source_bytes(entry), entry)
    staged = list(command)
    staged[staged.index("--file") + 1] = str(staged_entry)
    if "--root" in staged:
        staged[staged.index("--root") + 1] = str(shadow)
    remap[str(staged_entry)] = str(entry)
    return holder, staged, shadow, remap


def prove(command, components, root, std_root, *, no_z3):
    """Generate only the caller's evidence. Replay it with the same checked dependencies before linking."""
    staged = _shadow(command, components, root)
    if staged is None:
        active, active_root, holder, remap = command, root, None, {}
    else:
        holder, active, active_root, remap = staged
        # The builder confirms the revision with this same command after
        # linking. Point it at the shadow for the rest of the build, and
        # keep the shadow alive on the returned program.
        command[:] = active
    try:
        evidence = Evidence(components, active_root, std_root, no_z3=no_z3)
        _, initial, _ = verified.prove_unit(active, library=True, evidence=evidence)
        data = evidence.serialize()
        replay = Evidence(components, active_root, std_root, data)
        code, report, program = verified.prove_unit(active, library=True, evidence=replay)
        if initial["revision"] != report["revision"] or initial["c_sha256"] != report["c_sha256"]:
            raise Failure("stale_context", "the caller changed during component proof generation")
        report["certificate"].update(sha256=sha256(data).hexdigest(), bytes=len(data))
        if no_z3:
            report["certificate"]["generator"] = initial["certificate"]["generator"]
        if holder is not None:
            program.paths = [remap.get(path, path) for path in program.paths]
            for row in program.data.get("modules", ()):
                if type(row) is dict and row.get("path") in remap:
                    row["path"] = remap[row["path"]]
            report["file"] = remap.get(report.get("file"), report.get("file"))
            for row in report.get("modules", ()):
                row["path"] = remap.get(row.get("path"), row.get("path"))
            packages, files = {}, {}
            for component in components.values():
                packages.update(component.packages or {})
                for row in component.package_files:
                    files.setdefault((row.package, row.path), row)
            program.bundle_packages = packages
            program.bundle_package_files = tuple(files.values())
            program.shadow_holder = holder
            holder = None
        return code, report, program, data
    finally:
        if holder is not None:
            holder.cleanup()


def describe(report, dependencies, pinned):
    """Keep the reports flat, even when many paths lead to the same proof."""
    def summary(role, checked):
        return {"role": role, "entry": checked["entry"], "sha256": checked["executable_sha256"],
                "exports": [row["name"] for row in checked["exports"]], "certificate": checked["certificate"],
                "uses": checked.get("uses", {})}

    used = {digest: set() for digest in dependencies}
    for checked in [*dependencies.values(), report]:
        for digest, names in checked.get("uses", {}).items():
            used[digest].update(names)
    report["components"] = [dict(summary("dependency", dep), used=sorted(used[key]), pinned=key in pinned)
                            for key, dep in dependencies.items()]
    report["components"].append(summary("library", report))
    if len(dependencies) == 1:
        report["dependency"], = dependencies.values()
    else:
        report["dependencies"] = list(dependencies.values())
    for field in ("notes", "warnings"):
        report[field] = list(dict.fromkeys(line for item in [report, *dependencies.values()] for line in item[field]))
    report["checked"].insert(0, "Slop replayed each dependency's proof and checked its WebAssembly separately. "
                             "Its sources match the caller's copies byte for byte. Each caller relies only on the "
                             "contracts of verified exports. The linked library needs no external component at runtime.")
    if pinned:
        report["checked"].append("Each dependency you supplied matches a carried file byte for byte.")
