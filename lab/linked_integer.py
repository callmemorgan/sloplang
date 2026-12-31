"""Discharge a linked-code obligation with independently checked integer steps."""

from contextlib import suppress

from . import division_kernel, integer_kernel as kernel, integer_search, linked_ranges, local_witness, loop_samples, merging
from . import machine_words, range_kernel, range_split, remainders, replay_terms, slice_terms
from .codeproof import fail


PART = 500_000  # steps to show that two parts of a claim agree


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


def refuted(domain, condition, *, products=True):
    """Replay a refutation directly from a solver-built expression, by default only of one with a product."""
    from . import integer_terms
    import z3

    try:
        nodes, _ = integer_terms.encode([*domain, z3.Not(condition)], ranges=True)
        problem = division_kernel.InstructionProblem(slice_terms.lower(nodes), kernel.Budget())
        if products and not problem.products:
            return False
        steps = integer_search.refutation(problem, kernel.Budget())
        division_kernel.InstructionProblem(slice_terms.lower(nodes), kernel.Budget()).refute(steps, kernel.Budget())
        return True
    except kernel.Invalid:
        return False


def refute(facts, work=kernel.MAX_WORK, *, ranged=False):
    """Replay a proof that these facts are inconsistent, built from scratch."""
    question = replay_terms.encode(facts)
    if ranged or linked_ranges.needed(question):
        if linked_ranges.answer(question, kernel.Budget(work)) is not None:
            raise kernel.Invalid("the facts have a common solution")
        return
    question = slice_terms.lower(question)
    steps = integer_search.refutation(division_kernel.InstructionProblem(question, kernel.Budget(work)), kernel.Budget(work))
    division_kernel.InstructionProblem(question, kernel.Budget(work)).refute(steps, kernel.Budget(work))


def settled(question, work):
    """Refute a question without ranges by a search that shares what it learns between cases.

    Returns True after that, a value for each input that meets all the facts, or None if it did not get there.
    """
    try:
        found = linked_ranges.find(question, kernel.Budget(work), focused=True)
        if found is None:
            return True
        example, indices = found
        linked_ranges.find(question, kernel.Budget(work), values=example, hints=indices, focused=True)
        return example
    except kernel.Invalid:
        return None


def implied(proof, domain, guard, claim, ranges, work):
    """Settle a helpful fact about one path, or give up."""
    if proof.outputs and proof.pool is not None:
        answer = in_parts(proof, domain, guard, claim, ranges)
        if answer is not None:
            return answer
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


def entailed(proof, guard, claim, ranges):
    """Settle what the search for facts about loops asks, or give up."""
    attempts = [([*ranges, guard, replay_terms.Not(claim)], True)]
    if not reads(claim):
        # The bytes seen on the way rarely matter for a claim about counters.
        path = [part for part in machine_words.conjuncts(replay_terms, guard) if not reads(part)]
        attempts.insert(0, ([*path, replay_terms.Not(claim)], False))
    for facts, ranged in attempts:
        with suppress(kernel.Invalid):
            # The search for ranges also copes better with many separate bytes.
            refute([*proof.domain, *facts], 10_000_000 if ranged and ranges else 1_000_000, ranged=ranged)
            return True
    return False


def in_parts(proof, domain, guard, claim, ranges):
    """Whether a claim follows, by way of smaller ones, or None if this cannot tell."""
    parts = range_split.linked(claim, ranges, [*domain, guard]) if ranges else None
    if parts is None:
        answer = alike(proof, [*domain, guard], claim)
    else:
        answer = all(alike(proof, [*domain, guard], part) for part in parts)
    # If there are more ranges, one of them could still rule out an example.
    return True if answer else None if ranges else answer


def conjuncts(terms):
    return [part for term in terms for part in (conjuncts(term.args) if term.op == "and" else [term])]


def multiplies(term):
    """Whether a term has a product of two unknowns."""
    from .address_ranges import visit
    return any(part.op == "*" and not any(arg.op == "int" for arg in part.args) for part in visit(replay_terms, term))


def reads(term):
    from .address_ranges import visit
    return any(part.op == "read" for part in visit(replay_terms, term))


def linear(proof, facts, recorder=None):
    """These facts without products, and with what each product says about its factors.

    A search tries to combine every pair of bounds as soon as there is one
    product, such as width*height==len. Few claims need more than width<=len.
    """
    from .range_split import names
    plain, products = [], []
    for fact in facts:
        (products if multiplies(fact) else plain).append(fact)
    for fact in products:
        if fact.op != "=":
            continue
        about = names(replay_terms, fact)
        near = [fact, *(other for other in plain if names(replay_terms, other) <= about)]
        key = tuple(replay_terms.encode(near))
        if key not in proof.factors:
            proof.factors[key] = []
            for product, whole in (fact.args, fact.args[::-1]):
                for factor in product.args if product.op == "*" else ():
                    try:
                        refute([*near, factor > whole])
                    except kernel.Invalid:
                        continue
                    proof.factors[key].append(factor <= whole)
        plain.extend(proof.factors[key])
        if recorder is not None:
            recorder.extend(("learn", near, factor, (None,)) for factor in proof.factors[key])
    return plain


def alike(proof, facts, claim, divisor=None, recorder=None):
    """Prove a claim whose two sides share many parts, though each side computes them in its own way.

    Returns True, False if some state meets the facts but breaks the claim, or None.
    A recorder gets every step in order, for a proof that needs no search.
    """
    while True:
        if claim.op == "=>":
            guard, claim = claim.args
            facts = [*facts, guard]
        elif claim.op == "and" and len(claim.args) == 1:
            claim, = claim.args
        elif claim.op == "forall" and not any(
                range_split.mentions(replay_terms, fact, replay_terms.Int(claim.args[0])) for fact in facts):
            _, claim = claim.args  # What holds for an index that no fact is about holds for every index.
        else:
            break
    given = loop_samples.Test(replay_terms, facts)
    before = [*conjuncts(facts), claim]
    *facts, claim = merging.flat(before, recorder)
    if recorder is not None:
        recorder.append(("flat", before, [*facts, claim]))

    def proves(facts, claim):
        question = tuple(replay_terms.encode([*facts, replay_terms.Not(claim)]))
        if question not in proof.lemmas:
            proof.lemmas[question] = settled(list(question), 2*PART) is True
        return proof.lemmas[question]

    if divisor is None and (divisor := remainders.unsettled(claim)) is not None and not remainders.positive(facts, divisor, proves):
        # Remainders are only easy to compare by a positive number.
        for side in (divisor > 0, divisor <= 0):
            if recorder is not None:
                recorder.append(("side", side))
            if (answer := alike(proof, [*facts, side], claim, divisor, recorder)) is not True:
                return answer
        return True
    found = remainders.related(facts, claim, proves, recorder)
    if found is not None:
        if recorder is not None:
            recorder.append(("related", [*facts, claim], [*found[0], found[1]]))
        facts, claim = found
    if not multiplies(claim):
        facts = linear(proof, facts, recorder)

    facts = list({tuple(replay_terms.encode_value(fact)): fact for fact in facts}.values())
    # What a cell holds says nothing about where another one is.
    near = [fact for fact in facts if not reads(fact) or fact.op in ("<=", ">=")]

    def prove(claim, facts=near, work=PART):
        """True, None or a state that meets the facts and breaks the claim."""
        question = replay_terms.encode([*facts, replay_terms.Not(claim)])
        if linked_ranges.needed(question):
            return None
        if found is not None:
            question = remainders.named(question)
        example = settled(question, work)
        if example in (True, None):
            return example
        words, cells = {}, {memory.args[0]: loop_samples.Bytes(0) for memory in proof.unknown}
        for (kind, name), value in zip(range_kernel.inputs(question), example, strict=True):
            if kind == "Array":
                default, some = value
                cells[name] = loop_samples.Bytes(default, map(tuple, some))
            else:
                words[name] = value
        # The example came from fewer facts than there are.
        state = loop_samples.State(words, cells, ())
        return state if given.holds(state) else None

    simpler = merging.merged(proof.pool, facts, claim, prove, recorder)
    if recorder is not None:
        recorder.append(("merged", facts, claim, claim if simpler is None else simpler))
    answer = prove(claim if simpler is None else simpler, facts, 2*PART)
    return answer if answer in (True, None) else False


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


def require(proof, domain, ranges, condition, message, observed, original, near=()):
    # Most claims need only plain bounds. Add ranges if they do not settle
    # it. A contract can also read cells that the code never loads.
    from .address_ranges import operands, visit
    if proof.outputs and proof.pool is not None:
        guard, claim = condition.args if condition.op == "=>" else (replay_terms.BoolVal(True), condition)
        if in_parts(proof, domain, guard, claim, ranges):
            return
    ranged = any(operands(replay_terms, part)[0] == "forall" for part in visit(replay_terms, condition))
    attempts = [tuple(near)] if near else [] if ranged and ranges else [()]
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
