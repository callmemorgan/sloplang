"""Use independently checked WebAssembly libraries in another library's proof."""

from dataclasses import dataclass
from hashlib import sha256

from . import bundle, codeproof, native_kernel, verified
from .focus_proof import Failure


@dataclass(frozen=True)
class Component:
    """Only constructed from a successful offline check, never from carried metadata."""

    spec: codeproof.Profile
    report: dict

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


def prove(command, components, root, std_root, *, no_z3):
    """Generate only the caller's evidence. Replay it with the same checked dependencies before linking."""
    evidence = Evidence(components, root, std_root, no_z3=no_z3)
    _, initial, _ = verified.prove_unit(command, library=True, evidence=evidence)
    data = evidence.serialize()
    replay = Evidence(components, root, std_root, data)
    code, report, program = verified.prove_unit(command, library=True, evidence=replay)
    if initial["revision"] != report["revision"] or initial["c_sha256"] != report["c_sha256"]:
        raise Failure("stale_context", "the caller changed during component proof generation")
    report["certificate"].update(sha256=sha256(data).hexdigest(), bytes=len(data))
    if no_z3:
        report["certificate"]["generator"] = initial["certificate"]["generator"]
    return code, report, program, data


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
