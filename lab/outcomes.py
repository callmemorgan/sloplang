"""Ask whether a contract allows more than one result for the same input.

A body can meet a contract that says too little. Two permitted results for
one input show what the contract leaves open. A proof that there is only one
means the contract is precise. It can still ask for the wrong thing.

These questions concern the contract alone, so they also make sense before
the body is right. The body is run afterwards to show which of the results
it picks, and never supports the answer. A contract can also ask for too
much. If a body fails on some input, ask whether any result would do there.
"""

from . import byte_logic, definitions, evaluate, proof_calls, static_calls, storage
from .contracts import OWN_OUT, WRITABLE, Check, Marker, Option, Outcome, Rejected, Slice, Union, shown, values
from .focus_proof import Failure
from .induction import preorder


# Prefer an example that fits on a line. None of these limits affects a proof
# that the result is unique, which always covers every input.
SMALL = (0, 1, 2, 4, 8, 64, 255)
# Fix the contents of a slice cell by cell up to this length.
CELLS = 64


def inputs(check):
    """Any arguments that meet the preconditions, as at the start of a proof."""
    fn = check.fn
    for name, ty, mode in fn.params:
        site = fn.node.args[1]
        check.initial[name] = check.parameter(name, ty, mode, site)
    for clause in fn.pre:
        check.precondition = clause
        check.add(check.predicate(clause, check.initial, check_reads=True))
        check.precondition = None


def result(check):
    """Any well-typed outcome that meets the postconditions for these inputs."""
    fn = check.fn
    env = check.initial.copy()
    for name, ty, mode in fn.params:
        if mode in WRITABLE:
            env[name] = check.final(ty, mode, check.initial[name], fn.node.args[1])
    if fn.result != "Unit":
        env["out"] = check.fresh(fn.result, fn.node.args[2])
    for stream in check.program.output.used[fn.symbol]:
        env[stream] = check.trace(fn.node) if stream in evaluate.writable(fn) else check.literal(b"")
    # The proof might have failed before it reached this contract. A clause
    # that can divide by zero has no fixed meaning, so there is no answer.
    check.add(*[check.predicate(clause, env, check.initial, check_reads=True) for clause in fn.post])
    return env


def slots(program, fn):
    """Everything a caller can observe, with the type of each part."""
    return {**fn.output_slots, **dict.fromkeys(program.output.used[fn.symbol], "Bytes")}


def leaves(value):
    """The numbers, slices and other simple values inside this one."""
    if isinstance(value, Union):
        value = value.slots
    elif isinstance(value, Option):
        value = {"Some": value.payload}
    elif isinstance(value, Outcome):
        value = {"Ok": value.success, "Err": value.error}
    if isinstance(value, dict):
        for part in value.values():
            yield from leaves(part)
    else:
        yield value


def stored(state, names):
    """The parts that hold a function. A proof knows only the ones that some body stores now."""
    return [part for name in names for part in leaves(state[name])
            if isinstance(part, static_calls.Reference) or isinstance(part, Slice) and part.labels]


def settled(fn, outcome):
    """Refuse a claim about every outcome if one can hold a stored function.

    Another body could store a different one.
    """
    if stored(outcome, fn.output_slots):
        raise Failure("unknown", "the result can hold a function that nothing stores yet")


def covered(check):
    """Refuse a claim about every input if a caller elsewhere can pass a function that breaks it."""
    program, fn = check.program, check.fn
    held = stored(check.initial, check.initial)
    if not held:
        return
    # Only the names of functions can be compared without knowing the function.
    calls = any(id(n) in program.equations.choices for clause in (*fn.pre, *fn.post) for n in preorder(clause))
    if not calls and not any(isinstance(part, Slice) for part in held):
        wide = Check(program, fn)
        wide.strangers = True
        if example(wide, distinct(wide)[0]) is None:
            return
    raise Failure("unknown", "an argument can hold a function that nothing stores yet")


def equal(check, ty, left, right):
    ops = check.ops
    # A writable record can itself hold vectors. Compare their contents,
    # including lengths, just as for a vector passed directly.
    if ty in check.program.records:
        return ops.And(*(equal(check, child, left[k], right[k]) for k, child in check.program.records[ty].items()))
    if storage.element(ty):
        if not left.labels and not isinstance(left.data, storage.Columns):
            return byte_logic.equal(ops, left, right)
        i = ops.Int("slot")
        a, b = left.data[left.start+i], right.data[right.start+i]
        if left.labels:
            # Several raw values can stand for the same function.
            same = a % len(left.labels) == b % len(left.labels)
        else:
            same = check.payload_equal(left.element, a, b, check.fn.node)
        return ops.And(left.length == right.length,
                       ops.ForAll(i, ops.Implies(ops.And(0 <= i, i < left.length), same)))
    return check.payload_equal(ty, left, right, check.fn.node)


def scalars(check, *states):
    """The integers and lengths to keep small in an example."""
    for state in states:
        for value in leaves(state):
            if isinstance(value, Slice):
                yield value.length
            elif check.ops.is_expr(value) and check.ops.is_int(value):
                yield value


def example(check, *facts):
    """Values for these facts, or None if a proof rules them out."""
    from . import local_witness

    test = check.ops.And(*facts)
    # Z3 can propose byte counts that no string has. Keep such an example
    # for now. The evaluator has to confirm it before anyone sees it.
    model = check.model(test, check.fn.node, *check.tables.local, defer_failure=True)
    if model is None:
        return None
    if not check.program.replaying:
        return check.words.reading(model, complete=True)
    row = check.program.evidence.questions[-1]
    return local_witness.assignment((*check.facts, test, *check.tables.local), row["witness"])


def smallest(check, different, states, model):
    """Look for a shorter example. An empty search proves nothing and changes nothing."""
    ops = check.ops
    # Some numbers have to be large, such as a word whose highest bit is on. Then keep just the slices short.
    for terms in (list(scalars(check, *states)),
                  [part.length for state in states for part in leaves(state) if isinstance(part, Slice)]):
        for limit in SMALL:
            if all(-limit <= values(model, term) <= limit for term in terms):
                return model
            bounds = [ops.And(-limit <= term, term <= limit) for term in terms]
            try:
                smaller = example(check, different, *bounds)
            except (Failure, Rejected):
                continue
            if smaller is not None:
                return smaller
    return model


def distinct(check):
    """The claim that two permitted outcomes for one input differ, and those outcomes."""
    inputs(check)
    first, second = result(check), result(check)
    ops = check.ops
    return ops.Not(ops.And(*(equal(check, ty, first[name], second[name])
                             for name, ty in slots(check.program, check.fn).items()))), first, second


def search(check):
    """Two permitted outcomes for one input, or None if every input has one."""
    program, fn = check.program, check.fn
    parts = slots(program, fn)
    for probe in definitions.probes(check):
        try:
            different, first, second = distinct(probe)
            different = probe.ops.And(different, *probe.tables.small)
            model = example(probe, different)
        except (Failure, Rejected):
            if probe is check:
                raise
            continue  # Too much to work out. Another size can still help.
        if model is None and probe is check:
            settled(fn, first)
            covered(check)
            return None
        # A call that was not worked out can have any value in this example.
        if model is None or probe is check and check.tables.arrays:
            continue
        model = smallest(probe, different, (probe.initial, first, second), model)
        return (values(model, probe.initial),
                [{name: values(model, state[name]) for name in parts} for state in (first, second)])
    raise Failure("unknown", "found no short input with two results, but could not rule one out")


def fixed(ops, term, value):
    """Facts that give an argument this exact value, in the format of contracts.values."""
    if isinstance(term, Slice):
        size, default, items = evaluate.sparse(value)
        if size > CELLS or term.labels:
            raise evaluate.Unsupported("cannot fix the contents of this slice")
        yield term.length == size
        for i in range(size):
            yield from fixed(ops, term.data[term.start+i], items.get(i, default))
    elif isinstance(term, dict):
        for name, part in term.items():
            yield from fixed(ops, part, value[name])
    elif isinstance(term, (Option, Union)):
        label, payload = (value, None) if isinstance(value, str) else next(iter(value.items()))
        slots = {"None": None, "Some": term.payload} if isinstance(term, Option) else term.slots
        if isinstance(term, Option):
            yield term.present if label == "Some" else ops.Not(term.present)
        else:
            yield term.tag == list(slots).index(label)
        if slots[label] is not None:
            yield from fixed(ops, slots[label], payload)
    elif isinstance(term, Outcome):
        (label, payload), = value.items()
        yield term.ok if label == "Ok" else ops.Not(term.ok)
        yield from fixed(ops, term.success if label == "Ok" else term.error, payload)
    elif isinstance(term, static_calls.Reference):
        yield term.tag == term.labels.index((value["function"], value["file"]))
    elif isinstance(value, bool):
        yield term if value else ops.Not(term)
    elif type(value) is int:
        yield term == value
    elif not isinstance(term, Marker):
        raise evaluate.Unsupported("cannot fix a value of this type")


def impossible(program, fn, arguments):
    """Does a proof rule out every outcome for these arguments?"""
    try:
        # An example can be wrong about byte counts. It proves nothing about
        # the contract unless these exact values meet the preconditions.
        if not evaluate.admits(program, fn, arguments):
            return False
        check = Check(program, fn)
        inputs(check)
        for name, term in check.initial.items():
            check.add(*fixed(check.ops, term, arguments[name]))
        settled(fn, result(check))
        return example(check, check.ops.BoolVal(True)) is None
    except (Rejected, Failure, evaluate.Unsupported, evaluate.Stopped):
        return False


def describe(program, fn, arguments, allowed):
    """Confirm an example by evaluating the contract, then see what the body does."""
    parts = slots(program, fn)

    def changes(left, right):
        return [name for name, ty in parts.items() if not evaluate.same(program, ty, left[name], right[name])]

    row = {"inputs": arguments, "confirmed": False}
    try:
        if not changes(*allowed) or not all(evaluate.permits(program, fn, arguments, item) for item in allowed):
            raise Failure("unknown", "could not confirm the example by evaluating the contract")
        row["confirmed"] = True
    except (evaluate.Unsupported, evaluate.Stopped) as exc:
        row["detail"] = str(exc)  # The solver or the kernel still found it.
    try:
        computed = evaluate.call(program, fn, arguments)
    except (evaluate.Unsupported, evaluate.Stopped) as exc:
        row["not_evaluated"] = str(exc)
        return {**row, "allowed": allowed, "differs": changes(*allowed)}
    row["computed"] = computed
    try:
        row["accepted"] = evaluate.permits(program, fn, arguments, computed)
    except (evaluate.Unsupported, evaluate.Stopped) as exc:
        row["not_checked"] = str(exc)
    if row.get("accepted"):
        # Show the body's own result as one of the two.
        allowed = [allowed[0] if changes(allowed[0], computed) else allowed[1], computed]
    return {**row, "allowed": allowed, "differs": changes(*allowed)}


def examine(program, fn, failing=None):
    """Report one answer for one function, whether or not its body is right.

    If its proof failed, pass the arguments from that example. A contract
    that no result can meet there needs fixing before the body does.
    """
    from . import certificates

    saved, equations = program.evidence, program.equations
    row = {"name": fn.name, "file": program.paths[fn.file], "start": fn.node.args[0].start}

    def compare(check):
        found = search(check)
        if found is None:
            return {**row, "status": "unique"}
        found = describe(program, fn, *found)
        if check.counts.used and not program.replaying and not found["confirmed"]:
            raise Failure("unknown", "could not confirm the byte counts in a possible example")
        return {**row, "status": "open", **shown(found)}

    # The proof has its own result. Trouble with this question must not replace it.
    trouble = (Rejected, Failure, evaluate.Stopped, ValueError, KeyError, TypeError, IndexError, AttributeError,
               RecursionError, *(() if program.replaying else (program.ops.Z3Exception,)))
    try:
        for helper in equations.header[fn.symbol]:
            if helper not in equations.checked:
                raise Failure("unknown", f"its contract uses {program.functions[helper].name}, which is not proved yet")
        program.evidence = None
        if program.replaying:
            # These questions are not part of the source certificate. Give
            # each function its own search budget and discard the steps.
            program.evidence = certificates.Evidence(no_z3=True)
            program.evidence.begin(program, "native", False, focus=True)
        if failing is not None and impossible(program, fn, {OWN_OUT if name == "out" else name: value
                                                            for name, value in failing.items()}):
            return {**row, "status": "none", "inputs": failing}
        return program.decide(fn, compare)
    except trouble as exc:
        return {**row, "status": "unknown", "detail": str(exc)}
    finally:
        program.evidence = saved


def review(program, functions=None, failure=None):
    """Examine the entry module's public contracts, or just the given functions.

    Pass the fields of a failed proof to look at its example first.
    """
    if functions is None:
        functions = [fn for fn in program.functions.values() if fn in program.targets or
                     fn.file == 0 and (fn.public or fn.symbol == "main")]
    failure = failure or {}
    return [examine(program, fn, failure.get("inputs") if failure.get("function") == fn.name else None)
            for fn in functions if slots(program, fn) and fn.symbol not in program.equations.lemmas
            and fn.symbol not in program.definitions]  # A definition gives one result.


def small_value(program, ty, number, length, last):
    """Try both ends of a tagged union, and short constant slices."""
    if ty in program.bounds:
        return number
    if ty == "Bool":
        return bool(number)
    if element := evaluate.element(ty):
        return {"len": length, "default": small_value(program, element, number, 0, last), "items": []}
    if ty in program.records:
        return {key: small_value(program, child, number, length, last)
                for key, child in program.records[ty].items()}
    if cases := evaluate.cases(program, ty):
        tag = next(reversed(cases) if last else iter(cases))
        return tag if cases[tag] is None else {tag: small_value(program, cases[tag], number, length, last)}
    raise evaluate.Unsupported("no small value")


def short_example(program, fn, parts):
    """Two concrete outcomes suffice to show a choice, never to establish uniqueness."""
    for number, length in ((0, 0), (1, 1), (0, 1), (1, 0)):
        arguments = {name: small_value(program, ty, number, length, False)
                     for name, ty in evaluate.parameters(fn).items()}
        if not evaluate.admits(program, fn, arguments, steps=2000):
            continue
        first = None
        for last in (False, True):
            for value in (0, 1):
                other = {name: small_value(program, ty, value, length, last) for name, ty in parts.items()}
                if not evaluate.permits(program, fn, arguments, other, steps=2000):
                    continue
                if first is None:
                    first = other
                elif differs := [k for k, ty in parts.items() if not evaluate.same(program, ty, first[k], other[k])]:
                    return shown({"status": "open", "inputs": arguments, "allowed": [first, other],
                                  "confirmed": True, "differs": differs})


def summary(program, fn):
    """Review a proved contract without spending a second proof budget on it."""
    row = {"file": program.paths[fn.file], "name": fn.name, "start": fn.node.args[0].start}
    parts = slots(program, fn)
    if (not parts or fn.symbol in program.definitions or
            list(parts) == ["out"] and fn.result in (*program.bounds, "Bool") and proof_calls.equation(fn)):
        return {**row, "status": "unique"}
    try:
        if found := short_example(program, fn, parts):
            return {**row, **found}
    except (ValueError, evaluate.Stopped, RecursionError, ArithmeticError, KeyError, IndexError, TypeError, AttributeError):
        pass
    # Full searches over recursive definitions, byte counts and large
    # contracts belong in the explicit --outcomes command.
    clauses = (*fn.pre, *fn.post)
    if (program.equations.header[fn.symbol] or any("count_byte" in clause.calls() for clause in clauses)
            or sum(1 for clause in clauses for _ in preorder(clause)) > 64):
        return {**row, "status": "unknown", "detail": "the contract needs a longer search"}
    return examine(program, fn)
