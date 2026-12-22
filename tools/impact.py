"""Trace Focus dependencies and replay previously checked, in-memory edits."""

import argparse
from collections import OrderedDict
from copy import copy
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter_ns

from .focus import (DEFAULT_COMPILER, Diagnostic, Program, declarations, has_contract, native,
                    replace_once, separator, signature, type_names, variants)


def hashed(parts):
    return sha256(json.dumps(parts, separators=(",", ":"), sort_keys=True).encode()).hexdigest()


def reachable(graph, name):
    seen, pending = set(), [name]
    while pending:
        item = pending.pop()
        if item not in seen:
            seen.add(item)
            pending.extend(graph.get(item, ()))
    return seen


class Dependencies:
    """A syntax query, never an authority for deciding which checks can be skipped."""

    def __init__(self, program):
        self.program = program
        self.unit = program.unit
        self.calls = {}
        self.edges = {}
        self.signatures = program.signatures | program.types
        self.definitions = self.signatures.copy()
        self.module_versions = {}
        if program.modules:
            for module in program.modules.values():
                if module is not program.entry:
                    path = program.module_label(module)
                    self.module_versions[path] = sha256(module.data).hexdigest()
            for name in program.imported:
                owner = program.constructors.get(name, name)
                module = program.modules[program.entry.imports[owner]]
                self.signatures[name] = "\n".join(program.module_context({owner}))
                self.definitions[name] = module.public[owner].definition(module.data)
        for node in program.declarations:
            if node.kind in ("record", "tags", "callback"):
                name = node.children[0].text(program.data)
                self.edges[name] = set(type_names(node, program.data))
                # Include the private Token layout even though Focus normally
                # renders only the constructors used by the selected function.
                self.signatures[name] = self.definitions[name] = node.definition(program.data)
                for case, _ in variants(node, program.data):
                    self.edges[case] = {name}
        for name in program.names():
            self._function(program, name)
        for variant, owner in program.constructors.items():
            if variant != owner:
                self.edges[variant] = {owner}

    def _function(self, program, name):
        fn = program.function(name)
        calls, types = program.references(name)
        self.calls[name] = calls
        self.edges[name] = calls | types | set(type_names(fn, program.data))
        self.definitions[name] = fn.definition(program.data)

    def edited(self, name, candidate):
        """Re-resolve the new body's edges, including newly introduced calls."""
        p = copy(self.program)
        p.data = candidate
        fn, = (n for n in declarations(p.compiler, candidate)
               if n.kind == "function" and n.children[0].text(candidate) == name)
        if signature(fn, candidate) != p.signatures[name]:
            raise ValueError("function signature changed")
        p.functions = {name: fn}
        changed = copy(self)
        changed.calls = self.calls.copy()
        changed.edges = self.edges.copy()
        changed.definitions = self.definitions.copy()
        changed._function(p, name)
        return changed

    def describe(self, name):
        if name not in self.signatures:
            raise ValueError(f"unknown definition {name}")
        users = {}
        for caller, calls in self.calls.items():
            for dep in calls:
                users.setdefault(dep, set()).add(caller)
        direct = users.get(name, set())
        indirect = reachable(users, name) - direct - {name}
        deps = sorted(reachable(self.edges, name))
        imported = self.module_versions if self.program.imported.intersection(deps) else {}
        return {
            "name": name,
            "direct_callers": [n for n in self.calls if n in direct],
            "indirect_callers": [n for n in self.calls if n in indirect],
            "calls": sorted(self.calls.get(name, ())),
            "definition_sha256": hashed([self.unit, name, self.definitions[name]]),
            "signature_sha256": hashed([self.unit, name, self.signatures[name]]),
            "interfaces_sha256": hashed([self.unit, [(d, self.signatures.get(d)) for d in deps]]),
            # A private helper in another module can change a public function's
            # behavior. Conservatively include every imported file in that case.
            "dependencies_sha256": hashed([self.unit, [(d, self.definitions.get(d)) for d in deps], imported]),
        }


class Impact:
    """One source snapshot and a bounded LRU of successful whole-unit C outputs."""

    def __init__(self, program, capacity=16):
        if capacity < 1:
            raise ValueError("cache capacity must be positive")
        self.program = program
        self.capacity = capacity
        self._cache = OrderedDict()
        self.graph = Dependencies(program)

    def current(self, name, against=None):
        p = self.program
        revision = p.revision(name)
        p.require_current(name, revision if against is None else against)
        return revision

    def candidate(self, name, body):
        p = self.program
        end = p.function(name).end
        start = end - len(p.body(name).encode())
        return p.data[:start] + body.encode() + p.data[end:]

    def check(self, name, body, against=None):
        """Return (C bytes, exact cache hit). A miss invokes the full checker."""
        p = self.program
        p.function(name)
        revision = self.current(name, against)
        # Focus hashes source, binary, ABI and the complete transitive import
        # snapshot. Never use a caller-supplied fingerprint to admit an edit.
        key = (p.entry_path, name, revision, sha256(body.encode()).digest())
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key], True
        result = p.check(name, body, revision)
        self.current(name, revision)
        if not result:
            raise ValueError("empty compiler output")
        self._cache[key] = result
        if len(self._cache) > self.capacity:
            self._cache.popitem(last=False)
        return result, False

    def clean(self, name, body):
        """Generate C in a new process without consulting any cached result."""
        self.current(name)
        p = self.program
        output = native(p.compiler, self.candidate(name, body), *p.flags)
        self.current(name)
        return output

    def report(self, name, replacement=None, against=None, *, indexed=False):
        p = self.program
        revision = self.current(name, against)
        old = self.graph.describe(name)
        result = dict(old, revision=revision, validation="unchecked",
                      scope=("Callers in selected unit. Written interfaces include imported public types. "
                             "Dependencies conservatively include all imports if any is reached."))
        if {"Ok", "Err"}.intersection(self.graph.signatures):
            result["scope"] += " Visible Ok and Err values may include extra callers from built-in Result syntax."
        if replacement is None:
            return result
        body = replace_once(p.body(name), replacement)
        checked, hit = self.check(name, body, revision)
        try:
            if checked != self.clean(name, body):
                raise ValueError("cached and fresh C differ")
        except (ValueError, OSError):
            self._cache.clear()
            raise
        candidate = self.candidate(name, body)
        after = self.graph.edited(name, candidate).describe(name)
        if indexed:
            entries = index(p, candidate, checked)
            affected = {name, *after["direct_callers"], *after["indirect_callers"]}
            if any(p.function_templates[self.graph.unit, n] for n in affected):
                result["scope"] += " Effects combine all emitted specializations. Unused templates have no row."
            after["effects"] = {n: indexed_effects(entries[self.graph.unit, n])
                                for n in p.names() if n in affected}
        self.current(name, revision)
        result.update(after=after, validation="checked", cache_hit=hit, clean_match=True,
                      changed=old["definition_sha256"] != after["definition_sha256"],
                      written_signature_changed=old["signature_sha256"] != after["signature_sha256"],
                      emitted_sha256=sha256(checked).hexdigest())
        return result


def control_flags(program):
    """C equivalence tests only. A contracted dependency needs explicit erasure."""
    if program.contracts or any(has_contract(node) for module in program.modules.values()
                                for node in module.public.values()):
        return ["--no-verify"]
    return []


def control_body(program, name):
    """Introduce a local and an inert branch. Body behavior stays unchanged."""
    return control_definition(program.function(name), program.data)


def control_definition(fn, data):
    """Use the same edit for private and public functions in imported modules."""
    expr = fn.children[-1]
    raw = data[separator(fn, data) + 1:fn.end].lstrip()
    local = b"impact_probe"
    while local in fn.text(data).encode():
        local += b"_"
    extra = b"\n let " + local + b"=0\n if " + local + b"==0 then () else ()\n"
    if expr.kind == "block":
        pos = expr.start + 1 - (fn.end - len(raw))
        return (raw[:pos] + extra + raw[pos:]).decode()
    return (b"{" + extra + raw + b"\n}").decode()


def index(program, data, emitted):
    """Group validated C intervals by source function and specialization."""
    rows = json.loads(native(program.compiler, data, *program.flags, "--index"))
    if not isinstance(rows, list):
        raise ValueError("expected a list of definitions")
    sources = {str(m.path): m.data for m in program.modules.values()}
    sources[program.unit] = data
    # An unused generic function has no C interval. Ordinary functions have
    # exactly one, including private functions in transitive dependencies.
    entries = {key: {} for key in program.function_templates}
    prior = 0
    for row in rows:
        offsets = ("start", "end", "c_start", "c_end")
        if (not isinstance(row, dict) or "file" not in row or "effects" not in row
                or any(type(row.get(k)) is not int for k in offsets)):
            raise ValueError("invalid definition metadata")
        path, name, effects = row["file"], row.get("name"), row["effects"]
        if (not isinstance(name, str) or not isinstance(path, (str, type(None))) or path not in sources
                or not 0 <= row["start"] < row["end"] <= len(sources[path])):
            raise ValueError("invalid definition source")
        if (effects is not None and (not isinstance(effects, list)
                                     or not all(isinstance(s, str) for s in effects))):
            raise ValueError("invalid effect metadata")
        key = path, name
        if key not in entries:
            raise ValueError("definition index disagrees with source")
        instance = row.get("specialization")
        if program.function_templates[key]:
            if not isinstance(instance, str) or not instance:
                raise ValueError("invalid function specialization")
        elif "specialization" in row:
            raise ValueError("unexpected function specialization")
        start, end = row["c_start"], row["c_end"]
        if instance in entries[key] or not prior <= start < end <= len(emitted):
            raise ValueError("invalid C definition range")
        entries[key][instance] = row
        prior = end
    if any(not entries[key] and not generic for key, generic in program.function_templates.items()):
        raise ValueError("definition index disagrees with source")
    return entries


def indexed_effects(instances):
    """Union emitted effect rows. Compiler code and unused templates have no row."""
    if not instances or any(row["effects"] is None for row in instances.values()):
        return None
    return list(dict.fromkeys(label for row in instances.values() for label in row["effects"]))


def benchmark(program, *, indexed=True):
    """One changed body per target. Exclude setup and index queries from timings."""
    session = Impact(program)
    original = native(program.compiler, program.data, *program.flags)
    base = index(program, program.data, original) if indexed else {}
    total = sum(map(len, base.values()))
    rows = []
    for name in program.names():
        body = control_body(program, name)
        begin = perf_counter_ns()
        cold, hit1 = session.check(name, body)
        mid = perf_counter_ns()
        cached, hit2 = session.check(name, body)
        replay = perf_counter_ns()
        clean = session.clean(name, body)
        end = perf_counter_ns()
        if hit1 or not hit2 or cold != cached or cached != clean:
            raise ValueError(f"{name} failed cache replay")
        row = dict(name=name, miss_ns=mid - begin, cached_ns=replay - mid, clean_ns=end - replay,
                   c_changed=clean != original, c_sha256=sha256(clean).hexdigest())
        if indexed:
            key = session.graph.unit, name
            spans = index(program, session.candidate(name, body), clean)
            if any(base[d].keys() != spans[d].keys() for d in base):
                raise ValueError(f"{name} changed the definition index")
            if any(base[d][i]["effects"] != spans[d][i]["effects"] for d in base for i in base[d]):
                raise ValueError(f"{name} changed the effect index")
            # Intervals for different specializations can be interleaved with
            # other definitions. Keep every untouched gap from the baseline.
            parts, cursor, reused = [], 0, len(original)
            for instance, before in base[key].items():
                after = spans[key][instance]
                parts.extend((original[cursor:before["c_start"]], cold[after["c_start"]:after["c_end"]]))
                cursor = before["c_end"]
                reused -= cursor - before["c_start"]
            parts.append(original[cursor:])
            if b"".join(parts) != clean:
                raise ValueError(f"{name} changed C outside its definition")
            row["reused_definitions"] = total - len(base[key])
            row["reused_bytes"] = reused
        rows.append(row)
    if not rows:
        raise ValueError("no functions in selected unit")
    session.current(rows[-1]["name"])
    return {
        "functions": len(rows), "clean_matches": len(rows),
        "changed_c": sum(r["c_changed"] for r in rows), "indexed": indexed,
        "snapshot_sha256": program.snapshot.hex(), "original_c_sha256": sha256(original).hexdigest(),
        "control": "Inserted one unused branch per target, then replayed the exact same edit.",
        "scope": "Fresh native C on a miss. Replay checks the snapshot and returns cached bytes.",
        "median_ns": {k: median(r[k + "_ns"] for r in rows) for k in ("miss", "cached", "clean")},
        "rows": rows,
    }


def print_report(result):
    if "median_ns" in result:
        print(result["control"])
        print(result["scope"])
        print(f"{result['clean_matches']}/{result['functions']} fresh outputs matched")
        print(f"{result['changed_c']}/{result['functions']} edits changed the generated C")
        for key, value in result["median_ns"].items():
            print(f"Median {key:<7} {value / 1e6:.3f} ms")
        if result["indexed"]:
            print("All C replacements for each source function matched a clean rebuild.")
        return
    print(result["scope"])
    print("Direct callers  ", ", ".join(result["direct_callers"]) or "none")
    print("Indirect callers", ", ".join(result["indirect_callers"]) or "none")
    if result["validation"] == "unchecked":
        print("Syntax only. No body checked.")
    else:
        state = "changed" if result["changed"] else "unchanged"
        print(f"Definition {state}. Written signature unchanged. Whole-program check and clean C matched.")
        if "effects" in result["after"]:
            print("Effects after edit", json.dumps(result["after"]["effects"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", nargs="?")
    parser.add_argument("--file", type=Path)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--std-root", type=Path, help="trusted std directory")
    parser.add_argument("--compiler", type=Path, default=DEFAULT_COMPILER)
    parser.add_argument("--replace", nargs=2, metavar=("OLD", "NEW"))
    parser.add_argument("--against", help="expected Focus revision")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--benchmark", action="store_true", help="measure cold and exact repeat checks")
    parser.add_argument("--index", action=argparse.BooleanOptionalAction, default=None,
                        help="show effects after an edit or check C reconstruction (default for --benchmark)")
    args = parser.parse_args()
    if args.benchmark and (args.name or args.replace or args.against):
        parser.error("--benchmark measures every function and takes no edit")
    if not args.benchmark and (not args.name or args.index and not args.replace):
        parser.error("provide a function, a function with --replace and --index, or --benchmark")
    try:
        program = Program.load(args.file, args.compiler, args.root, args.std_root)
        if args.benchmark:
            result = benchmark(program, indexed=args.index is not False)
        else:
            result = Impact(program).report(args.name, args.replace, args.against, indexed=args.index)
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            print_report(result)
    except (OSError, ValueError) as exc:
        message = {"error": str(exc)}
        if isinstance(exc, Diagnostic):
            message.update(exc.fields)
        explanation = exc.explain() if isinstance(exc, Diagnostic) else str(exc)
        print(json.dumps(message) if args.json else explanation, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
