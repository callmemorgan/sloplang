"""Discharge a linked-code obligation with independently checked integer steps."""

from . import division_kernel, integer_kernel as kernel, integer_search, local_witness, range_kernel
from . import machine_words, replay_terms, slice_terms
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


def refute(facts):
    """Replay a proof that these facts are inconsistent, built from scratch."""
    question = replay_terms.encode(facts)
    if any(row[0] == "forall" for row in question):
        from . import linked_ranges
        if linked_ranges.answer(question, kernel.Budget()) is not None:
            raise kernel.Invalid("the facts have a common solution")
        return
    question = slice_terms.lower(question)
    steps = integer_search.refutation(division_kernel.InstructionProblem(question, kernel.Budget()), kernel.Budget())
    division_kernel.InstructionProblem(question, kernel.Budget()).refute(steps, kernel.Budget())


def implied(proof, guard, claim, ranges=()):
    """Settle a helpful fact about one path, or give up."""
    condition = replay_terms.Implies(guard, claim)
    attempts = [lambda: [replay_terms.Not(condition)]]
    if proof.signed_parts:
        attempts.append(lambda: [replay_terms.Not(simpler)] if (simpler := with_signs(proof, condition)) is not None else None)
    if ranges:
        attempts.append(lambda: [*ranges, replay_terms.Not(condition)])
    for attempt in attempts:
        try:
            if (question := attempt()) is not None:
                refute([*proof.domain, *question])
                return True
        except kernel.Invalid:
            continue
    return False


def with_signs(proof, condition):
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
                refute([*proof.domain, guard, replay_terms.Not(test)])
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


def failing(proof, condition, original, assumed=()):
    """Return an assignment that breaks a claim, or None once a proof of it checks."""
    # The ABI domain introduces every input part, in order, before any
    # auxiliary variables for division, wrapping or conditional results.
    facts = [*proof.domain, *assumed, replay_terms.Not(condition)]
    question = replay_terms.encode(facts)
    inputs = range_kernel.inputs(question)
    allowed = [("Int", arg.args[0]) for arg, _ in proof.parts]
    if proof.regions:
        allowed.append(("Array", proof.memory.args[0]))
    if [key for key in inputs if key[0] != "Array"] != allowed[:len(proof.parts)] or not inputs.keys() <= {*allowed}:
        raise kernel.Unsupported("expected only the input word parts and memory")
    if any(row[0] == "forall" for row in question):
        from . import linked_ranges
        parts = linked_ranges.answer(question, kernel.Budget())
        if parts is None:
            return None
        # Check any alleged violation on the full expressions before
        # reporting a concrete failing input after a word rewrite.
        if original is not condition:
            raw = replay_terms.encode([*proof.domain, *assumed, replay_terms.Not(original)])
            known = dict(zip(inputs, parts, strict=True))
            linked_ranges.find(raw, kernel.Budget(), values=[
                known.get(key, [0, []] if key[0] == "Array" else 0) for key in range_kernel.inputs(raw)])
        return local_witness.assignment(facts, {"values": parts})
    # Each read becomes one integer. Equal addresses hold equal bytes.
    question = slice_terms.lower(question)
    problem = division_kernel.InstructionProblem(question, kernel.Budget())
    try:
        steps = integer_search.refutation(problem, kernel.Budget())
    except kernel.Unsupported as error:
        if (simpler := with_signs(proof, condition)) is not None:
            try:
                refute([*proof.domain, replay_terms.Not(simpler)])
                return None
            except kernel.Invalid:
                pass
        # Use the same input search as the source checker, including
        # combinations of factors with independent fallback values.
        budget = kernel.Budget()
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
    division_kernel.InstructionProblem(question, kernel.Budget()).refute(steps, kernel.Budget())
    return None


def require(proof, condition, message, observed, original):
    # Most claims need only plain bounds. Add ranges if they do not settle
    # it. A contract can also read cells that the code never loads.
    attempts = [()]
    if proof.ranges:
        attempts.append(tuple(proof.ranges))
    if proof.regions:
        attempts.append((*proof.ranges, proof.every_byte()))
    for assumed in attempts:
        try:
            model, problem = failing(proof, condition, original, assumed), None
        except kernel.Invalid as exc:
            model, problem = None, exc
        if model is None and problem is None:
            return
    if problem is not None:
        fail("code_unknown", f"could not decide the code proof for {proof.name}",
             function=proof.name, detail=str(problem))
    proof.mismatch(model, message, observed)
