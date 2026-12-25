"""Discharge a linked-code obligation with independently checked integer steps."""

from . import division_kernel, integer_kernel as kernel, integer_search, linked_ranges, local_witness
from . import machine_words, range_kernel, replay_terms, slice_terms
from .codeproof import fail


def value(term, environment):
    nodes = replay_terms.encode_value(term)
    witness = [environment[node[1]] for node in nodes if node[0] in ("Int", "Bool")]
    return kernel.value_of(nodes, witness)


def operand(proof, expression, path=None, *, magnitudes=False):
    """Check a proposed operand on every input reaching this instruction."""
    domain = proof.domain if path is None else [*proof.domain, path]
    inputs = list(proof.inputs.values())
    if magnitudes:
        inputs.extend(-x for x in proof.inputs.values() if replay_terms.is_int(x))
    for original in inputs:
        if not replay_terms.is_int(original):
            continue
        if expression.eq(original):
            return original
        # A cast can sign-extend a narrow argument and then truncate
        # it again. x86 also specializes operands within a single path.
        try:
            question = slice_terms.lower(replay_terms.encode([*domain, expression != original]))
            steps = integer_search.refutation(kernel.Problem(question), kernel.Budget())
            kernel.Problem(question).refute(steps, kernel.Budget())
        except kernel.Invalid:
            continue
        return original
    return expression


def refuted_product(domain, condition):
    """Replay a product refutation directly from a solver-built expression."""
    from . import integer_terms
    import z3

    try:
        nodes, _ = integer_terms.encode([*domain, z3.Not(condition)], ranges=True)
        problem = division_kernel.InstructionProblem(slice_terms.lower(nodes), kernel.Budget())
        if not problem.products:
            return False
        steps = integer_search.refutation(problem, kernel.Budget())
        division_kernel.InstructionProblem(slice_terms.lower(nodes), kernel.Budget()).refute(steps, kernel.Budget())
        return True
    except kernel.Invalid:
        return False


def refute(facts, work=kernel.MAX_WORK):
    """Replay a proof that these facts are inconsistent, built from scratch."""
    question = replay_terms.encode(facts)
    if linked_ranges.needed(question):
        if linked_ranges.answer(question, kernel.Budget(work)) is not None:
            raise kernel.Invalid("the facts have a common solution")
        return
    question = slice_terms.lower(question)
    steps = integer_search.refutation(division_kernel.InstructionProblem(question, kernel.Budget(work)), kernel.Budget(work))
    division_kernel.InstructionProblem(question, kernel.Budget(work)).refute(steps, kernel.Budget(work))


def implied(proof, domain, guard, claim, ranges, work):
    """Settle a helpful fact about one path, or give up."""
    condition = replay_terms.Implies(guard, claim)
    attempts = [lambda: [replay_terms.Not(condition)]]
    if proof.signed_parts:
        attempts.append(lambda: [replay_terms.Not(simpler)] if (simpler := with_signs(proof, domain, condition)) is not None else None)
    if ranges:
        attempts.append(lambda: [*ranges, replay_terms.Not(condition)])
    for attempt in attempts:
        try:
            if (question := attempt()) is not None:
                refute([*domain, *question], work)
                return True
        except kernel.Invalid:
            continue
    return False


def with_signs(proof, domain, condition):
    """Restate a claim after proving which arguments are negative on its path.

    Decoding a signed word chooses between two values. Once a path has
    tested the sign, dropping the other choice lets products line up.
    """
    if condition.op != "=>" or not proof.signed_parts:
        return None
    guard, claim = condition.args
    signs, tests = [], []
    for word, bits in proof.signed_parts:
        for positive in (True, False):
            test = word < 1 << bits-1 if positive else word >= 1 << bits-1
            try:
                refute([*domain, guard, replay_terms.Not(test)])
            except kernel.Invalid:
                continue
            signs.append((word, bits, positive))
            tests.append(test)
            break
    if not signs:
        return None
    guard = machine_words.simplify(replay_terms, guard, proof.parts, proof.signed_parts, signs)
    claim = machine_words.simplify(replay_terms, claim, proof.parts, proof.signed_parts, signs)
    return replay_terms.Implies(replay_terms.And(*tests, guard), claim)


def failing(proof, domain, condition, original, assumed=()):
    """Return an assignment that breaks a claim, or None once a proof of it checks."""
    # The ABI domain introduces every input part, in order, before any
    # auxiliary variables for division, wrapping or conditional results.
    facts = [*domain, *assumed, replay_terms.Not(condition)]
    # The search for loop facts gets as much. It may have settled this very claim with fewer facts.
    work = 4*kernel.MAX_WORK if proof.outputs else kernel.MAX_WORK
    question = replay_terms.encode(facts)
    inputs = range_kernel.inputs(question)
    allowed = [("Int", arg.args[0]) for arg, _ in proof.parts]
    if proof.regions:
        allowed.extend(("Array", memory.args[0]) for memory in proof.unknown)
    if [key for key in inputs if key[0] != "Array"] != allowed[:len(proof.parts)] or not inputs.keys() <= {*allowed}:
        raise kernel.Unsupported("expected only the input word parts and memory")
    if linked_ranges.needed(question):
        parts = linked_ranges.answer(question, kernel.Budget(work))
        if parts is None:
            return None
        # Check any alleged violation on the full expressions before
        # reporting a concrete failing input after a word rewrite.
        if original is not condition:
            raw = replay_terms.encode([*domain, *assumed, replay_terms.Not(original)])
            known = dict(zip(inputs, parts, strict=True))
            linked_ranges.find(raw, kernel.Budget(work), values=[
                known.get(key, [0, []] if key[0] == "Array" else 0) for key in range_kernel.inputs(raw)])
        return local_witness.assignment(facts, {"values": parts})
    # Each read becomes one integer. Equal addresses hold equal bytes.
    question = slice_terms.lower(question)
    problem = division_kernel.InstructionProblem(question, kernel.Budget(work))
    try:
        steps = integer_search.refutation(problem, kernel.Budget(work))
    except kernel.Unsupported as error:
        if (simpler := with_signs(proof, domain, condition)) is not None:
            try:
                refute([*domain, replay_terms.Not(simpler)], work)
                return None
            except kernel.Invalid:
                pass
        # Use the same input search as the source checker, including
        # combinations of factors with independent fallback values.
        budget = kernel.Budget(work)
        state = problem.propagate(set(), budget)
        if state is not None:
            for parts in integer_search.witnesses(question, problem, state[1], budget):
                # Confirm the ABI domain and the actual instructions
                # before any simplifications of their low bits.
                if not kernel.matches(question, parts):
                    continue
                model = local_witness.assignment(facts, parts)
                if replay_terms.is_false(model.eval(original)):
                    return model
        raise error
    # Construct the checker's clauses afresh. No state from search
    # other than the steps themselves can support a successful check.
    division_kernel.InstructionProblem(question, kernel.Budget(work)).refute(steps, kernel.Budget(work))
    return None


def require(proof, domain, ranges, condition, message, observed, original):
    # Most claims need only plain bounds. Add ranges if they do not settle
    # it. A contract can also read cells that the code never loads.
    from .address_ranges import operands, visit
    ranged = any(operands(replay_terms, part)[0] == "forall" for part in visit(replay_terms, condition))
    attempts = [] if ranged and ranges else [()]
    if ranges:
        # Usually a single one is enough, and the others only add cases.
        attempts.extend((fact,) for fact in ranges if len(ranges) > 1)
        attempts.append(tuple(ranges))
    if proof.regions:
        attempts.append((*ranges, proof.every_byte()))
    for assumed in attempts:
        try:
            model, problem = failing(proof, domain, condition, original, assumed), None
        except kernel.Invalid as exc:
            model, problem = None, exc
        if model is None and problem is None:
            return
    if problem is not None:
        fail("code_unknown", f"could not decide the code proof for {proof.name}",
             function=proof.name, detail=str(problem))
    proof.mismatch(model, message, observed)
