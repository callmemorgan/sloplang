"""Suggest finite instances and complete input values without a solver dependency.

Only the range checker may turn these suggestions into proofs. In particular
a model of a few instances is never enough to justify a universal claim.
"""

from . import integer_kernel as kernel, integer_search, range_instances, range_kernel


def product_bounds(ground):
    """Use the declared cell ranges before bounding products of two reads."""
    # A relaxed product can violate its claimed bound even if the
    # suggested factors are zero. Do not wait for a bad cell value to
    # show which universally quantified range to instantiate.
    reads = [(n[1], n[2]) for n in ground.nodes if n[0] == "read"]
    used = False
    for q, (body, _) in list(ground.claims.items()):
        nodes = ground.source
        claim = nodes[body]
        if claim[0] != "and" or len(claim) != 3:
            continue
        lower = nodes[claim[1]]
        if lower[0] not in ("<=", ">="):
            continue
        for term in map(nodes.__getitem__, lower[1:]):
            if term[0] != "read" or nodes[term[2]] != ("bound", 0):
                continue
            for name, index in reads:
                ground.budget.use()
                if name == term[1] and (q, index) not in ground.seen:
                    ground.instance([q, index])
                    used = True
    return used


def adjust_product(nodes, problem, values, budget):
    """Try changing one factor or output, always evaluating the real product."""
    for j, i in enumerate(problem.symbols):
        if nodes[i][0] == "Int":
            for n in (0, 1, -1):
                if n == values[j]:
                    continue
                budget.use(len(nodes))
                candidate = values.copy()
                candidate[j] = n
                terms = kernel.values_of(nodes, candidate)
                if terms[-1] is True:
                    return terms
    raise kernel.Unsupported("could not find a consistent product assignment")


def values_for(ground, pairs):
    """Find values of all terms in one weak, quantifier-free question."""
    lowered = ground.lower(pairs)
    problem = integer_search.SearchProblem(lowered, ground.budget)
    if problem.products and product_bounds(ground):
        lowered = ground.lower(pairs)
        problem = integer_search.SearchProblem(lowered, ground.budget)
    if problem.products:
        reads = any(n[0] == "read" for n in ground.nodes)
        if not ground.claims and not reads and not ground.prefixes:
            # A slice elsewhere in the unit can select range proofs even
            # for a scalar helper. Use its ordinary product rules here.
            answer = integer_search.evidence(lowered, ground.budget, problem=problem)
            if "refutation" in answer:
                return {"steps": answer["refutation"]}, None
            ground.budget.use(len(lowered))
            terms = kernel.values_of(lowered, answer["witness"])
            return None, (terms[:len(ground.nodes)], set())
        # A one-element array can witness a nonvacuous read contract.
        # Try small inputs before splitting a machine-sized interval.
        # The complete array still needs its own independent proof.
        if reads and ground.fixed is None and len(lowered) * (1 << len(problem.symbols)) <= 65536:
            values = next(integer_search.small_inputs(lowered, problem, ground.budget), None)
            if values is not None:
                ground.budget.use(len(lowered))
                terms = kernel.values_of(lowered, values)
                return None, (terms[:len(ground.nodes)], set())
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
    if pairs is not None:
        # Independent, unconstrained indices all default to zero. Give
        # them distinct starting points before looking for real aliases.
        relevant = {k for lit in atoms for k in problem.bounds.get(abs(lit), {})}
        positions = {n[2] for n in ground.nodes if n[0] == "read"}
        for j, (i, var) in enumerate(problem.symbols.items()):
            if i in positions and ground.nodes[i][0] == "Int" and var not in relevant:
                values[j] = i
    ground.budget.use(len(lowered))
    terms = kernel.values_of(lowered, values)
    if pairs is not None:
        # An unused read defaults to zero, which can cause an unnecessary
        # collision with a constrained read at the same address. Match their
        # values when possible, then evaluate the entire question again.
        pinned, unused = {}, []
        for j, (i, var) in enumerate(problem.symbols.items()):
            node = ground.nodes[i]
            if node[0] == "read":
                key = node[1], terms[node[2]]
                if var in relevant:
                    pinned[key] = terms[i]
                else:
                    unused.append((j, key))
        if unused:
            for j, key in unused:
                values[j] = pinned.get(key, 0)
            ground.budget.use(len(lowered))
            terms = kernel.values_of(lowered, values)
    if terms[-1] is not True:
        if not problem.products:
            raise kernel.Unsupported("inconsistent candidate for a range proof")
        terms = adjust_product(lowered, problem, values, ground.budget)
    # Leave irrelevant quantifiers out of the search for instances. Their
    # default truth values in this assignment need no counterexamples.
    inactive = {q for q in ground.claims if problem.symbols[q] not in atoms and -problem.symbols[q] not in atoms}
    return None, (terms[:len(ground.nodes)], inactive)


def arrays(ground, terms):
    # Extend all observed cells to a piecewise constant value at every
    # integer index. In particular, a final run extends to the right.
    samples = {}
    for i, node in enumerate(ground.nodes):
        # A division in an inactive arm may have no index value.
        if node[0] == "read" and terms[node[2]] is not None:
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
            if index is None:
                value = None
            else:
                for pos, item in changes:
                    if pos > index:
                        break
                    value = item
        else:
            value = kernel.operation_value(op, [at(i) for i in args])
        extra.append(value)
    return at(probe.rules[-1])


def collisions(ground, terms):
    """Two reads may disagree only at different addresses in the same array."""
    seen = {}
    for i, node in enumerate(ground.nodes):
        if node[0] == "read" and terms[node[2]] is not None:
            key = node[1], terms[node[2]]
            other = seen.setdefault(key, i)
            if terms[i] != terms[other]:
                yield other, i


def search(nodes, budget, *, values=None, hints=(), count_span=0):
    """Try to refute the question, or its negation for a fixed assignment."""
    ground = range_kernel.Ground(nodes, budget, values=values, count_span=count_span)
    return refine(ground, hints)


def refine(ground, hints=()):
    values = ground.fixed
    budget, nodes = ground.budget, ground.source
    # Ground terms are append-only. Retain just the pairs needed to
    # exclude inconsistent assignments as new instances introduce reads.
    required = set()
    while True:
        reads = sum(n[0] == "read" for n in ground.nodes)
        # For a few computed addresses, keeping their alias rules can
        # avoid searching through impossible independent cell values.
        keep_pairs = reads <= 4 and any(n[0] == "*" for n in ground.nodes)
        sparse = values is None and reads >= 2 and not keep_pairs
        pairs = [list(pair) for pair in sorted(required)] if sparse else None
        proof, candidate = values_for(ground, pairs)
        if proof is not None:
            doc = {"instances": ground.actions, **proof}
            if ground.count_span:
                doc["count_span"] = ground.count_span
            if values is not None:
                doc["values"] = list(values.values())
            if pairs is not None:
                doc["pairs"] = pairs
            return doc, None

        terms, inactive = candidate
        if sparse:
            before = len(required)
            required.update(collisions(ground, terms))
            if len(required) != before:
                continue
        cells = arrays(ground, terms)

        def useful(probe):
            if extend(probe, terms, cells, False) is False:
                return True
            # A nested universal can occur under either polarity.
            return len(probe.claims) > len(ground.claims) and extend(probe, terms, cells, True) is False

        def value(i):
            return None if i in inactive else terms[i]

        action = range_instances.choose(ground, value, useful, hints, retry=values is not None)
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


def short_prefixes(nodes, budget, limit):
    """Propose small inputs. Discard every refutation with a size restriction."""
    ground = range_kernel.Ground(nodes, budget)
    put = ground.put
    zero, one = put("int", 0), put("int", 1)
    for (source, scope, byte), positions in list(ground.prefixes.items()):
        for end, value in positions:
            if end == zero:
                continue
            ground.rules.extend((put(">=", end, zero), put("<=", end, put("int", limit)),
                                 put("=>", put("=", end, zero), put("=", value, zero))))
            total = zero
            for i in range(limit):
                item = ground.select(source, put("int", i), scope)
                total = put("+", total, put("if", put("=", item, byte), one, zero))
                ground.rules.append(put("=>", put("=", end, put("int", i+1)), put("=", value, total)))
    _, candidate = refine(ground)
    return candidate


def uniform_prefixes(nodes, budget, fill):
    """Suggest scalar inputs under the guess that each byte equals fill."""
    ground = range_kernel.Ground(nodes, budget)
    put = ground.put
    byte, zero = put("int", fill), put("int", 0)
    for (source, _, needle), positions in ground.prefixes.items():
        if nodes[source][0] != "array":
            continue
        for end, count in positions:
            if end != zero:
                total = put("if", put("=", byte, needle), end, zero)
                ground.rules.append(put("=", count, total))
    for i, term in enumerate(list(ground.nodes)):
        if term[0] == "read":
            ground.rules.append(put("=", i, byte))
    # A contradiction under this guess says nothing about arbitrary
    # inputs. Only a complete, independently checked witness can help.
    _, candidate = refine(ground)
    if candidate is None:
        return None
    args, hints = candidate
    return [[fill, []] if kind == "Array" else value
            for (kind, _), value in zip(range_kernel.inputs(nodes), args, strict=True)], hints


def count_evidence(nodes, budget, *, suggested=None):
    """Only full byte assignments can establish that a count is possible."""
    def attempt(values, indices=()):
        try:
            proof, _ = search(nodes, budget, values=values, hints=indices)
            return {"witness": proof}
        except kernel.Unsupported:
            return None

    if suggested is not None:
        proof = attempt(suggested)
        if proof is not None:
            return proof
    # First try just the identities for adjacent prefixes. Add more
    # monotonicity and exact length facts only when needed.
    for span in (0, 1, 2, 4, range_kernel.MAX_COUNT_SPAN):
        doc, candidate = search(nodes, budget, count_span=span)
        if candidate is None:
            return {"refutation": doc}
        args, indices = candidate
        proof = attempt(args, indices)
        if proof is not None:
            return proof
        if span == 0:
            # A spurious positive answer may have chosen impossible
            # counts. Try a small change to an otherwise empty input.
            names = list(range_kernel.inputs(nodes))
            empty = [[0, []] if t == "Array" else False if t == "Bool" else 0 for t, _ in names]
            for index in range(len(names), max(-1, len(names)-9), -1):
                values = empty.copy()
                if index < len(names):
                    if names[index][0] == "Array":
                        continue
                    values[index] = True if names[index][0] == "Bool" else 1
                proof = attempt(values)
                if proof is not None:
                    return proof
            # A long run of one byte still has a constant-size witness.
            # Try the requested bytes without allocating all the cells.
            fills = dict.fromkeys(nodes[n[2]][1] for n in nodes
                                  if n[0] == "prefix" and nodes[n[2]][0] == "int")
            for byte in list(fills)[:8]:
                proof = attempt([[byte, []] if t == "Array" else value
                                 for (t, _), value in zip(names, args, strict=True)], indices)
                if proof is not None:
                    return proof
                # The first guess can assign a large count to an empty
                # slice. Solve for compatible lengths and call results.
                try:
                    uniform = uniform_prefixes(nodes, budget, byte)
                except kernel.Unsupported:
                    continue
                if uniform is not None:
                    proof = attempt(*uniform)
                    if proof is not None:
                        return proof
            # Only use a bounded question for suggestions. Recheck each
            # one with the entire source and no extra assumptions.
            for limit in (1, 4):
                try:
                    small = short_prefixes(nodes, budget, limit)
                except kernel.Unsupported:
                    continue
                if small is not None:
                    proof = attempt(*small)
                    if proof is not None:
                        return proof
    raise kernel.Unsupported("could not establish the byte counts for a complete witness")


def evidence(nodes, budget):
    if any(n[0] == "prefix" for n in nodes):
        return count_evidence(nodes, budget)
    doc, candidate = search(nodes, budget)
    if candidate is None:
        return {"refutation": doc}
    args, indices = candidate
    # Prove the *original* quantified question for these complete inputs
    # by ruling out its negation. Sampled cells only helped choose inputs.
    try:
        proof, _ = search(nodes, budget, values=args, hints=indices)
    except kernel.Unsupported:
        # The partial assignment may fix a delimiter in the input and
        # leave the corresponding output unconstrained. A constant array
        # can satisfy a copy at any offset, even for a very large chunk.
        # Only the full quantified check can accept a proposed witness.
        slots = [i for i, key in enumerate(range_kernel.inputs(nodes)) if key[0] == "Array"]
        fills = dict.fromkeys(args[i][0] for i in slots)
        for value in list(fills)[:8]:
            uniform = args.copy()
            for i in slots:
                uniform[i] = [value, []]
            if uniform == args:
                continue
            try:
                proof, _ = search(nodes, budget, values=uniform, hints=indices)
                break
            except kernel.Unsupported:
                continue
        else:
            raise
    return {"witness": proof}
