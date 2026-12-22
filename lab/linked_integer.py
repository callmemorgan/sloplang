"""Discharge a linked-code obligation with independently checked integer steps."""

from . import division_kernel, integer_kernel as kernel, integer_search, replay_terms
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
            question = replay_terms.encode([*domain, expression != original])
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
        nodes, _ = integer_terms.encode([*domain, z3.Not(condition)])
        problem = division_kernel.InstructionProblem(nodes, kernel.Budget())
        if not problem.products:
            return False
        steps = integer_search.refutation(problem, kernel.Budget())
        division_kernel.InstructionProblem(nodes, kernel.Budget()).refute(steps, kernel.Budget())
        return True
    except kernel.Invalid:
        return False


def require(proof, condition, message, observed, original):
    # The ABI domain introduces every input part, in order, before any
    # auxiliary variables for division, wrapping or conditional results.
    try:
        question = replay_terms.encode([*proof.domain, replay_terms.Not(condition)])
        names = [row[1] for row in question if row[0] == "Int"]
        if names != [arg.args[0] for arg, _ in proof.parts] or any(row[0] == "Bool" for row in question):
            raise kernel.Unsupported("expected only the input word parts")
        if any(row[0] == "forall" for row in question):
            from . import linked_ranges
            parts = linked_ranges.answer(question, kernel.Budget())
            if parts is None:
                return
            # Check any alleged violation on the full expressions before
            # reporting a concrete failing input after a word rewrite.
            environment = dict(zip(names, parts, strict=True))
            if original is not condition:
                raw = replay_terms.encode([*proof.domain, replay_terms.Not(original)])
                linked_ranges.find(raw, kernel.Budget(), values=parts)
            mismatch(proof, message, observed, environment)
        problem = division_kernel.InstructionProblem(question, kernel.Budget())
        try:
            steps = integer_search.refutation(problem, kernel.Budget())
        except kernel.Unsupported as error:
            # A product can satisfy the linear relaxation but disagree
            # with its factors. Also try exact inputs near word bounds.
            if problem.products:
                budget = kernel.Budget()
                state = problem.propagate(set(), budget)
                if state is not None:
                    parts = integer_search.product_inputs(question, problem, state[1], budget)
                    if parts is not None:
                        environment = dict(zip(names, parts, strict=True))
                        if not value(original, environment):
                            mismatch(proof, message, observed, environment)
            for suggestion in integer_search.assignments(problem, kernel.Budget()):
                parts = [suggestion.get(i+1, 0) for i in range(len(names))]
                # Confirm a counterexample on the instructions before any
                # low-bit simplifications or translation to inequalities.
                if kernel.matches(question, parts):
                    environment = dict(zip(names, parts, strict=True))
                    if value(original, environment):
                        continue
                    mismatch(proof, message, observed, environment)
            raise error
        # Construct the checker's clauses afresh. No state from search
        # other than the steps themselves can support a successful check.
        division_kernel.InstructionProblem(question, kernel.Budget()).refute(steps, kernel.Budget())
    except kernel.Invalid as exc:
        fail("code_unknown", f"could not decide the code proof for {proof.name}",
             function=proof.name, detail=str(exc))


def mismatch(proof, message, observed, environment):
    fail("code_mismatch", f"{proof.name} {message}", function=proof.name,
         witness="executable", abi_inputs=[value(v, environment) for v in proof.raw],
         inputs={k: value(v, environment) for k, v in proof.inputs.items()},
         outcome={k: value(v, environment) for k, v in observed.items()})
