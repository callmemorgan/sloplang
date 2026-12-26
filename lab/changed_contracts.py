"""Tell what a changed contract means. Does the new one keep every promise of the old one?

slop changes asks this about each pair of functions or types whose contract
changed. By then it has checked both versions. baseline.py compares the public
functions of one file, and all of the new version has to be proved. Here a
function can be private, sit in any module and have a new name, and other parts
of its program can lack a proof.

So a comparison reads only the declarations that the two contracts name. Each
function that a contract calls needs a proof in its own version, because the
contract relies on what it promises. The new function needs a proof too. No body
could meet a contract that contradicts itself, but it would keep every promise.
An example only counts if the evaluator agrees when it works out both contracts.
Whatever is left has no answer, and the reason says why.
"""

import json
from pathlib import Path
import sys
from types import SimpleNamespace

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# This also loads the proof cache before anything else that a proof uses.
from lab import verified
from lab import baseline, certificates, evaluate, module_proofs, outcomes, partial_proofs
from lab.contracts import Option, Outcome, Program, Rejected, Union, solver_problem
from lab.data_types import Product
from lab.focus_proof import Failure


class Doubt(Exception):
    """Nobody can tell what this change means. The message says why."""


def contracts(compiler, label, program):
    """Read each contract that a question is about, once for every instance that this program uses."""
    tree = partial_proofs.Tree(module_proofs.application(
        compiler, program["file"], program["root"], program["std_root"], tree=True))

    def place(symbol):
        row = tree.place(symbol)
        return row["file"], row["name"].partition("[")[0]

    places, asked = {symbol: place(symbol) for symbol in tree.items}, set(map(tuple, program["asked"]))
    known = set(map(tuple, program["proved"]))
    proved = {symbol for symbol in tree.functions if places[symbol] in known}
    for symbol in [symbol for symbol in places if places[symbol] in asked]:
        row = SimpleNamespace(place=places[symbol], symbol=symbol, name=tree.name(symbol), proved=symbol in proved, doubt=None)
        item = tree.items[symbol]
        if symbol in tree.functions:
            tree.items[symbol] = partial_proofs.header(item, True)
        try:
            row.unit = tree.unit(symbol, proved)
        except partial_proofs.Unproved as exc:
            row.names, row.doubt = row.name, exc.reason["message"]
        else:
            names = [part["node"][5][4] for part in row.unit["definitions"]]
            row.names = tuple(sorted((*places[name], tree.name(name)) for name in names))
            for name in names:
                if name in tree.functions and name not in proved | {symbol} and tree.contract(name):
                    row.doubt = f"{tree.name(name)} isn't proved in the {label} version"
        tree.items[symbol] = item
        yield row


class Types(baseline.Types):
    """Types that slop changes paired. One can have a new name or sit in another file."""

    def __init__(self, new, old, places):
        super().__init__(new, old)
        self.places = places

    def paired(self, file, name, prior, label):
        place = self.old.paths[prior], label
        return self.places.get(place, place) == (self.new.paths[file], name)


def turned(types):
    """The same pairs of types, seen from the old version."""
    back = baseline.Types(types.old, types.new)
    back.pairs = {prior: ty for ty, prior in types.pairs.items()}
    return back


def rules(check, value, guard):
    """Every where clause that these values have to meet, in the version that the check reads now."""
    ops = check.ops
    if isinstance(value, Product):
        record = check.program.layouts[value.ty]
        if record.invariant:
            yield ops.Implies(guard, check.predicate(record.invariant, value, owner=record))
    if isinstance(value, dict):
        for part in value.values():
            yield from rules(check, part, guard)
    elif isinstance(value, Option):
        yield from rules(check, value.payload, ops.And(guard, value.present))
    elif isinstance(value, Outcome):
        yield from rules(check, value.success, ops.And(guard, value.ok))
        yield from rules(check, value.error, ops.And(guard, ops.Not(value.ok)))
    elif isinstance(value, Union):
        for tag, part in enumerate(value.slots.values()):
            yield from rules(check, part, ops.And(guard, value.tag == tag))


def reason(info):
    """Say why there is no answer to somebody who only sees the source."""
    code = info["code"]
    if code == "unknown":
        return "Slop's search ended without an answer"
    if code == "changed_signature":
        return "its signature changed"
    if code == "changed_type":
        return f"the type {info['instance']} changed"
    if code == "missing_equation":
        return f"{info['callee']} has no ensures clause that says what it returns, as in out==0"
    return info["message"]


def display_outcome(outcome):
    """Turn separate slot and stream maps into the single outcome map shown in reports."""
    if "changes" not in outcome and "streams" not in outcome:
        return outcome
    shown = dict(outcome["changes"])
    for stream, value in outcome["streams"].items():
        shown[f"{stream} (stream)" if stream in shown else stream] = value
    return {"inputs": outcome["inputs"], "outcome": shown}


def ask(check, condition, node, shown, confirm, clause=None):
    """Look for a case where a promise fails. An example has to hold up in the evaluator too."""
    try:
        check.prove(condition, node, "broken", "", outcome=shown)
        return []
    except (Rejected, Failure) as exc:
        info = exc.diagnostic if isinstance(exc, Rejected) else exc.fields
    if info["code"] != "broken":
        return [{"clause": clause, "reason": reason(info)}]
    try:
        if "outcome" in info and confirm(**info["outcome"]):
            return [{"clause": clause, "example": display_outcome(info["outcome"])}]
    except (evaluate.Unsupported, evaluate.Stopped):
        pass
    return [{"clause": clause, "reason": "Slop found an example, but could not confirm it"}]


def prop_predicates(program, ty, limit=16):
    """Return predicate builders for each concrete value of a small Boolean/tag type, or None."""
    if limit < 1:
        return None
    if ty == "Bool":
        return None if limit < 2 else [lambda ops, v, b=b: v if b else ops.Not(v) for b in (True, False)]
    if ty == "Unit" or ty in program.markers:
        return [lambda ops, v: ops.BoolVal(True)]
    if ty in program.records:
        parts = [lambda ops, v: ops.BoolVal(True)]
        for name, field in program.records[ty].items():
            sub = prop_predicates(program, field, limit)
            if sub is None or len(parts) * len(sub) > limit:
                return None
            parts = [lambda ops, v, a=a, b=b, n=name: ops.And(a(ops, v), b(ops, v[n])) for a in parts for b in sub]
        return parts
    if ty in program.options:
        sub = prop_predicates(program, program.options[ty][1], limit - 1)
        if sub is None:
            return None
        return [lambda ops, v: ops.Not(v.present),
                *(lambda ops, v, b=b: ops.And(v.present, b(ops, v.payload)) for b in sub)]
    if ty in program.results:
        ok = prop_predicates(program, program.results[ty][0], limit)
        err = prop_predicates(program, program.results[ty][1], limit)
        if ok is None or err is None or len(ok) + len(err) > limit:
            return None
        return [*(lambda ops, v, b=b: ops.And(v.ok, b(ops, v.success)) for b in ok),
                *(lambda ops, v, b=b: ops.And(ops.Not(v.ok), b(ops, v.error)) for b in err)]
    if ty in program.unions:
        parts = []
        for tag, (name, field) in enumerate(program.unions[ty].items()):
            sub = [lambda ops, v: ops.BoolVal(True)] if field is None else prop_predicates(program, field, limit - len(parts))
            if sub is None or len(parts) + len(sub) > limit:
                return None
            parts += [lambda ops, v, t=tag, n=name, b=b, f=field:
                      v.tag == ops.IntVal(t) if f is None else ops.And(v.tag == ops.IntVal(t), b(ops, v.slots[n]))
                      for b in sub]
        return parts
    return None


def semantic_law(old, base):
    """Does base's contract only force a Boolean/tag result to one fixed value (like a law)?"""
    if not base.post:
        return False
    choices = prop_predicates(old, base.result)
    if not choices or len(choices) < 2:
        return False
    check = baseline.Question(old, base)
    ops = check.ops
    before = check.arguments()
    for clause in base.pre:
        check.add(check.predicate(clause, before))
    changes, written = check.outcomes()
    env = {**before, **changes, **written}
    post = ops.And(*(check.predicate(clause, env, before) for clause in base.post))
    try:
        matched = None
        for pick in choices:
            if check.model(ops.And(post, pick(ops, changes["out"])), base.node) is not None:
                matched = pick
                break
        if matched is None:
            return False
        if check.model(ops.And(post, ops.Not(matched(ops, changes["out"]))), base.node) is not None:
            return False
        if len(changes) > 1 or old.output.used[base.symbol]:
            other_changes, other_written = check.outcomes()
            other_env = {**before, **other_changes, **other_written}
            other_fixed = matched(ops, other_changes["out"])
            other_post = ops.And(*(check.predicate(clause, other_env, before) for clause in base.post))
            if check.model(ops.And(post, other_fixed, ops.Not(other_post)), base.node) is not None:
                return False
        return True
    except (Rejected, Failure):
        return False


def vacuous_clauses(old, base):
    """Indices of old ensures clauses that hold for every well-typed outcome under base.pre alone."""
    found = []
    check = baseline.Question(old, base)
    before = check.arguments()
    for clause in base.pre:
        check.add(check.predicate(clause, before))
    changes, written = check.outcomes()
    env = {**before, **changes, **written}
    for index, clause in enumerate(base.post):
        try:
            if check.model(check.ops.Not(check.predicate(clause, env, before)), clause) is None:
                found.append(index)
        except (Rejected, Failure):
            pass
    return found


def broken(types, back, fn, base, proved=True):
    """List each promise of base that fn doesn't keep.

    The inputs are the ones that the old version accepts, with its own rules for their
    types. The outcomes are the ones that the new version allows for them.
    """
    new, old, found = types.new, types.old, []
    names = {now: then for (now, _, _), (then, _, _) in zip(fn.params, base.params, strict=True)}
    allowed, promised = baseline.streams(new, fn), baseline.streams(old, base)
    check = baseline.Question(old, base)
    always = check.ops.BoolVal(True)
    before = check.arguments()
    for clause in base.pre:
        check.add(check.predicate(clause, before))
    if check.model(always, base.node) is None:
        raise Doubt("no input meets its old requires clauses")
    given = {now: back.translate(before[then]) for now, then in names.items()}

    def confirm(inputs, changes=None, streams=None):
        then = {names[now]: value for now, value in inputs.items()}
        if not evaluate.admits(old, base, then):
            return False
        if changes is None:
            return not evaluate.admits(new, fn, inputs)
        now = {**{name: changes[name] for name in fn.output_slots},
               **{stream: streams[stream] for stream in new.output.used[fn.symbol]}}
        kept = {**{names.get(name, name): changes[name] for name in fn.output_slots},
                **{stream: streams[stream] for stream in old.output.used[base.symbol]}}
        return evaluate.permits(new, fn, inputs, now) and (
            any(streams[stream]["len"] for stream in allowed if stream not in promised)
            or not evaluate.permits(old, base, then, kept))

    check.read(new, fn, given)
    for rule in rules(check, given, always):
        found += ask(check, rule, fn.node, {"inputs": given}, confirm)
        check.add(rule)
    for index, clause in enumerate(fn.pre):
        accepted = check.predicate(clause, given)
        found += ask(check, accepted, clause, {"inputs": given}, confirm, ["requires", index])
        check.add(accepted)

    changes, written = check.outcomes()
    for clause in fn.post:
        check.add(check.predicate(clause, {**given, **changes, **written}, given))
    silent = {stream: check.literal(b"") for stream in old.output.used[base.symbol]}
    shown = {"inputs": given, "changes": changes, "streams": {**silent, **written}}
    check.read(old, base, before)
    after = {names.get(name, name): types.translate(value) for name, value in changes.items()}
    after.update({stream: written.get(stream, nothing) for stream, nothing in silent.items()})
    for stream in allowed:
        if stream not in promised and "io" in base.effects and not proved:
            found.append({"clause": None, "reason": f"the old contract leaves out what goes to {stream}"})
        elif stream not in promised:
            found += ask(check, written[stream].length == 0, base.node, shown, confirm)
    for rule in rules(check, after, always):
        found += ask(check, rule, base.node, shown, confirm)
    for index, clause in enumerate(base.post):
        found += ask(check, check.predicate(clause, {**before, **after}, before), clause, shown, confirm, ["ensures", index])
    return found


def stray(types, ty, prior, allowed):
    """Look for a value that one version of a record allows and the other one doesn't."""
    new, old = types.new, types.old
    record = new.layouts[ty]
    check = baseline.Question(new, record)
    value = check.initial = check.shown = check.fresh(ty, record.node)

    def holds(program, name, value):
        with evaluate.limits():
            try:
                evaluate.Run(program).decode(name, value)
                return True
            except evaluate.Invalid:
                return False

    before = types.translate(value)
    check.read(old, old.layouts[prior], before)
    found = []
    for rule in rules(check, before, check.ops.BoolVal(True)):
        found += ask(check, rule, record.node, {"value": value},
                     lambda value: holds(new, ty, value) and not holds(old, prior, value))
    for problem in found:
        if "example" in problem:
            problem["example"]["allowed"] = allowed
    return found


def compare(now, then, places, local):
    """List what a new contract breaks, and tell if it promises more. Return None if the types differ."""
    for row in (then, now):
        if row.doubt:
            raise Doubt(row.doubt)
    evidence = certificates.Evidence(no_z3=True) if local else None
    new, old = baseline.joint(*(Program(row.unit, evidence=evidence) for row in (now, then)), evidence)
    if local:
        baseline.begin(evidence, new, old)
    types = Types(new, old, places)
    if now.symbol in new.layouts or then.symbol in old.layouts:
        record = new.layouts.get(now.symbol)
        if not record or then.symbol not in old.layouts:
            raise Doubt("its declaration changed")
        if not types.same(now.symbol, then.symbol, record, record.node):
            return None
        for program in (new, old):
            program.check_invariants()
        return [*stray(types, now.symbol, then.symbol, True), *stray(turned(types), then.symbol, now.symbol, False)], False, (), False
    if now.symbol not in new.functions or then.symbol not in old.functions:
        raise Doubt("its declaration changed")
    fn, base = new.functions[now.symbol], old.functions[then.symbol]
    if len(fn.substitution) != len(base.substitution):
        raise Doubt("its signature changed")
    if not all(types.same(a, b, fn, fn.node.args[0]) for (_, a, _), (_, b, _) in zip(fn.substitution, base.substitution, strict=True)):
        return None
    if baseline.narrower(baseline.bounds(new, fn.file, fn.base), baseline.bounds(old, base.file, base.base)):
        raise Doubt("it takes fewer types now")
    baseline.signature(types, fn, base, False)
    for program, one in ((old, base), (new, fn)):
        program.check_invariants()
        program.equations.plan(program, program.runtime_calls)
        baseline.well_defined(program, one)
    if found := broken(types, turned(types), fn, base, then.proved):
        return found, None, (), False
    if not now.proved:
        raise Doubt(f"{now.name} isn't proved in the new version")
    more = broken(turned(types), types, base, fn)
    vacuous = vacuous_clauses(old, base)
    law = semantic_law(old, base)
    return [], None if more and not any("example" in problem for problem in more) else bool(more), vacuous, law


def judge(now, then, places, local, errors):
    """The same, but any trouble becomes the reason for having no answer."""
    try:
        return compare(now, then, places, local)
    except Doubt as exc:
        why = str(exc)
    except (Rejected, Failure) as exc:
        why = reason(exc.diagnostic if isinstance(exc, Rejected) else exc.fields)
    except errors as exc:
        why = f"solver error: {solver_problem(exc)}"
    except Exception as exc:  # Without an answer, the change simply stays a regression.
        why = f"Slop could not read this contract: {exc}"
    return [{"clause": None, "reason": why}], None, (), False


def check_law(row, local, errors):
    """Tell whether one old function instance has a law-like contract."""
    if row.doubt:
        return False
    try:
        evidence = certificates.Evidence(no_z3=True) if local else None
        program = Program(row.unit, evidence=evidence)
        if local:
            baseline.begin(evidence, program, program)
        if row.symbol not in program.functions:
            return False
        fn = program.functions[row.symbol]
        program.check_invariants()
        program.equations.plan(program, program.runtime_calls)
        baseline.well_defined(program, fn)
        return semantic_law(program, fn)
    except (Doubt, Rejected, Failure, *errors, Exception):
        return False


def answer(then, now, places, local, errors):
    """Compare each instance of a contract that the programs of the two versions use."""
    if not then or not now:
        then, now, problems = [], [], [{"clause": None, "reason": f"no program that compiles uses it in the {'new' if then else 'old'} version"}]
    else:
        problems = []
    more, met, vacuous, is_law = [], set(), set(), False
    for old in then:
        rows = [(new, found) for new in now if (found := judge(new, old, places, local, errors))]
        if not rows:
            problems.append({"clause": None, "reason": f"no program uses {old.name} in the new version"})
        for new, (found, extra, empty, one_law) in rows:
            met.add(new.names)
            more.append(extra)
            vacuous.update(empty)
            is_law = is_law or one_law
            problems += [{"name": new.name, **problem} for problem in found]
    problems += [{"clause": None, "reason": f"no program uses {new.name} in the old version"} for new in now if new.names not in met]
    kind = "weaker" if any("example" in problem for problem in problems) else "unknown" if problems else "kept"
    return {"answer": kind, "problems": problems, "more": True in more or (None if None in more else False),
            "names": sorted(new.name for new in now), **({"vacuous": sorted(vacuous)} if vacuous else {}),
            **({"law": True} if is_law else {})}


def choices(place, rows, local):
    """Use only the checked declarations that this contract depends on."""
    if not rows:
        yield {"file": place[0], "name": place[1], "status": "unknown", "detail": "no checked instance"}
    for row in rows:
        try:
            if row.doubt:
                raise Doubt(row.doubt)
            evidence = certificates.Evidence(no_z3=True) if local else None
            program = Program(row.unit, evidence=evidence)
            if local:
                baseline.begin(evidence, program, program)
            fn = program.functions[row.symbol]
            program.check_invariants()
            program.equations.plan(program, program.runtime_calls)
            baseline.well_defined(program, fn)
            result = outcomes.summary(program, fn)
            # Only the header was requested. There was no body to run.
            result.pop("not_evaluated", None)
        except Exception as exc:
            result = {"file": place[0], "name": row.name, "status": "unknown", "detail": str(exc)}
        yield {**result, "proved": row.proved}


def review(request):
    """Answer every question about two versions of a project."""
    try:
        errors, local = verified.solver_errors(False), False
    except Failure:
        errors, local = (), True
    found = {"old": {}, "new": {}}
    for label, places in found.items():
        for program in request[label]:
            for row in contracts(request["compiler"], label, program):
                # Programs that share these declarations share the answer. A function
                # with effects only has a proof where the whole program is proved.
                rows = places.setdefault(row.place, {})
                other = rows.setdefault(row.names, row)
                if (not row.doubt, row.proved) > (not other.doubt, other.proved):
                    rows[row.names] = row
    places = {tuple(old): tuple(new) for old, new in request["types"]}
    answers = [answer([*found["old"].get(old, {}).values()], [*found["new"].get(new, {}).values()], {**places, old: new}, local, errors)
               for old, new in (map(tuple, question) for question in request["questions"])]
    if "laws" not in request and "choices" not in request:
        return answers
    laws = [any(check_law(row, local, errors) for row in found["old"].get(tuple(place), {}).values()) for place in request.get("laws", ())]
    reports = [list(choices(place, found["new"].get(tuple(place), {}).values(), local)) for place in request.get("choices", ())]
    return {"answers": answers, "laws": laws, "outcomes": reports}


if __name__ == "__main__":
    json.dump(review(json.load(sys.stdin)), sys.stdout)
