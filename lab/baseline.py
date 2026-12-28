"""Check that a new version keeps the promises in the contracts of an old one.

A proof shows that a program meets its contracts, even after an edit made them weaker.
Compare the public functions of two versions instead. The new one must accept every
input the old one accepted. For such an input it may allow only outcomes the old one
allowed. The old version supplies declarations. Its bodies are never checked.
"""

from copy import copy
from dataclasses import replace
from functools import partial
from itertools import islice, product
import os.path
from pathlib import Path
import re

# Load the proof cache before anything else that a proof uses.
from .focus_proof import Failure, count, native, show_argument
from . import evaluate, proof_calls, storage
from .codeproof import byte_slice
from .contracts import (LOGIC, SLICE_ELEMENTS, WRITABLE, Check, Marker, Option, Outcome, Rejected, Slice, Union,
                        decide, settings, solver_problem, values)
from .data_types import Product
from .output_logic import mentions


def declaration(program, ty):
    """The module, name and type arguments of a declared type. Its key also depends on import order."""
    owner, args = ty, ()
    if ty in program.options:
        owner, *args = program.options[ty]
    elif ty in program.types.instances:
        owner, args = program.types.instances[ty].key
    file, name = owner.split("_", 1)
    return int(file), name, tuple(args)


def members(program, ty):
    """Name the kind of a declared type and list its fields or cases in order."""
    if ty in program.records:
        return "record", program.records[ty]
    if ty in program.unions:
        return "union", program.unions[ty]
    if ty in program.options:
        return "option", {"None": None, "Some": program.options[ty][1]}
    return ("marker", {}) if ty in program.markers else None


def stored(program, ty):
    return ty in program.static.types or storage.element(ty) in program.static.types


class Types:
    """Pair each type key of the new version with the same declaration in the baseline."""

    def __init__(self, new, old):
        self.new, self.old = new, old
        self.pairs = {}
        self.refined = []

    def module(self, new, old):
        a, b = self.new.paths, self.old.paths
        if not new or not old:
            return new == old  # The two entry files can have different names.
        if a[new] in b or b[old] in a:
            return a[new] == b[old]
        # A copy of a project keeps the path from its entry file to each import.
        return (os.path.relpath(a[new], os.path.dirname(a[0])) ==
                os.path.relpath(b[old], os.path.dirname(b[0])))

    def paired(self, file, name, prior, label):
        return name == label and self.module(file, prior)

    def same(self, new, old, fn, site):
        """Do both keys name one declaration? Reject the new one if its layout differs."""
        if new in self.pairs:
            return self.pairs[new] == old
        a, b = self.new, self.old
        if stored(a, new) and stored(b, old):
            a.reject(fn, site, "unsupported_proof", "cannot compare stored functions with a baseline yet")

        def match(left, right):
            return len(left) == len(right) and all(self.same(x, y, fn, site) for x, y in zip(left, right))

        if storage.element(new) in a.records and storage.element(old) in b.records:
            return self.same(storage.element(new), storage.element(old), fn, site)
        if new in a.results and old in b.results:
            if not match(a.results[new], b.results[old]):
                return False
        elif members(a, new) and members(b, old):
            (file, name, args), (prior, label, expected) = declaration(a, new), declaration(b, old)
            if not self.paired(file, name, prior, label) or not match(args, expected):
                return False
            self.layout(new, old, name, fn, site)
        else:
            # These keys mean the same in every program.
            return new == old and (new in a.bounds or new in ("Unit", "Bool", "Bytes")
                                   or storage.element(new) in SLICE_ELEMENTS)
        self.pairs[new] = old
        return True

    def layout(self, new, old, name, fn, site):
        a, b = self.new, self.old
        goal = {"instance": name}  # The key of a generic type means nothing to a reader.
        if decl := a.layouts.get(new) or a.union_decls.get(new):
            fn, site = decl, decl.node.args[0]
        if before := b.layouts.get(old) or b.union_decls.get(old):
            goal["goal"] = b.source(before, before.node)
        (kind, now), (prior, then) = members(a, new), members(b, old)
        if (kind != prior or list(now) != list(then) or any(
                (x is None) != (y is None) or x is not None and not self.same(x, y, fn, site)
                for x, y in zip(now.values(), then.values()))):
            a.reject(fn, site, "changed_type", f"the declaration of {name} no longer matches the baseline", **goal)
        if narrower(*(bounds(p, declaration(p, ty)[0], name) for p, ty in ((a, new), (b, old)))):
            a.reject(fn, site, "changed_type", f"{name} now accepts fewer types", **goal)
        if kind == "record":
            if a.layouts[new].private and not b.layouts[old].private:
                a.reject(fn, site, "changed_type", f"only its own module can construct {name} now", **goal)
            if b.layouts[old].invariant:
                self.refined.append((new, old))  # Nested records come first.

    def translate(self, value):
        """The same payload terms under the type names of the baseline."""
        if isinstance(value, Slice) and isinstance(value.data, storage.Columns):
            return replace(value, element=self.pairs[value.element], data=self.translate(value.data))
        if isinstance(value, storage.Columns):
            ty = self.pairs[value.ty]
            return storage.Columns(ty, self.old.records[ty], {k: self.translate(a) for k, a in value.arrays.items()})
        if isinstance(value, Product):
            return Product(self.pairs[value.ty], {k: self.translate(v) for k, v in value.items()})
        if isinstance(value, Union):
            return Union(self.pairs[value.ty], value.tag, {k: self.translate(v) for k, v in value.slots.items()})
        if isinstance(value, Option):
            return Option(self.pairs[value.ty], value.present, self.translate(value.payload))
        if isinstance(value, Outcome):
            return Outcome(value.ok, self.translate(value.success), self.translate(value.error))
        return Marker(self.pairs[value.symbol]) if isinstance(value, Marker) else value


def streams(program, fn):
    """The streams on which this contract allows output. Every other one stays empty.

    A contract has to mention a stream to allow output there, and what the body writes
    plays no part. An old body can also write to a stream that its contract forgot. It
    would fail its own proof, so it promised nothing about that stream.
    """
    return dict.fromkeys((*evaluate.writable(fn), *program.output.writes[fn.symbol]))


def numbers(ops, value):
    """The integers that an example shows, with one length for each slice."""
    if isinstance(value, Slice):
        return [value.length]
    if isinstance(value, Union):
        value = value.slots
    elif isinstance(value, Option):
        value = {"Some": value.payload}
    elif isinstance(value, Outcome):
        value = {"Ok": value.success, "Err": value.error}
    if isinstance(value, dict):
        return [n for part in value.values() for n in numbers(ops, part)]
    return [value] if ops.is_int(value) else []


class Question(Check):
    """One set of inputs and outcomes, read through the declarations of either version.

    Each version keeps its own types and defining functions. The symbols, facts and
    solver belong to the question. A single counter names every value, so two values
    from different versions can never share a name by accident.
    """

    def __init__(self, program, fn):
        super().__init__(program, fn)
        self.shown = {}
        self.run = None

    def read(self, program, fn, inputs):
        self.program, self.fn, self.scope, self.initial = program, fn, fn, inputs

    def arguments(self):
        fn, site = self.fn, self.fn.node.args[1]
        self.initial = {name: self.parameter(name, ty, mode, site) for name, ty, mode in fn.params}
        self.shown = {"inputs": self.initial}
        return self.initial

    def outcomes(self):
        """Any well-typed result and final values, and any bytes on each stream that the contract allows."""
        fn = self.fn
        changes = {name: self.final(ty, mode, self.initial[name], fn.node.args[1])
                   for name, ty, mode in fn.params if mode in WRITABLE}
        if fn.result != "Unit":
            changes["out"] = self.fresh(fn.result, fn.node.args[2])
        allowed = streams(self.program, fn)
        written = {name: self.trace(fn.node) if name in allowed else self.literal(b"")
                   for name in self.program.output.used[fn.symbol]}
        self.shown.update(changes=changes, streams=written)
        return changes, written

    def model(self, test, site, *assumptions, **options):
        try:
            model = super().model(test, site, *assumptions, **options)
            if model is None or options.get("diagnostic") or self.counted(model):
                return model
            # The solver knows rules about byte counts, not their values. Spell
            # them out for short slices, so small examples add up their own bytes.
            ends = [self.ops.IntVal(n) for n in range(9)]
            for data, byte in tuple(self.counts.positions):
                for end in ends:
                    self.counts(self, Slice("u8", data, ends[0], end, []), byte)
            example, _ = self.small(self.ops.And(test, *assumptions))
            if example is None:
                # Find some bytes that really fail, or leave the question open.
                example = super().model(test, site, *assumptions)
            return example
        except Failure as exc:
            if exc.fields["code"] != "certificate_open":
                raise
            self.reject(site or self.fn.node, "unknown", "local search could not decide this question",
                        detail=str(exc))

    def counted(self, model):
        """Does each byte count in this example match its own bytes?"""
        for (data, byte), prefixes in self.counts.positions.items():
            for end, claim in prefixes.items():
                last = values(model, end)
                if not 0 <= last <= 256 or values(model, claim) != sum(
                        values(model, data[i] == byte) for i in range(last)):
                    return False
        return True

    def small(self, violation):
        """Look for an example with small numbers. An inconclusive search finds none."""
        terms = numbers(self.ops, self.shown)
        for cap in (1, 3, 8, 16, 255) if terms else ():
            bounds = self.ops.And(*(self.ops.And(-cap <= n, n <= cap) for n in terms))
            example = self.model(violation, None, bounds, diagnostic=True)
            if example is not None and self.counted(example):
                return example, self.ops.And(violation, bounds)
        return None, violation

    def slice_witness(self, model, violation, node):
        example, violation = self.small(violation)
        model = model if example is None else example
        return model if self.counts.used else super().slice_witness(model, violation, node)

    def counterexample(self, model, condition, args, outcome):
        info = super().counterexample(model, condition, args, outcome)
        if info["witness"] == "count" and self.counted(model):
            info["witness"] = "input"
        if self.run is not None and info["witness"] == "input":
            info.update(witness="contract", replay=self.run(info["inputs"]))
        return info


def joint(new, old, evidence):
    """Copies that share one solver profile, wide enough for the clauses of either version."""
    quantified, typed = new.quantified or old.quantified, new.typed_slices or old.typed_slices
    logic = "AUFLIA" if quantified else "QF_AUFLIA" if typed else LOGIC
    if "NIA" in new.logic+old.logic:
        logic = logic.replace("LIA", "NIA")
    pair = copy(new), copy(old)
    for program in pair:
        vars(program).update(evidence=evidence, logic=logic, quantified=quantified, typed_slices=typed,
                             byte_terms=new.byte_terms or old.byte_terms, storage=program.storage or new.storage or old.storage,
                             called_names=new.called_names | old.called_names)
        program.output = copy(program.output)
        program.output.expand = new.output.expand or old.output.expand
    return pair


def begin(evidence, new, old):
    # No build, library or edit has this target. Evidence for a comparison
    # can never stand in for a proof of either program.
    unit = copy(new)
    unit.sources = new.sources+old.sources
    unit.data = dict(new.data, target=f"baseline {len(new.sources)}")
    evidence.begin(unit, "baseline", False)


def load(compiler, project, path, *, root=None, std_root=None, target=None, evidence=None, prefer=()):
    """Read the declarations of a version. Its bodies stay unproved, since they promise nothing."""
    from .contracts import Program
    from .verified import command_for

    # Any function can stand for its module here, and main comes with the whole program.
    names = re.findall(rb"^[ \t]*(?:pub[ \t]+)?fn[ \t]+([A-Za-z_][A-Za-z_0-9]*)", Path(path).read_bytes(), re.M)
    names = [name.decode() for name in names]
    if not names:
        raise Failure("empty_baseline", f"{path} declares no function to compare", 2)
    subject = next((name for name in ("main", *prefer) if name in names), names[0])
    command = command_for(compiler, project, path, root, std_root, target, subject=subject)
    data = native([*command, "--proof-unit" if subject == "main" else "--proof-library"])
    del data["candidate_c"]
    return Program(data, evidence=evidence)


def review(program, compiler, project, path, *, root=None, std_root=None):
    """Compare a verified program with an older version of its source file."""
    from .certificates import Evidence

    evidence = Evidence(no_z3=True) if program.replaying else None
    old = load(compiler, project, path, root=root, std_root=std_root, evidence=evidence,
               prefer=[fn.base for fn in interface(program)])
    try:
        report = compare(program, old, evidence=evidence)
        if evidence is not None:
            # Check the steps that the search found, from their saved form alone.
            from . import native_kernel
            report = compare(program, old, evidence=native_kernel.Evidence(evidence.serialize()))
    except Rejected as exc:
        raise Failure(exc.diagnostic["code"], str(exc), fields=exc.diagnostic) from exc
    return report


def interface(program):
    """The functions a client can call, in source order. A generic one appears once per instance."""
    found = [f for f in program.functions.values() if f.symbol == "main" or f.public and not f.file]
    return sorted(found, key=lambda f: f.node.start)


class Meaning:
    """Do two functions that give contracts a meaning compute the same, apart from the names in them?"""

    def __init__(self, new, old):
        self.new, self.old = new, old
        self.pairs = set()

    def same(self, new, old):
        if (new, old) in self.pairs:
            return True  # Both end, so their calls of each other can be taken as equal.
        a, b = self.new.functions[new], self.old.functions[old]
        (kind, left), (other, right) = self.parts(self.new, a), self.parts(self.old, b)
        if (kind != other or len(left) != len(right) or a.result != b.result or
                [row[1:] for row in a.params] != [row[1:] for row in b.params]):
            return False
        kept, self.pairs = self.pairs, self.pairs | {(new, old)}
        names = {x: y for (x, _, _), (y, _, _) in zip(a.params, b.params)}
        if all(self.match(x, y, names, {y: x for x, y in names.items()}) for x, y in zip(left, right)):
            return True
        self.pairs = kept
        return False

    def parts(self, program, fn):
        """What a contract takes from this function: its domain, and its body or its equation."""
        clauses = [clause.args[0] for clause in fn.pre]
        if fn.symbol in program.definitions:
            return "definition", [*clauses, *(m.args[0] for m in fn.measures), fn.body]
        equation = proof_calls.equation(fn)
        return "equation" if equation else None, [*clauses, *([equation] if equation else ())]

    def match(self, a, b, names, back):
        """Compare two trees. The two maps give each local name its counterpart, in both directions."""
        if (a.kind, a.ty, len(a.args)) != (b.kind, b.ty, len(b.args)):
            return False
        if a.kind == "NAME":
            if a.text in self.new.functions or b.text in self.old.functions:
                return a.text in self.new.functions and b.text in self.old.functions and self.same(a.text, b.text)
            return names.get(a.text, a.text) == b.text and back.get(b.text, b.text) == a.text
        if a.kind == "proof_call":
            return self.same(a.text, b.text) and all(self.match(x, y, names, back) for x, y in zip(a.args[1:], b.args[1:]))
        if a.text != b.text:
            return False
        if a.kind in ("block", "lambda"):
            names, back = dict(names), dict(back)
        if a.kind in ("bind", "typed_bind", "lambda"):
            # The value of a binding can still use an older meaning of its name.
            (x, *rest), (y, *others) = a.args, b.args
            values = a.kind == "lambda" or all(self.match(p, q, names, back) for p, q in zip(rest, others))
            names[x.text], back[y.text] = y.text, x.text
            return values and (a.kind != "lambda" or all(self.match(p, q, names, back) for p, q in zip(rest, others)))
        return all(self.match(x, y, names, back) for x, y in zip(a.args, b.args))


def difference(new, old, found, base):
    """Small arguments that show how the meaning changed."""
    if not found or found[0].fn.base != base.base or [p[1:] for p in found[0].fn.params] != [p[1:] for p in base.params]:
        return ""
    fn, bounds = found[0].fn, new.bounds
    lists = [{"len": n, "default": 0, "items": [[i, x] for i, x in enumerate(cells) if x]}
             for n in range(3) for cells in product(range(3), repeat=n)]
    choices = [lists if mode == "borrowed" or ty == "Bytes" else (False, True) if ty == "Bool" else
               [n for n in (0, 1, 2, 3, -1, -2) if bounds[ty][0] <= n] for _, ty, mode in base.params]
    for values in islice(product(*choices), 2000):
        now, then = (dict(zip((name for name, _, _ in f.params), values)) for f in (fn, base))
        try:
            if not evaluate.admits(new, fn, now) or not evaluate.admits(old, base, then):
                continue
            here, there = evaluate.meaning(new, fn, now), evaluate.meaning(old, base, then)
        except (evaluate.Unsupported, evaluate.Stopped):
            continue
        if here != there:
            given = " and ".join(f"{name}={show_argument(value)}" for name, value in then.items())
            return f". For {given} it gives {show_argument(there)} there and {show_argument(here)} here"
    return ""


def share(new, old, symbols, public):
    """Give both versions one table for each function that calls itself, and refuse one that changed.

    The new version proved its own definitions, so an old one with the same meaning needs no proof.
    """
    new.definitions = {symbol: replace(d, program=new) for symbol, d in new.definitions.items()}
    shared = {}
    for symbol in sorted(symbols & old.definitions.keys()):
        base = old.functions[symbol]
        found = sorted(new.definitions.values(), key=lambda d: (d.fn.base != base.base, d.fn.symbol))
        if symbol in public:
            # A private copy cannot stand in for the function a client calls.
            found = [d for d in found if d.fn.public and not d.fn.file and d.fn.base == base.base]
        twin = next((d for d in found if Meaning(new, old).same(d.fn.symbol, symbol)), None)
        if twin is None:
            change = difference(new, old, found, base)
            why = (f"{base.base} means something else in the new version{change}" if change else
                   f"{base.base} changed, so contracts that use it can't be compared"
                   if found and found[0].fn.base == base.base else
                   f"a contract uses {base.base}, and nothing in the contracts of the new version means the same, "
                   "so they can't be compared")
            old.reject(base, base.node.args[0], "changed_definition", why)
        shared[symbol] = twin
    old.definitions = shared


def definitions(new, old, selected):
    """Plan the equations that these clauses use. Proof steps inside baseline bodies promise nothing."""
    equations = proof_calls.Equations(old.functions, old.static)
    needed, todo = set(), [f.symbol for f in selected]
    while todo:
        symbol = todo.pop()
        if symbol not in needed:
            needed.add(symbol)
            todo.extend(equations.header.get(symbol, ()))
    share(new, old, needed, {f.symbol for f in selected})
    equations.sites = {s: sites[:len(equations.header[s])] if s in needed else ()
                       for s, sites in equations.sites.items()}
    equations.plan(old, dict.fromkeys(old.functions, ()))
    old.equations = equations


def helpers(old, selected):
    """Every function that gives a contract its meaning, each one once."""
    header, found = old.equations.header, {}
    todo = [symbol for fn in selected for symbol in header[fn.symbol]]
    while todo:
        symbol = todo.pop()
        if symbol not in found:
            found[symbol] = old.functions[symbol]
            todo.extend(header[symbol])
    return sorted(found.values(), key=lambda fn: (fn.file, fn.node.start))


def well_defined(old, fn):
    """A clause that can read out of bounds has no fixed meaning to keep. Check each one on its own."""
    equations = old.equations
    if fn.symbol in equations.checked:
        return
    for symbol in equations.header[fn.symbol]:
        well_defined(old, old.functions[symbol])
    check = Question(old, fn)
    inputs = check.arguments()
    for clause in fn.pre:
        check.precondition = clause
        check.add(check.predicate(clause, inputs, check_reads=True))
        check.precondition = None
    changes, written = check.outcomes()
    for clause in fn.post:
        check.predicate(clause, {**inputs, **changes, **written}, inputs, check_reads=True)
    equations.checked.add(fn.symbol)


def heading(program, fn):
    return program.sources[fn.file][fn.node.start:fn.node.args[2].end].decode()


def bounds(program, file, name):
    """The bound on each type parameter of a declaration. Proof input lists only instances, so read the source."""
    text = re.sub(rb'"(?:[^"\\]|\\.)*"|//[^\r\n]*', b" ", program.sources[file])
    found = re.search(rb"\b(?:fn|type)\s+%s\s*\[([^]]*)\]" % name.encode(), text)
    return [part.partition(b":")[2].strip() for part in found[1].split(b",")] if found else []


def narrower(now, then):
    return any(a and a != b for a, b in zip(now, then))


def counterpart(types, base, file=0):
    """Find the function a client reaches under the same name, for the same type arguments."""
    new, old = types.new, types.old
    found = [f for f in new.functions.values() if f.file == file and f.base == base.base]
    name = base.node.args[0]
    if not any(f.public or f.symbol == "main" for f in found):
        old.reject(base, name, "removed_function",
                   f"{base.base} is no longer public" if found else f"the new version has no {base.base}")
    now, then, site = bounds(new, file, base.base), bounds(old, base.file, base.base), found[0].node.args[0]
    change = (f"takes {count(len(now), 'type argument')} instead of {len(then)}" if len(now) != len(then) else
              "now accepts fewer types" if narrower(now, then) else None)
    if change:
        new.reject(found[0], site, "changed_signature", f"{base.base} {change}", goal=heading(old, base))
    for fn in found:
        if all(types.same(a, b, fn, fn.node.args[0])
               for (_, a, _), (_, b, _) in zip(fn.substitution, base.substitution, strict=True)):
            return fn
    old.reject(base, name, "missing_instance",
               f"the new version never uses {base.name}, so there is no proof of it to compare")


def signature(types, fn, base, linked):
    """Arguments bind by position. Names may change, everything else must stay."""
    new, old, goal = types.new, types.old, heading(types.old, base)

    def slots(program, f):
        for group in f.node.args[1].args:
            text, names = program.sources[f.file], group.args[:-1]
            mode, ty = text[group.start:names[0].start], text[names[-1].end:group.end].partition(b":")[2]
            yield from [(group, (mode+ty.strip()).decode())]*len(names)

    def argument(ty, mode):
        # Linked code gets the same address and length for either spelling.
        return ("Bytes", "values") if linked and byte_slice(ty, mode) else (ty, mode)

    def require(ok, what, site, now, then, why=""):
        if not ok:
            change = ("now uses a type from another module" if now == then else
                      f"is {now} here and {then} in your contract" if linked else f"changed from {then} to {now}")
            new.reject(fn, site, "changed_signature", f"{what} of {fn.name} {change}{why}", goal=goal)

    if len(fn.params) != len(base.params):
        new.reject(fn, fn.node.args[0], "changed_signature", f"{fn.name} takes "
                   f"{count(len(fn.params), 'argument')} instead of {len(base.params)}", goal=goal)
    for i, ((site, now), (_, then)) in enumerate(zip(slots(new, fn), slots(old, base), strict=True)):
        (ty, mode), (prior, was) = argument(*fn.params[i][1:]), argument(*base.params[i][1:])
        why = ""
        if linked and "exclusive_slice" in (mode, was) and mode != was:
            why = (". The library can change those bytes" if mode == "exclusive_slice" else
                   ". The library never changes those bytes")
        require(mode == was and types.same(ty, prior, fn, site), f"parameter {i+1}", site, now, then, why)
    site = fn.node.args[2]
    require(types.same(fn.result, base.result, fn, site), "the result type", site,
            new.source(fn, site), old.source(base, base.node.args[2]))
    for name, _, _ in base.params:
        if name in old.output.writes[base.symbol]:
            old.reject(base, base.node.args[1], "stream_shadow", f"rename the parameter hiding {name}")
    # A linked function changes only its own locals, so a caller never sees this effect.
    unseen = ("state",) if linked else ()
    added = [label for label in fn.effects if label not in (*base.effects, *unseen)]
    if added:
        new.reject(fn, fn.node.args[0], "added_effect", f"{fn.name} can now use {', '.join(added)}",
                   effects=fn.effects, effects_before=base.effects)


def invariant(types, ty, prior):
    """Only its own module makes these values, so it may promise more about them but never less."""
    old, record = types.old, types.old.layouts[prior]
    check = Question(types.new, types.new.layouts[ty])
    check.shown = current = check.fresh(ty, check.fn.node)
    value = types.translate(current)
    check.read(old, record, value)
    check.prove(check.predicate(record.invariant, value, owner=record), record.invariant, "weaker_invariant",
                f"{record.name} now allows a value the baseline ruled out",
                goal=old.source(record, record.invariant))
    return check.obligations


def promises(types, fn, base, source):
    """Look for an input or an outcome that separates the two contracts."""
    new, old = types.new, types.old
    check = Question(new, fn)
    current = check.arguments()
    names = {a: b for (a, _, _), (b, _, _) in zip(fn.params, base.params, strict=True)}
    before = {names[k]: types.translate(v) for k, v in current.items()}

    check.read(old, base, before)
    for clause in base.pre:
        check.add(check.predicate(clause, before))

    def inputs(limit):
        # The old precondition must hold for a value that can still exist
        # under the new record invariants. Recreate both views on each try.
        from .definitions import Worked
        probe = Question(new, fn)
        probe.tables = Worked(probe, limit)
        actual = probe.arguments()
        probe.read(old, base, {names[k]: types.translate(v) for k, v in actual.items()})
        return probe

    if not check.possible(base.pre, inputs=inputs):
        # The baseline may accept inputs that a stronger record invariant rules out now.
        check.reject(base.pre[0] if base.pre else base.node, "empty_domain",
                     "no input of the new version meets the baseline precondition, so nothing was compared")

    check.admission = old, base, before
    check.read(new, fn, current)
    for clause in fn.pre:
        accepted = check.predicate(clause, current)
        check.prove(accepted, clause, "stronger_precondition",
                    f"{fn.name} no longer accepts an input the baseline accepted", goal=new.source(fn, clause))
        check.add(accepted)
    changes, written = check.outcomes()
    for clause in fn.post:
        check.add(check.predicate(clause, {**current, **changes, **written}, current))

    def run(inputs):
        """The new contract allows a bad outcome here. See whether the new body has one too."""
        try:
            computed = evaluate.call(source, fn, {now: inputs[then] for now, then in names.items()})
            outcome = {names.get(k, k): v for k, v in computed.items()}
            empty = {"len": 0, "default": 0, "items": []}
            used = old.output.used[base.symbol]
            slots = {k: outcome.pop(k, empty) for k in (*base.output_slots, *used)}
            kept = (not any(text["len"] for text in outcome.values()) and
                    evaluate.permits(old, base, inputs, slots))
        except (evaluate.Unsupported, evaluate.Stopped) as exc:
            return {"status": "unknown", "detail": str(exc)}
        return {"status": "not_reproduced" if kept else "reproduced", "computed": {**slots, **outcome}}

    check.run = run

    check.read(old, base, before)
    outcome = {names.get(k, k): types.translate(v) for k, v in changes.items()}
    promised = streams(old, base)
    for stream in streams(new, fn):
        if stream not in promised:
            trace = written[stream]
            check.prove(trace.length == 0, base.node.args[0], "weaker_postcondition",
                        f"{fn.name} now allows output on {stream}, which the baseline left empty",
                        goal=f'{stream}==""', stream=stream, outcome={**outcome, stream: trace})
    for stream in old.output.used[base.symbol]:
        outcome[stream] = written[stream] if stream in written else check.literal(b"")
    for clause in base.post:
        check.prove(check.predicate(clause, {**before, **outcome}, before), clause, "weaker_postcondition",
                    f"{fn.name} now allows a result the baseline ruled out",
                    goal=old.source(base, clause), outcome=outcome)
    return check.obligations


def agrees(old, helper):
    """A contract uses only the equation of a helper. Its other clauses and its type have to allow that value."""
    check = Question(old, helper)
    inputs = check.arguments()
    for clause in helper.pre:
        check.add(check.predicate(clause, inputs))
    equation = old.equations.values[helper.symbol]
    value = check.expr(equation, inputs, None, old=inputs)
    if helper.result in old.bounds:
        lo, hi = old.bounds[helper.result]
        check.prove(check.ops.And(lo <= value, value <= hi), equation, "contradictory_helper",
                    f"{helper.name} promises a value outside {helper.result}", goal=old.source(helper, equation),
                    outcome={"out": value})
    for clause in helper.post:
        check.prove(check.predicate(clause, {**inputs, "out": value}, inputs), clause, "contradictory_helper",
                    f"{helper.name} contradicts itself", goal=old.source(helper, clause), outcome={"out": value})


def vacuous(old, base, output=None):
    """Does this contract allow every result? With an output, ask about that part of the outcome alone."""
    if not base.post:
        return True
    check = Question(old, base)
    inputs = check.arguments()
    for clause in base.pre:
        check.add(check.predicate(clause, inputs))
    outcome, written = check.outcomes()

    def meets(changes):
        return check.ops.And(*[check.predicate(c, {**inputs, **changes, **written}, inputs) for c in base.post])

    if output is not None:
        # Start from an outcome that meets the contract and change one part of it.
        check.add(meets(outcome))
        outcome = {**outcome, output: check.outcomes()[0][output]}
    return check.model(check.ops.Not(meets(outcome)), base.post[0]) is None


def restricts(old, base):
    """Slop refuses to prove a contract that allows every result. Nobody has proved this one yet.

    A writable slice is an output too. Each output has to matter on its own, as
    in the proof of a public function. Otherwise a reader could name dst, say
    nothing about its bytes and still see the library pass.
    """
    outputs = tuple(base.output_slots)
    for name in outputs or ("out",):
        if vacuous(old, base, name if len(outputs) > 1 else None):
            silent = ("allows every result, so it asks for nothing" if len(outputs) < 2 else
                      "says nothing about its result" if name == "out" else
                      f"says nothing about what {name} holds after the call")
            old.reject(base, base.post[0] if base.post else base.node.args[0], "vacuous_postcondition",
                       f"the contract of {base.name} {silent}", **({"output": name} if len(outputs) > 1 else {}))


def promises_nothing(new, old, base):
    """This only adds a warning, so an open question adds none. An equation for the result needs no question."""
    if base.symbol in old.definitions:
        return False
    if not base.post:
        return True
    if proof_calls.equation(base) or not (base.output_slots or streams(old, base)):
        return False
    # The comparison doesn't depend on the answer. Keep it out of the certificate and its budget.
    probe = copy(old)
    probe.evidence = None
    if old.replaying:
        from .certificates import Evidence
        probe.evidence = Evidence(no_z3=True)
        begin(probe.evidence, new, old)
    try:
        return decide(partial(vacuous, probe, base), (probe, base))
    except (Failure, Rejected):
        return False


def compare(new, old, *, evidence=None, names=None, linked=False):
    """Raise the first broken promise in the order of the old source, or report what still holds.

    Both programs must use the expression builder that the evidence needs. The new one
    has already passed verify(). Fresh evidence belongs to this comparison alone. With
    `linked`, a reader wrote the old contracts for a WebAssembly library. They describe
    what a caller of the linked code sees. No proof has looked at them before, so this
    also looks for helpers that contradict themselves and contracts that ask for nothing.
    """
    kernel = evidence is not None and evidence.uses_kernel
    if new.replaying != kernel or old.replaying != kernel:
        raise ValueError("both versions need the expression builder of the evidence")
    if new.data["usize_bits"] != old.data["usize_bits"]:
        raise ValueError("both versions need the same word size")
    if not new.functions.keys() <= new.equations.checked:
        raise ValueError("verify the new version before comparing it")
    source = new  # An example runs its bodies in the profile of their own proof.
    new, old = joint(new, old, evidence)
    solver_errors = () if kernel else (new.ops.Z3Exception,)
    try:
        public = interface(old)
        known = {f.base for f in public}
        chosen = known if names is None else set(names)
        if unknown := sorted(chosen-known):
            raise Failure("unknown_function", f"the baseline has no public function {unknown[0]}", 2)
        selected = [f for f in public if f.base in chosen]
        if not selected:
            raise Failure("empty_baseline", "the baseline has no public function to compare", 2)
        if evidence is not None:
            begin(evidence, new, old)
        old.check_invariants()
        definitions(new, old, selected)
        for fn in helpers(old, selected) if linked else ():
            well_defined(old, fn)
            if fn.symbol not in old.definitions:
                agrees(old, fn)
        types = Types(new, old)
        rows = []
        for base in selected:
            fn = counterpart(types, base)
            signature(types, fn, base, linked)
            obligations = sum(decide(partial(invariant, types, now, then), (new, new.layouts[now]), (old, old.layouts[then]))
                              for now, then in types.refined)
            types.refined.clear()
            decide(partial(well_defined, old, base), (old, base))
            obligations += decide(partial(promises, types, fn, base, source), (new, fn), (old, base))
            if linked:
                restricts(old, base)
            silent = [s for s in old.output.writes[base.symbol] if not any(s in mentions(c) for c in base.post)]
            rows.append({
                "name": fn.name, "file": new.paths[fn.file], "obligations": obligations,
                **({"type_arguments": {p: label for p, _, label in fn.substitution}} if fn.template else {}),
                # Without a promise about results or about its output there was nothing to keep.
                **({"warning": "no_postcondition"} if not linked and promises_nothing(new, old, base) else
                   {"warning": "missing_output_contract", "streams": silent} if silent else {}),
            })
        sealed = {} if evidence is None else {"certificate": evidence.finish()}
    except (Failure, Rejected) as exc:
        fields = exc.fields if isinstance(exc, Failure) else exc.diagnostic
        fields["baseline_file"] = old.paths[0]
        if fields["code"] == "certificate_open":
            fields["code"] = "unknown"
        raise
    except solver_errors as exc:
        failure = Failure("unknown", f"solver error: {solver_problem(exc)}")
        failure.fields["baseline_file"] = old.paths[0]
        raise failure from exc
    return {
        "file": new.paths[0], "baseline_file": old.paths[0], "functions": rows,
        "added": list(dict.fromkeys(f.base for f in interface(new) if f.base not in known)),
        "obligations": sum(row["obligations"] for row in rows), "usize_bits": new.data["usize_bits"], **sealed,
        **({} if kernel else {"solver": settings(new.ops, logic=new.logic)}),
    }
