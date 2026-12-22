"""Find and check range evidence for scalar contracts on linked instructions.

A ground assignment can only suggest the next index or a possible input.
Both a refutation and a complete witness must pass the source range checker.
No solver or source certificate supplies answers about the linked code.
"""

from . import integer_kernel as kernel, integer_search, range_instances, range_kernel


def suggestion(ground, problem):
    """Try to satisfy the weaker question, keeping intermediate values."""
    assignment = next(integer_search.assignments(problem, ground.budget, with_atoms=True), None)
    if assignment is None:
        return None
    integers, atoms = assignment
    values = [integers.get(key, 0) if ground.nodes[i][0] == "Int" else key in atoms
              for i, key in problem.symbols.items()]
    nodes = [*ground.nodes, ("and", ground.root, *ground.rules)]
    ground.budget.use(len(nodes))
    terms = kernel.values_of(nodes, values)
    if terms[-1] is not True:
        raise kernel.Unsupported("inconsistent candidate for a range proof")
    return terms, values


def find(nodes, budget, *, values=None, hints=()):
    """Return either checked evidence or a suggestion needing a second proof."""
    ground = range_kernel.Ground(nodes, budget, values=values)
    while True:
        problem = ground.problem()
        candidate = suggestion(ground, problem)
        if candidate is None:
            steps = integer_search.refutation(problem, budget)
            doc = {"instances": ground.actions, "steps": steps}
            if values is not None:
                doc["values"] = values
            range_kernel.check(nodes, doc, budget, witness=values is not None)
            return None

        terms, inputs = candidate

        def useful(probe):
            # Applying a true universal to an integer can introduce
            # further universals. Try either truth value for those.
            new = [node[0] for node in probe.nodes[len(ground.nodes):] if node[0] in ("Int", "Bool")]
            for truth in (False, True) if "Bool" in new else (False,):
                budget.use(len(probe.nodes))
                guess = inputs+[0 if ty == "Int" else truth for ty in new]
                if kernel.values_of(probe.nodes, guess)[probe.rules[-1]] is False:
                    return True
            return False

        # Once the candidate has survived every distinct index, try to
        # prove that input works before adding duplicate nested claims.
        action = range_instances.choose(ground, terms.__getitem__, useful, hints, retry=values is not None)
        if action is None:
            if values is not None:
                raise kernel.Unsupported("could not establish the proposed range witness")
            # Some free names may occur only under a binder, so suggest
            # zero for them. None of these guesses count as evidence.
            args = [terms[ground.ids[key]] if key in ground.ids else 0 for key in range_kernel.inputs(nodes)]
            indices = [terms[k] for k in ground.fresh.values()]
            return args, indices
        ground.instance(action)


def answer(nodes, budget):
    """Return None for an impossibility or a checked assignment for existence."""
    if any(sort != "Int" for sort, _ in range_kernel.inputs(nodes)):
        raise kernel.Unsupported("linked ranges need scalar integer word parts")
    result = find(nodes, budget)
    if result is None:
        return None
    args, indices = result
    # Holding the inputs fixed, refute the negation of the *original*
    # quantified question. Indices only guide the search for a proof.
    find(nodes, budget, values=args, hints=indices)
    return args
