"""Use one independently checked WebAssembly library in another library's proof."""

from dataclasses import dataclass
from hashlib import sha256

from . import bundle, certificates, codeproof, verified
from .focus_proof import Failure


@dataclass(frozen=True)
class Component:
    """Only constructed from a successful offline check, never from carried metadata."""

    spec: codeproof.Profile
    report: dict

    def bind(self, program, root, std_root):
        """Identify exactly the bodies already proved and all edges crossing into them.

        The compiler resolves imports from the two roots. Requiring the same
        role, import path and source for the entire closure preserves even
        private helpers used in contracts. File numbers can change.
        """
        modules = bundle.collect(program, root, std_root)
        bundle.check_names(modules)
        indices = {(m.role, m.path): i for i, m in enumerate(modules)}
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

        used = set()
        for caller, calls in program.runtime_calls.items():
            # A proof-only reference can rely on an equation just as an
            # executable call relies on its preconditions and postconditions.
            for target in (*calls, *(site.text for site in program.equations.sites[caller])):
                if caller in covered:
                    if target not in covered:
                        raise Failure("component_boundary", "the component depends on its caller")
                elif target in covered:
                    if target not in exports:
                        name = program.functions[target].name
                        raise Failure("component_export", f"the component does not export {name}")
                    used.add(exports[target])
        if not used:
            raise Failure("component_import", "no call uses a certified export of this component")
        return frozenset(covered), sorted(used)


class Evidence(certificates.Evidence):
    """A caller certificate also pins the exact independent library, including its code."""

    def __init__(self, component, root, std_root, data=None, *, no_z3=False):
        super().__init__(data, no_z3=no_z3)
        self.component, self.root, self.std_root = component, root, std_root

    def begin(self, program, target, library, *, focus=False):
        if not library or target != bundle.TARGET or focus:
            raise Failure("component_boundary", "expected a WebAssembly library proof")
        digest = self.component.report["executable_sha256"]
        if self.replaying and self.document["unit"].pop("component_sha256", None) != digest:
            raise Failure("component_digest", "the component differs from the one in the caller's proof")
        super().begin(program, target, library)
        self.document["unit"]["component_sha256"] = digest
        covered, self.used = self.component.bind(program, self.root, self.std_root)
        return covered


def prove(command, component, root, std_root, *, no_z3):
    """Generate only the caller's evidence. Replay it with the same checked dependency before linking."""
    evidence = Evidence(component, root, std_root, no_z3=no_z3)
    _, initial, _ = verified.prove_unit(command, library=True, evidence=evidence)
    data = evidence.serialize()
    replay = Evidence(component, root, std_root, data)
    code, report, program = verified.prove_unit(command, library=True, evidence=replay)
    if initial["revision"] != report["revision"] or initial["c_sha256"] != report["c_sha256"]:
        raise Failure("stale_context", "the caller changed during component proof generation")
    report["certificate"].update(sha256=sha256(data).hexdigest(), bytes=len(data))
    if no_z3:
        report["certificate"]["generator"] = initial["certificate"]["generator"]
    return code, report, program, data


def describe(report, dependency, used, *, pinned):
    """Keep each proof's claims, assumptions and question counts with its own artifact."""
    def summary(role, checked):
        return {"role": role, "entry": checked["entry"], "sha256": checked["executable_sha256"],
                "exports": [row["name"] for row in checked["exports"]], "certificate": checked["certificate"]}

    report["components"] = [dict(summary("dependency", dependency), used=used, pinned=pinned),
                            summary("library", report)]
    report["dependency"] = dependency
    report["notes"] = list(dict.fromkeys(report["notes"] + dependency["notes"]))
    report["warnings"] = list(dict.fromkeys(report["warnings"] + dependency["warnings"]))
    report["checked"].insert(0, "Slop replayed the dependency's proof and checked its WebAssembly separately. "
                             "Its sources match the caller's copies byte for byte. The caller relies only on the "
                             "contracts of verified exports. The linked library needs no external component at runtime.")
    if pinned:
        report["checked"].append("The dependency matches the file you supplied byte for byte.")
