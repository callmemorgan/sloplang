"""Suggest finite instances and complete input values without a solver dependency.

Only the range checker may turn these suggestions into proofs. In particular
a model of a few instances is never enough to justify a universal claim.
"""

from . import integer_kernel as kernel, integer_search, range_instances, range_kernel, slice_terms


def values_for(ground, problem):
    """Find values of all terms in one weak, quantifier-free question."""
    # Direct elimination produces short proofs on small inputs. With
    # many clauses, share derived conflicts between alternative paths.
    if len(problem.clauses) >= 80:
        proof, assignment = integer_search.solve_cases(problem, ground.budget)
        if proof is not None:
            return proof, None
    else:
        assignment = next(integer_search.assignments(problem, ground.budget, with_atoms=True), None)
        if assignment is None:
            return {"steps": integer_search.refutation(problem, ground.budget)}, None
    integers, atoms = assignment
    values = [key in atoms if ground.nodes[i][0] == "Bool" else integers.get(key, 0)
              for i, key in problem.symbols.items()]
    nodes = [*ground.nodes, ("and", ground.root, *ground.rules)]
    lowered = slice_terms.lower(nodes)
    ground.budget.use(len(lowered))
    terms = kernel.values_of(lowered, values)
    if terms[-1] is not True:
        raise kernel.Unsupported("inconsistent candidate for a range proof")
    return None, terms[:len(ground.nodes)]


def arrays(ground, terms):
    # Extend all observed cells to a piecewise constant value at every
    # integer index. In particular, a final run extends to the right.
    samples = {}
    for i, node in enumerate(ground.nodes):
        if node[0] == "read":
            samples.setdefault(node[1], {})[terms[node[2]]] = terms[i]
    result = {}
    for name, cells in samples.items():
        default = last = cells[min(cells)]
        changes = []
        for index, value in sorted(cells.items()):
            if value != last:
                changes.append([index, value])
                last = value
        result[name] = [default, changes]
    return result


def extend(probe, terms, cells, truth):
    """Evaluate only the terms added by a trial instantiation."""
    extra = []

    def at(i):
        return terms[i] if i < len(terms) else extra[i-len(terms)]

    for op, *args in probe.nodes[len(terms):]:
        probe.budget.use(1+len(args))
        if op in ("int", "bool"):
            value, = args
        elif op == "Bool":
            value = truth
        elif op == "Int":
            value = 0
        elif op == "read":
            value, changes = cells.get(args[0], (0, ()))
            index = at(args[1])
            for pos, item in changes:
                if pos > index:
                    break
                value = item
        else:
            operands = [("bool" if type(v) is bool else "int", v) for v in map(at, args)]
            value = kernel.value_of([*operands, (op, *range(len(args)))], [])
        extra.append(value)
    return at(probe.rules[-1])


def search(nodes, budget, *, values=None, hints=()):
    """Try to refute the question, or its negation for a fixed assignment."""
    ground = range_kernel.Ground(nodes, budget, values=values)
    while True:
        problem = ground.problem()
        proof, terms = values_for(ground, problem)
        if terms is None:
            doc = {"instances": ground.actions, **proof}
            if values is not None:
                doc["values"] = values
            return doc, None

        cells = arrays(ground, terms)

        def useful(probe):
            if extend(probe, terms, cells, False) is False:
                return True
            # A nested universal can occur under either polarity.
            return len(probe.claims) > len(ground.claims) and extend(probe, terms, cells, True) is False

        action = range_instances.choose(ground, terms.__getitem__, useful, hints, retry=values is not None)
        if action is None:
            if values is not None:
                raise kernel.Unsupported("could not establish the proposed range witness")
            # Free names might be mentioned only inside a quantifier.
            args = []
            for key in range_kernel.inputs(nodes):
                if key[0] == "Array":
                    args.append(cells.get(key[1], [0, []]))
                elif key in ground.ids:
                    args.append(terms[ground.ids[key]])
                else:
                    args.append(False if key[0] == "Bool" else 0)
            return None, (args, [terms[i] for i in ground.fresh.values()])
        ground.instance(action)


def evidence(nodes, budget):
    doc, candidate = search(nodes, budget)
    if candidate is None:
        return {"refutation": doc}
    args, indices = candidate
    # Prove the *original* quantified question for these complete inputs
    # by ruling out its negation. Sampled cells only helped choose inputs.
    proof, _ = search(nodes, budget, values=args, hints=indices)
    return {"witness": proof}
